# S22 — Readiness Gate

## Техническая приёмка G03 · 2026-12-03

**VERIFIED / DONE.** Readiness Gate, текущий Plan и финальная revalidation. Локальная приёмка и Linux-проверки
завершены в согласованном синтетическом объёме G03. [PR #40](https://github.com/F4nin/AI-RES/pull/40) влит в `main`.
[Общий отчёт о проверках](../groups/G03_WORK.md).

## ADR-342 · Gate дочерней CONSULTATION · 2026-12-03

Точный PlanItem проходит Gate из `WAITING_FOR_DEPENDENCY`. Записаны
`operation.resumed` и связанный Audit. Назначение публикуется по отдельной
Policy. PostgreSQL и изолированный native сценарий подтверждают границу.
[Проверки и ограничения](../reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## Общая приёмка G03 · 2026-12-03

Первый вход и dispatch lease отказывают при публикации новой версии Plan после READY. Проверены текущий счётчик Plan и отсутствие записи scope при отказе.
Статус этапа IN_PROGRESS. [Команды, ревью и ограничения](../reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

**ADR-291.** Назначенный NCP-32A вход поддерживает отдельную оценку QA
после точного сохранённого результата авторской попытки.
[PostgreSQL evidence и ограничения](S25_independent_qa_rework_REPORT.md#назначенный-readiness-вход-независимого-qa).

## Назначенная оценка Readiness в Manager Runtime

**ADR-293 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Среда Darwin arm64, Python 3.13.5, Docker 29.2.0;
native Docker build использует Go 1.27.4, Temporal 1.29.7 и закреплённые lock-файлы.

- `manager_readiness_reasoning.py`, `manager_activities.py`, `assigned_manager.py`
  и `platform_control_client.py` связывают действующие read/write DOC-089 v1.2
  с опциональным доверенным model route. Activity сверяет вход повторно после
  получения маршрута. LangGraph принимает только типизированное мнение, ссылки
  выбираются из выданных Requirement versions. Backend пишет решение и отдельно
  вычисляет Gate. Реальные вызовы провайдера и бюджет не включались.
- `manager_workflows.py` передаёт digest, точное назначение и UUID решения.
  Выход до модели допускает повтор бесплатной проверки. После неоднозначной
  ошибки результат сверяется дальнейшим чтением Backend, а тот же digest
  исключается из платного вызова в этом Run Workflow. Gateway отключает
  транспортный retry и fallback для данного запроса. Прежние вызовы Gateway
  сохраняют настройки профиля.
- Native schedule/poll/completion проверяют точный Plan v2, format digest,
  UUID квитанции и один attempt. Legacy и расширенный dispatch lookup
  принимаются как две точные формы. В native список добавлены маркеры
  восстановления lease ADR-289, терминального recheck ADR-292 и оценки ADR-293.
- Новых HTTP полей, миграций, прав и зависимостей нет. Обновлены ADR, handoff,
  статус, паспорт G03, traceability и ECC review. Пин схемы и Platform roles
  используются существующие.

| Команда | Результат |
|---|---|
| `make pre-push-fast` | Exit 0, 2 366 passed, три прежних предупреждения, Ruff, mypy и 15 import contracts. |
| `cd backend && .venv/bin/pytest -q tests/unit/test_manager_readiness_reasoning.py tests/unit/test_llm_gateway.py --tb=short` | Exit 0, 76 passed. Типизированный ответ, stale snapshot, foreign evidence, fallback, временный отказ Policy/route и единственная транспортная попытка на BOUNDED profile. |
| `cd backend && .venv/bin/pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 10 passed. Реальный dev server, refs-only history, прежние истории, stale-then-current input и потерянная квитанция. Platform и Gateway используют тестовые порты. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_manager_readiness_control.py tests/integration/postgres/test_plan_qa_execution.py -k 'readiness or assigned_input' --tb=short` | Exit 0, 10 passed, 18 deselected. Точный assignment, текущие данные и отдельный вход QA. |
| `docker build --target native-runtime -t ai-res/temporal-native:g03-assigned-readiness-final infra/temporal_auth_poc` | Exit 0, Go tests с обычными и runtime tags, проверка lock-файлов и сборка. ID образа `sha256:965e6bf9bdb1fa6dae3a79cc56777be826bfee84e6f1e8e36296db6cf38aa71d`. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок контрактов, 81 passed, 0 findings. |
| `git diff --check` | Exit 0. |

Независимые code/Python, security, совместимость Temporal и fail-closed
проверки выполнены. Замечания HIGH по native payload и недоступности
Policy исправлены. [Review](../reviews/G03_2026_11_28_REVIEWS.md#adr-293--readiness-в-manager-runtime).

Открыты полная штатная приёмка readiness с защищённым native server, Policy и
согласованным профилем/egress/бюджетом, а также восстановление после недоступности
дольше существующего окна polling без нового wake. Следующий срез S24 включает
доставку событий и их обработку одновременно с активным WorkerRun.
Полный pre-pr и Linux CI относятся к общему завершению G03.

## Checkpoint 28 ноября · ADR-289/290

Configured Backend переоценивает незапущенный PRIMARY с истёкшим lease.
Ошибка evaluator откладывает кандидата и продвигает курсор. NCP-32A
связывает подписанное решение с SHA-256 входа, Policy и evidence.
[Общий отчёт и команды](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

## Checkpoint 2026-11-27 · ADR-277–283

Авторитетные acceptance/completeness/risk/runtime источники и финальная транзакционная ревалидация.
Текущий пункт закрывается локальным WIP-коммитом, затем остановка по просьбе владельца.
Этап остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**: полный G7/pre-pr/Linux CI
не выполнен. [Общий отчёт со scope, API/миграциями, точными проверками и ограничениями](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).
[Независимые bounded reviews](../reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md).

## Явная повторная оценка PRIMARY

**2026-11-26 · ADR-276 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`plan_primary_gate.py` и `plan_primary_producer.py` проводят явную
переоценку текущей `BLOCKED` или `EVALUATOR_ERROR` по ID, сохраняя
историю и точный grant/budget. Ошибка вычисления Rules записывается
отдельно от бизнес-исхода; при сбое хранения транзакция прерывается.
`plan_worker_grant_policy.py` различает проверку существующего grant
для Gate и выдачу. `plan_primary_page.py` и `plan_approval_consumer.py`
восстанавливают техническую ошибку с задержкой существующего интервала,
до истечения grant/Run. Отзыв grant во время записи бюджета,
конкурентная оценка и снятие WorkerDefinition не останавливают сканирование.
При уже записанном бюджете producer откатывает попытку зафиксировать другой
grant. `readiness.py` допускает отсутствующий отпечаток лишь в неуспешном
сценарии: некорректная сохранённая схема фиксируется как `OUTPUT=FAIL`.
Сбой явной переоценки `BLOCKED` аудируется с сохранением текущего отказа.
API, wire-события, миграции и роли прежние.

HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий отпечаток
вне `docs/implementation/`: `aa9615ec6d51871f8612af8d2f1900a8546c90a90031052a2b95761a1b9e9f36`
(292 пути). Darwin arm64, PostgreSQL 16 Testcontainers. `make pre-push-fast`
exit 0: 2141 passed, 3 warnings, 402 файла mypy, 15 import contracts.
Целевая команда PostgreSQL из ADR-275 ниже: exit 0, 45 passed, 0 skipped.
RED воспроизведён для ошибки Rules, обоих первых повторных входов,
конкурентных сканеров, снятия определения, отзыва grant перед фиксацией
бюджета и невалидного output schema. Ошибка вычисления инъецирована; UoW,
история, Policy, audit и ledger проверены на PostgreSQL. `git diff --check`
и `python3 -B infra/scripts/scan_secrets.py` — exit 0, находок 0.

Независимое blind-first read-only review выявило проблемы доступности
сканера и устаревшей модельной привязки. Исправления retry, конкурентного
сканирования, недействительной схемы, потери полномочий, защиты привязки
бюджета и аудита проверены целевыми тестами; повторное review итогового
diff ещё требуется. Открыта сериализация deprecation профиля модели:
существующий trigger защищает только `FLASH_OBSERVED`, а на этапе
подготовки обычный Backend читает Model Registry без прав на row lock.

Предыдущий `make backend-test` на ADR-275 завершился по 600-секундному
таймауту (exit 143), показав 6 сбоев без итоговой сводки.
`env PYTEST_ADDOPTS='-x --tb=short' make backend-test` на промежуточном
diff остановился на `test_readiness_evaluation_and_canonical_events_commit_together[BLOCKED-blocked-resume_budget_other_grant-2]`:
exit 2, 1286 passed, 1 failed, 4 skipped. Fixture запрашивал один и тот же
grant дважды; после ADR-274 это возвращает тот же ID. Fixture теперь
создаёт отличающийся по разрешённому действию grant и проверяет разные ID
до вызова Gate. На diff с фиксом (`1f3efdd33aa93950fb834a414ff72f325ff4b2ea5c5d82e5a1b38b2c554654f2`,
292 пути, тот же HEAD) повтор
`backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q --tb=short backend/tests/integration/postgres/test_repositories.py -k readiness_evaluation_and_canonical_events_commit_together`
дал exit 0, 61 passed, 26 deselected. Ruff из `backend/` для этого файла
и `git diff --check` — exit 0. Полный backend-набор перезапущен с `-x`.
Полный `pre-pr`, Linux CI и доставка G03 не выполнялись.

## Первый fail-closed Gate в Plan v2

**2026-11-26 · ADR-275 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`plan_primary_gate.py` связывает подготовленный PRIMARY с существующей
транзакционной записью Gate. `plan_primary_page.py` и
`plan_approval_consumer.py` запускают этот путь при явном
`primary.lease_lifetime_seconds`; сканирование не переоценивает
`BLOCKED`. В `rules.py` выделено общее получение типизированных фактов
запечатанного Context; `worker_dispatch.py` и `plan_primary_producer.py`
используют общий запрос Policy для выдачи и ревалидации grant.

Проверены: реальное число элементов Context, отсутствие применимого
обязательного правила, правило с обязательствами, расхождение суммы/лимитов
конфигурации с ledger, штатная запись `BLOCKED` без lease/dispatch, отсутствие
повторного выбора закрытой оценки и полностью подготовленного Run при
выключенном Gate. PostgreSQL fixtures работают через `ai_res_api`; данные
SYSTEM rule задаются только в одноразовой тестовой БД. Public/private API,
события, миграции и права доступа в этом срезе не менялись.

HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`; рабочий отпечаток вне
`docs/implementation/`: `9741b4cc05eb56e3f1ae6d11ae838c47d753a6e0f189506e33b760f55b4723f4`
(292 пути). Darwin 25.6.0 arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16 из digest-pinned Testcontainers fixture.

```sh
make backend-check
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q --tb=short \
  backend/tests/integration/postgres/test_plan_primary_producer.py \
  backend/tests/integration/postgres/test_plan_worker_grant_policy.py \
  backend/tests/integration/postgres/test_manager_readiness_control.py \
  backend/tests/integration/postgres/test_worker_budget.py \
  backend/tests/integration/postgres/test_worker_reviews.py
git diff --check
```

Статика exit 0: Ruff, mypy 402 файлов, 15 import contracts. PostgreSQL:
exit 0, 36 passed, 0 failed, 0 skipped. RED наблюдался для числа элементов,
выбора кандидата при отключённом Gate и несовпадения лимитов. Общий
`make backend-test` запущен, его результат ещё не установлен.

Открыто: источники `COMPLETENESS`, предзапускного `RISK`/QA, методов
проверки критериев и `RUNTIME`; при непустом tool scope нужен отпечаток
живого Tool Registry. Вызов явной переоценки и обработка ошибки evaluator
в producer ещё не соединены с существующими командами повторной оценки.
Положительный dispatch, сквозные S24/S25, полная локальная приёмка,
независимое review и Linux CI остаются впереди.

## OpenCode · идемпотентный grant и подготовка budget

**2026-11-26 · ADR-274 · технический срез, IN_PROGRESS.** После ADR-273
реализованы `PlanWorkerGrantPolicy` и `PlanPrimaryProducer`. Policy сверяет
последнее READY-решение Manager, активное назначение Plan v2, запечатанный
Context и ACL, активную WorkerDefinition, действия, точные версии tools и
одобренный профиль. Producer вызывает существующие candidate/preparation
команды, повторно проверяет Policy в финальном tenant UoW и устанавливает
лимит. Выдача grant сериализована advisory lock и возвращает существующий
действующий scope; конфликтная история отклоняется. Повтор с новым расчётным
TTL не продлевает действующий грант. Повтор после сбоя budget завершает
лимит без нового grant.

`PlanApprovalSchedule.primary` содержит явные модель, classification/egress,
budget profile, grant lifetime и limits. Начальный PRIMARY не получает tools.
Срез не создаёт ReadinessEvaluation, lease или dispatch: источники остальных
проверок Gate остаются следующей работой. Миграции и контракты не менялись.
Observability ограничена существующим bounded counter
`ai_res.plan.primary_authority.prepared` без high-cardinality labels.

Проверки на HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` и рабочем diff:
`make pre-push-fast` exit 0 (Ruff, mypy 401 файлов, 15 imports, 2141 passed,
3 warnings); `backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml
-q backend/tests/integration/postgres/test_plan_primary_producer.py
backend/tests/integration/postgres/test_plan_worker_grant_policy.py
backend/tests/integration/postgres/test_worker_budget.py` — 12 passed;
`.../test_platform_manager_commands.py .../test_manager_readiness_control.py` —
9 passed; `git diff --check` exit 0. Отпечаток исходников вне implementation
docs `bbf0fb87596489c6c2a03e3d6943424f1584b1cb34950df0dbfa2b04e7f430f5`.
Новых независимых review, полного pre-pr и Linux CI не было.

**2026-11-24 · IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.**
[Промпт](prompts/S22_readiness_gate.md), [паспорт G03](../groups/G03_WORK.md).

## 1. Что реализовано

Реестр из 15 кодов агрегирует результаты Backend. Пропуск даёт FAIL,
дубликат и повреждённый verdict дают `EVALUATOR_ERROR`. Оценка Manager
обязательна и привязана к конкретному Run, Task, Plan/PlanItem, ContextPackage,
версии политики и evidence refs. Снимок даёт канонический SHA-256,
сравнение требует полного повторного результата. Репозиторий сохраняет
оценку и проверки с отдельной историей и Outbox. Композиция Backend также
обновляет указатель WorkerRun и событие связи. GET отдаёт короткую историю
под `worker_run.read` и RLS. При выдаче dispatch lease Backend сверяет
текущую Task, точные PlanItem и решение человека, завершённость
предшественников, целостность manifest ContextPackage, активную
WorkerDefinition и зарегистрированную схему результата. Первый старт
требует повторной проверки в той же транзакции. Привязка к native Activity
и живым источникам Policy, grant, бюджета и оценки Manager остаётся открыта.

## 2. Нормативная база и Registry

Внешние S14/S15/S17/S18/S19/S21 подтверждены на `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
DOC-002 §7/§27.2, DOC-006 §21.2, DOC-055 v1.7, DOC-056 v1.1, DOC-057,
DOC-061 §14 и DOC-008 v1.7 определяют текущий срез. Действуют ADR-023/052/186.

## 3. Файлы

`backend/src/ai_res/modules/readiness/` содержит реестр, снимок и запись.
`backend/src/ai_res/application/readiness.py` связывает запись с WorkerRun.
`backend/src/ai_res/api/read_api.py` и `modules/readmodel/queries.py` добавляют
историю. Миграции 0056–0058 и `backend/ops/postgres/schema_snapshot.sql` фиксируют
расширение БД. Новые contract versions зеркалируются из `docs/architecture/`.
Тесты находятся в `backend/tests/unit`, `backend/tests/contract` и postgres suite.

## 4. API, контракты и события

`GET /api/v1/worker-runs/{id}/readiness-evaluations` возвращает `items` и `page`.
Error-совместимый вариант `application/vnd.aires.readiness-history.v1+json`
возвращает nullable `outcome`/`evaluatedAt` для `EVALUATOR_ERROR`. Запрос с
явным требованием legacy JSON получает 406, если страница содержит такую ошибку.
DOC-008 v1.7 добавляет `com.aires.worker_run.created.v1` и пять событий
`com.aires.readiness_evaluation.*.v1`. Legacy-компоненты проходят сравнение.

## 5. Миграции и данные

0056 добавляет историю, FORCE RLS, привязку Outbox к точной оценке и
её WorkerRun/Task, и проверяет outcome у новых `EVALUATOR_ERROR`. 0057
хранит lease. 0058 привязывает output hash и требует действующую lease при
первом старте. Зафиксированы пары запусков, уже начатых до 0058. История
сохранена. Schema snapshot обновлён из временной PostgreSQL.

## 6. Самостоятельные технические решения

ADR-186/187 задают полный реестр, запись и lease. История ошибки использует добавочный media
type, чтобы legacy клиенты сохраняли прежний JSON contract. Отдельная
строка cursor/version для событий даёт независимый sequence и оставляет
ReadinessEvaluation неизменяемой.

## 7. Несогласованности

Владелец утвердил NCP-20, OD-22, scope NCP-21 и NCP-04. NCP-11 закрыт на
уровне каталога. NCP-09 сохраняет свой scope. Прежние версии контрактов сохранены.

## 8. ECC

Применены planner/architect, Python/TDD и verification checklists. Независимые
code/Python/type/test и security/silent-failure review охватывали агрегатор,
snapshot, контракт и границы чтения/записи. Фактический охват приведён
в [журнале ECC](../ECC_USAGE.md) и [review](../reviews/S22_READINESS_AGGREGATION_REVIEWS.md).

## 9. Проверки

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, ветка
`feat/g03-worker-execution`, рабочий diff. 53 изменившихся пути вне
`docs/implementation/`, SHA-256 `de01ce3d258d4a983d77ec0ab699ff47b448ad67d759f87db61736a100778e71`
по отсортированным парам path и SHA-256 содержимого. Среда Darwin arm64,
Python 3.13.5, uv 0.11.31, Docker 29.2.0 и закреплённый PostgreSQL 16
в изолированном Testcontainers.

| Gate | Команда и результат |
|---|---|
| G1/G2/G4 | `make pre-push-fast` exit 0. Ruff, strict mypy 296 файлов, import-linter 15 kept, pytest 2049 passed, три предупреждения OTel, 0 failed/skipped. |
| G4 | `make contracts-check` exit 0. Mirror, OpenAPI включая DOC-088, AsyncAPI, JSON Schema, Spectral, compatibility успешно. `make contracts-test` exit 0, 51 passed. Проверены 79 путей Registry и hash manifest. |
| G3/G5/G6 | PostgreSQL набор ниже, exit 0, 232 passed, одно предупреждение SQLAlchemy `xid8`, 0 failed/skipped. Upgrade empty/0055, сохранение legacy evidence, drift и аудиты ролей/RLS прошли. |
| G3/G5 | Повтор после точечной дельты результата и приватного метода, `backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q backend/tests/integration/postgres/test_worker_result_service.py backend/tests/integration/postgres/test_repositories.py -k 'proposal_target or exact_output or canonical_events'`, exit 0, 5 passed, 29 deselected. |
| G3 | `backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q backend/tests/integration/temporal/test_operation_workflow.py`, exit 0, 14 passed, 0 failed/skipped. Изолированная проба Worker переносит refs, replay проходит. |
| G1/G5 | `make infra-check`, `make infra-scan-secrets`, `git diff --check` exit 0. Четыре варианта Compose по 22/22/22/24 services, 0 нарушений. Скан секретов 0 findings. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py \
  backend/tests/integration/postgres/test_agents_execution_schema.py \
  backend/tests/integration/postgres/test_repositories.py \
  backend/tests/integration/postgres/test_read_api.py \
  backend/tests/integration/postgres/test_worker_result_service.py
```

`make db-snapshot` exit 0, ожидаемый skip при генерации. После обзора SQL
drift прогнан в штатном режиме. Ранние ошибки проверки draft constraint и
табличного inventory устранены в 0056 и соответствующем тесте.

### Продолжение · ADR-189

HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, ветка
`feat/g03-worker-execution`, рабочий diff после 0061. 59 путей вне
`docs/implementation/`. SHA-256
`a4284b5464e3527f36a356c6a0e4445415f44d0ecd401896a41976be47042ecc`
по отсортированным именам (UTF-8 с разделителем NUL) и бинарным SHA-256
содержимого. Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15-bookworm с digest из Compose в Testcontainers.

| Gate | Команда и результат |
|---|---|
| G1/G2/G4 | `make pre-push-fast` exit 0. Ruff, strict mypy 299 файлов, import-linter 15 kept, pytest 2049 passed, 0 failed/skipped, 3 предупреждения OTel. |
| G4 | `make contracts-check contracts-test` exit 0. Mirror, OpenAPI, AsyncAPI, JSON Schema, lint, compatibility и 51 contract test passed, 0 failed/skipped. |
| G3/G5/G6 | Набор ниже exit 0, 124 passed, 0 failed/skipped, 1 предупреждение SQLAlchemy `xid8`. Upgrade от empty/0058, сохранение исторических запусков, grants/RLS и drift прошли. |
| G5/G6 | `make infra-scan-secrets` и `git diff --check` exit 0, 0 находок. `backend/.venv/bin/alembic -c backend/alembic.ini heads` exit 0, один head `4d51e6c9839a`. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py \
  backend/tests/integration/postgres/test_repositories.py \
  backend/tests/integration/postgres/test_agents_execution_schema.py \
  backend/tests/integration/postgres/test_operation_cancellation.py \
  backend/tests/integration/postgres/test_worker_result_service.py \
  backend/tests/integration/postgres/test_operation_execution_assignments.py --tb=short
```

RED-прогоны воспроизвели выдачу lease для четырёх несоответствий,
первый старт с ранее выданным lease, новый Run во время отмены и
параллельный retirement. Итоговый PostgreSQL-прогон подтверждает
исправления. `make db-snapshot` после 0061 завершился ожидаемым skip
генератора. Drift подтверждён отдельно штатным тестом из набора выше.
Полный `make pre-pr` и Linux CI относятся к итоговому составу G03 после
решения NCP-22 и общей интеграции.

## 10. Security cases

История использует server-side ACL и RLS, скрывает чужие объекты и выдаёт
только ограниченные метаданные. Репозиторий проверяет полноту READY,
точный Run/Task/version scope и монотонный номер под блокировкой. Запись
событий следует тому же scope. PostgreSQL отклоняет неверный снимок
контекста или плана, неподготовленную задачу и незавершённого
предшественника. Проверка с отзывом grant и попытка старта по ранее
зафиксированному lease завершаются отказом. Положительный запуск сохраняет
событие, Outbox и audit. Live grant и Policy в этом срезе ещё не подключены.

## 11. Независимое review

[Ревью агрегации](../reviews/S22_READINESS_AGGREGATION_REVIEWS.md) и
[ревью допуска 0059–0061](../reviews/G03_WORKER_FIRST_START_REVIEWS.md).

## 12. Ограничения

Нужны живые источники оставшихся проверок и автоматическая запись новой
оценки при stale. Исполнимые ограничения READY_WITH_LIMITATIONS, native admission,
наблюдаемость producer и проверка всех путей остаются открыты.

## 13. Документы и статусы

Обновлены HANDOFF, STATUS, ROADMAP, оба traceability, KNOWN_GAPS, ECC_USAGE,
ADR-186, Registry, baseline manifest, NCP-20, OD-22, промпты S22/S23.

## 14. DoD

Часть G1–G6 покрыта локально. Полный G7, `make pre-pr`, Linux CI и G9 общей
группы требуют итогового diff с живым Gate и S23–S25.

## 15. Продолжение

Подключить Backend-проверки к native Worker Activity scope по ADR-129 и
утверждённому [NCP-22](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-22--полномочия-защищённого-worker-dispatch-и-platform-api).

## Продолжение · ADR-202 и ADR-204

Lease для Plan v2 требует установленный бюджет Run с тем же profile ID
и проверяет, что evidence Manager входит в sealed Context и ссылается
на актуальные версии. Проверка использует тот же snapshot и ресурсные
блокировки. В PostgreSQL проверены отсутствие бюджета, несовпадение
профиля и версия evidence вне Context. Для штатного допуска сохраняется
интеграция источников Manager/Policy/grant и автоматическая переоценка stale.
[Проверки и отчёт продолжения](S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03).

## Точная сверка оценки READY

**2026-11-24 · ADR-209 · технический срез S22.** В Plan v2 `TOOLS=PASS`
и `TOOLS=NOT_APPLICABLE` могли дать `READY` с одинаковым хешем. Теперь
Backend сравнивает все 15 сохранённых вердиктов с повторной оценкой перед
выдачей lease и перед первым стартом. Устаревшая, неполная или отличающаяся
оценка возвращает `VERSION_CONFLICT`.

- 0086 добавляет nullable `execution.readiness_evaluations.ready_snapshot`.
  `application/readiness.py` и `modules/readiness/repository.py` сохраняют
  версионированные refs вместе с вердиктами, событиями, указателем Run и
  аудитом. Существующий append-only и FORCE RLS действуют на колонку.
- `modules/readiness/snapshot.py` проверяет типы, версию снимка и точные
  SHA-256. `application/readiness_dispatch.py` читает сохранённые данные
  под блокировками при сравнении с актуальной оценкой Backend. Снимок
  содержит ссылки, версии и хеши. Публичные и приватные API, хеш оценки,
  события и ветка Plan v1 сохраняют совместимость. Старые строки сохраняются
  с `NULL`, а для нового допуска Plan v2 нужна свежая оценка.
- Независимое review подтвердило границы RLS, конкурентного допуска и
  неизменяемости.
  Уточнён формат полей хеша. PostgreSQL покрывает чужой tenant, stale,
  отсутствие снимка у старого `READY`, расхождение вердикта и отсутствие
  перехода, Outbox и аудита допуска при отказе.
  [Результаты review](../reviews/S22_READINESS_AGGREGATION_REVIEWS.md#adr-209--сохранённая-оценка-ready).

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, ветка
`feat/g03-worker-execution`. SHA-256 рабочего diff `backend`, `infra`,
`contracts` и `Makefile` с содержимым незакоммиченных новых путей
`aebd4865f73e66c127b9088a2710e228bb7d42c6934d588dce5af9032964d31f`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15. Native Compose использует отдельный Temporal 1.29.7.

| Проверка | Результат |
|---|---|
| Регрессия до исправления | `test_readiness_evaluation_and_canonical_events_commit_together[READY-completed-None-2]`, exit 1. Старая проверка выдала lease при изменении `TOOLS`. После исправления exit 0, 1 passed. |
| `make pre-push-fast` | Exit 0, 2101 passed, 3 предупреждения OTel, 0 failed/skipped. Ruff, mypy 348 файлов и 15 import-linter contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. Зеркало, схемы, Spectral и совместимость прошли. |
| PostgreSQL | `test_repositories.py`, `test_agents_execution_schema.py`, `test_schema_drift.py`, `test_migrations.py` под `backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml`, exit 0, 108 passed, 1 предупреждение SQLAlchemy `xid8`, 0 failed/skipped. Дополнительный прогон сохранения прежнего `COMPLETED/READY` и отказа с `legacy_gate` под той же командой, exit 0, 2 passed. |
| `make backend-test` | Прерван исполнителем после 19:01 во время отдельных контейнерных проверок Bifrost. Exit 2 по `KeyboardInterrupt`, 1475 passed, 4 skipped, 537 предупреждений и 0 failed до прерывания. Четыре skip относятся к опциональным конфигурациям native probe. Полный запуск требует отдельного evidence при общей приёмке. |
| Снимок DDL | `make db-snapshot`, exit 0, один ожидаемый skip режима записи. Самостоятельная проверка drift прошла в PostgreSQL-наборе без режима записи. |
| Изолированный native Compose | Exit 0, 1 passed за 27.46 с. Реальный транспорт и привязки проверяются в отдельном тестовом стеке. Источники фактов первого Gate штатного Backend остаются открыты. |
| `make infra-check` | Exit 0. Ruff и четыре варианта Compose, 22/22/22/24 services, 0 нарушений. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, 0 находок. |

```sh
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Обновлены ADR, handoff, статус, паспорт G03, gaps, traceability и ECC evidence.
Для штатного `READ_INPUT` Backend ещё должен получить живые факты Gate
и отдельную оценку Manager, а для передачи готового назначения в Plan v2
открыт [NCP-23](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-23--передача-готового-worker-dispatch-в-plan-v2).
Групповые `make pre-pr`, Linux CI и live-модельный допуск остаются открыты.
Статус группы **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
## Первичное назначение Worker в одной транзакции

ADR-240 добавляет `record_plan_worker_dispatch` в
`backend/src/ai_res/application/worker_dispatch.py`. Команда принимает
подготовленные доверенным Backend факты после внешних проверок Policy.
Под tenant scope она блокирует Operation и точное действующее
назначение Plan v2, записывает первичный Gate, аудит и Outbox.
При READY команда проверяет живые ссылки, grant и уже установленный
бюджет, оформляет lease и сохраняет dispatch в той же транзакции.
BLOCKED и EVALUATOR_ERROR сохраняются без dispatch. Отказ технического
допуска откатывает записи команды. Подписанный DOC-089 читает только
зафиксированное назначение. Существующий sender пробуждает Plan v2.

API, wire-контракты, миграции, зависимости и PostgreSQL grants
в этом срезе не изменялись. Новых telemetry labels нет. Использованы
существующие события, аудит Gate и счётчик доставки wake.

**Evidence.** Рабочая ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
SHA-256 файлов рабочего дерева:
`worker_dispatch.py` — `1e2908292ec36e9459814b44b5d2fce1bfad93ffe5f6c5634a7b7e665f2d610b`,
`test_repositories.py` — `bd19f72e17f722ccf7ef2c1e9bca0df22395e18e09e539bf65da3088bab5c38b`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, изолированный
Testcontainers PostgreSQL 16.15 (`postgres:16.15-bookworm` по digest Compose).

| Команда | Результат |
|---|---|
| Из `backend`: `uv run --locked pytest -q tests/integration/postgres/test_repositories.py tests/integration/postgres/test_plan_dispatch_wake.py` | Exit 0, 54 passed, 0 failed/skipped, 48.42 с. |
| Из `backend`: `uv run --locked pytest -q tests/integration/temporal/test_plan_worker_workflow.py` | Exit 0, 5 passed, 0 failed/skipped, 4.27 с. Изолированный Temporal CLI dev server (pinned 1.5.1), без native auth-control. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OTel. Ruff, mypy 381 файл, import-linter 15 kept. |
| `make contracts-check contracts-test` | Exit 0, 6 contract checks и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

PostgreSQL покрывает неподходящее родительское назначение, откат
при смене выходной схемы, повтор номера 1, отказ номера 2, сохранение
BLOCKED и EVALUATOR_ERROR, signed DOC-089 и tenant-изоляцию отправки.
Wake принят тестовым транспортом и при следующем сканировании не отправлен
повторно. Отдельный тест Temporal проверяет Plan v2. Совместный native
прогон штатного producer, полный `make pre-pr` и Linux CI итогового SHA
относятся к общей приёмке G03.

[Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22s23--adr-240)
выявило гонку замены оценки при ранее выданной Activity и недостаточную
проверку родительского назначения. После исправлений reviewer подтвердил
отсутствие блокирующих находок в этом срезе.

G03 **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**. В штатной цепочке
остаются источник решения Manager и живых фактов Gate, подключение
product producer, первый DOC-088 `READ_INPUT`, S24 и S25.
[NCP-27](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-27--передача-решения-manager-для-первичного-допуска-worker)
предлагает минимальную private границу для решения Manager.

## Подписанное решение Manager перед Gate

NCP-27 утверждён владельцем 2026-11-25. ADR-257 вводит DOC-089 v1.1
и миграцию 0116. Подписанная команда Plan v2 привязывает решение
Manager к assignment, Workflow Run, утверждённой PlanItem, точным
версиям Task, Context и WorkerDefinition. Запись решения и аудит
атомарны. При повторе с новым nonce возвращается та же ссылка.

`test_manager_readiness_control.py` использует отдельные Backend и
Platform роли, проверяет неподходящее назначение, Plan v1, неверную
версию Task, отсутствующий и legacy Context, чужие evidence, отказ
и недоступность Policy, смену ACL, отзыв и конкурентный повтор.
Одна запись решения не создаёт WorkerRun, grant или dispatch.
Штатный адаптер Policy и потребление актуального решения при
композиции Gate остаются открытыми. [Сводка G03](../groups/G03_WORK.md).

ADR-260 добавляет проверку самой свежей записи под блокировкой Task
для корневого PRIMARY. `http_first` проверяет точное сохранённое READY.
`newer_manager_decision` подтверждает устаревание, когда позже записано
NOT_READY. Проверка повторяется перед подтверждением первого входа.
Для открытого producer обязательны сохранённое решение и живые
авторитетные данные всех остальных Gate checks.

## Потребление подписанного решения в первичном Gate

ADR-262 подключает сохранённое решение NCP-27 к
`record_plan_worker_dispatch`. В транзакции Backend блокирует назначение
Plan v2, Operation, корневой WorkerRun и версию Task. Затем он выбирает
последнее решение для точного PlanItem в READ COMMITTED. Полномочия
назначения, привязка WorkerDefinition и контекста, версия Task, состав
одобренного Plan и версии Policy сверяются до сохранения оценки.
Актуальное `NOT_READY` даёт BLOCKED. При отсутствии записи, другой
версии Task или Policy и явной ссылке на старое решение запись оценки
отклоняется. Отсутствие доказательства блокирует и низкоуровневый lease
для корневого назначения с действием NCP-27. Старые назначения
распознаются по сохранённым действиям. Новый черновик независимой
ветви сохраняет применение утверждённой привязки по ADR-189.
События, форматы API и хранилище используются в существующих версиях.

Изменены `worker_dispatch.py`, `readiness_dispatch.py` и регрессии
`test_repositories.py`. Обновлены ADR, handoff, status, known gaps,
паспорт G03 и ECC. Тест потребителя использует записи-фикстуры в
PostgreSQL. Проверка подписанного HTTP-входа выполняется отдельным
модулем с ролями Platform и Backend.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, ветка
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, PostgreSQL 16.15 в Testcontainers.
SHA-256 исходников `worker_dispatch.py` —
`7102f7f4ec1e42878af443ee2258311a73b00e3ba6f8525d82812565932bdbe3`,
`readiness_dispatch.py` —
`ba47bafc201cd8ab7f9f689d08b95c623f7bd3aabf8ba74471df167f3aec26ac`.

Независимое blind-first review выявило две проблемы MEDIUM.
Совместимость определяется сохранёнными действиями назначения.
Проверка новой версии плана учитывает ADR-189 и закреплённую утверждённую
ветвь. CRITICAL и HIGH не обнаружены.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
2141 passed, три предупреждения OTel, 15 import contracts,
0 находок сканера. Лог `/tmp/aires-g03-signed-final-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0.
Шесть проверок, 54 passed, 0 failed/skipped.
Лог `/tmp/aires-g03-signed-contracts.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/postgres/test_worker_qa_input.py` завершилась с exit 0.
68 passed, 0 failed/skipped за 141,75 с.
Лог `/tmp/aires-g03-signed-final-suite.log`.

Штатные approval consumer Plan v2, исполнимая Task, Policy и живые
детерминированные факты Gate остаются в работе. Общие pre-pr и Linux CI
относятся к приёмке G03. Статус группы IN_PROGRESS.

## Подготовка задач Plan v2

ADR-264 подключает страницу подготовки к доверенному approval consumer
Plan v2. Backend читает утверждённый неизменяемый PlanVersion, точное
человеческое решение и полный набор материализованных Task. Сверяются
tenant, назначение Workflow, сохранённый хеш, проекции Task и зависимости.
Подготовленная Task проходит PROPOSED → APPROVED. READY требует
непустых критериев приёмки и завершения всех её предшественников.
Сканер пропускает занятые Operation и Task и возвращается к ним
при последующем обходе. Отрицательный результат проверки привязки
сохраняет исходную проекцию.

`plan_task_preparation.py` пишет проекцию Task, её историю, Outbox
и аудит атомарно. `plan_approval_consumer.py` запускает подготовку
в допущенных проектах по настройке Plan v2. Миграция 0118 расширяет
CHECK существующей таблицы событий на `task.state.changed` и
`task.ready`. Допуск Platform API при INSERT ограничен прежним
`task.created`. Существующие Task и история идут в новую схему
без преобразования. Для событий используется утверждённый DOC-008,
добавлены регистрации в Backend и обновлён SQL snapshot.

Проверки охватывают подписанную материализацию под Platform API,
отказ роли при попытке записи события READY, чужой namespace,
rollback после отказа аудита, конкурентные проходы и повтор. Прогресс
зависимой Task проверен после завершения предшественника. События
валидируются существующим AsyncAPI. Независимое blind-first review
выявило MEDIUM по задержке страницы. Исправление проверено повторным
review. CRITICAL и HIGH не обнаружены.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, PostgreSQL 16.15. SHA-256
`plan_task_preparation.py` —
`9f6667b2a9315c2848708e11882208fab689ab35725cae58895d1660737370bd`.
SHA-256 миграции —
`eb8b5217895eda5be8949daf2fc80f5be1b347e9eff283cf01d5d66959877dcb`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_platform_manager_commands.py
tests/integration/postgres/test_schema_drift.py
tests/integration/postgres/test_migrations.py::test_persist_001_upgrade_from_empty_reaches_head
tests/integration/postgres/test_migrations.py::test_task_lifecycle_upgrade_preserves_materialized_task_history`
завершилась с exit 0, 8 passed, 0 failed/skipped за 23,40 с.
Включены миграции пустой базы и upgrade с 0117, сверка snapshot,
сохранение `task.created` и проверки RLS. Лог
`/tmp/aires-g03-task-prepare-final-pg.log`. Отдельный
`make db-snapshot` обновил только CHECK и политику и дал
ожидаемый технический skip. Проверка snapshot без режима генерации
вошла в восемь успешных случаев.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0,
2141 passed, три предупреждения OTel, 15 import contracts,
0 находок. Лог `/tmp/aires-g03-task-prepare-final-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок и 54 passed.
Лог `/tmp/aires-g03-task-prepare-contracts.log`.

`env G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-wake-20261125
backend/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network`
запустила изолированный Temporal с миграцией 0118 и текущим Backend.
Один native тест за 49,83 с проверил Start и сохранение Workflow Run
при повторе. Evidence переходов Task получено отдельным PostgreSQL-тестом.
Лог `/tmp/aires-g03-task-prepare-native.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_plan_execution.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/postgres/test_repositories.py tests/integration/temporal`
завершилась с exit 0, 108 passed, 0 failed/skipped за 131,53 с.
Лог `/tmp/aires-g03-task-prepare-regression.log`.

Task в READY доступна для последующих проверок Gate.
Operation остаётся `WAITING_FOR_DEPENDENCY` до подключения
producer и его действующих источников. Общая приёмка G03 остаётся в работе.

## Возобновление Plan v2 после успешного Gate

ADR-265 связывает `operation.resumed` с подготовкой корневого PRIMARY.
`platform_manager.py` ставит причину `PLAN_TASKS_MATERIALIZED` в
подписанной транзакции материализации и проверяет срок credential
перед commit. `worker_dispatch.py` блокирует точное назначение и
Operation, сверяет последний статусный переход, затем записывает
результат Gate. При COMPLETED/READY Backend записывает переход в
RUNNING с причиной `WORKER_DISPATCH_READY` и ссылкой на фактическое
событие завершения Gate. Выдача lease, dispatch и аудит завершаются
в том же savepoint. Ошибка финального условия откатывает все записи.
Контракты OAS/AsyncAPI и физическая схема используют текущие версии.

Проверены успешное возобновление, BLOCKED и EVALUATOR_ERROR,
смена причины ожидания, откат на неверном контракте результата и
отказе аудита, истечение credential материализации и повтор.
Ранее записанное ожидание без доказательства причины требует
reconciliation. Независимый blind-first reviewer подтвердил
блокировки, происхождение маркера и транзакционную границу.
CRITICAL, HIGH и MEDIUM не обнаружены. Замечание LOW о времени
в тесте истечения исправлено. Добавлена сверка отката аудита.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, worktree
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 `worker_dispatch.py` —
`c30eeaa859a20d2f8af9d81e9de29dfa516799e6177928c1c3f6ca9f1b90b224`,
`platform_manager.py` —
`53528328a9aecd74172d1784fda0653e2a0122be4e4d4f1eb033b4c6cb2f88dd`.
До реализации `uv run --locked pytest -q
tests/integration/postgres/test_repositories.py -k resume_ready -x`
дала exit 1. Прежняя команда отклоняла Operation в ожидании.
Лог `/tmp/aires-g03-resume-red.log`.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
2141 passed, три предупреждения OTel, 15 import contracts, 0 находок.
Лог `/tmp/aires-g03-resume-final-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0.
Шесть проверок, 54 passed, 0 failed/skipped.
Лог `/tmp/aires-g03-resume-contracts.log`.
`cd backend && uv run --locked pytest -q tests/integration/temporal`
завершилась с exit 0, 23 passed, 0 failed/skipped за 13,39 с.
Лог `/tmp/aires-g03-resume-temporal.log`.

В первом широком прогоне 74 теста прошли, один тест клиента QA
завершился таймаутом. Проверка отдельно прошла с exit 0 за 27,26 с.
Логи `/tmp/aires-g03-resume-final-suite.log` и
`/tmp/aires-g03-resume-qa-rerun.log`.
После уточнения тестовых часов модуль
`tests/integration/postgres/test_platform_manager_commands.py`
дал exit 0, 3 passed, 0 failed/skipped за 13,00 с.
Лог `/tmp/aires-g03-resume-materialization.log`.

Последовательный повтор на итоговых файлах
`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_platform_manager_commands.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/postgres/test_worker_qa_input.py`
завершился с exit 0, 75 passed, 0 failed/skipped за 149,89 с.
Лог `/tmp/aires-g03-resume-verified-suite.log`.

В тестах бюджет записан до перехода Operation в ожидание.
Для штатного сценария нужен авторитетный бюджет в ходе подготовки
ожидающего Run. Резерв расхода уже требует RUNNING и подтверждённый
старт с актуальным Gate. Policy и живые детерминированные факты
остаются необходимыми для активации producer. Общая приёмка G03 открыта.

## Подготовка бюджета Worker в ожидании Plan v2

ADR-266 добавляет в `worker_budget.py` явный параметр
`waiting_plan_assignment_id` для доверенного Backend. Ledger
блокирует точное допущенное назначение, Operation, WorkerRun, Task
и grant. Проверяются актуальная причина ожидания, незапущенный
корневой PRIMARY, утверждённая READY Task, scope grant и срок.
Затем применяются действующая блокировка ledger, защита неизменяемого
лимита и повторная сверка срока. Первичная запись и аудит выполняются
в одной транзакции. Общие проверки назначения и причины ожидания
вынесены в `plan_execution.py` и используются также в `worker_dispatch.py`.

Резервирование требует RUNNING, подтверждённый старт и точный актуальный
Gate. Для обычной RUNNING операции используется прежний способ установки.
Изменение использует текущие контракты, таблицы и права Backend.

PostgreSQL-сценарии проверяют отсутствие резерва до старта Worker
даже после возобновления Operation, несовпадение tenant, назначения,
grant и версии профиля бюджета, другую причину ожидания, сбой аудита,
конкурентную запись и отказ при смене лимита. После установки лимита
в ожидании та же проверка сохраняет Gate и готовит dispatch. Значения
бюджета в этих сценариях заданы фикстурой. Независимое blind-first
review не обнаружило CRITICAL, HIGH или MEDIUM.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, ветка
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 `worker_budget.py` —
`01bc97afc2d069c2b9ddd91e422b685160a6187e813a4fe0391790f230c78865`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_budget.py
tests/integration/postgres/test_assigned_worker_model_budget.py
tests/integration/postgres/test_product_model_budget.py` завершилась
с exit 0, 103 passed, 0 failed/skipped за 163,13 с. Лог
`/tmp/aires-g03-wait-budget-suite.log`.
`make pre-push-fast infra-scan-secrets` завершилась с exit 0,
2141 passed, три предупреждения OTel, 15 import contracts и 0 находок.
Лог `/tmp/aires-g03-wait-budget-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок и 54 passed.
Лог `/tmp/aires-g03-wait-budget-contracts.log`.

Для штатного использования остаётся связать утверждённые лимиты,
действующий Policy и источники фактов Gate с producer. Общая приёмка
G03 в работе.

## Факты Plan и предшественников из PostgreSQL

ADR-267 добавляет в `record_plan_worker_dispatch` проверки
из PostgreSQL под блокировками Operation, Task и предшественников.
Backend повторно вычисляет хеш утверждённого PlanVersion, проверяет
граф и одобренный набор, сверяет поля Task с PlanItem и проверяет
завершение предшественников. Отсутствующая или незавершённая
зависимость фиксируется как DEPENDENCIES FAIL. Изменение полей Task
фиксируется как TASK FAIL. Вердикты PLAN и DEPENDENCIES могут
поступать прямо из Backend при отсутствии ввода. Для положительного
TASK и остальных обязательных проверок требуется собственное evidence.
Явные отказы сохраняются, NOT_APPLICABLE для обязательной проверки
блокирует допуск. Отсутствие обязательного вердикта GRANT также
даёт BLOCKED.

Изменены `worker_dispatch.py`, `readiness_dispatch.py` и регрессии
`test_repositories.py`. Чтение утверждённого Plan и предшественников
используется и при выдаче lease. При отказе первичного Gate операция
остаётся в ожидании. При ошибке точной привязки к Plan оценка
отклоняется до записи. Используются текущие схемы API и событий,
таблицы и роли.

Проверки PostgreSQL покрывают ошибочный PASS при незавершённом или
отсутствующем предшественнике, изменённую Task, NOT_APPLICABLE,
обязательный grant, положительный запуск со сведениями Plan и
зависимостей из Backend и legacy-совместимость. Независимое
blind-first review не обнаружило HIGH/CRITICAL. Замечание LOW
исправлено проверкой хеша и графа.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, ветка
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, PostgreSQL 16.15.
SHA-256 `readiness_dispatch.py` —
`df37ab2581c263651eacd7d232fdfe168c44212798eb965a53d73f8479a77fbb`,
`worker_dispatch.py` —
`cc504506b8408e400ac2f2653d486f41e3df50f6e6c6eec8262bbfd74a0e1e55`.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
2141 passed, три предупреждения OTel, 15 import contracts, 0 находок.
Лог `/tmp/aires-g03-plan-facts-final-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0.
Шесть статических проверок и 54 passed.
Лог `/tmp/aires-g03-plan-facts-contracts.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0,
100 passed, 0 failed/skipped за 149,27 с.
Лог `/tmp/aires-g03-plan-facts-final-suite.log`.

Другие факты Gate, включая Policy, источники, правила, риски и runtime,
требуют собственных источников. Штатный producer и общая приёмка G03
остаются в работе.

## Сверка WorkerDefinition и Context в первичном Gate

ADR-268 добавляет негативные проверки портов PostgreSQL в
`worker_dispatch.py` до сохранения первичной оценки. Backend сверяет
активность WorkerDefinition и версии входного и выходного контрактов
Run под lifecycle lock. Пустая acceptance schema даёт OUTPUT FAIL.
Для Context под блокировкой сверяется привязка пакета к Epic и Task.
Затем проверяются запечатанный манифест и его хеш, точное участие
evidence Manager и текущая метаинформация исходных объектов.
Негативные факты блокируют Gate даже при переданном PASS. Для
положительной оценки сохраняются отдельные подтверждения компетенции,
ACL, output и источников. При отсутствии вердикта CONTEXT Gate даёт BLOCKED.
Поздняя проверка перед lease продолжает применяться.

Тесты в `test_repositories.py` используют реальные WorkerDefinition,
контракты Run, запечатанный Context и версии исходных объектов.
Проверены отказ при RETIRED, несовместимая версия входа, пустая
acceptance schema, привязка Context к другой Task, evidence вне пакета,
архивированный источник и отсутствующий verdict CONTEXT. Для отказов
проверяется отсутствие lease. Схемы API, событий и хранения
используются в текущих версиях.

Независимое blind-first review проверило область доверия, порядок
блокировок и fail-closed при ошибках хранилища. MEDIUM по фикстуре
неизменяемого Context и LOW по пустой acceptance schema исправлены и
перепроверены. Новых замечаний в итоговом ревью нет.

Базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 `worker_dispatch.py` —
`574906da2debc1ffe9510d1c52f269ac6d4accaf4231a9396c12504743ebe723`.

До изменения тест `resume_worker_retired` завершился с exit 1.
Проверка отклоняла попытку выдачи lease как VERSION_CONFLICT
и откатывала оценку. Лог `/tmp/aires-g03-local-gate-red.log`.
После изменения команда `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
-k 'resume_worker or resume_context or resume_source'` дала exit 0,
7 passed, 68 deselected за 14,82 с.
Лог `/tmp/aires-g03-local-gate-final-target.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0, 107 passed за 160,62 с.
Лог `/tmp/aires-g03-local-gate-final-suite.log`.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
2141 passed, три предупреждения OTel, 15 import contracts, 0 находок.
Лог `/tmp/aires-g03-local-gate-final-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок, 54 passed.
Лог `/tmp/aires-g03-local-gate-contracts.log`.

Штатный producer, независимый источник ACL и остальные факты Policy,
правил и runtime остаются в работе.

## Проверка grant и бюджетной записи в первичном Gate

ADR-269 добавляет в `worker_dispatch.py` сверку точного grant до
записи первичной оценки корневого PRIMARY в Plan v2. Backend проверяет
tenant, Run, ссылку и хеш, сохранённую версию Policy, отзыв, срок,
канонический scope и право чтения. Состав ресурсов сравнивается
с проверенным запечатанным Context. Grant читается под `FOR SHARE`
после Context и предшественников. Срок сверяется по часам PostgreSQL
после получения блокировки.

Несовпадение профиля бюджета или принадлежности сохранённого счёта
ledger даёт `BUDGET FAIL`. Когда подготовка счёта ещё не завершена,
конфликт возвращается до записи оценки и lease. После создания счёта
тот же ожидающий Run может пройти первую оценку. Общее возобновление
после уже записанного BLOCKED отслеживается в KNOWN_GAPS.

Успешная сверка оставляет обязательными отдельные решения о grant,
ACL и лимитах. Начало расхода по-прежнему требует последующих
проверок. Используются существующие API, события, схемы и DB-роли.

Тесты `test_repositories.py` проверяют сохранённый отказ при отзыве,
истечении grant, несовпадении версии Policy или ссылки, отсутствии
права чтения, лишнем ресурсе, несовпадении профиля и другом grant у
счёта. При несовпадении проверяется отсутствие lease. Сценарий
отсутствующего счёта проверяет неизменные Run и Operation, затем
записывает бюджет отдельной транзакцией и допускает исходный Run.

Базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 исходника `worker_dispatch.py` —
`34627ee39dee51efbba7248e6508a7b64f47ae7a8a5de75028224b744d2dbbea`.
SHA-256 `test_repositories.py` —
`60f32488374a471a72c43e48bdae628f44a435f4aa86db6117b87287f0966a89`.

RED `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py -k 'resume_grant_revoked'`
дал exit 1, один отказ, 79 deselected за 8,48 с. Вместо сохранения
BLOCKED прежняя первая оценка откатывалась при выдаче lease.
Лог `/tmp/aires-g03-grant-red.log`.

Независимое ревью выявило риск преждевременного BLOCKED до установки
бюджета. Исправление сохраняет доступность подготовки без допуска к
исполнению. В конкурентном сценарии истечения grant во время ожидания
блокировки существующий тест проверяет финальную выдачу lease.

`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок и 54 теста за 7,81 с.
Лог `/tmp/aires-g03-grant-contracts.log`.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
Ruff, mypy, 15 import contracts, 2141 тест, три предупреждения OTel,
сканирование секретов — 0 находок.
Лог `/tmp/aires-g03-grant-final-fast.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0. 116 passed за
164,33 с, без пропусков и отказов. Лог `/tmp/aires-g03-grant-final-suite.log`.
`git diff --check` завершилась с exit 0.

Общая приёмка, полный pre-pr, Linux CI и штатный producer G03 остаются
открыты. Для producer нужны авторитетные разрешения объектов, выдача
grant и источники остальных вердиктов.

## Повторная оценка заблокированного PRIMARY

ADR-270 реализует DOC-055 §C/D для незапущенного корневого PRIMARY
Plan v2. Внутренний `record_plan_worker_dispatch` принимает ID
ожидаемой последней оценки `COMPLETED/BLOCKED` и следующий номер.
Сохраняются точные Task, Plan, WorkerDefinition, Context, выходной
контракт, grant и профиль уже установленного бюджета.

`record_current_evaluation` сам выводит причину запроса из
последнего системного события, связанного с прежней оценкой под
блокировками Run и Task. Наличие прежнего lease или назначения
dispatch исключает этот путь. Новая оценка, запрос с переходом
BLOCKED → WAITING_FOR_GATE, результат и аудит сохраняются в одной
транзакции. При READY та же транзакция выполняет финальную проверку,
сохраняет lease и dispatch и при необходимости возобновляет Operation.
Повторный BLOCKED сохраняется как отдельная оценка без dispatch.

PostgreSQL-сценарии в `test_repositories.py` проверяют снятие реального
блокера при завершении предшественника, сохранение прежнего результата,
повторный отказ при незавершённом предшественнике, гонку двух вызовов,
устаревший ID оценки, подмену выходного контракта и ссылки grant, отзыв
grant, откат новой оценки и событий при позднем отказе выходного
контракта. События запроса и завершения проверяются по AsyncAPI.
Миграции, схемы событий, API и полномочия не менялись.

Независимые code/security и Python/test reviewers проверили
неизменность прежней оценки, causation, защиту от повтора и откат.
Устранены замечания по переданному ID причины и точной ссылке grant
при прямом вызове записи. Повторное review подтвердило исправления.
[Запись ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22--adr-270--повтор-после-blocked).

Базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 изменённых исходников и теста:

- `worker_dispatch.py` — `575a7700f4d433d888181023b53bf9d1044db4b2c98b41df0370ad3bd7c40bf1`
- `readiness.py` — `037fb8676e7a8935081db67470fad74970e7cb451069e39f56ba7893434c559c`
- `test_repositories.py` — `3454c4864c126057721015ee7080a5ac24eb8c7ed564f83e548983f4a69af7c1`

RED `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py -k 'resume_retry_ready'`
дал exit 1, один отказ, 85 deselected за 8,71 с. До изменения
команда не принимала ожидаемую предыдущую оценку.
Лог `/tmp/g03-retry-red.log`.

`make contracts-check contracts-test` завершилась с exit 0.
Шесть статических проверок, 54 теста за 7,32 с.
Лог `/tmp/g03-retry-contracts.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
-k 'resume_retry or resume_ready or resume_budget_missing or http_rework'`
завершилась с exit 0, 6 passed, 81 deselected за 30,31 с.
Лог `/tmp/g03-retry-verified-focused.log`.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
Ruff, mypy, 15 import contracts, 2141 тест, три предупреждения OTel,
сканирование секретов — 0 находок.
Лог `/tmp/g03-retry-verified-fast.log`.
Все 81 canonical paths Registry v4.1 присутствуют.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0, 119 passed за
162,89 с, без пропусков и отказов.
Лог `/tmp/g03-retry-verified-suite.log`.
`git diff --check` завершилась с exit 0.

Штатный вызов повтора и живые источники Policy, ACL и runtime
остаются в составе общего G03. Восстановление других назначений
или Run без пригодного grant и бюджета требует отдельного пути.
Полный `pre-pr` и Linux CI остаются общими проверками группы.

## Первый Gate из подтверждённого PREPARING

ADR-273 завершает локальный путь ADR-271/272 от подтверждённого
`PREPARING` до оценки и, при `READY`, готового dispatch.
Backend сверяет назначение Plan v2, последнюю запись Manager,
причинную цепочку подготовки, текущую Task и точные ресурсы
grant по запечатанному Context. Для записи оценки требуется
действующий grant и бюджетный счёт, закреплённый за ним.
Проверка истории общая для ledger и Gate.

Запрос WorkerRun содержит фактический ID новой оценки. Его
причина — событие подготовки. Оценка, запрос, исход и аудит
сохраняются в одной транзакции. При READY Backend проводит
прежнюю финальную revalidation и сохраняет lease, dispatch и,
где применимо, возобновление Operation. Поздний отказ откатывает
этот пакет. BLOCKED и EVALUATOR_ERROR сохраняют историю без lease.

Для точного последнего EVALUATOR_ERROR нового пути команда
принимает ID предыдущей оценки и её следующий порядковый номер.
Повтор требует неизменных входов и действующего бюджета с тем
же grant. Запрос причинно связан с предыдущим завершением.
Повтор конкурирующих запросов сериализуется блокировкой Run.
Пути rework, исторический WAITING_FOR_GATE и повтор BLOCKED
используют прежние условия. API, схемы, миграции и роли прежние.

В `test_manager_readiness_control.py` проверены исходы READY,
BLOCKED и EVALUATOR_ERROR, отказ до завершения бюджета, поздняя
ошибка контракта с откатом, выдача ровно одного dispatch при
повторе, нарушение причинности при валидном счёте, ранний
timestamp и прямой вызов с избыточным grant. Сохранённые
события сверены с AsyncAPI. Источник разрешений в тестах —
явная Policy-фикстура, используются реальные роли PostgreSQL.

Независимые blind-first code/security и Python/PostgreSQL review
выявили отсутствие штатного повтора после EVALUATOR_ERROR и
несверенный состав ресурсов в прямом методе записи. Исправления
перепроверены. Новых замечаний нет.
[Запись ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22--adr-273--первый-gate).

Базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 файлов:

- `worker_dispatch.py` — `733e15cd76e1e812e642e188d6d07f86eece5f94941abe6471faaf04f789710c`
- `readiness.py` — `36ca6b50ece6e68e5d623c306556d8878d3a6711505cc9415ecccedaf028b706`
- `worker_budget.py` — `507957635fc3224b0ba644815b85ad110f2c7e809637c6ce9144ff1b93d18212`
- `plan_primary_preparation.py` — `812a67edfbc77438f332cf8ab5bb576c7ad51904eda0ece2c5269061c35048e5`
- `test_manager_readiness_control.py` — `6798222fcd8ff9214ff7dbb47102cebe9997e6042c4992b1d022ad8f32e150be`

RED `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_manager_readiness_control.py -k READY`
дал exit 1, один отказ, 5 deselected за 9,73 с. До изменения путь
отклонял PREPARING на проверке состояния до проверки бюджета.
Лог `/tmp/g03-first-preparing-red.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_manager_readiness_control.py`
завершилась с exit 0, 6 passed за 20,19 с.
Лог `/tmp/g03-first-preparing-verified-focused.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок и 54 теста за 7,92 с.
Лог `/tmp/g03-first-preparing-contracts.log`.
`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
Ruff, mypy, 15 import contracts, 2141 тест, три предупреждения OTel,
0 находок сканирования секретов.
Лог `/tmp/g03-first-preparing-verified-fast.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0, 123 passed за
175,66 с, без пропусков и отказов.
Лог `/tmp/g03-first-preparing-verified-suite.log`.
`git diff --check` завершилась с exit 0.

Штатная выдача grant и источники Policy/ACL, лимитов и оставшихся
проверок Gate требуются для активации. Полный `pre-pr` и Linux CI
остаются общими проверками G03.
