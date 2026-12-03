# S23 — WorkerRun lifecycle и LangGraph Runtime

## Техническая приёмка G03 · 2026-12-03

**VERIFIED / DONE.** Защищённый WorkerRun, synthetic Gateway и восстановление. Локальная приёмка и Linux-проверки
завершены в согласованном синтетическом объёме G03. [PR #40](https://github.com/F4nin/AI-RES/pull/40) влит в `main`.
[Общий отчёт о проверках](../groups/G03_WORK.md).

## ADR-340 · синтетический Worker Gateway · 2026-12-03

Отдельный Worker в защищённом Compose получил результат `CALL_MODEL`
по DOC-088 v0.3. Backend привязал запрос к native Activity и точному
сохранённому входу, проверил Policy и списал оба бюджета в PostgreSQL.
Тесты покрывают недействительный grant и конкурирующий повтор.
[Проверки и ограничения](../reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## NCP-36 · точное наблюдение Worker Activity · 2026-12-03

Native Frontend проверяет одну последнюю указанную Activity в снимке
History точного Plan v2 и отдаёт Backend итог без содержимого событий.
Backend повторно сверяет точные факты, атомарно фиксирует исход и
выдаёт Plan v2 компактную квитанцию. Сценарии с неподтверждёнными
эффектами остаются на сверке. Этап IN_PROGRESS.
[Проверки и границы](../reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## Общая приёмка G03 · 2026-12-03

Отказ на первом входе по устаревшему Gate подтверждён PostgreSQL. Штатный endpoint запуска и native сверка окончательной Activity без Result остаются открытыми.
Статус этапа IN_PROGRESS. [Команды, ревью и ограничения](../reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

## G-160 · запись checkpoint после результата · ADR-332

Две команды записи DOC-088 допускаются в `RESULT_SUBMITTED`,
`VALIDATING` и `REVIEW_PENDING` при совпадении результата и текущих
полномочиях своего Run. Backend использует отдельный допуск 0138
и повторяет его под блокировками. WorkerReasoning фиксирует родительский
checkpoint синхронно. Аудит хранения поддерживает окно обновления
между provision и Alembic. Миграция 0138 добавляет внутренние
сигнатуры для существующей Backend-роли. Схемы HTTP и бизнес-данных
сохраняют совместимость.

[Команды, результаты и независимое ревью](../reviews/G03_2026_12_01_G160_REVIEWS.md).

## Checkpoint 28 ноября · ADR-289

Plan v2 WorkerRun проходит защищённый вход по новому lease.
После ошибки старой Activity Manager Workflow допускает действующее новое
назначение того же незапущенного Run с тем же grant.
[Общий отчёт и команды](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

## Checkpoint 2026-11-27 · ADR-277–283

Общая подписанная PRIMARY/QA input authority и lifecycle listener; recovery Result receipt без повторного Worker.
Текущий пункт закрывается локальным WIP-коммитом, затем остановка по просьбе владельца.
Этап остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**: полный G7/pre-pr/Linux CI
не выполнен. [Общий отчёт со scope, API/миграциями, точными проверками и ограничениями](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).
[Независимые bounded reviews](../reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md).

## OpenCode · повторяемая подготовка PRIMARY

**2026-11-26 · ADR-274 · технический срез, IN_PROGRESS.** Идемпотентная
выдача grant и producer подключают существующие команды кандидата к
`PREPARING` и durable budget. Scope включает все действия DOC-088, включая
Notice, Result и checkpoints, а не только `READ_INPUT`. Повторяемость
покрыта последовательными и конкурентными вызовами и отдельным сбоем аудита
budget. После сбоя повтор использует тот же grant и не создаёт новый.
Срез останавливается до Gate и не включает Worker Activity или модельный
вызов. Платные вызовы и включение профиля не выполнялись.

Проверки общие с [S22](S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget):
`make pre-push-fast` exit 0, целевые PostgreSQL 12 passed и совместимость
manager/readiness 9 passed. Независимое review не выполнялось.

**2026-11-24 · IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.**
[Промпт](prompts/S23_worker_run_lifecycle_langgraph.md), [паспорт G03](../groups/G03_WORK.md).

## 1. Что реализовано

DOC-088 описывает внутренний вход, Notice, Result и scoped checkpoint
broker. Worker ar2 связывает тело, путь, действие и assignment отдельной
парой ключей и audience. Temporal Activity принимает компактные refs и
возвращает ссылку на результат. Техническая композиция подставляет
LangGraph с девятью ролями и `LLMGatewayPort`. LangGraph получает вход
через контекст выполнения и сохраняет в checkpoint только result ref и
состояние планировщика. При повторе проверяется существующий Backend receipt.

## 2. Нормативные источники

DOC-001, DOC-002 §8/9, DOC-006, DOC-007 v1.1, DOC-055 v1.7, DOC-057,
DOC-088 v0.1 WORKING, ADR-022, ADR-036, ADR-129 и NCP-04/21. Внешний S15
VERIFIED/DONE на проверенной базе. Внутренняя интеграция S22 остаётся открыта.

## 3. Файлы

`backend/src/ai_res/runtime/worker_reasoning.py`, `worker_checkpointer.py`,
`orchestration/worker_execution.py`, `orchestration/activities.py`,
`orchestration/workers.py`, `modules/iam/platform_credentials.py`.
`worker_contracts/output.py` и `modules/worker_runs/results.py` обеспечивают
серверную привязку и проверку результата. Контракт в `docs/architecture/`
и `contracts/internal/`, тесты в unit, contract, postgres и temporal suites.

## 4. Поверхность API и контрактов

Внутренний DOC-088 v0.1. Маршруты привязаны к конкретному WorkerRun.
Envelope, Notice и Result используют неизменённую схему v1.1. Авторитетные
assignment, grant и nonce принадлежат Backend. Рабочие HTTP handlers и
native route admission входят в оставшуюся интеграцию.

## 5. Миграции и совместимость

0058 фиксирует точный output hash. Каждый новый первый старт требует
текущую lease. Точная пара Run/evaluation для уже начатых запусков отмечается
при миграции для совместимости результата. История и результат неизменяемы.
Сервис нового результата проверяет зарегистрированную схему и допущенные
ссылки, включая target, version и payload ref предложения. 0059 запрещает
новый Run при `CANCEL_REQUESTED`, 0060 требует транзакционную привязку
первого старта к точному повторно проверенному lease. 0061 сериализует
его со сменой статуса WorkerDefinition. Ревизии сохраняют существующие
запуски и данные. Проверен upgrade от 0058.

## 6. Технические решения

Один пул, один тип Activity, девять логических ролей. Переиспользованы
контракты, `LLMGatewayPort`, ar2 и существующий способ регистрации
Temporal Activity. Использован async `BaseCheckpointSaver`, привязанный к
одному Run, и JSON-состояние. Компоненты checkpoint server в стадии работ.

## 7. Несогласованности

NCP-04 согласован владельцем, DOC-007 v1.1 BASELINED с серверной привязкой;
NCP-21 определяет семь операций для назначенного WorkerRun. Владелец
утвердил вариант A [NCP-22](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-22--полномочия-защищённого-worker-dispatch-и-platform-api).
DOC-068 v1.8 и manifest v1.11 закрепляют отдельную Backend-роль.

## 8. ECC

Профильные code/Python/type/test и security/database reviewers проверили
текущие компоненты. Результаты и устранённые находки зафиксированы в
[отчёте review](../reviews/S22_READINESS_AGGREGATION_REVIEWS.md).

## 9. Проверки

Проверены реальные SDK LangGraph и Temporal с изолированными
test doubles Platform/LLM, pinned schema и PostgreSQL для result ingress.
Точные команды и counts в разделе проверок [отчёта S22](S22_readiness_gate_REPORT.md#9-проверки).
Локально PostgreSQL запрещает создание нового WorkerRun при активной
отмене и подтверждает отмену после завершения существующей ветви.

### NCP-22 вариант A · отдельная Backend-роль

Владелец утвердил вариант A. DOC-068 v1.8 и manifest v1.11 фиксируют
границу полномочий. Provisioning создаёт `ai_res_worker_platform_api`
и выделенную NOLOGIN-группу. 0062 даёт группе точечный EXECUTE на
одноразовый Worker nonce. Backend выбирает эту команду для credential
`WORKER_RUNTIME`. `make migrate` повторяет provisioning до запуска
Alembic. Проверена совместимость с записями предыдущей ревизии.
Private listener и выдача Activity относятся к следующей части S23.

HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff
`feat/g03-worker-execution`, Alembic head `a8cbf2106367`.
69 путей вне `docs/implementation/`, SHA-256
`648434c518d891450b3b053701b143bed8b98794cf5d86465f4bdb479c9e73a5`
по отсортированным именам с NUL-разделителем и бинарным хешам содержимого.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15-bookworm в Testcontainers.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0, 2049 passed, 0 failed/skipped, три предупреждения OTel. Ruff и mypy (300 файлов), 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, mirror и compatibility прошли. 51 passed, 0 failed/skipped. |
| Первый PostgreSQL прогон ниже | Exit 0, 31 passed, 0 failed/skipped, одно предупреждение SQLAlchemy `xid8`. Upgrade от empty и 0061, сохранение receipts, replay/expiry и grants/RLS. |
| Повтор после уточнения имени psql-переменной | Exit 0, 10 passed, 0 failed/skipped. Worker role, SQL drift и проверки секретов в snapshot. |
| `make infra-check`, `make infra-scan-secrets`, `git diff --check` | Exit 0. Compose 22/22/22/24 services, 0 нарушений, итоговый scan 0 находок. |
| `make -n migrate` | Exit 0, проверен порядок provisioning → build/migrate. Runtime-прогон выполнен через Testcontainers. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_platform_request_nonces.py \
  backend/tests/integration/postgres/test_migrations.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_platform_request_nonces.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
```

[Независимое ревью роли](../reviews/G03_WORKER_BACKEND_ROLE_REVIEW.md)
подтвердило исправления expiry, provisioning и проверки наследования.
Итоговые `make pre-pr` и Linux CI предусмотрены при общей приёмке G03.

### G-134 · источники утверждений WorkerResult

По делегированию владельца ADR-191 закрепляет существующее правило
валидации. Системная инструкция Worker теперь требует хотя бы одну
ссылку из назначенного входа для `FACT`, `SOURCE_ASSERTION` и
`CONCLUSION`. Для `HYPOTHESIS`, `ASSUMPTION` и `UNKNOWN` допустим
пустой массив. Достаточность материалов оценивают Manager и QA.
Срез использует DOC-007 v1.1 и текущую БД. Изменены системная инструкция,
комментарий валидатора, тест передачи правила и implementation docs.
G7 для полного S23 остаётся в общей приёмке. Для этой дельты проверки
схемы, цепочки Worker и записи результата покрывают действующую границу.

HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff,
69 путей вне `docs/implementation/`, SHA-256
`1ac9ce52982683b550d24fedabecc947c66205dda40061c6d72a0d9a0b79e626`
по методу выше. Darwin arm64, Python 3.13.5, uv 0.11.31,
PostgreSQL 16.15 в Testcontainers. RED для передачи правила в системной
инструкции воспроизведён в `test_worker_reasoning.py -k assigned_worker_activity`.

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/unit/test_worker_contracts.py \
  backend/tests/unit/test_worker_reasoning.py \
  backend/tests/integration/postgres/test_worker_result_service.py --tb=short
```

Целевой прогон exit 0, 119 passed, 0 failed/skipped. `make pre-push-fast`
exit 0, 2049 passed, 0 failed/skipped, три предупреждения OTel.
`git diff --check` exit 0. Тесты проверяют поведение валидатора и
инструкцию, переданную тестовой модели.

### ADR-192 · допуск и выдача Worker Activity

На Backend реализованы сохранение exact-run grant, проверка назначения
и отдельная durable запись выдачи токена Worker Activity. Добавлены
`worker_dispatch.py`, миграции 0063 (`c8e72a0619bd`) и 0064
(`e5f9bd840c72`), обновлены native auth control, SQL grants audit,
schema snapshot и PostgreSQL/contract tests. Частный WORKING OpenAPI
`platform-native-auth-control.v1.yaml` обновлён до v1.3.0 и включает
`authorize-worker-schedule`, `register-worker-activity` и
`check-worker-activity-reply`. Действующие Manager payloads совместимы.
Новые таблицы добавлены без backfill, сохраняются прежние audit events.

Выдача после первого старта сверяет уже засвидетельствованное событие,
started evaluation и действующий grant. Последующее подтверждение
сохранённого результата может завершить обмен метаданными после отзыва.
Новая выдача и новые эффекты требуют текущих полномочий. Backend
сохраняет хеш токена, namespace, Run/Activity, scheduled event, attempt
и ссылку на назначение. Три отдельных audit actions различают допуск,
выдачу и проверку ответа.
При проверке ответа Backend восстанавливает назначение по записи выдачи
и фактам исходного Temporal token. Frontend сможет подтвердить ответ после
перезапуска без локального кеша назначений.

Независимые blind-first проверки состава grant, RLS и журнала выдачи
выявили несвязанный ALLOW, устаревшее назначение при повторе, ошибку
переиспользования pre-start lease после старта и потерю подтверждения
сохранённого Result после отзыва. Связка Policy запроса и scope,
повторная сверка назначения, отдельная проверка после старта и
точное подтверждение результата добавлены. Повторное независимое ревью
подтвердило исправления выдачи и подтверждения уже записанного результата.
Тесты проверяют конкурентные
однотипные и конфликтующие выдачи, подмену идентификаторов, отказ при
повторе nonce, межтенантное чтение, узость DB прав и отказ нового
attempt после отзыва. Фикстура Policy и готовности синтетическая,
PostgreSQL и ar2 verifier используются фактические.

Рабочая ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, 80 путей вне
`docs/implementation/`. SHA-256 рабочего содержимого
`793f62f8726683dbd774f69fb7ec21efe0ad78a53f5de21cc9c6c38ad1c5b7fd`
по методу выше. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15-bookworm в Testcontainers.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0, 2049 passed, 0 failed/skipped, три предупреждения OTel. Ruff, mypy и 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 52 passed, 0 failed/skipped. |
| PostgreSQL auth control и WorkerResult ingress (первая команда ниже) | Exit 0, 16 passed, 0 failed/skipped. |
| PostgreSQL migrations и schema drift (вторая команда ниже) | Exit 0, 29 passed, 0 failed/skipped, одно предупреждение SQLAlchemy о `xid8`. Проверены upgrade от empty и 0062, сохранение legacy audit, grants/RLS и schema drift. |
| PostgreSQL inventory, execution и audit (третья команда ниже) | Exit 0, 47 passed, 0 failed/skipped. Инвентари сверены с новыми таблицами и типом `READINESS_EVALUATION`. |
| PostgreSQL notification upgrade и матрица ролей (четвёртая и пятая команды ниже) | Оба exit 0. 7 и 58 passed, 0 failed/skipped. |
| `backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q backend/tests/integration/temporal --tb=short` | Exit 0, 18 passed, 0 failed/skipped. Текущие Workflow, replay и отмена в SDK. |
| `make db-snapshot` | Exit 0, один штатный skip при записи снимка. Сверка без записи вошла в отдельный PostgreSQL прогон. |
| `make infra-check`, `make infra-scan-secrets`, `git diff --check` | Exit 0. Compose 22/22/22/24 services, 0 нарушений. Скан секретов 0 находок. |
| `make backend-test` | Exit 2 после остановки зависшего Docker Desktop credential helper на Bifrost. 1395 passed, 4 failed и 4 skipped до остановки. Четыре несовпадения старых ожиданий исправлены и закрыты целевыми прогонами выше. |
| `uv run --locked pytest -q tests/integration/test_*.py --tb=short -rs` из `backend` | Exit 0, 98 passed, 0 failed/skipped. Повтор оставшихся интеграционных модулей под временным `DOCKER_CONFIG` с пустым `auths` и текущим Desktop socket в `DOCKER_HOST`. Без обращения к credential helper. Начат до сужения формата Worker reply, который покрыт повторным прогоном auth control. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_worker_result_service.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_agents_execution_schema.py \
  backend/tests/integration/postgres/test_audit_platform_schema.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_proactive_notifications.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_roles_and_grants.py --tb=short
```

Правила Go frontend и версии истории Plan ещё требуется подключить.
При активации native составляет запросы по проверенному mTLS principal,
фактической выдаче и исходному токену. Core Temporal проверяет текущую
попытку, включая гонку с новой выдачей. Go сверяет WorkerRun из ответа
с идентификатором Activity перед передачей ответа в Core. Требуются binding на entry DOC-088,
heartbeat, повторная проверка действующего grant перед доменными
эффектами, checkpoint broker и recovery после потери ACK. Отдельный случай
recovery возникает при потере процесса вместе с токеном после сохранения
Result и отзыве grant до нового poll.
Полный `make pre-pr`, G7 группы и Linux CI ожидают интегрированный срез.

### ADR-193 · native Worker transport

Go frontend подключён к проверкам ADR-192. Перед передачей команды
Temporal он сверяет точный Plan Workflow Task, текущий backend assignment,
пять UUID, очередь и тип Activity. Worker poll допускается по проверенному
SAN. Frontend регистрирует SHA-256 исходного task token и попытку до
доставки в Runtime. Для завершения проверяется связь WorkerRun и Activity
ID, затем Backend сверяет уже записанный WorkerResult. Failure
нормализуется, heartbeat и cancel reply принимают пустой details.

Миграция 0065 `f6b8d07a3e31` добавляет узкий EXECUTE для проверки
точного последнего heartbeat и действующего grant. PostgreSQL schema
snapshot, ACL audit и WORKING OpenAPI v1.4.0 обновлены. Существующие
payloads, таблицы и публичные контракты совместимы. Защищённый test
Compose использует тот же Go frontend, Python SDK и PostgreSQL.
Источник допуска и исполнитель в сценарии синтетические. Две попытки
связаны с одним WorkerRun и одним результатом. После отзыва grant
heartbeat получает отказ, а подтверждение записанного результата
проходит по последнему токену. Сценарий включает replay старого Plan
Workflow, его отмену и replay синтетической истории Worker.

[Независимое ревью](../reviews/S23_NATIVE_WORKER_TRANSPORT_REVIEW.md)
проверило ACL, fail-closed, ограничение retry, совместимость SDK и
покрытие отрицательных сценариев. Проверки verifier отличают отказ от
недоступности. Штатное исполнение зависит от версионированного producer,
финального допуска на DOC-088 entry, checkpoint broker и recovery.
Положительный Worker cancel reply проверен на границе Go. Закрытие
точной активной Activity в Temporal требует авторизованной команды
отмены по scheduled event и отдельного сквозного сценария.

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, 93 пути вне
`docs/implementation/`, SHA-256 рабочего diff
`e5ccc01a5591c5606a0e83ab1dc74543b51f7c179086cacbbc93be62d31cdd7d`.
Darwin arm64, Docker 29.2.0, Linux arm64 контейнеры. Python 3.13.5,
uv 0.11.31, PostgreSQL 16.15, Temporal 1.29.7, Go 1.27.4 и Python
Temporal SDK 1.36.0. Изолированный Compose запущен с новым образом
`sha256:56041a814b3ef18e647683ac7fb2a9a4d47e5561ef8ba28b86244a4196f4a8ad`.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0, 2049 passed, 0 failed/skipped, три OTel предупреждения. |
| `make contracts-check contracts-test` | Exit 0, 52 passed, 0 failed/skipped. |
| `make infra-check`, `make infra-scan-secrets`, `git diff --check` | Exit 0. Compose 22/22/22/24, scan 0 findings. |
| PostgreSQL native authority, migrations и schema drift | Exit 0, 32 passed, 0 failed/skipped, одно предупреждение SQLAlchemy `xid8`. Для 0065 проверены точные grants, upgrade с Worker audit из 0064 и drift. |
| Pinned Go `postgres-test` и `runtime-builder` | Exit 0. Отдельный запуск бинарника тестов дал 23 passed, 0 failed, 1 skip для сервера без fixture. Эта fixture выполнена в Compose. |
| Изолированный сетевой Compose probe | Exit 0, 1 passed, 0 failed/skipped, 25.54 с. В одном сценарии покрыты существующие Manager/Plan и новый Worker transport. |
| Изолированный smoke native runtime | Exit 0, 5 проверок PASS. Проверены текущий Worker namespace, отказ корректного Manager poll под Worker SAN, сетевые границы, отзыв активного сертификата и сохранение namespace после перезапуска. Образ `sha256:0b3e3631cbb7fce64fcce8d75a05fd54fc9fc9b55c55de62c6f97f71024bf607`. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
docker build --target postgres-test --progress=plain \
  -t ai-res/temporal-auth-poc-postgres:g03-worker \
  -f infra/temporal_auth_poc/Dockerfile infra/temporal_auth_poc
docker build --output type=cacheonly --target runtime-builder --progress=plain \
  -f infra/temporal_auth_poc/Dockerfile infra/temporal_auth_poc
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-worker \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
docker build --target native-runtime --progress=plain \
  -t ai-res/temporal-native:g03-worker \
  -f infra/temporal_auth_poc/Dockerfile infra/temporal_auth_poc
G02_NATIVE_RUNTIME_IMAGE=ai-res/temporal-native:g03-worker \
  backend/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network --native-runtime
```

Общий `make pre-pr` и Linux CI относятся к итоговому срезу G03.
Реальная Policy, модельный допуск и бюджет входят в отдельную проверку
штатного producer. Статус S23 **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.

## 10. Security cases

Подпись не подходит для другого Workerrun, действия, тела или audience.
Чужой thread и неподдерживаемый scope отклоняются. Несовпадающие схема и
ссылки результата не сохраняются. Непредвиденная ошибка Activity сериализуется
как фиксированная причина. Модельный профиль и бюджет в тестах синтетические.

## 11. Независимое review

[Первое ревью](../reviews/S22_READINESS_AGGREGATION_REVIEWS.md) и
[ревью допуска и отмены](../reviews/G03_WORKER_FIRST_START_REVIEWS.md).
Полная авторизация native transport и checkpoint broker ожидает интеграции.

## 12. Ограничения

Штатная конфигурация Worker Runtime сохраняет fail-closed. Нужны Backend
assignment, receipt/nonce, current grant/budget, фактический broker PostgreSQL,
native entry и recovery/cancel. Реальный модельный профиль,
допуск данных и долговременный бюджет проверяются до платных вызовов.

## 13. Документы и статусы

Обновлены Registry, manifest, NCP-04/21, группа и отчёты S22/S23,
HANDOFF, STATUS, ROADMAP, ECC и traceability.

## 14. DoD

Локальные проверки покрывают отдельные части G1–G7. End-to-end защищённый
запуск, полный S23, общий pre-pr и Linux CI по итоговому SHA открыты.

## 15. Продолжение

Подключить штатную ветку Plan v2 к транспорту ADR-192–194.
Связать DOC-088 и точный state transition с выданной Activity.
Закрыть broker, отмену, потери ACK и фильтрацию task token в выводе SDK.
После проверки штатного пути выполнить S24 и S25.

## ADR-194 · Контракт Plan Workflow v2

Backend и native Temporal принимают Manager v1, Plan v1 и Plan v2.
Версия неизменяема и входит в SHA-256 входа назначения. Защищённая
Outbox-доставка восстанавливает её из tenant-scoped записи и
перепроверяет хеш. Новый Worker dispatch требует Plan v2 в Backend,
Go и PostgreSQL. Схема Outbox v1 и публичные контракты сохранены.
Изменился private WORKING OpenAPI до v1.5.0.

0066 `2d1ab378afe6` добавляет ограничение допустимых сочетаний
и заменяет две узкие SQL-функции с сохранением владельца и EXECUTE.
Upgrade сохраняет существующие назначения, digest и привязки Run.
Сверка привязанного Run использует фактическую версию назначения.
Для закрытого Plan v2 с незавершённой Operation после ACK Backend
фиксирует `DOMAIN_OUTCOME_REQUIRED` для сверки результата.

Изменены `orchestration/{contracts,client}.py`, `application/assigned_dispatch.py`,
команды подготовки Plan и Worker dispatch, `application/reconcile_*.py`,
`application/observe_operations.py`, `modules/events/temporal_start.py`,
`modules/operations/execution_authority.py`, подписанный API,
проверки Go, миграция и schema snapshot. Обновлены PostgreSQL, Go,
Compose и contract tests, ADR, статус, паспорт группы, handoff, gaps,
ECC и обе карты traceability. [Результаты независимого ревью](../reviews/S23_PLAN_WORKFLOW_MAJOR_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий diff из 107 путей
вне `docs/implementation/`, SHA-256
`cb5de3915d1c2cbdec3585708f85bd376c3f96e6e99966a7f2c145d2762a16f7`
по отсортированным именам с NUL-разделителем и бинарным хешам содержимого.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0.
Изолированный стек использовал PostgreSQL 16.15, Temporal 1.29.7, Go 1.27.4,
Python Temporal SDK 1.36.0 и native probe image
`sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0. 2049 passed, 0 failed/skipped, три предупреждения OTel. Ruff, mypy (305 файлов) и 15 import contracts прошли. |
| `make contracts-check contracts-test` | Exit 0. Mirror и compatibility прошли. 53 passed, 0 failed/skipped. |
| `make infra-check infra-scan-secrets`, `git diff --check` | Exit 0. Compose 22/22/22/24, 0 нарушений конфигурации и 0 findings сканера. |
| PostgreSQL по команде ниже до добавления регрессии post-ACK v2 | Exit 0. 74 passed, 0 failed/skipped, предупреждение SQLAlchemy `xid8`. Проверены upgrade empty и 0065 с назначениями v1, drift, ACL, неподдерживаемые пары, точный tenant/namespace и запрет Worker для v1. |
| Повторный PostgreSQL прогон `test_plan_execution.py` после добавления регрессии | Exit 0. 18 passed, 0 failed/skipped. Закрытый Plan v2 с неподтверждённым эффектом сохраняет статус Operation и записывает `DOMAIN_OUTCOME_REQUIRED`. |
| `make db-snapshot` | Exit 0, штатный skip после записи snapshot. Сверка без флага записи прошла в PostgreSQL прогоне. |
| Go `postgres-test` и `runtime-builder` | Exit 0. Отдельный запуск дал 24 passed, 0 failed и один skip для server fixture, запускаемой сетевым Compose. |
| Защищённый Compose probe | Exit 0. 1 passed, 0 failed/skipped, 20.44 с. Сценарий проверяет отказ неверного major, потерю ответа Start v2 и привязку того же Run, отмену и replay Plan v1/v2, а также Worker Activity v2 с двумя попытками и одним результатом. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_operation_execution_assignments.py \
  backend/tests/integration/postgres/test_plan_execution.py \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_plan_execution.py --tb=short
docker build --target postgres-test --progress=plain \
  -t ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  -f infra/temporal_auth_poc/Dockerfile infra/temporal_auth_poc
docker build --output type=cacheonly --target runtime-builder --progress=plain \
  -f infra/temporal_auth_poc/Dockerfile infra/temporal_auth_poc
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /tmp:uid=1000,gid=1000,mode=0700 \
  --entrypoint /temporal-postgres-test ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced -test.v
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Штатная подготовка утверждённых планов выбирает v1. Порядок
включения v2 начинается с 0066 и совместимых Backend и native frontend.
Штатная ветка выдачи Worker, проверка живых Gate/grant/budget,
DOC-088, checkpoint broker, отмена и сверка доменных эффектов
относятся к продолжению S23. В транспортном тесте источник допуска
и исполнитель Worker синтетические. Полный `make pre-pr` и Linux CI
относятся к итоговому diff G03. Статус **IMPLEMENTATION NOT VERIFIED**.

## ADR-195 · Выдача Activity и первый старт

Backend принимает ID назначения и SHA-256 токена последней native Activity
в рамках финального Gate. 0067 `a91c5ef7063d` проверяет точную выдачу
перед первым `STARTING` у Plan v2. Триггер остаётся под владельцем
с закреплённым `search_path` и закрытым runtime EXECUTE. Проверка
пересекает tenant, Run, evaluation, Workflow Run, Activity и grant с
`worker_run.read_input`. Блокировки сериализуют новую выдачу и отзыв
grant. Срок lease ограничен сроком grant и дедлайном Run. В WorkerRun
event, Outbox и audit первого старта передаётся ссылка на evaluation.

Изменены `application/readiness_dispatch.py`, `application/worker_dispatch.py`,
миграция 0067, SQL snapshot, grants audit и PostgreSQL-тесты, включая
native fixture. Правило Plan v1 использует прежний финальный Gate.
Данные старых Run и receipts сохраняются при upgrade. Поверхность HTTP
и событий соответствует уже зарегистрированным контрактам. Обновлены
ADR, handoff, статус, паспорт G03, gaps, traceability и ECC.
[Независимое ревью](../reviews/S23_WORKER_START_ISSUANCE_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий diff из 108 путей
вне `docs/implementation/`, SHA-256
`0ca7ef15861a55bd8868a1e1e78c7bbbd2f4ee221bbca616fc4debf40c2ca972`
по отсортированным именам с NUL-разделителем и бинарным хешам содержимого.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15, Temporal 1.29.7, Python Temporal SDK 1.36.0.
Native probe image `sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| PostgreSQL TDD, `test_native_auth_control.py -k worker_schedule` | До 0067 один ожидаемый fail на пропущенной проверке выдачи; один pass. После 0067 два pass, один deselected. |
| `make pre-push-fast` | Exit 0, 2049 passed, 0 failed/skipped, три предупреждения OTel. Ruff, mypy (306 файлов) и 15 import contracts прошли. |
| PostgreSQL по команде ниже | Exit 0, 84 passed, 0 failed/skipped, одно предупреждение SQLAlchemy `xid8`. Upgrade empty/0065/0066, schema drift, ACL/RLS, совместимость Plan v1, отказ отсутствующей и устаревшей выдаче, отзыв grant и конкурентные блокировки. Один старт даёт один event/Outbox/audit. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. Mirror, pinned validators и compatibility прошли. |
| `make db-snapshot` | Exit 0, штатный skip после записи snapshot. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, 0 findings. |
| Защищённый Compose probe | Exit 0, 1 passed, 0 failed/skipped, 24.31 с. Первая попытка использует digest токена фактической Activity. Источники Gate/Policy и адаптер исполнения синтетические. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_repositories.py \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py \
  backend/tests/integration/postgres/test_operation_execution_assignments.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

DOC-088 ScopedRequest передаёт ссылки назначения. Для его подключения
требуется привязать доказательство точной попытки к подписанному запросу
и использовать узкую атомарную команду под отдельной Worker Backend-ролью.
Штатный Plan v2, живые Policy/Gate и модельный допуск с бюджетом остаются
условиями приёмки. Полный `make pre-pr` и Linux CI выполняются на итоговом
diff G03. Статус **IMPLEMENTATION NOT VERIFIED**.

## ADR-196 · Подписанная проверка попытки Worker

`worker_run.read_input` подписывает SHA-256 текущего opaque task token
в claim `taskTokenSha256` ar2. Verifier требует 64 строчных hex-символа
и привязывает подпись к exact method/path/body, Worker key/audience,
assignment, nonce и сроку. Формат `ScopedRequest` остаётся из DOC-088.
Перед подключением HTTP-обработчика формат claim оформляется в
версионированном WORKING DOC-088.

Backend потребляет nonce под Worker-ролью и вызывает 0068
`8d7c6b59fa20`. Узкий SECURITY DEFINER проверяет последнюю выдачу,
точные Plan v2, WorkerRun, operation, grant, evaluation и lease.
Результат содержит tenant, correlation, ссылки, доказательство и
проверенный срок для последующего старта. Функция возвращает метаданные
и сохраняет историю. Runtime-роль получает только новый EXECUTE,
с прежними запретами прямых SELECT/DML и вызова native функций.

Изменены `platform_credentials.py`, `worker_input_authority.py`, 0068,
grants audit, schema snapshot, тесты credentials, native control,
миграций и Compose. В изолированной сетевой фикстуре монтируется
отдельный временный пароль и открывается точное правило TLS/SCRAM
для этой роли и `ai_res_db`. Базовый Compose не включает этот допуск.
Обновлены ADR, статус/паспорт, handoff, gaps, ECC и traceability.
[Независимое ревью](../reviews/S23_WORKER_INPUT_AUTHORITY_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий diff из 114 путей
вне `docs/implementation/`, SHA-256
`24a42ee45a5cf8416a33762df2ab236282ba2ef1cf2d539d03847dbd6bc1a017`
по отсортированным именам с NUL-разделителем и бинарным хешам содержимого.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15, Temporal 1.29.7, Python SDK 1.36.0, native probe image
`sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| TDD `test_platform_credentials.py -k requires_attempt_proof` | До правки один ожидаемый fail, четыре deselected. |
| `make pre-push-fast` | Exit 0. 2051 passed, 0 failed/skipped, три предупреждения OTel. Ruff, mypy (308 файлов), 15 import contracts. |
| `make db-snapshot` | Exit 0, штатный skip после записи snapshot. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. Mirror, validators и compatibility прошли. |
| PostgreSQL и ar2 по команде ниже | Exit 0, 49 passed, 0 failed/skipped, одно предупреждение SQLAlchemy `xid8`. Проверены upgrade empty/0067, drift, ACL/RLS, другая выдача, отсутствующая и устаревшая выдача, чужие ссылки, повтор nonce и истечение ar2. |
| `make infra-check infra-scan-secrets`, `bash -n` и `git diff --check` | Exit 0. Compose 22/22/22/24, 0 нарушений и 0 findings. |
| Защищённый Compose probe | Exit 0, 1 passed, 0 failed/skipped, 23.23 с. Digest взят из фактического SDK token. Подписанная проверка прошла через отдельную Worker DB роль. Gate, Policy и исполнитель тестовые. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/unit/test_platform_credentials.py \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_platform_request_nonces.py \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
bash -n infra/config/postgres/entrypoint.sh
bash -n infra/config/postgres/provision.sh
```

Тест вызывает guard внутри процесса. Для штатной выдачи входа нужны
версионированный HTTP-контракт, отдельный повтор после старта и атомарная
проверка live Gate, receipt и срока credentials после блокировок.
Общий `make pre-pr` и Linux CI относятся к итоговому diff G03.
Статус **IMPLEMENTATION NOT VERIFIED**.

## ADR-197 · Повторный вход Worker после старта

Backend проверяет один подписанный ar2 и потребляет один nonce.
Первый вход возвращает тип с lease. Повтор начатого WorkerRun возвращает
тип с возможным `existing_result_id` и точным сроком credentials.
0069 `4e8bc21f760a` добавляет resolver и точечный EXECUTE только Worker
Backend-роли. Исторические записи сохраняются. Ссылка соответствует
`existingResultId` в действующем DOC-088. HTTP-ответ входит в продолжение.

0069 сверяет последний receipt, точные tenant/Operation/Plan v2 и
привязку Workflow Run/Activity, started и latest READY evaluation,
актуальные Task/Definition и grant. Отзыв, отмена, смена версии Task и
устаревшая evaluation закрывают доступ. Исторический lease подтверждает
хеш оценки. После состоявшегося старта актуальность определяется
grant, сроком ar2, дедлайном Run и текущим состоянием.
Сохранённый Result проверяется по Run, tenant и версии контракта.
При `RESULT_SUBMITTED` точная запись результата обязательна.

Изменены `application/worker_input_authority.py`, 0069, schema snapshot,
grants audit, PostgreSQL-тесты, тест native Compose, ADR, handoff,
статус, паспорт G03, gaps, ECC и обе карты traceability.
[Независимое ревью](../reviews/S23_WORKER_INPUT_RESUME_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий diff из 115 путей
вне `docs/implementation/`, SHA-256
`05d8d784316f39447b73ce31b7f16276683fe406825eba0cf89ea46792f2d718`
по отсортированным именам с NUL-разделителем и бинарным хешам содержимого.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15, Temporal 1.29.7, Python SDK 1.36.0, native probe image
`sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| PostgreSQL TDD `test_native_auth_control.py -k worker_schedule` | До 0069 ожидаемый `RESOURCE_NOT_FOUND` на повторном входе. 1 failed, 1 passed, 1 deselected. |
| `make pre-push-fast` | Exit 0. 2051 passed, 0 failed/skipped, три предупреждения OTel. Ruff, mypy (309 файлов), 15 import contracts. |
| PostgreSQL по команде ниже | Exit 0, 46 passed, 0 failed/skipped, одно предупреждение SQLAlchemy `xid8`. Upgrade empty/0068, drift, ACL/RLS, старый receipt, истёкший исторический lease при действующем grant, смена Task, отмена, отзыв и точный Result. |
| `make db-snapshot` | Exit 0, штатный skip после записи snapshot. |
| `make contracts-check contracts-test infra-scan-secrets`, `git diff --check` | Exit 0, 53 passed, 0 failed/skipped, 0 findings. |
| Защищённый Compose probe | Exit 0, 1 passed, 0 failed/skipped, 23.32 с. Первая SDK attempt фиксирует Result, потеря завершения имитируется после commit. Вторая SDK attempt восстанавливает ID под выделенной ролью и завершает Activity. Проверены один Result, один старт и replay. Policy, Gate и исполнитель тестовые. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_platform_request_nonces.py \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Для штатного DOC-088 остаётся атомарная команда финального допуска
и выдачи входа. Она должна повторно проверить ar2, свежие Policy/Gate,
grant, receipt и наличие сохранённого Result до запуска reasoning. Lookup
метаданных сам по себе не покрывает конкурентный commit результата.
Общий `make pre-pr` и Linux CI относятся к итоговому diff G03.
Статус **IMPLEMENTATION NOT VERIFIED**.

## ADR-198 · Транзакционная проверка повторного входа

0070 `cf42ad86be19` добавляет финальную проверку повтора под выделенной
Worker Backend-ролью. Она повторно проверяет receipt, grant, Gate,
версию задачи и срок ar2 после ожидания блокировок. Если конкурентная
транзакция записала Result, Backend получает свежий ID. Замена попытки
или отзыв grant закрывает доступ. Режим `READ COMMITTED` нужен для
снимка после ожидания, поэтому иной режим отклоняется.

Изменены 0070, `application/worker_input_authority.py`, grants audit,
schema snapshot, PostgreSQL-тесты и сетевой native probe. Миграция
добавляет один EXECUTE под утверждённой Worker Backend-ролью и
сохраняет существующие данные. Изменения относятся к внутреннему
резолверу. HTTP-поверхность DOC-088 проходит дальнейшую интеграцию.
Обновлены ADR, статус, handoff, паспорт G03, gaps, ECC и traceability.
[Независимое ревью](../reviews/S23_WORKER_RESUME_LOCK_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий diff из 116 путей
вне `docs/implementation/`, SHA-256
`757eceb5e2407eef454e9fb4599b26111bfb337b6884b7fcccac51ceb8415018`
по отсортированным именам с NUL-разделителем и бинарным хешам содержимого.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15, Temporal 1.29.7, Python SDK 1.36.0, native probe image
`sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| TDD `test_native_auth_control.py -k 'worker_schedule and task'` | До 0070 ожидаемый отказ из-за отсутствия `lock_resume`. 1 failed, 4 deselected. |
| `make pre-push-fast` | Exit 0, 2051 passed, 0 failed/skipped, три предупреждения OTel. Ruff, mypy (310 файлов), 15 import contracts. |
| PostgreSQL по команде ниже | Exit 0, 47 passed, 0 failed/skipped, одно предупреждение SQLAlchemy `xid8`. Upgrade empty/0069, drift, ACL/RLS, обновление Result, смена receipt, отзыв и истечение ar2 во время ожидания блокировки, отказ в `REPEATABLE READ`. |
| `make db-snapshot` | Exit 0, штатный skip после записи snapshot. |
| `make contracts-check contracts-test infra-scan-secrets`, `git diff --check` | Exit 0, 53 passed, 0 failed/skipped, 0 findings. |
| Защищённый Compose probe | Exit 0, 1 passed, 0 failed/skipped, 25.07 с. Потеря завершения после commit Result, retry с реальным SDK-токеном, блокирующая проверка под Worker Backend-ролью, один Result и один старт, replay. Policy, Gate и исполнитель тестовые. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py \
  backend/tests/integration/postgres/test_platform_request_nonces.py \
  backend/tests/integration/postgres/test_migrations.py \
  backend/tests/integration/postgres/test_schema_drift.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Для подключения штатного DOC-088 нужно выполнять чтение payload
в этом же Worker Backend UoW, собрать живую Policy/Gate до транзакции
и повторно проверить срок перед ответом. Узкая команда первого старта
и идемпотентность модельного эффекта после commit остаются открыты.
Общий `make pre-pr` и Linux CI относятся к итоговому diff G03.
Статус **IMPLEMENTATION NOT VERIFIED**.

## ADR-199 · Транзакционная проверка первого входа

0071 `5ce321db8a97` добавляет `platform.lock_worker_input_first` под
выделенной Worker Backend-ролью. В `READ COMMITTED` она блокирует
родительское назначение, Operation, WorkerDefinition, Run, Task,
dispatch и grant. После ожидания повторно проверяет последнюю выдачу
Activity, срок ar2, действующий grant и связанный с Gate lease. Метод
`WorkerInputAuthority.lock_first` сравнивает весь `DispatchLease` с
предварительным допуском. Проверка действует до завершения UoW.

Изменены миграция 0071, `application/worker_input_authority.py`, grants
audit, schema snapshot и три файла тестов PostgreSQL/native Temporal.
Миграция добавляет одну функцию и один `EXECUTE`. Проверка читает только
метаданные. Доменная история, аудит, входные данные и HTTP-контракты
сохраняют действующее поведение. Обновлены ADR, статус, handoff, паспорт
группы, gaps, ECC и traceability. [Независимое ревью](../reviews/S23_WORKER_FIRST_INPUT_LOCK_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий срез включает
117 изменённых путей вне `docs/implementation/`, SHA-256
`2209ec290130f54c925591d8777f4d9a8ebff2135e5576af465744055a0b37d5`
по отсортированным именам с NUL-разделителем и бинарным SHA-256
содержимого. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16.15, Temporal 1.29.7, Python SDK 1.36.0. Native
probe image `sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, 1 ожидаемый skip после записи. Drift проверен следующим прогоном. |
| `make pre-push-fast`, повторный `make backend-check` | Exit 0, 2051 passed, три предупреждения OTel, Ruff, mypy (311 файлов), 15 import contracts. |
| PostgreSQL, общий прогон ниже | Exit 0, 73 passed, одно предупреждение SQLAlchemy `xid8`. Миграции, drift, аудит ролей, отсутствие table grants, первый вход и повтор. |
| PostgreSQL, точечные прогоны финальных тестов | Exit 0, 4 passed / 1 deselected для Worker, 1 passed / 32 deselected для upgrade 0070 → 0071. Подмена lease и evaluation, истечение ar2 и новая выдача во время ожидания, отказ после старта и в `REPEATABLE READ`. |
| `make contracts-check contracts-test infra-scan-secrets`, `git diff --check` | Exit 0, 53 passed, 0 findings. |
| Native Compose probe | Exit 0, 1 passed. Реальный SDK-токен проверен в Worker UoW. Запись старта и результата прошла в отдельной API-транзакции с тестовым Gate. Повтор и replay прошли. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/{test_native_auth_control,test_platform_request_nonces,test_migrations,test_schema_drift,test_repositories}.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py -k worker_schedule --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_migrations.py -k cf42ad86be19 --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

До штатного старта нужны авторитетные текущие факты Policy и Gate.
Общий `PolicyEngine.decide` поддерживает пользовательскую идентичность,
а проверка Worker grant использует отдельную границу. Тестовая оценка
и сохранённый `READY` не дают актуального допуска. Команда старта под
Worker Backend-ролью должна выполнить финальный Gate, переход, событие,
Outbox и аудит в одной транзакции с проверкой срока lease на commit.
Затем подключается выдача входа через DOC-088. Полный `make pre-pr`
и Linux CI относятся к общей приёмке. **IMPLEMENTATION NOT VERIFIED**.

## ADR-200 · Проверка Run grant при выдаче lease

Доверенный Backend под `ai_res_api` сверяет Run grant при выдаче
dispatch lease и повторно перед первым стартом защищённого Plan v2.
Точная ссылка из `GateSnapshot` входит в digest оценки. Запрос
сравнивает ID и scope hash с `ReadinessEvaluation` и текущим grant,
проверяет tenant, Run, версию Policy, право `read_input`, отзыв и срок.
Блокировка grant сохраняется до конца транзакции. Срок lease ограничен
ранним из срока grant, Run deadline и переданного срока полномочий,
а также настроенной длительностью lease.

Изменены `application/readiness_dispatch.py`, `application/worker_dispatch.py`,
`modules/readiness/snapshot.py` и тесты `test_repositories.py` и
`test_readiness_snapshot.py`. Публичные и private HTTP-контракты,
SQL-права и миграции сохраняются. Ревизия остаётся `5ce321db8a97`.
Исторические snapshot без точного grant сохраняют прежний digest.
Старые оценки защищённого Plan v2 требуют пересчёта перед выдачей lease.
Сценарии Plan v1 продолжают работать. Обновлены ADR, статус, handoff,
паспорт группы, gaps, ECC и traceability. [Независимое ревью](../reviews/S23_DISPATCH_GRANT_REVALIDATION_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий срез включает 117
изменённых путей вне `docs/implementation/`, SHA-256
`d7dbfca260c636fb31411f757b20ec6b0a056ed53ec73dc7630ac8c51f9a4457`
по отсортированным именам с NUL-разделителем и бинарным SHA-256
содержимого. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15. Для отдельного native probe использованы Temporal 1.29.7,
SDK 1.36.0 и образ `sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| `test_repositories.py -k 'canonical_events and grant_revoked'` до правки | Exit 1. 1 failed, 29 deselected. Lease выдавался при отозванном grant. |
| `make pre-push-fast` | Exit 0, 2052 passed, три предупреждения OTel. Ruff, mypy, 15 import contracts. |
| PostgreSQL по команде ниже | Exit 0, 75 passed за 129.15 с, одно предупреждение SQLAlchemy `xid8`. План v1/v2, несовпадение ID, хеша, Policy и действия, старый snapshot, отзыв и истечение при ожидании, atomic start, миграции, ACL и drift. |
| `make contracts-check contracts-test infra-scan-secrets`, `git diff --check` | Exit 0, 53 passed, 0 findings. |
| Native Compose probe | Exit 0, 1 passed за 26.13 с. Проверяет защищённый транспорт и повтор. Запись использует тестовый Gate. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/{test_repositories,test_native_auth_control,test_migrations,test_schema_drift}.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Остаются живое решение Policy для service identity, остальные источники
Gate и атомарная команда на выделенной Worker Backend-роли. Срок ar2
нужно учитывать отдельно от lease внутри штатного входа. Полный
`make pre-pr` и Linux CI относятся к итоговой приёмке G03.
**IMPLEMENTATION NOT VERIFIED**.

## ADR-201 · Проверка Policy на входе Worker

0072 `b4f127c093e6` предоставляет Worker Backend один `EXECUTE` для
получения точных ссылок Task, WorkerDefinition, ContextPackageVersion,
хеша scope grant и версии Policy. Функция повторно проверяет нужную ветку
первого или повторного входа по текущему receipt. Права таблиц не меняются.
Миграция не изменяет исторические данные. Обновлён SQL snapshot.

`WorkerInputAuthority` требует `PolicyDecisionPort` и вызывает его после
закрытия транзакции предварительного допуска. Для ALLOW должны совпасть
версия решения и версия grant, которую resolver сверил с Gate. Payload и
digest ar2 в запрос Policy не попадают. Точная привязка к dispatch, receipt,
фактам и подписанному сроку проверяется перед эффектом под блокировками.
Отказ возвращает единый 404, ошибка и тайм-аут Policy дают безопасный 503.

Изменены миграция, SQL-аудит ролей, snapshot, `worker_input_authority.py`
и три PostgreSQL/native теста. HTTP wire и публичные контракты сохраняют
прежние схемы. Обновлены ADR, статус, handoff, паспорт группы, gaps,
traceability и ECC. [Независимое ревью](../reviews/S23_WORKER_INPUT_POLICY_REVIEW.md).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Рабочий срез включает 118
изменённых путей вне `docs/implementation/`, SHA-256
`344e8957071fcfb6beb190e8d7c13a8fb1b327b564dab1e200607a0f84c3f174`
по отсортированным именам с NUL-разделителем и бинарным SHA-256
содержимого. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15, Temporal 1.29.7, SDK 1.36.0, образ
`sha256:9b99e13d449ee131f7a06e86157231f8b2911c0f85bd9408a62ce4a78b02521c`.

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, 1 ожидаемый skip после записи. Drift проверяется отдельно. |
| `make pre-push-fast` | Exit 0, 2052 passed, три предупреждения OTel. Ruff, mypy, 15 import contracts. |
| PostgreSQL по первой команде ниже | Exit 0, 83 passed за 165.02 с, одно предупреждение SQLAlchemy `xid8`. Миграции с пустой БД и 0071, grants audit, RLS, drift, Gate и вход Worker. |
| Повторный `test_native_auth_control.py` на финальном коде | Exit 0, 5 passed за 43.86 с. Оба пути проверяют точные Policy факты без открытой Worker-транзакции, DENY, approval, несовпадение версии, недоступность, тайм-аут и невозможность продлить подписанный срок. |
| `make contracts-check contracts-test infra-scan-secrets`, `git diff --check` | Exit 0, 53 passed, 0 findings. |
| Native Compose probe | Exit 0, 1 passed за 26.59 с. Реальный SDK-токен, тестовые Policy и Gate, первый вход, retry и replay. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/{test_native_auth_control,test_platform_request_nonces,test_migrations,test_schema_drift,test_repositories}.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/test_native_auth_control.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Для DOC-088 нужен реальный источник Policy с ACL точного контекста и его
ресурсов. Packaged Policy для пользователей не выдаёт Worker ALLOW.
Затем нужны финальный Gate, атомарная запись первого старта и аудит под
Worker Backend-ролью. Полный `make pre-pr` и Linux CI относятся к общей
приёмке G03. **IMPLEMENTATION NOT VERIFIED**.

## Автономное продолжение G03

**2026-11-24 · базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` ·
`feat/g03-worker-execution` · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Контроль выполнялся на рабочем diff. Среда Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker Desktop 29.2.0, PostgreSQL 16.15, Temporal server
1.29.7 / SDK 1.36.0, LangGraph 1.2.22.
SHA-256 diff и новых файлов в `backend/`, `infra/`, `contracts/` и
`Makefile` — `4a5c38a8535466bd0171c44e116bb882a5caa58ce88951ae755c16fa983d7364`.

| Участок | Scope, файлы и результат |
|---|---|
| Точный ACL и Gate | `application/worker_input_policy.py`, `application/context.py`, `application/readiness_dispatch.py`, 0074. Worker Policy сверяет grant с sealed Context и активные объекты. Gate lease Plan v2 требует актуальные refs evidence Manager и установленный бюджет соответствующего Run и model profile. |
| DOC-088 checkpoints | `api/worker_checkpoints.py`, `api/serve_worker_checkpoints.py`, `application/worker_checkpoint_{broker,store}.py`, `runtime/worker_checkpoint_{client,checkpointer}.py`, `platform/checkpoint_contract.py`, 0077 и отдельный provision `infra/config/postgres/worker_checkpoints.sql`. Приватный TLS-listener разделяет Worker authority и checkpoint DB pools. Четыре команды проверяют текущий receipt, действие, nonce, scope, Gate и Policy. Успех, checkpoint и идемпотентность атомарны. |
| Приватный Worker client | `runtime/worker_platform_client.py`, `runtime/assigned_worker.py`, `platform/worker_runtime_contract.py` и `orchestration/workers.py`. Клиент подписывает точный запрос, ограничивает ответ и запрещает redirects. Host-композиция связывает текущую Temporal Activity с shared transport, reasoning и checkpoint saver. Требует переданный управляемый gateway. Штатный launch/config всё ещё закрыт. |
| Авторизация `STORE_RESULT` | `application/worker_input_authority.py`, `application/worker_input_policy.py` и 0082. Связаны exact ar2, body hash, последний receipt, свежий Gate, grant action и ACL Context. Запись может использовать проверенное полномочие после выдачи доверенного точного `WorkerResultScope`; HTTP-команда эффекта остаётся открытой. |
| Учёт G-145 | `application/worker_budget.py`, `application/product_model_budget.py`, 0073, 0079, 0081. Месячный USD-limit OD-21 и индивидуальный Run budget резервируются одним ID и в одной транзакции. Неизвестный settlement остаётся зарезервированным. |
| S24 и S25 | Добавлены независимые прикладные команды, модели и миграции. Собственные статусы и контракты приведены в [S24](S24_manager_worker_coordination_REPORT.md) и [S25](S25_independent_qa_rework_REPORT.md). |

Миграции 0073–0082 добавляют immutable записи, составные связи, ограниченные
definer функции и tenant FORCE RLS. Проверены upgrade с пустой БД и с
предыдущей head, postflight, grants и schema drift. Checkpoint schema
проведена внешним provision согласно ADR-036. Старая перегрузка audit
удаляется и проверяется повторным provisioning. В текущем срезе новых
публичных операций и изменений legacy payload нет. Приватный DOC-088
использует утверждённые маршруты.

| Проверка | Результат и граница |
|---|---|
| `make pre-push-fast` | Exit 0. Ruff и strict mypy, 15 import contracts, 2096 unit/architecture/contract tests. |
| Профильный PostgreSQL | Exit 0. 114 passed за 215.66 c на срезе до повторных исправлений S24/S25. Дополнительные проверки точных сценариев и миграций приведены в соответствующих отчётах. |
| PostgreSQL после 0082 | Exit 0. 68 passed за 62.35 с, включая grants, drift, Worker budget, checkpoint, coordination, review, verification и result authority. |
| `pytest -q tests/integration/postgres/{test_worker_result_authority,test_worker_checkpoint_authority}.py --tb=short` из backend | Exit 0. 4 passed за 15.37 с после исправления JSON parser. |
| `pytest -q tests/integration/postgres/{test_schema_drift,test_worker_checkpoint_store}.py --tb=short` из backend | Exit 0. 4 passed за 10.01 c после проверки повторного provisioning на прежней сигнатуре аудита. |
| `pytest -q tests/integration/postgres/test_agents_execution_schema.py --tb=short` из backend | 32 passed за 21.38 c после обновления проверки точного состава таблиц и проверки неизменяемости результата с появившимися FK на него. |
| `PATH=/opt/homebrew/opt/openssl@3/bin:$PATH make infra-check infra-test contracts-check contracts-test infra-scan-secrets` | Exit 0. 245 passed/148 runtime skipped, 53 контрактных, 0 находок. Системный LibreSSL не поддерживал использованный Ed25519. Homebrew OpenSSL 3 использован только для данного запуска. |
| Изолированный native Compose | Exit 0, 1 passed за 34.80 с после 0082. Фикстура нативной выдачи запустила реальный LangGraph, провела четыре команды по приватному TLS, восстановила checkpoint и отказала прежней попытке. Backend input/start/result и часть фактов Gate предоставлялись тестовой композицией. |
| `backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q backend/tests/integration/temporal --tb=short` | Exit 0, 18 passed в 10.45 с. Для локального тестового стенда использован временный пустой `DOCKER_CONFIG` с уже загруженным pinned Docker image. |
| `make backend-test` | Прогон стартовал до последних исправлений, exit 2. Три старых отказа по inventory, проверке immutable результата и drift повторно прошли в наборе из 68 PostgreSQL tests. Общий прогон остановлен после зависания `docker-credential-desktop list`, предварительно 1455 passed, 3 failed, 4 skipped. Полного результата этого gate нет. |

```sh
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/{test_repositories,test_native_auth_control,test_platform_request_nonces,test_migrations,test_schema_drift,test_worker_budget,test_product_model_budget,test_worker_checkpoint_authority,test_worker_checkpoint_store,test_worker_coordination,test_worker_reviews,test_worker_verification}.py --tb=short
backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -q \
  backend/tests/integration/postgres/{test_agents_execution_schema,test_schema_drift,test_worker_budget,test_product_model_budget,test_worker_checkpoint_authority,test_worker_checkpoint_store,test_worker_coordination,test_worker_reviews,test_worker_verification,test_worker_result_authority}.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Состояние по безопасности и review в [отдельном отчёте](../reviews/G03_COORDINATION_AND_QA_REVIEW.md).
Для полной приёмки нужны штатный Producer Plan v2, атомарный input/start и
сохранение результата через DOC-088, модельный допуск/egress с общим бюджетом,
запуск coordination и QA, отмена и сверка доменных эффектов. Действующие
полномочия `plan-tasks` возвращают только OperationStatus. Вариант передачи
готового назначения предложен в [NCP-23](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-23--передача-готового-worker-dispatch-в-plan-v2).
Закрытие группы требует полного `make pre-pr` и Linux CI по итоговому SHA.
Эти проверки и доставка остаются открыты. Платных вызовов — 0.

## Допуск входных ссылок и транзакционная запись результата

**2026-11-24 · ADR-208 · технический срез S23.** Ветка
`feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 diff и новых
файлов в `backend/`, `infra/`, `contracts/` и `Makefile` —
`1fc41b38a2c2c55ba2eeeacb80867412ac934adb18db687185ce62d457ed85ae`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15/Testcontainers и isolated Compose с Temporal 1.29.7.

- 0083 и `application/worker_result_input_scope.py` сохраняют только
  точные ссылки из проверенного envelope. Backend и БД связывают Run,
  assignment, Gate, Context и grant. Оба проверяют ресурсы, база удерживает
  блокировки активных корневых объектов. В `start_worker_run` scope и первый
  старт подтверждаются вместе. Замена receipt или отказ в старте откатывают
  scope. Существующие сохранённые результаты сохраняются без backfill.
- 0084–0085, `application/worker_result_submission.py` и закрытый listener
  реализуют согласованный DOC-088 `POST /internal/v1/worker-runs/{workerRunId}/result`.
  Выделенная Backend-роль имеет точечные функции проверки и записи.
  Действующий ar2 и grant, входные ссылки и закреплённая выходная схема
  проверяются перед действием. Result, HMAC receipt, проекция
  `RESULT_SUBMITTED`, Outbox, история и аудит атомарны. Клиент получает
  точный UUID после commit. Повтор требует новый nonce и то же тело.
- Поддерживается повтор после смены активного HMAC-ключа, пока его версия
  остаётся в кольце. Секреты кольца и исходный ключ команды не передаются
  в SQL. Контракт Worker отклоняет bare ar1/ar2 в строковых значениях.
  На закрытом TLS listener метрики используют route template, method и
  status class, а трассировка передаёт стандартный trace context.
- Публичный API и канонические файлы не изменены. Outbox выпускает
  существующий `worker_run.result_submitted`. Его `contentChecksum`
  проходит только в точном поле этого события и только как SHA-256.
  Для закрытого маршрута требуются DOC-007, output schema registry и
  Backend keyring. Развёртывание требует head с 0085.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0. Ruff, strict mypy, 15 import contracts, 2099 тестов за 13.80 с, 3 имеющихся предупреждения OTel. |
| Профильный PostgreSQL | Exit 0. 121 passed за 108.07 с. Проверены grant/архивирование, запись и повтор, откат статуса и Outbox при ошибке аудита, текущее время, exact proof, schema drift и safety доменных ролей. |
| Миграции с пустой БД и с 0082 | Exit 0. 2 passed, 34 deselected за 14.55 с. Существующий Result сохраняется, без новых прав на внутреннюю функцию публикации. |
| Изолированный TLS + native Temporal + PostgreSQL | Exit 0, 1 passed за 25.12 с. Сначала поддельная ссылка и bare ar2 отклоняются, затем новый результат подтверждается по TLS. Следующая Activity получает тот же UUID. Проверены `RESULT_SUBMITTED`, запись Outbox, trace header и восстановление checkpoint на реальном LangGraph. Полные факты Gate и первый вход предоставляет синтетическая фикстура. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0. 53 контрактных теста, 0 находок. OpenSSL 3 поставлен первым в PATH для локального запуска. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/{test_worker_result_input_scope,test_worker_result_authority,test_worker_result_submission,test_worker_checkpoint_authority,test_worker_result_service,test_repositories,test_event_delivery,test_agents_execution_schema,test_schema_drift}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'from_empty or result_submission_upgrade' --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Независимое review проверило SQL-атомарность, отсутствие общих прав Worker,
точное ограничение checksum, HMAC, срок grant и архивирование.
[Выводы и исправления](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-208).
Следующая интеграция — живые источники полного Gate, атомарный первый
старт и `READ_INPUT` под Worker Backend-ролью, штатный Producer Plan v2 по
NCP-23, Notice и coordination/QA. В текущей области Result допускаются
только whole-version evidence. Для proposal, payload и tool refs нужны
собственные источники допуска. Полный `pre-pr` и Linux CI относятся
к общей приёмке. Реальной модели и платных вызовов в проверках не было.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Защищённая запись WorkerNotice

**2026-11-24 · ADR-210 · технический срез S23.** Ветка
`feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 diff и новых путей
в `backend/`, `infra/`, `contracts/` и `Makefile`
`e56edc5ff2ca6bca1441fa9902e91df56168c8f7a429d4e7723a68d0a75725d1`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15 и изолированный Temporal 1.29.7.

- `api/worker_checkpoints.py` и `api/serve_worker_checkpoints.py`
  подключают согласованный DOC-088 `POST /internal/v1/worker-runs/{workerRunId}/notices`
  к приватному TLS listener. Метод требует явного opt-in, DOC-007 и
  Backend keyring. `runtime/worker_platform_client.py` подписывает
  действие, путь и байты тела со свежим nonce для каждого запроса.
- `application/worker_input_authority.py`, `worker_input_policy.py` и
  `worker_notice_submission.py` связывают текущую выдачу Activity с
  отдельным правом `worker_run.store_notice`. После независимой Policy
  PostgreSQL под блокировками подтверждает текущие Gate, grant, состояние
  и каждую точную ссылку из первого допущенного envelope.
- Миграция 0087 добавляет `agents.worker_notices` и приватные receipt,
  FORCE RLS, запрет изменений и две точечные SQL-функции выделенной роли.
  Notice, receipt и аудит подтверждаются одной транзакцией. Ключ и
  отпечаток точного тела хранятся как разные HMAC под сохранённым `key_id`.
  Новый Notice возможен в `STARTING` после допущенного старта и `RUNNING`.
  После Result допускается только точный повтор при текущем разрешении.
  Смена активного ключа сохраняет повторы при наличии прежнего ключа.
- Аудит содержит ссылки и correlation. Текст остаётся в защищённом
  Notice, в Outbox общий `WorkerNotice` тип отсутствует по DOC-008.
  Закрытый transport продолжает передавать trace context и метрики
  с route template. Предыдущие записи и публичные форматы совместимы.
  Вложенные заявки S24 получают явный отказ до записи, пока отдельная
  интеграция не гарантирует сохранение `REQUESTED` и видимость для Manager.

| Проверка | Результат |
|---|---|
| Клиентская регрессия до исправления | Новый тест `test_worker_notice_retry_keeps_body_and_signs_a_fresh_nonce`, exit 1 из-за отсутствующего метода. После реализации exit 0, все 7 тестов файла прошли. |
| `make pre-push-fast` | Exit 0. Ruff, strict mypy 350 файлов, 15 import-linter contracts, 2102 passed, 3 предупреждения OTel, 0 failed/skipped. |
| Целевой POST на PostgreSQL | Exit 0, 3 passed. Отказ до старта, при неверных подписи, evidence, scope и Policy, при повторе nonce и отзыве grant. Конкурентный повтор, несовпадающее тело или ID, ротация и отозванный ключ, откат записи и receipt при отказе аудита. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 63 passed за 94.14 с, 0 failed/skipped. Включает Notice, Result, checkpoint, native auth-control, grants, FORCE RLS и schema drift после генерации. |
| Миграции | Команда ниже, exit 0, 4 passed, 33 deselected, 0 failed/skipped. Empty/head, upgrade с 0082 и 0086 с сохранением прежнего Result и полномочия ролей. `make db-snapshot` давал один ожидаемый skip режима записи. |
| Изолированный native Temporal + PostgreSQL TLS | Exit 0, 1 passed за 41.92 с. Первая выдача Activity записала Notice, следующая получила прежний ID после `RESULT_SUBMITTED`, а новая запись была отклонена. Реальные PostgreSQL-роли, checkpoint, Result и replay прошли. Первоначальный вход и источники Gate предоставляла тестовая композиция. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped, валидация и совместимость прошли. |
| `make infra-check`, `make infra-scan-secrets`, `git diff --check` | Exit 0, 4 варианта Compose, 0 нарушений и 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_notice_submission,worker_result_submission,worker_result_input_scope,worker_checkpoint_authority,worker_result_service,native_auth_control,agents_execution_schema,schema_drift}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or worker_authority_has_no_native_or_worker_table_grants' --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Два независимых review проверили SQL, роль, проверку текущих полномочий,
связь с DOC-088, HMAC и совместимость listener. Замечания к открытому
отпечатку тела и конфигурации закрыты. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-210).
Обновлены ADR, handoff, паспорт G03, статус, gaps, traceability и ECC evidence.
Следующие интеграции сохраняют штатный первый `READ_INPUT`, живые источники
Gate и штатную доставку предложений S24. Запись вложенной заявки в
тестовой композиции теперь проверена в ADR-212. Для штатной передачи
готового назначения открыт NCP-23. Полный `make pre-pr` и Linux CI относятся
к общей приёмке. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Точный профиль модели Worker

**2026-11-25 · ADR-224 · S23.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`a1574acb57990b077bfd9a9d44d02916682c89c7de15aba97c37e0bfc65ff757`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `llm/types.py` вводит внутренний `LLMRequest.require_exact_profile`.
  `runtime/worker_reasoning.py` устанавливает его для назначенного Worker
  и проверяет профиль результата до разбора и сохранения.
- `llm/gateway.py` использует один профиль и допускает повтор на том же
  профиле по действующей политике. Реестр перечитывается перед отправкой,
  включая период после резервирования и асинхронного observed-допуска.
  Ошибка проверки закрывает отправку и освобождает неиспользованный резерв.
  В точном streaming отклоняется несовпавшая финальная идентичность.
- `test_llm_gateway.py`, `test_observed_gateway.py` и `test_worker_reasoning.py`
  проверяют fallback, смену и отзыв профиля, отказ при недоступности
  реестра, бюджет и отказ от сохранения результата с чужим профилем.
  PostgreSQL-тест подтверждает сохранение реального `IN_FLIGHT` receipt
  при смене снимка после observed-допуска и отсутствие записи о drift.
- Изменение действует во внутреннем Python DTO, миграция неприменима.
  Проверены существующие зеркала и совместимость DOC-088/AsyncAPI.
  Обновлены ADR, статус, handoff, gaps, карта трассировки и паспорт G03.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-224).

| Проверка | Результат |
|---|---|
| Целевые unit | Exit 0, 125 passed за 1.11 с. Детерминированный transport и синтетический observed authority. |
| Профильный PostgreSQL | Exit 0, 29 passed за 41.44 с. QA HTTP, Review, бюджет и реальный observed receipt при синтетическом transport и смене снимка Registry. |
| `make pre-push-fast` | Exit 0, 2132 passed за 12.66 с, 3 предупреждения OTel. Ruff, strict mypy на 363 файлах и 15 import contracts. Ruff дополнительно пройден на новом PostgreSQL-тесте. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 9.26 с. Повторный secrets scan на итоговом коде и `git diff --check` — exit 0, 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/unit/test_{llm_gateway,observed_gateway,worker_reasoning,worker_platform_client}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_qa_input,worker_reviews,observed_gateway,product_model_budget}.py --tb=short
make pre-push-fast
make contracts-check contracts-test infra-scan-secrets
git diff --check
```

Живой вызов модели требует отдельной проверки grant, срока и бюджета
перед попыткой. Документированный остаток observed-границы — `IN_FLIGHT`
при отзыве между записью допуска и отправкой. Требуется подтверждённое
закрытие такой записи для штатной активации observed-режима.
Для первого `RUNNING` предложен NCP-25 с сохранением старой истории.
Штатный producer зависит от NCP-23. Live-провайдер, полный `make pre-pr`
и Linux CI относятся к общему срезу. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Закрытие допуска модели до отправки

**2026-11-25 · ADR-225 · S23.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`e72b46c186944a58fb29c5c52ef699e09b22ff69d91fd3220020047270884308`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `0099_observed_dispatch_fence.py` (`731ae6b80099` после `5c44e7810098`)
  добавляет фазу отправки и атомарный технический аудит. Старые записи
  получают `LEGACY` и сохраняют проверку прежнего исхода. Подготовленные и
  claimed записи занимают существующий незавершённый слот `IN_FLIGHT`.
  Снимок схемы и ACL-аудит обновлены. Отложенные операторские решения
  о pending receipt требуют нового снимка для точного хеша.
- `modules/model_registry/{admission,gateway_admission}.py` связывают
  claim и закрытие с точным ticket, managed versions и lifecycle fence.
  `NOT_DISPATCHED` допускается только из `PREPARED`. Commit claim
  одноразовый. Прямое создание нового dispatch-аудита ролью API запрещено.
  Состояние и соответствующий аудит проверяются при commit.
- `llm/{admission,gateway}.py` подключают claim для точного observed
  вызова из Worker. Смена профиля до claim закрывает подготовленную запись.
  Смена после claim и неоднозначный commit оставляют `CLAIMED` для сверки.
  Отмена до передачи в transport освобождает резерв. У обычных запросов
  действует совместимый `LEGACY`. Изменения относятся к Backend и
  внутреннему Python-порту. Тесты и отчёт используют текущие DOC-076 и DOC-088.
- Проверены исходный receipt, повтор закрытия, конкурирующий claim,
  неоднозначный commit, отказ прямого SQL, откат при сбое аудита,
  переход с предыдущей ревизии и совместимость. Обновлены ADR, статус,
  handoff, gaps, traceability, паспорт G03 и ECC.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-225).

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, один ожидаемый `skipped` в режиме генерации. Drift проверяется в профильном прогоне. |
| Профильный PostgreSQL | Exit 0, 103 passed, 44 deselected за 77.48 с. Включает upgrade из пустой БД и с 0098, drift, grants/RLS и admission lifecycle. |
| Точный dispatch на итоге | Exit 0, 9 passed за 16.67 с. Включает отдельное закрытие после блокировки профиля с сохранением текущей generation и block. |
| `make pre-push-fast` | Exit 0, 2134 passed за 23.20 с, 3 предупреждения OTel. Ruff, strict mypy на 364 файлах и 15 import contracts. У offline SQL точечно проверена замена пяти ограничений с запретом остальных `DROP`. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 13.90 с, 0 находок. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{model_admission,model_admission_dispatch,model_admission_lifecycle,model_admission_migration,model_admission_restart,observed_gateway,model_registry,schema_drift,migrations}.py \
  -k 'not test_migrations or upgrade_from_empty_reaches_head' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_model_admission_dispatch.py --tb=short
make pre-push-fast
make contracts-check contracts-test infra-scan-secrets
git diff --check
```

PostgreSQL проверяет транзакции и роли. Provider I/O моделируется
синтетическим транспортом. Закрытие подтверждённого отсутствия отправки
доступно только для подготовленной записи. Неизвестный исход и отмена
с незавершённой транзакцией сохраняют сверку. Для G03 остаются штатная
авторизация модели и бюджета, `RUNNING` по NCP-25, назначение через Plan v2,
полный `make pre-pr` и Linux CI. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Резерв бюджета точной попытки QA

**2026-11-25 · ADR-226 · S23.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`0539688fe6ad00d98a71deb5ee4b3b5d63a1e10c8adbb9b2f268d6de0e9428f4`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `application/assigned_worker_model_budget.py` сверяет фактический
  `LLMRequest`, подписанную привязку, подтверждённый envelope и модельный
  допуск. Независимая Policy получает точный запрос перед DB-транзакцией.
  `llm/gateway.py` предоставляет общую формулу оценки токенов, а тариф
  подтверждается парой ставок текущего профиля в PostgreSQL.
- `0100_assigned_worker_model_budget.py` (`14d5a26e0100` после
  `731ae6b80099`) добавляет узкую команду резерва для доверенной API-роли.
  Под блокировками проверяются tenant, профиль, Run, тот же native receipt,
  `RUNNING`, Gate, Context и grant. Прежняя 0081 атомарно списывает лимиты
  QA и продукта на этапе резерва. Поздний отказ по сроку откатывает обе
  записи. Команда 0100 аддитивна и работает поверх существующих данных.
- `application/product_model_budget.py` сохраняет общий путь settlement.
  После утраты полномочий новые hold отклоняются, прежний exact hold
  можно закрыть с исходными данными. HTTP, DOC-088 и полномочия Worker
  остаются в существующей контрактной версии. Обновлены ACL, snapshot,
  ADR, статус, handoff, gaps, traceability, паспорт группы и ECC.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-226).

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, один ожидаемый `skipped` в режиме генерации. Drift сравнен в отдельном PostgreSQL-прогоне. |
| Профильный PostgreSQL | Exit 0, 20 passed, 44 deselected за 49.90 с. Проверены upgrade empty, schema drift, ACL/RLS, оба бюджета, связь с signed QA, откат при бюджетном lock и settlement после отзыва. |
| `make pre-push-fast` | Exit 0, 2134 passed за 19.76 с, 3 предупреждения OTel. Ruff, mypy и import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed за 10.31 с, 0 находок. `git diff --check` — exit 0. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{assigned_worker_model_budget,product_model_budget,worker_qa_input,schema_drift,migrations}.py \
  -k 'not test_migrations or upgrade_from_empty_reaches_head' --tb=short
make pre-push-fast
make contracts-check contracts-test infra-scan-secrets
git diff --check
```

`RUNNING` в тесте задаётся после штатной подготовки подписанного QA.
Штатный переход остаётся по NCP-25. Срез фиксирует бюджетную границу,
а для реального provider I/O требуются проверка при claim, штатный
model Policy, допуск профиля и защищённое подключение gateway, которое
передаёт фактический запрос в новый ledger. Полный `make pre-pr` и Linux
CI относятся к итоговому срезу. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Резерв gateway по фактическому запросу

**2026-11-25 · ADR-227 · S23.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`aa4161340e8f2712ad2c82ec7c3f7b7baa14a5b7adb0b2e95dc29f58cc94b2ca`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `llm/{budget,gateway,types}.py` добавляют внутренний порт резерва
  фактического запроса и профиля, используемый перед каждой попыткой.
  При создании запроса сообщения сохраняются в tuple. Обычные ledger
  используют прежнюю сигнатуру.
- `application/assigned_worker_model_budget.py` требует точные запрос
  и профиль для резерва QA. Вызов только с budget scope отклоняется.
  Срез использует SQL 0100. Миграция и новый HTTP-контракт неприменимы.
- PostgreSQL-сценарий проверяет обе закоммиченные записи до входа в
  синтетический transport и settlement по usage. Отдельные сценарии
  меняют текст той же длины и маршрут с прежним UUID профиля.
  [Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-227).

| Проверка | Результат |
|---|---|
| Профильный PostgreSQL | Exit 0, 31 passed за 34.35 с. Assigned QA, оба бюджета и observed gateway. |
| `make pre-push-fast` | Exit 0, 2135 passed за 17.18 с, 3 предупреждения OTel. Ruff, mypy 366 файлов и 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 9.67 с. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок. Первая проверка распознала выражение подсчёта токенов как литерал секрета. Выражение разбито на две читаемые строки, сканер повторён. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{assigned_worker_model_budget,product_model_budget,observed_gateway}.py --tb=short
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

Доказана связка gateway и резерва на локальной композиции. Проверка
действующей попытки и grant на observed claim, штатный `RUNNING`,
допуск профиля и сквозная приёмка остаются открыты.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Повторная проверка перед транспортом

**ADR-228 · 2026-11-25.** Ledger назначенного QA повторяет независимую
модельную Policy после observed claim. PostgreSQL сверяет действующую
подписанную Activity, Run, Gate, grant, QA envelope, утверждённый профиль,
тариф и срок. Под блокировкой бюджета Run проверяется та же открытая пара
резервов. Отказ или отмена до транспорта освобождает обе суммы. Durable
`CLAIMED` сохраняется для сверки исхода. Тест с реальной записью observed
claim отзывает grant во второй Policy и проверяет ровно `BEGIN` и
`DISPATCH_CLAIMED`, ноль вызовов транспорта и два нулевых settlement.

- Изменены внутренний порт бюджетной проверки, Gateway, ledger назначенного
  QA и PostgreSQL-тесты. Внутренний порт требует verifier при включении
  request-bound резерва. Публичные OpenAPI, AsyncAPI и DOC-088 сохранены.
- Миграция `b36c43a70101` добавляет функцию проверки и точечный `EXECUTE`
  существующей Backend API-роли. Существующие записи и миграции сохраняются.
  Обновлены `schema_snapshot.sql` и `grants_audit.sql`.
- Два независимых ревьюера проверили границы полномочий, классификацию отказов,
  блокировки и сроки. Gateway отклоняет неполный порт до резерва и приводит
  сбои verifier к безусловному отказу перед отправкой. Добавлен observed
  сценарий по замечанию о покрытии.
  [Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-228).
- Обновлены ADR, статус, handoff, gaps, обе карты трассировки, паспорт G03
  и ECC_USAGE.

Локальная проверка выполнена на рабочем diff ветки
`feat/g03-worker-execution` поверх `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Среда Darwin arm64, Python 3.13.5, Docker 29.2.0, PostgreSQL 16.15.

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, 1 ожидаемый skip после генерации. Схема проверяется повторно в PostgreSQL-прогоне. |
| PostgreSQL, пять файлов | Exit 0, 85 passed за 163.39 с, 1 предупреждение SQLAlchemy о типе `xid8`. Проверены upgrade с нуля и предыдущих версий, снимок схемы и grants. |
| Повтор assigned Worker model budget | Exit 0, 17 passed за 37.28 с после усиления проверки причины отказа в тесте. Ruff для изменённого теста прошёл. |
| `make pre-push-fast` | Exit 0, 2135 passed за 19.00 с, 3 предупреждения OTel. Ruff, mypy 367 файлов и 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 10.98 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, сканер вернул 0 находок. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{assigned_worker_model_budget,product_model_budget,observed_gateway,schema_drift,migrations}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_assigned_worker_model_budget.py --tb=short
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

Проверка завершается до сетевой отправки, которая выполняется отдельно.
Связь возвращённого резерва с запросом поддерживает доверенный Gateway.
Хранимая пара подтверждает Run, grant и финансовые факты. Локальный тест
использует синтетический профиль и имитацию транспорта. Штатная активация
потребует решения о Plan v2, подтверждённом `RUNNING` и координации, допуска
профиля, включения producer и общей приёмки. Полный `make pre-pr` и Linux CI
относятся к приёмке объединённого diff G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Привязка запроса модели к сохранённому конверту QA

**ADR-230 · 2026-11-25.** Общий рендерер формирует фиксированное
`SYSTEM` и детерминированный JSON для `USER` из сохранённого
blind-first конверта. В сообщение входят критерии, ограничения, цели,
scope и допущенные ссылки на целые версии. Worker останавливает
независимый QA до gateway при наличии непривязанных выдержек.
Из ранее сохранённого результата возвращается его ID.

Backend воссоздаёт сообщения при создании ledger и сверяет роли, порядок
и точное содержимое, tenant, Run, correlation и допустимый trace context.
Сверка предшествует модельной Policy и записи обоих резервов. PostgreSQL
продолжает проверять совпадение с сохранённым конвертом. Подмена конверта
вместе с хешем и согласованным запросом блокируется в БД.

Изменены `worker_contracts/qa_prompt.py`, `runtime/worker_reasoning.py`,
`application/assigned_worker_model_budget.py` и соответствующие unit и
PostgreSQL-тесты. Контракты DOC-007 и DOC-088, миграции и схема PostgreSQL
сохранены. Обновлены ADR, status, handoff, gaps, обе карты трассировки,
паспорт G03, ECC и отчёт. Обычный Worker сохраняет прежний алгоритм
формирования сообщений. Для допуска нового QA Worker и Backend должны
использовать одну версию рендерера.

Unit-тесты сравнивают сообщения из действительного LangGraph Worker,
переданные шлюзу, с проекцией Backend. PostgreSQL-тесты покрывают
подмену цели, выдержек, системных инструкций и trace context до резерва,
типизированный отказ для некорректного JSON и проверку точного сохранённого
конверта после пересчёта хеша. Два независимых ревью проверили
источник prompt, место отказа и совместимость повтора.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-230).

Рабочий diff ветки `feat/g03-worker-execution` поверх
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Среда Darwin arm64,
Python 3.13.5, Docker 29.2.0, PostgreSQL 16.15.

| Проверка | Результат |
|---|---|
| PostgreSQL, четыре файла | Exit 0, 45 passed за 68.48 с. |
| `make pre-push-fast` | Exit 0, 2136 passed за 14.69 с и 3 предупреждения OTel. Ruff, mypy 369 файлов и 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 7.50 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, 0 находок сканера. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_qa_input,assigned_worker_model_budget,product_model_budget,observed_gateway}.py --tb=short
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

Локальная композиция использует тестовый транспорт. Доказательство
происхождения первичного текста, штатный запуск через Plan v2,
`RUNNING`, координация и активация утверждённого профиля остаются
открыты. Полный `make pre-pr` и Linux CI относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Сохранённая привязка резерва модели

**ADR-231 · 2026-11-25.** Миграция `6fba13c90103` добавляет неизменяемую
запись из UUID резерва и SHA-256 привязки. Отпечаток объединяет точные
Activity, assignment, Run, Gate, grant, профиль, срок и параметры допуска.
Приложение включает хеш фактических сообщений, purpose и trace context.
Запись делается атомарно с обоими бюджетными резервами. Проверка перед
транспортом сверяет сохранённый отпечаток и выполняет действующие проверки
0101 для попытки, полномочий, срока и обеих открытых частей резерва.

Таблица защищена FORCE RLS и запретами UPDATE, DELETE и TRUNCATE.
Действующие Backend-точки SQL сохраняют сигнатуры. Прежние scope-функции
вызываются только от владельца через обёртки. Существующие записи и
обработчик settlement сохраняются. Открытые резервы без отпечатка можно
списать или освободить. Для отправки требуется резерв с привязкой.
После миграции старая версия Backend без `requestDigest` получает отказ
при попытке создать новый назначенный резерв.

Изменены ledger назначенного Worker, миграция, schema snapshot, grants
audit и PostgreSQL-тест. Схемы публичного API и DOC-088 сохранены.
Обновлены ADR, статус, handoff, gaps, traceability, паспорт G03 и ECC.
Независимое security/database review и проверка совместимости подтвердили
ограничение SQL-полномочий. Добавлены три регрессии на одинаковую сумму
с другой попыткой, другим запросом или обычным резервом. Положительные
контроли проверяют допустимость нового точного резерва в каждом случае.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-231).

Рабочий diff ветки `feat/g03-worker-execution` поверх
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Среда Darwin arm64,
Python 3.13.5, Docker 29.2.0, PostgreSQL 16.15.

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, 1 ожидаемый skip после генерации. |
| PostgreSQL, пять файлов | Exit 0, 49 passed за 61.50 с, 43 исключены фильтром. Проверены пустая БД, обновление прежней схемы, drift, RLS и grants. |
| Открытый резерв при переходе 0102 → 0103 | Exit 0, 1 passed за 10.50 с. Прежний резерв участвовал в проверке на 0102, после upgrade списался в обеих книгах, а для отправки потребовалась новая запись с привязкой. |
| `make pre-push-fast` | Exit 0, 2136 passed за 15.52 с и 3 предупреждения OTel. Ruff, mypy 370 файлов и 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 7.95 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, сканер вернул 0 находок. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{assigned_worker_model_budget,product_model_budget,observed_gateway,schema_drift,migrations}.py \
  --tb=short -k 'not test_migrations or upgrade_from_empty or upgrade_preserves_prior_readiness'
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_assigned_worker_model_budget.py::TestAssignedBudgetBindingUpgrade --tb=short
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

Тесты использовали локальный PostgreSQL и тестовый транспорт.
Штатная цепочка Plan v2, первый подтверждённый `RUNNING`, координация,
источник первичного текста и активация утверждённого профиля остаются
открытыми. Общая приёмка с полным `pre-pr` и Linux CI предстоит.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Сверка observed claim перед отправкой

**ADR-232 · 2026-11-25.** Миграция `1c9d30840104` расширяет действующую
Backend-команду предтранспортной проверки. После сверки отпечатка 0103
и под общей блокировкой lifecycle команда читает сохранённый режим
профиля. Для `FLASH_OBSERVED` требуется claim точного assignment в
`IN_FLIGHT / CLAIMED` с текущими поколением, sequence, версией и
отпечатком ожидания. Блокировка профиля прекращает отправку. Команда
затем выполняет существующие проверки Worker, grant и открытого парного
резерва. Срок сверяется после ожидания бюджетной блокировки.

Изменены SQL-команда, snapshot и PostgreSQL-тест назначенного бюджета.
Права вызова сохраняются на прежней Backend-группе. Wire-контракты,
исторические записи и SQL-сигнатуры сохранены. Обновлены ADR, статус,
handoff, gaps, обе карты трассировки, паспорт G03 и ECC.

В сценариях переключения поколения, блокировки модели и отзыва grant
после claim транспорт не вызывается, оба резерва освобождаются.
Записанные `IN_FLIGHT / CLAIMED` и аудит сохраняются для сверки.
Отдельные проверки охватывают чужой claim, отсутствие claim,
`PREPARED`, `VALIDATED` и истечение срока в ожидании блокировки бюджета.
Положительный PostgreSQL-тест проходит через наблюдаемый допуск, тестовый
транспорт и фактический settlement обеих записей. Независимое ревью
подтвердило перенос проверки claim перед финальной проверкой срока.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-232).

Рабочий diff ветки `feat/g03-worker-execution` поверх
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Среда Darwin arm64,
Python 3.13.5, Docker 29.2.0, PostgreSQL 16.15.

| Проверка | Результат |
|---|---|
| `make db-snapshot` | Exit 0, 1 ожидаемый skip при генерации. |
| PostgreSQL, семь файлов | Exit 0, 90 passed за 90.23 с, 43 исключены фильтром. Проверены upgrade, grants, RLS и drift. |
| Истечение срока в ожидании бюджетной блокировки | Exit 0, 1 passed за 9.74 с, 29 исключены фильтром. |
| `make pre-push-fast` | Exit 0, 2136 passed за 13.82 с и 3 предупреждения OTel. Ruff, mypy 371 файл и 15 import contracts. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 7.44 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, сканер вернул 0 находок. |

```sh
make db-snapshot
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{assigned_worker_model_budget,model_admission,model_admission_dispatch,observed_gateway,product_model_budget,schema_drift,migrations}.py \
  --tb=short -k 'not test_migrations or upgrade_from_empty or upgrade_preserves_prior_readiness'
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_assigned_worker_model_budget.py -k waiting_past_its_deadline --tb=short
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

SQL-транзакция завершается перед сетевым вызовом. Сериализация lifecycle
опирается на принятые Backend-команды записи. Тестовый транспорт и
синтетический профиль не активируют внешний сервис. Штатная композиция,
допуск реальной модели, полный `make pre-pr` и Linux CI остаются в общей
приёмке G03. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Отмена во время observed claim

**ADR-233 · 2026-11-25.** Gateway при отмене во время claim вызывает
прежнюю SQL-команду закрытия точного `PREPARED`. Model Admission
сохраняет уже построенный ticket до выхода из UoW и пытается закрыть
receipt при отмене или SQLAlchemy-ошибке около commit. Общий helper
удерживает задачу закрытия при повторной отмене, затем передаёт отмену
вызывающему коду. SQL сохраняет `NOT_DISPATCHED` и аудит только для
подготовленной записи. `CLAIMED` остаётся для сверки. Без отправки
бюджетный резерв освобождается.

Изменены `llm/gateway.py`, `llm/admission.py`,
`modules/model_registry/admission.py` и тесты observed Gateway.
Текущие SQL и PostgreSQL-роли используются в прежней области.
Миграции и публичные или приватные wire-контракты сохранены.
Обновлены ADR, status, handoff, gaps, обе трассировки, паспорт, ECC и review.

Unit-тест воспроизвёл отсутствие вызова закрытия в chat и stream до
правки. После правки обоим режимам добавлена повторная отмена во время
закрытия. PostgreSQL-тесты проверяют отмену и потерю ответа после commit
begin, а для claim проверяют подготовленную и уже зафиксированную запись
в chat и stream. Сценарии подтверждают ноль вызовов транспорта до отмены,
возврат полного резерва, точное состояние receipt и аудит. Новый
request ref проходит после подтверждённого `NOT_DISPATCHED`.
Два независимых ревью проверили закрытие, границу claim и отмену.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-233).

Рабочий diff ветки `feat/g03-worker-execution` поверх
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Среда Darwin arm64,
Python 3.13.5, Docker 29.2.0, PostgreSQL 16.15.

| Проверка | Результат |
|---|---|
| Целевой RED до правки | Exit 1, 2 failed, 29 deselected. Cleanup отсутствовал при отмене. |
| PostgreSQL, пять файлов | Exit 0, 91 passed за 85.48 с после исправлений отмены. |
| PostgreSQL observed Gateway, итоговый прогон | Exit 0, 21 passed за 13.16 с после добавления потери подтверждения commit. |
| `make pre-push-fast` | Exit 0, 2136 passed за 13.26 с, 3 предупреждения OTel. Ruff, mypy 371 файл и 15 import contracts. Ruff для последней правки также прошёл. |
| `make contracts-check contracts-test` | Exit 0, 53 passed за 7.76 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, сканер вернул 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{observed_gateway,model_admission,model_admission_dispatch,assigned_worker_model_budget,product_model_budget}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_observed_gateway.py --tb=short
make pre-push-fast
make contracts-check contracts-test
make infra-scan-secrets
git diff --check
```

Недоступность PostgreSQL, остановка процесса или потеря подтверждения
закрытия могут оставить receipt для сверки. Доказательства получены с
тестовым транспортом. Штатный запуск и полная приёмка G03 открыты.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**


## Подтверждённый старт и чтение назначения Plan v2

**ADR-234/235 · 2026-11-25.** Владелец утвердил рекомендации NCP-23,
NCP-24 и NCP-25 с учётом концепции DOC-001. Manager остаётся
ответственным за готовность, выбор направления и оценку результата.
Backend независимо проверяет допуск и фиксирует точную Activity.
Worker работает в выданном scope, а независимый QA и human approval
остаются отдельными действиями.

- NCP-25. `readiness_dispatch.py` и `worker_runs/repository.py`
  фиксируют `RUNNING` при первом подтверждении текущей Activity.
  Scope входа, проекция, событие `worker_run.started` v1, Outbox и
  аудит используют одну транзакцию. В событии есть точные Gate,
  Workflow ID, Workflow Run ID и версия WorkerDefinition. Уже
  записанные статусы и история сохранены. Для прежних `STARTING`
  требуется отдельное решение о reconciliation.
- NCP-23. `platform_control.py`, `platform_v2.py`,
  `platform_credentials.py`, `platform_control_client.py` и
  `plan_execution.py` добавляют приватную команду DOC-089 для
  действующего Plan v2. Она возвращает пять UUID или типизированное
  ожидание и передаёт `Cache-Control: no-store`. Публичная API- и
  event-форма остались совместимы. Приватный контракт и State Machine
  отражены в зеркале, Registry и manifest v1.12.
- Миграции 0105/0106 расширяют allowlist новых Plan v2, добавляют
  SELECT-only definer только для Platform API и ограничивают
  первый подтверждённый переход. Активации producer и изменений
  существующих назначений или данных в миграциях нет.
- NCP-24 утверждён. Отдельные команды чтения и записи решения
  Manager остаются следующим срезом S24.

Независимый blind-first `g03_review` проверил разрешения SQL и ar2,
проверку текущих Gate, grant и lease, атомарность и совместимость.
Повторное review не выявило дефектов двух изолированных срезов.
Выявлены открытые условия сквозного сценария. Штатная Temporal Activity
Plan v2 ещё не вызывает приватное чтение. Первый HTTP `READ_INPUT`
ищет только уже начатый QA. Native fixture воспроизводит предыдущую
композицию. Этим ограничены локальные доказательства и статус группы.

Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15. База рабочей ветки
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, поверх локального
diff `feat/g03-worker-execution` в `AI-RES-G02`.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0. 2136 passed, 0 failed/skipped, 3 OTel warnings. Ruff, mypy 373 файла, 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0. 53 passed, 0 failed/skipped, 0 находок. |
| `make db-snapshot` | Exit 0, один ожидаемый skip режима генерации. Drift проверен отдельной командой. |
| PostgreSQL · Gate, Worker QA, schema drift, roles and grants | Exit 0, 86 passed, 26 deselected, 0 failed/skipped, 65.67 с. |
| PostgreSQL · upgrade empty / 0104 / historical starts | Exit 0, 5 passed, 41 deselected, 0 failed/skipped, 18.11 с. |
| `python3 -B docs/implementation/tools/check_prompts.py` | Exit 1. Проверены 41 промпт, 26 прежних замечаний в соседних этапах и SLICE-01, 0 замечаний к S22–S25. |
| Temporal · `test_operation_workflow.py` до изменений ADR-234/235 | Exit 0, 14 passed; используется тестовый Temporal, старый путь сохранён. |
| `git diff --check` | Exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{repositories,worker_qa_input,schema_drift,roles_and_grants}.py \
  -k 'readiness_evaluation_and_canonical_events_commit_together or worker_qa or schema_drift or roles_and_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py \
  -k 'upgrade_from_empty or plan_major_upgrade or start_fences_preserve_existing_work' --tb=short
```

[Независимое review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22s23--adr-234235).

Первичный RED нового сценария зафиксировал `STARTING` вместо
`RUNNING`. Подписанный HTTP-тест охватывает чужой Workflow Run,
Operation и assignment, отказ Plan v1, nonce replay и допустимый
свежий повтор. PostgreSQL-тесты охватывают текущую выдачу, отказ
устаревшей Activity, отзыв, неправильную проекцию и откат при сбое
аудита. Полная приёмка, общий native replay и Linux CI относятся к
собранному сценарию G03. **IMPLEMENTATION NOT VERIFIED.**


## Plan v2 в native Temporal и повтор входа

**ADR-236/237.** В `manager_workflows.py`, `manager_activities.py` и
`platform_control_client.py` Plan v2 читает готовое назначение по DOC-089.
Go native frontend проверяет текущую привязку при записи READY и
повторно при scheduling. До history устаревший ответ становится
ожиданием. Отмена при отказе private read сверяется с текущим
состоянием Operation. При повторе Workflow Activity тот же Run
не планируется заново. Scope S24 дополнен защищённой проекцией
ожидающей заявки в Application Service.

Миграция 0107 расширяет ответ ожидания действующего Plan v2. 0110
исключает из выбора назначения, для которых уже есть Activity
issuance. Внутренние повторы Activity сохраняются. Миграции 0108–0109 сохраняют и защищённо повторяют обычный Envelope,
связывают производную координацию с Gate и grant. Миграции применены
только к одноразовым PostgreSQL-средам. Wire-форма DOC-089, публичный
API и историческое исполнение Plan v1 сохранены.

Native Compose проверяет настоящий PlanWorkflow и Manager private
client, две фактические попытки Worker, один Result, повтор Envelope,
отказ после отзыва grant и replay. Готовая Task и факты Gate задаются
тестовой композицией. Это evidence маршрута и границ допуска.
Штатная подготовка, первый HTTP-вход, recovery после уже записанного
READY, команды Manager и QA/rework остаются в интеграции.
[Ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23s24--adr-236237).

Проверенный checkout: `feat/g03-worker-execution` на
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4` с рабочим diff.
Среда Darwin arm64, Python 3.13.5, Docker Desktop 29.2.0,
PostgreSQL 16.15, Temporal 1.29.7, Go 1.27.4 в builder.

| Проверка | Результат |
|---|---|
| Целевой PostgreSQL с 0109, migrations, RLS, grants и drift | Exit 0, 108 passed, 68 deselected, 0 failed/skipped, 113.69 с. |
| PostgreSQL после 0110: Gate, чтение после issuance, drift и upgrades | Exit 0, 28 passed, 68 deselected, 0 failed/skipped, 42.20 с. |
| Изолированный native Compose после 0110 | Exit 0, 1 passed, 0 failed/skipped, 31.03 с. Сборка `postgres-test`, Go suites с pinned toolchain и проверка lock прошли. |
| `make db-snapshot` | Exit 0. Один ожидаемый skip режима записи. Drift подтверждён обычным прогоном. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OTel. После 0110 статический `make backend-check` прошёл на 377 файлах. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 53 passed, 0 failed/skipped, 0 находок. |
| `test_plan_worker_workflow.py` | Exit 0, 3 passed, 0 failed/skipped. Реальный dev Temporal, replay majors 1/2, отмена при отказе read. |
| `git diff --check` | Exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/temporal/test_plan_worker_workflow.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_result_input_scope,repositories,worker_qa_input,schema_drift,roles_and_grants,migrations}.py \
  -k '(not test_repositories and not test_migrations) or readiness_evaluation_and_canonical_events_commit_together or upgrade_from_empty or plan_major_upgrade' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{repositories,schema_drift,migrations}.py \
  -k 'readiness_evaluation_and_canonical_events_commit_together or schema_drift or upgrade_from_empty or plan_major_upgrade' --tb=short
