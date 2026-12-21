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
        const missing = assignments.filter(a => !submitted.has(JSON.stringify([enrollment.id, a.id]))).length;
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
