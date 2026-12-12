# CONTRACT_TRACEABILITY_MAP

## G03 · DOC-088 v0.3 · NCP-38

Private `CALL_MODEL` принимает четыре ID подписанной Activity. Backend
восстанавливает вход, возвращает только принятый ответ с идентичностью
профиля и usage. DOC-088 v0.2 сохранён в manifest v1.28 и проверяется
на совместимость. 0143 и 0144 уточняют действующие scoped SQL-функции
без добавления GRANT. Native остановка принимает опциональную пару
`timeoutAttempt` и `timeoutStartRequestId` для точного Scheduled Event.
[Проверки и ограничения](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · DOC-091 v1.5/v1.6 · квитанции PRIMARY и Worker Activity

Режим `receiptDecisionId` добавлен в signed review-input. Ответ содержит
четыре ID. Существующие QA, review и legacy Manager используют прежние
формы. DOC-091 v1.6 добавляет `includeTerminal` к чтению NCP-31.
Ответ `TERMINAL` подтверждает записанный исход точного WorkerRun,
содержит только два ID и статус. DOC-068 v1.19 фиксирует один EXECUTE
логина `ai_res_api`. Canonical, зеркала и manifest согласованы. [Отчёт](reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## G03 · S24/S25 · ADR-337

Событие `worker_run.cancelled` связывается через `causationId` с
неизменяемым `worker.coordination.decision_recorded` Policy DENY. Схемы,
endpoint, доставка и PostgreSQL privileges сохраняют текущие версии.
[Отчёт](reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## G03 · Регрессии ADR-336 · 2026-12-03

DOC-088 v0.2 сохраняет прежние запросы и ответы `READ_INPUT` и
CONSULTATION. Проверки старого Plan и дополнительного Policy закрывают
выдачу по существующим отказам. При завершении Task после REJECT/DENY
`task.completed` имеет прежнюю схему и точную ссылку на принятый Run.
[NCP-36](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-36--сверка-терминального-исхода-worker-activity)
и [NCP-37](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-37--квитанция-primary-решения-после-потери-ответа)
на том checkpoint были на согласовании. [Проверки](reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

## G03 · S24 · DOC-088 · точная квитанция CONSULTATION

0140 сохраняет сигнатуру и результат `read_worker_consultation_projection`.
Native-метаданные остаются внутри Backend. Подписанный запрос и
ответ Worker сохраняют существующие форматы.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

## G03 · S24 · private auth-control v1.9 · выдача попытки

`register-worker-activity` поддерживает необязательный объект
`nativeStart` с точными History request ID и Stamp. Запрос подписан
прежним credential. SQL-сигнатура регистрации и Worker SDK не меняются.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

## G03 · S24 · события завершения HANDOFF

При конфликтующей истории существующие `task.completed` и
`operation.succeeded` не создаются на соответствующем этапе.
При штатном HANDOFF сохраняются прежние схемы и связь
`operation.succeeded.causationId` с точным событием Task.
[Ревью и evidence](reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

## G03 · G-160 · DOC-088 v0.2

Обе команды записи checkpoint соблюдают прежние wire-схемы DOC-088.
ADR-332 продлевает допуск двух существующих действий до REVIEW_PENDING
для exact Run с сохранённым WorkerResult. Миграция 0138, профильное
ревью и PostgreSQL/native проверки приведены в [отчёте G-160](reviews/G03_2026_12_01_G160_REVIEWS.md).

**ADR-317 · NCP-34.** DOC-089 v1.3 → signed body → выбор точного
HANDOFF wake в 0134. Request без селекторов сохраняет прежнюю
семантику. Структура ответов, action и права ролей сохранены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#точное-чтение-преемника-по-wake).

**ADR-316 · NCP-34.** Публикация HANDOFF использует существующие
назначение и read DOC-089, а также committed dispatch wake NCP-26.
Новых wire-полей, SQL функций и прав нет. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#публикация-назначения-преемника-handoff).

**ADR-315 · NCP-34.** Первый вход переиспользует существующий
DOC-088, точный резерв DOC-090 и события WorkerRun DOC-061.
0133 проверяет выдачу и перенос внутри существующей поверхности.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#защищённый-первый-вход-handoff).

**ADR-314 · NCP-34.** Повторный вход Worker Runtime переиспользует
существующий DOC-088. DOC-061 события первого старта и отмены связаны
causationId и сверяются в закрытом SQL helper. Wire и grants сохранены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-преемника-после-передачи-handoff).

**ADR-313 · NCP-34.** DOC-061 `worker_run.cancel_requested` v1 связан
через causationId с первым подтверждённым стартом преемника. Внутренний
Outbox передаёт ссылки на точное назначение и исходный dispatch.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарная-передача-при-первом-старте-handoff).

**ADR-312 · NCP-34.** Распоряжение DOC-090 входит в точный снимок
готовности и неизменяемый Policy binding. Migration 0131 сохраняет
существующие private API и PostgreSQL grants.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-policy-для-точного-резерва-handoff).

**ADR-311 · NCP-34.** Режим Temporal lookup для живого источника
переиспользует подписанный DOC-089 v1.2. Результат Activity содержит
только ID Operation и хеш оценки либо ожидание. Внутренний replay marker
добавлен в allowlist валидатора.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#оценка-handoff-во-время-исходной-activity).

**ADR-310 · NCP-34.** DOC-089 v1.2
`readAssignedPlanWorkerReadinessInput` и запись оценки используют
канонический `inputSha256` точного Context и внутренний ID резерва.
Переиспользованы существующие действия назначения, поля wire и схема БД.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанная-оценка-преемника-по-doc-089).

**ADR-309 · NCP-34.** DOC-090 решение связывается с внутренним
`GateSnapshot.handoff_decision_id`. Новый ключ отсутствует в прежних
снимках. Wire DOC-089/DOC-090, роли и схема БД сохранены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#отдельный-readiness-gate-преемника-handoff).

**ADR-308 · NCP-34.** DOC-090 v1.2 `sourceRunDisposition` проходит
через существующую Policy и связывается с неизменяемым решением и точным
преемником. Использовано существующее поле `handoff_disposition_ref`.
API, schema и роли сохранены. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#резервирование-преемника-handoff).

**ADR-307 · NCP-34.** DOC-090 v1.2 связывает неизменяемый HANDOFF
с `CoordinationOpinion` → `ManagerActivities.review_coordination_request`
→ подписанным Platform client → Policy. Старый payload по-прежнему
строится без поля при остальных исходах.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#формирование-распоряжения-handoff-в-manager-runtime).

**ADR-306 · NCP-34.** `Decision.sourceRunDisposition` из DOC-090 v1.2
подписывается штатным Manager-клиентом и сверяется с точным неизменяемым
HANDOFF после очередной проверки Policy. Отдельных новых прав
записи, выдачи grant или запуска этот формат не предоставляет.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#подписанное-распоряжение-handoff).

**ADR-304/305 · NCP-35.** DOC-091 v1.4 `includeConsultation` →
точный CONSULTATION snapshot и inputHash → Manager Runtime выбирает ID/индексы
→ существующее подписанное решение. DOC-088 v0.2
`readAssignedConsultationResult` → `HttpWorkerRunPlatform` →
`WorkerConsultationDelivery` → 0130 + актуальный ACL и liveness.
[Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#выбор-manager-и-выдача-консультации).

**ADR-303 · NCP-35.** DOC-091 v1.3, правило
`Decision.consultationDisclosure` → `ManagerWorkerReviewDecision` →
привязка заявки, дочернего Run, Gate, точного Result и digest в
`ManagerWorkerReviewControl` → неизменяемый fingerprint решения.
Исторический запрос сохраняет прежний wire body. DOC-088 остаётся
границей последующего отдельного чтения.
[Evidence](increments/S24_manager_worker_coordination_REPORT.md#подписанный-выбор-проекции-консультации).

**ADR-295 · S24.** Runtime пишет решение через действующий DOC-090 v1.1.
Разрешённая Activity использует exact event ID и assignment. В квитанции
Temporal только decision ID, event ID, Operation ID и статус.
[Доказательства](increments/S24_manager_worker_coordination_REPORT.md#решение-manager-по-заявке-координации).

**ADR-294 · S24.** Используются действующий signal NCP-29 и назначенный
read DOC-090 v1.1. Внутренняя Temporal Activity передаёт только идентификаторы
и статус. JSON-схемы снаружи и Alembic сохраняются.
[Доказательства](increments/S24_manager_worker_coordination_REPORT.md#доставка-уведомления-и-чтение-статуса-координации).

**ADR-293 · S22.** Runtime использует существующий DOC-089 v1.2 для
назначенного чтения и записи решения. Внутренние Temporal payloads содержат
digest и UUID. Native принимает прежний и расширенный формат dispatch lookup.
[Проверки](increments/S22_readiness_gate_REPORT.md#назначенная-оценка-readiness-в-manager-runtime).

**ADR-292 · S25.** Существующие `worker_run.rework_required`,
`worker_run.completed`, `task.completed` и `operation.succeeded` связываются
причинными ссылками. Temporal replay использует новый marker и существующий
`OperationState` с идентификатором и статусом.
[Проверки](increments/S25_independent_qa_rework_REPORT.md#завершение-task-и-plan-после-rework).

**ADR-291 · DOC-089 v1.2.** Существующее assigned input действие разрешает
отдельную фазу QA. Проверяются критерии, собственные Definition/Context,
хэш и точный повтор ранее записанного PRIMARY.
[Отчёт](increments/S25_independent_qa_rework_REPORT.md#назначенный-readiness-вход-независимого-qa).

**G03 · S22/S24 · ADR-290.** DOC-089 v1.2, DOC-090 v1.1 и DOC-068 v1.16
связаны с `worker-readiness-input`, `worker-coordination-event`,
хэшем входа решения для новых назначений и миграцией 0127. Registry,
manifest v1.20 и зеркала синхронизированы.
[Проверки](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

**G03 · S23/S25 · ADR-288.** DOC-006 §4, DOC-007 и DOC-088 используют
действующий PRIMARY с обязательным `parentWorkerRunId` для rework.
Первый вход и повтор проверены на том же сохранённом envelope.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-gate-и-dispatch-повторной-попытки)

**G03 · S25 · ADR-286.** DOC-008 v1.7: существующий `operation.succeeded`
фиксирует успешное завершение opt-in Plan v2 с причиной `task.completed`.
Публичная Operation использует существующий статус и nullable `resultRef`.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#завершение-operation-по-принятым-задачам).

**G03 · S25 · ADR-285.** DOC-091 v1.2 и DOC-068 v1.15 подключают
отдельное ar2 действие принятия QA отчёта с точными refs и восстановлением
decision ID. Прежние private маршруты и assignments сохраняются.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#принятие-результата-qa-run-по-ncp-33a).

**G03 · S25 · ADR-284.** DOC-008 v1.7, существующие `TaskStartedEvent` и
`TaskCompletedEvent`: Backend подключает канонические события к истории
Task и Outbox. Контракт и зеркала сохраняют версию.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доменное-завершение-task-plan-v2).

**G03 · NCP-30A/NCP-31A · ADR-280/281.** Утверждённые DOC-091v1.1 и DOC-068v1.14
зеркальны canonical; Registry/manifestv1.18 согласованы. Новый приватный read receipt
возвращает только FOUND+Result ID или WAITING для точного назначенного Run, no-store.
Old action assignments неизменны;0123 разрешает action только новым Planv2 назначениям.
Контрактные gates81passed +validators; binding/unknown selectors/tampered body/tenant
refusals проверены.0124 — forward SQL envelope fix существующего runtimeProfileVersion,
нового wire поля не вводит. NCP-32 не утверждён и не входит в реализацию.
[Checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

**G03 · ADR-274 / DOC-055, DOC-068, DOC-088.** `PlanWorkerGrantPolicy`
и `PlanPrimaryProducer` сохраняют существующие приватные границы: решение
NCP-27, действия grant и durable budget. Изменений схем, ролей, миграций,
public/private wire contracts и событий нет. Повторная Policy и идемпотентная
запись проверены в PostgreSQL. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget).

**G03 · ADR-256–258.** DOC-006 v1.11 уточняет rework PRIMARY в действующих
DOC-007/DOC-088. DOC-089 v1.1 привязывает `plan.record_worker_readiness`
к `governance.plan_worker_readiness_decisions` (0116). Native auth-control
v1.7 проверяет `notify_worker_coordination_v1`. Сохранённое v1 событие
и подтверждение `platform.plan_coordination_deliveries` связаны 0117.
Публичный OpenAPI и AsyncAPI payload для этих трёх срезов прежние.

**G03 · ADR-255 / DOC-090 и DOC-007.** Запрошенные evidence refs
сверяются с Context двух Run. Для неподходящего кандидата действует
существующий `OPERATION_NOT_READY`.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#сверка-версий-данных-кандидата-перед-одобрением).

**G03 · ADR-254 / DOC-090.** Недоступный кандидат возвращает
существующий `OPERATION_NOT_READY`. Подписанный повтор сохранённого
решения использует прежнюю квитанцию.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-кандидата-до-записи-решения-manager).

**G03 · ADR-253 / DOC-007 и DOC-090.** Общая модель сохраняет
форму WorkerNotice и проверяет разрешённую проекцию предложения при
чтении Manager. TLS-сценарий проверяет отказы для неизвестной версии,
чужого проекта и запрещённых полей.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-проекции-doc-090-в-manager-runtime).

**G03 · ADR-252 / DOC-008 и DOC-090.** Наблюдаемое событие
`worker.coordination.requested` v1 связывается с теми же ссылками Plan,
которые принимает подписанный DOC-090. Формы сообщений сохранены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#маршрут-уведомления-о-заявке-к-активному-plan-v2).

**G03 · ADR-251 / DOC-090.** `requestSha256` проверяется
по сохранённому каноническому содержимому заявки при чтении и решении.
Формы private команд и ответов сохранены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-целостности-заявки-перед-policy).

**G03 · ADR-250 / DOC-090 и DOC-068.** Подписанные чтение
и запись решения используют прежние private actions. Изменён порядок
транзакционных блокировок на стороне Backend.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#порядок-блокировок-команды-координации-manager).

**G03 · ADR-249 / DOC-061.** Событие `worker_run.gate_evaluation_requested`
использует ID сохранённой начальной оценки rework. Подготовка, запрос
и завершение используют существующие события v1. Представление
защищённого входа описано в предложении NCP-28.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

**G03 · ADR-248 / DOC-061.** Существующие события
`worker_run.created` и `worker_run.derived` получают корреляцию и
причинную связь из точного сохранённого `worker_run.rework_required`.
Версии схем и формы payload сохранены.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

**G03 · ADR-247 / DOC-061.** Атомарная команда применяет
существующий `worker_run.rework_required` v1 с точным Manager Review.
Повтор возвращает идентификатор сохранённого события.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

**G03 · ADR-246 / DOC-007, DOC-088 и domain event v1.** Защищённый
`STORE_RESULT` сохраняет текущий WorkerResult и `worker_run.result_submitted`.
Backend сверяет существующие поля события и результат для записи Review.
Формы сообщений и их версии сохранены.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#обработка-подписанного-результата-qa).

**G03 · ADR-245 / DOC-007 и DOC-088.** Первый вход независимого QA
использует действующие формы запроса и `WorkerRuntimeInput`.
Ответ привязан к точному Review и сохранённому blind-first конверту.
[Evidence S25](increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

**G03 · ADR-244 / DOC-088.** Первый подписанный READ_INPUT готовит
и подтверждает точное назначение PRIMARY. Ответ строится по существующему
`WorkerRuntimeInput` и выдаётся после commit.
[Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

**G03 · ADR-243 / DOC-007 и DOC-076.** Внутренний бюджетный запрос
PRIMARY воспроизводится по сохранённому DOC-007 envelope.
Штатные DTO DOC-088 и публичные контракты сохранили формы.
[Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

**G03 · ADR-242 / DOC-088.** Существующий `WorkerRuntimeInput`
используется и для повтора `PRIMARY`. 0113 связывает конверт и
модельные данные с точной попыткой. [Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

**G03 · ADR-241 / DOC-007, DOC-088.** Первичный конверт валидируется
по DOC-007 и сохраняется с первым `RUNNING`. Существующий SQL-reader
DOC-088 возвращает точный конверт для актуального receipt.
[Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

**G03 · ADR-240 / DOC-089.** PostgreSQL-тест проходит от атомарной
записи первичного Gate/lease/dispatch до подписанного чтения пяти UUID
после commit. Проверен wake ADR-239 с тестовым транспортом.
[Evidence S22](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

**NCP-26 / ADR-239.** Private native auth-control v1.6.0
`authorize-plan-dispatch-wake` сверяет идентификатор сохранённого
события, Operation, Workflow Run и namespace. Temporal signal несёт
UUID и опциональный идентификатор устаревшего назначения. Следующая
команда остаётся чтением DOC-089, допуск проверяется отдельно.

## G03 · продолжение S22–S25

| Контракт | Реализация и evidence |
|---|---|
| DOC-055 / DOC-067, Gate Plan v2 | `issue_dispatch_lease` сверяет ресурсы Context, evidence Manager, бюджет Run и каждый вердикт с сохранённой оценкой `READY`. Проверяется перед выдачей lease и первым стартом. PostgreSQL-регрессия в `test_repositories.py`. |
| DOC-055 §3.3–3.5 / DOC-018 §6, grant и бюджет | ADR-269 проверяет привязку и срок grant, точные ресурсы запечатанного Context и запись лимита до первичной оценки Plan v2. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#проверка-grant-и-бюджетной-записи-в-первичном-gate). |
| DOC-055 §C/D / DOC-061, повторная оценка | ADR-270 использует существующий `worker_run.gate_evaluation_requested` версии 1 для перехода BLOCKED → WAITING_FOR_GATE. PostgreSQL-тест валидирует запрос и завершение по AsyncAPI. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#повторная-оценка-заблокированного-primary). |
| DOC-089 v1.1 / DOC-061 §6, кандидат PRIMARY | ADR-271 потребляет сохранённое решение NCP-27. `worker_run.created` ссылается на `task.ready`, ID решения фиксируется в аудите. Контракт подписанной команды сохраняет отдельную запись оценки Manager. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подготовка-корневого-primary-из-решения-manager). |
| DOC-055 §C / DOC-061 §6, подготовка PRIMARY | ADR-272 использует существующее `worker_run.preparation_started` и точную ссылку на создание. Цепочка проверяется при записи лимита в ожидающем Plan v2. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#переход-primary-к-подготовке-и-фиксация-лимита). |
| DOC-055 §C/D / DOC-061 §6, первый Gate | ADR-273 связывает `worker_run.gate_evaluation_requested` с фактической оценкой и подтверждённой подготовкой. Новый запрос после технической ошибки причинно связан с завершением предыдущей оценки. AsyncAPI проверено на сохранённых событиях. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-gate-из-подтверждённого-preparing). |
| DOC-088 v0.1, Worker checkpoints | Четыре POST-команды под Worker ar2. Действие, запрос и последняя выдача проверяются под блокировками. Отдельное хранилище сохраняет только состояние фиксированного графа и ID записанного результата. |
| DOC-088 v0.1, input/result | HTTP-клиент Worker использует request-bound transport со свежим nonce на повтор. 0083 фиксирует scope первого входа. 0084–0085 реализуют `STORE_RESULT` под отдельной ролью и возвращают UUID immutable результата. Штатный input остаётся частью композиции. |
| DOC-007 v1.1 и DOC-088 v0.1, `STORE_NOTICE` | 0087 принимает обычные Notice. 0089 с явными лимитами принимает три типа вложенных заявок, связывает Notice и `REQUESTED` и подтверждает точные повторы. Доставка Manager остаётся открыта. [ADR-212](ARCHITECTURE_DECISION_LOG.md#adr-212--вложенная-заявка-из-защищённого-workernotice) |
| DOC-061 / DOC-008 v1.7, `worker_run.result_submitted` | 0085 фиксирует доменный факт и запись Outbox вместе с переходом `RESULT_SUBMITTED`. Канонический `contentChecksum` допускается только в этом событии и в формате SHA-256. |
| DOC-007 v1.1, coordination | S24 валидирует типизированную команду, Manager/Policy и точную связь производного Run. Публичный API не добавлен. |
| DOC-008 v1.7, `aires.worker.coordination.requested.v1` | 0088 привязывает метаданные события Outbox к immutable `REQUESTED` и точному tenant. `EventContract` проверяет реальный envelope по `$ref` / `allOf`. Штатное чтение Manager Runtime открыто по NCP-24. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарное-событие-заявки-координации) |
| DOC-008 v1.7, `aires.worker.coordination.decision_recorded.v1` | 0090 записывает метаданные решения Manager и отдельной оценки Policy в том же потоке. Проверяются Outbox, аудит, повтор, tenant и совместимость предыдущих данных. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#события-решений-manager-и-policy) |
| DOC-008 v1.7, `aires.worker.coordination.completed.v1` | 0091 фиксирует успешное завершение принятого дочернего Run по точному WorkerResult и Gate. Outbox содержит идентификаторы, код результата, версию, correlation и causation. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#событие-успешного-завершения-координации) |
| DOC-006 §5 и DOC-088 v0.1, лимит незакрытых заявок | 0092 унифицирует расчёт Backend и подписанного `STORE_NOTICE`, освобождает место по подтверждённому успешному завершению и сохраняет проверку квоты под блокировкой исходного Run. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#общий-лимит-незакрытых-заявок) |
| DOC-007 v1.1, QA и DOC-023/ADR-029 | S25 связывает Review и верификацию с конкретными Result/QA Run/Context версиями. Штатный запуск и дальнейшее применение открыты. |
| DOC-055 §E, DOC-061 и DOC-008 v1.7, rework | 0093 связывает `worker_run.derived` с исходным `worker_run.rework_required`. Проверяются точный Review, сохранённый Result, согласованность истории и проектного Outbox. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-run-для-доработки) |
| DOC-006 доп. v1.5, DOC-061 и DOC-008 v1.7, решение о доработке | 0094 требует явного решения Manager, Review и findings. Терминальный переход и канонический `worker_run.rework_required` сохраняются вместе с Outbox и аудитом. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#запись-решения-о-доработке) |
| DOC-006 §9, DOC-055 §E, DOC-061 и ADR-029, `STANDARD` rework | 0095 позволяет `worker_run.rework_required` ссылаться на отдельный Manager Review с точным Result, текущим Context, actor и кодами причин при сохранённой отрицательной верификации `LOW`. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доработка-в-режиме-standard) |
| DOC-002 §9, DOC-007 v1.1 и DOC-088 v0.1, результат QA | ADR-219 формирует `WorkerResult.outcome` из строгого QA draft только для `INDEPENDENT_QA`. Запись QA finding проверяет отдельный Run, Gate и точную evidence. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#результат-независимого-qa-из-langgraph) |
| DOC-007 v1.1 и DOC-088 v0.1, допуск QA | ADR-220 сверяет `runPurpose`, `parentWorkerRunId` и `reviewId` с сохранённым Review. Plan v2 привязывает первый старт и защищённый повтор к этому снимку. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#привязка-защищённого-допуска-qa-к-review) |
| DOC-002 дополнение §5 и DOC-007 v1.1, blind-first QA | ADR-221 собирает `WorkerRunEnvelope` из сохранённого Review, утверждённых критериев и точных ссылок на ContextPackageVersion QA. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#сборка-blind-first-входа-qa) |
| DOC-007 v1.1 и DOC-088 v0.1, повтор QA | ADR-222 сохраняет `WorkerRunEnvelope`. ADR-223 добавляет приватный `READ_INPUT` для канонического снимка уже начатого QA при явно настроенном источнике допуска. Тест проверяет тело ответа по OpenAPI, точный вход и `existingResultId` штатным Worker-клиентом. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#приватный-http-повтор-входа-qa) |
| S25 · ADR-229 | Resolver точного профиля проверяет живой QA grant, а 0102 перечитывает версию, lifecycle и лимиты перед ответом DOC-088. HTTP-тест подтверждает отказ при отзыве во время запроса. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#выбор-модели-для-выдачи-входа-qa). |
| DOC-076 и DOC-088, точный маршрут Worker | ADR-224 применяет `modelProfileId` из защищённого входа к внутреннему `LLMGatewayPort`. Gateway перепроверяет профиль перед отправкой, Worker принимает результат только с назначенным ID. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#точный-профиль-модели-worker) |
| DOC-076, состояние observed receipt | ADR-225 добавляет внутренние команды claim и закрытия подготовленной записи через Backend. Технический аудит фиксирует `DISPATCH_CLAIMED` и `NOT_DISPATCHED` с точным receipt. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#закрытие-допуска-модели-до-отправки) |
| DOC-076 и DOC-088, назначенный QA и бюджет | ADR-226 связывает серверные данные DOC-088 и отдельное решение для фактического `LLMRequest` с резервом QA Run и продукта. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-бюджета-точной-попытки-qa) |
| S23 · ADR-227 | Gateway передаёт фактический запрос и выбранный профиль до вызова транспорта. PostgreSQL-тест подтверждает резерв и списание на обоих уровнях. |
| S23 · ADR-228 | После observed claim Gateway сверяет действующую модельную Policy и открытые резервы Run и продукта. 0101 проверяет актуальные receipt, Gate, grant, профиль и срок. PostgreSQL-тест подтверждает освобождение обоих резервов без вызова транспорта при отзыве grant с сохранением claim. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторная-проверка-перед-транспортом). |
| S23 · ADR-230 | Точный QA prompt формируется из сохранённого DOC-007 envelope. PostgreSQL и gateway отклоняют подмену запроса и согласованную подмену конверта с digest. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#привязка-запроса-модели-к-сохранённому-конверту-qa). |
| S23 · ADR-231 | 0103 записывает отпечаток запроса и допуска атомарно с бюджетом QA. SQL отклоняет одинаковые по сумме резервы другого запроса или другой Activity. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сохранённая-привязка-резерва-модели). |
| S23 · ADR-232 | Backend требует текущую запись observed claim для фактического запроса под общей блокировкой с проверкой Worker и резерва. При блокировке или смене поколения транспорт не вызывается. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сверка-observed-claim-перед-отправкой). |
| S23 · ADR-233 | Отмена во время claim закрывает известный PREPARED с аудитом. Сохранённый CLAIMED остаётся для сверки. PostgreSQL-тесты покрывают chat и streaming. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#отмена-во-время-observed-claim). |

**G03 · промежуточный срез.** DOC-008 v1.7 → отдельный поток событий
ReadinessEvaluation → 0056 и Outbox. DOC-050 v1.4 → ACL-история с legacy и
versioned media types. DOC-007 v1.1 и NCP-04 → серверная привязка точной
схемы → SHA-256 в 0058 и проверка до lease/result. ADR-191 связывает
классификацию findings с обязательными ссылками на evidence. DOC-088 v0.1 → Worker ar2
и scope checkpoints. ADR-189 связывает existing `worker_run.started`
с актуальным Gate в одной транзакции. PostgreSQL проверяет тело события
через DOC-008. Вариант A NCP-22 → DOC-068 v1.8 → выделенная Backend-роль
и одноразовый Worker nonce (0062). ADR-192 → WORKING
`platform-native-auth-control.v1.yaml` v1.3.0 → подписанные команды admission,
issuance и reply → 0063–0064, RLS, точечный EXECUTE и события аудита.
ADR-193 → Go frontend и WORKING v1.4.0 → heartbeat без payload
по последней выданной попытке и действующему grant (0065).
ADR-194 → WORKING v1.5.0 → неизменяемая пара тип/major и хеш назначения
(0066). Outbox сохраняет schema v1. Новый Worker dispatch требует Plan v2.
ADR-195 → точный последний receipt в транзакции первого старта (0067).
ADR-196 → подписанный `taskTokenSha256` для `READ_INPUT` и resolver
0068. ADR-197 → точный существующий `existingResultId` DOC-088 при
повторе Activity (0069). ADR-198 → перепроверка выдачи и Result
в одной транзакции Worker Backend (0070). ADR-199 → повторная проверка
выдачи и lease до первого старта (0071). ADR-200 → внутренняя сверка
точного grant для действия `read_input`, включая срок lease. ADR-201 →
точный `worker_run.read_input` в Policy и повторная сверка фактов после
блокировок (0072). Публикация
формата ar2 в рабочей версии DOC-088 и подключение
штатного Plan producer относятся к дальнейшей интеграции.
[S22](increments/S22_readiness_gate_REPORT.md), [S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md).

**G02 · S17/S20/S21 VERIFIED.** Версионированные приватные контракты и
публичные WORKING overlays проверены в [PR #36](https://github.com/F4nin/AI-RES/pull/36)
с `make contracts-check` и 51 контрактным тестом. Сценарии Operation, Outbox
и Temporal приняты для Manager и Plan. [Паспорт G02](groups/G02_WORK.md).

**S20 · ADR-182.** WORKING `proactive_notifications.yaml` → персональная
лента проекта и GET/PUT предпочтений → точные ссылки Operation/Proposal,
текущие Policy и recipient RLS. PUT использует сессию, CSRF,
`If-Match` и аудит изменения. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-178.** [DOC-087](../architecture/AI_RES_Assigned_Outbox_Delivery_Internal_API_v1.0.yaml)
→ подписанный POST `/internal/assigned-delivery/v1`
→ 0054 и exact lease → защищённый Start/Cancel в Backend.
Клиент передаёт только row ID, владельца, попытку и поколение replay.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · ADR-175.** [DOC-086 v0.5](../architecture/AI_RES_Platform_Internal_API_v0.5.yaml)
→ private ar2 POST `manager-input` и `manager-draft` → миграция 0052
и FORCE RLS → `contextVersionId` в SHA-256 Proposal. Runtime получает
метаданные внутри Activity и передаёт только ссылку при записи Proposal.
Контракт v0.5 тестируется отдельно от действующих v0.3/v0.4.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-174.** WORKING `assigned_start_replay.yaml`
→ exact Operation и Outbox event, `If-Match` поколения, Session + MFA
и `operation.approve_start_replay` → миграция 0051 и audit
`OPERATION_START_REPLAY_APPROVED`. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-168–170.** WORKING native auth-control v1.2
`authorize-bound-cancel` → exact assignment, namespace и Run, аудит 0049.
Outbox использует существующую ссылку на назначение и `versionId` для Run.
ADR-169 проверяет native Start reply. ADR-170 добавляет признак допуска в
0050 и использует стандартный Problem `409 OPERATION_NOT_READY`, пока нет
exact binding. Статусы и shape публичного `POST /operations/{id}/cancel`
сохранены. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-166.** `manager_proposal.yaml` WORKING → Policy чтения и
решения `MANAGER_PROPOSAL_VERSION` → `work.manager_proposal_versions` и
`governance.manager_proposal_decisions` → опциональное происхождение
`work.plan_versions.snapshot`. UUID Proposal в `Operation.resultRef`
привязан к разрешению и точному Operation. Канонический PlanVersion GET
сохраняет shape и даёт точный хэш. ADR-167 сохраняет существующие START
destination и event envelope. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21.** ADR-164 переиспользует существующий private auth-control
`check-task` после продолжения истории в native frontend. Внешний History
RPC, публичные и приватные контракты сохраняются.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21.** ADR-129 §2.2–2.3 → ADR-163 → существующий native auth-control
`register-task`/`check-task` и отдельный digest для подтверждённой ошибки.
Token reply разрешён для exact Manager Activity. `FAIL_WORKFLOW_EXECUTION`
проверяет receipt из полных событий исходной задачи. Публичный и приватный
Platform API wire не меняются. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · 2026-11-20.** DOC-068 v1.5 → ADR-160 → WORKING native auth-control
v1.1 `authorize-bound-status` → миграция 0048 и Temporal response projection.
Сохранён допуск ADR-151 `authorize-reconciliation-describe`. У нового действия
отдельная подпись пути и отдельный audit action. ADR-161 уточняет требование
происхождения текста DOC-086 без изменения wire. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** ADR-129 → ADR-151 → WORKING `platform-native-auth-control.v1.yaml`,
`authorize-reconciliation-describe` → `platform.matches_reconciliation_describe`
и security audit. Тесты проверяют соответствие подписанного action маршруту и
допуск exact Run в native Temporal. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · ADR-148.** [DOC-086 v0.4](../architecture/AI_RES_Platform_Internal_API_v0.4.yaml)
→ canonical зеркало → подписанный `POST /internal/v4/.../manager-input`
в `api/platform_v2.py` → `AdaptiveManagerRead` → `ManagerReasoningInput`.
`test_platform_manager_commands.py` подтверждает exact Run и отсутствие
понижения версии подписи. `test_platform_control_tls.py` проверяет пустую
историю через реальный private ar2 TLS и непустую историю через fixture
ответа. Допуск записей из журнала остаётся открытым. Public API и AsyncAPI
сохранены. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 / ADR-143–145.** DOC-084 v0.2 → ar2 ASGI controller → execution assignment,
PostgreSQL single-use nonce → private TLS client/listener. Legacy ar1 остаётся
на своём контракте. Public v1.3 createTask 201 → exact approved PlanItem под
scope Epic и active PLAN_EXECUTION. Additive WORKING read/decision overlay →
ETag/hash/human approval. AsyncAPI v1.6 → события Manager interaction/question,
PlanVersion и Task. Совместный production dispatch и CI ещё впереди.

**G156 / ADR141,2026-11-18:** unchanged internal identity0.2 → product
TransportCall/ModelIdentity observation (immutable mode сохранён), backend admission
port+existing0020–26 → governed result после durable finalize. Human offline CLI
связывает exact profile/evidence/Bifrost artifact и использует existing owner DML
+ existing audit_events; public API/events/schema/mirror/compatibility baseline
не меняются, migrations/grants отсутствуют. PG31PASS/pure82PASS; два independent
source APPROVE. [Отчёт](increments/G02_identity_admission_operator_REPORT.md).

**G156 / ADR140,2026-11-18:** unchanged identity0.2 → independently authorized
human command/recomputed review →0026operatorbinding+append-only globaldecisions,
2exact restricted SQLroutines. No public endpoint/wire/event/compatibility baseline
changes. Existing privateTLS candidate app/HostFactory соединены CLI launcher;
22purewiringcases не realprovider proof. PG306jointPASS/два independent APPROVE;
[report](increments/G02_identity_admission_operator_REPORT.md).

**G156 / ADR139,2026-11-18:** прежний internal identity contract0.2 → строгий
parser + actual canonical observation digest/evidenceSha256 → backend-only
OwnerReviewService и in-memory binding0.1. Public/wire/events/schema/baseline
не меняются. Exact human/session/Policy/profile/state сравнение не approval/grant;
no DML/migration/transport. PG42new/187jointPASS, два independent APPROVE.
[Отчёт](increments/G02_owner_review_binding_REPORT.md).

**G156 / ADR138, 2026-11-18:** существующий internal observed contract0.2 → прежние
admission versions/controls/calls/audit → новый lifecycle transaction fence0025.
Schema/wire/public/events/factory не меняются; новые internal refusal codes и
unsupported isolation/trigger readiness проверены actualPG111PASS. [Отчёт](increments/G02_admission_lifecycle_fence_REPORT.md).
Это не human approval API/product observed transport или повышение допуска модели.

**G156 / ADR134, 2026-11-18:** новый WORKING internal `flash-candidate-control.v0.1.schema.json` → separate private HTTPS claim/settlement app → exact-body codec/client/relay; schema12tests, ASGI32tests, realTLS/PG и relay78tests. Public/OpenAPI/AsyncAPI/mirror/baseline не меняются; control app не mounted в product API. Profileless probe/evidence и runner не создают APPROVED profile. Actual Bifrost SSE fingerprint loss остаётся blocker; positive TEXT/JSON/TOOL fake-upstream tests не закрывают live admission. [Отчёт](increments/G02_candidate_egress_preparation_REPORT.md).

**G02 / ADR131 (2026-11-17):** active internal `llm-observed-identity.v0.2.schema.json` → pure observed_identity parser/expectation → backend tests. Required fingerprint VALUE enforced schema+parser+direct DTO; ABSENT/NULL candidate observations не admission. Internal incompatible pre-1.0 revision; oldschema0.1 preserved, activeparser rejects0.1, productconsumers/storage отсутствуют. Public/mirror/baseline/DB не меняются. Historical0.1 entry ниже; текущие тесты/evidence — [report](increments/G02_flash_admission_preparation_REPORT.md).

**G02/G156, 2026-11-17 (ADR130):** новый WORKING internal `llm-observed-identity.v0.1.schema.json` → `llm/observed_identity.py` → offline unit/contract cases в `test_llm_observed_identity.py`. Observation/expectation + managed versions + presence-sensitive fingerprint, без public endpoint/event/Worker DTO/DB. Contract mirror/baseline не меняются этой работой. Проверки новой схемы входят в backend fast suite через явные schema/parser cases; прежний contracts CLI сам по себе не доказывает её покрытие. Expected record не approval; durable admission/integration/live evidence ещё NOT VERIFIED. [Scope](groups/G02_FLASH_ADMISSION.md), [report](increments/G02_flash_admission_preparation_REPORT.md).

**OD-19, делегирование владельца 2026-11-17:** выбор технического механизма принят Implementation Lead в [ADR-129](decisions/ADR-129-runtime-transport-and-authority.md) с учётом уже реализованных узлов. Сохраняются1Temporal namespace/2queues, отдельные Manager/Worker Runtime и общий pool9специализаций. Выбраны mTLS+native RPC/resource authorizer с durable task-issuance receipts; Platform API privateTLS+Ed25519 request binding, отдельный audience, durable nonces и server-owned execution assignments, узкая DB role/RLS/audit. **Это решение и план, не реализация:** protocolPoC NOT VERIFIED, код/контракты/миграции/секреты не менялись; G104/G106/G111 остаются OPEN до evidence, G107 reconciler+allowlist обязателен до первого producer. Owner-вопрос выбора механизма закрыт делегированием; rights/BASELINED/human/model/budget/SLICE gates не расширены.

**NCP-16, решение владельца 2026-11-17: ACCEPTED вариант B только для DeepSeek Flash первого среза.** Нормативная развилка закрыта; DOC-075/076/078 v1.1 и manifest v1.3 фиксируют исключение. Управляемые версии AI RES неизменяемы; наблюдаемая provider identity отделена, drift блокирует результат и дальнейшие вызовы затронутого профиля до повторной человеческой приёмки. Скрытый drift/возврат прежней модели не гарантируются. Это документационное изменение: identity/admission/drift runtime NOT IMPLEMENTED/NOT VERIFIED, профиль/Bifrost не утверждены, платные вызовы не разрешены. G-156 сохраняет технические условия допуска; SLICE-01 и G02 не разблокированы автоматически. Доступ к кабинету DeepSeek есть, владелец может создать ключ в любой момент; значение ключа не получено/не подключено. Последующим прямым решением владельца установлен общий потолок 10 USD на технический прогон допуска Flash/Bifrost, включая retries/ошибки с возможным списанием. Это не целевой расход и не лимит на каждый запуск; SLICE-01 автоматически не включён. До вызовов подготовить минимальный план с актуальными тарифами/верхней оценкой и контролем остатка; ключ ещё не подключён. [ADR-128](decisions/ADR-128-flash-observed-identity-exception.md).

**S18, 2026-11-17:** internal schema1.0 typed rule/fact/result snapshots, owned registry→pure engine→immutable evaluation/audit, expand0019. Public API/events/Worker contracts и `contracts/` не менялись. Internal mechanism VERIFIED: finaltargeted186,localpre-pr+exactsourceLinux SUCCESS; PR33 включает closing evidence. Production management grants/catalogue/Manager transport не подключены (G158); PASS/replay не является permission. [Report](increments/S18_rules_registry_rules_engine_REPORT.md).

**S19 VERIFIED/DONE (2026-11-17):** internal ContextApplicationService и manifest schema1.0/explicit-refs-v1 → context package/version/items; typed VersionMetadataPort → module-owned exact version readers. Public API/events/mirror/baseline не меняются; нет нового endpoint или invented event. Strict parsing/hash/current ACL/replay/legacy guards покрыты targeted107passed; full pre-pr и exact-head/post-merge Linux CI PASS, PR31 MERGED99e5ec1. [ADR125](decisions/ADR-125-context-manifest.md), [отчёт](increments/S19_context_package_versioning_REPORT.md).

**S19 internal slice, 2026-11-17:** ContextApplicationService (DOC-006 §7.3) → typed exact refs/manifest schema1.0 (ADR-125) → module-owned version metadata ports → `context.context_packages/context_package_versions/context_package_items`; expand0018. Public API/OpenAPI/AsyncAPI/Worker contracts и зеркало `contracts/` не менялись. Нового domain event нет: узкий derived metadata snapshot аудируется атомарно, наружного async consumer в S19 нет. Build/retrieve/replay Policy и manifest integrity проверены целевыми тестами; полный pre-pr, source-head/post-merge CI PASS; PR31 MERGED99e5ec1. [Отчёт](increments/S19_context_package_versioning_REPORT.md).

**Закрытие технического S16, 2026-11-17:** DONE по прямому решению владельца, ADR-123. Контракт/adapter механизм TESTED; real-provider contract compatibility и профиль остаются NOT VERIFIED/PARTIAL. Закрытие milestone не утверждает все реализации провайдеров и не меняет публичные/внутренние схемы, NCP-16 или approval gates. Подробности — [отчёт§17](increments/S16_bifrost_poc_provider_profile_REPORT.md#17-закрытие-владельцем-и-отложенная-приёмка).

**S16 implementation, 2026-11-17:** реализован transport за прежним ProviderTransport/LLMGatewayPort и fixed relay; публичные схемы/DTO/события не меняются. possibly_billed — внутренний defaultFalse metadata-флаг. Native Bifrost wire проверен fixtures и отключённым local+Linux auth/isolation runtime19checks; все8 CI checks153e3bb success, PR #28 MERGED091b976. Настоящая provider compatibility и immutable identity не подтверждены, NCP-16/approval открыты. ADR-122; отчёт S16 с точными SHA/post-merge evidence. Ниже ранний preflight — до кодового среза.

**S16 preflight, 2026-11-17:** внутренний LLM-контракт DOC-006 §11 / DOC-076 §3 остаётся прежним; документальная проверка показала неподтверждённый immutable selector DeepSeek (G-156, [NCP-16](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-16--deepseek-flash-и-immutable-model-pinning)). Публичные/внутренние схемы и реализации не менялись, новые операции/поля не добавлены. Провайдерский адаптер и фактическая version identity не верифицированы; покрытие контрактов этим checkpoint не повышается. [Отчёт S16](increments/S16_bifrost_poc_provider_profile_REPORT.md).

Связь: публичный API (DOC-050 `AI_RES_Public_API_v1.3.yaml`) ↔ доменные агрегаты (DOC-005) ↔ физические таблицы (DOC-065 DDL / ADR-016) ↔ события (DOC-008 `AI_RES_Domain_Events_AsyncAPI_v1.6.yaml`) ↔ инкремент ↔ тесты.
Статус реализации всех строк: **NOT_STARTED**. Этапы — по `IMPLEMENTATION_ROADMAP.md` (ADR-010). Зеркало контрактов в `contracts/` — ADR-009 (S01). Таблицы с пометкой «ADR-016» не имеют физического DDL в baseline. Статусы источников в Registry: DOC-050 Public API — **WORKING**, DOC-065 DDL — **WORKING**, DOC-008 AsyncAPI — BASELINED.

## Public API v1.3 (26 операций)

| operationId | Метод / путь | Агрегат | Таблица | Заголовки контракта | События | Этап |
|---|---|---|---|---|---|---|
| getCurrentUser | GET /me | User/Session | `iam.*` (ADR-016) | cookie session | — | S07 — IMPLEMENTED/TESTED (`test_identity_http`, live stack) |
| listProjects | GET /projects | Project | `project.projects` (ADR-016) | Limit, Cursor | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| createProject | POST /projects | Project | `project.projects` | Idempotency-Key; ETag в 201 | ProjectCreated | S09 IMPLEMENTED |
| getProject | GET /projects/{projectId} | Project | `project.projects` | ETag | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| updateProjectMetadata | PATCH /projects/{projectId} | Project | `project.projects` | If-Match | — (нет сообщения AsyncAPI, G-93) | S09 IMPLEMENTED |
| listEpics | GET /projects/{projectId}/epics | Epic | `work.epics` (ADR-016) | Limit, Cursor | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| createEpic | POST /projects/{projectId}/epics | Epic | `work.epics` | Idempotency-Key | EpicCreated | S09 IMPLEMENTED |
| getEpic | GET /epics/{epicId} | Epic | `work.epics` | — (ETag в OAS не объявлен) | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| sendManagerMessage | POST /epics/{epicId}/manager-messages | Manager interaction → Operation | `operations.operations` | Idempotency-Key, 202 | ManagerInteractionReceived, Operation* | S20 |
| listTasks | GET /epics/{epicId}/tasks | Task | `work.tasks` (ADR-011/016) | Limit, Cursor | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| createTask | POST /epics/{epicId}/tasks | Task | `work.tasks` (+ владеющая Operation — ADR-012) | Idempotency-Key; 201 | TaskCreated | S21 (перенос из S09: ADR-012, NCP-08; ADR-078) |
| getTask | GET /tasks/{taskId} | Task | `work.tasks` | ETag | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| listRequirements | GET /projects/{projectId}/requirements | Requirement | `requirements.requirements` (ADR-016) | Limit, Cursor | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| registerRequirementCandidate | POST /projects/{projectId}/requirements | Requirement | `requirements.*` | Idempotency-Key | RequirementVersionCreated | S09 IMPLEMENTED |
| listRequirementVersions | GET /requirements/{id}/versions | RequirementVersion | `requirements.requirement_versions` | — | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| proposeRequirementVersion | POST /requirements/{id}/versions | RequirementVersion | `requirements.requirement_versions` | If-Match, Idempotency-Key | RequirementVersionCreated | S09 IMPLEMENTED |
| listSources | GET /projects/{projectId}/sources | Source | `sources.*` (ADR-016) | Limit, Cursor | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| createUploadIntent | POST /uploads | Upload | `sources.uploads` (ADR-016) | Idempotency-Key | — | S09 IMPLEMENTED (хранилище не проверено, G-92) |
| completeUpload | POST /uploads/{uploadId}/complete | Upload → Operation → SourceVersion | `operations.operations`, `sources.source_versions` | Idempotency-Key; **202 + Operation** | Operation*, SourceVersionIngested | S12 — IMPLEMENTED/TESTED: `test_write_api` (успех, несовпадение размера/суммы, истечение, недоступность хранилища, идемпотентность, ACL/IDOR); ADR-093 |
| listArtifacts | GET /projects/{projectId}/artifacts | Artifact | `artifacts.*` (ADR-016) | Limit, Cursor | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| listArtifactVersions | GET /artifacts/{id}/versions | ArtifactVersion | `artifacts.artifact_versions` | — | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| getWorkerRun | GET /worker-runs/{workerRunId} | WorkerRun | `agents.worker_runs` (DDL) | — | — | S08 — IMPLEMENTED/TESTED (`test_read_api`, `test_read_api_schemathesis`) |
| streamProjectEvents | GET /projects/{projectId}/events | SSE projection | event history: `operations.operation_events`, `agents.worker_run_events`, доменные event history (ADR-016); **не** `audit.outbox_events` (очередь доставки; у API нет USAGE на `audit`, DOC-069) | Last-Event-ID | все авторизованные; retention — WORKING | S12 · S12 — IMPLEMENTED/TESTED: `test_read_api` (SSE), ADR-092; G-114, G-118 |
| getOperation | GET /operations/{operationId} | Operation | `operations.operations` (DDL) | — | — | S12 — IMPLEMENTED/TESTED: `test_read_api`; словарь initiator — G-112 |
| requestOperationCancellation | POST /operations/{id}/cancel | Operation | `operations.operations` | Idempotency-Key | OperationCancelRequested | S12 — IMPLEMENTED/TESTED: `test_write_api`, `test_operation_cancellation`, `temporal/test_operation_workflow`; события `operation.cancel_requested`/`operation.cancelled`; ADR-091; G-117 |
| listWorkerRunReadinessEvaluations | GET /worker-runs/{id}/readiness-evaluations | ReadinessEvaluation | `execution.readiness_evaluations` (DDL) | — | ReadinessGate* (`gateResultId` → DR-04) | S22, OpenAPI v1.4 и versioned history DTO |

## AsyncAPI v1.6 (78 сообщений) — группы

| Группа | Сообщения | Таблицы-источники | Этапы |
|---|---|---|---|
| Operation (16) | OperationAccepted…OperationWaitingForHuman, OperationFailedV1, OperationStateChanged, OperationChildCreated | `operations.operations`, `operations.operation_events` | S10, S12 |
| WorkerRun (26) | WorkerRunCreated…WorkerRunWaitingForHuman, WorkerRunFailedV1, WorkerResultSubmitted (`WorkerRunAccepted` — deprecated, AsyncAPI info) | `agents.worker_runs`, `agents.worker_run_events`, `agents.worker_results` (DDL отсутствует — DR-09) | S14, S23 |
| Readiness Gate | ReadinessGateBlocked/Completed/Stale (legacy), отдельный ReadinessEvaluation aggregate в DOC-008 v1.7 | `execution.readiness_evaluations`, `execution.readiness_check_results` | S22 |
| Task / Plan / Epic / Project (14) | TaskCreated…TaskStateChanged, PlanVersion*, PlanReplanned, EpicCreated, EpicGoalUpdated, ProjectCreated | ADR-016 | S09, S21 |
| Requirements / Sources / Impact (5) | RequirementVersionCreated, SourceVersionIngested, SourceChangeDetected, ImpactAssessmentCompleted, ImpactRevalidationRequired | ADR-016 | S09, S27, S30 |
| Artifact / CR / Baseline (7) | ArtifactVersionCreated, ArtifactValidationCompleted, ArtifactApproved, ArtifactPublished, ChangeRequestCreated/Approved, BaselineCreated | ADR-016 | S31 |
| Coordination / QA / Manager (7) | WorkerCoordination*, QAReview*, ManagerQuestionProposed, ManagerInteractionReceived | ADR-016 | S20, S24, S25 |

Транспорт всех событий: `audit.outbox_events` → dispatcher → `audit.inbox_messages` (DDL v1.0).

## Execution slice DDL v1.0 (DOC-065)

Есть в DDL (S14 добавил реестр `agents.worker_definitions`/`worker_definition_versions` — миграция 0016, в DOC-065 их нет): `operations.operations`, `operations.operation_events`, `agents.worker_runs`, `agents.worker_run_events`, `execution.readiness_evaluations`, `execution.readiness_check_results`, `platform.idempotency_records`, `audit.outbox_events`, `audit.inbox_messages`.
Требуются DOC-064 v1.2, но отсутствуют в DDL (DR-09): `agents.worker_results`, `audit.audit_events`, `work.task_dependencies`; `work.tasks` — только ALTER.

## Internal Worker contracts DOC-007 v1.1 (WORKING, ADR-021/101; внутренние, не публичный API)

Источник: `AI_RES_Worker_Contracts_v1.1.schema.json`, зеркало `contracts/json-schema/worker/`. Реализация: пакет `ai_res.worker_contracts`. Статус: S14 TESTED локально (Linux CI не запускался).

| Контракт | Точки валидации | Хранение | События | Этап / тесты |
|---|---|---|---|---|
| WorkerRunEnvelope | ENQUEUE, PRE_EXECUTION | не хранится отдельно (`worker_runs.execution_envelope_ref` — ссылка, S23) | — | S14 — `tests/unit/test_worker_contracts.py`; формирование и вызов в точках — S23 |
| WorkerResult | RESULT_RECEIPT, DOWNSTREAM | `agents.worker_results` (неизменяем, один на run) через `modules/worker_runs/results.py` | `WorkerResultSubmitted` (S23) | S14 — `test_worker_contracts.py`, `test_worker_result_service.py`; DOWNSTREAM-потребитель — S23 |
| WorkerNotice | RESULT_RECEIPT, DOWNSTREAM | не персистится (G-139) | — | S14 — форма проверяется (`test_worker_contracts.py`); хранение и обработка — S23/S24 |
| WorkerCoordinationRequest | внутри WorkerNotice | — (S24) | `WorkerCoordination*` (S24) | S14 — форма; логика — S24 |
| Реестр WorkerDefinition | — | `agents.worker_definitions`, `agents.worker_definition_versions` (миграция 0016, ADR-102; глобальный справочник, runtime SELECT-only) | — | S14 — `test_worker_definition_registry.py`; проверку возможностей делает Gate (S22, G-137) |

Расхождения: `workerRole` в WorkerResult — свободная строка (G-143); связь `output_contract_version` запуска с `contractVersion` не определена (G-136); изменения полей — NCP-04.

## Overlay S07 — `contracts/openapi/extensions/identity_auth.yaml` (WORKING, ADR-038/063; формализация — NCP-06)

| operationId | Метод / путь | Агрегат | Таблица | Заголовки контракта | События | Этап / тесты |
|---|---|---|---|---|---|---|
| login | POST /auth/login | Session | `iam.sessions`, `iam.credentials` | Origin; `x-idempotency-exempt` | — (аудит `AUTH_LOGIN_*`) | S07 — `test_identity_http`, `test_iam_login` |
| logout | POST /auth/logout | Session | `iam.sessions` | Origin, X-CSRF-Token | — | S07 — `test_identity_http` |
| getCsrfToken | GET /auth/csrf | Session | `iam.sessions` | cookie | — | S07 |
| changePassword | POST /auth/password | Credential | `iam.credentials` | Origin, X-CSRF-Token | — | S07 — `test_identity_http`, `test_iam_login` |
| beginMfaEnrollment | POST /auth/mfa/enrollment | MFA factor | `iam.mfa_factors` | Origin, X-CSRF-Token | — | S07 — `test_iam_mfa` |
| confirmMfaEnrollment | POST /auth/mfa/enrollment/confirm | MFA factor | `iam.mfa_factors`, `iam.mfa_recovery_codes` | Origin, X-CSRF-Token | — | S07 |
| verifyMfa | POST /auth/mfa/verify | Session | `iam.sessions`, `iam.mfa_factors` | Origin, X-CSRF-Token | — | S07 |

## G156 / ADR136 — development host checkpoint2026-11-18

ADR136 local host config0.1/tariff descriptor0.1 → protected explicit development inputs; public API/events/schema mirrors unchanged. Private control wire0.1 unchanged, env-only factory accounting-only; trusted context claim revalidation. Source/PG evidence и restrictions — [отчёт](increments/G02_candidate_development_host_REPORT.md).

## G156 / ADR136 — native configuration audit2026-11-18

Public/product API/events/schema mirrors и private control wire неизменны. Upstream GET live/from_db/provider/VK shapes проверены фактическим pinned Bifrost; это selected evidence, не full SQLite/hidden-state proof. Нормализован только порядок validated Mounts при local runtime hashing, descriptor comparison остаётся exact. [Audit6PASS/remaining integrity gate](increments/G02_bifrost_effective_isolation_REPORT.md); admission/profile approval не получены.

## G156 / ADR137 — private host0.2 и marker0.1

Public API/events/schema mirrors/private control wire неизменны. Host0.2 обязательный expectedIntegritySha256 → exact actual namespace+guardedhealth+sameboot;0.1не принимается. File marker0.1strict3fields/duplicate/version/hash/mode refusals → Go/Python tests; hardroute denial только в отдельном candidate binary, старые APIs/fixtures сохранены. [Evidence](increments/G02_candidate_configuration_integrity_REPORT.md). Human/profile/realprovider approval не получены.

## G02 · 2026-11-18

- S17 / DOC-011 §9 / SEC-003, SEC-004, SEC-012: versioned registry, fresh
  grants, bounded gateway и точный MCP allowlist. Связь с PostgreSQL и
  отрицательными тестами в [отчёте S17](increments/S17_tool_registry_tool_gateway_REPORT.md).
- S20 / DOC-006 §7.2 / DOC-068 v1.2 / DOC-084 v0.2: внутренний signed request,
  nonce и execution assignment boundary. Registry/manifest обновлены по
  scoped одобрению владельца, public contract сохранил прежние версии.
  Runtime подтверждение ADR-129/G-107 остаётся отдельным gate.
- S21 / DOC-006 §§3.2, 5.2–5.3 / Process §6: `decidePlanVersion` in the WORKING
  `contracts/openapi/extensions/plan_decision.yaml` overlay. The stored decision
  identifies the precise PlanVersion and SHA-256, with an approved dependency-closed set.
  Public `createTask` retains canonical v1.3 semantics and HTTP 201.

## G02 · PlanVersion draft по ADR-165

`POST /epics/{epicId}/plans` (DOC-006 §§3.2, 5.2–5.3, WORKING
`contracts/openapi/extensions/plan_decision.yaml`) → `plan.propose` →
`work.plans.last_version` CAS + `work.plan_versions` →
`aires.plan.version.proposed.v1` и audit в одной транзакции. Проверки в
`test_planning_http.py`, `test_manager_http.py` и сетевом native-кандидате.


### G03 · DOC-089 и подтверждённый старт

| Scope | Источник и реализация | Evidence |
|---|---|---|
| Чтение dispatch Plan v2 | DOC-089, DOC-068 v1.9, `platform_v2.py`, `platform_control.py`, 0105 | Signed HTTP с PostgreSQL для активного и чужого Workflow, Plan v1, nonce, неизменного повтора и ожидания |
| Подтверждение первого WorkerRun | DOC-055 v1.8, DOC-057 v1.3, DOC-061 v1.5, `readiness_dispatch.py`, 0106 | Событие v1 с точными ссылками, атомарный scope входа, проекция, audit и Outbox. Штатный `READ_INPUT` остаётся в интеграции |


### G03 · DOC-090

| Scope | Источник и реализация | Evidence |
|---|---|---|
| Точная заявка и решение Manager | NCP-24, DOC-068 v1.10, DOC-090, 0111, `manager_coordination_control.py`, `platform_v2.py`, `platform_control_client.py` | ar2/ACL PostgreSQL и TLS. Изолированы неизменяемое решение, отдельная Policy и каждый последующий Gate. |

### G05 · S26 срез A · решения человека по версии требования

| Scope | Источник и реализация | Evidence |
|---|---|---|
| `confirmRequirementVersion`, `decideRequirementVersion` | DOC-003 v2.7, DOC-006 §5.2, DOC-018 v1.5, WORKING `contracts/openapi/extensions/requirement_decision.yaml`, `RequirementRepository.decide_version`, действия `requirement.confirm` и `requirement.decide` в политике `2026-12-12.1` | `test_requirement_decision_http.py` (10 тестов) и матрица `test_policy_engine.py` на PostgreSQL |
| События `requirement.version.confirmed`, `.approved`, `.rejected` | WORKING `contracts/asyncapi/extensions/requirement_decision_events.yaml`, реестр `DOMAIN_EVENT_TYPES` | Конверт из Outbox проверяется по схеме базовой AsyncAPI v1.7 с этим overlay |
| `getRequirement`, `getRequirementVersion` | DOC-003 v2.7, DOC-006 §5.2, WORKING `contracts/openapi/extensions/requirement_read.yaml`, `ReadQueries.get_requirement_version_detail`, действие `requirement.read` | `test_read_api.py` (404 без раскрытия, ETag, схема) |
| `listDecisions`…`listHypotheses`, `getDecision`…`getHypothesis` | DOC-051 v1.2 §5, WORKING `contracts/openapi/extensions/typed_objects.yaml`, `ReadQueries.get_typed/list_typed`, действие `uncertainty.read` (политика `2026-12-12.3`) | `test_typed_objects_http.py` (ETag, курсор, 404 без раскрытия, схема) |
| Typed Decision, Assumption, Risk | DOC-051 v1.2 §5, WS-MVP-08, WORKING `contracts/openapi/extensions/typed_objects.yaml`, `modules/decisions/registry.py`, действия `uncertainty.*` в политике `2026-12-12.2` | `test_typed_objects_http.py` (9) и матрица `test_policy_engine.py` на PostgreSQL |