docker build --target postgres-test -t ai-res/temporal-auth-poc-postgres:g03-plan-dispatch-20261125 infra/temporal_auth_poc
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-dispatch-20261125 \
  infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network
```

Полная групповая приёмка, общий `make pre-pr` и Linux CI итогового SHA
остаются открытыми. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**


## Восстановление Plan v2 после отказа schedule

**ADR-239 · NCP-26 · 2026-11-25.** Новый сигнал
`refresh_plan_dispatch` несёт два коротких идентификатора.
Доверенный Backend сохраняет событие по точному dispatch и
типу, посылает его по выделенной mTLS identity dispatcher
и фиксирует подтверждение после ответа Temporal. При
неопределённом исходе повтор использует тот же UUID события.
Native аутентифицирует и повторно сверяет exact Workflow Run,
Operation, namespace и состояние назначения. Worker Activity
сохраняет прежние ограничения Gate, grants и issuance.

Миграция 0112 добавляет FORCE RLS и узкие EXECUTE для
staging, проверки и записи подтверждения. Приватный native
auth-control v1.6.0 и DOC-068 v1.11 описывают контракт.
Публичная поверхность и значения исторических rows сохраняются.
Trusted scan работает только при явных `plan_dispatch_wake`,
`PLAN_EXECUTION` и tenant scopes в существующем файле
reconciliation. В защищённом Compose файл монтируется read-only
в `delivery-control`. Default остаётся выключенным.

Изолированный native тест использует реальные PostgreSQL,
mTLS, Go authorizer и Plan Workflow. Он проверяет допустимый
сигнал для ready work, отказ Manager identity, идемпотентность,
отзыв grant после записи READY, отказ schedule, повторное чтение
через доверенную delivery page и replay. Отдельная PostgreSQL
серия подтверждает конкурентную выдачу, смену версии Task,
депрекейшн определения и повтор после потерянного ответа.
[Ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-239).

Рабочая ветка `feat/g03-worker-execution`, основа
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Darwin arm64, Python 3.13.5, PostgreSQL 16.15, Go 1.27.4,
Temporal 1.29.7.

| Проверка | Результат |
|---|---|
| Целевые PostgreSQL, Temporal, upgrade 0111 → 0112 и drift | Exit 0, 17 passed за 18.50 с. |
| `cd backend && DOCKER_CONFIG="$(mktemp -d)" .venv/bin/pytest -q tests/integration/postgres/test_worker_*.py tests/integration/postgres/test_plan_dispatch_wake.py tests/integration/temporal --tb=short -rs` | Exit 0, 127 passed за 149.68 с. |
| `cd backend && .venv/bin/pytest -q tests/integration/temporal/test_plan_worker_workflow.py::test_idle_plan_wakes_and_reads_without_an_extra_timer --tb=short` | Exit 0, 1 passed. Детерминированный тест ожидающего Plan после истечения окна опроса. |
| `docker build --target postgres-test -t ai-res/temporal-auth-poc-postgres:g03-plan-wake-20261125 infra/temporal_auth_poc` | Exit 0. Два Go suite и pinned lock проверены. |
| Изолированный native Compose | Exit 0, 1 passed за 43.08 с. Реальные PostgreSQL, Temporal и mTLS. Тест содержит обычный dispatch и восстановление после отказа schedule. |
| `make pre-push-fast` | Exit 0, 2136 passed, mypy 381 файл, 15 import contracts, три предупреждения OTel. |
| `make contracts-check contracts-test` | Exit 0, 53 passed. |
| `make infra-check` и `make infra-test` с OpenSSL 3.6.3 | Exit 0, 245 passed, 148 runtime skipped. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, 0 находок. |

```sh
(
  cd backend
  DOCKER_CONFIG="$(mktemp -d)" .venv/bin/pytest -q \
    tests/integration/temporal/test_plan_worker_workflow.py \
    tests/integration/postgres/test_plan_dispatch_wake.py \
    tests/integration/postgres/test_schema_drift.py \
    tests/integration/postgres/test_migrations.py::test_g03_plan_wake_upgrade_preserves_native_audit_and_creates_no_authority \
    tests/unit/test_migration_graph.py --tb=short
)
PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" \
  G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-wake-20261125 \
  infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network
