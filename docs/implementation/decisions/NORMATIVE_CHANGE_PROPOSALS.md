# NORMATIVE_CHANGE_PROPOSALS — предложения по изменению нормативных документов

Статус по умолчанию — **PROPOSED**. Явные решения владельца действуют в объёме, указанном в соответствующих разделах. Для NCP-14 принят описанный scope внутреннего Platform API. Для NCP-16 принят вариант B. Для NCP-17 принят узкий допуск статуса по делегированию владельца. Действующее состояние остальных предложений указано в их разделах.

## NCP-32 — Назначенный вход readiness и разрешение coordination event

**PROPOSED · 2026-11-27 · G03 S22/S24.** Проверка штатной композиции выявила
две отсутствующие связи в существующих private контрактах:

1. DOC-089v1.1 принимает решение readiness, но не предоставляет Manager Runtime
   утверждённый PlanItem/Task и точные Definition/Context для этого решения.
   AssignedWorkflowInput содержит только Operation/assignment refs; DB credentials
   или browser session Runtime запрещены. Заменять семантический анализ готовым READY нельзя.
2. NCP-29 доставляет только ID сохранённого coordination event. DOC-090v1.0 требует
   sourceWorkerRunId+coordinationRequestId; Runtime не имеет права разрешить event ID
   в эти ссылки. Чтение события через arbitrary domain/Temporal API не допускается.

**Вариант A — две узкие private проекции текущего назначения.**

| POST exact Operation | ar2 action | Вход кроме workflowId/workflowRunId | Ответ |
|---|---|---|---|
| `/internal/v4/operations/{operationId}/worker-readiness-input` | `plan.read_worker_readiness_input` | Без tenant/actor IDs, selectors и свободного поиска | Один следующий одобренный PlanItem/Task с текущей версией, PlanVersion/hash, exact configured WorkerDefinition/Context/hash, критериями/expectedOutput и допустимыми evidence либо WAITING |
| `/internal/v4/operations/{operationId}/worker-coordination-event` | `manager.read_coordination_event` | Только `eventId`, полученный по NCP-29 | Exact eventId/sourceWorkerRunId/coordinationRequestId и PENDING/RESOLVED, без текста proposal |

Первое чтение допускает только Task текущей Operation из одобренной человеком
ветки Plan DAG, готовый по детерминированным prerequisites. Селектор Definition/Context
принадлежит текущей доверенной Backend конфигурации; Runtime/model не расширяет выбор.
Возвращается один конкретный immutable input, его hash и refs; byte budget и разрешение
на текст/evidence задаются явно. Начальный content scope может быть Requirement-only;
недоступный/неподдерживаемый источник не превращается в факты. Current Policy/ACL,
classification/egress, точный assignment/Workflow Run и полная tuple перепроверяются
перед выдачей и записью существующего readiness decision. Manager/LangGraph возвращает
только semantic READY/NOT_READY/NEEDS_CLARIFICATION в существующем DOC-089 формате;
Backend сам вычисляет Gate и не заменяет его этим мнением. Ни grant, ни human approval
это чтение/решение не выдаёт. Уже оценённая неизменная tuple не вызывает новый платный
анализ автоматически; новый анализ требует изменённого авторитетного input.

Второе чтение разрешает только уже сохранённый `worker.coordination.requested` v1,
точно связанный с этим Plan v2 и source Run. Безопасный404 одинаков для чужой области;
current Policy и ACL перепроверяются в tenant UoW. PENDING разрешает перейти к уже
утверждённым двум действиям DOC-090; RESOLVED позволяет восстановить состояние без
повторного модельного решения. Текст proposal выдаётся только прежним отдельным
разрешением, Backend сохраняет проверку кандидата/Policy перед положительным исходом.

Обе проекции используют private TLS, ar2 method/path/raw-body hash/nonce/expiry,
no-store и новые явно разрешённые Plan v2 assignments. Старые назначения автоматически
не расширяются. Manager/Worker не получают DB credentials, Platform-role не получает
прямой domain SELECT/DML. Новые Temporal signals не вводятся: существующий NCP-29
signal несёт лишь eventId; назначенные Activities — refs-only, полный текст вне history.
Платные Activity retries запрещены; недоступная Policy/evidence даёт ожидание/отказ.

Approval варианта A разрешает DOC-089v1.2, DOC-090v1.1, соответствующие DOC-068/Registry/
manifest/зеркала, одну новую immutable Alembic revision action allowlist и реализацию
этих связей в G03. Публичный API, бизнес-цели, полномочия human approval, model/data/egress/
budget и release/deployment approval этим не меняются. Числовые бизнес-defaults не вводятся.

**Вариант B:** оставить обе связи выключенными и G03 IN_PROGRESS, без утверждения
штатного S22/S24 runtime исполнения. Остальные разрешённые части можно проверять.

Приёмка: approved Task/Plan DAG только текущей Operation, stale Task/Context/Definition/
Policy, foreign/cross-project selectors и eventId, content/byte/secret/Unicode negative
cases, неподдерживаемое evidence, неизменная tuple без повторного modelcall, event replay/
RESOLVED без второго решения, typed Manager reasoning, собственный Gate производного
Run, refs-only history/native exact binding, legacy replay, независимое security review/CI.

## NCP-31 — Восстановление ссылки Result после потери Temporal receipt

**ACCEPTED владельцем · вариант A · 2026-11-27 · G03 S25.**
Владелец явно утвердил вариант A и перечисленные canonical обновления в текущей сессии.
Design approval не заменяет runtime verification или допуск модели.
 Действия NCP-30 требуют известного
`workerResultId`. Независимое review выявило допустимый сбой: Backend сохраняет
Result, но Temporal Activity завершается timeout/failure без доставленной квитанции.
Workflow знает точный назначенный WorkerRun, а ID уже сохранённого Result не знает.
Повторный платный анализ или произвольное перечисление Results для восстановления
не допускаются. Текущий NCP-30 не даёт полномочия выбирать ID вместо вызывающего.

**Вариант A — отдельное узкое чтение квитанции в DOC-091 v1.1.**

- Private POST `/internal/v4/operations/{operationId}/worker-result-receipt`;
  ar2 action `manager.read_worker_result_receipt`, только новые явно назначенные Plan v2.
- Вход: точные Workflow ID/Run, `workerRunId`, `workerDispatchAssignmentId` и
  `readinessEvaluationId`, уже известные Workflow из назначенной Worker Activity.
  Ни tenant/actor ID, ни параметры поиска, ни произвольный Result selector не принимаются.
- Backend связывает tuple с текущим parent assignment и Task/PlanItem этой Operation,
  native dispatch/start/input scope и immutable signed-submission provenance;
  повторяет current Policy/ACL в коротком tenant UoW. Platform/Manager не получают DB grants.
- Ответ `operationId,workerRunId,workerResultId` для единственного immutable Result
  этого Run либо компактный `WAITING` без payload. `no-store`; чужой scope — безопасный404.
  Сам ID не доказывает validation, independent QA или Manager acceptance.
- Назначенная refs-only Manager Activity вызывает это чтение после неоднозначного
  Worker Activity completion. Затем используются существующие два действия NCP-30.
  Никакого платного вызова, нового WorkerRun/grant или human approval чтение не создаёт.
