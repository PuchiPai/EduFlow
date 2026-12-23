const master = { useMasterKey: true };
const invalidQuery = 102;

function integer(params, name, minimum = 1) {
    const value = params[name];
    if (!Number.isInteger(value) || value < minimum || value > 2147483647) {
        throw new Parse.Error(invalidQuery, `Invalid ${name}`);
    }
    return value;
}

function define(name, handler) {
    Parse.Cloud.define(name, async (request) => {
        if (!request.master) {
            throw new Parse.Error(119, "EduFlow reports require the master key");
        }
        return handler(request.params);
    });
}

async function findAll(className, filter, includes = []) {
    const rows = [];
    let cursor = null;
    while (true) {
        const query = new Parse.Query(className);
        filter(query);
        for (const field of includes) {
            query.include(field);
        }
        if (cursor !== null) {
            query.greaterThan("objectId", cursor);
        }
        const batch = await query.ascending("objectId").limit(100).find(master);
        rows.push(...batch);
        if (batch.length < 100) {
            return rows;
        }
        cursor = batch[batch.length - 1].id;
    }
}

async function findRelated(className, field, parents, filter = () => {}, includes = []) {
    const rows = [];
    for (let offset = 0; offset < parents.length; offset += 100) {
        const batch = parents.slice(offset, offset + 100);
        rows.push(...await findAll(className, query => {
            query.containedIn(field, batch);
            filter(query);
        }, includes));
    }
    return rows;
}

function findBySourceId(className, id, includes = []) {
    const query = new Parse.Query(className).equalTo("sourceId", id);
    for (const field of includes) {
        query.include(field);
    }
    return query.first(master);
}

function key(row, first, second) {
    return JSON.stringify([row.get(first).id, row.get(second).id]);
}

define("overdue", async params => {
    const courseId = integer(params, "course_id");
    const threshold = integer(params, "threshold", 0);
    const date = new Date(params.as_of);
    if (typeof params.as_of !== "string" || Number.isNaN(date.getTime())) {
        throw new Parse.Error(invalidQuery, "Invalid as_of");
    }
    const course = await findBySourceId("EduCourse", courseId);
    if (!course) {
        return [];
    }
    const [modules, enrollments] = await Promise.all([
        findAll("EduModule", query => query.equalTo("course", course)),
        findAll("EduEnrollment", query => query.equalTo("course", course), ["student"]),
    ]);
    const lessons = await findRelated("EduLesson", "module", modules);
    const assignments = await findRelated("EduAssignment", "lesson", lessons, query => query.lessThan("dueAt", date));
    if (assignments.length <= threshold) {
        return [];
    }
    const submissions = await findRelated("EduSubmission", "enrollment", enrollments,
        query => query.lessThanOrEqualTo("submittedAt", date));
    const submitted = new Set(submissions.map(row => key(row, "enrollment", "assignment")));
    const result = [];
    for (const enrollment of enrollments) {
        const missing = assignments.filter(assignment =>
            enrollment.get("enrolledAt") <= assignment.get("dueAt")
            && !submitted.has(JSON.stringify([enrollment.id, assignment.id]))
        ).length;
        if (missing > threshold) {
            const student = enrollment.get("student");
            result.push({
                student_id: student.get("sourceId"),
                student_name: student.get("name"),
                missing_count: missing,
            });
        }
    }
    return result.sort((a, b) => b.missing_count - a.missing_count || a.student_id - b.student_id);
});

define("progress", async params => {
    const [course, student] = await Promise.all([
        findBySourceId("EduCourse", integer(params, "course_id")),
        findBySourceId("EduStudent", integer(params, "student_id")),
    ]);
    if (!course || !student) {
        return [];
    }
    const enrollment = await new Parse.Query("EduEnrollment")
        .equalTo("course", course).equalTo("student", student).first(master);
    if (!enrollment) {
        return [];
    }
    const modules = await findAll("EduModule", query => query.equalTo("course", course));
    const [lessons, progress] = await Promise.all([
        findRelated("EduLesson", "module", modules),
        findAll("EduLessonProgress", query => query.equalTo("enrollment", enrollment)),
    ]);
    const byLesson = new Map(progress.map(row => [row.get("lesson").id, row.get("percent")]));
    const stats = new Map(modules.map(module => [module.id, { count: 0, completed: 0, total: 0 }]));
    for (const lesson of lessons) {
        const item = stats.get(lesson.get("module").id);
        const percent = byLesson.get(lesson.id) ?? 0;
        item.count += 1;
        item.completed += Number(percent === 100);
        item.total += percent;
    }
    return modules.sort((a, b) => a.get("position") - b.get("position") || a.get("sourceId") - b.get("sourceId"))
        .map(module => {
            const { count, completed, total } = stats.get(module.id);
            return {
                module_id: module.get("sourceId"), module_title: module.get("title"),
                lesson_count: count, completed_count: completed,
                percent: count === 0 ? 0 : Math.floor(total / count),
            };
        });
});