```

В предыдущем полном прогоне Backend первые 1362 теста прошли, четыре
были пропущены, затем snapshot drift остановил прогон. Во время прогона
snapshot уже содержал 0112, а тестовый PostgreSQL был создан на 0111.
Drift итоговой 0112 отдельно прошёл. Полная повторная приёмка Backend,
`make pre-pr`, Linux CI и интеграция продуктового producer остаются
открытыми для G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Первичный конверт из утверждённого PlanItem

ADR-241 подключает `PrimaryWorkerInputForAdmission` к защищённой
команде `start_worker_run`. После финальной сверки Gate Backend
сверяет текущие title/description/type/criteria задачи с утверждённым
PlanItem, включая точные version и hash плана. Методы проверки
читаются из `OUTPUT/PASS.details.verificationMethods` по ключам
`{planItemId}:{ordinal}`. Отсутствующий или несовместимый метод
ведёт к отказу. DOC-007 проверяет версию и валидирует значения.

Конверт содержит данные назначенной PlanItem, точные ссылки на
Context, WorkerDefinition и output schema. Режим ADR-241 предназначен
для первичного Run с пустыми grant tools и Gate tool allowlist.
В той же транзакции сохраняются неизменяемый конверт, evidence,
`RUNNING`, одно событие старта и аудит. Повтор использует
существующую узкую команду роли `ai_res_worker_platform_api`.
Прежние пути доверенного Backend и blind-first QA сохранены.
Поверхность API, схемы, миграции, роли БД и зависимости не менялись.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, Darwin arm64,
Docker 29.2.0, Python 3.13.5, uv 0.11.31, Testcontainers PostgreSQL
16.15 по digest Compose. SHA-256 проверенных файлов:

- `readiness_dispatch.py`: `abf4b6d8be6c5d4a96c00822c5fd7b459199044ca59f1943ffd06e513f9c8d57`
- `worker_result_input_scope.py`: `e89d447b2e53a5f0f3b4f3050fa96f371949217f10de71cd0889dab741cffbcb`
- `test_repositories.py`: `9c651f00fb1c8493a91d3b0b05c5cae5c6e777e3189e937725ef1f0bc0fc4400`

| Команда | Результат |
|---|---|
| Из `backend`: `uv run --locked pytest -q tests/integration/postgres/test_repositories.py tests/integration/postgres/test_worker_qa_input.py tests/integration/postgres/test_worker_result_input_scope.py` | Exit 0, 65 passed, 0 failed/skipped, 81.91 с. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OTel, mypy 381 файл, 15 import contracts kept. |
| `make contracts-check contracts-test` | Exit 0, шесть статических проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

Проверки PostgreSQL покрывают точный конверт, повтор с актуальным
receipt, отказ старому receipt, отсутствие метода, недопустимый
метод, чужой criterion ID, изменение Task после утверждения,
непустой tool grant и откат при отказе аудита. Проверены регрессии
QA и прежнего input scope.
[Независимое повторное review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-241)
подтвердило исправление двух замечаний и не выявило блокирующих находок.

Открыты доверенный источник критериев и методов в штатном Gate,
защищённая выдача первого HTTP-входа DOC-088, модельный допуск,
общий native сценарий, `make pre-pr` и Linux CI. NCP-27 остаётся
предложением. G03 **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.

## Подписанный повтор первичного READ_INPUT

ADR-242 расширяет существующий private DOC-088 POST `/input` для
уже подтверждённого PRIMARY. Listener принимает раздельные trusted
источники модельного допуска QA и PRIMARY. PRIMARY включается
явной настройкой `primary_input_admission`. Wire DTO и публичная
поверхность остались прежними.

Backend проверяет подпись, nonce, точную Activity и текущую Policy,
читает закреплённый конверт и грант, затем разрешает профиль вне
транзакции. Второе чтение по 0113 сверяет те же hash и receipt,
проверяет approval текущей версии модели, классификацию, egress,
лимиты и сроки. Ответ с `Cache-Control: no-store` содержит
неизменяемый конверт и существующий Result ID, если результат сохранён.
Регрессионно проверены отзыв профиля между чтениями,
устаревшая попытка и независимость QA от допуска PRIMARY.

0113 добавляет SECURITY DEFINER с фиксированным search path и только
EXECUTE для `ai_res_worker_platform_api_group`. Существующие строки,
Domain Events, модели, функции QA и table privileges сохранены.
Обновлены DDL snapshot, grants audit, ADR, status, handoff и traceability.
Выполнено [независимое read-only review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-242).

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff ADR-242.
Darwin arm64, Docker 29.2.0, Python 3.13.5, uv 0.11.31, PostgreSQL
16.15 в Testcontainers по digest Compose. SHA-256 миграции
`73e122baf63fbb2b91c1404955e545f39fc9e770ca3f3f3a4bc6d722420ccf40`,
snapshot `71f72ec448129d45509f05f0cc61ff88373dd147225827ec237084e8ae816c9a`.

| Команда | Результат |
|---|---|
| `make db-snapshot` | Exit 0, один ожидаемый skip режима записи. Проверка drift отдельно запущена без записи. |
| `uv run --locked pytest -q` из `backend` с перечисленными ниже PostgreSQL-тестами | Exit 0, 64 passed, 0 failed/skipped, 78.65 с. |
| `uv run --locked pytest -q tests/integration/postgres/test_repositories.py tests/integration/postgres/test_worker_qa_input.py -k 'READY-completed-None-2 or test_worker_qa_input_http_requires_exact_model_admission'` из `backend` | Exit 0, 2 passed, 56 deselected, 0 failed/skipped, 26.27 с. Повтор после расширения тестов для Result ID и двух источников допуска. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OTel, mypy 382 файла, import-linter 15 kept. |
| `make contracts-check contracts-test` | Exit 0, 6 статических проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_repositories.py \
  tests/integration/postgres/test_worker_qa_input.py \
  tests/integration/postgres/test_schema_drift.py \
  tests/integration/postgres/test_migrations.py::test_worker_authority_has_no_native_or_worker_table_grants \
  tests/integration/postgres/test_migrations.py::test_persist_001_upgrade_from_empty_reaches_head \
  tests/integration/postgres/test_migrations.py::test_g03_primary_delivery_upgrade_adds_only_scoped_reader
```

