# G03 · S24 · неоднозначный и цепной HANDOFF перед независимым QA

**2026-12-01 · ADR-332.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. G03 и S24 остаются IN_PROGRESS.

## Изменения и границы

`manager_readiness_input.py` считает стартовавших преемников по точной
связи исполнения, запроса, решения Manager и оценки, использованной
на первом старте. Tenant, Operation, Task, PlanItem и назначение
Manager входят в выборку кандидатов. Определение и Context проверяются
после проверки единственности. Входящий HANDOFF источника и исходящий
HANDOFF самого преемника блокируют вход QA, включая случай, когда
предыдущее звено цепочки связано с другим назначением Manager.

`native_handoff_scenario.py` проверяет штатное завершение одношагового
HANDOFF и два отказа селектора. Второй стартовавший преемник использует
другой Context. В цепочке только последнее звено соответствует текущему
Manager. Для отрицательных проверок синтетические записи изолированы
в PostgreSQL-транзакциях с откатом. Запрос выполняется под
`ai_res_api` с tenant-контекстом. Эти случаи проверяют выбор для входа
QA и оставляют отдельную проверку свёртки Task и Operation для
неоднозначной сохранённой истории.

Wire-форматы, миграции, роли и схема данных сохраняют совместимость.
Независимые read-only code review и security review проверили SQL scope,
порядок фильтрации, цепочки и изоляцию фикстуры. CRITICAL/HIGH и
блокирующих замечаний нет.

## NCP-35

В закреплённом Temporal v1.29.7 получение статуса Workflow читает
mutable state под блокировкой Workflow. Policy Backend должна
получать один признак для конкретной попытки. Внутренние структуры
Temporal содержат scheduled event ID, номер попытки и данные начала.
Стандартный ответ `DescribeWorkflowExecution` этого полного
сопоставления не передаёт. Heartbeat сверяет точные параметры,
но изменяет состояние Activity. Штатный маршрут CONSULTATION
по-прежнему выключен. Для следующего среза требуется отдельное
чтение точной native-попытки под блокировкой Workflow и проверка
её закрытия между наблюдением и выдачей. [Describe Temporal v1.29.7](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/describeworkflow/api.go) · [Task token Temporal v1.29.7](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/proto/internal/temporal/server/api/token/v1/message.proto) · [Heartbeat Temporal v1.29.7](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/recordactivitytaskheartbeat/api.go)

## Проверки

macOS, Python 3.13.5, PostgreSQL 16.15 в тестовых контейнерах.
Native Temporal использует тестовый Gateway по ADR-333.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_manager_readiness_control.py tests/integration/postgres/test_plan_worker_result_consumer.py` | Exit 0, 43 passed in 135.35s (0:02:15). |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 134.84s (0:02:14). |
| `make -j1 pre-push-fast infra-scan-secrets && git diff --check` | Exit 0, 2402 passed, 3 warnings in 18.61s. Сканер секретов — 0 находок. |

Открыты native-приёмка CONSULTATION, итоговый `pre-pr` и Linux CI.
