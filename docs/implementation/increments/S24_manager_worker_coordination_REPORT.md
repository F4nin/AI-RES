# S24 — Manager–Worker coordination

**2026-11-24 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[Промпт](prompts/S24_manager_worker_coordination.md) · [G03](../groups/G03_WORK.md).

## 1. Что реализовано

Backend принимает точный WorkerCoordinationRequest, сохраняет решения Manager
и Policy и связывает подготовленный дочерний Run с исходным. ContextPackageVersion,
Gate, grant и бюджет производного Run проверяются отдельно. Состояние запросов и
решений восстанавливается из PostgreSQL. Точный повтор сохраняет прежнюю
привязку. Новый ID или ключ при том же задании и доказательствах не открывает
повторный запрос.

## 2. Нормативная база

Spec v1.22 Add. v1.2, DOC-007 v1.1, разделы WorkerCoordinationRequest в API
v1.10 и Domain Model v1.9, lifecycle §7.4–7.5 и ADR-029.
[Registry v4.1](../../architecture/AI_RES_Document_Registry_v4.1.md).

## 3. Файлы

| Файл | Изменение |
|---|---|
| `backend/src/ai_res/modules/worker_coordination/{admission,contracts}.py` | Типы, проверка запроса, risk-tier и область допуска |
| `backend/src/ai_res/application/worker_coordination.py` | PostgreSQL-команды с повторной проверкой после Policy, переходами и аудитом |
| `backend/src/ai_res/db/migrations/versions/0076_*.py`, `0080_*.py` | Запросы, решения и привязка производного Run |
| `backend/tests/{unit,integration/postgres}/test_worker_coordination.py` | Проверки структуры и поведения под реальными ролями |

## 4. Контракты

Производная привязка возвращает канонические `runPurpose`,
`parentWorkerRunId` и `coordinationRequestId`. Публичная поверхность сохранена.
Штатная отправка уведомлений и переходы coordination/outbox ещё открыты.

## 5. Миграции

0076 (`5bf21c38d076`) и 0080 (`87c21d540080`) добавляют append-only таблицы,
tenant FORCE RLS, составные FK и отказ commit отдельного нового `ALLOW`.
История сохраняется. Связь сверяет точные lease/evaluation, grant, ресурсы,
версию Policy и срок допуска.

## 6. Техническое решение

ADR-205. Policy вызывается вне транзакции. Backend заново сверяет факты
и блокирует ресурсы Context перед записью. Отдельный Manager и Policy
сохраняются как самостоятельные решения.

## 7. Несогласованности

HANDOFF требует закреплённого решения о судьбе исходного Run. До реализации
такой записи HANDOFF допускается как предложение и закрыт на этапе исполнения.

## 8. ECC

`authority_review` применил planner, architect, TDD и профильную проверку PostgreSQL
как отдельный исполнитель. `qa_review` провёл независимый blind-first
security/architecture/code review и повторную проверку. Общий перечень и
ограничения приведены в [ECC_USAGE](../ECC_USAGE.md).

## 9. Проверки

`cd backend && uv run --locked pytest -p no:cacheprovider -q --tb=short tests/unit/test_worker_coordination.py tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_migrations.py -k 'coordination or upgrade_from_empty_reaches_head or upgrade_preserves_project_from_previous_head'` — 25 passed, 33 deselected, 21.15 s на Darwin arm64, Python 3.13.5, PostgreSQL 16.15/Testcontainers; exit 0 до дополнительного теста конкурентного решения. [Сводка общего среза](S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03).

`cd backend && uv run --locked pytest -p no:cacheprovider -q --tb=short tests/unit/test_worker_coordination.py tests/integration/postgres/test_worker_coordination.py` — 24 passed, exit 0 за 13.22 с после исправления конкурентного решения Policy. Повтор на итоговом коде сравнения evidence — 24 passed за 15.47 с, exit 0.

## 10. Авторизация

Проверены cross-project отказы, несовпадающие grant/lease/scope, отдельный
`ALLOW` без связи, архивирование ресурса во время Policy и точный повтор
для `DENY`. PostgreSQL не удостоверяет независимое происхождение Policy UUID.

## 11. Независимое review

Найдены слабая привязка lease, отсутствие проверки живых Context resources,
непроверяемый HANDOFF, отсутствие записи `DENY` и гонка двух решений.
Отдельное подтверждение происхождения Policy остаётся условием включения.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md).

## 12. Ограничения

Доступна привязка уже подготовленного дочернего Run по ссылкам на целые
версии Context. Остались штатные Policy, подготовка и запуск производного
Run, handoff, lifecycle/outbox и проверка восстановления Manager.
Повторы проверяются по точным данным задания, ресурса и полномочий.

## 13. Документы

Обновлены [статус](../IMPLEMENTATION_STATUS.md), [handoff](../CONTEXT_HANDOFF.md),
[ADR](../ARCHITECTURE_DECISION_LOG.md), [traceability требований](../REQUIREMENTS_TRACEABILITY.md),
[traceability контрактов](../CONTRACT_TRACEABILITY_MAP.md) и [gaps](../KNOWN_GAPS.md).

## 14. DoD

