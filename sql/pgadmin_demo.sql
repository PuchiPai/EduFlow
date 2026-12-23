-- EduFlow / pgAdmin 4   |   PostgreSQL 17

-- Run the SET statements first. Select one report and press F5.

-- To inspect its plan, also select the preceding EXPLAIN line after removing '-- '.

SET search_path TO eduflow;
SET TIME ZONE 'UTC';

-- history / Student 1, assignment 1: revision and acceptance
-- EXPLAIN (ANALYZE, BUFFERS)
SELECT sub.id AS submission_id, sub.attempt, sub.submitted_at,
       r.reviewed_at, r.decision, r.score, r.feedback
FROM assignment AS a
JOIN lesson AS l ON l.id = a.lesson_id
JOIN module AS m ON m.id = l.module_id
JOIN enrollment AS e ON e.course_id = m.course_id
JOIN submission AS sub ON sub.enrollment_id = e.id AND sub.assignment_id = a.id
LEFT JOIN review AS r ON r.submission_id = sub.id
WHERE a.id = 1 AND e.student_id = 1
ORDER BY sub.attempt;

-- progress / Course 1, student 1. Try student 15 for zero progress.
-- EXPLAIN (ANALYZE, BUFFERS)
SELECT m.id AS module_id, m.title AS module_title,
       count(l.id)::int AS lesson_count,
       count(*) FILTER (WHERE p.percent = 100)::int AS completed_count,
       CASE WHEN count(l.id) = 0 THEN 0
            ELSE (sum(coalesce(p.percent, 0)) / count(l.id))::int END AS percent
FROM enrollment AS e
JOIN module AS m ON m.course_id = e.course_id
LEFT JOIN lesson AS l ON l.module_id = m.id
LEFT JOIN lesson_progress AS p ON p.lesson_id = l.id AND p.enrollment_id = e.id
WHERE e.course_id = 1 AND e.student_id = 1
GROUP BY m.id
ORDER BY m.position, m.id;

-- queue / Last unreviewed attempts for course 1
-- EXPLAIN (ANALYZE, BUFFERS)
WITH latest AS (
    SELECT DISTINCT ON (sub.enrollment_id, sub.assignment_id)
           sub.id, sub.enrollment_id, sub.assignment_id, sub.attempt, sub.submitted_at
    FROM enrollment AS e
    JOIN submission AS sub ON sub.enrollment_id = e.id
    WHERE e.course_id = 1
    ORDER BY sub.enrollment_id, sub.assignment_id, sub.attempt DESC
)
SELECT latest.id AS submission_id, s.id AS student_id, s.name AS student_name,
       a.id AS assignment_id, a.title AS assignment_title, latest.attempt,
       latest.submitted_at
FROM latest
JOIN enrollment AS e ON e.id = latest.enrollment_id
JOIN student AS s ON s.id = e.student_id
JOIN assignment AS a ON a.id = latest.assignment_id
LEFT JOIN review AS r ON r.submission_id = latest.id
WHERE r.id IS NULL
ORDER BY latest.submitted_at, latest.id;

-- overdue / Enrolled by the deadline, more than two missing assignments
-- EXPLAIN (ANALYZE, BUFFERS)
SELECT s.id AS student_id, s.name AS student_name, count(*)::int AS missing_count
FROM enrollment AS e
JOIN student AS s ON s.id = e.student_id
JOIN module AS m ON m.course_id = e.course_id
JOIN lesson AS l ON l.module_id = m.id
JOIN assignment AS a ON a.lesson_id = l.id
WHERE e.course_id = 1
  AND e.enrolled_at <= a.due_at AND a.due_at < TIMESTAMPTZ '2026-03-01 00:00:00+00'
  AND NOT EXISTS (
    SELECT 1 FROM submission AS sub
    WHERE sub.enrollment_id = e.id AND sub.assignment_id = a.id
      AND sub.submitted_at <= TIMESTAMPTZ '2026-03-01 00:00:00+00'
  )
GROUP BY s.id
HAVING count(*) > 2
ORDER BY missing_count DESC, student_id;

-- Read-only integrity check. No exception means all cross-table rules hold.
SELECT eduflow.check_coursework();
