# AI RES — Стратегия миграций и модель доступа PostgreSQL

**Версия:** 1.19

**Дата:** 03.12.2026

**Статус:** BASELINED design decision для PostgreSQL `ai_res_db`. Production rollout требует исполнения migration runbook, threat review и runtime tests.

**Область:** миграции схем AI RES, роли PostgreSQL, привилегии, RLS, service identity, секреты, аудит и проверка доступа.

## 1. Принятые решения

1. Для доменной БД `ai_res_db` выбирается **Alembic + SQLAlchemy 2.x** как единый migration toolchain MVP. Это соответствует Python-ориентированному Backend/agent stack и позволяет версионировать DDL, data migrations и проверки в одном репозитории.
2. Alembic используется только для AI RES domain database. Миграции Temporal (`temporal_db`), LangGraph checkpoint storage и сторонних компонентов имеют отдельных владельцев и процедуры; Alembic AI RES не изменяет их схемы.
3. Все миграции — immutable, последовательные revision scripts с уникальными revision IDs, parent revision и обязательным review. `alembic revision --autogenerate` допускается только как генератор кандидата; результат всегда вручную проверяется и редактируется.
4. Изменения с несовместимостью выполняются по схеме **expand → backfill/migrate → validate → contract**. Destructive contract migration — отдельный релиз/approval после подтверждения отсутствия старых consumers и успешного backup/restore rehearsal.
5. Применение миграций выполняется отдельной deployment job с отдельной credential и ролью `ai_res_migrator`; API/Manager/Worker не выполняют DDL и не имеют membership в роли владельца схем.
6. Владелец схем/объектов — `ai_res_owner NOLOGIN`. `ai_res_migrator` может временно `SET ROLE ai_res_owner` в миграционной сессии; credential владельца не существует.
7. Runtime доступ предоставляется раздельным LOGIN identities для API, Outbox Dispatcher, Event Consumer, Read-only Operations и Backup. Manager Runtime и Worker Runtime **не получают прямых PostgreSQL credentials**; обращаются к доменным Application Services через внутренние аутентифицированные API/activities.
8. Runtime роли не являются владельцами объектов, не имеют `SUPERUSER`, `CREATEDB`, `CREATEROLE`, `REPLICATION`, `BYPASSRLS`, `TRUNCATE`, `REFERENCES`, `TRIGGER`, `CREATE` в прикладных схемах или права менять политики.
9. `PUBLIC` лишается `CREATE` в `public`; доступ к схемам и таблицам выдаётся явными минимальными GRANT. `search_path` runtime ролей фиксируется на `pg_catalog`; приложение использует schema-qualified names.
10. RLS включается и принудительно применяется (`ENABLE` + `FORCE`) на tenant-scoped таблицах. Политики ограничивают `organization_id` и, где применимо, `project_id` контекстом текущей транзакции. RLS — дополнительный барьер против ошибок запросов, а не замена Policy & Permission Engine.
11. Контекст tenant/project передаётся через transaction-local settings (`set_config(..., true)`) после успешной серверной авторизации. Пул соединений не должен переносить контекст между транзакциями. Отсутствующий/пустой контекст даёт default-deny.
12. Поскольку одна общая runtime DB identity технически может задавать custom GUC, GUC-based RLS **не считается защитой от полностью скомпрометированного API process или произвольного SQL под этой ролью**. Это явно учитывается в threat model. Защита обеспечивается сочетанием API Policy Engine, параметризованных запросов, запрета произвольного SQL из LLM/Worker, узких DB grants, изоляции сетей и RLS как defense-in-depth.
13. RLS policy expressions не вызывают небезопасные `SECURITY DEFINER` функции. Если такая функция когда-либо необходима, отдельный security review обязателен: фиксированный безопасный `search_path`, полностью квалифицированные имена, минимальные права владельца, запрет динамического SQL без строгой валидации.
14. DB credentials выдаются через Secret Management, не хранятся в Git, Compose YAML, образах, prompt, Temporal payload или логах. Ротация поддерживает overlap двух credentials и rollout без простоя.
15. TLS обязателен для сетевых подключений к PostgreSQL вне loopback/private isolated socket; `pg_hba.conf` использует `hostssl` и SCRAM-SHA-256. Доступ по сети ограничен backend network и конкретными service identities.

## 2. Ролевая модель PostgreSQL

PostgreSQL roles не совпадают с бизнес-ролями AI RES (Analyst, Reviewer, Project Admin). Бизнес-доступ остаётся в IAM/Policy Engine. DB roles определяют полномочия процесса.

| Роль | LOGIN | Назначение | Разрешённые полномочия |
|---|---:|---|---|
| `ai_res_owner` | Нет | Владение схемами/объектами | DDL и полный контроль; недоступна приложению |
| `ai_res_migrator` | Да | Deployment migration job | `SET ROLE ai_res_owner`; не используется runtime |
| `ai_res_api` | Да | Backend Application Services | Минимальные SELECT/INSERT/UPDATE по доменным таблицам; без DELETE/DDL/TRUNCATE |
| `ai_res_platform_api` | Да | Внутренний Platform API | Отдельная NOLOGIN-группа без наследования `ai_res_api_group`. Узкие Operation transitions, authorization receipts и три назначенные команды Manager и Plan по дополнениям v1.3–v1.4. |
| `ai_res_worker_platform_api` | При включении Backend-сервиса | Внутренний Worker Platform API | Выделенная NOLOGIN-группа, только точечные EXECUTE по дополнению v1.8. |
| Temporal frontend auth-control | Нет/не создаётся | Проверка серверной выдачи и RPC | Только ограниченный service credential Platform API. Доменный SQL и DB credentials недоступны. |
| `ai_res_outbox_dispatcher` | Да | Доставка Outbox | SELECT/UPDATE только Outbox; SELECT event envelope по необходимости |
| `ai_res_event_consumer` | Да | Обработка событий | SELECT/INSERT/UPDATE только Inbox и необходимые event records; domain aggregate mutation только через API |
| `ai_res_auditor` | Да | Read-only аудит | SELECT на явно разрешённые audit views/tables; без чтения секретных payload |
| `ai_res_backup` | Да | Backup/restore job | Отдельная контролируемая backup privilege profile; не runtime identity |
| `ai_res_manager_runtime` | Нет/не создаётся | Manager process | Нет DB credential; внутренний API |
| `ai_res_worker_runtime` | Нет/не создаётся | Worker process | Нет DB credential; scoped tool/API gateway |

