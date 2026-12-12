# S29 — Connector MVP, локальная загрузка OpenAPI и Swagger

**Дата** 2026-12-03 · **Статус** IN_PROGRESS · **IMPLEMENTATION NOT VERIFIED**

## 1. Реализованный срез

WORKING `POST /api/v1/openapi-imports/uploads` принимает метаданные локального JSON-файла и создаёт `OPENAPI_IMPORT` со scoped upload intent. Обработчик использует штатную подпись, идемпотентность, TTL, лимиты и аудит. `completeUpload` по проверенным размеру и SHA-256 связывает оригинал с неизменяемой SourceVersion. В тесте этот путь проходит под ролью `ai_res_api`. Проверка содержимого спецификации относится к следующему срезу.

## 2. Основание

[Промпт S29](prompts/S29_connector_mvp_read_only.md), DOC-014 v1.2 §13 и дополнение v1.2, DOC-010 v1.3 дополнение об интеграциях §§2, 6, DOC-006 v1.10 §12. S17 доставлен в PR #36. Для этого среза используется готовый проверенный upload/version binding и внутренний подход S27 к точной версии. Правила WORKING overlay заданы ADR-009/038.

## 3. Изменения

| Файл | Содержание |
|---|---|
| `backend/src/ai_res/api/write_api.py` | Маршрут и повторное использование штатного создания intent. Отдельная область идемпотентности и финальная проверка под транзакционными блокировками для нового маршрута. |
| `contracts/openapi/extensions/openapi_import_upload.yaml` | Дополнительная операция и узкий JSON-профиль метаданных. |
| `contracts/tests/test_openapi_import_upload_overlay.py` | Совместимость со штатным upload API, отсутствие поля для удалённого URL и проверка схемы. |
| `backend/tests/integration/postgres/test_openapi_import_upload.py` | Защита браузера и проекта, отзыв роли, одно соединение, повтор, точная версия и completion. |

## 4. API и события

Дополнительная операция возвращает штатный `UploadIntent` с `Cache-Control: no-store`. `POST /uploads/{uploadId}/complete` возвращает штатный `202` с `SOURCE_INGESTION` в состоянии ACCEPTED. Существующий `operation.accepted` остаётся доменным событием. Команда Start и новый event wire отсутствуют.

## 5. Хранение

Использованы существующие `OPENAPI_IMPORT`, upload, SourceVersion и ограничения RLS. Новых миграций, изменения существующих строк и нового поля provenance нет. Тесты требуют штатного Alembic с применённым G04 draft head.

## 6. Решения и конфигурация

Владелец делегировал выбор реализации. Узкий отдельный маршрут делит код со штатным `createUploadIntent` в `write_api.py` и подключается через `register_write_api`. Первый профиль принимает `application/json` при явном разрешении в существующем `AI_RES_UPLOAD_CONTENT_TYPES`. Рабочий предел JSON метаданных 8 KiB покрывает экранированное имя файла. Размер оригинала ограничивается существующей конфигурацией.

## 7. Расхождения

Маршрут описывает подготовку и проверку загрузки. Утверждение разбора или структурной индексации спецификации потребовало бы отдельного evidence. NCP не потребовался.

## 8. ECC

Planner проверил два варианта импорта, точный provenance и область допусков. Применён contract-first и цикл RED/GREEN. Два независимых reviewer-а проверили архитектуру, Python, поведение, безопасность и fail-closed. Claude slash-команды и общий журнал ECC относятся к согласованной доставке группы.

## 9. Проверки