- Новые Temporal signals не вводятся; восстановление — повторное чтение внутри Plan v2.
  Ошибка/недоступность даёт ожидание/отказ, не новый анализ. Старые истории сохраняются
  через тот же узкий versioned patch и отдельную проверку native Activity payload/receipt.

Approval варианта A разрешает эту additive private поверхность, DOC-091v1.1,
соответствующие DOC-068/Registry/manifest и зеркала, одну новую immutable Alembic
revision для action allowlist, implementation/tests в G03. Старые assignments не
расширяются автоматически; публичный API, business authority, egress/model/budget
и release permissions не меняются. Числовые business defaults не вводятся.

**Вариант B:** оставить сценарий fail-closed и документировать незавершённую
автоматическую сверку результата; G03 S25 не объявлять VERIFIED/DONE.

Приёмка: committed Result + lost/failed Temporal receipt без второго modelcall;
WAITING без Result; foreign tenant/Operation/Run/dispatch/Gate/Workflow, revoked
assignment/Policy, checksum mismatch, payload secrecy, idempotent refs-only replay,
legacy workflow/native authorization compatibility. Независимые security review,
общие gates и Linux CI сохраняются.

## NCP-30 — Назначенное рассмотрение результата Worker в Manager Runtime

**ACCEPTED владельцем · вариант A · 2026-11-26 · G03 S25.** В текущем поручении
владелец явно утвердил вариант A и соответствующие canonical contract,
DOC-068, Registry и manifest. Разрешена реализация описанного scope;
design approval не означает runtime verification или допуск модели.

**Проблема.** DOC-002 §9 разделяет независимую QA, Manager orchestration
acceptance и human approval. В Backend уже есть `record_worker_verification`,
`record_manager_rework_review` и `materialize_rework_run`, принимающие доверенные
факты Manager. У штатного Manager Runtime нет разрешённого способа получить
результат и вернуть такие факты: DOC-089 v1.1 разрешает только dispatch/readiness,
DOC-090 v1.0 — только рассмотрение заявки координации. Использовать их для
WorkerResult или подставлять `ManagerVerification(passed=True)` нельзя.

**Рекомендуемый вариант A: два отдельных подписанных действия точного Plan v2.**

| Private POST | Новое действие | Ограниченный scope |
|---|---|---|
| `/internal/v4/operations/{operationId}/worker-result-review-input` | `manager.read_worker_result_review` | Один назначенный WorkerRun, его точный immutable Result, критерии из утверждённого PlanItem, допустимые evidence refs и уже записанные независимые QA findings |
| `/internal/v4/operations/{operationId}/worker-result-review-decision` | `manager.record_worker_result_review` | Одно неизменяемое решение по точным Result/Context/Review refs, без записи произвольных статусов или выдачи grant |

Оба запроса используют действующие TLS, ar2, nonce и body hash. Назначение,
tenant, Workflow ID/Run и Operation сверяются на сервере, действия добавляются
только в **новые** назначения Plan v2. Старые назначения и DOC-089/090 не
получают новые полномочия. Доверенный Backend сначала авторизует чтение/запись,
а затем повторно проверяет Policy и версии в коротком tenant UoW. Platform
DB-role не получает SELECT/UPDATE по доменным таблицам; Runtime не получает
credentials БД. Общие списки, поиск и произвольный выбор Result исключены.

Чтение принимает `workerRunId` и `workerResultId` внутри точного назначения.
Backend проверяет lineage к утверждённому PlanItem этой Operation, текущую фазу
review и ACL/classification каждого возвращаемого объекта. Возвращается
ограниченная проекция, её hash и версия review; полные prompts, hidden reasoning,
секреты и raw provider responses исключены. Содержимое источников выдаётся только
по отдельному действующему разрешению, в пределах существующего byte budget.
Blind-first disclosure независимого QA сохраняется: эта команда не раскрывает
авторский Result самому QA до разрешённой стадии и не заменяет findings QA.

Запись принимает `decisionId`, hash/version прочитанной проекции, точные
`workerRunId`, `workerResultId`, `contextPackageVersionId`, nullable `qaReviewId`,
исход `ACCEPT_FOR_ORCHESTRATION | REQUIRE_REWORK | ESCALATE`, evidence refs,
ограниченный rationale и фиксированные reason codes. Сохранённый actor берётся
из service assignment, не из тела. Backend сам вычисляет verification status
по сохранённым QA/риску/политике; переданный Manager исход его не переопределяет.
Для UNKNOWN обязательная QA сохраняется, disagreement без доказанного LOW
не разрешается Manager самостоятельно. `ACCEPT_FOR_ORCHESTRATION` не означает
human approval, утверждение требования, Artifact или Baseline. При недоступной
QA результат остаётся unverified/blocked. Требование доработки создаёт отдельный
Run существующим Backend producer с собственными Context/grant/budget/Gate.

Решение, audit и необходимые доменные события фиксируются атомарно. Точный
повтор `decisionId + fingerprint` возвращает прежнее решение; изменённый повтор,
устаревший Result/Review/assignment и несоответствие Policy отклоняются. Temporal
получает только ID решения/результата и компактный исход; текст рассмотрения
остаётся в PostgreSQL. Новый Temporal signal этим предложением не разрешается:
доставка использует действующую назначенную Activity и повторное чтение в Plan v2.

**Альтернатива B.** Оставить новые Runtime actions выключенными и проводить
рассмотрение только доверенным Backend/human механизмом с отдельным согласованным
источником решения. Это не завершает требуемую штатную Manager цепочку G03.

**После owner approval:** отдельный версионированный canonical private contract,
новая редакция DOC-068, Registry/manifest и зеркала; затем реализация в G03.
Конкретные bounded limits задаются явной конфигурацией, без новых численных
бизнес-порогов. Сохранение публичных API и старых private путей обязательно.

**Приёмка:** cross-project/foreign Result, подмена source/QA/Context, отзыв
assignment или Policy между чтением и записью, повтор/изменённый повтор,
параллельные решения, stale projection, mandatory QA отсутствует/FAIL,
UNKNOWN disagreement, blind-first disclosure, откат audit, отсутствие текста
в history/logs и новый rework без собственного Gate. Linux CI и независимые
security/profile review сохраняются. Предложение не утверждает model profile,
данные/egress, бюджет или release/deployment.

## NCP-29 — Доставка уведомления о координации в Plan v2

**ACCEPTED владельцем · рекомендованный вариант · 2026-11-25 · G03 S24.** NCP-24 допускает доверенное
уведомление о сохранённой заявке с одним идентификатором события.
Native авторизация Temporal сейчас различает подтверждённую отмену и
пробуждение Worker dispatch по NCP-26. Полномочие доставки новой заявки
в точный Plan v2 не задано. Backend уже может определить маршрут по
сохранённому ID события и текущему назначению.

Рекомендуемый вариант — отдельный versioned тип уведомления для
активного Plan v2, привязанный к единственному исходному
`worker.coordination.requested` v1 и точным namespace, assignment и
Workflow Run. В history хранится только ID события. Доверенный отправитель
повторяет отправку с устойчивым ID, native auth-control проверяет запись,
а Manager повторно проверяет права доступа по DOC-090 после разрешения
маршрута. За пределами этого пути действуют прежние permissions
и отдельный Gate любого производного Run.

