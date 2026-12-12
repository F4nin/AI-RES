# S28 — Retrieval и Context Builder

**Дата:** 2026-12-03 · **Промпт:** [S28](prompts/S28_retrieval_api_context_builder.md) · **Статус:** IN_PROGRESS · **IMPLEMENTATION NOT VERIFIED**

## 1. Реализованный срез

Лексический поиск по одному точному Source для аутентифицированного пользователя. Маршрут Browser API зарегистрирован в основной фабрике приложения после подтверждения владельца. Текущая сессия, роль в проекте и доступ к Source проверяются до поиска. SQL ограничен подтверждённым проектом, источником и последним успешным поколением. Фрагменты несут ID точной версии и поколения, границы в оригинале, SHA-256, parser/index profile, score, признак устаревания и версию политики. Текст явно маркирован как `UNTRUSTED_SOURCE`. Удалённые модели и cache не используются. Синтетический evaluation считает Precision@k, Recall@k, MRR, nDCG, точность цитаты и stale rate. Утечка за пределы ожидаемых источников нарушает тест при любом cutoff.

## 2. Нормативная база

DOC-077 v1.0 §§4, 5, 8, DOC-010 v1.3, DOC-020 v1.2 SEC-002, DOC-006 v1.10, ADR-038. Срез использует внутренний FTS-контракт [S27](S27_knowledge_ingestion_indexing_REPORT.md) и действующую политику S07. S19 DONE. В доступной версии OpenAPI retrieval требует отдельного WORKING overlay до публичного handler.

## 3. Изменённые файлы

- `backend/src/ai_res/modules/sources/lexical_retrieval.py` — авторизация, выбор поколения и запрос FTS.
- `backend/src/ai_res/policy/engine.py`, `backend/src/ai_res/policy/enforcer.py` — проверка и аудит на соединении авторизованной транзакции чтения.
- `backend/src/ai_res/api/lexical_search_api.py`, `backend/src/ai_res/api/app.py` — Browser API с ограниченной JSON body, browser guards и no-store.
- `contracts/openapi/extensions/lexical_retrieval.yaml`, `contracts/tests/test_lexical_retrieval_overlay.py` — WORKING контракт, валидация provenance и входов.
- `backend/tests/integration/postgres/test_source_lexical_retrieval.py` — поведение с настоящими сессиями, Policy Engine и PostgreSQL.
- `backend/testkit/ai_res_testkit/retrieval_eval.py`, `backend/tests/unit/test_lexical_retrieval_eval.py` — синтетическая оценка.

## 4. API и контракты

Additive WORKING overlay для `POST /api/v1/projects/{projectId}/sources/{sourceId}/lexical-search`. Query и limit передаются в JSON body. Проверяются browser session, CSRF и Origin/Referer. Возвращается один ограниченный набор с точным provenance и `Cache-Control: no-store`. Аудит доступа остаётся в БД. Сборка ContextPackage из результатов ждёт отдельного шага. Canonical и compatibility baseline не переопределены.

## 5. Миграции

Миграция лексического индекса относится к S27. S28 читает данные внутреннего индекса и не создаёт ContextPackage.

## 6. Решения реализации

Первый запрос ограничен одним подтверждённым Source. Смена индекса не перезаписывает результат старого поколения. Точный query и фрагменты исключены из span и metric labels. Лимиты запроса и числа ответов передаются конфигурацией. Регистрация решений в общем ADL ждёт координации.

## 7. Расхождения

Внутренний поиск проверяет полномочия по имеющимся role grants и точному Source. Прежний интерфейс Policy Engine способен брать второе соединение из общего пула под блокировками первой транзакции. Регрессия на пуле из одного соединения воспроизвела 503. После продолжения по поручению владельца проверка использует текущую транзакцию с проверкой GUC scope. Deny фиксируется в аудите до возврата 404. Тест с одним соединением проходит.

## 8. ECC

Read-only planner сопоставил S28 с контрактами, S19 и ACL. Применён `eval-harness` для локальных детерминированных synthetic fixtures без новых порогов. Read-only code и security review проверили SQL scope, порядок допуска, provenance и отказ пула. Повторное blind-first review закрыло насыщение пула, проверку UTF-8 и различие статусов при сбое source.read. Browser API и WORKING контракт проверены профильными ревьюерами. Нативные Claude-команды не запускались.

## 9. Проверки

