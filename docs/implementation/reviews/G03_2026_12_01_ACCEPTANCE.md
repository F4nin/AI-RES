# G03 · Приёмка S22–S25

**2026-12-01 · IN_PROGRESS.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
и рабочий diff. Основание — ADR-071, ADR-333, ADR-335 и G1–G9.

- `.github/workflows/ci.yml` запускает native CONSULTATION, HANDOFF и
  независимый QA на зафиксированных тестовых образах в Linux backend job.
  При тайм-ауте Manager review сценарий выводит номера и типы событий
  точной Activity, связанных review/receipt и ошибок WorkflowTask.
- `test_agents_execution_schema.py` и `test_audit_platform_schema.py`
  требуют точные наборы таблиц, включая обе таблицы 0141. Сохранены
  обязательные RLS, grants и postflight audits.
- В `test_manager_worker_review_workflow.py` тестовая Worker Activity
  отправляет heartbeat, пока ожидает повторной проверки Manager.
  Продуктовые тайм-ауты и утверждения теста сохранены.
- В `test_plan_worker_workflow.py` проверка пробуждения Plan подменяет
  актуальный `start_activity` асинхронным тестовым handle. Запрет
  лишнего таймера и точный порядок чтения и запуска проверяются как прежде.
- `infra/compose.dev.yaml` позволяет изолировать локальную приёмку
  по `COMPOSE_PROJECT_NAME` и `LOCAL_APP_SUBNET_PREFIX`. Один префикс
  связывает подсеть `/24`, динамический диапазон `.128/25`, адрес
  proxy `.2` и единственный доверенный API адрес `/32`. Значение по
  умолчанию — `172.28.20`. Стандартный запуск описан в tooling README.

Изменения относятся к проверкам и локальной Compose-конфигурации.
Форматы API, события, SQL-миграции и права доступа прежние.

## Проверки

macOS, OpenSSL 3.6.3, Docker Linux arm64, Docker Compose v5.0.2,
Python 3.13, PostgreSQL 16.15, native Temporal 1.29.7.