Альтернатива — доверенная доставка через отдельную Backend очередь
рассмотрения. Вариант требует определить жизненный цикл получения и
подтверждения, новый private контракт и точную привязку к активному
Manager assignment.

Приёмка покрывает повтор, отозванное или замещённое назначение,
ошибочный namespace или Workflow Run, уже решённую заявку, потерю
подтверждения доставки и отсутствие содержимого заявки в history.

## NCP-28 — Защищённый первый вход Worker для доработки

**ACCEPTED владельцем · рекомендованный вариант · 2026-11-25 · G03 S23/S25.** DOC-002 §9 требует
новый WorkerRun для rework. DOC-007 и DOC-006 §4 задают закрытый перечень
`runPurpose` без `REWORK`. Существующий защищённый первый вход PRIMARY
проверяет отсутствие родительского запуска и номер первой попытки.
Вход INDEPENDENT_QA предназначен для отдельного blind-first Review.
Точная lineage нового rework Run и отдельная оценка Gate в Backend
уже возможны. Не определена форма выдачи входа такого Run.

Рекомендуемый вариант — закрепить за rework производный
`PRIMARY` с обязательным `parentWorkerRunId`. Точное решение сверяется
по внутренней lineage, а ContextPackageVersion, Task, критерии, Gate,
модельный допуск, grant и бюджет берутся только из нового назначения.
Связь должна перепроверяться при выдаче и повторном чтении закреплённого
конверта. Внешние формы DOC-088 и публичный API сохраняются. Требуется
уточнение DOC-006/DOC-007 и проверка правил native dispatch, replay и
budget. Исходные полномочия, результат и QA evidence не наследуются.

Альтернатива — новый версионированный `runPurpose: REWORK`.
Потребуются отдельные compatibility и replay проверки для точных
закреплённых версий DOC-007/DOC-088 и runtime.
Приёмка покрывает неправильное решение или родителя, чужой tenant,
закрытую Operation, свежесть собственного Gate, отдельные бюджет и grant,
точный повтор и отсутствие исходного результата в новом входе.

## NCP-27 — Передача решения Manager для первичного допуска Worker

**ACCEPTED владельцем · рекомендованный вариант · 2026-11-25 · G03 S22/S23.** DOC-002 §2 поручает Manager
выбор Worker. OD-22 требует его оценки по точным Task/Plan/Context
и evidence. DOC-085 разрешает `plan-tasks` материализовать утверждённые
задачи и вернуть OperationStatus. DOC-089 читает только уже готовое
назначение. Для штатного producer нужен авторизованный способ передать
решение Manager между материализацией задач и проверкой Backend.

Рекомендуемый вариант — отдельная версионированная private команда
передачи оценки Manager и предложенной версии WorkerDefinition.
Запрос относится к одной одобренной PlanItem в активном Plan v2.
Backend связывает ar2, nonce, assignment и Workflow Run с точной версией
Task, PlanVersion, ContextPackageVersion и evidence. Он валидирует scope,
доступ к источникам и актуальность решения. Повтор того же решения
возвращает ссылку на сохранённый immutable факт, а изменение требует
нового решения. Gate, grant, бюджет, lease, dispatch и допуск первого
старта остаются командами доверенного Backend с отдельной Policy.
В Temporal history передаются компактные ссылки.

Альтернатива — версионированное доверенное хранилище решений с отдельной
доставкой из Manager и чтением в Backend. Ей потребуются согласованные
права записи, reconciliation доставки и схема тех же точных привязок.
Обе схемы требуют уточнения карты DOC-068, private контракта, Registry и
manifest. Публичная поверхность не требуется.

Приёмка включает чужую Operation/попытку/tenant, отклонённый PlanItem,
утративший актуальность Context/ACL/Policy, ошибку оценки, повтор после
потери ответа, отсутствие гранта при одном лишь решении Manager и
повторную сверку перед первым DOC-088 `READ_INPUT`.

## NCP-26 — Пробуждение и повторное чтение dispatch в Plan v2

**ACCEPTED владельцем · 2026-11-25 · G03 S23.** В приватном чтении по NCP-23 допускается
записать READY в Temporal history. Если grant, Gate или lease теряют
актуальность после READY, native auth-control отвергает команду schedule.
До нового доверенного события replay снова получает тот же READY.
После исчерпания окна опроса штатный Plan v2 ждёт сигнала отмены.
Текущий native ingress разрешает `request_cancel` только для реальной
отмены. Сверка после ACK обрабатывает терминальные исходы.

Рекомендуемый вариант. Расширить native ingress и контракт Plan v2
одним сигналом от доверенного Backend для повторного приватного чтения.
Сигнал привязан к точной Operation, assignment и Workflow Run, допускается
по текущей доменной записи и ключу дедупликации. Его эффект ограничен
пробуждением и инвалидированием ещё не запланированного READY.
Он не содержит Worker envelope, grant либо входных данных. Получение
сигнала не является допуском. Новое чтение выполняется с новым ar2 nonce.
Native проверка schedule, receipt и первый Gate остаются обязательными.
Доверенный Backend публикует событие при появлении готовой работы или
при сохранённой сверке устаревшего READY с отсутствующим стартом.
Доставка повторяется идемпотентно. Отозванный Plan assignment нельзя
пробудить. Для старых историй без сигнала порядок команд сохраняется.

Альтернативы. Постоянный опрос увеличивает историю и не меняет уже
записанный READY после отказа Workflow Task. Завершение с последующим
запуском другого Workflow Run требует нового допуска, восстановления
связей назначения и отдельного контракта переноса незавершённой работы.
До решения сохранён текущий fail-closed путь.

Приёмка перед включением. PostgreSQL и native Temporal воспроизводят
READY → отзыв до schedule → отказ → доставка сигнала → повторное чтение.
Отдельно проверяются ожидание после окна опроса, дубликат и чужой Workflow
Run, отмена, устаревший сигнал и одновременная фактическая выдача Activity.
Повтор не выдаёт новый Run или grant и не запускает уже выданный Run.
History содержит только компактную ссылку и восстанавливается replay.
Точные schema, роль публикатора и поведение в момент отзыва фиксируются
в versioned private contract после решения владельца.

## NCP-25 — Единственное событие подтверждённого старта WorkerRun

**ACCEPTED владельцем · вариант A · 2026-11-25 · G03 S23.** DOC-055 v1.7 §C различает
`STARTING` без подтверждённого начала исполнения и `RUNNING` с таким
подтверждением. DOC-061 §6–8 связывает `worker_run.started` с фактическим
стартом и атомарной записью проекции, истории и Outbox. Текущий доверенный
путь `start_worker_run` пишет `worker_run.started` при переходе в `STARTING`.
`worker_run.resumed` относится к возобновлению исполнения после ожидания.
Штатные резерв бюджета Worker и приём Result требуют `RUNNING`.