HEAD и проверенный `origin/main` — `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, проверялся рабочий diff. Darwin 25.6.0 arm64, Python 3.13.5, pytest 9.2.0, PostgreSQL 16.14. RED нового маршрута дал exit 1 и 404. RED проверки единственного соединения дал exit 1 и 503. Оба дефекта устранены. В первом совместном прогоне после исправления один тест падал из-за неправильного изменения row_version в тестовой фикстуре. Фикстура исправлена, полный целевой набор повторён.

| Команда | Результат |
|---|---|
| `make contracts-check` | Exit 0, шесть проверок включая lint и breaking |
| `make contracts-test` | Exit 0, 56 passed |
| `make backend-check` | Exit 0, Ruff PASS, mypy 296 файлов, 15 import contracts kept |
| Из `backend/` · `PYTHONPATH="$stage_dir" .venv/bin/python -B -m pytest -p g04_native -p no:cacheprovider -q tests/integration/postgres/test_openapi_import_upload.py tests/integration/postgres/test_write_api.py` | Exit 0, 58 passed, 0 failed, 0 skipped |
| `python3 -B infra/scripts/scan_secrets.py` | Exit 0, 0 findings |

Изолированный PostgreSQL запущен через временный pytest-адаптер `g04_native` со штатными ролями и Alembic. Проверка S3 использует управляемый HTTP transport test double.

## 10. Безопасность

Подтверждены session, Origin, CSRF, project ACL, одинаковый 404 для чужого и отсутствующего проекта, отказ viewer, запрет URL/объектного ключа в payload, ограничение метаданных, MIME allowlist, подписанные параметры и проверка сохранённой SourceVersion. Повторный допуск перед выдачей intent использует одно соединение и фиксирует отказ после понижения роли.

## 11. Независимое review

Итоговое code/security **APPROVE**. Закрыты MEDIUM по второму соединению внутри транзакции и LOW по представлению целого числа в JSON. [Протокол review](../reviews/S29_openapi_import_upload_REVIEW.md).

## 12. Ограничения

Общий Docker, live MinIO и scanner, `make pre-pr` и Linux CI ждут приёмки. Общий `completeUpload` сохраняет прежний порядок авторизации до обращения к объектному хранилищу. Evidence повторной проверки полномочий относится к созданию и повтору upload intent. Сохраняются условия OD-01, OD-19 и G-107.

## 13. Документация

Обновлены паспорт G04, WORKING overlay и карта контрактов, отчёт и протокол review S29. Общие STATUS, HANDOFF, ADL и ECC обновляются в согласованной очереди.

## 14. DoD

Первый локальный upload slice реализован и проверен на изолированном PostgreSQL. Полный S29 остаётся IN_PROGRESS. Structured import, provider Registry/Adapter/Gateway, GitHub/GitLab sync, checkpoint и partial sync ждут реализации и применимых G1–G9.

## 15. Продолжение

Связать безопасный структурный разбор JSON с точной проверенной SourceVersion и обязательным сканированием. Для удалённых источников отдельно определить provider passports, scopes, secret handling и egress.

## 16. Внутренняя инспекция точной версии

Второй срез реализован в `backend/src/ai_res/application/openapi_inspection.py` и `backend/src/ai_res/modules/sources/openapi_inspection.py`. Переиспользованы узкие проверки чтения, длины, SHA-256, UTF-8 и обязательного CLEAN из S27. Общий resolver `backend/src/ai_res/modules/sources/originals.py` требует точные org/project/source/version и проверенный upload с тем же размером, ключом и hash. S27 сохраняет тип `FILE`, инспекция S29 требует `OPENAPI_IMPORT`.

WORKING профиль поддерживает JSON в Swagger 2.0, OpenAPI 3.0 и 3.1. Результат с точной версией и SHA-256 содержит только явно объявленные пути, методы, operationId и коды ответа, с признаком наличия ссылок и маркировкой недоверенных данных. Ссылочные Path Items пропускаются. Ссылки, адреса серверов и callback expressions не разрешаются. Полная проверка структур параметров и схем, YAML, хранение результата и diff/impact остаются открытыми. [Swagger 2.0](https://spec.openapis.org/oas/v2.0.html), [OpenAPI 3.0.4](https://spec.openapis.org/oas/v3.0.4.html), [OpenAPI 3.1.1](https://spec.openapis.org/oas/v3.1.1.html).

Текущие project/source ACL и сессия проверяются до GET и повторно перед возвратом результата или контролируемой ошибки. Чтение, сканирование и разбор происходят вне транзакции. Аудит успешной инспекции содержит идентификатор точной SourceVersion, версию инспектора и число операций. Telemetry содержит фиксированные категории исходов. Публичный контракт, миграции, запись структурного результата, внешние вызовы и запуск Temporal не добавлены. OD-01, OD-19 и G-107 сохранены.

Проверенная база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` и рабочий diff. Среда Darwin 25.6.0 arm64, Python 3.13.5, pytest 9.2.0, PostgreSQL 16.14. RED сборки нового unit-теста дал exit 2 из-за отсутствовавшего модуля. Выделенный PostgreSQL использует штатный Alembic и роли. Хранилище и сканер подставлены через порты.

