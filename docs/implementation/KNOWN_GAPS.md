# KNOWN_GAPS

## G03 · фактические оставшиеся пробелы · 2026-11-27

ADR-277–283 закрывают прежние низкоуровневые пробелы model fence, acceptance mapping,
completeness, QA obligation/authority, configured runtime, подписанного Manager review,
receipt recovery и owned QA/listener composition. Исторические списки ниже не являются
указанием повторить эту работу. Configured runtime не доказывает живой provider.

Открыты: NCP-32 (PROPOSED, не утверждён); credentialless model-call adapter и отдельная
purpose-bound Manager budget authority; S24 Manager coordination reasoning/derived
runtime path; Task/DAG/Operation completion по DOC-002 §27.1. Run COMPLETED сам по себе
не завершает Task. Completion-код/событие/миграция не реализованы. Общие G7/pre-pr,
migration/security/supply-chain и Linux CI ещё не выполнены на итоговом SHA.
Работа остановлена по просьбе владельца после текущего checkpoint.
[Scope и evidence](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

## G03 · ADR-275

`RULES` для первого PRIMARY теперь получает данные из S18 и точного Context;
наличие утверждённых применимых production rules остаётся условием допуска.
Открыты `COMPLETENESS`, `RISK` с планированием QA, методы проверки критериев,
`RUNTIME` и привязка живого каталога для непустого tool scope. ADR-276
подключил запись ошибки Rules и штатный retry технической ошибки;
обновление `BLOCKED` остаётся явным. Открыта сериализация деактивации
профиля модели на этапе выдачи grant и записи Gate; пока это не является
доказательством живой runtime-привязки.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).

## G03 · OpenCode checkpoint ADR-274

Выдача grant и запись лимита больше не являются открытым низкоуровневым
пробелом: `PlanPrimaryProducer` повторяет их идемпотентно, а Policy сверяет
активные Manager/Plan/Context/Worker/model факты и повторяется в финальном
tenant UoW. До активации сохраняются обязательные пробелы остальных фактов
Gate: `RULES`, `COMPLETENESS`, `RISK`, `RUNTIME`, точные output contracts и
verification methods. Нельзя подставлять тестовые PASS. Также остаются
обработка coordination S24, назначение QA/acceptance/rework S25, сквозная
native проверка, полный pre-pr, Linux CI и независимое review Codex.

Прежний перечень обязательных условий сохранён ниже.

## G03 · Обязательные условия перед активацией

- S22/S23. Approval consumer поддерживает выбор Plan v2 по ADR-263
  и подготовку Task по ADR-264. ADR-265 связывает возобновление с успешной
  оценкой и готовым dispatch. ADR-266 поддерживает запись лимита в
  ожидании для точного назначения. Штатная композиция требует
  источника лимитов, Policy и producer dispatch. ADR-262 использует последнее подписанное решение
  PRIMARY при записи первичной оценки и требует доказательство на границе
  lease для назначений NCP-27. ADR-261 повторно запрашивает факты после допуска модели
  и сверяет их с сохранённой оценкой и lease. ADR-267 читает Plan,
  Task и предшественников под блокировками. ADR-268 добавляет
  локальные проверки WorkerDefinition, acceptance schema, Context и
  исходных объектов. ADR-269 сверяет grant и точную запись лимита.
  ADR-271 материализует `CREATED` из сохранённого решения Manager.
  ADR-272 добавляет защищённый `PREPARING` и фиксацию лимита по grant
  в каноническом ожидании. ADR-273 подключает первую оценку и
  повтор её `EVALUATOR_ERROR`. Штатная выдача grant остаётся открытой.
  Открыты штатный источник входа и решения Manager, вызов подготовки
  и последовательность защищённых действий от кандидата до Gate.
  Авторизация объектов и выдача grant по живой Policy, расчёт лимитов
  и положительные вердикты для штатного producer остаются открыты.
  ADR-270 поддерживает повтор после сохранённого BLOCKED
  для корневого PRIMARY с действующими grant и бюджетом. Открыты
  вызов из штатного producer и контролируемое восстановление
  для других назначений или при отсутствии пригодного бюджета.
  Открыты прочие источники и гарантии актуальности изменяемых фактов
  до подтверждения старта по версии, сроку или блокировке источника.
- S24. Кандидат координации требует исключительной связи с заявкой до
  подготовки dispatch и собственного purpose. Текущий первичный путь
  классифицирует корневого кандидата как PRIMARY. Для отдельного
  CONSULTATION/DELEGATED_SUBTASK нужны повторная проверка решения Policy
  и обработка точного сигнала внутри Plan v2.
- S25. Blind-first QA требует авторизованного доступа к содержимому
  доказательств для оценки результата. Сценарий со ссылками подтверждает
  привязку, а оценка содержания остаётся открытой. До активации также
  нужны штатное назначение Review, Manager acceptance и rework producer.
  Противоречивый PASS и обход уже назначенного Review исправлены в ADR-259.

[Независимое review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#приёмка-штатной-цепочки-g03).

## G03 · После решения по NCP-27–29

Нормативные варианты согласованы владельцем. NCP-27 требует штатного
Manager producer, текущего Policy и использования последнего применимого
решения при оценке Gate. NCP-28 требует штатной подготовки производного
назначения и native проверки полного цикла. NCP-29 требует штатного
publisher и обработки сигнала Manager с повторным допуском DOC-090.
Обязательный общий pre-pr и Linux CI G03 остаются открыты.
[Паспорт](groups/G03_WORK.md).

**G03 · ADR-249.** Backend принимает собственную начальную оценку
rework Run. Штатная подготовка живых фактов, формирование кандидата и
контракт защищённого первого входа остаются открытыми. Для входа
зарегистрирован NCP-28, для штатного первичного запуска — NCP-27.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

**G03 · ADR-248.** Закрыт внутренний шаг материализации rework Run.
Открыты штатная доставка решения Manager, подготовка и авторизация
кандидата, новый Gate в штатной оркестрации и общая приёмка.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

**G03 · ADR-247.** Backend связывает Manager Review с переходом
в rework. Остаются штатная доставка авторизованного решения, создание
и запуск производного назначения с собственным Gate, native приёмка
и NCP-27 для первичного запуска.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

**G03 · ADR-246.** Проекция подписанного результата QA проверена с
подготовленным назначением. Открыты штатная выдача QA из решения Manager,
автоматизация rework, live факты Gate, NCP-27 и общая приёмка. Запуск
consumer подтверждён через ASGI lifespan с PostgreSQL. Запуск в полном
native стеке и TLS транспорта остаются открытыми.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#проверка-запуска-обработчика-qa-через-delivery-control).

**G03 · ADR-245.** Первый подписанный вход независимого QA проверен
с подготовленным Review, назначением и фактами Gate. Для штатного
пути остаются создание QA-назначения из решения Manager, rework
и общий native сценарий. Обработчик результата описан в ADR-246.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

**G03 · ADR-244.** Первый PRIMARY вход с подготовленными фактами
проводит запрос через штатную подпись и доменный старт. Для
подключения в продукте остаются источник решения Manager,
авторитетные live факты Gate и общая приёмка. NCP-27 остаётся открытым.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

**G03 · ADR-243.** Внутренний ledger покрывает точный PRIMARY
запрос, в том числе резерв и проверку перед транспортом. Для
штатного включения требуются реальные факты Gate и авторитетный
модельный допуск, подключённые к ADR-244. Нужна общая
приёмка G03.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

**G03 · ADR-242.** Повтор PRIMARY по DOC-088 использует сохранённый
конверт и точное назначение. Для штатного включения остаются
первый защищённый вход, живые факты Gate и подключение модельного
допуска к внутреннему ledger ADR-243.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

**G03 · ADR-241.** Собран защищённый первичный конверт в транзакции
старта. Для штатного пути нужны авторитетный источник методов проверки
для `OUTPUT`, штатные факты Gate и выдача первого DOC-088
`READ_INPUT` с проверенной модельной привязкой. Проекция ADR-241
покрывает первичный Run без инструментов.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

**G03 · ADR-240.** В Backend есть атомарная команда первичного
назначения из подготовленных фактов. Полный producer ещё должен
получить точное решение Manager (NCP-27), собрать живые факты и вызвать
команду. Замена оценки требует синхронизации с native Activity issuance
и записи отдельного stale event. Первый DOC-088 вход остаётся открытым.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

**G03 · S24 · DOC-090.** Внутренние команды и клиент реализованы.
Маршрут уведомления из сохранённого события проверен в ADR-252.
Типизированное чтение клиентом Manager проверено в ADR-253.
Проверка уже подготовленного кандидата выполнена в ADR-254.
Наличие запрошенных версий в Context кандидата проверяется по ADR-255.
Native полномочие на отправку описано в NCP-29.
ADR-250 проверяет порядок блокировок при конкуренции с отменой, а
ADR-251 сверяет сохранённую версию заявки до Policy.
Штатный запуск требует связанного локального Policy adapter,
доставки заявки активному Manager и проверенной подготовки
кандидата. HANDOFF требует disposition. Новый WorkerRun по-прежнему
проходит отдельную Policy и свежий Gate.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанные-команды-manager).

**G03 · Native Plan v2 recovery.** NCP-26 и ADR-239 добавили
проверенный маршрут восстановления после записанного READY и
отказа native schedule при отзыве grant. Для штатного включения
требуется действующая конфигурация доверенного tenant-scoped
reconciliation и готовый штатный producer Worker. Полная приёмка
остаётся частью общего цикла G03.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#восстановление-plan-v2-после-отказа-schedule).

**G03 · Штатный Worker execution.** ADR-234/235 добавили Backend-команду
подтверждения `RUNNING` и приватное чтение готового назначения. В
несобранном штатном пути остаются Plan v2 producer, живые входы Gate,
узкий первый `READ_INPUT`, provenance и повтор обычного входа, native
replay, Manager-действия NCP-24 и запуск QA/rework. Реальный профиль
требует отдельного допуска OD-21.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).

**G03 / ADR-224–233.** Gateway сверяет точный профиль и фиксирует
одноразовый claim. Отказ до claim закрывает `PREPARED` с аудитом.
0100 резервирует бюджет QA и продукта под точный запрос. 0101 после
claim перепроверяет живой допуск и оба открытых резерва перед транспортом.
Записанный `CLAIMED` сохраняется для сверки исхода при потере ответа или
отказе после claim. ADR-229 добавляет resolver точного профиля и финальную
сверку 0102 при выдаче входа. ADR-230 связывает модельные сообщения
с сохранённым конвертом и отвергает выдержки без привязки к нему.
ADR-231 сохраняет привязку пары резервов к попытке и запросу.
ADR-232 перед отправкой подтверждает активный observed claim в том же UoW.
ADR-233 использует команду закрытия известного `PREPARED` при отмене.
Guard использует уже построенный ticket, если отмена пришла до возврата
из begin. Если точный ticket недоступен или PostgreSQL не подтвердил
закрытие, применяется сверка оставшейся записи.
Открыты штатная конфигурация с утверждённым
профилем, узкая команда первого старта, `RUNNING`, provenance первичного
текста и диспетчеризация Plan v2.
[NCP-25](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-25--единственное-событие-подтверждённого-старта-workerrun) · [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#закрытие-допуска-модели-до-отправки).

**G03 / ADR-220.** Plan v2 проверяет сохранённый QA Review при первом
старте и защищённом повторе. Открыты штатное назначение QA и выдача
по DOC-088 из сохранённого scope.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#привязка-защищённого-допуска-qa-к-review).

**G03 / ADR-219.** LangGraph формирует итог назначенного независимого QA.
Открыты штатное назначение, выдача входа по DOC-088 и сквозная проверка
через Temporal.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#результат-независимого-qa-из-langgraph).

**G03 / ADR-218.** Доверенный Backend сохраняет отдельный Manager Review
для `STANDARD` с сохранённым `LOW` и поддерживает доработку из этого
решения. Для штатного пути нужны детерминированный источник риска и Policy,
команда из Manager Runtime и планирование нового Run в Temporal.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доработка-в-режиме-standard).

**G03 / ADR-217.** Доверенный Backend атомарно записывает QA-backed
решение Manager и терминальный переход. Штатная передача решения из
Manager Runtime и планирование следующего Run остаются открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#запись-решения-о-доработке).

**G03 / ADR-216.** Доработка через Backend создаёт отдельный Run из
сохранённого решения, связанного с Review и findings. Открыты штатная
передача решения и запуск в Temporal.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-run-для-доработки).

**G03 / ADR-215.** Общий счётчик освобождает место после подтверждённого
успешного завершения при Backend и DOC-088 приёме. Ранее завершённые
заявки без маркера 0091 по-прежнему занимают место. Правила освобождения
для остальных исходов ждут полного жизненного цикла координации.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#общий-лимит-незакрытых-заявок).

**G03 / ADR-214.** Успешная координация дочернего Run отражается в аудите
и Outbox после принятия точного WorkerResult. Штатный producer приёмки,
доставка разрешённого результата родителю и обработка иных исходов
остаются открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#событие-успешного-завершения-координации).

**G03 / ADR-213.** Решения Manager и Policy, аудит и Outbox записываются
атомарно. Очередь выдаёт события решений после события заявки. Штатный
dispatcher обслуживает Start/Cancel. Путь в Manager Runtime открыт по NCP-24.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#события-решений-manager-и-policy).