LOGIN role names для конкретного окружения могут иметь suffix (`_dev`, `_stage`, `_prod`) и индивидуальные credentials. Групповые NOLOGIN роли — единый шаблон прав. Пароли не задаются SQL migration; credentials provisioned внешним Secret Manager/оператором.

### 2.1 Ownership и GRANT

- `ai_res_owner` — `NOLOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`.
- `ai_res_migrator` — отдельный LOGIN principal, `NOINHERIT`; deployment явно выполняет `SET ROLE ai_res_owner` после подключения.
- Runtime roles не владеют таблицами и не могут `SET ROLE ai_res_owner`.
- В `public` запрещён `CREATE` для `PUBLIC`; runtime `search_path` — `pg_catalog`.
- Для новых таблиц default privileges закрыты по умолчанию; GRANT добавляются в той же migration revision, что и таблица.
- Не использовать широкие `GRANT ALL ON ALL TABLES` для runtime.
- Не выдавать `pg_read_all_data`, `pg_write_all_data`, `pg_execute_server_program`, `pg_read_server_files` и `pg_write_server_files` runtime identities.

## 3. RLS и tenant isolation

### 3.1. Где включать RLS

RLS + FORCE применяется ко всем доступным через API таблицам, содержащим tenant/project data, включая минимум:

- `operations.operations`;
- `work.tasks`;
- `agents.worker_runs`;
- `execution.readiness_evaluations` и `execution.readiness_check_results`;
- `operations.operation_events` и `agents.worker_run_events` через проверку родительского aggregate;
- другие project-scoped таблицы AI RES, включённые в public/application query surface.

Технические таблицы Outbox/Inbox не открываются API/Frontend. Для них используются отдельные schema/table grants и собственные consumer identities; RLS не заменяет изоляцию доступа к delivery internals.

### 3.2. Transaction context

После проверки пользовательской/сервисной identity и Policy Engine, Application Service начинает транзакцию и устанавливает контекст:

```sql
SELECT set_config('app.organization_id', :organization_id::text, true);
SELECT set_config('app.project_id', :project_id::text, true);
```

Третий аргумент `true` обязателен: значение действует только в текущей транзакции и очищается при её завершении. Контекст устанавливается заново для каждой транзакции/checkout из пула. Нельзя использовать session-level `SET` в pooled connections.

RLS policy использует `NULLIF(current_setting('app.organization_id', true), '')::uuid`; NULL/отсутствующее значение не разрешает строки. Для таблиц с `project_id` проверяется также project context. Для таблиц без project scope — organization scope.

### 3.3. Границы RLS

- RLS не делает скрытые объекты автоматически безопасными в search, RAG, graph traversal, export, cache и event history: каждый путь обязан вызывать Policy Engine и применять ACL до раскрытия метаданных/содержимого.
- RLS не защищает от superuser, `BYPASSRLS` и владельца таблицы, если не включён FORCE. Runtime identities не получают эти свойства.
- Не считать GUC-контекст криптографически доверенным от скомпрометированного процесса с правом произвольного SQL.
- RLS policies должны тестироваться под реальными runtime roles, а не только под owner/superuser.
- Каждая новая tenant-scoped таблица должна иметь RLS policy и negative tests в той же миграции/PR. CI должен выявлять таблицы с `organization_id`/`project_id`, где RLS не включён.

## 4. Alembic migration strategy

### 4.1. Структура репозитория

```text
backend/
  db/
    metadata.py
    session.py
    migrations/
      env.py
      script.py.mako
      versions/
        <revision>_expand_....py
        <revision>_backfill_....py
        <revision>_contract_....py
    migration_checks/
      preflight.sql
      postflight.sql
      rls_coverage.sql
      grants_audit.sql
```

`env.py` подключает только `ai_res_db`, включает `include_schemas=True`, явный allowlist схем AI RES, naming convention для constraints и `compare_type=True`. `compare_server_default` включается осознанно после проверки drift. Схемы `temporal`, `langgraph` и extension/system schemas исключаются из domain migration ownership.

### 4.2. Правила revision

- Один revision — один логически связанный change set; revision ID неизменяем.
- Явные имена PK/FK/UK/CK/IX обязательны.
- Autogenerate не является источником истины: candidate diff вручную проверяется, особенно rename, CHECK, partial/expression indexes, triggers, RLS, grants, policies, partitioning и SQL functions.
- DDL/RLS/GRANT предпочтительно описывать явным SQL в revision (`op.execute`) с тестируемыми pre/postconditions.
- Не использовать `CREATE TABLE IF NOT EXISTS` как механизм миграционной идемпотентности. Alembic revision ledger гарантирует однократное применение; drift должен приводить к fail-fast.
- Revision должна иметь upgrade path; downgrade допускается только для обратимых additive changes. Для irreversible data transformations downgrade явно запрещён и описан forward-fix/restore plan.
- Migration job сериализуется (один migrator на DB); advisory lock может использоваться как дополнительная защита от параллельного запуска.
- Миграции запускаются отдельной job до переключения API на новую версию; API startup не запускает auto-migrate.