HTTP тестировался через ASGI с настоящими PostgreSQL-ролями и
подписанными запросами. Полный native сценарий, `make pre-pr` и
Linux CI относятся к общей приёмке G03. Штатный первый вход,
доверенный producer (NCP-27) и модельный бюджет PRIMARY открыты.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Два бюджета для точного запроса PRIMARY

ADR-243 подключает PRIMARY без инструментов к уже существующему
бюджетному ledger. Runtime и доверенный Backend используют общий
рендерер с детерминированным порядком JSON-ключей. Backend заново
строит ожидаемые system/user сообщения по сохранённому конверту.
Дополнительные source excerpts и подмена запроса отклоняются.

После отдельной Policy существующая команда резервирует бюджет
WorkerRun и месячный бюджет продукта. 0114 добавляет внутренний
owner-only reader для точного QA либо PRIMARY. PostgreSQL сравнивает
полный сохранённый конверт, актуальные receipt, grant, Policy и
модельные факты. Финальная проверка требует открытой пары,
привязанной к тому же запросу. Расчёт, списание, QA, observed claim,
миграционные данные и полномочия runtime сохраняют прежнюю модель.
Публичная API-поверхность и DOC-088 DTO остались прежними.

Тест PRIMARY проверяет signed attempt, отказ вложенному фрагменту,
отказ при локально пересчитанном hash подменённого конверта,
наличие двух резервов перед тестовым транспортом и одинаковое
списание по фактическому usage. Отдельно проверяется отказ перед
транспортом после освобождения пары резервов. Внешний провайдер
не вызывался. [Независимое read-only review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-243)
не выявило блокирующих замечаний.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff ADR-243.
Darwin arm64, Docker 29.2.0, Python 3.13.5, uv 0.11.31, PostgreSQL
16.15 в Testcontainers по digest Compose. SHA-256 миграции
`e255c5858550f49e453352f8ecb19fd9dbea191418b2bd9f54ea17a23f034644`,
snapshot `93c02fad41870cb733a8f9b20a62465837e8078247da6f0461b68e4617d9544d`.

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_assigned_worker_model_budget.py \
  tests/integration/postgres/test_repositories.py \
  tests/integration/postgres/test_schema_drift.py \
  tests/integration/postgres/test_migrations.py::test_persist_001_upgrade_from_empty_reaches_head \
  tests/integration/postgres/test_migrations.py::test_g03_primary_budget_upgrade_preserves_budget_entrypoints
