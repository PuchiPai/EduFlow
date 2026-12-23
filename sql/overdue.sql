SELECT s.id AS student_id, s.name AS student_name, count(*)::int AS missing_count
FROM enrollment AS e
JOIN student AS s ON s.id = e.student_id
JOIN module AS m ON m.course_id = e.course_id
JOIN lesson AS l ON l.module_id = m.id
JOIN assignment AS a ON a.lesson_id = l.id
WHERE e.course_id = %(course_id)s
  AND e.enrolled_at <= a.due_at AND a.due_at < %(as_of)s
  AND NOT EXISTS (
    SELECT 1 FROM submission AS sub
    WHERE sub.enrollment_id = e.id AND sub.assignment_id = a.id
      AND sub.submitted_at <= %(as_of)s
  )
GROUP BY s.id
HAVING count(*) > %(threshold)s
ORDER BY missing_count DESC, student_id;
