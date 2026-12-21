from datetime import timezone
import json

from psycopg import sql


# Table order ensures each pointer's target has already been imported.
CLASSES = {
    "instructor": ("EduInstructor", {"name": "String", "email": "String"}),
    "student": ("EduStudent", {"name": "String", "email": "String"}),
    "course": ("EduCourse", {"instructor": "instructor", "title": "String"}),
    "module": ("EduModule", {"course": "course", "position": "Number", "title": "String"}),
    "lesson": ("EduLesson", {"module": "module", "position": "Number", "title": "String", "kind": "String"}),
    "assignment": ("EduAssignment", {"lesson": "lesson", "title": "String", "dueAt": "Date"}),
    "enrollment": ("EduEnrollment", {"course": "course", "student": "student", "enrolledAt": "Date"}),
    "submission": ("EduSubmission", {
        "enrollment": "enrollment", "assignment": "assignment", "attempt": "Number",
        "submittedAt": "Date", "answer": "String",
    }),
    "review": ("EduReview", {
        "submission": "submission", "instructor": "instructor", "reviewedAt": "Date",
        "decision": "String", "score": "Number", "feedback": "String",
    }),
    "lesson_progress": ("EduLessonProgress", {
        "enrollment": "enrollment", "lesson": "lesson", "percent": "Number", "recordedAt": "Date",
    }),
}
PRIVATE = {name: {} for name in ("find", "count", "get", "create", "update", "delete", "addField")}
DATE_COLUMNS = {
    "dueAt": "due_at", "enrolledAt": "enrolled_at", "submittedAt": "submitted_at",
    "reviewedAt": "reviewed_at", "recordedAt": "recorded_at",
}


def schema_fields(fields):
    return {
        "sourceId": {"type": "Number"},
        **{
            field: {"type": "Pointer", "targetClass": CLASSES[kind][0]}
            if kind in CLASSES else {"type": kind}
            for field, kind in fields.items()
        },
    }


def read_objects(client, class_name):
    objects = {}
    cursor = ""
    while True:
        page = client.request(
            "GET", f"/classes/{class_name}", order="objectId", limit=100,
            where=json.dumps({"objectId": {"$gt": cursor}}) if cursor else "{}",
        )["results"]
        for item in page:
            source_id = item.get("sourceId")
            if type(source_id) is not int or source_id <= 0 or source_id in objects:
                raise RuntimeError(f"Invalid or duplicate sourceId in {class_name}")
            objects[source_id] = item
        if len(page) < 100:
            return objects
        cursor = page[-1]["objectId"]


def encode_row(row, fields, imported):
    payload = {"sourceId": row["id"]}
    for field, kind in fields.items():
        if kind in CLASSES:
            payload[field] = {
                "__type": "Pointer", "className": CLASSES[kind][0],
                "objectId": imported[kind][row[f"{field}_id"]],
            }
        elif kind == "Date":
            instant = row[DATE_COLUMNS[field]].astimezone(timezone.utc)
            if instant.microsecond % 1000:
                raise RuntimeError(f"{field} for sourceId={row['id']} exceeds Parse date precision")
            payload[field] = {"__type": "Date", "iso": instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")}
        elif row[field] is not None:
            payload[field] = row[field]
    return payload


def sync_back4app(connection, client, *, verify_only=False):
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = {
            table: connection.execute(sql.SQL("SELECT * FROM {} ORDER BY id").format(sql.Identifier(table))).fetchall()
            for table in CLASSES
        }

    schemas = {schema["className"]: schema for schema in client.request("GET", "/schemas")["results"]}
    for class_name, fields in CLASSES.values():
        if class_name not in schemas:
            if verify_only:
                raise RuntimeError(f"Missing class {class_name}")
            continue
        existing = schemas[class_name]
        for field, options in schema_fields(fields).items():
            saved = existing["fields"].get(field, {})
            if any(saved.get(key) != value for key, value in options.items()):
                raise RuntimeError(f"Schema mismatch in {class_name}.{field}")
        if any(existing.get("classLevelPermissions", {}).get(action) != {} for action in PRIVATE):
            raise RuntimeError(f"Class {class_name} must allow only master key access for this demo")

    imported = {}
    counts = {}
    for table, (class_name, fields) in CLASSES.items():
        if class_name not in schemas:
            client.request("POST", f"/schemas/{class_name}", {
                "className": class_name, "fields": schema_fields(fields), "classLevelPermissions": PRIVATE,
            })
        existing = read_objects(client, class_name)
        expected = {row["id"]: encode_row(row, fields, imported) for row in snapshot[table]}
        if existing.keys() - expected.keys():
            raise RuntimeError(f"Extra objects in {class_name}; use a dedicated EduFlow app")
        for source_id, saved in existing.items():
            if any(saved.get(field) != expected[source_id].get(field) for field in ("sourceId", *fields)):
                raise RuntimeError(f"Data mismatch in {class_name} for sourceId={source_id}")

        pending = [row for source_id, row in expected.items() if source_id not in existing]
        if verify_only:
            if pending:
                raise RuntimeError(f"Missing {len(pending)} objects in {class_name}")
            pointers = sum(kind in CLASSES for kind in fields.values()) * len(existing)
            counts[class_name] = {"rows": len(existing), "pointers": pointers}
            imported[table] = {key: obj["objectId"] for key, obj in existing.items()}
            continue
        object_ids = {source_id: row["objectId"] for source_id, row in existing.items()}
        for offset in range(0, len(pending), 50):
            batch = pending[offset:offset + 50]
            replies = client.request("POST", "/batch", {"requests": [
                {"method": "POST", "path": f"/classes/{class_name}", "body": row} for row in batch
            ]})
            if len(replies) != len(batch):
                raise RuntimeError(f"Incomplete batch response for {class_name}")
            for row, reply in zip(batch, replies, strict=True):
                if "success" not in reply:
                    raise RuntimeError(f"Import failed for {class_name} sourceId={row['sourceId']}: {reply}")
                object_ids[row["sourceId"]] = reply["success"]["objectId"]
        imported[table] = object_ids
        counts[class_name] = {"rows": len(object_ids), "created": len(pending)}
    return counts
