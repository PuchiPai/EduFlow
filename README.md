# EduFlow

Курсовой проект по онлайн-образованию, вариант 2. В PostgreSQL и существующем приложении **EduFlow** на тарифе Back4app Free сверены 1 438 записей и 1 896 ссылок. В Cloud Code развёрнуты четыре отчёта. Для демонстрации обеих систем нужны локальный PostgreSQL, доступ в интернет и ключи приложения.

- [Демонстрация преподавателю за 5 минут](docs/demo.md)
- [Пояснительная записка, сравнение и выводы](docs/report.md)
- ER-диаграмма в [SVG](docs/eduflow.svg) и [PNG](docs/eduflow.png), [схема и соответствие классов](docs/model.md)
- [Снимки для защиты](docs/report.md#снимки-для-защиты), [сверка переноса](docs/verification.json), [ответы двух систем](docs/results.json) и [сырые замеры](docs/benchmark.json)
- [Консольное приложение](eduflow.py), [схема](sql/schema.sql), [наполнение](sql/seed.sql), [импорт](back4app/setup.py) и [Cloud Code](back4app/cloud/main.js)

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

## Установка

Для копии с GitHub подготовьте Python 3.14, виртуальное окружение `.venv` в корне и PostgreSQL 17 с утилитами командной строки. Укажите реальный путь к `bin`. Скрипт создаёт локальный кластер в `.local/pgdata` при первом запуске. При дальнейших запусках с установленным PostgreSQL передавайте тот же `-Bin`.

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\sql\start-local.ps1 -Bin 'C:\Program Files\PostgreSQL\17\bin'
& .\.venv\Scripts\python.exe eduflow.py init-postgres
& .\.venv\Scripts\python.exe eduflow.py query history
```

Команда `init-postgres` создаёт схему и заполняет её в транзакции. Для остановки такого экземпляра используйте `& 'C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe' stop -D .local/pgdata -m fast`. Другой вариант подключения — переменная окружения `DATABASE_URL` с адресом отдельной базы. В этом случае запуском и остановкой сервера управляет её владелец.

При необходимости продолжить прерванный импорт в EduFlow запустите `python eduflow.py sync-back4app` с настроенными переменными окружения. Запускайте один импорт за раз. Он сверяет существующие строки и создаёт недостающие. При несовпадении значений или обнаружении лишних объектов операция останавливается. После загрузки выполните `python eduflow.py verify-back4app`.

Файл `back4app/cloud/main.js` соответствует развёрнутому `cloud/main.js`. Для публикации изменений можно использовать `deploy_cloud_code_files` в Backend MCP или **Deploy** в разделе Cloud Code. [Руководство Back4app](https://www.back4app.com/docs/get-started/cloud-functions)