Профильные G1–G6 выполнены для указанного среза. Матрица Add. v1.2, наблюдаемость
штатного Workflow, закрытие G7 и общая проверка G9 остаются открытыми.

## 15. Продолжение

S25 продолжается в составе G03 по §11 AGENTS.md. Для завершения S24 требуются
штатный источник Policy и Temporal-композиция после рабочего Plan v2/Gate.

## Атомарное событие заявки координации

**2026-11-24 · ADR-211 · технический срез S24.** Ветка
`feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
SHA-256 diff и новых путей в `backend/`, `infra/`, `contracts/` и `Makefile`
`c48a111ac1f4faa7bbe36a5159c626d938eaf0a2354fd71fe484a7955dffbc98`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 и изолированный native Temporal 1.29.7.

- 0088 привязывает `aires.worker.coordination.requested.v1` к immutable
  `REQUESTED`. PostgreSQL назначает собственный UUID события и потока.
  Клиентский `coordinationRequestId` остаётся в исходном scope WorkerRun.
  Заявка, Outbox и аудит фиксируются одной транзакцией. Старые записи
  сохраняются с `NULL` в новых колонках без публикации задним числом.
- `application/worker_coordination.py` выполняет прежние проверки живых
  Run, Gate, grant, лимитов и ссылок и передаёт валидный текущий span
  при его наличии. SQL проверяет точные tenant, Run → Task → Epic и весь
  envelope при commit. Триггеры действуют с правами вызывающего, а для
  остальных событий сохраняется действующий deferred guard.
- `modules/events/contract.py` и `envelope.py` подключают legacy `$ref`
  сообщения и точную идентичность Outbox. Проверяются закрытые поля
  `data`, компетенция из DOC-007, версия `1` и формат `traceparent`.
  Текст заявки, критерии и input refs остаются только внутри доменной
  записи. Канонические файлы и поверхность API сохраняют форматы.

| Проверка | Результат |
|---|---|
| Регрессия контракта | `backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml backend/tests/contract/test_event_envelope.py -k coordination_requested --tb=short` до исправления exit 1 `UNKNOWN_EVENT_TYPE`. После исправления тест входит в прошедший быстрый слой. |
| `make pre-push-fast` | Exit 0, 2103 passed, 3 предупреждения OTel, 0 failed/skipped. Ruff, strict mypy в 351 файле и 15 import contracts. Offline Alembic проверяет обе стороны замены deferred trigger. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 37 passed за 73.60 с. Реальная роль диспетчера получила точный envelope, прошли rollback при сбое аудита, повтор и отказ с чужим tenant или Task. |
| Миграции и роли PostgreSQL | Вторая и третья команды ниже, exit 0, 5 passed и 35 passed. Empty/head, 0087→0088, отсутствие событий у старых заявок, разные серверные события и аудит для одинакового внешнего ID из разных Runs, FORCE RLS, grants и drift. `make db-snapshot` имел один ожидаемый skip режима записи. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. |
| Изолированный native Temporal + PostgreSQL TLS | Exit 0, 1 passed за 41.50 с. Регрессия существующих WorkerNotice, WorkerResult, checkpoint и native replay. Этот прогон не подключает доставку coordination Manager. |
| `make infra-check infra-scan-secrets`, `git diff --check` | Exit 0, четыре Compose модели, 0 нарушений и 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Независимое review подтвердило scoped RLS, разделение новых и старых
маршрутов, атомарность и точный метаданный формат. Замечания к читателю
и trace устранены. Доверенный SQL-контур сохраняет прежние права вставки,
которые сами по себе не удостоверяют живость Run/Gate/grant. Эту проверку
делает штатная команда приложения. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-211).

Штатный CLI dispatcher обслуживает только Start/Cancel. Уведомление о
координации сохраняется в Outbox и проверено отдельным PostgreSQL reader.
Чтение живым Manager Runtime и запись решения требуют
[NCP-24](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-24--чтение-и-решение-по-заявке-координации-в-manager-runtime).
Вложенный DOC-088 подключён для проверяемой композиции в ADR-212.
Полный `make pre-pr` и Linux CI относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Вложенная заявка через WorkerNotice

**2026-11-24 · ADR-212 · технический срез S23/S24.** Ветка
`feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
SHA-256 рабочего diff и новых путей в `backend/`, `infra/`, `contracts/`,
`Makefile` — `77d97414ba4506b2f7ec9e6fe52e7ab2bd2a252ca6615b653ecb6b699d679034`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 и изолированный Temporal 1.29.7.

- Приватный DOC-088 `STORE_NOTICE` принимает `CONSULTATION`,
  `DELEGATED_SUBTASK` и `HANDOFF` под текущим подписанным допуском.
  `worker_checkpoints.py` фиксирует серверное время приёма перед Policy.
  `worker_notice_submission.py` валидирует DOC-007, канонизирует вложенную
  заявку и повторно проверяет снимок до передачи в 0089. Включение listener
  требует явных `CoordinationLimits`. Публичные и приватные контракты
  сохраняют прежнюю форму.
- 0089 вводит ссылку Notice на точную заявку с FK tenant/Run. Команда
  Worker Backend держит текущий Run/Gate/grant и сверяет scoped evidence
  обеих частей. Новый эффект требует `RUNNING`, актуальный срок,
  допускаемые depth и outstanding, отсутствие цикла и смыслового повтора.
  Receipt хранит два HMAC. Вложенный ID/ключ проверяются отдельно.