### 4.3. Expand → Backfill → Validate → Contract

**Expand:** добавить nullable column/table/index concurrently где возможно; добавить FK/CHECK как `NOT VALID` и затем `VALIDATE CONSTRAINT`; добавить dual-read/dual-write compatibility при необходимости. Старое приложение продолжает работать.

**Backfill:** отдельная resumable job с keyset pagination, ограниченными batch, checkpoint, rate limit, metrics и retry. Не выполнять большой backfill в одной долгой транзакции. Повторный запуск должен быть безопасным.

**Validate:** проверить counts, null/orphan checks, referential integrity, row checksums/sample, application compatibility, query plans, lock duration, RLS/grants. Записать evidence в deployment artifact.

**Contract:** только после подтверждения всех consumers — установить NOT NULL, переключить код на новое поле, удалить legacy path/column/constraint в отдельном релизе. Перед destructive step — backup/PITR readiness, restore test и explicit approval.

### 4.4. PostgreSQL operational rules

- Для больших таблиц индексы создавать `CREATE INDEX CONCURRENTLY` в отдельной Alembic revision с `autocommit_block`; учесть, что команда не выполняется внутри обычного transaction block.
- FK/CHECK на большие существующие таблицы добавлять `NOT VALID`, затем `VALIDATE CONSTRAINT` отдельно.
- Оценивать lock level и duration каждой миграции на production-like dataset; задать `lock_timeout` и `statement_timeout` для deployment migration session.
- Не менять типы/колонки с потенциальным table rewrite без оценки объёма и maintenance window.
- Не удалять старые колонки/таблицы в том же релизе, в котором код перестал их использовать.
- После миграции анализировать `pg_stat_user_tables`, `pg_stat_progress_create_index`, `pg_locks`, bloat/vacuum; `ANALYZE` после массового backfill.
- PITR/pgBackRest и MinIO backup остаются отдельными процессами; миграция не считается rollback-ом данных.

## 5. Legacy mapping Operation для существующих Task

`work.tasks.operation_id` остаётся nullable на Expand. До Contract требуется deterministic mapping:

1. Создать Operation для исторических Task по утверждённой группировке исходного пользовательского/системного запроса; если надёжной группировки нет — создать отдельную legacy-import Operation для каждой Task, не выдумывать общую родительскую команду.
2. Сохранить `legacy_source_type`, `legacy_source_id`, `mapping_method`, `mapping_confidence`, `mapped_at` в migration mapping table/audit evidence.
3. Не создавать фиктивные WorkerRuns задним числом, если исходный run evidence отсутствует.
4. Backfill `operation_id` пакетами, сверить количество Task до/после, orphan count = 0, duplicate mapping = 0.
5. Добавить composite unique/FK `NOT VALID` (если поддерживается выбранным ограничением), validate; затем `SET NOT NULL` отдельной contract revision.
6. Rollback после начала contract — forward-fix или PITR; не удалять созданные Operation/events, если они уже использованы.

## 6. Migration runbook

1. Проверить registry/baseline и совместимость приложения с целевой схемой.
2. Проверить свободное место, replication/backup health, WAL capacity, lock blockers и длительные транзакции.
3. Создать/проверить backup + PITR recovery point; для production изменений — restore rehearsal на отдельной среде.
4. Запустить preflight checks; мигратор получает временный доступ.
5. Выполнить Alembic upgrade одной deployment job; логировать revision, DB identity, start/end, duration и outcome без секретов.
6. Выполнить postflight, RLS coverage, grants audit, schema drift checks.
7. Развернуть совместимую версию приложения; выполнить smoke/integration tests.
8. После окна наблюдения — отдельный contract migration с approval.
9. Сохранить migration evidence и обновить Document Registry/Release Manifest.

При ошибке: остановить deployment; определить, завершилась ли транзакция revision; проверить Alembic version table и фактический schema state. Не выполнять слепой повтор/ручное удаление объектов. Исправить миграцию новой revision либо восстановить PITR по runbook.

## 7. Rotation и lifecycle credentials

- Секреты DB находятся во внешнем Secret Manager или защищённом deployment secret store; не в `.env` tracked files.
- Для ротации создать новый login principal/credential, назначить ту же group role, обновить connection pool, убедиться в успешных health checks, затем отозвать старый credential.
- Не ротировать `ai_res_owner`: он NOLOGIN.
- `ai_res_migrator` включать только на время deployment; после job отключать LOGIN/credential согласно operational policy.
- Утечка runtime credential требует revoke/rotate, завершения активных сессий, расследования и проверки audit logs.
- Connection pool: короткий checkout scope, transaction-local tenant context, `DISCARD ALL`/reset strategy при необходимости; не полагаться на connection reuse для security context.

## 8. Требования и acceptance criteria