Вариант A, рекомендованный. Для нового защищённого входа публиковать один
`worker_run.started` при подтверждении первой точной Activity и фиксации
`RUNNING`. В событие входят утверждённые ссылки на Gate, Workflow и
WorkerDefinition. У ранее записанного `STARTING` сохранять оригинальную
историю и отдельно согласовать reconciliation. Повтор `READ_INPUT`
возвращает тот же immutable envelope и доступный Result ID.

Вариант B. Сохранить опубликованный факт допуска и утвердить отдельное
каноническое событие подтверждения исполнения с правилом обработки
старых строк. Потребуются явная версия схемы, Registry/manifest и проверка
потребителей OpenAPI/AsyncAPI и Outbox.

Оба варианта используют действующий NCP-22 и требуют актуальные ar2,
receipt, Gate, grant, Policy и проверку отмены. Критерии приёмки включают
отзыв и смену попытки, повтор и конкуренцию, откат проекции при ошибке
истории или Outbox, сохранение ранее опубликованных событий и сквозной
прогон PostgreSQL с native Temporal. Отдельного действия Worker не требуется.

## NCP-24 — Чтение и решение по заявке координации в Manager Runtime

**ACCEPTED владельцем · отдельные private actions · 2026-11-25 · G03 S24.** DOC-006 требует показать
сохранённую заявку Manager и принять отдельное содержательное решение.
DOC-008 уже описывает `aires.worker.coordination.requested.v1`. Событие
предоставляет метаданные заявки. Текущая карта действий DOC-068 и
контракты DOC-084/085/086 охватывают другие команды Manager. NCP-23
относится к выдаче `WorkerDispatch`.

Предлагаются отдельные версионированные private actions для чтения
одной заявки `REQUESTED` и передачи решения по её точной версии.
Допуск связывается с активным Plan v2, серверным assignment и точным
Workflow Run. Backend проверяет ar2, nonce, текущую Policy для действия,
tenant, ACL исходной заявки и каждого предоставляемого input ref.
Backend учитывает неизменяемую запись ранее принятого решения и допускает
выдачу текста заявки по проверенной классификации и правилам redaction.
Доверенный сигнал о наличии
заявки может содержать только идентификатор сохранённого события.
Backend проверяет право чтения вновь при извлечении. Запись решения
идемпотентна и относится к точному immutable запросу. Policy проверяет
доступ отдельно до выдачи нового назначения.

Альтернатива — оставить чтение и запись решения в доверенном Backend,
передавая Manager только связанную с активным Workflow задачу на решение.
Тогда потребуется утвердить точный private контракт такого обмена и
полномочие Backend-публикатора. Для обеих схем требуются обновление
DOC-068 и private контракта, exact routing, отказ чужому Workflow Run,
проверки отмены/устаревания и идемпотентности. Заявка и сообщение о ней
сами по себе подтверждают только запрос на рассмотрение.

## NCP-23 — Передача готового Worker dispatch в Plan v2

**ACCEPTED владельцем · private read · 2026-11-25 · G03 S22–S25.** NCP-22 разрешает Backend
оформлять назначение и планировать Worker Activity в защищённом Plan Workflow.
Действующая команда Manager `plan-tasks` из DOC-085 возвращает только
`OperationStatus`. Дополнение v1.3 к DOC-068 v1.8 исключает выдачу grant
и запуск Worker из её scope. DOC-088 обращается к уже назначенному WorkerRun. Нужен отдельный
путь передачи точных ссылок штатному Plan v2.

Предлагается отдельная версионированная внутренняя команда чтения готового
назначения для уже привязанного активного Plan v2. Backend самостоятельно
подготавливает grant, Gate и lease по действующим правилам, проверяет
предшественников и сохраняет назначение. Manager получает ровно один
готовый dispatch либо типизированный ответ ожидания с безопасным кодом.
У запроса — точные Operation/Assignment/Workflow Run, подпись ar2, nonce
и серверная проверка привязки. В ответе — пять существующих UUID
`WorkerDispatch`, без Context, model profile, подписанных grant payload
и полномочий создавать назначение или запускать Worker напрямую.

Альтернатива — отдельное доверенное сообщение в связанный Plan v2
с теми же ссылками через Temporal. Для неё требуются утверждение нового
signal, право Backend-публикатора, проверка ingress и replay. Обе
альтернативы сохраняют действия NCP-22 и приёмку первого старта.

Затрагиваются DOC-068, версионированный private контракт Manager,
Registry/manifest, native auth-control и replay. До включения — отказ
Plan v1, cross-tenant и чужим Workflow Run, отменённой Operation,
устаревшим Gate/grant/lease, отсутствие действий из Worker queue,
повторы полученного назначения и проверка полного цикла.

## NCP-22 — полномочия защищённого Worker dispatch и Platform API

**ACCEPTED владельцем, вариант A · 2026-11-24 · G03 S22/S23.** Владелец
согласовал отдельную Backend-роль и предложенный путь запуска
в `PlanExecutionWorkflow`. NCP-21 утверждает семь действий
DOC-088 для уже назначенного WorkerRun. DOC-068 v1.7 ограничивает действующую
роль Platform API ранее утверждёнными операциями. ADR-129 §3.3 требует
уточнить карту ролей и версионированный внутренний контракт до расширения
полномочий. В действующем native режиме защищены Manager queue и receipts,
привязанные к Operation и Workflow Run.

**Утверждённый scope.** В защищённом `PlanExecutionWorkflow` разрешить
один тип Worker Activity в `ai-res-workers`. Backend проверяет точные
Task, WorkerRun, WorkerDefinition, ContextPackage, Gate, dispatch lease,
Run grant, Workflow Run и Activity. Native auth-control проверяет
привязку при планировании команды и сохраняет receipt фактической выдачи.
Worker identity может опрашивать только свою Activity queue и отправлять
heartbeat, завершение, отказ или отмену по точному receipt. При входе в
Activity Backend повторно проверяет доступ и атомарно оформляет первый старт.

Для команд DOC-088 используется отдельная техническая роль Backend
`ai_res_worker_platform_api` с точечными EXECUTE на проверку назначения,
допуск старта, чтение входа и запись Notice/Result. Роль действует
с проверенной Worker identity, ar2/nonce, tenant scope, текущими Policy,
Gate и grant. Native auth-control получает узкие действия для проверки
команды и записи/проверки receipt. Выдача и отзыв grant остаются
у доверенного Backend с независимой Policy. Checkpoint storage использует
права `ai_res_checkpointer` по ADR-036. Изменения ограничены приватными
границами. Отдельный допуск профиля, данных и расходов сохраняется.

Альтернатива — точечные EXECUTE в существующей Backend-роли Platform API
с общей границей SQL-полномочий Manager и Worker. Отдельная роль ограничивает
эффект ошибки в одном из этих контуров. До проверки native Worker producer
остаётся закрыт. Для приёмки нужны DOC-068, версионированный private
контракт, Registry/manifest и проверки неверных очереди, identity,
receipt, tenant, состояния Gate/grant и повторной доставки. Полный
Activity-entry test должен пройти на связке PostgreSQL и native Temporal.

## Решение по NCP-04 · 2026-11-24