- Приём подтверждает `REQUESTED`, связанный Notice, receipt, два аудита
  и метаданный Outbox одной транзакцией. `SET CONSTRAINTS` выполняет
  deferred guard под владельцем до возврата роли, а существующие прямые
  права на таблицы сохранены. Старые обычные Notice остаются с ссылкой
  `NULL`. После Result при наличии действующего допуска разрешён точный
  повтор существующего receipt.

| Проверка | Результат |
|---|---|
| Red/Green signed HTTP | Первый `test_coordination_notice_stores_linked_proposal_and_outbox_once` завершился exit 1 до настройки сервиса. После реализации все три параметризации входят в PostgreSQL-набор. |
| `make pre-push-fast` | Exit 0, Ruff, strict mypy 352 файлов, 15 import contracts, 2103 passed, 3 предупреждения OTel, 0 failed/skipped. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 50 passed за 178.53 с, 0 failed/skipped. Все три типа, задержанный `ALLOW`, отзыв grant, чужие evidence, отказ при повторе и конфликте, ограничения и откат аудита. |
| Миграции и доступ | Вторая команда ниже, exit 0, 7 passed за 76.70 с, 33 deselected. Проверены empty/head, переход с 0088 с сохранением старого Result и обычного Notice, точные права `EXECUTE` и отсутствие прямых прав Worker Backend. `make db-snapshot` дал один ожидаемый skip режима записи. |
| Схема и RLS | Третья команда ниже, exit 0, 35 passed за 30.35 с, 0 failed/skipped. Сверены фактические сигнатуры и схема после генерации snapshot. |
| Изолированный native Temporal + PostgreSQL TLS | Exit 0, 1 passed за 48.62 с. Реальная Activity через приватный listener приняла вложенную заявку, после потери завершения и commit Result повтор сохранил исходный ID, а старая выдача получила отказ. На источник первоначального входа использовалась тестовая композиция. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. |
| `make infra-check infra-scan-secrets`, `git diff --check` | Exit 0, четыре Compose модели, 0 нарушений, 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_notice_submission,worker_result_submission,worker_result_input_scope,worker_checkpoint_authority,worker_coordination,event_delivery,native_auth_control}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Независимое ревью закрыло замечание о сроке, начинавшемся после задержки
Policy. Проверено, что новая запись отклоняется после истечения лимита,
а точный повтор использует ранее связанную заявку. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23s24--adr-212).

Первый штатный допуск Worker, доставка заявки Manager и его решение
остаются открытыми по NCP-23/24. При текущем штатном запуске вложенный путь
отключён. Полный `make pre-pr` и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## События решений Manager и Policy

**2026-11-24 · ADR-213 · S24.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff и новых
путей в `backend/`, `infra/`, `contracts/`, `Makefile` —
`adde01b4036fe38cd34f4a118f119f0342a8295125a2a56342e20d93ef02dc6b`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `0090_coordination_decision_outbox.py` добавляет запись события и
  аудита к обеим таблицам решений. Manager получает версию 2 с `PENDING`.
  Это означает отсутствие решения Policy также для `REJECT` и
  `NEEDS_CLARIFICATION`. Отдельный факт `ALLOW`/`DENY` получает
  версию 3. Прямой `ALLOW` требует точной связи с дочерним исполнением
  по существующему отложенному ограничению.
- Новый Policy факт продолжает существующий поток с версии 2, если
  решение Manager сохранено до 0090. Для запросов до 0088, у которых
  отсутствует поток, сохраняется аудит новых решений. Старые строки
  и история не переписываются. Новые идентификаторы событий и время
  выделяет PostgreSQL. Старый и новый авторы решений не запускаются
  одновременно в текущей первой поставке G03, поскольку аудит перенесён
  из приложения в триггер.
- `worker_coordination.py` передаёт текущий traceparent. `EventContract`
  принимает существующий канонический тип DOC-008. Deferred guard
  проверяет точный tenant, метаданные, sequence и событие-источник.
  Публичная и приватная API-поверхность, форматы контрактов, права и
  штатная маршрутизация без изменений.
- Обновлены PostgreSQL snapshot, тесты миграций и Outbox, ADR-213,
  handoff, status, gaps, паспорт G03, две карты трассируемости и ECC.

| Проверка | Результат |
|---|---|
| Red/green независимых решений | До 0090 один `requested` вместо трёх фактов, exit 1. Первый PostgreSQL прогон после реализации — exit 0, 6 passed. |
| `make pre-push-fast` | Exit 0, 2103 passed, 3 предупреждения OTel, Ruff, strict mypy 353 файлов, 15 import contracts. Проверка SQL допускает точную транзакционную замену триггера и сохраняет запрет остальных DROP. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 42 passed за 83.70 с, 0 failed/skipped. Проверены порядок, повторы, откат аудита, подмена tenant и неизвестный тип, отказ несвязанного ALLOW, WorkerNotice, WorkerResult и Outbox. |
| Миграции и права | Вторая команда ниже, exit 0, 7 passed за 28.20 с, 33 deselected. Пустая база, 0087 → 0089 → 0090, сохранение исторических строк, продолжение потока, RLS и grants. |
| Схема | `make db-snapshot` — exit 0, один ожидаемый skip в режиме обновления. Третья команда ниже — exit 0, 35 passed за 31.73 с, 0 failed/skipped. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed, 4 Compose модели, 0 нарушений, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое ревью подтвердило синхронный аудит, защиту от подмены
Outbox и совместимость потока. Доверенная роль Backend сохранила прежние
INSERT-права, а проверка живого допуска и точного исхода остаётся в
защищённой команде приложения.
[Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-213).