Рабочий diff ветки `feat/g04-knowledge` на `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Проверки PostgreSQL 16.14 проходят на отдельном loopback-кластере со штатными ролями и Alembic. См. итоговый протокол проверок ниже. Исторический RED на пуле из одного соединения — 1 failed, exit 1 до исправления. Исторический schema-drift suite — 2 passed, 1 failed на точном сравнении с общим snapshot. Обновление общего snapshot ждёт координации с G03.

## 10. Проверенные security cases

Чужой проект и tenant, одинаковый ответ для неизвестного/чужого UUID, отказ точного Source до индекса, отзыв membership и сессии, отказ при недоступности политики, лимиты входа, отсутствие текста и запроса в OTel span. Browser подтверждает отказ для отсутствия сессии, CSRF, чужого Origin и некорректного Referer. Результат ограничен контрактом и содержит `Cache-Control: no-store`. Содержимое с инструкцией остаётся текстом источника.

## 11. Независимое review

Blind-first независимые code и security reviewers подтвердили порядок ACL/FTS, точную привязку и маркировку. Замечание по Unicode исправлено проверкой UTF-8 до SQL. Замечания MEDIUM по пулу и по отличающимся статусам при отказе политики закрыты. Browser review проверил запрос и ответ, закрыты замечания LOW к Origin и JSON integer. [Отчёт review](../reviews/S28_initial_lexical_retrieval_REVIEW.md).

## 12. Ограничения

OD-01 сохраняет запрет на реальные embeddings. Нужны полный Context Builder и общая проверка. Docker и Linux CI не запускались. Browser API проверен локально через основную фабрику приложения и реальную роль PostgreSQL.

## 13. Документы

Паспорт G04, этот отчёт и согласованная запись в CONTRACT_TRACEABILITY_MAP. Общие STATUS, HANDOFF, ADL и остальная traceability ожидают координации.

## 14. DoD

Лексический Browser срез проверен на отдельном PostgreSQL. Очерёдность общего runtime review, интеграция Context Builder, eval качества и полнота S28 остаются открытыми.

## 15. Продолжение

Реализовать полный Context Builder с привязкой фрагментов, стратегии и ACL к immutable ContextPackageVersion. Согласовать связанные общие контракты и файлы, затем выполнить общую приёмку.

## Итоговый протокол Browser API

База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` с локальным diff G04. Darwin arm64, Python 3.13.5, pytest 9.2.0, PostgreSQL 16.14. Native-проверки выполнены через временный pytest fixture, который использовал штатные provisioning SQL/Alembic и реальную API-роль в отдельном loopback-кластере. Общий Docker сохранён за G03.

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0. Ruff и mypy PASS, 291 файл. Import-linter 15 kept. Pytest 2031 passed, 0 failed/skipped, 3 прежних предупреждения OTel. |
| `make contracts-check`, `make contracts-test` | Exit 0, все 6 gates PASS, 54 теста passed, 0 failed/skipped. |
| Native `pytest -q tests/integration/postgres/test_source_lexical_retrieval.py` | Финальный handler и последние исправления. 24 passed, 0 failed/skipped, exit 0. |
| Native `pytest -q` с `test_source_lexical_retrieval.py`, `test_source_lexical_index.py`, `test_policy_engine.py`, `test_context_builder.py` и целевыми S06 dedupe и RLS/grants | Транзакционная политика и S27/S28 до последних правок обвязки Browser API. 240 passed, 0 failed/skipped, exit 0. |
| Native `pytest -q tests/integration/postgres/test_read_api.py tests/integration/postgres/test_write_api.py::test_cancel_requires_a_session_csrf_and_a_known_origin` | Проверка соседних Browser routes после регистрации S28. 139 passed, 0 failed/skipped, exit 0. |
| `git diff --check`, `python3 -B infra/scripts/scan_secrets.py` | Exit 0, секрет-скан 0 findings. |

## Context Builder для лексического манифеста v1.1

Владелец согласовал расширение `modules/context/manifest.py`, `repository.py` и `service.py`. Манифест `1.1 / lexical-refs-v1` хранится в существующем `builder_manifest` JSONB. Хэш полного манифеста включает SHA-256 запроса, стратегию FTS, лимит, порядок выбора, точные SourceVersion/generation/fragment, смещения, хэши фрагментов и parser/index profile. При запечатывании `policyVersion` берётся из фактической серверной проверки. Клиентского маршрута создания таких пакетов в срезе нет.

Новая серия пакетов читается внутренним `retrieve_retrieved`. V1.0, его digest, физические version refs и старый loader сохранены. Старый loader и `revalidate` отклоняют v1.1. Пакеты двух форматов не смешиваются в одной серии. В `context_package_items` сохраняется один точный SourceVersion, а ранжированные фрагменты находятся в immutable манифесте. Миграции и новые grants для среза не нужны.

Метаданные фрагментов читаются Sources через scoped порт, который связывает tenant, Source, SourceVersion, generation и fragment и блокирует архивирование исходного Source до завершения транзакции. Текущие project/source ACL и живая сессия проверяются на одной транзакции. Replay возвращает уже сохранённую версию и не ранжирует заново. При отзыве доступа пакет и идемпотентный ответ скрываются. Документ, запрос и ссылки на оригиналы не дублируются в события, логи и аудит. SHA-256 запроса является привязкой к точному вводу и допускает подбор коротких запросов по словарю.

Код дополнительно включает `application/retrieval_context.py`, `modules/context/retrieval_evidence.py`, `modules/sources/fragment_metadata.py` и `platform/source_fragment_metadata.py`. Проверки размещены в `tests/unit/test_retrieval_context_manifest.py` и `tests/integration/postgres/test_retrieval_context_builder.py`. [Повторное независимое review](../reviews/S28_retrieval_context_manifest_REVIEW.md).

| Точечная проверка на базе `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` | Результат |
|---|---|
| `make backend-check` | Exit 0. Ruff PASS, mypy 295 файлов, import-linter 15 kept/0 broken. |
| `cd backend && .venv/bin/python -B -m pytest -p no:cacheprovider -q tests/unit/test_retrieval_context_manifest.py tests/unit/test_context_manifest.py tests/architecture` | 86 passed, 0 failed/skipped. Exit 0. |
| Native PG16.14 и pytest `tests/integration/postgres/test_retrieval_context_builder.py tests/integration/postgres/test_context_builder.py` | 26 passed, 0 failed/skipped. Exit 0. Изолированный PostgreSQL с обычным provisioning, Alembic и API-ролью. |
| Тесты ошибок из review до исправления | 2 failed, 4 deselected, exit 1. После исправления оба вошли в зелёный PostgreSQL прогон. |

Доступный срез охватывает лексический выбор по одному Source и точный повтор. Полная сборка контекста для Manager/Worker, ruleset/model bindings, гибридная ветка OD-01 и цели evaluation остаются отдельным объёмом. Оркестрация `SOURCE_INGESTION` требует OD-19/G-107. Общий Docker, `make pre-pr`, schema snapshot и Linux CI этого среза не выполнялись.
