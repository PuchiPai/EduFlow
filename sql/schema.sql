CREATE SCHEMA IF NOT EXISTS eduflow;
SET search_path TO eduflow;

CREATE TABLE IF NOT EXISTS instructor (
    id integer PRIMARY KEY CHECK (id > 0),
    name text NOT NULL,
    email text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS student (
    id integer PRIMARY KEY CHECK (id > 0),
    name text NOT NULL,
    email text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS course (
    id integer PRIMARY KEY CHECK (id > 0),
    instructor_id integer NOT NULL REFERENCES instructor,
    title text NOT NULL
);
CREATE TABLE IF NOT EXISTS module (
    id integer PRIMARY KEY CHECK (id > 0),
    course_id integer NOT NULL REFERENCES course,
    position integer NOT NULL CHECK (position > 0),
    title text NOT NULL,
    UNIQUE (course_id, position)
);
CREATE TABLE IF NOT EXISTS lesson (
    id integer PRIMARY KEY CHECK (id > 0),
    module_id integer NOT NULL REFERENCES module,
    position integer NOT NULL CHECK (position > 0),
    title text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('video', 'text', 'quiz')),
    UNIQUE (module_id, position)
);
CREATE TABLE IF NOT EXISTS assignment (
    id integer PRIMARY KEY CHECK (id > 0),
    lesson_id integer NOT NULL REFERENCES lesson,
    title text NOT NULL,
    due_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollment (
    id integer PRIMARY KEY CHECK (id > 0),
    course_id integer NOT NULL REFERENCES course,
    student_id integer NOT NULL REFERENCES student,
    enrolled_at timestamptz NOT NULL,
    UNIQUE (course_id, student_id)
);
CREATE TABLE IF NOT EXISTS submission (
    id integer PRIMARY KEY CHECK (id > 0),
    enrollment_id integer NOT NULL REFERENCES enrollment,
    assignment_id integer NOT NULL REFERENCES assignment,
    attempt integer NOT NULL CHECK (attempt > 0),
    submitted_at timestamptz NOT NULL,
    answer text NOT NULL,
    UNIQUE (enrollment_id, assignment_id, attempt)
);
CREATE TABLE IF NOT EXISTS review (
    id integer PRIMARY KEY CHECK (id > 0),
    submission_id integer NOT NULL UNIQUE REFERENCES submission,
    instructor_id integer NOT NULL REFERENCES instructor,
    reviewed_at timestamptz NOT NULL,
    decision text NOT NULL CHECK (decision IN ('revise', 'accepted')),
    score integer,
    feedback text NOT NULL CHECK (length(trim(feedback)) > 0),
    CHECK ((decision = 'revise' AND score IS NULL) OR
           (decision = 'accepted' AND score IS NOT NULL AND score BETWEEN 0 AND 100))
);
CREATE TABLE IF NOT EXISTS lesson_progress (
    id integer PRIMARY KEY CHECK (id > 0),
    enrollment_id integer NOT NULL REFERENCES enrollment,
    lesson_id integer NOT NULL REFERENCES lesson,
    percent integer NOT NULL CHECK (percent BETWEEN 0 AND 100),
    recorded_at timestamptz NOT NULL,
    UNIQUE (enrollment_id, lesson_id)
);

CREATE INDEX IF NOT EXISTS course_instructor_idx ON course (instructor_id);
CREATE INDEX IF NOT EXISTS assignment_lesson_idx ON assignment (lesson_id, due_at);
CREATE INDEX IF NOT EXISTS enrollment_student_idx ON enrollment (student_id);
CREATE INDEX IF NOT EXISTS submission_assignment_idx ON submission (assignment_id);
CREATE INDEX IF NOT EXISTS review_instructor_idx ON review (instructor_id);
CREATE INDEX IF NOT EXISTS progress_lesson_idx ON lesson_progress (lesson_id);
