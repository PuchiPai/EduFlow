SELECT sub.id AS submission_id, sub.attempt, sub.submitted_at,
       r.reviewed_at, r.decision, r.score, r.feedback
FROM assignment AS a
JOIN lesson AS l ON l.id = a.lesson_id
JOIN module AS m ON m.id = l.module_id
JOIN enrollment AS e ON e.course_id = m.course_id
JOIN submission AS sub ON sub.enrollment_id = e.id AND sub.assignment_id = a.id
LEFT JOIN review AS r ON r.submission_id = sub.id
WHERE a.id = %(assignment_id)s AND e.student_id = %(student_id)s
ORDER BY sub.attempt;