| ID | Требование | Проверка |
|---|---|---|
| DBM-001 | Все domain migrations управляются Alembic | Fresh DB upgrade и upgrade from previous revision проходят CI |
| DBM-002 | Temporal/LangGraph schemas не управляются Alembic AI RES | Migration allowlist test |
| DBM-003 | Migration scripts immutable, reviewed, named constraints | CI lint + code review |
| DBM-004 | Несовместимые изменения проходят expand/backfill/validate/contract | Migration plan и compatibility tests |
| DBM-005 | Backfill resumable и bounded | Повторный запуск, interruption/resume test |
| DBM-006 | Runtime identities не имеют DDL/owner/BYPASSRLS | `pg_roles`, `has_table_privilege`, `has_schema_privilege` assertions |
| DBM-007 | Manager/Worker Runtime не имеют DB credentials | Deployment secret inventory + network test |
| DBM-008 | RLS FORCE + default-deny на tenant tables | Tests под runtime login roles, без owner/superuser |
| DBM-009 | Tenant context transaction-local | Pool reuse test: tenant A then B; no context leakage |
| DBM-010 | Отсутствующий context возвращает 0 rows/denies writes | Negative tests |
| DBM-011 | Policy Engine остаётся authoritative для ACL | BOLA/IDOR/search/RAG/export tests |
| DBM-012 | `public` CREATE отозван; search_path безопасен | Privilege/search_path audit |
| DBM-013 | DB credentials externalized and rotatable | Rotation drill |
| DBM-014 | TLS/SCRAM/network restrictions enforced | pg_hba inspection + connection tests |
| DBM-015 | Production migration имеет backup/PITR/restore evidence | Release gate |
| DBM-016 | Schema owner and migrator are separate from runtime | Role membership audit |
| DBM-017 | New tenant-scoped tables cannot omit RLS silently | CI RLS coverage check |

## 9. Явные ограничения и риски

- GUC-based RLS не защищает от злоумышленника, уже исполняющего произвольный SQL под общей API DB identity. Для более сильной изоляции потребуется отдельная модель credential/connection per tenant либо DB-side trusted identity assertion; это не вводится в MVP из-за сложности эксплуатации.
- RLS policy performance зависит от индексов на tenant/project columns и query shape; планы должны быть измерены.
- Alembic autogenerate может не обнаружить или неверно представить rename, некоторые CHECK, policies, grants, triggers и специальные индексы; обязательный manual review.
- `CREATE INDEX CONCURRENTLY` и некоторые DDL не могут выполняться внутри стандартной транзакции миграции; использовать явный Alembic autocommit block и проверку invalid index state.
- DDL design script v1.0 не является исполняемой migration history; его нужно преобразовать в последовательные Alembic revisions с preflight/backfill/contract gates.
- PostgreSQL owner/superuser и backup credentials являются high-trust credentials и требуют отдельного break-glass process.

## 10. Статус реализации

Данный документ BASELINES выбранные практики и требования к реализации. Создан SQL role/RLS reference script, но он является шаблоном, требующим адаптации имён таблиц и grants к фактической схеме. Alembic environment, миграции, реальные роли, policies и runtime tests **не развёрнуты**. Нельзя заявлять, что доступ или миграционная стратегия уже реализованы в работающей БД до выполнения deployment runbook и acceptance suite.

## 11. Источники и основание решений

- PostgreSQL Documentation — Schemas and Privileges: https://www.postgresql.org/docs/current/ddl-schemas.html
- PostgreSQL Documentation — Privileges: https://www.postgresql.org/docs/current/ddl-priv.html
- PostgreSQL Documentation — Row Security Policies: https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- Alembic Documentation — Autogenerate limitations and manual review: https://alembic.sqlalchemy.org/en/latest/autogenerate.html
- Alembic Documentation — Cookbook: https://alembic.sqlalchemy.org/en/latest/cookbook.html



## Дополнение v1.2 — Implementation Blueprint and release gates

Детальный layout репозитория, env.py contract, Alembic revision sequence, backfill protocol, Unit of Work, connection/pool policy, deployment preflight/postflight, rollback/forward-fix/restore, acceptance matrix и Definition of Done закреплены в `AI_RES_Persistence_Implementation_Blueprint_v1.0.md`. Alembic использует один head и `platform.alembic_version`; schema allowlist ограничивает AI RES schemas; Temporal/LangGraph migrations исключены.

Ни одна destructive/contract migration не запускается без backup/PITR, проверенного restore evidence и явного approval. Backfill неоднозначных legacy Task не автоматизируется без достоверного provenance.


## Дополнение v1.2 — отдельная роль Platform API (OD-19 / NCP-14)

Владелец 2026-11-18 согласовал ограниченное обновление role map и внутреннего
контракта по ADR-129. Platform API подключается отдельным LOGIN principal
`ai_res_platform_api` с узкой NOLOGIN-группой `ai_res_platform_api_group`.
Отсутствуют наследование `ai_res_api_group`, DDL, ownership, BYPASSRLS и доступ к
owner role. Tenant scope выводится из backend-owned execution assignment.
Валидация credential/nonce предшествует доменному эффекту, а принимающий
компонент не создаёт tenant на основе входного body. Temporal auth-control
работает через выделенную служебную identity с metadata-only доступом к проверке
назначений и регистрации/проверке выданных задач. Manager, Worker и Temporal
extension работают без доменных DB credentials.

Применять совместно с [выделенным контрактом Platform API](AI_RES_Platform_Internal_API_v0.2.yaml).
Публичный API, модель бизнес-полномочий и правила QUEUED продолжают действовать
по своим canonical документам. Выдача runtime полномочий требует проверок
ADR-129 и G-107. Новая запись role map подтверждает дизайн.


## Дополнение v1.3 — назначенные команды Manager и Plan

Владелец 2026-11-18 подтвердил три дополнительных назначения Platform API.
Чтение возвращает только сообщение текущего MANAGER_MESSAGE. Запись сохраняет
черновик связанного взаимодействия и технологический исход Operation.
PLAN_EXECUTION материализует только пункты из сохранённого решения человека,
в порядке зависимостей. Все три команды проверяют service identity, действие,
assignment, точный Workflow Run, tenant и актуальное состояние Operation.
Роль получает ограниченные столбцы и RLS по назначенной операции. Для чтения
человеческого решения доступны только ссылка, исход и список утверждённых
пунктов. Создание или изменение таких решений, выдача Run grant и запуск
Worker не входят в этот scope. Readiness Gate и конечная авторизация перед
WorkerRun действуют в полном объёме.