| Команда | Результат |
|---|---|
| `make backend-check` | Exit 0, Ruff PASS, mypy 299 файлов, 15 import contracts kept |
| Из `backend/` · `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/unit/test_openapi_inspection.py tests/unit/test_source_ingestion.py tests/unit/test_source_original_store.py tests/architecture` | Exit 0, 77 passed, 0 failed, 0 skipped |
| Из `backend/` · `PYTHONPATH="$stage_dir" .venv/bin/python -B -m pytest -p g04_native -p no:cacheprovider -q tests/integration/postgres/test_openapi_inspection.py tests/integration/postgres/test_openapi_import_upload.py tests/integration/postgres/test_source_lexical_index.py tests/integration/postgres/test_source_lexical_retrieval.py tests/integration/postgres/test_retrieval_context_builder.py` | Exit 0, 58 passed, 0 failed, 0 skipped |

Проверены точная ранняя версия, чужой scope, посторонний тип источника, подмена байтов, одно соединение и отзыв доступа, архивирование во время успешного и неуспешного сканирования и нормализация сбоя GET. Planner и два независимых reviewer-а применены по ECC. Повторное code/security review одобрило срез после исправления двух MEDIUM и одного LOW. [Протокол review](../reviews/S29_openapi_inspection_REVIEW.md).

Живые MinIO и сканер, хранение/чтение структурного результата и provider sync остаются открытыми. Локальный следующий шаг — привязка версионированного структурного результата к ExtractionRecord в согласованной схеме; штатный запуск по-прежнему за OD-19/G-107. Общий Docker, `make pre-pr` и Linux CI относятся к общей приёмке.

## 17. Неизменяемый результат инспекции

Владелец делегировал подготовку локальной миграции. Ревизия `f4829bce5163` от G04 `e4aa59c2b9f1` добавляет `knowledge.openapi_inspection_results`. В ней один JSONB-результат и SHA-256 канонического JSON на ExtractionRecord. Составной FK связывает те же организацию, проект и точную SourceVersion. Триггер проверяет активный `OPENAPI_IMPORT`, первый immutable `operation.accepted` v1 с точным `sourceVersionId`, тип и открытое состояние Operation. Для строки результата применены FORCE RLS, видимость после успешного извлечения и append-only запись. Миграция аддитивна и не требует backfill.

Внутренний `OpenApiExtraction` требует отдельно внедрённый допуск на exact Operation, SourceVersion, профиль, попытку. Он повторно проверяется после чтения и сканирования, включая контролируемые ошибки. Запись результата, переход ExtractionRecord и аудит коммитятся атомарно. Корреляция аудита берётся из Operation. Конкурентный повтор того же назначения возвращает один точный сохранённый результат. Другая Operation на занятой попытке получает конфликт. Чтение `OpenApiInspection.read_published` проверяет текущий project/source ACL и привязку к парсеру, формату, SHA исходной версии и digest результата.

