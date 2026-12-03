# G03 · S24 · NCP-35 · предел окна Backend

**2026-12-01 · ADR-333 2l.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. G03 и S24 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

`serve_worker_checkpoints.py` допускает CONSULTATION только при явной
передаче Policy, native observer и отдельного окна в пределах History wire.
`worker_consultation_delivery.py` использует этот лимит для обоих RPC и
повторной транзакции, включая её завершение. Первичная авторизация Policy
по-прежнему использует отдельный Policy timeout. Observer сверяет предел
с той же константой Backend. Значение для штатной среды требует настройки.

Истечение общего окна даёт скрытый 404. Явная ошибка native зависимости
даёт 503. В PostgreSQL проверяются отдельные лимиты, отмена внутри ACL,
освобождение блокировки и истечение окна при зависшем observer. Тест использует
двойник наблюдателя и действующие SQL-роли. Миграций и изменений формата
ответа, прав или публичных контрактов этот diff не добавляет.

Независимые read-only code review и security review не выявили
блокирующих замечаний. Добавлены проверки отмены внутри ACL и зависания
observer. Тест подтверждает освобождение блокировки после отмены ACL.
Отмена во время SQL или COMMIT остаётся за пределами этого прогона.
Штатный маршрут выключен. Для активации остаются штатная ACL, проверка
часов и маршрутизации в целевой среде и сквозной native CONSULTATION.

Для DELEGATED_SUBTASK штатное создание Task требует точной доверенной
связи текущей заявки с одобренным PlanItem. Источник данных и ограничения
сверены в существующих `create_approved_task` и `_select_prepared_candidate`.
Путь с заранее подготовленной связанной Task уже покрыт ADR-298.
Общие `pre-pr` и Linux CI относятся к приёмке группы.

| Проверка | Результат |
|---|---|
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_worker_coordination.py -k test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0, 2 passed, 22 deselected in 39.30s. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 17.61s, 0 находок сканера. |
| Ruff для трёх файлов Backend и затронутого PG-теста, `git diff --check` | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-window-limits-*-final.log`.
