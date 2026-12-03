# G03 · Сверка Worker Activity и квитанция PRIMARY

**2026-12-03 · `feat/g03-worker-execution` · HEAD `96647370e09` и рабочий diff.**
Владелец поручил NCP-36 и NCP-37 в границах MVP. Для NCP-36 отдельно
утверждены один `EXECUTE` существующего логина `ai_res_api` и Schedule-to-Close
точной Activity как hard deadline при отсутствии явного `deadline_at`.
Штатная композиция и финальные gates группы открыты.

## Реализация

- NCP-37. DOC-091 v1.5 добавляет `receiptDecisionId`. Backend сверяет
  текущее чтение и запись PRIMARY, tenant, Plan v2, immutable Result и
  запись PRIMARY. Manager включает `primary_review_receipts` после
  обновления Backend. Потеря ответа при уже применённом `REQUIRE_REWORK`
  восстанавливается без повторного вызова модели или записи решения.
- NCP-36. Native Frontend допускает точное короткое подписанное
  наблюдение из Backend mTLS. В History сверяются исходный Workflow
  Run Plan v2, неизменяемый dispatch, Scheduled Event, попытка и Native
  Start Request ID. Отдельная проверка назначения следует за чтением.
  Компактный ответ переносится объявленным protobuf Memo. В него входят
  исход, номера событий и время для проверки дедлайна. History и
  payload остаются на стороне Temporal.
- Миграция 0142 добавляет одну ограниченную функцию
  `platform.lock_worker_terminal_facts` и один `EXECUTE` для `ai_res_api`.
  Аудит grants проверяет владельца, параметры definer и отсутствие
  дополнительных исполнителей. Существующие таблицы, grants Runtime,
  Result и история сохраняют совместимость.
- Backend сверяет сохранённый Result, точный новый выпуск попытки,
  отзыв, отмену, незакрытые Worker и product reserves, observed model
  admissions, инструменты и координацию. Открытый или неоднозначный
  эффект останавливает запись. При подтверждении WorkerRun, событие,
  Outbox и аудит записываются атомарно. У QA этот исход не заменяет
  независимую проверку и не принимает результат источника.
- DOC-091 v1.6 разрешает подписанное opt-in поле `includeTerminal`.
  Восстановление отдаёт сохранённый Result первым. Доменный `TERMINAL`
  содержит только ID Operation, WorkerRun и статус. Python сохраняет
  прежнюю форму `WAITING` и `FOUND` в Temporal. Native командная
  allowlist допускает patch терминальной квитанции Plan v2.
- Pre-pr checkpoint выявил фикстуру Readiness, которая одновременно
  проверяла устаревший Plan и отсутствие бюджета. Тесты разделяют
  причины и проверяют отказ после появления бюджета у старого Plan.

## Проверки и ревью

Среда локальная, macOS arm64, Docker Desktop Linux, Python 3.13.5,
Python Temporal SDK 1.36.0, native Temporal 1.29.7 и pinned Go 1.27.4.