| Команда | Результат |
|---|---|
| Из `backend`, `uv run --locked pytest -q -x tests/integration/postgres/test_agents_execution_schema.py::test_audits_clean_and_tables_exist tests/integration/postgres/test_audit_platform_schema.py::test_audits_clean_and_tables_exist tests/integration/postgres/test_schema_drift.py` | Exit 0, 5 passed in 7.87s. До исправления по одному отказу на недостающую запись ожидаемого набора. Журналы `/private/tmp/g03-pre-pr-schema-final.log` и `/private/tmp/g03-pre-pr-*-repro.log`. |
| `python3 -B -m infra.temporal_auth_poc.compose_candidate --network --consultation` | Exit 0, 1 passed in 20.28s. Локальный `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-consultation-final`. Журнал `/private/tmp/g03-ci-consultation-local.log`. |
| `python3 -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 114.67s на том же образе. Предыдущий локальный повтор с Python из `infra/.venv` также прошёл за 130.87s. Журналы `/private/tmp/g03-ci-handoff-local.log` и `/private/tmp/g03-handoff-current.log`. Исторический сбой был после сохранения QA результата и до вызова модели Manager. Причина открыта. |
| `make infra-check infra-scan-secrets` | Exit 0, 22/22/22/24 сервиса, 0 нарушений, 0 findings. Журнал `/private/tmp/g03-acceptance-static-final.log`. |
| Из `infra`, `uv run --locked pytest -q --ignore=tests/runtime` | Exit 0, 248 passed in 17.19s. Журнал `/private/tmp/g03-acceptance-infra-static-tests.log`. |
| `actionlint`, образ из `ci.yml` | Exit 0. |
| `make up` | Exit 0 в локальном проекте `ai-res-g03-acceptance`. Свежий PostgreSQL прошёл provision и миграции, 16 сервисов запущены. Журнал `/private/tmp/g03-acceptance-up-isolated.log`. |
| `make -j1 infra-test-runtime llm-poc-up llm-poc-check` | Exit 0. 148 runtime-тестов в 175.67s и 19 проверок Bifrost, 0 отказов. Вызовов внешней модели нет. Журнал `/private/tmp/g03-acceptance-runtime.log`. |
| `PYTEST_ADDOPTS='--tb=short -r fE -x' make -j1 pre-pr` до исправления heartbeat фикстуры | Exit 2 на `backend-test`. 1953 passed, 1 failed, 4 skipped, 537 warnings in 1826.95s. PostgreSQL часть прошла. Первый отказ в `test_plan_reviews_pending_coordination_once_without_proposal_in_history[retry_preflight]`. Журнал `/private/tmp/g03-pre-pr-g03-current.log`. |
| `uv run --locked --directory backend pytest -q -x --tb=short 'tests/integration/temporal/test_manager_worker_review_workflow.py::test_plan_reviews_pending_coordination_once_without_proposal_in_history[retry_preflight]'` | Exit 0 после исправления фикстуры. 1 passed in 33.38s. Журнал `/private/tmp/g03-temporal-preflight-retry-fixed.log`. |
| Из `backend`, `uv run --locked pytest -q -x --tb=short tests/integration/temporal tests/unit` | После исправления heartbeat 72 passed, затем 1 failed in 352.13s. Старый mock не покрывал `workflow.start_activity` в проверке пробуждения Plan. Журнал `/private/tmp/g03-temporal-unit-suffix.log`. |
| Из `backend`, `uv run --locked pytest -q -x --tb=short tests/integration/temporal/test_plan_worker_workflow.py::test_idle_plan_wakes_and_reads_without_an_extra_timer` | Exit 0 после обновления mock. 1 passed in 0.44s. Журнал `/private/tmp/g03-temporal-idle-wake-fixed.log`. |
| Из `backend`, `uv run --locked pytest -q -x --tb=short tests/integration/temporal/test_plan_worker_workflow.py::test_idle_plan_wakes_and_reads_without_an_extra_timer tests/integration/test_bifrost_candidate_integrity.py tests/integration/test_bifrost_effective_isolation.py tests/integration/test_candidate_control_tls.py tests/integration/test_flash_candidate_bifrost.py tests/integration/test_flash_candidate_bifrost_patch.py tests/integration/test_platform_control_tls.py tests/integration/test_slice01_bifrost.py tests/unit` | Exit 0, 2460 passed, 3 warnings in 276.43s. Журнал `/private/tmp/g03-backend-tail-final.log`. |
| `make -j1 backend-check infra-scan-secrets`, `git diff --check` | Exit 0 после обеих поправок Temporal. Ruff, mypy и 15 импортных ограничений прошли. 0 findings. Журнал `/private/tmp/g03-final-lint-and-secrets.log`. |

Локальная приёмка использует `COMPOSE_PROJECT_NAME=ai-res-g03-acceptance`,
`LOCAL_APP_SUBNET_PREFIX=172.29.155` и OpenSSL 3 в PATH процесса.
Первоначальная попытка со стандартной подсетью обнаружила пересечение
с сетью соседнего checkout. Итерация с именем `AI_RES_LOCAL_APP_PREFIX`
встретила строгую проверку переменных Backend. Итоговое Compose имя
`LOCAL_APP_SUBNET_PREFIX` проверено с итоговым dev overlay.

## Ревью и статус

Независимые ECC code review и security review проверили сценарий CI,
точные ожидания PostgreSQL, доверенный адрес Caddy и изоляцию dev-сети.
В CI-дополнении и schema guards блокирующих замечаний нет. Свободный
приватный префикс — параметр локального оператора. Compose проверяет
совпадение адреса Caddy и доверенного `/32`, а также изоляцию сети.
Замечание к объёму диагностики HANDOFF закрыто. Сообщение ограничено
12 идентификаторами вызовов Gateway, 12 номерами Activity и 24 фазами.
Code review обеих исправленных Temporal-фикстур подтвердил сохранение
проверок таймера, ответа, единственного платного решения и replay.

Запуски покрыли весь backend-набор по порядку коллекции. До первого
Temporal-теста прошло 1932 теста с 4 пропусками условных native режимов.
После исправления heartbeat прошли следующие 72 теста. После исправления
mock прошли оставшиеся 2460. Отдельные native CONSULTATION и HANDOFF
проверены через Compose. Это раздельные прогоны, цель `pre-pr` завершилась
с exit 2 до исправлений Temporal-фикстур.

Итоговый `pre-pr` и Linux CI точного SHA требуют отдельного результата.
Для включения CONSULTATION остаются security acceptance и подтверждение
часов при suspend/resume в целевой среде, подключение ключа и повторная
приёмка на штатном одноузловом Temporal.