**ACCEPTED владельцем.** DOC-007 v1.1 переведён в BASELINED с сохранением
формата Envelope, Notice и Result. Для нового Run Backend выбирает output
schema по версии WorkerDefinition. Gate фиксирует хеш точной схемы,
версии определения и wire contract. При выдаче lease и сохранении
результата Backend разрешает только совпадающую версию. Готовность runtime
определяется по отдельным проверкам S22/S23.

По делегированию владельца закреплено прикладное правило ADR-191 для
G-134. Запись `FACT`, `SOURCE_ASSERTION` или `CONCLUSION` требует хотя бы
одну ссылку из доступного данному WorkerRun контекста. Manager и QA
проверяют, достаточно ли материалов для конкретного вывода.

## NCP-21 — узкий внутренний контракт Worker Runtime

**Scope ACCEPTED владельцем, 2026-11-24.** Worker Runtime получает строго
назначенный вход и может писать Notice, Result и checkpoints собственного
WorkerRun через приватный Platform API. Каждое действие требует текущие
Gate и grant. Checkpoint thread выводится из WorkerRun, а backend проверяет
назначение, nonce и права. Допуск ограничен указанным Run и действиями.

DOC-088 v0.1 **WORKING** описывает семь методов под `/internal/v1/worker-runs/`.
Подпись ar2 использует отдельные Worker keys и audience `WORKER_PLATFORM_API`.
Для pending writes сохраняются graph task ID и индекс записи. Размеры,
границу списка, хранилище, auth scopes и настройку transport проверяет S23
до подключения. Оформление контракта не является runtime acceptance.

## NCP-20 — события и представление ошибок ReadinessEvaluation

**ACCEPTED владельцем, 2026-11-24.** DOC-061 §14 требует отдельные факты
`readiness_evaluation.requested`, `completed`, `blocked`, `stale` и
`evaluator_error`. DOC-008 v1.6 описывает три legacy-события
`aires.readiness_gate.*` с `gateResultId`. Событие
`com.aires.worker_run.created.v1` из реестра состояния WorkerRun также
требует схемы (NCP-11). Для legacy-события создания существует отдельный
контракт `aires.worker.run.created.v1`.

Решение владельца и реализация:

- Добавить в DOC-008 каноническое `com.aires.worker_run.created.v1` по
  действующему envelope ADR-054 и пять `com.aires.readiness_evaluation.*.v1`.
  У событий оценки собственный ID агрегата, sequence и версия. Данные
  ограничены tenant/project/operation/task/run refs, ID и номером оценки,
  безопасными кодами, outcome/status и хешем снимка по событию. Для `stale`
  допускается ссылка на следующую оценку. `evaluator_error` несёт код
  причины без outcome. История WorkerRun связывает оценку отдельным
  `worker_run.gate_evaluation_completed`. Legacy-типы и смысл `gateResultId`
  по ADR-023 сохраняются для совместимости.
- Уточнить DOC-056 и DTO истории DOC-050. При `COMPLETED` outcome и
  `evaluatedAt` обязательны и содержат реальные значения. Для
  `EVALUATOR_ERROR` outcome равен `null`, а `evaluatedAt` содержит реальное
  время оценки, если оно известно, или `null`. Номер, ID и порядок оценки
  сохраняются. DOC-050 v1.4 добавляет тип
  `application/vnd.aires.readiness-history.v1+json` на существующий маршрут
  с cursor/limit. Legacy JSON сохраняет прежнюю схему. Страница с ошибкой
  при запросе legacy представления отвечает 406. DOC-056 v1.1 описывает
  nullable-поля отдельно от v1.0.

Вариант с legacy-событиями покрывает completed/blocked/stale и оставляет
requested и evaluator_error без контракта. Проекция ошибки как `BLOCKED`
с подставленным временем меняет смысл диагностики. Приёмка покрывает обе формы DTO, регистрацию и
доставку всех новых типов, совместимость старых сообщений, tenant ACL,
повтор доставки, порядок и отсутствие чувствительных данных.

## NCP-19 — передача защищённой записи Outbox в Backend

**ACCEPTED по поручению владельца продолжить реализацию NCP-19 после
описания точного scope.** ADR-129 закрепляет полномочия в Backend и отделяет
роль доставки Outbox от доменной записи. В сетевом стенде эти части
связаны внутренним вызовом. Штатному запуску в отдельных процессах
нужен проверяемый переход между ними.

Принят приватный ar2-вызов от существующей identity
`OUTBOX_DISPATCHER` с отдельным audience и nonce. Диспетчер передаёт
только точные строку Outbox, владельца lease, номер попытки и поколение
replay. Namespace допускается конфигурацией identity. Backend читает
саму запись через узкую функцию по действующему lease, завершает чтение
и вызывает существующие защищённые Start либо Cancel. Ответ ограничен
исходом доставки. Run ID и тело события из внешнего запроса не принимаются.
Backend получает Run через native Start с уже утверждённой проверкой
исходной истории и фиксирует его после повторной проверки назначения.
Обычная fencing-проверка подтверждения Outbox сохраняется при позднем
ответе. Temporal auth-control остаётся отдельным metadata-only входом.

Роль Outbox сохраняет текущий SQL-допуск. Backend получает только
EXECUTE узкого чтения активного lease. Общий SELECT Outbox,
произвольная мутация назначения и передача API credentials
диспетчеру исключены. Scope закреплён в DOC-087 и DOC-068 v1.7.
Проверки охватывают неверный namespace и identity, отзыв, истёкший lease,
повторного signed request, потери ответа после Start и отсутствия
Temporal RPC в открытой DB-транзакции. Вариант с общим процессом и
двумя DB credentials расширил бы область компрометации диспетчера.

## NCP-18 — версия состояния Epic для Manager

**ACCEPTED по делегированию владельца, 2026-11-21.** DOC-002 §7 требует связывать существенное решение Manager с
версией состояния Epic. ADR-165 даёт Backend восстанавливаемую проекцию.
DOC-086 v0.4 закрывает shape, а Platform role по DOC-068 и миграции
0040 видит только назначенное взаимодействие и колонки текущей команды.

Выбрана отдельная версия private ответа для точных активных
назначения, Epic и Run. Backend формирует минимальный набор разрешённых
метаданных существующей проекции, фиксирует версию фактически переданного
снимка и связывает её с новым Proposal. Разрешены статус Epic и его
версия, статус назначенной Operation, отметка об открытом вопросе и
последовательность журнала, статус решения и номер версии Plan,
счётчики Task по статусам. Точное описание выдачи и минимальный SQL-допуск
фиксируются в DOC-086/DOC-068 до подключения. Передача истории ответов
по-прежнему требует отдельного доказательства Policy, ACL и классификации
по NCP-14. Прямой доступ Manager к PostgreSQL, исходникам и истории
других Epic не требуется.

