# G03 · S24 · свёртка Task и Operation при HANDOFF

**2026-12-01 · ADR-332.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS.

## Изменения

- `backend/src/ai_res/application/plan_completion.py` проверяет историю для
  каждого HANDOFF, которым завершена Task. Второй Run, стартовавший с
  привязанной оценкой Readiness, блокирует завершение Operation даже со
  статусом COMPLETED. Входящая связь к источнику и исходящая от преемника
  блокируют свёртку независимо от старта по дополнительной связи. Поиск
  ограничен организацией, проектом, Operation и Task. Остановленный источник
  учитывается только для той же Task и Operation.
- `backend/tests/integration/postgres/native_handoff_scenario.py` проверяет
  три конфликтующие проекции через штатный consumer. Решение Manager
  принимается для Run, Task остаётся READY, события `task.completed` нет.
  Отдельная проверка вызывает штатную свёртку с действительным
  `task.completed` внутри той же транзакции. Operation остаётся RUNNING
  без `operation.succeeded`. После отката конфликтующих записей штатный
  HANDOFF завершает Task и Operation, пишет события, аудит и Outbox.
- Временные записи создаются только в изолированных PostgreSQL-транзакциях.
  Перед вызовом штатного кода восстановлены триггеры и роль `ai_res_api`.
  Данные сценария в основной ветке теста записывает прежний consumer.

Существующие правила завершения Task, API, схемы событий, роли и
миграции сохраняются. Реальные модели и egress в тесте не используются.

## Независимое ревью

- Code review проверило обе точки завершения, положительный контроль и
  соответствие негативов отдельным веткам запроса. MEDIUM устранён.
  Входящая связь использует отдельный Gate, чтобы тест не проходил за счёт
  условия второго стартовавшего Run. Повторное ревью подтвердило исправление.
- Security review подтвердило ограничения tenant, Task и Operation,
  причинную связь завершения и сохранение порядка блокировок
  assignment → Operation → Task/Plan. Отдельного теста конкурентного
  захвата блокировок в этом срезе нет.
- CRITICAL/HIGH и открытых замечаний по срезу нет.

## Проверки

macOS, Python 3.13.5, PostgreSQL 16.15 в тестовых контейнерах.
Native Temporal использует тестовый Gateway по ADR-333.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_plan_worker_result_consumer.py` | Exit 0, 36 passed in 120.41s. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 135.27s. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 16.56s. Сканер секретов — 0 находок. |
| `backend/.venv/bin/ruff check --no-cache backend/src/ai_res/application/plan_completion.py backend/tests/integration/postgres/native_handoff_scenario.py` и `git diff --check` | Exit 0. |

Открыты native-приёмка CONSULTATION по NCP-35, итоговый `pre-pr` и Linux CI.