| Команда и scope | Результат |
| --- | --- |
| `make -j1 contracts-check contracts-test` | DOC-091 v1.6, все шесть validators и 82 passed, exit 0. Журнал `/tmp/g03-recovery-contracts-v16.log`. |
| `make -j1 backend-check infra-scan-secrets` | Ruff, mypy и 15 import-boundaries прошли, 0 findings, exit 0 на срезе доменной интеграции. |
| `make db-snapshot` | Snapshot 0142 регенерирован, намеренный skip режима записи. Отдельный прогон без UPDATE подтвердил schema drift gates. |
| Из `backend`, `.venv/bin/pytest -q -x --tb=short tests/integration/postgres/test_manager_readiness_control.py tests/integration/postgres/test_schema_drift.py` | 11 passed, exit 0. Журнал `/tmp/g03-recovery-gate-and-schema.log`. |
| Из `backend`, цель `test_worker_terminal_observer`, `test_manager_worker_result_receipt`, `test_reconciliation_scheduler`, PostgreSQL `test_worker_terminal_reconciliation` и `test_manager_worker_result_receipt` | 74 passed на доменном срезе с native deadline, exit 0. Журнал `/tmp/g03-recovery-domain-final.log`. |
| `docker build --target native-runtime --progress=plain -t ai-res/temporal-native:g03-worker-terminal-recovery infra/temporal_auth_poc` | Go test пакетов Frontend, History, issuance и runtime tag, проверка модулей и сборка прошли. Журнал `/tmp/g03-worker-terminal-native-domain.log`. |
| Из `backend`, `.venv/bin/pytest -q --tb=short tests/integration/temporal/test_manager_worker_review_workflow.py -k 'test_real_plan_reviews_actual_result or test_plan_recovers_committed_result'` | 7 passed, 44 deselected, exit 0. Включает replay и отсутствие повторного Worker и модели. Журнал `/tmp/g03-recovery-temporal-final.log`. |
| Из `backend`, `.venv/bin/pytest -q --tb=short tests/integration/postgres/test_worker_terminal_reconciliation.py::test_exact_qa_timeout_records_only_the_worker_run_outcome` | 1 passed, exit 0. Подтверждает terminal QA без изменения состояния автора или записи findings. Журнал `/tmp/g03-recovery-qa-retry.log`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-worker-terminal-recovery python3 -B -m infra.temporal_auth_poc.compose_candidate --network --consultation` | 1 passed, exit 0 на свежем `postgres-test` образе. Pinned Python SDK получил точную native квитанцию после реального Activity failure. Подстановка Start ID вернула отсутствие доказательства. Worker mTLS получил PERMISSION_DENIED. Журнал `/tmp/g03-worker-terminal-native-consultation-retry.log`. |
| `make backend-audit` | Exit 0, 112 locked runtime зависимостей разрешены, известных уязвимостей scanner не вернул. Журнал `/tmp/g03-recovery-backend-audit.log`. |
| Native supply-chain script на образе `ai-res/temporal-native:g03-worker-terminal-recovery-final` с сохранёнными pins и параметрами scanner | Exit 0, валидный SBOM, 139 связанных Go packages, 0 fixable HIGH/CRITICAL. Журнал `/private/tmp/g03-recovery-native-supply.log`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-worker-terminal-recovery python3 -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | 1 passed in 141.88s на свежем образе. Покрыт штатный HANDOFF с независимым QA. Журнал `/tmp/g03-recovery-native-handoff-regression.log`. |
| Pinned native runtime, `python3 -B -m infra.temporal_auth_poc.compose_candidate --network --native-runtime` | Exit 0. Проверены mTLS, отзыв leaf на открытом соединении, закрытые internode listeners и повторный запуск с тем же Temporal PostgreSQL. Журнал `/tmp/g03-recovery-native-runtime-compat.log`. |
| `make infra-verify-digests` | 21 закреплённый образ, 0 расхождений, exit 0. Журнал `/tmp/g03-recovery-verify-digests.log`. |
| Pinned `actionlint` для двух workflow и `hadolint --failure-threshold error` для трёх Dockerfiles из Linux CI | Exit 0. Hadolint сохранил прежние предупреждения MinIO. |
| `make -j1 secrets-dev infra-check` в изолированном Compose | Exit 0. Применён существующий dev bundle, 27 файлов materialized в snapshot. Четыре overlay с 22/22/22/24 сервисами прошли без нарушений. Журнал `/private/tmp/g03-recovery-infra-preflight.log`. |
| `UV_OFFLINE=1 COMPOSE_PROJECT_NAME=ai-res-g03-acceptance LOCAL_APP_SUBNET_PREFIX=172.29.155 PYTEST_ADDOPTS='--tb=short -r fE -x' make -j1 pre-pr` | Изолированный предварительный snapshot `e94f5a9fa55d726b33eea65aa6a6c5236fa4c34988d430e5af01e54dda4373cb`. Контракты 82 passed, Renovate 10 passed, backend-check exit 0. Backend 527 passed и 1 failure, Make exit 2. Readiness-фикстура исправлена и проверена отдельно. Журнал `/private/tmp/g03-pre-pr-worker-recovery-offline.log`. |
| Повторный `make -j1 pre-pr` на snapshot `f0e30342bba64281b0aaeb1054d763f8799332f229d73d4de0f363c8f12a7ee6` | 1514 passed, 1 failed, 4 skipped, 537 warnings в Backend. Exit 2. Фикстура одновременно ожидала отказ по устаревшему Plan и успешную выдачу по нему. Журнал `/private/tmp/g03-pre-pr-worker-recovery-current.log`. |
| Из `backend`, `.venv/bin/pytest -q --tb=short tests/integration/postgres/test_repositories.py::test_readiness_evaluation_and_canonical_events_commit_together` | 61 passed, exit 0. Изменение Plan для negative case откатывается внутри savepoint перед проверкой актуального Gate. Журнал `/tmp/g03-recovery-repository-gate-regressions.log`. |
| `make -j1 pre-pr` c `PYTEST_ADDOPTS='--ff --tb=short -r fE -x'` | Snapshot `2bb47defbc690b3febffa386a445e6cc1ba53089bde2c97b5cbecabc58db2c5d`. PostgreSQL, Temporal и остальные интеграционные тесты пройдены. Backend завершился с 3293 passed, 1 failed, 4 skipped, 537 warnings. Exit 2 из-за старой unit-заглушки, исправленной и проверенной отдельно. Журнал `/private/tmp/g03-pre-pr-worker-recovery-recheck.log`. |
| Изолированный Compose из текущего snapshot, `make -j1 infra-test infra-test-runtime llm-poc-up llm-poc-check` | Exit 0 после пересоздания контейнеров с едиными Compose labels. 396 infra, 148 runtime и 19 LLM PoC проверок прошли. Миграция 0142 и health stack прошли. LLM PoC не посылал внешних модельных запросов. Журнал `/private/tmp/g03-recovery-infra-runtime-recheck.log`. |
| `UV_OFFLINE=1 make -j1 pre-push-fast` | 2420 passed, 3 warnings, exit 0. Unit-заглушка возвращает запрошенный Temporal SDK тип результата. Журнал `/private/tmp/g03-recovery-pre-push-fast-recheck.log`. |
| `UV_OFFLINE=1 COMPOSE_PROJECT_NAME=ai-res-g03-acceptance LOCAL_APP_SUBNET_PREFIX=172.29.155 PYTEST_ADDOPTS='--tb=short -r fE -x' make -j1 pre-pr` | Snapshot `ea469af5457eaa162b1aa7e66cc377010684792d335b6ccc8cd49a64940b24c7` включает все исправления фикстур. Exit 0. Контракты 82 passed, Renovate 10 passed, backend-check прошёл. Backend 4502 passed, 4 skipped, 540 warnings. Infra 396 passed, отдельный runtime 148 passed, LLM PoC 19 passed. Внешних модельных запросов не было. Журнал `/private/tmp/g03-pre-pr-worker-recovery-exact.log`. |

Независимое ECC review проверило current Policy и совместимость
NCP-37, точное связывание попытки и права Frontend, lock order, резервы,
revocation и tenant SQL NCP-36. Замечания привели к revalidation после
History, настоящему protobuf полю, поддержке старых wire-ответов,
защищённому курсору при тайм-ауте страницы и проверке срока сверх
retry state. Native читает только ограниченный снимок. Перед commit
Backend исключает более новый выпуск и уже сохранённый Result.

## Включение и остающиеся gates

- `AI_RES_WORKER_TERMINAL_OBSERVER=1` включает native режим с отдельным
  публичным ключом `/run/secrets/temporal_worker_terminal_public_key`.
  Доверенный Backend загружает отдельный base64 Ed25519 seed через
  `worker_terminal_key_file` в reconciliation config. Config включает
  post-ack Plan execution и ограниченный RPC timeout.
- Manager включает `worker_terminal_receipts` после обновления Backend
  на DOC-091 v1.6 и native Frontend с новым форматом Activity. При
  откате сначала отключается выдача нового формата. Workflow с уже
  записанным маркером обслуживаются совместимой версией Manager до
  завершения. Реальный профиль и secret provisioning требуют
  отдельной приёмки.
- Статус G03 **IN_PROGRESS**. Локальный `pre-pr` текущего снимка прошёл.
  Для итоговой приёмки нужны закрытие оставшихся сценариев и Linux CI
  точного итогового SHA. Тайм-аут источника после commit HANDOFF,
  сверка неоднозначных эффектов и итоговая агрегация Task/Operation
  остаются открыты. Public API сохраняет действующий контракт.