define("queue", async params => {
    const course = await findBySourceId("EduCourse", integer(params, "course_id"));
    if (!course) {
        return [];
    }
    const enrollments = await findAll("EduEnrollment", query => query.equalTo("course", course), ["student"]);
    const students = new Map(enrollments.map(row => [row.id, row.get("student")]));
    const submissions = await findRelated("EduSubmission", "enrollment", enrollments, () => {}, ["assignment"]);
    const latest = new Map();
    for (const row of submissions) {
        const pair = key(row, "enrollment", "assignment");
        if (!latest.has(pair) || latest.get(pair).get("attempt") < row.get("attempt")) {
            latest.set(pair, row);
        }
    }
    const current = [...latest.values()];
    const reviews = await findRelated("EduReview", "submission", current);
    const reviewed = new Set(reviews.map(row => row.get("submission").id));
    return current.filter(row => !reviewed.has(row.id))
        .sort((a, b) => a.get("submittedAt") - b.get("submittedAt") || a.get("sourceId") - b.get("sourceId"))
        .map(row => {
            const student = students.get(row.get("enrollment").id);
            const assignment = row.get("assignment");
            return {
                submission_id: row.get("sourceId"), student_id: student.get("sourceId"),
                student_name: student.get("name"), assignment_id: assignment.get("sourceId"),
                assignment_title: assignment.get("title"), attempt: row.get("attempt"),
                submitted_at: row.get("submittedAt").toISOString(),
            };
        });
});

define("history", async params => {
    const [assignment, student] = await Promise.all([
        findBySourceId("EduAssignment", integer(params, "assignment_id"), ["lesson.module"]),
        findBySourceId("EduStudent", integer(params, "student_id")),
    ]);
    if (!assignment || !student) {
        return [];
    }
    const course = assignment.get("lesson").get("module").get("course");
    const enrollment = await new Parse.Query("EduEnrollment")
        .equalTo("course", course).equalTo("student", student).first(master);
    if (!enrollment) {
        return [];
    }
    const attempts = await findAll("EduSubmission",
        query => query.equalTo("enrollment", enrollment).equalTo("assignment", assignment));
    const reviews = await findRelated("EduReview", "submission", attempts);
    const bySubmission = new Map(reviews.map(row => [row.get("submission").id, row]));
    return attempts.sort((a, b) => a.get("attempt") - b.get("attempt")).map(row => {
        const review = bySubmission.get(row.id);
        return {
            submission_id: row.get("sourceId"), attempt: row.get("attempt"),
            submitted_at: row.get("submittedAt").toISOString(),
            reviewed_at: review?.get("reviewedAt").toISOString() ?? null,
            decision: review?.get("decision") ?? null, score: review?.get("score") ?? null,
            feedback: review?.get("feedback") ?? null,
        };
    });
});