Формат содержит объявленные операции, техническую версию, признаки ссылок и provenance. Результат считается успешно записанным в рамках профиля структурной инспекции OpenAPI JSON v1. Публичный API и event wire не расширены. Обычное разрешение `source.read` не выдаёт право публикации. Реальная выдача допуска, переход Operation, сверка после завершения и запуск Temporal остаются за OD-19/G-107. OD-01 сохранён.

| Область | Файлы |
|---|---|
| Миграция | `backend/src/ai_res/db/migrations/versions/0057_s29_openapi_inspection_results.py` |
| Версионированный формат и репозиторий | `backend/src/ai_res/modules/sources/openapi_result.py`, `openapi_extractions.py`, общая валидация полей в `openapi_inspection.py` |
| Применение | `backend/src/ai_res/application/openapi_extraction.py`, точное чтение в `application/openapi_inspection.py` |
| Тесты | `backend/tests/unit/test_openapi_result.py`, `backend/tests/integration/postgres/test_openapi_inspection.py` |

Проверены HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` и рабочий diff. Darwin 25.6.0 arm64, Python 3.13.5, pytest 9.2.0, PostgreSQL 16.14. Штатные Alembic и роли запущены в отдельном loopback-кластере через временную адаптацию pytest-фикстуры. Антивирус, чтение оригинала и допуск публикации подставлены через порты.

| Команда | Результат |
|---|---|
| `make backend-check` | Exit 0, Ruff PASS, mypy 303 файла, 15 import contracts kept |
| Из `backend/` · `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/unit/test_openapi_result.py tests/unit/test_openapi_inspection.py tests/unit/test_source_ingestion.py tests/unit/test_source_original_store.py tests/architecture` | Exit 0, 79 passed, 0 failed, 0 skipped |
| Из `backend/` · `PYTHONPATH="$stage_dir" .venv/bin/python -B -m pytest -p g04_native -p no:cacheprovider -xq tests/integration/postgres/test_openapi_inspection.py tests/integration/postgres/test_openapi_import_upload.py tests/integration/postgres/test_source_lexical_index.py tests/integration/postgres/test_source_lexical_retrieval.py tests/integration/postgres/test_retrieval_context_builder.py` | Exit 0, 64 passed, 0 failed, 0 skipped |
| Из `backend/` · тот же native PostgreSQL вызов для `tests/integration/postgres/test_openapi_inspection.py` после добавления проверки прав таблицы | Exit 0, 13 passed, 0 failed, 0 skipped |

Включены upgrade с пустой схемы и с S27 с сохранением существующего лексического поколения, проверка tenant RLS, повтор из сохранённого результата при недоступном сканере, одновременная публикация, коллизия операций, неправильная первая привязка, отмена во время сканирования, отзыв доступа при ошибке сканирования, откат при отказе аудита, архивирование источника и несовпадающий parser_version. Планирование, TDD и два независимых ревью выполнены по ECC. Все замечания локального ревью закрыты. [Протокол review](../reviews/S29_openapi_results_persistence_REVIEW.md).

Ревизия проверена в изолированной среде. Порядок объединения с G03, совместный schema snapshot и grants audit остаются задачами интеграции. Общий Docker, живые MinIO и сканер, provider sync и итоговый CI остаются открытыми.

## 18. Checkpoint синхронизации commit metadata

`CommitSync` за один вызов получает одну ограниченную страницу истории. Scope включает организацию, проект, подключение, провайдера и инстанцию, стабильный ID репозитория, полный SHA head и профиль адаптера. Перед запросом и перед выдачей сведений проверяется текущий доступ. Проверки сверяют scope, страницу, формат commit ID и их родителей, наличие head на первой странице и лимиты. Результат ограничен commit ID и списками родителей. Сообщения коммитов, ссылки, авторы, credentials и исходные файлы в этот срез не входят.

Владелец одобрил draft-ревизию `6a95c7d1304e` поверх `f4829bce5163`. PostgreSQL store сохраняет неизменяемые commit metadata, принадлежность к snapshot, checkpoint и аудит одной транзакцией. Составные FK связывают tenant/project, repository и snapshot. FORCE RLS дополняется точным допуском в текущей транзакции. Триггеры защищают номер страницы, head первого результата и завершённый снимок. Повтор после потери подтверждения перечитывает текущий checkpoint. Ограничение запросов сохраняет последний успешный checkpoint и возвращает закрытый код с `Retry-After` как указанием для будущего планировщика. Повтор сам не запускается.

| Файл | Изменение |
|---|---|
| `backend/src/ai_res/connectors/commit_sync.py` | Типизированные порты, одностраничная синхронизация, валидация и контроль доступности |
| `backend/src/ai_res/connectors/commit_store.py` | Durable PostgreSQL checkpoint, CAS, нормализованные commits и аудит |
| `backend/src/ai_res/db/migrations/versions/0058_s29_repository_commit_sync.py` | Таблицы, составные FK, FORCE RLS, least-privilege grants и immutable guards |
| `backend/tests/unit/test_repository_commit_sync.py`, `backend/tests/integration/postgres/test_repository_commit_store.py` | Отзыв, повтор, ограничение частоты, конфликты, конкурентная запись и проверки прежней схемы |

Публичный API и события не расширены. Scope и полномочия текущего подключения пока передаются Backend-портами. Provider registry, адаптеры, выдача credentials, расписание, привязка файлов к SourceVersion и живой egress остаются задачами S29. Для реального чтения требуется подтвердить точную выборку и pagination provider passport. GitHub документирует `sha` для `List commits`. GitLab допускает revision range в `ref_name` и опускает totals в этом endpoint. Возможность и семантика прямого pinned SHA на конкретном GitLab instance подлежат целевой проверке. [GitHub REST](https://docs.github.com/en/rest/commits/commits#list-commits), [GitLab Commits API](https://docs.gitlab.com/api/commits/#list-repository-commits).

Кандидаты паспортов остаются WORKING. GitHub использует минимальное чтение содержимого в выбранных репозиториях. Для GitLab технический вариант — отдельный project token с `read_api` и минимальной проверенной ролью. Даже выбранный token требует проверки фактической границы доступа на инстансе. Небезопасные переходы по URL из ответов исключены контрактом адаптера. [GitHub REST permissions](https://docs.github.com/en/rest/commits/commits#fine-grained-access-tokens-for-list-commits), [GitLab token scopes](https://docs.gitlab.com/security/tokens/access_token_scopes/), [GitLab project token limits](https://docs.gitlab.com/user/project/settings/project_access_tokens/).

Локальная ветка проверена на `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` с незакоммиченным diff. Среда Darwin 25.6.0 arm64, Python 3.13.5, pytest 9.2.0, PostgreSQL 16.14. RED сбора новых unit-тестов дал exit 2 на отсутствии модуля; финальный прогон прошёл. В PostgreSQL использованы штатный Alembic и реальные роли на изолированном кластере через `g04_native`. Допуск и чтение провайдера представлены тестовыми портами.

| Команда | Результат |
|---|---|
| `make backend-check` | Exit 0, Ruff PASS, mypy 307 файлов, 15 import contracts kept |
| Из `backend/` · `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/unit/test_repository_commit_sync.py tests/unit/test_openapi_result.py tests/unit/test_openapi_inspection.py tests/architecture` | Exit 0, 55 passed, 0 failed, 0 skipped |
| Из `backend/` · `PYTHONPATH="$stage_dir" .venv/bin/python -B -m pytest -p g04_native -p no:cacheprovider -xq tests/integration/postgres/test_repository_commit_store.py tests/integration/postgres/test_openapi_inspection.py tests/integration/postgres/test_openapi_import_upload.py tests/integration/postgres/test_source_lexical_index.py tests/integration/postgres/test_source_lexical_retrieval.py tests/integration/postgres/test_retrieval_context_builder.py` | Exit 0, 71 passed, 0 failed, 0 skipped |
| `git diff --check` и `python3 -B infra/scripts/scan_secrets.py` | Exit 0, сканер 0 findings |

Проверены возобновление после rate limit и потери подтверждения, конкуренция на первой и следующей странице, откат при отказе аудита, отзыв прав, устаревшие и повреждённые checkpoint, неправильный ordinal, поздняя вставка, конфликт родителей в разных снимках и сохранение результата OpenAPI после миграции с предыдущего head. Применены ECC planner, contract TDD и два независимых ревью. [Независимое review](../reviews/S29_repository_commit_sync_REVIEW.md).

К концу среза G03 вошла в `origin/main` через PR #40; closure PR #41 довёл main до `38f6c2b6dcf7d51adcdd5e2cf91109e736b6cbba`. Единственный Alembic head новой базы `ac312dc00144`. Доказательства выше относятся к прежней базе G04. Цепочка черновых миграций, общий schema snapshot, grants audit и Docker ожидают согласованной интеграции. Реальные provider passports, egress и итоговый CI остаются задачами приёмки. Условия OD-01, OD-19 и G-107 сохранены.

## 19. Hosted адаптеры истории коммитов

В отдельном окне расследуется сбой Temporal cutover/rollback после объединения G03. На момент проверки работа велась в `fix/g03-cutover-rollback`, а локальный diff касался `infra/temporal_auth_poc/`. Причина инцидента и влияние на общую приёмку ещё не подтверждены. Этот срез не зависит от Temporal, его схемы или Compose. G04 осталась на `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Перенос миграций и общей схемы отложен.