```

| Команда | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 89 passed, 0 failed/skipped, 115.11 с. Включает QA/observed, PRIMARY, обновление с пустой БД и 0113, сохранение точек входа, RLS, grants и drift. |
| Из `backend`: `uv run --locked pytest -q tests/integration/postgres/test_repositories.py -k 'readiness_evaluation_and_canonical and READY-completed-None-2'` | Exit 0, 1 passed, 53 deselected, 12.49 с. Повтор после переименования тестовой переменной, вызвавшей ложное срабатывание сканера. |
| `make db-snapshot` | Exit 0, один ожидаемый skip режима записи. Drift отдельно проверен без записи. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OTel, mypy 384 файла, import-linter 15 kept. |
| `make contracts-check contracts-test` | Exit 0, 6 проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

Штатный первый DOC-088 вход, доверенный producer (NCP-27),
полный native сценарий, `make pre-pr` и Linux CI остаются в общей
приёмке G03. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Первый подписанный READ_INPUT для PRIMARY

ADR-244 подключает `WorkerPrimaryStart` к существующему DOC-088
при явном источнике фактов Gate и допуске модели. Worker Backend
проверяет ar2, nonce, точный receipt и текущую Policy. Доверенный
доменный Backend сверяет факты с подписанной привязкой и в отдельной
`READ COMMITTED` транзакции собирает предварительный конверт.
Модельный допуск и валидация ответа выполняются вне транзакции.
Подтверждение под повторной сверкой Gate и receipt создаёт
`RUNNING`, immutable envelope, аудит, history и Outbox.
Последняя SQL-проверка сверяет фактический конверт, версию и approval
профиля, egress, классификацию и срок допуска. Расхождение откатывает
транзакцию. После commit выдаётся подготовленный ответ.

При конкурентном первом входе один запрос подтверждает старт,
второй использует существующий reader с той же подписанной привязкой.
Порядок блокировок первичного назначения изменён на parent →
Operation, чтобы совпадать с отменой. Существующие QA и обычные
повторы, DOC-088 DTO, публичные API, миграции и SQL grants сохранены.

Тесты подписанного HTTP/ASGI используют настоящий PostgreSQL:
отключённый первый вход, старый receipt, устаревшие факты Gate,
отказ `REPEATABLE READ`, отказ или недоступность модели,
неподтверждённая версия профиля, отсутствие конверта/старта после
отказов, конкурентные запросы и точный повтор. Независимое
[повторное review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-244)
закрыло два HIGH. Доступность модели проверяется на последнем
SQL-запросе. Перед транспортом сохраняется отдельный бюджетный fence.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, Darwin arm64,
Docker 29.2.0, Python 3.13.5, uv 0.11.31, PostgreSQL 16.15
в Testcontainers. SHA-256 `worker_primary_start.py` =
`e02c47357a9a9dfd020f02c37d82d1137f57a4225efc03e712448e26620ab050`,
`test_repositories.py` =
`73f7f077b787b3ae06eaa946f287e204d1d405d3d526cfe5f03724db24159003`.

```sh
cd backend
uv run --locked pytest -q \
  tests/integration/postgres/test_repositories.py \
  tests/integration/postgres/test_worker_qa_input.py \
  tests/integration/postgres/test_assigned_worker_model_budget.py \
  tests/integration/postgres/test_native_auth_control.py