// The PostgreSQL importer and the dashboard both pass through these hooks.
const definitions = {
    EduInstructor: { text: ["name", "email"], unique: [["email"]] },
    EduStudent: { text: ["name", "email"], unique: [["email"]] },
    EduCourse: { text: ["title"], refs: { instructor: "EduInstructor" } },
    EduModule: {
        text: ["title"], refs: { course: "EduCourse" }, unique: [["course", "position"]],
    },
    EduLesson: {
        text: ["title"], refs: { module: "EduModule" }, unique: [["module", "position"]],
    },
    EduAssignment: { text: ["title"], date: "dueAt", refs: { lesson: "EduLesson" } },
    EduEnrollment: {
        date: "enrolledAt", refs: { course: "EduCourse", student: "EduStudent" },
        unique: [["course", "student"]],
    },
    EduSubmission: {
        text: ["answer"], date: "submittedAt",
        refs: { enrollment: "EduEnrollment", assignment: "EduAssignment" },
        unique: [["enrollment", "assignment", "attempt"]],
    },
    EduReview: {
        text: ["feedback"], date: "reviewedAt",
        refs: { instructor: "EduInstructor", submission: "EduSubmission" },
        unique: [["submission"]],
    },
    EduLessonProgress: {
        date: "recordedAt", refs: { enrollment: "EduEnrollment", lesson: "EduLesson" },
        unique: [["enrollment", "lesson"]],
    },
};

function requireValid(condition, message) {
    if (!condition) {
        throw new Parse.Error(142, message);
    }
}

async function ensureUnique(row, fields) {
    const query = new Parse.Query(row.className);
    for (const field of fields) {
        query.equalTo(field, row.get(field));
    }
    if (row.id) {
        query.notEqualTo("objectId", row.id);
    }
    requireValid(!await query.first(master), "Duplicate " + fields.join(", "));
}

async function loadPointer(row, field, target, include) {
    const pointer = row.get(field);
    requireValid(pointer?.className === target && pointer.id, "Invalid " + field);
    const query = new Parse.Query(target);
    if (include) {
        query.include(include);
    }
    return query.get(pointer.id, master);
}

function attemptAt(row, number) {
    return new Parse.Query("EduSubmission")
        .equalTo("enrollment", row.get("enrollment"))
        .equalTo("assignment", row.get("assignment"))
        .equalTo("attempt", number)
        .first(master);
}

function reviewOf(submission) {
    return new Parse.Query("EduReview").equalTo("submission", submission).first(master);
}

function checkReview(review, submission, course) {
    requireValid(review.get("instructor").id === course.get("instructor").id, "Wrong instructor");
    requireValid(review.get("reviewedAt") >= submission.get("submittedAt"), "Review before submission");
}

async function checkSuccessor(submission, review) {
    const next = await attemptAt(submission, submission.get("attempt") + 1);
    if (next) {
        requireValid(review?.get("decision") === "revise" && review.get("reviewedAt") <= next.get("submittedAt"),
            "Next attempt requires a prior revision request");
    }
}

async function checkSubmission(row, original, refs) {
    const course = refs.enrollment.get("course");
    const lesson = refs.assignment.get("lesson");
    requireValid(lesson.get("module").get("course").id === course.id, "Assignment outside enrolled course");
    const attempt = integer(row.attributes, "attempt");
    if (attempt > 1) {
        const previous = await attemptAt(row, attempt - 1);
        requireValid(previous && previous.id !== row.id, "Missing previous attempt");
        const review = await reviewOf(previous);
        requireValid(review?.get("decision") === "revise" && review.get("reviewedAt") <= row.get("submittedAt"),
            "Expected a prior revision request");
    }
    if (original) {
        if (key(original, "enrollment", "assignment") !== key(row, "enrollment", "assignment")
            || original.get("attempt") !== attempt) {
            await checkSuccessor(original, null);
        }
        const review = await reviewOf(original);
        if (review) {
            checkReview(review, row, course);
        }
    }
}

async function validateReview(row, original, submission) {
    const decision = row.get("decision");
    const score = row.get("score");
    requireValid(row.get("feedback").trim().length > 0, "Empty feedback");
    const accepted = decision === "accepted" && Number.isInteger(score) && score >= 0 && score <= 100;
    requireValid(accepted || (decision === "revise" && score == null), "Invalid decision or score");
    checkReview(row, submission, submission.get("enrollment").get("course"));
    if (original && original.get("submission").id !== submission.id) {
        const old = await loadPointer(original, "submission", "EduSubmission");
        await checkSuccessor(old, null);
    }
    await checkSuccessor(submission, row);
}

async function ensureUnreferenced(row) {
    for (const [name, definition] of Object.entries(definitions)) {
        for (const [field, target] of Object.entries(definition.refs || {})) {
            if (target === row.className) {
                const child = await new Parse.Query(name).equalTo(field, row).first(master);
                requireValid(!child, "Referenced by " + name);
            }
        }
    }
}

