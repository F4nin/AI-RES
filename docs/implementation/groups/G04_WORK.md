# G04 — Знания, поиск и подключения

**Дата старта:** 2026-12-03. **Статус:** IN_PROGRESS. **Фаза:** реализация S27–S29.

Владелец поручил выполнить G04 параллельно с приёмкой G03, начать с доступного объёма S27 в рамках MVP и сохранить OD-01, OD-19 и G-107. Общие файлы и время использования общего Docker согласуются с владельцем.

Worktree `../AI-RES-G04`, ветка `feat/g04-knowledge`, база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA совпал в `FETCH_HEAD`, `refs/remotes/origin/main` и `git ls-remote origin refs/heads/main`. Исходный worktree содержит пользовательские изменения, новая копия была чистой.

## Порядок и зависимости

| Этап | Источники и зависимости | Фаза |
|---|---|---|
| S27 — ingestion и FTS | [Промпт](../increments/prompts/S27_knowledge_ingestion_indexing.md). S12 и S15 DONE по STATUS, отчётам и Git. DOC-010, DOC-075 и DOC-077 задают валидацию и точный provenance. OD-01 сохраняет запрет на реальные embeddings. Сверка G-107 в G02 покрывает только MANAGER_MESSAGE и PLAN_EXECUTION. Для SOURCE_INGESTION нужны точный допуск, allowlist и evidence по OD-19/G-107. | IN_PROGRESS |
| S28 — retrieval и Context Builder | [Промпт](../increments/prompts/S28_retrieval_api_context_builder.md). S19 DONE (PR #31). Внутренний FTS-контракт S27 используется для поиска по точному Source. | IN_PROGRESS, Browser API и внутренний манифест v1.1 |
| S29 — read-only Connector MVP | [Промпт](../increments/prompts/S29_connector_mvp_read_only.md). S17 DONE (PR #36). Внутренняя зависимость — ingestion S27. | IN_PROGRESS, локальный OpenAPI, durable checkpoint и hosted адаптеры истории коммитов |

## Scope работы и координация

1. Подготовить изолированный компонент проверки байтов и фрагментации. Первый профиль — UTF-8 TXT и Markdown как текст. Лимиты извлечения задаёт вызывающая сторона, формат и chunking версионируются. Проверка malware обязательна перед извлечением.
2. Подготовить внутреннее чтение оригинала и хранение результата для PostgreSQL FTS. Публикация поколения должна быть атомарной. Ошибка извлечения или индексации должна сохранять прежнее валидное поколение. Последовательность миграций, snapshot и общую документацию согласовать с владельцем.
3. Подключать штатную обработку только после выполнения условий OD-19/G-107 для SOURCE_INGESTION. Объём embeddings остаётся за OD-01. После реализации внутренних зависимостей выполнить S28 и S29. Общие проверки и один PR относятся к итоговому diff G04.

Рабочие пути первого среза — `backend/src/ai_res/modules/sources/`, отдельные тесты S27, этот паспорт и [отчёт S27](../increments/S27_knowledge_ingestion_indexing_REPORT.md). Владение Alembic head, snapshot, API wiring, contracts, ADL/STATUS/HANDOFF/ECC/traceability, общими config/locks и Docker согласуется отдельно. Внешний egress и модельные вызовы для среза не предусмотрены.

## Gates

- S27 — G1–G2 для модуля и тестов. G3/G5/G6 для PostgreSQL, MinIO, RLS, идемпотентности и rollback после подключения persistence. G4 при изменении контрактной поверхности. G7 — независимое blind-first review по коду, Python, безопасности, БД и ingestion. G8–G9 — traceability и отчёт с точной базой и проверками. Для первого среза `make pre-push-fast` exit 0, 2027 passed, независимое [review](../reviews/S27_initial_source_preparation_REVIEW.md) APPROVE.
- S28/S29 — после готовности внутренней зависимости уточнить покрытие G1–G9 по их промптам.
- Общие `make pre-pr`, дополнительные security/supply-chain jobs и Linux CI итогового SHA относятся к приёмке группы. Окно для общего Docker ожидает подтверждения владельца.

## Контрольная точка

Завершён изолированный компонент подготовки UTF-8 TXT и Markdown и подписанного чтения S3. Размер, SHA-256, фактический формат, безопасные пределы и CLEAN проверяются перед извлечением. Реальный scanner runtime, миграция и атомарная публикация FTS остаются открытыми. Рабочий diff локален этой ветке.

На базе G04 Alembic head `95ce548ce5b0`; работа G03 продолжается на более длинной цепочке и уже меняет `backend/ops/postgres/schema_snapshot.sql`, `grants_audit.sql`, код событий и общие документы. Для продолжения FTS согласовать порядок интеграции и владельца этих файлов. В согласованном окне провести MinIO/PostgreSQL проверки, включая RLS, идемпотентность, смену парсера и сохранение последней успешной версии после неполной индексации. Условия OD-01/19/G-107 подтверждаются отдельно для активации.

## Контрольная точка после продолжения

- S27. Рабочая ревизия `e4aa59c2b9f1`, родитель `95ce548ce5b0`. Развёрнута только на отдельном PostgreSQL 16.14. Фрагменты, успешное поколение и audit фиксируются атомарно. Отказ не вытесняет успешный индекс. [Отчёт](../increments/S27_knowledge_ingestion_indexing_REPORT.md) и [review](../reviews/S27_lexical_persistence_REVIEW.md).
- S28. Реализован внутренний поиск по точному Source и лексический evaluation. Общий API и ContextPackage ждут контрактной интеграции. Проверка с пулом из одного соединения воспроизводит второй checkout. Ожидается решение по общей правке `policy/engine.py` и `policy/enforcer.py`. [Отчёт](../increments/S28_retrieval_api_context_builder_REPORT.md) и [review](../reviews/S28_initial_lexical_retrieval_REVIEW.md).
- S29. Для GitHub/GitLab сохраняются read-only и точные provider passports, выбранные repo/scopes и egress. Для OpenAPI и внешних snapshots требуется путь безопасного ingestion/version binding, помимо индекса TXT/Markdown. Статус NOT_STARTED.
- Сохранены OD-01 и отдельный допуск OD-19/G-107 для `SOURCE_INGESTION`. Перед общей доставкой ветки нужны согласованный родитель миграции, schema snapshot, окно Docker, обязательный review и Linux CI.

Проверки на текущем diff. `make pre-push-fast` exit 0, 2031 passed, 3 прежних предупреждения OTel, ruff/mypy и 15 import contracts. Native PostgreSQL 16.14 с pytest: 29 passed, 1 deselected (`test_retrieval_uses_only_one_connection_for_locked_policy_checks`). Этот отдельный тест воспроизвёл ошибку (1 failed). Schema drift suite: 2 passed, 1 failed на точном сравнении с текущим общим snapshot. Активный runtime G03 и общий Docker не использовались.

## Контрольная точка Browser API S28

Пул из одного соединения проходит после повторной проверки полномочий и аудита в транзакции чтения. Отказ фиксируется до возврата 404. При сбое `source.read` результат одинаков для существующего, отсутствующего и чужого Source. Владелец отдельно согласовал регистрацию маршрута и запись в общей карте контрактов. Подключён `POST /api/v1/projects/{projectId}/sources/{sourceId}/lexical-search` с opaque session, CSRF, Origin/Referer, ограниченным JSON и `Cache-Control: no-store`. WORKING OpenAPI и доказательства приведены в [отчёте S28](../increments/S28_retrieval_api_context_builder_REPORT.md).

Остаются полный Context Builder и eval качества с реальными источниками, защищённое подключение SOURCE_INGESTION после OD-19/G-107, S29 и общая приёмка. OD-01 продолжает ограничивать реальные embeddings. Snapshot и общий Docker координируются с G03.

## Контрольная точка Context Builder S28

Владелец подтвердил расширение общих файлов Context Builder. Реализована отдельная серия immutable v1.1 поверх существующего JSONB с точными привязками фрагментов, verifier и повторной ACL. Воспроизведение после переиндексации возвращает исходный пакет. Старый формат 1.0 и wiring G03 сохраняются. Нового Browser endpoint или миграции для v1.1 нет. Два замечания MEDIUM независимого review закрыты. `make backend-check` exit 0, целевые unit/architecture 86 passed, отдельный PostgreSQL 16.14 дал 26 passed (S28 и существующий S19). [Отчёт S28](../increments/S28_retrieval_api_context_builder_REPORT.md).

S27 ждёт целевого подключения ingestion, живого сканера/MinIO и сверки OD-19/G-107. S29 требует S27 intake внешних snapshots и согласования egress/provider passports. Context v1.1 готов для следующего внутреннего среза. До Worker integration требуется согласовать точный контракт чтения фрагментов с G03 и сохранить Readiness Gate. Полный прогон группы выполняется после интеграции состава и согласования Docker.

## Контрольная точка внутреннего ingestion S27

Backend связывает допуск Operation с точной SourceVersion, читает оригинал и сканирует его вне транзакции, повторно проверяет полномочия перед атомарной публикацией поколения. Повтор проверяет актуальный допуск и возвращает точное готовое поколение без нового сканирования. `make backend-check` прошёл, целевые unit/architecture дали 73 passed, отдельный PostgreSQL 16.14 — 46 passed. Независимое code/security review одобрило срез после исправления одного MEDIUM. [Отчёт S27](../increments/S27_knowledge_ingestion_indexing_REPORT.md) и [протокол review](../reviews/S27_lexical_ingestion_REVIEW.md).

Для S29 существующий `createUploadIntent` создаёт только `FILE`, а внутренний ingestion S27 читает проверенный объект только этого вида. Схема уже различает `OPENAPI_IMPORT` и `GIT_REPOSITORY`. Для файлового OpenAPI нужен отдельный контролируемый путь с привязкой к точной неизменяемой версии и проверкой содержимого. URL и provider sync требуют отдельных паспортов и ограниченного egress. Общий Docker и порядок миграций по-прежнему координируются с G03. Штатный producer и реальная authority S27 остаются за OD-19/G-107.

## Контрольная точка локальной загрузки S29

Владелец передал выбор технического решения для маршрута. WORKING `POST /api/v1/openapi-imports/uploads` создаёт scoped intent для JSON-файла и Source вида `OPENAPI_IMPORT` через общий обработчик загрузки. Штатный `completeUpload` сохраняет проверенную SourceVersion с hash и provenance. При повторе текущие сессия и права проверяются на одном соединении. По итогам review исправлены повторная проверка в пуле и нормализация целого JSON-числа. Новый маршрут подключён через существующий `register_write_api`. [Отчёт S29](../increments/S29_connector_mvp_read_only_REPORT.md).

Следующий срез S29 — безопасная структурная обработка точной SourceVersion после сканирования. Для внешних URL, GitHub и GitLab требуются scoped provider passports, egress и точные checkpoint/mapping. Текущая проверка завершения использует подстановку S3. Для включения JSON оператору нужно разрешить `application/json` через существующий deployment allowlist. Доступ к общему Docker и порядок миграций координируются с G03.

## Контрольная точка внутренней инспекции S29

Проверенная SourceVersion вида `OPENAPI_IMPORT` проходит сверку размера и SHA-256, проверку UTF-8 и обязательный CLEAN перед структурным разбором. Возвращаются явно объявленные операции с точным provenance после повторной ACL. Внешние ссылки остаются данными. `make backend-check` прошёл, целевые unit/architecture дали 77 passed, отдельный PostgreSQL 16.14 — 58 passed. Повторное code/security review одобрило срез. [Отчёт S29](../increments/S29_connector_mvp_read_only_REPORT.md#16-внутренняя-инспекция-точной-версии) и [протокол review](../reviews/S29_openapi_inspection_REVIEW.md).

Хранение структурного результата, живые MinIO/сканер, допуск SOURCE_INGESTION и read-only синхронизация провайдеров остаются открытыми. Схема общего хранения и полный прогон координируются с G03.

## Контрольная точка хранения результата S29

По согласованию с владельцем draft-ревизия `f4829bce5163` от `e4aa59c2b9f1` добавляет отдельное хранилище нормализованного результата. Он атомарно связан с точными SourceVersion, ExtractionRecord, операцией, профилем и аудитом. Чтение проверяет актуальный ACL и контрольную сумму. Целевые проверки прошли на изолированном PostgreSQL. [Отчёт S29](../increments/S29_connector_mvp_read_only_REPORT.md#17-неизменяемый-результат-инспекции).

Общая цепочка Alembic, snapshot и Docker требуют координации с G03. Живое сканирование и настройка штатного допуска остаются частью приёмки. Provider sync GitHub/GitLab требует read-only passports, scopes и egress.

## Контрольная точка checkpoint GitHub и GitLab

Реализован внутренний координатор одной страницы истории по закреплённому head. Одобренная draft-ревизия `6a95c7d1304e` добавляет PostgreSQL checkpoint и сохранение commit metadata с CAS, неизменяемым составом snapshot, FORCE RLS и транзакционным аудитом. Удалённое чтение и запись полномочий подключаются через узкие порты. Текущий срез проверен с локальными подстановками провайдеров. Статика прошла, 55 unit/architecture и 71 PostgreSQL тест прошли, повторное review одобрило срез. [Отчёт S29](../increments/S29_connector_mvp_read_only_REPORT.md#18-checkpoint-синхронизации-commit-metadata).

Для live sync нужны provider passports, read-only adapters, привязка секретов к выбранным репозиториям и egress approval. G03 доставлена в `origin/main` `38f6c2b6dcf7d51adcdd5e2cf91109e736b6cbba`. Alembic head `ac312dc00144`. Следующая интеграционная контрольная точка может использовать эту базу после согласования общей цепочки, snapshot и grants audit. Прогон выше относится к рабочей базе `a4a9e5d`.

Предварительное трёхстороннее сравнение с новой базой выявило два общих изменённых файла. В `api/write_api.py` изменения совмещаются автоматически. В `CONTRACT_TRACEABILITY_MAP.md` пересекаются вводные записи G03 и G04, при переносе сохранить обе. Одноимённых новых путей нет.

## Контрольная точка hosted адаптеров S29

Из-за расследования G03 cutover/rollback сохранена прежняя база G04 `a4a9e5d`. Независимый HTTP-срез продолжен в текущем worktree. К координатору подключены локально испытанные read-only адаптеры GitHub и GitLab с фиксированными HTTPS routes, pinned SHA, общим deadline и закрытыми ошибками. Прошли статика, 52 unit/architecture теста и восемь сценариев checkpoint на выделенном PostgreSQL. [Отчёт S29](../increments/S29_connector_mvp_read_only_REPORT.md#19-hosted-адаптеры-истории-коммитов).

До подключения провайдеров нужны подтверждённая граница репозитория GitHub, проверка pinned SHA на GitLab, scoped provider passports, credentials и egress. Интеграция общей схемы и проверка полного стека остаются отложены до подтверждения результата расследования G03.

## Завершение рабочей сессии

Группа остаётся `IN_PROGRESS`. Точка возобновления — локальная ветка `feat/g04-knowledge` в отдельном worktree. База разработки `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Сохранены срезы S27–S29 и черновые миграции `e4aa59c2b9f1` → `f4829bce5163` → `6a95c7d1304e`. Точные команды и ограничения доказательств приведены в отчётах этапов.

При возобновлении проверить, чем завершилось расследование G03, сверить актуальный `origin/main` и его Alembic head. Перенос G04, общий schema snapshot, grants audit и окно Docker остаются предметом координации. Условия OD-01, OD-19 и G-107, а также отдельный допуск реальных подключений GitHub и GitLab сохраняются.

## Контрольная точка 2026-12-12 · перенос на main и закрытие review

Ветка `feat/g04-on-main` от `origin/main` `e6ae45b` (G03 DONE), коммиты
`ecd1a0b`, `fbcf3c1`, `3e16f7a`; исходная `feat/g04-knowledge` не менялась.
Миграции переименованы в 0145–0147, 0145 идёт от `ac312dc00144`, snapshot
обновлён (только добавления). Конфликт был один, в карте контрактов; записи
G03 и G04 сохранены. Решения — [ADR-345](../decisions/ADR-345-g04-integrity-guards-and-rejection-audit.md),
review — [отчёт](../reviews/G04_2026_12_12_INTEGRATION_REVIEWS.md): открытых
CRITICAL/HIGH нет.

Локально на `3e16f7a`: backend 4706 passed, 4 skipped; контракты 87 passed;
`ruff`, `mypy`, import-linter, renovate, infra-check и скан секретов зелёные.
**Остаток `pre-pr` (infra static/runtime, LLM PoC) локально NOT VERIFIED**:
dev-стек не поднимается на старом томе `ai-res_postgres_data`, его пароли не
совпали ни с секретами нового worktree, ни с секретами основного. Том не
пересоздавался и не удалялся. Доказательство — Linux CI итогового SHA. Для
следующих локальных прогонов: `wait_stack.py` и infra-тесты требуют имя проекта
Compose `ai-res`, отдельный проект их ломает.

Остаётся: Linux CI, PR по отдельной команде владельца, решения владельца из
ADR-345 (потолок `Retry-After`, лимит поиска, срок хранения коммитов, shallow-
клоны, порты вместо сырого SQL), OD-01, OD-19/G-107 и допуск живых GitHub/GitLab.
S27–S29 не выше TESTED; G04 IN_PROGRESS.
