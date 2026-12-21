WITH latest AS (
    SELECT DISTINCT ON (sub.enrollment_id, sub.assignment_id)
           sub.id, sub.enrollment_id, sub.assignment_id, sub.attempt, sub.submitted_at
    FROM enrollment AS e
    JOIN submission AS sub ON sub.enrollment_id = e.id
    WHERE e.course_id = %(course_id)s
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
