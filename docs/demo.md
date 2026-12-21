# Демонстрация EduFlow за 5 минут

## Перед показом

Откройте проект в PyCharm, вкладку **Terminal** с Windows PowerShell 5.1 и приложение EduFlow в Back4app. Выполните команды из корня проекта до включения демонстрации экрана. Ввод обоих значений скрыт. Для локального показа без сети достаточно первой команды.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\sql\start-local.ps1
$appId = Read-Host 'Application ID' -AsSecureString
$master = Read-Host 'Master Key' -AsSecureString
$env:BACK4APP_APP_ID = [System.Net.NetworkCredential]::new('', $appId).Password
$env:BACK4APP_MASTER_KEY = [System.Net.NetworkCredential]::new('', $master).Password
$appId.Dispose()
$master.Dispose()
```

## Во время показа

1. **Модель данных, 45 секунд.** Откройте [ER-диаграмму](eduflow.svg). Покажите путь от курса через модуль и урок к заданию. Объясните, почему запись на курс связывает студента с курсом, а каждая новая сдача получает отдельный номер попытки.
2. **Back4app, 45 секунд.** В Database → Browser покажите десять классов `Edu…`. Откройте `EduSubmission` и нажмите на стрелку в поле `enrollment`. В связанной записи видны ссылки на студента и курс. По [протоколу](verification.json) сверено 1 438 объектов и 1 896 значений Pointer.
3. **История доработки, 1 минута.** Выполните первую команду ниже. Покажите одинаковые ответы `postgres` и `back4app`. Первая попытка получила замечания, вторая принята с оценкой 97.
4. **Три остальных отчёта, 1 минута 30 секунд.** Запустите оставшиеся команды по одной. Прогресс по модулям равен 66%, 46% и 0%. В очереди шесть работ. К 1 марта более двух заданий пропустили 15 студентов. В [SQL](../sql/overdue.sql) покажите `NOT EXISTS` и `HAVING`, в [Cloud Code](../back4app/cloud/main.js) — функцию `overdue` и проверку уже отправленных работ.
5. **Сравнение, 1 минута.** Откройте [таблицу замеров](report.md#производительность). Для каждой операции в каждой системе было три прогрева и 30 замеров. Локальный PostgreSQL дал медианы около 1 мс, Back4app — около 1,27 с с учётом HTTPS и Cloud Code. Для прототипа удобна готовая панель Back4app, для регулярной аналитики EduFlow — SQL и ограничения целостности.

```powershell
& .\.venv\Scripts\python.exe eduflow.py query history --backend both
& .\.venv\Scripts\python.exe eduflow.py query progress --backend both
& .\.venv\Scripts\python.exe eduflow.py query queue --backend both
& .\.venv\Scripts\python.exe eduflow.py query overdue --backend both
```

При недоступности сети замените `both` на `postgres` и покажите [сохранённые ответы обеих систем](results.json) и [снимки панели](report.md#снимки-для-защиты).

## После показа

```powershell
Remove-Item Env:BACK4APP_MASTER_KEY, Env:BACK4APP_APP_ID -ErrorAction SilentlyContinue
& .\.local\pgsql\bin\pg_ctl.exe stop -D .local/pgdata -m fast
```