```

| Команда | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 94 passed, 0 failed/skipped, 172.13 с. |
| `make pre-push-fast` | Exit 0, 2136 passed, 0 failed/skipped, 3 предупреждения OTel, mypy 385 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test` | Exit 0, 6 проверок и 53 passed, 0 failed/skipped. |
| `make infra-scan-secrets` и `git diff --check` | Exit 0, 0 находок и ошибок whitespace. |

Штатный producer live фактов Gate требует разрешения NCP-27 и
интеграции в конфигурацию. Общий native продуктовый сценарий,
`make pre-pr`, Linux CI и доставка G03 остаются открыты.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

В ADR-245 общий механизм первого входа перенесён в
`worker_input_start.py` и расширен для независимого QA.
[Отчёт S25](S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

## Защищённый вход дочернего PRIMARY

ADR-256 реализует защищённый first/replay вход для rework, допустимого
по собственной оценке Gate. Ранее хранимая lineage и точное событие
решения проверяются 0115. DOC-088 продолжает передавать прежний wire
формат DOC-007 v1.1. Защищённый запрос модели использует действующие
грант и оба бюджета дочернего Run. NCP-27 реализован на границе
подписанной записи решения Manager. [Проверки S25](S25_independent_qa_rework_REPORT.md#защищённый-primary-для-доработки).

## Повторное получение фактов Gate после допуска модели

ADR-261 меняет `worker_input_start.py` и два PostgreSQL-модуля
`test_repositories.py` и `test_worker_qa_input.py`.
Backend повторно вызывает источник фактов после модельного допуска
и перед транзакцией подтверждения. В транзакции применяются
сверка с сохранённой оценкой, исходным lease, актуальной Activity
и конвертом, который прошёл модельный допуск. Подтверждённый
повтор продолжает проверять полномочия чтения и модели.
Схемы API, события, миграции и модель хранения данных сохранены.

Подписанные тесты моделируют отзыв разрешения, изменение вердиктов
при сохранении общего READY, сокращение срока ниже срока lease,
недоступность источника и новый риск для QA. При отказе отсутствуют
запись старта, конверт и событие. Конкурентные запросы возвращают
одинаковый конверт. Повтор подтверждённого входа работает даже при
недоступном источнике фактов старта. Независимое blind-first review
кода и безопасности не обнаружило CRITICAL/HIGH.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, PostgreSQL 16.15 в Testcontainers.
SHA-256 `worker_input_start.py` —
`656b9cc160d18d5cef43bac4fc191fa9b43d96fb1bedfbd53c4ae6ccf1967fcd`.

До изменения команда `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py -k http_first -x`
завершилась с exit 1. Подписанный запрос вернул HTTP 200 после
отзыва tools, регрессия ожидала 404. Лог `/tmp/aires-g03-facts-red.log`.

После изменения команда `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
-k 'http_first or http_rework or first_signed_qa'`
дала exit 0, 5 passed, 59 deselected. Лог
`/tmp/aires-g03-facts-final.log`. `make pre-push-fast infra-scan-secrets`
дала exit 0, 2141 passed, 3 предупреждения OTel, 15 import contracts
и 0 находок сканера. Лог `/tmp/aires-g03-facts-fast.log`.

Полный прогон обоих PostgreSQL-модулей той же командой без `-k`
завершился с exit 0, 64 passed, 0 failed/skipped за 141,08 с.
Лог `/tmp/aires-g03-facts-modules.log`.

**Граница.** Требуются подключения авторитетных источников и
гарантии актуальности изменяемых внешних фактов до подтверждения
старта. Далее штатный Plan v2, переход Task к исполнимой версии и
сборка producer/Backend перед общей приёмкой. `make pre-pr` и Linux
CI относятся к проверке объединённой группы. G03 IN_PROGRESS.

## Граница записи WorkerResult

Для G-142 архитектурный тест в `test_import_rules.py` проверяет,
что публичный метод записи отсутствует, а приватный метод репозитория
вызывает только модуль, который валидирует результат. Интеграционные
проверки подтверждают отклонение результата с неверным контрактом,
ролью, ссылками или назначением. Реализация записи в этом срезе
сохранена.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_worker_result_service.py
tests/integration/postgres/test_worker_result_submission.py`
дал exit 0, 15 passed, 0 failed/skipped за 28,52 с. Лог
`/tmp/aires-g03-result-boundary.log`.

## Выбор версии Plan Workflow при обработке утверждения

В ADR-263 версия передаётся из доверенного файла
`plan_approval_config_file` в создание назначения из сохранённого approval.
Без `workflow_contract_version` используется v1. Явное целое значение 2
создаёт назначение Plan v2 при отдельном допуске Plan dispatch.
Неизвестная версия, неверный тип или повторяющийся ключ отклоняются
при запуске consumer. Повтор approval с другой настройкой сохраняет
исходные Operation, назначение, версию, digest, аудит и запись Outbox.
При доставке Start восстанавливает версию по сохранённому назначению.
Срез использует действующие API, схему события, модель хранения
и уже утверждённые полномочия Plan v2.

Изменены `plan_approval_consumer.py`, `plan_execution.py` и общий
разбор дубликатов в `reconcile_scheduler.py`. Тесты проверяют реальный
lifespan Backend, PostgreSQL и native Start. Обновлены ADR, status,
handoff, known gaps, паспорт и ECC.

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5, uv 0.11.31
и Docker 29.2.0. SHA-256 `plan_approval_consumer.py` —
`02a44c7c6df4a654d90ce6dc819fed8a2820ef5d4d8c18c9f29ee3e7e1d68d1b`.
SHA-256 `plan_execution.py` —
`39719c7cb3539e66d3a874ff57dd056ad9cb8cf62c3f694efc08fa0ad77e8bcd`.

Регрессия `test_backend_starts_approval_consumer_only_with_admitted_dispatch[plan-v2]`
на старом коде завершилась с exit 1. Валидный новый major
отклонялся при загрузке schedule. Лог `/tmp/aires-g03-approval-red.log`.
Независимое review подтвердило происхождение версии из доверенного
файла, сохранение допуска namespace и неизменность привязки при повторе.
Замечание LOW по дубликатам JSON исправлено.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_plan_execution.py
tests/integration/postgres/test_manager_http.py
tests/integration/temporal tests/unit/test_reconciliation_scheduler.py`
завершилась с exit 0, 72 passed, 0 failed/skipped за 54,78 с.
Лог `/tmp/aires-g03-approval-final-suite.log`.
`make pre-push-fast infra-scan-secrets` завершилась с exit 0,
2141 passed, три предупреждения OTel, 15 import contracts,
0 находок сканера. Лог `/tmp/aires-g03-approval-final-fast.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть проверок и 54 passed. Лог `/tmp/aires-g03-approval-contracts.log`.

`env G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-wake-20261125
backend/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network`
завершилась с exit 0. Один тест native Temporal и PostgreSQL
прошёл за 56,85 с. Проверены отказ при неверной версии Start и
повтор после потери ответа с тем же Workflow Run. Backend и тесты
монтировались из текущего рабочего дерева. Тестовый образ native
`sha256:54235eaf850f09df3a5575c2412ef6995c67dff25d470bed9c42818827146717`
взят из локального кэша. Лог `/tmp/aires-g03-approval-final-native.log`.

Включение штатного Worker execution и общая приёмка G03 остаются
в работе. Следующий шаг — подготовка исполнимой Task по утверждённому
Plan и передача живых фактов в Readiness Gate.

## Подготовка корневого PRIMARY из решения Manager

ADR-271 добавляет доверенную команду
`plan_primary_preparation.prepare_plan_primary_candidate`. Подписанный
POST DOC-089 по-прежнему сохраняет только решение Manager. Затем
Backend может под блокировкой назначения и Operation потребить
последнее `READY` для закреплённого утверждённого PlanItem и
актуальной Task с событием `task.ready`. Сверяются версия Policy,
запечатанный Context, evidence и текущие исходные объекты. Версии
входного и выходного контрактов берутся из активной WorkerDefinition.

Создаётся одна первая корневая попытка в `CREATED`. Повтор с
совпадающей неизменяемой привязкой и проверенным событием создания
возвращает тот же Run. Более новое решение с иной привязкой
требует разрешения конфликта. Существующее событие
`worker_run.created` причинно связано с `task.ready`.
Outbox и аудит `PLAN_PRIMARY_CANDIDATE_PREPARED` с исходным ID
решения коммитятся вместе с Run. Ledger, grant, Gate, lease,
dispatch и переходы Operation остаются последующими действиями.
Схемы, API, миграции и DB-роли используются в текущих версиях.

Тесты в `test_manager_readiness_control.py` используют подписанный
DOC-089, реальные роли PostgreSQL и Backend-подготовку Task.
Подтверждены параллельный повтор, конфликт с посторонней первой
попыткой, откат при ошибке аудита, отказ для другого tenant,
несовпавших назначения, решения или версии Policy и более нового
NOT_READY. Событие создания проверяется по AsyncAPI.

Независимое code/security, Python/PostgreSQL и архитектурное review
нашло MEDIUM по приравниванию утверждённого Plan к последнему
черновику. Исправление сохраняет закреплённую за Operation
утверждённую версию. PostgreSQL-тест создаёт независимый черновик
после подписанного READY, затем проверяет подготовку и повтор.
Повторное review закрыло замечание. CRITICAL/HIGH не выявлены.
[Запись ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-271--подготовка-корневого-primary).

Базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 файлов:

- `plan_primary_preparation.py` — `22ec9fbd7a727f2935cb7b8daa59f72e713884f0239a685fa026966419ecbd97`
- `test_manager_readiness_control.py` — `a06594e9340c29ecd7b039a8c26eda5f80e41dfe90cd1b596b2da8c411e800e2`

RED `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_manager_readiness_control.py -k '2-True'`
дал exit 1, 1 failed, 2 deselected за 8,75 с. Подписанный запрос был
сохранён, отдельная команда подготовки ещё отсутствовала.
Лог `/tmp/g03-primary-red-final.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_manager_readiness_control.py` завершилась
с exit 0, 4 passed за 11,44 с. Лог `/tmp/g03-primary-corrected-target.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок и 54 теста за 8,41 с.
Лог `/tmp/g03-primary-contracts.log`.

`make pre-push-fast infra-scan-secrets` завершилась с exit 0.
Ruff, mypy, 15 import contracts, 2141 тест, три предупреждения OTel,
сканирование секретов — 0 находок.
Лог `/tmp/g03-primary-verified-fast-final.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0, 121 passed за
160,79 с, без пропусков и отказов.
Лог `/tmp/g03-primary-verified-suite.log`.
`git diff --check` завершилась с exit 0.

Открыты штатный вызов подготовки, защищённый переход к PREPARING,
композиция grant/бюджета и первая оценка со своим ID. Реальных
модельных вызовов в этом срезе нет. Полный `pre-pr` и Linux CI
остаются общими проверками G03.

## Переход PRIMARY к подготовке и фиксация лимита

ADR-272 добавляет `begin_plan_primary_preparation` для уже
созданного корневого Run ADR-271. Команда повторно использует
проверки последнего подписанного решения, точного назначения,
Task/Plan/Context/WorkerDefinition и версии Policy. После
блокировки Run переход `CREATED → PREPARING` требует текущее
событие создания. `worker_run.preparation_started` ссылается
на него и содержит точный ContextPackageVersionId. Повтор
проверяет сохранённое событие и возвращает тот же Run.
Событие, Outbox и аудит сохраняются вместе.

Ledger для `WAITING_FOR_DEPENDENCY` после материализации Plan v2
принимает `PREPARING` только при текущей причинной цепочке
`task.ready → worker_run.created → worker_run.preparation_started`.
Используется уже выданный точный grant и прежние проверки профиля,
срока, отзыва и неизменяемости лимита. История Gate и запуск
проверяются отдельно при резервировании. Путь `WAITING_FOR_GATE`
использует прежний допуск. Изменений API, схем, миграций и ролей нет.

PostgreSQL-тесты в `test_manager_readiness_control.py` проходят
через подписанное решение Manager. Проверены повтор перехода,
отказ при подмене Run и решения, более новое `NOT_READY`, откат
при ошибке аудита и валидность события по AsyncAPI. Отдельная
фикстура с точным grant и неверной причинной ссылкой получает
отказ при переходе и записи лимита. Для корректного кандидата
повтор записи допустим, изменение лимита и резерв до старта
отклоняются. Запрос Gate на этой фазе отсутствует.

Blind-first code/security и Python/PostgreSQL review проверили
причинную цепочку, блокировки, совместимость и границу резерва.
Два замечания MEDIUM касались алиасов фикстуры grant и отсутствия
негативного сценария с отсоединённым событием. Оба закрыты
и независимо перепроверены. CRITICAL/HIGH не выявлены.
[Запись ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-272--подготовка-и-лимит-primary).

Базовый HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
`feat/g03-worker-execution`, Darwin arm64, Python 3.13.5,
uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.
SHA-256 файлов:

- `plan_primary_preparation.py` — `66ef2bbda7e34ed5742f7d791c9210473bb8af6bd197b6285d7ee8c40804249f`
- `worker_budget.py` — `c0af9701198ebffcc8595ee6060997935d26aa6dfdbbec0c064e0ac1ce0fc77c`
- `test_manager_readiness_control.py` — `aeaee4dd3f37e2a8be5c6ae47358dae4d4599c03127d9542ca5f8f3ce3abdc5f`

RED `cd backend && uv run --locked pytest -q
tests/integration/postgres/test_manager_readiness_control.py -k '2-True-False'`
дал exit 1, 1 failed, 3 deselected за 9,18 с. После записи решения
и кандидата отсутствовала команда перехода к подготовке.
Лог `/tmp/g03-preparing-red-final.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_manager_readiness_control.py`
завершилась с exit 0, 5 passed за 14,74 с.
Лог `/tmp/g03-preparing-target-final.log`.
`make contracts-check contracts-test` завершилась с exit 0,
шесть статических проверок и 54 теста за 8,44 с.
Лог `/tmp/g03-preparing-contracts.log`.

`make pre-push-fast infra-scan-secrets` дала exit 0.
Ruff, mypy, 15 import contracts, 2141 тест, три предупреждения OTel,
сканирование секретов — 0 находок.
Лог `/tmp/g03-preparing-verified-fast.log`.

`cd backend && uv run --locked pytest -q
tests/integration/postgres/test_repositories.py
tests/integration/postgres/test_worker_qa_input.py
tests/integration/postgres/test_manager_readiness_control.py
tests/integration/temporal` завершилась с exit 0, 122 passed за
167,43 с, без пропусков и отказов.
Лог `/tmp/g03-preparing-verified-suite.log`.
`git diff --check` завершилась с exit 0.

Открыт переход от `PREPARING` к первой оценке с точным
`readinessEvaluationId`, штатная выдача grant и источники Policy/ACL.
Полный `pre-pr` и Linux CI остаются проверками всей G03.