[Внутренний контракт v0.3](AI_RES_Platform_Internal_API_v0.3.yaml)

## Дополнение v1.4 — контекст назначенного Manager intake

Владелец согласовал отдельный ответ [Platform API v0.4](AI_RES_Platform_Internal_API_v0.4.yaml).
Уточнение относится к действующему действию `manager.read_input`. Доступ
определяют проверенные assignment, Workflow Run, tenant и Epic, вычисленный
backend из текущего взаимодействия. Для данных журнала и текста ответа
действуют текущие Policy, ACL и классификация. При отсутствии подтверждённой
классификации или права текст ответа не возвращается.

Разрешена только ограниченная выдача через назначенную операцию. Общий
SELECT по журналу, чтение произвольного Epic, выбор файлов и запись журнала
из этого действия не входят в scope. Учетная запись Runtime не получает
доступ к PostgreSQL. Формат v0.3 и scope его чтения сохраняются.

## Дополнение v1.5 — наблюдение назначенного Run и происхождение контекста

По делегированию владельца принято решение NCP-17. Выделенная служебная
identity наблюдателя может получать статус точного связанного Manager или
Plan Run до и после ACK, пока соответствующая доменная операция активна.
Temporal проверяет mTLS identity и назначение через подписанное действие
`authorize-bound-status`. В ответе разрешены только Workflow ID, Run ID,
тип, очередь и статус. Scope исключает History, list, Memo, результаты и
изменение доменного состояния. Роль `ai_res_platform_api_group` получает
EXECUTE на отдельную проверку, которая возвращает одно булево значение.
Наблюдатель и Temporal не получают полномочий прямого доступа к PostgreSQL.
Успех и отказ проверки аудируются. Успешный Describe не служит
доказательством доменного эффекта или основанием для изменения Operation.

Для DOC-086 v0.4 подтверждением классификации текста ответа служит явно
классифицированная неизменяемая версия источника с доказанной связью
именно с передаваемым текстом. Наличие вложения в том же сообщении само
по себе такую связь не подтверждает. Выдача каждой записи требует
актуальных Policy и ACL. Ответ человека без подходящего источника сохраняет
предусмотренную контрактом семантику исключения текста.

## Дополнение v1.6 — снимок состояния Epic и происхождение Proposal

ADR-175 и NCP-18 согласуют [Platform API v0.5](AI_RES_Platform_Internal_API_v0.5.yaml).
Роль `ai_res_platform_api_group` вызывает выделенную функцию Backend
с фиксированным SELECT разрешённых метаданных. Capture требует активного
назначения того же tenant, Operation и Run, разрешённого действия,
привязанного Epic и статуса RUNNING. Функция сохраняет первый снимок
назначения и записывает аудит выдачи в той же транзакции. Функция
блокирует назначение и Operation, сверяет точный tenant и действие
и возвращает только закрытый набор метаданных.

Таблица снимков неизменяема и использует FORCE RLS. Для проверки Proposal
Platform API получает EXECUTE на булеву проверку ссылки. Проверка
использует те же блокировки и сверяет tenant, назначение и Run.
Роль не получает прямого SELECT таблицы снимков.
INSERT в Proposal расширен на ссылку снимка с составным внешним ключом
на tenant и взаимодействие. После выдачи снимка legacy draft без ссылки
запрещён. Неизменность исторических Proposal и их хешей сохраняется.

Доступ к содержанию истории по v0.4 остаётся отдельной проверкой.
Manager Runtime и Temporal по-прежнему используют private API и
собственные service identities без credentials PostgreSQL.


## Дополнение v1.7 — допуск защищённой доставки Outbox

NCP-19 добавляет [private API доставки](AI_RES_Assigned_Outbox_Delivery_Internal_API_v1.0.yaml).
Отдельный Backend listener сверяет ar2 подпись `OUTBOX_DISPATCHER` и
связывает запрос с назначенным namespace конфигурации. API role
получает EXECUTE одной definer-функции. Функция атомарно потребляет
nonce, проверяет владельца, попытку, поколение и срок lease и пишет
аудит допуска. При успехе возвращает ровно одну защищённую запись.
Диспетчер сохраняет свою роль и полномочия обновлять доставочные поля.
Backend завершает проверочную транзакцию перед Temporal RPC и
сам получает результат Start. Доступ к общей таблице Outbox и
доменная роль у диспетчера отсутствуют.

## Дополнение v1.8 — отдельная Backend-роль Worker Platform API

По NCP-22 владелец утвердил вариант A. `ai_res_worker_platform_api`
используется Backend-сервисом DOC-088. Получение credentials остаётся
в границах Backend. Worker Runtime обращается через private TLS с отдельной
Worker identity и ar2. NOLOGIN-группа `ai_res_worker_platform_api_group`
владеет только выделенными EXECUTE-полномочиями. У роли отсутствуют права
Manager/API, прямой SELECT и DML по доменным таблицам, DDL и BYPASSRLS.

Worker Activity планируется только в утверждённом `PlanExecutionWorkflow`
и очереди `ai-res-workers` с точным назначением Backend. Scope включает
проверку команды native auth-control, выдачу и проверку receipt, допуск
старта, чтение входа, запись Notice и Result по DOC-088. Backend проверяет
assignment, tenant, текущие Policy, Gate и grant. Checkpoint broker
использует `ai_res_checkpointer` по ADR-036. Разрешения на модель,
классификацию данных, egress и расходы рассматриваются отдельно.

