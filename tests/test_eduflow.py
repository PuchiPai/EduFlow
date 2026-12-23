"""Integration tests use a new temporary PostgreSQL cluster and local Parse Server."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from back4app.client import ParseClient, ParseError
from back4app.setup import CLASSES, read_objects, sync_back4app
from eduflow import OPERATIONS, ROOT, init_postgres, postgres_query, utc_text


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def snapshot(db):
    return {table: db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall() for table in CLASSES}


class EduFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        work = Path(temp.name)
        binaries = Path(os.environ.get("EDUFLOW_PG_BIN", ROOT / ".local/pgsql/bin"))
        port = free_port()
        password = secrets.token_hex(24)
        password_file = work / "password"
        password_file.write_text(password, encoding="ascii")
        data = work / "db"
        subprocess.run([binaries / "initdb", "-D", data, "-U", "tester", "-A", "scram-sha-256",
                        "--pwfile", password_file, "--locale=C", "--encoding=UTF8"],
                       stdout=subprocess.DEVNULL, check=True)
        password_file.unlink()
        pg_ctl = [binaries / "pg_ctl", "-D", data, "-w", "-s"]
        subprocess.run([*pg_ctl, "start", "-l", work / "pg.log", "-o", f"-h 127.0.0.1 -p {port}"], check=True)
        cls.addClassCleanup(subprocess.run, [*pg_ctl, "stop", "-m", "fast"], check=True)
        cls.db = psycopg.connect(host="127.0.0.1", port=port, user="tester", password=password,
                                 dbname="postgres", autocommit=True, row_factory=dict_row)
        cls.addClassCleanup(cls.db.close)
        cls.db.execute("CREATE DATABASE parse_test")
        for file in ("schema.sql", "seed.sql"):
            cls.db.execute((ROOT / "sql" / file).read_text(encoding="utf-8"))
        cls.initial = snapshot(cls.db)
        init_postgres(cls.db)

        parse_port = free_port()
        secret = secrets.token_hex(24)
        env = dict(os.environ, EDUFLOW_PARSE_PORT=str(parse_port), EDUFLOW_TEST_KEY=secret,
                   EDUFLOW_PARSE_DB=f"postgresql://tester:{password}@127.0.0.1:{port}/parse_test")
        with (work / "server.log").open("w") as log:
            node = subprocess.Popen(["node", ROOT / "tests/parse.cjs"], cwd=work, env=env, stdout=log)
        cls.addClassCleanup(node.wait, timeout=10)
        cls.addClassCleanup(node.terminate)
        for _ in range(300):
            if node.poll() is not None:
                raise RuntimeError("Local Parse Server exited")
            if "ready" in (work / "server.log").read_text(encoding="utf-8"):
                break
            time.sleep(0.1)
        else:
            raise TimeoutError("Local Parse Server did not start")

        override = patch("back4app.client.BASE_URL", f"http://127.0.0.1:{parse_port}")
        override.start()
        cls.addClassCleanup(override.stop)
        cls.api = ParseClient("eduflow-test", secret)
        cls.created = sync_back4app(cls.db, cls.api)
        cls.objects = {name: read_objects(cls.api, name) for name, fields in CLASSES.values()}

    def assert_report(self, operation, **options):
        inputs = dict(course_id=1, student_id=1, assignment_id=1, threshold=2, as_of="2026-03-01T00:00:00.000Z")
        inputs.update(options)
        args = {key: inputs[key] for key in OPERATIONS[operation]}
        rows = postgres_query(self.db, operation, args)
        self.assertEqual(rows, self.api.call(operation, args))
        return rows

    def test_seed_and_reimport(self):
        self.assertEqual(sum(r["created"] for r in self.created.values()), 1438)
        init_postgres(self.db)
        self.assertEqual(snapshot(self.db), self.initial)
        counts = sync_back4app(self.db, self.api)
        self.assertTrue(all(r["created"] == 0 for r in counts.values()))
        self.assertEqual(sync_back4app(self.db, self.api, verify_only=True),
                         json.loads((ROOT / "docs/verification.json").read_text()))
        for name, original in self.objects.items():
            self.assertEqual(read_objects(self.api, name), original)

    def test_reports(self):
        expected = json.loads((ROOT / "docs/results.json").read_text(encoding="utf-8"))
        for name in OPERATIONS:
            with self.subTest(operation=name):
                self.assertEqual(self.assert_report(name), expected[name]["postgres"])

    def test_pgadmin_demo(self):
        source = (ROOT / "sql/pgadmin_demo.sql").read_text(encoding="utf-8")
        statements = "\n".join(line for line in source.splitlines() if not line.startswith("--"))
        with self.db.transaction(force_rollback=True):
            self.db.execute("SET TRANSACTION READ ONLY")
            commands = [s for s in statements.split(";") if s.strip()]
            self.assertEqual(len(commands), 7)
            for command in commands[:2]:
                self.db.execute(command)
            for operation, query in zip(("history", "progress", "queue", "overdue"), commands[2:6]):
                rows = self.db.execute(query).fetchall()
                self.assertEqual(json.loads(json.dumps(rows, default=utc_text)), self.assert_report(operation))
            self.db.execute(commands[-1])

    def test_migration_rejects_bad_legacy_data(self):
        source = (ROOT / "sql/migrations/001_integrity.sql").read_text(encoding="utf-8")
        with self.db.transaction(force_rollback=True):
            self.db.execute("ALTER TABLE review DISABLE TRIGGER validate_review")
            self.db.execute("UPDATE review SET instructor_id=2 WHERE id=1")
            with self.assertRaises(psycopg.errors.CheckViolation), self.db.transaction():
                self.db.execute(source)
        self.assertEqual(snapshot(self.db), self.initial)

    def test_missing_and_empty(self):
        self.assertEqual(self.assert_report("progress", course_id=999), [])
        self.assertEqual(self.assert_report("progress", student_id=999), [])
        self.assertEqual(self.assert_report("history", student_id=999), [])
        self.assertEqual(self.assert_report("history", assignment_id=999), [])
        self.assertEqual(self.assert_report("overdue", course_id=999), [])
        self.assertEqual(self.assert_report("queue", course_id=999), [])
        self.assertEqual(self.assert_report("history", assignment_id=5), [])
        self.assertEqual([r["percent"] for r in self.assert_report("progress", student_id=15)], [0, 0, 0])

    def test_attempts(self):
        self.assertEqual([r["decision"] for r in self.assert_report("history")], ["revise", "accepted"])
        self.assertIsNone(self.assert_report("history", student_id=5)[0]["reviewed_at"])
        self.assertEqual([r["submission_id"] for r in self.assert_report("queue")], [5, 10, 164, 242, 243, 244])

    def test_cutoff(self):
        self.assertEqual(self.assert_report("overdue", threshold=0, as_of="2026-02-05T18:00:00.000Z"), [])
        late = self.assert_report("overdue", threshold=0, as_of="2026-02-05T18:00:00.001Z")
        self.assertEqual([row["student_id"] for row in late], [15, 16])

    def test_submission_at_cutoff(self):
        original = self.objects["EduSubmission"][5]
        path = "/classes/EduSubmission/" + original["objectId"]
        moment = "2026-02-05T19:00:00.000Z"
        with self.db.transaction(force_rollback=True):
            try:
                self.db.execute("UPDATE submission SET submitted_at = %s WHERE id = 5", (moment,))
                self.api.request("PUT", path, {"submittedAt": {"__type": "Date", "iso": moment}})
                for cutoff, expected in [("2026-02-05T18:59:59.999Z", [5, 15, 16]), (moment, [15, 16])]:
                    rows = self.assert_report("overdue", threshold=0, as_of=cutoff)
                    self.assertEqual([r["student_id"] for r in rows], expected)
            finally:
                self.api.request("PUT", path, {"submittedAt": original["submittedAt"]})
                self.objects["EduSubmission"] = read_objects(self.api, "EduSubmission")

    def test_late_enrollment(self):
        original = self.objects["EduEnrollment"][15]
        path = "/classes/EduEnrollment/" + original["objectId"]
        with self.db.transaction(force_rollback=True):
            try:
                for date, missed in [("2026-02-06T18:00:00.000Z", 3), ("2026-02-06T18:00:00.001Z", 2)]:
                    self.db.execute("UPDATE enrollment SET enrolled_at = %s WHERE id = 15", (date,))
                    self.api.request("PUT", path, {"enrolledAt": {"__type": "Date", "iso": date}})
                    rows = self.assert_report("overdue", threshold=0)
                    self.assertEqual(next(r["missing_count"] for r in rows if r["student_id"] == 15), missed)
            finally:
                self.api.request("PUT", path, {"enrolledAt": original["enrolledAt"]})
                self.objects["EduEnrollment"] = read_objects(self.api, "EduEnrollment")

    def test_sql_rejections(self):
        invalid = [
            "INSERT INTO submission VALUES (500,1,6,1,now(),'x')",
            "INSERT INTO lesson_progress VALUES (500,1,2,20,now())",
            "INSERT INTO review VALUES (500,5,2,now(),'revise',NULL,'x')",
            "INSERT INTO review VALUES (500,5,1,'2025-01-01','revise',NULL,'x')",
            "INSERT INTO submission VALUES (500,2,1,2,now(),'x')",
            "INSERT INTO submission VALUES (500,5,1,2,now(),'x')",
            "INSERT INTO submission VALUES (500,5,1,3,now(),'x')",
            "INSERT INTO submission VALUES (500,15,1,2,now(),'x')",
            "UPDATE submission SET submitted_at='2026-02-04 18:01+00' WHERE id=161",
            "UPDATE submission SET submitted_at=now() WHERE id=1",
            "UPDATE submission SET assignment_id=6 WHERE id=5",
            "UPDATE submission SET attempt=3 WHERE id=161",
            "UPDATE submission SET attempt=0 WHERE id=1",
            "UPDATE lesson_progress SET lesson_id=2 WHERE id=1",
            "UPDATE lesson_progress SET percent=-1 WHERE id=1",
            "UPDATE lesson_progress SET percent=101 WHERE id=1",
            "UPDATE review SET instructor_id=2 WHERE id=1",
            "UPDATE review SET reviewed_at='2025-01-01' WHERE id=1",
            "UPDATE review SET reviewed_at=now() WHERE id=1",
            "UPDATE review SET decision='accepted',score=80 WHERE id=1",
            "UPDATE review SET score=101 WHERE id=161",
            "UPDATE review SET score=0 WHERE id=1",
            "UPDATE review SET score=NULL WHERE id=161",
            "UPDATE course SET instructor_id=2 WHERE id=1",
            "UPDATE module SET course_id=100,position=10 WHERE id=1",
            "UPDATE assignment SET lesson_id=2 WHERE id=1",
            "UPDATE lesson SET module_id=2,position=10 WHERE id=1",
            "UPDATE enrollment SET course_id=100 WHERE id=1",
            "DELETE FROM review WHERE id=1",
        ]
        duplicates = [
            "INSERT INTO enrollment VALUES (500,1,1,now())",
            "INSERT INTO submission VALUES (500,1,1,1,now(),'x')",
            "INSERT INTO review VALUES (500,1,1,now(),'revise',NULL,'x')",
            "INSERT INTO lesson_progress VALUES (500,1,1,100,now())",
        ]
        for query in invalid + duplicates:
            error = psycopg.errors.UniqueViolation if query in duplicates else psycopg.errors.CheckViolation
            with self.subTest(query=query), self.assertRaises(error), self.db.transaction(force_rollback=True):
                self.db.execute(query)
        self.assertEqual(snapshot(self.db), self.initial)

    def test_valid_boundaries(self):
        with self.db.transaction(force_rollback=True):
            self.db.execute("UPDATE lesson_progress SET percent=0 WHERE id=1")
            self.db.execute("UPDATE lesson_progress SET percent=100 WHERE id=1")
            self.db.execute("UPDATE review SET score=0 WHERE id=161")
            self.db.execute("UPDATE review SET score=100 WHERE id=161")
            self.db.execute("INSERT INTO review VALUES (500,5,1,'2026-02-04 18:00+00','revise',NULL,'ok')")
            self.db.execute("INSERT INTO submission VALUES (500,5,1,2,'2026-02-04 18:00+00','x')")

    def test_duplicate_import_lock(self):
        with psycopg.connect(self.db.info.dsn, password=self.db.info.password) as other:
            other.execute("SELECT pg_advisory_xact_lock(55432, 2)")
            with self.assertRaisesRegex(RuntimeError, "Another EduFlow import"):
                sync_back4app(self.db, self.api)

    def test_cloud_inserts(self):
        for enrollment, attempt in [(2, 2), (5, 2), (15, 3), (1, 1)]:
            body = {
                "sourceId": 501, "attempt": attempt, "answer": "test",
                "submittedAt": {"__type": "Date", "iso": "2026-03-01T10:00:00.000Z"},
                "assignment": self.objects["EduSubmission"][1]["assignment"],
                "enrollment": {"__type": "Pointer", "className": "EduEnrollment",
                               "objectId": self.objects["EduEnrollment"][enrollment]["objectId"]},
            }
            with self.subTest(enrollment=enrollment), self.assertRaises(ParseError) as error:
                self.api.request("POST", "/classes/EduSubmission", body)
            self.assertEqual(error.exception.code, 142)

    def test_cloud_rejections(self):
        def pointer(name, key):
            return {"__type": "Pointer", "className": name, "objectId": self.objects[name][key]["objectId"]}

        changes = [
            ("EduSubmission", 58, {"attempt": 2, "submittedAt": {"__type": "Date", "iso": "2026-04-01T00:00:00.000Z"}}),
            ("EduSubmission", 5, {"assignment": pointer("EduAssignment", 6)}),
            ("EduSubmission", 161, {"attempt": 3}),
            ("EduSubmission", 161, {"submittedAt": {"__type": "Date", "iso": "2026-02-04T20:00:00.000Z"}}),
            ("EduReview", 1, {"instructor": pointer("EduInstructor", 2)}),
            ("EduReview", 1, {"reviewedAt": {"__type": "Date", "iso": "2025-01-01T00:00:00.000Z"}}),
            ("EduReview", 1, {"decision": "accepted", "score": 88}),
            ("EduReview", 161, {"score": 101}),
            ("EduLessonProgress", 1, {"lesson": pointer("EduLesson", 2)}),
            ("EduLessonProgress", 1, {"percent": -1}),
            ("EduStudent", 1, {"sourceId": 2}),
            ("EduCourse", 1, {"instructor": pointer("EduInstructor", 2)}),
            ("EduLesson", 1, {"module": pointer("EduModule", 2), "position": 10}),
            ("EduModule", 1, {"course": pointer("EduCourse", 100), "position": 10}),
            ("EduAssignment", 1, {"lesson": pointer("EduLesson", 2)}),
            ("EduEnrollment", 1, {"course": pointer("EduCourse", 100)}),
        ]
        for name, key, change in changes:
            path = f"/classes/{name}/" + self.objects[name][key]["objectId"]
            with self.subTest(change=change):
                with self.assertRaises(ParseError) as error:
                    self.api.request("PUT", path, change)
                expected = 102 if change.get("percent") == -1 else 142
                self.assertEqual(error.exception.code, expected, str(error.exception))
        sync_back4app(self.db, self.api, verify_only=True)

    def test_cloud_delete(self):
        for name in ("EduReview", "EduCourse", "EduSubmission"):
            path = f"/classes/{name}/" + self.objects[name][1]["objectId"]
            with self.subTest(name=name), self.assertRaises(ParseError) as error:
                self.api.request("DELETE", path)
            self.assertEqual(error.exception.code, 142)
        sync_back4app(self.db, self.api, verify_only=True)