Штатный dispatcher обслуживает Start/Cancel. Доставка заявки, её
чтение и решение штатным Manager Runtime остаются открыты по NCP-24.
Для этого среза не запускались отдельный native Temporal прогон,
`make pre-pr` и Linux CI. Последние два относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Событие успешного завершения координации

**2026-11-24 · ADR-214 · S24.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`b07eba15ca30ef88f2336cc798147ba697ed937808d113bfe00ee217ac26f216`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `0091_coordination_completion_outbox.py` добавляет серверный
  идентификатор к новой записи `worker_run.completed` связанного Run.
  Проверяются точные tenant и Gate, актуальная терминальная проекция,
  принятый результат и checksum ранее сохранённого `result_submitted`.
  Принятый результат должен принадлежать тому же Run, Task и версии
  контракта. Несовпадение откатывает терминальный переход.
- Аудит и канонический Outbox `aires.worker.coordination.completed.v1`
  фиксируются атомарно при `resultStatus=COMPLETED`. Событие продолжает
  предыдущие факты заявки, использует новый UUID и указывает на исходный
  WorkerRun event через `causationid`. Аудит и event сохраняют correlation
  заявки. Активный W3C `traceparent` через этот переход не передаётся.
  В Outbox входят только метаданные.
- Старые строки истории сохраняются без ретроспективной публикации.
  При существующем потоке без старых маркеров решений используется
  следующий sequence от фактически сохранённых событий. Для заявки
  без потока допустимое новое завершение оставляет аудит.
- `EventContract` валидирует точный тип DOC-008, identity, sequence,
  destination и causation. Публичная и приватная API-поверхность,
  canonical schemas и grants сохраняют прежние форматы. Изменены schema
  snapshot, offline SQL gate, PostgreSQL-тесты, ADR, status/handoff,
  gap, карта требований и контрактов, паспорт, ECC и review.

| Проверка | Результат |
|---|---|
| Red/green | Целевая проверка bound child на 0090 — exit 1 из-за отсутствующего Outbox. После 0091 — exit 0, 1 passed, затем 10 passed в профильном S24 файле. |
| `make pre-push-fast` | Exit 0, 2103 passed, 3 предупреждения OTel, Ruff, strict mypy, 15 import contracts. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 70 passed за 122.23 с, 0 failed/skipped. История результата, отказ неправильной ссылки, точный `PARTIAL`, аудит и откат, подмена Outbox в своём и чужом tenant, регрессии Notice, Result, QA и dispatcher. |
| Миграции и роли | Вторая команда ниже, exit 0, 8 passed за 37.77 с, 33 deselected. Empty/head, 0090 → 0091, сохранение терминальной истории, grants и RLS. |
| Схема и доступ | `make db-snapshot` — exit 0, один ожидаемый skip при записи. Третья команда ниже — exit 0, 35 passed за 30.79 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 13.10 с, 4 Compose модели, 0 нарушений и 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,worker_result_service,worker_reviews,worker_verification,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request or g03_completion_upgrade_preserves_prior_terminal_history or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое review подтвердило исправления проверки точной ссылки
и RLS. Положительный тест использует существующий доверенный Backend
приём результата S14 с канонической схемой и выходным контрактом Gate.
Сам переход приёмки в тесте инициируется из репозитория, что покрывает
производный Outbox и не даёт evidence о штатном Manager или protected
receipt DOC-088 в этой цепочке. Тест completion фиксирует sequence 4.
Legacy sequence 2/3 и аудит успешного запроса без stream проверены
на уровне кода. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-214).

Открыты штатная приёмка Manager, доставка допустимого результата
родителю, жизненный цикл остальных исходов и освобождение outstanding
в обоих путях приёма. Для этого среза не запускались native Temporal,
`make pre-pr` и Linux CI. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Общий лимит незакрытых заявок

**2026-11-24 · ADR-215 · S24.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`8205b2be0583d911f8f617e64f9dfc2790ccab932275910052e512befcb82b7c`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0 и PostgreSQL 16.15.

- `0092_coordination_outstanding_quota.py` добавляет scoped
  `SECURITY INVOKER` счётчик PostgreSQL для Backend и защищённого
  DOC-088. Он исключает отказы `REJECT`/`DENY` и теперь освобождает
  место при подтверждённом успешном завершении
  с точными Run, Gate, WorkerResult и маркером 0091. `PARTIAL`, откат
  и завершения до 0091 без маркера сохраняют место занятым.