Первая команда PostgreSQL — одноразовое потребление проверенного Worker
nonce. Она принимает UUID и срок credentials, записывает фиксированный
issuer `WORKER_RUNTIME` и возвращает только булев исход. Узкая INSERT policy
для функции сохраняет FORCE RLS и отдельное пространство nonce каждого
issuer. EXECUTE выдаётся только выделенной группе. До настройки credentials
для Backend-сервиса роль провижинится в режиме NOLOGIN. Остальные команды
подключаются по версионированному private контракту и проходят приёмку
ADR-129 до включения producer.

## Дополнение v1.9 — чтение готового назначения в Plan v2

В соответствии с NCP-23 Backend Platform API принимает
`plan.read_worker_dispatch` по DOC-089. Узкий EXECUTE доступен роли
`ai_res_platform_api_group` для чтения под точным активным Plan v2,
совпадающими Operation, assignment, Workflow ID и Workflow Run.
Отдельное действие включается в allowlist при создании нового Plan v2.
Внутренняя SQL-команда возвращает до четырёх UUID назначения;
Operation ID уже известен вызывающему. Сопоставление использует
существующие проверки текущего назначения перед native scheduling.
Отсутствие активной привязки даёт отказ, отсутствие готового назначения
даёт типизированное ожидание. Команда не меняет доменные данные,
не выдаёт grant и не возвращает контекст или профиль модели.

## Дополнение v1.11 — подписанные команды координации Manager

NCP-24 и DOC-090 добавляют к новым Plan v2 две private actions.
`ai_res_platform_api` проверяет одноразовый nonce и определяет tenant
по текущему Workflow Run через существующий resolver. Доверенный
доменный Backend использует отдельный короткий tenant UoW с
`ai_res_api` и сверяет назначение после получения Policy решения.
Прямой SELECT и запись в таблицы координации для роли Platform API
не выдаются. Manager Runtime получает только подписанный HTTPS.
Полномочие выдачи grant или запуска нового Worker у команд отсутствует.
Доменный Backend повторно проверяет факты классификации и ACL в
финальном tenant UoW. Выдача текста требует явного разрешения Policy
для неизменённого текста заявки. Входные ссылки выдаются без inline
quote, locator и ключа повтора. Для положительного решения требуется
подготовленный доверенным Backend кандидат.


## Дополнение v1.11 — пробуждение защищённого Plan v2

NCP-26 разрешает только сигнал `refresh_plan_dispatch` от доверенного
Backend dispatcher по существующей mTLS identity. PostgreSQL сохраняет
запись с неизменяемым идентификатором по одному Worker dispatch и типу.
Точный Workflow Run, Operation и namespace восстанавливаются по записи.
Выдачу события выполняет tenant Backend через отдельную команду
`stage_plan_dispatch_wake`. Native auth-control использует private
EXECUTE `matches_plan_dispatch_wake` по подписанному ar2. Таблица под
FORCE RLS, прямых прав runtime-ролей на таблицу нет.

Код сигнала содержит UUID события и UUID устаревшего назначения либо
пустую ссылку для новой готовой работы. Запись проверяется в момент
доставки. Учитываются отзыв Plan assignment, статус Operation, свежесть
данных допуска и наличие фактической выдачи Activity. Сигнал только
побуждает повторить DOC-089. Авторизация команды Worker, выдача receipt
и Readiness Gate при первом входе проверяются независимо.

Постраничная доставка работает в явно заданных tenant scope и namespace.
Доверенный Backend отмечает подтверждение после успешного RPC. Сбой
между RPC и подтверждением оставляет тот же UUID для повторной доставки.
Прямой доступ служебных ролей к таблице отсутствует.

## NCP-27 · Неизменяемое решение Manager для Plan v2

DOC-089 v1.1 добавляет отдельное действие `plan.record_worker_readiness`
только к новым назначениям Plan v2. Роль `ai_res_platform_api` проверяет
артефакт ar2, nonce и назначение. Доверенный tenant Backend повторно
проверяет привязку, актуальность и Policy. Только роль `ai_res_api`
получает SELECT/INSERT на `governance.plan_worker_readiness_decisions`
под ENABLE + FORCE RLS. Worker, Manager Runtime и Platform-роль не имеют
прямого доступа к таблице. Повтор с новым nonce возвращает ссылку на
сохранённое решение. Фиксация решения и аудит атомарны. Перед допуском
доверенный Backend обязан проверить последнее применимое решение,
актуальные факты Gate и отдельно разрешить grant, бюджет и dispatch.

## NCP-29 · Доставка события координации в Plan v2

Доверенный Backend с mTLS-идентичностью `OUTBOX_DISPATCHER` посылает
`notify_worker_coordination_v1` только в точные namespace и Workflow Run.
Единственный payload и ключ повтора — ID исходного события
`worker.coordination.requested` v1. Native auth-control использует
одну проверку `platform.matches_plan_coordination_notice` под строго
ограниченным EXECUTE для `ai_res_platform_api`. Проверка сравнивает
существующее событие, незакрытую заявку, живой grant и текущий Plan v2.
Факт подтверждения хранится append-only в
`platform.plan_coordination_deliveries` под tenant Backend и FORCE RLS,
с точной привязкой к назначению и Workflow Run. При неопределённом ответе
повторяется та же отправка. При обработке Manager повторно авторизует
доступ к заявке по DOC-090. Для производного Run требуется новый Gate.


## Дополнение v1.13 — назначенное рассмотрение результата Worker

