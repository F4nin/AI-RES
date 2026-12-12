# S27 — Knowledge ingestion и indexing

**Дата:** 2026-12-03 · **Промпт:** [S27](prompts/S27_knowledge_ingestion_indexing.md) · **Статус:** IN_PROGRESS · **IMPLEMENTATION NOT VERIFIED**

## 1. Что реализовано

Изолированная подготовка UTF-8 TXT и Markdown для будущего лексического индекса. Backend-компонент принимает ключ объекта и метаданные уже разрешённой immutable SourceVersion. S3 GET подписывается в HTTP-заголовке и ограничивается зафиксированным размером и общим дедлайном. Код сверяет длину и SHA-256 фактически полученных байтов, проверяет их текстовый формат без распаковки и передаёт их обязательному сканеру. Извлечение фрагментов допускается только при CLEAN. Markdown и содержащиеся в нём инструкции обрабатываются как текст.

Фрагменты сохраняют диапазоны кодовых точек в исходном тексте, порядок и SHA-256. Результат несёт версии парсера и chunker, а также применённый предел размера фрагмента. OTel span и счётчик содержат фиксированный результат попытки; тексты и диагностика сканера в span не попадают.

### Продолжение работы — лексическая публикация

Draft-ревизия `e4aa59c2b9f1` от `95ce548ce5b0` создаёт `sources.source_fragments` с generated `tsvector`, GIN, составным внешним ключом на точное извлечение и FORCE RLS. Запись фрагментов, переход ExtractionRecord и запись аудита проходят в одной транзакции. При сбое savepoint откатывает поколение целиком. Повтор того же извлечения возвращает прежний идентификатор. Смена parser/chunker даёт новое поколение. Полный hash, размер и непрерывность фрагментов перепроверяются перед записью. Верхний предел 511 кодовых точек выводится из [ограничений PostgreSQL FTS](https://www.postgresql.org/docs/16/textsearch-limitations.html). Рабочий предел задаётся конфигурацией.

Ревизия подготовлена в ветке G04 по поручению владельца. Тесты PostgreSQL 16.14 прошли в отдельном loopback-кластере с исходным provisioning ролей, штатным Alembic и реальной ролью `ai_res_api`. Финальный локальный набор S27/S28 и проверки S06/audit — 29 passed, 1 deselected (известный отказ пула S28, проверен отдельно). `make pre-push-fast` — exit 0, 2031 passed. Schema-drift suite — 2 passed, 1 failed на сравнении новой миграции с общим snapshot. Сравнение точного snapshot остаётся обязательным. Подтверждены upgrade с пустой схемы и с 0055, tenant default-deny, конкурентный retry, смена парсера, поздняя вставка, откат при сбое индекса/аудита и сохранение последней успешной версии. Синтетический маркер отсутствует в диагностике драйвера и серверном журнале. [Review persistence](../reviews/S27_lexical_persistence_REVIEW.md).

Новый код в `backend/src/ai_res/modules/sources/lexical_index.py` и миграции `0056_s27_lexical_source_fragments.py`, проверка в `backend/tests/integration/postgres/test_source_lexical_index.py`. Перед объединением нужно согласовать родителя ветки миграций после G03 и обновить общий schema snapshot. Общий Docker, CI и применение миграции в общей БД ждут координации. Рабочий контракт S27 использован для внутреннего поиска S28. Для активации остаются живые MinIO/сканер, авторизация producer, канонический ingest event/audit/outbox и целевые OD-19/G-107. OD-01 сохраняется.

### Внутренний путь от SourceVersion до индекса

`LexicalIngestion` проверяет допуск точной пары Operation и SourceVersion и номер попытки, затем разрешает неизменяемые метаданные оригинала в транзакции проекта. GET, проверка SHA-256 и сканирование выполняются после закрытия этой транзакции. Перед публикацией текущий допуск повторно проверяется в транзакции, которая атомарно сохраняет индекс и аудит. Отзыв допуска во время сканирования блокирует коммит.

При повторе текущий допуск и активность Source проверяются до поиска завершённого поколения. Ключ повтора включает версию источника, парсер, профиль фрагментации и попытку. Уже опубликованное поколение возвращается при недоступном хранилище или сканере. Повтор по другому профилю проходит полную подготовку. Проверенная старая версия индексируется по точной ссылке и сохраняет текущий указатель Source.

Для будущего штатного вызова требуется внедрённый Backend-адаптер допуска, который проверяет назначение и состояние Operation, связывает попытку и профиль с выдачей полномочий, сериализует отзыв в транзакции записи и позволяет сверить результат Operation с поколением. Нынешняя дедупликация действует для индекса SourceVersion. Проверки используют подстановки допуска, хранилища и сканера. Новых миграций, публичных контрактов, producer или назначения Temporal в этом срезе нет.

#### Проверки внутреннего пути

База совпала с удалённым `origin/main` непосредственно перед срезом. Darwin 25.6.0 arm64, Python 3.13.5, pytest 9.2.0, PostgreSQL 16.14. Сборка новых тестов до кода завершилась exit 2 с отсутствующим модулем. Сценарий потерянного ответа при недоступном сканере до исправления дал exit 1 и 1 failure, затем вошёл в итоговый зелёный прогон.

| Проверка | Команда | Результат |
|---|---|---|
| Статика | `make backend-check` | Exit 0, Ruff PASS, mypy 296 файлов, 15 import contracts kept |
| Целевые unit и архитектура, из `backend/` | `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/unit/test_source_ingestion.py tests/unit/test_source_original_store.py tests/unit/test_presign.py tests/unit/test_lexical_retrieval_eval.py tests/unit/test_retrieval_context_manifest.py tests/architecture` | Exit 0, 73 passed, 0 failed, 0 skipped |
| Изолированный PostgreSQL, из `backend/` | `PYTHONPATH="$stage_dir" .venv/bin/python -B -m pytest -p g04_native -p no:cacheprovider -q tests/integration/postgres/test_source_lexical_index.py tests/integration/postgres/test_source_lexical_retrieval.py tests/integration/postgres/test_retrieval_context_builder.py` | Exit 0, 46 passed, 0 failed, 0 skipped |

Временный локальный pytest-адаптер `g04_native` заменяет provision target штатной фикстуры `pg` на выделенный PostgreSQL 16.14 с отдельными каталогом и loopback-портом. Роли, Alembic и SQL тестов штатные. Подтверждены отказ при подмене project, SourceVersion, Operation и попытки до ввода-вывода, отсутствие открытой транзакции во время GET/scan, запрет публикации после отзыва, сохранение предыдущего поколения при сбое, отказ при архивировании и успешный повтор при недоступном сканере, точный профиль и общий PostgreSQL регресс S27/S28. Живые MinIO, сканер, штатный Docker, `make pre-pr` и Linux CI остаются задачей приёмки.

Planner проверил точную привязку к upload completion, допустимость повторного использования ранней версии и границы OD-19/G-107. Применены ECC `tdd-workflow`, `python-testing`, `python-patterns` и `verification-loop`. Независимое code и security review подтвердили исправление MEDIUM по replay. [Протокол review](../reviews/S27_lexical_ingestion_REVIEW.md).

## 2. Нормативная база и проверка Registry

DOC-010 v1.3 §§4–6, DOC-075 v1.1 §4, DOC-077 v1.0 §§2–3, 6–7, DOC-005 v1.9 §§7.2–7.3, DOC-041 v1.22/v1.22.1, DOC-024 v1.2. Использована canonical редакция DOC-068 v1.7 с ветки `origin/main`. В секции 2 Registry найдено 78 записей с существующими путями. Зависимости S12/S15 — DONE. Scope и порядок зафиксированы в [паспорте G04](../groups/G04_WORK.md).

## 3. Изменённые файлы

| Файл | Изменение |
|---|---|
| `backend/src/ai_res/modules/sources/ingestion.py` | Проверка оригинала, сканирование и подготовка версионированных фрагментов |
| `backend/src/ai_res/modules/sources/object_store.py` | Ограниченное потоковое чтение оригинала |
| `backend/src/ai_res/modules/sources/presign.py` | S3 GET с SigV4 в заголовке, общая функция вычисления подписи |
| `backend/src/ai_res/application/lexical_ingestion.py`, `backend/src/ai_res/modules/sources/lexical_index.py` | Внутренний допуск, транзакционная публикация и поиск завершённого поколения |
| `backend/tests/integration/postgres/test_source_lexical_index.py` | Точная версия, отзыв допуска, отказ сканера, проверка закрытия транзакции до I/O и replay |
| `backend/tests/unit/test_source_ingestion.py` | Валидация, locator/hash, отказ сканера, проверка trace |
| `backend/tests/unit/test_source_original_store.py` | Границы и deadline потока, no redirect, отсутствие подписанных параметров в URL |
| `backend/tests/unit/test_presign.py` | Эталон AWS для подписи GET в заголовке |
| `docs/implementation/groups/G04_WORK.md`, этот отчёт, [отчёт review](../reviews/S27_initial_source_preparation_REVIEW.md) | Scope, зависимости, ограничения и evidence |

## 4. API, контракты и события

Изменения ограничены внутренними функциями Backend. Существующий `completeUpload` по-прежнему создаёт Operation без команды Temporal Start. Активация для `SOURCE_INGESTION` требует целевого допуска OD-19/G-107. Действующий G-107 относится к `MANAGER_MESSAGE` и `PLAN_EXECUTION`. OD-01 сохраняет запрет на реальные embeddings. Изменений публичных API, runtime-контрактов и event wire нет.

## 5. Миграции и совместимость

Проверенная база имеет Alembic head `95ce548ce5b0` (0055). Из этого же участка графа G03 продолжает собственную цепочку. Согласованный будущий переход должен сохранить один head и неизменяемость доставленных ревизий.

Для FTS требуется добавить scoped `sources.source_fragments` с точной связью с `knowledge.extraction_records`, локатором, hash и `tsvector`/GIN. Успешная запись поколения и фрагментов должна быть атомарной. `sources.current_version_id` уже указывает на последнюю полученную версию; индекс должен выбирать успешное поколение отдельно, сохраняя прежнее при сбое. Retrieval обязан проверить ACL родительского Source до оценки релевантности. В первом срезе подготовка не меняла БД. Draft-ревизию, добавленную во втором срезе, применяли только к одноразовому PostgreSQL. Общий snapshot и данные общего стека сохраняются до согласования.

## 6. Решения реализации

Первый WORKING профиль ограничен UTF-8 TXT и Markdown. Лимиты байтов, длины фрагмента и времени сканирования обязательны в конфигурации вызывающей стороны. При подключении реального сканера нужны проверенные пределы распаковки и глубины. Номер ADR и запись в общем ADL ожидают распределения общих файлов. Для подписи использован [опубликованный AWS вектор SigV4](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sig-v4-header-based-auth.html#signature-calculations-examples).

## 7. Расхождения и NCP

Дизайна BASELINED срез не меняет. G-115/G-120 требуют evidence живого MinIO и отдельной проверки идентичности версии объекта. Повторная сверка скачанных байтов защищает обработку от подмены между HEAD и GET. G-116 сохраняется до целевой приёмки orchestration. Проверка структуры промптов выявила 14 замечаний, все к существующему `SLICE-01_requirements_experiment.md`. Файлы промптов в diff S27 не входят.

## 8. ECC

Отдельный read-only planner проверил DAG, canonical место SourceFragment, существующие таблицы, роль ACL и границы G-107. Инструкции `python-testing`, `tdd-workflow` и `verification-loop` применены к RED/GREEN тестам и последовательности проверок. Отдельные blind-first code/Python/RAG/test и security/silent-failure reviewers проверили локальный срез. Профильное database-review относится к будущей миграции. Нативные Claude slash-команды и hooks не запускались.

## 9. Проверки

Проверенная база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` и рабочий diff S27. Darwin 25.6.0 arm64, Python 3.13.5, pytest 9.2.0, httpx 0.28.1. Зависимости восстановлены в отдельном worktree командой `uv sync --locked --offline`.

| Gate | Команда | Результат |
|---|---|---|
| G1–G2 | `make pre-push-fast` | Exit 0. Ruff PASS, mypy 286 файлов без ошибок, import-linter 15 kept/0 broken. Pytest 2027 passed, 0 failed, 0 skipped и 3 OTel deprecation warnings. |
| G2/G5 | `backend/.venv/bin/python -B -m pytest -c backend/pyproject.toml -p no:cacheprovider -q backend/tests/unit/test_source_ingestion.py backend/tests/unit/test_source_original_store.py backend/tests/unit/test_presign.py backend/tests/unit/test_s12_review_units.py` | Exit 0, 72 passed, 0 failed, 0 skipped. |
| G5 | `python3 -B infra/scripts/scan_secrets.py` | Exit 0, 0 findings |
| G8 | `python3 -B docs/implementation/tools/check_prompts.py` | Exit 1, 41 промпт проверен, 14 замечаний к существующему SLICE-01 |
| G8 | `git diff --check` | Exit 0 |
| G3/G6 | PostgreSQL, MinIO, миграции и schema drift | Ожидают миграции и согласованной среды |
| G4 | Проверка новых API/event контрактов | Поверхность не менялась |
| G7/G9 | Review среза и evidence | См. §§10–14 |

Первоначальные RED для extraction и GET воспроизведены точечными pytest-командами (exit 2, отсутствовали новые интерфейсы). Первый зелёный `make pre-push-fast` дал 2018 passed и 3 предупреждения OTel. Отдельный тест позднего CLEAN сначала дал exit 1 и 1 failure, затем вошёл в итоговый зелёный прогон.

## 10. Проверенные security cases

Смена и усечение объекта, превышение лимита до загрузки и во время неё, ответ с неожиданным Content-Encoding, перенаправление S3, повреждённый или архивный текстовый объект, заражение по вердикту в unit test, недоступность и timeout сканера, отсутствие диагностики сканера в экспортируемом span. Тестовые подстановки ограничены pytest. Реальная антивирусная проверка, ACL/RLS, immutable version pinning, Temporal и безопасность интегрированного конвейера подлежат отдельной проверке.

## 11. Независимое review

Blind-first code и security review первой дельты. CRITICAL/HIGH не обнаружены. Замечания касались порядка проверки типа и сканирования, дедлайна и редактирования диагностики. В исправлении формату предшествует ограничение исходного размера и контрольная сумма; фактический тип проверяется до сканирования. Вызов сканера ограничен конфигурацией, коды отказов стабильны. Включены тесты этих случаев. На ревью остаточного случая подтверждено, что просроченный CLEAN отклоняется даже при перехвате отмены сканером. Итоговый вердикт среза APPROVE, замечания закрыты. [Отчёт review](../reviews/S27_initial_source_preparation_REVIEW.md).

## 12. Ограничения

Общий Docker, `make pre-pr` и Linux CI не запускались. Внутренние тесты публикации FTS приведены в дополнении к §1. Производственный сценарий от MinIO и сканера до завершения Operation ещё ожидает приёмки. Для штатного SOURCE_INGESTION нужны точная авторизация, scanner runtime, миграции, audit/outbox, наблюдаемость полного конвейера и специальная сверка OD-19/G-107.

## 13. Документы и статусы

Обновлены паспорт, отчёт S27 и протокол независимого review. Общие STATUS, HANDOFF, ADL, ECC, gaps, contract/requirements traceability и индекс промптов ожидают согласованной очереди записи. Общий статус группы IN_PROGRESS.

## 14. DoD

Точечная подготовка текста, безопасное чтение и проверки этой части выполнены. Постоянное хранилище, проверка источников на живом runtime, S27 integration/security cases, общий review и delivery gates остаются открытыми. S27 целиком имеет статус IN_PROGRESS.

## 15. Продолжение

Согласовать Alembic head, snapshot и владельцев общих файлов с G03, проверить объединённую миграцию и полный сценарий в согласованном окне. При готовом внутреннем контракте S27 переходить к S28 и S29 с сохранением ограничений OD-01, OD-19 и G-107.
