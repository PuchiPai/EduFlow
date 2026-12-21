-- Reserved IDs are deterministic. Initialize a dedicated EduFlow database.
SET search_path TO eduflow;
SET TIME ZONE 'UTC';

INSERT INTO instructor
SELECT n, (ARRAY['Anna', 'Ivan', 'Olga', 'Pavel', 'Maria'])[1 + (n - 1) % 5]
    || ' ' || (ARRAY['Smirnov', 'Volkov', 'Sokolov', 'Lebedev'])[1 + (n - 1) / 5 % 4],
    format('teacher%s@example.test', n)
FROM generate_series(1, 100) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO student
SELECT n, (ARRAY['Daria', 'Alex', 'Sofia', 'Maxim', 'Alina', 'Nikita'])[1 + (n - 1) % 6]
    || ' ' || (ARRAY['Kuznetsov', 'Orlov', 'Popov', 'Kozlov'])[1 + (n - 1) / 6 % 4],
    format('student%s@example.test', n)
FROM generate_series(1, 120) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO course
SELECT n, 1 + (n - 1) % 100,
    CASE WHEN n = 1 THEN 'SQL and relational design' ELSE
        (ARRAY['Python', 'Data analysis', 'Statistics', 'Web development', 'Algorithms',
               'UX research', 'Project management', 'Linux', 'Testing', 'Networking'])[1 + (n - 1) % 10]
        || ' — cohort ' || (1 + (n - 1) / 10) END
FROM generate_series(1, 100) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO module
SELECT n,
    CASE WHEN n <= 100 THEN n WHEN n <= 102 THEN 1 ELSE n - 101 END,
    CASE WHEN n <= 100 THEN 1 WHEN n <= 102 THEN n - 99 ELSE 2 END,
    CASE n WHEN 1 THEN 'Relational model' WHEN 101 THEN 'Joins and aggregation'
           WHEN 102 THEN 'Transactions and indexing'
           ELSE CASE WHEN n <= 100 THEN 'Foundations' ELSE 'Applied practice' END END
FROM generate_series(1, 140) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO lesson
SELECT n,
    CASE WHEN n <= 140 THEN n WHEN n <= 146 THEN (ARRAY[1, 1, 101, 101, 102, 102])[n - 140]
         ELSE n - 145 END,
    CASE WHEN n <= 140 THEN 1 WHEN n <= 146 THEN 2 + (n - 141) % 2 ELSE 2 END,
    CASE n WHEN 1 THEN 'Keys and relations' WHEN 101 THEN 'Join types'
           WHEN 102 THEN 'Isolation levels' WHEN 141 THEN 'Normal forms'
           WHEN 142 THEN 'Design quiz' WHEN 143 THEN 'Grouping rows'
           WHEN 144 THEN 'Aggregate query clinic' WHEN 145 THEN 'Index plans'
           WHEN 146 THEN 'Transaction quiz'
           ELSE CASE WHEN n <= 140 THEN 'Core concepts' ELSE 'Practice exercise' END END,
    CASE WHEN n IN (142, 146) THEN 'quiz'
         ELSE (ARRAY['video', 'text', 'quiz'])[1 + (n - 1) % 3] END
FROM generate_series(1, 180) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO assignment
SELECT n,
    CASE n WHEN 1 THEN 1 WHEN 2 THEN 141 WHEN 3 THEN 101 WHEN 4 THEN 143
           WHEN 5 THEN 145 ELSE 2 + (n - 6) % 99 END,
    CASE n WHEN 1 THEN 'Design a schema' WHEN 2 THEN 'Normalize to 3NF'
           WHEN 3 THEN 'Write three joins' WHEN 4 THEN 'Aggregate enrollment'
           WHEN 5 THEN 'Compare index plans' ELSE 'Practice task ' || n END,
    CASE WHEN n = 5 THEN '2026-03-10 18:00+00'::timestamptz
         ELSE '2026-02-05 18:00+00'::timestamptz + (n - 1) % 20 * interval '1 day' END
FROM generate_series(1, 120) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO enrollment
SELECT n, CASE WHEN n <= 16 THEN 1 ELSE 2 + (n - 17) % 99 END,
    1 + (n - 1) % 120, '2026-02-01 09:00+00'::timestamptz
FROM generate_series(1, 180) AS s(n) ON CONFLICT (id) DO NOTHING;

INSERT INTO submission
SELECT e.id, e.id, a.id, 1, a.due_at - interval '1 day', 'Draft solution and rationale'
FROM enrollment AS e
JOIN assignment AS a ON a.id = CASE WHEN e.id <= 16 THEN 1 ELSE 6 + (e.id - 17) % 99 END
WHERE e.id BETWEEN 1 AND 160 AND e.id NOT IN (15, 16)
ON CONFLICT (id) DO NOTHING;

INSERT INTO review
SELECT s.id, s.id, c.instructor_id, s.submitted_at + interval '4 hours',
    CASE WHEN s.id % 3 = 1 THEN 'revise' ELSE 'accepted' END,
    CASE WHEN s.id % 3 <> 1 THEN 75 + s.id % 26 END,
    CASE WHEN s.id % 3 = 1 THEN 'Explain the assumptions and correct the edge case.'
         ELSE 'The solution meets the rubric.' END
FROM submission AS s
JOIN enrollment AS e ON e.id = s.enrollment_id
JOIN course AS c ON c.id = e.course_id
WHERE s.id <= 160 AND s.id % 5 <> 0 ON CONFLICT (id) DO NOTHING;

INSERT INTO submission
SELECT s.id + 160, s.enrollment_id, s.assignment_id, 2,
    r.reviewed_at + interval '1 day', 'Revised solution with a worked example'
FROM review AS r
JOIN submission AS s ON s.id = r.submission_id
WHERE r.id <= 55 AND r.decision = 'revise' ON CONFLICT (id) DO NOTHING;

INSERT INTO review
SELECT s.id, s.id, c.instructor_id, s.submitted_at + interval '2 hours',
    'accepted', 90 + s.id % 11, 'The revision resolves the earlier comments.'
FROM submission AS s
JOIN enrollment AS e ON e.id = s.enrollment_id
JOIN course AS c ON c.id = e.course_id
WHERE s.attempt = 2 AND s.id % 2 = 1 ON CONFLICT (id) DO NOTHING;

INSERT INTO submission
SELECT 240 + n, 1, a.id, 1, a.due_at - interval '4 hours', 'Solution with examples'
FROM generate_series(2, 4) AS s(n)
JOIN assignment AS a ON a.id = n
ON CONFLICT (id) DO NOTHING;

INSERT INTO lesson_progress
SELECT id, id, course_id, CASE WHEN id % 4 = 0 THEN 50 ELSE 100 END,
    '2026-02-08 12:00+00'::timestamptz
FROM enrollment WHERE id <= 180 AND id NOT IN (15, 16)
ON CONFLICT (id) DO NOTHING;

INSERT INTO lesson_progress
SELECT 180 + n, (ARRAY[1, 1, 1, 2, 2, 2, 3, 3, 4, 4])[n],
    (ARRAY[141, 101, 143, 141, 101, 102, 141, 142, 101, 143])[n],
    (ARRAY[100, 100, 40, 100, 60, 10, 100, 100, 100, 25])[n],
    '2026-02-12 12:00+00'::timestamptz
FROM generate_series(1, 10) AS s(n) ON CONFLICT (id) DO NOTHING;