const includePaths = {
    EduAssignment: { lesson: "module" },
    EduSubmission: { enrollment: "course", assignment: "lesson.module" },
    EduReview: { submission: "enrollment.course" },
    EduLessonProgress: { lesson: "module" },
};

// A change of course breaks all existing links to work on the old course.
// Moving an assignment or lesson inside its own course is harmless.
async function checkParentChange(row, original, refs) {
    const changed = field => refs[field].id !== original.get(field).id;
    if (row.className === "EduEnrollment" && changed("course")) {
        await ensureUnreferenced(original);
    }
    if (row.className === "EduCourse" && changed("instructor")) {
        const enrolled = new Parse.Query("EduEnrollment").equalTo("course", original);
        const work = new Parse.Query("EduSubmission").matchesQuery("enrollment", enrolled);
        const reviews = new Parse.Query("EduReview").matchesQuery("submission", work);
        requireValid(!await reviews.first(master), "Course already has reviews");
    }
    if (row.className === "EduAssignment" && changed("lesson")) {
        const oldLesson = await loadPointer(original, "lesson", "EduLesson", "module");
        if (oldLesson.get("module").get("course").id !== refs.lesson.get("module").get("course").id) {
            await ensureUnreferenced(original);
        }
    }
    let lessons;
    if (row.className === "EduModule" && changed("course")) {
        lessons = new Parse.Query("EduLesson").equalTo("module", original);
    }
    if (row.className === "EduLesson" && changed("module")) {
        const oldModule = await loadPointer(original, "module", "EduModule");
        if (oldModule.get("course").id !== refs.module.get("course").id) {
            lessons = new Parse.Query("EduLesson").equalTo("objectId", row.id);
        }
    }
    if (lessons) {
        const progress = new Parse.Query("EduLessonProgress").matchesQuery("lesson", lessons);
        const tasks = new Parse.Query("EduAssignment").matchesQuery("lesson", lessons);
        const work = new Parse.Query("EduSubmission").matchesQuery("assignment", tasks);
        requireValid(!await progress.first(master) && !await work.first(master), "Course change breaks existing work");
    }
}

async function validateSave({ object: row, original }) {
    const name = row.className;
    const definition = definitions[name];
    integer(row.attributes, "sourceId");
    for (const field of definition.text || []) {
        requireValid(typeof row.get(field) === "string", "Missing " + field);
    }
    if (definition.date) {
        const date = row.get(definition.date);
        requireValid(date instanceof Date && Number.isFinite(date.getTime()), "Invalid " + definition.date);
    }
    if (name === "EduModule" || name === "EduLesson") {
        integer(row.attributes, "position");
    }
    if (name === "EduLesson") {
        requireValid(["video", "text", "quiz"].includes(row.get("kind")), "Invalid lesson kind");
    }
    const refs = {};
    for (const [field, target] of Object.entries(definition.refs || {})) {
        refs[field] = await loadPointer(row, field, target, includePaths[name]?.[field]);
    }
    await ensureUnique(row, ["sourceId"]);
    for (const fields of definition.unique || []) {
        await ensureUnique(row, fields);
    }
    if (name === "EduSubmission") {
        await checkSubmission(row, original, refs);
    } else if (name === "EduReview") {
        await validateReview(row, original, refs.submission);
    } else if (name === "EduLessonProgress") {
        requireValid(integer(row.attributes, "percent", 0) <= 100, "Invalid progress");
        requireValid(refs.lesson.get("module").get("course").id === refs.enrollment.get("course").id,
            "Lesson outside enrolled course");
    } else if (original) {
        await checkParentChange(row, original, refs);
    }
}

for (const name of Object.keys(definitions)) {
    Parse.Cloud.beforeSave(name, validateSave);
    Parse.Cloud.beforeDelete(name, async ({ object }) => {
        await ensureUnreferenced(object);
        if (name === "EduSubmission") {
            await checkSuccessor(object, null);
        } else if (name === "EduReview") {
            const submission = await loadPointer(object, "submission", "EduSubmission");
            await checkSuccessor(submission, null);
        }
    });
}
