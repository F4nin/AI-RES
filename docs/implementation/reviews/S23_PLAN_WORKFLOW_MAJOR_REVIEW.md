# S23 · Независимое ревью контракта Plan Workflow v2

2026-11-24, `feat/g03-worker-execution`. Два read-only проверяющих
сформировали findings до чтения отчёта автора. Первый проверил Go/RPC,
подписанный контракт, Backend-доставку и совместимость. Второй проверил
0066, PostgreSQL ACL, сверку доменных эффектов и границу включения.

| Находка | Исправление |
|---|---|
| HIGH. Plan v1 мог допустить Worker Activity по ранее записанному dispatch. | Go, Backend и SQL требуют Plan v2. Go-тест проверяет v1 command, PostgreSQL-тест проверяет отказ issuer и signed route с уже записанным v1 dispatch. Оба проверяющих подтвердили исправление в коде. |
| MEDIUM. Для 0066 не хватало populated upgrade и отрицательных пар тип/major. | Миграционный сценарий сохраняет Manager v1 и Plan v1 с исходными digest/Run и проверяет отказ Manager v2 и неизвестного Plan major. |
| LOW. Сценарий v2 повторял доставку только после записи Run. | Защищённый Compose теряет ответ после реального Start и повторяет Start до записи binding. Затем сверяет обе ссылки Run и идемпотентную доставку после записи. |

Проверяющие подтвердили восстановление exact major и digest в tenant
scope, сохранение ACL при замене функций, сверку версии после RPC и
режим `DOMAIN_OUTCOME_REQUIRED` до реализации доменных эффектов v2.
Открыты штатная выдача, живой Gate, DOC-088 и post-ACK сверка Worker.
Runtime-тесты выполнял основной исполнитель. [Команды и результаты](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-194--контракт-plan-workflow-v2).