**G03 / ADR-212.** В тестовой композиции DOC-088 принимает три вида
вложенной заявки и атомарно сохраняет `REQUESTED`, Notice, receipt,
аудит и Outbox. Штатная доставка и решение Manager Runtime ожидают NCP-24.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#вложенная-заявка-через-workernotice).

**G03 / ADR-211.** Вставка заявки `REQUESTED` существующим Backend атомарно
добавляет Outbox и аудит. Штатный dispatcher обслуживает Start/Cancel.
Для передачи заявки Manager Runtime, её чтения и записи решения открыт
NCP-24. Штатную композицию вложенного Notice ведёт ADR-212.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарное-событие-заявки-координации).

**G03 / ADR-210.** Обычные WorkerNotice записываются через приватный
DOC-088 с точным retry и атомарным аудитом. Заявкам координации нужны
сохранение `REQUESTED`, доставка Manager и применение независимых решений.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#защищённая-запись-workernotice).

**G03 / ADR-209.** Plan v2 сравнивает сохранённую и повторно вычисленную
оценки с точными вердиктами. Открыта штатная сборка живых фактов правил,
допущенных tools, бюджета, runtime и отдельной оценки Manager для первого
`READ_INPUT`. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#точная-сверка-оценки-ready).

**G03 / ADR-208.** Приватная запись WorkerResult требует scope первого
входа, точный выходной контракт и текущий ar2/grant. Узкая команда фиксирует
состояние, событие, Outbox, результат и аудит атомарно.
Штатный первый `READ_INPUT` под Worker Backend-ролью ещё требует
полного живого источника Gate и Manager assessment. Получение назначения
штатным Plan v2 остаётся открытым по NCP-23. Дальнейшая интеграция включает
Notice, proposal/tool scope, штатный запуск coordination и independent QA.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#допуск-входных-ссылок-и-транзакционная-запись-результата).

**G03 / ADR-202–206.** Worker Policy сверяет точный manifest и актуальность
закреплённых версий под блокировками. Checkpoint broker и его клиент,
хранилище бюджетов продукта и WorkerRun, а также персистентность S24/S25
реализованы. Штатный Plan v2 пока не формирует Worker dispatch,
Backend-команды первого input/notice/result не подключены, а
coordination и QA не запускаются штатным Workflow. Для G-145 остаётся
подключить комбинированный ledger к защищённому шлюзу. Для G-150 нужны
серверная классификация фактического входа и egress для точного профиля.
[Паспорт G03](groups/G03_WORK.md).

**G03 / S23 · ADR-192–201.** Native frontend сверяет schedule, Worker SAN,
выдачу токена и подтверждение результата с Backend. До штатного запуска
открыты штатная выдача Worker dispatch из Plan v2, cancel команды точной Activity,
версионированный HTTP-вход DOC-088 и узкая команда Worker Backend для
старта и выдачи входа. Предварительная проверка Worker ar2 и latest
receipt, включая повтор с точным Result ID, проходит под выделенной
Backend-ролью (0068–0069). Смена Task row version закрывает повтор
со старой оценкой, в том числе при изменении рабочего статуса.
0070 повторяет проверку полномочий и Result под блокировками для повтора.
0071 проверяет полномочия и lease под блокировками для первого входа.
ADR-200 сверяет живую запись Run grant в PostgreSQL и ограничивает срок
lease. ADR-201 подключает обязательный Policy port к первому и повторному
входу, проверяет версию и подтверждает привязку после блокировок.
Штатный источник Policy должен подтверждать ACL точного контекста.
Следует подключить фактическое чтение входа в тот же UoW и проверку
идемпотентности перед модельным эффектом. Первый старт
Plan v2 уже требует последний native receipt и финальный Gate в PostgreSQL.
Синтетическая фикстура покрывает транспорт и PostgreSQL.
Для штатного первого старта Backend должен собрать актуальные Policy
и входы всех проверок Gate, затем атомарно записать переход, событие,
Outbox и аудит под Worker Backend-ролью. Живые Manager/Policy выдача,
бюджет, broker, сверка доменных эффектов v2 и redaction token
в SDK Core при гонке completion/cancel входят в приёмку.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md).

**G03 / S22.** NCP-20 закрывает контрактный пробел для пяти отдельных
событий ReadinessEvaluation и канонического
`com.aires.worker_run.created.v1` (часть G-56/NCP-11). DOC-050 v1.4 добавляет
историю с nullable-полями для `EVALUATOR_ERROR`. Все классы MVP требуют
семантической оценки Manager по OD-22. Локальный допуск проверяет
актуальную задачу, PlanItem, предшественников и контекст, затем требует
повторную проверку lease в транзакции первого старта. До native запуска
остаются живые источники Gate, автоматическое переоценивание stale
и native admission по утверждённому NCP-22. Локальная гонка со сменой статуса WorkerDefinition
устранена в 0061.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md).

**G02 / ADR-184/185.** Сохранение stock history, drain синтетической Activity и
rollback ожидающего legacy Run проверяются в отдельном PostgreSQL/Temporal.
Требуются готовность конкретного стека и подтверждённое отсутствие открытых
legacy Run перед переходом. Для штатного Manager открыты инженерная сборка
допуска контента/модели и долговечный бюджет G-145, а также общая приёмка
G-107. Итоговый `make pre-pr` прошёл в Linux VM с отдельным Docker
Engine. Персональная лента получила
отдельные индексные seek для продолжения. Исторический anti-join источника
планировщика сохраняет MEDIUM по нагрузке. Обновлённый native образ проходит
обязательный отдельный скан с 0 исправляемых HIGH/CRITICAL.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 / ADR-183.** Целевые процессы Temporal, Platform, Delivery и Outbox
пройдены на изолированном стенде. Допуск контекста/модели штатного Manager,
активация producer, переход с существующей историей и полный G-107 сохраняются.
Для `make pre-pr` общий Docker проект `ai-res` занят relay G156, его сеть
`172.28.20.0/24` конфликтует с отдельным проектом базового Compose.
[Паспорт G02](groups/G02_WORK.md).

**G02 / ADR-181–182.** В базовой конфигурации Compose сохраняется stock
Temporal. Персональная лента и настройки сводок проверены на PostgreSQL.
Для v0.4 требуется доказанная классификация точного текста. Для доставки
остаётся MEDIUM по пропускной способности при длинной истории получателя.
Исторический anti-join может исчерпать выделенный таймаут, в том числе в
запросе обязательной доставки. Требуются измерения перед приёмкой нагрузки.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107 / ADR-180.** Reconciliation schedule теперь ограничивает pre-ACK
и post-ACK одной явно заданной allowlist назначенных типов; повторяющиеся
JSON keys отвергаются. Legacy остаётся Manager-only. Это не создаёт producer
и не доказывает полный цикл Outbox/Operation/Temporal. Открыты исчерпанный
Start без доказанного Run, штатное native wiring и общие G-107 gates.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 / проактивность.** ADR-172 реализует группировку и настраиваемую частоту
для принятого набора событий. Проверены отложенная сводка,
точный scope, повторы, обязательные события и переход летнего времени.
DOC-001 «Управление проактивностью и уведомлениями» требует сводки
некритичных событий и сохраняет обязательные критические уведомления.
Каналы MVP, предпочтения частоты и пороги эскалации в DOC-001 открыты.
Проектный SSE служит журналом событий и восстановлению состояния по
ADR-033/092. Доставка и настройки проактивных уведомлений остаются
отдельной задачей S20. [Паспорт G02](groups/G02_WORK.md).

**G-107 / ADR-168–170.** Проверенный Run отменяется по exact mTLS identity.
При возможном Start до binding отмена даёт `409 OPERATION_NOT_READY`.
Изолированный Temporal подтверждает тот же Run при повторе. Открыта
сверка, если Start был допущен, повтор исчерпан и доказательства Run нет.
ADR-174 закрепляет решение владельца по DOC-061 §18. Backend проверяет
точное поколение и действующего `PROJECT_ADMIN` с MFA. Для штатной
активации остаются штатный защищённый dispatcher и общие gates.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107 / ADR-167/168.** Назначенные START и CANCEL разграничены с обычными в Outbox
claim и lease-expiry quarantine. Сохраняются durable intent и проверка
отдельной runtime authority. ADR-176 ограничивает claim и карантин точным
namespace и сохраняет недоказанный маршрут в карантине. ADR-177
соединяет существующие доверенные Backend-команды и Temporal-клиенты.
NCP-19 и ADR-178 подключают два процессных entrypoint через exact
lease. ADR-179 разделяет Outbox signer и узкий verifier allowlist.
Открыты целевые Compose secret mounts, проверка сетевой достижимости и
штатная native Temporal identity wiring.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 / S20, 2026-11-21.** Восстановление текущего состояния Epic проверено
внутренним PostgreSQL-запросом. ADR-175 связывает Proposal с точной выданной
версией в проверенном private v5. Открыта штатная активация. Для истории v0.4 схема
`sources.source_versions` предоставляет immutable checksum и provenance,
но не предоставляет назначенную версии классификацию или доказанную связь
с текстом ответа. До такого источника доказательств выдача истории остаётся
закрытой. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107 / ADR-164.** Изолированный PostgreSQL/Temporal прошёл многостраничную
выдачу Workflow Task и повторную проверку допуска. Evidence относится к
назначенным Manager и Plan Workflows стенда. Открыты штатная композиция,
другие режимы таймаутов и повторов, неоднозначные внешние эффекты Manager и
общая приёмка. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107 / ADR-162, 2026-11-20.** Exact Run после ACK сопоставляется с доменными
эффектами PostgreSQL. Безопасная коррекция Plan и audit-first обработка
неопределённого исхода реализованы. ADR-163 устранил блокировку native
`RespondActivityTaskFailed` и `FAIL_WORKFLOW_EXECUTION` для точной Plan
Activity при полной полученной History. Подтверждены `FAILED`, доменная
коррекция и replay. Native `START_TO_CLOSE` Manager после ACK также подтверждён
на изолированном Temporal. Открыты штатная композиция, многостраничная
History, другие режимы таймаута и повторов, разрешение неоднозначных внешних
эффектов Manager и общая приёмка.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107 / S20–S21, 2026-11-20.** Допуск статуса по ADR-160 реализован через
private auth-control, миграцию 0048 и минимальный промежуточный ответ native
Temporal. Точная причина терминального состояния и доменный эффект требуют
собственных доказательств. Штатный защищённый запуск, наблюдение и settlement
остаются открытыми. Допуск статуса не меняет доменную Operation.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107 / S21, 2026-11-20.** Потеря первого успешного ответа Start до
binding проверена сетевым кандидатом. Deadline моделируется после принятия
Start на границе publisher, повтор использует реальный Dispatcher. Отдельно
ADR-158 подключил opt-in обработку Plan approval. Для целевого runtime
остаются независимая Plan authority, stock process wiring, сбои процесса
и сверка фактических эффектов после ACK.
[Паспорт G02](groups/G02_WORK.md).

