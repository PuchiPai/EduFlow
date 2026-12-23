# EduFlow

Курсовой проект по онлайн-образованию, вариант 2. В PostgreSQL и существующем приложении **EduFlow** на тарифе Back4app Free сверены 1 438 записей и 1 896 ссылок. В Cloud Code развёрнуты четыре отчёта. Для демонстрации обеих систем нужны локальный PostgreSQL, доступ в интернет и ключи приложения.

- [Демонстрация преподавателю за 5 минут](docs/demo.md)
- [Пояснительная записка, сравнение и выводы](docs/report.md)
- [Проверка PostgreSQL и рабочего Back4app](docs/report.md#облачная-проверка-граничных-сценариев) — совпали результаты четырёх основных и 17 граничных сценариев
- ER-диаграмма в [SVG](docs/eduflow.svg) и [PNG](docs/eduflow.png), [схема и соответствие классов](docs/model.md)
- [Снимки для защиты](docs/report.md#снимки-для-защиты), [сверка переноса](docs/verification.json), [ответы двух систем](docs/results.json) и [сырые замеры](docs/benchmark.json)
- [Консольное приложение](eduflow.py), [схема](sql/schema.sql), [наполнение](sql/seed.sql), [импорт](back4app/setup.py) и [Cloud Code](back4app/cloud/main.js)
- [Миграция целостности](sql/migrations/001_integrity.sql), [запросы для pgAdmin 4](sql/pgadmin_demo.sql), [планы выполнения](docs/plans.txt) и [интеграционные тесты](tests/test_eduflow.py)

## Запуск в PyCharm

Откройте **Terminal** в корне проекта. Команды рассчитаны на Windows PowerShell 5.1. На учебной машине используются Python 3.14.7 в `.venv` и PostgreSQL 17.12 в `.local/pgsql`. После клонирования начните с раздела [Установка](#установка).

Скрипт запускает PostgreSQL на `127.0.0.1:55432`. Параметр `RemoteSigned` действует только в запущенном процессе PowerShell. Команды без параметра `--backend` обращаются к PostgreSQL.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\sql\start-local.ps1
& .\.venv\Scripts\python.exe eduflow.py query history
```

Первая попытка студента 1 по заданию 1 возвращена на доработку. Вторая принята с оценкой 97.

## Сверка с Back4app

Для запуска из терминала нужны Application ID и Master Key **существующего** EduFlow из раздела App Settings → Security & Keys. Введите их в текущем сеансе. Скрипт получает значения из окружения процесса. При выполнении проекта учётные данные приложения получены через Backend MCP, а Python обращается к Parse REST API по HTTPS.

```powershell
$appId = Read-Host 'Application ID' -AsSecureString
$master = Read-Host 'Master Key' -AsSecureString
try {
    $env:BACK4APP_APP_ID = [System.Net.NetworkCredential]::new('', $appId).Password
    $env:BACK4APP_MASTER_KEY = [System.Net.NetworkCredential]::new('', $master).Password
    & .\.venv\Scripts\python.exe eduflow.py verify-back4app
    foreach ($report in 'overdue','progress','queue','history') {
        & .\.venv\Scripts\python.exe eduflow.py query $report --backend both
    }
    & .\.venv\Scripts\python.exe eduflow.py benchmark --backend both --runs 30 --warmup 3 --output .local/comparison.json
}
finally {
    Remove-Item Env:BACK4APP_MASTER_KEY, Env:BACK4APP_APP_ID -ErrorAction SilentlyContinue
    $appId.Dispose()
    $master.Dispose()
}
```

`verify-back4app` только читает и сравнивает поля схемы, права классов, идентификаторы, значения и Pointer. Режим `both` проверяет равенство строк и их порядка. Параметр `--backend back4app` запускает облачную реализацию отдельно. Для остановки локальной базы после демонстрации выполните `& .\.local\pgsql\bin\pg_ctl.exe stop -D .local/pgdata -m fast`.

| Команда после `query` | Значения по умолчанию | Результат |
|---|---|---|
| `overdue` | `--course-id 1 --threshold 2 --as-of 2026-03-01T00:00:00Z` | 15 студентов |
| `progress` | `--course-id 1 --student-id 1` | 3 модуля |
| `queue` | `--course-id 1` | 6 работ |
| `history` | `--student-id 1 --assignment-id 1` | 2 попытки |

### Как повторить проверку дедлайна

Выполните команды в блоке `try` выше до очистки переменных доступа. Каждый вызов читает обе базы и сверяет ответы. Ровно в срок первого задания список пуст. Через одну миллисекунду в нём два студента с одним долгом у каждого.

```powershell
& .\.venv\Scripts\python.exe eduflow.py query overdue --backend both --threshold 0 --as-of 2026-02-05T18:00:00.000Z
& .\.venv\Scripts\python.exe eduflow.py query overdue --backend both --threshold 0 --as-of 2026-02-05T18:00:00.001Z
```

## Установка

Для копии с GitHub подготовьте Python 3.14, виртуальное окружение `.venv` в корне и PostgreSQL 17 с утилитами командной строки. Укажите реальный путь к `bin`. Скрипт создаёт локальный кластер в `.local/pgdata` при первом запуске. При дальнейших запусках с установленным PostgreSQL передавайте тот же `-Bin`.

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\sql\start-local.ps1 -Bin 'C:\Program Files\PostgreSQL\17\bin'
& .\.venv\Scripts\python.exe eduflow.py init-postgres
& .\.venv\Scripts\python.exe eduflow.py query history
```

Команда `init-postgres` последовательно применяет схему, миграцию целостности и учебное наполнение в одной транзакции. Для остановки такого экземпляра используйте `& 'C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe' stop -D .local/pgdata -m fast`. Другой вариант подключения — переменная окружения `DATABASE_URL` с адресом отдельной базы. В этом случае запуском и остановкой сервера управляет её владелец.

При необходимости продолжить прерванный импорт в EduFlow запустите `python eduflow.py sync-back4app` с настроенными переменными окружения. Импортёр проверяет сохранённые объекты, затем добавляет недостающие. Каждая группа попыток загружается перед её рецензиями и следующей группой попыток. Блокировка PostgreSQL исключает одновременные запуски из одной базы. Не меняйте данные через панель во время импорта. При несовпадении значений или обнаружении лишних объектов операция останавливается. После загрузки выполните `python eduflow.py verify-back4app`.

Файл `back4app/cloud/main.js` соответствует развёрнутому `cloud/main.js`. Для публикации изменений можно использовать `deploy_cloud_code_files` в Backend MCP или **Deploy** в разделе Cloud Code. [Руководство Back4app](https://www.back4app.com/docs/get-started/cloud-functions)

## Обновление прежней схемы

На учебной машине [миграция 001](sql/migrations/001_integrity.sql) уже применена. Для показа используйте [файл pgAdmin](sql/pgadmin_demo.sql) без повторного наполнения. Миграция добавляет восемь триггеров и проверяет существующие связи. При нарушении она останавливается с кодом `23514` и идентификатором проблемной записи. [Правила и границы применения](docs/report.md#контроль-записи)

Для другой копии прежней базы остановите запись и сделайте резервную копию. Ниже приведены пути учебной машины. Для другой установки укажите свой каталог с утилитами PostgreSQL той же или более новой версии, чем сервер. Команда `-1` у `psql` обязательна для выполнения файла одной транзакцией.

```powershell
$bin = 'C:\Program Files\PostgreSQL\19\bin'
$connection = @('-w', '-h', '127.0.0.1', '-p', '55432', '-U', 'eduflow', '-d', 'eduflow')
$dump = ".local\eduflow-$(Get-Date -Format yyyyMMdd-HHmmss-fff).dump"
$previous = $env:PGPASSFILE
try {
    $env:PGPASSFILE = (Resolve-Path .\.local\pgpass.conf).Path
    & "$bin\pg_dump.exe" @connection -Fc -f $dump
    if ($LASTEXITCODE -ne 0) { throw 'Backup failed' }
    & "$bin\psql.exe" @connection -X -v ON_ERROR_STOP=1 -1 -f .\sql\migrations\001_integrity.sql
    if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
}
finally {
    $env:PGPASSFILE = $previous
}
```

## Изолированные тесты

Нужны зависимости из `requirements.txt`, Node.js, Express 4.22.1, Parse Server 7.5.4 и утилиты PostgreSQL 17. На учебной машине модули уже есть. Выполните в терминале PowerShell 5.1 из корня проекта.

```powershell
$env:NODE_PATH = (Resolve-Path .\.local\parse-check\node_modules).Path
& .\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

После клонирования вместо строки с `NODE_PATH` установите модули в `tests/node_modules` и укажите свой путь к PostgreSQL.

```powershell
npm.cmd install --prefix .\tests --no-save --package-lock=false --ignore-scripts express@4.22.1 parse-server@7.5.4
$env:EDUFLOW_PG_BIN = 'C:\Program Files\PostgreSQL\17\bin'
& .\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Тесты поднимают временный кластер и локальный Parse Server на свободных портах, используют отдельную базу `parse_test` для Parse и удаляют временные данные после завершения. Ключи Back4app, сеть и запущенный рабочий PostgreSQL для самих проверок не нужны. [Что проверяют тесты](docs/report.md#проверка-реализации)
