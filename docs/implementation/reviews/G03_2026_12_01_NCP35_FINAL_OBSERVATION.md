# G03 · S24 · NCP-35 · повторное native-наблюдение после ACL

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Локальный порядок Backend проверен. S24 и G03 остаются
IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `backend/src/ai_res/application/worker_consultation_delivery.py` вызывает
  `observe` для того же авторизованного назначения и digest перед транзакцией
  финального допуска и после её завершения. В транзакции проверяются
  исходная попытка и grant, неизменность проекции, актуальный ACL и сроки.
  После второго наблюдения повторно проверяются credential, grant и срок
  выдачи сохранённой проекции.
- `backend/tests/integration/postgres/test_worker_coordination.py` проверяет
  положительный ответ с двумя наблюдениями и возможность захватить
  строку Run из отдельной PostgreSQL-транзакции в обоих вызовах.
  Отрицательные случаи включают отзыв grant в первом наблюдении,
  закрытие и недоступность попытки после успешного ACL, истечение
  credential во втором положительном наблюдении. Ни один отказ
  не возвращает проекцию. Подмена часов ограничена соответствующим вызовом.

Изменён внутренний Python-порт. DOC-088, события, SQL-схемы, роли и
миграции сохраняют совместимость. Маршрут выдачи остаётся выключенным
без явно подключённых native observer и ACL Policy.

## Гарантия и открытая native-проверка

Оба наблюдения должны быть актуальными и относиться к одной точной
попытке. Если положительный статус для закрытой попытки невозможен,
активность подтверждается в момент финального локального решения,
когда ACL, grant и проекция проверены под блокировками. Отзыв ACL после
этого момента может упорядочиваться после данного чтения. Отдельно
проверяются сроки перед формированием ответа. Этот срез не утверждает
активность на момент получения HTTP-ответа.

При разработке адаптера необходимо связать запись выдачи в
`platform.worker_activity_receipts` с состоянием Activity внутри
блокировки конкретного Workflow Run, проверить closure, отмену и сроки
и вернуть только признак активности. Проверить замену попытки в том же
Activity ID и отдельно retry/reset. Закреплённый Temporal v1.29.7
пересоздаёт состояние старта при retry. Matching знает scheduled event ID
при формировании токена, но стандартный Describe отдаёт проекцию
PendingActivityInfo без этого ID. Heartbeat изменяет состояние Activity.
Широкий `DescribeMutableState` сериализует mutable state, поэтому не
подходит в качестве интерфейса для Backend. [Matching](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/matching/matching_engine.go) · [Activity](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/workflow/activity.go) · [Heartbeat](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/recordactivitytaskheartbeat/api.go) · [DescribeMutableState](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/describemutablestate/api.go)

## Независимое ревью и результаты

Security review подтвердило границу локальной гарантии и отказ при
недоступности. Необходимость авторитетного native-адаптера, штатного ACL
и native-приёмки остаётся условием активации. Code review проверило
точность тестов, подняло два замечания LOW по истечению credential и
изоляции часов. Оба исправлены и перепроверены. Открытых замечаний
к локальному срезу нет.

macOS, Python 3.13.5, PostgreSQL 16.15 в тестовых контейнерах. Native-порт
в PostgreSQL тесте подменён двойником.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_worker_coordination.py -k test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0, 1 passed, 22 deselected in 21.32s. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_worker_coordination.py -k 'test_configured_target_plan_gate_and_signed_coordination_input or test_handoff_reserves_only_same_task_successor_and_preserves_source'` | Exit 0, 4 passed, 19 deselected in 85.06s до изоляции подмены часов. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 17.34s. Сканер секретов — 0 находок. |
| `backend/.venv/bin/ruff check --no-cache backend/src/ai_res/application/worker_consultation_delivery.py backend/tests/integration/postgres/test_worker_coordination.py` и `git diff --check` | Exit 0. |

Native CONSULTATION по NCP-35, итоговый `pre-pr` и Linux CI открыты.