**G-104/G-106/G-107, 2026-11-20.** ADR-157 проверил автоматический повтор
Outbox при потере отметки после привязки Run на сетевом кандидате.
Открыты целевые identities и процессы, loss до binding через штатный
контур, естественная lease expiry/process crash и post-ACK effects.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-104/G-106/G-107, 2026-11-20.** ADR-156 подтвердил native Manager Run с
private ar2 и PostgreSQL `verify-full` на изолированном кандидате.
Открыты target topology и service identity wiring, ar2 при целевом
restart/restore, replay Outbox и post-ACK effects.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-104/G-107, 2026-11-20.** ADR-155 подтвердил logical restore history/visibility
и перезапуск Temporal в отдельном Compose. Целевые identities и secrets,
восстановление PostgreSQL/Platform authority в целевом стеке, повтор Outbox,
потерянный Start и post-ACK остаются открытыми.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-104/G-107, 2026-11-20.** ADR-154 подтвердил history/visibility на временном
PostgreSQL и internode gRPC mTLS для History/Matching. Открыты целевые identities,
TLS к PostgreSQL, membership TLS и проверка остальных внутренних сервисов,
restart/restore, потерянный Start, повтор Outbox и сверка после ACK.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-104/G-107, 2026-11-20.** ADR-153 закрепляет Linux-сборку изолированного
native PoC. Целевой PostgreSQL runtime, mTLS identities, восстановление
и G-107 в полном scope требуют отдельной реализации и приёмки.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107, 2026-11-20.** ADR-152 реализует периодическую сверку до ACK в Backend,
подключённую к изолированному native Temporal. Открыты целевой native образ и
identity, восстановление до привязки, повтор Outbox и сверка после ACK.
[Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107, 2026-11-20.** Отдельная identity наблюдателя и exact Describe до ACK
локально проверены на native Temporal через ar2 и PostgreSQL, ADR-151. Открыты
целевая конфигурация наблюдателя, планировщик, потерянный Start ACK на целевом
транспорте, повтор Outbox и проверка фактических эффектов после ACK.

**G-107, 2026-11-20.** ADR-150 добавляет постраничный обход за один проект
для активных bound Run до ACK. Production observer admission, подключение
планировщика, повторная доставка Outbox и сверка побочных эффектов после ACK
остаются открытыми. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G-107, 2026-11-19.** По отдельному подтверждённому сбою до start ACK
проверены exact bound Run, повторная проверка версии и отзыва, один переход
и аудит. Открыты production observer, периодическая сверка, повторная доставка Outbox и reconciliation последствий после ACK. G-107 остаётся OPEN.

**S20, адаптивный контекст.** Согласование NCP-14 закрыто, DOC-086 v0.4 и input
reasoning локально проверены. Protected handler возвращает пустую историю.
Определение допустимого контекста по текущему Policy/ACL и классификации
остаётся OPEN. Запись взаимодействия сама по себе не доказывает классификацию
текста ответа. [Решения владельца](DECISIONS_PENDING.md).

**G02, текущий срез.** G-104, G-106, G-107, G-110 и G-111 остаются OPEN.
Isolated native mTLS/receipt PoC, ar2 private TLS, scoped DB control и
проверяемая обработка терминального наблюдения реализованы частично. Открыты
native auth-control production wiring, полный reconcile loop, routing producer
и совместные runtime gates. Это уточняет исторические строки о полном отсутствии
кода. [Рабочий checkpoint](groups/G02_WORK.md)

**SLICE-01, 2026-11-18:** локальный реальный эксперимент TESTED: profile/MFA,
общий лимит10USD, actual governed result и grounding доказаны. V1 diagnostic loss
устранён; V2 JSON/line-offset нарушения стали regression tests, V3 прошёл. Это не
оценка полноты требований или production readiness; один публичный MIT документ
мог входить в обучение. Полный pre-pr/exact Linux CI PASS; PR34 merged, SLICE закрыт.
[Отчёт](increments/SLICE-01_requirements_experiment_REPORT.md). Исторические ниже
«SLICE не начинать/MFA не завершена» относятся к прежнему STOP, не к текущему поручению.


**Final local gates:** contracts22/Renovate10/backend2853/fast1538/PG31/infra369/
runtime148/PoC19PASS; scanner0findings; rebuiltAPI14reviewedfiles/0hashmismatch и
trustedTLS admin login/logout PASS. Pre-pr scanner false positives исправлены,
завершён scoped resume exit0 без повтора полного backend; исходныйpre-pr exit2
не объявляется exit0. Следующий шаг только delivery PR34/exactLinuxCI, затем STOP
для обновления контекста. SLICE-01/G02 не начинать. После CI обновить evidence
ЛОКАЛЬНО без ещё одного docs-only push.

**Актуально, 2026-11-18 / ADR141.** По поручению владельца завершить все реализации
перед SLICE-01; SLICE-01/G02 не начинать, после завершения сохранить контекст.
Observed gateway draft373 интегрирован в root, HIGH reverse-SSE и final caller
reauthorization исправлены. Реализованы полный offline owner profile/Bifrost
approval CLI, exact auth/MFA/Policy/evidence, atomic audit/replay и one-APPROVED.
Новых migrations/grants/ALLOW/canonical/public API changes нет. Два независимых
source reviews APPROVE/open0; [20hashes](reviews/G02_OBSERVED_APPROVAL_CODE_HASHES.json),
[отчёт](increments/G02_identity_admission_operator_REPORT.md),
[review](reviews/G02_OBSERVED_APPROVAL_REVIEWS.md), [ADR141](decisions/ADR-141-observed-gateway-profile-approval.md).

Backend2853PASS/541existingwarnings; fast1538PASS/mypy204/15imports; final affected
PG31PASS/17.04s. Full pre-pr дошёл до scanner false positives; expressions исправлены
без ослабления checks, оставшиеся infra/runtime/PoC gates завершаются отдельно,
полный backend повторно не запускается. Точные команды/exit codes — в отчёте.
Git: feat/g02-manager-tools-planning, проверенная база1e971f5 + scoped20code/test
files и docs. PR34 остаётся текущей доставкой; один итоговый code+docs push после
локальных gates. Не делать второй checkpoint push ради слов/CI evidence.

Владелец подтвердил50USD/месяц и INTERNAL для обычных данных без ПДн/коммерческой
тайны, затем явно поручил самому создать default admin; дальнейшая персональная
настройка — позже с его помощью. Штатный bootstrap создал AI RES / Administrator /
admin@ai-res.local с уникальным случайным паролем в ignored
infra/secrets/local-admin/initial_password (0600,parent0700). Trusted HTTPS login200 /
opaque cookie / Origin+CSRF logout204 PASS, secret values не выводились.
Новых вопросов о создании default admin не задавать; пароль/metadata не коммитить.

Реальный model profile не утверждён/не включён, MFA не подделывалась. Настройка и
личная приёмка отложены владельцем; code readiness не заменяет эти действия.
Provider calls этого продолжения0, original10USD/8attempt account не менялся:
последнее подтверждённое6attempts/0.6005034usedOrReserved/9.3994966remaining.
Actual timeout не наблюдался в прежнем live case, не заявлять PASS. Перед любым
дальнейшим candidate call требуются свежие source/config/tariff/original balance.
G156 code locally TESTED, полный real-provider admission NOT VERIFIED; G02/S17/
S20/S21 и SLICE-01 NOT_STARTED. Остановка после текущей доставки для обновления
контекста. История ниже не очередь новой работы и не отмена актуального scope.

---

Исторические checkpoints:

**Последнее уточнение владельца:** лишний documentation push вызвал CI44312593429;
этот повтор отменён, COMPLETED/CANCELLED подтверждено. Runtimecode38 уже имеет
обаCI SUCCESS;1e меняеттолькодокументы. Не запускатьновуюработу/тесты/push/CI
до продолжения после обновленияконтекста. Это уточнение сохранено только локально.

**Последний docsHEAD1e971f5:** automaticrepeat PRCI44312593429 IN_PROGRESS,
contractsPASS; runtimecodeidenticalverified38. Finalcontext уточнёнлокальным
docs-onlydiffбезновогоpush. Поручениеприостановленодляобновленияконтекста владельцем;
G156 остаётся IN_PROGRESS, draft373/HIGH не интегрирован.

**Checkpoint перед обновлениемконтекста:** CODE38f5955 technicalCIpush+PR alljobsPASS,
Go/race/vet/native12PASS, guardedidle922.37s/182checksPASS. FullG156/modelactivation
ещёНЕзакрыты. Productobservedwiring сохранён отдельно вLOCALbranch
wip/g156-observed-wiring-checkpoint@3733825, неintegrated/published:1495purePASS,
knownHIGHreverseSSEdrift NOT_FIXED, noindependentreview/PG/pre-pr/CI.
[Draftcheckpoint](reviews/G02_OBSERVED_WIRING_DRAFT_CHECKPOINT.json).
По просьбе владельца после текущихтестов работа остановлена дляобновленияконтекста.


**Актуальный прогон2026-11-18:** localpre-pr PASS(backend2740/infra369/runtime148/poc19/contracts22);
HEAD504ceb0 LinuxPR44300787624/push44300778838 alljobsPASS, backend2740/541warnings/14:31,
locked dependency auditclean. На реальном DeepSeek TEXT/JSON/TOOL/SSE COMPLETE/capabilitytrue,
stablefingerprintbc19ba97cbe016479903222bb1578db6, usage+ledgerKNOWN. CANCEL locally
closed; initialCLI accountingunconfirmed thenauthoritativeSETTLED/UNKNOWN/fullreserve.
TIMEOUTcase returnedCOMPLETE within10s: timeoutNOTOBSERVED. Original6/8attempts,
used+reserved0.6005034USD,remaining9.3994966,pendingfalse/blockedfalse; providerbilling
notverified. [Metadata evidence](reviews/G02_FLASH_LIVE_EVIDENCE.json). No humanmodelapproval.
Concrete15minhousekeepingSQLdrift found/isolated; minimal3file candidate routingstore
fix source-reviewed twiceAPPROVE/open0, build/native/longidle/newexactCI running.
No newstage/framework, noSQLexceptions/auth weakening. G156 IN_PROGRESS; product
profile/observedgateway/human/SLICE prerequisites remain, G02 NOT_STARTED.


**G156 / ADR140,2026-11-18:** isolated identity operator/globaldecision audit
теперь локально TESTED (306jointPGPASS/два independent APPROVE), launcher existing
contexts локально проверен22purecases/два reviews. [Отчёт](increments/G02_identity_admission_operator_REPORT.md).
Это закрывает прежнее отсутствие executor, сохраняет отдельными real owner binding,
full Bifrost/profile human acceptance/product observed gateway. First profileless
probe их не требует: текущие blockers — finalchecks/CI и actual guarded setup;
provider key уже добавлен владельцем локально как SOPS ciphertext, calls/spend0.
G156 OPEN/NOT VERIFIED, G02 NOT_STARTED; не возвращаться к старой бесконечной очереди
подготовительных срезов, завершить конечный MVP-путь по текущему поручению.

**G156 / ADR139,2026-11-18:** authenticated identity-review preparation и stale
comparison локально TESTED: exact owner/profile/liveMFA+Policy/full snapshot и
actual evidence hashes; PG42new/187jointPASS, два independent APPROVE/open0.
[Отчёт](increments/G02_owner_review_binding_REPORT.md). Нет actual human decision/
approval DML/global lifecycle audit, operator executor/privilege composition,
observed gateway или real owner binding. Материал не capability/provenance.
G156 OPEN/NOT VERIFIED, G02 NOT_STARTED; final/key/live/human/SLICE gates сохранены.

**G156 / ADR138, 2026-11-18:** техническая гонка lifecycle UPDATE против admission
begin/finalize закрыта новой0025 и transaction fence; PG111PASS/fast1419PASS/
contracts22PASS, два independent APPROVE. [Отчёт](increments/G02_admission_lifecycle_fence_REPORT.md).
Human owner authorization/lifecycle/evidence audit и product observed gateway ещё
не реализованы; dispatch window, finalgates/key/live/human/SLICE остаются.
G156 OPEN/NOT VERIFIED, G02 NOT_STARTED. Исторические формулировки ниже сохраняются.

**G156 / ADR135,2026-11-18:** candidate SDK metadata patch локально TESTED (Go normal/race11parents+134subPASS,vet0,два independent APPROVE). Exact native raw tuple before-suppression и hooks/converter/mixed-family guards реализованы. Build source3MEDIUM CLOSED, fresh source fetch PASS, candidate image build/provenance и24patched+8official nativecases PASS32/0failed/skipped,27deselected,35.70s; real provider metadata ещё NOT VERIFIED. Работа остановлена по просьбе владельца до новой команды. Official image negative сохранён; strict adapter/required VALUE не ослаблены. Это не live model/profile acceptance, G156 OPEN/G02 NOT_STARTED. [Отчёт](increments/G02_bifrost_candidate_patch_REPORT.md).

**G156 / ADR134, 2026-11-18:** candidate codec/control/privateTLS/relay/native probe/runner локально TESTED, fast1281passed; runner43passed с14realPG, independent security re-review APPROVE/open0. **Открытый blocker:** actual pinned Bifrost2.5.1 теряет fingerprint в synthetic terminal SSE chunk, strict adapter правильно отказывает. Fixture8passed включает этот negative case, не SSE readiness. Product wiring/owner lifecycle, concrete trusted host/freshness, safe key/live evidence/approval и SLICE остаются. Portable fixture own-image build+21cases PASS, security delta APPROVE/open0. G156 OPEN, G02 NOT_STARTED. [Текущий отчёт](increments/G02_candidate_egress_preparation_REPORT.md).

**G156 / ADR133,2026-11-17:** DOC076 budget/fail-closed + approved technical10USD envelope →0024/TechnicalPaidLedger →PG40cases/process+logical restore,fast957,actual drift/upgrades6 и два independent APPROVE. Ledger локально TESTED; это уточняет исторические ниже «ledger отсутствует». Нет trusted host/tariff freshness/privateTLS sole-egress/candidate runner/key/live human acceptance/SLICE. Product functional coverage не повышается; G156 OPEN/IMPLEMENTATION NOT VERIFIED, G02 NOT_STARTED. [Отчёт](increments/G02_flash_paid_ledger_REPORT.md).

**G156 / ADR132, checkpoint0020–0022:** durable guard foundation теперь реализована и локально проверена (PG32cases; независимые database/security APPROVE). Это уточняет исторические ниже «отсутствует»: нет product wiring/owner lifecycle coordination, paid ledger/candidate runner/live evidence/approval и SLICE.0023 honest mode expand локально TESTED:56PGcases/два APPROVE; real admission не включён. G156 остаётся OPEN / IMPLEMENTATION NOT VERIFIED; G02 NOT_STARTED до нового согласия владельца. [Отчёт](increments/G02_model_admission_persistence_REPORT.md).

**G156 / ADR131, 2026-11-17:** по делегированию владельца состав metadata выбран и реализован (fingerprint VALUE required в Flash expectation, contract0.2). Это не закрывает G156: durable admission/block/audit/ledger и live values/evidence/approval остаются. Если реальный Bifrost/SSE не сохраняет fingerprint — допуск блокируется, никакого synthetic/previous value или silent downgrade. [ADR131](decisions/ADR-131-flash-required-fingerprint.md).

**G02, 2026-11-17:** для G156 подготовлен отдельный versioned observation/expectation validator (ADR130), без product wiring. Это частичный шаг: durable admission/generation/sticky block/audit/reapproval, ledger/probe и live-provider evidence ещё отсутствуют; G156 остаётся OPEN / IMPLEMENTATION NOT VERIFIED. Сначала G156→SLICE01→S17; ADR129/G107 нужны до первого producer S20. [Паспорт](groups/G02_WORK.md), [scope и бюджет](groups/G02_FLASH_ADMISSION.md).

## S18 — условия production binding

| ID | Пробел / условие интеграции | Граница | Статус |
|---|---|---|---|
| G-158 | Rules Engine/Registry internal mechanism имеет trusted context-metadata facts и human command boundary, но production management/Manager proposal transport, service grants и active rule catalogue не установлены; OD14 separation остаётся owner policy | До подключения caller отдельно авторизовать точный domain action, human/service identity и schema/facts; неизвестные management actions DENY, separationNone blocks activation; проверить concurrency/pool pressure, не переносить fixture grants в продукт | OPEN — admission будущей интеграции, [ADR126](decisions/ADR-126-rules-language-and-lifecycle.md); [report](increments/S18_rules_registry_rules_engine_REPORT.md) |

## S19 — граница внутреннего builder

| ID | Пробел / условие интеграции | Влияние | Статус / закрытие |
|---|---|---|---|
| G-157 | S19 internal ContextApplicationService не имеет production transport/runtime caller. Read Policy checks проверяют только inclusion/read derived exact-ref metadata. Будущая вызывающая команда обязана отдельно авторизовать свой domain action; READ_ONLY_VIEWER нельзя открыть произвольный rebuild на основании read grant | Transport/wiring S20/S22/S28 должны сохранить эту границу без новых неутверждённых permissions; перед production caller также проверить pool-pressure/saturation, поскольку final local Policy использует отдельное соединение | OPEN — проверка в момент реальной интеграции, не текущий установленный exploit; [review](reviews/S19_IMPLEMENTATION_REVIEWS.md), ADR125 |

G72 context sealing исправлен forward0018 в S19, но остальной объём G72 и отсутствующие CPV FK G73 не закрываются. Legacy snapshots без builder_manifest не гидратируются новым сервисом без rebuild; содержимое не переписывается.

## S16 — model pinning, 2026-11-17

| ID | Пробел | Влияние | Статус / закрытие |
|---|---|---|---|
| G-156 | NCP-16 вариант B принят владельцем: observed identity Flash только для первого среза. Contract0.2, guard/mode0020–0023, ledger0024 и candidate control/relay/probe/runner локально TESTED. Actual Bifrost2.5.1 теряет terminal SSE fingerprint — отказ сохранён. ADR136 concrete offline host/freshness gate локально TESTED; native isolated audit6PASS проверил selected settings/auth/network; admin mutation live/SQLite при unchanged rendered file/inspect воспроизведена. Mounts-order false-refusal исправлен. ADR137 отдельный hardened configuration guard/host0.2 локально TESTED:12newnative+65legacyPASS(раздельныеruns),Go/race8+42,fast1419,дваindependentAPPROVE; [evidence](increments/G02_candidate_configuration_integrity_REPORT.md). FullG156/finalgates/product wiring/owner lifecycle/live evidence/human approval не завершены ([audit](increments/G02_bifrost_effective_isolation_REPORT.md)) | Нормативная развилка закрыта, runtime допуск реального профиля остаётся BLOCKED; скрытый drift и возврат старой модели не гарантируются | OPEN — IMPLEMENTATION NOT VERIFIED; DOC-075/076/078 v1.1, [ADR-128](decisions/ADR-128-flash-observed-identity-exception.md), [ADR134 evidence](increments/G02_candidate_egress_preparation_REPORT.md), [ADR136 evidence](increments/G02_candidate_development_host_REPORT.md). Закрытие: реализация и negative/live evidence принятого B плюс отдельные provider/Bifrost/profile approvals и бюджет; не требовать immutable selector для этого исключения |

Документальный pinning sub-PoC и независимый отключённый transport/relay/Bifrost срез выполнены: PR #28 MERGED091b976, точный head153e3bb прошёл все8 Linux push/PR checks и отдельный post-merge CI. Настоящий локальный и Linux Bifrost auth/isolation runtime:19passed, forwarding disabled. **Технический S16 DONE по прямому решению владельца2026-11-17, ADR-123.** Реальная модель/compatibility/pinning/approval не проверены, вызовов0; G-156 блокирует допуск реального профиля, а не закрытие технического milestone. [Отчёт§17](increments/S16_bifrost_poc_provider_profile_REPORT.md#17-закрытие-владельцем-и-отложенная-приёмка) сохраняет исходные отложенные gates. G-144/145/146/149/150/151/152 не закрыты этим решением.

Пробелы реализации, инструментария и рисков. Нормативные расхождения S00 — `increments/S00_repository_reconnaissance_REPORT.md` §4 (DR-xx); предложения по их устранению — `decisions/NORMATIVE_CHANGE_PROPOSALS.md`.

| ID | Пробел | Влияние | Статус / план |
|---|---|---|---|
| G-01 | Нет кода, миграций, тестов, CI, Compose | Весь runtime NOT VERIFIED | OPEN — закрывается S01–S39 |
| G-02 | Физический DDL есть только для execution slice | S05–S06 | RESOLVED by decision (ADR-016); реализация S05–S06; NCP-02 |
| G-03 | `@asyncapi/parser@3.4.0` падает (`Error running Nimma`) на Node 26.12.1 | Нет семантической проверки AsyncAPI parser | OPEN — S01: Node 22 LTS и повтор (ADR-004) |
| G-04 | Spectral: 24 warning `operation-description` в Public API v1.3 | Качество контракта | OPEN — baseline в S01; NCP-06 |
| G-05 | OAS 3.2.1 compatibility не тестировалась | — | DEFERRED |
| G-06 | Temporal локально не установлен | S11 | OPEN — через pinned image (ADR-028) |
| G-07 | Bifrost PoC / провайдер LLM | Качество агентного вывода не проверяемо | BLOCKED — OD-01 |
| G-08 | WORKING числовые параметры (SLO, retention, thresholds, lease/backoff, HMAC rotation period) | Release gates S33, S38 | BLOCKED — OD-02; технические defaults помечаются WORKING |
| G-09 | ECC trust assessment | Dev-time supply-chain | ASSESSED — `reviews/ECC_TRUST_ASSESSMENT.md`; приёмка — OD-03 |
| G-10 | DDL отсутствует для `worker_results`, `audit_events`, `task_dependencies` | S05 | RESOLVED by decision (ADR-016) |
| G-11 | В ECC нет агентов для Temporal/LangGraph, DevOps/Docker/CI и API-контрактов | Ниже экспертиза review | MITIGATED — компенсация `architect` + `silent-failure-hunter` + `security-reviewer`; skill `contract-first` (ECC_USAGE.md) |
| G-12 | В OAS v1.3 нет auth endpoints и ряда команд этапов S07, S21, S26, S28–S31, S36 | Эти этапы | RESOLVED by decision (OD-09 владельца; ADR-009, ADR-038): overlay WORKING; формализация — NCP-06 |
| G-13 | Провайдер CI не определён | S01/S03 | RESOLVED 2026-11-11: GitHub Actions, remote `origin` = `F4nin/AI-RES` (публичный репозиторий); workflows — тонкие обёртки над `make` |
| G-14 | Требования MVP Matrix сопоставлены с этапами на уровне семейств | Точность трассируемости | OPEN — уточняется в каждом этапе (REQUIREMENTS_TRACEABILITY.md) |
| G-15 | Конфликт BASELINED: checkpointer в PostgreSQL vs запрет DB-доступа runtime | S23 | RESOLVED by decision (ADR-036) |
| G-16 | DOC-069 (WORKING): нет грантов API на outbox/audit; UPDATE на immutable; нет политик dispatcher/consumer | S05 | RESOLVED by decision (ADR-034); отклонение — NCP-02 |
| G-17 | PERSIST-015/016/021/022/023 недостижимы в S05 | S05, S10, S32, S37 | MITIGATED — матрица ADR-035 |
| G-18 | Нет этапа/валидаторов Mermaid/PlantUML и содержательных графов 9 специализаций | S23, S24, S31 | OPEN — уточнить в S23/S24; валидаторы добавлены в S31 |
| G-19 | OAS v1.3: 3 list-операции без cursor/limit (`listRequirementVersions`, `listArtifactVersions`, `listWorkerRunReadinessEvaluations`) — нарушение правила AI RES cursor pagination | S08, S12 | OPEN — зафиксировано в `contracts/spectral-baseline.json`; исправление через overlay/NCP-06 |
| G-20 | Собственный breaking-diff уже oasdiff (нет анализа security schemes, headers, discriminator, allOf-композиции глубже deref) | S03 | OPEN — cross-check oasdiff в CI (ADR-039) |
| G-21 | `@asyncapi/parser` не запускается на Node 26; валидация AsyncAPI — JSON Schema `@asyncapi/specs` 6.11.1 (3.1.0) + `$ref` check; проверка на Node 22 LTS не выполнена (локально доступна только Node 26) | S03 | OPEN — CI на Node 22 (`.nvmrc`) |
| G-22 | В S02: SimpleSpanProcessor синхронный, OTLP exporter не подключён, `pip-audit`/`uv audit` не запускались; не проверено на реальном uvicorn/SSE | S03, S13 | OPEN | **S13 (2026-11-12): OTLP-экспорт подключён** (`platform/export.py`, ADR-097): Batch-процессоры, ограниченные очереди, fail-open; проверено на живом стеке (traces→Tempo, metrics→Prometheus, logs→Loki). Остаётся: `pip-audit`/`uv audit`, реальный uvicorn+SSE под нагрузкой.
| G-23 | У api нет readiness/health endpoint (контракт отсутствует в OAS; endpoint без контракта запрещён): healthcheck стека — liveness (любой HTTP-ответ) | S03, S08, S13 | OPEN — health/readiness как overlay-контракт (ADR-038) в S08 или S13 |
| G-24 | Сторонние закреплённые образы имеют fixable HIGH/CRITICAL: Linux S16 head153e3bb, 2026-11-17: Grafana150,Loki58,Tempo90,Collector83,Postgres26,Alertmanager97,Prometheus110,Temporal admin-tools367/server146/UI117. Новый Bifrost2.5.1:0 fixable HIGH/CRITICAL при текущих scan exceptions/ignore-unfixed | S03, S37, release | OPEN — report-only (ADR-043), Renovate; перед релизом обновить/принять исключения владельцем. Own-images blocking scan0. Зелёный CI не означает отсутствие всех CVE; run/artifacts в отчёте S16 |
| G-25 | TLS для соединений с PostgreSQL (DOC-015 add.1.6) | S03 | RESOLVED в S03: локальный CA, `hostssl` + SCRAM, `pg_hba` по ролям и БД, Temporal подключён по TLS с проверкой хоста (тест по `pg_stat_ssl`). Остаток: сертификаты dev-only (825 дней — WORKING); ротация и клиентские сертификаты — S32/S37 |
| G-26 | Образы не подписываются и подписи сторонних образов не проверяются (cosign, DOC-015 §14.3); `signature_verified` в Release Manifest всегда false | S03, release | OPEN — release candidate (S37) |
| G-27 | CI workflows на runner GitHub (Linux) | S03 | RESOLVED 2026-11-11: ветка `ci/s03-first-run`, коммит `5272c69`; `ci` (run 42980598813: backend, infra-static, infra-runtime) и `contracts` (run 42980597940) — success. Подтверждено на Linux: права bind-mount секретов, установка sops/age, сборка MinIO, runtime-тесты с `AI_RES_REQUIRE_STACK=1`, скан секретов с реальными значениями, SBOM + скан образов. Остаток: политика approval для workflows от fork-PR (публичный репозиторий) настраивается владельцем в Settings → Actions (M-6); прогон на `main`/PR не выполнялся |
| G-28 | LLM PoC получил fixed-host/path relay с public-IP DNS validation, numeric connect/TLS SNI и отключённым forwarding; Bifrost не имеет прямого внешнего маршрута. Реальный provider path и Connector Platform egress ещё не проверены/реализованы | S03, S15, S16, S28 | PARTIAL — S16 local+Linux auth/isolation19checks; relay unit negatives. Live TLS/provider и Connector Platform остаются на S16/S28; Compose egress сама по себе не является network firewall allowlist |
| G-29 | PERSIST-023 проверен для существующих сервисов (структурно + inspect); Manager/Worker Runtime ещё не существуют — реальная проверка сетевого пути в S11/S23 | S03, S11, S23 | OPEN — ADR-035 |
| G-30 | MinIO/mc: community-ветка собирается нами из тега с обновлёнными зависимостями; исключения CVE prometheus (CVE-2026-42151/42154, до 2027-01-31); AGPL-3.0 — license review | S03, S27, release | OPEN |
| G-31 | DEP-01: config VERIFIED pinned Renovate44.249.0 strict+10 behavioral checks, pre-pr, два review и PR/push/post-merge Linux CI; hosted App onboarding ещё не подтверждён | Контролируемые dependency PR | PARTIAL — DEP-01 закрыт DONE по прямому решению владельца; конфиг доставлен PR #25, alerts включены/проверены. Остался отдельный App evidence follow-up: Renovate Only, AI-RES Enabled, selected-repo scope и hosted run NOT VERIFIED. Не возвращать весь инкремент в IN_PROGRESS, не выдавать закрытие за runtime PASS; см. DEP report |
| G-32 | Пароль БД Temporal находится в окружении процесса `temporal-server`/`temporal-sql-tool` (шаблон конфига принимает пароль только из env); вне `docker inspect` и логов | S03 | ACCEPTED risk (ADR-044); пересмотреть при смене способа конфигурации Temporal |
| G-33 | Лимиты памяти/pids/ресурсов, retention namespace Temporal (72h) — WORKING dev defaults, не утверждены | S03, S38 | OPEN — OD-02 |
| G-34 | У Caddy неограниченный исходящий трафик (сеть `ingress` не internal; метаданные облака и LAN не блокируются) | S03, S37 | OPEN — ограничение исходящих (firewall/DOCKER-USER или egress-proxy); текущее поведение зафиксировано тестом |
| G-35 | Исключения уязвимостей применяются глобально по CVE, не по образу/компоненту; скан использует `--ignore-unfixed`; сторонние образы без baseline/regression gate | S03, S37 | OPEN |
| G-36 | Temporal frontend и UI без аутентификации/авторизации (mTLS/authorizer), UI с write-действиями; доверие только по сети (DOC-015 §9.2) | S03, S11, S37 | OPEN — к S11 |
| G-37 | Консоль и S3 API MinIO слушают на всех интерфейсах и доступны участникам `data`/`admin`; init использует root-учётку | S03, S27 | OPEN — отдельные service accounts и ограничение консоли в S27 |
| G-38 | Нет решения о сетевом пути Manager/Worker → Temporal без доступа к `data` (отдельная internal-сеть `workflow`?) | S03, S11 | OPEN — решить в S11; check_compose допускает Manager/Worker только в `app`/`workflow` |
| G-39 | Третья БД `temporal_visibility_db` (деталь Temporal; DOC-015 §5.1 называет `ai_res_db` и `temporal_db`); неатомарная запись секретов, версии uv различаются (Dockerfile 0.11.0 / CI 0.11.31), нет OCI revision label | S03 | OPEN — владелец подтверждает интерпретацию при следующей синхронизации baseline (NCP) |
| G-40 | Остатки re-review S03 (MEDIUM/LOW): `scan_secrets` не знает имён `access_key`/`*_pwd`/`credential`/`hmac_key`, значения <16 символов и исключает `.claude/`, `docs/implementation/reviews/`; хостовая проба портов в `test_stack.py` не отличает чужой процесс от опубликованного порта (transient на 8000 не объяснён); `check_compose` не ловит `healthcheck NONE`, `devices`, `volumes_from`, `sysctls`, unconfined seccomp; тест egress Caddy не может упасть; скан слоёв не читает zstd | S03 | OPEN — `reviews/S03_security_rereview.md`, `S03_silent_failure_rereview.md`; закрыть до S37 |
| G-41 | `preflight.sql` `long_transaction` best-effort: без `pg_read_all_stats` migrator не видит чужие сессии (расширять права migrator не стали) | S04, S32 | OPEN — решить с релизным pipeline |
| G-42 | Пароль login-ролей передаётся серверу литералом в `ALTER ROLE … PASSWORD` (логирование DDL/duration отключено в сессии; виден суперпользователю в `pg_stat_activity` на время выполнения). Предвычисленный SCRAM-verifier на клиенте убрал бы это | S04, S37 | OPEN — ADR-046 |
| G-43 | Testcontainers идут по plain TCP (TLS/`pg_hba` доказаны только на живом стеке) | S04 | PARTIAL 2026-11-11: Linux-CI закрыт — `ci` run 42989650789 (backend, infra-static, infra-runtime) и `contracts` run 42989650777 — success на коммите `8ca214b` (PR #2). OPEN: Testcontainers без TLS |
| G-44 | `hostssl all postgres all` в `pg_hba` не ограничен адресами, а в сети `data` появится API с DB-credentials (S08+): RCE в API получает сетевой путь к суперпользователю (нужен пароль) | S03, S04, S37 | OPEN — ограничить CIDR или вынести суперпользователя в `admin` |
| G-45 | Alembic и миграции присутствуют в образе API (один образ с `migrate`); отдельный stage/образ уменьшил бы поверхность | S04, S37 | ACCEPTED risk (ADR-047) |
| G-46 | ADR-042…049 были только в `ARCHITECTURE_DECISION_LOG.md` (вне `tools/adrs.py`), гейты S03–S05 в `tools/stages.py` отставали от статуса | S03, S04 | RESOLVED 2026-11-11: ADR перенесены в `adrs.py` (с полем `date`), `gen.py` воспроизводит журнал без diff; гейты S03/S04 = DONE, S05 = READY; `check_prompts.py` 40/0 |
| G-47 | PERSIST-002 («upgrade from previous revision») тривиален: существует одна ревизия; PERSIST-005..014 (полный набор на доменных таблицах) — S05 по ADR-035; профиль привилегий `ai_res_backup` и pgBackRest — S32 | S04, S05, S32 | OPEN — по плану |
| G-48 | Pre-auth lookup пользователя/сессии (по login, email или digest cookie) происходит до tenant-контекста, а `iam.users`/`iam.sessions` под FORCE RLS по организации: запрос даёт 0 строк. Механизм (узкая функция из allowlist `security_definer_function`, отдельная роль и политика) не выбран; BYPASSRLS или `USING (true)` для API недопустимы | S05, S07 | ЗАКРЫТ в S07 без миграции и без SECURITY DEFINER/BYPASSRLS: организация в токене/логине — только подсказка для tenant-контекста, полномочия — совпадение дайджеста под RLS (ADR-062) |
| G-49 | Словари `status`/`priority`/`task_type` у Epic и Task не заданы нормативно (OAS: произвольная строка): в БД только проверка формата `^[A-Z][A-Z_]*$`; registry и допустимые переходы — Application Service (S08/S09). Display-номера `TASK-000045` (уникальные в org/project) не реализованы: нужен счётчик под row lock | S05, S08, S09 | OPEN — ADR-051 |
| G-50 | События Operation не читаются ролями `ai_res_outbox_dispatcher`/`ai_res_event_consumer` (DOC-069 §5 даёт им SELECT): при FORCE RLS без политики это 0 строк; dispatcher работает по `audit.outbox_events`. Политики cross-tenant для outbox/consumer — срез D (ADR-034 п.4) | S05, S10 | RESOLVED 2026-11-11 (срез D, ADR-053): cross-tenant политики только на outbox/inbox для двух сервисных групп, dispatcher работает по `audit.outbox_events` |
| G-51 | `worker_runs.worker_definition_version_id` и `context_package_version_id` (и такие же поля в `readiness_evaluations`) без FK: таблицы WorkerDefinitionVersion (S14/S15) и ContextPackageVersion (S06) ещё не существуют. FK добавляются ревизией expand→validate в этапе, создающем таблицу | S05, S06, S14 | OPEN — по плану |
| G-52 | PK/UNIQUE по глобальным UUID остаются существованием-оракулом для клиента, подставившего чужой `id` (UniqueViolation вместо отказа). Идентификаторы генерирует сервер, клиентский `id` в команды не принимается — Application Services S08/S09 обязаны это сохранить; scoped-unique применён там, где ключ приходит из ссылки (`worker_results`, попытка WorkerRun); `NewOperation.id` пока передаёт вызывающий — S08/S09 обязаны подставлять только серверный UUIDv7 (security review LOW-3, подтверждено: чужой `id` даёт UniqueViolation) | S05, S08 | ACCEPTED risk (ADR-052) |
| G-53 | Допустимые переходы WorkerRun/Operation (State Machine v1.2 `transitions`) в БД не кодируются: только словарь, заморозка terminal и инварианты старта; legality проверяет domain service + conditional update (S13). Компенсация: тесты переходов обязательны в S13 | S05, S13 | OPEN — по плану |
| G-54 | БД гарантирует «outbox ⇒ существующее событие, совпадающее по envelope» (deferred check), но не «событие ⇒ ≥1 outbox-строка»: прямая вставка события без outbox коммитится (database review P6). Репозиторий `append_event` требует минимум одного destination и пишет всё в одной транзакции (тест под ролью `ai_res_api`); S10 может усилить проверкой в БД, когда destinations зафиксированы | S05, S10 | OPEN — закрыто для пользователей репозитория, не для сырого SQL |
| G-55 | `audit_events`: словари `actor_type` (+`WORKER_RUN`) и `result` (SUCCEEDED/DENIED/FAILED) предложены Implementation Lead (WORKING); отсутствие секретов в `details`/`version_refs` БД не проверяет — redaction на стороне Audit Service (S07) | S05, S07 | OPEN — ADR-053 |
| G-56 | Envelope Operation/WorkerRun событий: владелец выбрал вариант A (2026-11-11) → код приведён к каноническим сообщениям AsyncAPI v1.6 (ADR-054), 36 типов валидируются pinned-валидатором. `dataschema`/`source` зафиксированы (OD-13 решён, ADR-084, 2026-11-12). Остаётся: нормативные расхождения Event Model ↔ AsyncAPI (`data.eventType`, NCP-09), API Contracts ↔ AsyncAPI (`correlationid`/`traceparent`, NCP-10), State Machine ↔ AsyncAPI (`worker_run.created` без сообщения, NCP-11); `actor_type` аудита (`WORKER_RUN`) ≠ `WORKER` событий (G-55). Заявлять «AsyncAPI-conformant» можно только для смоделированных типов | S05, S10 | PARTIALLY RESOLVED — код соответствует; ждёт правок нормативных документов по NCP-09…11 |
| G-57 | Inbox-эффект consumer и `mark_processed` — одна транзакция, но у `ai_res_event_consumer` нет domain DML: локальный эффект потребителя выполняется отдельной ролью/транзакцией, атомарность «эффект + inbox» не доказана | S05, S10 | PARTIALLY RESOLVED (S10, ADR-086): handler получает ту же сессию/транзакцию, что Inbox и checkpoint (доказано для эффекта в таблицах, доступных роли consumer); эффект в доменных таблицах другой роли остаётся открытым до первого такого consumer'а |
| G-58 | Политика expiry/purge/takeover для `platform.idempotency_records` не задана (WORKING): репозиторий проверяет `expires_at`/`key_id`/`project_id`, но очистка и перехват зависшей IN_PROGRESS записи не реализованы; HMAC key rotation — отдельный ADR | S05, S08 | OPEN — не изобретать значения |
| G-59 | Hardening, оставшийся после review S05: нет индексов под FK (`project_memberships(user_id)`, `epics(project_id)`, `tasks(derived_from_task_id, owner_user_id)`, `idempotency_records(organization_id, project_id)` и др.; практический вред только при смене ключа родителя, которая запрещена) и лишние пересекающиеся UNIQUE на `work.tasks`; `READY_WITH_LIMITATIONS` допускает пустой `limitations`; `rls_coverage.sql` проверяет наличие/гейтинг политик, но не их содержимое. Fencing outbox-lease (owner+attempt+срок) и лимит попыток `mark_failed` сделаны | S05, S10, S13 | OPEN — до Increment 13 |
| G-60 | Gate в БД проверяет форму, не содержание: `READY` допускает FAIL-проверки и пустой набор check results (`ck_..._ready_without_blockers` доверяет полю `blockers` приложения); `latest_readiness_evaluation_id` не связан с `started_with`. Старт требует максимального `evaluation_number` (проверка на commit видит закоммиченные конкурентные оценки), но полную сериализацию «оценка ↔ старт» даёт только финальная ревалидация доменного сервиса. Требования к S13: детерминированный набор check_code (WORKING), согласованность outcome и проверок, аллокация `evaluation_number`/`attempt_number` под блокировкой агрегата или счётчиком (не MAX()+1) | S05, S13 | OPEN — обязательно проверить в S13 (test: LLM/semantic не переопределяет детерминированный FAIL)
| G-61 | Переходы и lineage не в БД: статус `work.tasks` меняется свободно (нет freeze/state machine; terminal Task можно «оживить» через `update_task`), `derived_from_worker_run_id` может указывать на run другой Task/Operation (rework по ADR-034 пересекает Task, поэтому жёсткий FK неверен) — легальность проверяет доменный сервис | S05, S09, S13 | OPEN — S13
| G-62 | Проверка непрерывности `platform.assert_event_sequence_contiguous` пропускает строку, если агрегат невидим под RLS в момент commit (fail-open): эксплуатируется только тем, кто уже может менять GUC `app.*` произвольным SQL под API-ролью (принятый остаточный риск custom GUC). `hide_parameters=True` включён; API-роль имеет полное чтение/запись колонок credential-таблиц (`password_hash`, `secret_ciphertext`, digests) в пределах организации; `mfa_factors.secret_ciphertext` изменяем после REVOKED | S05, S07 | OPEN — column-level grants и разделение ролей auth-модуля в S07
| G-63 | Import-linter не запрещает `ai_res.llm` импортировать `ai_res.db`/`ai_res.modules`/`sqlalchemy`, и нет правил для будущих Manager/Worker Runtime (`ai_res.manager*`, `ai_res.worker*`): они не должны видеть репозитории и DB-драйверы (PERSIST-023) | S05, S14, S23 | OPEN — добавить запрещающий контракт при появлении пакетов; сейчас пакетов нет
| G-64 | Тест атомарности «projection + event + outbox + audit» (prompt S05 §9) покрывает audit только правами (INSERT-only, THR-015): репозитория записи `audit.audit_events` нет, поэтому атомарность с audit не проверена. Словари актёров расходятся: `audit_events.actor_type` (`WORKER_RUN`, WORKING G-55) ≠ `actor.type` событий (`WORKER`) ≠ `initiator_type` (`USER/SYSTEM/MANAGER/SERVICE`) | S05, S07 | OPEN — перенесено на S07 (Audit Service)
| G-65 | Реестр `operation_type` (`MANAGER_MESSAGE`, `TASK_EXECUTION`, `SOURCE_INGESTION`, `PLAN_EXECUTION`) засеян в 0003 из ADR-013/051, а не из нормативных документов (Architecture Decision v1.6 называет реестр WORKING); ADR-013 предполагает добавление значения в этапе, вводящем команду. Значения прослеживаемы, но не утверждены владельцем | S05, S08, S09 | OPEN — подтверждение владельца или удаление неиспользуемых значений ревизией
| G-66 | Guard секретов в персистентных JSON-полях проверяет только ключи (secret-класс: `password`, `token`, `session`, `digest`, `ciphertext`, `hmac`, `signature`, слитные `accesstoken`/`clientsecret`, множественное число; content-класс: `source`, `content`, `body`, `payload`, `response`, `args`, `prompt` — кроме ключей-ссылок вида `source_id`, `SourceVersion`, `body_ref`). Секрет внутри значения (свободный текст `note`) не обнаруживается; `session_id` считается секретным (opaque cookie); ключи с другими написаниями (`auth`, `pass`) не покрыты | S05, S13 | ACCEPTED risk — ограничение метода, фиксируется явно
| G-67 | Серверный DETAIL ошибок PostgreSQL (`Failing row contains (...)`, `Key (...)=(...)`) остаётся в `DBAPIError.orig` и может содержать дайджесты/envelope: `hide_parameters=True` скрывает только параметры. Сегодня форматтер логов пишет лишь тип исключения; `str(exc)` в логе/ответе открыл бы утечку. Формат `error_code`/`reason_code`/`resource_type` проверяется в Python. Централизованный маппинг `DBAPIError → ProblemError` без `str(exc)` — обязателен в S08/S09 | S05, S08 | OPEN — S08
| G-68 | Наблюдаемость и параметры dispatcher: `claim` переводит исчерпавшие попытки строки в QUARANTINED без события/лога/счётчика (алерт на poison-строку не вытекает из кода); `max_attempts` передаётся отдельно в `claim` и `mark_failed` (расхождение даст разные пороги); истёкшая и конфликтующая по fingerprint idempotency-запись отдают один `IDEMPOTENCY_KEY_REUSED` (G-58); ветка `project_id` в `IdempotencyRepository.begin` недостижима при действующей RLS (оставлена как второй барьер) | S05, S10 | OPEN — S10 (метрики quarantine, единая конфигурация попыток)
| G-69 | Репозитории S06 есть только для requirements (`modules/requirements`) и sources (`modules/sources`). Для artifacts, governance (approvals, baselines, change requests, rules), context, traceability и decisions репозиториев нет: таблицы защищены БД и протестированы SQL под ролью api, но слой приложения придёт с S09/S12/S26–S31. | S06 |
| G-70 | События новых агрегатов (REQUIREMENT, SOURCE, ARTIFACT, BASELINE, CHANGE_REQUEST): созданы только таблицы истории (никакой код пока не пишет в них, `last_event_sequence` не продвигается репозиториями), outbox не расширен: `audit.assert_outbox_matches_event` не расширена, outbox-строка отвергается (fail closed, тест). Расширить вместе с решением OD-13 (до S10). | S10 |
| G-71 | Расхождение словарей жизненного цикла артефакта: `documentation-and-versioning.md` (DRAFT→PROPOSED→UNDER_REVIEW→APPROVED→PUBLISHED→SUPERSEDED) и Artifacts Lifecycle §6.1 (11 статусов, «начальный предлагаемый словарь»). Реализован §6.1 как реестр + минимальный граф, решение — владельцу (OD-14). | OD-14 |
| G-72 | Открытые пункты review S06 (reviews/S06_REVIEWS.md): validation_report как предпосылка APPROVED артефакта и нужен ли review (WORKING); запечатывание baseline/context через xid, а не `now()`; номера (`display_number`, `baseline_number`) не привязаны к счётчику на уровне БД; `uploads` не проверяет `expires_at` в переходе; словарь статусов Change Request и требование «CR одобрен» для baseline; разделение автора и утверждающего правила; «последнее решение approval выигрывает»; статусные предпосылки версий для контекста; монотонность указателя текущей версии и связь с событием; `add_version` не переводит прежнюю версию в SUPERSEDED (две APPROVED-версии возможны); нет пути создания EXTRACTED; approval-факт не привязан к сессии актора (кто вправе утверждать — Policy Engine, S07; негативный тест «Worker не может сам утвердить» — S07); правила организации/проекта не ослабляют системные (RULE-MVP-03) — без проверки; Baseline требует CR, но не одобренный CR; lifecycle решений/рисков (статусы WORKING). | S07, S26–S31 |
| G-73 | `agents.worker_runs` и `execution.readiness_evaluations` по-прежнему хранят `context_package_version_id` без FK (G-51): таблица `context.context_package_versions` теперь есть, но FK не добавлен, чтобы не ломать S05-тесты и сид; добавить как expand→validate в S12/S13 и обновить тесты. | S12–S13 |
| G-74 | Вне scope S06 (не создавались): source_fragments, source_assertions, derived_findings, review_comments, generation_jobs, artifact_representations, change_sets/impact_*, requirement_dependencies; provenance требования — jsonb (`provenance_refs`), не FK-таблица; расширяемый (по организации) реестр типов требований; реестры object/link types и типов артефактов засеяны минимально (WORKING). | S11, S26–S31 |
| G-75 | WORKING-параметры паролей: Argon2id t=2/m=19456 KiB/p=1 (минимум OWASP) не измерены на целевом оборудовании; denylist — упакованный seed (22 строки), не полноценный список | S07, S37 | OPEN (ADR-061) |
| G-76 | Состояние progressive-delay (`LoginThrottle`) живёт в памяти процесса API: при нескольких процессах/перезапуске счётчики не разделяются и сбрасываются. Redis не в топологии MVP; общий счётчик — в PostgreSQL или единственный процесс API | S07, S36–S38 | OPEN (ADR-064) |
| G-77 | **Закрыт 2026-11-12 (ADR-071):** сеть `app` имеет фиксированную подсеть 172.28.20.0/24, Caddy — 172.28.20.2, `AI_RES_TRUSTED_PROXY_CIDRS=172.28.20.2/32`. Остаётся WORKING: подсеть может конфликтовать с сетями хоста; IPv6 /64 не агрегируется (G-83) | S07 | закрыт |
| G-78 | Нет runbook первого администратора и ротации секретов S07 (bootstrap secret, ключ MFA, кольцо idempotency, ключи сервисов — SEC-027); одноразовость bootstrap — в БД, а не инвалидацией файла секрета | S07, S37 | OPEN (ADR-066) |
| G-79 | `auditAllow:false` для `iam.self.read` и `iam.self.logout`: ALLOW этих действий не пишется в аудит (иначе каждый `GET /me` — запись), DENY аудируется всегда. Отступление от формулировки ADR-017 «каждое решение аудируется»; решение владельца/security owner | S07 | OPEN — OD-15 |
| G-80 | Не подключены к Compose: кольцо ключей идемпотентности и ключи подписи/реестр публичных ключей сервисов (потребители — первый идемпотентный endpoint S08–S09 и Manager/Worker S11/S23). Старый `IdempotencyStorePort` в `platform/ports.py` вытеснен `IdempotencyService` и подлежит удалению при первом потребителе | S08, S11, S23 | OPEN (ADR-068, ADR-069) |
| G-81 | Расхождения словарей: статусы пользователя Auth v1.1 §3.1 (INVITED/SUSPENDED/LOCKED/DISABLED) шире `iam.users.status` (ACTIVE/DISABLED); `AuditOutcome.ALLOWED` порта vs `audit_events.result = SUCCEEDED` (сведено маппингом); документы ссылаются на «Registry v4.0», актуален v4.1 | S07 | OPEN — для владельца вместе с OD-15 |
| G-82 | Не реализовано в S07: более строгие тайм-ауты сессий для admin-ролей (Auth §6), invitation/password reset/self-registration flows, MFA как обязательное условие самого входа привилегированных ролей (сейчас — условие привилегированных действий через Policy), интерфейс `IdentityProvider` (AUTH-002; OIDC — post-MVP), защита от повтора `jti` сервисных токенов | S07+, S35 | OPEN |
| G-83 | Остаточное после review S07 (см. `reviews/S07_REVIEWS.md` §5): откат при падении аудита не доказан тестами на change_password/mfa/bootstrap; нет аудита отказов аутентификации сессии; bootstrap без лимита попыток, `secret_digest` без соли; TTL идемпотентности по часам приложения; IPv6 /64 и несколько XFF-заголовков; ротация ключа `SecretBox` не поддержана; мёртвый `IdempotencyStorePort` в `platform/ports.py` (S02); (review дельты D-13) раздельные бюджеты throttle по операциям, рост аудита от уникальных email, `release` не идемпотентен, CLI bootstrap не пишет логи, нет отдельного `reason_code` для нечитаемого MFA-фактора, ветка «сессия отозвана во время touch» не покрыта тестом; `mfa.reset` без HTTP-обработчика (при появлении — `enforcer.authorize` + тест) | S07 follow-up | открыт |
| G-84 | `Project.goal` из OAS не имеет колонки в `project.projects` | `GET /projects*` отдаёт `goal: null` | CLOSED (S09): колонка `project.projects.goal`, миграция 0014, ADR-079 |
| G-85 | Нет таблицы определений Worker: `worker_definition_version_id` без FK-цели, `WorkerRun.workerRole` недоступен | `getWorkerRun` отдаёт `workerRole: "UNKNOWN"` (ADR-077) | OPEN — закрывается этапом, вводящим Worker definitions (S14+) |
| G-86 | Форма `result_ref`/`problem_ref` (JSONB) не определена контрактом | Отдаются только `result_ref.id` и `type/title/status/code` (до 200 символов); остальное скрыто | OPEN — DOC-007 WORKING; пересмотреть при S21–S24 |
| G-87 | GET по id перебирает читаемые проекты (O(P) транзакций на промах), предел `read_lookup_max_projects`=100 (WORKING) | Пользователь с >100 читаемых проектов получает 503 на by-id GET (работают списки внутри проекта) | OPEN — индекс расположения объектов (таблица с org-RLS + триггеры + backfill) отдельным этапом/ADR; ADR-075 |
| G-88 | Нет троттлинга чтений: промахи by-id и отказы `resource_not_visible` пишут аудит/нагружают БД | Аудит и пул могут быть нагружены аутентифицированным пользователем | OPEN — rate limiting на уровне reverse proxy/приложения (S33/S37); OD-17 |
| G-89 | `listRequirementVersions`/`listArtifactVersions` принимают `limit`/`cursor`, которых нет в OAS v1.3 | Аддитивное расширение; без параметров ответ — первая страница (25) | OPEN — NCP/обновление контракта по решению владельца |
| G-90 | `cursor_ttl_seconds` (900) и `read_lookup_max_projects` (100) — WORKING-значения; проверка кольца ключей курсора ленивая (при отсутствии — 503 на странице с продолжением) | Без финализации SLO значения условные | OPEN — финализировать вместе с OD-02 (S33/S38) |
| G-91 | OAS не называет источник ETag требования для `proposeRequirementVersion` (If-Match обязателен), а `getRequirement` по OAS ETag не оговаривает | S09 отдаёт ETag требования заголовком ответов register/propose; клиент, получивший требование только GET, должен брать ETag из GET (S08 его отдаёт) | OPEN — подтвердить NCP/обновлением контракта (ADR-080) |
| G-92 | Для `createUploadIntent` не готова инфраструктура: нет сервисной учётки MinIO с префиксной политикой и публичного маршрута S3 в Compose (G-37); значения `upload_*` (бакет, endpoint, max size) не заданы в Compose | В стеке `POST /uploads` отвечает 503 (fail-closed); подпись проверена по вектору AWS, но не против живого MinIO | OPEN — S27 (G-37); приём загрузки хранилищем — IMPLEMENTATION NOT VERIFIED (ADR-081) |
| G-93 | Нет событий и AsyncAPI-сообщений для `updateProjectMetadata` и `createUploadIntent`; SSE по проекту не увидит их изменений | Только аудит; клиент опирается на REST snapshot | OPEN — при необходимости NCP на новые сообщения (ADR-079, ADR-082) |
| G-94 | `createProject` — три транзакции; запись идемпотентности остаётся IN_PROGRESS между Tx2 и Tx3 и не истекает (G-58) | При падении после Tx2 повтор с тем же ключом довершает запись; без повтора запись остаётся | OPEN — политика очистки/истечения (S33) (ADR-078) |
| G-95 | Лимиты текстов (20 000 символов), число evidence refs (50), TTL upload URL (300 с), allowlist MIME — WORKING-значения; `upload_max_size_bytes` без значения по умолчанию | Без финализации значения условные | OPEN — OD-18 |
| G-96 | Остаточное после review S09 (`reviews/S09_REVIEWS.md` §2–§3): сироты Source при брошенных intent и их видимость в `GET sources`; прямые tenant-тесты `project_events`/`epic_events`; тесты сбоя аудита и Policy Engine для всех команд кроме createEpic; мелкий долг repo (жёсткое `expected_version=1`, чтение типа до блокировки) | Нет известного пути эксплуатации | OPEN — закрыть в S12 (finalize) / S37 |
| G-97 | Конфигурация загрузок и key ring проверяются лениво (503 при запросе), нет ранней проверки старта; нет нормализации bidi/управляющих символов в однострочных полях | Fail-closed сохранён | OPEN — до S27/S33 |
| G-98 | Процесс dispatcher не добавлен в Compose и не имеет композиции маршрутов (`destination → consumers`): consumer'ов нет до S12 (SSE), а запуск без них отправил бы все события в карантин `NO_CONSUMER`; библиотека (`Dispatcher.run_forever`, `InternalFanoutPublisher`) и CLI status/replay готовы | События копятся в outbox (PENDING), потерь нет | PARTIAL (S11, ADR-089/090): Compose-сервис `outbox-dispatcher` и маршрут `orchestration.operation-start` с фильтром destination добавлены; остальные маршруты — S12 (первый consumer) + решение владельца о сервисе в топологии (ADR-085) |
| G-99 | Файл AsyncAPI читается с диска; упаковка `contracts/` в образ backend и путь через Settings не сделаны (тесты берут файл из репозитория) | Процесс без файла не стартует (fail-closed) | CLOSED для dispatcher (S11): файл монтируется Compose-`configs`, путь — `asyncapi_contract_file`; упаковка в образ для других процессов — S13 (ADR-086) | S13: упаковка в образ для других процессов не потребовалась (единственный потребитель — dispatcher); остаётся для будущих consumer'ов.
| G-100 | Controlled replay: роль утверждающего (Event Model §18) не определена; replay не пишет `audit.audit_events` (роль dispatcher не пишет аудит, fail-closed аудита не применим) — след остаётся только в `replay_count` и логе CLI | Replay требует `--confirm` и доступа к роли dispatcher | OPEN — OD-02/security owner (ADR-085) |
| G-101 | Inbox QUARANTINED финален; replay на стороне consumer'а, повторная обработка карантинного inbox-сообщения и retention inbox/outbox не реализованы; алерты роста только вычисляются (маршрутизация — S13) | Рост таблиц виден по `status`/метрикам; удаления нет | OPEN — S13, OD-02 (ADR-086) | S13: алерты роста теперь маршрутизируются в Alertmanager (`OutboxQuarantined`, `InboxQuarantined`, `OutboxOldestUndeliveredTooOld` — последний инертен до порога OD-02); получателей нет (OD-02); replay/retention не реализованы.
| G-102 | Метрики S10 (OpenTelemetry API) проверены только счётчиками `EventMetrics.snapshot`; `stats()` считает PUBLISHED полным сканом, EXPLAIN claim на большом backlog не снимался (индексы 0015 добавлены); экспорт через реальный MeterProvider/Prometheus не проверен; WORKING-значения lease/backoff/порогов не откалиброваны под нагрузку | Без провайдера метрики no-op | OPEN — S13, S33 (ADR-085) | **S13: экспорт через реальный MeterProvider → Collector → Prometheus проверен** (метрики `ai_res_outbox_*`, `ai_res_events_*` в Prometheus); EXPLAIN на большом backlog и калибровка WORKING-значений остаются (S33).
| G-103 | Контракт строгий (`additionalProperties:false`), а Event Model v1.4 §15 велит consumers игнорировать неизвестные опциональные поля: при rolling-deploy продюсер с новым опциональным полем в том же major попадёт в карантин у старого dispatcher/consumer | Закрытая схема — решение владельца (ADR-054); событие не теряется (карантин + replay) | OPEN — NCP-13 (PROPOSED): согласовать §15 и AsyncAPI (ADR-086) |

| G-104 | Temporal без аутентификации/авторизации/TLS: любой пир сети `workflow` (в т.ч. Worker Runtime) может открыть клиент Temporal, стартовать `OperationWorkflow` на `ai-res-manager` с любым (operationId, organizationId, projectId) или опрашивать очередь Manager; Manager затем выполнит ack/fail со своим токеном (confused deputy) | Утверждение «Worker не может инициировать доменные записи» держится на сетевой и кодовой изоляции, не на Temporal-authorizer; до S23 Worker не исполняет код агентов | OPEN — механизм выбран по делегированию OD-19, ADR-129: mTLS/native RPC+queue auth и issuance receipts. PoC/реализация NOT VERIFIED; до первого real start producer и Worker execution, не закрывать по наличию ADR |
| G-105 | Тесты идут на Temporal dev-сервере (CLI-образ закреплён по digest), а не на сервере Compose 1.29.7 с PostgreSQL; Worker Versioning (Contracts §9.5 — основной механизм) не исследован PoC, build id в истории не записывается, используется patching | Replay/идемпотентность не зависят от backend persistence; версия сервера может отличаться | OPEN — PoC Worker Versioning до долгоживущих workflow (S21+); S33 |
| G-106 | Внутренний Platform API: нет jti-кэша (replay токена ≤60 с), audience `API` общий с публичным API, HTTP без TLS в сети `app` (общей с proxy), DB-роль `ai_res_api` общая с публичным API, нет аудита/rate limit отказов 401/403 (нет tenant context для аудита), нет лимита тела до аутентификации | Перехват токена в `app` даёт ack/fail произвольной Operation (при знании UUID-троек) в пределах TTL | OPEN — ADR-129 принят по делегированию владельца: platform network/privateTLS, audience/request binding, durable replay protection, server-owned assignments, узкая DB-role и audit. Реализация/приёмка NOT VERIFIED |
| G-107 | Сверка Operation ↔ Outbox ↔ Temporal принята для `MANAGER_MESSAGE` и `PLAN_EXECUTION`. Проверены потеря ответа Start, ручной повтор из карантина, Cancel, отказ после ACK и штатный запуск наблюдателя на временном PostgreSQL. | Для новых типов Operation потребуется свой allowlist и целевая проверка. | CLOSED в техническом объёме G02. Активация штатного Manager сохраняет отдельный допуск модели и G-145. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md) |
| G-108 | Healthcheck'и manager/worker/dispatcher проверяют только достижимость Temporal, healthcheck platform-api — любой HTTP-ответ (не БД); нет OTel-интерсептора Temporal, trace linkage workflow, метрик очередей | Зависший poller или потерянная БД не делают сервис unhealthy (процесс worker завершается при падении воркера, но не при зависании) | OPEN — S13 (observability) | **S13: частично закрыт** — TracingInterceptor (spans в одном trace, replay совместим), метрики ядра SDK и серверные метрики Temporal; не закрыто: healthcheck по-прежнему проверяет только достижимость Temporal, имена метрик schedule-to-start не проверены реальным workflow (G-129).
| G-109 | Контракт `contracts/internal/…v0.1.yaml` не входит в `make contracts-check` (валидация, Spectral, breaking-diff); соответствие маршрутам проверяет только test_internal_platform_api | Дрейф контракта ловится одним тестом | OPEN — NCP-14, расширение toolchain S01 |
| G-110 | QUEUED не наблюдаем отдельно (ACCEPTED→QUEUED→RUNNING одной транзакцией в первой Activity; §2.5 п.5 ожидает QUEUED после scheduling); `ORCHESTRATION_NOT_IMPLEMENTED` не внесён в реестр кодов; replay-fixture skeleton v1 фиксирует последовательность ack→fail (S21 введёт новый major или тип workflow) | Отклонение от буквы §2.5 п.5 из-за прав роли dispatcher | OPEN — решение владельца при S21 (NCP-14) |
| G-111 | Capability привязана к идентичности MANAGER_RUNTIME, а не к Operation: токен действует на любую Operation при верной UUID-тройке; `code` отказа — любой по regex (нет реестра); ack не проверяет, что Operation действительно диспетчеризована | Blast radius компрометации Manager = все Operation, находящиеся в ACCEPTED/RUNNING | OPEN — ADR-129: server-owned assignment/exact execution authority и versioned signed request; service signature/UUID-тройка не grant. Реализация NOT VERIFIED; реестр кодов остаётся задачей S20/S21 |
| G-112 | Словарь initiator: БД USER/SYSTEM/MANAGER/SERVICE, OAS HUMAN/SYSTEM/MANAGER/SCHEDULED; отображение в `operation_dto` (SERVICE→SYSTEM) теряет различие | Клиент не отличает сервис от системы | Согласовать словарь с владельцем (NCP при изменении OAS) | S13+ |
| G-113 | Роли `operation.cancel` и `source.upload_complete` и набор `project.events_read` — WORKING; `lastProgressAt`/`epicId`/`subjectRef` в Operation всегда null (нет хранилища) | Права и поля Operation не финальны | Решение владельца по матрице; добавить хранилище прогресса | S21 |
| G-114 | SSE: settle-окно — гипотеза; поздно закоммиченное событие НОВОГО агрегата за окном пропускается; опрос БД, не push | Возможна потеря события для клиента (REST-снимок исправляет) | PoC под нагрузкой; рассмотреть outbox-sequence как курсор | S13 |
| G-115 | completeUpload: между HEAD и finalize нет повторной проверки; при `x-amz-checksum-sha256` отсутствует отдельный тест на живом MinIO (используется HTTP-фейк за реальным S3ObjectStore) | Покрыт только протокол, не реальный MinIO | Интеграционный тест с MinIO в infra-runtime | S27 |
| G-116 | completeUpload не ставит команду старта оркестратору; completion policy SOURCE_INGESTION = `wip-1` | Operation остаётся ACCEPTED до S27 | Конвейер ingestion, allowlist типов и reconciler (G-107) | S27 |
| G-117 | Отмена активной Operation при активных WorkerRun: workflow завершается `CANCEL_PENDING`, повторной reconciliation нет; сигнал в закрытый workflow (`NO_RUNNING_WORKFLOW`) только логируется. Operation остаётся CANCEL_REQUESTED (усиливает G-107) | Зависшая отмена без ошибки (реально проявится с S23) | Reconciler/sweeper по возрасту CANCEL_REQUESTED или ожидание в workflow; тест с активным WorkerRun | S23 |
| G-118 | SSE: нет лимита одновременных потоков/частоты подключений на сессию/пользователя; опрос — 5 SELECT на поток каждые `sse_poll_interval_seconds`; курсор ограничен 24 агрегатами (иначе `gap`+`close resync`), привязан к session_id (ротация сессии делает курсор недействительным → 422) | DoS-поверхность и потеря возобновления в занятом проекте | Rate limit/квоты (Security v1.2), серверная позиция вместо курсора-карты | S13 |
| G-119 | Подсчёт активных WorkerRun при подтверждении отмены мог разойтись с созданием нового Run | ADR-189 и 0059 используют конфликтующие блокировки строки Operation и запрещают новый Run при `CANCEL_REQUESTED` | Запрет подтверждён в PostgreSQL. Конкурентный сценарий с native Activity входит в приёмку S23 | S23 / локальное исправление |
| G-120 | completeUpload не фиксирует ETag/VersionId проверенного объекта; отказ «хранилище не вернуло проверенный SHA-256» неотличим от mismatch и необратим; SSE-проекция и `operation.cancel` без проверки владельца Operation (политика WORKING) | Нет доказательства версии объекта; грубая диагностика | Хранить ETag/VersionId, отдельный код `CHECKSUM_UNVERIFIABLE`, решение владельца по матрице отмены | S27 |
| G-121 | Не закрыты тестовые пробелы S12 (pr-test-analyzer): гонка отмены и завершения на двух сессиях (G1); replay-фикстуры workflow для путей отмены и ветка `CANCEL_PENDING` (G6, G7); маппинг RPC-ошибок публикатора отмены и dispatcher e2e (G5); capability/валидация внутреннего endpoint отмены (G8); «GET не обращается к Temporal» (G9); атомарность completeUpload при сбое и аудит отказов (G10); sleep-тайминги SSE-тестов (G13); таблица переходов сверяется с baselined JSON только если файл есть (skip) | Остаточный риск регрессий; replay-DoD для изменённого workflow не показан | Дописать тесты до маршрутизации реальных типов Operation на start/cancel | S13 |
| G-122 | Типизация: статусы Operation/Upload как строки, `OperationState.status` без проверки по `STATUSES`, `Position.seen` изменяемый словарь, `ObservedObject.sha256: bytes\|None` вместо суммы типов, дублирование проверки sha256 в двух Body | Опечатка статуса ловится только в runtime | `StrEnum` статусов, валидация в `__post_init__`, `MappingProxyType` | S13 |
| G-123 | Внутри сети `observability` нет TLS/mTLS; OTLP-приёмник Collector без аутентификации доступен из сетей `app` и `workflow`; Temporal (сеть `data`) и MinIO отдают метрики без токена по внутренней сети | Скомпрометированный контейнер этих сетей может писать фиктивную telemetry (подделка метрик/алертов) | mTLS/токен для OTLP и scrape — security owner; post-MVP hardening | S13, S35 |
| G-124 | Переполнение очереди batch-процессора SDK не считается приложением (считаются только неудачные экспорты); `opentelemetry.sdk._logs.LoggingHandler` объявлен deprecated; точные версии exporter/instrumentation зафиксированы только lock-файлом (DOC-024 §13 «открыто») | Недоучёт потери telemetry; будущая миграция на `opentelemetry-instrumentation-logging` | Счётчик дропов (подкласс процессора) и миграция handler'а — после калибровки | S13, S33 |
| G-125 | Серверные метрики PostgreSQL (блокировки, соединения, размер, репликация) не собираются: нужна monitoring-роль, которой нет в baselined наборе ролей | Дашборд PostgreSQL — только application-side пул + Temporal persistence | NCP-15 (PROPOSED), решение владельца | S13 |
| G-126 | `traceparent` не передаётся через Outbox: запрос API и запуск workflow — два разных trace; сквозная трасса «API → Manager → Temporal → Worker → LLM → Tool» (OBS-MON-002) собрана только от dispatcher'а | Критерий приёмки DOC-024 §12 «сквозной тестовый запрос» выполнен частично | Расширение события (CloudEvents distributed tracing extension) = изменение контракта событий → NCP + решение владельца | S13, S21+ |
| G-127 | Нет метрик хоста/контейнеров (CPU, RAM, диск): cAdvisor/node-exporter требуют монтирования хоста/сокета (запрещено политикой Compose); из дисков наблюдается только свободное место MinIO (алерт инертен до порога) | OBS-MON-001 «disk/CPU/memory» покрыт частично; нет алерта на заполнение диска Loki/Tempo/Prometheus | Решение владельца: способ сбора (rootless-метрики, отдельный agent) | S13 |
| G-128 | Дашборды Manager & Workers, LLM & Tools, Product Quality (DOC-024 §9 п.3–5) не созданы: источников сигналов ещё нет (LLM Gateway S15/S16, WorkerRun S23+, QA/approval S29+) | OBS-MON-008/005/006 не закрыты | Добавлять дашборды вместе с эмиттерами | S23, S15, S29 |
| G-129 | Имена метрик SDK Temporal для schedule-to-start/failures (`temporal_workflow_task_schedule_to_start_latency_seconds`, `temporal_workflow_failed_total` …) взяты из документации ядра SDK, а не из реального workflow в Compose (реальных Operation на маршрут пока нет, G-107); запросы дашборда проверены на синтаксис против живого Prometheus | Панели/алерт `TemporalScheduleToStartHigh` могут остаться пустыми, если имя отличается | Проверить первым реальным workflow (S21+); поправить генератор дашбордов | S13, S21 |
| G-130 | Доступ к Grafana/Loki/Tempo — один администратор (`admin`); разграничения по ролям и project/tenant ACL (OBS-SEC-005) нет, негативные cross-project тесты неприменимы, пока нет не-админских ролей | Оператор видит всю telemetry (в ней нет контента, но есть opaque ID) | Роли Grafana + фильтрация по tenant в logs/traces — решение после появления пользователей observability | S13, S35 |
| G-131 | ~~Retention не задан~~ **Закрыт 2026-11-13 (ADR-100):** метрики 30 д, трейсы 7 д, логи 30 д заданы явно. Остаётся: sizing томов и алерт на заполнение диска (G-127) | Заполнение диска возможно при росте объёма | Sizing — S38 | S13, S38 |
| G-132 | Healthcheck Collector отсутствует (distroless, исключение в `check_compose.py`); «живость» — серия `up` и алерт TargetDown; `health_check` extension включён на :13133, но снаружи не зондируется | Зависший Collector, который ещё отвечает на scrape, не виден как unhealthy | Зонд из соседнего контейнера (blackbox) — при необходимости | S13 |
| G-133 | Логи сторонних библиотек и `uvicorn.access` не экспортируются в Loki (только `ai_res`, `uvicorn.error`); логи ядра Temporal SDK не пересылаются | Часть диагностики остаётся в stdout контейнера | Расширить после аудита утечек (access-лог может нести токены в query) | S13 |
| G-134 | Обязательная ссылка для `FACT`, `SOURCE_ASSERTION` и `CONCLUSION` | Правило передаётся Worker и применяется при валидации результата. Для неопределённых классификаций массив может быть пустым. | CLOSED по делегированию владельца, ADR-191, [отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md) |
| G-135 | Файл схемы DOC-007 не смонтирован в Compose и не загружается ни одним процессом (`worker_contract_schema_file` объявлен, `load_worker_contracts` есть) | Сейчас нет производителя Envelope и потребителя Result, поэтому проверка работает только в тестах | OPEN — подключить в S23 (Manager/Worker Runtime, Platform API); тест, что процесс не стартует без файла |
| G-136 | `output_contract_version` запуска (Gate) и `contractVersion` DOC-007 не связаны; `expectedOutputSchema` Envelope не сверяется с результатом (в Result нет поля схемы) | Результат другой схемы вывода не отличить | OPEN — решить с DOC-007/Gate до S22–S23 (NCP-04) |
| G-137 | Версии `worker_definition_versions` не засеяны, источник записи — только новая ревизия (отдельного провижининга нет); БД не проверяет, что версия ACTIVE и что её версии контрактов совпадают с запуском (RETIRED-версию можно ссылать) | Без версий run создать нельзя; «wrong capability» не решается данными, пока нет Gate | OPEN — S23 (первый Worker) задаёт содержимое и способ записи; S22 — проверку в Gate; тест-граница `test_the_database_stores_the_reference_only…` заменить тестом Gate |
| G-138 | Секреты в значениях ловятся шаблонами `redact_text`; произвольно закодированный секрет в свободном тексте не обнаруживается | Остаточный риск утечки в WorkerResult | ACCEPTED (документированное ограничение, как у `assert_no_sensitive_keys`) |
| G-139 | 0087 хранит обычный DOC-007 WorkerNotice, receipt и аудит. 0089 атомарно принимает вложенную заявку как `REQUESTED` и добавляет Outbox. | Штатному Manager Runtime нужны доставка, чтение и запись решения по NCP-24. | PARTIAL — S23/S24, [отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#вложенная-заявка-через-workernotice) |
| G-140 | ~~Детектор секретов отклонял прозу требований~~ **Решено владельцем 2026-11-13 (OD-20, ADR-104):** пара «секретное слово + разделитель + одно короткое слово» принимается, остальное отклоняется. Остаточный риск: одно обычное слово после разделителя (`password: tiger`) не обнаруживается — принято и закреплено тестом | Остаточный риск утечки слабого пароля словом | ACCEPTED (остаточный риск); подтверждение security owner (если это другое лицо) — OD-03 |
| G-141 | Имена ограничений S05 длиннее 63 байт обрезаны PostgreSQL (`uq_worker_runs_organization_id_project_id_task_id_attempt_numbe` и ещё два) и расходятся с `NAMING_CONVENTION` | Будущий `DROP/ALTER CONSTRAINT` по сгенерированному имени промахнётся | OPEN — не исправлять ревизиями задним числом; учесть в первой ревизии, меняющей эти ограничения |
| G-142 | Публичный `WorkerRunRepository.store_result` позволял вызвать запись результата мимо контрактной проверки | Запись перенесена в приватный метод. Единственный вызов в исходниках Backend проходит через `store_worker_result` | CLOSED в срезе S23. Архитектурный тест проверяет отсутствие публичного метода и прямых вызовов в других модулях. [Отчёт](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#граница-записи-workerresult) |
| G-143 | `workerRole` в WorkerResult — свободная строка в схеме DOC-007 (в Envelope — enum); на DOWNSTREAM привязка к роли/запуску есть только в `store_worker_result` | Потребитель, вызвавший только `check`, не проверяет роль | OPEN — NCP-04 (ужесточить схему) или привязка `expect=` в S23 |
| G-144 | Лимиты `rate_limit_rpm/tpm` профиля хранятся, но не применяются: нет клиентского ограничителя скорости в шлюзе | Исчерпание лимитов провайдера → 429 и срабатывание breaker вместо упреждающего ограничения | OPEN — S16 (Bifrost rate limits входят в PoC §7) |
| G-145 | Миграции 0073, 0079 и 0081 реализуют долговременный бюджет Run и общий месячный лимит продукта по OD-21. 0100 дополнительно связывает обе записи с живой попыткой QA. | Активные Manager/Worker gateway ещё требуют штатной композиции с учётом. | OPEN — S23, точный резерв проверен на PostgreSQL. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-бюджета-точной-попытки-qa) |
| G-146 | ADR141 реализовал offline owner CLI и atomic audited profile approval на существующих owner правах; API/runtime по-прежнему SELECT-only. Владелец утверждает лично по OD01/21. Основная dev БД ещё не содержит owner/session/MFA/profile/binding | Actual authenticated human setup/approval ещё не выполнены; source/tests не заменяют приёмку | PARTIALLY CLOSED — technical path implemented/reviewed; actual setup/approval OPEN. [ADR141](decisions/ADR-141-observed-gateway-profile-approval.md) |
| G-147 | Охрана промптов — регулярные выражения: не обнаруживает кодированные формы (base64), `pwd=`/`db_pass:`, тело приватного ключа без заголовка, секрет без маркера | Утечка в промпт возможна для форм вне паттернов | OPEN/ACCEPTED остаточный риск; evaluation adversarial-набор (S33/S37) |
| G-148 | Отсутствие test double в образе проверяется статически (wheel `packages`, `COPY` в Dockerfile); образ в тесте не собирается и не инспектируется | Изменение Dockerfile может добавить пакет, не нарушив тест | OPEN — добавить проверку содержимого образа в `make pre-pr`/CI при ближайшем изменении Dockerfile |
| G-149 | Атрибуты и метрики шлюза (`ai_res.llm.*`) не включены в allowlist Collector (трассы: `allowed_keys`; метрики: фильтр семейств и `keep_keys`) | Данные эмитируются, но Collector их отбрасывает (fail-safe); нет дашборда/алертов LLM | OPEN — S13-стек расширить вместе с первым провайдером (S16/S33); OBS-MON-006 |
| G-150 | `data_classification` и `budget_scope` в `LLMRequest` задаёт вызывающая сторона; шлюз проверяет только допустимость метки профилем | Вызывающий код, занизивший классификацию, отправит данные на более открытый профиль | OPEN — S22/S23: классификация берётся из ContextPackage на сервере, scope из grant WorkerRun |
| G-151 | Владелец2026-11-18 утвердил для первого профиля INTERNAL только для обычных данных без ПДн/коммерческой тайны и точный50USD/месяц. LOCAL/EXTERNAL/lifecycle vocabulary остаётся текущим WORKING implementation contract, не универсальным словарём | Полный словарь и monthly enforcement не подтверждаются этим решением; новые классы данных требуют решения | PARTIALLY CLOSED — значения первого профиля приняты в OD21; actual config/enforcement и общий словарь OPEN |
| G-152 | Новый Bifrost adapter opt-in сохраняет полный резерв при post-dispatch timeout/cancel/parse/identity/network failure или отсутствии stream usage; typed preflight без dispatch освобождает резерв. Точный расход оборванного provider-вызова неизвестен; input estimate WORKING, durable stage cap не реализован | Консервативный overcount вместо доказанного billing; deterministic double сохраняет прежнюю семантику | PARTIAL — S16 behavior tests и Linux backend1461passed, реальная usage/billing/cancel compatibility не проверена. G-145 durable ledger сохраняется |
| G-153 | Тесты `test_model_registry.py:119` и `test_s06_repositories.py:46` вызывают `engine.dispose()` без `try/finally`: упавший тест оставляет пул, который переподключается к следующему клону БД; `DROP … WITH (FORCE)` скрывает такие утечки (поведение прежнее, но окно клонирования короче, чем длинный `alembic upgrade` до CI-01) | Редкая недетерминированная interference между тестами | OPEN — исправить фикстуры-движки через `yield` + `finally` (CI-01 шаг 5 или отдельно); источник: `reviews/CI-01_step4_REVIEWS.md` |
| G-154 | `tests/unit/test_orchestration_units.py:46` параметризуется `str(uuid4())`: id этих кейсов меняются при каждом сборе | `pytest-xdist` падает («different tests were collected»); сравнение списков id между прогонами невозможно | OPEN — заменить фиксированными значениями в CI-01 шаг 5 |
| G-155 | Критический путь CI теперь `infra-runtime` (9,4 мин, run 43587914784): подъём стека 162 с (сборка собственных образов ≈ 147 с, из них ≈ 120 с компиляция MinIO и mc из исходников), runtime-тесты 159 с, SBOM + скан 221 с. Отложенные варианты ускорения (≈ −5 мин): (а) вынести SBOM/скан в отдельный параллельный блокирующий джоб (собственные образы придётся собрать повторно); (б) кеш слоёв Docker для образов MinIO/mc/api/caddy (buildx cache, вероятно сторонний action, закреплённый по SHA; кеши привязаны к ветке); (в) кеш `uv`; (г) таймауты и `--durations` в CI; (д) `pytest-xdist` для `backend` (сначала G-153, G-154; на 4 ядрах раннера выигрыш неочевиден, т.к. `call` — 8–14% DB-тестов); (е) отвергнуто: кеш БД Trivy (устаревшая БД ослабляет доказательство). Решение владельца 2026-11-14: пока остановиться | CI 9,4 мин вместо 25; дальнейшее ускорение необязательно | OPEN (отложено) — вернуться, когда CI станет узким местом; сначала измерить на втором-третьем прогоне (кеши, разброс раннера); цифры и разбор — `increments/CI-01_faster_ci_pipeline_REPORT.md` |
