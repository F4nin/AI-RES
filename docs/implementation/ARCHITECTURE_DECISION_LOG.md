# ARCHITECTURE_DECISION_LOG

## ADR-283 — Owned QA execution и общий Worker listener host

| Поле | Значение |
|---|---|
| Статус | ACCEPTED, Implementation Lead, 2026-11-27; текущий срез, не VERIFIED всей G03. |
| Решение | PlanQAExecution владеет bounded scanner, exact source/obligation/Policy/grant/budget/Gate и явным retry BLOCKED; технический retry не создаёт новую authority. PlanWorkerExecutionHost устанавливает общую подписанную PRIMARY/QA input authority и transactional source по immutable derivation_reason. Lifespan фактического listener удерживает QA scanner и result consumer; обе стороны используют тот же экземпляр output catalog. |
| Consumer | Подписанный Result проходит VALIDATING/REVIEW_PENDING; exact current Manager decision и persisted verification управляют Run acceptance/rework. QA opinion не заменяет independent findings. Task/DAG/Operation completion отдельно и пока отсутствует. |
| Граница | Никаких DB credentials в Runtime, нового provider budget или public wire API. Native/provider full-stack, общий G7/pre-pr/CI остаются открытыми. |
| Evidence | [Checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md), [bounded reviews](reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md). |

## ADR-282 — Forward fix immutable QA runtime profile

| Поле | Значение |
|---|---|
| Статус | ACCEPTED, Implementation Lead, 2026-11-27. |
| Проблема | Настроенная QA definition содержит runtime_profile_version, но SQL envelope guard0097 ожидал прежнюю JSON-форму и отклонял корректный первый вход. |
| Решение | Новая immutable revision0124 меняет только тело check_worker_qa_envelope: ненулевой профиль входит в exact JSON; NULL сохраняет прежнюю форму. Python envelope следует тому же правилу. Старые revisions и input записи не переписываются, grants/invoker/search_path прежние. |
| Evidence | QA execution12PG включает first entry и отсутствующий/чужой runtimeProfileVersion; обычный schema drift0124 3PG PASS после отдельной генерации/review snapshot. |

## ADR-281 — Восстановление Result receipt без повторного Worker

| Поле | Значение |
|---|---|
| Статус | ACCEPTED владельцем: NCP-31 вариант A, 2026-11-27. |
| Решение | DOC091v1.1 добавляет manager.read_worker_result_receipt: точное назначение Run → FOUND+Result ID либо WAITING, без текста. ar2 body/action/assignment/nonce и текущая Manager Policy обязательны. Новая revision0123 расширяет allowlist только новых Planv2 assignments; старые назначения не меняет. |
| Runtime | После потерянной квитанции WorkerActivity Planv2 опрашивает Backend тем же dispatch, без повторного Worker/model call. FOUND запускает существующее review. Review и recovery ожидают дольше15мин без повторного платного reasoning. Старые Temporal histories replay сохраняются. |
| Canonical | DOC091v1.1, DOC068v1.14, Registry v4.1 и manifestv1.18 синхронизированы по явному approval. |
| Evidence | 45PG receipt/consumer + отдельный actual Worker HTTP replay1PG; recovery88unit/8Temporal; native tests/build exit0; contracts81+validators. [Checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md). |

## ADR-280 — Назначенное рассмотрение результата Worker Manager Runtime

**ACCEPTED · 2026-11-27 · S25 · решение владельца NCP-30, вариант A.**
DOC-091 фиксирует два приватных ar2 действия для точного Run/Result в активном
Plan v2: чтение ограниченного снимка и неизменяемое мнение Manager по его
inputHash/Run version. Backend отдельно рассчитывает verification по сохранённым
QA findings; мнение не является human approval и не меняет статус Run напрямую.
Миграция0122 добавляет append-only tenant RLS решения и расширяет allowlist только
новых явно назначенных Plan v2. Replay требует текущих ACL/Policy; точный повтор
после terminal Run возвращает прежнюю квитанцию, иной intent — конфликт.
Обновлены DOC-068v1.13, Registry и manifestv1.17. Native Activity/Workflow и
consumer результата находятся в интеграции; VERIFIED не заявляется.
[Подробности и evidence](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

## ADR-279 — Обязательство независимого QA и отдельная QA authority

**ACCEPTED · 2026-11-27 · S22/S25 · Implementation Lead.** Неоценённый риск
остаётся UNKNOWN с обязательным QA. До source Run сохраняется точная immutable
обязанность0121: отдельный QA Context, Definition, модель, классификация/egress,
явные лимиты и версия конкретного механизма. Отсутствующий механизм не даёт PASS.
После Result PlanQAProducer создаёт отдельный Run/Review, а QA authority повторно
проверяет source, обязанность, последнее глобальное Manager READY и реальную
PlanWorkerGrantPolicy перед grant и бюджетом. DB-only revalidation callback ledger
удерживает эту проверку в той же транзакции выдачи бюджета. Operation должна быть
RUNNING. Подготовка не считается выполнением QA. Начальный content reader допускает
только полный Requirement-only Context с текущими Policy/ACL, checksum и byte cap;
прочие типы отвергаются. Конкретная интеграция Gate/dispatch/content/consumer продолжается.
[Evidence](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

## ADR-278 — Авторитетные факты Gate и транзакционная финальная сверка

**ACCEPTED · 2026-11-27 · S22/S23 · Implementation Lead.** OUTPUT требует
nonblank approved expected_output и явного versioned mapping verification methods
по точному PlanItem/criteria hash; методы не извлекаются из prose. COMPLETENESS
читает относящиеся Task/Context Unknown/Conflict под project phantom fence0120;
неизвестная область не считается пустой. Runtime source проверяет кодовый каталог,
живые Definition/profile и configured ManagedVersions для observed-модели без
provider вызова. Каталог не доказывает process health. Optional hashes сохраняют
старые bytes при None. Новый первый старт требует DB-only load_in_session повторного
вычисления всех фактов внутри финального UoW: Rules → model → parent/domain locks;
отсутствующий callback блокирует допуск. Это закрывает изменение Rules/QA ресурсов
между предыдущим чтением и стартом. Все signed derived назначения повторно читают
самое новое глобальное Manager решение, без возврата к устаревшему READY.
[Evidence](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

## ADR-277 — SELECT-only model lifecycle fence для Gate

**ACCEPTED · 2026-11-27 · S22/S23 · Implementation Lead.** Миграция0119
добавляет узкий SECURITY DEFINER read lock при сохранении SELECT-only API прав.
Observed writers используют advisory fence, IMMUTABLE строки защищены SHARE lock.
Observed row lock после advisory не берётся во избежание инверсии с trigger.
Проверяются read committed/origin и наличие действующего guard. Факты модели
перечитываются отдельным statement после ожидания. Существующий exclusive guard
не меняет семантику; parser ожидания admission вынесен без изменения логики.
Независимый review обнаружил и закрыл HIGH прямого FOR SHARE под API ролью.
[Evidence](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

## ADR-276 — Явная повторная оценка корневого PRIMARY

**ACCEPTED · 2026-11-26 · S22 · Implementation Lead.** Producer принимает
ID текущей `BLOCKED` или `EVALUATOR_ERROR` оценки. После получения
блокировки Operation он сверяет текущую ссылку и передаёт установленный
порядковый номер в существующие команды ADR-270/273. Они повторно
проверяют неизменность intent, точное назначение, grant и ledger.
Неисправимый вход Rules или ошибка вычисления сохраняются как
`EVALUATOR_ERROR`: без verdict, lease и dispatch. Ошибки хранения
прерывают транзакцию. Проверка существующего grant для Gate допускает
чтение `BLOCKED`; полномочия выдачи grant не расширяются. Повтор
по устаревшему ID отклоняется. Сканер повторяет только техническую
ошибку по текущему ID, с задержкой из существующего интервала consumer,
в пределах срока grant и Run. Он закрывает транзакцию выборки до начала
команд producer; курсор по Operation и решению позволяет продолжить
обход после отказа отдельного кандидата. При уже записанном бюджете
другой grant не фиксируется. `BLOCKED` остаётся явной переоценкой;
сбой вычисления при таком повторе аудируется с сохранением блокировки.
Невалидная схема фиксируется как `OUTPUT=FAIL` без отпечатка схемы.
Изменений wire-контрактов, ролей или миграций нет.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).

## ADR-275 — Первый fail-closed Gate корневого PRIMARY в Plan v2

**ACCEPTED · 2026-11-26 · S22 · Implementation Lead.** После записи grant
и budget опциональный планировщик проводит первую оценку из `PREPARING`
через команду ADR-273. Отдельный `prepare()` сохраняет прежнее поведение;
это позволяет продолжить после сбоя между транзакциями. При выключенной
оценке планировщик не выбирает уже подготовленный Run, а при включённой
не повторяет автоматически завершённый `BLOCKED`.

`RULES` использует тот же типизированный запечатанный Context, что S18,
и живой реестр под блокировкой, взятой до блокировок агрегатов. Только
безусловный `PASS` S18 даёт `RULES=PASS`. Gate повторяет проверку
сохранённого grant через действующую Policy, сверяет фактические лимиты
ledger с профилем и записывает отказ при недоказанных обязательных
условиях. Альтернатива считать Manager `READY` или дефолты конфигурации
доказательствами отвергнута: они не устанавливают полноту, риск/QA, методы
проверки критериев или живую runtime-привязку. Нормативные контракты,
миграции и роли не меняются. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-fail-closed-gate-в-plan-v2).

## ADR-274 — Идемпотентная подготовка PRIMARY через grant и бюджет

**ACCEPTED · 2026-11-26 · S22/S23 · Implementation Lead.**
Выдача grant повторно использует единственный действующий грант с теми же
Run, Policy version и scope hash под advisory lock; неоднозначная история
блокируется. Повтор с новым расчётным TTL не продлевает и не дублирует
действующие полномочия. `PlanWorkerGrantPolicy` проверяет последнее решение
Manager, активное назначение Plan v2, запечатанный Context и его ACL,
активную WorkerDefinition, допустимые действия, точные версии tools и
одобренный профиль модели с classification/egress. `PlanPrimaryProducer`
последовательно вызывает существующие candidate/preparation команды,
повторяет Policy в финальном tenant UoW, сохраняет grant и устанавливает
лимит через существующий ledger. Повтор после сбоя бюджета использует уже
выданный grant. `PlanApprovalSchedule` допускает только явную конфигурацию
модели, лимитов и scope; tools начального PRIMARY пусты. На этом срезе нет
оценки Gate, lease или dispatch и нет изменений миграций или контрактов.
Следующие обязательные источники — остальные детерминированные факты Gate,
а не синтетические PASS. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget).

## ADR-273 — Первый Gate из подтверждённого PREPARING

**ACCEPTED · 2026-11-26 · S22/S23 · Implementation Lead.**
Первичная команда допуска Plan v2 принимает корневой PRIMARY из
`PREPARING` по цепочке ADR-272. Ledger и запись оценки используют
одну проверку истории. Для новой оценки обязательны последнее решение
Manager, точный действующий grant, весь запечатанный Context и запись
лимита для того же grant. Незавершённая подготовка допускает повтор
вызова до записи оценки. Запрос `worker_run.gate_evaluation_requested`
с фактическим ID оценки, исход и аудит сохраняются атомарно.
Возобновление Operation и lease по-прежнему проходят финальную
проверку только при READY. Техническая ошибка сохраняется. Повтор
требует её текущий ID, неизменные входы и действующий grant с бюджетом.
Он создаёт следующую оценку с отдельной историей. Схемы и роли прежние.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-gate-из-подтверждённого-preparing).

## ADR-272 — Переход PRIMARY к подготовке и фиксация лимита

**ACCEPTED · 2026-11-26 · S22/S23 · Implementation Lead.**
Отдельная команда Backend переводит точный кандидат ADR-271 из
`CREATED` в `PREPARING` после повторной сверки последнего решения
Manager и закреплённого scope. `worker_run.preparation_started`
причинно связано с фактическим событием создания. Повтор проверяет
текущую цепочку и сохраняет тот же Run, событие и аудит.
Ledger для ожидающего Plan v2 допускает `PREPARING` при доказанной
цепочке `task.ready → worker_run.created → worker_run.preparation_started`
и точном действующем grant. После записи лимита резервирование требует
успешного Gate и подтверждённого старта. Путь бюджета для
`WAITING_FOR_GATE` и форматы хранения сохраняются.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#переход-primary-к-подготовке-и-фиксация-лимита).

## ADR-271 — Подготовка корневого PRIMARY из решения Manager

**ACCEPTED · 2026-11-26 · S22/S23 · Implementation Lead.**
Доверенная команда Backend материализует `CREATED` после сохранения
решения NCP-27. Она связывает последнее `READY` с допущенным Plan v2,
закреплённой за Operation утверждённой версией Plan, точным `task.ready`,
запечатанным Context и активной WorkerDefinition. Независимый более
новый черновик допустим. Выбранные версии контрактов
берутся из реестра. Подготовка сериализуется блокировкой Operation,
точный повтор возвращает существующий Run. Конфликтующая первая
попытка отклоняется. `worker_run.created` с причиной `task.ready`,
Outbox и аудит с ID решения сохраняются атомарно. Выдача grant,
расчёт лимита, Gate и dispatch остаются отдельными действиями.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подготовка-корневого-primary-из-решения-manager).

## ADR-270 — Повторная оценка заблокированного PRIMARY

**ACCEPTED · 2026-11-26 · S22/S23 · Implementation Lead.**
Backend принимает ID последней оценки `COMPLETED/BLOCKED` для
незапущенного корневого PRIMARY. По DOC-055 §C/D повтор разрешён для
того же назначения, версии Task, Plan, WorkerDefinition, Context и
выходного контракта. Используется действующий точный grant и его
существующий бюджет. Изменение этих привязок требует отдельного пути.
Повтор сериализуется блокировками Operation и Run. Существующая
оценка остаётся в истории, а запрос новой оценки связан с прежним
событием блокировки. Новая оценка и финальный допуск проходят
существующие валидаторы. Контракты и миграции не меняются.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#повторная-оценка-заблокированного-primary).

## ADR-269 — Проверка grant и бюджетной записи в первичном Gate

**ACCEPTED · 2026-11-26 · S22/S23 · Implementation Lead.**
По DOC-055 §3.3–3.5 и DOC-018 §6 Backend перед первичной оценкой
Plan v2 сверяет точную ссылку на grant, tenant и Run, версию Policy,
отзыв, срок и право чтения. Ресурсы сверяются с запечатанным Context,
а профиль бюджета — с записью ledger для точных Run и grant.
Вместо обнаружения этих расхождений только при выдаче lease
Gate сохраняет BLOCKED с фиксированным кодом причины. Отсутствующая
запись ещё не завершённой подготовки даёт конфликт до оценки.
Backend может установить лимит и вызвать первую оценку того же Run.
При успешной локальной сверке остаются обязательны независимые вердикты.
Grant блокируется после Context и предшественников. Финальная
revalidation и резерв расхода сохраняют свои проверки. Миграций,
изменений прав и пользовательских контрактов нет.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#проверка-grant-и-бюджетной-записи-в-первичном-gate).

## ADR-268 — Сверка WorkerDefinition и Context при первичном Gate

**ACCEPTED · 2026-11-25 · S22/S23.** Перед записью оценки Plan v2
Backend сверяет статус WorkerDefinition, версии контрактов Run,
acceptance schema, привязку Context к Epic/Task, хеш манифеста,
принадлежность evidence Manager и состояние точных версий источников.
Отрицательная локальная сверка даёт BLOCKED. Положительная оценка
сохраняет обязательность свидетельств о компетенции, ACL и output
от соответствующих источников. Порядок блокировок согласован с lease.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#сверка-workerdefinition-и-context-в-первичном-gate).

## ADR-267 — Факты Plan и предшественников для первичного Gate

**ACCEPTED · 2026-11-25 · S22/S23.** Для первичной оценки Plan v2
Backend берёт утверждённый PlanItem и фактические зависимости из
PostgreSQL. Незавершённый или отсутствующий предшественник сохраняет
BLOCKED. Несовпадение полей Task с утверждённым пунктом блокирует TASK.
Переданные отрицательные проверки сохраняют силу. Сверка Plan и
предшественников переиспользуется при выдаче lease. Остальные факты,
включая Policy и правила, требуют своих источников.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#факты-plan-и-предшественников-из-postgresql).

## ADR-266 — Бюджет WorkerRun в ожидании Plan v2

**ACCEPTED · 2026-11-25 · S22/S23.** Доверенный Backend может
установить неизменяемый лимит через `establish` с точным назначением
Plan v2. Ожидание после материализации проверяется тем же способом,
что возобновление Operation. У ожидающего PRIMARY должны быть
одобренная READY Task и собственный действующий grant. Первичная
запись лимита и аудит атомарны. Для резерва расхода требуются
RUNNING, подтверждённый старт и актуальный Readiness Gate.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-бюджета-worker-в-ожидании-plan-v2).

## ADR-265 — Возобновление Plan v2 при подготовленном Worker dispatch

**ACCEPTED · 2026-11-25 · S22/S23.** Подписанная материализация
помечает переход Operation в ожидание причиной `PLAN_TASKS_MATERIALIZED`.
Backend сверяет последнее изменение статуса с точным назначением Plan v2.
После COMPLETED/READY он записывает `operation.resumed` с причинным
событием Gate. READY, возобновление, lease, dispatch и аудит коммитятся
вместе. Ошибка поздней проверки откатывает транзакцию. Для старого
ожидания без маркера требуется подтверждённая история при reconciliation.
Подготовка бюджета ожидающего WorkerRun остаётся отдельным шагом.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#возобновление-plan-v2-после-успешного-gate).

## ADR-264 — Подготовка материализованных задач Plan v2

**ACCEPTED · 2026-11-25 · S22/S23.** Доверенный Backend сканирует
материализованные Plan v2 в допущенных tenant и namespace. Проверяет
сохранённое человеческое одобрение, хеш PlanVersion, отображения задач
и зависимости. Переходы PROPOSED → APPROVED → READY фиксируются
существующими событиями DOC-008. READY требует завершённых предшественников
и критериев приёмки. Страница пропускает занятые строки, а следующий
обход проверяет их снова. Миграция 0118 расширяет CHECK событий Task.
Platform API сохраняет право записи только `task.created`.
Возобновление Operation относится к подключению producer Gate.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-задач-plan-v2).

## ADR-263 — Версия Plan Workflow в настройке обработки утверждений

**ACCEPTED · 2026-11-25 · S22/S23.** Доверенная конфигурация
`PlanApprovalSchedule` выбирает major для новых назначений из
зафиксированного approval. Значение по умолчанию — 1. Для отдельно
допущенного consumer можно явно задать 2. Initial Start восстанавливает
версию и digest из сохранённого назначения. При повторе approval
используется прежняя Operation с тем же назначением и записью Outbox.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#выбор-версии-plan-workflow-при-обработке-утверждения).

## ADR-262 — Подписанное решение как вход первичной оценки Plan v2

**ACCEPTED · 2026-11-25 · S22/S23 · NCP-27.** Команда первичной
подготовки назначений формирует ManagerAssessment из последнего решения
для точного PlanItem. Под блокировками проверяются назначение Plan v2,
утверждённая версия Plan, текущая Task, корневой PRIMARY, версии контекста, WorkerDefinition
и Policy. Актуальное отрицательное решение даёт BLOCKED. Просроченная
привязка или отсутствующая запись останавливает подготовку. Для назначения
с действием NCP-27 отсутствие записи блокирует и низкоуровневую выдачу
lease. Для прежних назначений предусмотрена совместимость по сохранённым
полномочиям. Новый черновик независимой ветви сохраняет действующий
допуск по ADR-189. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#потребление-подписанного-решения-в-первичном-gate).

## ADR-261 — Повторное получение фактов Gate после допуска модели

**ACCEPTED · 2026-11-25 · S22/S23.** Защищённый первый вход
PRIMARY, rework и независимого QA получает факты Gate перед
подготовкой конверта и повторно после допуска модели. Оба обращения
к источнику выполняются вне транзакции старта. Backend под
блокировками сверяет свежие факты с сохранённой оценкой и требует
тот же действующий lease. Сокращение срока ниже срока lease
блокирует старт. Подтверждённый повтор читает сохранённый конверт
с действующими полномочиями чтения и допуска модели. Основание —
DOC-055 §3.5 и ADR-244/245. Для штатной активации требуется
подключение авторитетных источников.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторное-получение-фактов-gate-после-допуска-модели).

## ADR-260 — Последнее сохранённое решение при допуске PRIMARY

**ACCEPTED · 2026-11-25 · S22/S23 · NCP-27.** При готовности корневого
PRIMARY Backend читает последнее подписанное решение PlanItem под
блокировкой Task в READ COMMITTED. Проверяются назначение, версии
Task/Plan/Context/WorkerDefinition, evidence и версии Policy.
Более новая оценка с `NOT_READY` останавливает выдачу lease и подтверждение
входа со старой оценкой. Производные QA/rework используют собственные
оценки. Для предыдущего доверенного пути при отсутствии строки
сохраняется совместимость. Штатный producer обязан требовать
сохранённое решение. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#подписанное-решение-manager-перед-gate).

## ADR-259 — Противоречивый QA PASS и обязательный назначенный Review

**ACCEPTED · 2026-11-25 · S25.** Общий WorkerResult validator отклоняет
`PASS` QA с блокерами. Backend исключает такой результат из нового
finding и из новой оценки даже при наличии исторического finding.
Назначение Review и новая верификация используют одну блокировку
исходного Run. В READ COMMITTED отсутствие `reviewId` при уже
назначенном Review оставляет `UNVERIFIED`. Исторические записи
и повторы исходных assessment IDs сохраняются.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отказ-противоречивого-qa-pass).

## ADR-258 — Native уведомление о заявке и подтверждение доставки

**ACCEPTED · 2026-11-25 · S24 · NCP-29.** Доверенный publisher передаёт
`notify_worker_coordination_v1` с одним ID сохранённого события. Go
проверяет mTLS-роль и форму, private auth-control сверяет событие v1,
активный Plan v2, Run, источник и grant. Миграция 0117 хранит подтверждение
на точном целевом назначении. RPC вне транзакции, повтор с тем же ID.
Штатный sender и обработка события Manager через DOC-090 ещё не подключены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#native-уведомление-и-подтверждение-доставки).

## ADR-257 — Неизменяемое решение Manager перед Gate

**ACCEPTED · 2026-11-25 · S22/S23 · NCP-27.** DOC-089 v1.1 добавляет одну
подписанную команду нового Plan v2. Доверенный Backend сверяет точные
версии, Policy, назначение и evidence, затем записывает решение и аудит.
Миграция 0116 разрешает SELECT/INSERT только tenant Backend под FORCE RLS.
Запись решения сама по себе не создаёт Gate, WorkerRun, grant или dispatch.
Штатные Policy, получение актуального решения и композиция Gate открыты.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подписанное-решение-manager-перед-gate).

## ADR-256 — Защищённый PRIMARY для rework

**ACCEPTED · 2026-11-25 · S23/S25 · NCP-28.** DOC-006 v1.11 закрепляет
производный PRIMARY с точным родителем в прежнем DOC-007. Миграция 0115
сверяет неизменяемую связь с решением и событием derivation при первом входе,
сохранении и повторном чтении. Существующие проверки Gate, Tool scope,
модели и бюджета относятся к новому Run. Штатный producer rework и
полный native цикл остаются открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#защищённый-primary-для-доработки).

## ADR-255 — Сверка версий данных кандидата перед одобрением

**ACCEPTED · 2026-11-25 · Implementation Lead · S24.**
Для нового положительного решения все запрошенные ссылки должны
соответствовать точным версиям в закреплённых Context исходного и
кандидатного Run. Проверка переиспользуется при подготовке исполнения
и сверяет тип, объект, версию и checksum при наличии. Действительный манифест кандидата
требуется и для заявки без ссылок. Недоступный кандидат возвращает
OPERATION_NOT_READY. Повтор использует записанное решение.
Policy, Gate и grant исполнения остаются отдельными проверками.
Основание — NCP-24, DOC-090, ADR-254.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#сверка-версий-данных-кандидата-перед-одобрением).

## ADR-254 — Проверка кандидата до записи решения Manager

**ACCEPTED · 2026-11-25 · Implementation Lead · S24.** В DOC-090
новое положительное решение привязывается к подготовленному кандидату
с актуальной Task, RUNNING Operation и точной схемой результата.
Проверки версии WorkerDefinition и кандидата согласованы с порядком
блокировок подготовки исполнения. Блокировка целевой Operation
использует NOWAIT. Конкурирующая блокировка даёт OPERATION_NOT_READY,
и повтор сохраняет прежний контракт. Сохранённое решение воспроизводится
по исходной привязке. Для исполнения по-прежнему требуются отдельные
Policy, grant, бюджет и Gate. Основание — DOC-090, NCP-24, ADR-250.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-кандидата-до-записи-решения-manager).

## ADR-253 — Проверка проекции DOC-090 в Manager Runtime

**ACCEPTED · 2026-11-25 · Implementation Lead · S24.** WorkerNotice
и ответ Manager используют общие поля DOC-007. Модель ответа
исключает ключ идемпотентности, цитаты и локаторы и проверяет
вложенные поля. Клиент сверяет проект и точные ID с назначением.
Общая модель находится в пакете контрактов без доступа к БД.
Wire-схемы, хеш заявки и правила Policy сохранены. Основание —
DOC-007, DOC-090, NCP-24 и ADR-252.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-проекции-doc-090-в-manager-runtime).

## ADR-252 — Маршрут уведомления о заявке к активному Plan v2

**ACCEPTED · 2026-11-25 · Implementation Lead · S24.**
Backend разрешает сохранённый ID `worker.coordination.requested`
в точную привязку активного Plan v2 и идентификаторы для DOC-090.
Маршрут сверяет проект, namespace, grant, workflow, очередь и оба
действия Manager. Решённая заявка или отозванное назначение исключаются.
Повтор возвращает те же ссылки при действующей привязке. Содержимое
заявки остаётся в хранилище. Маршрут не предоставляет доступ.
Получатель повторно авторизуется при подписанном чтении.
Native отправитель и разрешение сигнала описаны в NCP-29.
Основание — NCP-24, DOC-008 и DOC-090.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#маршрут-уведомления-о-заявке-к-активному-plan-v2).

## ADR-251 — Проверка целостности заявки перед Policy

**ACCEPTED · 2026-11-25 · Implementation Lead · S24.**
Backend воспроизводит канонический SHA-256 сохранённого JSON и
сопоставляет его с requestHash. Идентификаторы заявки, исходного Run,
проекта, Task, Epic и тип сверяются с авторитетной DB привязкой.
Команда чтения и команда решения выполняют проверки до передачи
заявки в Policy. Повторная привязка после Policy действует по ADR-250.
Несогласованная запись получает тот же 404, что и недоступная заявка.
Основание — NCP-24, DOC-090 и ADR-238/250.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-целостности-заявки-перед-policy).

## ADR-250 — Порядок блокировок команды координации Manager

**ACCEPTED · 2026-11-25 · Implementation Lead · S24.**
Доменный Backend для DOC-090 блокирует точное разрешённое назначение
Plan v2 перед Operation в обеих фазах проверки. Такой порядок совпадает
с отменой и допуском Worker. Отдельные SQL-команды закрепляют порядок
без зависимости от плана JOIN. Полная привязка Worker, заявки и grant
сверяется после блокировок. Policy выполняется между транзакциями.
Применяются существующие tenant scope, версии контрактов и SQL-права.
Основание — NCP-24, DOC-068, DOC-090, ADR-238.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#порядок-блокировок-команды-координации-manager).

## ADR-249 — Отдельная начальная оценка Gate для доработки

**ACCEPTED · 2026-11-25 · Implementation Lead · S22/S25.**
Доверенный Backend принимает существующий снимок, оценки проверок и
точный идентификатор решения о rework. Путь разрешён для созданного
производного Run в активной Operation. В одной транзакции фиксируются
подготовка, запрос оценки с её фактическим ID, результат Gate и аудит.
События двух агрегатов используют согласованную хронологию. Существующие
проверки Task, Context и output contract сохранены. При отрицательной
оценке Run получает BLOCKED. Выдача входа и запуск требуют отдельных
действий по принятым полномочиям. Контракт входа вынесен в NCP-28.
Источники — DOC-002 §9, DOC-061, DOC-055, ADR-248.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

## ADR-248 — Создание производного Run по решению о доработке

**ACCEPTED · 2026-11-25 · Implementation Lead · S25.** Внутренняя команда
Backend получает ссылку на точное сохранённое решение и уже
авторизованный кандидат. Блокировки Operation и исходного Run
сериализуют применение внутри tenant UoW. После захвата блокировки
реплей читает сохранённые назначения в READ COMMITTED, а несовпадение
кандидата вызывает конфликт. Репозиторий и существующие ограничения БД
сохраняют lineage, аудит и Outbox. После завершения исходной Operation
по-прежнему требуется отдельная корневая Operation и производная Task.
Новый Run создаётся в CREATED, а новый Gate применяется отдельно.
Основание — DOC-002 §9, DOC-061, ADR-034/247.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

## ADR-247 — Атомарное применение STANDARD-решения Manager о доработке

**ACCEPTED · 2026-11-25 · Implementation Lead · S25.**
Раздельная запись Manager Review и события оставляла возможность
сохранить Review после неудавшегося перехода. Внутренняя команда Backend
объединяет запись, аудит и переход `REVIEW_PENDING → REWORK_REQUIRED`
в одном savepoint tenant UoW. Caller передаёт уже авторизованную личность
Manager и точную оценку. Блокировка исходного Run сериализует команды.
При первом выполнении сверяется текущая допустимость LOW-risk STANDARD.
Точный повтор сверяет историческое evidence по времени и реквизитам
сохранённого события. Контракт события v1, роль и полномочия сохранены.
Граница авторизации Manager Runtime и планирование производного Run
остаются отдельными шагами. Основание — DOC-002 §9, DOC-061, ADR-218.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

## ADR-246 — Обработка подписанного результата независимого QA

**ACCEPTED · 2026-11-25 · Implementation Lead · S25.**
Доверенный Backend обрабатывает сохранённое событие
`worker_run.result_submitted` v1 только в явных tenant scopes при
включении `worker_review_findings`. Идентификатор и checksum WorkerResult,
Gate, назначение Plan v2, blind-first конверт и Review сверяются с БД.
Существующий recorder проверяет evidence и атомарно фиксирует finding
и audit под блокировкой QA Run. Сбой отдельной записи откладывает её
до следующего прохода. Решение Manager остаётся самостоятельной операцией.
Используются текущие DOC-007/DOC-088, event v1 и SQL grants.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#обработка-подписанного-результата-qa).

## ADR-245 — Первый подписанный READ_INPUT для независимого QA

**ACCEPTED · 2026-11-25 · Implementation Lead · S23/S25.**
Доменный Backend определяет тип запуска по сохранённой lineage
точного WorkerRun. `INDEPENDENT_REVIEW` использует существующую
blind-first сборку по точному Review, утверждённым критериям и
закреплённому Context. Первый вход QA включается явно и требует
собственной политики модельного допуска.

Подготовка и подтверждение проходят через общий механизм ADR-244.
Модельный допуск выполняется до записи RUNNING. При подтверждении
Backend повторно проверяет тип, модель и сохранённый QA-конверт.
Конкурентный повтор читает закреплённый вход. DOC-088, роли,
SQL grants и миграции сохранены.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

## ADR-244 — Первый подписанный READ_INPUT для PRIMARY

**ACCEPTED · 2026-11-25 · Implementation Lead · S23.**
Приватный DOC-088 может принять первую попытку PRIMARY при явном
подключении доверенного источника фактов Gate и модельного допуска.
Роль Worker Backend проверяет подпись, nonce и Policy. Доменный
Backend под существующей tenant-ролью в `READ COMMITTED` собирает
предварительный конверт и сверяет Gate. Модельный допуск происходит
между транзакциями. Подтверждение старта повторно проверяет Gate,
текущую Activity, конверт, профиль и срок авторизации.

Отказ на любом шаге до commit оставляет Run без подтверждённого
старта. Точный повтор после конкурирующей записи использует текущий
receipt и существующий reader. Событие, аудит и конверт фиксируются
вместе с `RUNNING`. Порядок блокировок первичного назначения и
первой выдачи согласован с отменой. Миграции, SQL grants и wire-формы
сохранены. Штатный producer фактов Gate остаётся открытым.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

## ADR-243 — Два бюджета для точного запроса PRIMARY

**ACCEPTED · 2026-11-25 · Implementation Lead · S23.**
Backend и Runtime используют общий детерминированный рендерер PRIMARY.
Backend строит ожидаемое сообщение только из неизменяемого конверта
без инструментов и посторонних фрагментов. Отдельная Policy проверяет
фактический запрос перед резервом и перед транспортом.

Миграция 0114 добавляет внутренний reader для существующих
резервирования и проверки перед транспортом. Reader выбирает
сохранённый QA или PRIMARY по `runPurpose`. Существующие привязки
резервов, порядок блокировок и проверка observed claim сохранены.
Reader доступен только владельцу схемы через уже выданные команды
Backend. Новых прав ролям и новых таблиц нет.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

## ADR-242 — Подписанное повторное чтение первичного конверта Worker

**ACCEPTED · 2026-11-25 · Implementation Lead · S23.**
DOC-088 `READ_INPUT` с явно подключённым `primary_input_admission`
возвращает зафиксированный `PRIMARY` конверт и доступный Result ID.
Одна подпись и nonce связывают запрос с точной Activity. После разрешения
профиля вне транзакции Backend повторно читает конверт под той же
Policy-привязкой. Сверяются hash входа и гранта, текущая версия модели,
approval, классификация, egress, лимиты и срок допуска.

Миграция 0113 добавляет только EXECUTE scoped-функции для выделенной
группы Worker Backend. Функция повторно использует reader ADR-237.
QA использует собственный источник допуска. Штатный первый старт и
LLM-бюджет для PRIMARY остаются отдельной композицией.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

## ADR-241 — Сборка первичного конверта Worker из утверждённых данных

**ACCEPTED · 2026-11-25 · Implementation Lead · S23.**
После финальной сверки Gate доверенный Backend может собрать
`PRIMARY` WorkerRunEnvelope из утверждённой PlanItem, совпадающей с
текущей Task, точного WorkerDefinition, OutputContract и sealed Context.
Методы проверки читаются из append-only `OUTPUT` check текущей оценки,
привязанными к ID критериев. DOC-007 валидирует результат до сохранения.
В конверт входит только описание назначенной задачи и ссылки на Context.
Проекция используется для первичного Run без гранта на инструменты
и без tool allowlist. Старт и конверт фиксируются атомарно.

Прежняя сборка blind-first QA продолжает использовать свой Review.
ADR-241 реализует доменную часть старта. Выдача по первому DOC-088
вызову требует штатного доверенного producer и привязки выдачи.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

## ADR-240 — Атомарное оформление первичного назначения Worker

**ACCEPTED · 2026-11-25 · Implementation Lead · S22/S23.**
В рамках NCP-22/23 Backend под tenant scope блокирует Operation и
точное действующее назначение Plan v2. Прежние команды сохраняют
Gate вместе с историей, аудитом и Outbox. При READY та же транзакция
перепроверяет Gate, существующие grant и бюджет, выдаёт lease и
сохраняет dispatch. Ошибка допуска откатывает весь срез. BLOCKED и
EVALUATOR_ERROR сохраняются для диагностики без отправки Activity.

Команда принимает только первичную оценку. Для замены оценки
нужно отдельно сериализовать supersession с фактической выдачей
Activity и сохранить событие stale. PostgreSQL CAS отклоняет повтор
записи. После commit план читает тот же dispatch через DOC-089,
а уже существующий tenant-scoped scanner отправляет NCP-26 wake.
[Evidence и оставшаяся композиция](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

## ADR-239 — Повторное чтение Worker dispatch после durable сигнала Plan v2

**ACCEPTED · 2026-11-25 · Implementation Lead · NCP-26.**
Между сохранением READY в Temporal и schedule может исчезнуть
допуск. Повтор той же WorkflowTask воспроизводит устаревший READY.
Постоянный опрос оставляет этот интервал и увеличивает history.

Backend сохраняет UUID причины пробуждения по exact dispatch и
типу. Native принимает только `refresh_plan_dispatch` от mTLS
dispatcher, сверяя event, Operation, Workflow Run, namespace,
статус Plan и отсутствие фактической выдачи Activity. После
инвалидации проверяется необратимое изменение допуска, lease,
версии Task, WorkerDefinition, более новая evaluation либо
завершение ещё не начатого WorkerRun. Workflow пропускает только
названное назначение. DOC-089 остаётся источником свежих ссылок.

ADR-239 использует миграцию 0112. Tenant Backend через узкие
EXECUTE сохраняет event, просматривает свою страницу и отмечает
подтверждение доставки. После сбоя RPC используется тот же UUID
в Temporal request ID. Прямые права на таблицу отсутствуют.
Настройка `plan_dispatch_wake` действует только для явно
указанных проектов и `PLAN_EXECUTION`. Полномочия Worker,
новые grants и публичные контракты остаются в существующей модели.

## ADR-238 — Подписанные команды Manager по точной заявке координации

**ACCEPTED · S24 · 2026-11-25.** DOC-090 реализует NCP-24. Platform API
проверяет ar2/nonce и определяет tenant по назначению. Доменный UoW
сверяет точный Plan v2, WorkerRun, заявку и её hash до и после Policy.
Выдача текста требует явного разрешения на неизменённый текст.
Версии и ACL источников повторно проверяются перед выдачей/записью.
Положительное решение связывается с подготовленным Backend
кандидатом в том же Epic и с отдельным ContextPackageVersion.
Запись решения сохраняет независимую проверку Policy и Gate для запуска.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанные-команды-manager).

## ADR-237 — Повтор сохранённого обычного входа Worker

**ACCEPTED · S23/S24 · 2026-11-25.** Миграции 0108–0109 сохраняют
обычный допущенный Envelope вместе с первым стартом. Приватный Backend
читает его только после повторной проверки точной Activity, ресурсов и
grant. DB fence связывает производный Envelope с записью координации,
тем же evaluation и grant. QA сохраняет отдельную blind-first запись.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#plan-v2-в-native-temporal-и-повтор-входа).

## ADR-236 — Чтение назначения из Workflow Plan v2

**ACCEPTED · S22/S23 · 2026-11-25.** Manager Activity читает DOC-089,
передаёт в историю только ссылки на допущенное назначение и запускает
ровно этот WorkerRun с текущим native допуском. Миграция 0107 позволяет
плану в ожидании зависимости получить безопасный код ожидания.
0110 исключает назначения с issuance, сохраняя native retry.
Legacy Plan v1 сохраняет прежний путь. До активации остаются живой
producer, первый DOC-088 вход и durable recovery отказа между
записанным ответом и командой scheduling.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#plan-v2-в-native-temporal-и-повтор-входа).

## ADR-235 — Готовое назначение для активного Plan v2

**ACCEPTED · S22/S23 · 2026-11-25.** DOC-089 закрепляет утверждённый
NCP-23. Новый Plan v2 получает отдельное ar2-действие на чтение
подготовленного назначения. Узкая PostgreSQL-функция проверяет точный
Workflow Run и использует тот же критерий действующего назначения, что
и native scheduling. Возвращаются только ссылки или код ожидания.
Фиксация Plan v1 и выдача полномочий остаются в прежних сервисах.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).

## ADR-234 — Подтверждение первой Worker Activity

**ACCEPTED · S23 · 2026-11-25.** NCP-25 A применяется при первом
защищённом входе. После финального допуска доверенный Backend
пишет `RUNNING`, точные ссылки Workflow и Gate, одно событие v1,
Outbox, audit и scope входа в одной транзакции. Миграция 0106
требует подтверждённую проекцию для новых назначений с действием
`plan.read_worker_dispatch`. Отдельные ограничения продолжают сверять
текущую выдачу Activity и lease. Старые записи и их события сохранены.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).

## ADR-233 — Отмена во время observed claim

**ACCEPTED · S23 · 2026-11-25.** При отмене или потере подтверждения
commit после построения точного ticket Model Admission или Gateway
вызывает существующую команду
закрытия `PREPARED`. Защищённое закрытие выдерживает повторную отмену.
PostgreSQL атомарно сохраняет `NOT_DISPATCHED` и аудит только для
подготовленного receipt. Уже записанный `CLAIMED` остаётся для сверки.
Gateway передаёт отмену вызывающему коду и освобождает резерв до отправки.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#отмена-во-время-observed-claim).

## ADR-232 — Сверка observed claim перед отправкой

**ACCEPTED · S23 · 2026-11-25.** После повторной проверки модельной
Policy, полномочий Worker и точной пары резервов назначенный
`FLASH_OBSERVED`-вызов подтверждает текущий незаблокированный допуск,
поколение, версию и `IN_FLIGHT / CLAIMED` для точной ссылки запроса.
Чтение выполняется в том же Backend UoW под общей блокировкой lifecycle.
Отказ до транспорта освобождает оба резерва и сохраняет историю claim.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сверка-observed-claim-перед-отправкой).

## ADR-231 — Сохранённая привязка резерва модели

**ACCEPTED · S23 · 2026-11-25.** Миграция 0103 сохраняет SHA-256
привязки запроса, текущей Activity, Gate, grant, профиля и параметров
допуска в той же транзакции, что и пара резервов. Перед вызовом шлюз
сверяет эту запись и затем повторяет актуальные проверки попытки и
открытого резерва. В таблице сохраняются ID резерва и отпечаток.
Существующие записи без отпечатка остаются доступными для settlement.
Проверка выполняется через прежние точечные Backend-функции.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сохранённая-привязка-резерва-модели).

## ADR-230 — Привязка запроса модели к сохранённому конверту QA

**ACCEPTED · S23 · 2026-11-25.** LangGraph и доверенный Backend
используют общий детерминированный рендерер для blind-first QA.
Канонические сообщения `SYSTEM` и `USER` используют фиксированные
инструкции и проекцию конверта. Budget ledger воссоздаёт их до
модельной Policy и атомарного резерва. При расхождении текста,
полномочий или trace-контекста выдаётся отказ. PostgreSQL продолжает
сверять весь сохранённый envelope даже при согласованной подмене prompt
и digest. Источники первичного текста требуют отдельного доказательства
происхождения и ACL. Протокол и модель данных сохраняются.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#привязка-запроса-модели-к-сохранённому-конверту-qa).

## ADR-229 — Выбор модели для выдачи входа QA

**ACCEPTED · S25 · 2026-11-25.** Существующий приватный `READ_INPUT`
принимает доверенный resolver с явной конфигурацией точного UUID и версии
профиля, классификации, egress, версии бюджета, назначения и лимитов.
После первого защищённого чтения resolver получает только факты grant,
срок credential и хеш конверта. Он читает утверждённый профиль через
Backend Model Registry вне Worker-транзакции. После этого миграция 0102
проверяет текущий профиль, область, лимиты и оставшийся срок в той же
транзакции, что и финальная сверка QA input. SQL видит только профиль
точного допуска, а ответ сохраняет схему DOC-088. Продуктовая конфигурация
и одобрение реального профиля остаются условиями активации.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#выбор-модели-для-выдачи-входа-qa).

## ADR-228 — Повторная проверка назначенного QA перед транспортом

**ACCEPTED · S23 · 2026-11-25.** После записи observed claim Gateway повторно
проверяет модельную Policy и открытый резерв. Миграция 0101 сверяет
текущий native receipt, signed input, Gate, grant, статус `RUNNING`, QA
envelope, профиль, тариф и срок. Под блокировкой бюджета Run проверяет
наличие точной пары резервов и отсутствие settlement в обоих журналах.
Команда доступна существующей Backend API-роли.

Отказ или отмена до транспорта освобождает оба резерва. Записанный
`CLAIMED` сохраняется для сверки исхода. Проверка и сетевой вызов выполняются
раздельно. Резерв передаёт тот же экземпляр Gateway, а PostgreSQL
сверяет его точные финансовые факты. Штатный resolver и atomic
first-start остаются открыты.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторная-проверка-перед-транспортом).

## ADR-227 — Резерв фактического запроса из gateway

**ACCEPTED · S23 · 2026-11-25.** Внутренний порт передаёт фактический
`LLMRequest` и полный выбранный профиль при резервировании каждой попытки.
Ledger назначенного QA разрешает резерв через этот порт после сверки
запроса и профиля. PostgreSQL применяет ADR-226, а gateway закрывает
обе записи через тот же ledger. Обычный порт расчёта сохранён для других
режимов. Проверка живого grant при observed claim и активация профиля
остаются отдельными условиями штатной отправки.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-gateway-по-фактическому-запросу).

## ADR-226 — Атомарный резерв бюджета назначенного QA

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S23 · 2026-11-25 · Implementation Lead |
| Основание | DOC-076, DOC-088, NCP-22, OD-21, ADR-204 и ADR-223. Модельный резерв требует действующую попытку, точный допуск и обе квоты. |
| Привязка | Backend принимает текущий подписанный допуск, сохранённый QA envelope и точный `LLMRequest`. Перепроверяет отпечаток, предел исходного credential и обе части тарифной оценки. Отдельная Policy получает фактический запрос вне DB-транзакции. |
| Резерв | 0100 блокирует профиль и перепроверяет tenant, native receipt, `RUNNING`, Gate, ресурсы, grant, модель, классификацию, egress, тариф и срок. Совмещённый ledger фиксирует обе записи атомарно. Истечение срока во время ожидания общей блокировки откатывает обе записи. |
| Совместимость | Существующий combined ledger используется для расчёта лимитов и сверки ранее созданных резервов. Закрытие точного резерва остаётся доступным после отзыва. SQL-команда предназначена для существующей доверенной Backend API-роли. |
| Граница | `READ_INPUT` предоставляет доказательство назначения. Модельный допуск и проверка перед отправкой остаются отдельными шагами. Новый ledger требует фактический запрос при reserve. Защищённое подключение к gateway и штатный `RUNNING` остаются открыты. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-бюджета-точной-попытки-qa) |

## ADR-225 — Закрытие допуска модели до отправки

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S23 · 2026-11-25 · Implementation Lead |
| Основание | DOC-076 §3–6, ADR-132, ADR-138, ADR-224. Шлюз может остановить точный observed-вызов после записи допуска, до отправки провайдеру. |
| Допуск | Миграция 0099 добавляет фазу отправки к существующему receipt. Точный Worker-вызов начинает в `PREPARED`. Узкая команда фиксирует одноразовый `CLAIMED` под lifecycle fence, проверяет точный ticket и актуальную версию профиля. После commit Gateway ещё раз сверяет профиль перед I/O. |
| Закрытие | Только точный `PREPARED` можно атомарно закрыть как `NOT_DISPATCHED`. История хранит фиксированный код и SQL login. Повтор закрытия идемпотентен, `request_ref` сохраняет уникальность. Старый `LEGACY` и `CLAIMED` сохраняют обычную сверку исхода. |
| Учёт | Ошибка или отмена до транспорта освобождает модельный резерв. Потеря подтверждения claim после commit оставляет `CLAIMED` без нового права на отправку. Вызов после входа в транспорт использует консервативный учёт исхода. |
| Граница | Команда доступна существующей Backend API-роли через точечный `EXECUTE`. Утверждение профиля, включение producer и сквозное выполнение остаются частью общей приёмки. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#закрытие-допуска-модели-до-отправки) |

## ADR-224 — Точный профиль модели для WorkerRun

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S23 · 2026-11-25 · Implementation Lead |
| Основание | DOC-076 §3–6, DOC-088, NCP-22, ADR-223. Допуск WorkerRun задаёт конкретный профиль. |
| Маршрут | `WorkerReasoning` включает внутренний режим точного профиля. `GovernedLLMGateway` выбирает один профиль, перечитывает его перед каждой отправкой после резервирования и ещё раз после observed-допуска. Повтор на том же профиле ограничен его технической политикой. |
| Отказ | Недоступный, отозванный или изменившийся снимок останавливает отправку. Gateway освобождает неиспользованный резерв. Worker проверяет возвращённый `modelProfileId` и `fallback_used` до разбора и сохранения результата. |
| Граница | Режим опирается на переданный реестр и технический порт допуска. Штатная интеграция требует проверки живого Run grant и срока на попытке, долговременного бюджета и фактического `RUNNING`. Если отозванный профиль уже записал observed receipt, он остаётся в закрытом режиме до reconciliation. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#точный-профиль-модели-worker) |

## ADR-223 — Приватный HTTP-повтор входа QA

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25/DOC-088 · 2026-11-25 · Implementation Lead |
| Основание | DOC-088, DOC-068 v1.8, DOC-076, NCP-21/22, ADR-222. Повтор использует действующий подписанный `READ_INPUT` и канонический снимок допуска. |
| Подключение | Приватный TLS listener регистрирует `POST /internal/v1/worker-runs/{workerRunId}/input` при явно переданном доверенном resolver параметров и загруженном DOC-007. Сервис предназначен для уже начатого независимого QA. |
| Авторизация | После ar2, nonce и Policy resolver вне DB-транзакции выдаёт срочное подтверждение по хешам grant и envelope. 0098 вместе со снимком получает точные поля живого grant. Backend повторно сверяет receipt, Gate, scope, ресурсы и Result ID. |
| Модель и ответ | Backend сверяет ID, текущие по подтверждению approval и срок, классификацию, egress и версию бюджета. Egress сопоставляется с одноимёнными значениями реестра `LOCAL`/`EXTERNAL`. Лимиты ограничены профилем и сроками. `budgetScope` выводится из Run/grant. Ответ DOC-088 с `no-store` содержит критерии, refs и существующий Result ID при наличии. |
| Активация | Источник допуска, классификация материала и авторизация реального вызова остаются частью штатной композиции. Свежий допуск требуется и для ответа с существующим результатом. Вызов модели требует отдельной проверки текущего профиля, точного grant, управляемой маршрутизации и бюджета. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#приватный-http-повтор-входа-qa) |

## ADR-222 — Повторная выдача сохранённого входа QA

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · 2026-11-24 · Implementation Lead |
| Основание | DOC-002 дополнение §5, DOC-007 v1.1, DOC-088, DOC-068 v1.8, ADR-220 и ADR-221. Повтор того же Run использует сохранённый точный вход. |
| Запись | 0097 добавляет nullable `qa_envelope` в неизменяемый снимок допуска. Канонический Backend-старт сохраняет вход в одной транзакции с переходом, аудитом и Outbox. Триггер сверяет JSON целиком с проекцией Review, утверждённого PlanItem и запечатанного Context QA. |
| Повтор | Сервис принимает подписанный `READ_INPUT`, проверяет nonce и Policy и повторно под блокировками сверяет текущую выдачу, Gate, grant и ресурсы. Функция Worker Backend возвращает точный сохранённый JSON и ID уже записанного результата этого QA Run. |
| Совместимость | Существующие строки сохраняются без заполнения envelope. Сервис выдаёт сохранённый вход только для канонических снимков. Общий resolver реализует прежний допуск к результатам, Notice и checkpoints. |
| Граница | Штатный HTTP-ответ DOC-088, атомарный первый старт под ролью Worker Backend, утверждённые параметры модели и интеграция Temporal остаются открыты. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#повторная-выдача-сохранённого-входа-qa) |

## ADR-221 — Сборка blind-first входа при первом старте QA

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · 2026-11-24 · Implementation Lead |
| Основание | DOC-002 дополнение §5, DOC-007 v1.1, DOC-088 и ADR-220. Первый вход передаёт критерии и ссылки на первичные материалы до сравнения с результатом автора. |
| Решение | В транзакции первого допуска Backend формирует `WorkerRunEnvelope` для сохранённого blind-first Review по точному утверждённому PlanItem и собственному ContextPackageVersion QA. План сверяется по хешу, критерии получают стабильные ID. Ссылки на полные версии берутся из запечатанного контекста и сверяются с grant. |
| Состав | Envelope содержит утверждённые критерии, ссылки и обязательные поля контракта. Для цели используется фиксированная инструкция. Текст результата автора доступен через отдельный процесс disclosure. |
| Первый старт | После финальной проверки Gate встроенный сборщик отдаёт Backend готовый envelope. Подставленный envelope должен совпасть с ним. Старт, снимок 0096, аудит и Outbox фиксируются одной транзакцией. Доставка ответа допустима после внешнего commit. |
| Граница | Следующая интеграция требует provenance первичного текста, точного immutable входа при повторе, разрешённых параметров модели и выполнения под узким DOC-088 listener. Политика отдельного Review с видимостью автора сохраняется через явный disclosure. |
| Проверка | Native receipt и действующая роль API, подмена версии и цели, точный первый старт, отказ Review с условием просмотра автора и отсутствие авторского текста в envelope. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#сборка-blind-first-входа-qa) |

## ADR-220 — Привязка допуска QA к сохранённому Review

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · 2026-11-24 · Implementation Lead |
| Основание | DOC-002 §9, DOC-007 v1.1, DOC-088, DOC-068 v1.8 и ADR-219. Независимый QA использует отдельный Run, собственные ContextPackageVersion и Gate и конкретный Review. |
| Решение | Backend сверяет purpose, роль, родителя, Review и непустой набор evidence. 0096 сохраняет `qa_review_id` в существующем неизменяемом scope 0083. Составной FK связывает ссылку с tenant и reviewer, SQL сверяет lineage и контекст. |
| Первый старт и повтор | Защищённый Plan v2 требует снимок с тем же assignment, evaluation и Context. Существующий защищённый resolver повтора требует этот снимок у независимого QA. Полномочия SQL и публичные ответы сохраняют прежний объём. |
| Данные | Миграция добавляет nullable ссылку и сохраняет прежние снимки. Для сохранённого до 0096 native QA без привязки защищённый повтор закрыт. Обычные Run и прямые доверенные Backend-пути сохраняют прежний порядок. |
| Обоснование | Выводить QA из WorkerRole недостаточно. Неизменяемая запись Review связывает reviewer с конкретным результатом автора и позволяет переиспользовать допуск того же Run при повторе. Снимок хранит только ссылку, содержимое автора остаётся на сервере. |
| Граница | Формирование blind-first входа и штатная выдача по подписанному `READ_INPUT` остаются отдельными задачами. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#привязка-защищённого-допуска-qa-к-review) |

## ADR-219 — Результат независимого QA из LangGraph

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · 2026-11-24 · Implementation Lead |
| Основание | DOC-002 §9 определяет четыре исхода QA. DOC-007 v1.1 и DOC-088 уже поддерживают `WorkerResult.outcome`. Запись независимых findings по 0075 принимает `COMPLETED` с точным evidence. |
| Решение | Выбирать строгий QA draft для `INDEPENDENT_QA` с ролью `QUALITY_ASSURANCE`. Требовать однозначный `outcome` и ссылки на полные версии из назначенного контекста. Отклонять `PASS` с блокерами. |
| Обоснование | Общий draft отклонял `outcome`, а вопросы и ограничения автоматически давали `PARTIAL`. Выполненная независимая проверка может завершиться с отрицательным итогом, запросом уточнения или невозможностью подтвердить критерий. |
| Совместимость | Публичные и приватные контракты, события и данные сохраняют форму. Общий draft сохраняет обычные правила статусов. Worker использует тот же gateway, Backend Result и checkpoint с ID. |
| Граница | Штатное назначение через Temporal и серверная привязка `runPurpose`, родителя и `reviewId` к тому же сохранённому Review в DOC-088 остаются открыты. |
| Проверки | Все четыре outcome, отсутствие или подмена evidence, неоднозначный JSON, несовместимая роль, ранний отказ и повтор после записи результата. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#результат-независимого-qa-из-langgraph) |

## ADR-218 — Решение о доработке после Manager Review в STANDARD

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · ответственный Implementation Lead |
| Дата и контекст | 2026-11-24. Переход 0094 требовал сохранённый QA finding. Это оставляло `STANDARD` без отдельного evidence решения о доработке. |
| Основание | DOC-006 §9 выделяет Manager Review для `STANDARD`. DOC-055 §E и DOC-061 связывают новый Run с точным решением о доработке. ADR-029 разрешает автономное решение при детерминированном `LOW`. |
| Решение | 0095 хранит отдельный неизменяемый Manager Review для исходных Run, Result и ContextPackageVersion. Review требует сохранённую отрицательную Verification для `STANDARD` и `LOW`, точные evidence refs, коды причин и идентичность Manager. Обязательный QA, существенное разногласие и зарезервированные полномочия исключают этот путь. |
| Обоснование | Ссылка только на Verification теряет автора Review и проверенные причины. Хранение Manager Review в таблице QA связывало бы его с отдельным QA Run и меняло смысл этого контракта. Отдельная запись сохраняет роли и позволяет использовать действующий терминальный переход. |
| Актуальность | Запись оценки, назначение QA и решение сериализуются на исходном Run. В момент записи Review и терминального перехода PostgreSQL блокирует активные ресурсы запечатанного контекста. Новая оценка или назначение QA блокируют использование прежнего Manager Review. |
| Совместимость | Действующие HTTP и события сохраняют форму. `details.reviewId` указывает на точное Review. Сохранённый QA finding остаётся допустимым при совпадении идентификаторов. Прежние оценки сохраняются без создания Review задним числом. |
| Граница | Доверенный Backend передаёт аутентифицированного Manager и сохранённую оценку. Штатный источник детерминированного риска и Policy, доставка команды из Manager Runtime и планирование в Temporal остаются открыты. |
| Проверки | PostgreSQL под реальной Backend-ролью, RLS, конкурирующая SQL-запись, архивирование evidence до записи и до решения, коллизия с QA, upgrade и schema drift. |

## ADR-217 — Транзакционная запись решения о доработке

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · ответственный Implementation Lead |
| Основание | DOC-006 и DOC-055 разделяют решение Manager и findings QA. DOC-061 требует точный факт `worker_run.rework_required`. |
| Решение | 0094 проверяет существующий Backend переход из `REVIEW_PENDING`/`QA_PENDING`. Терминальный факт требует явного актора Manager, прежний immutable Result, точный Review и уже записанные findings. |
| Атомарность | Немедленная проверка связывает историю с проекцией и уже доступным evidence. Отложенный owner-trigger сверяет переход, прежнее время старта и точный project Outbox и записывает аудит. Сбой любого шага откатывает решение. |
| Переиспользование | Scoped invoker-предикат Review общий с созданием нового Run по 0093. Forward migration заменяет точный фрагмент функции, сохраняя её OID и полномочия. |
| Совместимость | Прежняя история сохраняется. Новый путь относится к QA-backed Review в доверенном Backend. Поле `reviewId` хранит каноническую ссылку решения. |
| Граница | Runtime Manager, отдельный Manager Review для STANDARD и планирование rework остаются открыты. QA finding служит доказательством для отдельной команды Manager. |
| Проверки | PostgreSQL, откат аудита, подмена Outbox, попытка переписать старт, поздние findings, будущая дата, чужой актор, migration и ACL. |

## ADR-216 — Новый Run для подтверждённой доработки

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S25 · ответственный Implementation Lead |
| Основание | DOC-055 §E требует отдельный Run после `REWORK_REQUIRED` со ссылками на замечания. DOC-061 описывает исходное решение и событие `worker_run.derived`. ADR-034 требует новую корневую Operation и производную Task после завершённой Operation. |
| Решение | 0093 привязывает новый `REWORK` к точному терминальному событию, неизменяемому WorkerResult и доступной в Backend записи Review с findings. Выбор события выполняет PostgreSQL. Старые строки сохраняют прежнюю историю и пустую новую ссылку. |
| Атомарность | Репозиторий записывает `created` и `derived` в историю и один проектный поток Outbox. Отложенный узкий owner-trigger сверяет точную запись Outbox и фиксирует аудит. |
| Безопасность | Tenant, Task и Operation сверяются сервером. При завершённой Operation целевая должна быть новой корневой. Incoming Run создаётся без Gate, результата, Envelope или Workflow. Worker и Manager Runtime сохраняют существующие SQL и API-полномочия. |
| Граница | Реализован путь после сохранённого QA-backed Review. Штатный producer решения `REWORK_REQUIRED`, отдельный Manager Review без независимой QA и планирование в Temporal остаются открыты. |
| Проверки | PostgreSQL, миграции и роли, собственные Gate и Result, неправильная ссылка или отсутствующие findings, дочерняя Operation, отсутствие Outbox и откат аудита. |

## ADR-215 — Общий лимит незакрытых заявок координации

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S24 · ответственный Implementation Lead |
| Основание | DOC-006 §5 требует ограничивать число незакрытых заявок. Backend и подписанный DOC-088 используют один лимит на исходный Run. |
| Решение | 0092 использует один счётчик PostgreSQL под существующей блокировкой исходного Run. Он исключает `REJECT`, `DENY` и успешное завершение с привязкой 0080, точным Gate, терминальным событием 0091 и тем же immutable WorkerResult. |
| Обоснование | Обе точки входа видят одинаковый набор фактов независимо от состояния доставки Outbox. Частичный результат, неподтверждённые исходы и завершение без маркера 0091 сохраняют место занятым. |
| Совместимость | Миграция заменяет только выражение счётчика в защищённой 0089. Сигнатура, owner, ACL, параметры и остальные проверки сохраняются. История и лимиты конфигурации сохраняются. |
| Контроль | Счётчик `SECURITY INVOKER` использует существующие RLS и точный tenant/Run. Его может вызвать Backend API. Worker вызывает прежний узкий definer, который передаёт уже проверенный scope. |
| Проверки | PostgreSQL, подписанный intake, конкуренция обоих путей, `PARTIAL`, откат, повторы, RLS, upgrade 0091 и schema drift. |

## ADR-214 — Успешное завершение координации из истории WorkerRun

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S24 · ответственный Implementation Lead |
| Нормативная база | DOC-002, DOC-006, DOC-008 v1.7 и DOC-061. Coordination completion отражает уже принятый результат производного запуска. |
| Решение | 0091 связывает событие `worker_run.completed`, текущую терминальную проекцию, точный Gate одобренного дочернего Run и неизменяемый WorkerResult, ранее зарегистрированный через `result_submitted`. При совпадении фактов и статусе результата `COMPLETED` запись completion Outbox и аудит атомарны. |
| Обоснование | Прямая проекция исходного события проверяема по неизменяемым данным с доступом доверенного Backend. Она не требует нового решения, доступа к Worker receipts или сетевого вызова. Несовпадение фактов откатывает завершение связанного Run. |
| Совместимость | Nullable идентификатор в истории WorkerRun. Для новых событий версия продолжает сохранённые факты заявки и решений. Старые строки сохраняются. Если у заявки нет потока, новое успешное завершение получает аудит. |
| Граница | Результат `PARTIAL` и остальные исходы требуют дальнейшей проработки жизненного цикла. Лимиты outstanding и авторизация использования результата родителем сохраняют существующую семантику. |
| Проверки | Профильные тесты PostgreSQL, tenant/RLS и подмена, атомарный откат аудита, canonical AsyncAPI и миграция с 0090. |

## ADR-213 — События решений по заявке координации

| Поле | Решение |
|---|---|
| Статус | ACCEPTED · технический срез S24 · ответственный Implementation Lead |
| Контекст | DOC-006 разделяет решения Manager и Policy. DOC-008 v1.7 определяет событие `aires.worker.coordination.decision_recorded.v1`. |
| Решение | 0090 добавляет два факта в существующий поток `requested_event_id`. Решение Manager получает sequence 2 и `PENDING`. Этот код означает отсутствие записи Policy, в том числе для `REJECT` и `NEEDS_CLARIFICATION`. Отдельное решение Policy получает sequence 3. |
| Совместимость | Если решение Manager появилось до 0090 в существующем потоке, новый факт Policy получает sequence 2. Запросы без потока сохраняют аудит новых решений. Миграция добавляет nullable поля и сохраняет существующую историю. |
| Обоснование | Порядок выводится из неизменяемых строк решений, независимо от хранения записей доставки. UUID и время события выделяет PostgreSQL. |
| Контроль | Решение, аудит и Outbox атомарны. Deferred guard точно сверяет tenant, идентичность и метаданные. В событие входят только идентификаторы заявки и проекта, вердикты и версия. |
| Граница | Проверки живых Run/Gate/grant и допустимых исходов выполняет доверенный Backend. Доставка `aires.project.events`, чтение заявки и запись штатным Manager Runtime требуют подключения и NCP-24. |
| Проверки | PostgreSQL empty/upgrade, schema drift, tenant/forgery, порядок выдачи, повтор, откат аудита и отклонение несвязанного ALLOW. |

## ADR-212 — Вложенная заявка из защищённого WorkerNotice

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, технический срез S23/S24 по DOC-007/088 и NCP-21/22 |
| Контекст | DOC-088 включает три вида вложенных заявок. Receipt должен подтверждать сохранение заявки и связанного Notice. |
| Допуск | Тот же `STORE_NOTICE`, проверенные ar2, nonce, Policy, актуальный receipt, Gate и grant. Новая заявка требует `RUNNING`, точную привязку Task/Epic и evidence из допущенного входа. Начало лимита возраста фиксирует Backend до Policy. Depth, outstanding, циклы и семантические повторы проверяются под блокировкой исходного Run. Лимиты вложенного приёма задаются явно в композиции listener. |
| Запись | 0089 связывает immutable Notice с точной заявкой по составному FK и одновременно записывает заявку `REQUESTED`, Notice, receipt, Outbox и два аудита. Отложенная сверка Outbox выполняется внутри узкой owner-команды. Внешние HMAC и внутренний ID/ключ проверяются отдельно. После Result доступен прежний receipt при сохранённых полномочиях. |
| Совместимость | Форматы API и событий прежние. Обычные Notice сохраняют пустую ссылку на заявку. Прямых прав на таблицы и действий Manager не добавлено. |
| Граница | Срез проверяет приём в изолированной сборке. По умолчанию вложенный приём отключён. Штатные первый Worker-вход, доставка и действия Manager зависят от S22/S23, NCP-23 и NCP-24. |

## ADR-211 — Событие сохранённой заявки координации

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, технический срез S24 |
| Основание | DOC-006 требует передать заявку на рассмотрение Manager. DOC-008 содержит `aires.worker.coordination.requested.v1` с закрытой схемой метаданных `data`. |
| Хранение | 0088 использует immutable строку `REQUESTED` как исходную историю первого события. База выделяет глобальный UUID события и потока, сохраняя клиентский ID заявки в её исходном Run scope. Заявка, событие Outbox и аудит принимаются одной транзакцией действующего Backend. |
| Контроль | Отдельный deferred guard сверяет точный tenant, Run → Task → Epic, идентификатор и полный envelope. Остальные Outbox routes используют прежний backstop. Существующие права и RLS применяются к обеим сторонам. |
| Совместимость | Событие использует канонический legacy `$ref` / `allOf`. Валидатор регистрирует точный тип. Старые заявки сохраняются без сгенерированных задним числом событий. Публичные и приватные API сохраняют форматы. |
| Граница | Готова долговечная публикация в Outbox существующего Backend writer. Чтение точной заявки и запись решения Manager Runtime требуют отдельного согласования NCP-24. До сквозного подключения вложенная форма DOC-088 остаётся закрыта. |

## ADR-210 — Защищённая запись WorkerNotice

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED для технического среза S23 в рамках DOC-007, DOC-088 и NCP-21/22 |
| Контекст | Worker должен сообщать о препятствии или риске под собственной допущенной попыткой. Receipt подтверждает сохранение уведомления. Заявки S24 требуют отдельной записи и доставки Manager. |
| Допуск | Приватный POST связывает ar2, nonce, действие, байты запроса и последнюю выдачу Activity. Policy проверяет собственный активный grant. SQL перечитывает Gate, grant и точные evidence refs под блокировками. Новый Notice принимается в `STARTING` после зафиксированного допуска и в `RUNNING`. После фиксации Result доступен точный повтор ранее записанного Notice. |
| Запись | 0087 добавляет immutable Notice и receipt с FORCE RLS. PostgreSQL разрешает только две точечные функции выделенной Backend-роли. В одной транзакции фиксируются Notice, receipt и аудит с идентификаторами и correlation. Ключ и точное подписанное тело связываются отдельными HMAC с `key_id`. Прямых прав на таблицы у runtime-ролей нет. |
| Совместимость | Существующий DOC-088 и публичные контракты сохраняют форматы. Приватный listener включает метод явным параметром с DOC-007 и keyring. Для безопасной ротации нужны перекрывающиеся ключи до завершения активных Run, использовавших прежний ключ. |
| Граница | Поддержаны семь типов Notice. Вложенные заявки S24 получают отказ до сохранения. Отдельный общий тип `WorkerNotice` события отсутствует в DOC-008. Состояние WorkerRun подтверждается его отдельным lifecycle. |

## ADR-209 — Точная сверка сохранённой оценки READY

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED для технического среза S22 |
| Основание | DOC-055 §3.2–3.4 и OD-22. Одинаковый итог `READY` допускает разные вердикты условных проверок. Для первого старта требуется сверка с точной готовой оценкой. |
| Хранение | 0086 добавляет версионированный снимок ссылок, хешей и версий к завершённой `READY`-оценке. Снимок, вердикты, ссылки Manager, указатель WorkerRun, события и аудит записываются одной транзакцией. Действующие RLS и запрет изменения истории распространяются на новую колонку. |
| Финальная проверка | При выдаче lease и перед первым стартом Plan v2 Backend под блокировками восстанавливает текущую сохранённую оценку и сопоставляет её с новым вычислением trusted caller. Изменение даже одного вердикта при одинаковом `READY`, отсутствие снимка или устаревшая оценка требуют новой оценки. |
| Совместимость | Формат хеша, DOC-088, публичные DTO и события сохраняют совместимость. Старые строки сохраняются с `NULL`. Plan v1 продолжает прежнюю ветку допуска. |
| Граница | Запись служит доказательством прошлой оценки. Для штатного первого `READ_INPUT` нужны живые источники проверок и отдельная оценка Manager. Передача назначения в штатный Plan v2 зависит от NCP-23. |

## ADR-208 — Допущенный input scope и атомарная приёмка WorkerResult

| Поле | Решение |
|---|---|
| Статус | ACCEPTED для технического среза S23 в рамках NCP-21/22 |
| Основание | DOC-007 v1.1, DOC-055, DOC-061 и DOC-088. Результат должен принадлежать точному Run, ранее допущенному набору evidence и закреплённой схеме. |
| Input scope | 0083 сохраняет только ссылки из валидированного envelope в транзакции первого старта. Сверяются tenant, assignment, Gate, Context и grant. PostgreSQL блокирует архивирование корневых ресурсов до commit и отклоняет отдельную запись scope без старта. |
| Запись | 0084 и 0085 фиксируют immutable Result, receipt с HMAC-допуском ключей и отпечатком тела, состояние `RESULT_SUBMITTED`, событие, Outbox и аудит одной транзакцией под выделенной ролью Backend. DOC-007 и закреплённая output schema проверяются до SQL-эффекта, SQL повторно сверяет факты и ссылки. |
| Совместимость | Добавлены внутренние таблицы и закрытые функции. Поддерживаются повторы с новым nonce и тем же телом. Legacy записи сохраняют действующие пути. Приватный маршрут DOC-088 включается явной настройкой schema registry и keyring. |
| Ограничение | Первый штатный `READ_INPUT`, полный источник живых фактов Gate и штатная передача dispatch в Plan v2 остаются открытыми. Допустимый scope результата сейчас содержит точные whole-version evidence. Proposal targets, payload refs и tool execution требуют собственных доверенных источников допуска. |

## ADR-207 — Авторизация команды сохранения WorkerResult

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, техническая граница S23 |
| Основание | NCP-21/22, DOC-088 `STORE_RESULT`, DOC-007 v1.1. Для отправки результата требуется та же последняя нативная попытка, что и для чтения входа, с отдельным разрешением на действие. |
| Решение | 0082 вводит фиксированный matcher для `worker_run.store_result` под отдельной Backend-ролью. Тело и артефакт авторизации связываются хешем. После Policy повторяются ровно те же проверки под блокировками. Существующий результат доступен по точной серверной ссылке для обработки повтора. |
| Граница | Сам matcher не записывает результат. Для защищённой команды нужны точный `WorkerResultScope` первого входа, output-schema и idempotency в одной транзакции. |

## ADR-206 — Независимый Review и верификация точного WorkerResult

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S25, технический срез |
| Решение | 0075 выделяет неизменяемые записи Review, QA findings и первого доступа к результату автора. QA требует отдельный Run и его допуск по Gate, точные версии evidence из sealed Context и проверяемый порядок раскрытия. 0078 отдельно сохраняет итоги верификации с аудитом. Детерминированный LOW и явные Policy/evidence требуются для самостоятельного урегулирования Manager по ADR-029. |
| Граница | Сохраняются прежние Review версий требований и артефактов. Запуск QA, первичная сборка blind Context и применение результата относятся к интеграции. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md). |

## ADR-205 — Хранение запросов координации и допуск производного Run

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S24, технический срез |
| Решение | 0076 хранит точный запрос и отдельные неизменяемые решения Manager и Policy. Backend проверяет живой исходный Run, nonce через верхний слой, точный idempotency fingerprint, ACL и лимиты. Каноническая связь производного Run оформляется отдельно с собственными контекстом, grant, бюджетом, Gate и lease. |
| Граница | Предварительные функции не предоставляют Worker-to-Worker вызов. Штатный жизненный цикл, Outbox и запуск через Temporal остаются частью интеграции. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md). |

## ADR-204 — Долговременные лимиты модели для Run и продукта

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S22/S23, технический срез |
| Решение | 0073 хранит неизменяемые ограничения Run, резервы и их расчёт. 0079 реализует общую границу OD-21 для Manager и Worker. Текущий UTC-месяц берётся из PostgreSQL. Открытый резерв учитывается после смены месяца, а позднее положительное списание учитывается консервативно. 0081 связывает обе записи одним ID в одной транзакции и запрещает отдельное закрытие одного уровня общего резерва. |
| Граница | Product ledger не выдаёт допуск профиля, классификации и внешнего вызова. Приёмка нужна на фактически настроенном gateway с подтверждённой моделью. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03). |

## ADR-203 — Checkpoint broker для назначенного WorkerRun

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S23, изолированный runtime |
| Решение | Четыре DOC-088 checkpoint-действия требуют привязанный к последней попытке ar2, nonce, нужный grant, текущую Policy и повторную проверку под блокировками (0077). Checkpointer использует выделенную PostgreSQL роль и таблицы `langgraph`. Идемпотентность и tenant-аудит успеха фиксируются с эффектом. Клиент ожидает commit checkpoint перед отправкой pending writes. Тот же подписанный транспорт используется для чтения входа и отправки результата. |
| Граница | Брокер принимает состояние текущего графа и только подтверждённый `result_id`. Подключение listener/Worker executor в штатной топологии и единая приёмка относятся к G03. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03). |

## ADR-202 — Точные ресурсы Worker Context и дополнительные факты Gate

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S22/S23 |
| Решение | Действующий грант для Worker input называет sealed ContextPackageVersion и каждую версию в нём. Ресурсы записываются как `v1:<kind>:<version UUID>`. Policy подтверждает hash manifest и метаданные версий. 0074 перед эффектом блокирует родительские ресурсы и проверяет их активность. Выдача lease Plan v2 подтверждает evidence Manager в точном контексте и привязку отдельного Run бюджета. |
| Граница | Проверки метаданных применяются перед выдачей содержимого. Допуск модели, egress и `sourceExcerpts` требуют отдельной композиции. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03). |

## ADR-201 — Обязательная проверка Policy на входе Worker

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S23 |
| Основание | NCP-21/22 и DOC-088 требуют текущие Policy, Gate и grant для `worker_run.read_input`. IAM §6–7 ограничивает действие точным назначенным ресурсом. |
| Решение | 0072 возвращает Worker Backend только подтверждённые ссылки Task, WorkerDefinition, ContextPackageVersion, хеш grant и его версию Policy. Обе ветки после проверки ar2 и nonce вызывают обязательный `PolicyDecisionPort` вне DB-транзакции. Допускается `ALLOW` той же версии, что закреплена в grant и Gate. Финальный Worker UoW перечитывает факты после блокировок и связывает их с тем же назначением, receipt и подписанным сроком. |
| Приёмка | Узкий `EXECUTE`, закрытые ошибки и точная привязка проверяются локально. Штатной выдаче входа ещё нужны production Policy для ACL точного контекста, финальный Gate и атомарная команда старта с аудитом. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-201--проверка-policy-на-входе-worker). |

## ADR-200 — Сверка текущего Run grant при выдаче dispatch lease

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S22/S23 |
| Основание | DOC-055 §3.5 и NCP-22 требуют действующий точный grant при финальной проверке. Защищённый Plan v2 проверял запись grant при назначении Activity, а выдача lease могла пройти с отозванным grant. |
| Решение | Для Plan v2 `GateSnapshot` включает точный Run grant. Его ID и scope hash входят в digest оценки и сверяются с сохранённой ссылкой и живой PostgreSQL-записью. Backend сверяет tenant, Run, версию Policy и право `read_input`, берёт `FOR SHARE` против отзыва и ограничивает lease сроками grant и Run. Первый старт повторно использует эту проверку. |
| Совместимость | Digest прежних snapshot без точного grant сохраняется. Для защищённого Plan v2 оценку без точного grant нужно пересчитать. Plan v1 использует действующий путь. Сверка PostgreSQL дополняет текущие вердикты доверенного Backend. Применение живой worker Policy и запись старта под отдельной ролью остаются в scope. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-200--проверка-run-grant-при-выдаче-lease). |

## ADR-199 — Транзакционная проверка первого входа Worker

| Поле | Решение |
|---|---|
| Статус | IMPLEMENTED, S23 · 2026-11-24 |
| Основание | NCP-22, DOC-055 §3.5, дополнение v1.8 к DOC-068 и DOC-088. Предварительный resolver 0068 может устареть до первого старта. |
| Решение | 0071 в коротком `READ COMMITTED` UoW блокирует точное назначение, Operation, версию WorkerDefinition, Run, Task, dispatch и grant. После ожидания повторяет 0068. Backend сверяет tenant, correlation и весь lease с результатом подписанного запроса. |
| Граница | Выделенная Worker Backend-роль получает один `EXECUTE`. Функция возвращает метаданные, оставляет состояние и аудит без записей и не выдаёт payload. Финальный Gate и атомарная запись первого старта под этой ролью остаются в scope S23. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-199--транзакционная-проверка-первого-входа). |

## ADR-198 — Транзакционная проверка повторного входа Worker

| Поле | Значение |
|---|---|
| Статус | ACCEPTED для технического среза S23 в рамках NCP-21/22, 2026-11-24. |
| Основание | DOC-055 §3.5–3.7, DOC-068 v1.8, ADR-195–197. |
| Решение | 0070 подтверждает точную выдачу до блокировок и повторно вызывает 0069 после ожидания. Worker Backend получает свежий Result ID либо отказ при отзыве grant, замене receipt, отмене или истечении ar2. |
| Порядок | Parent assignment → Operation → shared advisory Definition → Run и Task → dispatch и grant. Конкурирующие Result и evaluation используют блокировку Run, native issuance использует блокировку dispatch. |
| Транзакция | `READ COMMITTED` обязателен для свежего снимка после блокировки. Backend сохраняет блокировки до завершения короткого UoW. Фактическое чтение входа для DOC-088 должно происходить в том же UoW. Policy и остальные сетевые вызовы выполняются до блокировок. |
| Полномочия | Отдельный SECURITY DEFINER с EXECUTE только Worker Backend-группе. Возвращаются метаданные, записи домена сохраняются. |
| Ограничение | Приёмка штатного HTTP и первого старта под той же ролью продолжается. Идемпотентность модельного эффекта после завершения транзакции проверяется отдельно. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-198--транзакционная-проверка-повторного-входа). |

## ADR-197 — Повторный вход Worker после состоявшегося старта

| Поле | Значение |
|---|---|
| Статус | ACCEPTED для технического среза S23 в рамках NCP-21/22, 2026-11-24. |
| Основание | DOC-055 §3.5–3.7, DOC-068 v1.8, DOC-088 `existingResultId`, ADR-195/196. |
| Повтор | Backend проверяет подпись и потребляет один nonce на запрос. 0069 разрешает повтор WorkerRun в `STARTING`, `RUNNING` или `RESULT_SUBMITTED` для запущенной актуальной evaluation и последней выданной попытки. Тип результата Backend отличает повтор от первого входа. |
| Полномочия | Resolver доступен только Worker Backend и сверяет tenant, Workflow Run, Activity, Task version, READY, scope grant, срок ar2 и дедлайн. Отмена, изменённая Task, superseded/stale Gate и отзыв закрывают доступ. Исторический lease подтверждает хеш состоявшегося допуска, его срок применяется к первому старту. |
| Результат | Сохранённый Result проверяется по WorkerRun, tenant и версии контракта. Возвращается его ID. При `RESULT_SUBMITTED` существование точной записи обязательно. Resolver читает метаданные. |
| Интеграция | До передачи входа финальная команда повторяет проверки полномочий и наличия Result. Подключение HTTP и предотвращение повторного модельного вызова при конкурентной записи результата требуют отдельной проверки. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-197--повторный-вход-worker-после-старта). |

## ADR-196 — Подписанное подтверждение попытки для входа Worker

| Поле | Значение |
|---|---|
| Статус | ACCEPTED для технического среза S23 в рамках NCP-21/22, 2026-11-24. |
| Приватный ar2 | Для действия `worker_run.read_input` отдельный Worker signer добавляет обязательный `taskTokenSha256`. Значение — 64 строчных hex-символа SHA-256 токена, полученного из текущей Activity. Подпись связывает digest с методом, путём, телом, assignment, nonce и сроком. Для остальных Worker действий действует прежний набор claims. |
| DOC-088 | `ScopedRequest` передаёт четыре UUID, а WorkerRun берётся из подписанного пути. Формат доказательства надо отразить в версионированном WORKING контракте перед подключением HTTP-маршрута. |
| Проверка Backend | Отдельный ключ и audience Worker, точное совпадение assignment claim с телом, одноразовое потребление nonce. 0068 разрешает только актуальную native выдачу и возвращает tenant, correlation и точный lease. Backend переносит проверенный срок ar2 к последующей команде. |
| Полномочия | Точечный EXECUTE доступен только Worker Backend-группе. Сверяются Plan v2, Gate, latest receipt, `worker_run.read_input`, grant и срок lease. PostgreSQL login и hostssl для этой роли совместно включены в изолированной сетевой фикстуре. |
| Продолжение | В HTTP-команде первый старт повторно сверяет Gate, receipt и срок ar2 после блокировок. Повторный вход для уже начатого Run требует отдельной проверки действующих полномочий. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-196--подписанная-проверка-попытки-worker). |

## ADR-195 — Выдача Activity при первом старте Plan v2 WorkerRun

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope NCP-22, 2026-11-24. |
| Основание | DOC-055 §3.5, DOC-068 v1.8, ADR-189, ADR-192–194. |
| Решение | 0067 проверяет первое заполнение `started_with_readiness_evaluation_id` у Plan v2. Backend передаёт ID Worker dispatch и SHA-256 токена выдачи в пределах одной транзакции с финальным Gate. PostgreSQL проверяет принадлежность назначения и последней попытки, действие grant `worker_run.read_input`, bound Workflow Run, Activity, lease и актуальность доменного состояния. |
| Конкуренция | Выдача следующей попытки и первый старт сериализуются по одной записи dispatch. Старт повторно читает receipt после блокировки. Блокировки grant и parent assignment сериализуют отзыв. Срок lease ограничен действием grant и дедлайном Run. |
| Безопасность | Owner trigger работает с закреплённым `search_path`. Его прямой EXECUTE закрыт для runtime. Доказательство выдачи не включается в Operation/WorkerRun events, Outbox или audit. |
| Совместимость | Plan v1 проходит ранее действующую проверку Gate. Миграция добавляет trigger и не переписывает существующие Run и receipts. |
| Интеграция | Текущий DOC-088 ScopedRequest содержит ссылки назначения. Для HTTP-входа требуется подписанное доказательство точной попытки и транзакционная команда в пределах Worker Backend-роли. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-195--выдача-activity-и-первый-старт). |

## ADR-194 — Контракт Plan Workflow v2 для защищённой Worker Activity

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope NCP-22, 2026-11-24. |
| Основание | ADR-129 §2.3, ADR-192/193, G-107. |
| Версия | PostgreSQL хранит неизменяемый major вместе с хешем входа. Допустимы Manager v1, Plan v1 и Plan v2. Имя Workflow, очередь и схема события Outbox v1 общие для обеих версий Plan. |
| Старт | Outbox ссылается на назначение. Backend восстанавливает версию и сверяет полный digest в tenant scope. Native frontend проверяет версию, первый event и точный Run при каждом ответе Start. |
| Полномочия | Выдача нового Worker dispatch и native ScheduleActivity требуют Plan v2 и действующий Gate/grant. В 0066 точечный EXECUTE сохраняется. Сверка статуса и отмена используют точный привязанный Run. |
| Recovery | Повторная доставка Start после потери ответа привязывает исходный Run. После ACK закрытый Plan v2 без подтверждённого доменного исхода остаётся на сверке с `DOMAIN_OUTCOME_REQUIRED`. |
| Порядок включения | 0066, совместимые Backend и frontend, затем штатная ветка Plan v2 после готовности live Gate/grant, DOC-088 и reconciliation. Текущая подготовка утверждённых планов выбирает v1. |
| Evidence | PostgreSQL upgrade и ACL, проверки WORKING OpenAPI, Go и защищённый Compose с повторным Start и replay. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-194--контракт-plan-workflow-v2). |

## ADR-193 — Native Temporal Worker Activity и heartbeat

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope NCP-22, 2026-11-24. Интеграция транспорта S23. |
| Основание | ADR-129 §§2, 4, NCP-22 и ADR-192. |
| Команда | Действующий Plan Workflow Task может добавить одну `execute_worker_run` в `ai-res-workers` после проверки актуального назначения Backend. Worker input состоит из пяти UUID. Eager execution, перенаправление очереди, произвольные headers и незакреплённая SDK versioning metadata отклоняются. |
| Повторы | Общее время ограничено действующим потолком native команды. Число попыток конечно, явно заданный интервал не меньше стандартной секунды Temporal. Конкретная политика Run остаётся в producer и grant. |
| Выдача | Проверенный Worker SAN может опрашивать только свою Activity queue. Native сравнивает исходный токен с реальным poll response и сохраняет receipt до ответа. `DescribeNamespace` ограничен одним namespace для проверки при старте SDK. |
| Ответы | Completion сверяет WorkerRun с Activity ID и передаёт Backend только метаданные исходного токена и WorkerResult ID. Failure нормализуется к фиксированным кодам SDK и Backend. Cancel/heartbeat принимают только пустой details. 0065 требует действующий grant для heartbeat и точную последнюю попытку. |
| Отказ | Недоступность обязательного verifier возвращается как unavailable. Точный отказ Backend остаётся запретом. Временные метаданные не берутся из Runtime. |
| Совместимость | WORKING private OpenAPI v1.4.0 добавляет `HEARTBEAT` в native reply. Действующие реализации Plan Workflow сохраняют историю команд. Runtime producer, DOC-088 first entry, nested cancellation и проверка экспорта токенов остаются условиями включения. |
| Evidence | Pinned Go, PostgreSQL, OpenAPI и изолированный Compose-тест со штатным SDK и синтетическим producer. [Отчёт](increments/S23_worker_run_lifecycle_langgraph_REPORT.md). |

## ADR-192 — Допуск и журнал выдачи Worker Activity

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope NCP-22, 2026-11-24. Backend срез. |
| Основание | ADR-129, ADR-189, DOC-068 v1.8 и DOC-088. |
| Допуск | 0063 сохраняет версию Policy, хеш выданного scope и срок grant. Backend запрашивает Policy для точного WorkerRun и scope до открытия транзакции. Закрытая native-команда принимает только назначение действующего Plan Workflow Run, текущий READY evaluation, lease и grant. |
| Выдача | 0064 хранит digest токена, расписанное событие и номер попытки. Регистрация сериализуется по назначению. Следующая попытка после первого старта требует то же событие, started evaluation и действующий grant. |
| Ответ | Frontend подтверждает текущую выдачу по digest. После записи результата можно подтвердить его точный ref после отзыва grant. Такое подтверждение возвращает метаданные о записи и не даёт разрешения на новую выдачу или доменную запись. Temporal сохраняет проверку актуального attempt. |
| Права и совместимость | Метаданные доступны native Backend через точечный EXECUTE, запись получения grant остаётся у доверенного Backend API. Три добавочных ar2 маршрута в частном WORKING OpenAPI v1.3.0. Имеющиеся Manager контракты и записи аудита совместимы. |
| Приёмка | Подключение Go frontend, версионированной Plan-ветки, выдачи grant живым Policy, первого старта, checkpoint broker и recovery входит в продолжение S23. [Отчёт](increments/S23_worker_run_lifecycle_langgraph_REPORT.md). |

## ADR-191 — Доказательства для утверждений WorkerResult

| Поле | Значение |
|---|---|
| Статус | ACCEPTED по делегированию владельца, 2026-11-24. Закрывает G-134. |
| Основание | DOC-002 §9, DOC-007 v1.1, ADR-101 и NCP-04. |
| Правило | Каждая запись `FACT` (проверяемое наблюдение), `SOURCE_ASSERTION` (утверждение конкретного источника) и `CONCLUSION` (вывод из доказательств) содержит хотя бы одну ссылку из допустимого контекста запуска. `HYPOTHESIS`, `ASSUMPTION` и `UNKNOWN` допускают пустой массив `evidenceRefs`. |
| Проверка | Worker получает правило в системном сообщении. Существующий валидатор требует ссылки при приёме и чтении downstream, а Backend проверяет принадлежность ссылок назначенному запуску. Manager и QA оценивают, поддерживают ли материалы конкретное утверждение. |
| Совместимость | Используется wire-контракт DOC-007 v1.1 и уже действующий прикладной валидатор. |
| Альтернатива | Разрешать все типы без ссылки. Проверяющий в таком случае вынужден восстанавливать происхождение утверждения. |
| Evidence | [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md) и проверки Worker reasoning, Worker Contracts и PostgreSQL result ingress. |

## ADR-190 — PostgreSQL-роль Worker Backend и одноразовый ar2 nonce

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope NCP-22, вариант A утверждён владельцем 2026-11-24. |
| Основание | DOC-068 v1.8, DOC-088, NCP-21/22 и ADR-129. |
| Роль | `ai_res_worker_platform_api` и отдельная NOLOGIN-группа. Backend наследует только выделенные права группы без ADMIN/SET. Без подготовленных credentials provisioning оставляет login закрытым. |
| Решение | Миграция 0062 расширяет допустимый issuer общей таблицы nonce и добавляет owner INSERT policy только для Worker. Узкая функция фиксирует issuer Worker, потребляет UUID один раз и проверяет срок после конкурентной вставки. EXECUTE принадлежит выделенной группе. Manager сохраняет свой набор issuer по 0054. |
| Альтернатива | Вариант B использовал бы общий Backend principal. Это упростило бы provisioning и увеличило бы число полномочий под одной ролью. |
| Совместимость | `make migrate` сначала повторяет provisioning и затем запускает Alembic с обновлённым образом. Legacy nonce сохраняются. Миграция не выдаёт Worker-роли доступ к доменным таблицам. |
| Приёмка | PostgreSQL replay, expiry, смешанные роли, обновление и drift audit. Подключение private listener и native Activity требует остальных команд и сквозных проверок S23. |

## ADR-189 — Повторный допуск в транзакции первого старта WorkerRun

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope S22/S23, Implementation Lead, 2026-11-24. |
| Основание | DOC-055 v1.7 §3.3–3.7, DOC-002 §§6.3, 7.3, ADR-129, ADR-187, G-119. |
| Контекст | Ранее выданный lease оставался действующим после отказа повторной проверки. Ограничение открытой Operation допускало вставку WorkerRun при `CANCEL_REQUESTED`. |
| Решение | При выдаче и повторном допуске Backend сверяет актуальную Task, точное решение по PlanItem и завершённых предшественников, целостность ContextPackage и зарегистрированную output schema. Новый черновик Plan сам по себе сохраняет действующее назначение незатронутой ветви по DOC-002 §6.3. |
| Транзакция | 0059 сериализует вставку WorkerRun и отмену на строке Operation и запрещает новую вставку при `CANCEL_REQUESTED`. 0060 требует локальную метку точного lease в транзакции первого старта. Backend повторно проверяет lease, затем атомарно записывает один переход в `STARTING`, событие, Outbox и аудит. 0061 сериализует изменение статуса WorkerDefinition и допуск на advisory lock точной версии. У каждой Activity своя транзакция. |
| Альтернатива | Отдельный расходуемый билет допуска потребовал бы дополнительного lifecycle. Проверка только TTL сохраняла окно допуска известного stale/denied запуска. |
| Граница и риски | SQL-метка действует внутри доверенной Backend-сессии. На WorkerDefinition сохраняется SELECT-only роль. Производителю нужны утверждённые native assignment, DB role scope, Policy и grant. Текущий код доказывает локальный допуск с полностью заданными inputs. |
| Evidence | [S22](increments/S22_readiness_gate_REPORT.md), [S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md), целевые PostgreSQL cases и независимое review. |

## ADR-188 — Точное назначение Worker Runtime и проверка результата

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в техническом scope S23, Implementation Lead, 2026-11-24. |
| Основание | NCP-04, NCP-21, DOC-007, DOC-088, ADR-036/129. |
| Транспорт | Worker ar2 использует отдельный issuer/key scope и audience, подписывает точный Run path, action, body digest, nonce и assignment. Temporal Activity переносит refs и receipt. |
| Состояние | Worker Graph использует одну логическую специализацию из WorkerEnvelope и доступный только своему Run checkpoint thread. Источник результата — подтверждённая запись Backend. |
| Валидация | Сервер проверяет hash конкретной схемы из Gate, wire version, Run/Task/role, scope доказательств, цель/версию предложения и разрешённый payload ref. Для нового первого старта DB проверяет текущий lease. Legacy fallback привязан к паре, существовавшей на 0058. |
| Граница | Worker grants, отмена назначения, durable spend и защищённый broker остаются задачами композиции. End-to-end доказательство относится к последующему общему срезу G03. |

## ADR-187 — Точный снимок S22 и ограниченный допуск к dispatch

| Поле | Значение |
|---|---|
| Статус | ACCEPTED как техническое решение S22, Implementation Lead, 2026-11-24. |
| Основание | DOC-055 v1.7 §3.3–3.7, DOC-061 §14, NCP-20, OD-22, ADR-129. |
| Хранение | Оценка, проверки, независимый поток событий (0056), указатель WorkerRun и аудит записываются транзакционно. Новая запись EVALUATOR_ERROR проверяется при INSERT. Исторические строки сохраняются. |
| Снимок | SHA-256 фиксирует точные refs Task, Plan, Context, Definition, правил, grant, бюджета, инструментов, модели, зависимостей и версию/доказательства оценки Manager. |
| Lease | 0057 хранит immutable допуск по Run, evaluation и hash. Срок берётся из конфигурации вызывающего Backend и ограничен сроком текущих полномочий. Блокировка начинается с Operation, затем WorkerRun. Для выдачи нужна текущая готовая запись и свежий совпадающий снимок. Идемпотентный повтор возвращает ту же действующую строку в пределах текущих лимитов. |
| Ограничения | Интеграция S22/S23 должна обеспечить защищённое потребление lease и подключить живые источники полномочий. Producer WorkerRun закрыт до проверки. |

## ADR-186 — Детерминированный реестр проверок Readiness Gate

| Поле | Значение |
|---|---|
| Статус | ACCEPTED как техническое решение S22, Implementation Lead, 2026-11-24. Синхронизация WORKING registry остаётся в NCP-01. |
| Контекст | DOC-055 §3.3–3.5, DOC-002 §7, DOC-057 и PROC-MVP-031 требуют полного набора проверок до revalidation. |
| Решение | Реестр v1 задаёт нормализованные коды проверок. Порядок входа не влияет на решение. Отсутствующая проверка даёт FAIL, повтор и некорректная форма дают EVALUATOR_ERROR. Для Plan и Tools допустим явный NOT_APPLICABLE от доверенного источника. Semantic Assessment обязательна по OD-22. |
| Обоснование | Полный набор с явным verdict предотвращает допуск после пропуска проверки. Агрегирование только предъявленных результатов оставляет возможность неполной проверки. |
| Граница | Компонент получает результаты Backend и возвращает локальную оценку. WARN блокирует до подключения исполнимых ограничений в envelope, grants и budget. Источники проверок, persistence, revalidation и dispatch входят в дальнейшую работу S22/S23. |
| Риски | Доверенное происхождение, привязка к точному снимку и достоверность NOT_APPLICABLE обеспечиваются в интеграции. Точная семантическая оценка обязательна для всех классов MVP по OD-22. |
| Evidence | `backend/tests/unit/test_readiness_gate.py`, [отчёт S22](increments/S22_readiness_gate_REPORT.md). |

## ADR-142 — ограниченная tooling composition SLICE-01

**ACCEPTED technical scope,2026-11-18.** [Решение](decisions/ADR-142-slice01-experimental-composition.md):
не менять product code/старый synthetic-only candidate/account; standalone
Requirements tool, frozen template/code/config refs, отдельные exact-request
relay и durable tooling10USD ledger, truthful quarantined candidate observation,
затем личное audited identity/Bifrost/profile approval и итоговый governed call.
MFA/profile/identity лично подтверждены, реальный эксперимент прошёл; полный VERIFIED ожидает финальные gates/доставку.

Единый журнал архитектурных и технических решений реализации AI RES (ненормативный). Статусы: PROPOSED, ACCEPTED, REJECTED, SUPERSEDED. Решения в пределах полномочий Implementation Lead регистрируются как ACCEPTED. Решения, меняющие нормативные документы, оформляются как NCP в `decisions/NORMATIVE_CHANGE_PROPOSALS.md` и не считаются утверждёнными до решения владельца. Подробные материалы крупных решений — `decisions/`. `docs/adr/` не используется (`.claude/rules/ecc-precedence.md`).

Сводка: 73 записей; все ACCEPTED.

| ID | Решение | Статус |
|---|---|---|
| ADR-001 | Python 3.13 как целевая версия | ACCEPTED |
| ADR-002 | uv + `uv.lock` как менеджер зависимостей | ACCEPTED |
| ADR-003 | Testcontainers для PostgreSQL integration tests | ACCEPTED |
| ADR-004 | Contract toolchain | ACCEPTED |
| ADR-005 | Раскладка репозитория | ACCEPTED |
| ADR-006 | Система управления реализацией в `docs/implementation/` | ACCEPTED |
| ADR-007 | ECC как dev-time инструментарий | ACCEPTED |
| ADR-008 | Web-стек Backend: FastAPI + полностью async | ACCEPTED |
| ADR-009 | `contracts/` — проверяемое зеркало canonical контрактов | ACCEPTED |
| ADR-010 | Единая последовательность этапов S00–S39 и устранение циклических зависимостей | ACCEPTED |
| ADR-011 | Greenfield-профиль persistence | ACCEPTED |
| ADR-012 | Владеющая Operation для Task, созданной `createTask` | ACCEPTED |
| ADR-013 | Реестр `operation_type` | ACCEPTED |
| ADR-014 | Имена PostgreSQL schemas | ACCEPTED |
| ADR-015 | Набор PostgreSQL ролей по нормативным документам | ACCEPTED |
| ADR-016 | Проектирование отсутствующих физических таблиц | ACCEPTED |
| ADR-017 | Policy & Permission Engine — in-process модуль | ACCEPTED |
| ADR-018 | Rules Registry и Rules Engine — отдельные интерфейсы в модульном монолите | ACCEPTED |
| ADR-019 | Frontend: React + TypeScript + Vite SPA | ACCEPTED |
| ADR-020 | Reverse Proxy: Caddy | ACCEPTED |
| ADR-021 | Работа с WORKING Worker Contracts v1.1 | ACCEPTED |
| ADR-022 | Deterministic LLM test double только в test-профиле | ACCEPTED |
| ADR-023 | `gateResultId` ↔ ReadinessEvaluation | ACCEPTED |
| ADR-024 | Idempotency HMAC keys с key-id | ACCEPTED |
| ADR-025 | Поэтапная observability | ACCEPTED |
| ADR-026 | Инструменты тестирования и статического анализа | ACCEPTED |
| ADR-027 | UUIDv7 | ACCEPTED |
| ADR-028 | Temporal self-hosted | ACCEPTED |
| ADR-029 | Безопасный default для risk-tier эскалации | ACCEPTED |
| ADR-030 | Retention: без автоматического удаления | ACCEPTED |
| ADR-031 | Провайдер-нейтральный LLMGatewayPort до решения по провайдеру | ACCEPTED |
| ADR-032 | Статусы этапов и определение DONE | ACCEPTED |
| ADR-033 | Источник SSE и event history API | ACCEPTED |
| ADR-034 | Rework после terminal Operation и RLS/grants для event-таблиц | ACCEPTED |
| ADR-035 | Контуры тестирования и evidence для P0-этапов | ACCEPTED |
| ADR-036 | LangGraph checkpointer через checkpoint-broker | ACCEPTED |
| ADR-037 | Независимая проверка P0-этапов (замена per-stage human sign-off) | ACCEPTED |
| ADR-038 | План проектирования недостающих endpoint и событий | ACCEPTED |
| ADR-039 | Breaking-change detection: собственный diff вместо oasdiff на S01 | ACCEPTED |
| ADR-040 | Инструменты сохранения контекста: session-brief hook, CONTEXT_HANDOFF, Context7, Serena | ACCEPTED |
| ADR-041 | Platform primitives S02: курсоры, ошибки, корреляция, error boundary, порты | ACCEPTED |
| ADR-042 | MinIO и mc собираются из закреплённых исходников (официальный образ недоступен) | ACCEPTED |
| ADR-043 | Supply chain S03: SBOM, скан образов, политика исключений | ACCEPTED |
| ADR-044 | Состав и жёсткость локального стека S03 (образы, сети, healthchecks, секреты в процессах) | ACCEPTED |
| ADR-045 | Схема dev-секретов: SOPS+age, случайные значения, идемпотентная материализация | ACCEPTED |
| ADR-046 | Роли PostgreSQL S04: provisioning под суперпользователем, ревизия PDB-0001 только проверяет, drift-коррекция | ACCEPTED |
| ADR-047 | Миграционная среда S04: Alembic env, SET ROLE owner, advisory lock, одноразовая служба `migrate`, WORKING-таймауты | ACCEPTED |
| ADR-048 | Контроль дрейфа и аудит: reviewed snapshot (pg_dump + каталог), audit SQL как release gate, positive controls | ACCEPTED |
| ADR-049 | Runtime-слой persistence: engine, Unit of Work, tenant context (один раз на транзакцию), конфигурация db_* | ACCEPTED |
| ADR-050 | S05 срез A: физический дизайн iam / organization / project, общие row guards, справочник ролей | ACCEPTED |
| ADR-051 | S05 срез B: operations, operation_events и work — целостность на уровне БД, append-only события, закрытые Operation | ACCEPTED |
| ADR-052 | S05 срез C: agents и execution — инварианты Readiness Gate на уровне БД, insert-only история и результаты | ACCEPTED |
| ADR-053 | S05 срез D: outbox, inbox, audit_events, idempotency_records и reference aggregate_types — права и RLS по ADR-034 | ACCEPTED |
| ADR-054 | S05: CloudEvents-envelope Operation/WorkerRun событий строго по каноническим сообщениям AsyncAPI v1.6 (G-56, вариант A) | ACCEPTED |
| ADR-055 | S05: migration-политики owner под FORCE RLS (ADR-034 п.5, вариант 1) и hardening по независимым review | ACCEPTED |
| ADR-056 | S06: шаблон «идентичность + неизменяемые версии», требования и нумерация | ACCEPTED |
| ADR-057 | S06: sources, uploads, source_versions, extraction_records | ACCEPTED |
| ADR-058 | S06: traceability, rules, context, decisions | ACCEPTED |
| ADR-059 | S06: append-only история событий агрегатов и расширение aggregate_types | ACCEPTED |
| ADR-060 | S06: артефакты, review/approval/publication, baseline; hardening по независимому review | ACCEPTED |
| ADR-061 | S07: Argon2id и политика паролей | ACCEPTED |
| ADR-062 | S07: pre-auth поиск (закрывает G-48), токен сессии и CSRF | ACCEPTED |
| ADR-063 | S07: маршруты auth в overlay; cookie, Origin и CORS | ACCEPTED |
| ADR-064 | S07: прогрессивная задержка входа и определение IP клиента | ACCEPTED |
| ADR-065 | S07: TOTP MFA, recovery codes и шифрование seed | ACCEPTED |
| ADR-066 | S07: bootstrap первого администратора | ACCEPTED |
| ADR-067 | S07: Policy Engine — конфигурация, решения, enforcer, аудит | ACCEPTED |
| ADR-068 | S07: сервис идемпотентности (HMAC + key_id) | ACCEPTED |
| ADR-069 | S07: идентичности сервисов — короткоживущие токены Ed25519 | ACCEPTED |
| ADR-070 | S07: аудит аутентификации и отзыв сессий при изменении аккаунта | ACCEPTED |
| ADR-071 | S07: счётчики ip и global — сигнал, а не отказ; фиксированная подсеть app | ACCEPTED |
| ADR-072 | S07: повторное подтверждение пароля и код ответа | ACCEPTED |
| ADR-073 | S07: иерархия организационных ролей при действиях над пользователями | ACCEPTED |
| ADR-074 | S08: слой чтения (read model), DTO, cursor-пагинация, ETag | ACCEPTED |
| ADR-075 | S08: разрешение проекта для GET по id, видимость списков, отсутствие вложенных соединений | ACCEPTED |
| ADR-076 | S08: матрица Policy Engine для чтения проектных объектов (OD-15, WORKING) | ACCEPTED |
| ADR-077 | S08: поля DTO без источника в БД и отличия от OAS | ACCEPTED |
| ADR-078 | S09: конвейер команд записи и двухфазный createProject | ACCEPTED |
| ADR-079 | S09: события PROJECT/EPIC/REQUIREMENT, история и расширение outbox-триггера | ACCEPTED |
| ADR-080 | S09: отображение createEpic/registerRequirementCandidate/proposeRequirementVersion на схему | ACCEPTED |
| ADR-081 | S09: SigV4-пресайнер и конфигурация объектного хранилища | ACCEPTED |
| ADR-082 | S09: семантика createUploadIntent | ACCEPTED |
| ADR-083 | S09: матрица политик записи (WORKING) и первый администратор проекта | ACCEPTED |
| ADR-084 | S10: OD-13 — фиксация форм `dataschema` и `source` CloudEvents | ACCEPTED |
| ADR-085 | S10: dispatcher, классификация ошибок доставки и WORKING-конфигурация | ACCEPTED |
| ADR-086 | S10: durable consumer — checkpoint, режимы порядка, контрактная валидация | ACCEPTED |
| ADR-087 | S11: пакет оркестрации без БД, компактные контракты, стратегия версионирования workflow | ACCEPTED |
| ADR-088 | S11: внутренний Platform API для Runtime (транспорт, аутентификация, capability) | ACCEPTED |
| ADR-089 | S11: маршрут запуска Operation в Temporal — destination, фильтр dispatcher'а, skeleton fail-closed | ACCEPTED |
| ADR-090 | S11: топология Compose для оркестрации — сеть `workflow`, секреты, изоляция Runtime | ACCEPTED |
| ADR-091 | S12: типизированные переходы Operation и отмена с reconciliation | ACCEPTED |
| ADR-092 | S12: SSE проекта из event history — курсор, ACL на каждом опросе, retention gap | ACCEPTED |
| ADR-093 | S12: completeUpload — проверка объекта хранилищем, Operation SOURCE_INGESTION, роли политики | ACCEPTED |
| ADR-094 | S12 review follow-up: FAILED побеждает отложенную отмену; истёкший курсор SSE — gap; reconciler до S23 | ACCEPTED |
| ADR-095 | S13: стек наблюдаемости — единый путь OTLP → Collector (allowlist-redaction) → Prometheus/Loki/Tempo/Grafana | ACCEPTED |
| ADR-096 | S13: алерты как код — пороги без значений, `for` как WORKING, без получателей | ACCEPTED |
| ADR-097 | S13: экспорт telemetry из процессов — fail-open, ограниченные очереди, измеряемая потеря, санитизация логов | ACCEPTED |
| ADR-098 | S13: трассировка и метрики Temporal; контекст через Platform API, но не через Outbox | ACCEPTED |
| ADR-099 | S13: PostgreSQL — application-side метрики пула; серверные метрики ждут monitoring-роли (NCP-15) | ACCEPTED |
| ADR-100 | S13: решения владельца по OD-02 — стартовые пороги алертов, retention 30/7/30 дней, получатели и owner | ACCEPTED |
| ADR-101 | S14: контракты Worker — пакет `ai_res.worker_contracts` вне `modules`, четыре точки валидации, fail-closed, правило evidence (WORKING) | ACCEPTED |
| ADR-102 | S14: реестр WorkerDefinition — глобальный справочник, неизменяемые версии, FK из `worker_runs` и `readiness_evaluations` | ACCEPTED |
| ADR-103 | S14: сохранение WorkerResult только через сервис — принадлежность run/task/роли, один результат на run | ACCEPTED |
| ADR-104 | S14: решение владельца по OD-20 — прозу «слово-секрет: слово» не считать секретом, остальное отклонять | ACCEPTED |
| ADR-105 | S15: охрана исходящих промптов — полнотекстовый скан секретов; credential-формы блокируют вызов, формы прозы редактируются | ACCEPTED |
| ADR-106 | S15: схема Model Registry — `platform.model_profiles`, неизменяемые версии профилей, жизненный цикл CANDIDATE→APPROVED→DEPRECATED→RETIRED (WORKING) | ACCEPTED |
| ADR-107 | S15: маршрутизация и fallback — детерминированные правила-данные, fallback только в approved-профиль той же группы с равными/более строгими условиями | ACCEPTED |
| ADR-108 | S15: бюджет вне модели — резерв наихудшего случая до вызова, расчёт по usage провайдера после; вызов без бюджета отклоняется | ACCEPTED |
| ADR-109 | S15: семантика отказов шлюза — bounded retry с jitter и Retry-After, circuit breaker на профиль, дедлайн, распространение отмены | ACCEPTED |
| ADR-110 | S15: тестовый двойник — отдельный пакет `ai_res_testkit` вне `src/`, не попадает в wheel и образ; фабрика и import-guard как дополнительные барьеры | ACCEPTED |
| ADR-111 | Профили DeepSeek первого среза: один APPROVED + второй как CANDIDATE; переход к двум APPROVED с маршрутизацией по типу задачи — позже, через NCP | ACCEPTED |
| ADR-112 | CI-01: ускорение CI и локального прогона тестов — мини-этап вне нумерации S; доказательства не ослабляются | ACCEPTED |
| ADR-113 | DEP-01: автоматические PR обновлений зависимостей через Renovate без автослияния; порядок CI-01 → DEP-01 → установка приложения владельцем | ACCEPTED |
| ADR-114 | ARCH-01: контракты import-linter между доменными модулями (слои и независимость), фиксирующие текущий ациклический граф | ACCEPTED |
| ADR-115 | SLICE-01: тонкий экспериментальный прогон Requirements Worker с реальной моделью между S16 и S17; источники данных ведутся в TEST_DATA_SOURCES.md | ACCEPTED |
| ADR-116 | PROF-01: профили запуска Compose — dev-минимум и полный; метрики и дашборды как рабочий инструмент в обоих | ACCEPTED |
| ADR-117 | Git-ветка `dev` для экспериментов: создана от `main`, не часть потока этапов; в `main` — только через PR | ACCEPTED |
| ADR-118 | CI-01 шаг 4: фикстура `migrated` клонирует БД, мигрированную один раз за сессию (CREATE DATABASE … TEMPLATE) вместо `alembic upgrade head` на каждый тест | ACCEPTED |
| ADR-119 | CI-01 шаги 3 и 6: `ci.yml` пропускается для изменений только в `docs/implementation/**`; быстрый локальный путь `make pre-push-fast`; xdist отложен | ACCEPTED |
| ADR-122 | S16: отключённая по умолчанию интеграция Bifrost, отдельный HTTPS relay, временный auth store и консервативный учёт неизвестного расхода | ACCEPTED (технический срез; приёмка модели/Bifrost не предоставлена) |
| ADR-124 | Группы G01–G08 как уровень поручения с сохранением S00–S39 | ACCEPTED; порядок приёмки уточнён ADR127 |
| ADR-127 | Группа: реализация всех Sxx → общая отладка/проверки/review → один PR | ACCEPTED, прямое решение владельца |
| ADR-128 | Ограниченное исключение наблюдаемой identity DeepSeek Flash первого среза (NCP-16 B) | ACCEPTED владельцем; runtime NOT IMPLEMENTED |
| ADR-129 | OD-19: runtime transport/auth и backend-owned authority с task issuance receipts | ACCEPTED по делегированию; PoC/implementation NOT VERIFIED |
| ADR-130 | G-156: отдельный versioned Flash observation/expectation contract и отключённый validator | ACCEPTED offline0.1; состав и activeversion уточнены ADR131, full admission NOT VERIFIED |
| ADR-131 | Flash: обязательный fingerprint VALUE для expectation, candidate facts отдельно; internal contract0.2 | ACCEPTED по делегированию владельца; actual values/profile approval остаются перед включением |
| ADR-125 | S19: ref-only immutable manifest, module-owned metadata ports, internal builder, current ACL, xid8 sealing | ACCEPTED |
| ADR-139 | G156: authenticated owner identity-review binding, без approval DML; [решение](decisions/ADR-139-authenticated-owner-review.md) | ACCEPTED technical scope; локально TESTED, fullG156 NOT VERIFIED |

---

## ADR-001 — Python 3.13 как целевая версия

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Нормативные документы задают Python-ориентированный стек (DOC-068 §1), но не версию интерпретатора. |
| Связанные требования | INF-MVP (воспроизводимость), Blueprint §2 |
| Документы и разделы | DOC-068 §1; DOC-072 §2 |
| Альтернативы | 3.12; 3.13 |
| Решение | Python 3.13; точный patch в `.python-version` и base image digest. |
| Обоснование | Доступен локально (3.13.5). Совместимость SQLAlchemy 2.x, psycopg 3, Alembic, temporalio, LangGraph с 3.13 проверяется при pin зависимостей (S02/S04); при несовместимости — новая запись SUPERSEDED → 3.12. |
| Влияние на компоненты/контракты | backend, CI images |
| Риски и компромиссы | Отставание поддержки 3.13 у части библиотек |
| Затронутые тесты | CI matrix на одной версии; import + smoke integration tests в S02 |

## ADR-002 — uv + `uv.lock` как менеджер зависимостей

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Blueprint §2: версии фиксируются lock-файлом; плавающие версии запрещены. |
| Связанные требования | INF-MVP; Spec §4 Inc.1 (pinned tools) |
| Документы и разделы | DOC-072 §2; DOC-015 §12 |
| Альтернативы | Poetry; pip-tools |
| Решение | uv; `uv.lock` в git; CI — `uv sync --locked`. |
| Обоснование | Воспроизводимый lock, скорость, установлен локально. |
| Влияние на компоненты/контракты | backend, CI |
| Риски и компромиссы | — |
| Затронутые тесты | CI падает при рассинхроне lock |

## ADR-003 — Testcontainers для PostgreSQL integration tests

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Blueprint §2 требует выбрать один из pytest-postgresql/Testcontainers; SQLite не является доказательством. |
| Связанные требования | PERSIST-001..024 |
| Документы и разделы | DOC-072 §2, §12 |
| Альтернативы | pytest-postgresql; локальный Homebrew PostgreSQL |
| Решение | Testcontainers, образ `postgres:16.x` по digest; тот же образ в Compose. **[PREP review]** Образ PostgreSQL закрепляется конкретным digest в `infra/images.lock` (тег `16.x` не является pin). RLS/grants/tenant-тесты выполняются только под login-ролями, не под суперпользователем контейнера (DBM-008). [DB-7] |
| Обоснование | Одинаковое поведение локально и в CI; чистый кластер для ролей/RLS. |
| Влияние на компоненты/контракты | tests, CI (нужен Docker) |
| Риски и компромиссы | Время прогона |
| Затронутые тесты | Все integration/RLS/concurrency тесты; тесты RLS/grants падают при запуске под суперпользователем |

## ADR-004 — Contract toolchain

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Spec §4 Inc.1, §7: pinned validators, lint, breaking-change detection. |
| Связанные требования | API-MVP-001 |
| Документы и разделы | Spec v1.22 §4 Inc.1, §7; DOC-006 §17 |
| Альтернативы | Только Spectral; AsyncAPI CLI; Redocly |
| Решение | OpenAPI: openapi-spec-validator + Spectral (pinned) + oasdiff (breaking). AsyncAPI: JSON Schema официальной спецификации 3.1.0 из `@asyncapi/specs` + проверка `$ref`; `@asyncapi/parser` — после закрепления Node 22 LTS (G-03). JSON Schema: jsonschema Draft 2020-12 с локальным registry по `$id`. AsyncAPI/JSON Schema breaking-check — собственный скрипт сравнения с предыдущей версией. |
| Обоснование | Инструменты подтверждены на текущих контрактах (S00 §3). |
| Влияние на компоненты/контракты | contracts/, CI |
| Риски и компромиссы | AsyncAPI parser недоступен на Node 26 |
| Затронутые тесты | S01: негативные фикстуры для каждого валидатора |

## ADR-005 — Раскладка репозитория

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Blueprint §3 (BASELINED) задаёт `backend/`; Spec Inc.1 — `contracts/`; DOC-015 §11.2 — `infra/`. |
| Связанные требования | — |
| Документы и разделы | DOC-072 §3; DOC-015 §11.2; Spec §4 Inc.1 |
| Альтернативы | Корневые src/tests |
| Решение | `backend/` (Python), `frontend/` (UI, ADR-019), `contracts/`, `infra/` (compose.yaml, config, secrets/encrypted, runbooks→`docs/runbooks/`), `docs/implementation/`. Пустые корневые `src/`, `tests/`, `scripts/` не используются и удаляются в S01 (пустые, не отслеживаются git). |
| Обоснование | Следование BASELINED структуре. |
| Влияние на компоненты/контракты | Все компоненты |
| Риски и компромиссы | — |
| Затронутые тесты | — |

## ADR-006 — Система управления реализацией в `docs/implementation/`

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Master Implementation Initialization §5. Ранее трекеры были в `docs/development/`. |
| Связанные требования | — |
| Документы и разделы | CLAUDE.md §9; documentation-and-versioning.md |
| Альтернативы | Оставить docs/development |
| Решение | Все трекеры перенесены в `docs/implementation/` (без дублей); `docs/development/` удалён; ссылка в CLAUDE.md обновлена. `docs/adr/` не создаётся (ecc-precedence.md). |
| Обоснование | Единая точка входа. |
| Влияние на компоненты/контракты | Документация |
| Риски и компромиссы | — |
| Затронутые тесты | — |

## ADR-007 — ECC как dev-time инструментарий

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Владелец проекта (прямое указание) + Implementation Lead |
| Проблема и контекст | Spec Addendum v1.3 §4 откладывал выбор Claude Code расширений до решения пользователя; пользователь поручил обязательное использование ECC. |
| Связанные требования | — |
| Документы и разделы | Spec v1.22 Add. v1.3 §4; `.claude/rules/ecc-precedence.md` |
| Альтернативы | Не использовать ECC |
| Решение | ECC 2.2.3 (manual project-local install, commit d2ef268) используется как dev-time инструментарий. Hooks, MCP, continuous learning, auto-update не включаются. ECC agents не являются Runtime Workers и не заменяют QA Worker/human approval. Trust assessment: `reviews/ECC_TRUST_ASSESSMENT.md`. |
| Обоснование | Указание пользователя; правила AI RES сохраняют приоритет. |
| Влияние на компоненты/контракты | Процесс разработки |
| Риски и компромиссы | Supply-chain риск dev-инструментов (см. assessment) |
| Затронутые тесты | — |

## ADR-008 — Web-стек Backend: FastAPI + полностью async

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Web-фреймворк имел статус WORKING (`coding-standards.md`); DP-01. Master Implementation Initialization делегировала выбор библиотек и инструментов Implementation Lead. Решение явно задокументировано (не «молча»). |
| Связанные требования | API-MVP-003; INF-MVP-002 |
| Документы и разделы | DOC-072 §2 (async psycopg только при полностью async стеке); DOC-006 §3–§5; DOC-015 §3 |
| Альтернативы | Litestar; Starlette; sync Flask/Django |
| Решение | FastAPI + Pydantic v2 (DTO), SQLAlchemy 2.x asyncio + psycopg 3 async, uvicorn. OpenAPI — contract-first: нормативен `contracts/openapi`, сгенерированная FastAPI схема используется только для diff-проверки соответствия (schemathesis + сравнение). **[PREP review]** Выбор FastAPI подтверждён владельцем 2026-11-11 (OD-10), как и правки CLAUDE.md и `.claude/rules/database-and-migrations.md` (ADR-006, ADR-015). |
| Обоснование | temporalio и LangGraph — asyncio; SSE требует неблокирующих соединений; зрелая экосистема. |
| Влияние на компоненты/контракты | backend API, тесты; ECC `fastapi-reviewer` становится применим |
| Риски и компромиссы | Соблазн code-first схем — запрещён ADR-009/ADR-004 |
| Затронутые тесты | Contract tests (schemathesis) против contracts/openapi |

## ADR-009 — `contracts/` — проверяемое зеркало canonical контрактов

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Spec §4 Inc.1 требует `contracts/`; Registry v4.1 §2 фиксирует canonical пути в `docs/architecture/`. |
| Связанные требования | API-MVP-001 |
| Документы и разделы | Registry v4.1 §2; DOC-082 |
| Альтернативы | Валидация прямо в docs/architecture; независимая копия |
| Решение | Файлы в `contracts/` — побайтные копии canonical; CI сверяет SHA-256 с `AI_RES_Architecture_Baseline_Manifest_v1.2.json`. Изменение контракта — только через новую canonical версию по решению владельца (NCP) + Registry/manifest, затем пересинхронизация. Производные артефакты (examples, lint config, changelog) — только в `contracts/`. **[PREP review]** ДОПОЛНЕНИЕ (OD-09, решение владельца 2026-11-11): endpoint и события, отсутствующие в OAS v1.3/AsyncAPI v1.6, проектирует Implementation Lead по документам проекта. Они живут в `contracts/openapi/extensions/` и `contracts/asyncapi/extensions/` как overlay со статусом WORKING (поле `x-status: WORKING`, `x-source` — ссылки на разделы нормативных документов). Базовые зеркальные файлы не изменяются; CI собирает base+overlay, валидирует и проверяет, что overlay только additive (breaking-check против v1.3/v1.6). Формализация в нормативных версиях — NCP-06 (OAS v1.4) после этапа; `docs/architecture/` не меняется без указания владельца. |
| Обоснование | Нет второго источника истины. |
| Влияние на компоненты/контракты | contracts/, CI |
| Риски и компромиссы | — |
| Затронутые тесты | CI: рассинхрон → fail |

## ADR-010 — Единая последовательность этапов S00–S39 и устранение циклических зависимостей

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Нумерация Spec (Inc. 0–9, 10–18, 20–28) содержит прямые и обратные зависимости: Operation API (Inc.5) требует Temporal (Inc.7) и Outbox dispatcher (Inc.8); Readiness Gate (Inc.13) требует ContextPackageVersion (Inc.22) и Tool Registry (Inc.23); Worker lifecycle (Inc.14) требует LLMGatewayPort (Inc.20); Inc.3 читает таблицы, создаваемые только в Inc.5–6; нет этапов для Local Auth/Policy Engine, Rules Registry (RULE-MVP), построения UI (WS-MVP/UX-*), Requirements approvals (DOC-003). |
| Связанные требования | Все MVP-семейства (REQUIREMENTS_TRACEABILITY.md) |
| Документы и разделы | Spec v1.22 §4, Add. v1.1 §3, v1.19, v1.20; Blueprint §5, §14; Process Design §22 |
| Альтернативы | (а) Строго следовать нумерации Spec с заглушками; (б) Перестроить порядок, сохранив все работы и инварианты |
| Решение | (б). Единая последовательность S00–S39 (IMPLEMENTATION_ROADMAP.md) с колонкой соответствия Spec. Разделения: Inc.7 → S11 (Temporal foundation) + S23 (LangGraph/WorkerRun); Inc.8 → S10 (Outbox) + S29 (connectors); Inc.20 → S15 (port) + S16 (Bifrost/provider); Inc.22 → S19 (ContextPackage) + S28 (retrieval). Добавлены S07 (Identity/Policy), S18 (Rules), S26 (Requirements approvals/decisions), S35–S36 (UI). |
| Обоснование | Ни одна работа Spec не удалена; порядок исключает заглушки, выдаваемые за реализацию, и обход Gate (WorkerRun невозможен до S22). |
| Влияние на компоненты/контракты | Весь план |
| Риски и компромиссы | Длиннее путь до первого end-to-end сценария |
| Затронутые тесты | Каждый этап — собственный DoD; проверка в reviews/S-PREP |

## ADR-011 — Greenfield-профиль persistence

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DR-01: DDL v1.0 и Blueprint §5–§6 предполагают существующие `work.tasks` и legacy backfill (PDB-0003 nullable → PDB-0008 backfill → PDB-0009 NOT NULL). В репозитории нет данных и таблиц. |
| Связанные требования | PERSIST-001..024; DBM-* |
| Документы и разделы | DOC-072 §5, §6; DOC-064 §5.2, §11; DOC-068 §5 |
| Альтернативы | (а) Формально пройти expand/backfill на пустых таблицах; (б) Greenfield: создать `work.tasks` сразу с `operation_id NOT NULL` + `UNIQUE(operation_id,id)` |
| Решение | (б). PDB-0003/0008/0009 для `work.tasks.operation_id` сводятся к созданию таблицы с конечными ограничениями; PDB-0008 = N/A с обоснованием «legacy Task отсутствуют» (проверяемо: upgrade from empty). Expand → backfill → validate → contract обязателен для всех изменений после первой применённой ревизии. **[PREP review]** Статус решения: отклонение от порядка Blueprint §5/§14 принято как рабочее; формально PDB-0003/0008/0009 = «N/A pending owner» до решения по NCP-03. PERSIST-017..020 доказываются синтетической test-only expand/backfill/validate ревизией на служебной таблице (не production-схема). [ARC-13, DB-5] |
| Обоснование | Инвариант DOC-005/DOC-064 соблюдается с первого дня; фиктивный backfill не создаёт evidence. |
| Влияние на компоненты/контракты | Alembic revisions S04–S05 |
| Риски и компромиссы | Расхождение с текстом Blueprint §5 → NCP-03 |
| Затронутые тесты | PERSIST-001; тест: вставка Task без operation_id отклоняется; синтетическая ревизия: остановка и перезапуск backfill; NOT VALID→VALIDATE находит orphan |

## ADR-012 — Владеющая Operation для Task, созданной `createTask`

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | OAS: `POST /epics/{epicId}/tasks` → 201 Task; DOC-005/DOC-064: `operation_id NOT NULL`; DOC-064 §8: создание Task требует non-terminal Operation; Spec Add. v1.15 п.2: одна root Operation на принятую команду; terminal Operation не переоткрывается. |
| Связанные требования | PROC-MVP; API-MVP |
| Документы и разделы | DOC-055 §2, Add. v1.2; DOC-064 §8; DOC-005 Add. v1.4; OAS v1.3 createTask |
| Альтернативы | (а) Синхронно завершённая Operation (SUCCEEDED) — блокирует будущие WorkerRun Task (operation terminal, WorkerRun.operation_id = Task.operation_id); (б) Привязка к «текущей» Operation Epic — нарушает «одна Operation на команду» и создаёт неявные агрегаты; (в) Новая root Operation типа `TASK_EXECUTION` в статусе ACCEPTED в той же транзакции, что и Task, + Outbox command |
| Решение | (в). Ответ остаётся 201 Task (контракт не меняется); Operation доступна через Task (additive поле `operationId` — NCP-06). Operation проходит обычный lifecycle и агрегирует результат по Task. Если caller не имеет права на исполнение — Task регистрируется как proposal (OAS: «registered as a proposal according to caller authority») без старта исполнения; Operation остаётся в ожидании решения человека (WAITING_FOR_HUMAN). **[PREP review]** ПЕРЕСМОТР. Публичная команда `createTask` не создаёт собственную Operation и не пишет Outbox-команду старта. Task создаётся только внутри активной non-terminal Operation (`PLAN_EXECUTION`, создаётся при approval PlanVersion, S21) и после включения в одобренный PlanVersion (TX-03; Spec §9). При отсутствии активной Operation команда отклоняется Problem Details с кодом из каталога DOC-006 §16 (код выбирается в S09/S21, не изобретается здесь). Реализация `createTask` переносится из S09 в S21; в S09 остаются остальные записи. Семантика публичной команды (201 vs 202+Location, поле `Task.operationId`) — NCP-08, решение владельца. Прежний вариант «новая root Operation TASK_EXECUTION в ACCEPTED» отозван: переход ACCEPTED→WAITING_FOR_HUMAN запрещён (DOC-055 §2.4), команда с Operation обязана отвечать 202+Location (DOC-055 §2.5), Outbox-старт возникал бы раньше dispatcher/workflow. [ARC-2, DB-1] |
| Обоснование | Сохраняет все BASELINED инварианты без изменения публичного контракта. |
| Влияние на компоненты/контракты | S09, S12, S21 |
| Риски и компромиссы | Рост числа Operation; UX отображает их через Task |
| Затронутые тесты | S09: createTask создаёт ровно одну Operation; retry с тем же Idempotency-Key — та же Task/Operation; Task без Operation невозможна; createTask вне активной Operation → отклонение; Task не включена в PlanVersion → не исполняется; повторный Idempotency-Key — та же Task |

## ADR-013 — Реестр `operation_type`

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | OQ-3 (WORKING): точный enum не определён. Запрещено принимать произвольные строки. |
| Связанные требования | API-MVP; PROC-MVP |
| Документы и разделы | DOC-055 §6; DOC-057 |
| Альтернативы | PostgreSQL enum; CHECK; reference table + code registry |
| Решение | Code registry (Python enum) + reference table `operations.operation_types` (FK), значения добавляются ревизией и ADR на этапе, который вводит команду. Начальные значения: `MANAGER_MESSAGE` (S20), `TASK_EXECUTION` (S09/ADR-012), `SOURCE_INGESTION` (S12/completeUpload), `PLAN_EXECUTION` (S21). |
| Обоснование | Расширяемо без ALTER TYPE; валидация по registry. |
| Влияние на компоненты/контракты | operations schema |
| Риски и компромиссы | Значения — implementation-уровень; синхронизация с DOC-055 через NCP-01 |
| Затронутые тесты | Неизвестный тип → отклонение |

## ADR-014 — Имена PostgreSQL schemas

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | OQ-2 (WORKING). |
| Связанные требования | DATA-MVP |
| Документы и разделы | DOC-005 §14; DOC-064 §3; DOC-065 |
| Альтернативы | Переименование |
| Решение | Использовать имена DOC-005 §14 / DOC-064 §3 / `coding-standards.md`: iam, organization, project, work, requirements, sources, knowledge, decisions, artifacts, traceability, governance, agents, context, integrations, audit, platform, operations, execution; LangGraph — отдельная schema `langgraph` вне Alembic allowlist. |
| Обоснование | Согласовано во всех документах. |
| Влияние на компоненты/контракты | Миграции |
| Риски и компромиссы | — |
| Затронутые тесты | Allowlist test |

## ADR-015 — Набор PostgreSQL ролей по нормативным документам

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DR-10: `.claude/rules/database-and-migrations.md` перечислял `ai_res_manager`/`ai_res_worker`; нормативные DOC-064 §10, DOC-005, DOC-019, DOC-069 — иной набор, Manager/Worker без DB credentials. |
| Связанные требования | SEC P0; DBM-* |
| Документы и разделы | DOC-064 §10; DOC-068 §2; DOC-069; DOC-019 §4 |
| Альтернативы | Следовать правилу проекта |
| Решение | Роли: `ai_res_owner` (NOLOGIN), `ai_res_migrator`, `ai_res_api`, `ai_res_outbox_dispatcher`, `ai_res_event_consumer`, `ai_res_auditor`, backup identity; login-роли входят в `*_group` роли по DOC-069. `ai_res_manager`/`ai_res_worker` не создаются. Правило проекта исправлено в рамках этого решения (иерархия: нормативные документы выше `.claude/rules`). **[PREP review]** Терминология: `ai_res_api`, `ai_res_outbox_dispatcher`, `ai_res_event_consumer`, `ai_res_auditor` — LOGIN-роли, входящие в `ai_res_api_group`, `ai_res_outbox_group`, `ai_res_consumer_group`, `ai_res_auditor_group` (DOC-069). Роль для LangGraph checkpointer не задаётся этим ADR: конфликт BASELINED-документов решён ADR-036. [DB-16, SEC-1] **[PREP review]** ДОПОЛНЕНИЕ (OD-08 закрыт ADR-036): добавляется LOGIN-роль `ai_res_checkpointer`, входящая в `ai_res_checkpointer_group`, права только на schema `langgraph`; пароль держит только процесс API. |
| Обоснование | Иерархия источников истины. |
| Влияние на компоненты/контракты | S04–S05, `.claude/rules/database-and-migrations.md` |
| Риски и компромиссы | — |
| Затронутые тесты | Grants audit; forbidden attributes |

## ADR-016 — Проектирование отсутствующих физических таблиц

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DR-02/DR-09: DDL v1.0 (WORKING) покрывает только execution slice; DOC-064 §1/§3 требует `agents.worker_results`, `audit.audit_events`, `work.task_dependencies`; Roles SQL ссылается на `audit.audit_events`. |
| Связанные требования | DATA-MVP; PERSIST-* |
| Документы и разделы | DOC-005 §5–§16; DOC-064 §3–§7; DOC-065; DOC-069 |
| Альтернативы | Ждать новой версии DDL |
| Решение | Implementation Lead проектирует физические таблицы из логической модели DOC-005 и DOC-064 (UUIDv7 PK, `organization_id`/`project_id`, `row_version`, `timestamptz`, named constraints, RLS FORCE). DDL v1.0 — входной design snapshot, не нормативный DDL. Каждое отклонение от DDL v1.0 фиксируется в ADR этапа. Обновление DOC-065 — NCP-02. **[PREP review]** Drift-snapshot `schema_snapshot.sql` ведётся вручную и ревьюится независимо (не генерируется из миграций) + сверка пересекающихся таблиц с DOC-065, каждое отклонение — ADR этапа. Допустимые `aggregate_type` outbox/events задаются reference-таблицей, а не фиксированным CHECK ('OPERATION','WORKER_RUN'); расширяется ревизиями S06/S10. [DB-10] |
| Обоснование | Без этого невозможны S05–S08; решение в пределах логической модели. |
| Влияние на компоненты/контракты | S05, S06 |
| Риски и компромиссы | Расхождение с будущим DDL владельца |
| Затронутые тесты | Schema drift check против собственного design snapshot `backend/.../schema_snapshot.sql`; drift check падает на намеренном расхождении |

## ADR-017 — Policy & Permission Engine — in-process модуль

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-018 §2, §7 требует независимого Policy Engine; реализация не выбрана. Добавление сервисов в топологию требует владельца. |
| Связанные требования | SEC-001, SEC-002; AUTH-* |
| Документы и разделы | DOC-018 §2, §6, §7; DOC-016 §2; architecture-constraints.md (топология) |
| Альтернативы | OPA sidecar; Cedar; Casbin; in-process |
| Решение | Модуль `ai_res.policy` за `PolicyDecisionPort` (allow/deny/approval-required + reason codes), deny-by-default, версионированная policy-конфигурация, вызывается в каждом enforcement point. Ошибка/недоступность → deny (fail-closed). Внешний engine возможен позже через тот же port. **[PREP review]** Policy-конфигурация версионирована в репозитории, проверяется checksum при старте; невалидная конфигурация или отсутствие версии → deny-all + alert. Изменение — через review и security owner. Каждое решение аудируется с версией policy. Manager/Worker Runtime не вызывают policy in-process: доступ к защищённым действиям — только через API Application Service / Tool Gateway (S17), где PolicyDecisionPort вызывается на каждый tool call. [SEC-7] |
| Обоснование | Не меняет топологию; тестируемо; соответствует модульному монолиту. |
| Влияние на компоненты/контракты | S07 и все последующие |
| Риски и компромиссы | Логика policy в коде — требует review security-reviewer |
| Затронутые тесты | Policy matrix tests; outage → deny; невалидный конфиг → deny; отсутствие версии → deny; решение содержит policy version |

## ADR-018 — Rules Registry и Rules Engine — отдельные интерфейсы в модульном монолите

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | RULE-MVP-01..14 (MVP Matrix Add. v0.7–v0.8) обязательны; в Spec нет этапа; Architecture Concept §15 рекомендует вариант C (гибрид). |
| Связанные требования | RULE-MVP-01..14 |
| Документы и разделы | DOC-001 §15; DOC-009 Add. v0.7, v0.8 |
| Альтернативы | Отдельный сервис; встроить в Policy Engine |
| Решение | Модули `ai_res.rules.registry` и `ai_res.rules.engine` с отдельными интерфейсами от Policy Engine (RULE-MVP-01), совместное развёртывание в API-процессе. Системные правила не переопределяются. Этап S18. |
| Обоснование | Вариант C Architecture Concept; топология не меняется. |
| Влияние на компоненты/контракты | S18, S22 |
| Риски и компромиссы | — |
| Затронутые тесты | RULE-MVP критерии приёмки |

## ADR-019 — Frontend: React + TypeScript + Vite SPA

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Web Project Workspace — основной канал MVP (DOC-004 §18; WS-MVP); frontend-стек нигде не выбран. |
| Связанные требования | WS-MVP; UX-* |
| Документы и разделы | DOC-004; DOC-015 §3, §9; DOC-016 §2 (User Ingress) |
| Альтернативы | Server-rendered templates; Vue; Next.js (SSR-сервер добавил бы процесс) |
| Решение | React + TypeScript (strict) + Vite, статическая сборка, отдаётся Reverse Proxy same-origin с API; cookie session + CSRF; npm + package-lock; Node 22 LTS pinned. Генерация TS-типов из contracts/openapi. |
| Обоснование | Не добавляет runtime-процесс; contract-first типы; ECC имеет react/typescript reviewers. |
| Влияние на компоненты/контракты | S35–S36, S39 |
| Риски и компромиссы | — |
| Затронутые тесты | Vitest + Playwright E2E; axe accessibility |

## ADR-020 — Reverse Proxy: Caddy

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-015 §9: Reverse Proxy — единственная публичная точка; продукт не выбран. |
| Связанные требования | INF-MVP; SEC |
| Документы и разделы | DOC-015 §3, §9; DOC-016 §2 |
| Альтернативы | nginx; Traefik |
| Решение | Caddy (pinned digest), TLS termination, security headers, rate limiting на login (DOC-023 §4) — в приложении, proxy — дополнительный слой. **[PREP review]** Rate limit по client IP: приложение доверяет `X-Forwarded-For` только от Caddy (trusted proxy), Caddy перезаписывает заголовок; вместо hard lockout — progressive delay (иначе DoS учётной записи). Security headers (HSTS, CSP, X-Content-Type-Options) проверяются тестом. [SEC-5] |
| Обоснование | Простая конфигурация TLS для on-prem/local. |
| Влияние на компоненты/контракты | infra |
| Риски и компромиссы | — |
| Затронутые тесты | S03: только proxy опубликован на host; S03: заголовки безопасности; S07: подделанный XFF не обходит лимит |

## ADR-021 — Работа с WORKING Worker Contracts v1.1

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-007 WORKING; S14 требует typed контрактов. |
| Связанные требования | API-MVP; PROC-MVP |
| Документы и разделы | DOC-007; DOC-006 §8; api-and-contracts.md |
| Альтернативы | Ждать BASELINED |
| Решение | Реализовать по v1.1 с явной маркировкой WORKING в коде/тестах; `contractVersion` major проверяется во всех 4 точках, unknown major → fail closed. Изменения полей фиксируются как NCP-04; перевод в BASELINED — владелец. |
| Обоснование | Rules разрешают работу с WORKING при явной маркировке. |
| Влияние на компоненты/контракты | S14, S23 |
| Риски и компромиссы | Rework при изменении контракта |
| Затронутые тесты | Unknown major → reject в 4 точках |

## ADR-022 — Deterministic LLM test double только в test-профиле

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Lifecycle WorkerRun/Manager необходимо тестировать до подключения провайдера (S16 BLOCKED). |
| Связанные требования | API-MVP; INF-MVP |
| Документы и разделы | DOC-076 §2, §8; DOC-006 §11 |
| Альтернативы | Ждать провайдера |
| Решение | `DeterministicLLMGateway` реализует `LLMGatewayPort` для тестов; конфигурационная валидация запрещает его в профилях кроме `test`; отчёты этапов явно указывают, что качество агентного вывода не проверялось. **[PREP review]** Профиль по умолчанию — `prod`. `DeterministicLLMGateway` лежит в отдельном пакете, исключённом из prod-образа; тест: prod-образ не содержит test-модуля. Конфигурационная валидация — дополнительный, не единственный барьер. Embeddings (S27) и E2E-прогоны с double допустимы только в явном test-профиле. [SEC-6, ARC-8] |
| Обоснование | Честное тестирование механики без выдачи заглушки за функциональность. |
| Влияние на компоненты/контракты | S15, S20–S25 |
| Риски и компромиссы | Ложное ощущение готовности — снимается явной маркировкой |
| Затронутые тесты | Профиль local/prod с test double → ошибка запуска; образ без test-модуля; import test-модуля в prod → ошибка |

## ADR-023 — `gateResultId` ↔ ReadinessEvaluation

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DR-04: AsyncAPI v1.6 использует `gateResultId`; DOC-055 §3.2 — переименовать в следующей breaking-safe версии. |
| Связанные требования | — |
| Документы и разделы | DOC-055 §3.2; DOC-008 |
| Альтернативы | Две таблицы |
| Решение | Одна таблица `execution.readiness_evaluations`; event adapter заполняет `gateResultId` = evaluation id; переименование — новая major версия события (NCP-05). |
| Обоснование | Запрет двух таблиц. |
| Влияние на компоненты/контракты | S22 |
| Риски и компромиссы | — |
| Затронутые тесты | Contract test события |

## ADR-024 — Idempotency HMAC keys с key-id

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | HMAC digest обязателен; rotation policy WORKING. |
| Связанные требования | DBM-*; API idempotency |
| Документы и разделы | DOC-064 §8; DOC-006 Add. v1.7; DOC-019 §5 |
| Альтернативы | Без key-id |
| Решение | Хранить `key_id` рядом с digest; активный ключ из Compose secret; проверка по всем незаархивированным key_id. Конкретный период ротации — не задаётся (WORKING), runbook в S37. **[PREP review]** Ротация двухфазная (accepted → active); digest проверяется по всем неархивным key_id в одной транзакции; advisory xact lock по scope+отсортированным digest предотвращает дубль на границе ротации. Runbook компрометации ключа — S37. [DB-11, SEC-11] |
| Обоснование | Ротация без потери идемпотентности. |
| Влияние на компоненты/контракты | S07 |
| Риски и компромиссы | — |
| Затронутые тесты | Rotation test: старый ключ продолжает дедуплицировать; конкурентный запрос на границе ротации не создаёт дубль |

## ADR-025 — Поэтапная observability

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Spec: инкремент без observability не завершён; стек OTel → Prometheus/Loki/Tempo/Grafana. |
| Связанные требования | OBS-* |
| Документы и разделы | DOC-024 §4, §7; DOC-026 |
| Альтернативы | Всё в конце |
| Решение | OTel SDK + structured logging с redaction — с S02; OTel Collector в Compose — S03; Prometheus/Loki/Tempo/Grafana + alerts — S13; Langfuse выключен (content capture off). |
| Обоснование | Каждый этап имеет telemetry с первого кода. |
| Влияние на компоненты/контракты | Все |
| Риски и компромиссы | — |
| Затронутые тесты | Redaction tests с S02 |

## ADR-026 — Инструменты тестирования и статического анализа

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Нужны воспроизводимые проверки уровня Spec §8. |
| Связанные требования | Spec §8 |
| Документы и разделы | Spec v1.22 §8; testing-and-verification.md |
| Альтернативы | — |
| Решение | pytest, pytest-asyncio, hypothesis (stateful tests state machines), Testcontainers, schemathesis (contract), temporalio testing env + replayer, Playwright + axe (UI), ruff, mypy --strict, bandit/pip-audit (security), Vitest. Покрытие — дополнительная метрика, не DoD. |
| Обоснование | Покрывает типы тестов TEST_STRATEGY.md. |
| Влияние на компоненты/контракты | Все |
| Риски и компромиссы | — |
| Затронутые тесты | — |

## ADR-027 — UUIDv7

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | coding-standards: UUIDv7 рекомендован, самодельный генератор запрещён; stdlib 3.13 не имеет uuid7. |
| Связанные требования | DATA-MVP |
| Документы и разделы | DOC-005 §15; coding-standards.md |
| Альтернативы | UUIDv4 |
| Решение | Библиотека `uuid-utils` (RFC 9562); при неподтверждённой надёжности в S02 — UUIDv4 с новой записью ADR. |
| Обоснование | Сортируемость индексов. |
| Влияние на компоненты/контракты | Все таблицы |
| Риски и компромиссы | — |
| Затронутые тесты | Монотонность/формат в S02 |

## ADR-028 — Temporal self-hosted

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | OQ-11; DOC-015 §4: версия/namespace уточняются при сборке Compose. |
| Связанные требования | INF-MVP |
| Документы и разделы | DOC-015 §4, §6 |
| Альтернативы | temporalio/auto-setup (не для production) |
| Решение | `temporalio/server` pinned digest, отдельная БД `temporal_db` в том же PostgreSQL-кластере под отдельной ролью, schema setup — отдельный one-shot job (`temporal-sql-tool`); namespace `ai-res`; Web UI только в admin-сети. Точная версия фиксируется в S03. |
| Обоснование | Соответствие DOC-015, нет auto-setup в release. |
| Влияние на компоненты/контракты | S03, S11 |
| Риски и компромиссы | — |
| Затронутые тесты | S03 health; S11 replay |

## ADR-029 — Безопасный default для risk-tier эскалации

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-051: quantitative risk calibration и authority matrix — WORKING; Spec Add. v1.2 п.9 требует risk-tier adjudication. |
| Связанные требования | PROC-MVP |
| Документы и разделы | DOC-051; Spec Add. v1.2 §9 |
| Альтернативы | Придумать пороги |
| Решение | До решения владельца (OD-05) Manager самостоятельно адъюдицирует только риск `LOW`, определённый детерминированными правилами; всё остальное — human escalation. Пороги не изобретаются, конфигурация пустая = максимальная эскалация. **[PREP review]** До появления правил Rules Registry (S18) класс `LOW` никому не присваивается; LLM-оценка и self-assessment Worker не влияют на класс риска. [SEC-12] |
| Обоснование | Не изобретает WORKING-значения, fail-safe. |
| Влияние на компоненты/контракты | S24, S25 |
| Риски и компромиссы | Больше ручной работы |
| Затронутые тесты | Неопределённый риск → эскалация; LLM/self-assessment не меняет класс риска |

## ADR-030 — Retention: без автоматического удаления

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Retention/legal hold — WORKING (OQ-8); Spec Add. v1.16 п.16. |
| Связанные требования | REL-* |
| Документы и разделы | Spec Add. v1.16 §16; DOC-005 §18 |
| Альтернативы | Придумать сроки |
| Решение | Retention policy — конфигурируемый механизм; до утверждения владельцем (OD-02) автоматическое удаление выключено. **[PREP review]** Исключения из «без автоудаления»: истечение сессий, TTL idempotency, lease — переходы состояния, не удаление данных. Physical purge outbox/inbox выключен до OD-02; алерт на рост объёма (S13). [DB-14] |
| Обоснование | Прямое требование Spec. |
| Влияние на компоненты/контракты | S10, S12, S32 |
| Риски и компромиссы | Рост объёма |
| Затронутые тесты | Политика без значений → удаление не выполняется |

## ADR-031 — Провайдер-нейтральный LLMGatewayPort до решения по провайдеру

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Bifrost — кандидат pending PoC; провайдер/модель первого среза (OQ-1) и разрешение на передачу данных проекта внешнему провайдеру — решение владельца (OD-01). |
| Связанные требования | — |
| Документы и разделы | DOC-076 §2, §7, §8; architecture-constraints.md (LLM доступ) |
| Альтернативы | Выбрать провайдера самостоятельно |
| Решение | S15 реализует port, Model Registry и test double; S16 (Bifrost PoC + provider adapter) BLOCKED до OD-01. Никаких прямых вызовов provider API. |
| Обоснование | Внешний egress проектных данных — решение владельца/security. |
| Влияние на компоненты/контракты | S15, S16, S33, S37, S39 |
| Риски и компромиссы | Задержка end-to-end качества |
| Затронутые тесты | Architecture test: нет импорта provider SDK вне adapter |

## ADR-032 — Статусы этапов и определение DONE

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Master Initialization §8: различать NOT_STARTED…DEFERRED. |
| Связанные требования | — |
| Документы и разделы | testing-and-verification.md |
| Альтернативы | — |
| Решение | Этап считается DONE только в статусе VERIFIED (все применимые DoD подтверждены воспроизводимыми командами из отчёта) либо IMPLEMENTED (static evidence) для чисто документационных этапов. Зависимый этап стартует только после DONE предшественников. Для промптов: READY / PENDING_DEPS / BLOCKED / DONE. |
| Обоснование | Исключает «готово» без evidence. |
| Влияние на компоненты/контракты | Все |
| Риски и компромиссы | — |
| Затронутые тесты | — |

## ADR-033 — Источник SSE и event history API

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Ревью S00: outbox — очередь доставки; API не имеет USAGE на `audit` (DOC-069). |
| Связанные требования | API-MVP |
| Документы и разделы | DOC-061 §9, §12; DOC-006 §4; api-and-contracts.md |
| Альтернативы | Читать outbox |
| Решение | SSE строится из event history (`operations.operation_events`, `agents.worker_run_events`, доменные event history) с ACL-фильтром на каждое событие; Last-Event-ID = (aggregate, sequence) cursor; при выходе за retention — явный gap-сигнал. Outbox никогда не читается API. **[PREP review]** Last-Event-ID — opaque HMAC-подписанный курсор (карта aggregate→sequence), привязанный к сессии и фильтру; подделка/чужой aggregate → отклонение. Поток закрывается при отзыве сессии или прав во время соединения. Для агрегатов S06 (requirements, artifacts и др.) создаётся append-only event history. [SEC-9, DB-12] |
| Обоснование | DOC-061 §12: Outbox не экспонируется пользователям. |
| Влияние на компоненты/контракты | S12 |
| Риски и компромиссы | — |
| Затронутые тесты | SSE replay ACL; gap signalling; revoke сессии/прав закрывает SSE; подделка курсора на чужой aggregate отклоняется |

## ADR-034 — Rework после terminal Operation и RLS/grants для event-таблиц

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-055 §116: повтор после terminal — новая Operation (или дочерняя); composite FK WorkerRun→Task(operation_id,id) BASELINED. Review: DB-1, DB-2, DB-3, DB-4, DB-8 (адаптация WORKING DOC-069). |
| Связанные требования | PERSIST-*; PROC-MVP; SEC P0 |
| Документы и разделы | DOC-055 §116, §353; DOC-064 §10; DOC-069 (WORKING); DOC-065 (WORKING) |
| Альтернативы | Менять composite FK (BASELINED); сменять operation_id у Task |
| Решение | (1) Rework после terminal Operation = новая root Operation + новая Task с additive `derived_from_task_id` + WorkerRun с `derived_from_worker_run_id`; composite FK и immutability сохраняются. (2) `ai_res_api_group`: USAGE на schema `audit`, INSERT-only на `audit.outbox_events` и `audit.audit_events` (без SELECT/UPDATE/DELETE) — иначе невозможны транзакция projection+event+outbox и fail-closed audit. (3) REVOKE UPDATE/DELETE на immutable таблицах (`readiness_evaluations`, `readiness_check_results`, `worker_results`, event history) + trigger; расхождение с DOC-069 фиксируется как discrepancy. (4) Политики для `ai_res_outbox_group`/`ai_res_consumer_group` на outbox/inbox: cross-tenant без GUC, UPDATE только delivery-колонок. (5) Для migrator/owner при FORCE RLS — явные migration-политики; backfill под ними проверяется тестом. |
| Обоснование | Сохраняет все BASELINED инварианты; DOC-069 имеет статус WORKING и требует адаптации. |
| Влияние на компоненты/контракты | S05, S09, S10, S21 |
| Риски и компромиссы | Отклонение от DOC-069 — NCP-02 |
| Затронутые тесты | Grants audit под реальной ролью ai_res_api; атомарность projection+event+outbox+audit; rework после terminal Operation; dispatcher видит события всех tenants; UPDATE immutable → denied |

## ADR-035 — Контуры тестирования и evidence для P0-этапов

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | SEC-10: security-reviewer ECC — та же модель, что и автор; не независимое review. PERSIST-001..024 недостижимы все в S05 (ARC-5, DB-6). |
| Связанные требования | SEC P0; PERSIST-* |
| Документы и разделы | testing-and-verification.md; Blueprint §12 |
| Альтернативы | Считать ECC review достаточным |
| Решение | (1) ECC security-reviewer — обязательный, но не единственный gate; для S03, S05, S07, S37 применяется независимая проверка по ADR-037. (2) PERSIST-тесты распределены по этапам: 001–014 → S05; 003/004 (single head, offline `--sql`) → S04; 015/016 → S10; 023 → S03/S23 (Compose-сеть); 021 → S32; 022 → S37. Отложенные тесты фиксируются явно, не считаются пройденными. |
| Обоснование | Честный evidence без самооценки. |
| Влияние на компоненты/контракты | S03–S07, S10, S32, S37 |
| Риски и компромиссы | Задержка закрытия S05 |
| Затронутые тесты | Матрица PERSIST→этап в TEST_STRATEGY.md |

## ADR-036 — LangGraph checkpointer через checkpoint-broker

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Конфликт BASELINED: DOC-006 §351 и INF-MVP-005 требуют checkpointer в PostgreSQL с доступом «соответствующему Runtime/service role»; Spec Add. v1.18 п.4 и PERSIST-023: у Manager/Worker нет ни DB credentials, ни сетевого пути к БД. Владелец делегировал разрешение противоречий Implementation Lead (Master Implementation Initialization). |
| Связанные требования | INF-MVP-005; PERSIST-023; SEC P0 |
| Документы и разделы | DOC-006 §351; DOC-064 §10; Spec v1.22 Add. v1.18; INF v1.7 §4 |
| Альтернативы | (а) Отдельная роль `langgraph` у Worker Runtime — нарушает PERSIST-023; (б) checkpoint-broker в Application Service; (в) хранить checkpoint в MinIO/файлах — нарушает INF-MVP-005 |
| Решение | (б). Worker/Manager используют собственную реализацию `BaseCheckpointSaver`, которая вызывает внутренний authenticated endpoint Application Service (service identity, audience-scoped, scope = один WorkerRun/thread). Брокер работает в процессе API и пишет в PostgreSQL schema `langgraph` под отдельной LOGIN-ролью `ai_res_checkpointer` (права только на эту schema, без доступа к доменным schemas). Schema создаёт provisioning-ревизия/job под migrator, не runtime (`setup()` DDL не вызывается). Состояние хранится в PostgreSQL и отделено от доменных таблиц — требования DOC-006 и INF-MVP-005 выполнены, DB credentials у Worker нет. Брокер проверяет, что thread принадлежит WorkerRun вызывающего Worker Run grant. |
| Обоснование | Единственный вариант, одновременно удовлетворяющий обоим BASELINED требованиям. |
| Влияние на компоненты/контракты | S03, S04, S23 |
| Риски и компромиссы | Задержка вызова брокера; размер checkpoint — лимиты в S23 |
| Затронутые тесты | Чужой thread → отказ; обращение брокера к доменным schemas → denied под ролью; у Worker нет сетевого пути к PostgreSQL; autogenerate Alembic не видит schema langgraph |

## ADR-037 — Независимая проверка P0-этапов (замена per-stage human sign-off)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Review: ИИ-ревью той же модели не независимо (SEC-10). Владелец поручил выбрать лучшее решение (OD-07). |
| Связанные требования | SEC P0; Spec §8 |
| Документы и разделы | testing-and-verification.md; security.md (P0 release blockers) |
| Альтернативы | Подпись человека на каждом P0-этапе (S03, S05, S07, S37) — тормозит последовательность; только ИИ-ревью — не независимо |
| Решение | Для S03, S05, S07, S37 обязательны четыре слоя: (1) детерминированные проверки без LLM в CI (grants/forbidden attributes audit, RLS coverage, bandit, pip-audit, секрет-скан, negative authorization suite); (2) ECC `security-reviewer` в свежем контексте по принципу blind-first (без чтения отчёта автора) и отдельно `database-reviewer`/`architect` по своей области; (3) Hypothesis/property и adversarial тесты на каждый P0-инвариант; (4) человеческий security owner подписывает чек-лист один раз перед релизным baseline (S37), а не на каждом этапе. Этап не получает VERIFIED при открытом HIGH или непройденных слоях 1–3; без слоя 4 релиз не выпускается. |
| Обоснование | Независимость обеспечивается детерминированными проверками и человеком на релизе, не тормозя последовательность этапов. |
| Влияние на компоненты/контракты | S03, S05, S07, S37 |
| Риски и компромиссы | Человеческая проверка откладывается до релиза |
| Затронутые тесты | CI-джобы слоя 1 падают на намеренных нарушениях |

## ADR-038 — План проектирования недостающих endpoint и событий

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | OD-09 решён владельцем: проектировать недостающие endpoint по документам проекта. OAS v1.3 содержит 26 operations; для этапов S07, S21, S26, S28–S31, S36 нужны дополнительные. |
| Связанные требования | API-MVP; AUTH-*; UX-* |
| Документы и разделы | DOC-023 (Auth); DOC-006 §3–§16; DOC-003; DOC-051; DOC-009 (UX); ADR-009 |
| Альтернативы | Ждать OAS v1.4 от владельца |
| Решение | Каждый этап проектирует свои endpoint в overlay (ADR-009) до написания handler: auth (login/logout/csrf/MFA/recovery) — S07 по DOC-023; approve/reject плана и PlanVersion — S21; approvals требований, decisions/assumptions/risks/unknowns — S26; retrieval/search — S28; connectors/sync — S29; impact/ChangeSet — S30; review/publish артефактов, ChangeRequest, Baseline — S31. Правила: base path `/api/v1`, camelCase, cursor pagination, RFC 9457, If-Match/ETag, Idempotency-Key, 202+Location для долгих команд; события — CloudEvents, additive; имена `operationId` по существующему стилю OAS. Каждый overlay сопровождается ADR этапа, contract tests (schemathesis) и записью в `CONTRACT_TRACEABILITY_MAP.md` со статусом WORKING. |
| Обоснование | Следует всем правилам контрактов; не меняет базовые зеркала. |
| Влияние на компоненты/контракты | S07, S21, S26, S28–S31, S36 |
| Риски и компромиссы | Расхождение с будущей OAS v1.4 — закрывается NCP-06 |
| Затронутые тесты | CI: overlay additive; handler соответствует overlay; schemathesis |

## ADR-039 — Breaking-change detection: собственный diff вместо oasdiff на S01

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | ADR-004 предполагал oasdiff. На момент S01 бинарь oasdiff отсутствует, Docker daemon не запущен, установка через brew меняет глобальное окружение (запрещено без разрешения). |
| Связанные требования | API-MVP-001; Spec §7 |
| Документы и разделы | ADR-004; DOC-006 §15; api-and-contracts.md |
| Альтернативы | brew install oasdiff; docker image по digest; собственный diff |
| Решение | Единый Python-diff (`contracts/tools/contracts_lib.py`: breaking_openapi/asyncapi/jsonschema) с негативными тестами сравнения против снимка `contracts/baseline/`. oasdiff остаётся целевым дополнительным cross-check в CI (pinned image по digest) — подключается в S03 при наличии Docker; расхождение результатов двух инструментов — fail. |
| Обоснование | Воспроизводимо локально без изменения глобального окружения; одна реализация для всех трёх форматов. |
| Влияние на компоненты/контракты | S01, S03 |
| Риски и компромиссы | Собственный diff покрывает не все случаи oasdiff (см. KNOWN_GAPS G-20) |
| Затронутые тесты | test_breaking_*: удаление endpoint/message/поля — breaking; additive optional — нет |

## ADR-040 — Инструменты сохранения контекста: session-brief hook, CONTEXT_HANDOFF, Context7, Serena

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Владелец проекта (выбор 2026-11-11) + Implementation Lead |
| Проблема и контекст | Потеря контекста между сессиями и compaction. Владелец поручил установить ECC-совместимые инструменты. ECC `ck` пишет в глобальные `~/.claude/ck` и в нативную память проекта (нарушает «не менять глобальную конфигурацию»); `suggest-compact.js` в проекте не установлен. |
| Связанные требования | — |
| Документы и разделы | ecc-precedence.md; CLAUDE.md §11 |
| Альтернативы | ECC ck + hooks профиль minimal; сторонние memory-MCP; только ручные заметки |
| Решение | (1) Проектный read-only SessionStart hook `.claude/hooks/session-brief.mjs` (startup|resume|clear|compact) подставляет сводку STATUS + первые 60 строк `CONTEXT_HANDOFF.md` + git status; без сети и записи. (2) `CONTEXT_HANDOFF.md` обновляется в конце этапа/сессии. (3) Context7 MCP `@upstash/context7-mcp@4.6.0` через `.mcp.json` — только имена библиотек и общие вопросы, через ECC `docs-lookup`. (4) Serena MCP `v2.1.0` через `.mcp.json` (uvx из GitHub) — локальная навигация по коду, с S02. Промпты — `docs/implementation/tooling/`. ECC `ck`, memory-MCP третьих сторон не используются. |
| Обоснование | Всё сохранение контекста в репозитории и проверяемо; внешний трафик ограничен именами библиотек. |
| Влияние на компоненты/контракты | Процесс разработки |
| Риски и компромиссы | Serena запускается из GitHub-тега без проверки хэша; запуск вне MCP заблокирован классификатором, работоспособность проверяется владельцем через `/mcp`. Context7 — сторонний сервис (Upstash) |
| Затронутые тесты | Hook выдаёт валидный JSON и не пишет файлы; `/mcp` показывает серверы |

## ADR-041 — Platform primitives S02: курсоры, ошибки, корреляция, error boundary, порты

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-10 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | S02 реализует примитивы без БД; DOC-006 §16 задаёт таксономию ошибок, но не форму курсора, не источник request id и не форму портов S07. Review S02 (fastapi/security/type-design) выявил 500-ответ без корреляции, утечки в spans/логах, слабые порты. |
| Связанные требования | API-MVP (общие HTTP правила); SEC-MVP; OBS |
| Документы и разделы | DOC-006 §5, §16; ADR-008, ADR-024, ADR-025, ADR-027; security.md |
| Альтернативы | Starlette exception handler для 500; ck-подобные библиотеки пагинации; структурное логирование через structlog |
| Решение | (1) Курсор: `base64url(payload).base64url(HMAC-SHA256)`, MAC с префиксом домена `ai-res.cursor.v1`, payload = версия, key id, subject, audience (endpoint+сортировка), digest фильтров (организация/проект передаются в фильтрах), `exp`, keyset; TTL обязателен (значение задаёт контракт endpoint — WORKING); невалидный курсор → 400 `VALIDATION_ERROR` (остальные ошибки валидации — 422). (2) Error boundary — innermost middleware: 500 формируется внутри стека, поэтому request id, traceparent и span применяются; в spans нет exception message/stacktrace (только статус ERROR), в логах только тип исключения. (3) Request id: валидный клиентский принимается (fullmatch), иначе генерируется; traceparent — дочерний span от валидного входящего контекста, в ответе traceparent собственного span. (4) Логи: extras под `ctx`, redaction по ключам и значениям, uvicorn.error/access через тот же formatter, query string отбрасывается. (5) Порты S07: `Principal`, `ServiceIdentity`, `PolicyDecision` (валидируется), `AuditRecord` (enum outcome), `IdempotencyStorePort` с `begin/complete` и состояниями NEW/REPLAY/IN_PROGRESS/CONFLICT; `decide_fail_closed` требует timeout, возвращает только ALLOW. (6) Конфиг: unknown/регистр/секрет в env — отказ запуска; `create_app_from_env` требует cursor key file. (7) 412 `VERSION_CONFLICT` для устаревшего ETag; 409 `AGGREGATE_VERSION_CONFLICT` — на уровне хранилища. |
| Обоснование | Закрывает fail-open пути и утечки, найденные тремя независимыми ревью; формы портов фиксируются до S07. |
| Влияние на компоненты/контракты | S07, S08–S12, S13 |
| Риски и компромиссы | Формат курсора и TTL — WORKING; идемпотентность port принимает plaintext-ключ (HMAC внутри реализации S07) |
| Затронутые тесты | backend/tests/unit/test_platform.py (56 тестов), tests/architecture/test_import_rules.py |

## ADR-042 — MinIO и mc собираются из закреплённых исходников (официальный образ недоступен)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-015 §5.3/§12.2 требуют MinIO и образ по digest; `minio/minio` и `quay.io/minio/minio` публично недоступны (pull denied), сообщество публикует архивные или сторонние образы. |
| Связанные требования | INF-MVP (MinIO), THR-017 |
| Документы и разделы | DOC-015 §5.3, §12.2, §14 |
| Альтернативы | `bitnamilegacy/minio` (архив без патчей); `ghcr.io/coollabsio/minio` (неизвестная модель доверия); отложить MinIO (запрет пустых сервисов). Выбор владельца в сессии S03: сборка из исходников. |
| Решение | `infra/images/minio/Dockerfile`: multi-stage, `golang:1.27.4-bookworm@digest`; `git clone --branch <tag>` + проверка commit SHA (minio `RELEASE.2025-10-15T17-29-55Z` 9e49d5e…, mc `RELEASE.2025-08-13T08-35-41Z` 7394ce0…); `go get` минимальных исправленных версий уязвимых транзитивных зависимостей (x/net, x/crypto, compress, grpc, amqp091-go, thrift, jsonparser, go-jose, otel sdk — списки по деревьям); рантайм `debian:bookworm-slim@digest`, non-root uid 10002, `/data` принадлежит рантайм-пользователю. Не исправленные prometheus CVE — в `vulnerability-exceptions.yaml`. |
| Обоснование | Воспроизводимый источник под контролем проекта; находки сканера сокращены с 44/27 до 2/2 HIGH/CRITICAL; сборка и runtime-набор проходят. |
| Влияние на компоненты/контракты | S03, S27, S28, S32 |
| Риски и компромиссы | Мы отвечаем за патчинг MinIO (поддержка community-ветки неясна); AGPL-3.0 — license review перед релизом; изменённый граф зависимостей не проверялся апстримом (смягчение: runtime-набор bucket/versioning). |
| Затронутые тесты | runtime: MinIO healthy, бакеты и versioning через новый mc; скан собственных образов 0 HIGH/CRITICAL с исключениями |

## ADR-043 — Supply chain S03: SBOM, скан образов, политика исключений

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-015 §14 требует SBOM, vulnerability scan, управление исключениями; первый скан дал десятки HIGH/CRITICAL во всех собственных образах и сотни в сторонних. |
| Связанные требования | THR-017, THR-013, DOC-015 §14 |
| Документы и разделы | DOC-015 §12.2, §14.1–14.7 |
| Альтернативы | Блокировать все образы (стек не собрать до апстрим-патчей); не блокировать ничего; cosign на всё (нет подписей у большинства вендоров). |
| Решение | Syft (SPDX JSON) и Trivy запускаются из образов, закреплённых по digest, над архивами `docker save` (docker.sock не монтируется). Собственные образы `ai-res/*` — блокирующий gate (exit 1 при HIGH/CRITICAL с доступным исправлением); сторонние закреплённые образы — report-only в `infra/releases/scan/` и в KNOWN_GAPS. Исключения: `infra/security/vulnerability-exceptions.yaml` (cve, component, rationale, compensating_controls, owner, expires); просроченная или неполная запись падает. Даты expires — предложения Implementation Lead. Backend: pip-audit по locked runtime-зависимостям. Образ api без pip/setuptools (вендоренные библиотеки давали HIGH). |
| Обоснование | Gate достижим и честен: блокирует то, что мы можем исправить, и не скрывает остальное. |
| Влияние на компоненты/контракты | S03, S37 |
| Риски и компромиссы | Сторонние образы остаются с известными HIGH/CRITICAL (Temporal server 146, UI 117, admin-tools 291, otel 61, Postgres 26 на момент S03); подписи cosign не проверяются; Trivy 0.58.1 — устаревший сканер, обновляется Renovate. |
| Затронутые тесты | tests/test_vuln_exceptions.py; supply_chain.sh на живых образах (exit 0) |

## ADR-044 — Состав и жёсткость локального стека S03 (образы, сети, healthchecks, секреты в процессах)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Нужен воспроизводимый локальный стек, удовлетворяющий DOC-015 §9 и промпту S03, при конкретных ограничениях образов и отсутствии health-эндпоинта в контракте. |
| Связанные требования | INF-MVP-001..041, THR-005, THR-013, PERSIST-023 (сетевая часть), ADR-020, ADR-028, ADR-036 |
| Документы и разделы | DOC-015 §4.4, §5, §6, §9; DOC-019 §3–4 |
| Альтернативы | Один сетевой сегмент; publish admin-портов на loopback; `temporalio/auto-setup`; стандартный entrypoint Postgres с POSTGRES_PASSWORD_FILE. |
| Решение | (1) Образы по tag+digest: Caddy 2.11.9, Postgres 16.15, Temporal server 1.29.7 / admin-tools 1.29.7 / UI 2.49.1, otel-collector 0.116.1, python 3.13.18; (2) сети ingress (единственная не-internal, только Caddy), app/data/admin — `internal: true` (egress deny-by-default, нет шлюза), egress — без участников до S15/S16/S28; наружу `127.0.0.1:8443`; Temporal UI и MinIO console — только admin, недоступны с хоста; Manager/Worker никогда не в data; (3) Caddy пересобран без file capability (`setcap -r`), иначе exec падает при cap_drop ALL; (4) Postgres: собственный entrypoint (`initdb --pwfile`, SCRAM-only, TLS с локальным CA, `pg_hba.conf` по ролям/БД с финальным `reject`, перезаписывается при старте), потому что штатный экспортирует POSTGRES_PASSWORD в окружение процесса; Temporal/provisioning подключаются по TLS с проверкой хоста; (5) Temporal: пароль читается из secret-файла в окружение только процесса `temporal-server`/`temporal-sql-tool` (шаблон конфига принимает пароль лишь из env) — вне `docker inspect`, исключение явно описано; отдельная `temporal_visibility_db` под ролью `temporal` (visibility-схема Temporal конфликтует по `schema_version` с основной) — деталь реализации Temporal, не доменная БД; namespace `ai-res`, retention 72h — WORKING dev default (OD-02); (6) api healthcheck — liveness (любой HTTP-ответ), т.к. health-эндпоинт без контракта запрещён; otel-collector без healthcheck (distroless) — исключение в check_compose; (7) лимиты памяти/pids — WORKING dev значения; (8) schema `langgraph` и роль `ai_res_checkpointer` создаются provisioning-job (ADR-036), доменные роли — S05. |
| Обоснование | Соответствие baseline при проверяемых отклонениях, каждое зафиксировано. |
| Влияние на компоненты/контракты | S03, S04, S05, S11, S13, S23 |
| Риски и компромиссы | Третья БД Temporal; пароль Temporal виден в /proc процесса; liveness ≠ readiness; Manager/Worker → Temporal сеть не решена (G-38). |
| Затронутые тесты | runtime: 77 тестов (сегментация, egress, hardening, секреты, роли); tests/test_check_compose.py: 27 |

## ADR-045 — Схема dev-секретов: SOPS+age, случайные значения, идемпотентная материализация

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DOC-019 §3 / DOC-015 §11.4: секреты в Git только зашифрованными; default credentials запрещены; локальный запуск из чистого клона. |
| Связанные требования | SEC-MVP (secrets), DOC-019 §3, §8 |
| Документы и разделы | DOC-019 §3–4, §8; DOC-015 §9.3, §11.4 |
| Альтернативы | Секреты в `.env`; фиксированные dev-пароли; генерация при каждом запуске. |
| Решение | `make secrets-dev` (`infra/scripts/secrets_dev.py`): age-ключ создаётся вне репозитория (`~/.config/ai-res/age/keys.txt`, 0600, отказ при широких правах), секреты — `secrets.token_urlsafe(48)`, шифруются SOPS в `infra/secrets/encrypted/local.enc.yaml`, расшифровка в `infra/secrets/runtime/` (git-ignored, 0600/0700). Существующие секреты не перегенерируются; материализация идемпотентна и пишет файлы на месте (замена файлов ломает bind mount запущенных контейнеров — найдено тестом). В CI (`AI_RES_SECRETS_WORLD_READABLE=1`) файлы 0644/0755 из-за Linux bind mount с разными uid контейнеров. Сканер репозитория (`scan_secrets.py`) ищет ключи, литеральные присвоения, URL с учётными данными, текущие значения секретов и незашифрованные файлы в `encrypted/`. Зашифрованный файл per-machine (age-ключ разработчика), не коммитится; DOC-015 §17.17 («секреты в Git зашифрованы SOPS») относится к общим секретам поставки, которых в S03 нет. Локальный TLS CA/сертификат Postgres генерируются вместе с секретами. |
| Обоснование | Нет default credentials и plaintext в Git; воспроизводимо; ключ вне репозитория. |
| Влияние на компоненты/контракты | S03, S07 |
| Риски и компромиссы | Файл `local.enc.yaml` per-machine и не коммитится (git-ignored): шифрован под ключ конкретной машины, на чужой машине и в CI секреты генерируются заново, при отсутствии ключа и наличии файла — явная ошибка; ротация и аудит доступа не реализованы (runbook DOC-019 §5 — позже); sops/age ставятся brew (локально) и из закреплённых релизов (CI), хэш age закреплён по первому проверенному скачиванию (апстрим не публикует checksums). |
| Затронутые тесты | runtime: секреты отсутствуют в inspect/env/логах/слоях образов; tests/test_scan_secrets.py: 8 |

## ADR-046 — Роли PostgreSQL S04: provisioning под суперпользователем, ревизия PDB-0001 только проверяет, drift-коррекция

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Промпт S04 требует «PDB-0001: создание schemas, ролей». Но `ai_res_migrator` по Strategy §1.5/§2 не имеет CREATEROLE, а пароли не задаются SQL-миграцией (Strategy §2, DOC-069 §3): роли и пароли миграция создать не может. DOC-069 (WORKING) — шаблон, не исполнимая история. |
| Связанные требования | PERSIST-005..007, DBM-006, DBM-012, DBM-016; SEC P0 |
| Документы и разделы | DOC-068 §1.5–§1.9, §2; DOC-072 §9; DOC-069 (WORKING); ADR-015, ADR-034, ADR-036 |
| Альтернативы | (а) Выдать migrator CREATEROLE (нарушает DOC-068 §1.8); (б) создавать роли в ревизии под суперпользователем (migrator не суперпользователь); (в) provisioning вне Alembic + проверка в ревизии |
| Решение | (в). `infra/config/postgres/provision_roles.sql` (psql, суперпользователь, часть one-shot `postgres-provision`; тот же файл использует тестовый harness) создаёт группы `*_group` (NOLOGIN) и LOGIN-роли `ai_res_migrator/api/outbox_dispatcher/event_consumer/auditor/backup` (+ `ai_res_checkpointer_group`, членство `ai_res_checkpointer`), задаёт SCRAM-пароли из Compose secrets, атрибуты (NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOREPLICATION/NOBYPASSRLS), владельца БД, `GRANT CONNECT`, role-level `search_path=pg_catalog`, `statement_timeout 15s`, `lock_timeout 2s`, `idle_in_transaction_session_timeout 30s` (значения шаблона DOC-069 §8, WORKING). Скрипт **идемпотентен и возвращает к эталону**: снимает любые членства вне ожидаемого набора (`REVOKE … GRANTED BY`), сбрасывает ADMIN OPTION и явно задаёт опции (`WITH ADMIN FALSE, INHERIT, SET`), `RESET ALL` для role-wide и role-in-database настроек, отзывает лишние `CONNECT`, возвращает владельца БД. Группы — `INHERIT TRUE, SET FALSE`; migrator→owner — `INHERIT FALSE, SET TRUE`. Ревизия PDB-0001 выполняет fail-fast preflight (роли существуют, атрибуты, NOLOGIN у групп, нет членства в owner, search_path зафиксирован, `platform` принадлежит owner) и **ничего не чинит**; затем создаёт 17 схем (`CREATE SCHEMA … AUTHORIZATION ai_res_owner`, строго, без IF NOT EXISTS), `REVOKE ALL … FROM PUBLIC`, `GRANT USAGE` группам (api: все 18 схем; outbox: operations, agents, audit; consumer: operations, agents, execution, audit; auditor: audit — по ADR-034), `ALTER DEFAULT PRIVILEGES FOR ROLE ai_res_owner REVOKE … FROM PUBLIC` (содержательно — для функций и типов). `public`: у PUBLIC отозваны все права (в т.ч. USAGE); расширениям в `public` (pgvector, S27) потребуется отдельное явное решение. `ai_res_backup`: роль без прав на данные и без строки в `pg_hba`; профиль привилегий — S32. `postgres` в `pg_hba` не ограничен по адресу (наследие S03, G-44). |
| Обоснование | Соблюдает DOC-068 (migrator без CREATEROLE, пароли вне миграций) и даёт проверяемую базовую линию: слабая настройка ролей останавливает миграцию целиком (транзакционный DDL откатывает схемы). Drift-коррекция закрывает класс «ручная выдача прав переживает повторный provisioning» — найден тестами. |
| Влияние на компоненты/контракты | S03 (provision.sh, hba, secrets), S05+ (грантовые ревизии наследуют роли) |
| Риски и компромиссы | Отклонение от формулировки промпта («ревизия создаёт роли») обосновано DOC-068; миграция не может быть «самодостаточной» на пустом кластере — нужен provisioning (так же, как для БД и `langgraph` в S03). Редактирование уже применённой ревизии: PDB-0001 правилась до первого общего применения, только локальный dev и тестовые контейнеры. |
| Затронутые тесты | test_migrations (sabotage ×5, drift-коррекция), test_roles_and_grants (атрибуты, SCRAM, DDL-отказы, матрица USAGE), SABOTAGE ×37, runtime test_persistence |

## ADR-047 — Миграционная среда S04: Alembic env, SET ROLE owner, advisory lock, одноразовая служба `migrate`, WORKING-таймауты

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Blueprint §4.2/§10 задают требования к env.py и отдельному migration job, но не конкретику: как создать schema `platform` для `alembic_version`, как сериализовать запуски, как запускать job в образе, какие таймауты. |
| Связанные требования | PERSIST-001, -003, -004, -020; DBM-001..003 |
| Документы и разделы | DOC-072 §4, §8, §10; DOC-068 §4; DOC-064 §11; ADR-003, ADR-011, ADR-035 |
| Альтернативы | Запуск миграции при старте API (запрещён); отдельный образ migrate; `Base.metadata.create_all` (запрещён) |
| Решение | (1) `alembic.ini` без DSN, `script_location = ai_res.db:migrations` (работает и из установленного пакета в образе). (2) `env.py`: настройки только из `AI_RES_DB_*` (пароль — файл), отказ под SUPERUSER/BYPASSRLS, `pg_advisory_lock(hashtextextended('ai_res.alembic.migrations',0))` (ожидание ограничено `lock_timeout`), `SET ROLE ai_res_owner`, bootstrap-исключение `CREATE SCHEMA IF NOT EXISTS platform` (Alembic создаёт version table до первой ревизии), `version_table_schema=platform`, allowlist 18 схем через `include_name` (нет `public`, `temporal`, `langgraph`), `compare_type=True`, `compare_server_default=False` до первого drift review; вложенный cleanup в `finally` (rollback → RESET ROLE → unlock с проверкой результата). (3) Одноразовая Compose-служба `migrate`: тот же образ `ai-res/api:dev`, команда `alembic upgrade head`, TLS verify-full, секреты — только `migrator_db_password` и CA; `api` ждёт её завершения (порядок, не запуск). (4) Таймауты миграционного профиля — WORKING: statement 60 с, lock 5 с, idle-in-transaction 60 с (технические значения, не SLO; OD-02). (5) Формат revision: filename `NNNN_intent.py`, id — hex; downgrade PDB-0001 — `NotImplementedError` (forward-fix). (6) Alembic присутствует в образе API (один образ с `migrate`); API-процесс его не импортирует (AST-тест). (7) PERSIST-002 (previous revision): до второй реальной ревизии тривиален; тест — в S05. PERSIST-004 доказан синтетической test-only ревизией с `autocommit_block` + `CREATE INDEX CONCURRENTLY` (ADR-011). |
| Обоснование | Единственный путь DDL, сериализован, не требует суперпользователя, воспроизводим из образа. |
| Влияние на компоненты/контракты | S05+ (ревизии), infra (Compose), CI |
| Риски и компромиссы | Alembic в runtime-образе API — лишняя поверхность (решение: допустимо, отдельный stage — позже, G-45); значения таймаутов WORKING; `long_transaction` в preflight best-effort без `pg_read_all_stats` (G-41). |
| Затронутые тесты | test_migration_graph, test_no_startup_migration, test_migrations (lock, superuser refusal, autocommit), runtime (migrate exit 0, idempotent rerun) |

## ADR-048 — Контроль дрейфа и аудит: reviewed snapshot (pg_dump + каталог), audit SQL как release gate, positive controls

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Промпт требует «Design snapshot schema_snapshot.sql + drift check» и «Grants audit автоматизирован в CI»; формат не задан. Независимое review показало, что проверки без positive control проходят вакуозно. |
| Связанные требования | PERSIST-024, DBM-006, DBM-012, DBM-017; Blueprint §9–§10, §12 |
| Документы и разделы | DOC-072 §9, §10, §12; DOC-068 §8 |
| Альтернативы | Сравнение с design DDL DOC-065 (WORKING, не соответствует принятым решениям ADR-011/034); `alembic check` (не видит роли/гранты/RLS) |
| Решение | (1) Snapshot `backend/ops/postgres/schema_snapshot.sql` = нормализованный `pg_dump --schema-only` (тот же major внутри контейнера; схемы, владельцы, ACL, default privileges, политики; без комментариев/`\\restrict`) + каталожная секция (атрибуты ролей, членства с опциями, role settings, ACL БД; без паролей). Drift = неравенство после `upgrade head`; обновление — `make db-snapshot` и ручной разбор diff; в CI установка `UPDATE_SCHEMA_SNAPSHOT` запрещена. (2) Audit SQL в `backend/ops/postgres/` (`preflight`, `postflight`, `grants_audit`, `rls_coverage`) возвращают строки-нарушения; пусто = пройдено; `audit.sh` — release gate (exit 1 при нарушении, exit 2 при ошибке/пустом файле). RLS-gate default-fail: любая таблица доменных схем без ENABLE+FORCE RLS и политики должна быть в явном `exempt` (сейчас только `platform.alembic_version`). (3) Каждая проверка имеет positive control: параметризованный тест портит состояние и ожидает конкретное имя нарушения (37 случаев), проверки отсутствующих ролей не проходят вакуозно, gate на живом стеке падает на реально испорченном состоянии. (4) Ложное срабатывание (автоматические array-типы строк таблиц) исключено явно. |
| Обоснование | Дрейф и ослабление прав обнаруживаются автоматически и воспроизводимо; пустой результат имеет смысл только вместе с контролем. |
| Влияние на компоненты/контракты | S05+ (каждая таблица: RLS, exempt, snapshot), CI |
| Риски и компромиссы | Snapshot привязан к PG 16.15 (minor — осознанная перегенерация); `rls_coverage` не доказывает корректность выражения политики (это тесты S05); матрица USAGE — только snapshot и тест. |
| Затронутые тесты | test_schema_drift (3), SABOTAGE (37), test_audits_report_missing_roles, runtime audit gate ×3 |

## ADR-049 — Runtime-слой persistence: engine, Unit of Work, tenant context (один раз на транзакцию), конфигурация db_*

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | Blueprint §7–§8 требуют явные транзакции, transaction-local контекст и pool-политику; выбор конкретных механизмов (async, сброс контекста, ошибки begin) оставлен реализации. |
| Связанные требования | PERSIST-008..010, DBM-008..010, DBM-014; INF-MVP |
| Документы и разделы | DOC-072 §7, §8; DOC-068 §3, §7; ADR-008 |
| Альтернативы | Session-level `SET`; middleware, ставящий контекст на соединение; `autobegin` сессии |
| Решение | (1) `db/engine.py`: async engine psycopg 3, `pool_pre_ping`, `pool_recycle` из настроек, `pool_reset_on_return=rollback`; libpq `options` задают `search_path=pg_catalog`, `statement_timeout`, `lock_timeout`, `idle_in_transaction_session_timeout`; `application_name`; TLS `verify-full` (отключение допустимо только в environment local/test); пароль только из файла, URL не логируется. (2) `db/tenant_context.py`: `set_config(:name,:value,true)` с bind-параметрами, принимает только `UUID`, пустой project → `''`; политики используют `NULLIF(current_setting(…, true), '')::uuid`. (3) `db/session.py`: `UnitOfWork` — BEGIN при входе, COMMIT только при чистом выходе, ROLLBACK при любом исключении, `autobegin=False`, закрытие сессии при сбое BEGIN; `with_tenant` допускается **один раз** за транзакцию (смена tenant внутри транзакции — `RuntimeError`). (4) Поля `db_*` добавлены в строгий `Settings` (секреты — только `*_file`). (5) Import-linter: `ai_res.db` не зависит от `api`, `modules`, `llm`. |
| Обоснование | Контекст не может пережить транзакцию или смениться внутри неё; ошибка конфигурации — отказ запуска. |
| Влияние на компоненты/контракты | S05–S10 (репозитории, Application Services), S07 (Policy Engine ставит контекст после авторизации) |
| Риски и компромиссы | S04 не содержит доменных таблиц: поведение RLS проверено на test-only probe-таблице с политикой формы DOC-069; реальные политики и негативные тесты — S05. GUC-контекст не защищает от произвольного SQL под API-идентичностью (Strategy §1.12) — документированное ограничение. |
| Затронутые тесты | test_tenant_context (11), test_db_layer (unit), мутация session-level SET обнаружена |

## ADR-050 — S05 срез A: физический дизайн iam / organization / project, общие row guards, справочник ролей

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DDL v1.0 не содержит iam/organization/project; ADR-016 поручает спроектировать таблицы из DOC-005. Словарь ролей DOC-069 / Identity Access Control v1.5 §4 — «стартовый, не окончательная матрица» (WORKING). |
| Связанные требования | DATA-MVP, PERSIST-005..011; DOC-005 §5, §15, §16 |
| Документы и разделы | DOC-005 §5.1–5.3, §15, §16; Identity Access Control v1.5 §4; Blueprint §7, §9; Roles_RLS_v1.0.sql |
| Альтернативы | (а) глобальные iam.users без organization_id и RLS через членство — INSERT пользователя невозможен до членства, вход по e-mail до выбора tenant неразрешим; (б) CHECK-словарь ролей — расширяется только пересозданием ограничения; (в) триггеры вместо composite FK |
| Решение | (1) Все iam-таблицы (users, credentials, sessions, mfa_factors, mfa_recovery_codes, service_identities) несут `organization_id NOT NULL` (домашняя организация, MVP: одна организация на пользователя; многооргановость — через organization.memberships); связь с пользователем — composite FK `(organization_id,user_id)`, межорганизационные связи невозможны на уровне БД. (2) RLS FORCE + политика `organization_id = NULLIF(current_setting('app.organization_id', true),'')::uuid` (organizations — по `id`), `FOR ALL TO ai_res_api_group`, USING = WITH CHECK; grants SELECT/INSERT/UPDATE, без DELETE. Контекст проекта на этих таблицах не требуется (org-level доступ; проектная изоляция — на work/operations/agents/execution). (3) Роли — справочник `iam.roles(code, org_level, project_level)` с семью значениями из IAM v1.5 §4 (WORKING); memberships/project_memberships ссылаются composite FK `(role_code, org_level|project_level)`, поэтому проектная роль не назначается на уровне организации и наоборот. Справочник не tenant-данные: исключён из RLS в `rls_coverage.sql` с причиной, а новая проверка `exempt_table_writable_by_runtime` требует, чтобы runtime не мог писать в исключения. (4) Секреты: credentials принимают только `$argon2id$…`; sessions хранят только 32-байтовые digest токена и CSRF (сырой токен не хранится); TOTP-секрет — `secret_ciphertext` (шифрование и ключи — S07/Secrets). (5) Общие guards в `platform`: `touch_row()` (row_version обязан расти ровно на 1, иначе 23000; выставляет updated_at), `keep_columns_immutable(cols…)` (идентификаторы и scope-колонки), `reject_modification()` (для immutable-таблиц следующих срезов). Функции не SECURITY DEFINER. (6) Минимальные словари статусов (organizations/projects ACTIVE|ARCHIVED, users/service_identities ACTIVE|DISABLED, memberships ACTIVE|SUSPENDED|REVOKED) и service_kind — предложение Implementation Lead, WORKING, расширяются ревизией. |
| Обоснование | Единообразный tenant-контур, невозможность cross-org связей без доверия к приложению, отсутствие секретов в БД, обязательная оптимистичная блокировка на уровне БД. |
| Влияние на компоненты/контракты | S05 срезы B–E, S06, S07 (auth), S08–S09 (repositories) |
| Риски и компромиссы | Вход по e-mail до установки tenant-контекста при FORCE RLS даёт ноль строк: механизм pre-auth lookup (организация по slug/хосту, узкая функция из allowlist SECURITY DEFINER в grants_audit) — решение S07, фиксируется в KNOWN_GAPS. Словари статусов и ролей WORKING. |
| Затронутые тесты | test_identity_org_project_schema (26): default-deny ×9, A/B isolation, WITH CHECK, composite FK ×3, role FK, argon2id CHECK, digests, row_version CAS, immutable scope, no DELETE/TRUNCATE/DDL, auditor/dispatcher denied; rls_coverage/grants_audit/postflight clean |

## ADR-051 — S05 срез B: operations, operation_events и work — целостность на уровне БД, append-only события, закрытые Operation

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DDL v1.0 §1–§3 задаёт Operation, события и связь Task↔Operation, но не задаёт work.epics/tasks/task_dependencies; OAS Task требует `epicId`, но не задаёт словари статуса/приоритета/типа. |
| Связанные требования | PERSIST-005..012, TX-01..TX-03; ADR-011, ADR-012, ADR-013, ADR-034 |
| Документы и разделы | DOC-065 (DDL v1.0) §1–§3; DOC-064 §5.1–5.4, §6; Domain Model v1.9 §5.4–5.5, §10.2, §25–26; State Machine v1.2 |
| Альтернативы | (а) последовательность событий только контрактом репозитория (риск молчаливого разрыва); (б) обновляемые события с audit; (в) Task без Epic; (г) выдумать enum статусов Task |
| Решение | (1) Greenfield: `work.tasks.operation_id NOT NULL`, `UNIQUE(operation_id,id)`, составной FK `(organization_id,project_id,operation_id)` на operations — Task невозможно привязать к Operation другого проекта. `epic_id NOT NULL` (OAS). Parent Operation и lineage `derived_from_task_id` (ADR-034) — тоже составные FK внутри проекта. (2) `operation_type` — справочник `operations.operation_types` (4 значения ADR-013), runtime только SELECT, исключён из RLS с причиной. (3) Целостность последовательности событий проверяется БД при COMMIT (deferred constraint trigger на событиях и на `operations.last_event_sequence`): число событий = max(sequence) = last_event_sequence; контракт репозитория — UPDATE … `last_event_sequence+1` RETURNING под row lock, затем INSERT этой последовательности (MAX()+1 не используется). (4) События append-only для всех: нет UPDATE/DELETE/TRUNCATE у API и триггеры `reject_modification` (включая суперпользователя). RLS событий — через родительскую Operation (шаблон DOC-069 §7). (5) Terminal Operation замораживается полностью (`freeze_when_status_in`): статус не переоткрывается и ничего не меняется; терминальное событие добавляется в той же транзакции, что и переход. (6) Task создаётся только в открытой Operation (`require_open_operation`, ADR-012); rework = новая Operation + Task с `derived_from_task_id`. (7) Статус/приоритет/тип Epic и Task — только формат `^[A-Z][A-Z_]*$` (словарь не задан нормативно, G-49); `task_dependencies` — `dependency_type='BLOCKS'` (WORKING), SELECT/INSERT, циклы — детерминированная проверка домена до активации плана. (8) Отклонение от DOC-069 §5: `ai_res_outbox_group`/`ai_res_consumer_group` не получают SELECT на таблицы событий (без политики FORCE RLS даёт 0 строк; G-50). |
| Обоснование | Инварианты TX-01..03 и PERSIST-012 держатся независимо от дисциплины приложения; нет молчаливого разрыва последовательности, переоткрытия terminal и cross-project связей. |
| Влияние на компоненты/контракты | S05 срезы C–E, S08–S11, S21 |
| Риски и компромиссы | Deferred trigger добавляет два запроса на commit на событие (измерить в S38); terminal-заморозка запрещает поздние обновления progress — проверить с Temporal-интеграцией (S11); словари Task WORKING. |
| Затронутые тесты | test_operations_work_schema (23): default-deny ×5 (+ org-only context), изоляция A/B и sibling project, NOT NULL operation_id, Task в чужой/terminal Operation, rework chain, immutability, dependencies (self/cross/dup), append-only (api и superuser), contiguity/gap/duplicate, PERSIST-012 (8×5 потоков), rollback-атомарность, no access для outbox/consumer/auditor |

## ADR-052 — S05 срез C: agents и execution — инварианты Readiness Gate на уровне БД, insert-only история и результаты

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DDL v1.0 §4–§6 и State Machine v1.2 расходятся: DDL допускает evaluation_status IN_PROGRESS и 5 derivation_reason, JSON v1.2 (новее) — только COMPLETED/EVALUATOR_ERROR и 6 причин (+SPECIALIST_HANDOFF). Таблицы worker_results в DDL нет (ADR-016). |
| Связанные требования | PERSIST-005..012, ADR-016, ADR-023, ADR-034; Readiness Gate invariants (State Machine v1.2) |
| Документы и разделы | DOC-065 §4–§6; DOC-064 §5.3–5.4, §6 (п.1, 7, 11, 12); State Machine v1.2; Operation & Readiness Gate Decision v1.6 §3; Domain Model v1.9 §11.2 |
| Альтернативы | (а) следовать DDL с IN_PROGRESS и UPDATE оценки до завершения; (б) проверять инварианты старта только в приложении; (в) FK worker_runs→tasks только по (operation_id,id) |
| Решение | (1) Расхождение DDL↔JSON решено в пользу JSON v1.2 (последняя BASELINED версия): `evaluation_status ∈ {COMPLETED, EVALUATOR_ERROR}`, `COMPLETED ⇔ gate_outcome и evaluated_at заданы` (EVALUATOR_ERROR не может нести READY — fail-closed), поэтому оценка вставляется один раз и не обновляется; derivation_reason ∈ 6 значений. Согласование — NCP-02. (2) `worker_runs → tasks` составным FK `(organization_id, project_id, operation_id, task_id)` (добавлен `UNIQUE(org,project,operation_id,id)` на tasks): WorkerRun не может ссылаться на Task из другой Operation/проекта; WorkerRun не создаётся в terminal Operation (тот же guard, что для Task). (3) Старт: CHECK — статусы, достижимые только после старта (STARTING … UNVERIFIED), и `started_at` требуют `started_with_readiness_evaluation_id`; trigger `guard_worker_run_start` допускает установку только на COMPLETED READY/READY_WITH_LIMITATIONS (BLOCKED, STALE, EVALUATOR_ERROR отклоняются), отсутствие или чужая оценка отсекается deferred composite FK `(id, started_with…) → evaluations(worker_run_id,id)`; после установки ссылка неизменна. `latest_readiness_evaluation_id` меняется до и после старта. (4) readiness_evaluations, readiness_check_results, worker_run_events, worker_results — INSERT-only: нет UPDATE/DELETE у API и trigger `reject_modification` для всех, включая суперпользователя; TRUNCATE закрыт триггером либо самим PostgreSQL (таблица под FK). Check results допускаются только в транзакции, создавшей оценку (`created_at = now()`), иначе завершённая оценка «пополнялась» бы задним числом. (5) worker_results: один результат на run (rework = новый run, ADR-016), `payload` — объект (jsonb), `contract_version`, SHA-256 payload; scoped-unique `(org, project, worker_run_id)`, чтобы чужой tenant получал FK-ошибку, а не unique-оракул (G-52). Поля контракта DOC-007 — WORKING: структура payload валидируется контрактом в приложении. (6) Terminal WorkerRun заморожен целиком; `finished_at ⇔ terminal`; lineage: `derived_from` ⇔ `derivation_reason`, внутри проекта. (7) События WorkerRun — контроль последовательности при COMMIT тем же deferred trigger, что у Operation (ADR-051). RLS детей — через родительский WorkerRun (шаблон DOC-069). (8) Статус CANCEL_REQUESTED добавлен в словарь WorkerRun (есть в transitions JSON, нет в DDL CHECK). |
| Обоснование | Gate нельзя обойти даже ошибкой приложения: невозможно записать запуск без валидной неизменяемой оценки, переписать историю или результат. |
| Влияние на компоненты/контракты | S05 срезы D–E, S13 (Gate), S14–S15 (Worker), S11 (Temporal activities) |
| Риски и компромиссы | FK на WorkerDefinitionVersion/ContextPackageVersion отложены (G-51); переходы не в БД (G-53); same-transaction guard требует, чтобы evaluator писал оценку и проверки одной транзакцией (это и есть проектный контракт, проверить в S13). |
| Затронутые тесты | test_agents_execution_schema (23): default-deny ×5, изоляция, scope/operation FK, terminal Operation, started⇒evaluation, BLOCKED/STALE/ERROR/чужая оценка, immutability started_with, shape оценки, insert-only (api + superuser), same-transaction check results, worker_results (unique/object/immutable/foreign FK), freeze terminal, lineage, events sequence/append-only, no access outbox/consumer/auditor |

## ADR-053 — S05 срез D: outbox, inbox, audit_events, idempotency_records и reference aggregate_types — права и RLS по ADR-034

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия, Master Implementation Initialization) |
| Проблема и контекст | DDL v1.0 §7–§9 не содержит tenant-колонок у outbox/idempotency и таблицы audit_events; DOC-069 даёт API UPDATE на idempotency и outbox-группе SELECT/INSERT/UPDATE; ADR-034 требует INSERT-only для API и cross-tenant политики сервисных групп. |
| Связанные требования | PERSIST-012..014, TX-01, ADR-016, ADR-024, ADR-034 (2)(4), THR-015 |
| Документы и разделы | DOC-065 §7–§9; DOC-064 §5.5–5.7, §6; DOC-069 §5, §7; Domain Model v1.9 §13 |
| Альтернативы | (а) политика `USING (true)` для outbox без allowlist (ломает default-fail rls_coverage); (б) tenant GUC для dispatcher/consumer (они обслуживают все tenants); (в) outbox через EXISTS по агрегату (полиморфный aggregate_type) |
| Решение | (1) `audit.outbox_events` и `audit.audit_events` получили `organization_id`/`project_id` (outbox: NOT NULL, audit: project NULL для org-level действий), составные FK на projects — иначе RLS строится только полиморфным EXISTS. (2) API: INSERT-only на outbox и audit_events (политики FOR INSERT WITH CHECK по scope; без SELECT/UPDATE/DELETE/TRUNCATE) — THR-015. Dispatcher: SELECT + UPDATE только delivery-колонок (status, available_at, attempt_count, last_error_code, lease_owner, lease_until, published_at), политики `USING (true)` только для `ai_res_outbox_group`; SKIP LOCKED работает (UPDATE-привилегия на колонки). Consumer: INSERT + UPDATE(status, processed_at, error_code) на inbox, cross-tenant, без доступа к outbox и доменным таблицам. Auditor: SELECT audit_events по organization context, default-deny без него. Тriggers `keep_columns_immutable` дублируют колонковые гранты для owner-пути. (3) `rls_coverage.sql`: «always true» допустим только для трёх именованных политик (`cross_tenant` allowlist с причиной) и только если роли политики ⊆ {outbox_group, consumer_group}; иначе нарушение (sabotage-тест). `audit.aggregate_types` — reference, исключён из RLS с причиной, без runtime grants (FK проверяет владелец). (4) Состояния: `IN_FLIGHT ⇔ lease_owner и lease_until`, `PUBLISHED ⇔ published_at`, `PROCESSED ⇔ processed_at`. (5) Atomicity: deferred trigger «outbox-строка описывает реальное событие своего агрегата (event_id, aggregate, sequence)» — orphan откатывает транзакцию; обратное направление остаётся в репозитории (G-54). Новый aggregate_type требует расширения функции в той же ревизии (иначе исключение). (6) audit_events иммутабельны для всех (reject_modification, включая owner/суперпользователя). (7) `platform.idempotency_records`: добавлены `organization_id`, `project_id`, `key_id` (ADR-024); ключ хранится только как HMAC-digest; unique `(organization_id, scope_type, scope_id, key_digest)` — scoped, чужой tenant не получает unique-оракул (G-52); fingerprint и ключевые поля иммутабельны, COMPLETED/REJECTED заморожены (replay читает, не переписывает), `completed_at ⇔ status ≠ IN_PROGRESS`; RLS: организация + `project_id IS NOT DISTINCT FROM` контекст проекта; DELETE нет. |
| Обоснование | Минимальные права каждому принципалу; журнал и outbox нельзя переписать; сервисные cross-tenant роли ограничены колонками и явно перечислены. |
| Влияние на компоненты/контракты | S05 срез E, S07 (Audit/Idempotency), S09 (команды), S10 (dispatcher/inbox) |
| Риски и компромиссы | Dispatcher видит envelope всех tenants — envelope не должен содержать секреты и полный контент (правило событий); lease/retry параметры WORKING; значения словарей audit WORKING (G-55). |
| Затронутые тесты | test_audit_platform_schema (14): allowlist cross-tenant + sabotage, API INSERT-only и scope, orphan/чужой outbox, unique/FK, атомарность в обе стороны, dispatcher cross-tenant+колонки+SKIP LOCKED+состояния, inbox дедуп/колонки, audit immutable + auditor per org, idempotency (scope, frozen, fingerprint, нет raw key), PERSIST-013 (10 потоков → 1 запись), reference read-only |

## ADR-054 — S05: CloudEvents-envelope Operation/WorkerRun событий строго по каноническим сообщениям AsyncAPI v1.6 (G-56, вариант A)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Владелец проекта (выбор варианта A по G-56, 2026-11-11); детали реализации — Implementation Lead |
| Проблема и контекст | Envelope из среза E содержал 8 нестандартных атрибутов верхнего уровня (`organizationid`, `aggregatetype`, …), без `dataschema`, `operationId`, `actor`, `transition`, с коротким `type`; AsyncAPI v1.6 для канонических сообщений требует ровно 9 атрибутов (`additionalProperties: false`) и `data` по `OperationWorkerRunEventData`. Колонка `audit.outbox_events.envelope` иммутабельна, поэтому исправлять форму надо до появления данных. |
| Связанные требования | DOC-008 AsyncAPI v1.6; Event Model v1.4 §4–§5; State Machine v1.2 (operationEventTypes/workerRunEventTypes); coding-standards (CloudEvents, controlled registry); ADR-053 |
| Документы и разделы | AsyncAPI v1.6 components.messages (com.aires.operation.*.v1, com.aires.worker_run.*.v1), schemas.OperationWorkerRunEventData; Event Model v1.4 §4; API Contracts v1.10 §Events |
| Альтернативы | (B) оставить extension-атрибуты и менять контракт; (C) хранить внутреннюю запись и собирать wire-форму в dispatcher (S10); (D) гибрид A+C |
| Решение | (1) `modules/events/envelope.py` строит envelope как чистую функцию: ровно specversion/id/source/type/subject/time/datacontenttype/dataschema/data; tenant, aggregate, operationId, actor, correlationId, causationId, reasonCode, transition, refs — в `data`; event-specific поля (`EventSpec.data`) — в `data.details`; необязательные поля опускаются, а не null. (2) `type = com.aires.<короткое имя>.v<schemaVersion>`; реестры коротких имён = State Machine v1.2 (drift-тест); неизвестный тип, актёр вне {SYSTEM,USER,MANAGER,WORKER,SERVICE} или major-версия вне {1} — ValueError до записи (fail-closed); CHECK на `actor_type` в таблицах истории. (3) `source`/`subject` выводятся из вида агрегата (`urn:aires:operations`, `operations/{id}`, `worker-runs/{id}`), а не передаются вызывающим; `append_event` принимает `operation_id` (для WorkerRun — владеющая Operation). (4) Deferred-триггер `audit.assert_outbox_matches_event` сверяет envelope со столбцами строки (id, type, eventId, organizationId, projectId, aggregateType/Id/Sequence): подделанный envelope чужого tenant отклоняется на COMMIT. (5) Контрактный тест (jsonschema+referencing, закреплены в uv.lock) валидирует envelope каждого из 36 канонических типов против настоящих схем AsyncAPI и проверяет, что схема отвергает прежнюю форму. (6) `data.eventType` НЕ включается: Event Model v1.4 §4 требует его, AsyncAPI запрещает — противоречие передано владельцу (NCP-09), следуем AsyncAPI. |
| Обоснование | Один envelope, соответствующий BASELINED контракту, без технического долга в неизменяемых outbox-строках; нарушение формы ловится тестом, а подделка tenant — базой данных. |
| Влияние на компоненты/контракты | S10 (dispatcher/SSE/consumers читают envelope), S08–S09 (команды формируют EventSpec), S11 (Temporal activities), контрактные тесты событий |
| Риски и компромиссы | WORKING и не зафиксированы нормативно: форма `dataschema` (`urn:aires:schemas:<type>`) и `source` WorkerRun-событий (`urn:aires:worker-runs`) — централизованы в envelope.py, смена = правка констант до S10 (иммутабельные строки до этого не появятся в production). `worker_run.created` есть в State Machine v1.2, но не имеет канонического сообщения в AsyncAPI v1.6: событие строится по тому же шаблону и в тесте названо явно как известный пробел (NCP-11), не молчаливое исключение. Утверждение «соответствует AsyncAPI» верно только для 36 смоделированных типов. |
| Затронутые тесты | tests/contract/test_event_envelope.py (11: реестры = State Machine, пробел AsyncAPI ровно `worker_run.created`, 36 типов × минимум/все опции валидны, схема отвергает старую форму/без dataschema/без operationId/актёр WORKER_RUN/eventType, fail-closed идентичность); test_audit_platform_schema (подделка envelope ×6 откатывает транзакцию); test_repositories (канонический envelope, неизвестный тип/актёр/версия отклоняются до записи) |

## ADR-055 — S05: migration-политики owner под FORCE RLS (ADR-034 п.5, вариант 1) и hardening по независимым review

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Владелец проекта (выбор варианта 1 по H1, 2026-11-11); детали — Implementation Lead |
| Проблема и контекст | Независимый architect-review нашёл, что ADR-034 п.5 («для migrator/owner при FORCE RLS — явные migration-политики; backfill проверяется тестом») не реализован, а PERSIST-017 идёт под суперпользователем на таблицах без RLS и ничего не доказывает: backfill тенантных таблиц под `ai_res_owner` увидел бы 0 строк и «успешно» ничего не сделал бы. Четыре review (database, security, silent-failure, architecture) нашли также дыры Gate и слабые тесты. |
| Связанные требования | ADR-034 (5), ADR-052, ADR-035, PERSIST-005..012, PERSIST-017, security.md (P0), testing-and-verification.md (negative tests) |
| Документы и разделы | Persistence Blueprint v1.0 §9; DOC-064 §6; State Machine v1.2 (invariants Gate); security.md |
| Альтернативы | (2) пересмотреть п.5 новым ADR и завести gap (выбрано не было); BYPASSRLS у migrator (запрещено); отключить FORCE для owner (ломает ADR-034 п.1) |
| Решение | (1) Ревизия 0006: для КАЖДОЙ таблицы с ENABLE+FORCE RLS политика `p_<table>_owner_migration FOR ALL TO ai_res_owner`, включённая только при транзакционном флаге `app.migration_mode='on'` (`set_config(..., true)`); без флага owner остаётся default-deny, runtime-роли политику не получают. `rls_coverage.sql` падает (`owner_migration_policy_missing`), если у RLS-таблицы нет такой гейтированной политики — следующие ревизии обязаны её создавать; два sabotage-теста. Тест `test_owner_backfill_on_a_forced_rls_table_*` идёт реальным путём migrator → `SET ROLE ai_res_owner` (контроль: без флага 0 строк; с флагом — обе организации; флаг не переживает транзакцию; API с флагом ничего не видит). Backfill остаётся под `touch_row` (row_version+1 обязателен). (2) Gate: старт требует МАКСИМАЛЬНЫЙ `evaluation_number` run (BEFORE-guard и deferred-проверка на commit); `agents.worker_results` принимается только для run с `started_with_readiness_evaluation_id` и нетерминального (`FOR SHARE` на run); UNIQUE `(organization_id, project_id, task_id, attempt_number)`. (3) Immutable: `iam.sessions.absolute_expires_at` (+ CHECK idle ≤ absolute), `operations.completion_policy_version/snapshot`. (4) Envelope outbox привязан к событию и tenant триггером (ADR-054). (5) Репозитории: guard секретов на всех jsonb-границах (`assert_no_sensitive_keys` в platform.redaction, токены digest/ciphertext/hmac/signature), `ReadinessRepository.record` валидирует до первого SQL, `cas_update` отвергает пустые изменения, outbox `mark_*` — fencing (owner+attempt+срок lease) и лимит попыток `mark_failed`; `hide_parameters=True` у runtime engine. (6) Verification-проход (2026-11-11, по решению владельца блокировки — в рамках S05): триггер `execution.lock_run_for_evaluation` + `FOR NO KEY UPDATE` на run в `guard_worker_run_start` и `require_started_open_run` (оценка, старт и результат сериализуются; двойной submit результата не даёт deadlock); `app.migration_mode` выключается `on_version_apply` после каждой ревизии; триггер outbox привязывает также `operationId`, `source`, `subject`, `dataschema`, `event_type`, `schema_version`; правило аудита сравнивает точное выражение политики; guard секретов различает secret- и content-токены (ключи-ссылки `source_id` допустимы), `refs`, `reason_code`, `error_code` проверяются по формату. |
| Обоснование | Скрытые no-op миграции и обход Gate выбором выгодной оценки — тихие отказы, которые нельзя найти позже; защита должна быть в БД и подтверждена тестами под реальными ролями. |
| Влияние на компоненты/контракты | Все будущие ревизии с tenant-таблицами (обязаны создавать owner-политику), S07 (auth lookup, column grants), S10 (dispatcher: fencing-токен), S13 (Gate: ревалидация, check_code) |
| Риски и компромиссы | Флаг `app.migration_mode` — не граница безопасности против произвольного SQL владельца роли (owner NOLOGIN, достижим только через SET ROLE у migrator, который и так выполняет DDL); удаление тенантных данных миграцией по-прежнему требует решения владельца (политика FOR ALL включает DELETE). Остаточные gap: G-59…G-68. |
| Затронутые тесты | test_migration_safety (owner backfill, PERSIST-002 с owner-политиками), test_roles_and_grants (sabotage owner_migration_policy_missing ×2), test_agents_execution_schema (start requires latest, result needs started open run, unique attempt), test_identity_org_project_schema / test_operations_work_schema (immutable), test_repositories (fencing, bounded retry, idempotency expiry/key_id, secret guards) |

## ADR-056 — S06: шаблон «идентичность + неизменяемые версии», требования и нумерация

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | DOC-005 §6, §16 требуют иммутабельных версий, контролируемого указателя текущей версии и уникальных номеров без MAX()+1; DDL v1.0 — только design snapshot. |
| Связанные требования | DOC-003, DATA-MVP-004, ADR-016, ADR-027, coding-standards (UUIDv7, MAX+1 запрещён) |
| Документы и разделы | Domain Model v1.9 §6, §16; Requirements Lifecycle v2.7 §13–§16; documentation-and-versioning.md |
| Альтернативы | Статус только на агрегате (версия остаётся «чистым» снимком); указатель без FK; нумерация MAX()+1 — отвергнуты. |
| Решение | (1) Агрегат хранит изменяемые указатель/счётчики (`current_version_id`, `last_version_number`, `row_version`); версия — insert-only, кроме именованных lifecycle-колонок, переходы которых проверяет БД (`platform.guard_status_transition`, `forbid_unset`, `require_initial_state` на INSERT). (2) Указатель — DEFERRABLE составной FK `(id, current_version_id) -> versions(parent_id, id)`: может назвать только версию того же агрегата и tenant. (3) Номера версий непрерывны (отложенная проверка при COMMIT). (4) Статусы RequirementVersion = DOC-003; граф переходов минимальный «только вперёд» (WORKING уточнения: IN_BASELINE->SUPERSEDED). CONFIRMED требует человека (`confirmed_by` FK iam.users), APPROVED — факта approval этого человека для ровно этой версии, IN_BASELINE — baseline_item. (5) Неизвестный тип: реестр `requirement_types` (BR…TR + UNKNOWN), тип вне реестра хранится как UNKNOWN с `declared_type_text`, никогда не ближайший. (6) Человекочитаемые номера: `platform.display_number_counters` (строка под блокировкой, +1 только на единицу), UNIQUE(org, project, номер). (7) Связи: requirement_epics, work.task_requirements (опционально закреплённая версия). |
| Обоснование | «Утверждённое» нельзя получить без существующего факта (approval и т.п.) ни UPDATE, ни INSERT; БД проверяет только наличие факта и что утверждающий — пользователь организации, а полномочия актора проверяет Policy Engine (S07); указатель и нумерация не рассинхронизируются. |
| Влияние на компоненты/контракты | S09 (команды требований), S26–S31, репозиторий `modules/requirements` |
| Риски и компромиссы | Расширение реестра типов на уровне организации и provenance как FK-таблица — не в scope (G-74); номера не привязаны к счётчику на уровне БД (G-72). |
| Затронутые тесты | test_domain_content_schema (immutability, UNKNOWN, lifecycle, указатель/нумерация), test_s06_repositories |

## ADR-057 — S06: sources, uploads, source_versions, extraction_records

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Нужны проверка checksum до обработки, идемпотентность финализации и дедупликация без перезаписи версий. |
| Связанные требования | Source and Context Lifecycle §3, §6; security.md (uploads); testing: duplicate ingestion, parser change |
| Документы и разделы | Domain Model §7; Source and Context Lifecycle v1.3 |
| Альтернативы | Версия из любого объекта MinIO без upload — отвергнуто (ревью C5). |
| Решение | `uploads`: PENDING->UPLOADED->VERIFIED|REJECTED|EXPIRED; VERIFIED только при совпадении checksum и размера (CHECK). `source_versions` insert-only, `object_key ⇔ upload_id` (иначе внешняя ссылка `external_ref`), создаётся из VERIFIED upload того же источника с теми же checksum/размером/типом (триггер); UNIQUE(source_id, checksum) и UNIQUE(upload_id) — повтор не создаёт дубль. `knowledge.extraction_records`: смена parser/pipeline version = новая запись, завершённая запись заморожена. Время жизни upload URL — WORKING конфигурация вызывающего. |
| Обоснование | Содержимое источника не принимается на веру: версия возможна только после проверки. |
| Влияние на компоненты/контракты | S08–S09 (upload API), S10–S11 (ingestion), репозиторий `modules/sources` |
| Риски и компромиссы | SourceFragment/SourceAssertion/DerivedFinding вне scope (G-74); object_key уникален только среди uploads. |
| Затронутые тесты | test_domain_content_schema, test_s06_repositories |

## ADR-058 — S06: traceability, rules, context, decisions

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Полиморфные ссылки не имеют FK; правила нужны трёх уровней; контекст должен быть неизменяемым снимком. |
| Связанные требования | DOC-051, RULE-MVP-02..04, ADR-018, DOC-012 (WORKING) |
| Документы и разделы | Domain Model §8, §10, §11.3; Agent Architecture Concept §15; MVP Capability Matrix RULE-MVP |
| Альтернативы | Универсальная таблица заметок для решений (запрещена); произвольные object/link types (запрещены). |
| Решение | (1) Реестры `object_types`, `link_types`, `link_type_rules` (составной FK пары); засеяны только типы из документов (REFINES, DEPENDS_ON, CONFLICTS_WITH, DUPLICATES, SUPERSEDES для REQUIREMENT↔REQUIREMENT — WORKING, расширение ревизией). Концы связи проверяются триггером на существование в том же tenant; неизвестный тип — fail closed. Подтверждение требует субъекта и evidence. (2) Правила в схеме `governance` (отдельной схемы `rules` в ADR-014 нет): SYSTEM-правила без tenant (читают все, пишут только ревизии), ORGANIZATION/PROJECT — по RLS; одна APPROVED версия на правило; неутверждённая версия не «активна»; Registry и Engine — раздельные интерфейсы (ADR-018, Engine вне scope). (3) Контекст: пакет, неизменяемая версия и элементы пишутся одной транзакцией (число элементов проверяется при COMMIT), элементы — типизированные FK, rule-элемент — только APPROVED версия, видимая tenant. (4) Решения: семь отдельных таблиц DOC-051, статусы — regex (WORKING), risk probability/impact по умолчанию UNKNOWN без числовых порогов. |
| Обоснование | Целостность там, где её может дать БД; остальное — явный WORKING. |
| Влияние на компоненты/контракты | S09, S12 (context), S26–S31, Rules Engine |
| Риски и компромиссы | Словари статусов decisions и политики правил WORKING (G-72); FK worker_runs->context_package_versions не добавлен (G-73). |
| Затронутые тесты | test_domain_content_schema (traceability, rules, context, decisions) |

## ADR-059 — S06: append-only история событий агрегатов и расширение aggregate_types

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | ADR-033: SSE строится из event history (в S06 созданы только таблицы истории — ни один продюсер событий не реализован, G-70); ADR-016/053: aggregate_types расширяется ревизиями S06/S10. |
| Связанные требования | ADR-033, ADR-034, ADR-053, PERSIST-012 |
| Документы и разделы | AsyncAPI v1.6 (RequirementVersionCreated, SourceVersionIngested, Artifact*, Baseline*, ChangeRequest*) |
| Альтернативы | Один общий журнал событий — отвергнут (расходится с operation_events/worker_run_events). |
| Решение | Таблицы `{requirement,source,artifact,baseline,change_request}_events` по образцу operation_events: insert-only для всех, RLS через агрегат, непрерывная sequence при COMMIT. `audit.aggregate_types` расширен. `assert_outbox_matches_event` намеренно НЕ расширена: outbox-строка для новых агрегатов отвергается (fail closed) до решения OD-13 (форма dataschema/source, до S10). |
| Обоснование | История готова для SSE, а публикация в outbox не появится раньше решения владельца по форме envelope. |
| Влияние на компоненты/контракты | S10 (расширить функцию и репозиторий событий), S08–S09 |
| Риски и компромиссы | Эмиссия событий этими агрегатами не реализована (G-70). |
| Затронутые тесты | test_domain_content_schema::test_event_history_is_append_only_contiguous_and_outbox_stays_fail_closed |

## ADR-060 — S06: артефакты, review/approval/publication, baseline; hardening по независимому review

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Validation, Review, Approval, Publication — разные факты; Baseline неизменяем; словарь статусов артефакта «начальный предлагаемый». |
| Связанные требования | DOC-005 §9, Artifacts Lifecycle §6, §10; documentation-and-versioning.md; ADR-037 |
| Документы и разделы | Documentation Artifacts Lifecycle v1.0 §3, §6, §10; Domain Model §9, §16 |
| Альтернативы | Единый статус «готов к публикации» — отвергнуто; смешение validation и approval — отвергнуто. |
| Решение | (1) Статусы ArtifactVersion — реестр (FK), засеян словарём §6.1; граф переходов минимальный (WORKING). APPROVED требует approval человека для ровно этой версии, PUBLISHED — publication (создаётся только для APPROVED), содержимое неизменно. (2) Reviews/approvals/publications/validation_reports — insert-only; approvals имеют типизированные FK (requirement_version | artifact_version | baseline), approver — пользователь организации. (3) Baseline и baseline_items insert-only; элементы добавляются только в транзакции создания baseline, только для APPROVED версий; число элементов проверяется при COMMIT; baseline требует APPROVED approval человека в той же транзакции; номер n следует за n-1. (4) Ревью (C1–C5, M1, M4): все lifecycle-guard-ы действуют и на INSERT (ревизия 0011, `require_initial_state`); object_key ⇔ upload; rule-элемент контекста — только APPROVED версия tenant; approver правила — из той же организации; индексы под FK. РАСХОЖДЕНИЕ: documentation-and-versioning.md называет жизненный цикл DRAFT→PROPOSED→UNDER_REVIEW→APPROVED→PUBLISHED→SUPERSEDED, Artifacts Lifecycle §6.1 — другой словарь; выбран §6.1 как профильный документ, решение — владельцу (OD-14). |
| Обоснование | Статус не может утверждать то, чего нет: факты проверяются самой БД, в том числе при INSERT. |
| Влияние на компоненты/контракты | S26–S31 (artifact/baseline/change control), S07 (approvals через Policy) |
| Риски и компромиссы | Открытые пункты review → G-72 (validation как предпосылка approval, xid-запечатывание, привязка номеров к счётчикам, статус CR, разделение обязанностей). |
| Затронутые тесты | test_domain_content_schema (artifact facts, baseline, lifecycle on INSERT, rule item tenant) |

## ADR-061 — S07: Argon2id и политика паролей

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Параметры Argon2id и состав denylist нормативно не заданы; минимум длины 15 — нормативен. |
| Связанные требования | AUTH-003, AUTH-005, AUTH-MVP-003 |
| Документы и разделы | Authentication and Session Management v1.1 §4; Security Controls v1.2 |
| Альтернативы | bcrypt/scrypt — отвергнуто (требование Argon2id); «тяжёлые» параметры без замеров — отвергнуто. |
| Решение | argon2-cffi, Argon2id; по умолчанию t=2, m=19456 KiB, p=1 (минимум OWASP; **WORKING** — до замера на целевом оборудовании, G-75), параметры в Settings. Минимум длины 15 — пол, ниже настроить нельзя; denylist — упакованный seed из 22 строк + файл (**WORKING**, G-75). Для неизвестной учётки проверяется хеш-«приманка» тех же параметров (одна проверка на любой путь). `needs_rehash` при входе. Пароль нигде не логируется и не попадает в аудит. |
| Обоснование | Единый стоимостной профиль входа не даёт отличить существующую учётку; WORKING-значения вынесены в конфигурацию, а не зашиты. |
| Влияние на компоненты/контракты | modules/iam/passwords.py, Settings, bootstrap, login, смена пароля |
| Риски и компромиссы | Параметры могут оказаться слабее/тяжелее нужного (нет benchmark); denylist неполный. |
| Затронутые тесты | test_iam_passwords, test_iam_login (счётчик проверок = 1 на любом пути) |

## ADR-062 — S07: pre-auth поиск (закрывает G-48), токен сессии и CSRF

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Таблицы `iam.users`/`iam.sessions` под FORCE RLS по организации, а поиск по cookie/логину происходит до tenant-контекста (G-48); SECURITY DEFINER и BYPASSRLS запрещены. |
| Связанные требования | AUTH-007, AUTH-008, SEC-001 |
| Документы и разделы | Authentication v1.1 §5–§6; Persistence Blueprint (RLS); database-and-migrations.md |
| Альтернативы | SECURITY DEFINER-функция поиска — отвергнуто (ослабляет модель ролей); отдельная роль с BYPASSRLS — запрещено; глобальный индекс сессий вне RLS — отвергнуто. |
| Решение | Токен сессии `<org-hex>.<random 256 бит>`: организация — только **подсказка для выбора tenant-контекста**, полномочия даёт совпадение SHA-256 дайджеста под RLS (поддельная подсказка даёт 0 строк). Логин принимает `organizationId` (или `default_organization_id` установки). В БД только дайджесты. Idle 30 мин / absolute 12 ч (конфиг.), ротация при login/MFA/смене пароля не продлевает absolute; revoke write-once (триггер). CSRF-токен = HMAC-SHA256(ключ = токен сессии, «ai-res-csrf-v1»), его можно получить заново через `GET /auth/csrf`; сравнение constant-time. Миграция не потребовалась. |
| Обоснование | Не вводит привилегированный путь мимо RLS; утечка БД не раскрывает токены. |
| Влияние на компоненты/контракты | modules/iam/{tokens,sessions}.py, api/identity.py |
| Риски и компромиссы | Утечка токена из памяти/логов даёт сессию — закрыто редактированием логов и тестом golden. |
| Затронутые тесты | test_iam_sessions, test_iam_tokens_and_request_security, test_identity_http |

## ADR-063 — S07: маршруты auth в overlay; cookie, Origin и CORS

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | В Public API v1.3 нет login/logout/MFA/password (кроме getCurrentUser); handler без контракта запрещён. |
| Связанные требования | AUTH-007, API-MVP, ADR-009/ADR-038 |
| Документы и разделы | Public API v1.3; Authentication v1.1 §6; api-and-contracts.md |
| Альтернативы | Handler без overlay — запрещено; изменение canonical v1.3 — только через NCP-06. |
| Решение | Overlay `contracts/openapi/extensions/identity_auth.yaml` (**WORKING**): login, logout, csrf, password, mfa/enrollment, mfa/enrollment/confirm, mfa/verify. Spectral-правило `aires-idempotency-key`: операция может не объявлять `Idempotency-Key` только с письменным `x-idempotency-exempt` (≥20 символов) — для обмена учётными данными повтор не должен возвращать выданную сессию. Cookie `ai_res_session` (OD-03): HttpOnly, Secure, SameSite=Lax, Path=/api/v1, без Domain; все небезопасные запросы (включая login — login-CSRF) проходят allowlist Origin/Referer; CORS не включается (deny-by-default), пустой allowlist отказывает всё. |
| Обоснование | Контракт предшествует коду; исключение из идемпотентности явное и проверяемое. |
| Влияние на компоненты/контракты | contracts/, api/identity.py, api/request_security.py, infra (AI_RES_ALLOWED_ORIGINS) |
| Риски и компромиссы | Overlay WORKING до NCP-06; wire-имена cookie/CSRF ждут security owner (OD-03). |
| Затронутые тесты | contracts tests (3), test_identity_http, infra runtime (origin/CORS через Caddy) |

## ADR-064 — S07: прогрессивная задержка входа и определение IP клиента

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | DOC-023 §4 требует rate limiting без hard lockout; пороги нормативно не заданы. |
| Связанные требования | AUTH-005, AUTH-MVP-004 |
| Документы и разделы | Authentication v1.1 §4.3; Infrastructure (ADR-020: Caddy перезаписывает X-Forwarded-For) |
| Альтернативы | Постоянная блокировка учётки — отвергнуто (DoS по чужой учётке); Redis — не в топологии MVP. |
| Решение | Счётчики по ключам account+ip, ip, account, global; задержка растёт экспоненциально от base до max, решение принимается ДО проверки пароля (верный пароль во время задержки тоже ждёт); состояние процесса, ограниченное по размеру. Все пороги — Settings (**WORKING**). XFF учитывается только от пиров из `trusted_proxy_cidrs`, берётся самый правый недоверенный хоп; пусто = XFF игнорируется. |
| Обоснование | Подделка XFF не обходит лимиты (счётчик account остаётся); нет вектора вечной блокировки. |
| Влияние на компоненты/контракты | modules/iam/throttle.py, api/client_ip.py, Settings |
| Риски и компромиссы | Состояние process-local: при нескольких процессах API лимит ослабляется (G-76); без фиксированной подсети app за Caddy IP клиента не доверяется (G-77). |
| Затронутые тесты | test_iam_throttle_and_client_ip, test_identity_http (forged XFF) |

## ADR-065 — S07: TOTP MFA, recovery codes и шифрование seed

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | MFA обязательна для привилегированных ролей; хранение seed и защита от повтора кода не заданы. |
| Связанные требования | AUTH-006, AUTH-MVP-005 |
| Документы и разделы | Authentication v1.1 §7; Security Architecture v1.2 |
| Альтернативы | Хранить seed открытым — запрещено; SMS/e-mail — вне MVP. |
| Решение | pyotp (SHA1, 6 цифр, 30 с; окно `mfa_window_steps` — **WORKING**). Seed шифруется AES-256-GCM (`SecretBox`, id ключа в blob, AAD = org/user/factor), ключ — Compose-секрет `mfa_encryption_key`. Recovery codes: 120 бит, хранится SHA-256, одноразовые. Повтор TOTP отклоняется compare-and-set по `last_used_step` + монотонный триггер БД (миграция 0012). Подтверждение enrolment и verify ротируют сессию. Сброс MFA — отдельный привилегированный путь с аудитом. |
| Обоснование | Повтор кода и подмена блоба seed между пользователями отсекаются на уровне БД/AAD. |
| Влияние на компоненты/контракты | modules/iam/{totp,secretbox,mfa}.py, миграция 0012, infra secret |
| Риски и компромиссы | Ротация ключа MFA — отдельный runbook (SEC-027, не сделан); факт «MFA обязательна для роли» принуждается Policy на привилегированных действиях, не при входе. |
| Затронутые тесты | test_iam_secretbox_and_totp, test_iam_mfa, test_identity_http (MFA flow) |

## ADR-066 — S07: bootstrap первого администратора

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Default credentials запрещены; нужен одноразовый путь создания первого admin. |
| Связанные требования | AUTH-004, AUTH-MVP-003 |
| Документы и разделы | Authentication v1.1 §3.3; security.md |
| Альтернативы | Admin из миграции/seed — отвергнуто (default credentials); HTTP-endpoint — отвергнуто (публичная поверхность). |
| Решение | CLI `python -m ai_res.cli.bootstrap` (профиль Compose `bootstrap`, `make bootstrap`): секрет и пароль — только через `getpass`, не argv/env/логи; секрет читается из Compose-файла и сравнивается constant-time. Одноразовость — singleton `platform.bootstrap_state` (миграция 0013, append-only, атомарный claim по PK); повтор → отказ, аудит `AUTH_ACCOUNT_INVITED` (SYSTEM). Печатает только идентификаторы. Секрет не монтируется в API. |
| Обоснование | Окно атаки — одна процедура с секретом, а не постоянная поверхность. |
| Влияние на компоненты/контракты | modules/iam/bootstrap.py, cli/bootstrap.py, миграция 0013, compose |
| Риски и компромиссы | Секрет не инвалидируется файлом (одноразовость — в БД); runbook не написан (G-78). |
| Затронутые тесты | test_iam_bootstrap, infra check_compose |

## ADR-067 — S07: Policy Engine — конфигурация, решения, enforcer, аудит

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | ADR-017: in-process, deny-by-default, fail-closed; матрица ролей и действий нормативно не задана. |
| Связанные требования | SEC-001, SEC-002, SEC-MVP-001, AUTH-006, AUTH-012 |
| Документы и разделы | Identity & Access Control v1.5; Security Architecture v1.2 |
| Альтернативы | Решения в коде handler-ов — отвергнуто; RLS как замена Policy — запрещено. |
| Решение | Версионируемый `policy_config.json` с закреплённым SHA-256; недопустимая/без версии/с дубликатами конфигурация = deny-all (`policy_config_invalid`). Решение: неизвестное действие, неверный тип ресурса, нет scope, не-USER актор, автономия > A2, неактивный субъект/членство, нет grant, нет MFA — DENY с reason code; человеко-только действия (`humanOnly`) недоступны сервисам/агентам. `PolicyEnforcer`: ALLOW аудируется в транзакции вызывающего (откат действия откатывает аудит), DENY — в собственной транзакции, затем 403 или одинаковый 404 при `conceal`; недоступность/таймаут/мусор → 503 (fail-closed). Матрица (`iam.*`) — **WORKING** (OD-15). |
| Обоснование | Каждое решение воспроизводимо (policy_version) и аудируется; ослабить матрицу можно только изменением конфигурации с новой контрольной суммой. |
| Влияние на компоненты/контракты | ai_res/policy/*, ports (PolicyRequest.attributes, decide_or_fail), modules/iam/accounts.py |
| Риски и компромиссы | Для `iam.self.read/logout` ALLOW не аудируется (`auditAllow:false`) — отступление от «каждое решение аудируется» (G-79); матрица не утверждена владельцем. |
| Затронутые тесты | test_policy_config (22), test_policy_engine (98), test_iam_accounts |

## ADR-068 — S07: сервис идемпотентности (HMAC + key_id)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | ADR-024; репозиторий S05 принимает готовые дайджесты — нужен слой, который их строит. |
| Связанные требования | API-MVP (Idempotency-Key), ADR-024 |
| Документы и разделы | API and Interaction Contracts v1.10; api-and-contracts.md |
| Альтернативы | Хранить ключ открытым — запрещено; общий хеш без ключа — отвергнуто (перебор). |
| Решение | Ключ 16..128 печатных ASCII. Дайджест = HMAC-SHA256(ключ из key ring, org|тип/id актора|команда|ключ); отпечаток запроса — тоже HMAC (тот же ключ записи) от канонического JSON. Поиск по дайджестам под всеми принятыми ключами кольца (ротация); advisory xact lock по неключевому хешу scope сериализует гонку на границе ротации. Файл кольца: `<id> <base64 32 байта>`, первая строка активна. Повтор → REPLAY, тот же ключ с другим телом → 409 `IDEMPOTENCY_KEY_REUSED`. TTL (`idempotency_ttl_hours`, **WORKING**, G-58). |
| Обоснование | Сырой ключ и тело не попадают в БД; параллельные одинаковые запросы дают одну запись. |
| Влияние на компоненты/контракты | modules/idempotency/service.py, Settings |
| Риски и компромиссы | Кольцо ключей не подключено к compose до первого идемпотентного endpoint (G-80); политика очистки/takeover — G-58. |
| Затронутые тесты | test_idempotency_service (18, включая мутацию: без lock гонка проваливается) |

## ADR-069 — S07: идентичности сервисов — короткоживущие токены Ed25519

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | AUTH-012: человек, сервис и Worker не подменяют друг друга; браузерная сессия не принимается Runtime. |
| Связанные требования | AUTH-012, AUTH-MVP-008, SEC-013 |
| Документы и разделы | Authentication v1.1 §8; Identity & Access Control v1.5 §3 |
| Альтернативы | Общий HMAC-секрет — отвергнуто (любой сервис подделает другого); mTLS — вне scope S07. |
| Решение | Токен `ar1.<payload>.<подпись>`: claims `iss, aud, iat, exp, jti` (без ролей и секретов), подпись Ed25519 с доменным префиксом; у каждого сервиса свой закрытый ключ, верификатор держит только публичные ключи по издателям (две записи при ротации). Срок ограничен при выпуске и при проверке (`service_token_max_ttl_seconds`, **WORKING** 300 с); неизвестная версия/лишние или дублирующиеся claims/чужая аудитория/срок — отказ; верификатор не бросает исключений. Не является Worker Run grant и не даёт прав. |
| Обоснование | Подделать токен другого сервиса можно только его ключом; сессия и сервисный токен имеют разные форматы. |
| Влияние на компоненты/контракты | modules/iam/service_tokens.py, ServiceIdentityPort |
| Риски и компромиссы | Потребителей пока нет (Manager/Worker/dispatcher — S11/S23); ключи не в compose (G-80); защиты от повтора jti нет (токены короткоживущие, аудитория ограничена). |
| Затронутые тесты | test_iam_service_tokens (22) |

## ADR-070 — S07: аудит аутентификации и отзыв сессий при изменении аккаунта

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | AUTH-008/013: события входа, MFA, смены пароля аудируются без секретов; отключение и отзыв роли немедленно закрывают сессии; сбой аудита отказывает действию. |
| Связанные требования | AUTH-008, AUTH-013, SEC-019, SEC-020 |
| Документы и разделы | Authentication v1.1 §6, §9; Security Architecture v1.2 |
| Альтернативы | Аудит «после коммита» — отвергнуто (потеря при сбое); логирование вместо аудита — запрещено. |
| Решение | `SqlAuditWriter` пишет в `audit.audit_events` в транзакции действия; ключи `details` проверяются фильтром чувствительных имён; организация обязательна. Неуспех входа аудируется в закоммиченной транзакции. `AccountService.disable_user_in/revoke_membership_in` меняют статус, отзывают все сессии (USER_DISABLED/ROLE_REVOKED) и пишут аудит одной транзакцией; нельзя отключить себя и последнего активного владельца; чужой/несуществующий пользователь — одинаковый 404. |
| Обоснование | Утверждённое событие и его аудит атомарны; отзыв не зависит от обновления UI. |
| Влияние на компоненты/контракты | modules/audit/writer.py, modules/iam/accounts.py |
| Риски и компромиссы | Расхождение портов: `AuditOutcome.ALLOWED` порта и `SUCCEEDED` в БД сведены маппингом; статусы пользователя Auth §3.1 (INVITED/SUSPENDED/LOCKED) шире `iam.users.status` (ACTIVE/DISABLED) — G-81. |
| Затронутые тесты | test_iam_audit_writer, test_iam_accounts, test_identity_http (golden логов и аудита) |

## ADR-071 — S07: счётчики ip и global — сигнал, а не отказ; фиксированная подсеть app

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Review S07 (R01/SEC-03): за одним адресом прокси лимит по IP превращается в способ отключить вход всем. Auth v1.1 §4 требует rate limit по account, source signal и глобальному порогу, но не фиксирует, что порог отказывает. |
| Связанные требования | AUTH-005 |
| Документы и разделы | Authentication v1.1 §4; Security Architecture v1.2 |
| Альтернативы | Жёсткий отказ по ip/global — отвергнуто (DoS на всех пользователей); убрать счётчики — отвергнуто (нужен сигнал атаки по многим аккаунтам). |
| Решение | Отказывают (progressive delay с потолком) только счётчики (account, ip) и account. Счётчики ip и global при достижении порога один раз пишут AUTH_RATE_LIMITED с исходом FAILED и причиной `ip_threshold_signal`/`global_threshold_signal`; режим переключается `AI_RES_LOGIN_ENFORCE_IP_GLOBAL` (WORKING, по умолчанию false). Сеть `app` получает фиксированную подсеть 172.28.20.0/24, Caddy — адрес 172.28.20.2, API доверяет X-Forwarded-For только от 172.28.20.2/32 (WORKING; подсеть может конфликтовать с сетями хоста). Решение владельца, делегировано 2026-11-12. |
| Обоснование | Задержка по аккаунту остаётся против подбора пароля; атакующий может временно замедлить конкретную жертву (принятый риск, смягчается MFA и потолком задержки). **NCP-12 (PROPOSED):** уточнить в Auth v1.1 §4, что ip/global — сигнал. |
| Влияние на компоненты/контракты | modules/iam/throttle.py, Settings, api/identity.py, infra/compose.yaml |
| Риски и компромиссы | Режим сигнала не защищает от распределённого перебора по одному аккаунту сильнее, чем account-порог; нормативный текст допускает и иное прочтение. |
| Затронутые тесты | test_iam_throttle_and_client_ip (signal mode), test_iam_login (burst), check_compose |

## ADR-072 — S07: повторное подтверждение пароля и код ответа

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Review S07 (R03, SEC-05): неверный текущий пароль при смене отдавал 401 (клиент разлогинивает пользователя); подключение TOTP не требовало свежего доказательства. |
| Связанные требования | AUTH-003, AUTH-007 |
| Документы и разделы | Authentication v1.1 §3.2, §5; NIST SP 800-63B §6.1.2 |
| Альтернативы | Оставить 401 — отвергнуто (путает с истёкшей сессией); не требовать пароль при подключении TOTP — отвергнуто (кража cookie закрепляет чужой фактор). |
| Решение | Неверный текущий пароль — 422 VALIDATION_ERROR с `errors[{field: currentPassword, reason: invalid_current_password}]`, попытка учитывается throttle. `POST /auth/mfa/enrollment` требует `currentPassword` (`AuthService.reauthenticate`: throttle, аудит AUTH_REAUTHENTICATED, 422 при ошибке). Overlay WORKING обновлён. Решение владельца, делегировано 2026-11-12. |
| Обоснование | Клиент не теряет сессию на опечатке; привязка аутентификатора требует свежей аутентификации. |
| Влияние на компоненты/контракты | api/identity.py, modules/iam/auth.py, contracts overlay |
| Риски и компромиссы | Изменение WORKING overlay; потребителей вне репозитория нет. |
| Затронутые тесты | test_identity_http (fresh password proof), test_iam_login |

## ADR-073 — S07: иерархия организационных ролей при действиях над пользователями

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-11 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Review S07 (SEC-06): ORGANIZATION_ADMIN мог отключить, отозвать членство или сбросить MFA владельца (кроме последнего). IAM v1.5 иерархию ролей не описывает. |
| Связанные требования | AUTH-008 |
| Документы и разделы | Identity & Access Control v1.5 (иерархия не определена); принцип наименьших привилегий |
| Альтернативы | Оставить только защиту последнего владельца — отвергнуто; вынести правило в матрицу политик — отвергнуто (это инвариант домена, не конфигурация). |
| Решение | `ensure_may_act_on`: ранг OWNER=2, ADMIN=1, прочие/нет=0; действие допустимо, если ранг актора строго выше ранга субъекта, либо оба OWNER. Применяется в `AccountService` (disable, revoke membership) и `MfaService.reset`; отказ — 403 ACCESS_DENIED, reason `role_hierarchy`. Защита «последнего владельца» и самоблокировки сохраняется. **WORKING**: нормативный документ молчит. Решение владельца, делегировано 2026-11-12. |
| Обоснование | Скомпрометированный администратор не снимает защиту владельцев. |
| Влияние на компоненты/контракты | modules/iam/accounts.py, modules/iam/mfa.py |
| Риски и компромиссы | Ранги вшиты в код, при новых ролях нужно расширять. Отказ иерархии аудируется отдельной транзакцией (POLICY_DECISION, DENIED, reason `role_hierarchy`), как отказы Policy Engine; если запись не удалась — 503, действие не выполняется. |
| Затронутые тесты | test_iam_accounts (role hierarchy, audit trace, 503 при сбое аудита), test_iam_mfa (reset) |

## ADR-074 — S08: слой чтения (read model), DTO, cursor-пагинация, ETag

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | 12 GET Public API v1.3 нужны с ACL, стабильной пагинацией и явным DTO; ORM-сущности наружу не отдаются. |
| Связанные требования | API-MVP-003/007, SEC-001/002 |
| Документы и разделы | Public API v1.3 (GET), API & Interaction Contracts v1.10 §3/§5/§6; api-and-contracts.md (cursor, ETag) |
| Альтернативы | Возвращать ORM-модели напрямую — отвергнуто (правило явного DTO); offset-пагинация — запрещена; count всех объектов — запрещён (утечка). |
| Решение | `modules/readmodel/queries.py` (SQL-запросы, плоские mapping) + `api/read_api.py` (маршруты и DTO-мапперы). Keyset по `(created_at,id)` / `(display_number,id)` / `(version_number,id)`, выборка limit+1 для `hasMore`. Курсор — HMAC-подписанный (S02), привязан к пользователю, операции, организации и области; форма keyset проверяется ДО транзакции (плохой курсор = 400 без обращения к БД и без аудита); пустой `cursor` = первая страница. `limit` 1..100 (OAS), вне диапазона — 422 `VALIDATION_ERROR`. TTL курсора — `cursor_ttl_seconds` (**WORKING**, 900 c). ETag — `format_etag` (вид «v<N>» в кавычках, совместим с `parse_if_match` для S09) на `getProject` и `getTask` (как объявлено в OAS). `Cache-Control: no-store`. |
| Обоснование | Один стиль пагинации и ETag для всех чтений; нет расхождения форматов между чтением и будущими записями. |
| Влияние на компоненты/контракты | api/read_api.py, modules/readmodel/, platform/config.py (`cursor_ttl_seconds`). |
| Риски и компромиссы | `listRequirementVersions`/`listArtifactVersions` в OAS без параметров `limit`/`cursor`; реализация принимает их как аддитивное расширение (G-89). TTL курсора — WORKING. |
| Затронутые тесты | test_read_api (пагинация, ничьи по времени, limit равен размеру, плохие/просроченные курсоры, ETag), test_read_api_schemathesis |

## ADR-075 — S08: разрешение проекта для GET по id, видимость списков, отсутствие вложенных соединений

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | RLS проектных таблиц требует пары (organization, project); по id объекта проект заранее неизвестен. `SECURITY DEFINER` в проекте нет, owner подчиняется FORCE RLS. |
| Связанные требования | SEC-001/002, IAM v1.5 §7/§10 |
| Документы и разделы | security.md (IDOR → 404), database-and-migrations.md (RLS не меняется без решения) |
| Альтернативы | Индекс расположения объектов (новая таблица + триггеры + backfill) — отложено (G-87); `SECURITY DEFINER` — отвергнуто (не обходит FORCE RLS без смены политик); смена GUC внутри SQL — отвергнуто. |
| Решение | GET по id перебирает проекты, которые вызывающий вправе читать (`visible_projects`), по одной короткой транзакции в его tenant-контексте; при находке Policy Engine решает по владеющему проекту, отказ и «нет объекта» дают один и тот же 404. Запросы дополнительно фильтруют `project_id` (defense in depth рядом с RLS). Предел перебора `read_lookup_max_projects` (**WORKING**, 100): сверх предела — 503 с логом, пользователь работает через списки внутри проекта. Список `GET /projects` строится SQL-фильтром, повторяющим `PolicyEngine.decide(project.read)`; **принятое исключение** из «каждый запрос проходит Policy Engine»: равенство закреплено параметризованным тестом по матрице роли × MFA × статус членства, по-объектный путь всегда проходит движок. Чтобы запрос не держал два соединения (пул), для чтений движок вызывается ДО открытия транзакции данных (`PolicyEnforcer.decide` + `record_allow`); запись аудита ALLOW остаётся в транзакции данных (нет записи — нет данных). Отказ `resource_not_visible` (неизвестный/чужой проект) аудируется на уровне организации (иначе FK давал 503 вместо 404 и раскрывал существование); искомый id кладётся в `details.probedProjectId`. |
| Обоснование | Нет изменений схемы/RLS; один ответ на «чужой/несуществующий»; фиксированное число соединений на запрос. |
| Влияние на компоненты/контракты | api/read_api.py, policy/enforcer.py (`decide`, `record_allow`, якорь аудита), policy/engine.py (константа причины). |
| Риски и компромиссы | Стоимость промаха O(P) транзакций (P не больше предела), нет троттлинга запросов (G-88); решение движка и чтение данных не атомарны (RLS и проверка членства повторно действуют на уровне организации/проекта). |
| Затронутые тесты | test_read_api (IDOR, параллельные запросы без исчерпания пула, предел перебора, равенство SQL и движка), test_policy_engine |

## ADR-076 — S08: матрица Policy Engine для чтения проектных объектов (OD-15, WORKING)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | В матрице v2026-11-11.1 не было доменных read-действий. |
| Связанные требования | SEC-001/002 |
| Документы и разделы | IAM v1.5 §4 (матрица — стартовый словарь), DECISIONS_PENDING OD-15 |
| Альтернативы | Дополнительно Org Owner/Admin без членства в проекте — отвергнуто владельцем (2026-11-12): минимальные права. |
| Решение | Версия `2026-11-12.1` (статус WORKING, контрольная сумма перепинована): `project|epic|task|requirement|source|artifact|worker_run.read` — все пять проектных ролей и org `AUDITOR`. `PROJECT_ADMIN` как привилегированная роль требует подтверждённого MFA. Org Owner/Admin доступа к проектным данным без членства в проекте НЕ имеют. Старт API проверяет наличие всех семи действий, их `resourceType` и одинаковые наборы ролей (иначе отказ запуска). Аудит ALLOW чтений оставлен включённым (ADR-017); рост аудита от чтений/отказов — OD-17. |
| Обоснование | Решение владельца (вариант «только члены проекта»); fail-closed. |
| Влияние на компоненты/контракты | policy/policy_config.json + .sha256, api/read_api.py (проверка на старте). |
| Риски и компромиссы | Матрица остаётся WORKING (OD-15 не закрыт). Org Owner/Admin должны быть добавлены в проект, чтобы читать его. |
| Затронутые тесты | test_policy_engine (матрица read × роль × MFA), test_read_api |

## ADR-077 — S08: поля DTO без источника в БД и отличия от OAS

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Часть обязательных полей OAS не имеет источника в схеме S05–S06. |
| Связанные требования | API-MVP-003 |
| Документы и разделы | Public API v1.3 (Project, WorkerRun, Requirement); правило «не изобретать бизнес-поля» |
| Альтернативы | Выдумать значение (`workerRole` из `task_type`) — отвергнуто; опустить обязательное поле — нарушает OAS. |
| Решение | `Project.goal` = null (нет колонки, G-84). `WorkerRun.workerRole` = «UNKNOWN» (нет таблицы определений Worker, `worker_definition_version_id` без FK-цели, G-85). `resultRef` — только строковое `result_ref.id`, `problem` — только `type/title/status/code` с ограничением длины 200, остальное из JSON-ссылок не отдаётся (G-86). `listRequirements` показывает требования с текущей версией (в OAS `currentVersionId` обязателен). `Requirement.displayId` = `REQ-` + 6-значный номер. Статус требования/артефакта — статус текущей версии. |
| Обоснование | Явная пометка вместо выдуманных значений; ничего лишнего из JSONB не утекает. |
| Влияние на компоненты/контракты | api/read_api.py (мапперы). |
| Риски и компромиссы | Клиенты видят `UNKNOWN`/`null` до решения владельца/этапов S14+. |
| Затронутые тесты | test_read_api, test_read_api_schemathesis |

## ADR-78 — S09: конвейер команд записи и двухфазный createProject

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Шесть команд записи должны быть атомарными (проекция + событие + outbox + аудит + идемпотентность), а RLS идемпотентной записи привязана к проекту (`project_id IS NOT DISTINCT FROM app.project_id`), тогда как createProject создаёт сам проект: контекст нового проекта неизвестен до первого запроса, а `UnitOfWork.with_tenant` вызывается ровно один раз. |
| Связанные требования | API-MVP-003; PROC-MVP; SEC (идемпотентность, ACL, audit fail-closed) |
| Документы и разделы | Physical Model v1.2 §8 TX-01/TX-02; API Contracts v1.10 §3, §5; Implementation Spec §4 Inc.4; ADR-012, ADR-024 |
| Альтернативы | (а) Ослабить RLS идемпотентной таблицы (`project_id IS NULL OR …`) — отвергнуто (ослабляет S05); (б) детерминированный UUID проекта из ключа — самодельный генератор идентификаторов запрещён (ADR-027); (в) три транзакции с резервированием id проекта в записи идемпотентности (принято). |
| Решение | Общий конвейер `run()`: решение Policy (до взятия соединения; для проектных команд сначала `project.read` с утаиванием → 404, затем право записи → честный 403) → одна транзакция: контекст → `IdempotencyService.begin` → (REPLAY: перерисовать ресурс из БД, записать ничего; IN_PROGRESS: 409 `OPERATION_NOT_READY`; иной fingerprint: 409 `IDEMPOTENCY_KEY_REUSED`) → `record_allow` → запись домена + событие + outbox + аудит → `complete`. Ответ при replay строится из БД, а не из сохранённого тела (подписанный URL загрузки не хранится); тело ответа в запись идемпотентности не кладётся. createProject: Tx1 (контекст организации) — запись идемпотентности и резервирование id проекта (`reserve_resource`, статус остаётся IN_PROGRESS); Tx2 (контекст организации+проекта) — проект, членство, ProjectCreated, outbox, аудит; повтор после падения находит проект по зарезервированному id, а гонку арбитрирует первичный ключ; Tx3 — завершение записи. `createTask` в S09 не реализуется: ADR-012 (PREP review) и NCP-08 — перенос в S21; тесты createTask из раздела 9 промпта относятся к S21. Технические пределы длины текстов (20 000 символов, 50 evidence refs) — WORKING. |
| Обоснование | Сохраняет все инварианты S05/S07 без изменения RLS; повторы безопасны при падении между фазами. |
| Влияние на компоненты/контракты | api/write_api.py, modules/idempotency (reserve_resource), api/locator.py |
| Риски и компромиссы | createProject — три транзакции: между Tx2 и Tx3 запись остаётся IN_PROGRESS (повтор довершает её); политика истечения записей по-прежнему G-58. |
| Затронутые тесты | test_write_api: replay/параллельные повторы/другой body → 409, откат при сбое outbox, fail-closed без key ring и при сбое Policy Engine |

## ADR-79 — S09: события PROJECT/EPIC/REQUIREMENT, история и расширение outbox-триггера

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | AsyncAPI v1.6 содержит сообщения ProjectCreated, EpicCreated, RequirementVersionCreated (старое семейство `aires.<name>.v1`, без Operation). Таблицы истории и outbox-триггер S05/S06 поддерживали только OPERATION/WORKER_RUN (G-70). |
| Связанные требования | API-MVP; EVT (outbox); PERSIST |
| Документы и разделы | AsyncAPI v1.6 (канал `projectEvents`, схемы ProjectCreated/EpicCreated/RequirementVersionCreated); Physical Model v1.2 TX-01/TX-02; ADR-054 |
| Альтернативы | Выдумать события обновления проекта/создания загрузки — запрещено (нет контракта); не писать события — нарушает атомарность «проекция+событие+outbox». |
| Решение | Ревизия 0014 (expand): `project.projects.goal`, `last_event_sequence` у проектов и эпиков, таблицы `project.project_events`, `work.epic_events` (insert-only, RLS через родителя, контроль непрерывности на COMMIT), типы агрегатов PROJECT/EPIC; `audit.assert_outbox_matches_event` заменена: ветки PROJECT/EPIC/REQUIREMENT проверяют тип `aires.<event>.v1`, отсутствие `operationId`, source/subject/dataschema. Конверт семейства строится в `modules/events/envelope.py` (`DOMAIN_EVENT_TYPES`), идентификаторы лежат прямо в `data`, как требует схема. Назначение outbox — адрес канала AsyncAPI `aires.project.events`. События только там, где есть сообщение: ProjectCreated (createProject), EpicCreated (createEpic), RequirementVersionCreated (register и propose). updateProjectMetadata и createUploadIntent событий не создают — аудит. WORKING (OD-13): `source` (`urn:aires:projects|epics|requirements`) и форма `dataschema`. |
| Обоснование | Минимальное расширение существующей модели; ничего вне контракта. |
| Влияние на компоненты/контракты | migrations 0014, schema_snapshot.sql, modules/events/*, modules/projects, modules/epics, modules/requirements |
| Риски и компромиссы | Два семейства `type` (`com.aires.*` и `aires.*`) в одном AsyncAPI остаются нормативной неоднородностью; оба проверяются триггером; G-84 (Project.goal) закрыт. |
| Затронутые тесты | test_write_api (конверт против схем AsyncAPI), test_audit_platform_schema, schema drift, rls_coverage/grants audits |

## ADR-80 — S09: отображение createEpic / registerRequirementCandidate / proposeRequirementVersion на схему

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | OAS не задаёт начальный статус Epic, смысл `registrationKind`, источник ETag требования и обработку `evidenceRefs`. |
| Связанные требования | PROC-MVP (intake/registration); Requirements Lifecycle v2.7 §13, §14, §16 |
| Документы и разделы | Public API v1.3 (Epic, RegisterRequirementRequest, ProposeRequirementVersionRequest); ADR-056 |
| Альтернативы | Объявлять версию CONFIRMED/APPROVED по `registrationKind` — запрещено; разрешать `evidenceRefs` по несуществующим таблицам — нельзя; двойной шаг `row_version` на версию (CAS репозитория + CAS события). |
| Решение | Epic создаётся в статусе `PROPOSED` (WORKING: словарь не зафиксирован), `owner_user_id` не заполняется (не изобретаем бизнес-поле). Любая регистрация даёт версию `CANDIDATE` с автором USER; `registrationKind` фиксируется в аудите. `evidenceRefs` сохраняются как непроверенные ссылки `{type: EVIDENCE_REF, id, verified: false}` в `provenance_refs` (DOC-007 WORKING: существование не проверяется). Тип не указан → `UNKNOWN` с текстом `UNSPECIFIED`; неизвестный тип хранится как текст, не отображается на ближайший. Новая версия переносит тип предыдущей (смена типа — не часть команды). Предложение новой версии запрещено (409 `STATE_TRANSITION_NOT_ALLOWED`), если текущая версия `IN_BASELINE`, `REJECTED` или `SUPERSEDED` (WORKING, OD-18; изменение базовой версии — только через Change Request). Одна команда = один шаг `row_version` требования: версия, указатель и событие — один UPDATE. ETag требования возвращается заголовком ответов register/propose (аддитивно; OAS не называет источник ETag, G-91). |
| Обоснование | Минимальные предположения; ничего не утверждает. |
| Влияние на компоненты/контракты | modules/requirements (register, propose_version, current_type), modules/epics, api/write_api.py |
| Риски и компромиссы | Клиент получает ETag требования только из ответов register/propose (G-91); статус Epic — условный. |
| Затронутые тесты | test_write_api (register/propose/immutability/конкурентные предложения) |

## ADR-81 — S09: SigV4-пресайнер и конфигурация объектного хранилища

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | createUploadIntent требует короткоживущий URL, привязанный к объекту, типу и размеру. Нужен SigV4 для MinIO; у API нет сервисной учётки MinIO (G-37: root только у init). |
| Связанные требования | UX-SRC; SEC (6.4 upload) |
| Документы и разделы | Source & Context v1.3 §5.1, §13; Security Architecture v1.2; G-37 |
| Альтернативы | SDK (boto3/minio): новая тяжёлая зависимость; использовать root-учётку в API — запрещено; заглушка URL — запрещена. |
| Решение | Чистые функции `modules/sources/presign.py` (stdlib HMAC-SHA256), проверка по опубликованному вектору AWS и привязке заголовков. PUT подписывает `content-length`, `content-type`, `x-amz-checksum-sha256`: размер, тип и контрольную сумму принуждает хранилище. Конфигурация (`upload_public_endpoint`, `upload_bucket`, ключи — только файлы, `upload_max_size_bytes`) обязательна целиком: иначе 503 (fail-closed); значения по умолчанию для максимального размера НЕТ (WORKING, не изобретаем); `upload_url_ttl_seconds=300` и список MIME (PDF/DOCX/MD/TXT/XLSX/CSV) — WORKING. Сервисная учётка MinIO с ограничением по префиксу и публичный маршрут S3 в Compose — за S27 (G-37), см. G-92. |
| Обоснование | Без новых зависимостей и без расширения привилегий; проверяемость векторами. |
| Влияние на компоненты/контракты | modules/sources/presign.py, platform/config.py, api/write_api.py |
| Риски и компромиссы | Подпись проверена по вектору AWS, но не против живого MinIO (нет учётки/маршрута): приём загрузки хранилищем — IMPLEMENTATION NOT VERIFIED. |
| Затронутые тесты | tests/unit/test_presign.py, test_write_api (upload intent) |

## ADR-82 — S09: семантика createUploadIntent

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | OAS: `POST /uploads` принимает projectId, fileName, contentType, sizeBytes, sha256 и возвращает uploadUrl/expiresAt/requiredHeaders; Source и Upload связаны в схеме S06. |
| Связанные требования | UX-SRC; Source & Context v1.3 §5.1 |
| Документы и разделы | Public API v1.3 createUploadIntent; ADR-057 |
| Альтернативы | Хранить подписанный URL для replay — секретоподобное значение в БД; имя файла в ключе объекта — риск path traversal. |
| Решение | Каждый intent создаёт новый Source (FILE, заголовок = очищенное имя файла без путей и управляющих символов) и Upload PENDING; ключ объекта `<org>/<project>/<uploadId>` непрозрачен. Проверки: проект в контексте сессии, право `source.upload_create`, размер ≤ лимита, MIME из allowlist, sha256 — 64 hex. Replay с тем же ключом перерисовывает intent и подписывает URL заново на остаток TTL; для истёкшего или использованного intent — 409 `IDEMPOTENCY_KEY_REUSED` (новый intent — новый ключ). События и outbox не создаются (нет сообщения AsyncAPI), результат — аудит `UPLOAD_INTENT_CREATE`. completeUpload — S12. |
| Обоснование | Нет секретов в БД/аудите/событиях; ключ объекта не зависит от пользовательского ввода. |
| Влияние на компоненты/контракты | api/write_api.py, modules/sources/repository.py (get_intent, upload_id) |
| Риски и компромиссы | Загрузка новой версии существующего Source этим endpoint не выражается (нет sourceId в OAS). |
| Затронутые тесты | test_write_api (лимиты, ACL/IDOR, replay, истечение, fail-closed без конфигурации) |

## ADR-83 — S09: матрица политик записи (WORKING) и первый администратор проекта

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead (делегированные полномочия) |
| Проблема и контекст | Для записей нужны действия в Policy Engine; чтение (S08) доступно только членам проекта и org AUDITOR. Создатель проекта без членства не смог бы прочитать созданное. |
| Связанные требования | SEC (ACL), IAM v1.5 §4 (матрица — «стартовый словарь») |
| Документы и разделы | Identity & Access v1.5 §4–§5; OD-15; ADR-017, ADR-076 |
| Альтернативы | Не создавать членство (проект нечитаем создателем); дать org-админам глобальное чтение — отвергнуто решением S08. |
| Решение | Версия политики `2026-11-12.2` (WORKING, `humanOnly`): `project.create` — ORGANIZATION_OWNER/ADMIN; `project.update` — PROJECT_ADMIN; `epic.create`, `requirement.register`, `requirement.propose_version`, `source.upload_create` — PROJECT_ADMIN, ANALYST. Привилегированные роли требуют MFA (как раньше). Только USER-сессии браузера; сервисы/Manager/Worker получают отказ движка. Создатель проекта получает членство PROJECT_ADMIN в той же транзакции и аудите (`PROJECT_MEMBERSHIP_INITIAL_GRANT`) — единственная выдача роли в S09: человек над собственным проектом; решение владельца — OD-18. Approval-переходов в S09 нет. |
| Обоснование | Минимально необходимый набор, fail-closed; ничего не расширяет молча. |
| Влияние на компоненты/контракты | policy/policy_config.json + .sha256, api/write_api.py (проверка на старте), modules/projects |
| Риски и компромиссы | Матрица остаётся WORKING (OD-15); автоматическое членство создателя — предложение (OD-18). |
| Затронутые тесты | test_write_api (ACL по ролям, MFA, IDOR), test_policy_engine |

## ADR-084 — S10: OD-13 — фиксация форм `dataschema` и `source` CloudEvents

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Владелец проекта (выбор вариантов по OD-13, 2026-11-12) |
| Проблема и контекст | Event Model v1.4 §4 требует «стабильный URI схемы конкретной версии» для `dataschema` и приводит только пример `source` для Operation. Значения WORKING с S05 (ADR-054); S10 (dispatcher, SSE) публикует события наружу. |
| Связанные требования | DOC-008 AsyncAPI v1.6; Event Model v1.4 §4; ADR-054, ADR-079 |
| Документы и разделы | Event Model v1.4 §4; AsyncAPI v1.6 (`dataschema`, `source` — произвольные string) |
| Альтернативы | `dataschema`: https-URL схемы (нужен домен/хостинг схем, вне MVP); путь в `contracts/` (привязка wire-формата к раскладке репозитория). `source`: единый `urn:aires:operations` для Operation и WorkerRun; единый `urn:aires:backend`. |
| Решение | (1) `dataschema = urn:aires:schemas:<CloudEvents type>` (уникален на тип и major-версию). (2) `source` — один URN на вид агрегата: `urn:aires:operations`, `urn:aires:worker-runs`, `urn:aires:projects`, `urn:aires:epics`, `urn:aires:requirements`. (3) NCP-09…11: следовать AsyncAPI v1.6 (без `data.eventType`, без extension-атрибутов `correlationid`/`traceparent`, `worker_run.created` по общему шаблону); правки нормативных документов — NCP, остаются PROPOSED. Значения в `modules/events/envelope.py` не меняются; формы стали DECIDED (не WORKING). |
| Обоснование | Нулевая миграция иммутабельных строк outbox; соответствие Event Model §4; S10 не зависит от правок нормативных документов. |
| Влияние на компоненты/контракты | `modules/events/envelope.py` (комментарий WORKING снят), dispatcher/SSE S10 используют значения без трансформации. |
| Риски и компромиссы | Смена формы после появления production-данных потребует нового major типа события. NCP-09…11 остаются открытыми до правки нормативных документов. |
| Затронутые тесты | tests/contract/test_event_envelope.py (без изменений) |

## ADR-085 — S10: dispatcher, классификация ошибок доставки и WORKING-конфигурация

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Репозиторий S05 даёт claim/lease/fencing, но не процесс доставки: нужны цикл, классификация ошибок, backoff, карантин, controlled replay и метрики. |
| Связанные требования | REL-*, TX-*, API-MVP (events) |
| Документы и разделы | Event Model v1.4 §9.1, §15, §16; Persistence Blueprint PERSIST-015 |
| Альтернативы | Брокер (запрещён в MVP); публикация внутри транзакции claim (держала бы lock над сетевым вызовом); автоматический replay/удаление опубликованных строк (ADR-030). |
| Решение | (1) `Dispatcher.run_once`: claim отдельной транзакцией → проверка контракта → publish БЕЗ открытой транзакции → mark в новой короткой транзакции под fencing (owner, attempt). (2) Ошибки: `TransientDeliveryError` → PENDING с backoff (экспоненциальный, потолок, half-jitter), после `max_attempts` — карантин; `PermanentDeliveryError`/нарушение контракта → карантин сразу; неизвестное исключение publisher — transient `PUBLISH_FAILED`, логируется только класс (сообщение может нести payload). Неизвестный тип/major — карантин + счётчик `unknown_major_event`. (3) Событие в destination без consumer'ов — карантин `NO_CONSUMER`, не молчаливое «доставлено». (4) Controlled replay: `OutboxRepository.replay(event_ids)` только для QUARANTINED, только поимённо, бюджет попыток обнуляется, `replay_count + 1` (миграция 0015); CLI `ai_res.cli.outbox status|replay --confirm`. (5) Метрики — OpenTelemetry API (no-op без провайдера), атрибуты только машинные коды; алерты роста — чистые функции `alerts.py`, удаления нет (у ролей нет DELETE). (6) **WORKING (не утверждены):** batch 8, lease 60 с, publish timeout 5 с (ограничение batch × timeout ≤ 80 % lease), max_attempts 8, backoff 1–60 с, poll 1 с, интервал проверки роста 30 с, пороги алертов (backlog 1000, возраст 300 с, любая карантинная строка, 5 млн строк) — технические значения по умолчанию, меняются конфигурацией; OD-02. (6a) Fencing-токен = (owner, attempt, replay_count): replay обнуляет бюджет попыток, но меняет токен. Строка с истёкшим до очереди lease не публикуется. `observe()`/`run_forever` ведут gauge и счётчик `alert`; ошибка БД при `mark_*` считается и логируется классом, цикл завершается после `max_consecutive_errors` подряд. (7) Runtime-зависимости `jsonschema`, `referencing`, `rfc3339-validator`, `pyyaml` перенесены из dev (+ `types-*` в dev) — для проверки контракта в процессе. |
| Обоснование | Доставка не теряет событие и не блокирует поток из-за одного отравленного; всё неопределённое уходит в карантин с машинным кодом. |
| Влияние на компоненты/контракты | `modules/events/{dispatcher,delivery,alerts,metrics}.py`, `cli/outbox.py`, `outbox_repository.py`, миграция 0015, `pyproject.toml`/`uv.lock` |
| Риски и компромиссы | Compose-сервис dispatcher не добавлен (нет consumer'ов до S12; топология — решение владельца, G-98). Роль утверждения replay и аудит replay не определены (G-100). Метрики не проверены на реальном MeterProvider (S13). |
| Затронутые тесты | test_event_delivery (crash/duplicate/poison/concurrent/backoff/replay/lease lost/CLI), test_event_delivery_units |

## ADR-086 — S10: durable consumer — checkpoint, режимы порядка, контрактная валидация

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Event Model §9.2 требует Inbox + проверку sequence + checkpoint в одной транзакции с локальным эффектом; таблицы checkpoint нет (G-57). |
| Связанные требования | REL-*, TX-*; PERSIST-015/016 |
| Документы и разделы | Event Model v1.4 §9.2, §9.3, §15; AsyncAPI v1.6 |
| Альтернативы | Checkpoint как MAX(sequence) по inbox_messages (нет блокировки, не фиксирует фильтрованные потоки); advisory-lock без таблицы. |
| Решение | (1) Миграция 0015: `audit.inbox_checkpoints (consumer_name, aggregate_type, aggregate_id, last_sequence)`, RLS ENABLE+FORCE, политика только для `ai_res_consumer_group` + owner-политика, UPDATE только `last_sequence/updated_at`, триггеры: идентичность неизменяема, checkpoint строго растёт. (2) `InboxConsumer.deliver`: одна транзакция — advisory lock (consumer, aggregate) → Inbox marker (дубликат = успешный no-op; иной контент при том же id — аномалия) → sequence: CONTIGUOUS требует checkpoint+1 (gap → `SEQUENCE_GAP` transient, событие откладывается, не применяется и не пропускается), `<=` checkpoint с новым event id → `SEQUENCE_REGRESSION` permanent; MONOTONIC (фильтрованный поток, где пропуски законны) требует только рост → handler → PROCESSED → checkpoint → COMMIT. Падение до COMMIT не оставляет следа (PERSIST-016). (3) `EventContract` строится из AsyncAPI v1.6 (`type.const` каждого сообщения) и проверяет envelope целиком (additionalProperties:false), неизвестный major → `UNKNOWN_MAJOR_VERSION`, неизвестный тип → `UNKNOWN_EVENT_TYPE`, чувствительные ключи в `data` → `FORBIDDEN_CONTENT`; пустой контракт — ошибка старта. Dispatcher и consumer проверяют независимо (consumer не доверяет dispatcher'у). |
| Обоснование | Дубликаты и reorder не портят состояние; gap виден как алерт; checkpoint нельзя откатить даже ошибкой кода. |
| Влияние на компоненты/контракты | `consumer.py`, `contract.py`, `inbox_repository.py`, миграция 0015, `contracts/` (читается как файл) |
| Риски и компромиссы | Файл контракта должен быть доступен процессу (упаковка образа — G-99). Gap, вызванный потерянным (не карантинным) событием, откладывает бесконечно — только алерт. Inbox QUARANTINED финален (replay на стороне consumer'а не реализован, G-101). |
| Затронутые тесты | test_event_delivery (gap, regression, monotonic, PERSIST-016, checkpoint role/trigger, contract), test_event_delivery_units |

## ADR-087 — S11: пакет оркестрации без БД, компактные контракты, стратегия версионирования workflow

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Нужны Manager/Worker Runtime без DB credentials, детерминированный workflow и компактная история Temporal (Contracts v1.10 §7.2, §9.1, §9.5). |
| Связанные требования | INF-MVP-002; PROC-MVP (durable execution) |
| Документы и разделы | API Contracts v1.10 §7.2, §9; Spec Inc. 7, Add. v1.13 п.2, 14, 17 |
| Альтернативы | Один пакет с доменными модулями (нарушает изоляцию Runtime); Worker Versioning как основной механизм (требует PoC SDK/локального режима). |
| Решение | (1) Пакет `ai_res/orchestration` (контракты, workflow, activities, порт `OperationPlatform`, HTTP-клиент, воркеры) и `ai_res/runtime` (процессы manager/worker) запрещены к импорту sqlalchemy/psycopg/alembic/`ai_res.db`/`policy`/`api`/`cli`/`modules` контрактом import-linter (одно исключение: подпись service-токена). (2) Вход workflow — `OperationWorkflowInput{contract_version, OperationRef{operation,organization,project}, correlation}`: только канонические UUID и короткие коды, `assert_compact` на границе, повторная валидация внутри workflow; major вне `SUPPORTED_CONTRACT_MAJORS` — fail closed (non-retryable). (3) Workflow ID = `operation-{operationId}`, старт с `USE_EXISTING` + `REJECT_DUPLICATE`. (4) Версионирование: major контракта во входе; изменения последовательности команд — через `workflow.patched`; каждая выпущенная история хранится как replay-fixture (`tests/integration/temporal/histories/`). Worker Versioning — техническая гипотеза (G-105), не применяется; Worker build id в истории пока не записывается. (5) Retry Activity ограничен ВРЕМЕНЕМ (`ACTIVITY_BUDGET` 15 мин, WORKING), не числом попыток; ошибки платформы классифицируются: transient (сеть, 5xx, 408/425/429/409) — retry, permanent (прочее 4xx) — non-retryable. |
| Обоснование | Изоляция проверяется машинно, а не соглашением; история Temporal не может содержать документы/секреты; повторный старт не создаёт второй процесс; ack/fail идемпотентны, поэтому длительный bounded retry безопасен. |
| Влияние на компоненты/контракты | `orchestration/*`, `runtime/*`, `pyproject.toml` (контракт import-linter), `platform/config.py` (temporal_*, platform_api_*) |
| Риски и компромиссы | Порядок §9.5 (Worker Versioning основной) отложен: при долгоживущих workflow до PoC опираемся на patching — зафиксировано как G-105. Исчерпание бюджета оставляет Operation в ACCEPTED/RUNNING до reconciler (G-107). |
| Затронутые тесты | test_operation_workflow (реальный Temporal: старт, дубль, retry, permanent, scan истории, replay + fixture + негатив), test_orchestration_units, test_architecture (import-linter) |

## ADR-088 — S11: внутренний Platform API для Runtime (транспорт, аутентификация, capability)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Activities Manager без DB credentials должны менять Operation через Application Service (Contracts v1.10 §7.2: internal authenticated Platform API, HTTP/JSON допустим). |
| Связанные требования | INF-MVP-002; SEC-*; AUTH-012 |
| Документы и разделы | API Contracts v1.10 §7.2; Auth v1.1 §8; IAM v1.5 §3; Decision v1.6 §2.5 п.5–7 |
| Альтернативы | Тот же listener, что публичный API (общий порт, риск маршрутизации); gRPC/очередь (лишний компонент, расширение топологии); доступ Manager к БД (запрещён). |
| Решение | Отдельное ASGI-приложение `api/internal_api.py` на порту 8001 в сервисе `platform-api` (тот же образ, другой entrypoint `ai_res.api.serve_internal`), не за reverse proxy. Аутентификация — service-токен `ar1.…` (Ed25519, audience API, TTL 60 с ≤ max_ttl), без cookie/CSRF; ключ подписи Manager — отдельный Compose-секрет, реестр публичных ключей — `service_public_keys`. Авторизация — фиксированная таблица `CAPABILITIES` (WORKING): `operation.acknowledge_start`, `operation.record_failure` → только MANAGER_RUNTIME; без токена 401, без capability 403. Две узкие идемпотентные команды `POST /internal/v1/operations/{id}/start-acknowledgement` и `…/failure`. Tenant-scope в теле — ЗАЯВЛЕНИЕ: применяется как transaction-local context и проверяется по строке (RLS + сверка), несовпадение = тот же 404, что и для отсутствующей Operation. Каждая команда = transition (CAS) + OperationEvent + Outbox + audit в одной транзакции (`OperationOrchestrationService`). Контракт — `contracts/internal/AI_RES_Platform_Internal_API_v0.1.yaml` (WORKING overlay, NCP-14). |
| Обоснование | Минимальная поверхность и отдельная идентичность; Temporal-статус не копируется вслепую; повтор не создаёт второй переход. |
| Влияние на компоненты/контракты | `api/internal_api.py`, `serve_internal.py`, `modules/operations/orchestration_service.py`, `orchestration/http_platform.py`, `contracts/internal/`, Compose `platform-api`, `manager-runtime` |
| Риски и компромиссы | Capability привязана к идентичности, а не к конкретной Operation; нет jti-кэша, audience общий с публичным API, HTTP без TLS, DB-роль `ai_res_api` общая с публичным API, нет аудита отказов 401/403 (G-106, G-111). Это принятый WORKING-риск до решения security owner. |
| Затронутые тесты | test_internal_platform_api (реальный PostgreSQL: ack, fail, терминальность, подмена tenant, auth/capability, валидация, гонка, контракт↔маршруты), test_check_compose |

## ADR-089 — S11: маршрут запуска Operation в Temporal — destination, фильтр dispatcher'а, skeleton fail-closed

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | dispatcher S10 клеймит все destination, а consumer'ов нет; нужен идемпотентный старт workflow из Outbox, а исполняемого плана до S21/S23 нет. |
| Связанные требования | INF-MVP-002; PROC-MVP |
| Документы и разделы | Decision v1.6 §2.5 п.2–5, §5; Spec Add. v1.13 п.2, 8, 14; Process v1.9 §13 |
| Альтернативы | Dispatcher без фильтра (чужие события в карантин NO_CONSUMER); переводить QUEUED из dispatcher'а (у роли нет записи в доменные таблицы); оставлять Operation RUNNING/успешной в skeleton (ложь или вечная зависшая Operation). |
| Решение | (1) Destination `orchestration.operation-start`: accepted-событие Operation, которую надо оркестрировать, перечисляет его рядом с доменным. (2) `OutboxRepository.claim(..., destinations=)` и `DispatcherConfig.destinations` ограничивают claim и lease-карантин своими destination (по умолчанию None = все: S10 совместим). (3) `TemporalStartPublisher` берёт из события только идентификаторы, проверяет destination/тип/агрегат (иначе permanent), классифицирует RPC-статусы (UNAVAILABLE/DEADLINE_EXCEEDED/… transient, остальное permanent), ALREADY_FINISHED не молчит (warning + метрика `start_already_finished`). (4) QUEUED→RUNNING подтверждает первая Activity workflow через Platform API (dispatcher доменные таблицы не пишет): принятый Temporal'ом, но не подтверждённый старт остаётся ACCEPTED и виден reconciler'у. (5) Skeleton после подтверждения старта фиксирует терминальный FAILED `ORCHESTRATION_NOT_IMPLEMENTED` (SUCCEEDED ложен, зависшая RUNNING недопустима); WorkerRun не создаётся. |
| Обоснование | Не нарушает §2.4 (все переходы легальны, ничего не пропущено), не требует прав записи у dispatcher'а, не теряет события других destination. |
| Влияние на компоненты/контракты | `outbox_repository.py`, `dispatcher.py`, `modules/events/temporal_start.py`, `cli/dispatcher.py`, `orchestration/workflows.py` |
| Риски и компромиссы | Реального производителя START_DESTINATION пока нет (команды S09 не создают Operation; createTask — S21): dispatcher в стеке простаивает. До S21 нельзя направлять реальные типы Operation на этот маршрут (allowlist типов и reconciler — G-107). FAILED терминален и не переоткрывается; код ORCHESTRATION_NOT_IMPLEMENTED не внесён в реестр кодов ошибок (G-110). |
| Затронутые тесты | test_orchestration_e2e (PostgreSQL+Temporal: дубль доставки, чужой destination остаётся PENDING, WorkerRun=0, claim-фильтр), test_orchestration_units, runtime-тест стека |

## ADR-090 — S11: топология Compose для оркестрации — сеть `workflow`, секреты, изоляция Runtime

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Manager/Worker не должны иметь сетевого пути к PostgreSQL и DB-секретов (PERSIST-023), но обязаны достучаться до Temporal и Platform API. |
| Связанные требования | INF-MVP-002; SEC-* |
| Документы и разделы | Infrastructure v1.7 §3–4; Security v1.2; Secrets v1.1 |
| Альтернативы | Сеть `data` для Temporal+Runtime (нарушает PERSIST-023); Temporal на `app` вместе с proxy. |
| Решение | Сеть `workflow` (internal): temporal, manager-runtime, worker-runtime, outbox-dispatcher. `platform-api` [app, data]; `outbox-dispatcher` [data, workflow] с секретом `outbox_db_password`; `manager-runtime` [app, workflow] с единственным секретом `manager_signing_key`; `worker-runtime` [workflow] без секретов. `check_compose.py`: allowlists секретов/сетей и запрет `AI_RES_DB_*` у Manager/Worker. `secrets_dev.py`: `manager_signing_key` (seed Ed25519) и производный `service_public_keys` (через openssl, совпадение с cryptography проверено). Файл AsyncAPI монтируется Compose-`configs` (закрывает G-99 для dispatcher). Образ один (`ai-res/api:dev`), разные entrypoint; изоляция кода — import-linter, сети/секретов — Compose-проверки. |
| Обоснование | Изоляция проверена статически (check_compose) и в живом стеке (разрешение имени postgres, env, /run/secrets). |
| Влияние на компоненты/контракты | `infra/compose.yaml`, `infra/scripts/{check_compose,secrets_dev,wait_stack}.py`, infra-тесты |
| Риски и компромиссы | Образ Runtime содержит DB-код (не импортируется, но присутствует); healthcheck'и Runtime/dispatcher проверяют только достижимость Temporal (G-108); platform-api делит сеть `app` с reverse proxy (G-106); Temporal без аутентификации (G-104). |
| Затронутые тесты | infra static (check_compose, secrets), runtime: изоляция, секреты по сервисам, health, сквозной прогон |

## ADR-91 — S12: типизированные переходы Operation и отмена с reconciliation

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Переходы Operation проверялись только спецификацией в БД-ограничениях; отмена должна записывать запрос (202), а не результат, и не должна перезаписывать фактический исход. |
| Связанные требования | PROC-MVP; INF-MVP-002 |
| Документы и разделы | Operation State Machine v1.2; Decision v1.6 §2.4–2.5; API Contracts v1.10 §7 |
| Альтернативы | Сразу CANCELLED по запросу (ложь при активных WorkerRun); подтверждать отмену самим Temporal-статусом (статус Temporal не источник истины); отдельная таблица запросов отмены. |
| Решение | (1) `modules/operations/state_machine.py` — таблица переходов, равная baselined JSON (тест), применяется в `OperationRepository.transition`. (2) `POST /operations/{id}/cancel` → 202: ACCEPTED сразу CANCELLED (ничего не запущено, команды оркестратору нет); активная Operation → CANCEL_REQUESTED + Outbox-команда `orchestration.operation-cancel`; терминальная → 409; повтор — no-op. (3) Dispatcher сигналит workflow (`request_cancel`), workflow просит домен выполнить идемпотентную reconciliation `confirm_cancellation`: CANCELLED только если нет активных WorkerRun; уже терминальный статус побеждает; сигнал без опоры в домене ничего не меняет (домен — авторитет, сигнал — подсказка). (4) 409 `STATE_TRANSITION_NOT_ALLOWED` классифицируется как PERMANENT по problem code. |
| Обоснование | Запрос и результат — разные факты; реальный исход не перетирается; закрывает S11 L7 (CANCEL_REQUESTED без исполнителя). |
| Влияние на компоненты/контракты | `state_machine.py`, `cancellation.py`, `orchestration_service.py`, `orchestration/*`, `temporal_start.py`, `cli/dispatcher.py`, `internal_api.py`, `write_api.py`; внутренний контракт v0.1 (путь cancellation-confirmation) |
| Риски и компромиссы | Если workflow закрыт или отсутствует, Operation остаётся CANCEL_REQUESTED до будущего reconciler (G-107). Роли `operation.cancel` (PROJECT_ADMIN/ANALYST, humanOnly) — WORKING (G-113). |
| Затронутые тесты | test_operation_state_machine (hypothesis), test_operation_cancellation, test_write_api (cancel), temporal/test_operation_workflow |

## ADR-92 — S12: SSE проекта из event history — курсор, ACL на каждом опросе, retention gap

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | ADR-033 требует SSE из event history с Last-Event-ID, gap-сигналом и закрытием при потере прав; Outbox — не источник для клиента. |
| Связанные требования | API-MVP; SEC-* |
| Документы и разделы | ADR-033; API Contracts v1.10 §7; Security v1.2 |
| Альтернативы | Читать Outbox (смешивает транспортное и клиентское, нет ACL-проекции); отдавать `data` событий (обход ACL ресурсных эндпоинтов); LISTEN/NOTIFY (не гарантирует replay). |
| Решение | `GET /projects/{id}/events` (policy `project.events_read`; недоступный/отсутствующий проект — 404). Источники — пять append-only таблиц истории (замороженный allowlist). Событие — ACL-нейтральная проекция (идентификатор, тип, порядок, смена статуса), без `data`. `id` — непрозрачный HMAC-курсор `{watermark, {aggregate: sequence}}`, привязанный к сессии, проекту и endpoint; подделка, чужая сессия, чужой проект → 422, не молчаливый рестарт. На каждом опросе заново проверяются сессия и право чтения; сбой → `event: close` (`access_revoked`/`unavailable`, fail closed). Курсор старше retention → `event: gap` (resync из REST). Поток ограничен по времени, клиент переподключается. WORKING (настройки): poll, settle, max duration, retention. |
| Обоснование | Per-aggregate порядок точный (sequence); водяной знак находит только новые агрегаты; settle-окно защищает от поздних коммитов. |
| Влияние на компоненты/контракты | `modules/events/stream.py`, `api/events_api.py`, `platform/config.py` (sse_*), `app.py` |
| Риски и компромиссы | Settle-окно — техническая гипотеза (поздний коммит дольше окна будет пропущен для НОВОГО агрегата, G-114); опрос БД вместо push; курсор ограничен MAX_TRACKED агрегатами (иначе gap); сессия в потоке не продлевается до истечения idle — поток живёт ≤ sse_max_seconds. |
| Затронутые тесты | test_read_api (SSE: проекция, ACL 404/401, подделанный/чужой курсор, resume без повторов, отзыв сессии, retention gap) |

## ADR-93 — S12: completeUpload — проверка объекта хранилищем, Operation SOURCE_INGESTION, роли политики

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Завершение загрузки не должно доверять заявленному клиентом: проверять нужно то, что реально лежит в хранилище, затем создавать Operation (конвейер — S27). |
| Связанные требования | SRC-MVP; SEC-* |
| Документы и разделы | Source and Context Lifecycle v1.3; API Contracts v1.10; Security v1.2 |
| Альтернативы | Принимать sha256 клиента как доказательство; скачивать объект целиком для хеша (дорого, SSRF-поверхность); считать объект без проверенного хранилищем SHA-256 принятым. |
| Решение | `POST /uploads/{id}/complete` (Idempotency-Key, policy `source.upload_complete`). Порт `ObjectStore.stat` (presigned HEAD, `x-amz-checksum-mode`) возвращает размер и SHA-256, вычисленный и проверенный хранилищем при PUT. Несовпадение размера/суммы или отсутствие проверенной суммы → REJECTED (вердикт фиксируется отдельной транзакцией и переживает отказ), истёкший → EXPIRED без обращения к хранилищу, нет объекта → 409 OPERATION_NOT_READY, недоступное хранилище → 503 без изменений. Успех: UPLOADED→VERIFIED, SourceVersion, Operation SOURCE_INGESTION (ACCEPTED, 202, Location). Команда старта оркестратору НЕ ставится (G-107). Роли `source.upload_complete` и `operation.cancel` — PROJECT_ADMIN/ANALYST, humanOnly (WORKING). |
| Обоснование | Доказательство целостности — у хранилища; сетевой вызов вне транзакции; отказ необратим и аудируем. |
| Влияние на компоненты/контракты | `modules/sources/object_store.py`, `sources/repository.py`, `write_api.py`, `policy_config.json` (+sha256), `app.py` |
| Риски и компромиссы | Объект, загруженный без `x-amz-checksum-sha256`, отклоняется (presign требует заголовок); completion policy SOURCE_INGESTION — заглушка `wip-1` до S21/S27; TOCTOU между HEAD и finalize (объект неизменяем по ключу, G-115). |
| Затронутые тесты | test_write_api (completeUpload: успех, несовпадения, истечение, недоступность, идемпотентность, ACL/IDOR) |

## ADR-094 — S12 review follow-up: FAILED побеждает отложенную отмену; истёкший курсор SSE — gap; reconciler до S23

| Поле | Значение |
|---|---|
| Статус | ACCEPTED (решение владельца по рекомендациям `architect`, 2026-11-12) |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Второй раунд review (architect, code-reviewer, fastapi, pr-test-analyzer, type-design) выявил три развилки: реальная ошибка во время ожидающей отмены терялась; истёкший курсор SSE давал 400 вместо gap (ADR-033); Operation в CANCEL_REQUESTED без живого workflow никто не разрешал. |
| Связанные требования | PROC-MVP; API-MVP |
| Документы и разделы | Operation State Machine v1.2 (CANCEL_REQUESTED → FAILED допустим); ADR-033; ADR-091, ADR-092 |
| Альтернативы | Всегда CANCELLED при ожидающей отмене (теряется исход); 400 на истёкший курсор (EventSource не переподключается); удерживать отмену внутри workflow (дублирует reconciler G-107). |
| Решение | (1) `record_failure` из CANCEL_REQUESTED переводит Operation в FAILED с problem_ref; поздняя reconciliation уже не меняет терминальный статус. (2) Срок токена курсора SSE не проверяется; актуальность определяется retention по водяному знаку и даёт `event: gap`. Курсор никогда не выдаётся клиенту, если сам endpoint его отвергнет (>24 агрегатов → `gap` + `close resync` до отправки события). Разбор курсора строгий: запись не отбрасывается молча. (3) Reconciler для CANCEL_REQUESTED без workflow (G-117) вместе с G-107 должен быть выполнен до S23; в S12 не реализуется. |
| Обоснование | Реальный исход не должен теряться; клиент EventSource обязан восстанавливаться без перезагрузки; дублирование сверки в workflow и в reconciler избыточно. |
| Влияние на компоненты/контракты | `orchestration_service.record_failure`, `api/events_api.py`, `modules/events/stream.py`, `modules/sources/completion.py` (новый сервис completeUpload), `modules/sources/object_store.py` (клиент на вызов, составной checksum = непроверяемый объект) |
| Риски и компромиссы | До reconciler зависшая отмена возможна (G-117); `FAILED` при отмене пользователя может удивить — отражено в событии (`from_status=CANCEL_REQUESTED`). |
| Затронутые тесты | test_operation_cancellation, test_read_api (SSE), test_write_api (completeUpload), unit/test_s12_review_units |

## ADR-095 — S13: стек наблюдаемости — единый путь OTLP → Collector (allowlist-redaction) → Prometheus/Loki/Tempo/Grafana

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Скелет Collector (S03) только печатал счётчики; нужно развернуть MVP-стек DOC-024 §4 так, чтобы redaction выполнялась до backend'ов, высококардинальные ID не попадали в labels, а потеря telemetry не влияла на домен. |
| Связанные требования | OBS-MON-001/002/003/010/012/013, OBS-SEC-001..003/005/009, DOC-024 §3–§4, §7–§9; ADR-025 |
| Документы и разделы | Observability Architecture v1.2 §3, §4, §7, §8; Monitoring & Alerting Requirements v1.0; Infrastructure v1.7 §10.1–§10.6 |
| Альтернативы | Collector core-образ (нет `redaction`/`transform`); redaction только в backend'ах; blocklist вместо allowlist; ELK/SigNoz (запрещено DOC-015 §10.8 без потребности); Grafana Alerting вместе с Alertmanager (два пути); публикация Grafana на хост. |
| Решение | `otel/opentelemetry-collector-contrib:0.116.1` (закреплён digest; тот же релиз, что и скелет). Конвейеры: traces `memory_limiter → redaction/traces (allow_all_keys=false + allowed_keys + blocked_values) → transform/traces (exception.message/stacktrace и status.message удаляются, остаётся тип) → batch → Tempo`; logs `memory_limiter → transform/logs (keep_keys + маскирование body и атрибутов) → batch → Loki (OTLP)`; metrics `memory_limiter → filter/metrics (только именованные семейства) → transform/metrics (allowlist меток) → batch → prometheus exporter :8889`, Prometheus скрейпит (также Temporal :9090, MinIO, сами компоненты). Новая internal-сеть `observability`; Prometheus/Loki/Tempo/Alertmanager — только в ней, Grafana — `observability` + `admin` (порта на хосте нет, анонимный доступ и регистрация выключены, пароль — Compose secret `grafana_admin_password` через `__FILE`). Одна точка маршрутизации алертов — Alertmanager. Retention не задаётся: действуют умолчания компонентов (не решение AI RES), удаления данных AI RES нет. `infra/config/otel` перенесён в `infra/observability/otel`. |
| Обоснование | Allowlist безопаснее blocklist (новое поле по умолчанию не уезжает); redaction в Collector — вторая линия после санитайзера процесса; contrib-образ — единственный вариант с нужными процессорами в тот же релиз. |
| Влияние на компоненты/контракты | `infra/compose.yaml` (+5 сервиса, сеть, тома, секрет), `check_compose.py` (политика сети/секретов), `secrets_dev.py`, `wait_stack.py`, `infra/observability/**`. |
| Риски и компромиссы | OTLP-приёмник без аутентификации доступен в сетях `app`/`workflow` (G-123); внутри `observability` нет TLS; обновление версии redaction-процессора (в 0.116.1 нет `blocked_key_patterns`) требует пересмотра allowlist; умолчания retention — не решение (OD-02). |
| Затронутые тесты | test_observability_static, runtime/test_observability (redaction до Loki/Tempo, labels, изоляция, деградация) |

## ADR-096 — S13: алерты как код — пороги без значений, `for` как WORKING, без получателей

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | DOC-025 требует алерты с полным набором метаданных, но числовые SLO/пороги, получатели и дежурные — открытые параметры (OD-02); Spec Add. v1.20 п.8 запрещает их изобретать. |
| Связанные требования | OBS-MON-011, OBS-ALR-001..007; OD-02 |
| Документы и разделы | Monitoring & Alerting Requirements v1.0 §5–§7; Observability Architecture v1.2 §9, §13 |
| Альтернативы | Задать «разумные» числа (изобретение WORKING-значений); не писать числовые алерты вовсе (нет проверяемого механизма включения); Grafana-managed alerts. |
| Решение | Правила Prometheus в `infra/observability/prometheus/rules/alerts.yml`, у каждого: severity, scope, owner, `for`, runbook, user_impact, auto_action=`none`, silence_policy; описание начинается с «Fact:» (факт отделён от гипотезы). Числовые пороги — серии `ai_res:threshold:<name>` в `thresholds.yml`, где **нет ни одного значения**: сравнение с отсутствующей серией не даёт результата, алерт инертен, пока владелец не запишет значение (promtool-тесты показывают оба состояния; значения в тестах — фикстуры). Структурные алерты (TargetDown, quarantine, unknown major, потеря экспорта) порогов не требуют. `for` — WORKING-защита от flapping, не SLO. `owner` — роль-заглушка (`platform-operations`, WORKING). Alertmanager без получателей (`unrouted`); inhibit TargetDown→warning. |
| Обоснование | Механизм включения порога виден и проверен, но решение о значении остаётся у владельца; алерт не может выполнить действие (OBS-ALR-004). |
| Влияние на компоненты/контракты | `alerts.yml`, `thresholds.yml`, `alertmanager.yml`, `prometheus/tests/alerts_test.yml`, runbook `docs/runbooks/observability.md`. |
| Риски и компромиссы | До решения владельца числовые алерты не срабатывают, а страниц/уведомлений нет вообще — виден только Alertmanager/дашборд (OD-02, OBS-ALR-006). |
| Затронутые тесты | test_observability_static (метаданные, runbook-якоря, promtool test + саботаж, пороги пусты), runtime (правила загружены и здоровы) |

## ADR-097 — S13: экспорт telemetry из процессов — fail-open, ограниченные очереди, измеряемая потеря, санитизация логов

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Процессы (API, Platform API, dispatcher, Manager/Worker Runtime) должны отдавать traces/metrics/logs, не рискуя доступностью и не утекая секретами; потеря должна быть видимой. |
| Связанные требования | OBS-MON-014/015/003, OBS-SEC-001..004; G-22 |
| Документы и разделы | Observability Architecture v1.2 §2.5, §7; Infrastructure v1.7 §10.11 |
| Альтернативы | Синхронный `SimpleSpanProcessor` (блокирует запрос); экспорт логов без санитайзера; docker-логи через docker.sock (запрещено); глобальная auto-instrumentation. |
| Решение | `platform/export.py::install_telemetry`: `BatchSpanProcessor`/`PeriodicExportingMetricReader`/`BatchLogRecordProcessor` с ограниченной очередью (`otlp_queue_size`) и коротким таймаутом (`otlp_export_timeout_seconds`), OTLP/HTTP; без `otlp_endpoint` экспорта нет (no-op). Экспортёры-наследники считают неудачные батчи в `ai_res.telemetry.export_failures` и раз в минуту пишут одну строку в stderr; шум SDK-логгера ограничен. `_SanitizingLogHandler` экспортирует копию записи (message/extra через `redact`, исключение — только тип), оригинал для stdout не меняется; логгер `ai_res.telemetry` не экспортируется (нет петли). `TelemetryMiddleware` пишет `http.server.request.duration` (метки: method из белого списка, route-шаблон, класс статуса). Числа (очередь 2048, таймаут 5 с, период метрик 15 с) — WORKING, конфигурация. Audit не использует этот модуль (контракт import-linter + интеграционный тест). |
| Обоснование | Ограниченные фоновые очереди дают «потеряли, а не зависли»; санитизация до экспорта — вторая линия перед Collector. |
| Влияние на компоненты/контракты | `platform/export.py`, `platform/telemetry.py`, `platform/config.py`, `api/app.py`, `api/serve_internal.py`, `cli/dispatcher.py`, `runtime/lifecycle.py`, `pyproject.toml` (+opentelemetry-exporter-otlp-proto-http), контракт import-linter. |
| Риски и компромиссы | Переполнение очереди batch-процессора не считается приложением (G-124); `LoggingHandler` SDK помечен deprecated (G-124); первая неудача экспорта видна только после периода метрик. |
| Затронутые тесты | unit/test_telemetry_export (мёртвый Collector, санитизация, метрики), integration audit-независимость, runtime (остановка всех backend'ов) |

## ADR-098 — S13: трассировка и метрики Temporal; контекст через Platform API, но не через Outbox

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | G-108: нет OTel-интерсептора Temporal, trace linkage workflow и метрик очередей. |
| Связанные требования | OBS-MON-002/004/007; G-108 |
| Документы и разделы | Agent Observability v1.2 §4; Observability Architecture v1.2 §6 |
| Альтернативы | Свой интерсептор; Prometheus-эндпоинт в каждом Runtime (Prometheus в сети `workflow`); propagation через событие Outbox (меняет контракт событий — NCP). |
| Решение | `connect()` подключает `temporalio.contrib.opentelemetry.TracingInterceptor` (spans StartWorkflow/RunWorkflow/RunActivity, контекст — заголовок `_tracer-data` с `traceparent`, без payload) и `Runtime` с OpenTelemetry-метриками ядра SDK по OTLP/gRPC (`temporal_*`, секунды). `HttpOperationPlatform` передаёт `traceparent` (без baggage), Platform API продолжает trace. Серверные метрики Temporal — scrape `:9090` по сети `observability`. |
| Обоснование | Один trace от запуска workflow через Activity до Platform API при нулевом изменении payload'ов; реплей совместим (тест). |
| Влияние на компоненты/контракты | `orchestration/client.py`, `orchestration/http_platform.py`, `api/internal_api.py`, Compose (Temporal: `PROMETHEUS_ENDPOINT`, сеть `observability`). |
| Риски и компромиссы | Контекст запроса API не доходит до dispatcher/workflow (Outbox не несёт `traceparent`): два trace вместо одного (G-126). Имена метрик SDK (schedule-to-start) не проверены реальным workflow в Compose (G-129). |
| Затронутые тесты | integration/temporal (спаны в одном trace, заголовок содержит только trace-контекст, replay с интерсептором и без), runtime (метрики `temporal_*` в Prometheus) |

## ADR-099 — S13: PostgreSQL — application-side метрики пула; серверные метрики ждут monitoring-роли (NCP-15)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-12 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Дашборд PostgreSQL требует серверных метрик (блокировки, соединения), но baselined набор ролей (DOC-069/Identity v1.5) не содержит monitoring-роли, а postgres-exporter требует учётных данных БД. |
| Связанные требования | OBS-MON-001; database-and-migrations.md (роли BASELINED) |
| Документы и разделы | Identity & Access v1.5; PostgreSQL Migration and Access Strategy v1.1; Infrastructure v1.7 §10.4 |
| Альтернативы | Дать exporter'у `ai_res_auditor`/`ai_res_api` (расширение прав вне baseline); завести `ai_res_monitor` без решения (изменение BASELINED); не делать дашборд. |
| Решение | Дашборд «PostgreSQL (application view)» строится на метриках пула SQLAlchemy (`db.client.connection.count/max`, `ai_res.db.errors` по классу исключения) и на метриках Temporal persistence (`persistence_sql_*`). Серверные метрики PostgreSQL не собираются; предложение — NCP-15 (роль `ai_res_monitor` с `pg_monitor`, отдельный exporter, отдельный секрет, сеть `data`+`observability`). Новая роль не создаётся. |
| Обоснование | Не нарушает baseline ролей и не требует DB credentials у observability-стека. |
| Влияние на компоненты/контракты | `db/metrics.py`, `db/engine.py`, дашборд `postgresql`, алерты DatabasePoolSaturated/DatabaseErrors, `NORMATIVE_CHANGE_PROPOSALS.md`. |
| Риски и компромиссы | Нет видимости блокировок/репликации/места на диске PostgreSQL до решения NCP-15 (G-125). |
| Затронутые тесты | test_observability_static (дашборд), runtime (валидность запросов), unit (пул) |

## ADR-100 — S13: решения владельца по OD-02 — стартовые пороги алертов, retention 30/7/30 дней, получатели и owner

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Владелец проекта (решение дано в сессии 2026-11-13); реализация — Implementation Lead |
| Проблема и контекст | После S13 числовые пороги алертов, сроки хранения telemetry и получатели были открыты (OD-02, OBS-SEC-007, OBS-ALR-006): алерты по порогам инертны, retention — умолчания компонентов, owner алертов — заглушка |
| Связанные требования | OBS-MON-011, OBS-SEC-007, OBS-ALR-001/006; OD-02 |
| Документы и разделы | Monitoring & Alerting Requirements v1.0 §5–§7; Observability Architecture v1.2 §8, §9 |
| Альтернативы | Оставить пороги пустыми до S33 (алерты инертны); задать значения владельцем вручную; email-получатель (внешний сервис, SMTP-секрет); умолчания компонентов для retention |
| Решение | 1) Пороги — **стартовые значения, статус WORKING**, не SLO, записаны в `thresholds.yml`: доля 5xx 0.05; p95 запроса 1 с; schedule-to-start p95 5 с; свободное место MinIO < 0.15; возраст старейшей недоставленной строки outbox 300 с; заполнение очереди Collector 0.9. Пересмотр по измерениям на S33. 2) Retention: метрики 30 дней, трейсы 7 дней, логи 30 дней; явная конфигурация (Prometheus `--storage.tsdb.retention.time=30d`, Tempo `block_retention: 168h`, Loki `retention_period: 720h` + compactor). Относится только к telemetry; Audit Log (PostgreSQL) не затрагивается. 3) Получатели: только Alertmanager и дашборд, внешних получателей нет (PagerDuty вне MVP); `owner` алертов — `project-owner` (роль владельца проекта) вместо заглушки `platform-operations` |
| Обоснование | Включить механизм оповещения сейчас лучше, чем держать его выключенным без измерений; значения консервативны и помечены как подлежащие калибровке; retention соответствует OBS-SEC-007 (явные сроки по классам); внешние сервисы и их секреты не добавляются |
| Влияние на компоненты/контракты | `thresholds.yml`, `compose.yaml` (Prometheus), `loki/tempo` конфиги, `alerts.yml`/тесты (owner), runbook; публичные контракты и `docs/architecture/` не менялись |
| Риски и компромиссы | Стартовые числа могут давать ложные срабатывания или пропуски до калибровки; без получателей алерт виден только в Alertmanager/дашборде (OBS-ALR-006 для production-like запуска остаётся: нужна эскалация человеку); диск Loki/Tempo/Prometheus по-прежнему без алерта (G-127) |
| Затронутые тесты | test_observability_static (пороги записаны и WORKING, retention, owner), promtool `thresholds_test.yml`, runtime-набор |


## ADR-101 — S14: контракты Worker — пакет `ai_res.worker_contracts` вне `modules`, четыре точки валидации, fail-closed, правило evidence (WORKING)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | DOC-007 v1.1 (WORKING) задаёт Envelope/Result/Notice; Envelope должен проверяться Worker Runtime перед исполнением, а import-linter (ADR-087) запрещает `runtime`/`orchestration` импортировать `ai_res.modules`. Нужны единые функции проверки в четырёх точках |
| Связанные требования | API-MVP (internal contracts); PROC-MVP |
| Документы и разделы | DOC-007 (`AI_RES_Worker_Contracts_v1.1.schema.json`); DOC-006 §8; `.claude/rules/api-and-contracts.md`; ADR-021 |
| Альтернативы | Pydantic-модели, сгенерированные из схемы (`datamodel-code-generator` не входит в стек); проверка только Pydantic без JSON Schema; пакет внутри `modules` (нарушает ADR-087); разные проверки в каждой точке |
| Решение | 1) Пакет `ai_res.worker_contracts` без БД и ORM: `WorkerContracts.check(kind, payload, point)`. Envelope проверяется в ENQUEUE и PRE_EXECUTION, Result и Notice — в RESULT_RECEIPT и DOWNSTREAM; неверная пара kind/point — ошибка программиста (ValueError). 2) Порядок: независимый JSON-снимок payload (строгий JSON: NaN/Infinity, не-JSON типы, одиночные суррогаты и размер > 1 МиБ (`MAX_PAYLOAD_BYTES`, **WORKING**, граница против неограниченного сканирования, не продуктовый лимит) → `SCHEMA_REJECTED`; дальше проверяется и возвращается именно снимок, `check_snapshot`) → `contractVersion` (любая версия кроме `1.1` отклоняется как `UNSUPPORTED_CONTRACT_VERSION`, без downgrade) → JSON Schema (авторитетна; форматы uuid/date-time проверяются) → правило evidence → значения, похожие на секреты (окнами, чтобы длинный текст не давал ложных срабатываний и не скрывал секрет; текст предварительно нормализуется NFKC и очищается от символов формата, чтобы full-width/нулевой ширины не прятали шаблон). Ошибка называет путь поля (`$/summary: forbidden_content`), но не значение. 3) Pydantic-модели написаны вручную, неизменяемы, `extra=forbid`; вложенные объекты остаются проверенными словарями; тест паритета сравнивает поля и required со схемой. 4) **WORKING:** `FACT`, `SOURCE_ASSERTION`, `CONCLUSION` обязаны иметь ≥1 evidence ref, `HYPOTHESIS`/`ASSUMPTION`/`UNKNOWN` — нет (спецификация говорит лишь «с evidence references»). 5) `ContractViolation` несёт причину и пути полей, но никогда значения payload; отказы считаются счётчиком `ai_res.worker_contracts.rejected` (kind, point, reason). 6) Схема загружается один раз, отсутствие файла или секции — ошибка старта (`load_worker_contracts`) |
| Обоснование | JSON Schema — единственный авторитет формы, поэтому ручные модели не расходятся незаметно; один код для четырёх точек исключает разные трактовки; пакет вне `modules` соблюдает ADR-087 |
| Влияние на компоненты/контракты | Новый пакет; `Settings.worker_contract_schema_file`; контракты в `contracts/` и `docs/architecture/` не менялись; изменения полей DOC-007 — NCP-04 |
| Риски и компромиссы | Набор классификаций с evidence — предположение исполнителя, владелец может изменить (G-134); проверка секретов по значениям основана на шаблонах `redact_text`: не ловит произвольно закодированный секрет (G-138) и даёт ложные срабатывания на обычной прозе требований вроде «Password: min 15 characters» (G-140, OD-20 — компромисс безопасности и доступности решает владелец; поведение зафиксировано тестом); ручные модели требуют тест паритета при каждом изменении схемы |
| Затронутые тесты | tests/unit/test_worker_contracts.py (64), tests/integration/postgres/test_worker_result_service.py |


## ADR-102 — S14: реестр WorkerDefinition — глобальный справочник, неизменяемые версии, FK из `worker_runs` и `readiness_evaluations`

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Domain Model v1.9 перечисляет `agents.worker_definitions`, но не задаёт колонок; `worker_definition_version_id` в `worker_runs` и `readiness_evaluations` был без владельца FK, а Gate нужна проверка «wrong capability» |
| Связанные требования | API-MVP; PROC-MVP; DOC-055 (Gate) |
| Документы и разделы | Domain Model v1.9 §agents; Persistence Blueprint §14; database-and-migrations.md; ADR-050 (iam.roles как образец) |
| Альтернативы | Определения на организацию (RLS по tenant; требует засева на каждую организацию); оставить без FK; засеять тестовые версии миграцией |
| Решение | Миграция 0016 (expand-only): `agents.worker_definitions` — девять ролей (BASELINED), засеяны, неизменяемы; `agents.worker_definition_versions` — неизменяемый снимок возможностей (версии контрактов, `output_schema_id/version`, `acceptance_schema`, `runtime_profile_version`), двигается только `status` вперёд ACTIVE → DEPRECATED → RETIRED, удаление запрещено триггером. Версия создаётся только ACTIVE (триггер на INSERT), `TRUNCATE` обеих таблиц запрещён триггером как у остальных неизменяемых таблиц; ACTIVE → RETIRED может пропускать DEPRECATED. Глобальный справочник: runtime SELECT-only (читает только `ai_res_api_group`), запись только ревизиями, поэтому RLS-exempt с причиной в `rls_coverage.sql` (как `iam.roles`). FK из `worker_runs` и `readiness_evaluations` с короткими именами ≤ 63 байт (длинные имена PostgreSQL обрезал бы молча) — NOT VALID + VALIDATE в одной транзакции допустимы, потому что таблицы пусты по построению: проверка предусловия останавливает миграцию понятным сообщением, если там уже есть строки; для непустой базы нужны две ревизии и CONCURRENTLY. Индексы под FK (G-59). **База хранит только ссылку:** то, что версия ACTIVE и что её версии контрактов совпадают с запуском, решает Readiness Gate (S22, реестр `check_code` WORKING), а не стартовый guard; граница зафиксирована тестом, который S22 обязан заменить Версии не засеяны: их содержимое (схемы вывода, критерии) — WORKING и появится вместе с первым Worker (S23) |
| Обоснование | Роли фиксированы baseline-архитектурой, поэтому не tenant-данные; неизменяемые версии позволяют WorkerRun и ReadinessEvaluation ссылаться на точный снимок возможностей |
| Влияние на компоненты/контракты | Новая миграция 0016; тестовые помощники сеют версию; `rls_coverage.sql` (+2 exempt); снимок схемы |
| Риски и компромиссы | Содержимое версий и источник провижининга не определены (G-137); если владелец решит, что определения принадлежат организации, потребуется expand/contract; миграция останавливается на базе, где уже есть runs/evaluations (сознательно: fail loudly); RETIRED-версию БД не запрещает ссылать — это обязанность Gate (G-137) |
| Затронутые тесты | tests/integration/postgres/test_worker_definition_registry.py (6), test_agents_execution_schema.py, test_repositories.py |


## ADR-103 — S14: сохранение WorkerResult только через сервис — принадлежность run/task/роли, один результат на run

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | `WorkerRunRepository.store_result` (S05) проверял лишь отсутствие секретных ключей; контракт и принадлежность не проверялись, а повторная запись давала «сырой» IntegrityError |
| Связанные требования | PROC-MVP; Worker isolation (testing-and-verification.md) |
| Документы и разделы | DOC-006 §8.2, §8.4; ADR-016; ADR-052 |
| Альтернативы | Проверять контракт внутри репозитория (смешивает persistence и контракт); сравнивать `contractVersion` результата с `output_contract_version` запуска; доверять `workerRole` из payload |
| Решение | `modules/worker_runs/results.py::store_worker_result`: (1) `check_snapshot("result", …, RESULT_RECEIPT)` → при нарушении `ProblemError` VALIDATION_ERROR (с путями полей, без значений); хранится проверенный снимок, а не объект вызывающего (между проверкой и записью есть `await`); (2) run перечитывается из БД под tenant-контекстом вызывающего: чужой или подделанный organization/project → RESOURCE_NOT_FOUND (одинаковый ответ, без утечки существования); `workerRunId`, `taskId` совпадают с запуском, а `workerRole` — с ролью определения, на которое ссылается run (из реестра, не из payload); (3) вставка в savepoint; ошибки хранения отображаются по SQLSTATE: нарушение триггера (run не стартовал, терминален) или уникальности (второй результат) → STATE_TRANSITION_NOT_ALLOWED, FK → RESOURCE_NOT_FOUND, DataError → VALIDATION_ERROR без значения; транзакция вызывающего остаётся пригодной Неизменяемость и «run стартовал с READY Gate» остаются на триггерах 0004 |
| Обоснование | Роль берётся из данных платформы, а не из заявления Worker; savepoint сохраняет транзакцию; БД остаётся последней линией защиты |
| Влияние на компоненты/контракты | Новый сервис; `store_result` не менялся (может вызываться только через сервис — прямой вызов остаётся возможным внутри backend, ограничения Runtime обеспечены отсутствием DB credentials) |
| Риски и компромиссы | Сравнение `contractVersion` с `output_contract_version` и `expectedOutputSchema` не делается: поле `output_contract_version` запуска и версия DOC-007 — разные величины, связь не определена (G-136) |
| Затронутые тесты | tests/integration/postgres/test_worker_result_service.py (9) |

## ADR-104 — S14: решение владельца по OD-20 — прозу «слово-секрет: слово» не считать секретом, остальное отклонять

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Владелец проекта (решение дано в сессии 2026-11-13: «да, этот компромисс»); реализация — Implementation Lead |
| Проблема и контекст | Детектор секретов в значениях (`redact_text`) отклонял обычную прозу требований: «Password: min 15 characters», «Token: refresh flow» (G-140). Requirements/API/Security Workers регулярно пишут об аутентификации, и такой результат не мог быть принят |
| Связанные требования | PROC-MVP-013; security.md (секреты не попадают в результаты) |
| Документы и разделы | security.md «Секреты»; ADR-101; G-138, G-140 |
| Альтернативы | Оставить строго (отклонять прозу); ослабить общий `redact_text` (затронул бы редакцию логов); поле-исключение в схеме (изменение DOC-007, NCP-04) |
| Решение | В `worker_contracts` (не в общем `redact_text`): пара «секретное слово + `=`/`:` + ОДНО короткое слово из букв (1–12), за которым нет символов идентификатора» считается описанием правила, а не значением; её разделитель нейтрализуется до проверки. Всё остальное после разделителя — цифры, символы, кавычки, длинный или составной токен, регистр с цифрой — по-прежнему отклоняется, как и прочие шаблоны (Bearer, JWT, PEM, URL с паролем, известные форматы токенов): они продолжают работать на остальном тексте, и описательная пара не прикрывает секрет рядом с ней |
| Обоснование | Снимает главный источник ложных срабатываний без ослабления логов и без изменения контракта; защита от настоящих учётных данных сохраняется для всех форм, кроме одного обычного слова |
| Влияние на компоненты/контракты | Только `ai_res.worker_contracts.validation`; `redact_text`, схема DOC-007 и `docs/architecture/` не менялись |
| Риски и компромиссы | **Принятый остаточный риск:** `password: tiger` (одно обычное слово) не отличить от прозы, он принимается. Закреплено тестом `test_accepted_risk_a_plain_word_after_the_separator_is_not_detected`. Решение принял владелец; если security owner — другое лицо, его подтверждение остаётся открытым (OD-03) |
| Затронутые тесты | tests/unit/test_worker_contracts.py (проза принимается; 12 credential-подобных форм отклоняются; пара не прикрывает соседний секрет) |

## ADR-105 — S15: охрана исходящих промптов — полнотекстовый скан секретов; credential-формы блокируют вызов, формы прозы редактируются

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Нужно исполнить «redaction before provider» и тест «секрет в prompt → блок/redaction», не ломая требования-прозу («Password: must be 15 chars»). `redact_text` режет текст на 8 КБ (для логов), для промпта хвост остался бы непросканированным. |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | DOC-076 §5; Security v1.2 (Controlled Egress); security.md; ADR-104 (прецедент по прозе) |
| Альтернативы | Только redaction; только block; внешний DLP-сервис (запрещён: нельзя отправлять данные вовне) |
| Решение | `platform.redaction.scan_secrets` проверяет ВЕСЬ текст без усечения и возвращает отредактированный текст и виды находок (не значения). Виды высокой уверенности (JWT, приватный ключ, URL с учётными данными, connection string, префиксы известных ключей) → `SecretInPrompt`, вызов не уходит, сообщение об ошибке фиксированное. Виды низкой уверенности (`password: x`, `Bearer …`, `session=`) редактируются на `[REDACTED]`, число замен возвращается в ответе (`redactions`). Применяется ко всем messages и embedding inputs. Виды определяются по ОРИГИНАЛУ (ранняя замена не скрывает позднюю находку). **По итогам review (HIGH):** детектор работает на форме NFKC без символов категории Cf (fullwidth и zero-width не прячут ключ); префиксы ключей расширены (`sk-ant-…`, `sk-proj-…`, `github_pat_`, `xox*-`, `AIza…`, `sk_live_`); поиск приватного ключа — один проход без регулярного выражения с ограниченным ленивым хвостом (было 18.8 с на 1 МБ, стало 0.6 с); размер входа проверяется по окну контекста ДО скана; конкатенация сообщений без разделителя дополнительно проверяется на виды высокой уверенности (ключ, разрезанный чанкованием). |
| Обоснование | Credential в контексте — дефект, который нужно показать, а не замаскировать; проза требований не должна блокировать работу |
| Влияние на компоненты/контракты | `platform/redaction.py` (+ `_LABELED_PATTERNS`, `_VALUE_PATTERNS` сохранён), `llm/guard.py` |
| Риски и компромиссы | Остаточный риск: секрет без маркера не найден; кодированные формы (base64 и т. п.), `pwd=`/`db_pass:` и тело ключа без заголовка не обнаруживаются (G-147); классификацию данных вызова задаёт вызывающая сторона — S22/S23 обязаны брать её из ContextPackage на сервере (G-150) |
| Затронутые тесты | tests/unit/test_llm_gateway.py (блок 4 форм без эха значения; редакция в system/user/embedding; хвост после 40 КБ сканируется) |


## ADR-106 — S15: схема Model Registry — `platform.model_profiles`, неизменяемые версии профилей, жизненный цикл CANDIDATE→APPROVED→DEPRECATED→RETIRED (WORKING)

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | DOC-076 §3 перечисляет поля, но не колонки, словарь статусов, классификаций и egress; схему нужно решить на этапе (промпт S15 §6). |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | DOC-076 §3, §8; Completion Decisions §3.1–§3.2; ADR-102 (образец реестра) |
| Альтернативы | Таблица в `agents`; конфигурационный файл вместо БД; tenant-scoped профили |
| Решение | Миграция 0017 (expand-only): `platform.model_profiles` — одна строка = неизменяемая ВЕРСИЯ алиаса (`profile_key`, `profile_version`); поля DOC-076 §3 как колонки; провайдер, модель, `pinned_model_version` (CHECK: не `latest/stable/default/current/newest`), возможности, лимиты, классификации, регионы, egress, ставки (numeric, валюта), таймаут, retry-класс не меняются; двигается только статус вперёд (CANDIDATE→APPROVED→DEPRECATED→RETIRED, пропуски допустимы), строка не удаляется и не усекается. Создаётся только CANDIDATE; APPROVED требует `approved_at` и `approved_by` (человек), запись approval не переписывается. Глобальный справочник: runtime SELECT-only, RLS-exempt с причиной. Профили не засеяны (пустой реестр отказывает на всё). Метки классификации данных — валидируемые UPPER_SNAKE без встроенного словаря (документы его не задают); `egress` ∈ {LOCAL, EXTERNAL}; вызов принимает только APPROVED и не позже `deprecated_at`. Загрузчик `modules/model_registry` падает целиком на невалидной строке. |
| Обоснование | Неизменяемые версии нужны для evaluation/release evidence; approval — решение человека, поэтому в коде нет пути авто-approve |
| Влияние на компоненты/контракты | Миграция 0017, `rls_coverage.sql` (+1 exempt), снимок схемы, `llm/registry.py`, `modules/model_registry` |
| Риски и компромиссы | Путь создания и approval профиля (CLI/API/контракт, матрица полномочий) не определён — сейчас только владелец БД/ревизия (G-146); словари WORKING; enforcement rate limits — за шлюзом (G-144) |
| Затронутые тесты | tests/integration/postgres/test_model_registry.py (8), tests/unit/test_llm_gateway.py |


## ADR-107 — S15: маршрутизация и fallback — детерминированные правила-данные, fallback только в approved-профиль той же группы с равными/более строгими условиями

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | DOC-076 §4: routing — детерминированная политика; fallback без расширения egress/данных; сбой не ведёт к неутверждённой модели. |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | DOC-076 §4; Completion Decisions §3.1; Contracts v1.10 §11 |
| Альтернативы | Выбор модели самим агентом; динамическая оптимизация (вне MVP); fallback по любой совместимой модели |
| Решение | `RoutingPolicy` — упорядоченные правила (worker_role/task_class → `profile_key`) подаются как данные, встроенных правил нет (без них `ROUTE_NOT_FOUND`); выбор — новейшая APPROVED версия алиаса, способная обслужить вызов. Fallback-кандидат: тот же `fallback_group`, APPROVED, нужные возможности, классификация разрешена, egress не выше и регионы подмножество основного; порядок фиксирован. Fallback включается только при ошибках доступности (`fallback_eligible`: недоступность, rate limit, таймаут, открытый circuit); отказ политики, бюджета или `ProviderRejected` не лечится другой моделью. Ответ несёт фактическую идентичность и `fallbackUsed`. |
| Обоснование | Fallback не может расширить egress, доступ к данным и tool grants |
| Влияние на компоненты/контракты | `llm/routing.py`, `llm/gateway.py` |
| Риски и компромиссы | Правила и порядок fallback — WORKING, решает владелец вместе с первым профилем (OD-01); при streaming fallback отсутствует; схема профиля: DB CHECK повторяет словарь меток и регионов, невалидный CANDIDATE при загрузке пропускается с предупреждением, невалидная строка в другом статусе останавливает загрузку целиком |
| Затронутые тесты | tests/unit/test_llm_gateway.py (fallback только в допустимый; outage не ведёт к более открытому/неутверждённому; отказ политики без fallback; routing) |


## ADR-108 — S15: бюджет вне модели — резерв наихудшего случая до вызова, расчёт по usage провайдера после; вызов без бюджета отклоняется

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | DOC-076 §5/Security v1.2: лимиты и бюджет принадлежат платформе, не модели. Grant WorkerRun с бюджетом появится в S22/S23. |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | DOC-076 §5; security.md (Worker Run grants: budget); Contracts v1.10 §11 (`limits`) |
| Альтернативы | Проверка бюджета после вызова; бюджет внутри промпта |
| Решение | `BudgetLedgerPort`: `reserve` (токены = оценка входа + `max_output_tokens`; стоимость — Decimal по ставкам профиля) → `settle` по usage провайдера или `release`. Нет бюджета для `budget_scope` → `BudgetNotEstablished`; исчерпан → `BudgetExhausted` (не retryable); ограничение по стоимости при профиле без ставок или другой валюте → `BudgetUnenforceable`. Бюджет устанавливает только доверенная платформа (`establish`), повторная установка отклоняется. Реализован `InMemoryBudgetLedger` (процесс-локальный, asyncio.Lock). Оценка входа — байты/`llm_bytes_per_token_estimate` (WORKING). Резерв возвращается при ошибке без известного usage и при отмене до начала работы провайдера. **По итогам review:** ответ с невалидным structured output оплачен — списывается фактический usage; таймаут списывает оценку ВХОДА (запрос дошёл до провайдера); stream, из которого уже получены чанки (нет `StreamEnd`, ошибка, закрытие потребителем), списывает worst-case hold, stream без чанков — освобождает; сбой самого ledger при settle/release логируется и оставляет hold (консервативно), не теряя уже оплаченный ответ и не подменяя исходную ошибку. |
| Обоснование | Модель не может ни поднять, ни обойти собственный лимит; ошибка не расходует бюджет повторно |
| Влияние на компоненты/контракты | `llm/budget.py`, `llm/gateway.py` |
| Риски и компромиссы | In-memory ledger не переживает рестарт и не общий между процессами (G-145); числа бюджета не изобретаются |
| Затронутые тесты | tests/unit/test_llm_gateway.py (exhausted без retry и без вызова; не установлен; cost unenforceable; release при отказе, таймауте, отмене, закрытии stream) |


## ADR-109 — S15: семантика отказов шлюза — bounded retry с jitter и Retry-After, circuit breaker на профиль, дедлайн, распространение отмены

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | DOC-076 §6: классификация ошибок, ограниченные повторы, jitter, Retry-After, circuit breaker, cancellation, корреляция запросов. |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | DOC-076 §6; error-handling (ECC skill); Contracts v1.10 §11 |
| Альтернативы | Бесконечный retry; retry на уровне Temporal Activity для каждого вызова |
| Решение | `GovernedLLMGateway` вокруг `ProviderTransport`. Порядок: валидный запрос → профиль APPROVED → возможности/классификация/окно/лимит → guard → резерв → breaker → вызов под дедлайном `min(request, profile)` → проверка structured output по схеме → settle. Retry только для `retryable` (недоступность, rate limit, таймаут) и только при `retry_class=BOUNDED`; задержка — full jitter до `min(max_delay, base·2^n)`, не меньше Retry-After (с потолком). Breaker: N подряд отказов доступности открывает профиль на T секунд, затем один пробный вызов. Отмена (`CancelledError`) не перехватывается и освобождает резерв. `request_id` — корреляция для адаптера. Значения (3 попытки, 0.5–8 с, порог 5, 30 с) — WORKING-конфигурация `llm_*`, не SLO. Неизвестный исход side-effecting вызова: шлюз не исполняет инструменты — повтор безопасен; сверка исхода — за адаптером (S16). **По итогам review (HIGH):** half-open проба breaker всегда возвращается (`release_probe`) при отмене, отказе бюджета и не-availability ошибке и истекает по TTL; необработанное исключение транспорта превращается в `ProviderUnavailable` с фиксированным текстом (без URL/заголовков/тела) и не пишется в span (`record_exception=False`); `detail` ошибок проходит `redact_text` и обрезается до 300 символов; fallback, который нельзя оценить бюджетом, пропускается, причиной остаётся реальный сбой; fallback обязан принимать запрошенный `max_output_tokens`; дедлайн stream считает только время провайдера. |
| Обоснование | Предсказуемое ограниченное поведение; сбой провайдера не превращается в бесконечные траты и не маскируется |
| Влияние на компоненты/контракты | `llm/gateway.py`, `llm/errors.py`, `platform/config.py` (+6 полей) |
| Риски и компромиссы | Breaker и retry процесс-локальны; нет per-provider бюджета запросов/мин (G-144); stream без retry/fallback |
| Затронутые тесты | tests/unit/test_llm_gateway.py (retry/jitter/Retry-After; границы попыток; permanent без retry; таймаут; breaker open/recover; stream) |


## ADR-110 — S15: тестовый двойник — отдельный пакет `ai_res_testkit` вне `src/`, не попадает в wheel и образ; фабрика и import-guard как дополнительные барьеры

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-13 |
| Ответственный | Implementation Lead |
| Проблема и контекст | ADR-022 требует: double в отдельном пакете, исключённом из prod-образа, тест на отсутствие в образе, ошибка запуска в local/prod. |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | ADR-022; ADR-031; DOC-076 §2 |
| Альтернативы | Модуль внутри `ai_res` с флагом конфигурации; условная сборка образа |
| Решение | `backend/testkit/ai_res_testkit/` (wheel собирает только `src/ai_res`, Dockerfile копирует только `src`; pytest `pythonpath`, ruff/mypy знают пакет). `DeterministicLLMGateway` — тот же `GovernedLLMGateway` над скриптуемым `DeterministicTransport` (вся политика действует и в тестах). Барьеры: `Settings` (уже было), `build_llm_gateway` (проверка environment=test повторно, загрузка по строке `importlib` — статической зависимости нет), конструктор double, import-guard пакета при явном `AI_RES_ENVIRONMENT` ≠ test, import-linter «ai_res не импортирует ai_res_testkit». Профиль по умолчанию — prod, шлюз по умолчанию — `UnconfiguredLLMGateway` (отказ на любой вызов). Добавлены import-linter контракты: `ai_res.llm` чист от БД/API/modules/policy/cli. |
| Обоснование | Заглушка не может выдать себя за функциональность и не может оказаться в prod |
| Влияние на компоненты/контракты | `backend/testkit`, `llm/factory.py`, `pyproject.toml` |
| Риски и компромиссы | Проверка образа статическая (Dockerfile/wheel); сборка образа в тесте не выполняется (G-148); контракт «provider SDK только в adapters» нуждается в исключении для `ai_res.llm.adapters` в S16 |
| Затронутые тесты | tests/unit/test_llm_gateway.py (3 барьера × local/prod; import в подпроцессе; wheel/Dockerfile), tests/architecture |



## ADR-111 — Профили DeepSeek первого среза: один APPROVED + второй как CANDIDATE; переход к двум APPROVED с маршрутизацией по типу задачи — позже, через NCP

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (решение); Implementation Lead (фиксация) |
| Проблема и контекст | OD-01/OD-21: один или два профиля DeepSeek (flash — рабочий, pro — сложные шаги) в первом срезе. Правило «один одобренный model profile для первого vertical slice» (`architecture-constraints.md`) ограничивает число APPROVED, а S15 уже поддерживает несколько профилей и routing (ADR-106, ADR-107). |
| Связанные требования | API-MVP (LLM adapter); SEC (LLM) |
| Документы и разделы | DOC-076 §3, §4; ADR-106; ADR-107; `.claude/rules/architecture-constraints.md` «LLM доступ» |
| Альтернативы | A: только один профиль; C: два APPROVED с routing по типу задачи Worker сразу (меняет BASELINED, нужен NCP); D: один профиль pro (дороже при бюджете ~50 USD/мес) |
| Решение | Вариант B: в S16 один профиль APPROVED, второй профиль DeepSeek заводится как CANDIDATE (не участвует в routing и не обслуживает вызовы). Утверждение профиля — владелец лично, отдельным шагом с аудитом. Какой из двух утверждается первым и точные идентификаторы моделей — решение владельца на S16 (идентификаторы из списка моделей провайдера). Следующий шаг — вариант C: два APPROVED и детерминированная таблица «тип задачи Worker → профиль», утверждаемая владельцем; подаётся NCP, когда владелец решит перейти, на основании практического опыта работы системы. Сравнительная оценка flash/pro и ранний оценочный набор до этого не запускаются (отказ владельца 2026-11-14). Остальные провайдеры (Kimi, OpenAI, Anthropic, Ollama) в S16 не заводятся. |
| Обоснование | Цель владельца — получить рабочий продукт и улучшать его по результатам использования; BASELINED «один профиль на срез» не меняется; кода менять не нужно |
| Влияние на компоненты/контракты | Скоуп S16 (промпт, `tools/stages.py`), `architecture-constraints.md`. Миграции, контракты и код S15 не затронуты |
| Риски и компромиссы | `pro` в срезе не используется; выбор первого профиля без сравнения на данных; бюджет ~50 USD/мес — WORKING, пока лимит не задан, вызовы отклоняются; `gen.py` перезапишет журнал ADR (в `adrs.py` только до ADR-073), поэтому запись внесена вручную, как ADR-105…110 |
| Затронутые тесты | S16: CANDIDATE-профиль не выбирается routing и вызов на него отклоняется (уже покрыто для неутверждённого профиля в test_llm_gateway; для S16 добавить на реальном профиле) |


## ADR-112 — CI-01: ускорение CI и локального прогона тестов — мини-этап вне нумерации S; доказательства не ослабляются

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (решение о форме этапа); Implementation Lead (фиксация) |
| Проблема и контекст | Linux CI занимает ≈ 25 мин: `infra-runtime` ждёт `backend` (13,7 + 11,4 мин); `backend-test` — 1286 тестов, 797 с в CI и 977 с локально при простаивающем CPU. Каждый DB-тест пересоздаёт БД и мигрирует её с нуля; на выборке setup в 10 раз дороже call (шаг 0, 2026-11-14: setup 381 с, call 35 с из 418; `alembic upgrade head` на каждый тест — 309 с = 74%; ранняя оценка «≈ 200 с неизвестны» была ошибкой неполного учёта). Репозиторий публичный, `main` не защищена. |
| Связанные требования | CLAUDE.md §7 (фактическая верификация), testing-and-verification.md, CI acceptance gates для persistence |
| Документы и разделы | ADR-003 (Testcontainers для PostgreSQL), ADR-110, S03 (CI baseline); `.github/workflows/ci.yml` |
| Альтернативы | Включить в нумерованный этап (сдвигает дорожную карту); обычная правка без этапа и без журнала (владелец отклонил — есть новая логика в CI); self-hosted раннеры и платные кеши (отклонено: границы проекта) |
| Решение | Отдельный мини-этап CI-01 вне нумерации S: промпт `increments/prompts/CI-01_faster_ci_pipeline.md`, ветка `ci/ci-01-faster-pipeline`, не блокирует S16. Порядок: профиль → зависимости джобов → кеши и вынос SBOM/скана → фильтр путей для документов → готовая схема вместо миграции на каждый тест → xdist → быстрый локальный путь. Принцип: набор проверок и число тестов не уменьшаются, финальным доказательством остаётся Linux CI. Числовая цель не задаётся заранее. Промпт вне `S*.md`, поэтому `check_prompts.py` его не проверяет и `gen.py` его не перезаписывает; запись в журнал и статус — вручную. |
| Обоснование | Быстрая обратная связь важна для разработки через Claude Code; ускорение за счёт параллельности и подготовки, а не за счёт ослабления проверок |
| Влияние на компоненты/контракты | `.github/workflows/*`, `Makefile`, `backend/pyproject.toml`, тестовые фикстуры; продуктовый код, миграции, контракты не затрагиваются |
| Риски и компромиссы | Ложный зелёный результат при ошибке шаблонной БД или общем состоянии между воркерами → обязательное blind review (`database-reviewer`, `silent-failure-hunter`) и негативные проверки; `paths-ignore` заблокирует merge, если позже появится обязательная проверка; шаг 0 выполнен: основная потеря — миграция на каждый тест |
| Затронутые тесты | Весь backend-набор (эквивалентность списка id до/после); `tests/integration/postgres/conftest.py` |


## ADR-113 — DEP-01: автоматические PR обновлений зависимостей через Renovate без автослияния; порядок CI-01 → DEP-01 → установка приложения владельцем

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (решение); Implementation Lead (фиксация) |
| Проблема и контекст | Все сторонние образы и actions закреплены по digest/SHA (проверяют `check_compose.py` и `infra-verify-digests`), но пины устаревают: G-24 (HIGH/CRITICAL с доступным исправлением у сторонних образов, Trivy 0.58.1 устарел), G-31 (`renovate.json` не проверялся приложением). Существующий конфиг: `automerge: false`, `pinDigests`, `pinGitHubActionDigests`, dashboard, метки для major и stateful-компонентов; нет лимита потока, расписания, задержки после релиза, правил для версий в переменных и MinIO (тег + коммит), явного менеджера `uv`. |
| Связанные требования | DOC-015 §13 (обновления зависимостей); CLAUDE.md §5.2 (никаких `latest`), RELEASE_AND_VERSIONING.md |
| Документы и разделы | KNOWN_GAPS G-24, G-31; ADR-043; `renovate.json` |
| Альтернативы | Dependabot (хуже поддерживает digest-пины и произвольные переменные); обновления вручную (пины устаревают); автослияние после зелёного CI (отклонено владельцем: слияние остаётся за ним) |
| Решение | Renovate открывает PR автоматически; автослияния нет — владелец сливает сам, только после полностью зелёного CI (тот же CI, что у любого PR). Порядок: сначала CI-01 (иначе поток PR упрётся в 25-минутный CI), затем мини-этап DEP-01 (правки `renovate.json`, проверка валидатором Renovate, закрытие G-31, пересмотр G-24), затем владелец сам устанавливает приложение Renovate на публичный репозиторий. Предлагаемые параметры DEP-01 (**WORKING**, значения согласованы владельцем 2026-11-14): расписание — раз в неделю; `minimumReleaseAge` 14 дней; обновления безопасности без задержки; ограничение числа одновременных PR (значение выбирает DEP-01 и записывает как WORKING). Приложение до завершения DEP-01 не устанавливать. |
| Обоснование | Пины по digest безопасны, но без обновления накапливают известные уязвимости; поток PR должен быть управляемым и проверяться реальным CI |
| Влияние на компоненты/контракты | `renovate.json`, возможно `.github/`; код, миграции, контракты не затрагиваются |
| Риски и компромиссы | Установка приложения без настроенного конфига породит десятки PR и 25-минутные прогоны; обновления stateful-образов (postgres, temporal) требуют проверки совместимости человеком; кастомные правила для переменных и MinIO (тег + коммит) нужно валидировать, иначе пары разойдутся; приложение устанавливает только владелец |
| Затронутые тесты | `check_compose.py`, `infra-verify-digests`, runtime-набор на PR обновлений; проверка `renovate.json` валидатором (`renovate-config-validator`) |


## ADR-114 — ARCH-01: контракты import-linter между доменными модулями (слои и независимость), фиксирующие текущий ациклический граф

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (выбор варианта A и места в плане); Implementation Lead (фиксация) |
| Проблема и контекст | 12 контрактов import-linter защищают только границы между слоями (`api`, `db`, `policy`, `llm`, `runtime` и др.). Между 15 доменными модулями `ai_res.modules.*` контрактов нет. Анализ импортов 2026-11-14: 17 межмодульных импортов, циклов нет; `events` — хаб (epics, projects, requirements, worker_runs, sources, operations → events), `audit` используют iam и operations, `sources → operations`. До конца MVP (S17–S31) добавятся десятки модулей и связей. |
| Связанные требования | architecture-constraints.md (модульный монолит, без микросервисов); Spec §3 |
| Документы и разделы | `backend/pyproject.toml` `[tool.importlinter]`; `backend/tests/architecture/test_import_rules.py` |
| Альтернативы | B: публичная поверхность модуля (только пакет, без внутренних файлов) — позже, после списка нарушений (например, `runtime → iam.service_tokens` уже вынесен в `ignore_imports`); C: граница на уровне схем БД — отложено, нужен анализ доступа к таблицам; D: деление на сервисы — не принято (требует решения владельца и NCP) |
| Решение | Вариант A: зафиксировать текущую форму контрактами. (1) Контракт слоёв внутри `ai_res.modules`: нижний — `events`, `audit`; затем `idempotency`, `iam`, `operations`; затем доменные модули; верхние слои могут импортировать нижние, обратное запрещено. (2) Контракт независимости равноправных доменных модулей (`projects`, `epics`, `requirements`, `sources`, `tasks`, `worker_runs` и новые): взаимные импорты запрещены, взаимодействие через `events` и интерфейсы. Текущий граф уже удовлетворяет правилам, изменений продуктового кода быть не должно. Точный состав слоёв и список равноправных модулей уточняется при старте этапа по актуальному графу и фиксируется отдельным ADR при расхождении. Этап ARCH-01 идёт мини-этапом вне нумерации S сразу после CI-01 и до S17 (S17+ добавляют модули). Слова «слой»/«независимость» — типы контрактов import-linter; применимость к установленной версии проверяется на старте. |
| Обоснование | Дёшево закрепить чистый граф сейчас, пока он чист; позже распутывать циклы дороже. Одновременно подготавливается возможный будущий вынос модуля |
| Влияние на компоненты/контракты | `backend/pyproject.toml`, `backend/tests/architecture`; продуктовый код, миграции, API не затрагиваются |
| Риски и компромиссы | Проверяются только статические импорты: динамические импорты, общие таблицы БД и связь через события контракты не видят; перечень слоёв может потребовать пересмотра при добавлении модулей (S17+); ложное чувство полной защиты |
| Затронутые тесты | `tests/architecture` (тест, что контракт действительно ловит нарушение — на синтетическом пакете, как существующий); `make backend-check` (lint-imports) |


## ADR-115 — SLICE-01: тонкий экспериментальный прогон Requirements Worker с реальной моделью между S16 и S17; источники данных ведутся в TEST_DATA_SOURCES.md

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (решение); Implementation Lead (фиксация) |
| Проблема и контекст | Промпты S20–S25 зависят от S15, не от S16: Manager, планы, Worker'ы и независимый QA разрабатываются на тестовом двойнике LLM (ADR-022). Реальный провайдер нужен только в S16, оценка качества — в S33. Результат реальной модели появится поздно. До S19/S22/S23 нет ContextPackage, Readiness Gate и жизненного цикла WorkerRun, поэтому настоящий сквозной прогон через Manager и Worker невозможен. |
| Связанные требования | OD-01/OD-21 (профиль DeepSeek, egress разрешён); S14 (контракты WorkerResult); S33 (оценочные наборы) |
| Документы и разделы | ADR-022; ADR-111; `TEST_DATA_SOURCES.md`; `TEST_STRATEGY.md` |
| Альтернативы | Ждать S33 (отклонено владельцем: нужен рабочий продукт и раннее понимание); полноценный сквозной срез через Manager/Worker до S23 (невозможен технически); сравнение flash и pro на оценочном наборе (владелец отказался, ADR-111) |
| Решение | Мини-этап SLICE-01 между S16 и S17: экспериментальный прогон (инструмент разработки, не продуктовый путь): документ из `TEST_DATA_SOURCES.md` → Requirements-промпт через `LLMGatewayPort` к утверждённому профилю → проверка по контракту WorkerResult (S14) → детерминированные проверки (схема, цитаты реально присутствуют в источнике, тип из реестра/UNKNOWN, отсутствие секретов, prompt injection не исполняется) → просмотр владельцем. Цель — понять, получается ли полезный результат, а не выбрать модель. Данные и проверки переходят в оценочные наборы S33. Реальный путь через Manager/Worker проверяется после S23. Перечень источников данных ведётся в `docs/implementation/TEST_DATA_SOURCES.md` и пополняется владельцем и Implementation Lead; лицензии каждого набора проверяются до использования. |
| Обоснование | Ранний сигнал о качестве без создания второго сквозного пути; данные и проверки не пропадают после эксперимента |
| Влияние на компоненты/контракты | Инструмент в `tools/` или `backend/scripts` (место определяется при старте); контракты и продуктовый код не меняются; расходует бюджет модели (~50 USD/мес, WORKING) |
| Риски и компромиссы | Результат эксперимента ≠ качество продукта (нет Gate, ContextPackage, Manager); эталон из опубликованных документов может частично входить в обучение модели и завышать результат; лицензии наборов не проверены; пока бюджет не задан, вызовы отклоняются |
| Затронутые тесты | Детерминированные проверки результата; набор тестов самого инструмента; adversarial-кейс prompt injection |

## ADR-116 — PROF-01: профили запуска Compose — dev-минимум и полный; метрики и дашборды как рабочий инструмент в обоих

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (решение); Implementation Lead (фиксация) |
| Проблема и контекст | В `infra/compose.yaml` есть единственный профиль `bootstrap`; `make up` поднимает весь стек (Temporal, PostgreSQL, MinIO, Caddy, OTel, Prometheus, Alertmanager, Loki, Tempo, Grafana и процессы приложения) одинаково для разработки и для CI. Для повседневной локальной работы это тяжело. Владелец требует, чтобы метрики оставались, а стек был рабочим инструментом: любой человек (владелец или другой) должен уметь открыть графики и сделать вывод о работоспособности. |
| Связанные требования | DOC-015 (Infrastructure), DOC-024/DOC-025 (Observability), ADR-100 (стартовые пороги алертов, retention) |
| Документы и разделы | `infra/compose*.yaml`, `Makefile` (`up`, `down`), S13 |
| Альтернативы | Один профиль как сейчас (тяжело для разработки); разные compose-файлы без профилей (дублирование); отключать метрики в dev (отклонено владельцем: метрики нужны) |
| Решение | Два профиля запуска. **dev-минимум:** PostgreSQL, MinIO, Temporal, API, Worker, dispatcher, плюс метрики: OTel collector, Prometheus, Grafana с дашбордами. **Полный:** как сейчас, плюс Loki, Tempo, Alertmanager. Проверки готовности (`/ready`) и сводный дашборд работоспособности — в обоих. Дашборды должны быть читаемы человеком без знания проекта (названия, подписи панелей, описания). Состав профилей уточняется при старте этапа по реальным зависимостям сервисов; `make up` определяет профиль явной переменной, не меняя CI (в CI остаётся полный). Мини-этап PROF-01 вне нумерации S, после CI-01; порядок с ARCH-01 и DEP-01 определяется при старте. Вопрос про git-ветку `dev` владелец не поднимал повторно; в этом ADR не решается. |
| Обоснование | Быстрый и лёгкий локальный запуск сохраняет возможность видеть состояние системы; полный стек остаётся доказательством в CI |
| Влияние на компоненты/контракты | `infra/compose*.yaml`, `Makefile`, `infra/tests`, дашборды Grafana; продуктовый код и контракты не затрагиваются |
| Риски и компромиссы | В dev-профиле нет логов и трейсов (Loki, Tempo) — часть диагностики недоступна; зависимости сервисов (например, экспортёры, зависящие от Loki/Tempo) могут потребовать правок; `check_compose.py` и runtime-тесты должны покрывать оба профиля, иначе dev-профиль деградирует незаметно |
| Затронутые тесты | `check_compose.py`, `infra/tests` (оба профиля), runtime-набор на полном профиле; проверка, что dev-профиль поднимается и `/ready` и дашборд работоспособности отвечают |


## ADR-117 — Git-ветка `dev` для экспериментов: создана от `main`, не часть потока этапов; в `main` — только через PR

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (решение); Implementation Lead (фиксация) |
| Проблема и контекст | Поток работы: короткие ветки под этап (`feat/*`, `ci/*`, `docs/*`) → PR в `main` с зелёным Linux CI. Нужно место для экспериментов, которые не должны попасть в основной поток (например, SLICE-01, пробы библиотек, спайки). Владелец: «пусть будет на случай; или явно пометим, когда создадим для экспериментов». |
| Связанные требования | CLAUDE.md §5.1 (инкрементальная разработка), git-workflow (commit/push только по явной просьбе) |
| Документы и разделы | `.claude/rules/ecc-precedence.md` (commit и push только по просьбе); `.github/workflows/ci.yml` (`on: [push, pull_request]`) |
| Альтернативы | Не создавать, заводить эксперимент-ветки по необходимости (допустимо, но менее заметно); `dev` как интеграционная ветка перед `main` (отклонено: добавляет второй поток слияний и задваивает CI-доказательства) |
| Решение | Ветка `dev` создана локально от `origin/main` 2026-11-14 **без публикации**. Назначение — только эксперименты и спайки. Правила: (1) этапы и мини-этапы по-прежнему идут короткими ветками в `main` через PR; `dev` не промежуточная ветка релиза и не заменяет PR; (2) из `dev` в `main` ничего не вливается напрямую: нужное переносится отдельной веткой/PR с зелёным CI и отчётом; (3) `dev` периодически обновляется из `main` (merge или пересоздание по решению владельца), расхождение допустимо; (4) публикация (push) ветки и первое использование — по явной просьбе владельца, при этом в журнал/handoff вносится отметка «создана для эксперимента X»; (5) результаты эксперимента, нужные проекту, фиксируются в документах (handoff, ADR), а не остаются только в `dev`. |
| Обоснование | Эксперименты не засоряют `main` и поток этапов, но остаются видимыми и управляемыми |
| Влияние на компоненты/контракты | Нет; на пуше в `dev` сработает CI (`on: push`), стоит учитывать длительность прогона до завершения CI-01 |
| Риски и компромиссы | Ветка может устареть и накопить расхождение с `main`; код из эксперимента не получает независимого review, пока не перенесён отдельным PR; защита ветки `main` не настроена (ADR-112), поэтому правило «только через PR» держится на дисциплине |
| Затронутые тесты | Нет |


## ADR-118 — CI-01 шаг 4: фикстура `migrated` клонирует БД, мигрированную один раз за сессию (CREATE DATABASE … TEMPLATE) вместо `alembic upgrade head` на каждый тест

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Implementation Lead |
| Проблема и контекст | Профиль CI-01 (шаг 0, два независимых прогона): `alembic upgrade head` на каждый тест — 73% времени DB-тестов (0,90–0,94 с на тест, 17 ревизий и растёт), сброс БД — ещё 11%, сами проверки — 8–14%. |
| Связанные требования | CLAUDE.md §7; database-and-migrations.md (CI acceptance gates: upgrade from empty, upgrade from previous revision, RLS coverage, grants audit, tenant isolation); ADR-003 |
| Документы и разделы | `backend/tests/integration/postgres/conftest.py`, `test_migrated_template.py`, `snapshot.py`; `infra/config/postgres/provision_roles.sql` |
| Альтернативы | SQL-снимок вместо миграции (отклонено: подмена реальных миграций); держать БД между тестами и откатывать транзакцией (отклонено: тесты проверяют DDL, роли, параллельные транзакции и ломают изоляцию); `pg_dump`/restore на каждый тест (медленнее клонирования); не трогать (отклонено) |
| Решение | Сессионная фикстура `migrated_template`: настоящий `alembic upgrade head` из пустой БД от `ai_res_migrator`, затем БД переименовывается в `ai_res_db_template` (`IS_TEMPLATE true`, `ALLOW_CONNECTIONS false`). Фикстура `migrated` на каждый тест делает `DROP DATABASE ai_res_db WITH (FORCE)`, `CREATE DATABASE … TEMPLATE …` и повторно применяет идемпотентный `provision_roles.sql` (шаблон не копирует ACL базы и настройки ролей). Фикстуры `empty_db`, `upgrade`, `migrate_env` и тесты самих миграций не изменены и по-прежнему идут с пустой БД. Контроль эквивалентности: `test_migrated_template.py` — снимок клона (pg_dump схемы, права, членства, настройки ролей, ACL базы) и числа строк всех таблиц равны свежей миграции; тест чувствительности (клон без `provision()` отличается); каждый клон чист; шаблон закрыт. Существующие тесты на `migrated` (drift против закоммиченного снимка, grants, RLS, tenant) теперь выполняются на клоне. |
| Обоснование | Реальная миграция выполняется, но один раз; клон эквивалентен и проверяется |
| Влияние на компоненты/контракты | Только тестовая инфраструктура; продуктовый код, миграции и контракты не затронуты |
| Риски и компромиссы | Ложный зелёный при расхождении клона и свежей миграции — закрыто тестом эквивалентности и обязательным слепым review (database-reviewer, silent-failure-hunter); если миграции начнут менять уровень базы вне `provision_roles.sql` (ALTER DATABASE и т. п.), клон их потеряет — тест эквивалентности это поймает (сейчас в миграциях таких команд нет); ошибка миграции теперь проявляется один раз на сессию (падает сессионная фикстура, все зависимые тесты); расширения/статистика PostgreSQL между клонами не проверялись; мигрируемая БД проверяется один раз, а не на каждый тест (проверка миграций сама по себе осталась в тестах `empty_db`/`upgrade`) |
| Затронутые тесты | `tests/integration/postgres/*` (все на `migrated`), новый `test_migrated_template.py` |


## ADR-119 — CI-01 шаги 3 и 6: `ci.yml` пропускается для изменений только в `docs/implementation/**`; быстрый локальный путь `make pre-push-fast`; xdist отложен

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-14 |
| Ответственный | Владелец проекта (указание «сделать как можно проще»); Implementation Lead (фиксация) |
| Проблема и контекст | Коммиты вида «docs: close S15 as VERIFIED» запускали полный CI (≈ 25 мин). Проверки контрактов зеркалят `docs/architecture` с проверкой SHA-256, один backend-тест читает `docs/architecture`; `scan_secrets.py` сканирует весь репозиторий. После шага 4 весь backend-набор занимает ≈ 275 с. |
| Связанные требования | CLAUDE.md §7; ADR-112 (принцип: доказательства не ослабляются) |
| Документы и разделы | `.github/workflows/ci.yml`, `Makefile`, `infra/scripts/scan_secrets.py`, `contracts/mirror-map.json` |
| Альтернативы | `paths-ignore` на весь `docs/**` (отвергнуто: сломало бы зеркальные проверки контрактов и тест state machine); фильтр на уровне джобов через сторонний action или shell-джоб `changes` (сложнее, отложено); оставить как есть; `pytest-xdist` сразу (отложено: после шага 4 выигрыш неочевиден, нужно сначала чинить G-153/G-154) |
| Решение | (1) В `ci.yml` `paths-ignore: ["docs/implementation/**"]` для push и pull_request: workflow пропускается, только если ВСЕ изменённые файлы лежат там. `docs/architecture`, `contracts/`, `.claude/` и любой код запускают его как раньше; `contracts.yml` не менялся. (2) Цель `make pre-push-fast` = `backend-check` + `backend-test-unit` (≈ 8 с), явно не доказательство VERIFIED. (3) `pytest-xdist` (шаг 5) отложен: делается, только если после замера на CI он даст заметный выигрыш; тогда обязательны G-153 и G-154. |
| Обоснование | Простое и безопасное: не требует сторонних actions; документы с нормативной силой и контракты проверяются по-прежнему |
| Влияние на компоненты/контракты | `ci.yml`, `Makefile`, `tooling/README.md`; код и контракты не затронуты |
| Риски и компромиссы | Скан секретов по `docs/implementation/**` откладывается до следующего пуша с другими файлами (или `make infra-scan-secrets`/`pre-pr` локально); если на `main` включат обязательные проверки, документационные PR останутся с «ожидающим» статусом — тогда перейти на джоб `changes`; `pre-push-fast` не заменяет интеграционные тесты с PostgreSQL |
| Затронутые тесты | `actionlint` (pinned) проходит; `make pre-push-fast` — 455 passed за 5,9 с; проверка поведения фильтра путей возможна только на GitHub (после пуша) |


## ADR-120 — ARCH-01: точный состав слоёв и независимых доменных модулей; exhaustive-классификация

| Поле | Значение |
|---|---|
| Статус | ACCEPTED |
| Дата | 2026-11-17 |
| Ответственный | Implementation Lead (уточнение в пределах ADR-114) |
| Проблема и контекст | На базе `4bdd904` существуют 14 дочерних модулей `ai_res.modules`, а не 15 из предварительного ADR-114. Граф имеет 17 межмодульных import edges, 9 направлений, циклов нет; разрешённый `sources → operations` должен сохраниться. Новые модули не должны оставаться вне gate. |
| Связанные требования | ADR-114; Spec v1.22 §3; Domain Model v1.9 §3 и application service interfaces/domain events; architecture-constraints.md |
| Документы и разделы | `backend/pyproject.toml`; `backend/tests/architecture/test_domain_import_rules.py`; промпт ARCH-01 |
| Альтернативы | Один `layers` с независимыми siblings (`\|`) — не выбран: вводит независимость shared-слоёв, которой ADR-114 не требовал; неполный список без exhaustive — новые модули могли бы остаться без классификации; изменение продуктового кода — не требуется |
| Решение | `layers` сверху вниз: (1) `epics`, `model_registry`, `projects`, `readiness`, `readmodel`, `requirements`, `sources`, `tasks`, `worker_runs`; (2) `idempotency`, `iam`, `operations`; (3) `events`, `audit`. Внутри групп используется `:`; отдельный `independence` запрещает все прямые и непрямые зависимости между девятью верхними модулями. `containers = ["ai_res.modules"]`, `exhaustive = true`: любой незаявленный непосредственный потомок блокирует lint. Тест сверяет полное покрытие верхнего слоя списком independence. Новых ignore/exhaustive_ignores нет. |
| Обоснование | Фиксирует текущую форму без runtime-изменений и без дополнительных ограничений shared-слоёв. Точное поведение проверено по установленным import-linter 2.16 / grimp 3.19 (из существующего lock) и синтетическими behavioral tests с production-опциями. Справка: [layers](https://import-linter.readthedocs.io/en/v2.9/contract_types/layers/); установленный исходник — `importlinter/contracts/layers.py`, `independence.py`. |
| Влияние на компоненты/контракты | Только dev-time import gate и architecture tests; прежние 12 контрактов сохраняются. API, events, ORM, миграции, зависимости, CI и runtime topology не меняются. |
| Риски и компромиссы | Не контролирует динамические импорты, общие таблицы, event semantics или runtime authorization. Будущие модули требуют классификации; список равноправных модулей расширяется одновременно с верхним слоем. Shared-слои внутри себя не объявляются независимыми. |
| Затронутые тесты | Реальный project lint; synthetic разрешённый граф, обратные импорты через обе границы, peer-импорты в обоих направлениях, непрямые нарушения, новый незаявленный модуль и полнота peer-покрытия; `make backend-check`, `make pre-push-fast`, `make pre-pr`, Linux CI. |

## ADR-121 — DEP-01: управляемые Renovate PR и offline pinned acceptance

| Поле | Значение |
|---|---|
| Статус | ACCEPTED (технические параметры WORKING в пределах ADR-113) |
| Дата | 2026-11-17 |
| Ответственный | Implementation Lead; установку GitHub App отдельно поручил владелец в той же сессии |
| Проблема и контекст | Нужны проверяемая политика обновлений и синхронизация нестандартных pins, не обновление самих зависимостей. CI-01 и ARCH-01 DONE. TAG/COMMIT MinIO связаны ещё с тремя own-image references; shell images и uv values не полностью покрываются native managers. |
| Связанные требования | ADR-113; DOC-015 v1.7 §12–14; G-24/G-31; AGENTS §7/10 |
| Документы и разделы | `renovate.json`, `infra/scripts/check_renovate.sh`, `infra/tests/renovate/check.mjs`, Makefile, CI |
| Альтернативы | Только JSON Schema — не проверяет extraction/replacement; unpinned npx — нет фиксированной версии/транзитивного состава; mount checkout/token в validator — не требуется. Обновлять SOPS/age URL без checksum — отвергнуто. Self-hosted write bot вместо GitHub App не вводится. |
| Решение — поток | WORKING: понедельник 00:00–06:00 Europe/Moscow (`* 0-5 * * 1`), 14 days, timestamp-required + strict internal checks; максимум 3 обычных открытых PR, 2 новых в час. Security vulnerabilityAlerts обходят schedule/age и обычные limits по правилам Renovate, не группируются с обычными обновлениями; automerge/platformAutomerge выключены. Major/stateful labels сохранены; будущие dependency PR сливает человек. |
| Решение — охват | Native docker-compose/dockerfile/Actions/npm/pep621/nvm; uv.lock обслуживает pep621. Custom RE2: обе формы uv version, shell SYFT/TRIVY/validator image pins, MinIO source TAG+COMMIT одним match, все MinIO/Caddy own-image labels. Native remote lookup `ai-res/*` выключен. Одинаковые upstream package names и groups связывают MinIO source/image refs; CI проверяет их согласованность. |
| Решение — MinIO ordering | Regex numeric year/month/day/hour/minute + числовой prerelease comparator для секунд, ignoreUnstable=false только для двух полных RELEASE timestamp tags. Это техническое представление метки времени, не разрешение произвольных prerelease: regex ограничивает допустимую форму. Acceptance проверяет хронологию до секунды, включая границы суток/месяца/года. |
| Решение — validator | Официальный GHCR Renovate 44.249.0, index digest `sha256:595b3b1bd60514d1943d84a60c0ec57bbb2663ce1b5a981dccfe206283ca386c` (amd64+arm64). Strict `--no-global` validator и реальные RE2/extraction/package rules/update API выполняются offline в read-only container без capabilities, без new privileges и без токенов. Монтируются только перечисленные config inputs; все replacements пишутся в tmpfs. API/Node зафиксированы образом; зависимости проекта не меняются. |
| Обоснование | Проверяется фактическое поведение, включая связанные pins и повреждённый commit, без доступа валидатора к `.git`/secrets/socket. Один target `make renovate-check` включён в pre-pr и infra-static CI. Registry digest gate расширен на shell tool images, в том числе validator. |
| Ограничения | SOPS/age URL+checksum и MinIO embedded Go security overrides остаются контролируемыми ручными обновлениями. Timestamp-required может удерживать обновления registries без release timestamp (в частности GHCR tool image); не ослабляется молча. Vulnerability alerts требуют GitHub dependency graph/Dependabot alerts и разрешений App; произвольные Docker/source CVE ими не покрываются. G-24 не закрывается настройкой. |
| Установка | Последующее явное поручение владельца разрешает агенту установить App только на AI-RES после готового конфига; прежний выбор исполнителя ADR-113 уточнён, automerge не разрешён. Текущий `gh api user/installations` — HTTP 403 (не App user token); доступного аутентифицированного браузерного инструмента нет. Это ограничение фактического механизма, не отсутствие разрешения; config evidence не считается App installation evidence. |
| Влияние | Dev-time конфигурация обновлений и её CI; runtime topology/API/DB/contracts/canonical не меняются. Новые внешние сервисы кроме явно порученного Renovate App не подключаются. |
| Тесты | Strict validator, 10 acceptance cases / 18 production extracted deps (включая HADOLINT/actionlint), pre-push-fast, pre-pr, дополнительные Linux gates; independent code/security review. |
| Источники | [Config validation](https://docs.renovatebot.com/config-validation/), [regex manager](https://docs.renovatebot.com/modules/manager/regex/), [configuration](https://docs.renovatebot.com/configuration-options/), [minimum age](https://docs.renovatebot.com/key-concepts/minimum-release-age/), [App installation](https://docs.renovatebot.com/getting-started/installing-onboarding/). Семантика проверена по исходникам внутри pinned image. |

## ADR-122 — S16: отключённая интеграция Bifrost и контролируемый egress

| Поле | Значение |
|---|---|
| Статус | ACCEPTED — технический срез в разрешённом S16; не approval модели/Bifrost |
| Дата | 2026-11-17 |
| Ответственный | Implementation Lead |
| Проблема / контекст | Нужно реализовать независимую часть S16 при нерешённом immutable pinning. Bifrost требует служебное хранилище для auth и по умолчанию получает каталоги извне; одного членства в открытой egress-сети недостаточно для allowlist |
| Требования / источники | DOC-076 §2–7; DOC-075 §3; Security v1.2 §6/9; Secrets v1.1 §2–4; Infrastructure v1.7 §8/9; существующие ADR-031/108/109/110; NCP-16 остаётся PROPOSED |
| Решение — транспорт | Реальный native HTTP/SSE transport за ProviderTransport, httpx из существующего lock; строгие identity/usage/finish/schema/tool проверки, bounded payloads и очистка соединений. Явные evidence bindings поступают только от доверенной composition, встроенных нет. Известные rolling DeepSeek aliases отклоняются до HTTP; fingerprint и datasheet metadata не являются pinning. Factory остаётся unconfigured |
| Решение — топология | Opt-in compose.llm-poc.yaml/profile llm-poc: bifrost-poc только llm_poc+llm_upstream (internal); узкий llm-gateway relay только llm_upstream+egress. Runtime/app/data/ingress/admin к ним не подключены, host ports отсутствуют. Membership/секреты/opt-in пара проверяются checker. `make up` сохраняет обычный стек; полный pre-pr/CI дополнительно проверяет candidate |
| Решение — relay | Только fixed api.deepseek.com:443 и POST /chat/completions, отдельная service auth, text-only Flash и пределы WORKING. DNS всех адресов должен быть public, connect к выбранному numeric IP с исходными Host/SNI и TLS verify; нет второго DNS, redirects или ambient proxy. Provider key заменяется только в relay. CLI требует отдельный явный live flag и ключ; поставляемый overlay не монтирует provider key и остаётся disabled |
| Решение — служебное хранилище | Bifrost v2.5.1 требует config_store для file-seeded auth: SQLite /app/data/config.db находится только на tmpfs. Это внутренняя временная конфигурация стороннего gateway, не новая доменная БД и не источник Model Registry/domain state. Потеря при restart ожидаема; immutable source — проверенные config files + Compose secrets. Logs/content stores выключены |
| Решение — bootstrap / каталоги | Закреплённый maximhq/bifrost:v2.5.1 с index sha256:5ec9873acaf1687556b6e4dd854b92b539d9debf87a5a683b66338648b84d3c8 (amd64/arm64); исходный release SHA 7cb75fb2f8276ca48d0792c857fecb67b8879e2f. Pricing/model parameters/MCP catalog читаются из readonly local files, discovery выключен. Peak-тарифы — metadata оператора, не billing/evaluation/approval и не замена бюджетному ledger |
| Решение — credentials | Только 3 новых случайных dev credentials через существующий SOPS/age init без ротации прежних: Bifrost admin, scoped VK, relay auth. Shell renderer проверяет hex64 и пишет config mode0600 на tmpfs без env/argv/вывода значений. Реальный provider key не генерируется; у Runtime его нет |
| Решение — неизвестный расход | Bifrost transport помечает post-dispatch errors possibly_billed, opt-in conservative_usage_on_error сохраняет весь резерв при timeout/cancel/невалидном ответе/обрыве до usage. Preflight без dispatch не списывается. Старый deterministic double не меняет семантику. Резерв основан на текущей оценке tokens; durable ledger и абсолютный provider billing cap этим не доказаны |
| Альтернативы | Прямой egress у Bifrost — не ограничивает назначения; file-only auth — реальный startup показал неподдерживаемость; внешний bootstrap pricing — нарушает deny-by-default; env/argv для секретов — отвергнуты; объявить alias immutable — запрещено текущим baseline; менять gateway продукт до PoC оснований нет |
| Проверки | HTTP/SSE/SSRF/parser/cancellation и budget negative tests; renderer/policy tests; реальный pinned container: admin/VK, Pro denied, disabled relay, отсутствие direct egress/ports и content/credentials в logs/env. Full pre-pr и Linux CI, independent reciprocal code/Python/test + отдельный security/failure review |
| Совместимость / риски | Публичные DTO/контракты/миграции не меняются, новых Python dependencies нет. Лимиты bytes/concurrency/timeouts — WORKING dev defaults. TLS/service placement настоящего product path, provider compatibility/pinning/approval и durable budget остаются условиями будущего включения |
| Следствие | Независимая часть интеграции реализуема и проверяема без платных вызовов. Первоначальное условие полного DONE впоследствии уточнено прямым решением владельца в ADR-123: технический milestone закрыт, реальные provider/security/profile gates сохранены |
| Evidence | S16 report, S16_MODEL_PINNING_POC, S16_IMPLEMENTATION_REVIEWS; реальные команды/counts/SHA фиксируются отдельно |

## ADR-123 — S16: закрытие технического milestone по решению владельца

| Поле | Значение |
|---|---|
| Статус | ACCEPTED — прямое решение владельца, 2026-11-17 |
| Ответственный | Владелец проекта; Implementation Lead документирует решение |
| Проблема / контекст | Технический gateway срез доставлен PR #28, evidence PR #29. Владелец поручил закрыть этап, считая основным результатом механизм взаимодействия LLM Gateway с будущими разными провайдерами. Первоначальный S16 одновременно включал foundation и приёмку первого real-provider profile |
| Требования / источники | Последнее прямое поручение владельца; AGENTS §1/§8/§10; ADR-031/032/111/122; DOC-076 §2–7 и NCP-16 сохраняются |
| Решение | S16 DONE по прямому решению владельца в уточнённом техническом scope: существующий provider-neutral port/registry + новый HTTP/SSE Bifrost transport, guarded relay, opt-in isolated candidate, failure/budget semantics и проверки. Техническое evidence TESTED local+Linux+post-merge; real DeepSeek path IMPLEMENTATION NOT VERIFIED. Это точечное owner-уточнение milestone/DoD ADR-032, не новый общий способ обходить gates |
| Отложенная исходная приёмка | Immutable identity/pinning; защищённое подключение ключа; реальная compatibility/usage/billing; audited approval path и словари профиля; применимые rate limits/observability; Bifrost ACCEPT/REJECT и human approval профиля. Не считать эти пункты PASS по факту DONE технического S16 |
| Сохраняемые границы | Factory unconfigured, bindings пусты, aliases отклоняются; supplied relay disabled без provider key/live flag. NCP-16 PROPOSED; никакого автоматического APPROVED, расширения egress/данных/бюджета, принятия rolling alias или production-like deployment. Ключ полезен для реальных технических тестов, но сам по себе не доказывает pinning |
| Следующая работа | Не переоткрывать S16 только из-за отложенной приёмки. Следующий инкремент — по новой команде/существующему ROADMAP; очередь ADR-115 не меняется. SLICE-01/вызовы продукта требуют реального допущенного профиля и своих бюджетных/прочих условий, DONE S16 их не подменяет |
| Альтернативы | Держать весь milestone IN_PROGRESS до неизвестного provider snapshot — отвергнуто решением владельца; объявить весь исходный live-provider DoD VERIFIED — не соответствует evidence; молча принять NCP-16B — не разрешено |
| Влияние / совместимость | Только implementation docs/status/traceability. Canonical/Registry/contracts, API/events, dependencies, code/config, миграции и данные не меняются |
| Риски / ограничения | DONE управленческого milestone могут ошибочно прочитать как включённую модель или поддержку всех провайдеров. Поэтому live-provider admission и coverage остаются PARTIAL/NOT VERIFIED во всех entrypoints; общие product/release требования не снимаются |
| Проверки / evidence | Код153e3bb, merge091b976: полный local pre-pr и отдельные Linux push/PR/post-merge checks PASS, report содержит counts/links. Docs-only owner closeout: prompts/links/secrets/diff, независимое read-only review границ приёмки и contracts CI точного SHA; runtime повторно не запускается при неизменном code/config |

## ADR-124 — Группы разработки с сохранением градации этапов

| Поле | Значение |
|---|---|
| Статус / дата | ACCEPTED, 2026-11-17; порядок per-stage приёмки/доставки SUPERSEDED ADR127 |
| Ответственный | Владелец проекта принимает подход; Implementation Lead определяет карту в рамках поручения и документирует |
| Проблема / контекст | Впереди S17–S39; отдельное поручение на каждый Sxx создаёт накладные расходы. Первоначальная идея нескольких терминалов уточнена владельцем: запускать реализацию групп, сохраняя градацию этапов |
| Основание / источники | Прямое поручение «задокументируй данный подход, будем работать с ним и далее» и уточнение о сохранении этапов; CHARTER §1/§5; ADR-010/022/032/115/123; AGENTS §10/§11 |
| Альтернативы | Оставить только поручения на один Sxx; заменить этапы крупными неделимыми работами; добавить группы над существующими этапами. Принят третий вариант: уменьшает ручные запуски и сохраняет traceability/gates |
| Решение | G01–G08 по DEVELOPMENT_GROUPS.md покрывают S17–S39 без повторов; S00–S16 и мини-этапы сохраняются. Явная команда на Gxx разрешает полный цикл перечисленных этапов и переходы внутри группы после завершения текущего, доставки и DONE точных зависимостей. При блокере или DONE группы — сохранить контекст и остановиться. Команда «следующий пункт» остаётся одним инкрементом |
| Отношение к ADR-010 | Уточняет только организационный режим «по одному» в ROADMAP §5 при явном групповом поручении. Не заменяет DAG/содержание/нумерацию S00–S39; зависимости, промпты и DoD ADR-010/032 сохраняются. Перегенерация этапов не требуется, индекс дополнен ссылкой на группы |
| Параллельное выполнение | Только по поручению на несколько названных групп; отдельные worktrees, координатор общих файлов/ADR/миграций/merge. Текущие Compose project/subnet/port/image tags общие: runtime последовательно и с проверкой совместимости данных. Независимые полные стеки требуют отдельной подготовки tooling |
| Совместимость / ограничения | Реализация конкретных групп сейчас не запускается. SLICE-01 перед S17, допуск профиля, owner/security approvals, budgets/egress и обязательные проверки сохраняются. Canonical/Registry/contracts/API/DB не меняются |
| Риски | Ожидание внешних этапов внутри группы; конфликт общих файлов/ресурсов; перенос старого evidence на новый SHA; ошибочная интерпретация группы как разрешения на все группы. Меры — паспорт, точные зависимости/gates, координатор, остановка на границе scope |
| Проверки / evidence | Карта и правила: DEVELOPMENT_GROUPS.md; шаблон: tooling/GROUP_WORK_TEMPLATE.md. Детерминированная сверка покрытия/ссылок/prompts/secrets/diff и отдельное read-only review; результаты фиксируются в карте после выполнения. Runtime не меняется, новые runtime/API/migration/security suites неприменимы |


## ADR-125 — S19: immutable manifest и внутренний Context Builder

**ACCEPTED, 2026-11-17, Implementation Lead.** Полные контекст, требования/источники, альтернативы, решение, обоснование, совместимость, риски и тесты — [ADR-125](decisions/ADR-125-context-manifest.md). Manifest schema1.0 / explicit-refs-v1 из точных Requirement/Source/Artifact refs, server metadata, canonical SHA256; read Policy checks не выдают новое право на domain action. Module-owned metadata readers через typed ports; separate UoW, audit/idempotency и current ACL на retrieve/replay. Nullable builder_manifest и creation_transaction_id xid8 — expand0018 без backfill/rewrite legacy; server stamp поддерживает savepoint. Не вводит endpoint/event, model call или active rule. Future calling command обязана отдельно авторизовать свой action; S19 не соединён с production transport/Runtime. Исторические revisions и canonical не меняются. S19 VERIFIED/DONE: source PR31/merge99e5ec1, полный local pre-pr и exact-head/post-merge Linux CI PASS; подробные counts/links — S19 report.


## ADR-126: Rules language, lifecycle и deterministic evidence

| Поле | Значение |
|---|---|
| Дата / статус / ответственный | 2026-11-17 / ACCEPTED / Implementation Lead |
| Контекст / требования | S18, RULE-MVP01..14, ADR018, canonical Concept§15, MVP Addenda0.7/0.8 |
| Решение / альтернативы / обоснование / риски / тесты | [Полный ADR126](decisions/ADR-126-rules-language-and-lifecycle.md): bounded typed AST вместо eval; no SYSTEM override; separate human approval/publication; finite exact waiver; trusted context-metadata facts, immutable full snapshots/replay; Policy independent defaultdeny, owner separation unconfigured→deny; PostgreSQL RLS/CAS/audit; production binding G158 |


## ADR-127 — Общая реализация, отладка и доставка группы

| Поле | Значение |
|---|---|
| Статус / дата / ответственный | ACCEPTED / 2026-11-17 / прямое решение владельца, документирует Implementation Lead |
| Контекст / основание | В ходе G01 владелец поручил записать: не повторять проверки каждого этапа многоэтапной группы, сначала реализовать задачу, затем отлаживать все этапы совместно |
| Решение / альтернативы / покрытие / риски | [Полный ADR127](decisions/ADR-127-group-implementation-and-verification.md). Вместо обязательного полного цикла/PR каждого Sxx — общая реализация состава, отладка/review/gates и один PR, с per-stage traceability и точным final SHA. Внешние DONE и product gates сохраняются |
| Совместимость | Уточняет организационные барьеры ADR010/124 и применение ADR032; не меняет DAG/scope/DoD/canonical/permissions. S19 не переоткрывается. Одиночный режим §10 прежний |

## ADR-128 — DeepSeek Flash: ограниченное исключение наблюдаемой identity

**ACCEPTED, 2026-11-17, прямое подтверждение владельца.** Полные основания, scope, альтернативы, гарантии, риски, совместимость и проверки — [ADR-128](decisions/ADR-128-flash-observed-identity-exception.md). Нормативная развилка NCP-16 закрыта вариантом B; DOC-075/076/078 v1.1, Registry v4.1 редакция NCP-16, manifest v1.3. Только документы, без runtime/профиля/Bifrost approval, расходов или запуска SLICE/G02.

## ADR-129 — OD-19: runtime transport и backend-owned authority

**ACCEPTED, 2026-11-17, Implementation Lead по прямому делегированию владельца.** [Полный ADR-129](decisions/ADR-129-runtime-transport-and-authority.md): существующие один Temporal/две очереди/activity-only Worker; mTLS/custom native authorization+durable task issuance receipts вместо token wire modification; Platform API privateTLS/Ed25519 versioned request binding, replay receipts и server-owned execution assignment, least-privilege DB/RLS/audit. Только решение+план, без runtime/secret/DB/API changes. Custom extension/receipt integration требует реального protocolPoC, security/general/database review и gates; G104/106/111 не закрыты, G107 отдельно обязателен до первого producer.

## ADR-130 — Flash observation contract до product admission

**ACCEPTED технически, исходный checkpoint0.1 2026-11-17.** [Полный ADR-130](decisions/ADR-130-flash-observation-contract.md): отдельные observed provider facts и managed versions, строгий внутренний контракт/validator/exact comparison без подключения к product transport/factory. Последующее делегирование ADR131 закрывает выбор состава и вводит active0.2; точные live values/evidence/Bifrost/profile ещё не утверждены. Expected record не grant/approval. G156 остаётся OPEN до durable block/audit/generation, live evidence и owner approvals. [План и бюджет](groups/G02_FLASH_ADMISSION.md), [паспорт G02](groups/G02_WORK.md).

## ADR-131 — Flash: обязательный fingerprint ожидаемой identity

**ACCEPTED, 2026-11-17, Implementation Lead по прямому делегированию владельца «прими решение ... на основе ... агента и его концепции ... реализуй».** [ADR131](decisions/ADR-131-flash-required-fingerprint.md): fingerprint VALUE обязателен для Flash expectation, отсутствие/null допустимы только как candidate facts. Выбор состава metadata закрыт; точные live values/evidence/Bifrost/profile не утверждены. Новый WORKING internal contract0.2; историческая schema0.1 не изменена, активный parser её отвергает. Никакого product wiring/DB/secret/model call. Уточняет ADR130 в части состава и версии; durable G156/SLICE01/ADR129/G107 сохраняются.

## ADR-132 — Durable model admission до product wiring

**ACCEPTED technical scope, 2026-11-17.** [ADR132](decisions/ADR-132-model-admission-persistence.md): immutable admission generations, control state, profile-wide durable call receipts и append-only technical security audit в ai_res_db. Begin коммитит pending до внешнего I/O; audit/finalize failure сохраняет barrier после рестарта. Forward0021 требует новую generation при owner unblock;0022 исправляет session-dependent CHECK без расширения runtime grants. Targeted PG32passed и два independent APPROVE не являются real-provider/human approval. Новая граница владельца: G02/S17/S20/S21 не стартуют без нового согласия после завершения подготовки.

## ADR-133 — Durable ledger технического допуска Flash

**ACCEPTED technical scope,2026-11-17; ledger локально TESTED, полная подготовка IN_PROGRESS.** [ADR133](decisions/ADR-133-flash-paid-ledger.md): один originalauthorization scope/общий10USD envelope,≤8attempts, immutable plan/tariff/body binding, durable reserve/onceclaim, full UNKNOWN hold и metadata audit. Runtime не создаёт новый кошелёк/не снимаетblock; future sole-egress enforcement обязателен до livecalls. Не меняет product BudgetLedgerPort, не включает candidate runner/ключ/model approval/G02.

## ADR-134 — Candidate egress с backend onceclaim

**ACCEPTED technical scope,2026-11-17; implementation IN_PROGRESS.** [ADR134](decisions/ADR-134-candidate-egress-claim.md): только для разрешённого candidate PoC выбран narrow private-TLS LLM_GATEWAY→API claim непосредственно из relay, exact canonical post-Bifrost bodyhash и server-owned reserved case, onceclaim/audit before send и conservative settlement. Новая crypto wire не вводится, product Runtime ADR129/G107 не закрываются. No real accounts/keys/calls/approvals/G02 start.

## ADR-135 — Candidate Bifrost: исправление SSE fingerprint

**ACCEPTED technical local-PoC scope,2026-11-18; SDK/build/fake-upstream locally TESTED, full G156 NOT VERIFIED.** [ADR135](decisions/ADR-135-bifrost-candidate-fingerprint-patch.md): узкая patch pinned Bifrost2.5.1/source commit с request-local tri-state каждого raw frame и сохранением фактического fingerprint terminal chunk, fail-closed drift до suppression. Отдельные pinned build/provenance/Go+security review/actual patched-image tests; original official-image negative сохраняется. Не меняет strict adapter/metadata/product factory/main stack/approvals/бюджет и не начинает G02.

## ADR-136 — Candidate development host и fresh tariff gate

**ACCEPTED technical scope,2026-11-18; локально TESTED, fullG156 NOT VERIFIED.** [ADR136](decisions/ADR-136-candidate-development-host.md): protected fixed-account manifest, actual source/config/image/launch-runtime bindings, fresh fixed official document observer безTTL, final local recheck, guarded claim/settlement separation и resource-safe explicit local/test contexts. Default env listener accounting-only. Реальные accounts/tariffs/keys/approvals не создаются; mutable rendered/SQLite/admin config и actual topology требуют отдельного evidence доlive. [Отчёт](increments/G02_candidate_development_host_REPORT.md).

### ADR136: native audit и canonical Mounts,2026-11-18

[Уточнение ADR136](decisions/ADR-136-candidate-development-host.md): порядок уникальных Mounts не является runtime config изменением; сортировка перед hashing сохраняет все значения и exact reviewed binding. RED1→host78PASS/fast1390PASS, native6PASS и два independent APPROVE/open0. Admin mutation effective client/SQLite при unchanged rendered file/image/inspect воспроизведена; integrity enforcement OPEN. [Отчёт](increments/G02_bifrost_effective_isolation_REPORT.md). Нормативная архитектура, approvals, queue и G02 NOT_STARTED сохраняются.

## ADR-137 — Candidate configuration integrity

**ACCEPTED technical scope,2026-11-18; локально TESTED, полный G156 NOT VERIFIED.** [Решение](decisions/ADR-137-candidate-configuration-integrity.md): отдельный pinned hardened build, fresh exact bootstrap до LoadConfig, raw-URI outer deny, sticky file/live/full logical SQLite snapshot безexceptions, crypto bootmarker, host0.2namespace/env-ihealth/StartedAtbinding доreserve/claim, settlement отдельно. Source-only reviewers APPROVE/open0, Go/race8+42PASS,vet0,fast1419PASS,newnative12PASS,legacy65PASS(точныеruns в[отчёте](increments/G02_candidate_configuration_integrity_REPORT.md)). Public/contracts/canonical/mainstack/frozen unchanged; realcalls0. По команде владельца после документов остановиться до новой задачи; G02 NOT_STARTED.

## ADR-138 — Admission lifecycle transaction fence

**ACCEPTED technical scope, 2026-11-18; локально TESTED, полный G156 NOT VERIFIED.**
[Решение](decisions/ADR-138-admission-lifecycle-fence.md): per-profile transaction
advisory lock у guard до control/read и новый invoker lifecycle trigger0025;
READ COMMITTED/active exact trigger/origin readiness, без UPDATE grants API.
PG111PASS/fast1419PASS/contracts22PASS, два independent source APPROVE/open0.
Human owner lifecycle/product wiring/dispatch revalidation и финальные gates ещё
нужны. [Отчёт](increments/G02_admission_lifecycle_fence_REPORT.md). G02 NOT_STARTED.

## ADR-139 — Authenticated owner identity-review material

[Решение](decisions/ADR-139-authenticated-owner-review.md): exact provisioned human/profile
+ live session/MFA/Policy и actual observation/expectation/full profile/state hashes,
повторное сравнение после ожиданий. Defaults deny; нет approval DML/grants/migrations.
PG42new/187jointPASS, два independent APPROVE/open0;
[отчёт](increments/G02_owner_review_binding_REPORT.md). Lifecycle executor/global
decision audit и observed gateway отдельно OPEN; полный G156 NOT VERIFIED.

## ADR-140 — Isolated human identity operator and final candidate composition

[Решение](decisions/ADR-140-identity-admission-operator.md): dormant EXECUTE-only
operator/empty exact login binding, final live auth/Policy/review, generation or
block + atomic append-only global decision audit. No profile activation. Additive0026;
306jointPGPASS,1434fastPASS,два independent APPROVE, [отчёт](increments/G02_identity_admission_operator_REPORT.md).
Minimal launcher соединяет existing guarded contexts/TLS/CLI,22purePASS/два reviews.
Текущее поручение — закончить весь допуск в MVP, не новый отдельный preparatory stage;
fullpre-pr/LinuxCI/actualsetup/live/human/SLICE пока сохраняют G156 OPEN/G02 NOT_STARTED.

ADR137 runtime correction2026-11-18: unusedworkspace VKcleanup startup и optional
routing persistent registry не запускаются в strictcandidate; основнойstore/auth
сохранён, noSQLiteexceptions. Source diagnosis15minSQL_DRIFT и два independent
APPROVE/open0 — [review](reviews/G02_CONFIGURATION_INTEGRITY_ROUTING_REVIEWS.md).
Realprovider observations/limitations — [evidence](reviews/G02_FLASH_LIVE_EVIDENCE.json).
Это продолжение текущей подготовки, не новыйинкремент или profileapproval.

## ADR-141 — Observed gateway и offline human profile approval

**ACCEPTED technical scope, 2026-11-18.** [Решение](decisions/ADR-141-observed-gateway-profile-approval.md):
explicit governed observed gateway, durable finalize до выдачи результата, bounded
SSE с malformed inconsistency, final caller reauthorization; отдельный owner-only
CLI на существующих правах с real session authentication/Policy, exact evidence,
single-APPROVED fence и atomic profile lifecycle+audit/replay. Новых migrations,
grants, ALLOW, canonical/public contract changes или real approvals нет. Два
independent source APPROVE/open0. Это завершение имеющегося G156 scope, не новый
подготовительный этап. Точные проверки — в существующем G156 отчёте.

## ADR-142 — S17: версии Tool Definition и локальные команды

| Поле | Значение |
|---|---|
| Статус, дата, автор | ACCEPTED, 2026-11-18, Implementation Lead |
| Контекст | DOC-011 §§3–7, 9–10, 13, 16 и addendum, DOC-075 §5, IAM §6, ADR-017 |
| Альтернативы | Mutable registry и общий execute против развёртываемого каталога с точной версией и отдельным локальным transaction executor |
| Решение | Backend каталог с точной версией и Draft 2020-12, провижининг deployment limits, свежий Tool Policy на вызов, PostgreSQL grant/rate accounting, два аудита с общим ID. Для внутренних команд savepoint связывает предусловие, эффект, проверку, output и idempotency receipt. Финальный аудит в той же UoW. Внешние записи исключены. |
| Каталог MVP | S17: metadata read проекта. S20–S21: доменные команды Manager и планирования. S22–S25: запуск через Gate/Temporal, проверка и QA. S27–S29: source read/search и connector read-only. S26/S30/S31: узкие команды кандидатов, traceability и артефактов по собственным lifecycle. S33: evaluation utilities. |
| Совместимость | Новая additive migration 0027, публичная wire surface сохранена. MCP adapter выключен и не подключён к сети. |
| Риски и проверки | Несовпадение scope, expiry, revoke, cross-tenant и отказ аудита. Проверяются конкурентный replay и откат локальной команды с невалидным результатом. Trusted transport и issuance — ADR-129 и S22/S23. |

## ADR-143 — S20: точная привязка запроса ar2

**ACCEPTED для согласованной нормативной области, 2026-11-18.** DOC-084
фиксирует metadata-only запросы Manager к operation control, method/raw path,
body digest, nonce и assignment. Криптографическая доменная сепарация
сохраняет исторический ar1. Вариант дополнять ar1 отвергнут из-за смешения
audience и отсутствия неизменяемой привязки запроса. Изменение зафиксировано
в DOC-068 v1.2 и manifest v1.4 по подтверждению владельца. Кодек и контракт
проверяются отдельно от listener, durable nonce, service-key mapping и
end-to-end исполнения. G-107 остаётся обязательным перед producer.

## ADR-144 — S21: точное утверждение плана и createTask v1.3

| Поле | Значение |
|---|---|
| Статус | ACCEPTED, 2026-11-18, Implementation Lead, shape createTask подтверждён владельцем в NCP-08 |
| Источники | Process v1.9 §6, API Contracts v1.10 §4.4, Public API v1.3, ADR-012/013/038 |
| Решение | PlanVersion immutable snapshot. ETag рабочего overlay вычисляется из versionNumber immutable representation, event row_version используется для внутреннего CAS. Human decision требует UUID, ETag, SHA-256 и dependency-closed set. |
| Альтернативы | Обязательный PlanItem ID в существующем request потребовал бы публичной смены контракта. Определение точного совпадения по v1.3 сохраняет совместимость. |
| Исполнение | PLAN_EXECUTION хранит `plan-approved-items/1` с `requiredPlanItems` как точный список утверждённых ID. Граф упорядочивает зависимости, операция учитывает исходы по всем утверждённым пунктам. |
| Влияние | Additive WORKING read/decision overlay, события AsyncAPI v1.6 и tenant migrations 0036–0037. createTask возвращает 201 при единственном exact match, 409 при отсутствии/неоднозначности. |
| Риски и проверки | Негативные graph, membership, ETag, hash, authorization и active operation cases, replay/cancel и компактная история. Итоговую интеграцию dispatch проверяет G02. |

## ADR-145 — S20: reasoning Manager и состояние вопросов

| Поле | Значение |
|---|---|
| Статус | ACCEPTED, 2026-11-18, Implementation Lead |
| Нормативное основание | Process v1.9 §§4–5, 17, Spec v1.22, ADR-022 и ADR-129 |
| Решение | LangGraph 1.2.22, ephemeral typed graph с двумя узлами generate/validate. Единственный вызов через LLMGatewayPort. Данные сообщения/фрагментов передаются как untrusted user data, только typed draft покидает graph. Внешняя трассировка LangSmith выключена. |
| Состояние вопросов | PostgreSQL append-only journal в контексте Epic, один активный вопрос, ANSWERED/UNKNOWN, отдельный ref исходного сообщения. Восстановление последовательным replay. Event предложенного вопроса уносит ссылки без текста. |
| Альтернативы | Хранение вопросов в Temporal history и tool calls прямо из graph противоречат установленным границам. |
| Совместимость и риски | Durable domain state остаётся в PostgreSQL, история Temporal содержит ссылки и безопасные коды. Ограничение LangGraph checkpoint SDK потребовало uuid-utils 0.19.0 вместо 1.2.0 в lock; locked dependency audit прошёл. Миграции 0034/0037 заменяют два триггера в одной транзакции с сохранением запретов изменения содержимого и удаления. |
| Проверки | Real PG question journal и replay, deterministic LLM negative tests, Temporal replay и проверка исходного исключения с тестовой строкой. Подключение production port и G-107 остаются в scope группы. |

## ADR-146 — S20/S21: защищённые команды назначенного Manager

| Поле | Значение |
|---|---|
| Статус | ACCEPTED, 2026-11-18, точный scope подтверждён владельцем |
| Источники | ADR-129, NCP-14, DOC-068 v1.3, DOC-085 v0.3 |
| Решение | Отдельные ar2 actions по назначению и Run. Чтение возвращает сообщение назначенного запуска и атомарный metadata audit. Сохранение immutable draft и завершение Operation атомарны, терминальный replay сверяет результат. |
| План | Backend берёт точное решение человека и dependency-closed пунктовый набор. Материализация создаёт только PROPOSED Tasks, при commit у каждой есть одобренная связь. PLAN_EXECUTION ждёт выполнения зависимостей. |
| Совместимость | Существующий v0.2 operation control поддерживается. Новый контракт v0.3 versioned. В runtime нет DB credentials или прав human approval. |
| Проверки | PostgreSQL exact assignment/thin role, expiry, same-draft replay, cross-scope, extra forbidden fields, two approved Tasks and no WorkerRun. Temporal Start возвращает исходный Run при повторе. |
| Ограничения | Защищённая native авторизация и full G-107 требуются до начала реального producer. |

## ADR-147 — S21: запуск по зафиксированному событию утверждения плана

| Поле | Значение |
|---|---|
| Статус | ACCEPTED, 2026-11-19, Implementation Lead |
| Источники | Process v1.9 §6, ADR-129/144, AsyncAPI v1.6 `PlanVersionApproved` |
| Решение | Публичная команда возвращает `201` для решения человека и фиксирует `PlanVersionApproved`. Обработчик зафиксированного события в Application Services проверяет точный PlanVersion, автора и хэш. PLAN_EXECUTION, assignment и START Outbox создаются атомарно. Повтор возвращает существующую Operation даже после появления новой версии. |
| Альтернатива | Проверена прямая подготовка запуска в HTTP-команде утверждения. Отклонена по DOC-055 §2.5/2.6 и DOC-006 §8, которые требуют `202` со ссылкой на длительную Operation. |
| Проверки | PostgreSQL и Temporal, точное утверждение, один START Outbox, связь по correlation и causation и повтор события. Подключение защищённого потребителя остаётся в scope S21. |


## ADR-148 — S20: минимальный контекст прежних вопросов Manager

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED 2026-11-19. Владелец согласовал отдельный ответ по NCP-14, Implementation Lead оформил контракт. |
| Источники | DOC-002 §§4–5, DOC-068 v1.4, DOC-086 v0.4, NCP-14, ADR-129/145. |
| Решение | Версия v0.4 отдельным путём подписывает существующее действие `manager.read_input` для точного назначения. Backend определяет Epic, проверяет текущие Policy, ACL и классификацию. В ответ входят до восьми допустимых вопросов, сначала открытый, затем разрешённые по убыванию актуальности. Статусы OPEN, ANSWERED и UNKNOWN раздельны. Текст ответа требует отдельного допуска. |
| Альтернативы | Серверное подавление повторных тем в v0.3 не даёт Manager фактов для выбора зависимого вопроса. Неограниченная история повышает риск раскрытия и расход контекста. |
| Влияние | Старый v0.3 сохранён. Лимит восьми записей является технической границей контракта. Manager передаёт контекст как недоверенные данные в LLMGatewayPort, решение по содержанию остаётся за человеком. Public OpenAPI и Temporal payload не изменены. |
| Проверки и риски | Контрактные тесты запрещают client-selected scope и текст UNKNOWN/OPEN. Runtime тест проверяет вклад контекста в недоверенную часть prompt. Защищённый handler, scoped источник и admission остаются открыты. |

## ADR-149 — S20: корректировка сбоя подтверждённого запуска

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-19, Implementation Lead. |
| Источники | DOC-055 §2.5, DOC-064 TX-09, G-107, ADR-129. |
| Решение | Для назначенной ACCEPTED или QUEUED Operation читается точный сохранённый Run. Наблюдение происходит вне транзакции PostgreSQL. Запись FAILED ещё раз проверяет неизменяемую привязку, отзыв, точную версию Operation и разрешённый тип. Переход, журнал, Outbox и аудит атомарны. |
| Альтернативы | Перенос любого terminal статуса Temporal на Operation не учитывает принятый доменный результат и состояние побочных эффектов. |
| Ограничения | Это часть G-107. После подтверждения старта нужны сверка фактических эффектов и отдельная обработка отмены. Production observer admission и планировщик остаются открыты. |
| Проверки | PostgreSQL runtime role, отзыв или ACK во время RPC, cross-tenant и неверный assignment, идемпотентный повтор. В изоляции подтверждено наблюдение реального TERMINATED Run. |

## ADR-150 — S20: постраничная сверка запусков до ACK

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | DOC-055 §2.5, DOC-064 TX-09, G-107, ADR-129/149. |
| Решение | Backend получает одну доверенную пару organization/project, допустимые типы и размер страницы. Выборка по UUID с продолжением после последнего обработанного ID берёт только ACCEPTED или QUEUED с активной привязкой Run. Каждый кандидат проходит существующую сверку ADR-149 после закрытия транзакции выборки. Новый обход начинается с первого ID и повторно проверяет отложенные случаи. |
| Обоснование и альтернативы | Индексируемый курсор по неизменяемому ключу сохраняет порядок, когда исправленные записи перестают удовлетворять фильтру. OFFSET в такой выборке пропускает записи. Глобальная выборка потребовала бы другой границы доступа. |
| Влияние | Внутренняя команда приложения использует имеющуюся роль Backend с FORCE RLS. Корректирующий переход, событие, Outbox и audit сохраняют общий путь ADR-149. Схема PostgreSQL и контракты API прежней версии. |
| Ограничения | Целевой планировщик отвечает за доверенные scope/allowlist/курсор, верхний предел размера и интервалы. Права production observer, replay Outbox и сверка после ACK входят в оставшийся G-107. |
| Тесты | PostgreSQL: две страницы, ACCEPTED/QUEUED, соседний проект, чужая организация, отозванная или отсутствующая привязка, исключённый тип, недоступность и повтор. Изолированный Temporal: подтверждённый TERMINATED Run, один переход и audit/Outbox. |

## ADR-151 — S20: допуск наблюдателя к Describe до ACK

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129 §§2.1, 3.2 и 4, NCP-14, DOC-068, DOC-064 TX-09, G-107. |
| Решение | В изолированной сборке Temporal отдельный SAN наблюдателя допускается к `DescribeWorkflowExecution` с exact namespace, Workflow ID и Run ID. Temporal frontend отправляет запрос `authorize-reconciliation-describe` к существующей authority с выделенным ar2. Проверка PostgreSQL возвращает boolean для текущей неизъятой привязки MANAGER_MESSAGE в ACCEPTED или QUEUED, очереди и версии 1. Успех записывается в security audit до ответа 204. |
| Обоснование и альтернативы | Проверка перед native RPC сохраняет доказательство фактического Run и ограничивает полномочие одним purpose. Прямое чтение history и namespace-level Temporal grant раскрывают более широкий набор данных. Широкое чтение таблиц не требуется для проверки metadata. |
| Влияние | В WORKING native auth-control overlay добавлены маршрут и подписанное действие. Миграция 0047 добавляет узкую функцию и ход аудита в существующей роли. Публичный контракт, canonical role map и Workflow payload прежней версии. |
| Ошибки и ограничения | Отказ назначения возвращает PermissionDenied. Недоступность authority возвращает безопасный UNAVAILABLE в PoC. Наблюдатель не получает History, Start, Poll, Cancel или DB credentials. Recovery до привязки Run в PoC остаётся отдельным тестовым чтением. Целевые TLS/identity, планировщик и оставшиеся сценарии G-107 требуют своей приёмки. |
| Проверки | Native Temporal/mTLS и PostgreSQL, unbound/foreign/missing Run и после ACK, запрет History, отказ Manager, outage. Проверены новый и прежний migration head, audit grants и drift. |

## ADR-152 — S20: периодическая сверка Manager до ACK в Backend

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | DOC-064 TX-09, ADR-129/149/150/151, G-107. |
| Решение | Backend lifespan запускает планировщик при явной конфигурации `AI_RES_RECONCILIATION_CONFIG_FILE`. В доверенном файле указаны пары organization/project, размеры и интервалы, deadline и файлы отдельной mTLS-идентичности. За проход планировщик обрабатывает одну страницу каждого проекта через ADR-150. |
| Обоснование | Сверка выполняется в Application Services под существующей DB-ролью и FORCE RLS. Одна страница на проект ограничивает время ожидания следующих проектов. Сбой выборки сохраняет UUID-курсор. Тайм-аут при обработке продвигает его после последнего начатого кандидата, отложенные записи проверяются при новом обходе с начала. |
| Альтернативы | Глобальный поиск потребовал бы расширить границу доступа. Durable очередь для курсора добавила бы schema/lifecycle без необходимости: после перезапуска идемпотентная сверка начинает обход с начала. |
| Влияние | Конфигурация относится к композиции Backend. mTLS использует доверенную CA и серверное имя. В typed Describe проверяются exact Run и известный статус. Спаны и счётчики содержат только фиксированные исходы. Применяются существующие транзакции, CAS, аудит и контракты перехода. |
| Ограничения | Заданные в тестах интервалы, размеры и deadline служат только для изолированного стенда. Целевому Compose нужны native authorizer и observer identity. При нескольких включённых репликах чтения могут повториться. CAS дубли перехода исключает. |
| Проверки | Retry первоначального подключения, остановка lifespan, независимые курсоры проектов, раздельная обработка сбоя, re-scan, TLS/authorization на native Temporal и терминальная коррекция на PostgreSQL/Temporal. |

## ADR-153 — S20: закреплённая Linux-сборка native Temporal PoC

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129 §§2.1, 5–6, ADR-151/152, G-104/G-107. |
| Решение | Отдельный Dockerfile собирает native PoC из Temporal v1.29.7 по SHA коммита и контрольной сумме архива. Go 1.25.11 закреплён дайджестом. Сборка проверяет go.mod/go.sum и скачанные модули. Исходники расширения добавляются после загрузки модулей. Go tests и компиляция выполняются без сети. |
| Обоснование | Linux-образ позволяет повторить тесты авторизатора с известными входами. Go-файлы собираются в upstream tree отдельно от stock entrypoint. Финальный scratch содержит статический бинарник, UID/GID 1000 и хэши build inputs. |
| Граница | Probe требует IPv4 loopback, активный frontend mTLS и SQLite. Диагностические listeners, TLS host overrides и смешанные datastores отвергаются. Smoke выполняется с `--network none`, read-only контейнером и временным writable каталогом. |
| Влияние и продолжение | Результат предназначен для изолированного PoC. Целевая сборка требует конфигурации PostgreSQL, внутренних Temporal identities, mTLS и отдельного runtime evidence. Аудит и SBOM целевого build остаются обязательными. |

## ADR-154 — S20: проверка native Temporal на PostgreSQL с internode mTLS

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129, ADR-151–153, DOC-064 TX-09, G-104/G-107. |
| Решение | Запускать существующий native authorizer с PostgreSQL и internode mTLS через отдельный Go test binary с build tag `temporal_postgres_probe`. Использовать одноразовый PostgreSQL на loopback, отдельные базы history и visibility, схемы закреплённых исходников Temporal и отдельную internode CA. |
| Обоснование | Тот же Manager Workflow проходит реальные операции native Temporal на PostgreSQL. Internode listener проверяется с доверенным сертификатом, без клиентского сертификата и с клиентским сертификатом от CA фронтенда. Exact Workflow/Run сверяется в visibility. |
| Граница | Test binary привязан к loopback и роли/базам fixture. Обычная сборка PoC по ADR-153 использует SQLite. Для временной БД используется локальное соединение без TLS. Проверка mTLS охватывает gRPC History и Matching. |
| Продолжение | Для целевого стека остаются интеграция сборки и секретов, проверка отдельных identities и остальных сервисов, TLS к PostgreSQL, restart/restore и G-107 recovery. |

## ADR-155 — S20: восстановление Run в тестовом Compose

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129 §6, ADR-153/154, G-104/G-107. |
| Решение | Добавить отдельный тестовый Linux target `postgres-test` и Compose-проект с общей loopback-сетью без портов. PostgreSQL хранит временные данные в tmpfs. Контейнер Temporal запускается read-only с отдельными сертификатами тестового стенда. |
| Проверка | Экспортировать PostgreSQL history и visibility завершённого Manager Run из сквозного теста. Восстановить базы под их fixture-владельцем. Сравнить хэш истории из source RPC с историями из restored RPC до и после рестарта только Temporal. Проверять visibility, запрет History для Manager и internode gRPC mTLS в обеих фазах. |
| Граница | Сценарий синтетический, доступ к History имеет fixture operator. Тестовый Compose держит сеть на loopback и использует локальные TCP-соединения к БД. Auth-control в восстановленном проекте недоступен, поэтому новые Start/receipt и восстановление доменной БД входят в дальнейшие проверки. |

## ADR-156 — S20: native Temporal и private ar2 с PostgreSQL verify-full

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129 §§3, 5–6, ADR-154/155, DOC-068, G-104/G-106/G-107. |
| Решение | Выделенный тестовый Compose наследует штатные PostgreSQL, provision, temporal-schema и migrate. Все сервисы делят loopback в network namespace без egress и портов. Backend использует штатный private ar2 listener, native Temporal запускается в отдельном read-only контейнере. |
| Данные и секреты | Временная БД, штатные роли и hostssl. Используются отдельные тестовые ключи frontend/Manager и секреты. Native получает PostgreSQL CA и собственную фикстуру роли `temporal`. Свежие dev TLS сертификаты подписываются явным SHA-256 для совместимости с LibreSSL и PostgreSQL. |
| Проверки | Exact Manager Run, авторизация до Start, task receipts, сверка до ACK, запрет произвольного History, отказ при недоступном authority, mTLS History/Matching. Наблюдение `pg_stat_ssl` подтверждает TLS истории, visibility и private Platform role. Прямой TCP без TLS и неверный hostname отклоняются. |
| Граница | Доказательство относится к изолированному кандидату. Основной Compose по-прежнему использует stock Temporal. Целевые DNS/networks, секреты, system Worker и G-107 за пределами проверенного среза. |

## ADR-157 — S20: сетевой кандидат и повтор доставки Outbox

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129 §§5–6, ADR-156, Event Model §9.1, G-107. |
| Решение | Opt-in `--network` проверяет отдельные internal сети `data`, `workflow` и `platform` в disposable Compose. Frontend слушает только workflow-интерфейс, History/Matching остаются на loopback. Используется статический membership тестового процесса. Native ar2 принимает точный `https://platform-api:8443` с отдельной CA. |
| Outbox | Использовать существующие `Dispatcher`, `AssignedTemporalStartPublisher`, `recover_unacknowledged_start` и `has_confirmed_start`. Тест моделирует потерю записи отметки доставки после привязки Run и истечение аренды. Повтор claim/mark выполняется под ролью диспетчера на реальном PostgreSQL. |
| Evidence | Один исходный Start, та же запись Outbox `PUBLISHED` на второй попытке, один точный Run и неизменная история, один доменный draft. Проверены mTLS, ar2, PostgreSQL TLS и отсутствие History/Matching на workflow-интерфейсе. |
| Граница | Тестовый runner представляет несколько ролей. Сценарий проверяет автоматическую повторную доставку после привязки, с имитацией истечения аренды. Штатный CLI остаётся прежним до завершения admission и G-107, включая самостоятельное восстановление до привязки и сверку после ACK. |

## ADR-158 — S21: Backend обрабатывает зафиксированные утверждения плана

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129, ADR-144/147, Process Design v1.9 §6, DOC-068 v1.4. |
| Решение | Backend lifespan при явной конфигурации проверяет доверенные project scopes и читает зафиксированные события `plan.version.approved`. Каждая подготовка выполняется в отдельной tenant-транзакции с блокировкой Plan `FOR UPDATE SKIP LOCKED`, проверкой текущего PlanVersion и точного решения человека. |
| Идемпотентность | `work.plan_executions.decision_id` остаётся маркером применения. Подготовка Operation, assignment, START Outbox и `PLAN_EXECUTION_PREPARED` audit атомарны. Остановка обработки откатывает только выполняемую транзакцию. |
| Полномочия | Используется существующий Backend principal `ai_res_api`. Наличие Manager namespace не считается допуском Plan. `create_app_from_env` оставляет Plan consumer выключенным до отдельного admission. Новых DB grants и wire-контрактов нет. |
| Проверки | Незафиксированное, чужое, отклонённое и устаревшее утверждения, граница страницы, повтор и конкуренция, отмена страницы, сбой аудита, один audit и causation цепочка. Сквозной тест от HTTP 201 через consumer и private ar2/real Temporal до одобренных PROPOSED Tasks. |

## ADR-159 — S20/S21: общие проверки человеческого утверждения

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | S20 §5, Process Design v1.9 §§4–6, DOC-023 и DOC-068. |
| Решение | Разделить общие проверки человека, `ALLOW`, хэша и исключённого approver с доменно-специфическими правилами решения, событиями и аудитом. Manager Proposal и PlanVersion используют общий Backend guard. |
| Обоснование | Дублирующие проверки одинаково обрабатывают истёкшую сессию, сервисную identity, `APPROVAL_REQUIRED` и несовпадение хэша. Proposal применяет разделение с автором взаимодействия в существующем разрешённом режиме. |
| Граница | Вызывающий код получает решение Policy по конкретному объекту и действующей human session. Plan HTTP уже выполняет эту проверку. Для Proposal evidence ограничено репозиторием. Новые API, DB grants и миграции отсутствуют. |
| Проверки | PostgreSQL и HTTP для неизменяемой версии, отказа Manager, самоутверждения при SoD, истёкшей сессии, решения Policy без ALLOW и невалидного approved set. Два независимых APPROVE. |

## ADR-160 — S20/S21: статус активного привязанного Run

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED по делегированию владельца, 2026-11-20, Implementation Lead. |
| Источники | NCP-17, ADR-129 §§2, 5–6, ADR-151, DOC-068 v1.5. |
| Решение | Выделенная mTLS identity наблюдателя проходит private ar2 `authorize-bound-status` по точному operation/workflow/run/namespace, текущему assignment, версии, очереди и допустимому типу активной Operation. Temporal выдаёт только идентификатор исполнения, статус, тип и очередь. |
| Альтернативы | Сохранить только допуск до ACK либо предоставить полное Describe. Первое оставляет недоступным наблюдение активного Run после ACK. Полное Describe раскрывает лишние данные. |
| Влияние | Миграция 0048 выдаёт существующей группе Platform EXECUTE на отдельную булеву проверку и добавляет обязательный audit event. Старый ar2 action, публичный API, данные Operation и права Runtime сохраняются. |
| Граница | Наблюдатель не получает History, list, Memo, results, изменение Operation или доступ к PostgreSQL. Доменные переходы требуют отдельного доказательства эффекта. Используется локальный namespace; redirection на другой кластер в этот допуск не входит. |

## ADR-161 — S20: источник классификации текста v0.4

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED по делегированию владельца, 2026-11-20, Implementation Lead. |
| Источники | NCP-14, DOC-086 v0.4, DOC-068 v1.5. |
| Решение | Использовать явно классифицированную неизменяемую версию источника с доказанной привязкой точных передаваемых сведений и действующими Policy/ACL на каждую запись. Свободный текст взаимодействия и простое наличие вложения не подтверждают классификацию текста. |
| Альтернативы | Отдельное подтверждение классификации для свободного ответа потребовало бы отдельного lifecycle; полное отключение исключило бы также классифицированные сведения. |
| Влияние | Контракт DOC-086 сохранён. До появления проверяемой привязки Backend возвращает пустой допустимый срез. Бизнес-полномочия пользователя и Runtime сохраняются. |

## ADR-162 — S20/S21: сверка наблюдения Temporal с доменным эффектом после ACK

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-20, Implementation Lead. |
| Источники | ADR-129/160, DOC-064 TX-09, Process Design v1.9 §27.3–27.4. |
| Решение | Существующий Backend scheduler принимает opt-in `include_post_ack` в доверенном конфигурационном файле. `started_at` различает впервые поставленный и ранее запущенный Run даже в `QUEUED`. Describe выполняется вне DB-транзакции одним RPC с deadline. Затем Backend повторно сверяет точные assignment, Run, namespace, tenant, тип, версию и отзыв под тем же порядком блокировок, что private ar2, и читает доменные эффекты. |
| Manager | Зафиксированный `SUCCEEDED` с exact result ref и черновиком сохраняется при гонке. Если результат внешнего вызова неизвестен, операция сохраняет состояние и получает запись для расследования. Автоматического повтора LLM нет. |
| Plan | Сравниваются точное human approval и его snapshot, связи PlanItem → Task, Task, WorkerRun и дочерние Operation. Техническая ошибка до любого доменного эффекта даёт `FAILED`, включая гонку с запросом отмены. Temporal `CANCELLED` и доменный `CANCEL_REQUESTED` при доказанном отсутствии эффектов дают `CANCELLED`. Материализованные, частичные или неопределённые эффекты сохраняются. |
| Влияние | Поправка Operation, event, Outbox и аудит атомарны. Неоднозначный исход фиксируется один раз для Operation, assignment, Run, версии и наблюдения через существующий insert-only аудит. Публичный API, grants, миграции и Temporal history не меняются. |
| Граница | Режим выключен по умолчанию. Защищённое штатное подключение и native delivery отказов Activity/Workflow остаются открыты. Событие аудита сохраняет случай для расследования, полный операторский lifecycle остаётся отдельной работой. |

## ADR-163 — S20/S21: защищённая доставка ошибки Activity и Workflow

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, Implementation Lead. |
| Источники | ADR-129 §§2.2–2.3, ADR-160/162, DOC-064 TX-09. |
| Проблема | В native allowlist были только успешные завершения Activity и Workflow. SDK 1.36.0 также отправляет `cause=3` как поле 10 в `RespondActivityTaskFailed`, которого нет в закреплённом протоколе сервера. |
| Решение | Разрешить `RespondActivityTaskFailed` только для mTLS Manager, текущего namespace и действующей записи о выдаче точного Activity Task. Из compatibility fields допустимо одиночное `cause=3`, которое снимается до передачи серверу. Результат строится заново из закрытого перечня ошибок и признака retry. |
| Workflow | Если полная доставленная страница History содержит последний отказ Activity, frontend регистрирует отдельный receipt с HMAC от токена Workflow Task и факта ошибки. `FAIL_WORKFLOW_EXECUTION` проверяет действующую запись Workflow Task, workflow scope и этот отдельный receipt. В History сохраняются только разрешённые технические данные. |
| Граница | Store outage, отзыв, несоответствие назначения и отсутствие полного proof закрывают запрос. Совместимость многостраничной History требует отдельной приёмки. Публичный API, SQL grants и схема приложения сохраняются. |

## ADR-164 — S20/S21: продолжение History внутри выдачи Workflow Task

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, Implementation Lead. |
| Источники | ADR-129 §§2.2–2.3, ADR-160, ADR-163, DOC-064 TX-09. |
| Проблема | SDK получает курсор из native poll, если история назначенной задачи разделена на страницы. Прямое чтение History для Manager закрыто, а частичная страница не подтверждает отказ Activity. |
| Решение | Frontend дочитывает продолжение внутри уже авторизованного poll. Курсор приходит от Temporal и используется с исходными namespace, Workflow ID и Run ID. Frontend проверяет непрерывность до точного WorkflowTaskStarted и повторно проверяет регистрацию выдачи до возврата задачи. Proof ADR-163 формируется из собранной истории. |
| Альтернатива | Отдельная выдача курсора клиенту потребовала бы нового допуска History, отдельного lifecycle и корреляции каждого запроса с выдачей. |
| Границы | Многостраничная сборка ограничена 64 страницами, 3 MiB и 3 секундами. Неполная, просроченная или неподдерживаемая история закрывает выдачу. Внешний History RPC, ar2, SQL grants, ревизии Alembic и формат доменных данных сохраняются. Параметр малой страницы ограничен Compose fixture. |
| Проверки | Go boundary cases, PostgreSQL/Temporal candidate с принудительной пагинацией и повторной проверкой той же записи выдачи, независимые code и security review. |

## ADR-165 — G02: чтение состояния Epic и явное создание черновика плана

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-21, Implementation Lead. |
| Источники | DOC-002 §6 и дополнение о состоянии Epic Manager, DOC-006 §§3.2, 5.2–5.3, ADR-038, ADR-158/159. |
| S20 | Backend восстанавливает состояние Epic одним PostgreSQL-снимком по каноническим строкам, событию приёма и журналу вопросов. Последние intake и Proposal сохраняют собственные ссылки на взаимодействие. Текст сообщений и вопросов и комментарии решений в проекцию не входят. |
| S21 | Канонический `POST /epics/{epicId}/plans` получает WORKING overlay. Текущий `ANALYST` проекта получает только право `plan.propose` на черновик указанного Epic. `expectedVersion` равен последнему номеру или `0` до первого черновика. Атомарное сравнение возвращает `412` для устаревшего значения. Повтор того же запроса возвращает сохранённую неизменяемую версию. |
| Безопасность | Origin, CSRF и сессия проверяются до чтения. После ограниченного чтения (1 МиБ, технический deadline 10 с) повторно проверяются сессия и Policy для Project/Epic. История PlanVersion, Outbox и audit записываются вместе с черновиком. Решение по PlanVersion по-прежнему отдельная команда. |
| Границы | Запрос Epic предназначен для доверенного Backend. Роль Platform API, прямой доступ Manager и provider payload не расширяются. Менеджерский Proposal пока не является источником HTTP-черновика плана. Миграции и версии canonical не меняются. |

## ADR-166 — Решение по Manager Proposal и происхождение PlanVersion

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED по делегированию владельца, 2026-11-21, Implementation Lead. |
| Источники | DOC-002 §§4–6, DOC-006 §§5.2–5.3, DOC-018 §§4, 7–8, ADR-038/159/165. |
| Полномочия | Действующий `ANALYST` проекта читает версию Proposal. Другой действующий аналитик проекта может записать решение для exact UUID, ETag и SHA-256. Автор сообщения исключён для всех решений. Операция раскрывает ссылку только после проверки точного Proposal. |
| Контракт | Два маршрута в WORKING `manager_proposal.yaml`, опциональный `proposalVersionId` в черновике PlanVersion. При связи проверены Epic и точное одобрение, а цель и scope должны совпадать с Proposal. Плановые пункты указывает аналитик. |
| Происхождение | ID версии Proposal, ID решения и хэш включаются в неизменяемый snapshot связанного плана. Связь доступна в Backend и аудите. Публичный GET PlanVersion выдаёт его точный хэш; идентификаторы ограниченного Proposal и вопрос Manager остаются за его собственным ACL. У независимого плана формат снимка и хэш сохраняются. |
| Границы | Продвижение проверенных аналитиками цели и рамок в Plan регулируется `plan.propose` и отдельным Plan approval. Это решение не классифицирует источники, не допускает egress и не утверждает бизнес-требования/Baseline. Миграции, ar2 и события не меняются. |

## ADR-167 — Разграничение выборки Outbox для запуска с назначением

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-21, Implementation Lead. |
| Источники | ADR-089/129, G-107, проверка durable intent из 0043. |
| Решение | Сохранить внутренний `orchestration.operation-start` и неизменяемые записи Outbox. В claim и lease-expiry quarantine применять один предикат по признаку назначения. Штатный S11-диспетчер забирает строки без назначений и свои запросы отмены. Защищённая конфигурация забирает только назначенные start-строки. |
| Границы | Маркер маршрутизирует запись. Полное назначение, полномочия Temporal, Run binding и reconciliation проверяются по ADR-129. Штатный защищённый producer ещё ожидает приёмку. Миграции, event wire и durable intent сохранены. |

## ADR-168 — Точный сигнал отмены для назначенного Run

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-21, Implementation Lead. |
| Источники | DOC-055 §2.4, DOC-061, DOC-068 v1.5, ADR-129 §§2, 3.2, ADR-160/167. |
| Решение | Native frontend принимает только `request_cancel` без payload, от отдельного Backend mTLS principal. Требуются точные namespace, Workflow, Run и стабильный `requestId` равный assignment ID. Подписанная проверка ar2 использует существующие resolve/status grants и точное состояние `CANCEL_REQUESTED`. |
| Доставка | `operation.cancel_requested` несёт точные непривилегированные refs назначения и Run. Тот же признак задаёт claim и quarantine для START и CANCEL. Повтор использует один `requestId`; после подтверждённого доменного терминала точного Run Backend может подтвердить повтор Outbox без RPC. |
| Данные | Миграция 0049 добавляет только аудируемое действие. Existing grants и семантика 202/cancellation lifecycle сохраняются. |
| Граница | Срез проверяет уже привязанный Run после ACK. Гонка ACCEPTED после успешного Start и до Run binding требует отдельного механизма, совместимого со state machine. Штатные identities и процессы ещё не включены. |

## ADR-169 — Подтверждение первого Run в native Start

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-21, Implementation Lead. |
| Источники | DOC-055 §2.5, DOC-064 TX-09, DOC-068 v1.5, ADR-129/149/164/167, G-107. |
| Решение | После разрешённого Start native frontend подтверждает первый event точного Workflow и Run внутренним чтением Temporal. Сверяет ID, тип Workflow, очередь, original/first Run и digest compact input. Допускается первый storage batch в пределах 8 KiB и 3 секунд. |
| Повтор | Успех содержит подтверждённый Run и Started. Для exact AlreadyStarted frontend возвращает подтверждённый initial Run. Ошибки сводятся к безопасному RPC status. Недоступность metadata gate возвращает UNAVAILABLE для повтора Outbox. |
| Данные и полномочия | Доверенный Backend сверяет immutable assignment и в существующей tenant-транзакции привязывает Run. Внешний History RPC диспетчеру запрещён. Для этого решения нет нового публичного API, таблиц или grants. |
| Граница | Проверен изолированный Compose-кандидат, включая потерю ответа до binding. Штатный процесс и общая приёмка G-107 остаются открытыми. |

## ADR-170 — Отмена во время допуска назначенного Start

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-21, Implementation Lead. |
| Источники | DOC-055 §§2.4–2.6, DOC-064 TX-09, ADR-129 §§3–4, ADR-168/169, G-107. |
| Решение | Backend перед исходящим Start фиксирует необратимый технический признак допуска под блокировкой точного назначения. Native authorize-start читает признак и прежний durable Outbox intent. HTTP cancel использует конфликтующую блокировку того же назначения. Транзакция заканчивается до RPC. |
| Отмена | До допуска — существующий `ACCEPTED → CANCELLED`, точный Outbox intent можно подтвердить без Start. При возможном Run без binding — `409 OPERATION_NOT_READY`. После binding и до ACK используется подтверждённый scheduling `ACCEPTED → QUEUED → CANCEL_REQUESTED` и точный CANCEL Outbox. |
| Сверка | До ACK bounded page включает точный привязанный Run в `CANCEL_REQUESTED`. Подтверждённый terminal failure обрабатывается по ADR-149 с проверкой актуальной версии. |
| Совместимость | Ревизия 0050 считает прежние назначения потенциально допущенными. Новые создаются без допуска. Tenant RLS и однонаправленный trigger ограничивают новый column UPDATE доверенного Backend. Для штатного включения public Backend и native frontend должны одновременно учитывать признак. |
| Ограничение | При исчерпании повторов и отсутствии подтверждения Run состояние требует отдельной сверки. Отсутствие наблюдения само по себе не доказывает отсутствие запуска. |

## ADR-171 — Подтверждение отмены назначенного Run до ACK

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, 2026-11-21, Implementation Lead. |
| Источники | DOC-055 §§2.4–2.5 и дополнение v1.2 G, ADR-129, ADR-149, ADR-170. |
| Решение | Для Manager и Plan exact terminal `CANCELLED` может подтвердить запрос отмены до ACK. Backend повторно проверяет действующее назначение с confirm action и блокирует текущую версию Operation в `CANCEL_REQUESTED` с сохранённым запросом и без `started_at`. |
| Данные | Общая доменная процедура проверяет активные WorkerRun. Переход `CANCELLED`, событие, Outbox и аудит записываются вместе. |
| Evidence | Реальный PostgreSQL и типизированный тестовый наблюдатель покрывают точный исход, отсутствие доказательства, чужое назначение и повтор. |

## ADR-172 — Группировка проактивных уведомлений

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED для алгоритма, 2026-11-21, Implementation Lead. |
| Источники | DOC-001 «Управление проактивностью и уведомлениями», DOC-004 §8, DOC-075 §9, S20. |
| Решение | Backend группирует заранее допущенные ссылки событий для одного получателя и проекта. Повторы по event ID объединяются, обязательные доставляются отдельно от сводки, обычные копятся до заданного интервала. Интервал отсчитывается от самого раннего ожидающего события и последней доставленной сводки. Время нормализуется в UTC. |
| Границы | Строго требуется точный scope. Интервал, решение Policy о срочности, журнал доставки и канал поставляет штатная композиция. До её подключения алгоритм проверяется локально. |

## ADR-173 — Воспроизводимая версия проекции Epic

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED для внутренней версии, 2026-11-21, Implementation Lead. |
| Источники | DOC-002 §7, ADR-165, NCP-18. |
| Решение | Backend вычисляет версию внутренней проекции из канонического JSON полей одного PostgreSQL снимка. Префикс формата и digest позволяют проверить совпадение при восстановлении. Версия меняется при изменении производного состояния, включая ответы и Plan, даже при той же версии строки Epic. |
| Границы | Версия принадлежит внутренней проекции. Фиксация исторического снимка, ограничение полей выдачи и привязка к Manager Proposal входят в NCP-18. |

## ADR-174 — Человеческое подтверждение Start replay

| Поле | Значение |
|---|---|
| Статус | ACCEPTED по делегированию владельца, 2026-11-21. |
| Источники | DOC-061 §§9, 18, DOC-018, DOC-023, ADR-129 и ADR-167–171. |
| Решение | Действующий `PROJECT_ADMIN` с подтверждённой MFA в текущем проекте подтверждает одну запись назначенного Start в карантине. Backend проверяет точные Operation, Outbox event и поколение. Обновление Outbox и аудит подтверждения выполняются в одной транзакции. |
| Исполнение | Технический диспетчер забирает подтверждённую запись обычным lease claim. Перед Start сохраняется проверка текущего назначения и статуса Operation. Для назначенного Start общий операторский replay не считается подтверждением. |

## ADR-175 — Минимальный контекст состояния назначенного Epic

| Поле | Значение |
|---|---|
| Статус | ACCEPTED по делегированию владельца, 2026-11-21. |
| Источники | DOC-002 §7, DOC-086, DOC-068, ADR-165/173, NCP-18. |
| Решение | Версионный private Platform API передаёт активному Manager Run минимальный снимок его Epic. Выдача ограничена статусами, счётчиками и версией именно переданного снимка. Backend связывает предложение с доверенной выдачей его назначения. |
| Полномочия | Передача содержания истории вопросов требует отдельного доказательства. Решение по Proposal и решение по PlanVersion сохраняются за уполномоченными людьми. |
| Реализация | DOC-086 v0.5 и DOC-068 v1.6. Миграция 0052 сохраняет первый снимок и аудит выдачи атомарно. Булева SQL-проверка сопоставляет Proposal с тем же действующим назначением и Run без прямого SELECT снимка. Специальный draft v5 содержит ссылку и включает её в хеш версии. |

## ADR-176 — Namespace доставки назначенных Start и Cancel

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, Implementation Lead. |
| Источники | ADR-129/167/168/174, G-107, DOC-068 v1.6. |
| Решение | Outbox сохраняет внутренний namespace и ID назначения для Start и Cancel. Составной отложенный FK сверяет tenant, Operation, assignment и namespace. Backend записывает их в той же транзакции. Защищённый диспетчер ограничивает claim и карантин истёкших lease одним namespace. |
| Совместимость | Миграция 0053 восстанавливает точные маршруты, сохраняет историю доставки и перемещает активные записи без доказанного маршрута в карантин. Replay назначенного Start требует сохранённый маршрут. Обычные строки продолжают использовать существующие destinations. |
| Границы | Namespace служит маршрутизации. Допуск действия и точного Run по-прежнему проверяется в ADR-129. Роль Outbox сохраняет доставочные привилегии, права менять маршрут у неё нет. |

## ADR-177 — Backend-композиция назначенной доставки

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED для Backend-композиции, Implementation Lead. |
| Источники | ADR-129/168–171/176, G-107. |
| Решение | Backend принимает доверенную запись claim одного namespace и запускает существующую последовательность prepare, native Start и повторная сверка с binding. Для Cancel действует отдельный Temporal mTLS-клиент. Backend получает Run из RPC защищённого frontend. |
| Проверка конфигурации | Клиенты используют один настроенный frontend, CA и namespace, отдельные сертификаты и ключи. Дополнительная bearer-аутентификация отклоняется. Authz frontend проверяет SAN для каждого RPC. |
| Граница поставки | Сетевой стенд собирает Dispatcher с Outbox DB ролью и Backend-обработчик с API DB ролью. Для отдельного процесса нужна проверяемая передача активного lease по NCP-19. |

## ADR-178 — Подписанный lease между Outbox и Backend

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED в scope NCP-19, Implementation Lead. |
| Источники | ADR-129/176/177, DOC-068 v1.7, DOC-087. |
| Решение | Приватный подписанный запрос передаёт четыре поля lease. Backend использует доверенный namespace и получает ровно одну запись в 0054. Атомарная проверка включает nonce, блокировку строки, повторную сверку срока и audit. Temporal вызывается после commit. |
| Доставка | Отдельный Backend listener держит API role и два purpose-specific Temporal TLS клиента. Защищённый режим Outbox CLI держит Outbox role и собственный ar2 ключ. Fencing публикации сохраняется на стороне Outbox. |
| Граница | Docker Compose кандидат проверяет два процесса и SQL-роли. Для целевого стека нужна отдельная проверка монтирования secret и сети. |

## ADR-179 — Отдельный ключ проверки назначенной доставки

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, Implementation Lead, 2026-11-21. |
| Источники | DOC-087, DOC-068 v1.7, NCP-19, ADR-178, Secrets §4. |
| Проблема | Listener назначенной доставки проверял Dispatcher через общий `service_public_keys`. Его контейнеру пришлось бы монтировать ключи иных service identities, не нужные этому протоколу. |
| Решение | Development secret tooling создаёт отдельный Ed25519 seed `outbox_delivery_signing_key` и производный реестр `assigned_delivery_public_keys` только для `OUTBOX_DISPATCHER`. Listener читает этот реестр; общий реестр и platform token verifier не меняются. |
| Граница | Механизм ключей и загрузчик реализованы. Compose mounts, native Temporal target wiring и запуск защищённого контура остаются открытыми. Новый ключ не выдаёт permissions и не включает режим Dispatcher. |

## ADR-180 — Явный список типов Operation для reconciliation

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED, Implementation Lead, 2026-11-21. |
| Источники | ADR-129, ADR-152, G-107, G-111. |
| Решение | Trusted reconciliation schedule содержит непустой уникальный `admitted_operation_types`, подмножество типов с назначенным Workflow. Один и тот же список ограничивает pre-ACK и включённую post-ACK сверку. Отсутствующее поле сохраняет legacy allowlist только `MANAGER_MESSAGE`; новые расписания явно перечисляют типы. |
| Причина | `include_post_ack=true` ранее неявно расширял allowlist до всех назначенных типов. Флаг глубины сверки не должен менять множество полномочий/объектов. |
| Граница | Schedule по-прежнему задаёт доверенный Backend deployment. Это не включает producer и не закрывает G-107; PLAN_EXECUTION перечисляется отдельно только там, где он уже допущен. |

## ADR-181 — Самостоятельная защищённая сборка Temporal для G02

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED в scope S20/S21, Implementation Lead, 2026-11-23. Срез локально TESTED. |
| Источники | ADR-129, ADR-153/154, ADR-179/180, DOC-015, DOC-021. |
| Сборка | Цель `native-runtime` использует тот же pinned Temporal 1.29.7, Go 1.25.11 и исходники авторизатора. Runtime build tag задаёт `ai-res`, `spiffe://ai-res/temporal/` и точный Manager build ID `ai-res-manager-g02-v1`. PoC entrypoint остаётся отдельным. |
| Персистентность | Сохранены `temporal_db`, `temporal_visibility_db`, роль `temporal`, кластер `active` и четыре history shard из текущего образа. Обе базы используют PostgreSQL TLS с проверкой имени и таймаутом установления соединения. Истории и данные приложения через Alembic не меняются. |
| Границы | Frontend слушает только приватный workflow-адрес `temporal-workflow`. History и Matching слушают loopback и используют internode mTLS. Native auth-control обязателен, HTTPS привязан к `platform-api:8443` и отдельной CA. Eager выключен. Platform listener принимает один явный private IPv4 из доверенной конфигурации, сохраняя loopback по умолчанию. |
| Допуск сертификата | Проверяются mTLS chain, единственный разрешённый URI SAN, срок действия и SHA-256 точного действующего leaf. Доверенная сторона публикует `<role>.sha256` атомарной заменой файла в примонтированном каталоге. Удаление файла отзывает доступ для новых запросов в том же соединении. После обработки unary RPC допуск проверяется снова перед выдачей ответа. |
| Граница приёмки | Отдельный Compose проверяет регистрацию и восстановление того же namespace после рестарта, проверку сертификатов и изоляцию listeners. Положительный Manager/Plan контур через Backend проверен в отдельной конфигурации test-tagged кандидата. Подключение в штатном Compose, приёмка перехода с существующей историей, полный G-107 и общий цикл G02 остаются открытыми. |

## ADR-182 — Доставка проактивных уведомлений и допуск истории Manager

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED по делегированию владельца 2026-11-23. Server delivery уведомлений предстоит реализовать. |
| Источники | DOC-001 «Управление проактивностью и уведомлениями», DOC-004 §8, DOC-075, DOC-086 v0.4/v0.5, ADR-038, ADR-161/172/175. |
| Канал | Один внутренний канал MVP: персональная лента Web Project Workspace. Backend публикует отдельные записи для обязательных событий и сводки по остальным допущенным событиям. Аналитик выбирает частоту из явно заданных проектом значений. Обязательные события обходят интервал. Порог эскалации следует действующей policy. Числовой default и внешние каналы не вводятся. |
| Первые источники | Использовать зафиксированный результат `MANAGER_MESSAGE` с сохранённой версией Proposal для сводки и терминальный сбой той же Operation для немедленного информирования автора запроса. Получатель выводится из авторизованного взаимодействия и инициатора Operation. Отдельный допуск нужен перед доставкой вопроса из штатного журнала или уведомления об ожидающем решении, если нет доказанного получателя. |
| Серверная реализация | Персональная проекция существующих событий с durable dedupe по организации, проекту, получателю и event ID. Выдача повторно проверяет текущий доступ к проекту и точной доменной ссылке. Предпочтения принадлежат текущему аналитику, защищаются CSRF, условной записью и аудитом. Следующий шаг реализации — совместимый WORKING OpenAPI overlay по ADR-038 и Alembic с tenant/recipient RLS. Представление ленты пользователю относится к Workspace S35–S36. |
| История Manager | Для v0.4 сохраняется результат действующего ADR-161: `recentQuestions: []`, `historyTruncated: false`, пока у записей нет явно классифицированной неизменяемой версии источника и доказательства связи с точными передаваемыми сведениями. При последующем допуске нужны текущие Policy/ACL и допустимость передачи модели. Свободному тексту исторического ответа или теме вопроса класс не присваивается автоматически. |
| Метаданные | v0.5 сохраняет воспроизводимый снимок Epic и связь Proposal с точной выданной версией. История текста остаётся под правилами v0.4. Положительный сценарий зависит от штатной авторизованной команды ответа человека и источника классификации и provenance. |

## ADR-183 — Защищённый Compose-контур G02

| Поле | Значение |
|---|---|
| Статус / ответственный | ACCEPTED в scope G02, Implementation Lead, 2026-11-23. |
| Основание | ADR-129/179/180/181, NCP-19, DOC-015, DOC-068 v1.7, DOC-087. |
| Изоляция | `compose.g02.yaml` использует отдельный Compose project. `temporal-workflow`, `platform-api` и `assigned-delivery` закреплены за соответствующими внутренними сетями. Dispatcher использует назначенную доставку через private HTTPS и роль Outbox. Сеть workflow и Temporal key доступны только сервисам с соответствующей ролью. |
| Доверенные входы | Platform требует отдельный реестр из Manager и native auth-control. У доставки свой TLS, отдельная подпись Dispatcher и точные сертификаты Start/Cancel. Namespace готовит одноразовый scoped mTLS operator. Backend observer получает свою identity и явный файл проектных scopes с allowlist типов. |
| Подготовка dev | `init-g02` использует отдельный SOPS/age пакет, переиспользует нужные значения базового пакета и публикует строго проверенные leaf fingerprints. Каталог G02 закрыт на хосте. Отдельные Compose mounts доступны UID нужных процессов. Существующие значения, копии и отзывы сохраняются при повторе. После утраты runtime каталога действующие fingerprints заново автоматически не выдаются. |
| Наблюдаемость | Temporal экспортирует Prometheus внутри observability. Frontend и internode слушают разные интерфейсы. Авторизация и выдача receipts сохраняются при отключении экспорта telemetry у тестового Backend. |
| Приёмка | Отдельный тест запускает собранные из репозитория Temporal, Platform, Backend delivery и Dispatcher. Public API и Manager в тесте используют синтетическую фикстуру. Проверены Start, exact receipts, Proposal, Plan → Task, Cancel, replay и scoped reconciliation на PostgreSQL. Режим не утверждает provider/egress Manager и не включает штатный producer. |

## ADR-184 — Репетиция перехода Temporal и защищённая сборка Manager

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в scope G02, Implementation Lead, 2026-11-24. |
| Основание | ADR-129/161/175/181/183, DOC-015, DOC-076 и DOC-086 v0.5. |
| Переход | На временном PostgreSQL последовательно запускаются stock, protected native и снова stock Temporal той же версии. Сравниваются namespace, retention, visibility и хеши закрытых историй. Запуск stock и native одновременно исключён в сценарии. |
| Незавершённые legacy Run | Native не выдаёт задачу старого Workflow без защищённого назначения. Перед переключением прекращается приём новых legacy Start и завершаются открытые legacy Run. Откат сценария проверяется до приёма новых назначенных Run. Он сохраняет и завершает исходный ожидающий Run. |
| Manager | `compose_assigned_manager` создаёт Worker на закреплённых SDK identity и build ID, с выделенным Temporal mTLS и ar2 поверх проверяемого Platform HTTPS. Доверенный вызывающий передаёт signing key, разрешённый построитель текущего входа и управляемый `LLMGatewayPort`. Контекст v0.5 исключает переданные построителем источники или историю. Backend-привязка снимка к Proposal сохраняется. |
| Граница | Репетиция работает на синтетических данных в отдельном Compose и добавляется в Linux CI. Программная сборка Manager проверяется с синтетической моделью. Штатный `MANAGER_INTAKE` требует отдельного допуска текущего профиля, разрешённых данных и бюджета. |

## ADR-185 — Проверяемое обновление зависимостей native Temporal

| Поле | Значение |
|---|---|
| Статус | ACCEPTED в scope G02, Implementation Lead, 2026-11-24. |
| Основание | Syft 1.18.1 и Trivy 0.58.1 просканировали исполняемый native образ. Предварительно 23 HIGH, при отдельном сканировании без исключений 24 HIGH/CRITICAL fixable. Старый pin Go в ADR-153/181 требовал обновления. |
| Сборка | Закрепить Go 1.27.4 тем же официальным digest, что у других source-built образов. Сохранить архив Temporal 1.29.7 и исходные `go.mod`/`go.sum` по SHA-256. Применять проверяемое изменение к отдельным `security.mod`/`security.sum`. Для всех целей Go использует их в readonly режиме. Скачивание проходит с обычным SumDB. Тесты и компиляция работают offline. |
| Модули | Точные обновления Apache Thrift 0.24.0, Go JOSE 4.1.6, klauspost/compress 1.18.7, x/net 0.62.0 и gRPC 1.83.2. Зафиксировать выбранные MVS версии всех изменённых косвенных зависимостей. Сохранять четыре хеша locks и build info в образе. |
| Приёмка | В CI запускать отдельный блокирующий SBOM и Trivy по собранному образу `ai-res/temporal-native:g02-local`. Для него нет исключений. Повторить Go tests, protected Manager/Plan и переключение stock/native на новом артефакте. |
| Совместимость | Сохраняются версия Temporal, его схемы, identities и транспортные правила. Миграции AI RES, публичные API и модельные полномочия не меняются. |

[История релизов Go](https://go.dev/doc/devel/release#go1.27.4),
[Temporal security upgrades](https://github.com/temporalio/temporal/pull/12831),
[gRPC 1.83.2](https://github.com/grpc/grpc-go/releases/tag/v1.83.2),
[граф x/net](https://proxy.golang.org/golang.org/x/net/@v/v0.62.0.mod).