- Обе команды считают после блокировки исходного Run в `READ COMMITTED`.
  Статус доставки Outbox на лимит не влияет. Повтор с тем же точным
  идентификатором обрабатывается ранее, а повтор смысла продолжает
  отклоняться после освобождения места. Binding исключает саму
  рассматриваемую заявку.
- Миграция меняет одно выражение в функции 0089. При несовпадении
  фрагмента upgrade прерывается. Защищённая функция сохраняет OID,
  owner, grants, настройки, security mode и volatility. Счётчик
  доступен Backend API по текущему RLS. Прямой вызов из ролей Worker
  и Manager отклоняется. HTTP и AsyncAPI сохраняют прежние форматы.
- Обновлены `worker_coordination.py`, schema snapshot, тесты
  координации и миграции, ADR, status/handoff, gaps, обе карты
  трассируемости, паспорт группы и ECC.

| Проверка | Результат |
|---|---|
| Red/green | До 0092 Backend отклонил новую заявку после commit успешного результата, exit 1. После 0092 профильный файл на первом прогоне дал 10 passed. |
| Подписанный приём | Первая команда ниже с `-k allow_signed`, exit 0, 1 passed за 18.47 с. Подписанный запрос сначала отклоняется, после завершения принимается. В смешанной гонке двух путей одно свободное место занимает ровно одна заявка. |
| `make pre-push-fast` | Exit 0, 2103 passed за 24.56 с, 3 предупреждения OTel, Ruff, strict mypy 355 файлов и 15 импортных контрактов. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 59 passed за 114.45 с, 0 failed/skipped. Совместное заполнение лимита, успешное и частичное завершение, откат, точный повтор и RLS. |
| Миграции и роли | Вторая команда ниже, exit 0, 5 passed за 48.10 с, 37 deselected. Upgrade пустой БД и с 0091, сохранение существующих прав и ранее записанных данных. |
| Схема | `make db-snapshot` — exit 0, один ожидаемый skip в режиме записи. Третья команда ниже — exit 0, 35 passed за 41.18 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 16.20 с, 4 Compose модели, 0 нарушений, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,worker_result_service,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_coordination_upgrade_keeps_legacy_request or g03_completion_upgrade_preserves_prior_terminal_history or g03_quota_upgrade_preserves_protected_notice_authority or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое ревью подтвердило точный tenant/Run и сохранение узких
полномочий защищённого intake. Смешанная гонка покрыта по замечанию
ревьюера. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-215).

Тест подписанного приёма использует реальные роли PostgreSQL и подписанную
команду. Сценарий приёмки дочернего результата вызывает существующий
Backend с тестовыми данными. Штатная приёмка Manager и безопасная
передача результата родителю остаются открыты. Полный `make pre-pr`
и Linux CI относятся к общей приёмке. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**


## Решение владельца по приватному доступу Manager

2026-11-25 владелец утвердил NCP-24 с отдельными подписанными
командами чтения одной заявки и записи решения по её точной версии.
Решение Manager определяет необходимость и целевую компетенцию по
DOC-001 §3.6. Backend отдельно доказывает scope и ACL каждого входа,
Policy проверяет разрешение на производный Run, который проходит
свой Readiness Gate. Реализация private actions, доставка заявки
штатному Manager и приёмка по-прежнему в работе.


## Проекция ожидающей заявки для Manager

Доверенная Backend-команда принимает уже разрешённые ссылки и точный
хеш сохранённой заявки. Она сверяет текущие source Run и grant,
исключает заявки с решением и не раскрывает ключ идемпотентности
или inline quote/locator. Для штатного доступа осталось подключить
узкий ar2 private caller с проверкой Manager assignment и текущей
Policy для классификации текста и отдельных входных ссылок.


## Подписанные команды Manager

**ADR-238 · NCP-24.** Приватные маршруты DOC-090 принимают ar2
Manager с одноразовым nonce. Platform API восстанавливает tenant
из текущего назначения. После Policy доменный Backend проверяет
точный Workflow Run, source Run, grant, версию заявки, живые
ресурсы и актуальную ACL. Выдача текста разрешена только когда
Policy явно подтверждает его неизменённое содержание. Отказы
по assignment/ACL дают безопасный 404 и reason-only аудит.

Запись решения идемпотентна по точной версии и полномочию. Для
APPROVE/CONVERT требуется доверенный Backend кандидат в том же
Epic, другой ContextPackageVersion и точная выбранная компетенция.
Решение сохраняется отдельно от независимого Policy разрешения
на запуск. Включение пути HANDOFF требует disposition. MVP публикация
и публичный контракт остаются прежними.

Основные файлы: `application/manager_coordination_control.py`,
`application/platform_control.py`, `api/platform_v2.py`,
`api/serve_platform_v2.py`, `runtime/platform_control_client.py`.
Миграция 0111 расширяет allowlist будущих Plan v2 и сохраняет
существующие назначения. Прямых прав роли Platform API на доменные
таблицы миграция не выдаёт. DOC-068 v1.10, DOC-090, Registry,
manifest v1.13, зеркало и traceability обновлены.

