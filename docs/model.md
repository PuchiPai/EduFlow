# Модель данных EduFlow

[Открыть в SVG](eduflow.svg) · [Скачать PNG для печати](eduflow.png)

![Десять таблиц PostgreSQL, их ключи и кардинальности связей](eduflow.png)

<details>
<summary>Исходная схема в Mermaid</summary>

```mermaid
erDiagram
    INSTRUCTOR ||--o{ COURSE : teaches
    INSTRUCTOR ||--o{ REVIEW : writes
    STUDENT ||--o{ ENROLLMENT : enrolls
    COURSE ||--o{ ENROLLMENT : admits
    COURSE ||--o{ MODULE : contains
    MODULE ||--o{ LESSON : contains
    LESSON ||--o{ ASSIGNMENT : defines
    LESSON ||--o{ LESSON_PROGRESS : tracks
    ENROLLMENT ||--o{ LESSON_PROGRESS : records
    ENROLLMENT ||--o{ SUBMISSION : submits
    ASSIGNMENT ||--o{ SUBMISSION : receives
    SUBMISSION ||--o| REVIEW : receives

    INSTRUCTOR {
        int id PK
        text name
        text email UK
    }
    STUDENT {
        int id PK
        text name
        text email UK
    }
    COURSE {
        int id PK
        int instructor_id FK
        text title
    }
    MODULE {
        int id PK
        int course_id FK
        int position
        text title
    }
    LESSON {
        int id PK
        int module_id FK
        int position
        text title
        text kind
    }
    ASSIGNMENT {
        int id PK
        int lesson_id FK
        text title
        timestamptz due_at
    }
    ENROLLMENT {
        int id PK
        int course_id FK
        int student_id FK
        timestamptz enrolled_at
    }
    SUBMISSION {
        int id PK
        int enrollment_id FK
        int assignment_id FK
        int attempt
        timestamptz submitted_at
        text answer
    }
    REVIEW {
        int id PK
        int submission_id FK, UK
        int instructor_id FK
        timestamptz reviewed_at
        text decision
        int score
        text feedback
    }
    LESSON_PROGRESS {
        int id PK
        int enrollment_id FK
        int lesson_id FK
        int percent
        timestamptz recorded_at
    }
```

</details>

Составные уникальные ключи задают порядок модулей в курсе и уроков в модуле, уникальную запись студента на курс, уникальный номер попытки по заданию и одну запись прогресса по уроку.

| Таблица PostgreSQL | Класс Back4app | Поля Pointer |
|---|---|---|
| `instructor` | `EduInstructor` | — |
| `student` | `EduStudent` | — |
| `course` | `EduCourse` | `instructor → EduInstructor` |
| `module` | `EduModule` | `course → EduCourse` |
| `lesson` | `EduLesson` | `module → EduModule` |
| `assignment` | `EduAssignment` | `lesson → EduLesson` |
| `enrollment` | `EduEnrollment` | `course → EduCourse`, `student → EduStudent` |
| `submission` | `EduSubmission` | `enrollment → EduEnrollment`, `assignment → EduAssignment` |
| `review` | `EduReview` | `submission → EduSubmission`, `instructor → EduInstructor` |
| `lesson_progress` | `EduLessonProgress` | `enrollment → EduEnrollment`, `lesson → EduLesson` |

Back4app присваивает каждому объекту собственный `objectId`. Поле `sourceId` соответствует ключу `id` SQL и используется для сравнения результатов. В Pointer хранится `objectId` адресата. Дополнительные служебные поля классов — `createdAt` и `updatedAt`. Даты предметной области хранятся отдельно, например `submittedAt` соответствует `submitted_at`.

## Правила, которые дополняют диаграмму

- Путь от `submission` через задание, урок и модуль приводит к тому же курсу, что и запись студента. Для `lesson_progress` сравниваются курс урока и курс записи.
- Преподаватель в `review` ведёт этот курс. Рецензия создаётся не раньше сдачи. Решение `accepted` требует целой оценки 0–100, `revise` оставляет её пустой. Прогресс измеряется целым числом от 0 до 100.
- Номера попыток начинаются с 1. Для номера n > 1 уже должна существовать попытка n − 1 с решением `revise`, вынесенным не позже новой сдачи. Попытки одной пары «запись на курс, задание» связаны через порядковый номер, отдельного Pointer на предыдущую попытку нет.

[Реализация в PostgreSQL и Back4app](report.md#контроль-записи)