Владелец 2026-11-26 утвердил NCP-30, вариант A. DOC-091 v1.0
разрешает два отдельных действия точного активного Plan v2:
`manager.read_worker_result_review` и
`manager.record_worker_result_review`. Они добавляются только в новые
явно разрешённые назначения. Прежние назначения, DOC-089/090 и полномочия
Worker не расширяются автоматически.

Private TLS и ar2 проверяют issuer, audience, assignment, действие,
метод, путь, hash исходного тела, nonce и срок. `ai_res_platform_api`
определяет tenant и Workflow Run существующим узким resolver и не получает
прямой SELECT/DML по результатам, Context, Review или решениям. Доверенный
доменный Backend использует отдельный короткий tenant UoW `ai_res_api`;
текущая Policy, ACL, классификация, назначение и версии перепроверяются
после внешней авторизации, без HTTP/LLM/Temporal RPC внутри транзакции.
Manager и Worker Runtime по-прежнему не имеют credentials PostgreSQL.

Чтение ограничено одним WorkerRun и его точным immutable WorkerResult,
с lineage к утверждённому PlanItem этой Operation. Возвращаются только
разрешённая ограниченная проекция Result, критерии, точные Context/evidence
refs, обязательства проверки и уже записанные независимые QA findings.
Byte budget задаётся явной конфигурацией; превышение отклоняется без
молчаливого усечения. Проекция, текущая версия Run и ссылки связаны
`inputHash`. Чтение не создаёт общий список и не раскрывает авторский Result
независимому QA в обход blind-first/staged disclosure. Полные prompts,
hidden reasoning, секреты, raw provider responses и произвольные payloads
в проекцию не входят. Содержимое исходников остаётся за отдельной
Policy/ACL/classification проверкой и существующим byte budget.

Неизменяемое решение Manager привязано к точным Result, Context и nullable
QA Review, версии Run и hash прочитанной проекции. Actor определяется
service assignment, а не телом запроса. Доверенный Backend сохраняет решение
и audit атомарно, под ENABLE + FORCE RLS; прямые SELECT/INSERT по этой
tenant-записи получает только доменная группа `ai_res_api_group`.
Runtime и Platform-группа не получают прямых прав на таблицу.
Одинаковые decisionId и fingerprint с новым nonce возвращают прежний
receipt; изменённый повтор, чужие ссылки, stale projection, отзыв назначения
или Policy отклоняются. Изменение существующего решения запрещено.

Исход Manager не заменяет вычисляемые Backend verification status,
independent QA outcome и human approval. Отсутствующая обязательная QA
оставляет результат unverified/blocked. UNKNOWN не превращается в LOW;
материальное disagreement без доказанного LOW и действующей Policy
эскалируется. ACCEPT_FOR_ORCHESTRATION не утверждает Requirement, Artifact
или Baseline. REQUIRE_REWORK реализуется отдельным новым Run с собственными
ContextPackageVersion, grant, бюджетом, Gate и финальной revalidation.

Это дополнение не разрешает новый Temporal signal: назначенная Activity
и повторное чтение Plan v2 передают лишь ID решения/результата и компактный
исход. Текст рассмотрения остаётся в доменном PostgreSQL, не в history,
events, logs или traces. Model/profile admission, данные/egress, расходы,
security review, runtime acceptance и release/deployment сохраняют отдельные
условия. BASELINED здесь означает утверждённый дизайн, не runtime evidence.


## Дополнение v1.15 — восстановление immutable Result receipt

Владелец 2026-11-27 утвердил NCP-31, вариант A. DOC-091 v1.1 добавляет
только `manager.read_worker_result_receipt` для точного активного Plan v2.
Вход ограничен назначенными WorkerRun, dispatch assignment и Gate evaluation,
плюс точными Workflow ID/Run. Tenant/actor разрешаются из ar2 назначения;
метод, путь, исходное тело, nonce, срок и действие проверяются как ранее.
Действие включается только в новые явно разрешённые назначения Plan v2;
существующие назначения не расширяются автоматически.

Доменный Backend проверяет lineage к одобренному PlanItem/Task этой Operation,
точное native dispatch/start/input binding, checksum и provenance сохранённого
подписанного Worker Result. Текущие Policy, классификация и Context/evidence ACL
проверяются отдельно и повторно в финальном tenant UoW, без внешних RPC под
блокировками. Platform роль не получает прямых domain SELECT/DML; Runtime не
получает DB credentials. Возвращается только ID единственного immutable Result
или WAITING, с no-store. Payload, списки и произвольные selectors запрещены.

Чтение квитанции восстанавливает ссылку после неопределённого завершения Activity;
оно не создаёт model call, новый Run/grant, verification или human approval.
После FOUND используется прежний exact Result review NCP-30. Новый Temporal signal
не вводится: назначенная Activity и Plan v2 повторяют refs-only чтение. Старые
истории требуют replay и узкой native authorizer проверки новых Activity payloads.
Allowlist изменяется отдельной immutable Alembic revision; старые решения и данные
не переписываются. Security/runtime/CI gates и model/data/egress/budget approvals
сохраняют отдельные условия; BASELINED не означает runtime certification.

## Дополнение v1.15 — отдельное принятие результата QA Run

Решение владельца NCP-33A от 2026-11-27 вводит DOC-091 v1.2. Действие
`manager.record_qa_result_review` доступно только явно выпущенным новым
Plan v2 назначениям. Forward-миграция допускает новое имя в CHECK и
не обновляет прежние назначения. Backend API записывает неизменяемое
решение по точным QA Run, Result, Review, Gate, Context и версии, затем
атомарно фиксирует QA переход, Outbox и Audit. Tenant RLS обязательна,
Backend API получает SELECT/INSERT, Platform/Worker роли не получают
права на таблицу. Принятие QA отчёта и PASS/FAIL остаются отдельными
фактами. Дополнительной model/egress/budget authority документ не выдаёт.

