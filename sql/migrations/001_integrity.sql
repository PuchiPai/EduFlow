-- Run in one transaction (psql -1). All names are resolved in the project schema.
SET LOCAL search_path = eduflow;

-- Installation and the initial audit must see the same data.
LOCK TABLE course, module, lesson, assignment, enrollment, submission, review, lesson_progress
    IN SHARE ROW EXCLUSIVE MODE;

CREATE OR REPLACE FUNCTION eduflow.check_coursework() RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, eduflow AS $$
DECLARE
    bad_id integer;
BEGIN
    SELECT s.id INTO bad_id
    FROM submission s
    JOIN enrollment e ON e.id = s.enrollment_id
    JOIN assignment a ON a.id = s.assignment_id
    JOIN lesson l ON l.id = a.lesson_id
    JOIN module m ON m.id = l.module_id
    WHERE e.course_id <> m.course_id;
    IF FOUND THEN
        RAISE EXCEPTION 'Submission %: assignment outside enrolled course', bad_id
            USING ERRCODE = '23514';
    END IF;

    SELECT p.id INTO bad_id
    FROM lesson_progress p
    JOIN enrollment e ON e.id = p.enrollment_id
    JOIN lesson l ON l.id = p.lesson_id
    JOIN module m ON m.id = l.module_id
    WHERE e.course_id <> m.course_id;
    IF FOUND THEN
        RAISE EXCEPTION 'Progress %: lesson outside enrolled course', bad_id
            USING ERRCODE = '23514';
    END IF;

    SELECT r.id INTO bad_id
    FROM review r
    JOIN submission s ON s.id = r.submission_id
    JOIN enrollment e ON e.id = s.enrollment_id
    JOIN course c ON c.id = e.course_id
    WHERE r.instructor_id <> c.instructor_id OR r.reviewed_at < s.submitted_at;
    IF FOUND THEN
        RAISE EXCEPTION 'Review %: wrong instructor or review before submission', bad_id
            USING ERRCODE = '23514';
    END IF;

    -- The existing UNIQUE constraint makes the predecessor unambiguous.
    SELECT s.id INTO bad_id
    FROM submission s
    LEFT JOIN submission prev ON prev.enrollment_id = s.enrollment_id
        AND prev.assignment_id = s.assignment_id AND prev.attempt = s.attempt - 1
    LEFT JOIN review r ON r.submission_id = prev.id
    WHERE s.attempt > 1 AND (r.decision IS DISTINCT FROM 'revise'
                             OR r.reviewed_at > s.submitted_at);
    IF FOUND THEN
        RAISE EXCEPTION 'Submission %: missing previous attempt or timely revision request', bad_id
            USING ERRCODE = '23514';
    END IF;
END;
$$;

SELECT eduflow.check_coursework();

CREATE OR REPLACE FUNCTION eduflow.validate_coursework() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, eduflow AS $$
BEGIN
    -- Serialize checks on this small dataset. At READ COMMITTED the next
    -- statement takes a fresh snapshot after a concurrent writer commits.
    PERFORM pg_advisory_xact_lock(55432, 1);
    PERFORM eduflow.check_coursework();
    RETURN NULL;
END;
$$;

-- Check the final state of a multi-row operation once, including old and new
-- chains when an UPDATE moves a submission or changes a review.
CREATE OR REPLACE TRIGGER validate_submission
AFTER INSERT OR UPDATE OR DELETE ON submission
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_review
AFTER INSERT OR UPDATE OR DELETE ON review
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_progress
AFTER INSERT OR UPDATE OF enrollment_id, lesson_id ON lesson_progress
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_enrollment_course
AFTER UPDATE OF course_id ON enrollment
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_course_instructor
AFTER UPDATE OF instructor_id ON course
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_module_course
AFTER UPDATE OF course_id ON module
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_lesson_module
AFTER UPDATE OF module_id ON lesson
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();

CREATE OR REPLACE TRIGGER validate_assignment_lesson
AFTER UPDATE OF lesson_id ON assignment
FOR EACH STATEMENT EXECUTE FUNCTION eduflow.validate_coursework();
