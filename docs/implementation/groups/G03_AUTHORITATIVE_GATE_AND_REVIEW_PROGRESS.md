# G03 — авторитетный Gate и назначенный review: текущий checkpoint

Дата: 2026-11-27. Остановка по просьбе владельца после завершения текущего пункта. **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Ветка `feat/g03-worker-execution`, проверенная база
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`; текущий G03 diff сохраняется локальным WIP-коммитом.
Фактический SHA checkpoint восстанавливать через `git log -1`; self-referential hash в документ не записывается.
Исходные 341 изменённый/untracked файл сохранены в
`/private/tmp/g03-codex-resume-igyxou_i/initial.diff` и `initial-files.json`.
Другого писателя ветки нет по ответу владельца. Canonical scope NCP-30A и NCP-31A явно утверждён в этой сессии.

## Реализация

ADR-277–283: model lifecycle read fence0119; acceptance mapping и expected output;
registered completeness0120; configured runtime source; immutable обязательство QA0121;
отдельные QA Run/Review и grant/budget; Requirement-only evidence content; DOC091
controller0122, routes, typed client и Manager reasoning через LLMGatewayPort/LangGraph.
Gate/first start/derived QA и Backend consumers подключены к доверенной программной
композиции `PlanWorkerExecutionHost` и lifespan фактического Worker listener. Host
разделяет PRIMARY/QA по immutable domain lineage, использует один каталог output
contracts и одну подписанную authority, удерживает QA scanner и result consumer.
QA BLOCKED переоценивается явно; техническая ошибка восстанавливается без нового
grant/Run/бюджета. Native review Activity и NCP-31 receipt recovery реализованы:
потеря ответа после commit Result не запускает повторный Worker/model call.
Task/DAG/Operation completion этим consumer не выполняется.

Публичный API в этом продолжении не меняется. Новый внутренний DOC091 зеркален
canonical, действуют no-store, ar2 assignment/action/path/body/nonce/Workflow bindings.
Миграции 0119–0124 additive, старые revisions не переписывались. 0124 исправляет
только проверку точного QA envelope: ненулевой immutable runtimeProfileVersion
должен совпасть, NULL сохраняет прежнюю JSON-форму. Grants, invoker и search_path
сохранены. Schema snapshot пересоздан, diff рассмотрен, обычный drift gate прошёл.
Upgrade 0118/0122→0123 проверен отдельно; полный migration suite всей группы ещё открыт. Human approval, release,
production data и provider permissions не расширены; платных вызовов не было.

## Целевые проверки на этом diff

Команды использовали установленные `backend/.venv/bin/python -B -m pytest -q`
с перечисленными файлами; PostgreSQL — изолированные Testcontainers на закреплённом
PostgreSQL16.15-bookworm, не общий relay. Exit0 для строк ниже. Это отдельные
частично пересекающиеся прогоны; counts не суммировать как один общий результат.

| Scope | Результат | Журнал |
|---|---|---|
| Model lifecycle и связанные PG |71passed|`/private/tmp/g03-codex-resume-igyxou_i/model-targeted.log`|
| COMPLETENESS с исправлением version/root binding |24passed|`/private/tmp/g03-codex-resume-igyxou_i/completeness-binding-green.log`|
| RISK Gate и verification plan incl same QA definition |12passed|`/private/tmp/g03-codex-resume-igyxou_i/risk-gate-green.log`|
| Runtime configured source |24passed|direct exec session22650, exit0,22.93s|
| QA producer preparation |8passed|`/private/tmp/g03-qa-producer-green.log`|
| QA authority grant/budget |12passed|direct exec session57618, exit0,22.62s|
| Derived signed Manager recheck |8passed|`/private/tmp/g03-codex-resume-igyxou_i/derived-readiness-postgres.log`|
| OUTPUT/sources/direct QA targeted PG |24passed|`/private/tmp/g03-codex-resume-igyxou_i/gate-sources-postgres.log`|
| Manager review incl exact QA receipt read/deny opinion |18passed|`/private/tmp/g03-codex-resume-igyxou_i/qa-review-receipt-green.log`|
| DOC091 contract negative cases |13passed|`/private/tmp/g03-codex-resume-igyxou_i/review-contracts.log`|
| DOC091 route binding |2passed|`/private/tmp/g03-codex-resume-igyxou_i/review-routes-green.log`|
| Client/reasoning/Activity/import regressions |129passed|`/private/tmp/g03-manager-review-unit-final.log`|
| Fresh Gate source/runtime changes |3passed|`/private/tmp/g03-codex-resume-igyxou_i/start-facts.log`|
| QA Gate own READY/BLOCKED |2passed|`/private/tmp/g03-codex-resume-igyxou_i/qa-gate.log`|
| Content delivery/prompt/ledger affected PG |66passed|`/private/tmp/g03-qa-content-postgres-final.log`|
| Content prompt/runtime unit |41passed|`/private/tmp/g03-qa-content-runtime-final.log`|
| Receipt + post-submit / Manager decision consumer |45passed|`/private/tmp/g03-result-receipt-consumer-final.log`|
| Worker receipt actual HTTP replay |1passed,20deselected|`/private/tmp/g03-manager-result-receipt-worker-http.log`|
| NCP31 client/recovery unit |88passed|`/private/tmp/g03-manager-result-recovery-unit-final.log`|
| NCP31 actual Temporal/replay |8passed|`/private/tmp/g03-manager-result-recovery-temporal.log`|
| NCP31 native Go / locks / binary build |exit0|`/private/tmp/g03-manager-result-recovery-native-green.log`|
| Owned QA execution / retry / content first entry |12passed|`/private/tmp/g03-qa-execution-final.log`|
| Actual Worker listener lifespan/shared ar2/final start |3passed,18.11s|`/private/tmp/g03-worker-host-green.log`|
| Go native review / pinned modules |exit0, package0.113s|`/private/tmp/g03-manager-review-native-build.log`|
| Real Temporal review + legacy replay |11passed|`/private/tmp/g03-manager-review-temporal-final.log`|
| Review waits beyond Activity budget |7Temporal /8unit passed|`/private/tmp/g03-manager-review-pending-budget-temporal.log`, `...-green.log`|
| Current contract gates NCP31 |81passed +validators exit0|`/private/tmp/g03-codex-resume-igyxou_i/contracts-ncp31.log`|
| Authority upgrade0118/0122→0123 |2passed|`/private/tmp/g03-codex-resume-igyxou_i/authority-migrations.log`|

Последующий `/private/tmp/g03-codex-resume-igyxou_i/start-facts-final.log`: exit0,
8passed28.30s, включая protected first-entry с synthetic DB issuance, гонки
Rules/QA definition/отдельной QA model и отказ без transactional source. NCP-31 receipt recovery и owned QA execution lifecycle завершены в текущем scope.
Финальный `make -j1 pre-push-fast`: exit0, Ruff PASS, mypy 426 source files,
import-linter PASS, 2353 passed / 3 deprecation warnings / 0 skipped.
`checkpoint-gate-regression.log`: 59 passed, exit0 (producer/risk/acceptance/start/QA gate/completeness).
`schema-drift-0124.log`: 3 passed, exit0. `checkpoint-secrets.log`: 0 findings, exit0.
Полный актуальный pre-pr/Linux CI и supply-chain jobs не выполнены.
Ни синтетический механизм QA, ни synthetic native receipt не доказывают живой native
Temporal/provider runtime. Предыдущие результаты ADR-276 не относятся к этому diff.

## Независимое review и ECC

Согласно AGENTS§7 применены инструкции ECC code/backend/database/security/tdd/LLM
как явно прочитанные checklist и отдельные bounded агентские задания. Исполнители:
`gate_sources_plan` — acceptance/runtime/canonical/content и позднее QA authority;
`completeness_source` — completeness/risk/QA producer, позднее client/reasoner/native;
`model_fence_review` — ранний model review и позднее controller/content integration.
Авторство не считается независимым review. Root интегрирует общие файлы.

Независимые находки: HIGH API FOR SHARE privilege исправлен0119; MEDIUM OUTPUT без
expected_output исправлен; MEDIUM Unicode secret scan и byte-bound inputHash overhead
controller исправлены; MEDIUM RISK deterministic refusal без сохранения Gate исправлен;
излишний запрет той же QA definition исправлен. Exact terminal receipt и collision409
проверены PostgreSQL. MEDIUM Rules/RISK между source UoW и final start исправлен
транзакционным callback; race tests прошли. MEDIUM QA receipt→DOC091404→Workflow failure
исправлен точным read-after-findings/deny opinion,18PG прошли. Отдельно найден
MEDIUM pending-review stall после15мин: unpaid polling исправлен и проверен
7Temporal/8unit. Потеря Temporal receipt после commit Result потребовала NCP-31A,
владелец утвердил новую узкую action; canonical091v1.1/068v1.14/Registry/manifestv1.18
готовы,0123 только расширяет allowlist новых назначений. Version↔object mismatch
COMPLETENESS воспроизведён RED и исправлен tenant query;24PG прошли. Host catalog mismatch воспроизведён RED и исправлен требованием одного catalog;
3PG listener lifecycle/shared ar2/final start прошли. Полный общий
G7 review не завершён, финальное security review новых авторских модулей потребуется.

Serena/Context7 отсутствуют в effective tool catalogue; компенсация rg/локальное
чтение, внешней передачи проектных данных не было. Не утверждать, что MCP был вызван.

## Точная финальная проверка checkpoint

Из корня репозитория:

```sh
UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast
infra/.venv/bin/python -B infra/scripts/scan_secrets.py
git diff --cached --check -- . ":!docs/architecture/*.md"
```

Из `backend/` установленным venv, без синхронизации зависимостей:

```sh
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_plan_primary_producer.py tests/integration/postgres/test_plan_primary_risk.py tests/integration/postgres/test_plan_primary_acceptance.py tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_plan_qa_gate.py tests/integration/postgres/test_plan_completeness.py
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_schema_drift.py
.venv/bin/python -B -m pytest -q tests/integration/postgres/test_worker_execution_host.py -x
```

Среда — macOS, Python 3.13, существующие lock/venv; PostgreSQL 16.15-bookworm
в изолированных Testcontainers. Полные локальные журналы final fast, regression,
schema drift и secrets — `/private/tmp/g03-codex-resume-igyxou_i/checkpoint-fast.log`,
`checkpoint-gate-regression.log`, `schema-drift-0124.log`, `checkpoint-secrets.log`.
Временные журналы не гарантированы следующей сессии: существенные counts и ограничения
сохранены здесь. Первая попытка fast/drift была отклонена sandbox (uv cache/Docker);
разрешённые повторные запуски прошли. Snapshot generation дала 1 skipped как предусмотрено
режимом генерации; PASS — только последующий обычный drift run 3 passed.

Текущий checkpoint включает накопленный G03 diff, поскольку новые модули зависят
от ранее незакоммиченных G03 migrations/runtime/contracts. Настройки инструментов
`.serena/project.yml`, `AGENTS.md`, `opencode.jsonc`, `tooling/CONTEXT7.md`,
`tooling/README.md`, `tooling/SERENA.md` и отдельные прежние обновления image digest
`backend/Dockerfile`, `infra/images/minio/Dockerfile`, `infra/temporal_auth_poc/Dockerfile.candidate` оставлены вне коммита.
Ни одна из этих пользовательских правок не сброшена.

Отпечаток проверенного изменённого source subset (313 файлов backend/contracts/native,
исключая отдельные прежние Dockerfile digest updates):
`e354dfbaf4edfbfe75778457f3077404e339236268a586bc7ebe0f2a18e51b65`.
Это SHA-256 JSON manifest `{path, sha256}` с сортировкой paths/keys и compact separators;
manifest сохранён в `/private/tmp/g03-codex-resume-igyxou_i/checkpoint-source-files.json`.
Host final scoped Ruff/mypy двух production файлов PASS, independent bounded review
после catalog fix без оставшихся C/H/M; ASGI transport проверяет HTTP/ar2 и lifespan,
а не новый network TLS/native Temporal contour.

Проверка staged diff обнаружила лишнюю пустую строку EOF в review DTO; исправлена
без изменения поведения. Оставшиеся 33 whitespace сообщения относятся только
к intentional Markdown hard breaks (ровно два пробела в metadata canonical MD).
Нормативные файлы/manifest ради форматирования не менялись. Scoped staged check
для остальных файлов PASS; все 33 исключения проверены отдельно как Markdown breaks.
В локальный checkpoint включены 399 файлов накопленной G03 работы.

## Остановка и следующий безопасный шаг

Владелец попросил завершить текущий пункт, сохранить изменения и закончить сегодня.
Локальный WIP checkpoint не является VERIFIED, доставкой группы или release.
Push/PR/merge и полный pre-pr сегодня не выполнялись; общий G7 и Linux CI ещё нужны.
Реализация остановлена до новой команды владельца. Состав G03 S22–S25 сохраняется,
формально DONE/VERIFIED — 0 из 4 этапов; код и отдельные проверки есть у всех четырёх.

После новой команды продолжать оставшиеся обязанности в границах G03:

- NCP-32 **PROPOSED**, без approval не реализовывать: точное чтение входа readiness
  и разрешение eventId coordination в назначенные refs. NCP-30A/NCP-31A уже утверждены.
- Credentialless private model-call bridge для реального Worker/Manager LLMGatewayPort:
  удалённый adapter и purpose-bound Manager budget authority ещё отсутствуют; это
  требует конкретного согласованного контракта. Новых оплачиваемых вызовов не разрешено.
- S24: реальный Manager coordination handler/reasoning и derived Gate/runtime pipeline.
- Task/DAG/Operation completion по DOC-002 §27.1: Run COMPLETED недостаточно для
  Task COMPLETED. Дизайн обсуждён, но `plan_completion.py`, task.completed и новые
  миграции не реализованы. `reconcile_effects` пока возвращает PLAN_MATERIALIZED.
- Затем общие применимые G1–G9, независимое review всего diff, полный pre-pr,
  migration/security/supply-chain gates, Linux CI точного итогового SHA и доставка.

Подробное bounded review: [G03 checkpoint reviews](../reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md).
