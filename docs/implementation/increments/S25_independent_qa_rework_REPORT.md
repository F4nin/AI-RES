# S25 — Независимый QA и rework

## Техническая приёмка G03 · 2026-12-03

**VERIFIED / DONE.** Независимый QA, rework и восстановление PRIMARY. Локальная приёмка и Linux-проверки
завершены в согласованном синтетическом объёме G03. [PR #40](https://github.com/F4nin/AI-RES/pull/40) влит в `main`.
[Общий отчёт о проверках](../groups/G03_WORK.md).

## ADR-341/342 · завершение после координации · 2026-12-03

Независимый QA дочерней CONSULTATION завершён в native Temporal.
Свёртка Task и Operation проверяет причинное завершение резерва:
сохранённый DENY либо точный принятый Result до передачи. Изолированные
HANDOFF и HANDOFF с тайм-аутом источника прошли с защищённой моделью QA.
Общая приёмка G03 открыта.
[Проверки и ограничения](../reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## NCP-37 · восстановление PRIMARY · 2026-12-03

Приватный DOC-091 v1.5 возвращает четыре связанных ID. На PostgreSQL
подтверждена точная квитанция уже применённого REWORK в активной
Operation. Temporal проверил потерю ответа, один модельный вызов и
replay. Включение после обновления Backend требует явной конфигурации
Manager. Этап IN_PROGRESS. [Проверки](../reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## ADR-337 · отказ Policy по HANDOFF · 2026-12-03

Отказ завершает точный не стартовавший резерв, связывает отмену с
событием DENY и оставляет исходный Run ответственным за Task. Проверены
отзыв полномочия преемника в той же транзакции, повтор, откат при сбое
аудита и свёртка после принятого QA. Статус этапа IN_PROGRESS.
[Команды, ревью и ограничения](../reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## Общая приёмка G03 · 2026-12-03

Task с принятым QA завершается после отклонённой заявки без дочернего Run. Открытое согласование остаётся блокером. На той проверке восстановление PRIMARY-квитанции в активной Operation было открыто.
Статус этапа IN_PROGRESS. [Команды, ревью и ограничения](../reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

## G-161 · обязательный независимый QA при создании Plan v2

Доверенная конфигурация связывает обязательный QA с действием рассмотрения
QA в точном назначении Manager. Непригодное назначение отклоняется при
проверке запуска, подготовке QA или обработке уже диспетчеризованного
QA. Native HANDOFF подтверждает завершение с полномочием, выданным при
создании Operation. [Проверки и независимое ревью](../reviews/G03_2026_12_01_G161_REVIEWS.md)

## Восстановление review при отложенном завершении Operation

**ADR-301 · 2026-11-29 · технический срез IN_PROGRESS.**
Ветка `feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff в `AI-RES-G02`. Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker Desktop 29.2.0 и закреплённый Temporal CLI dev server.

`manager_activities.py` сохраняет точное восстановление QA решения. При
отсутствии точной квитанции проверяет подписанную Operation текущего
назначения. Промежуточное состояние возвращает очищенную retryable ошибку.
Если уже сохранён `CANCEL_REQUESTED`, существующая подписанная команда
пытается подтвердить отмену. На терминальном состоянии Plan выполняет
прежнее точное подтверждение. Истечение бюджета относится к текущей
recovery Activity. Повтор модели и повтор записи решения отсутствуют.
`manager_workflows.py` делает терминальные состояния общими для Workflow и
Activity без изменений команд replay, API, схем и миграций.

| Команда из `backend` | Результат |
|---|---|
| `uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'real_plan_reviews_actual_result and primary'` | RED exit 1, 2 failed, 20 deselected. Случай первичного позднего завершения падал. Случай уже завершённой Operation не выполнял ожидаемую проверку в Activity. |
| `uv run --locked pytest -q tests/unit/test_manager_worker_review_activity.py tests/unit/test_manager_worker_review_workflow.py` | Exit 0, 34 passed, 0 skipped, 0.35 с. Чужая Operation отклоняется, незавершённая и ожидающая отмены дают retryable ошибку, подтверждённая отмена восстанавливается. |
| `uv run --locked pytest -q tests/unit/test_manager_worker_review_activity.py tests/unit/test_manager_worker_review_workflow.py tests/integration/temporal/test_manager_worker_review_workflow.py -k 'not late_coordination' --tb=short` | Exit 0, 55 passed, 1 deselected, 172 с. Replay и поздний терминальный статус проходят с единственным вызовом тестового Gateway. Отдельный сценарий поздней координации S24 исключён из целевого прогона S25. |

Независимый Python/Temporal review дал APPROVE, 0 открытых HIGH/CRITICAL.
Исправлены два замечания по промежуточным вариантам о native witness
и подтверждении отмены. Тесты на dev server проверяют историю и replay.
Изолированный полный native сценарий данной дельты и Linux CI итогового
SHA открыты. Нетерминальная потеря ответа для принятого REWORK требует
отдельной точной квитанции. При недоступности чтения review проверка
отмены ждёт восстановления чтения либо исчерпания текущего бюджета.
[Review](../reviews/G03_2026_11_29_REVIEWS.md#adr-301--восстановление-после-потери-ответа-review).

## Завершение Task и Plan после REWORK

**ADR-292 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`,
worktree `AI-RES-G02` с рабочим diff. Среда Darwin arm64, Python 3.13.5,
Docker 29.2.0. Целевые тесты используют PostgreSQL Testcontainers или pinned
Temporal dev server и синтетические разрешения/модельный Gateway.

- `plan_worker_result_consumer.py` и `plan_completion.py` проверяют цепочку от
  принятой доработки до исходной попытки в той же Task и Operation. Для каждого
  предка нужны причинное событие REWORK, точное назначение Manager, решение
  REQUIRE_REWORK, верификация и отдельно принятый QA FAIL. Для итоговой
  попытки нужен отдельно принятый QA PASS. Отчёты QA сохраняют свои вердикты.
  Прежние проверки версии Task, критериев, посторонних Run и открытой
  координации применяются при Task completion. Plan rollup сверяет
  approved items/DAG и допускает исторический REWORK_REQUIRED только внутри
  доказанной цепочки.
- После SUCCEEDED точные исторические submission и decision повторы проверяют
  причинный текущий `task.completed`, тот же assignment и действующую Policy.
  Повтор возвращает прежний результат без новых переходов. Действующие события,
  аудит и Outbox записываются существующими транзакционными путями.
- `manager_workflows.py` добавляет replay-safe проверку терминального статуса
  после потери ответа платной review Activity и точной WAITING-квитанции
  QA recovery. При продолжающейся Operation исходная ошибка сохраняется.
  Штатная доставка точной PRIMARY-квитанции до завершения фонового consumer
  остаётся отдельным незакрытым сценарием.
- Изменения используют действующие контракты, роли, схему БД и миграции.
  Покрыто независимым общим/Python, SQL/authorization и Temporal review.
  Открытых CRITICAL/HIGH в проверенной рекурсии и повторах нет.
  [Review](../reviews/G03_2026_11_28_REVIEWS.md#adr-292--завершение-после-rework).

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_plan_qa_execution.py -k 'rework_completion or live_execution' --tb=short` | Exit 0, 7 passed, 14 deselected. Включает один и два REWORK, guard устаревшей Task, QA отказ, сохранённый FAIL и повторы. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_plan_qa_execution.py tests/integration/postgres/test_plan_worker_result_consumer.py --tb=short` | Exit 0, 57 passed. Полные наборы PostgreSQL QA и result consumer. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_plan_qa_execution.py -k 'rework_completion and 2-False' --tb=short` | Exit 0, 1 passed, 20 deselected. Повтор двух REWORK после упрощения передачи тестового digest. |
| `cd backend && .venv/bin/pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py tests/unit/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 22 passed. Реальные истории Temporal и replay, включая потерю QA/PRIMARY-квитанции и активную Operation. |
| `make pre-push-fast` | Exit 0, 2356 passed, Ruff, mypy, 15 импортных ограничений. |
| `make contracts-check contracts-test` | Exit 0, 81 passed. Mirror, OpenAPI, AsyncAPI, JSON Schema, lint и совместимость. |
| `make infra-scan-secrets` | Exit 0, 0 findings. В тестах передаётся вычисляемый digest синтетического назначения. |
| `git diff --check` | Exit 0. |

Платные или внешние модельные вызовы отсутствовали. Допуск точного профиля,
classification/egress, бюджет, штатные Manager Activities readiness/coordination
и полный `make pre-pr` с Linux CI остаются условиями групповой приёмки.

## Назначенный readiness вход независимого QA

**ADR-291 · G03 IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`.
Срез изменил `manager_readiness_input.py`, `manager_readiness_control.py`,
`plan_qa_producer.py` и PostgreSQL-тесты `test_plan_qa_execution.py`,
`test_plan_worker_result_consumer.py`.
SHA-256 пяти путей и их содержимого на финальном срезе
`282c1cccf7b3feef0bce1b5f2bd8e6cb743f3ddbd520899ee05a188ac6dce3c6`.

Конфигурируемый NCP-32A выбирает QA после принятого хранилищем результата
актуальной попытки автора. Проверяются обязательство QA, отдельные
Definition/Context, текущие evidence, профиль и Policy. Выдаются только
критерии и разрешённые Requirement refs. Для opt-in назначения producer
принимает оценку после события результата и проводит независимый Gate.
Хэш и исходное решение PRIMARY позволяют вернуть существующую квитанцию
после старта. Новое PRIMARY-решение в этой фазе отклоняется.

DOC-089 v1.2, роли, схема БД и миграции сохранены. Изоляция конкурентного
повтора WorkerResult обеспечена блокировкой Operation до Task/Run.
Тесты используют PostgreSQL Testcontainers и тестовые Policy adapters.

| Проверка на Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0 | Результат |
|---|---|
| `make pre-push-fast` | Exit 0. 2 356 passed, 15 import contracts, 431 mypy scope. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_plan_qa_execution.py tests/integration/postgres/test_manager_readiness_control.py tests/integration/postgres/test_plan_worker_result_consumer.py -k 'plan_qa_execution or readiness or configured_rework' --tb=short` | Exit 0. 30 passed, 29 deselected до расширения проверки статусов QA. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_plan_qa_execution.py -k assigned_input --tb=short` | Exit 0. 3 passed, 15 deselected. Все три статуса Task, свежесть оценки, блокировки, точный повтор и запуск от штатного сканера. |
| `make backend-check` и `git diff --check` | Exit 0 на финальном срезе. |
| `make contracts-check infra-scan-secrets` | Exit 0. Шесть checks, 0 findings. |

[Независимые review и исправления](../reviews/G03_2026_11_28_REVIEWS.md#adr-291--отдельная-фаза-qa).
Полный Manager workflow, реальный допуск профиля, производное завершение
Task/Operation, общие pre-pr и Linux CI остаются открыты.

## Checkpoint 28 ноября · ADR-289/290

REWORK получает собственный хэш входа, решение после derivation и отдельный
повторный Gate при истёкшем lease. Старый ID решения конфликтует с новым
входом. Completion производных Task и Operation остаётся открытым.
[Общий отчёт и команды](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

## Отдельный Gate и dispatch повторной попытки

**ADR-288 · 2026-11-27 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
Configured Worker Execution Host сканирует REWORK в своём tenant,
namespace и точной привязке PlanVersion/hash/PlanItem и критериев.
Подготовка повторяет проверку перед записью событий, grant и бюджета.
Отдельный Gate связывает собственные evaluation, lease и dispatch нового
Run. Backend повторяет авторизацию и оценку в транзакции первого старта.
Вход использует PRIMARY с `parentWorkerRunId`. Повтор возвращает
закреплённый envelope под той же защищённой выдачей.

Обновлены `plan_primary_page.py`, `plan_primary_preparation.py`,
`plan_primary_producer.py`, `plan_worker_grant_policy.py`, `readiness.py`,
`readiness_dispatch.py`, `worker_dispatch.py`, `worker_execution_host.py`
и PostgreSQL тесты результата и listener. Используются действующие API,
контракты, события, миграции и роли. Scope и evidence внесены в ADR,
handoff, G03_WORK, status, gaps и traceability.

RED воспроизвёл отсутствие dispatch при готовых полномочиях REWORK.
Проверки включают неверный PlanItem до записи grant, отсутствие lease
при BLOCKED или ошибке оценки, автоматический технический повтор,
явную переоценку BLOCKED, смену Manager assessment между подготовкой
входа и подтверждением старта, точный повтор входа, отдельные grant и
evaluation дочерней попытки. ASGI-тест поднимает действующий lifecycle
listener, использует реальный PostgreSQL/роли, подписанный ar2 и
тестовую регистрацию выдачи Activity. Модель и native Temporal poll
не входят в этот тест.

Независимые reviewers выявили HIGH при выборе соседнего PlanItem и
MEDIUM при таймауте кандидата. Внесены точная привязка до выдачи
полномочий, обязательная привязка для вызовов producer, ограничение по
времени на кандидата и сохранение cursor. Повторное review новых
CRITICAL/HIGH не выявило.

Проверки выполнены на Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `make pre-push-fast` | exit 0, Ruff, mypy, 15 import contracts, 2356 passed, 3 предупреждения SDK. |
| `make contracts-check contracts-test infra-scan-secrets` | exit 0, 6 контрактных проверок, 81 passed, 0 findings. |
| `git diff --check` | exit 0. |

Целевой прогон PostgreSQL из `backend/` завершился с exit 0,
6 passed, 32 deselected, 0 failed, 0 skipped за 48.49 с после последней правки.

```sh
.venv/bin/pytest -q tests/integration/postgres/test_plan_worker_result_consumer.py tests/integration/postgres/test_worker_execution_host.py -k 'configured_rework or rework_preparation or owns_rework' --tb=short
```

Регрессия PostgreSQL по основным путям PRIMARY/QA, Gate, grant и listener
из `backend/`:

```sh
.venv/bin/pytest -q tests/integration/postgres/test_plan_primary_producer.py tests/integration/postgres/test_plan_worker_grant_policy.py tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_plan_worker_result_consumer.py tests/integration/postgres/test_plan_qa_execution.py tests/integration/postgres/test_worker_execution_host.py tests/integration/postgres/test_worker_verification.py --tb=short
```

Расширенный PostgreSQL-прогон: exit 0, 102 passed, 0 failed,
0 skipped за 242.33 с. Последняя дельта добавила проверку типа привязки и уточнила
проверку изоляции envelope. Для неё прошли целевой прогон выше,
Ruff и повторный mypy (429 файлов, exit 0).

Общие `make pre-pr`, Linux CI и доставка остаются частью приёмки G03. Открыты штатная переоценка
Manager, восстановление ранее READY после смены фактов, completion
производных Run, governed model authority и NCP-32A.

## Подготовка повторной попытки PRIMARY

**ADR-287 · 2026-11-27 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Проверен рабочий diff на HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
в `feat/g03-worker-execution`. Configured Backend scanner выбирает
последний REWORK активной Plan v2 Operation. Подготовка сверяет
точные PlanVersion, Task, ContextPackageVersion, WorkerDefinition,
назначение Manager, исходное решение REQUIRE_REWORK и причинный
переход `worker_run.derived`. Последняя READY assessment должна быть
сохранена позже derivation. Эта проверка повторяется в транзакциях
выпуска grant и записи бюджета. Повтор с обновлённой assessment на
том же назначении и неизменных входах переиспользует полномочия Run.
Устаревшая оценка, актуальная NOT_READY и устаревшая версия Plan
останавливают подготовку. Записаны стандартные event/outbox/audit.

Правки затронули `plan_primary_page.py`, `plan_primary_preparation.py`,
`plan_primary_producer.py`, `plan_worker_grant_policy.py` и
`test_plan_worker_result_consumer.py`. Используются действующие схемы и
runtime роли PostgreSQL. Изменение событий ограничено reason и
ссылкой на assessment в details существующего preparation event.
Публичный и внутренние API, контракты, миграции и параметры бюджета
сохраняются. Scope, статус и traceability отражены в ADR-287, handoff,
G03_WORK, IMPLEMENTATION_STATUS, KNOWN_GAPS и REQUIREMENTS_TRACEABILITY.

Независимое read-only review выявило два HIGH при работе с latest
assessment и попытках Gate, а также MEDIUM при смене версии Plan.
Исправления проверяют исходное неизменяемое событие PREPARING по
causation, допускают новую актуальную оценку для тех же входов и
сверяют текущую версию плана. Повторное review подтвердило исправления.
Тест использует сохранённые fixture
assessment и реальные роли PostgreSQL. Сквозной путь подписанной
переоценки из Manager workflow и новый первый Gate здесь не покрыты.

Проверки выполнялись на Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, в изолированном PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `make pre-push-fast` | exit 0, Ruff, mypy, 15 import contracts, 2356 passed, 3 предупреждения SDK. |
| `make contracts-check contracts-test` | exit 0, 6 validators, 81 passed. |
| `make infra-scan-secrets` | exit 0, 0 findings. |
| `git diff --check` | exit 0. |

PostgreSQL-прогон из `backend/`:

```sh
.venv/bin/pytest -q tests/integration/postgres/test_plan_primary_producer.py tests/integration/postgres/test_plan_worker_grant_policy.py tests/integration/postgres/test_plan_worker_result_consumer.py --tb=short
```

Итог PostgreSQL: exit 0, 52 passed, 0 failed, 0 skipped за 121.76 с.

Gate/dispatch повторной попытки, завершение производных Task, governed model
authority и NCP-32A остаются следующими зависимостями. Полный
`make pre-pr` со стеком и Linux CI относятся к общей приёмке G03.

## Завершение Operation по принятым задачам

**ADR-286 · 2026-11-27 · IN_PROGRESS.** На HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с текущим diff Backend
завершает opt-in Plan v2 по точной `plan-approved-items/1`. Под
блокировкой Operation он сверяет утверждённую человеком версию,
набор Task и DAG, последние события `task.completed`, причинные
результаты и решения Manager. Дополнительные или непринятые Task,
несовпадающие зависимости, незавершённый Run или дочерняя Operation
оставляют операцию активной. В положительном случае существующее
`operation.succeeded`, Outbox и аудит фиксируются в транзакции
последнего Task. Точный повтор уже принятого Run сохраняет результат.

Изменения в `plan_completion.py`, `plan_worker_result_consumer.py` и
`manager_workflows.py`, native allowlist маркера Temporal, тестах и
implementation документации. API, события, роли, схемы и история
миграций остаются совместимыми. Поле `resultRef` по существующему API
может оставаться пустым. Решение по требованиям и Baseline не создаётся.

Независимое read-only review проверило Policy scope, порядок DB locks,
точные подписи доказательств и replay. Найден разрыв позднего наблюдения
в Temporal. Patch добавляет одной фазе простоя дополнительное окно
проверки статуса с существующей 30-секундной частотой, без нового
сигнала, dispatch или модели. При завершении позднее этого окна
workflow может ждать существующий wake; общая terminal reconciliation
остаётся открытой. Повторное ревью новых HIGH/CRITICAL не выявило.

Охват ограничен полным успешным результатом opt-in Plan v2. Открыты
производные ветви, отклонённый QA, partial/failure/cancellation outcome
и реальный model authority. NCP-32A, full pre-pr, Linux CI и доставка
группы остаются открытыми.

В среде Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0 и изолированном PostgreSQL 16.15 выполнены из `backend/`:

```sh
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_plan_qa_execution.py -k live_execution
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_plan_execution.py tests/integration/postgres/test_plan_worker_result_consumer.py
.venv/bin/python -B -m pytest -q tests/unit/test_manager_worker_review_workflow.py
.venv/bin/python -B -m pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py
```

PostgreSQL: 4 passed, 11 deselected, exit 0. Проверены terminal status,
causation/Outbox, повтор и активная Operation при несопоставленной Task.
Первый RED дал 1 failed и 13 deselected, поскольку Operation оставалась
RUNNING. Регрессия materialization/reconciliation/results: 53 passed,
exit 0. Workflow unit: 15 passed, exit 0. В промежуточном fast-прогоне
старому unit test требовалась явная имитация отсутствующего Temporal
patch. Мок совместимости добавлен, финальный fast прошёл.
Temporal dev server: 5 passed, exit 0. Новый тест фиксирует появление
idle patch marker, наблюдение позднего Backend статуса без нового
dispatch и успешный replay. В fixture интервалы сокращены, а Backend
статус и Worker определяются тестовыми портами.

Из корня:

```sh
UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast contracts-check contracts-test infra-scan-secrets
docker build --target native-runtime -t ai-res/temporal-native:g03-operation-completion infra/temporal_auth_poc
git diff --check
```

Fast: 2356 passed, 3 прежних warnings, 15 import contracts, Ruff и mypy
PASS. Contracts: 81 passed и validators PASS. Secret scan: 0 находок.
Native build Go 1.27.4 /
Temporal 1.29.7 завершил обычные и runtime Go tests, build и
сверку закреплённых lock-файлов, exit 0. Digest локального образа
`sha256:0bacc08b0e4cbdc521e54c0c2fbb820be0ba03693dc1fba7f19e0da20aa1adb8`.

## Принятие результата QA Run по NCP-33A

**ADR-285 · 2026-11-27 · IN_PROGRESS.** Владелец утвердил вариант A.
На `96647370e090bf4ffba5319b6c84a844e8b90e9c` с текущим diff QA result
consumer по подписанному PostgreSQL событию атомарно сохраняет finding
и проецирует VALIDATING → REVIEW_PENDING. Новый private DOC-091 v1.2
POST принимает явное решение назначенного Manager по точному QA Run.
Для разрешённого PASS или FAIL принятый QA отчёт завершает QA Run, а
REQUIRE_REWORK даёт REJECTED и ESCALATE даёт UNVERIFIED. Приёмка авторского
результата выполняется отдельно. В тесте PASS штатный scanner затем
применяет отдельное решение по PRIMARY, и Task достигает COMPLETED.

Миграция 0126 добавляет явное действие в CHECK, tenant RLS, immutable
decision table и trigger точного binding. Миграция не выдаёт новое действие
старым назначениям. API получает SELECT/INSERT, Platform и Worker
не получают доступа. История, Audit и Outbox фиксируются атомарно.
API и private adapters используют существующий ar2, no-store и
отдельный action. Документ DOC-068 v1.15, DOC-091 v1.2, Registry,
mirror map и baseline manifest v1.19 синхронизированы.

Runtime использует отдельный `MANAGER_QA_RESULT_REVIEW` и явно переданный
trusted builder. Выдача нового действия требует opt-in Backend, режим по
умолчанию совместим с прежними Plan v2. Новая patch-gated Activity
восстанавливает точный ID уже записанного решения после неоднозначной
ошибки. Когда POST ещё завершает commit, read-only recovery повторяется
в существующем Activity schedule budget. Новый inference по неоднозначному
результату не создаётся. Native Go проверяет отдельный префикс recovery,
назначение, точные refs, лимиты и тип ответа.

Независимое read-only review выявило два существенных разрыва: потеря
квитанции и автоматическая выдача нового действия без QA builder.
Выдача переведена на opt-in, восстановление ограничено отдельной
бесплатной Activity. Открыты активация с реально допущенным model builder,
обработка отклонённого QA без бесконечного ожидания автора, производные
ветви и DAG/Operation outcome. NCP-32A ожидает решения. Прямые вызовы
провайдера, production-миграции, полный pre-pr и Linux CI не выполнялись.

Основание проверок — Darwin arm64, Python 3.13.5, uv 0.11.31, Docker
Desktop 29.2.0, PostgreSQL 16.15 Testcontainers, Temporal 1.29.7 и
Go 1.27.4 в закреплённой native сборке. Signed QA tests используют
синтетическую выдачу native receipt и тестовую Policy. Temporal
integration использует dev server и тестовый gateway.

Проверки из `backend/`:

```sh
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_plan_qa_execution.py -k live_execution -x
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_worker_qa_input.py tests/integration/postgres/test_manager_worker_review_control.py tests/integration/postgres/test_manager_worker_result_receipt.py
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migrated_schema_matches or snapshot or drift_is_detected or upgrade_from_empty or task_lifecycle_upgrade'
.venv/bin/python -B -m pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py
```

Целевой PostgreSQL: 3 passed, 11 deselected, exit 0. Покрыты
PASS/FAIL/REJECTED, запрет действия старым назначением, неверный Review,
exact replay и отдельное завершение PRIMARY/Task. Миграция и drift:
6 passed, 50 deselected, exit 0. Snapshot сначала сгенерирован отдельным
запуском; затем обычный drift подтвердил head 0126.
Регрессия Worker QA input и Manager review/receipt: 46 passed, exit 0.
Temporal: 4 passed, exit 0. Тест потери ответа моделирует отсутствие
decision ID при первом чтении, видимость commit при втором, один вызов
тестового gateway и успешный replay записанной истории.

Из корня:

```sh
UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast contracts-check contracts-test infra-scan-secrets
docker build --target native-runtime -t ai-res/temporal-native:g03-qa-decision infra/temporal_auth_poc
git diff --check
```

Fast и contracts exit 0: 2354 быстрых теста, 3 прежних warnings, 81
контрактный тест, 15 import contracts, 0 находок secret scan.
Native build exit 0: обычный и `temporal_runtime` Go test пакета
прошли, зависимости и lock hashes проверены. 99 записей manifest
сверены по размеру и SHA-256, `git diff --check` exit 0.
Digest локального образа:
`sha256:52d471d5acce2b2b3bc95ce50378cca064881445dcbdd3fd0bdc8a1452100bd7`.
Повторное независимое review закрыло найденные HIGH в данном срезе.

## Доменное завершение Task Plan v2

**ADR-284 · 2026-11-27 · IN_PROGRESS.** На `96647370e090bf4ffba5319b6c84a844e8b90e9c`
и рабочем diff G03 реализован ограниченный Backend-сценарий завершения Task
по корневому PRIMARY. Учитываются точная версия Task из Gate, критерии
утверждённого PlanItem, поддерживаемые методы проверки, неизменяемый Result,
явный вывод Manager о выполнении критериев, предшественники и состояние
точного QA Run. Незавершённая QA, другие попытки, coordination и ограниченная
верификация оставляют Task без терминального перехода.

Task проходит утверждённые состояния READY → SCHEDULED → IN_PROGRESS →
REVIEW_PENDING → COMPLETED в одной транзакции. Причины связывают события
Task с сохранёнными событиями WorkerRun, Outbox и аудит записываются атомарно.
Позднее завершение QA позволяет обоим сканерам подобрать прежнее решение
по точному terminal event PRIMARY. Повтор не создаёт ещё одно событие Task.

Изменены `plan_worker_result_consumer.py`, `plan_qa_execution.py`, реестр
и валидатор событий. Alembic 0125 расширяет CHECK истории Task для
существующих `task.started` и `task.completed`. Просмотренный SQL snapshot
изменён в одной строке. Старые записи, RLS, grants, публичные и внутренние
transport-контракты и mirrors совместимы. Миграция проверялась на тестовых
БД. Проверенная версия среды — Darwin arm64, Python 3.13.5, Docker Desktop
29.2.0, PostgreSQL 16.15-bookworm Testcontainers.

**Проверки.** Из `backend/`:

```sh
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_plan_worker_result_consumer.py -k task_completion
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_plan_worker_result_consumer.py tests/integration/postgres/test_plan_qa_execution.py
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migrated_schema_matches or snapshot or drift_is_detected or upgrade_from_empty or task_lifecycle_upgrade'
```

4 passed, 25 deselected, exit 0 в целевом сценарии Task. Проверены порядок
переходов, точные причины, соответствие AsyncAPI, повторы Result/решения,
поздний QA через сканер, отсутствие перехода при изменении версии Task
и при отсутствии подтверждения критериев. Первый RED дал 1 failed и
1 passed, exit 1. Миграции и drift — 6 passed, 50 deselected, exit 0,
включая upgrade 0124 → 0125 с сохранением Task history и smoke с пустой БД.
Snapshot был сгенерирован отдельно, итоговый drift выполнен без режима
генерации.

Общий PostgreSQL-прогон consumer/QA дал 41 passed, exit 0. После его
запуска отдельно добавлен тест повтора исходного Result для завершённой
Task и повторно проверен целевой набор из четырёх случаев. Из корня
`UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast contracts-check contracts-test infra-scan-secrets`
дал exit 0, 2353 быстрых и 81 контрактный тест, 15 import contracts,
0 находок сканера. Ruff, mypy и `git diff --check` прошли. В одном
промежуточном прогоне offline migration test выявил перенос строки в
новом CHECK. Проверка нормализует пробелы и по-прежнему требует точное
имя и число замен.

**Независимое ревью.** Read-only reviewer сначала выявил обход допустимых
Task states и отсутствие повторного выбора завершённого PRIMARY после QA.
Оба замечания исправлены и перепроверены. Открытый HIGH — штатный
`worker_review_consumer` сохраняет finding, но не завершает QA Run.
Положительные тесты явно моделируют завершённый QA Run, поэтому
реальный end-to-end mandatory QA ещё открыт.

Следующие работы внутри G03 — штатная финализация QA, completion для rework
и coordination, агрегирование DAG/Operation. NCP-32A ожидает решения владельца
для стандартных входов S22/S24. Общий G7/pre-pr/Linux CI и доставка остаются
после реализации состава группы.

## Проверка штатного QA-сканера · 2026-11-27

Интеграционный тест Worker listener дожидается QA dispatch от фонового
сканера и проверяет подписанный первый вход PRIMARY и QA. Убран
конкурирующий искусственный вызов `process_submission` из теста.
Связанный набор PostgreSQL — 20 passed. S25 остаётся IN_PROGRESS.
[Команды и границы проверки](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#возобновление-и-проверка-qa-listener).

## Checkpoint 2026-11-27 · ADR-277–283

Owned QA scanner/authority/Gate/content, Manager review и receipt recovery, post-submit/decision consumer.
Текущий пункт закрывается локальным WIP-коммитом, затем остановка по просьбе владельца.
Этап остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**: полный G7/pre-pr/Linux CI
не выполнен. [Общий отчёт со scope, API/миграциями, точными проверками и ограничениями](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).
[Независимые bounded reviews](../reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md).

**2026-11-24 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[Промпт](prompts/S25_independent_qa_rework.md) · [G03](../groups/G03_WORK.md).

## 1. Что реализовано

Backend записывает независимый Review, findings и первое раскрытие результата
автора отдельному QA Run, а также неизменяемый итог верификации конкретного
результата. Для урегулирования расхождений применяются детерминированный риск,
отдельная Policy и подтверждённые ссылки evidence.

## 2. Нормативная база

Spec v1.22 Add. v1.1 Inc. 15, DOC-007 v1.1, QA и rework из lifecycle,
DOC-023 и ADR-029. [Registry v4.1](../../architecture/AI_RES_Document_Registry_v4.1.md).

## 3. Файлы

| Файл | Изменение |
|---|---|
| `backend/src/ai_res/modules/worker_verification/decision.py` | Режимы верификации, риск и типы независимого evidence |
| `backend/src/ai_res/application/worker_{reviews,verification}.py` | Персистентные commands Review, disclosure и верификации |
| `backend/src/ai_res/db/migrations/versions/0075_*.py`, `0078_*.py` | Immutable Review, findings, disclosure и итог верификации |
| `backend/tests/unit/test_worker_verification.py`, `backend/tests/integration/postgres/test_worker_{reviews,verification}.py` | Поведенческие тесты, включая реальные tenant роли |

## 4. Контракты

Источники и результат связаны каноническими ссылками на версии. Публичный API
сохраняется. Штатная генерация QA Run и rework требует имеющейся схемы DOC-007.

## 5. Миграции

0075 (`a4907bc12d65`) и 0078 (`11daacbdcf70`) расширяют существующую схему.
При старте QA нужен собственный Gate. База связывает Review, disclosure,
результат и evidence с точными tenant/Run/Context refs. История сохраняется.

## 6. Техническое решение

ADR-206. История QA и первый disclosure хранятся отдельно от определения
итога Manager. Обязательная проверка evidence повторяется под блокировками.

## 7. Несогласованности

Случайный, чужой или архивированный evidence не подтверждает Review.
Раскрытие результата до подтверждённого старта QA блокируется. Самооценка
и Worker Risk оценка не предоставляют Manager права обходить ADR-029.

## 8. ECC

`qa_review` применил анализ требований, TDD и PostgreSQL проверки в реализации
S25. `readiness_review` независимо проверил позднюю SQL-привязку, первое
раскрытие при архивированном evidence и обязательное расхождение Manager/QA.
После правок добавлены PostgreSQL регрессии.
[ECC_USAGE](../ECC_USAGE.md).

## 9. Проверки

`cd backend && .venv/bin/pytest -q tests/unit/test_worker_verification.py tests/integration/postgres/test_worker_reviews.py tests/integration/postgres/test_worker_verification.py -rs` — 26 passed, 0 skipped, 16.80 с, exit 0, Python 3.13.5 и Docker 29.2.0. Миграции и среда общего среза приведены в [отчёте S23](S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03).

## 10. Авторизация

Проверены запрет того же Run или Context, изоляция tenant, отдельный
Gate для QA, раскрытие до старта, чужие и архивированные evidence,
PASS после FAILED Review и ограничение автоматического решения по риску.

## 11. Независимое review

Критерии и повторные проверки описаны в [Review G03](../reviews/G03_COORDINATION_AND_QA_REVIEW.md).
Итоговое независимое review всей цепочки остаётся открытым.

## 12. Ограничения

Открыты штатное формирование blind Context, планирование QA и rework в
Temporal, применение результата к Manager acceptance, проверка полного
контрольного цикла и наблюдаемости.

## 13. Документы

Обновлены [статус](../IMPLEMENTATION_STATUS.md), [handoff](../CONTEXT_HANDOFF.md),
[ADR](../ARCHITECTURE_DECISION_LOG.md), [traceability требований](../REQUIREMENTS_TRACEABILITY.md),
[traceability контрактов](../CONTRACT_TRACEABILITY_MAP.md) и [gaps](../KNOWN_GAPS.md).

## 14. DoD

Профильные unit, PostgreSQL, security cases и миграции имеют локальные
доказательства. Сквозные тесты QA/rework, полный G7 и общая приёмка открыты.

## 15. Продолжение

После штатного S23/S24 подключить первичную blind оценку, независимый QA
и новый Run для rework. Допуск человеческого approval сохраняется за IAM.

## Отдельный Run для доработки

**2026-11-24 · ADR-216 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`b983e3baf92924d509fdb49810a5b8dc622009dd3ba35a6f89161e8b5475036e`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- Миграция `0093_worker_rework_lineage.py` добавляет nullable
  `rework_source_event_id`. При новом `REWORK` PostgreSQL выбирает
  точное терминальное событие `REWORK_REQUIRED`, проверяет tenant,
  исходный WorkerResult, Review с уже записанными findings и допустимую
  Task lineage. После завершённой исходной Operation нужна новая
  корневая Operation и производная Task. История до 0093 сохраняется.
- `WorkerRunRepository.create` сохраняет `created` и
  `derived` в одном проектном потоке и связывает `derived`
  через causation с исходным terminal event. Отложенный owner-only
  trigger сверяет обе записи Outbox и создаёт аудит в той же транзакции.
  В журнал записываются идентификаторы. Штатные роли не получают право
  вызвать trigger или читать таблицу Outbox. HTTP и AsyncAPI сохраняют
  прежние форматы.
- Новый Run создаётся отдельно, затем проходит собственный Gate.
  Тест проверяет отказ исходного Gate для новой попытки и отдельную
  запись нового Result. Прежняя запись результата остаётся неизменной.
  Обновлены ACL audit, schema snapshot, тесты, ADR-216, handoff,
  status, gaps, паспорт G03, traceability и ECC.

| Проверка | Результат |
|---|---|
| Red/green | На 0092 три регрессии дали exit 1, включая допустимый ранее rework после `COMPLETED` и при пустых причинах. Первая команда на 0093 с подменой первого Outbox дала exit 0, 7 passed за 38.88 с, 37 deselected. |
| `make pre-push-fast` | Exit 0, 2103 passed за 39.64 с, 3 предупреждения OTel. Ruff, strict mypy 356 файлов, 15 import contracts. |
| Профильный PostgreSQL | Вторая команда ниже, exit 0, 87 passed за 198.91 с, 0 failed/skipped. Проверены существующая координация, QA, верификация, WorkerResult, WorkerNotice и транзакции Backend. |
| Миграции и роли | Третья команда ниже, exit 0, 6 passed за 94.43 с, 37 deselected. Пустая БД, 0092 → 0093, сохранение старой lineage, узкие права и RLS. |
| Схема | `make db-snapshot` — exit 0, один ожидаемый skip при записи. Четвёртая команда ниже — exit 0, 35 passed за 54.32 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 18.11 с, четыре Compose модели, 0 нарушений и находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_repositories.py -k rework_after_a_terminal_operation --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{repositories,worker_reviews,worker_verification,worker_coordination,worker_result_service,worker_notice_submission}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_coordination_upgrade_keeps_legacy_request or g03_completion_upgrade_preserves_prior_terminal_history or g03_quota_upgrade_preserves_protected_notice_authority or g03_rework_upgrade_preserves_prior_derivation or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Положительный сценарий использует сохранённый независимый Review,
Gate и результат QA. Источник решения о доработке задаётся в тесте.
Для `STANDARD` с отдельным Manager Review нужны запись и штатный
producer. Срез подтверждает Backend lineage и транзакцию, а runtime
Manager/Temporal, полный `make pre-pr` и Linux CI остаются частью
сквозной приёмки. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-216).
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Запись решения о доработке

**2026-11-24 · ADR-217 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`690fcfe82d4d7ecac7e1cfe1781366152e796b19be7aa53042425e15659c459c`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `WorkerRunRepository.transition` фиксирует QA-backed решение из
  `REVIEW_PENDING` или `QA_PENDING`. Точное серверное время
  используется для `occurred_at` и `finished_at`. Событие указывает
  идентификатор Manager, точный `reviewId`, коды причин и необходимость
  нового Run. Независимые findings служат evidence для отдельного решения.
- 0094 защищает запись с обеих сторон. Немедленный trigger отвергает
  событие без точной проекции, будущую дату и ещё отсутствующие findings.
  Отложенный owner-trigger сверяет исходное состояние, неизменность
  времени старта и Result, версию, историю и полный project Outbox.
  Факт решения и аудит записываются в той же транзакции.
- Scoped invoker-предикат Review общий для новой записи и lineage 0093.
  Forward migration сохраняет OID, владельца, ACL и настройки 0093.
  Хранящиеся терминальные решения не дополняются задним числом. В
  рамках среза ссылка Review находится в `details.reviewId`, дополнительные
  `EventSpec.refs` отвергаются до записи. HTTP и AsyncAPI остаются
  совместимыми с существующими контрактами.
- Изменены repository, Alembic, schema snapshot, ACL audit, PostgreSQL
  тесты, ADR, handoff/status, gaps, паспорт группы, traceability и ECC.

| Проверка | Результат |
|---|---|
| Red/green | До 0094 три targeted случая дали exit 1. Точная запись аудита отсутствовала, пропускались пустые причины, сбой аудита не блокировал переход. Первая команда на 0094 — exit 0, 10 passed, 37 deselected за 36.10 с. |
| `make pre-push-fast` | Exit 0, 2103 passed за 30.12 с, Ruff, strict mypy 357 файлов, 15 import contracts, 3 предупреждения OTel. |
| PostgreSQL | Вторая команда ниже, exit 0, 90 passed за 159.49 с, 0 failed/skipped. Проверены source decision и lineage, QA, verification, coordination, WorkerResult и Notice. |
| Migration и роли | Третья команда ниже, exit 0, 5 passed за 42.55 с, 39 deselected. Upgrade пустой БД и с 0093, старые решения, неизменная конфигурация защиты, ACL/RLS. |
| Схема | `make db-snapshot` — exit 0, ожидаемый skip режима записи. Четвёртая команда ниже — exit 0, 35 passed за 30.44 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 14.88 с, 4 Compose модели, 0 нарушений и находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_repositories.py -k rework_after_a_terminal_operation --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{repositories,worker_reviews,worker_verification,worker_coordination,worker_result_service,worker_notice_submission}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_quota_upgrade_preserves_protected_notice_authority or g03_rework_upgrade_preserves_prior_derivation or g03_rework_decision_upgrade_preserves_prior_terminal_history or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое ревью подтвердило исправления raw timing, неизменность
начала Run и закрытую форму evidence. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-217).

Положительный тест использует сохранённый независимый QA finding
и идентичность Manager, переданную тестовым доверенным Backend.
Штатная авторизация и доставка решения Manager Runtime, отдельный
семантический Review режима STANDARD и планирование в Temporal остаются
открыты. `make pre-pr` и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Доработка в режиме STANDARD

**2026-11-24 · ADR-218 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`63a798faa5875ad92fcbe248c0679e794f7d363d16d64fc9cf756ef7bebe5dca`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `backend/src/ai_res/application/worker_reviews.py` записывает отдельный
  Manager Review и возвращает прежнюю запись при точном повторе.
  Другой Manager, оценка или коды причин дают конфликт. Review связан с
  неизменяемым Result и точной ContextPackageVersion исходного Run.
- `0095_standard_manager_rework.py` добавляет append-only Review с `FORCE RLS`
  и атомарным аудитом. Переход из `REVIEW_PENDING` требует того же Manager
  и тех же кодов причин, отрицательной сохранённой оценки `STANDARD` с
  `LOW` и актуального контекста. Назначение QA, более новая оценка,
  разногласие и зарезервированные полномочия исключают этот путь.
- Проверка SQL сопоставляет точные ссылки манифеста и строк ContextPackage
  и блокирует активные корневые ресурсы при записи Review и принятии
  решения. Историческая lineage использует evidence на момент решения.
  Сохранённый QA finding сохраняет доступ к прежнему переходу при коллизии ID.
- По 0093 и 0094 используются существующие событие, project Outbox,
  аудит и связь с отдельным rework Run. Публичные API и форма событий
  сохранены. Upgrade с 0094 сохраняет прежние оценки и не создаёт Review
  задним числом. Добавлены PostgreSQL регрессии и обновлён schema snapshot.
- Обновлены ADR, handoff/status, gaps, паспорт G03, требования,
  traceability контрактов и журнал ECC. [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-218).

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Последовательный повтор — exit 0, 2103 passed за 14.45 с, 3 предупреждения OTel. Ruff, strict mypy 358 файлов, 15 import contracts. На одновременном прогоне с PostgreSQL один тест телеметрии достиг 5.18 с при лимите 5 с, exit 2, 2102 passed. Повтор выполнен с тем же кодом и исходным порогом. |
| PostgreSQL, фокус на верификации | Первая команда ниже. Exit 0, 17 passed за 21.34 с. Покрыты tenant RLS, точный повтор, stale и архивное evidence, коллизия ID с QA, прямой INSERT и конкурирующая блокировка. |
| Профильный PostgreSQL | Вторая команда ниже. Exit 0, 104 passed за 157.62 с, 0 failed/skipped. Проверены существующие QA, WorkerResult, WorkerNotice, координация и транзакции репозиториев. |
| Миграции и роли | Третья команда ниже. Exit 0, 4 passed за 44.46 с, 41 deselected. Пустая БД, upgrade 0093 и 0094, прежние функции и данные, отсутствие доступа runtime, аудит grants и RLS. |
| Снимок схемы | `make db-snapshot` — exit 0, один ожидаемый skip в режиме записи. Четвёртая команда ниже — exit 0, 35 passed за 35.79 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 16.89 с, четыре Compose модели, 0 нарушений и находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_worker_verification.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{repositories,worker_verification,worker_reviews,worker_coordination,worker_result_service,worker_notice_submission}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_rework_decision_upgrade_preserves_prior_terminal_history or g03_standard_rework_upgrade_preserves_verification_without_creating_review or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

В тестах идентичность Manager и классификацию `LOW` передаёт доверенный
Backend. Штатная команда требует авторизованного вызова из Manager Runtime,
детерминированного источника риска и текущей Policy. Подключение QA и
планирование rework в Temporal зависят от штатной композиции Plan v2 и
решений [NCP-23](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-23--передача-готового-worker-dispatch-в-plan-v2)
и [NCP-24](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-24--чтение-и-решение-по-заявке-координации-в-manager-runtime).
Полный `make pre-pr` и Linux CI относятся к общей приёмке группы.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Результат независимого QA из LangGraph

**2026-11-24 · ADR-219 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`dd14c564ff871aec43590224c1f71b119f459d08af84bc2b66d6941aab1a98c3`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `runtime/worker_reasoning.py` при `INDEPENDENT_QA` принимает четыре
  действующих исхода QA. Доверенный envelope задаёт роль и отличный
  от текущего родительский Run. В findings нужны точные ссылки на полные
  версии из входа. Отсутствие допустимых входных ссылок останавливает
  вызов модели. Дубликаты ключей, подмена refs и `PASS` с блокерами
  отклоняются до записи результата.
- `COMPLETED` фиксирует завершение проверки. Итог может содержать
  вопросы, ограничения или блокеры проверяемого результата. `QAOutcome`
  используется из `worker_contracts/models.py`. Прежний импорт из
  `modules/worker_verification/decision.py` сохранён.
- PostgreSQL-регрессия связывает результат LangGraph с сохранённым
  независимым finding, точной ContextPackageVersion и Gate. Повтор с
  сохранённым Result ID возвращает прежнюю квитанцию без вызова модели,
  записи и загрузки checkpoint. Модель, checkpoint storage, передача
  WorkerInput и HTTP-клиент в этом тесте заменены тестовыми адаптерами.
- Миграции, права, схемы API и событий сохранены. Обновлены ADR,
  status/handoff, gaps, паспорт группы, traceability, ECC и
  [независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-219).

| Проверка | Результат |
|---|---|
| Red/green | До исправления `test_worker_reasoning.py` дал exit 1, 7 failed и 13 passed. Отдельная регрессия на дубликат `outcome` воспроизвела ошибку, exit 1, 1 failed. Итоговые сценарии прошли в полном быстром наборе. |
| `make pre-push-fast` | Exit 0, 2120 passed за 15.74 с, 3 предупреждения OTel, Ruff, strict mypy 358 файлов, 15 import contracts. |
| PostgreSQL | Первая команда ниже, exit 0, 41 passed за 34.64 с. Проверены точные связи QA, Result, Context и Gate, сверка исходов и запись результатов. |
| Temporal | Вторая команда ниже, exit 0, 1 passed за 3.58 с, 3 deselected. Реальный Temporal dev server принимает повтор Start, отмену и replay Plan v1. Backend Activity использует тестовый адаптер. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 10.29 с, все валидаторы зелёные, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_reviews,worker_verification,worker_result_service}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/temporal/test_manager_workflows.py \
  -k test_plan_workflow_materializes_then_confirms_domain_cancellation --tb=short
```

Сверка по официальному Temporal Developer Skill показала, что штатный
Plan v1 покрыт replay, а native v2 тест использует тестовый Plan Workflow.
После подключения штатного назначения нужен replay истории v2 с разрывом
между commit QA Result и ответом Activity, новой попыткой на новом Worker
процессе и тем же Result ID. Срез не меняет команды Temporal.
[Temporal Developer Skill](https://github.com/temporalio/skill-temporal-developer)
[Руководство LangGraph по восстановлению](https://docs.langchain.com/oss/python/langgraph/persistence).

Открыты штатное QA-назначение, binding `runPurpose`, `parentWorkerRunId`
и `reviewId` в DOC-088 и сквозное выполнение через Manager/Temporal.
Полный `make pre-pr` и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Привязка защищённого допуска QA к Review

**2026-11-24 · ADR-220 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`d685ba829e93ff4bfb98a1599c2a64198a1d03b849679297cc1eb5a01216c1a9`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `application/worker_result_input_scope.py` сверяет `runPurpose`,
  `parentWorkerRunId` и `reviewId` с назначенным Review и ролью
  `QUALITY_ASSURANCE`. Несовпадающие идентификаторы, обычный purpose
  у независимого Run и пустое evidence отклоняются.
- Миграция `0096_worker_qa_input_scope.py` сохраняет `qa_review_id`
  в append-only снимке допуска. Составной FK связывает tenant, Review
  и QA Run. SQL сверяет lineage и фактические версии контекста, включая
  объект каждой ссылки и сохранённые checksum Source и Artifact.
  Семантический digest Requirement сверяет доменный Backend.
- Первый защищённый старт Plan v2 требует тот же scope и точные assignment,
  Gate и Context. Защищённый повтор проверяет этот снимок при уже
  действующем допуске receipt. Первая QA-запись и старт атомарны.
- Upgrade с 0095 сохраняет прежние строки. Защищённый повтор ранее
  запущенного native QA без `qa_review_id` закрывается. Обычные Run и
  прямой доверенный QA Backend сохраняют прежний порядок. SQL-функция
  повтора сохраняет OID, сигнатуру, owner, ACL и роль.
- Изменены PostgreSQL-тесты допуска, повтора и миграции, schema snapshot,
  ADR, status/handoff, gaps, паспорт G03, traceability и ECC. Формы
  DOC-007/088, API и событий сохранены.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-220).

| Проверка | Результат |
|---|---|
| PostgreSQL, допуск и смежные операции | Первая команда ниже. Exit 0, 59 passed за 108.33 с. Включены первый старт, Worker Backend resume, подмена evidence, старые QA и обычные scopes с 0095, checkpoint, Notice и Result. |
| Миграции, роли и схема | Вторая команда ниже. Exit 0, 37 passed за 34.84 с, 43 deselected. Пустая БД, RLS, ACL и drift 0. `make db-snapshot` — exit 0, один ожидаемый skip режима записи. |
| `make pre-push-fast` | Exit 0, 2120 passed за 15.32 с, 3 предупреждения OTel. Ruff, strict mypy 359 файлов и 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 10.90 с, все валидаторы зелёные, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_result_input_scope,worker_checkpoint_authority,worker_result_authority,worker_result_submission,worker_notice_submission,worker_reviews,worker_verification,worker_result_service}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema,migrations}.py \
  -k 'not test_migrations or upgrade_from_empty_reaches_head or worker_authority_has_no_native_or_worker_table_grants' --tb=short
```

Подтверждён DB-вход под реальными ролями и с тестовой выдачей Activity
receipt. Штатное назначение через Manager/Temporal и сборка blind-first
входа для подписанного `READ_INPUT` остаются открытыми. В следующем
срезе сборщик должен брать Review из сохранённого допуска и проверять
происхождение всех передаваемых полей и выдержек. Полный `make pre-pr`
и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Сборка blind-first входа QA

**2026-11-24 · ADR-221 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`eb62cd8faaf2f787e79b8f28ca9b8accc6f3cfed3bb7dfc5999965ef67abf0f6`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `application/worker_qa_input.py` формирует `WorkerRunEnvelope` для
  точного assignment, Gate, TaskVersion и сохранённого blind-first Review.
  Критерии из утверждённого PlanItem сверяются по PlanVersion и хешу.
  ID критериев детерминированы. Описание задачи, свободный текст плана
  и результат автора исключены из проекции.
- `application/context.py` объединяет формирование точных whole-version
  ссылок и ключей grant. Сборщик проверяет активность и digest контекста
  и сопоставляет все ресурсы с grant. `worker_result_input_scope.py`
  и `worker_input_policy.py` используют эти же правила.
- `readiness_dispatch.py` строит envelope после финальной сверки Gate
  в том же UoW, где пишет scope, `STARTING`, аудит и Outbox.
  Подставленный QA envelope отвергается при любом расхождении.
  Выдача этого envelope возможна после commit внешнего UoW.
- `test_worker_qa_input.py` проверяет утверждённые критерии, собственный
  контекст и независимость от свободного текста, реальные PostgreSQL
  права, native receipt и состояние `STARTING` с точным Gate и Review.
  Изменения относятся к внутреннему Backend, миграции неприменимы.
  Обновлены ADR, handoff/status, gaps, паспорт G03, traceability и ECC.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-221).

| Проверка | Результат |
|---|---|
| Целевой PostgreSQL | Первая команда ниже. Exit 0, 2 passed за 9.51 с. Подменённый envelope отклонён, серверный envelope возвращён, точный scope проверен после commit. |
| Профильный PostgreSQL | Вторая команда ниже. Exit 0, 69 passed за 76.94 с. Проверены обычные старты, Readiness Gate, resume, checkpoint, запись результатов и QA Review. |
| `make pre-push-fast` | Exit 0, 2120 passed за 12.08 с, 3 предупреждения OTel. Ruff, strict mypy 360 файлов и 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 7.67 с, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_worker_qa_input.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_qa_input,worker_result_input_scope,worker_checkpoint_authority,worker_result_submission,worker_reviews,repositories}.py --tb=short
```

Этот срез подтверждает сборку envelope и атомарный первый старт в
доверенном Backend с тестовой выдачей receipt. Для защищённого DOC-088
остаются scoped чтение первичного текста, точный вход на retry,
авторитетные параметры модели и выдача после проверки полномочий и commit.
Штатный QA через Manager/Temporal, полный `make pre-pr` и Linux CI
остаются частью общей приёмки. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Повторная выдача сохранённого входа QA

**2026-11-24 · ADR-222 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`02166354796108d281d0f4ac863ef5598977a2a3d10540f97c7a259a3ecb93ad`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `readiness_dispatch.py` и `worker_result_input_scope.py` сохраняют
  валидированный `WorkerRunEnvelope` при первом каноническом QA-старте
  вместе с `STARTING`, аудитом и Outbox. Откат старта убирает снимок.
- Миграция `0097_worker_qa_envelope_replay.py` (`c9a3277b0097` после
  `6ab2f09c0096`) добавляет nullable `qa_envelope` без backfill. Триггер
  сверяет весь JSON с неизменяемыми Review, PlanItem, Context и назначением.
  Снимок сохраняет существующие append-only и FORCE RLS. Строки без
  envelope сохраняют прежний допуск общего resume resolver.
- `worker_input_authority.py` получает вход по новому подписанному
  `READ_INPUT` после проверки ar2, nonce и Policy. В короткой транзакции
  повторно сверяет текущие receipt, Gate, grant и Context. Узкая функция
  возвращает сохранённый JSON и ID существующего QA Result. `EXECUTE`
  ограничен Worker Backend. Контрактный JSON проверяется перед выдачей.
- `grants_audit.sql`, схема, `test_worker_qa_input.py`,
  `test_worker_result_input_scope.py` и `test_migrations.py` покрывают
  права, устаревшую выдачу, подмену JSON, откат, совместимость и историю
  схемы. Публичный API, DOC-088 и schema mirror сохраняют прежние версии.
  Обновлены ADR, handoff/status, gaps, паспорт G03, traceability и ECC.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-222).

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0. Один `skipped` в режиме записи snapshot. Повторная проверка дрейфа вошла в проверочный PostgreSQL-прогон. |
| Профильный PostgreSQL | Exit 0, 114 passed, 43 deselected за 135.86 с. Проверены переход с прежней версии и из пустой БД, postflight, grants/RLS, неизменяемость, штатные проверки checkpoint/Result/Notice и QA. Прогон начат до добавления обработки внутренней ошибки Pydantic в reader. |
| Целевой QA на итоговом коде | Exit 0, 2 passed за 11.87 с. Реальная роль, ar2 и Policy, точный повтор с существующим Result ID, подмена полей, откат, отзыв grant и закрытое табличное чтение. |
| `make pre-push-fast` | Exit 0, 2120 passed за 14.02 с, 3 предупреждения OTel. Ruff, strict mypy на 361 файле и 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 8.86 с, 0 находок. `git diff --check` — exit 0. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_qa_input,worker_result_input_scope,worker_checkpoint_authority,worker_result_authority,worker_result_submission,worker_notice_submission,worker_reviews,repositories,schema_drift,agents_execution_schema,migrations}.py \
  -k 'not test_migrations or upgrade_from_empty_reaches_head or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_worker_qa_input.py --tb=short
make pre-push-fast
make contracts-check contracts-test infra-scan-secrets
git diff --check
```

Штатный HTTP `READ_INPUT`, первый старт под ограниченной ролью, scoped
чтение первичного текста и утверждённые параметры модели остаются открыты.
Планирование в Temporal зависит от решения о NCP-23. Полный `make pre-pr`
и Linux CI относятся к итоговому срезу группы. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Приватный HTTP-повтор входа QA

**2026-11-25 · ADR-223 · S25.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`d35b84c46f91adfcbca0be3905bb0c9506290a575357ae699e6a05ea11cf8d14`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `api/worker_checkpoints.py` и `api/serve_worker_checkpoints.py` подключают
  `POST /internal/v1/worker-runs/{workerRunId}/input` на существующем
  приватном listener при явной конфигурации доверенного resolver и DOC-007.
  `platform/worker_runtime_contract.py` содержит общий DTO с Worker-клиентом.
- `application/worker_qa_input_delivery.py` проверяет срочное подтверждение
  параметров по каноническому envelope и точному grant. ID профиля,
  classification, egress, бюджет и лимиты сверяются на сервере. `budgetScope`
  собирается из доверенных Run/grant. Заголовок `Cache-Control: no-store`
  и текущая схема DOC-088 проверяются в ASGI через штатный клиент.
- `application/worker_input_authority.py` повторно проверяет полномочия
  после завершения resolver и читает grant вместе с envelope под блокировками.
  Миграция `0098_worker_qa_input_delivery.py` (`5c44e7810098` после
  `c9a3277b0097`) добавляет узкий `EXECUTE` для Worker Backend с
  обновлением grants audit и snapshot. Она аддитивна и не меняет данные.
- Реальный PostgreSQL-тест покрывает подпись, точный ответ и Result ID,
  выключенный маршрут, неверные параметры, истечение разрешения и отзыв
  grant во время resolver. Аудит подтверждает изоляцию SQL-ролей.
  Версии нормативных и публичных контрактов сохранены. Обновлены ADR,
  handoff/status, gaps, паспорт G03, traceability и ECC.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-223).

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, один `skipped` для записи snapshot. Проверка дрейфа повторена в профильном прогоне. |
| Целевой QA PostgreSQL/ASGI | Exit 0, 3 passed за 19.91 с. Тест использует реальный PostgreSQL и локальный тестовый источник model permit. |
| Профильный PostgreSQL | Exit 0, 23 passed, 43 deselected за 71.63 с. Upgrade с предыдущей и пустой БД, drift, grants/RLS, QA scope и регрессии Worker. После корректировки теста отдельно повторён upgrade: exit 0, 2 passed, 5 deselected за 15.43 с. |
| `make pre-push-fast` | Exit 0, 2120 passed за 14.37 с, 3 предупреждения OTel. Ruff, strict mypy на 363 файлах и 15 import contracts. После уточнения тестового значения Ruff повторён на изменённых тестах. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 7.81 с. На расширенной матрице тестов сканер принял вычисление лимита за строковый секрет. Вычисление вынесено в переменную, повторный scan — 0 находок. `git diff --check` — exit 0. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_worker_qa_input.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_result_input_scope,worker_checkpoint_authority,worker_result_authority,worker_result_submission,worker_notice_submission,schema_drift,migrations}.py \
  -k 'not test_migrations or upgrade_from_empty_reaches_head or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_worker_result_input_scope.py -k 'upgrade_preserves' --tb=short
make pre-push-fast
make contracts-check contracts-test infra-scan-secrets
git diff --check
```

Модельный профиль в ответе — снимок из срочного permit. Перевод точной
Activity в `RUNNING`, первый старт, provenance первичного текста,
штатный resolver и проверка живого профиля, маршрута и бюджета перед
вызовом остаются открыты. HTTP-восстановление существующего Result ID
требует действующего permit. Полный `make pre-pr` и Linux CI отнесены
к общему срезу, где все части G03 связаны и принято решение по NCP-23
для передачи назначения. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Выбор модели для выдачи входа QA

**ADR-229 · 2026-11-25.** Добавлен конкретный resolver для существующего
приватного `READ_INPUT` уже начатого независимого QA. Доверенный Backend
явно задаёт UUID и версию профиля, классификацию, egress, версию бюджета,
purpose и лимиты. Подписанная попытка и grant проверяются до чтения
реестра. Resolver получает неизменяемые факты grant, сроки и хеш
конверта. Загрузка реестра выполняется вне транзакции Worker.

Финальное чтение применяет миграцию `ccf82de30102`. Она подтверждает
актуальную версию и approval профиля, допустимые классификацию, egress,
`CHAT`, выходной лимит и оставшийся срок. Чтение выполняется после
блокировок текущего QA-допуска. Результат QA определяется повторным
чтением, поэтому ответ может содержать только действующую ссылку.
Итоговая сверка срока учитывает credential, grant, permit и lifecycle.

Изменены `worker_qa_input_delivery.py`, `worker_input_authority.py`,
PostgreSQL-тест `test_worker_qa_input.py`, снимок схемы и аудит grants.
Новая SQL-функция использует точечное разрешение существующей Worker
Backend-группы. Данные и исторические миграции не переписываются.
Публичные контракты, DOC-088 и формат HTTP-ответов сохранены.
Обновлены ADR, статус, handoff, gaps, трассировка, паспорт G03 и ECC.

PostgreSQL-тесты используют настоящий реестр и подписанный HTTP-вход.
Проверены точное совпадение маршрута и запреты для другого grant scope,
версии, классификации, egress или бюджета. Если профиль снимается с
эксплуатации после чтения реестра, клиент получает `404` без конверта.
Недоступность загрузки даёт `503` без раскрытия данных. Тест исходного
callback сохраняет сценарий отзыва grant и получения текущего Result ID.
Два независимых ревью проверили SQL, классификацию отказов и минимизацию
данных. Исправлены замечания о lifecycle, callback и сроке ar2.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-229).

Проверенный рабочий diff ветки `feat/g03-worker-execution` поверх
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Среда Darwin arm64,
Python 3.13.5, Docker 29.2.0, PostgreSQL 16.15.

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, 1 ожидаемый skip при генерации. Снимок затем проверен без режима обновления. |
| PostgreSQL, пять файлов | Exit 0, 34 passed за 60.67 с, 43 исключены фильтром. Проверены обновление пустой БД, сохранение прежней readiness history, drift, RLS и grants. |
| `make pre-push-fast` | Exit 0, 2135 passed за 13.77 с, 3 предупреждения OTel. Ruff, mypy 368 файлов, 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 7.80 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, 0 находок сканера. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_qa_input,assigned_worker_model_budget,model_registry,schema_drift,migrations}.py \
  --tb=short -k 'not test_migrations or upgrade_from_empty or upgrade_preserves_prior_readiness'
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

Явная штатная конфигурация с утверждённым профилем, штатный первый
старт, Plan v2 и координация остаются открыты. Финальное чтение проверяет
профиль при выдаче метаданных. Перед вызовом модели действует отдельная
Policy и проверки шлюза. Общая приёмка группы, полный `pre-pr` и Linux CI
предстоят после реализации штатной композиции.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**


## Общая проверка исторического старта QA

После утверждённого перехода к атомарному `RUNNING` общий прогон
показал, что фикстуры бюджета QA по-прежнему ожидали `STARTING`
и вручную переводили Run в `RUNNING`. Тесты на head используют
реальный подписанный атомарный старт и проверяют его результат.
Тесты обновления до head отдельно записывают историческую схему и
подтверждают два условия. Исторический `STARTING` не получает
резерв. Ранее открытый hold можно рассчитать после обновления, а
допуск к повторной отправке по этому hold отклоняется.
Код схемы, SQL-права и продуктовый lifecycle этим исправлением
фикстур не расширены.

Ветка `feat/g03-worker-execution`, база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`
и рабочий diff. PostgreSQL 16.15, Python 3.13.5, Darwin arm64.

| Проверка | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_assigned_worker_model_budget.py --tb=short` | Exit 0, 30 passed. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_agents_execution_schema.py --tb=short` | Exit 0, 32 passed. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_audit_platform_schema.py --tb=short` | Exit 0, 15 passed. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_worker_qa_input.py` | Exit 0, 4 passed. |

Списки ожидаемых таблиц и агрегатов остаются точными. Они включают
`execution.assigned_worker_model_hold_bindings` и
`WORKER_COORDINATION_REQUEST`. Независимый review проверил
исторические сценарии, контроль привязки и отсутствие ослабления gates.
[Ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-238).

## Первый подписанный вход независимого QA

ADR-245 расширяет общую транзакцию первого входа ADR-244. Backend
определяет тип по сохранённой lineage точного WorkerRun. Для
`INDEPENDENT_REVIEW` он строит blind-first конверт из точного Review,
утверждённых критериев и закреплённых evidence refs. Первый QA-вход
требует явного включения в `WorkerInputStart.purposes` и отдельной
политики модельного допуска. Конфигурация PRIMARY-only продолжает
отклонять первичный QA.

Модельный допуск проверяется до подтверждения RUNNING. Доменная
транзакция повторно сверяет Gate, receipt, тип, профиль и фактически
записанный QA-конверт. При отказе rollback сохраняет WAITING_FOR_GATE,
а при конкурентном старте повтор получает тот же immutable конверт.
Контракты DOC-007/DOC-088, миграции и SQL grants остались прежними.

Проверены устаревший receipt, отсутствие QA-конфигурации, отказ допуска
и устаревшая версия модели, точный Review и отказ при видимом результате
автора. Конкурентные запросы получают одинаковый ответ при одном
событии worker_run.started. Ответ не содержит текста результата автора,
общего плана или изменённой Task. [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23s25--adr-245)
не выявило блокирующих замечаний.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff ADR-245.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL
16.15 (Testcontainers). SHA-256 `worker_input_start.py` =
`8ac150f175be4a343260d8b15ad632d1718b649cf1803aeab9ae61fdb5135798`,
`worker_qa_input_delivery.py` =
`170582237037598c79ec8fd9b6041c8f7554d47bfacb1c738955728224027a29`,
`test_worker_qa_input.py` =
`4b9010c38fd44844223e623be73a88f4d1da44344a7c415bed3d2081bbbaf7df`.

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_worker_qa_input.py \
  tests/integration/postgres/test_repositories.py \
  tests/integration/postgres/test_assigned_worker_model_budget.py \
  tests/integration/postgres/test_worker_verification.py \
  tests/integration/postgres/test_worker_reviews.py
```

| Команда | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 118 passed, 0 failed/skipped, 159.67 с. |
| Из `backend`: `uv run --locked pytest -q tests/integration/postgres/test_worker_qa_input.py tests/integration/postgres/test_repositories.py -k 'first_signed_qa_http or http_first'` | Exit 0, 3 passed, 58 deselected, 16.69 с. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 385 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test` | Exit 0, шесть статических проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

HTTP проверен через ASGI с подписанными запросами и
существующими PostgreSQL-ролями. Штатные назначение QA из решения
Manager, обработка результата, rework и общий native поток остаются
открытыми. Полный `make pre-pr` и Linux CI относятся к приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Обработка подписанного результата QA

ADR-246 подключает обработчик сохранённых `worker_run.result_submitted`
v1 к приватному Backend listener `delivery-control`. Он запускается
при явном `worker_review_findings: true` и допуске `PLAN_EXECUTION`
в манифесте со списком tenant scopes. По идентификатору сохранённого
события Backend сверяет точный WorkerResult и checksum, запуск и
подтверждённый Gate, назначение Plan v2 и blind-first Review. Запись
finding через существующий recorder повторно проверяет evidence и
атомарно записывает finding и audit. Повтор и конкурентная обработка
используют сохранённый finding. Manager acceptance и rework выполняются
отдельно.

У обработчика своя метрика с низкой кардинальностью. В журнале отказа
записывается класс ошибки. Ошибка БД, тайм-аут или поддерживаемый
доменный отказ отдельной записи позволяют продолжить обработку
страницы. Запись проверяется повторно после прохода. Миграций,
новых SQL grants, DTO и версий событий в этом срезе нет.

Подписанный HTTP-сценарий PostgreSQL использует подготовленное
назначение QA. Он проверяет запись точного результата, изоляцию проекта
и namespace, отсутствие результатов для неизвестного события,
один finding и audit после конкурирующих обработчиков, а также
состояние `RESULT_SUBMITTED` перед самостоятельным решением Manager.
[Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-246)
подтвердило исправление задержки страницы и отсутствие блокирующих
замечаний. Фактический запуск в общем native стеке остаётся открытым.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff ADR-246.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `worker_review_consumer.py` =
`47fad796f9b9b66eef050fc16152eed69e292d3e0d1c8d643807e59fd4f418e5`,
`serve_assigned_delivery.py` =
`595cd87341a195b2073d2a99ae51d191ff9158f82bd98f04a816148cd4790b41`,
`test_worker_qa_input.py` =
`6f2851943a8e428b400ae4968c102164f7020afe3de8db76af56eb1556f29af2`.

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_worker_qa_input.py \
  tests/integration/postgres/test_worker_result_submission.py \
  tests/integration/postgres/test_worker_reviews.py \
  tests/integration/postgres/test_worker_verification.py
```

| Команда | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 34 passed, 0 failed/skipped, 63.16 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 386 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test` | Exit 0, шесть статических проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

Штатное назначение из решения Manager, композиция rework и общий
native сценарий остаются открытыми. Полный `make pre-pr` и Linux CI
для рабочей версии ADR-246 не запускались. Они требуются при приёмке
полной цепочки G03. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка запуска обработчика QA через delivery-control

В `backend/tests/integration/postgres/test_worker_qa_input.py` добавлен
сценарий `configured-listener`. После подписанного `STORE_RESULT` он
запускает штатный `create_listener` с временным манифестом tenant scope.
При отсутствии `worker_review_findings` задача не запускается. При
явном включении она самостоятельно записывает finding для точного
результата и события. Выход из ASGI lifespan отменяет задачу.
Повторное чтение и проверки PostgreSQL подтверждают один finding,
один audit и состояние `RESULT_SUBMITTED`. Существующие сценарии
конкурентного запуска обработчиков и изоляции tenant и namespace
сохранены.

В тесте используются реальные PostgreSQL и роль `ai_res_api`.
Temporal connect заменён точечным test double и DB engine использует
локальный тестовый транспорт без TLS. Проверки native Temporal, сетевого
TLS и полного Compose-профиля ещё нужны. Продакшен-код, API,
контракты, миграции и права в этом срезе не изменялись. Документация
обновлена в handoff, status, gaps, traceability, ECC и паспорте G03.
[Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#проверка-lifespan-delivery-control)
выявило синхронную пробу в асинхронном цикле, заменённую запросом через
tenant UoW.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers). SHA-256 `test_worker_qa_input.py` =
`2372a749455759cc7b5258920c52a4dd6bc39b3847ccc935a66828bf2ea9a0eb`.

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_worker_qa_input.py \
  tests/integration/postgres/test_worker_result_submission.py \
  tests/integration/postgres/test_worker_reviews.py \
  tests/integration/postgres/test_worker_verification.py
```

| Команда | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 35 passed, 0 failed/skipped, 67.01 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, 386 файлов mypy и 15 проверок import-linter. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

`make pre-pr` и Linux CI остаются проверками общей цепочки G03. Для
штатного первичного запуска остаётся NCP-27. Для S25 следующие шаги
включают защищённое назначение из решения Manager, rework и native
проверку композиции. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Атомарное применение STANDARD-решения Manager

ADR-247 добавляет `apply_standard_manager_rework` в
`backend/src/ai_res/application/worker_reviews.py`. Внутренняя команда
получает уже авторизованную личность Manager и точные Review и оценку.
Она атомарно сохраняет Manager Review, аудит, переход исходного Run
в `REWORK_REQUIRED` и существующее событие v1 в проектный Outbox.
При отказе savepoint откатывает и Review, и его аудит. Блокировка
исходного Run сериализует повтор и конкурирующее назначение QA.

Команда сверяет действующую допустимость STANDARD и LOW-risk. Новый
запрос отклоняется при наличии независимого QA с тем же идентификатором.
Точный повтор возвращает ссылку на исходное событие. Сверяются его
корреляция и данные на момент решения, включая случай более поздней оценки.
Тест отдельно создаёт производный Run через существующий репозиторий.
Он имеет собственный ID, связан с исходным событием и остаётся CREATED
до отдельного Gate. Исходный WorkerResult сохраняется.

API, версии сообщений, схемы БД и SQL grants сохранены. Тесты
подключают внутреннюю команду в доверенном tenant UoW. Штатный
авторизованный вызов из Manager Runtime и автоматическое планирование
производного Run ещё нужны. Обновлены ADR, handoff, status, gaps,
паспорт, traceability и ECC. В [независимом ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-247)
блокирующих замечаний нет.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `worker_reviews.py` =
`e274a35f9a25b5cab83a3d7621398bcf254eecc64a7c4461473f5ccf661e4445`,
`test_worker_verification.py` =
`a956b8e036db2640f06733b65c98f92847d0929c40809a3f45d9e0f8edd22222`.

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_worker_verification.py \
  tests/integration/postgres/test_worker_reviews.py \
  tests/integration/postgres/test_worker_qa_input.py \
  tests/integration/postgres/test_worker_result_submission.py
uv run --locked pytest -q tests/integration/postgres/test_worker_verification.py \
  -k 'atomic_and_replayable or qa_id_collision'
```

| Команда | Результат |
|---|---|
| Первая PostgreSQL-команда | Exit 0, 36 passed, 0 failed/skipped, 76.16 с. До добавления дополнительных проверок аудита и Outbox в одном тесте. |
| Вторая PostgreSQL-команда | Exit 0, 2 passed, 16 deselected, 0 failed/skipped, 7.48 с. Финальный diff. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, 386 файлов mypy, 15 проверок import-linter. |
| `make contracts-check contracts-test` | Exit 0, шесть проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

Полный `make pre-pr` и Linux CI для ADR-247 не запускались. Они входят
в общую приёмку G03 после подключения штатной цепочки. Первичный запуск
по-прежнему зависит от NCP-27. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Создание производного Run по решению о доработке

ADR-248 добавляет `backend/src/ai_res/application/worker_rework.py`.
Доверенная команда получает уже авторизованный `NewWorkerRun` и точный
идентификатор сохранённого `worker_run.rework_required` v1. Tenant scope,
исходный Run и его последнее событие сверяются в PostgreSQL. Correlation
и causation производных событий берутся из сохранённого решения.

Блокировки берутся по порядку Operation, затем исходный Run. В READ
COMMITTED ожидающая транзакция после блокировки повторно читает
потомков. Точный кандидат получает прежний ID, другой кандидат
получает конфликт. Репозиторий сохраняет события, Outbox и аудит.
Вызовы команды дедуплицируются. Существующий прямой репозиторий для
других call sites сохраняет свои гарантии и ограничения.

После завершённой исходной Operation сохраняется требование новой
корневой Operation и производной Task. Новый Run создаётся в CREATED
без result или старого Gate. PostgreSQL отклоняет попытку использовать
Gate исходного Run. Его результат, история и статус сохраняются.
API, версии контрактов, миграции и SQL grants не менялись.

[Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-248)
выявило зависимость от snapshot при конкурентном повторе. После
исправления добавлен отрицательный PostgreSQL-сценарий с REPEATABLE READ.
Блокирующих замечаний нет. Обновлены ADR, handoff, status, gaps,
паспорт, traceability и ECC.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `worker_rework.py` =
`5a43e598a32baa6e6743e9363ec593facfd3aeb18bbd22eae9fb6b97cff6da01`,
`test_worker_verification.py` =
`43f0243fdda377dc3ff4dacd49ff881833ade9a334951eb9dac9c41e237c7acc`,
`test_repositories.py` =
`d8cc21d35c692196b1d044df1e805e9c2fae3f75517943284a17a5f8548cd4d2`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_repositories.py \
  tests/integration/postgres/test_worker_verification.py \
  tests/integration/postgres/test_worker_reviews.py tests/integration/postgres/test_worker_qa_input.py
uv run --locked pytest -q tests/integration/postgres/test_worker_verification.py \
  tests/integration/postgres/test_repositories.py -k 'atomic_and_replayable or rework_after_a_terminal_operation'
```

| Команда | Результат |
|---|---|
| Первая PostgreSQL-команда до проверки уровня изоляции | Exit 0, 90 passed, 0 failed/skipped, 129.62 с. |
| Вторая PostgreSQL-команда до проверки уровня изоляции | Exit 0, 11 passed, 62 deselected, 13.02 с. |
| Вторая PostgreSQL-команда на финальном diff | Exit 0, 11 passed, 62 deselected, 12.67 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 387 файлов, 15 проверок import-linter. |
| `make backend-check` на финальном diff | Exit 0, Ruff, mypy 387 файлов, 15 проверок import-linter. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок и 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Штатный producer кандидата, авторизованный вызов из Manager Runtime
и native планирование с новым Gate остаются открытыми. Полный
`make pre-pr` и Linux CI входят в общую приёмку после подключения
штатной цепочки. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Отдельная начальная оценка Gate для доработки

ADR-249 добавляет в `backend/src/ai_res/application/readiness.py`
доверенный путь начальной оценки из CREATED. Backend принимает точный
сохранённый rework event, новый снимок и проверки. Блокировки Operation
и Run проверяют RUNNING и соответствие сохранённому rework решению.
Подготовка, события запроса с фактическим ID оценки, завершение и аудит
сохраняются в одной транзакции. Запросы старше истории Run и будущий
`evaluated_at` отклоняются. Время запроса совпадает в обоих агрегатах.

PostgreSQL проверяет отказ для неактивной Operation, чужого decision ID
и устаревшей версии Task. Два конкурентных запроса дают одну оценку,
а второй получает отказ перехода. `BLOCKED` сохраняет результат проверки
без старта, grant и dispatch. Выдача входа и живые факты для штатного
READY остаются открытыми. API, версии контрактов, миграции и SQL grants
сохранены. Обновлены handoff, status, gaps, traceability, ADR и ECC.

[Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22s25--adr-249)
проверило атомарность, блокировки и временной порядок. Замечание об
инверсии времени запроса и завершения исправлено. Для формы защищённого
первого входа добавлен
[NCP-28](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-28--защищённый-первый-вход-worker-для-доработки)
со статусом PROPOSED. Представление rework в DOC-007 не менялось.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `readiness.py` =
`7b382fa3ab89b7a51321636b574b902b5a934cce7bfff2134c3480f82d3bbe17`,
`test_worker_verification.py` =
`2ae195cd5296c30bcad4f3d223f881ebee7ab38e1278285596726b1bd1288057`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_repositories.py \
  tests/integration/postgres/test_worker_verification.py \
  tests/integration/postgres/test_worker_reviews.py tests/integration/postgres/test_worker_qa_input.py
uv run --locked pytest -q tests/integration/postgres/test_worker_verification.py -k atomic_and_replayable --tb=short
```

| Команда | Результат |
|---|---|
| Первая PostgreSQL-команда | Exit 0, 90 passed, 0 failed/skipped, 129.92 с. |
| Вторая PostgreSQL-команда | Exit 0, 1 passed, 17 deselected, 6.59 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 387 файлов и 15 проверок import-linter. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок и 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI требуются при общей приёмке G03.
Штатный первый вход доработки зависит от NCP-28. NCP-27 остаётся
предложением для передачи решения о первичном запуске.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Защищённый PRIMARY для доработки

Владелец утвердил NCP-28. ADR-256 и 0115 применяют одну проверку
изначального неизменяемого решения во время подготовки входа,
записи и повтора конверта. Сохранённые обычные PRIMARY и
координационные назначения используют прежнюю форму.

Случай `http_rework` в `test_repositories.py` создаёт реальное
решение с независимым Review и новый Run на собственном одобренном
PlanItem. Подписанная выдача и конкурентный повтор получают один
конверт. В нём точный родитель и входные ссылки нового назначения.
PostgreSQL отклоняет отсутствующего и ошибочного родителя. Отдельно
проверены stale Gate, границы текущей Activity, отдельный grant,
резервирование и списание двух бюджетов с тестовым транспортом.
Штатные rework producer, native QA/rework и отдельный допуск реальной
модели сохраняются. [Сводка G03](../groups/G03_WORK.md).

## Отказ противоречивого QA PASS

ADR-259 возвращает отказ для `PASS` с блокерами при входе WorkerResult.
Backend также отказывает при формировании finding. Исторический
finding остаётся в истории, его `PASS` не участвует в новой оценке.
READ COMMITTED и блокировка исходного Run синхронизируют назначение QA
и решение. Оценка без точной ссылки на уже назначенный Review остаётся
`UNVERIFIED` до рассмотрения Review. В 149 целевых unit/PostgreSQL случаях
проверены история, обе границы признания результата и явный отказ
для REPEATABLE READ. [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#приёмка-штатной-цепочки-g03).