Проверенная база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` и
локальный diff `feat/g03-worker-execution`. Среда Darwin arm64,
Python 3.13.5, PostgreSQL 16.15 в Testcontainers.

| Проверка | Результат |
|---|---|
| PostgreSQL, профильные тесты coordination, Manager Platform, миграций и grants | Exit 0, 100 passed, 42 исключены фильтром. |
| `cd backend && .venv/bin/pytest -q tests/integration/test_platform_control_tls.py` | Exit 0, 3 passed. Реальный TLS с тестовым контроллером. Проверены свежие nonce, обязательные поля, точные ссылки и классификация HTTP 409. |
| `make pre-push-fast` | Exit 0, 2136 passed. Ruff, mypy 379 файлов, import-linter. Три предупреждения OTel. |
| `cd backend && .venv/bin/pytest -q tests/integration/test_platform_control_tls.py tests/integration/postgres/test_worker_coordination.py` | Exit 0, 15 passed. Проверены глубоко вложенный JSON и конфликт изменения REJECT на APPROVE без кандидата. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_migrations.py::test_g03_coordination_upgrade_preserves_issued_manager_actions tests/integration/postgres/test_schema_drift.py` | Exit 0, 4 passed. Проверены upgrade 0110 → 0111, сохранение старых действий, изоляция Plan v1/Intake, grants и RLS. |
| `make db-snapshot` | Exit 0, ожидаемый skip режима обновления снимка. |
| `make contracts-check contracts-test` | Exit 0, 53 passed. |

Ответ `OPERATION_NOT_READY` допускает повтор с новым nonce.
Конфликт с уже записанным решением завершает запрос постоянной ошибкой.
Ревью и остатки
в [G03 review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-238).
До штатного подключения остаются Policy adapter, доставка заявки,
доменная подготовка кандидата и последующая композиция QA/rework.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Порядок блокировок команды координации Manager

ADR-250 меняет `backend/src/ai_res/application/manager_coordination_control.py`.
В обеих фазах DOC-090 Backend сначала блокирует точное допустимое
назначение Plan v2 и затем активную Operation. Сверка tenant, workflow,
действия, заявки и гранта выполняется по сохранённым данным. Между
фазами Policy вызывается вне транзакции. Порядок совпадает с путями
подтверждения отмены, выдачи назначения и первого входа Worker.

Сценарий через подписанный ASGI запрос и PostgreSQL удерживает
назначение после выхода из внешнего Platform resolver. После
подтверждения ожидания в PostgreSQL он берёт блокировку Operation
с `NOWAIT`. Тест сохранил проверки чужого Workflow Run, отзыва
назначения, отказов Policy и идемпотентного решения.
[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-250)
выявило возможный ложноположительный результат в начальной версии
теста. Точка синхронизации исправлена, блокирующих замечаний нет.

API, форматы событий, SQL grants и миграции не менялись. Обновлены
ADR, handoff, status, traceability, паспорт G03 и ECC. Сценарий
использует Policy test double. Штатный Policy adapter, доставка
заявки и подготовка кандидата остаются открытыми.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`ef65dbf010f43245a8f0b33b0495ffe4aa0db3a45d62af93dd6983f31857a616`,
`test_worker_coordination.py` =
`89dba76b657606691dfeca27c725b5506f0756d904ac9c90c70ddacce985129e`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_operation_cancellation.py tests/integration/postgres/test_plan_dispatch_wake.py
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая PostgreSQL-команда до уточнения точки синхронизации | Exit 0, 25 passed, 0 failed/skipped, 38.37 с. |
| Первая PostgreSQL-команда на финальном diff | Exit 0, 25 passed, 0 failed/skipped, 40.49 с. |
| Вторая PostgreSQL-команда на финальном diff | Exit 0, 1 passed, 11 deselected, 10.15 с. |
| Контроль обратного порядка в процессе pytest | Exit 1 ожидаемо, 1 failed, 11 deselected, 7.89 с. Через `uv run --locked python -` временно обёрнут `_resolve`. Тот же тест взял блокировку Operation до родительского назначения и получил `LockNotAvailable` при `NOWAIT`. Файлы не менялись. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 387 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI ещё нужны для общей приёмки G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка целостности заявки перед Policy

ADR-251 обновляет `backend/src/ai_res/application/manager_coordination_control.py`.
Подписанный маршрут Manager сверяет канонический SHA-256 сохранённого
JSON и идентификаторы заявки, WorkerRun, проекта, Task, Epic и типа.
Проверка повторяется при перечитывании привязки после Policy.
Несогласованная заявка даёт 404 до передачи содержимого в Policy.

Регрессия в `test_worker_coordination.py` сохраняет синтетическую
заявку с согласованными полями scope и с хешем другого тела.
Подписанные чтение и решение отклоняются. Счётчик вызовов Policy
не увеличивается, число сохранённых решений не меняется. Тот же
тест покрывает исходный signed Worker → signed Manager путь,
корректное решение и повтор. В этом прогоне Policy заменена
тестовым адаптером. Исторический writer проверен сравнением кода
канонизации. Миграции, SQL grants и версии контрактов сохранены.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-251)
проверило область полномочий и совместимость хеширования.
Блокирующих замечаний нет. Обновлены ADR, паспорт G03,
handoff, status, traceability и ECC.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`1992f0ac98d8993934bb9967adc725ccc5fac876d51a58458a478eb9f1f7df00`,
`test_worker_coordination.py` =
`469646aa080f250afcb245122e61b112b1ef57a3bf3e36759ca7f1a244d40aac`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_operation_cancellation.py
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая PostgreSQL-команда | Exit 0, 26 passed, 0 failed/skipped, 64.30 с. |
| Вторая PostgreSQL-команда | Exit 0, 1 passed, 11 deselected, 10.54 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 387 файлов и import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок контрактов, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Штатный адаптер Policy, доставка заявки и подготовка кандидата остаются
открытыми. Полный `make pre-pr` и Linux CI входят в общую приёмку.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Маршрут уведомления о заявке к активному Plan v2