Новый `backend/src/ai_res/connectors/hosted_commits.py` реализует порт `ReadOnlyCommitPages` поверх явно внедряемого транспорта. Адаптер допускает только один переданный Backend scope и конечные точки чтения выбранного репозитория. GitHub проверяет числовой ID выбранного slug до и после страницы, GitLab адресует проект по числовому ID. Каждая страница запрашивает полный закреплённый SHA. Результат ограничен SHA и родителями. Пагинация переносит только признак следующей страницы в локальный ordinal. Адреса `Link` и `Location` не становятся целями запроса. [GitHub REST commits](https://docs.github.com/en/rest/commits/commits#list-commits), [GitLab Commits API](https://docs.gitlab.com/api/commits/#list-repository-commits).

Введены обязательный размер ответа, общий монотонный deadline, проверка конфликтующих заголовков, закрытые ошибки и передача `Retry-After` координатору. У новых адаптеров нет настроенной сетевой композиции или выданных credentials. Для живого допуска нужны подтверждённая привязка чтения GitHub к стабильному ID в момент запроса, реальная семантика pinned SHA GitLab, provider passports и egress. Публичный контракт и миграции не менялись.

| Проверка | Результат на рабочем diff |
|---|---|
| `make backend-check` | Exit 0, Ruff PASS, mypy 308 файлов, 15 import contracts kept |
| Из `backend/` · `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/unit/test_hosted_commit_pages.py tests/unit/test_repository_commit_sync.py tests/architecture` | Exit 0, 52 passed |
| Из `backend/` · `PYTHONPATH="$stage_dir" .venv/bin/python -B -m pytest -p g04_native -p no:cacheprovider -q tests/integration/postgres/test_repository_commit_store.py` | Exit 0, 8 passed на PostgreSQL 16.14 |

Сценарий GitLab использует HTTP mock и настоящий PostgreSQL checkpoint. После 429 он повторяет ту же страницу и завершает сохранённый снимок. Дополнительно проверены запрещённые перенаправления, отсутствие credentials и чужих URL в выдаче, смена GitHub locator, ограничения ответа, поздние replies и конфликтующие заголовки. Два независимых reviewer-а проверили срез и потребовали исправить deadline и вычисление продолжения. [Ревью](../reviews/S29_hosted_commit_pages_REVIEW.md).
