# IMPLEMENTATION_STATUS

**G04 · 2026-12-12.** S27–S29 TESTED локально на `3e16f7a` поверх `origin/main`
после G03 (backend 4706 passed, контракты 87). Остаток infra и Linux CI не
пройден, G04 IN_PROGRESS. [Паспорт](groups/G04_WORK.md), [ADR-345](decisions/ADR-345-g04-integrity-guards-and-rejection-audit.md).

**G03 DONE · 2026-12-03.** S22–S25 **VERIFIED / DONE** в синтетическом
техническом объёме. [PR #40](https://github.com/F4nin/AI-RES/pull/40) влит в `main`. Локальный `pre-pr` после
продолжения и обязательный [Linux CI](https://github.com/F4nin/AI-RES/actions/runs/47195686508) прошли. Ускорение CI включено в поставку.
[Паспорт группы и evidence](groups/G03_WORK.md).

**G03 · ADR-340–342 · 2026-12-03.** Изолированный Protected Compose с
синтетической моделью и два native назначения CONSULTATION/QA прошли
целевые проверки. HANDOFF после DENY и гонка Result покрыты PostgreSQL.
Тайм-аут источника после передачи проверен до записи `CANCELLED`.
Локальный `pre-pr` — PASS по совокупности проверок после продолжения.
Ускорение Linux CI включено в G03 (ADR-343). S22–S25 IN_PROGRESS до Linux CI. [Проверки и ограничения](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

**G03 · ADR-338/339 · 2026-12-03.** PRIMARY-квитанция DOC-091 v1.5
реализована и проверена локально. NCP-36 добавил native квитанцию,
повторную tenant-сверку, атомарный переход WorkerRun и opt-in завершение
проверки Plan v2. Штатное включение и общая приёмка открыты. S22–S25 IN_PROGRESS. [Отчёт](reviews/G03_2026_12_03_WORKER_RECOVERY.md).

**G03 · ADR-337 · 2026-12-03.** Исправлено завершение не стартовавшего
резерва HANDOFF при окончательном Policy DENY. Точная причина отмены
проверяется в свёртке Task и Operation. S22–S25 IN_PROGRESS.
[Отчёт](reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

**G03 · 2026-12-03.** S22–S25 IN_PROGRESS. Локальные исправления ADR-336
проверены на PostgreSQL и независимыми reviewers. Для VERIFIED остаются
штатный защищённый запуск, сверка Worker/QA и финальные групповые gates.
[Отчёт приёмки](reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md)

**G03 · общая приёмка · 2026-12-01.** Тесты native CONSULTATION и HANDOFF
с независимым QA добавлены в Linux CI. Проверки схемы учитывают 0141.
Развёрнут локальный изолированный dev-стек для приёмки. S22–S25
сохраняют IN_PROGRESS. [Срез приёмки](reviews/G03_2026_12_01_ACCEPTANCE.md)

## G03 · NCP-35 · native CONSULTATION

Штатный Worker listener по HTTPS выдаёт принятую проекцию с SQL ACL
живой исходной Temporal Activity. После закрытия этой Activity PostgreSQL
всё ещё разрешает точную проекцию. Ответ по HTTPS становится 404.
CONSULTATION использует одну History и отдельный сценарий Compose.
[Проверки и ревью](reviews/G03_2026_12_01_NATIVE_CONSULTATION.md)


## G03 · NCP-35 · отзывный допуск CONSULTATION

Миграция 0141 применяет операторский ACL к точному тексту и всем ссылкам.
Операторская запись и отзыв привязаны к scoped login и активной MFA.
После native FINISH Backend сверяет прежний ACL ID в новой транзакции.
Сквозной native CONSULTATION подтверждён следующим срезом. Целевое
включение остаётся открытым.
[Проверки и ревью](reviews/G03_2026_12_01_CONSULTATION_DISCLOSURE_ACL.md)


**G03 · S24 · DELEGATED_SUBTASK · 2026-12-01.** Одобренный PlanItem
несёт точную заявку. Штатные материализация, подготовка Run,
резервирование, Gate и отдельная публикация покрыты PostgreSQL.
S24 IN_PROGRESS. [ADR-334](ARCHITECTURE_DECISION_LOG.md#adr-334--привязка-delegated_subtask-к-одобренному-planitem)

**G03 · S24 · NCP-35 · 2026-12-01.** Native fixture проверяет
отказ при остановке History и восстановление новых наблюдений
после перезапуска на том же адресе. Штатный CONSULTATION открыт.
[Evidence](reviews/G03_2026_12_01_NCP35_HISTORY_RESTART.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Native fixture проверяет
новые подписанные обращения Backend через Temporal Frontend после
контролируемой смены владельца шарда и возврата обратно. Штатная
выдача и приёмка открыты. [Evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_ROUTE.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Приватное History
наблюдение проверяет RangeID в Temporal PostgreSQL перед положительным
ответом. Автоматический failover и штатная выдача остаются открытыми.
[Evidence](reviews/G03_2026_12_01_NCP35_PERSISTED_RANGE.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Backend отдельно ограничивает
окно native-наблюдений и сверяет его предел при настройке listener.
Истечение закрывает выдачу. Штатная активация открыта.
[Evidence](reviews/G03_2026_12_01_NCP35_WINDOW_LIMIT.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Native HANDOFF проверяет
отказ старого окна при принудительном переносе шарда между двумя
History-процессами. Целевая маршрутизация при failover, часы и штатная
приёмка остаются открытыми.
[Evidence](reviews/G03_2026_12_01_NCP35_HISTORY_PEER.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Native HANDOFF проверяет
отказ старого окна после закрытия и повторного получения History shard
в одном процессе. Смена процесса, модель часов целевого окружения,
штатная ACL и приёмка остаются открытыми.
[Evidence](reviews/G03_2026_12_01_NCP35_SHARD_RANGE.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Тестовый History закрывает
ранее открытые окна после уведомления Linux о скачке времени или при
потере доступа к таймеру. Гарантии целевых часов и native failover,
штатная ACL и приёмка остаются открытыми.
[Evidence](reviews/G03_2026_12_01_NCP35_CLOCK_WATCH.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Открытие тестового
окна требует одноразового допуска PostgreSQL. Temporal ограничивает
приватное наблюдение одной отправкой на History shard. Открыты
native failover, непрерывность часов, штатная ACL и приёмка.
[Evidence](reviews/G03_2026_12_01_NCP35_OPEN_ADMISSION.md)

**G03 · S24 · NCP-35 · 2026-12-01.** В тестовой сборке History
связывает два наблюдения одним окном для точной квитанции и поколения
shard. Повторы и истечение проверены. Устойчивость при переносе
владельца или рестарте, ACL и штатная приёмка открыты.
[Evidence](reviews/G03_2026_12_01_NCP35_NATIVE_WINDOW.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Backend-клиент и тестовый
Frontend соединяют точную квитанцию с History по mTLS и подписи.
Штатная выдача ожидает непрерывность окна, ACL и сквозную приёмку.
[Evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_TRANSPORT.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Backend получает точную
native-квитанцию через существующий допуск проекции. Legacy-квитанция
даёт отказ. Внутренний транспорт к History, штатная ACL и приёмка
CONSULTATION открыты. [Evidence](reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Внутренний вызов History
проверяет точную попытку под lease на её shard и возвращает один бит.
Кандидатный маршрут доступен только в тестовой сборке. Backend-адаптер
и приёмка CONSULTATION открыты. [Evidence](reviews/G03_2026_12_01_NCP35_HISTORY_ROUTING.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Точный идентификатор старта
и Stamp сохраняются с квитанцией выдачи Worker. Приватный
auth-control v1.9 принимает старую и новую формы. Штатный вызов
Activity reader, ACL и приёмка CONSULTATION открыты.
[Evidence](reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Собран и протестирован Go
reader точной попытки в Temporal History. Backend ограничивает окно
допуска, проверено PostgreSQL с тестовым наблюдателем. Привязка
к выдаче, штатный ACL и сквозной CONSULTATION открыты.
[Evidence](reviews/G03_2026_12_01_NCP35_NATIVE_READER.md)

**G03 · S24 · NCP-35 · 2026-12-01.** Backend подтверждает ту же
попытку после транзакции ACL и grant. Регрессии используют
PostgreSQL и двойник наблюдателя. Штатная выдача ожидает native
и ACL-адаптеры. [Evidence](reviews/G03_2026_12_01_NCP35_FINAL_OBSERVATION.md)

**G03 · S24 · завершение HANDOFF · 2026-12-01.** Покрыты отказы
свёртки Task и Operation при двух преемниках и соседнем звене
HANDOFF. Штатный одношаговый сценарий завершает обе проекции.
NCP-35 и итоговая приёмка открыты. [Evidence](reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

**G03 · HANDOFF QA · 2026-12-01.** Селектор QA отклоняет двух
стартовавших преемников и цепочки. Native подтверждает штатный
одношаговый сценарий и оба отказа селектора на изолированных фактах.
NCP-35 и итоговая приёмка G03 открыты. [Evidence](reviews/G03_2026_12_01_HANDOFF_QA_LINEAGE.md)

**G03 · NCP-35 · 2026-12-01.** Проверен локальный порядок наблюдения
и финального допуска выдачи CONSULTATION. Штатный маршрут выключен
до точного native-доказательства активности попытки и подключения ACL.
Порядок блокировок первого входа HANDOFF покрыт PostgreSQL.
[Evidence](reviews/G03_2026_12_01_NCP35_LIVENESS.md)

**G03 · G-161 · ADR-333 · 2026-12-01.** Локально проверено создание
назначенного Plan v2 с обязательным QA и отказ при несовместимых
полномочиях, в том числе для уже диспетчеризованного QA. NCP-35 разрешён
к реализации. G03 и S22–S25 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.
[Ревью и evidence](reviews/G03_2026_12_01_G161_REVIEWS.md)

**G03 · G-160 · 2026-12-01.** Локально закрыт допуск записи checkpoint
после проекции результата по ADR-332. PostgreSQL проверяет границы
состояний и обновление с 0137, native HANDOFF проходит с polling host.
G03 и S22–S25 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.
[Ревью и результаты](reviews/G03_2026_12_01_G160_REVIEWS.md).

**G03 · ADR-331/332 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED · 2026-12-01.**
Backend host на native: Operation завершается после HANDOFF; QA-Run готовит
host и исполняет настоящий путь Worker; решения по QA-результату и результату
автора принимают настоящие активности Manager (тестовый Gateway, фикстурный
маршрут модели — OD-21). Снятие резервов охватывает BLOCKED и QUEUED.
Native HANDOFF: 1 passed, 128 с; PG 50 passed; `pre-push-fast` 2402 passed;
сканер секретов 0 находок. Не выполнены: `make pre-pr`, Linux CI,
независимое review финального diff. Открыты G-161, NCP-35, OD-21.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md), [ADR-332](ARCHITECTURE_DECISION_LOG.md).

**G03 · пауза по поручению владельца · 2026-11-29.** Статус
реализации S22–S25 остаётся IN_PROGRESS. Последняя проверенная
точка — ADR-330, результат HANDOFF доступен назначенному Manager
для проверки. При возобновлении продолжить с независимого QA.
[Паспорт и сводка](groups/G03_WORK.md#пауза-по-поручению-владельца--2026-11-29).

**G03 · ADR-330 · IN_PROGRESS.** Compose-сценарий HANDOFF продолжен до
проекции результата Backend и подписанного чтения Manager. Policy
тестовые. Приёмка Manager/QA и штатный producer остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-329 · IN_PROGRESS.** Защищённый native HANDOFF проходит
штатный WorkerReasoning и сохраняет контрольную точку LangGraph.
Повторный вход возвращает готовый результат. Сквозная штатная
Backend-композиция и приёмка результата открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-328 · IN_PROGRESS.** Защищённый native HANDOFF доходит
до WorkerResult преемника, повторной выдачи того же ID и квитанции
native Temporal. Результат синтетический. Сквозная штатная
композиция и приёмка результата остаются открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-327 · IN_PROGRESS.** Native Compose подтвердил защищённый
Worker HTTP первый вход преемника HANDOFF и отказ для токена исходной
Activity. Сценарий использует подготовленный Plan и тестовую Policy.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-326 · IN_PROGRESS.** Защищённый native Compose
подтвердил первый вход HANDOFF, бюджет и точную остановку
источника с доменной фиксацией. Сценарий использует
подготовленный Plan и тестовые Policy.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-325 · IN_PROGRESS.** Plan возобновляет обработку
HANDOFF после ошибки Activity преемника при активном источнике.
Старые истории проходят replay. Открыт сквозной защищённый
HANDOFF с допуском, бюджетом и доменным подтверждением остановки.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-324 · IN_PROGRESS.** Разблокировано повторное
резервирование преемника по новой заявке при истечении допуска
до старта. Проверка бюджета преемника покрывает PostgreSQL и
подписанный вход. Остаётся сквозная приёмка native HANDOFF.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-323 · IN_PROGRESS.** Plan v2 обрабатывает HANDOFF
во время отдельного таймера координации. В S24 остаются Policy/lease,
бюджет и сквозной native HANDOFF, native выдача CONSULTATION и связь
делегированной Task при штатной материализации.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#handoff-во-время-таймера-координации).

**G03 · ADR-322 · IN_PROGRESS.** Добавлено однократное восстановление
чтения точного HANDOFF назначения при временном сбое или тайм-ауте.
Для закрытия остаются координационный таймер, проверка срока Policy и
lease и позитивный сквозной native прогон.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-321 · IN_PROGRESS.** Защищённый маршрут HANDOFF
включён в подписанном dispatcher. Запись CANCELLED требует точного
факта ActivityTaskCanceled. Позднее подтверждение переживает
карантин. Штатное создание HANDOFF всё ещё выключено.

**G03 · ADR-320 · IN_PROGRESS.** Реализован узкий native
допуск отмены источника HANDOFF по DOC-068 v1.18 и 0136.
Защищённый Outbox-маршрут, доменное подтверждение и положительный
сквозной native сценарий остаются открытыми.

**G03 · ADR-319 · IN_PROGRESS.** Tenant Backend разрешает адрес
отмены по сохранённому HANDOFF. Локальный Temporal подтвердил
отмену только исходной Activity и replay. Открыты native auth-control,
heartbeat после отзыва, защита доставки Outbox и запись результата.

**G03 · ADR-318 · IN_PROGRESS.** Активный Plan Workflow планирует точного
преемника по положительному wake. Temporal и PostgreSQL проверяют связку
wake, источник, dispatch и Workflow Run. Штатная публикация выключена.
Открыты адресная отмена, восстановление доставки и сквозная native проверка.

**G03 · ADR-317 · IN_PROGRESS.** Backend и HTTP client поддерживают
точное подписанное чтение HANDOFF. Активный путь добавлен в ADR-318.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#точное-чтение-преемника-по-wake).

**G03 · ADR-316 · IN_PROGRESS.** S24 публикует точное назначение
HANDOFF в явном режиме. Существующий committed wake адресуется исходному
Plan Run. Параллельное планирование добавлено в ADR-318.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#публикация-назначения-преемника-handoff).

**G03 · ADR-315 · IN_PROGRESS.** Первый вход точного преемника
проходит через существующую SQL-регистрацию, подписанный Backend и
транзакцию передачи. Фоновая публикация и сквозной Temporal открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#защищённый-первый-вход-handoff).

**G03 · ADR-314 · IN_PROGRESS.** Повторный вход HANDOFF и
выбор авторизации бюджета используют собственный grant преемника
после сохранённой передачи. Native первый вход и отмена остаются открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-преемника-после-передачи-handoff).

**G03 · ADR-313 · IN_PROGRESS.** S24 записывает локальную транзакцию
HANDOFF с отменой источника и адресным Outbox. Native старт, последующая
авторизация преемника и подтверждение отмены остаются открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарная-передача-при-первом-старте-handoff).

**G03 · ADR-312 · IN_PROGRESS.** S24 поддерживает запись отдельного
допуска Policy для HANDOFF. До активации остаются атомарный старт,
отзыв источника, адресная отмена и их сквозная приёмка.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-policy-для-точного-резерва-handoff).

**G03 · ADR-311 · IN_PROGRESS.** Workflow оценивает доступный вход
HANDOFF при активной Worker Activity. Исполнительный допуск и передача
полномочий остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#оценка-handoff-во-время-исходной-activity).

**G03 · ADR-310 · IN_PROGRESS.** Подписанный DOC-089 Backend выдаёт вход
оценки преемника и принимает текущий хеш. Temporal trigger оценки и
исполнительный допуск HANDOFF открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанная-оценка-преемника-по-doc-089).

**G03 · ADR-309 · IN_PROGRESS.** Отдельный Gate и lease HANDOFF проверены в
PostgreSQL при наличии свежей оценки. Штатный вход оценки для преемника,
Policy binding и native передача остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#отдельный-readiness-gate-преемника-handoff).

**G03 · ADR-308 · IN_PROGRESS.** Сконфигурированный Backend связывает
подписанное распоряжение HANDOFF с уникальным преемником в той же
Task и Plan Operation. Отдельная готовность и передача полномочий
остаются открытыми. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#резервирование-преемника-handoff).

**G03 · ADR-307 · IN_PROGRESS.** Manager Runtime формирует и подписывает
распоряжение HANDOFF в доверенном маршруте с явным допуском. PostgreSQL
и Temporal dev-server подтвердили текущий путь до границы запуска.
Защищённый преемник и передача полномочий ещё открыты.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#формирование-распоряжения-handoff-в-manager-runtime).

**G03 · ADR-306 · IN_PROGRESS.** DOC-090 v1.2 и подписанный Backend
проверяют явное распоряжение HANDOFF. Защищённый положительный
сценарий с преемником и native приёмка CONSULTATION открыты.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#подписанное-распоряжение-handoff).

**G03 · ADR-304/305 · IN_PROGRESS.** Настроенный Manager формирует
выбор CONSULTATION по расширенному снимку, Backend выдаёт минимальную
проекцию по подписанному запросу и одной новой узкой функции.
Проверены PostgreSQL и тестовые ACL/liveness. S24 ожидает native
liveness, рабочий ACL adapter и общую приёмку.
[Отчёт](increments/S24_manager_worker_coordination_REPORT.md#выбор-manager-и-выдача-консультации).

**G03 · ADR-303 · IN_PROGRESS, 2026-11-29.** Владелец утвердил
совместимое дополнение DOC-091. Backend принимает и сохраняет
подписанный выбор выводов/ограничений для точного CONSULTATION Run,
сверяет digest и отклоняет изменённый повтор. Открыты формирование
выбора Manager Runtime, DOC-088 и сквозная выдача источнику.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанный-выбор-проекции-консультации).

**G03 · ADR-301/302 · IN_PROGRESS, 2026-11-29.** Проверенный код
в рабочем diff `feat/g03-worker-execution` на HEAD `9664737`.
Принятие CONSULTATION порождает завершение координации без публикации
содержимого результата. Повторное чтение назначенной Operation после
потери ответа Manager ограничено бюджетом recovery Activity. Стадии
S22–S25 остаются **IMPLEMENTATION NOT VERIFIED** до групповой приёмки.
[Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#принятие-результата-консультации-и-outbox) ·
[Проверки S25](increments/S25_independent_qa_rework_REPORT.md#восстановление-review-при-отложенном-завершении-operation).

**G03 · ADR-298 · IN_PROGRESS.** Настроенная дочерняя Plan v2
получает точное назначение координации с собственным Gate.
Подписанный вход и отказы проверены на PostgreSQL. Native Temporal
подтверждает запись решения Manager во время активной Worker Activity.
Положительный HANDOFF ожидает NCP-34, а выдача результата CONSULTATION
исходному Run — NCP-35. Общая приёмка по S22–S25 и Linux CI открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#назначенный-запуск-в-дочерней-plan-v2).

**G03 · ADR-297 · IN_PROGRESS.** Защита первого старта S24 проверена
на PostgreSQL. Следующий срез охватывает native scheduling и READ_INPUT
для coordination purpose. Групповые gates и Linux CI открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-при-первом-старте).

**G03 · ADR-296.** S24 поддерживает Backend admission готового
производного кандидата. Штатный первый вход и групповая приёмка открыты.
[Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-подготовленного-производного-workerrun).

**G03 · ADR-295.** Опциональное рассмотрение `PENDING` в S24 подключено
и проверено с синтетическим Gateway. G03 остаётся **IN_PROGRESS**.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#решение-manager-по-заявке-координации).

**G03 · ADR-294.** S24 поддерживает настроенную доставку уведомлений
и чтение статуса заявки в активном Plan v2. Статус **IN_PROGRESS**.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#доставка-уведомления-и-чтение-статуса-координации).

**G03 · ADR-293.** Подключена опциональная оценка назначенного входа
Readiness в Manager Runtime. Статус G03 **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Актуальный отчёт S22](increments/S22_readiness_gate_REPORT.md#назначенная-оценка-readiness-в-manager-runtime).

**G03 · ADR-292.** S25 подтверждает в локальных тестах завершение Task/Plan после
цепочки REWORK и проверку уже терминального статуса при потере review Activity.
Группа остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Текущее evidence](increments/S25_independent_qa_rework_REPORT.md#завершение-task-и-plan-после-rework).

**G03 · ADR-291 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Подключена конфигурируемая фаза QA readiness после результата автора.
Приёмка Manager Activities, производных Task/Operation и всей группы открыта.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#назначенный-readiness-вход-независимого-qa).

**G03 · ADR-289/290 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED · 2026-11-28.**
S22/S23/S25: сохранённая оценка с истёкшим lease замещается отдельным Gate
незапущенного PRIMARY/REWORK. S22/S24: NCP-32A принят, новые закрытые чтения
реализованы для явно настроенного назначения. Штатные Manager Activities,
допуск модели, завершение производных Run и общая приёмка остаются открыты.
[Проверки](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

**G03 · S25 · ADR-288 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Подключён первый Gate и защищённый dispatch REWORK в configured host.
Открыты штатная переоценка Manager, derived completion, NCP-32A, runtime
с допущенным provider и общая приёмка.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-gate-и-dispatch-повторной-попытки)

**G03 · S25 · ADR-287 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Штатный Backend scanner подготавливает производный PRIMARY по свежей
assessment с отдельным grant и бюджетом. Первый Gate и запуск REWORK из
этой композиции остаются открытыми.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#подготовка-повторной-попытки-primary)

**G03 · S25 · ADR-286 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Подключено доменное завершение opt-in Plan v2 по принятому набору Task.
Открыты восстановление отклонённых или производных ветвей, runtime
с допущенной моделью и общая приёмка.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#завершение-operation-по-принятым-задачам).

**G03 · S25 · ADR-285 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Отдельный terminal QA и recovery receipt реализованы для явно включаемого
Plan v2. Полная runtime/провайдерская приёмка и завершение Operation открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#принятие-результата-qa-run-по-ncp-33a).

**G03 · S25 · ADR-284 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
В Backend доступно ограниченное доменное завершение Task по проверенному
корневому PRIMARY. Открыты терминальный переход штатного QA Run,
производные ветви, DAG/Operation outcome и общие gates.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доменное-завершение-task-plan-v2).

**G03 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED · возобновление 2026-11-27.**
Исправлена гонка в тесте QA listener. PostgreSQL-прогон подтвердил
фоновой QA dispatch и подписанный вход PRIMARY/QA. NCP-32A ожидает решения,
общая приёмка открыта. [Отчёт о проверке](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#возобновление-и-проверка-qa-listener).

**G03 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED · 2026-11-27 · ADR-277–283.**
Текущий пункт PRIMARY/QA listener composition закрывается локальным WIP checkpoint.
По просьбе владельца работа остановлена до новой команды. NCP-30A/NCP-31A реализованы;
NCP-32 только PROPOSED. Final fast2353, Gate/start59PG, drift0124 3PG прошли.
Общая приёмка, G7, pre-pr и Linux CI ещё открыты; DONE/VERIFIED 0/4.
[Актуальный checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

**G03 · S22 · IN_PROGRESS · ADR-276.** Producer сохраняет
`EVALUATOR_ERROR` при ошибке вычисления Rules и поддерживает явную
переоценку по текущему `BLOCKED` или `EVALUATOR_ERROR` ID. Сканер
восстанавливает технические ошибки и продолжает обработку после потери
допуска одного кандидата. 45 целевых
PostgreSQL-тестов. [Отчёт](increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).

**G03 · S22 · IN_PROGRESS · ADR-275.** Опциональный Plan v2 producer
сохраняет первую fail-closed оценку PRIMARY по живым Rules и запечатанному
Context, повторно сверяет Policy и лимиты ledger. `BLOCKED` не создаёт lease
или dispatch. 36 целевых PostgreSQL-тестов; группа IMPLEMENTATION NOT VERIFIED.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-fail-closed-gate-в-plan-v2).

**G03 · S22/S23 · IN_PROGRESS · ADR-274 · OpenCode.** Идемпотентная
выдача grant, авторитетная Policy/ACL и producer grant+budget реализованы.
Повторная Policy выполняется в финальном tenant UoW; grant и лимит не
дублируются при повторах и восстановлении после сбоя. Следующий обязательный
срез — остальные авторитетные факты Gate, затем dispatch, coordination и QA.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget).

**G03 · S22/S23 · IN_PROGRESS · ADR-273.** Внутренний Backend проводит
первый Gate из `PREPARING` и защищённый повтор после его технической
ошибки. Требуется штатная композиция разрешений и фактов.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-gate-из-подтверждённого-preparing).

**G03 · S22/S23 · IN_PROGRESS · ADR-272.** Корневой PRIMARY получает
защищённый `PREPARING` и запись лимита по точному grant в ожидающем
Plan v2. Требуется подключение первой оценки из этого состояния.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#переход-primary-к-подготовке-и-фиксация-лимита).

**G03 · S22/S23 · IN_PROGRESS · ADR-271.** Внутренняя команда Backend
создаёт корневого кандидата Plan v2 по последнему решению NCP-27.
Требуются штатная композиция и независимые допуски запуска.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подготовка-корневого-primary-из-решения-manager).

**G03 · S22/S23 · IN_PROGRESS · ADR-270.** Внутренний Backend допускает
повторный Gate заблокированного PRIMARY с неизменным назначением.
События, оценка и новый dispatch сохраняются атомарно при успешном допуске.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#повторная-оценка-заблокированного-primary).

**G03 · S22/S23 · IN_PROGRESS · ADR-269.** Первичная оценка Plan v2
сверяет grant, его ресурсы и профиль с обязательной записью бюджета.
Штатные Policy и producer остаются в работе.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#проверка-grant-и-бюджетной-записи-в-первичном-gate).

**G03 · S22/S23 · IN_PROGRESS · ADR-268.** Добавлены локальные
проверки WorkerDefinition, acceptance schema, Context и источников.
Открыты штатный producer, ACL и прочие факты Policy и runtime.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#сверка-workerdefinition-и-context-в-первичном-gate).

**G03 · S22/S23 · IN_PROGRESS · ADR-267.** Первичная оценка
берёт факты Plan и предшественников из PostgreSQL и сверяет поля Task.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#факты-plan-и-предшественников-из-postgresql).

**G03 · S22/S23 · IN_PROGRESS · ADR-266.** Backend может зафиксировать
лимит ожидающего PRIMARY с точным grant. Штатный producer требует
подключения доверенных источников Policy, лимитов и фактов Gate.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-бюджета-worker-в-ожидании-plan-v2).

**G03 · S22/S23 · IN_PROGRESS · ADR-265.** Backend связывает
возобновление Plan v2 с успешным Gate и подготовленным dispatch.
Для полного пути нужны подготовка бюджета в ожидании и источники фактов.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#возобновление-plan-v2-после-успешного-gate).

**G03 · S22/S23 · IN_PROGRESS · ADR-264.** Материализованные задачи
утверждённого Plan v2 проходят APPROVED и READY под контролем Backend.
Остаются авторитетные источники Gate и возобновление Operation для запуска.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-задач-plan-v2).

**G03 · S22/S23 · IN_PROGRESS · ADR-263.** Обработка утверждённого
Plan поддерживает настройку major 2 для новых назначений. Повторы
используют прежнее назначение. Штатная активация Worker ожидает
подготовки Task и фактов Gate.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#выбор-версии-plan-workflow-при-обработке-утверждения).

**G03 · S22/S23 · IN_PROGRESS · ADR-262.** Первичная оценка и lease
допускают корневой PRIMARY по последнему подписанному решению Manager
точного назначения Plan v2. Штатная подготовка Task и фактов Gate открыта.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#потребление-подписанного-решения-в-первичном-gate).

**G03 · S22/S23 · IN_PROGRESS · ADR-261.** Первый подписанный вход
повторно получает факты Gate после допуска модели, затем Backend
сверяет оценку и lease при подтверждении старта. Штатные источники
фактов остаются открытыми.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторное-получение-фактов-gate-после-допуска-модели).

**G03 · S22–S25 · IN_PROGRESS · ADR-256–260.** Утверждены NCP-27–29.
Реализованы защищённый rework PRIMARY, подписанный приём решения Manager
и native граница уведомления о координации с сохранением ACK. Последнее
решение Manager сверяется для корневого PRIMARY. Backend отклоняет
противоречивый QA PASS и пропуск назначенного Review. До общей
приёмки остаются штатный producer Gate и решение Manager, обработка
сигнала внутри Plan v2, сквозная композиция QA/rework и финальные gates.
[Паспорт G03](groups/G03_WORK.md).

**G03 · S24 · IN_PROGRESS · ADR-255.** Подписанное одобрение
отклоняет кандидата без запрошенных версий в закреплённом Context.
Подготовка исполнения использует ту же проверку.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#сверка-версий-данных-кандидата-перед-одобрением).

**G03 · S24 · IN_PROGRESS · ADR-254.** Подписанное одобрение
сверяет целевую Operation, Task и схему результата в транзакции.
Штатный producer кандидата и native доставка ещё нужны.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-кандидата-до-записи-решения-manager).

**G03 · S24 · IN_PROGRESS · ADR-253.** Клиент Manager валидирует
вложенные поля предложения и сверяет точный проект. Native доставка и
штатная Policy остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-проекции-doc-090-в-manager-runtime).

**G03 · S24 · IN_PROGRESS · ADR-252.** Backend разрешает точный
маршрут уведомления из сохранённого события. Проверены PostgreSQL и
подписанный DOC-090 с тестовым Policy. Native доставка зависит от NCP-29.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#маршрут-уведомления-о-заявке-к-активному-plan-v2).

**G03 · S24 · IN_PROGRESS · ADR-251.** Подписанный DOC-090
сверяет содержимое заявки с сохранённой версией до Policy. Штатный
адаптер Policy, кандидат и доставка остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-целостности-заявки-перед-policy).

**G03 · S24 · IN_PROGRESS · ADR-250.** Проверен общий порядок
блокировок подписанной координации и отмены через ASGI/PostgreSQL.
Штатные Policy и доставка заявки остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#порядок-блокировок-команды-координации-manager).

**G03 · S22/S25 · IN_PROGRESS · ADR-249.** Реализована запись
отдельной начальной оценки Gate для rework Run. В PostgreSQL проверены
отказы, конкурентное применение и BLOCKED. Native worker-вход зависит
от NCP-28.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

**G03 · S25 · IN_PROGRESS · ADR-248.** Backend создаёт новый
rework Run из сохранённого решения и авторизованного кандидата.
Проверены конкурентный повтор и независимый Gate. Штатный producer
кандидата и native интеграция открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

**G03 · S25 · IN_PROGRESS · ADR-247.** Добавлена транзакционная
команда доверенного Backend для применения STANDARD-rework.
Штатная авторизация входа из Manager Runtime, запуск rework и полная
приёмка открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

**G03 · S25 · IN_PROGRESS · ADR-246.** Проверен запуск фонового
обработчика QA через ASGI lifespan и манифест `delivery-control` с
PostgreSQL. Native Temporal, штатное назначение и rework открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#проверка-запуска-обработчика-qa-через-delivery-control).

**G03 · S25 · IN_PROGRESS · ADR-246.** Подписанный результат QA
связан с неизменяемым finding и audit точного Review. Проверен путь
ASGI/PostgreSQL. Нужны штатное назначение, решение Manager и приёмка G03.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#обработка-подписанного-результата-qa).

**G03 · S23/S25 · IN_PROGRESS · ADR-245.** Первый DOC-088 вход
независимого QA подключён к общей команде с отдельным допуском.
Штатное назначение QA, orchestration rework и общая приёмка открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

**G03 · S23 · IN_PROGRESS · ADR-244.** Первый DOC-088 вход PRIMARY
связан с доменной транзакцией при явной конфигурации trusted фактов
Gate и модели. Штатный producer, координация, QA/rework и общий CI открыты.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

**G03 · S23 · IN_PROGRESS · ADR-243.** Доверенный Backend проверяет
точный PRIMARY запрос по сохранённому конверту и резервирует оба
бюджета. 0114 сохраняет прежнюю проверку QA и observed dispatch.
Подключение первого входа, штатной Policy и приёмка группы открыты.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

**G03 · S23 · IN_PROGRESS · ADR-242.** Существующий приватный DOC-088
поддерживает повтор PRIMARY при явном допуске модели и данных.
Миграция 0113 добавляет выделенный SQL-reader. Штатный первый вход,
LLM Gateway с бюджетной привязкой PRIMARY и сквозная приёмка открыты.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

**G03 · S23 · IN_PROGRESS · ADR-241.** Backend собирает первичный
WorkerRunEnvelope по утверждённой PlanItem, закреплённому Context и
сохранённым методам проверки. Конверт фиксируется с `RUNNING` и читается
существующей Worker Backend-командой при повторе. Штатная выдача первого
DOC-088 входа остаётся открытой.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

**G03 · S22/S23 · IN_PROGRESS · ADR-240.** PostgreSQL проверил
атомарную запись первичного Gate, lease и точного назначения Plan v2.
Прочитано подписанным DOC-089 после commit, wake доставлен тестовому
транспорту. Штатный источник решения Manager требует NCP-27.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

**G03 · S23 · IN_PROGRESS · ADR-239.** Утверждённый NCP-26
проведён через native auth-control v1.6.0, миграцию 0112,
закрытый вызов Backend и replay Plan v2. Срез не повышает
статус группы до VERIFIED.

**G03 · S24 · IN_PROGRESS · ADR-238.** DOC-090 реализован в приватном
контроллере и TLS клиенте, проверен с локальной Policy в PostgreSQL.
Чтобы включить полноценный путь, остаются штатная доставка заявки,
production Policy/selector, HANDOFF disposition и связка с запуском
производного Worker и S25. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанные-команды-manager).

**G03 · IN_PROGRESS · ADR-236/237.** Реальный Plan v2 Workflow читает
готовое назначение через DOC-089, а native проверяет receipt и каждую
команду Worker scheduling. Обычный Envelope защищён при повторном
чтении. S24 готовит проекцию точной ожидающей заявки в доверенном Backend.
Штатный producer, первый вход, восстановление при отзыве между history
и scheduling и команды Manager остаются в работе.
[Паспорт G03](groups/G03_WORK.md).

**G03 · IN_PROGRESS · ADR-234/235.** NCP-23–25 утверждены. NCP-23
реализован в приватном HTTP/SQL-чтении и клиенте, NCP-25 в доверенном
Backend UoW и новом ограничении PostgreSQL. Открыты штатный вызов
из Plan v2, первый `READ_INPUT`, replay обычного Envelope, private
Manager coordination NCP-24 и штатные QA/rework. Групповая приёмка
остаётся открытой. [Паспорт G03](groups/G03_WORK.md).

ADR-233 закрывает известный `PREPARED` при отмене во время observed claim.
Записанный claim остаётся для сверки.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#отмена-во-время-observed-claim).

ADR-232 сверяет текущий observed claim в транзакции проверки
полномочий Worker и резерва перед транспортом.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сверка-observed-claim-перед-отправкой).

ADR-231 и 0103 сохраняют связь резерва модели с точным запросом и
действующей попыткой Activity. Штатная композиция остаётся открытой.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сохранённая-привязка-резерва-модели).

ADR-230 связывает сообщения независимого QA с сохранённым конвертом
перед модельной Policy и резервом. Срез проверен с тестовым транспортом.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#привязка-запроса-модели-к-сохранённому-конверту-qa).

ADR-229 и 0102 сверяют профиль для приватной выдачи входа QA с
актуальным реестром и scope grant. Явная штатная конфигурация и
сквозной запуск остаются открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#выбор-модели-для-выдачи-входа-qa).

ADR-228 перепроверяет модельную Policy, действующую попытку и оба
резерва перед вызовом транспорта. Локальный PostgreSQL-прогон использует
реальный observed claim и тестовый транспорт. Штатная активация остаётся
открытой.

**G03 · состояние автономного продолжения.** S22 сверяет evidence Manager,
актуальность ресурсов Context и лимит Run перед выдачей lease Plan v2.
В S23 добавлены Worker Policy для точных версий Context, checkpoint broker
с отдельной ролью PostgreSQL, клиент DOC-088 и общий долговременный учёт
модельного бюджета. S24 сохраняет запрос координации, решения Manager/Policy
и точную привязку подготовленного дочернего Run. S25 сохраняет независимый
Review, момент первого раскрытия результата и итог верификации.
LangGraph формирует точный итог назначенного независимого QA.
PostgreSQL-тест связывает этот результат с отдельным Review и Gate.
0096 связывает первый защищённый допуск QA в Plan v2 с точным Review,
родителем и собственным контекстом. Повтор проверяет тот же снимок.
ADR-221 собирает blind-first QA envelope по утверждённым критериям
и допущенным версиям контекста в транзакции первого старта Backend.
ADR-222 и 0097 сохраняют этот envelope вместе с первым стартом.
Подписанный повтор под ролью Worker Backend выдаёт сохранённый JSON
после актуальной проверки Policy, Gate, grant и источников QA.
ADR-223 и 0098 добавляют приватную HTTP-выдачу этого входа для начатого
QA при явно предоставленном доверенном допуске к параметрам модели.
ADR-224 ограничивает вызов LangGraph профилем из этого входа и повторно
сверяет профиль перед отправкой. Фиксация `RUNNING` открыта по NCP-25.
ADR-225 и 0099 фиксируют одноразовое право на отправку observed-вызова.
Отказ до claim закрывает точный подготовленный receipt с аудитом.
ADR-226 и 0100 резервируют бюджет назначенного QA и продукта в одной
транзакции с проверкой подписанной попытки, запроса, профиля, Gate и grant.
В S25 миграция 0093 связывает новый rework Run с терминальным решением
и завершённым Review, фиксирует lineage в истории, Outbox и аудите.
0094 фиксирует само QA-backed решение Manager в доверенном Backend
вместе с терминальным переходом, событием, Outbox и аудитом.
0095 добавляет отдельный Manager Review для `STANDARD` с сохранённым `LOW`,
актуальным контекстом и отрицательной проверкой. Тот же терминальный переход
может служить источником отдельного rework Run.
0083–0085 добавляют точный допущенный scope и транзакционную запись
WorkerResult через приватный DOC-088 с переходом, событием, Outbox и аудитом.
0086 сохраняет точную оценку `READY` для сверки версий и вердиктов
при выдаче lease и первом старте Plan v2.
0087 добавляет приватную запись обычного WorkerNotice, точный повтор
и атомарный аудит под отдельной Backend-ролью. Предложения координации
требуют подключения S24 к Manager.
0088 добавляет каноническое событие заявки координации и Outbox в той же
транзакции, что и `REQUESTED` и аудит. Доступ Manager Runtime — NCP-24.
0089 подключает три вложенных типа DOC-088 в проверенной композиции с
явными лимитами и атомарной записью заявки, Notice, receipt и Outbox.
0090 добавляет решения Manager и Policy в тот же поток Outbox и связывает
их с аудитом. Для старых заявок сохраняется существующая история.
0091 добавляет факт успешного завершения в поток заявки при точном
терминальном событии дочернего Run и принятом неизменяемом WorkerResult.
0092 освобождает место в лимите обоих путей приёма после такого завершения.
Группа остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED** до штатной
композиции Plan v2, координации и QA, а также общей приёмки.
[Паспорт G03](groups/G03_WORK.md).

**G03 IN_PROGRESS · 2026-11-24.** В S22 Backend
перепроверяет данные плана, задачи, контекста и схему при выдаче lease.
В S23 PostgreSQL связывает первый старт с проверкой в той же транзакции
и запрещает создание WorkerRun во время отмены Operation. Владелец
утвердил вариант A [NCP-22](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-22--полномочия-защищённого-worker-dispatch-и-platform-api).
Подготовлены отдельная Backend-роль и команда Worker nonce (0062).
Go frontend использует Backend (0063–0065) для допуска команды, записи
выдачи Activity и проверки heartbeat, failure, cancel reply и результата.
0066 и ADR-194 ограничивают новый Worker dispatch версией Plan v2.
0067 и ADR-195 связывают первый старт с последней фактической выдачей
Activity и точным Gate. 0068 и ADR-196 добавляют подписанную проверку
точной попытки и узкий resolver под Worker Backend-ролью. 0069–0070
добавляют повтор для начатого WorkerRun, финальную проверку в транзакции
и восстановление ID сохранённого Result.
0071 и ADR-199 проверяют текущий receipt, grant и точный lease первого
входа после блокировок под Worker Backend-ролью.
ADR-200 связывает оценку Plan v2 с точным Run grant и проверяет актуальность
PostgreSQL-записи при выдаче lease и повторно перед стартом.
0072 и ADR-201 добавляют обязательную версионированную проверку Policy
при первом и повторном входе Worker. Проверенный адаптер в тестах использует fixture.
Штатный Plan producer, отмена Activity и HTTP-команды DOC-088 входят
в дальнейшую интеграцию.
Группа **IMPLEMENTATION NOT VERIFIED**. [Паспорт G03](groups/G03_WORK.md).

**G02 DONE · 2026-11-24.** S17, S20 и S21 **VERIFIED / DONE** в согласованном
техническом объёме. [PR #36](https://github.com/F4nin/AI-RES/pull/36) влит в
`main` коммитом `ae8da4e`. Полный `make pre-pr`, Linux CI точного SHA и
целевой G-107 прошли. Штатный `MANAGER_INTAKE` ожидает отдельного
допуска и долговременного бюджета. [Паспорт G02](groups/G02_WORK.md).

**G02 IN_PROGRESS · общая приёмка · 2026-11-24.** Локальный срез
S17/S20/S21 подтверждён полным `make pre-pr` и выделенными native
проверками. Манифест проверенного среза совпал. Следующий этап доставки —
Linux CI draft PR. Штатный запуск зависит от G-107, допуска
`MANAGER_INTAKE` и применения лимита OD-21 через G-145.
[Паспорт G02](groups/G02_WORK.md).

**G02 IN_PROGRESS · ADR-184/185 · 2026-11-24.** Репетиция Temporal
stock/native/stock, защита точного входа Manager и ключевые диапазоны
пагинации уведомлений проверены. Native образ Go 1.27.4 прошёл отдельный
SBOM/Trivy, 0 исправляемых HIGH/CRITICAL. Полный локальный `make pre-pr`
в Ubuntu прошёл. Остаются штатный допуск `MANAGER_INTAKE`, G-145,
целевая приёмка G-107 и GitHub Linux CI.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS · ADR-183 · 2026-11-23.** Защищённые Compose entrypoints
проверены на PostgreSQL/Temporal с синтетической моделью Manager в тестовой
фикстуре. Проверены Backend consumer одобрений, защищённая отмена и сверка
Plan после ACK. Backend лента ADR-182 оформлена миграцией 0055 и WORKING
OpenAPI. Реальные producer, переход со старой истории и общая приёмка открыты.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, ADR-181/182 · 2026-11-23.** Самостоятельный native
Temporal image и явный private bind Platform локально TESTED. PostgreSQL 16
Compose smoke прошёл TLS, deny, отзыв сертификата и restart того же namespace.
Решение по уведомлениям и исключению неклассифицированного текста принято по
делегированию владельца. Штатный защищённый контур, доставка уведомлений,
общие gates и CI открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, ADR-180 · 2026-11-21.** Reconciliation использует
явный список типов Operation, и post-ACK не расширяет его. Повторные ключи
JSON отклоняются. 17 unit, PostgreSQL/Temporal Plan и combined native
Plan+Manager-timeout прошли; два независимых review APPROVE. G-107 и штатный
Temporal target остаются открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**Предыдущий checkpoint.** Native PoC target исследован: текущая PostgreSQL
реализация доступна только test-tagged бинарником; default image ограничен
SQLite и `auth-poc` identity. Штатный Temporal stock image не настроен на
frontend mTLS/native authorization. Production target ещё не реализован.
Следующий шаг — отдельный non-test entrypoint и production identity profile,
перед secret/network wiring. [Handoff](CONTEXT_HANDOFF.md).

**G02 IN_PROGRESS, ADR-179 · 2026-11-21.** У Dispatcher отдельный
Ed25519 signing seed; assigned Backend проверяет выделенный registry только
с `OUTBOX_DISPATCHER`. Обновление старых dev-secrets сохраняет значения,
проверяет соответствие keypair и fail-closed отклоняет неполное состояние.
11 backend и 12 infrastructure focused tests пройдены, сетевой native
сценарий прошёл, два независимых review APPROVE. Compose mounts и target
Temporal wiring остаются открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS.** NCP-19 добавил подписанную передачу lease из
штатного Outbox CLI в приватный Backend listener. Миграция 0054
проверяет текущий lease и nonce. Целевой запуск и общая приёмка
остаются открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS.** ADR-177 подключил доверенный Backend-обработчик
назначенных Start/Cancel в сетевом стенде. Штатное разделение процессов
ожидает подтверждение приватного вызова и SQL-допуска NCP-19.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS.** ADR-176 закрепил namespace в назначенных Start
и Cancel. Миграция 0053 и проверка PostgreSQL завершены. Штатная
композиция защищённого dispatcher остаётся открытой.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-21.** По делегированию владельца приняты
ADR-174 (явный Start replay по точному событию) и ADR-175 (минимальный
контекст Epic). DOC-086 v0.5, DOC-068 v1.6 и миграция 0052 реализованы.
Manager Activity проверена на изолированном Temporal с обязательной
привязкой Proposal к точному снимку PostgreSQL. Штатная защищённая
композиция, доставка уведомлений и общая приёмка открыты.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-21.** ADR-171 подтвердил сверку точной отмены
до ACK. ADR-172 проверил группировку и частоту для уже допущенных
уведомлений, ADR-173 добавил внутреннюю версию Epic. Доставка сводок,
передача состояния Manager, штатная композиция и общие gates открыты.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-21.** Сквозная отмена Plan Run после создания
задачи подтверждена изолированным PostgreSQL/Temporal. Для S20 остаётся
доставка сгруппированных уведомлений с настройками проекта. Штатное
подключение и общая приёмка продолжаются отдельно.
[Отчёт S21](increments/S21_plan_task_orchestration_REPORT.md).

**G02 IN_PROGRESS, 2026-11-21.** ADR-168/169/170 добавили отмену точного
назначенного Run, восстановление того же Run после потери ответа Start и
безопасное упорядочивание ранней отмены. Открыты сверка исчерпанной доставки,
штатная защищённая активация, контекст Manager и общие gates.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-21.** ADR-166 проверен в цепочке Manager Proposal →
PlanVersion → отдельное утверждение плана → Tasks. ADR-167 развёл lease claim
и карантин назначенных START и обычных строк. Штатная защищённая активация,
отмена, контекст Manager и общие gates остаются открытыми.
[Паспорт G02](groups/G02_WORK.md).

**G02 IN_PROGRESS, 2026-11-21.** После возобновления S21 получил штатную
HTTP-команду создания черновика PlanVersion и сквозную проверку с Temporal.
S20 получил внутренний PostgreSQL-запрос проекции Epic. Подключение Manager,
его Proposal → PlanVersion, выдача допустимой истории v0.4, проактивные
сообщения и общая приёмка открыты. [Паспорт G02](groups/G02_WORK.md).

**G02 IN_PROGRESS · предыдущая пауза владельца.** ADR-164 закрыл многостраничную выдачу
native Workflow Task на изолированном стенде, включая повторную проверку
receipt, отрицания прямого History RPC и отказ после ACK. Штатное подключение
и приёмка группы остаются открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** Native Manager Activity после ACK достигла
настоящего `START_TO_CLOSE` до вызова модели. Workflow `FAILED`, Postgres
Operation сохранена в `RUNNING`, случай записан в аудит. Exact persisted
History воспроизводится. Штатное подключение и приёмка группы открыты.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** ADR-163 устранил блокировку native ошибки
Activity для защищённого Plan. Реальный Run после ACK завершился `FAILED`,
Backend записал доменную коррекцию, очищенный History replay прошёл.
Штатная композиция и общая приёмка ещё открыты.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** ADR-162 подключил opt-in доменную сверку
точного активного Run после ACK. PostgreSQL учитывает эффекты Plan и результат
Manager, сохраняет неопределённый исход в аудите. Отдельная проверка native
failure delivery выявила блокировку `RespondActivityTaskFailed`. Целевое
подключение и полный G-107 остаются открытыми.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** По делегированию владельца приняты ADR-160 и
ADR-161. 0048 и native frontend обеспечивают scoped чтение точного активного
Manager/Plan Run до и после ACK. Предмет сверки эффекта и production wiring
остаются открытыми. Для передачи истории необходимы происхождение текста из
классифицированной версии и текущий per-entry ACL.
[Паспорт G02](groups/G02_WORK.md).

**G02 IN_PROGRESS, 2026-11-20.** S20 проверил потерю успешного ответа Start
до привязки и повтор того же Run через сетевой кандидат. S21 получил
потребителя зафиксированного утверждения и отдельный допуск Plan. Сценарий
HTTP → consumer → Temporal → ar2 → Tasks прошёл локально. Подписанный
ar2 v0.4 проверен с пустой историей. Открыты production dispatch/reconciliation,
допуск записей v0.4, проекция Epic, проактивность и общая приёмка.
[Паспорт G02](groups/G02_WORK.md).

**G02 IN_PROGRESS, 2026-11-20.** Сетевой кандидат подтвердил mTLS и ar2 через
раздельные internal Compose networks. Реальный Dispatcher повторил доставку
после потери отметки, сохранил один Run и один результат. Полный G-107 и
штатное подключение остаются открытыми. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** Изолированный кандидат подтвердил сквозной
Manager Run с реальным private ar2 и PostgreSQL `verify-full`. Пройдены
штатные provisioning/schema/migrate jobs и проверка TLS с реальными ролями.
Целевая топология и полный G-107 открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** Изолированный тестовый Compose подтвердил
логическое восстановление PostgreSQL history/visibility и чтение точного
Run после перезапуска native Temporal. Целевая композиция с работающим ar2
и полный G-107 открыты. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** S20 локально проверил native Temporal
с PostgreSQL и отдельной CA для mTLS History/Matching. Сверены history,
visibility точного Run и сверка Backend до ACK. Целевая композиция и полный
G-107 открыты. [Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** S20 получил отдельный Linux-образ native PoC
на закреплённых исходниках Temporal, Go и module locks. Усилена проверка
изоляции запуска. Целевой native build и полный G-107 открыты.
[Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** В S20 Backend lifespan запускает опциональный
планировщик сверки назначенных Manager Run до ACK. Проверены проектные курсоры,
повтор, остановка и mTLS для exact Describe на изолированном стенде. Целевая
Temporal-композиция и полный G-107 открыты. [Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** В S20 изолированный native Temporal подтвердил
допуск отдельного наблюдателя к Describe точного Manager Run до ACK по ADR-151.
Миграция 0047, проверка PostgreSQL и security audit проверены локально.
Целевое подключение и полный G-107 открыты. [Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-20.** В S20 локально проверен пакет сверки назначенных
Temporal Run до ACK на PostgreSQL и изолированном Temporal. Production admission,
планировщик и G-107 целиком остаются открытыми. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 IN_PROGRESS, 2026-11-19.** В worktree `AI-RES-G02` тестами покрыта
корректировка G-107 для exact Run до start ACK. По согласию владельца оформлен
DOC-086 v0.4 и реализован вход истории в Manager reasoning. Handler, допуск
истории, общий G-107 и целевой runtime открыты. Статусы S17/S20/S21 отражают
частичное evidence рабочего diff. [Паспорт](groups/G02_WORK.md).

**G02 IN_PROGRESS, 2026-11-19.** S17 Tool Gateway проверен целевыми тестами.
S20 сохраняет intake, human decisions и отдельно проверенный журнал вопросов.
Manager LangGraph проверен через детерминированный LLMGatewayPort. S21 сохраняет
PlanVersion, точное решение человека и создаёт Task из однозначного approved
PlanItem через v1.3/201. Новые Temporal workflows прошли replay в изолированном
стенде. Сквозное локальное intake и PlanExecution прошли через
PostgreSQL, реальный Temporal dev server и private TLS/ar2 v0.3.
Проверены потеря подтверждения Start, точная привязка Run, повтор Outbox
и отмена без WorkerRun. Подготовка по зафиксированному утверждению плана
атомарно создаёт один PLAN_EXECUTION и START Outbox. Тест native Temporal подтвердил
завершение Manager intake и зафиксировал исход в PostgreSQL. Остаются
подключение вопросов и проактивная выдача, полный G-107, native failure/cancel,
подключение потребителя утверждения, целевой runtime и общие gates.
[Паспорт](groups/G02_WORK.md). Ниже история подготовки.

**SLICE-01 VERIFIED / DONE (2026-11-18).** Реальный governed V3 прошёл S14,
source/quote/line7/typeFR/secret checks; результат предъявлен владельцу.
6calls/0.0032058USD/remaining9.9967942; old account не сброшен. MFA/profile/identity
личные, currentgeneration3/profileVersion1. [Report](increments/SLICE-01_requirements_experiment_REPORT.md).
Localpre-pr PASS; LinuxCI44363805060+contracts44363804982 SUCCESS на exactsource54730eb.
MERGED PR34, mergef5b3211 с идентичным деревом; postmergeCI44367265491 наблюдалсяRUNNING,
ему не приписываетсяPASS. [CI evidence](reviews/SLICE-01_CI_EVIDENCE.json).
По прямому указанию владельца STOP: следующий этап группы/S17/G02 не начинать.
Владелец обновит контекст и отдельно даст approval. История ниже.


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


**Активное завершение допуска2026-11-18:** по уточнению владельца закончить
пункт как конечный MVP-результат, необходимые tests, затем вернуться к группам.
ADR140 identity operator локально TESTED: finaljointPG306PASS,fast1434PASS,
два independent APPROVE/open0; [отчёт](increments/G02_identity_admission_operator_REPORT.md).
Existing candidate launch соединён2новымиfiles:22purePASS, два independent
source APPROVE/open0; [review](reviews/G02_CANDIDATE_LAUNCH_REVIEWS.md).
Fullpre-pr/LinuxCI в работе. Владелец добавил SOPS-encrypted provider key; shape/
mode проверены без вывода. Provider plaintext не монтирован, calls/spend0.
Первый profileless candidate probe не требует product APPROVED/gateway; конечный
путь — [актуальный план](groups/G02_FLASH_ADMISSION.md). G156 IN_PROGRESS/
NOT VERIFIED, G02/S17/S20/S21 NOT_STARTED до нового согласия после подготовки.

**Checkpoint 2026-11-18 / ADR139: authenticated owner-review binding локально TESTED.**
Backend-only prepare/revalidate связывает exact configured owner+profile, живые
session/user/member/MFA, отдельный Policy action, actual observation/expectation
hashes и полный profile/control/generation/pending snapshot. Нет approval DML,
новых grants/migrations/routes или включённого профиля. Defaults deny.
[Отчёт](increments/G02_owner_review_binding_REPORT.md),
[review](reviews/G02_OWNER_REVIEW_REVIEWS.md),
[4 code hashes](reviews/G02_OWNER_REVIEW_CODE_HASHES.json).

Final joint PG187passed/0failed/errors/skipped/1existingwarning/73.17s,
newPG42passed/18.35s; contracts6/6+22passed. Два independent final source
APPROVE/open0; исправлены session-expiry-after-wait и factor/session lock inversion.
Final fast1428passed/4existingwarnings, Ruff0/mypy197files/15importsKEPT.
Финальные scope checks — в отчёте. Модельных calls/spend0.

**Далее:** narrowly privileged operator approval/lifecycle executor с exact human
решением и атомарным global audit; затем observed gateway integration. Материал
review не permission/approval/provenance attestation: executor снова authenticate/
authorize/revalidate. Real owner binding, evidence/Bifrost/profile acceptance,
final pre-pr/LinuxCI, reviewedtariff/account/key/live/SLICE остаются.
Подготовка G156 IN_PROGRESS/NOT VERIFIED, G02/S17/S20/S21 NOT_STARTED;
старт G02 только по новому согласию после всей подготовки. До S20 ADR129/G107.

**Git:** `feat/g02-manager-tools-planning`, HEAD
`db8d4af34b0933aa2562adcf072b717eb0e3e3e9` + working diff.149initial files
сохранены кроме scoped helper/doc edits; frozen migrations/schema/canonical/
contracts/SDK/main stack/secrets этим срезом не менялись. Runtime только disposable
PG; commit/push/PR/newCI отсутствуют до общей приёмки подготовки. Исторический
ADR138 hash admission.py заменён новым helper-extraction hash только в ADR139
artifact; его собственный historical evidence не переписывается.
Ниже сохранена история checkpoints; актуальна эта сводка.

**Checkpoint 2026-11-18 / ADR138: admission lifecycle fence локально TESTED.**
Новая forward0025 и guard сериализуют lifecycle UPDATE observed Flash с begin/finalize
без новых runtime grants. READ COMMITTED и активный exact trigger/origin обязательны;
отказ сохраняет no-ticket/pending. [Отчёт](increments/G02_admission_lifecycle_fence_REPORT.md),
[review](reviews/G02_ADMISSION_LIFECYCLE_REVIEWS.md), [4 code hashes](reviews/G02_ADMISSION_LIFECYCLE_CODE_HASHES.json).

Final PG regression111passed/1existing warning/49.87s, fast1419passed/4warnings,
Ruff0/mypy196files/15importsKEPT, contracts6/6+22passed. Два independent source
reviewers APPROVE/open0, snapshot только+20lines к initial bytes; реальные calls/spend0.
FullG156/pre-pr/LinuxCI/live/human/SLICE NOT VERIFIED, подготовка IN_PROGRESS,
G02/S17/S20/S21 NOT_STARTED. Предыдущая остановка снята новой командой только для подготовки.

**Продолжение:** owner lifecycle с аутентификацией точного человека и привязкой evidence,
затем observed gateway integration; defaults disabled. Осталось5крупных блоков:
(1) admission/owner/wiring, (2) final regression/review/pre-pr/LinuxCI,
(3) reviewed tariff/original account/safe key setup, (4) live observations+human
Bifrost/profile approvals, (5) SLICE01(data/license/separatebudget).
ADR138 закрывает только гонку внутри первого блока. До S20 отдельно ADR129/G107.
Старт G02 требует нового явного согласия после всей подготовки.

**Git/runtime:** та же ветка `feat/g02-manager-tools-planning`, HEAD
`db8d4af34b0933aa2562adcf072b717eb0e3e3e9` + working diff;142initial files
сохранены кроме scoped edits. Только disposable PG; main18IDs/StartedAt unchanged.
Задача не писала main data/secrets; checksum stores не проверялся.0025 frozen после
apply,0017/0020–24/SDK/canonical/contracts сохранены.
Commit/push/PR/newCI нет. Ниже исторические checkpoints, актуальна эта сводка.

**Checkpoint2026-11-18 / ADR137: configuration integrity локально TESTED.** Отдельный hardened candidate сохраняет SQLite/auth; fresh exact bootstrap, outer raw-URI allowlist, sticky mounted/rendered/marker/live/logicalSQLitesnapshot. Bookkeeping exceptions нет. Host0.2 связывает actual namespace/guardedhealth под env-i и image/source/StartedAt/Pid/RestartCount перед reserve/probe/onceclaim; settlement после отзыва сохраняется. [Отчёт](increments/G02_candidate_configuration_integrity_REPORT.md), [review](reviews/G02_CONFIGURATION_INTEGRITY_REVIEWS.md), [15code hashes](reviews/G02_CONFIGURATION_INTEGRITY_CODE_HASHES.json), [build proof](reviews/G02_CONFIGURATION_INTEGRITY_BUILD_PROVENANCE.json).

**Evidence:** Go normal/race8parent+42subPASS,vet0; finalfast1419passed/4warnings,mypy195files/15importsKEPT; corrected native12passed/104.20s. Legacy65casesPASS в joint run; тот run имел1test-fixture failure renderedrestore, после clean-env fix повторены new12, не заявлен единый77PASS. Два independent source reviewers APPROVE/open0 после typedSQL/proxy/sticky-test fixes и15hash checks. Image183fc5ac…/binaryd280f39e…; noELFinterpreter. Realprovidercalls/spend0; accounts/tariffs/keys/profiles/approvals не seed-ились. FullG156/pre-pr/LinuxCI/live/human/SLICE NOT VERIFIED; G02/S17/S20/S21 NOT_STARTED.

**Остановка после документирования по прямой команде владельца:** сообщить о сохранении, затем ждать обновления контекста и новой задачи на подготовку. Следующий seam самостоятельно не начинать. При новой команде: прочитать полныйAGENTS/CONTEXT_RETENTION и актуальныеfiles/Git; продолжение — product observed-admission/owner lifecycle/wiring, затем общиеfinalgates/reviewedtariff+originalaccount/safekeysetup/live+human/SLICE, доS20 ADR129/G107. Старт продуктовойG02 требует нового явного согласия после всей подготовки.

**Git/runtime:** `feat/g02-manager-tools-planning`,HEAD`db8d4af34b0933aa2562adcf072b717eb0e3e3e9`, всё в рабочем diff, commit/push/PR/newCI не выполнялись. Исходные125files сохранены кроме authorizedscope additions; SDK/official/mainstack/frozen0020–24/canonical/contracts unchanged. Только owned disposable runtime/internalnet/tmpfs и test-only fault/proxy helpers; main18IDs/StartedAt сохранены. Logs `/tmp/g156-integrity-*` временные; постоянная сводка/evidence в report/artifacts выше. Предыдущие checkpoint записи ниже — история до ADR137, их «config gate OPEN» описывает прежний/official candidate; новый technical mechanism локально TESTED, весь G156 остаётся OPEN.

**Текущий checkpoint2026-11-18 — проверка изолированного Bifrost завершена, effective-config integrity gate OPEN.** Штатный renderer и mounted/rendered digests/mode, выбранные live+SQLite settings, auth/model/direct-key negatives, network/log checks: native6passed/0failed/skipped, final7.18s. **Admin PUT меняет live/SQLite при неизменных config bytes/image/canonical Docker inspect.** Это воспроизведённый пробел допуска, не security acceptance. [Отчёт](increments/G02_bifrost_effective_isolation_REPORT.md), [review](reviews/G02_BIFROST_ISOLATION_REVIEWS.md), [4code hashes](reviews/G02_BIFROST_ISOLATION_CODE_HASHES.json).

**Исправлен отдельный дефект host-инспектора:** Docker меняет порядок Mounts между чтениями. После проверки уникальных Destination mounts сортируются перед hash, все поля сохранены; RED1fail→GREEN78hosttestsPASS. Fast1390passed/4warnings,mypy194files,15importsKEPT; два independent source reviews APPROVE/open0. Existing descriptor hashes автоматически не принимаются; actual real descriptor пока отсутствует. Последняя test-only count-schema строка проверена native6/Ruff после fast.

**Ближайший безопасный шаг:** разработать/реализовать rendered/effective/admin/SQLite integrity enforcement перед reserve/claim, с mutation/restart/failure negatives. Потом оставшиеся admission/owner lifecycle/wiring, final pre-pr/LinuxCI, reviewed tariff/account/key setup, реальные observations+human Bifrost/profile acceptance, SLICE01 с отдельными data/license/budget gates. До S20 отдельно ADR129/G107. Modelcalls/spend0; реального ключа/accounts/tariffs/approval seeds нет. **Подготовка IN_PROGRESS, G02/S17/S20/S21 NOT_STARTED до нового явного согласия после завершения подготовки.**

**Git/runtime:** `feat/g02-manager-tools-planning`, HEAD `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`, всё в рабочем diff; commit/push/PR/newCI не выполнялись. Новый runtime использовал только свои disposable containers/network/tmpfs; existing18main-stack container IDs/StartedAt сохранены. Main stack/config/secrets/official image/frozen0020–24/SDK/canonical не менялись. SDK image использован из cache с новым actual-binary proof. Предыдущие записи ниже — история, их «следующий шаг actual audit» заменён этим checkpoint.

**Текущий checkpoint2026-11-18, после новой команды владельца «Продолжаем реализовывать подготовительные этапы перед следующей группой»: ADR136 development host локально TESTED.** Предыдущая остановка снята этой командой только для подготовки. Concrete protected config/source/image/runtime/tariff gate, explicit local/test runner/control contexts, original-account preflight, claim revalidation и resource cleanup реализованы. Env-only standalone listener теперь accounting-only; baseCLI DRY_RUN/HOST_UNCONFIGURED. Fast1389passed/4warnings,mypy194files,15importsKEPT; realPG22passed(8new+14runner)9.62s; affected142passed0.75s; после final scanner fixture-only правки host77passed/Ruff10exit0. Два independent general/Python/database и security APPROVE/open0. [Отчёт](increments/G02_candidate_development_host_REPORT.md), [review](reviews/G02_DEVELOPMENT_HOST_REVIEWS.md), [10code hashes](reviews/G02_DEVELOPMENT_HOST_CODE_HASHES.json).

**Ближайший незавершённый seam:** фактическая isolated host topology/effective Bifrost config integrity: Docker inspect/mount/source bindings не доказывают неизменность mutable rendered `/app/data`/SQLite/admin state. До key/live этот runtime/config gate обязателен. Далее product admission/owner lifecycle/wiring, final regression/pre-pr/LinuxCI, свежие reviewed tariff/account/key setup, real technical evidence+human Bifrost/profile acceptance, SLICE01(data/license/separatebudget). Host требует нового процесса после code edits; actual local Docker endpoint задаётся trusted composition, не env auto-discovery. Реальных descriptor/account/key seeds не создавали; modelcalls/spend0. До S20 отдельно ADR129/G107. **Подготовка IN_PROGRESS, G02/S17/S20/S21 NOT_STARTED до нового явного согласия после её завершения.**

Исторические checkpoints ниже сохраняются без переиздания evidence.

**2026-11-18, остановка по просьбе владельца до следующей команды:** текущий ADR135 SDK/build/native-fixture срез локально TESTED: Go normal/race11+134PASS,vet0; cold build/provenance278.63s; pure14PASS, runtime32PASS(24patched+8official,27deselected),35.70s; независимые Go/general/security APPROVE/open0. FullG156/pre-pr/LinuxCI/live approval/SLICE не завершены. Новую реализацию сегодня не начинать; G02/S17/S20/S21 NOT_STARTED. [Точная точка возобновления](CONTEXT_HANDOFF.md), [отчёт](increments/G02_bifrost_candidate_patch_REPORT.md).

**Уточнение владельца 2026-11-17: G02 NOT_STARTED, подготовка G156 IN_PROGRESS.** Продолжать подготовку и отдельно уведомить о её фактическом завершении; S17/S20/S21 без нового явного согласия не начинать. Локальный PASS/будущая готовность SLICE не являются таким согласием. [Паспорт](groups/G02_WORK.md); полная готовность подготовки пока не достигнута.

**ADR135 / local candidate Bifrost fix IN_PROGRESS,2026-11-18:** SDK patch локально TESTED normal/race11parents+134sub PASS,vet exit0,два independent APPROVE/open0; exactSHAec453… в [отчёте](increments/G02_bifrost_candidate_patch_REPORT.md). Build source/fresh acquisition/image/provenance/native32cases PASS, scoped source findings0; security acceptance реального провайдера и LinuxCI не заявлены. Required fingerprint/strict adapter/official image/main stack не ослабляются, modelcalls0. [ADR135](decisions/ADR-135-bifrost-candidate-fingerprint-patch.md); G156/SLICE/G02 не разблокированы.

**ADR134 / candidate egress IN_PROGRESS,2026-11-18:** codec/control/privateTLS/client/relay/profileless probe/runner локально TESTED; fast1281passed/4warnings,mypy191files,15importsKEPT, runner43passed(14realPG), security re-review APPROVE/open0. Actual Bifrost/fake upstream8passed включает negative terminal SSE fingerprint loss: **streaming compatibility остаётся BLOCKED**, guard не ослаблен. Portable fixture own-image build+21cases PASS, security delta APPROVE/open0; concrete trusted host/freshness/product wiring/owner lifecycle/key/live acceptance/SLICE ещё нужны. Новых migrations/main-stack restart/modelcalls нет. [Отчёт](increments/G02_candidate_egress_preparation_REPORT.md), [review](reviews/G02_CANDIDATE_EGRESS_REVIEWS.md). G156 OPEN, G02 NOT_STARTED.

**G156 / ADR133 — paid ledger локально TESTED, 2026-11-17.**0024 `a75c0eb164d9` frozen после disposable PG apply; один original authorization budget≤10USD/≤8attempts, durable reserve/onceclaim, UNKNOWN full hold, block/audit и permanent bodyhash uniqueness. Автор34PGcases; root40PGcases с отдельными процессами/logical restore, fast957passed/4warnings/mypy182files/15contractsKEPT и actual drift/upgrades/security6passed; всё exit0. Два final independent database/Python и security APPROVE/open0. Snapshot reviewed: total657add/1del к HEAD, включая предыдущие guard/mode changes. [Отчёт](increments/G02_flash_paid_ledger_REPORT.md), [review](reviews/G02_PAID_LEDGER_REVIEWS.md). Следующий незавершённый шаг — private-TLS candidate egress claim у relay + bounded runner; он только спланирован read-only. Ledger не даёт live authority; keys/calls/spend0, real accounts/tariffs не seed-ились. Full pre-pr/Linux CI текущего diff нет; подготовка не завершена, G02/S17/S20/S21 не начинаются. Ветка/HEAD прежние, все исходные локальные изменения сохранены; Git delivery не выполнялась.

**G156 durable foundation / ADR132, 2026-11-17:** реализованы0020–0022 и отключённый backend guard: immutable generations, profile-wide pending barrier, sticky block, metadata-only audit, narrow grants/FORCE RLS. Targeted PostgreSQL16:32passed/0failed/skipped, отдельные процессы и настоящий logical dump/restore; independent database/Python и security final APPROVE/open0. Full backend run:1901passed/3failed (legacy expectations); после точечных исправлений все3 + upgrades/drift/offline gates:11passed,exit0. Полный backend повторно ещё не объявлен PASS; pre-pr/Linux CI нет. 0023 honest observed mode/readonly reference теперь локально TESTED:56PGpassed,fast957passed/mypy180files,actual drift/upgrades/legacy7passed;два independent APPROVE. Nullable pin только exact Flash explicit mode, pinned DTO/factory/Bifrost guard не включены. Следующий шаг — ledger/isolated candidate permit/runner. Ledger/candidate runner/key/live/human approval/SLICE остаются. [Отчёт](increments/G02_model_admission_persistence_REPORT.md), [review](reviews/G02_MODEL_ADMISSION_REVIEWS.md). Исторические ниже «no DB/runtime» относятся к раннему validator checkpoint; основной dev-стек/secrets/платные вызовы не затронуты, применялись только disposable PG tests.

**G02 / ADR131, 2026-11-17:** по делегированию владельца выбран и реализован обязательный fingerprint VALUE для Flash expectation, contract0.2. Candidate absence/null остаются фактами; старая0.1 схема сохранена, текущий parser её отвергает. Выбор состава metadata CLOSED; точные live values и Bifrost/profile approvals ещё нужны. Это локальный отключённый срез, G156/G02 NOT VERIFIED, S17/S20/S21 NOT_STARTED. [ADR131](decisions/ADR-131-flash-required-fingerprint.md), [evidence](increments/G02_flash_admission_preparation_REPORT.md).

**G02, поручение 2026-11-17 — IN_PROGRESS, фаза подготовки G156.** [Паспорт](groups/G02_WORK.md), [план](groups/G02_FLASH_ADMISSION.md), ADR130. Создаётся отключённый observation/expectation validator; product admission/drift persistence не реализованы, G156 OPEN/NOT VERIFIED. S17/S20/S21 не начинались: сначала Flash admission→SLICE01→S17, OD19/G107 до первого producer S20. Исходные29локальных файлов сохранены; новый diff не наследует PASS прошлых CI. Код/контракты product runtime, DB/secrets и платные вызовы не включены. Результаты среза — [отчёт](increments/G02_flash_admission_preparation_REPORT.md).

**OD-19, делегирование владельца 2026-11-17:** выбор технического механизма принят Implementation Lead в [ADR-129](decisions/ADR-129-runtime-transport-and-authority.md) с учётом уже реализованных узлов. Сохраняются1Temporal namespace/2queues, отдельные Manager/Worker Runtime и общий pool9специализаций. Выбраны mTLS+native RPC/resource authorizer с durable task-issuance receipts; Platform API privateTLS+Ed25519 request binding, отдельный audience, durable nonces и server-owned execution assignments, узкая DB role/RLS/audit. **Это решение и план, не реализация:** protocolPoC NOT VERIFIED, код/контракты/миграции/секреты не менялись; G104/G106/G111 остаются OPEN до evidence, G107 reconciler+allowlist обязателен до первого producer. Owner-вопрос выбора механизма закрыт делегированием; rights/BASELINED/human/model/budget/SLICE gates не расширены.

**NCP-16, решение владельца 2026-11-17: ACCEPTED вариант B только для DeepSeek Flash первого среза.** Нормативная развилка закрыта; DOC-075/076/078 v1.1 и manifest v1.3 фиксируют исключение. Управляемые версии AI RES неизменяемы; наблюдаемая provider identity отделена, drift блокирует результат и дальнейшие вызовы затронутого профиля до повторной человеческой приёмки. Скрытый drift/возврат прежней модели не гарантируются. Это документационное изменение: identity/admission/drift runtime NOT IMPLEMENTED/NOT VERIFIED, профиль/Bifrost не утверждены, платные вызовы не разрешены. G-156 сохраняет технические условия допуска; SLICE-01 и G02 не разблокированы автоматически. Доступ к кабинету DeepSeek есть, владелец может создать ключ в любой момент; значение ключа не получено/не подключено. Последующим прямым решением владельца установлен общий потолок 10 USD на технический прогон допуска Flash/Bifrost, включая retries/ошибки с возможным списанием. Это не целевой расход и не лимит на каждый запуск; SLICE-01 автоматически не включён. До вызовов подготовить минимальный план с актуальными тарифами/верхней оценкой и контролем остатка; ключ ещё не подключён. [ADR-128](decisions/ADR-128-flash-observed-identity-exception.md).

**Организация работы, 2026-11-17:** [группы G01–G08](DEVELOPMENT_GROUPS.md), ADR-124, добавлены поверх S00–S39. ADR-127 уточняет цикл: сначала реализация Sxx группы, затем общая отладка/проверки/review/доставка; до приёмки внутренние этапы не считаются VERIFIED. Само документирование не запускает новые группы. Статусы ниже отражают фактическое отдельное поручение G01. Паспорта создаются при явном поручении на выбранную группу.

**Сверено:** 2026-11-16 по отчётам этапов и локальной истории Git. S01–S15 имеют документированный статус VERIFIED; эта сверка не является новым runtime-прогоном.

Статусы реализации: NOT_STARTED · IN_PROGRESS · IMPLEMENTED · TESTED · VERIFIED · BLOCKED · DEFERRED. IMPLEMENTED ≠ TESTED ≠ VERIFIED. DONE (для старта зависимых этапов) — по ADR-032.

**ARCH-01, 2026-11-17:** VERIFIED/DONE для dev-time import gate; локальный pre-pr, два независимых review, все восемь checks PR/push и отдельный post-merge Linux CI прошли. PR #23 слит; точные SHA/counts/ссылки — в отчёте. Общая историческая сверка выше не переиздаётся этим дополнением.

**S16 закрыт владельцем2026-11-17 (ADR-123):** технический gateway/adapter/relay/isolated Bifrost milestone DONE; evidence TESTED local+Linux+post-merge, полный pre-pr exit0. Реальный provider path NOT VERIFIED, его допуск BLOCKED по G-156/NCP-16/OD-01/21. Отложенная исходная приёмка перечислена в отчёте§17; закрытый S16 не повторять.

Готовность и разрешение владельца различаются: READY означает выполненные предпосылки для старта в указанном scope, но не поручение на реализацию. Несколько этапов могут быть READY одновременно; их статус реализации остаётся NOT_STARTED. Для S27 сохраняются ограничения на embeddings (OD-01/ADR-022) и подключение реальных Operation (OD-19/G-107).

| ID | Этап | Статус реализации | Готовность / примечание | Отчёт |
|---|---|---|---|---|
| S00 | Repository reconnaissance и baseline manifest | IMPLEMENTED (static evidence) | Воспроизводимость проверок — в S01 | [report](increments/S00_repository_reconnaissance_REPORT.md) |
| S01 | Contract toolchain и CI-валидация контрактов | VERIFIED (G-20, G-21 открыты) | DONE | [report](increments/S01_contract_toolchain_REPORT.md) |
| S02 | Backend skeleton и platform primitives (без БД) | VERIFIED (56 тестов; 2 прохода review; G-22 открыт) | DONE | [report](increments/S02_backend_skeleton_platform_primitives_REPORT.md) |
| S03 | Local infrastructure (Docker Compose), secrets и CI baseline | VERIFIED (локально и на GitHub Actions Linux, 2026-11-11): runtime 81 + статика 76, backend 58, contracts 19; повторное независимое review (security, silent-failure) — 0 открытых HIGH/CRITICAL; CI на Linux зелёный (G-27 закрыт, runs 42980598813, 42980597940) | DONE (ADR-032); слой 4 ADR-037 (security owner) — на S37 | [report](increments/S03_local_infrastructure_secrets_ci_REPORT.md) |
| S04 | Persistence foundation: Alembic, schemas, роли | VERIFIED (локально, 2026-11-11): backend 159 (unit 72 + arch 3 + PostgreSQL 16 integration 84), runtime 95, infra static 77, contracts 19; независимое review (4 агента) — 0 HIGH/CRITICAL; GitHub Actions на Linux зелёный (2026-11-11, PR #2: ci 42989650789, contracts 42989650777; G-43 в части Linux-CI закрыт) | DONE (ADR-032) | [report](increments/S04_persistence_foundation_REPORT.md) |
| S05 | Core tenant и execution schema + RLS | VERIFIED по решению владельца (2026-11-11; локально: backend 297 passed, три раунда review; ветка `feat/s05-core-tenant-execution-schema-rls`). GitHub Actions на Linux зелёный (2026-11-11, PR #3; финальный коммит 6716730: ci 43034572213 и 43034582085, backend/infra-static/infra-runtime/contracts — success; ранее на 1cb09dc: ci 43029221024 и 43029232241 (повторный прогон), contracts 43029220792 и 43029232542); дельта третьего раунда отдельным агентом не пересматривалась (отчёт §11) | DONE (ADR-032) | [report](increments/S05_core_tenant_execution_schema_rls_REPORT.md) |
| S06 | Domain content schema: requirements, sources, artifacts, context, decisions, traceability, rules | VERIFIED по решению владельца (2026-11-11; локально: backend 331, runtime 95, infra static 172, contracts 19; три review). GitHub Actions на Linux зелёный (2026-11-11, PR #5, коммит a7db82c: ci 43074829225 и 43074859429, contracts 43074829230 и 43074859545 — backend/infra-static/infra-runtime/contracts success). Дельта после review отдельным агентом не пересматривалась; открыты G-69…G-74, OD-14 | DONE (ADR-032) | [report](increments/S06_domain_content_schema_REPORT.md) |
| S07 | Identity, Local Auth, Policy Engine, Audit, Idempotency | VERIFIED по решению владельца (2026-11-11/12; локально `make pre-pr` ok: backend 676, runtime 99, infra 185, contracts 22; два прохода независимого review (4 + 2 агента), CRITICAL/HIGH нет; GitHub Actions на Linux зелёный (2026-11-11, PR #6, коммит 86328e4: ci 43111752244 и 43111759690, contracts 43111752277 и 43111759762 — backend/infra-static/infra-runtime/contracts success; ранее на c8e9040: ci 43107954898 и 43107964966)). Решения владельца R01/R03/SEC-05/SEC-06 внедрены (ADR-071…073); открыты NCP-12 (PROPOSED), OD-15 (WORKING), G-75…G-83 | DONE (ADR-032) | [report](increments/S07_identity_auth_policy_audit_idempotency_REPORT.md) |
| S08 | Read-only API vertical slices | VERIFIED (2026-11-12; GitHub Actions на Linux зелёный, PR #7, коммит 588055d: ci 43186306478 и 43186313460, contracts 43186306145 и 43186313578 — backend/infra-static/infra-runtime/contracts success; первый прогон упал на дрейфе дайджеста `caddy:2.11.9`, пин обновлён). Локально `make pre-pr` exit 0: backend 872, contracts 22, infra 185, runtime 99; schemathesis 13; review 3 агента — CRITICAL 0, HIGH 1 исправлен, дельта не пересматривалась). Дельта review отдельным агентом не пересматривалась. Открыты G-84…G-90, OD-17 | DONE (ADR-032) | [report](increments/S08_read_only_api_slices_REPORT.md) |
| S09 | Controlled write commands | VERIFIED (2026-11-12; PR #8 `feat/s09-controlled-write-commands`, коммит cc26beb; `make pre-pr` ok: backend 924, infra static 186, runtime 99; GitHub Actions на Linux зелёный: ci 43203466196 и 43203684744, contracts 43203466171 и 43203684738 — backend/infra-static/infra-runtime/contracts success; независимое review 4 агента — 0 CRITICAL/HIGH; приём загрузки MinIO не проверен, G-92) | DONE (ADR-032) | [report](increments/S09_controlled_write_commands_REPORT.md) |
| S10 | Outbox dispatcher, Inbox и CloudEvents | VERIFIED (2026-11-12; ветка `feat/s10-outbox-dispatcher-inbox-cloudevents`; `make pre-pr` exit 0: backend 964, contracts 22, infra static 186, runtime 99; review 3 агента — CRITICAL/HIGH нет, замечания исправлены; дельта review отдельным агентом не пересматривалась; GitHub Actions на Linux зелёный (2026-11-12, PR #9, коммит 248cd08: ci 43220712053 и 43220722294, contracts 43220712147 и 43220722299 — backend/infra-static/infra-runtime/contracts success)). OD-13 решён (ADR-084); открыты G-98…G-103, NCP-13 | DONE (ADR-032) | [report](increments/S10_outbox_dispatcher_inbox_cloudevents_REPORT.md) |
| S11 | Temporal foundation и dispatch Operation | VERIFIED (2026-11-12; локально backend 1025, infra 207; Linux CI зелёный (PR #11, ci 43233885212/43233901267: backend, infra-runtime, infra-static, contracts — success; contracts 43233885308/43233901331); влит в `main`; G-104/G-107 открыты) | DONE (ADR-032) | [report](increments/S11_temporal_foundation_operation_dispatch_REPORT.md) |
| S12 | Operation API, process primitives, cancellation, SSE | VERIFIED (2026-11-12; локально backend 1110; Linux CI зелёный (PR #13: ci 43260641203/43260655454, contracts 43260641383/43260655429; PR #14 с исправлениями review: ci 43270400409/43270476037, contracts 43270400514/43270475542 — backend, infra-runtime, infra-static, contracts success), влит в `main` (6ee65da, 397692e); два раунда независимого review: CRITICAL 0, HIGH 1 — G-117, reconciler до S23 по решению владельца, ADR-094) | DONE (ADR-032) | [report](increments/S12_operation_api_process_primitives_sse_REPORT.md) |
| S13 | Observability stack и мониторинг | VERIFIED (2026-11-13; локально: backend 1116, infra 305, runtime 148, contracts 22; Linux CI зелёный (PR #16: ci 43301634548/43301768127, contracts 43301634628/43301768417 — backend, infra-runtime, infra-static, contracts success); review: CRITICAL 1 и HIGH исправлены/вынесены владельцу, дельта исправлений отдельным агентом не пересматривалась) | DONE (ADR-032) | [report](increments/S13_observability_stack_REPORT.md) |
| S14 | Worker contracts: Envelope/Result/Notice | VERIFIED (2026-11-13; локально, одним `make pre-pr`: backend 1236, infra 307, runtime 148, contracts 22; Linux CI зелёный (PR #18: ci 43428029283/43428039248, contracts 43428029128/43428039135 — backend, infra-runtime, infra-static, contracts success); review: CRITICAL 0, HIGH 2 — 1 исправлен, 1 граница Gate; дельта исправлений и ADR-104 отдельным агентом не пересматривались) | DONE (ADR-032) | [report](increments/S14_worker_contracts_runtime_validation_REPORT.md) |
| S15 | LLMGatewayPort и Model Registry (провайдер-нейтрально) | VERIFIED (2026-11-13; локально `make pre-pr`: backend 1286, infra 307, runtime 148, contracts 22, import-linter 12 kept; Linux CI зелёный (PR #19: ci 43476639282/43476718776, contracts 43476639070/43476719560 — backend, infra-runtime, infra-static, contracts success)). Качество вывода модели не проверялось (только deterministic test double, ADR-022), реального провайдера нет (S16, OD-01); review: CRITICAL 0, HIGH 5 исправлены, дельта отдельным агентом не пересматривалась | DONE (ADR-032) | [report](increments/S15_llm_gateway_port_model_registry_REPORT.md) |
| S16 | LLM Gateway: технический механизм подключения провайдеров; исходная live-provider приёмка отложена | TESTED local+Linux+post-merge: HTTP/SSE adapter, relay, opt-in Bifrost2.5.1; полный pre-pr exit0 (backend1461,infra369,runtime148,PoC19), все8 checks153e3bb и отдельные post-merge091b976 success. Real provider path NOT VERIFIED | DONE по прямому решению владельца2026-11-17 в уточнённом техническом scope, ADR-123. NCP-16 PROPOSED, key/live tests/Bifrost acceptance/profile approval сохраняются перед включением; 0 USD model spend. Поддержка всех провайдеров runtime не заявляется | [report](increments/S16_bifrost_poc_provider_profile_REPORT.md) |
| S17 | Tool Registry и Tool Gateway | VERIFIED: общий pre-pr, Linux CI, PostgreSQL/unit и независимое review | DONE, PR #36 | [Отчёт](increments/S17_tool_registry_tool_gateway_REPORT.md) |
| S18 | Rules Registry и Rules Engine | VERIFIED — localpre-pr exit0 (backend1749/infra369/runtime148/contracts22/PoC19),finaltargeted186;3independentAPPROVE; exactsourceLinux backend1751/infra-static221/runtime148/contracts22/PoC19,all8checksSUCCESS | DONE (ADR032); доставка/закрытиеG01 через PR33 | [report](increments/S18_rules_registry_rules_engine_REPORT.md) |
| S19 | ContextPackageVersion (минимальный Context Builder) | VERIFIED: local pre-pr exit0 (backend1565,infra369,runtime148,contracts22,Renovate10,PoC19); targeted107; 3 independent reviews APPROVE; exact-head и post-merge Linux success | DONE (ADR-032), PR31 MERGED99e5ec1; G01: S18 отдельной строкой | [report](increments/S19_context_package_versioning_REPORT.md) |
| S20 | Project/Epic intake и Manager interaction | VERIFIED в техническом объёме: защищённый Manager, G-107, pre-pr и Linux CI | DONE, PR #36. Штатный MANAGER_INTAKE ждёт отдельного допуска | [Отчёт](increments/S20_project_epic_intake_manager_REPORT.md) |
| S21 | Plan & Task orchestration | VERIFIED: PlanVersion, createTask, Cancel/replay, G-107, pre-pr и Linux CI | DONE, PR #36 | [Отчёт](increments/S21_plan_task_orchestration_REPORT.md) |
| S22 | Readiness Gate | VERIFIED / DONE | Readiness Gate, текущий Plan и финальная revalidation, G03 PR #40 | [Отчёт](increments/S22_readiness_gate_REPORT.md) |
| S23 | WorkerRun lifecycle и LangGraph runtime | VERIFIED / DONE | Защищённый WorkerRun, synthetic Gateway и восстановление, G03 PR #40 | [Отчёт](increments/S23_worker_run_lifecycle_langgraph_REPORT.md) |
| S24 | Manager–Worker coordination | VERIFIED / DONE | Native CONSULTATION, HANDOFF и scoped coordination, G03 PR #40 | [Отчёт](increments/S24_manager_worker_coordination_REPORT.md) |
| S25 | Independent QA и rework | VERIFIED / DONE | Независимый QA, rework и восстановление PRIMARY, G03 PR #40 | [Отчёт](increments/S25_independent_qa_rework_REPORT.md) |
| S26 | Requirements lifecycle, approvals, decisions & uncertainty | NOT_STARTED | READY | — |
| S27 | Knowledge ingestion и indexing | NOT_STARTED | READY (embeddings — после OD-01) | — |
| S28 | Retrieval API и полный Context Builder | NOT_STARTED | PENDING_DEPS | — |
| S29 | Connector MVP (read-only) | NOT_STARTED | PENDING_DEPS | — |
| S30 | Source change, traceability и Impact Assessment | NOT_STARTED | PENDING_DEPS | — |
| S31 | Artifact, Change Request и Baseline lifecycle | NOT_STARTED | PENDING_DEPS | — |
| S32 | Recovery и reconciliation | NOT_STARTED | PENDING_DEPS | — |
| S33 | Evaluation harness и release gates | BLOCKED | BLOCKED | — |
| S34 | Learning signals и curated experience | BLOCKED | BLOCKED (S33 и допуск реального профиля OD-01/21; технический S16 DONE) | — |
| S35 | Web Project Workspace UI: foundation | NOT_STARTED | READY | — |
| S36 | Web Workspace UI: Manager, plan, results, traceability, artifacts | NOT_STARTED | PENDING_DEPS | — |
| S37 | Contract & security verification, hardening | BLOCKED | BLOCKED (незавершённые зависимости и real-provider/security acceptance OD-01/21; технический S16 DONE) | — |
| S38 | Performance, capacity и resilience drills | BLOCKED | BLOCKED | — |
| S39 | UI/UX acceptance, runbooks и productization | BLOCKED | BLOCKED (S37/S36 и допуск реального профиля; технический S16 DONE) | — |
| CI-01 | Ускорение CI и локального прогона тестов (мини-этап вне нумерации S, ADR-112) | VERIFIED (2026-11-14): `make pre-pr` exit 0; Linux CI зелёный на ветке и PR #20 (ci 25 → 9,4 мин); фильтр путей проверен; 2 слепых review без CRITICAL/HIGH; локальная ссылка `origin/main` содержит merge PR #20 (`0556444`); актуальность remote не проверялась | DONE (ADR-032); [промпт](increments/prompts/CI-01_faster_ci_pipeline.md) | [report](increments/CI-01_faster_ci_pipeline_REPORT.md) |
| DEP-01 | Renovate: настройка конфига и автоматические PR обновлений (мини-этап вне нумерации S, ADR-113/121) | DONE по решению владельца (2026-11-17); config VERIFIED, PR #25 MERGED `89d5a86`: strict+10 cases/18 deps, pre-pr exit0, 20 registry pins/0 mismatch, code/security reviews+delta 0 findings. PR/push и отдельный post-merge Linux CI success: backend1301, infra-static159, runtime148, contracts22, Renovate10 passed; failed/errors/skipped0; все дополнительные gates success | Закрыт владельцем перед очисткой контекста. App installation/onboarding и первый hosted run NOT VERIFIED, отдельный follow-up G-31; факт настройки Mend не утверждается. Alerts включены/проверены. Следующий этап — по новой команде и ROADMAP/ADR | [report](increments/DEP-01_renovate_dependency_updates_REPORT.md) |
| ARCH-01 | Контракты import-linter между доменными модулями (мини-этап вне нумерации S, ADR-114/120) | VERIFIED (2026-11-17): 14 kept/0 broken, 10 новых тестов; локальный pre-pr exit 0: backend 1301, contracts 22, infra 307, отдельный runtime 148 passed, 0 failed/errors/skipped; два независимых review — 0 findings. Linux CI зелёный на `1a45c4e` (PR #23: ci 44060321034/44060255903, contracts 44060321079/44060255864). MERGED `fe8b79b`, отдельные post-merge ci 44061994966 / contracts 44061994778 также success: backend 1301, infra-static 159, runtime 148, contracts 22; все дополнительные gates success | DONE (ADR-032); очередь S16/SLICE-01 перед S17 сохраняется | [report](increments/ARCH-01_domain_import_contracts_REPORT.md) |
| PROF-01 | Профили запуска Compose: dev-минимум и полный, метрики/дашборды в обоих (мини-этап вне нумерации S, ADR-116) | NOT_STARTED | PENDING_DEPS (после CI-01) | — |
| SLICE-01 | Тонкий экспериментальный прогон Requirements Worker с реальной моделью (мини-этап между S16 и S17, ADR-115) | VERIFIED | DONE: actual V3, local pre-pr и exact Linux CI PASS; PR34 merged; STOP до новой команды | [report](increments/SLICE-01_requirements_experiment_REPORT.md) |

## Компоненты runtime

| Компонент | Статус | Этап |
|---|---|---|
| Contract toolchain | VERIFIED | S01 |
| Backend API | VERIFIED для реализованных срезов S02, S07–S12; полный продуктовый runtime не завершён | S02, S07–S12 |
| PostgreSQL `ai_res_db` (миграции, роли, RLS) | TESTED (S04–S06 схемы; репозитории частично) | S04–S06 |
| Docker Compose / secrets / CI | VERIFIED (локально и на GitHub Actions) | S03 |
| Outbox / Inbox | VERIFIED для S10; outbox-dispatcher добавлен в Compose в S11, полный путь остаётся частичным | S10–S11 |
| Temporal, Manager Runtime, Worker Runtime | VERIFIED (skeleton: старт, ack, fail-closed; WorkerRun — S23) | S11, S20, S23 |
| LangGraph | Локально проверен reasoning Manager с детерминированным LLMGatewayPort | S20, S23 |
| LLM Gateway (port / Bifrost) | VERIFIED (port, реестр, test double) / TESTED (отключённый Bifrost adapter/relay, local+Linux); real provider/approval BLOCKED (OD-01, NCP-16) | S15 / S16 |
| Readiness Gate | NOT_STARTED | S22 |
| MinIO / ingestion / retrieval | MinIO VERIFIED в S03; ingestion и retrieval NOT_STARTED | S03, S27, S28 |
| Observability stack | VERIFIED для S13; известные gaps остаются в `KNOWN_GAPS.md` | S13 |
| Web Workspace UI | NOT_STARTED | S35–S36 |

**Runtime implementation: NOT VERIFIED.** Security / performance / production readiness: NOT APPROVED (Readiness Audit v2.2 §6).