ADR-252 добавляет `backend/src/ai_res/application/coordination_routing.py`.
Доверенный Backend в tenant UoW получает ID сохранённого
`worker.coordination.requested` и разрешает его в точное назначение
Plan v2, исходный Run и заявку. Сверяются активная Operation,
namespace, Workflow Run, очередь, действующий grant и оба действия
DOC-090. Сохранённое решение закрывает маршрут. Повтор запроса
возвращает те же идентификаторы при актуальной привязке.

PostgreSQL-сценарий использует событие от подписанного WorkerNotice
и результаты resolver для подписанного чтения Manager. Проверены
чужой tenant и namespace, неизвестное событие, недостающие действия,
отзыв назначения и принятое решение. При отказе Policy маршрут
остаётся определимым, а подписанное чтение отклоняется. Policy
представлена test double. Доставка в реальный Temporal и отдельные
отрицательные сценарии истечения и отзыва source grant не выполнялись.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-252)
подтвердило границы resolver. Блокирующих замечаний нет. API,
контракты, миграции и SQL-права не менялись. Обновлены ADR, handoff,
status, gaps, traceability, ECC и паспорт G03. Native ingress вынесен
в [NCP-29](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-29--доставка-уведомления-о-координации-в-plan-v2)
со статусом PROPOSED. Текущий backend resolver не отправляет сигнал.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `coordination_routing.py` =
`6a1fd3f101d188fe1ab976effb136663d7eac54ac1954d0566b673795d0b888e`,
`test_worker_coordination.py` =
`e3c5438f2f6bddde856907d0d4f33f3cdbae5f92ae1f80d3349151e4b2c31892`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_operation_cancellation.py
```

| Проверка | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 26 passed, 0 failed/skipped, 63.79 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 388 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI относятся к общей приёмке. Native
доставка, штатная Policy и подготовка кандидата открыты.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка проекции DOC-090 в Manager Runtime

ADR-253 проверяет в клиенте Manager проект, точную заявку и исходный
WorkerRun. Чистая типизированная модель общих полей DOC-007 переиспользуется
для записи WorkerNotice и чтения DOC-090. Модель Manager отклоняет
поля вне проекции, в том числе вложенные поля в критериях и схеме
результата, цитаты, локаторы и ключ идемпотентности. Worker сохраняет
свою специализацию. Хеширование канонического JSON сохраняется.

В `test_platform_control_tls.py` проверены корректный полный ответ,
чужой проект, отсутствие проекта, неподдерживаемая версия, посторонние
поля и вложенные данные. Этот сценарий использует настоящий HTTPS и
тестовый контроллер. `test_worker_coordination.py` использует штатный
клиент Manager, реальные подписи и PostgreSQL через ASGI с тестовой
Policy. Сетевой TLS и native Temporal в этом сценарии не задействованы.
API, версии контрактов, схема БД и SQL-права сохранены.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-253)
выявило пробел во вложенной валидации, закрытый общей моделью.
Блокирующих замечаний нет. Обновлены ADR, статус, handoff, traceability,
gaps, ECC и паспорт G03.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `runtime/platform_control_client.py` =
`79f15b1e661cad72fddf77d6a1703f6113ab8abe89fad94e4e382fe997c1a568`,
`worker_contracts/coordination.py` =
`0ab9ab53f38e11af1091153d1d9fec4b489c37c5bc77e7b3dff160fe91b40d26`,
`modules/worker_coordination/contracts.py` =
`905693191c78fe0475be988f60658d49ef511f71bbc8a8e9ec65ec046f03f54e`.

```sh
cd backend
uv run --locked pytest -q tests/integration/test_platform_control_tls.py tests/unit/test_worker_coordination.py --tb=short
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py --tb=short
```

| Проверка | Результат |
|---|---|
| Первая команда pytest | Exit 0, 21 passed, 0 failed/skipped, 0.67 с. |
| Вторая команда pytest | Exit 0, 18 passed, 0 failed/skipped, 61.15 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 389 файлов, 15 проверок import-linter. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Штатная Policy и native доставка по NCP-29 остаются открытыми.
Полный `make pre-pr` и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка кандидата до записи решения Manager

ADR-254 усиливает `ManagerCoordinationControl._approved_candidate`.
Перед записью нового положительного решения Backend сверяет Task,
Operation, роль, версию определения и выходную схему с сохранённой
заявкой. Кандидат ожидает Gate, имеет отдельный Context, ещё не стартовал
и не связан с другим исходным запуском. Сохранённые решения
воспроизводятся по существующей привязке кандидата.

Целевая Operation должна оставаться RUNNING. Её блокировка
`FOR SHARE NOWAIT` не позволяет ждать взаимной блокировки между
двумя Operation. PostgreSQL SQLSTATE `55P03` превращается в
существующий `OPERATION_NOT_READY`, транзакция откатывается.
Advisory-блокировка согласована с lifecycle версии WorkerDefinition.
Task и WorkerRun блокируются в той же транзакции. Исполнение
по-прежнему требует отдельную Policy и свой Gate.

Подписанный тест с PostgreSQL проверяет неверную версию выходной
схемы, PROPOSED Task, неактивную и занятую целевую Operation.
Отказ не фиксирует решение. Корректный кандидат одобряется и
точный повтор воспроизводит решение. Используется тестовый selector
заранее подготовленных кандидатов и тестовая Policy. Штатный selector
и native доставка остаются открытыми. API, события, миграции и SQL
grants не менялись. Обновлены ADR, handoff, status, traceability,
gaps, ECC и паспорт группы.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-254)
выявило пробел для целевой Operation. После исправления блокирующих
замечаний нет.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`1533fb9d290a95cfadbcd3e276f69a70b69af05b091650569d32eaa4c760cdaf`,
`test_worker_coordination.py` =
`39fc02840858f33a641a2a7d2d18a4dc8c4ff585bae77e6fac0164764bd0d6fa`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py \
  tests/integration/postgres/test_operation_cancellation.py --tb=short
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая команда PostgreSQL | Exit 0, 26 passed, 0 failed/skipped, 65.82 с. |
| Вторая команда PostgreSQL | Exit 0, 1 passed, 11 deselected, 11.58 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 389 файлов и 15 проверок import-linter. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть статических проверок, 53 passed, 0 failed/skipped, 0 находок. Выполнено до добавления блокировки целевой Operation. |
| `git diff --check` | Exit 0. |

Штатный selector, Policy и native доставка по NCP-29 остаются открытыми.
Полный `make pre-pr` и Linux CI относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Сверка версий данных кандидата перед одобрением

ADR-255 проверяет закреплённый Context кандидата до записи нового
положительного решения DOC-090. Если заявка содержит inputRefs,
точные версии в исходном и кандидатном Context сопоставляются по типу,
объекту, версии и checksum при наличии. Фрагменты, цитаты и локаторы
не становятся входом производного запуска. Общая функция
`shared_coordination_input_refs` применяется также при подготовке
исполнения.

Context кандидата загружается с проверкой манифеста и для заявки
без inputRefs. Отсутствующий или неподходящий манифест даёт
`OPERATION_NOT_READY`. Решение не записывается. Повтор уже
сохранённого решения опирается на исходную привязку. Обязательные
проверки Policy, grant, бюджета и Gate при исполнении сохраняются.

Подписанный сценарий с PostgreSQL отклоняет кандидата со своим
корректным, но несвязанным Context и кандидата с исторической
версией без `builder_manifest` для заявки без inputRefs. Кандидат
с запрошенными версиями одобряется. Тест использует тестовый selector
и Policy. [Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-255)
выявило пропуск проверки пустых inputRefs. Повторное ревью
подтвердило исправление без блокирующих замечаний.

API, контракты, миграции и SQL grants сохранены. Обновлены ADR,
handoff, status, gaps, traceability, ECC и паспорт G03. Штатные
подбор кандидата, Policy и доставка через NCP-29 остаются открытыми.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`bd097f8cb4e4440cf6cb2cf723fd5920e9b8402b3821ac3d36e4f1d6edcc47ab`,
`worker_coordination.py` =
`5bc23aaecc115316ec73528a29330c765cb3782761ba39a5966d2baa9e461f6e`,
`test_worker_coordination.py` =
`e4d23ecef15c1e9a16e34f470ec1c1ae56a1f72ae9b95d145c8ea364f3cb6c57`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py --tb=short
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая команда PostgreSQL | Exit 0, 18 passed, 0 failed/skipped, 65.97 с. |
| Вторая команда PostgreSQL на финальном diff | Exit 0, 1 passed, 11 deselected, 12.76 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 389 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть статических проверок, 53 passed, 0 failed/skipped, 0 находок. Выполнено до уточнения проверки пустых inputRefs. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI относятся к общей приёмке группы.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Native уведомление и подтверждение доставки

Владелец утвердил NCP-29. ADR-258 добавляет
`notify_worker_coordination_v1` и узкий native auth-control v1.7.
Go принимает только dispatcher mTLS, точное назначение Workflow Run
и один канонический ID события. PostgreSQL сверяет v1 Outbox,
живую заявку, источник, активный Plan v2 и grant. 0117 сохраняет ACK
для точного Workflow Run с RLS и проверкой связи по исходному событию.

`test_plan_coordination_notice_requires_exact_event_and_retries_ambiguous_reply`
проверяет реальный подписанный auth-control на PostgreSQL, форму
запроса из Python SDK и повтор после потери ответа на тестовом
транспорте. Go-тест покрывает форму native входа. Штатный publisher,
обработка сигнала в Plan v2 и живой RPC с replay этой истории
остаются в общей приёмке. [Сводка G03](../groups/G03_WORK.md).
