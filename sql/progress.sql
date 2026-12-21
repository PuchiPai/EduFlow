SELECT m.id AS module_id, m.title AS module_title,
       count(l.id)::int AS lesson_count,
       count(*) FILTER (WHERE p.percent = 100)::int AS completed_count,
       CASE WHEN count(l.id) = 0 THEN 0
            ELSE (sum(coalesce(p.percent, 0)) / count(l.id))::int END AS percent
FROM enrollment AS e
JOIN module AS m ON m.course_id = e.course_id
LEFT JOIN lesson AS l ON l.module_id = m.id
LEFT JOIN lesson_progress AS p ON p.lesson_id = l.id AND p.enrollment_id = e.id
WHERE e.course_id = %(course_id)s AND e.student_id = %(student_id)s
GROUP BY m.id
ORDER BY m.position, m.id;