## Дополнение v1.16 — назначенное чтение readiness input и coordination event

Принятый вариант A NCP-32 вводит DOC-089 v1.2 и DOC-090 v1.1. Forward-миграция
допускает `plan.read_worker_readiness_input` и `manager.read_coordination_event`
только для явно выпущенных Plan v2 назначений. Уже сохранённые назначения
сохраняют исходный набор разрешений. Platform API проверяет ar2 и точное
действующее назначение по Workflow ID/Run. Backend API разрешает одобренный
PlanItem/Task, настроенные версии WorkerDefinition и Context либо сохранённое
событие координации в tenant UoW, под текущими Policy и ACL. Для текста
readiness input действуют явный допуск и настроенный лимит в байтах.
Ответ coordination event содержит только ссылки и статус. REST-ответы
требуют no-store. Перепроверка полномочий при записи решения сохраняется.
Роли Platform, Manager и Worker сохраняют действующие границы доступа
к доменным данным. Полный вход хранится вне Temporal history.

## Дополнение v1.17 — узкое чтение проекции CONSULTATION

По NCP-35 владелец 29.11.2026 утвердил одно дополнительное полномочие
`EXECUTE` выделенной Backend-группе `ai_res_worker_platform_api_group`.
Функция `platform.read_worker_consultation_projection` повторно проверяет
выданную исходную попытку, действующий Run, точные assignment, Gate и grant и
разрешённое действие `worker_run.read_consultation_result`. Она извлекает
только утверждённую проекцию одной CONSULTATION после сверки точного
события принятия дочернего Result и его решения Manager.

Функция использует фиксированный `search_path`, не выдаёт прямого доступа к
таблицам и не изменяет данные. Worker Runtime сохраняет доступ только
через подписанное чтение по DOC-088 v0.2. Backend подтверждает digest,
повторяет проверку попытки и отдельно проверяет текущий ACL текста и
каждой типизированной ссылки. Отказ по одной части закрывает весь ответ.
Содержимое проекции не передаётся в Temporal history, события и логи.
Включение требует явной конфигурации Policy выдачи, независимой сверки
актуальности Activity с native Temporal и соответствующего действия в
допустимой области Run grant. Квитанция выдачи сама по себе не подтверждает
живую Activity. Backend повторно проверяет общий срок после ACL и liveness.

## Дополнение v1.18 — завершение исходной Activity HANDOFF

Владелец 29.11.2026 утвердил узкий допуск NCP-34. Роль
`ai_res_platform_api` получает один дополнительный EXECUTE через
`ai_res_platform_api_group` на
`platform.matches_handoff_source_stop(uuid,uuid,text,uuid,uuid,uuid,bigint,integer,bytea)`.
Функция возвращает только boolean. Прямые права на Outbox, события,
назначения и квитанции другим ролям не выдаются.

Функция сверяет сохранённую команду Outbox, причинный первый старт
преемника, явный HANDOFF, отзыв grant источника, namespace, точный Workflow
Run, исходный dispatch и последнюю native квитанцию. При авторизации
команды отмены сверяется также точный Scheduled Event ID.
Native frontend принимает сигнал от назначенной cancellation identity,
заново проверяет команду по выданной истории Plan v2 и связывает её с
квитанцией текущей Workflow Task. Если уже принятый сигнал обрабатывается
после терминального доменного перехода или карантина доставки, команда всё
ещё может закрыть тот же открытый в Temporal Scheduled Event. Новый сигнал
и heartbeat в терминальном состоянии источника отклоняются.

После отзыва grant допускается только пустой heartbeat последней
исходной попытки, если сохранённый факт передачи остаётся действительным.
Проверки допуска к входным данным, инструментам, моделям и записи
результата используют собственные полномочия и сохраняются.
Подтверждение доменного исхода требует доказанного исхода Activity.


## Дополнение v1.19 — точный терминальный исход Worker Activity

Владелец G03 утвердил 03.12.2026 один `EXECUTE` действующего логина
`ai_res_api` для `platform.lock_worker_terminal_facts(uuid,uuid,uuid,uuid,uuid,uuid,uuid)`.
`SECURITY DEFINER` использует `search_path=pg_catalog` и сверяет
`session_user`, tenant, точные Operation, Manager assignment, Workflow
Run, Worker Run и dispatch Plan v2. Права на таблицы и новые полномочия
у Manager, Worker, Platform API, dispatcher и observer отсутствуют.

Функция ограничена чтением и блокировками. Она возвращает точные native
идентификаторы последней попытки и факт сверки эффектов. В ответ
SQL-функции не входят токены, Result, содержимое History и бюджет.
`READ COMMITTED`, блокировки lifecycle профиля, назначения, Operation,
WorkerRun, dispatch и grant защищают финальную сверку. Вне транзакции
Backend получает наблюдение от mTLS Frontend. Backend повторно извлекает
факты под блокировками. Приоритет имеет сохранённый `deadline_at`.
Для обычного Plan v2 Run без явного срока hard deadline вычисляется
из времени точного Scheduled Event и подтверждённого Schedule-to-Close.
Это решение владельца от 03.12.2026. Событие тайм-аута раньше срока
не разрешает переход. Доменное событие, аудит и Outbox сохраняются
атомарно. Неоднозначные или
открытые эффекты блокируют изменение. Наличие сохранённого Result
исключает терминальный переход по этому механизму.