Проверки должны подтвердить отказ для чужого или отозванного назначения,
ограниченный payload, отсутствие source text, сохранение v0.4 и повтор
записи Proposal с той же версией. [Решения владельца](../DECISIONS_PENDING.md#g02--s20--передача-версии-состояния-epic-в-manager).

### Редакции DOC-086 v0.5 и DOC-068 v1.6

После поручения продолжить подключение выпущены
[DOC-086 v0.5](../../architecture/AI_RES_Platform_Internal_API_v0.5.yaml)
и [DOC-068 v1.6](../../architecture/AI_RES_PostgreSQL_Migration_and_Access_Strategy_v1.6.md).
Registry и manifest v1.8 фиксируют редакцию дизайна.

DOC-086 v0.5 добавляет два приватных POST по путям
`/internal/v5/operations/{operationId}/manager-input` и `/manager-draft`
под тем же префиксом. Подпись ar2 привязана к точным пути, действию и
хешу тела. Вход чтения содержит `workflowId` и `workflowRunId`. Ответ с
`Cache-Control: no-store` содержит `operationId`, текущее назначенное
`message`, серверный UUID `contextVersionId` и закрытый объект `epicState`.
Его поля ограничены `epicVersion`, `epicStatus`, `operationVersion`,
`operationStatus`, `questionSequence`, `hasOpenQuestion`, `planVersion`,
`planDecision` и `taskCounts`. Значения статусов используют действующие
словари агрегатов, счётчики неотрицательны, поля отсутствующего плана
равны null. Запись использует прежние поля черновика и обязательный
`contextVersionId`. Manager получает контекст внутри Activity, а в
Workflow History сохраняются существующие компактные результаты.
Действующие маршруты v0.3 и v0.4 и их shape сохраняются.

DOC-068 v1.6 разрешает Platform API вызов фиксированной Backend-функции
формирования снимка и булевой проверки его ссылки. При формировании
проверяются tenant, действие, действующее назначение, точные Operation
и Workflow Run, стадия RUNNING и принадлежность Epic взаимодействию.
Миграция 0052 атомарно сохраняет первый снимок назначения и аудит выдачи.
Повтор того же Run возвращает сохранённую версию. Нужны неизменяемая
таблица с FORCE RLS, ограниченная проверка ссылки при записи Proposal
и INSERT только нового столбца ссылки в роли существующей команды
черновика. Ссылка проверяется на точность назначения и Run и участвует
в SHA-256 новой версии Proposal. После выдачи снимка попытка записать
черновик прежним маршрутом отклоняется; существующие записи и назначения
без выдачи сохраняют прежний путь. Manager Runtime сохраняет только
приватный ar2-доступ. Модель доступа к широким исходным таблицам и
допуск текста истории вопросов остаются за действующими правилами.

## NCP-17 — наблюдение G-107 после ACK

**ACCEPTED по делегированию владельца, 2026-11-20.** ADR-151 и миграция 0047
допускают Describe точного назначенного Manager Run до ACK. Для G-107 выбран отдельный
служебный допуск исключительно к статусу точного связанного Manager или
Plan Run, включая после ACK. Scope подтверждается по namespace, workflow ID,
Run ID, типу назначения, операции и проекту. Допуск не предоставляет History,
list, отмену, доступ к содержимому результата и изменение Operation.

Выбран отдельный ограниченный допуск в DOC-068 v1.5. Действие ADR-151
сохраняет исходный scope. Проверки
покроют чужой Run, namespace, назначение, роль, статусы до/после ACK, отзыв
и недоступность authorizer. До реализации сверки доменные эффекты должны
быть установлены отдельным доказательством. Терминальный Temporal status
и отсутствие Manager draft сами по себе такого доказательства не дают.

[Решение и границы](../DECISIONS_PENDING.md#g02--s20s21--наблюдение-g-107-после-ack).

| ID | Документ(ы) | Причина | Предлагаемое изменение | Альтернативы | Последствия | Затронутые тесты | Связанные ADR |
|---|---|---|---|---|---|---|---|
| NCP-17 | DOC-068, ADR-151, native auth-control | G-107 требует сверки точного Run после ACK | Изолированный допуск к статусу Manager/Plan Run | Сохранить текущий только Manager до ACK | Узкий дополнительный служебный доступ | Exact Run, tenant, workflow purpose, ACL, audit и отказ History | ADR-129, ADR-151 |
| NCP-01 | Implementation Spec v1.22 → v1.23 (DOC-041); Registry | §2 и исторические addenda ссылаются на устаревшие версии; порядок инкрементов содержит циклы C1–C8; нет этапов Auth/Policy, Rules, Requirements approvals, UI; operation_type/check_code registries — WORKING | Синхронизировать §2 с Registry v4.1; добавить addendum v1.23 с последовательностью S00–S39 (или ссылкой на неё) и правилом разделения Inc.5/7/8/20/22; зафиксировать начальный operation_type registry (ADR-013) и механизм check_code registry | Оставить Spec как есть (Addendum v1.22 уже даёт приоритет Registry) | Устраняет двусмысленность для будущих сессий | — | ADR-010, ADR-013 |
| NCP-02 | DDL v1.0 (DOC-065, WORKING); Physical Model v1.2 (DOC-064) | Нет DDL для `agents.worker_results`, `audit.audit_events`, `work.task_dependencies`; DDL предполагает brownfield; Roles SQL ссылается на отсутствующую таблицу | Выпустить DDL v1.1 по фактическим Alembic ревизиям S05–S06; описать greenfield-профиль и правило создания Operation для `createTask` (ADR-012) в DOC-064 §8 | Оставить DDL как design snapshot | Синхронизация design ↔ реализация | PERSIST-*, drift check | ADR-011, ADR-012, ADR-016 |
| NCP-03 | Persistence Blueprint v1.0 (DOC-072) §5, §6 | Цепочка PDB-0003/0008/0009 избыточна в greenfield | Добавить greenfield-вариант: создание `work.tasks` с конечными ограничениями, PDB-0008 = N/A | — | Нет | PERSIST-001 | ADR-011 |
| NCP-04 | Worker Contracts v1.1 (DOC-007, WORKING) | Нужен BASELINED контракт до VERIFIED S14/S23 | По итогам S14 — v1.2 с финальными полями и перевод в BASELINED | Оставить WORKING | Стабильность контракта | S14 4 точки валидации | ADR-021 |
| NCP-05 | AsyncAPI v1.6 (DOC-008) | `gateResultId` → `readinessEvaluationId` (DOC-055 §3.2) | Новая major версия Gate-событий | — | Consumers обновляются | Contract tests событий | ADR-023 |
| NCP-06 | Public API v1.3 (DOC-050, WORKING) | **Расширен по PREP review (ARC-1):** кроме auth нет endpoint/event для approve плана и требований, review/publish артефактов, Baseline/CR, impact, retrieval, connectors, decisions — перечень по этапам S07, S21, S26, S28–S31, S36 составляется до решения OD-09. Нет login/logout/MFA маршрутов (DOC-023); Task без `operationId`; нет approval-команд требований; 24 Spectral warning `operation-description` | v1.4: auth endpoints по DOC-023; additive `Task.operationId`; approval команды DOC-003; descriptions | Internal контракт вне OAS | Публичный контракт расширяется additive | schemathesis | ADR-012. **S07:** auth-маршруты (login, logout, csrf, password, MFA) уже спроектированы и реализованы в overlay `contracts/openapi/extensions/identity_auth.yaml` (WORKING, ADR-063); формализация в v1.4 остаётся за владельцем, статус NCP — PROPOSED |
| NCP-07 | Registry v4.1 → v4.2 | Отразить принятые NCP | Обновить версии/статусы | — | — | manifest SHA-256 | ADR-009 |
| NCP-08 | Public API v1.3 `createTask` (DOC-050), DOC-055 §2.5, DOC-064 TX-03 | `createTask` отвечает 201 без `operationId`; команда, создающая Operation, обязана отвечать 202+Location; Task вне PlanVersion даёт исполнение без одобренного плана | Зафиксировать: Task создаётся внутри активной Operation после включения в одобренный PlanVersion; additive `Task.operationId`; решить 201 vs 202 для proposal; политика rework после terminal Operation (новая Operation + `derived_from_task_id`) | Новая root Operation на каждый createTask (отозвано в ADR-012) | Контракт createTask; S21 | createTask вне Operation; rework после terminal | ADR-012, ADR-034 |
| NCP-12 | Authentication v1.1 §4 (rate limit) | Текст требует лимиты по account, source signal и глобальному порогу, но не говорит, отказывают ли ip/global | Уточнить: ip и global — сигнал и метрика, отказывают account и (account, ip) (ADR-071) | Жёсткие пороги при доверенном IP | Меньше риск DoS за прокси | Тесты throttle (режим сигнала) | ADR-071 (PROPOSED до решения владельца) |
| NCP-09 | Event Model v1.4 §4 (DOC-055) ↔ AsyncAPI v1.6 `OperationWorkerRunEventData` (DOC-008) | Event Model требует `data.eventType`; AsyncAPI не перечисляет его и запрещает лишние поля (`additionalProperties: false`) | Решить, где источник истины: либо убрать `eventType` из Event Model §4 (тип уже в CloudEvents `type`), либо добавить поле в AsyncAPI | Оставить расхождение | Contract tests событий, consumers | tests/contract/test_event_envelope.py | ADR-054 |
| NCP-10 | API Contracts v1.10 §Events (DOC-056) ↔ AsyncAPI v1.6 | API Contracts перечисляет `correlationid` и `traceparent` как атрибуты envelope; канонические сообщения AsyncAPI допускают только 9 атрибутов (`correlationId` — в `data`; `traceparent` не поддержан) | Привести API Contracts к AsyncAPI либо расширить AsyncAPI атрибутами `correlationid`/`traceparent` | Оставить | W3C Trace Context для событий (Observability) | tests/contract/test_event_envelope.py | ADR-054 |
| NCP-11 | State Machine v1.2 (`workerRunEventTypes`) ↔ AsyncAPI v1.6 | Тип `worker_run.created` есть в реестре State Machine, но канонического сообщения в AsyncAPI нет (36 моделей против 37 типов) | Добавить сообщение `com.aires.worker_run.created.v1` в AsyncAPI либо убрать тип из реестра | Оставить | Валидация события создания WorkerRun | `LISTED_BUT_NOT_MODELLED` в contract-тесте | ADR-054 |
| NCP-13 | Event Model v1.4 §15 ↔ AsyncAPI v1.6 | §15: consumers игнорируют неизвестные опциональные поля (аддитивное поле внутри major — non-breaking); AsyncAPI v1.6 закрывает каноническую схему (`additionalProperties:false`), и S10 отвергает такое событие как `SCHEMA_REJECTED` | Либо оговорить в Event Model, что для canonical envelope аддитивные поля требуют нового major, либо открыть `data.details` и `extensions` в AsyncAPI | Оставить как есть (текущее поведение S10) | Rolling-deploy без карантина при аддитивных полях | `test_contract_rejects_foreign_attributes…` | ADR-054, ADR-086, G-103 |
| NCP-14 | API Contracts v1.10 §7.2 / §9; Decision v1.6 §2.5 п.5 | §7.2 допускает внутренний Platform API, но не задаёт его контракт, аутентификацию вызывающих и capability; §2.5 п.5 ожидает QUEUED после подтверждённого scheduling, а у роли dispatcher нет записи в доменные таблицы (S11 ставит QUEUED→RUNNING первой Activity) | Включить контракт внутреннего Platform API (WORKING overlay `contracts/internal/…v0.1.yaml`) в нормативный пакет и уточнить, кто подтверждает QUEUED | Оставить overlay WORKING (текущее поведение S11) | Единый контракт Runtime↔Application Services; ясная семантика QUEUED | test_internal_platform_api (контракт↔маршруты) | ADR-088, ADR-089, G-109, G-110 |
| NCP-15 | Identity & Access v1.5 / PostgreSQL Migration & Access Strategy v1.1 (набор ролей); Infrastructure v1.7 §10.4 | Набор ролей БД BASELINED и не содержит роли для мониторинга; DOC-025 требует health/availability PostgreSQL, а серверные метрики (блокировки, соединения, размер) недоступны без учётных данных БД | Добавить роль `ai_res_monitor` (NOLOGIN-группа + login, `pg_monitor`, без доступа к доменным таблицам), отдельный секрет и сервис exporter'а в сетях `data` + `observability` | Оставить application-side метрики пула (текущее поведение S13); дать exporter'у существующую роль (расширение прав вне baseline) | Видимость PostgreSQL на сервере; новая учётная запись и поверхность атаки | runtime grants audit, `check_compose` (секреты), negative: роль не читает доменные таблицы | ADR-099, G-125 |
| NCP-16 | DOC-075 §3.2; DOC-076 §3/§7; DOC-078 §5; при выборе исключения — связанные API identity/schema, Registry и manifest | S16: immutable selection не подтверждён публичным API DeepSeek; rolling alias и fingerprint не закрепляют модель | Выбрать один из вариантов в разделе ниже; сейчас PROPOSED, baseline сохранён | A: получить provider evidence, сохранив baseline; B: точное исключение для Flash первого среза | B уменьшает гарантию воспроизводимости, требует явного owner/security решения и согласованного canonical update | Реальный identity/pinning test либо утверждённые drift/missing-metadata/reapproval tests; остальные S16 gates сохраняются | G-156; OD-01/OD-21; нового ACCEPTED ADR нет |

## NCP-16 — DeepSeek Flash и immutable model pinning

**ACCEPTED вариант B владельцем 2026-11-17; нормативная часть оформлена, runtime-реализация не выполнена.**

**NCP-16, решение владельца 2026-11-17: ACCEPTED вариант B только для DeepSeek Flash первого среза.** Нормативная развилка закрыта; DOC-075/076/078 v1.1 и manifest v1.3 фиксируют исключение. Управляемые версии AI RES неизменяемы; наблюдаемая provider identity отделена, drift блокирует результат и дальнейшие вызовы затронутого профиля до повторной человеческой приёмки. Скрытый drift/возврат прежней модели не гарантируются. Это документационное изменение: identity/admission/drift runtime NOT IMPLEMENTED/NOT VERIFIED, профиль/Bifrost не утверждены, платные вызовы не разрешены. G-156 сохраняет технические условия допуска; SLICE-01 и G02 не разблокированы автоматически. Доступ к кабинету DeepSeek есть, владелец может создать ключ в любой момент; значение ключа не получено/не подключено. Последующим прямым решением владельца установлен общий потолок 10 USD на технический прогон допуска Flash/Bifrost, включая retries/ошибки с возможным списанием. Это не целевой расход и не лимит на каждый запуск; SLICE-01 автоматически не включён. До вызовов подготовить минимальный план с актуальными тарифами/верхней оценкой и контролем остатка; ключ ещё не подключён. [ADR-128](ADR-128-flash-observed-identity-exception.md).

**История предложения до подтверждения владельца:** технический milestone S16 впоследствии закрыт прямым решением владельца (ADR-123); это не approval изменения гарантии. [Документальное evidence](../reviews/S16_MODEL_PINNING_POC.md), [отчёт](../increments/S16_bifrost_poc_provider_profile_REPORT.md). Решение о нормативном исключении — владелец/security owner лично. До решения действовали исходные DOC-075/076/078; теперь действуют их v1.1 с ограниченным исключением. Включение профиля по-прежнему BLOCKED до реализации admission/drift и остальных gates; технический S16 DONE. Переписка с поддержкой — возможный источник evidence варианта A, не обязательное условие закрытия этапа и не порученное внешнее действие.

Ожидается: alias для routing допустим, но evaluation/release используют immutable version, Run фиксирует фактическую identity. Наблюдается: публичная спецификация Chat API перечисляет aliases, changelog меняет модель за alias, fingerprint — metadata backend, не selector. Отсутствие публичного механизма не исключает частного endpoint/договора; такой механизм не продемонстрирован. Ни один платный запрос для этого вывода не выполнялся.

| Вариант | Конкретное действие и условие продолжения | Последствия |
|---|---|---|
| A — сохранить baseline | Получить от DeepSeek документацию/договорную гарантию вызова неизменяемого snapshot через endpoint/ID и провести минимальный реальный pinning test в разрешённом бюджете. Версия в профиле без такой гарантии не считается доказательством | Canonical гарантия сохраняется; возможность и срок неизвестны. До evidence профиль/приёмка заблокированы. Контакт с провайдером от имени владельца не разрешён автоматически |
| B — ограниченное исключение | Разрешить для первого среза только DeepSeek Flash через rolling alias с отдельной записью наблюдаемой identity; после явного решения согласованно обновить DOC-075 §3.2, DOC-076 §3/§7, DOC-078 §5, затронутые API identity/schema и Registry/manifest. В implementation ADR одного разрешения недостаточно | Прежнюю модель нельзя выбрать повторно; воспроизводимость прежнего запуска не гарантируется. Это ослабление BASELINED гарантии, а не реализация immutable pinning |

Принятые обязательные ограничения B (реализация/evidence ещё требуются):

- Отдельно хранить закреплённые версии профиля/config/prompt/tools и наблюдаемые provider/model metadata. Не записывать rolling alias или fingerprint как будто это immutable `pinned_model_version`; точные поля и совместимость спроектировать после решения.
- Фиксировать разрешённые request/response model IDs, fingerprint при наличии, время и provider request ref без prompts/payloads. Отсутствие или неизвестное значение обязательной identity metadata — отказ, а не выдуманная версия.
- Обнаруженный drift блокирует использование результата и последующие вызовы до новой оценки и человеческого утверждения профиля с аудитом. Первый вызов изменившейся модели уже мог быть обработан/оплачен: response-based detection не предотвращает его, не доказывает обнаружение всех смен весов и не восстанавливает старую модель.
- Никаких автоматических APPROVED, новых providers/fallback, self-grant, расширения данных/egress или бюджета. Pro остаётся CANDIDATE; лимит S16 10 USD и отдельная Bifrost/security приёмка сохраняются.
- Тесты: missing/unexpected model/fingerprint metadata, drift до передачи результата, блокировка дальнейших вызовов, отсутствие silent fallback, новая версия профиля/повторная приёмка, безопасные logs/traces/audit. Полная матрица DOC-076 §7, `pre-pr`, Linux CI и независимые review не отменяются.

Замена провайдера/локальная модель — отдельное решение при желании владельца, не часть принятого B. Local-model PoC не создаёт нового блокера первого среза (DOC-075 §3.1, DOC-076 §8 и решение Ollama-last). Решение владельца и canonical v1.1 разрешают только описанное исключение; запись NCP сама по себе не реализует enforcement и не включает профиль.

## OD-19 / NCP-14: технический выбор принят, нормативная синхронизация до реализации

Владелец делегировал технический выбор OD-19; ADR-129 принят Implementation Lead. Это не принятие целиком остальных PROPOSED NCP или QUEUED semantics. Перед grants/новым внутренним протоколом требуется согласованная role map (отдельная Platform API DB identity без broad api-group inheritance; auth-control identity Temporal без domain grants), versioned internal credential/API и применимые canonical/Registry annotations. В текущей задаче canonical, schema/wire и DB не менялись; права не расширены. Применение конкретного несовместимого нормативного изменения нельзя подменить ссылкой на общий ADR.

### Решение владельца 2026-11-18

Владелец подтвердил scoped обновление роли и защищённого контракта по ADR-129.
Нормативная фиксация — DOC-068 v1.2, DOC-084 v0.2, DOC-082 v1.4 и Registry §9.
Точный scope — отдельная Platform API роль, private TLS, привязанный ar2,
durable nonce и server-owned execution assignments. Развилка QUEUED сохраняется
в существующем scope NCP-14. Runtime принятие и G-107 требуют отдельного evidence.

### Дополнение владельца от 2026-11-18

Подтверждены чтение сообщения назначенного запуска, запись черновика и
создание задач из точного утверждённого плана. Нормативные границы
зафиксированы в DOC-068 v1.3, DOC-085 v0.3, DOC-082 v1.5 и Registry §10.
Утверждение выполняет уполномоченный человек, запуск Worker следует Gate.

### Предложение для адаптивного intake · 2026-11-19

**ACCEPTED владельцем 2026-11-19.** Process v1.9 §4–5 требует выбирать следующий вопрос с учётом
предыдущих ответов и `UNKNOWN`. DOC-085 v0.3 определяет закрытый ответ `ManagerInput`
из `operationId` и `message`. Изолированный журнал восстанавливает состояние Epic.
Его данные недоступны Manager по действующему ответу.

Владелец выбрал отдельную версию ответа `manager-input` для существующего ar2 action
с состоянием вопросов и ответов назначенного Epic. Backend получает Epic из
проверенного assignment, применяет действующие ACL и допустимую классификацию,
передаёт только необходимый контекст напрямую в Activity по private TLS.
Model Gateway остаётся
единственной точкой обращения к модели, в Temporal history и аудит идут refs
и metadata. Утверждённый scope закреплён в DOC-086 v0.4, DOC-068 v1.4 и manifest v1.6. Действующий v0.3 продолжает обслуживать прежних клиентов.

Альтернатива — оставить v0.3 и выполнять на сервере только контроль одного
активного вопроса и подавление уже известных тем. Этот вариант покрывает часть
инвариантов журнала, а следующий вопрос Manager выбирает без истории.

Проверки после согласования включают совпадение контрактов и handler, exact Run,
cross-Epic отказ, `UNKNOWN`, восстановление проекции и отсутствие текста в
Temporal history. Отдельная авторизованная human-команда ответа на вопрос
проектируется как WORKING overlay по ADR-009/038.
