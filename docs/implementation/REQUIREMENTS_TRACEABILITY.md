# REQUIREMENTS_TRACEABILITY

## G03 · S23–S25 · NCP-38 и координация

- DOC-088 v0.3 и DOC-076. Подписанный вызов модели привязан к действующим
  назначению, Activity, grant и сохранённому входу. Policy, native окно
  и оба PostgreSQL-бюджета проверены в синтетическом профиле.
- DOC-055 и DOC-090 v1.2. HANDOFF сохраняет причинный event при закрытии
  архивного DENY, победе Result и подтверждённом тайм-ауте источника.
- DOC-061 и DOC-090. Отдельная CONSULTATION проходит одобренный PlanItem,
  Gate, Policy, свою native Activity и независимый QA до выдачи проекции.

[Проверки и ограничения](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · S23/S25 · NCP-36 и NCP-37

- DOC-055 v1.8 §11.2 и §15. Native квитанция точной запущенной
  Worker Activity и свежая сверка эффектов предшествуют атомарной
  записи исхода и подтверждению Plan v2. Ранний тайм-аут, сохранённый
  Result и изменившаяся authority блокируют переход.
- DOC-091 v1.5. После записи PRIMARY и потери ответа Manager получает
  квитанцию того же решения. Активная Operation с `REQUIRE_REWORK`
  проверена на PostgreSQL и Temporal с replay.

[Команды и ограничения](reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## G03 · S24/S25 · PROC-MVP · отказ HANDOFF

После подтверждённого Policy DENY исходный Run может продолжить Task.
Проверки различают отмену точного не стартовавшего резерва и отмену с чужой
причиной. Для закрытия Task и Operation требуется принятый результат с QA.
[Отчёт](reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## G03 · Регрессии ADR-336 · 2026-12-03

- DOC-055 §3.5 и S22/S23. Смена версии Plan после READY отклоняет выдачу lease
  и первый Worker вход. Новый input scope не создаётся.
- NCP-35 и S24. Отзыв дополнительного Policy во время native FINISH скрывает
  всю проекцию CONSULTATION, даже если SQL ACL остаётся действующей.
- PROC-MVP и S24/S25. Точный REJECT или DENY без дочерней попытки не удерживает
  Task с принятым независимым QA. Тесты сохраняют блокировку открытых заявок.

[Команды, тесты и границы покрытия](reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

**G03 · S24 · NCP-35 / DOC-088.** Сквозной native CONSULTATION добавлен
в backend job Linux CI. Проверки схемы PostgreSQL требуют точные
таблицы допуска и операторов миграции 0141.
[Срез приёмки](reviews/G03_2026_12_01_ACCEPTANCE.md).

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
Сквозной native CONSULTATION и целевое включение остаются открытыми.
[Проверки и ревью](reviews/G03_2026_12_01_CONSULTATION_DISCLOSURE_ACL.md)


## G03 · DELEGATED_SUBTASK · точный одобренный PlanItem

Backend связывает заявку с хешем одобренной версии плана, материализует
Task и готовит кандидат для отдельного coordination Gate и Policy admission.
В PostgreSQL проверены штатная роль Manager, конкурирующая заявка,
другой тип запроса, повтор и отсутствие dispatch до независимой Policy.

[Отчёт](reviews/G03_2026_12_01_DELEGATED_PLAN_ITEM.md)


**G03 · S24 · NCP-35 / DOC-088.** Проверен отказ через Temporal
Frontend во время подтверждённого простоя History и после замены
процесса на том же адресе для прежнего окна. Свежее окно подтверждается.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_RESTART.md)

**G03 · S24 · NCP-35 / DOC-088.** Проверен маршрут Backend →
Temporal Frontend → новый History. Старое окно и повтор открытия
отклоняются, свежие окна подтверждаются на обоих владельцах.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_ROUTE.md)

**G03 · S24 · NCP-35 / DOC-088.** Приватное наблюдение сверяет
поколение History с PostgreSQL. Отказ прежнего владельца проверяется
отдельно от отказа на новом владельце и истечения окна.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_PERSISTED_RANGE.md)

**G03 · S24 · NCP-35 / DOC-088.** В тесте PostgreSQL окно
в 2 секунды ограничивает выдачу при 30-секундном лимите Policy.
Медленный observer и повторная ACL дают отказ без выдачи.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_WINDOW_LIMIT.md)

**G03 · S24 · NCP-35 / DOC-088.** После принудительной
передачи lease отдельному History-процессу старое окно отклоняется
до дедлайна. Свежая пара для той же попытки подтверждается.
Автоматический failover и штатная приёмка открыты.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_PEER.md)

**G03 · S24 · NCP-35 / DOC-088.** Native тест проверяет отказ
по старому окну после реального увеличения RangeID в одном процессе.
Та же Activity остаётся активной и подтверждает новое окно.
Межпроцессный failover и штатная приёмка открыты.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_SHARD_RANGE.md)

**G03 · S24 · NCP-35 / DOC-088.** Проверён отказ в подтверждении
окна после моделируемой отмены Linux-таймера, даже когда настенные
и монотонные отсчёты на концах выглядят штатно. Старое окно остаётся
закрытым после перезапуска таймера. Целевая модель часов и штатная
приёмка открыты. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_CLOCK_WATCH.md)

**G03 · S24 · NCP-35 / DOC-088.** Подписанный ID окна резервируется
однократно через PostgreSQL. Просроченный или повторно предъявленный
допуск закрывает отправку. Temporal блокирует повторную отправку
приватного наблюдения. Штатная приёмка открыта.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_OPEN_ADMISSION.md)

**G03 · S24 · NCP-35 / DOC-088.** Два вызова используют одно
подписанное окно. Проверены поздний heartbeat, дубликаты,
истечение и отказ при несовпадении поколения на тестовых данных.
Продакшен-допуск и сквозной CONSULTATION остаются открытыми.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_WINDOW.md)

**G03 · S24 · NCP-35 / DOC-088.** Проверен приватный
Backend → Frontend → History вызов по точной сохранённой квитанции
в native-фикстуре. Выдача CONSULTATION остаётся закрытой до штатной
ACL, доказательства непрерывности и сквозной приёмки.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_TRANSPORT.md)

**G03 · S24 · NCP-35 / DOC-088.** PostgreSQL подтверждает
получение параметров точного старта после подтверждённой проекции
и отказ legacy до ACL/observer. Штатный вызов History остаётся
открытым. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

**G03 · S24 · NCP-35 / DOC-088.** Тестовый History-маршрут
проверяет точный native start после защищённой регистрации.
Штатная авторизация запроса Backend, ACL и доказательство
непрерывности окна остаются открытыми.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_ROUTING.md)

**G03 · S24 · NCP-35 / DOC-088.** Точный native start сохраняется
при выдаче Worker. Проверены replay, привязка к digest и отказ
смены start request ID/Stamp. Решение о выдаче CONSULTATION
по этой квитанции ожидает штатный reader и ACL.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

**G03 · S24 · NCP-35 / DOC-088.** Проверены атомарное чтение
состояния Go reader с двойниками Temporal History и PostgreSQL-отказ
при исчерпании окна даже с двумя положительными ответами.
Штатная связь с native issuance и текущая ACL открыты.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_READER.md)

**G03 · S24 · NCP-35 / DOC-088.** Проверены порядок повторного
допуска, отказ после закрытия или недоступности попытки и истечение
credential во время финального наблюдения. PostgreSQL использует
тестовый порт. Штатная native-проверка и ACL остаются открытыми.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FINAL_OBSERVATION.md)

**G03 · S24 · PROC-MVP / ADR-332.** Отрицательные ветки исторического
HANDOFF покрывают свёртку Task и Plan Operation. Второй стартовавший
преемник и смежные звенья не закрывают Plan. Одношаговый HANDOFF
с независимым QA сохраняет причинность `task.completed` →
`operation.succeeded`. [Ревью и evidence](reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

**G03 · ADR-330 · NCP-34 / DOC-091.** Compose HANDOFF покрывает
проекцию по точному событию, отказ после повторной проверки Policy,
идемпотентный REVIEW_PENDING и подписанное чтение Manager. Проверены
отказ для другого результата и Workflow Run и точный план QA.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-329 · NCP-34 / DOC-088.** Native Compose подтверждает
штатный WorkerReasoning преемника, checkpoint с ID WorkerResult,
отказ доступа к нему с токеном источника и повторную выдачу прежней
квитанции с одним вызовом тестового Gateway.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-328 · NCP-34.** Native HANDOFF связывает записанный
WorkerResult с точной Activity преемника. Отказ при чужом токене
сохраняет отсутствие результата. Повтор подписанного запроса
оставляет одну запись и одно событие Outbox. Native история
содержит только два ID в квитанции результата.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-327 · NCP-34.** Native Compose связывает первый вход
DOC-088 с настоящей Activity преемника HANDOFF. HTTP 404 для хеша
токена источника сохраняет WAITING_FOR_GATE. Два запроса преемника
возвращают один и тот же канонический вход. Проверены Model Registry,
парный бюджет, подтверждение отмены в истории и replay.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-326 · NCP-34.** Native Compose проверяет реальные
Activity tokens в Plan v2, точный successor wake, атомарную
передачу, hold бюджета Run и продукта, повтор подписанной доставки
Outbox, ActivityTaskCanceled и доменный CANCELLED, replay истории.
Граница доказательств описана в [отчёте S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-325 · NCP-34.** Replay на Temporal dev проверяет wake
до и после ошибки Activity преемника, дедупликацию, адресную остановку
во время lookup и решения PENDING, порядок команд старой истории и
одну команду действия на Workflow Task.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-324 · NCP-34.** PostgreSQL покрывает истечение Policy
при живых grant и lease, отказ для прежнего wake/Activity/binding,
новый явный резерв и точный повтор старого решения, а также бюджет
преемника после передачи, смену токена попытки и отзыв grant.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-323 · NCP-34.** Тесты Temporal проверяют чтение точного
wake до окончания координационного таймера, replay старой истории,
одну команду на Workflow Task и отсутствие CancelTimer. Тест Go
проверяет допуск нового marker с существующим 30-секундным таймером.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#handoff-во-время-таймера-координации).

**G03 · ADR-322 · NCP-34.** DOC-089 v1.3 связывает повтор с исходным
WorkerRun, wake и Workflow Run. Тесты проверяют дедупликацию wake,
точную привязку, отказ при неверном ID или отсутствии допуска,
ветвление на временной и постоянной ошибках и Temporal replay.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

**G03 · ADR-321 · NCP-34.** Защищённая аренда Outbox адресует только
исходную Activity. Подтверждённая история даёт Backend право записать
`worker_run.cancelled` со ссылкой на команду. Повтор аренды и поздний
исход не создают второй переход. Позитивный native end-to-end открыт.

**G03 · ADR-320 · NCP-34.** DOC-068 v1.18 и 0136 связывают
защиту native сигнала, команды Activity и пустого heartbeat с
сохранённым HANDOFF и последней квитанцией источника.
Подтверждение через штатный Outbox и доменный исход остаются открыты.

**G03 · ADR-319 · NCP-34.** Причинная связь события отмены с первым
входом преемника используется для точного выбора источника. Temporal
dev подтвердил адресную отмену и replay при повторной доставке.
Native и доменное подтверждение остаются открытыми.

**G03 · ADR-318 · NCP-34.** Активный Plan Workflow выбирает и
планирует преемника по DOC-089 v1.3. Native auth-control и 0135
проверяют точное назначение по wake плюс действующее полномочие
запуска. Сценарии прямого HANDOFF и адресной отмены источника
учитываются раздельно до сквозного native evidence.

**G03 · ADR-317 · NCP-34.** Доверенный wake и исходный Run
однозначно определяют допустимый HANDOFF dispatch. Для чужого или
уже выданного dispatch действуют WAITING/404. Сквозная проверка native запуска остаётся открытой.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#точное-чтение-преемника-по-wake).

**G03 · ADR-316 · NCP-34.** Отдельный Policy binding может
опубликовать один dispatch в той же Plan Operation. Текущий источник
продолжает работу до защищённого первого входа преемника.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#публикация-назначения-преемника-handoff).

**G03 · ADR-315 · NCP-34.** Точный Worker first-entry сохраняет
в одном commit запуск преемника, отзыв источника и адресную команду.
Новая попытка после передачи использует собственные полномочия.
Live Temporal и остановка исходной Activity ещё требуют проверки.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#защищённый-первый-вход-handoff).

**G03 · ADR-314 · NCP-34.** Причинная пара событий старта и отмены
подтверждает передачу. Актуальный допуск на чтение и бюджет использует
собственный grant преемника. Native сквозная приёмка открыта.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-преемника-после-передачи-handoff).

**G03 · ADR-313 · NCP-34.** Первый старт преемника, отзыв действующих
grants источника, состояние CANCEL_REQUESTED, адресный Outbox и аудит
связаны одной транзакцией. Подтверждение native отмены остаётся открытым.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарная-передача-при-первом-старте-handoff).

**G03 · ADR-312 · NCP-34.** Отдельное решение Policy связано
с источником, преемником, Task, точной Gate, lease, grant и бюджетом.
Проверка доступа выполняется повторно после решения. Первый запуск
и перенос полномочий остаются отдельным срезом.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-policy-для-точного-резерва-handoff).

**G03 · ADR-311 · NCP-34.** Temporal получает авторизованный DOC-089
во время исходной Activity, ограничивает повторы после платного вызова
и передаёт компактные ссылки. Дальнейший переход полномочий открыт.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#оценка-handoff-во-время-исходной-activity).

**G03 · ADR-310 · NCP-34.** Readiness оценка нового Context преемника
покрыта подписанными чтением/записью, Policy, точным повтором и
PostgreSQL Gate. Штатный запуск оценки и полный переход остаются открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанная-оценка-преемника-по-doc-089).

**G03 · ADR-309 · NCP-34.** Проверка отдельного Gate из DOC-055 покрывает
собственный Context и grant/budget, живой источник и актуальный резерв,
срок и технические повторы. Проверено отсутствие publish dispatch.
Полномочия преемника и адресная отмена источника ещё открыты.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#отдельный-readiness-gate-преемника-handoff).

**G03 · ADR-308 · NCP-34.** Резервирование преемника покрывает
ту же Task и Plan Operation, отдельный Context, grant и budget, повтор
и сохранение исходных полномочий. Полная передача по Spec Add. v1.2
остаётся открытой. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#резервирование-преемника-handoff).

**G03 · ADR-307 · NCP-34.** Manager Runtime передаёт явное типизированное
распоряжение по точному HANDOFF, когда это разрешает доверенный маршрут.
PostgreSQL и Temporal evidence охватывают подписанный запрос, отказ и replay.
Полная передача работы остаётся открытой.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#формирование-распоряжения-handoff-в-manager-runtime).

**G03 · ADR-306 · NCP-34.** Проверка распоряжения об исходном WorkerRun
покрыта на подписанном HTTP и PostgreSQL. Отказ при недоступном
преемнике сохраняет Run и grant. Атомарный переход, новый Gate и
адресная отмена остаются открытыми.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#подписанное-распоряжение-handoff).

**G03 · ADR-304/305.** Для CONSULTATION Add. v1.2 Spec покрыт связанный
выбор Manager и возврат проекции при подписанной исходной попытке.
PostgreSQL/HTTP подтверждают принятый дочерний Run, отказ чужому
запросу, отсутствующему grant и одному закрытому evidence ref. Native
liveness и реальный ACL provider остаются условиями завершения требования.
[Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#выбор-manager-и-выдача-консультации).

**G03 · ADR-303 · NCP-35.** Подписанный выбор проекции CONSULTATION и
digest точно связаны с Result и Gate. Проверки покрывают неправильную
заявку, отсутствующие элементы и изменённый повтор. Сквозная выдача
живой исходной попытке остаётся открытой.
[Evidence](increments/S24_manager_worker_coordination_REPORT.md#подписанный-выбор-проекции-консультации).

**G03 · ADR-301/302.** Spec Add. v1.2 и DOC-061 привязаны к штатному принятию
CONSULTATION с точным результатом и Outbox. Проверка покрывает подписанный
результат, повтор и отсутствие содержимого в событии. Возврат принятого
результата источнику по NCP-35 остаётся открытым. DOC-055 и S25 покрывают
поздний терминальный статус и отмену при потере ответа review в пределах
существующего бюджета recovery Activity.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#принятие-результата-консультации-и-outbox) ·
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#восстановление-review-при-отложенном-завершении-operation).

**ADR-298 · S24.** DOC-006/007, DOC-055 и DOC-088 связаны
с отдельными Manager reservation, purpose-bound Gate, Allow Policy,
native dispatch и READ_INPUT для точно назначенного дочернего Run.
Повтор input и выдача бюджета удерживают актуальную source authority.
Native Temporal подтверждает назначенный Manager REJECT во время
исходной Activity и replay. Завершение требования Spec v1.22 о возврате
принятого результата CONSULTATION исходному Run зависит от NCP-35.
[Проверки](increments/S24_manager_worker_coordination_REPORT.md#назначенный-запуск-в-дочерней-plan-v2).

**ADR-297 · S24.** DOC-055 связывает первый старт с live source
authority, положительным допуском и собственными Gate, lease и grant
дочернего Run. Изоляция обычного dispatch/READ_INPUT реализована.
[Код и evidence](increments/S24_manager_worker_coordination_REPORT.md#полномочия-при-первом-старте).

**ADR-296 · S24.** Отдельный допуск после решения Manager связан
с точным исходным Workflow, обязательным дочерним Gate, существующими грантом
и бюджетом, проверкой возраста, отзывом полномочий и audit/binding.
[Доказательства](increments/S24_manager_worker_coordination_REPORT.md#допуск-подготовленного-производного-workerrun).

**ADR-295 · S24.** NCP-24/29/32A и DOC-090 связаны с назначенным
рассмотрением предложения, допустимыми исходами, проверками перед записью,
ограниченным повтором до модели и refs-only replay.
[Доказательства](increments/S24_manager_worker_coordination_REPORT.md#решение-manager-по-заявке-координации).

**ADR-294 · S24.** NCP-29/NCP-32A связаны с exact tenant delivery, устойчивым
request ID, подтверждением доставки, обработкой при активной Worker Activity,
отдельным окном восстановления чтения и Temporal replay.
[Доказательства](increments/S24_manager_worker_coordination_REPORT.md#доставка-уведомления-и-чтение-статуса-координации).

**ADR-293 · S22.** DOC-002 §7, DOC-055 §3 и NCP-32A связаны с отдельной
семантической оценкой перед Backend Gate, текущей Policy, запретом повторного
расхода для неоднозначного результата и Temporal replay.
[Проверки](increments/S22_readiness_gate_REPORT.md#назначенная-оценка-readiness-в-manager-runtime).

**ADR-292 · S25.** DOC-002 §9, §27.1–27.4 и DOC-055 связаны с доказательством
цепочки REWORK, сохранением независимых FAIL/PASS, принятием Task/Plan по
текущим данным, историческим replay и восстановлением терминального статуса.
[Проверки](increments/S25_independent_qa_rework_REPORT.md#завершение-task-и-plan-после-rework).

**ADR-291 · S22/S25.** DOC-002 §9 и NCP-32A связаны с отдельными фазами
readiness автора и QA, blind-first границей данных и свежестью решения.
[PostgreSQL evidence](increments/S25_independent_qa_rework_REPORT.md#назначенный-readiness-вход-независимого-qa).

**G03 · S22/S23/S24/S25 · ADR-289/290.** DOC-055 §3.4–3.5, DOC-061
и NCP-32A связаны с точной заменой истёкшего lease, replay Workflow,
двумя назначенными reads, rework assessment и Policy при записи решения.
[Проверки](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

**G03 · S25 · ADR-288.** DOC-002 §9, DOC-055 и NCP-28 связаны с
тестами отдельного Gate, lease, dispatch, технического повтора и защищённого
первого входа дочернего REWORK. Проверены отказ при неподходящем PlanItem
и транзакционный отказ по устаревшей assessment.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-gate-и-dispatch-повторной-попытки)

**G03 · S25 · ADR-287.** DOC-002 §9 и NCP-27/NCP-28 связаны с
подготовкой REWORK, exact lineage актуальной оценки, собственными grant и
бюджетом, и отказом по устаревшей оценке. Первый Gate относится к открытой
части NCP-28.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#подготовка-повторной-попытки-primary)

**G03 · S25 · ADR-286.** DOC-002 §27.1/27.3 и DOC-055 §B: агрегатор
поддерживает успешное завершение полного набора принятых Task для opt-in Plan v2.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#завершение-operation-по-принятым-задачам).

**G03 · S25 · ADR-285.** DOC-002 §27.2 и DOC-055 §C/F: отдельная
приёмка QA отчёта поверх подписанного Result/finding, QA Run lifecycle
и точное восстановление квитанции без повторной модели.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#принятие-результата-qa-run-по-ncp-33a).

**G03 · S25 · ADR-284.** DOC-002 §14.1 и §26.1, DOC-008: ограниченная
проекция завершения Task по проверенному корневому PRIMARY. Остаются
терминализация штатного QA Run, производные ветви и DAG/Operation outcome.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доменное-завершение-task-plan-v2).

**G03 · S22/S23/S25 · ADR-277–283 · 2026-11-27.** DOC-055 и DOC-002 Gate:
acceptance/expected output, exact version binding COMPLETENESS, risk/QA obligation,
configured runtime и transactional final start покрыты целевыми PostgreSQL-тестами
(последний combined regression59PG). DOC-007 independent QA: отдельные Run/Review,
content first entry, grant/budget и owned scanner12PG; source content66PG/41unit.
DOC-091 review/receipt:45PG consumer/receipt +1actual HTTP replay, recovery88unit/8Temporal.
Сквозные Task/DAG/Operation completion и S24 runtime ещё не покрыты общей приёмкой.
Статусы S22–S25 не повышены. [Checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

**G03 · S22 · ADR-276 / DOC-055.** PostgreSQL-сценарии в
`test_plan_primary_producer.py` проверяют запись технической ошибки
без допуска, историю повторов, смену verdict Rules и отказ по устаревшему
ID, а также продолжение сканера при retry и потере полномочий.
[Отчёт](increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).

**G03 · S22 · ADR-275 / DOC-002 §7, DOC-055.** `test_plan_primary_producer.py`
проверяет реальные Rules facts и отказ без lease/dispatch при недоказанных
обязательных входах, а также несовпадение фактического бюджета. Покрытие
положительного допуска и финальной ревалидации этим срезом не заявлено.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-fail-closed-gate-в-plan-v2).

**G03 · S22/S23 · ADR-274.** Идемпотентная выдача grant и producer
grant+budget покрыты поведенческими PostgreSQL-тестами: повтор и конкуренция
не создают второй grant или audit, отказ budget восстанавливается без нового
grant, отклоняются неверные scope, tools, Policy и Model lifecycle. Финальная
Policy revalidation подтверждена отдельным сценарием. Это частичное покрытие
 Gate и WorkerRun lifecycle; полный producer остаётся следующей работой.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget).

**G03 · ADR-256–258.** NCP-27 покрыт подписанной записью точного решения
и отказами assignment, ACL и Policy. NCP-28 покрыт подписанным первым
входом, повтором, изоляцией дочернего grant и бюджета. NCP-29 покрыт
точным native запросом, контролем получателя, потерей ответа и
идемпотентным ACK. Штатная сквозная композиция остаётся в приёмке G03.
[Паспорт](groups/G03_WORK.md).

**G03 · S24 · ADR-255.** Подписанный сценарий проверяет отказ
для кандидата с корректными ролью, схемой и Task, но без версий
из заявки. Корректный кандидат одобряется, повтор воспроизводится.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#сверка-версий-данных-кандидата-перед-одобрением).

**G03 · S24 · ADR-254.** Подписанный DOC-090 отклоняет
кандидатов с неверной версией схемы, Task в PROPOSED,
неактивной или занятой Operation до фиксации решения.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-кандидата-до-записи-решения-manager).

**G03 · S24 · ADR-253.** Проверены привязка ответа к назначенному
проекту, запрет вложенных полей вне проекции и чтение актуальной
заявки штатным клиентом по маршруту сохранённого события.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-проекции-doc-090-в-manager-runtime).

**G03 · S24 · ADR-252.** Проверены маршрут от сохранённого события
к активному Plan v2, отказ при неизвестном событии, чужом tenant или
namespace, недостающих действиях, отзыве и записанном решении.
Проверка Policy остаётся частью подписанного чтения.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#маршрут-уведомления-о-заявке-к-активному-plan-v2).

**G03 · S24 · ADR-251.** Проверены канонический checksum и
отказ до Policy при несоответствии сохранённой заявки. Штатный путь
и повтор решения проверены в том же сценарии.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-целостности-заявки-перед-policy).

**G03 · S24 · ADR-250.** PostgreSQL проверяет, что ожидающий
доменный resolver DOC-090 не занимает Operation. Проверены scope,
чужой Workflow Run, отзыв привязки и отказы Policy в том же сценарии.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#порядок-блокировок-команды-координации-manager).

**G03 · S22/S25 · ADR-249.** PostgreSQL проверяет, что новый
rework Run получает собственный Gate, проигравший конкурентный запрос
отклоняется, а BLOCKED сохраняет запрет на исполнение. События двух
агрегатов и tenant UoW покрыты интеграционным тестом.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

**G03 · S25 · ADR-248.** PostgreSQL покрывает создание одного
WorkerRun для конкурентных вызовов команды, отказ при чужом scope и
смене кандидата, а также создание в новой корневой Operation после
завершения исходной. Исходный результат сохраняется.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

**G03 · S25 · ADR-247.** Backend атомарно применяет точный
STANDARD Manager Review к исходному WorkerRun. PostgreSQL покрывает
откат, повтор, tenant, коллизию с независимым QA и точную lineage
нового Run, сохранённого существующим репозиторием.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

**G03 · S25 · ADR-246.** Интеграционная проверка lifespan подтверждает
явное включение QA consumer, запись точного finding и audit в PostgreSQL
и штатную отмену при остановке. Доказательство относится к Backend listener.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#проверка-запуска-обработчика-qa-через-delivery-control).

**G03 · S25 · ADR-246.** Покрыта запись независимого QA finding
из защищённой отправки с точным Review, Gate и результатом. Повторы и
конкурирующие consumer сохраняют единственный finding и audit. Проверена
изоляция namespace и проекта. Manager acceptance проверяется отдельно.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#обработка-подписанного-результата-qa).

**G03 · S25 · ADR-245.** Частичное покрытие независимого QA:
первый подписанный вход сохраняет blind-first контекст, отдельную
политику допуска и единственное событие старта при конкурентном повторе.
[Evidence S25](increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

**G03 · S23 · ADR-244.** PostgreSQL проверяет подписанный первичный
вход, отказ на неподтверждённых фактах Gate и профиля, откат до
события старта и один commit при конкурентном повторе.
[Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

**G03 · S23 · ADR-243.** Частичное покрытие модельного допуска:
точный сохранённый конверт PRIMARY, отдельная Policy, резерв Run
и продукта, финальная проверка открытой пары перед транспортом.
[Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

**G03 · S23 · ADR-242.** Подписанный повтор возвращает закреплённый
PRIMARY вход, текущую серверную привязку к модели и доступный ID
результата. PostgreSQL проверяет отказ устаревшему receipt и
отзыв профиля между чтениями. [Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

**G03 · S23 · ADR-241.** Частичное покрытие первичного WorkerRun:
утверждённая PlanItem, её точные критерии, методы из неизменяемого
Gate, sealed Context и подтверждённая Activity. PostgreSQL проверяет
отказ при расхождении полей и повтор исходного конверта под выделенной ролью.
[Evidence S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

**PROC-MVP-009/010 · частичное покрытие ADR-240.** Первичный Gate
и назначение фиксируются атомарно. Проверены несовпадение выходной схемы,
повтор, отказ замены оценки этой командой и доставка wake внутри tenant.
[Evidence S22](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

**G03 / NCP-26.** Восстановление защищённого Plan v2 после
отклонённого schedule прослеживается через ADR-239, миграцию 0112,
точный private native auth-control и тест replay Workflow.

## G03 · частичное покрытие S22–S25

| Требование | Evidence |
|---|---|
| EXEC-MVP, Gate перед каждым WorkerRun | `test_repositories.py` проверяет точный Context, grant, budget, срок lease и совпадение сохранённых вердиктов при выдаче lease и первом старте Plan v2. Авторизация попытки покрыта в `test_native_auth_control.py`. Штатная выдача для Plan v2 открыта. [Отчёт S22](increments/S22_readiness_gate_REPORT.md#точная-сверка-оценки-ready) |
| SEC-MVP, отдельный Worker Runtime и гранты | Role/RLS deny, отзыв grant, архивирование и устаревшая выдача через Worker Backend и выделенное хранилище checkpoints. [S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03) |
| PROC-MVP, immutable WorkerResult | 0083–0085 и real PostgreSQL проверяют входные refs, schema binding, атомарные результат/переход/событие/Outbox/аудит и повтор по HMAC-ключу. [ADR-208](ARCHITECTURE_DECISION_LOG.md#adr-208--допущенный-input-scope-и-атомарная-приёмка-workerresult) |
| PROC-MVP, typed WorkerNotice | 0087 покрывает подписанный приём обычного Notice, привязку evidence к первому допуску, идемпотентность и атомарность аудита. Регрессии в `test_worker_notice_submission.py` и отдельном native Temporal fixture. [ADR-210](ARCHITECTURE_DECISION_LOG.md#adr-210--защищённая-запись-workernotice) |
| PROC-MVP, координация и risk-tier | Типизированный приём DOC-088 с живым допуском, атомарный Outbox и точная привязка подготовленного Run. Общий лимит освобождается по подтверждённому успешному завершению. Штатный Manager Runtime, доставка результата, остальные исходы и handoff остаются открыты. [S24](increments/S24_manager_worker_coordination_REPORT.md) |
| PROC-MVP, независимый QA и rework | Защищённый QA-допуск Plan v2 связан с Review. При первом старте Backend собирает blind-first envelope из утверждённых критериев и точных ссылок Context. Итог QA из LangGraph сохраняется под тем же Gate. Решение Manager атомарно сохраняет терминальный переход. Новый Run для доработки имеет собственные Gate и Result. Штатная композиция QA и rework открыта. [S25](increments/S25_independent_qa_rework_REPORT.md) |
| PROC-MVP, точный вход при повторе QA | 0097 хранит неизменяемый вход и связывает подписанный повтор с точным Review, Gate и действующим Run grant. Сохранённый результат возвращается по ID без повторной генерации. [Проверки S25](increments/S25_independent_qa_rework_REPORT.md#повторная-выдача-сохранённого-входа-qa) |
| SEC/PROC-MVP, приватный повтор QA по DOC-088 | 0098 и ADR-223 повторно связывают HTTP-выдачу с текущим grant и независимым подтверждением параметров модели. Проверены подмена профиля, egress, fingerprint и лимитов, отказ при отзыве grant после resolver. [Проверки S25](increments/S25_independent_qa_rework_REPORT.md#приватный-http-повтор-входа-qa) |
| S25 · ADR-229 | Resolver точного профиля проверяет живой QA grant, а 0102 перечитывает версию, lifecycle и лимиты перед ответом DOC-088. HTTP-тест подтверждает отказ при отзыве во время запроса. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#выбор-модели-для-выдачи-входа-qa). |
| SEC-MVP, точный модельный профиль WorkerRun | ADR-224 удерживает попытки на назначенном профиле, сверяет его lifecycle перед отправкой и отклоняет чужой Result до записи. [Проверки S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#точный-профиль-модели-worker) |
| SEC-MVP, отказ до отправки observed-вызова | ADR-225 и 0099 требуют одноразовый claim и записывают известный отказ до claim с аудитом. После неоднозначного commit receipt сохраняет неизвестный исход. [Проверки S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#закрытие-допуска-модели-до-отправки) |
| SEC-MVP и OD-21, резерв назначенного QA | ADR-226 и 0100 проверяют отдельную модельную Policy, текущую попытку и профиль перед совмещённым резервом. Проверены отзыв grant, истечение допуска при ожидании блокировки и отсутствие частичных записей. [Проверки S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-бюджета-точной-попытки-qa) |
| S23 · ADR-227 | Gateway передаёт фактический запрос и выбранный профиль до вызова транспорта. PostgreSQL-тест подтверждает резерв и списание на обоих уровнях. |
| S23 · ADR-228 | После observed claim Gateway сверяет действующую модельную Policy и открытые резервы Run и продукта. 0101 проверяет актуальные receipt, Gate, grant, профиль и срок. PostgreSQL-тест подтверждает освобождение обоих резервов без вызова транспорта при отзыве grant с сохранением claim. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторная-проверка-перед-транспортом). |
| S23 · ADR-230 | Точный QA prompt формируется из сохранённого DOC-007 envelope. PostgreSQL и gateway отклоняют подмену запроса и согласованную подмену конверта с digest. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#привязка-запроса-модели-к-сохранённому-конверту-qa). |
| S23 · ADR-231 | 0103 записывает отпечаток запроса и допуска атомарно с бюджетом QA. SQL отклоняет одинаковые по сумме резервы другого запроса или другой Activity. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сохранённая-привязка-резерва-модели). |
| S23 · ADR-232 | Backend требует текущую запись observed claim для фактического запроса под общей блокировкой с проверкой Worker и резерва. При блокировке или смене поколения транспорт не вызывается. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сверка-observed-claim-перед-отправкой). |
| S23 · ADR-233 | Отмена во время claim закрывает известный PREPARED с аудитом. Сохранённый CLAIMED остаётся для сверки. PostgreSQL-тесты покрывают chat и streaming. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#отмена-во-время-observed-claim). |

**S23 · частичное покрытие ADR-129 и NCP-22.** ADR-192 → PostgreSQL
проверяет время и scope grant для действующего назначения, фиксирует
одну запись выдачи на точную попытку и сверяет WorkerResult текущей
выдачи. ADR-193 подключает эти проверки к native Temporal, ограничивает
poll точным SAN и очередью, добавляет отзыв для heartbeat. ADR-194
закрепляет отдельный major для допуска Worker Activity по ADR-129 §2.3,
проверку исходного Run при повторной доставке и сохранение replay v1.
ADR-195 требует точную последнюю выдачу и живой grant в транзакции
финального Gate. ADR-196 связывает проверку с подписанным nonce
и выделенной ролью. ADR-197 покрывает повтор технической попытки
и точную привязку существующего Result по DOC-055 §3.6 и DOC-088.
ADR-198 связывает перепроверку актуальной выдачи, grant и результата
с транзакцией Worker Backend после ожидания блокировок.
ADR-199 повторно проверяет receipt, grant и lease первого входа
в той же границе роли и транзакции.
ADR-200 → DOC-055 §3.5 → точный источник Run grant и блокировка отзыва
при выдаче lease и первом старте Plan v2. Внешнее решение Policy
относится к дальнейшей интеграции.
ADR-201 → NCP-21/22 и IAM §6–7 → обязательный `ALLOW` для точного
назначения, сверка Policy version с grant/Gate и повторная проверка после
блокировок для обоих путей входа.
Целевые тесты проверяют отзыв, конкурентные повторы, подмену
подписанных ссылок и изоляцию.
SEC-MVP-003 и PROC-MVP-031 требуют живой выдачи, проверки в runtime и
полного native запуска. [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md).

**S22 · частичное покрытие PROC-MVP-031.** DOC-055 §3.3–3.5 и DOC-002 §7
→ ADR-186 → детерминированная агрегация и unit-тесты отказов для каждого
кода, отсутствующих проверок, недопустимого формата и повторов. ADR-189 →
PostgreSQL-проверки Task/Plan/Context/предшественников, первый старт под
текущим Gate и PostgreSQL-защита от нового Run во время отмены.
ADR-209 → сравнение всех вердиктов Plan v2 с неизменяемой оценкой `READY`.
ADR-269 → проверка профиля и записи бюджета, срока и отзыва точного Run grant
и состава его ресурсов до записи первичной оценки Plan v2.
ADR-270 → DOC-055 §C/D → новая оценка того же корневого PRIMARY
после `BLOCKED` при неизменном назначении и действующих полномочиях.
ADR-271 → DOC-055 §C и NCP-27 → подготовка корневого кандидата
из последнего решения для утверждённой Task до выдачи разрешений.
ADR-272 → DOC-055 §C / DOC-061 §6 → причинный переход корневого
PRIMARY к подготовке и запись лимита до первой оценки.
ADR-273 → DOC-055 §C/D / DOC-061 §6 → первый Gate из доказанного
`PREPARING`, атомарный запрос и повтор после `EVALUATOR_ERROR`.
Native entry и живые Policy/grant остаются открыты.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md).

**G02 · S17/S20/S21 VERIFIED.** Правила Tool Gateway, защищённый Manager
intake и оркестрация утверждённого плана приняты в [PR #36](https://github.com/F4nin/AI-RES/pull/36).
ADR-129 и G-107 покрыты для `MANAGER_MESSAGE` и `PLAN_EXECUTION`.
Штатный модельный допуск отслеживается отдельно. [Паспорт G02](groups/G02_WORK.md).

**S20/S21 · ADR-185.** DOC-015 §14 → проверка фактически собранного native
Temporal → подтверждённые исходные и альтернативные locks, проверка Go
инвентаря в Trivy и блокировка исправляемых HIGH/CRITICAL.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-184.** ADR-129 §5.4 и Spec §8 → проверка существующей
истории → реальные stock/native/stock на временном PostgreSQL, тот же
namespace, хеши и replay. DOC-086 v0.5 → привязка Proposal к снимку и
текущий допущенный текст → защищённая сборка Manager с негативной проверкой
постороннего контента. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-183/182.** DOC-015 и ADR-129 → изолированные Temporal, Platform,
Backend delivery, Dispatcher и оператор namespace → protected Compose
acceptance. DOC-001/DOC-004 §8 → манифест допустимых интервалов, сводки и
обязательная доставка → персональная RLS-проекция 0055 и PG evidence.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-181/182.** ADR-129 и DOC-015 → standalone mTLS Temporal
на PostgreSQL с отдельной проверкой назначения и активности leaf → Compose
transport/restart smoke. DOC-001 и DOC-004 §8 → персональный канал Workspace
и частота сводок → существующие unit checks планировщика, серверная доставка
открыта. DOC-086 v0.4 → exclusion неаттестованного текста → PostgreSQL test
со штатным ar2 verifier и журналом неклассифицированных ответов.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · ADR-175.** DOC-002 §7 требует привязки решения Manager к
прочитанному состоянию Epic. DOC-086 v0.5 и миграция 0052 связывают
Proposal, SHA-256 версии и неизменяемый снимок точного Run. Проверки
охватывают PostgreSQL, ar2 TLS, повтор выдачи и Temporal replay.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-174/175.** DOC-061 §§9, 18 и DOC-018/DOC-023
→ человеческое подтверждение конкретного Start replay, MFA, проверка
версии и атомарный audit. DOC-002 §7 → снимок допущенных метаданных
назначенного Epic и отдельная версия снимка. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-171–173.** DOC-055 §§2.4–2.5 → подтверждённая отмена до ACK.
DOC-001, DOC-004 §8 и DOC-075 §9 → проверенная группировка разрешённых
событий с отдельным путём для обязательных. DOC-002 §7 → воспроизводимая
версия состояния Epic внутри Backend. Канал уведомлений и использование
версии Manager остаются открытыми. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-168–170.** DOC-055 §§2.4–2.6, DOC-064 TX-09, DOC-068 и
ADR-129 → mTLS exact cancellation, проверка initial Run в native frontend,
взаимное упорядочивание early cancel и Start под блокировкой назначения.
До привязки возможного Run сохраняется `ACCEPTED`. После binding отмена
использует подтверждённый scheduling и существующую state machine.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · ADR-166/167.** DOC-002 §§4–6 и DOC-018 §8 → точное решение
человека, запрет решения автором, актуальный Policy и отдельный Plan approval.
DOC-061 и ADR-129 → claim/quarantine по routing marker, проверка раздельных
lease и повтор Start. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · 2026-11-21.** DOC-002, состояние Epic Manager → ADR-165 →
PostgreSQL rebuild, отдельный lineage intake и Proposal, изоляция RLS.
DOC-006 §§3.2, 5.2–5.3 и DOC-002 §6 → черновик PlanVersion, явная
предпосылка версии, отдельно выбранный набор для approval и Task issuance.
[S20](increments/S20_project_epic_intake_manager_REPORT.md),
[S21](increments/S21_plan_task_orchestration_REPORT.md).

**S20/S21.** ADR-129 §§2.2–2.3 и DOC-064 TX-09 → ADR-164. Native fixture
принудительно разделил историю Workflow Task, потребовал тот же receipt
после продолжения и подтвердил failure/replay. Go-тесты закрывают
неполную историю и лимиты сборки. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20, 2026-11-20.** ADR-129 §6 и DOC-064 TX-09 → ADR-162/163 → native
`START_TO_CLOSE` после ACK. Проверены связанная Activity, терминальный
Workflow, отсутствие повторного вызова модели, durable audit и replay.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21, 2026-11-20.** ADR-129 §§2.2–2.3 и G-107 → ADR-163. Защищённый
failure reply использует exact task issuance и отдельный receipt из History.
Реальный native Plan дал `FAILED` после отказа Activity и одно атомарное
доменное исправление после ACK. Сохранённая история прошла replay.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · 2026-11-20.** DOC-064 TX-09 и Process Design v1.9 §27.3 → ADR-162.
Exact observation после ACK → revalidation/lock → подтверждённый доменный
эффект или запись о неопределённости. PostgreSQL покрывает повтор, отзыв,
scope, race с отменой и записью задач, requeue, атомарный аудит/Outbox.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · 2026-11-20.** ADR-129 и G-107 → ADR-160 → статус точного
активного Run до и после ACK. Authority проверяет tenant join, exact run,
связанный workflow type, отзыв, состояние и namespace. Доступ к эффекту
остаётся на доменной границе. ADR-161 связывает выдачу текста v0.4 с
доказанным происхождением и текущим Policy/ACL. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20/S21 · 2026-11-20.** S20 §5 и Process Design v1.9 §§4–6 → ADR-159.
Manager Proposal и PlanVersion используют общую проверку human authority и
точного хэша. При включённом SoD репозиторий Proposal отклоняет решение
автора обращения. Plan HTTP получает текущую Policy точной версии.
Продуктовый producer PlanVersion и команда решения Proposal открыты.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** DOC-086 v0.4 и NCP-14 → подписанный private ar2 read
с exact assignment/Run, audit и `no-store`. Проверены отказ при повторном
использовании подписи на другой версии и fail-closed пустая история.
Выдача сохранённых записей по текущим ACL и классификации остаётся открытой.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S21 · 2026-11-20.** Process Design v1.9 §6 и ADR-147 → ADR-158.
Backend consumer готовит execution только по зафиксированному и текущему
утверждению. Транзакция связана с исходным событием. PostgreSQL проверяет
tenant, повтор, отмену обработки и откат при недоступном аудите.
[Отчёт S21](increments/S21_plan_task_orchestration_REPORT.md).

**S20 · 2026-11-20.** ADR-129 §§5–6 и Event Model §9.1 → ADR-157.
Сетевой тест подтвердил автоматическую повторную доставку связанного Start,
сохранение Run и однократный доменный результат при потере отметки Outbox.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** ADR-129 §§3, 6 и DOC-068 → ADR-156. Связанный Manager Run
прошёл через проверенный TLS native Temporal → private ar2. Подтверждены
допуск Start, exact Run, task receipts и TLS-сессии Temporal/Platform в PostgreSQL.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** ADR-129 §6 → ADR-155. Синтетический Manager Run
проверен через logical restore PostgreSQL и перезапуск native Temporal.
History совпадает по SHA-256 с исходным ответом RPC. Visibility,
namespace-scoped History и internode gRPC mTLS проверены в обеих фазах.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** ADR-129 и DOC-064 TX-09 → ADR-154. Локальный тест
подтверждает history/visibility на PostgreSQL, exact Run и завершающую
сверку до ACK. Native History/Matching требуют сертификат отдельной internode CA.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** ADR-129 → ADR-153. Native PoC теперь собирается на
закреплённых Temporal и Go для Linux. Изолированные тесты подтверждают
mTLS и ограничения запуска. Целевой runtime требует своей приёмки.
[Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** DOC-064 TX-09 → ADR-152. Backend планирует постраничную
сверку Manager Run до ACK по явным проектам. Тесты покрывают циклы курсоров,
повтор, остановку, mTLS и атомарный переход. [Отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** DOC-064 TX-09 и ADR-129 → ADR-151. В изолированной
сборке native Temporal наблюдатель получает Describe только для актуальной
привязки Manager Run до ACK. PostgreSQL, mTLS и отказ при 503 подтверждены.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-20.** DOC-055 §2.5 / DOC-064 TX-09 → ADR-149/150. Постраничная
сверка активных Run до ACK ограничена одним проектом и allowlist. Тесты
PostgreSQL и изолированного Temporal подтверждают выборку, переход и безопасный
повтор. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

**S20 · 2026-11-19.** DOC-002 §§4–5 → DOC-086 + правила Manager reasoning
для открытых вопросов, подтверждённых ответов и UNKNOWN. Проверен
детерминированный ввод evidence, действует существующая граница human decision.
DOC-055 §2.5 / DOC-064 TX-09 → ADR-149, корректировка сбоя exact Run до ACK
проверена в изолированном Temporal и PostgreSQL. Остальные сценарии G-107
и целевой runtime в работе.

**S21 / PROC-MVP, UX-PLAN.** Process v1.9 §6 → неизменяемый PlanVersion,
dependency-closed approval и атомарный PlanItem → Task mapping. PostgreSQL
покрывает exact approval, цикл/недостижимость покрыты graph tests. Real Temporal
dev server подтвердил replay и отмену через тестовые порты. Срез IN_PROGRESS.
[Отчёт](increments/S21_plan_task_orchestration_REPORT.md)

## SLICE-01 / ADR-115 и ADR-142 — 2026-11-18

| Основание | Реализация/проверка | Evidence |
|---|---|---|
| ADR-115: документ → LLMGatewayPort → WorkerResult → owner view | scripts/slice01/producer.py, requirements.py; строгие S14/quote/type checks | SLICE-01_RESULT.json, live evidenceV3 |
| DOC-007 v1.1 WORKING | Две точки validation, exact IDs/sourceVersion/checksum/строки, без автоматического исправления | test_slice01_requirements.py; 84 targeted unit, реальный V3 |
| DOC-076 v1.1 §3.1/7, IAM/Auth | Existing guarded gateway/admission/owner services; личный exact identity generation1–3 | PG slice tests, native tests, actual audited approvals |
| Утверждённый owner budget10USD | Один ledger, append versions, reserve/ARM/claim, known/UNKNOWN fail-closed | test_slice01_ledger.py83; 6knowncalls/0.0032058USD |
| Secrets/observability boundaries | Prewrite bounded secret screening, private quarantine, machine diagnostics | producer/capture negative tests; logs без source/results |
| TEST_DATA_SOURCES TD-06 | MIT RealWorld immutablecommit, text/checksum не изменялись | fixtures/slice01/source.json, V3line7 |

Статус VERIFIED, local pre-pr/exact Linux CI PASS; PR34 merged. Это development experiment;
не WorkerRun/ReadinessGate и не подтверждение semantic completeness/requirement approval.
[Отчёт](increments/SLICE-01_requirements_experiment_REPORT.md). История ниже.

**G156 / ADR141, 2026-11-18:** DOC076 v1.1 §3.1/7 → explicit governed Flash
observed composition + durable begin/finalize + bounded SSE + final authorization;
reverse identity/ref/terminal inconsistency blocks result/next call. PG10PASS и
unit50PASS. IAM v1.5 §7–8 / Auth v1.1 §5–6 / OD01/21 → owner-only offline full
profile/Bifrost human command, exact hashes/session/MFA/Policy, single-APPROVED,
atomic lifecycle/audit/replay. PG21PASS (включая real CLI authentication,
policy-wait revoke и audit-wait expiry rollback), pure32PASS. Два independent
APPROVE/open0. [Отчёт](increments/G02_identity_admission_operator_REPORT.md).
Actual human acceptance/OD21/SLICE readiness этими synthetic tests не повышены.

**G156 / ADR140,2026-11-18:** DOC076§3.1/7 + IAM§8/Auth§5–6/DOC068§1.13 →
explicit authenticated identity acceptance/block, immutable generation+globalaudit,
EXECUTE-only operator/empty exact login binding, finalsnapshot/Policy →61newPGcases,
306jointPASS; independent database/general/security APPROVE. Candidate launch
reuse guarded contexts →22purecases/два APPROVE; actual TLS/live остаются отдельным
evidence. [Отчёт](increments/G02_identity_admission_operator_REPORT.md).
Identity acceptance не profile activation; fullG156/SLICE/G02 readiness не повышены.

**G156 / ADR139,2026-11-18:** DOC076§3.1/7 exact identity evidence + IAM§8
exact human/version/hash + Auth§5/6 live session/MFA → OwnerReviewService,
review_evidence, shared ADR138 fence →9newunit/42newPG,187jointPGPASS и два
independent APPROVE. [Отчёт](increments/G02_owner_review_binding_REPORT.md).
Покрытие ограничено подготовкой сравнения; human approval/lifecycle executor/
observed gateway/live/SLICE остаются OPEN, readiness продукта не повышается.

**G156 / ADR138, 2026-11-18:** DOC076§3.1/7 revoke/result refusal + DOC068/072
короткие транзакции/least privilege →0025 lifecycle trigger + admission transaction
fence/readiness →36new PG cases и111joint regressionPASS; fast1419/contract22PASS,
два independent APPROVE. [Отчёт](increments/G02_admission_lifecycle_fence_REPORT.md).
Human approval/product dispatch/live evidence не покрыты; G156 OPEN.

**G156 / ADR135,2026-11-18:** DOC076§3.1/7 raw observed identity → narrow SDK observer everyframeincl suppressed, posthook/converter/union integrity, serializer presence/zeroUsage →Go normal/race11parents+134subPASS,vet0,два independent APPROVE. Source/build provenance source-reviewed и fresh acquisition PASS; actual patched image/full synthetic native pipeline подтверждён32cases(24patched+8official),0failed/skipped,27deselected; real provider NOT VERIFIED. Live/profile/SLICE functional coverage не повышается. [Отчёт](increments/G02_bifrost_candidate_patch_REPORT.md).

**G156 / ADR134, 2026-11-18:** DOC076 budget/fail-closed/observed identity → exact synthetic body codec + privateTLS onceclaim/settlement + profileless native probe + bounded reserve/INTENT/probe/accounting runner. Fast1281passed, runner43passed с14realPG; realTLS/PG18passed отдельно. Actual pinned Bifrost/fake upstream8passed включает negative terminal fingerprint loss: SSE readiness не достигнута. Product wiring/owner lifecycle/host freshness/live approval/SLICE не покрыты, functional coverage не повышается до VERIFIED. [Отчёт](increments/G02_candidate_egress_preparation_REPORT.md), [review](reviews/G02_CANDIDATE_EGRESS_REVIEWS.md).

**G156 / ADR133,2026-11-17:** DOC076 budget/fail-closed + approved technical10USD envelope →0024/TechnicalPaidLedger →PG40cases/process+logical restore,fast957,actual drift/upgrades6 и два independent APPROVE. Ledger локально TESTED; это уточняет исторические ниже «ledger отсутствует». Нет trusted host/tariff freshness/privateTLS sole-egress/candidate runner/key/live human acceptance/SLICE. Product functional coverage не повышается; G156 OPEN/IMPLEMENTATION NOT VERIFIED, G02 NOT_STARTED. [Отчёт](increments/G02_flash_paid_ledger_REPORT.md).

**G156 / ADR132, checkpoint0020–0022:** DOC076§3.1/7 + DOC068/072 persistence → admission generations/control/call receipts/audit и guard → реальные PG32cases, process-loss и logical restore. Покрыты sticky block, profile-wide pending при audit failure/новой generation, exact evidence replay, role/RLS/immutable history и owner unblock только новой generation. Independent reviews APPROVE/open0; actual owner lifecycle coordination/authorization, candidate ledger/transport/live approval этим checkpoint не покрыты. Последующий0023 honest observed mode/readonly reference покрыт16new cases в PG56run +oldprofile/grants/guard cases; root actual drift/upgrades7passed,fast957passed,два independent APPROVE. Full backend1901passed/3legacy failures; affected+upgrade/drift11passed после точечных исправлений. [Отчёт](increments/G02_model_admission_persistence_REPORT.md).

**ADR131, делегирование 2026-11-17:** DOC076§3.1 обязательный состав metadata → required fingerprint VALUE для expectation в schema0.2/parser/direct DTO → tests121cases (TDDRED5). Candidate absence/null сохраняются, value missing/changed против valid expectation отказывается; no expectation/selfapproval/old0.1 tests сохранены. Выбор состава CLOSED, actualvalues/profile не утверждены. Durable G156/concurrency/restart/live evidence по-прежнему не покрыты этим изменением.

**G02/G156, 2026-11-17:** DOC076 v1.1 §3.1/7 (разделение controlled versions/provider facts, missing/unexpected identity, no autoapproval/fallback) → ADR130 → новый чистый `llm/observed_identity.py` и `tests/unit/test_llm_observed_identity.py`. Покрывается только parsing/exact comparison proposal; durable block/concurrency/restart/reapproval/audit, реальный provider и human acceptance ещё не покрыты этим срезом. G156 OPEN; S17/S20/S21 NOT_STARTED. [Отчёт](increments/G02_flash_admission_preparation_REPORT.md), [план](groups/G02_FLASH_ADMISSION.md).

**NCP-16, решение владельца 2026-11-17: ACCEPTED вариант B только для DeepSeek Flash первого среза.** Нормативная развилка закрыта; DOC-075/076/078 v1.1 и manifest v1.3 фиксируют исключение. Управляемые версии AI RES неизменяемы; наблюдаемая provider identity отделена, drift блокирует результат и дальнейшие вызовы затронутого профиля до повторной человеческой приёмки. Скрытый drift/возврат прежней модели не гарантируются. Это документационное изменение: identity/admission/drift runtime NOT IMPLEMENTED/NOT VERIFIED, профиль/Bifrost не утверждены, платные вызовы не разрешены. G-156 сохраняет технические условия допуска; SLICE-01 и G02 не разблокированы автоматически. Доступ к кабинету DeepSeek есть, владелец может создать ключ в любой момент; значение ключа не получено/не подключено. Последующим прямым решением владельца установлен общий потолок 10 USD на технический прогон допуска Flash/Bifrost, включая retries/ошибки с возможным списанием. Это не целевой расход и не лимит на каждый запуск; SLICE-01 автоматически не включён. До вызовов подготовить минимальный план с актуальными тарифами/верхней оценкой и контролем остатка; ключ ещё не подключён. [ADR-128](decisions/ADR-128-flash-observed-identity-exception.md).

Требования нормативных документов → этапы реализации → статус. Индекс сгенерирован из canonical документов Registry v4.1 (DOC-003, -009, -017, -020, -023, -025, -031, -032, -033, -039, -068, -072); 764 уникальных ID. Сопоставление выполнено на уровне семейств (G-14): при старте этапа исполнитель уточняет конкретные ID, указывает тесты и меняет статус (NOT_STARTED → IMPLEMENTED → TESTED → VERIFIED). TX-01…TX-09 (DOC-064 §8) — S05, S09, S12.

## 1. Семейства → этапы

| Семейство | Кол-во | Этапы |
|---|---|---|
| API-MVP | 36 | S01, S02, S08, S09, S12 |
| AUTH-MVP | 11 | S07 |
| AUTH | 13 | S07; S37 |
| SEC-MVP | 15 | S07; S37 |
| SEC | 32 | S02–S37 (по области); S37 верификация |
| DATA-MVP | 24 | S05, S06 |
| INF-MVP | 41 | S03; S11; S13; S32 |
| INT-MVP | 25 | S29 |
| PROC-MVP | 35 | S12, S20–S32 |
| RULE-MVP | 14 | S18 |
| DEP-MVP | 14 | S23, S30 |
| WS-MVP | 22 | S35 |
| UX-START | 12 | S20, S35 |
| UX-MVP | 15 | S35, S36 |
| UX-PLAN | 19 | S21, S36 |
| UX-RESULT | 25 | S25, S36 |
| UX-REQ | 35 | S26, S36 |
| UX-DUR | 32 | S26, S36 |
| UX-SRC | 28 | S27, S36 |
| UX-TRC | 36 | S30, S36 |
| UX-ART | 42 | S31, S36 |
| PERSIST | 24 | S04, S05 |
| DBM | 17 | S04, S05, S32 |
| PERF | 26 | S38 |
| REL | 28 | S32, S38 |
| LT | 12 | S38 |
| OBS-MON | 29 | S13 |
| OBS-SEC | 11 | S13 |
| OBS-ALR | 7 | S13 |
| CI | 45 | S34 (MVP A0–A2); остальное post-MVP |
| THR | 20 | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) |
| LC-DEC | 19 | S26 |

## 2. Индекс требований

Dev-time управляемые dependency updates (DOC-015 v1.7 §12–14) → DEP-01 / ADR-113/121 → `renovate.json`, `make renovate-check`, `infra/tests/renovate/check.mjs` (strict config + 10 behavioral checks, 18 custom deps), shell/workflow registry digest scan. Evidence и отдельные статусы config/App — [отчёт DEP-01](increments/DEP-01_renovate_dependency_updates_REPORT.md). Настройка не доказывает устранение существующих vulnerabilities (G-24) или production/release acceptance.

Dev-time гарантия модульных границ (Spec §3, Domain Model v1.9 §3 и application service interfaces/domain events) → ARCH-01 / ADR-114/120 → `backend/pyproject.toml` (layers + independence), `backend/tests/architecture/test_domain_import_rules.py` (10 behavioral tests), существующий `test_project_contracts_are_kept`. Evidence/статус — [отчёт ARCH-01](increments/ARCH-01_domain_import_contracts_REPORT.md). Эта проверка статических импортов не повышает runtime-статусы требований об ACL, SQL/Worker isolation и event semantics ниже.

| ID | Документ | Требование (кратко) | Приоритет/scope | Этапы | Статус |
|---|---|---|---|---|---|
| API-MVP-001 | DOC-009 | Contract-first и CI validation | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-002 | DOC-009 | Разделение API planes | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-003 | DOC-009 | REST public API v1 | MVP | S01, S02, S08, S09, S12 | PARTIAL (S08: 12 GET реализованы и проверены schemathesis; записи — S09) |
| API-MVP-004 | DOC-009 | OpenAPI baseline | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-005 | DOC-009 | JSON Schema 2020-12 | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-006 | DOC-009 | RFC 9457 errors | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-007 | DOC-009 | Cursor pagination | MVP | S01, S02, S08, S09, S12 | PARTIAL (S08: keyset-курсоры на всех списках, ADR-074; нет offset) |
| API-MVP-008 | DOC-009 | ETag/If-Match | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-009 | DOC-009 | Idempotency-Key | MVP | S01, S02, S08, S09, S12 | PARTIAL (S09/S12: write-команды, включая cancel и completeUpload; TESTED локально) |
| API-MVP-010 | DOC-009 | Async Operation resource | MVP | S01, S02, S08, S09, S12 | PARTIAL (S12 TESTED локально: getOperation, cancel 202, completeUpload 202 + Location; Linux CI ожидается) |
| API-MVP-011 | DOC-009 | SSE events | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-012 | DOC-009 | Lifecycle transition validation | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-013 | DOC-009 | Local Authentication + pluggable IdentityProvider; OIDC Code+PKCE adapter is future extension | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-014 | DOC-009 | Service identities | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-015 | DOC-009 | Object-level ACL | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-016 | DOC-009 | Policy fail-closed | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-017 | DOC-009 | Scoped Worker grants | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-018 | DOC-009 | Safe MinIO file transfer | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-019 | DOC-009 | WorkerRunEnvelope | MVP | S01, S02, S08, S09, S12 | PARTIAL (S14 TESTED локально: Envelope проверяется в ENQUEUE и PRE_EXECUTION, unknown major/лишние поля/секреты отклоняются; DOC-007 WORKING, ADR-101; формирование Envelope и загрузка схемы процессами — S23, G-135) |
| API-MVP-020 | DOC-009 | WorkerResult | MVP | S01, S02, S08, S09, S12 | PARTIAL (S14 TESTED локально: Result проверяется в RESULT_RECEIPT и DOWNSTREAM, evidence обязателен для FACT/SOURCE_ASSERTION/CONCLUSION (WORKING, G-134); неизменяемое сохранение через `store_worker_result`, ADR-103) |
| API-MVP-021 | DOC-009 | Distinct acceptance states | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-022 | DOC-009 | No direct Worker DB writes | MVP | S01, S02, S08, S09, S12 | PARTIAL (S14: запись результата только через сервис с проверкой контракта и принадлежности; Runtime без DB credentials и import-linter из S11; прямой вызов репозитория внутри backend остаётся, G-142; негативные тесты Worker→SQL — S23/S37) |
| API-MVP-023 | DOC-009 | Controlled Worker handoff | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-024 | DOC-009 | Temporal contracts | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-025 | DOC-009 | Temporal compatibility | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-026 | DOC-009 | LangGraph contract | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-027 | DOC-009 | LLM Gateway Adapter | MVP | S01, S02, S08, S09, S12 | PARTIAL (S15 port/registry; технический S16 DONE по owner decision ADR-123: HTTP/SSE transport+relay/isolated Bifrost TESTED local+Linux153e3bb,19checks, PR #28 MERGED091b976; real provider/pinning/approval NOT VERIFIED/BLOCKED G-156/NCP-16. Functional coverage не повышено по административному DONE; [отчёт](increments/S16_bifrost_poc_provider_profile_REPORT.md)) |
| API-MVP-028 | DOC-009 | CloudEvents envelope | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-029 | DOC-009 | Transactional Outbox | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-030 | DOC-009 | Event ordering/replay | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-031 | DOC-009 | AsyncAPI catalogue | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-032 | DOC-009 | Correlation propagation | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-033 | DOC-009 | Connector contract | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-034 | DOC-009 | Contract compatibility | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-035 | DOC-009 | Contract test suite | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| API-MVP-036 | DOC-009 | Claude Code implementation discipline | MVP | S01, S02, S08, S09, S12 | NOT_STARTED |
| AUTH-001 | DOC-020 | Local Authentication работает без внешнего IdP | MUST / MVP | S07; S37 | TESTED (S07: локальные аккаунты, PostgreSQL 16) |
| AUTH-002 | DOC-020 | Authentication Provider отделён интерфейсом | MUST / MVP | S07; S37 | PARTIAL (S07: AuthService не вынесен за порт IdentityProvider; ServiceIdentityPort есть; OIDC-адаптер — post-MVP) |
| AUTH-003 | DOC-020 | Пароли хранятся как Argon2id hashes | MUST / MVP | S07; S37 | TESTED (S07: Argon2id, соль, rehash; параметры WORKING — G-75) |
| AUTH-004 | DOC-020 | Bootstrap admin без default credentials, одноразовый bootstrap secret | MUST / MVP | S07; S37 | TESTED (S07: одноразовый bootstrap, секрет из файла, атомарный claim) |
| AUTH-005 | DOC-020 | Защита login от brute force и account enumeration | MUST / MVP | S07; S37 | TESTED (S07: единый 401, decoy-хеш, progressive delay; throttle process-local — G-76) |
| AUTH-006 | DOC-020 | MFA обязательна для привилегированных ролей | MUST / MVP | S07; S37 | PARTIAL (S07: Policy требует MFA для привилегированных действий iam.*; TOTP+recovery протестированы; обязательность MFA для будущих действий — по мере их появления) |
| AUTH-007 | DOC-020 | Opaque server-side browser sessions и CSRF protection | MUST / MVP | S07; S37 | TESTED (S07: opaque sessions, cookie-атрибуты, CSRF, Origin, CORS deny; HTTP + live stack) |
| AUTH-008 | DOC-020 | Logout/reset/disable/revocation отзывают sessions | MUST / MVP | S07; S37 | TESTED (S07: logout, смена пароля, disable, revoke membership, MFA reset) |
| AUTH-009 | DOC-020 | OIDC Authorization Code + PKCE S256 | SHOULD / Future | S07; S37 | NOT_STARTED |
| AUTH-010 | DOC-020 | OIDC identity mapping `(issuer, subject)` | SHOULD / Future | S07; S37 | NOT_STARTED |
| AUTH-011 | DOC-020 | OIDC claims не назначают AI RES permissions автоматически | MUST / Future | S07; S37 | NOT_STARTED |
| AUTH-012 | DOC-020 | Human, service и Worker Run identities разделены | MUST / MVP | S07; S37 | PARTIAL (S07: сервис-токены Ed25519 и разделение с сессиями протестированы; Worker Run grants — S23) |
| AUTH-013 | DOC-020 | Authentication security events аудируются без секретов | MUST / MVP | S07; S37 | TESTED (S07: аудит login/logout/пароль/MFA/bootstrap/политика; golden-тест без секретов) |
| AUTH-MVP-001 | DOC-009 | Local user accounts; no mandatory external IdP | MUST | S07 | TESTED (S07) |
| AUTH-MVP-002 | DOC-009 | Replaceable IdentityProvider abstraction | MUST | S07 | PARTIAL (S07: см. AUTH-002) |
| AUTH-MVP-003 | DOC-009 | Argon2id password hashing and secure bootstrap | MUST | S07 | TESTED (S07) |
| AUTH-MVP-004 | DOC-009 | Login rate limiting, progressive delay, anti-enumeration | MUST | S07 | TESTED (S07) |
| AUTH-MVP-005 | DOC-009 | TOTP MFA for privileged roles | MUST | S07 | PARTIAL (S07: см. AUTH-006) |
| AUTH-MVP-006 | DOC-009 | Opaque server-side sessions, secure cookies, CSRF | MUST | S07 | TESTED (S07) |
| AUTH-MVP-007 | DOC-009 | Session revocation on logout/reset/disable/role change | MUST | S07 | TESTED (S07) |
| AUTH-MVP-008 | DOC-009 | Human/service/Worker Run identity separation | MUST | S07 | PARTIAL (S07: см. AUTH-012) |
| AUTH-MVP-009 | DOC-009 | Authentication audit events without secrets | MUST | S07 | TESTED (S07) |
| AUTH-MVP-010 | DOC-009 | OIDC Authorization Code + PKCE S256 adapter | FUTURE | S07 | DEFERRED (post-MVP) |
| AUTH-MVP-011 | DOC-009 | OIDC mapping by issuer + subject; no automatic role grants | FUTURE | S07 | DEFERRED (post-MVP) |
| CI-001 | DOC-039 | Evidence-backed proposal | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-002 | DOC-039 | Immutable proposal versions | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-003 | DOC-039 | Signal provenance | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-004 | DOC-039 | Data minimization | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-005 | DOC-039 | No default training | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-006 | DOC-039 | Sanitized evaluation data | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-007 | DOC-039 | Separation of knowledge and behavior | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-008 | DOC-039 | No self-approval | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-009 | DOC-039 | Versioned evaluation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-010 | DOC-039 | Regression evaluation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-011 | DOC-039 | Independent review | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-012 | DOC-039 | Guardrail veto | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-013 | DOC-039 | Approval matrix | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-014 | DOC-039 | Controlled lifecycle | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-015 | DOC-039 | Release version pinning | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-016 | DOC-039 | Shadow mode isolation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-017 | DOC-039 | Canary and staged release | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-018 | DOC-039 | Post-release measurement | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-019 | DOC-039 | Rollback decision | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-020 | DOC-039 | Rollback limitations | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-021 | DOC-039 | Capability-scoped autonomy | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-022 | DOC-039 | Explicit autonomy grant | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-023 | DOC-039 | Policy enforcement per action | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-024 | DOC-039 | No inherited expansion | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-025 | DOC-039 | No self-escalation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-026 | DOC-039 | Reserved human decisions | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-027 | DOC-039 | Autonomy promotion evidence | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-028 | DOC-039 | No single-score promotion | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-029 | DOC-039 | Auditability | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-030 | DOC-039 | Tenant/project isolation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-031 | DOC-039 | Glossary governance | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-032 | DOC-039 | Glossary validation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-033 | DOC-039 | Evaluation integrity | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-034 | DOC-039 | Improvement workflow durability | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-035 | DOC-039 | Human-readable rationale | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-036 | DOC-039 | Insufficient evidence | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-037 | DOC-039 | Monitoring after promotion | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-038 | DOC-039 | Emergency disable | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-039 | DOC-039 | Improvement outcome segmentation | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-040 | DOC-039 | Learning does not grant permission | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-041 | DOC-039 | Glossary referential integrity | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-042 | DOC-039 | Documentation release binding | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-043 | DOC-039 | Documentation evidence | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-044 | DOC-039 | Documentation change impact | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| CI-045 | DOC-039 | Accessibility and localization review | — | S34 (MVP A0–A2); остальное post-MVP | NOT_STARTED |
| DATA-MVP-001 | DOC-009 | Модульный Backend и единая доменная БД PostgreSQL | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-002 | DOC-009 | Организационная и проектная модель | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-003 | DOC-009 | Независимость Task и Requirement | MVP | S05, S06 | IMPLEMENTED (S06: БД-инварианты и тесты; HTTP-слой — S09) |
| DATA-MVP-004 | DOC-009 | Версионирование требований | MVP | S05, S06 | IMPLEMENTED (S06: БД-инварианты и тесты; HTTP-слой — S09) |
| DATA-MVP-005 | DOC-009 | Версионирование источников и provenance | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-006 | DOC-009 | Типизированные Decision/Assumption/Risk/Issue/Unknown/Hypothesis/Conflict | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-007 | DOC-009 | Версионируемый Plan | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-008 | DOC-009 | Единый Artifact Registry с версиями | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-009 | DOC-009 | Точное версионирование Approval и Baseline | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-010 | DOC-009 | Разделение Worker Definition, Runtime и Run | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-011 | DOC-009 | Неизменяемая версия Context Package | MVP | S05, S06, S19 | VERIFIED (S19 explicit-ref slice: local/Linux/post-merge PASS; full retrieval/context S28) |
| DATA-MVP-012 | DOC-009 | Типизированная Traceability | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-013 | DOC-009 | Разделение видов зависимостей | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-014 | DOC-009 | Transactional Outbox | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-015 | DOC-009 | Доменный аудит | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-016 | DOC-009 | UUID и бизнес-идентификаторы | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-017 | DOC-009 | Реляционная целостность | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-018 | DOC-009 | Управляемое удаление и архивирование | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-019 | DOC-009 | ACL для всех способов доступа | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-020 | DOC-009 | Независимые миграции | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-021 | DOC-009 | Восстановление и reconciliation | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-022 | DOC-009 | Проверка циклов TaskDependency | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-023 | DOC-009 | Контролируемое применение JSONB | MVP | S05, S06 | NOT_STARTED |
| DATA-MVP-024 | DOC-009 | Контроль внешних идентификаторов | MVP | S05, S06 | NOT_STARTED |
| DBM-001 | DOC-068 | Все domain migrations управляются Alembic | Fresh DB upgrade и upgrade f | S04, S05, S32 | PARTIAL (S04: upgrade from empty; previous — S05) |
| DBM-002 | DOC-068 | Temporal/LangGraph schemas не управляются Alembic AI RES | Migration allowlist test | S04, S05, S32 | TESTED (S04: allowlist, autogenerate не видит langgraph/temporal) |
| DBM-003 | DOC-068 | Migration scripts immutable, reviewed, named constraints | CI lint + code review | S04, S05, S32 | PARTIAL (S04: naming convention, single head, review; CI lint ревизий — S05) |
| DBM-004 | DOC-068 | Несовместимые изменения проходят expand/backfill/validate/contract | Migration plan и compatibili | S04, S05, S32 | NOT_STARTED |
| DBM-005 | DOC-068 | Backfill resumable и bounded | Повторный запуск, interrupti | S04, S05, S32 | NOT_STARTED |
| DBM-006 | DOC-068 | Runtime identities не имеют DDL/owner/BYPASSRLS | `pg_roles`, `has_table_privi | S04, S05, S32 | TESTED (S04) |
| DBM-007 | DOC-068 | Manager/Worker Runtime не имеют DB credentials | Deployment secret inventory  | S04, S05, S32 | PARTIAL (S04: нет DB credentials/секретов у api и прочих; Manager/Worker не существуют) |
| DBM-008 | DOC-068 | RLS FORCE + default-deny на tenant tables | Tests под runtime login role | S04, S05, S32 | PARTIAL (S04: probe-таблица ENABLE+FORCE, под ролью ai_res_api; доменные — S05) |
| DBM-009 | DOC-068 | Tenant context transaction-local | Pool reuse test: tenant A th | S04, S05, S32 | TESTED (S04: pool reuse; доменные — S05) |
| DBM-010 | DOC-068 | Отсутствующий context возвращает 0 rows/denies writes | Negative tests | S04, S05, S32 | PARTIAL (S04: probe-таблица; доменные — S05) |
| DBM-011 | DOC-068 | Policy Engine остаётся authoritative для ACL | BOLA/IDOR/search/RAG/export  | S04, S05, S32 | NOT_STARTED |
| DBM-012 | DOC-068 | `public` CREATE отозван; search_path безопасен | Privilege/search_path audit | S04, S05, S32 | TESTED (S04: PUBLIC CREATE отозван, search_path pg_catalog, audit gate) |
| DBM-013 | DOC-068 | DB credentials externalized and rotatable | Rotation drill | S04, S05, S32 | NOT_STARTED |
| DBM-014 | DOC-068 | TLS/SCRAM/network restrictions enforced | pg_hba inspection + connecti | S04, S05, S32 | PARTIAL (S04: TLS/SCRAM/hba на живом стеке; Testcontainers без TLS) |
| DBM-015 | DOC-068 | Production migration имеет backup/PITR/restore evidence | Release gate | S04, S05, S32 | NOT_STARTED |
| DBM-016 | DOC-068 | Schema owner and migrator are separate from runtime | Role membership audit | S04, S05, S32 | TESTED (S04: owner/migrator/runtime разделены) |
| DBM-017 | DOC-068 | New tenant-scoped tables cannot omit RLS silently | CI RLS coverage check | S04, S05, S32 | TESTED (S04: RLS coverage default-fail + positive controls; таблиц пока нет) |
| DEP-MVP-01 | DOC-009 | Неизменяемость результатов | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-02 | DOC-009 | Provenance | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-03 | DOC-009 | Граф зависимостей | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-04 | DOC-009 | Раздельные статусы Обязательно | Freshness, verification и | S23, S30 | NOT_STARTED |
| DEP-MVP-05 | DOC-009 | Оценка влияния | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-06 | DOC-009 | Категории влияния | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-07 | DOC-009 | Критическая переоценка | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-08 | DOC-009 | Gate использования Обязательно | Readiness Gate не | S23, S30 | NOT_STARTED |
| DEP-MVP-09 | DOC-009 | Downstream impact | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-10 | DOC-009 | Неопределённость зависимостей | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-11 | DOC-009 | Snapshot активного Обязательно Run | Worker Run продолжает | S23, S30 | NOT_STARTED |
| DEP-MVP-12 | DOC-009 | Повторная проверка Обязательно | Новая проверка связана с | S23, S30 | NOT_STARTED |
| DEP-MVP-13 | DOC-009 | Аудит переходов | Обязательно | S23, S30 | NOT_STARTED |
| DEP-MVP-14 | DOC-009 | Замещение | Обязательно | S23, S30 | NOT_STARTED |
| INF-MVP-001 | DOC-009 | Развёртывать MVP локально через Docker Compose | MVP | S03; S11; S13; S32 | TESTED (S03) |
| INF-MVP-002 | DOC-009 | Разделить API, Manager Runtime и общий Worker Runtime | MVP | S03; S11; S13; S32 | IN_PROGRESS (S11 VERIFIED: процессы и очереди разделены, WorkerRun — S23) |
| INF-MVP-003 | DOC-009 | Использовать Temporal как durable Workflow Engine, LangGraph — для агентной логики | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-004 | DOC-009 | Разделить `ai_res_db` и `temporal_db` в одном PostgreSQL instance | MVP | S03; S11; S13; S32 | TESTED (S03; + temporal_visibility_db, G-39) |
| INF-MVP-005 | DOC-009 | Использовать PostgreSQL Checkpointer LangGraph с отделением от доменных таблиц | MVP | S03; S11; S13; S32 | PARTIAL (S03: schema+роль provisioned, TESTED; брокер — S23) |
| INF-MVP-006 | DOC-009 | Использовать MinIO для файловых объектов | MVP | S03; S11; S13; S32 | TESTED (S03) |
| INF-MVP-007 | DOC-009 | Сделать Redis необязательным | MVP | S03; S11; S13; S32 | TESTED (S03: Redis не включён) |
| INF-MVP-008 | DOC-009 | Реализовать PostgreSQL backup через pgBackRest + WAL Archiving | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-009 | DOC-009 | Резервировать MinIO objects отдельно | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-010 | DOC-009 | Поддержать целевые RPO ≤ 1 часа и RTO ≤ 4 часов | Цель MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-011 | DOC-009 | Изолировать внешние вызовы через LLM Gateway/Connector Platform | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-012 | DOC-009 | Использовать готовый LLM Gateway, не разрабатывать свой | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-013 | DOC-009 | Провести Bifrost PoC и security review до production-подобного использования | Gate | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-014 | DOC-009 | Поддержать внешний и локальный модельный provider через Gateway architecture | MVP architecture | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-015 | DOC-009 | Не передавать секреты в LLM context, logs, traces, Temporal History и Worker results | MVP | S03; S11; S13; S32 | PARTIAL (S03: инфраструктура; S15: охрана исходящих промптов — блок/редакция секретов, G-147; S11/S13 — Temporal/telemetry) |
| INF-MVP-016 | DOC-009 | Применять least privilege и scoped Worker permissions | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-017 | DOC-009 | Ограничить контейнеры и выполнение | MVP | S03; S11; S13; S32 | TESTED (S03) |
| INF-MVP-018 | DOC-009 | Инструментировать компоненты через OpenTelemetry | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-019 | DOC-009 | Развернуть Prometheus, Grafana, Loki, Tempo и Alertmanager | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-020 | DOC-009 | Хранить доменный Audit Log отдельно в PostgreSQL | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-021 | DOC-009 | Ограничить доступ и изменение Audit Log | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-022 | DOC-009 | Редактировать secrets и чувствительные данные перед telemetry export | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-023 | DOC-009 | Разделить retention для logs, traces, metrics, LLM traces и audit | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-024 | DOC-009 | Не блокировать выполнение при потере обычной telemetry | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-025 | DOC-009 | Обеспечить надёжную запись критических audit events | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-026 | DOC-009 | Управлять конфигурацией как кодом в Git | MVP | S03; S11; S13; S32 | PARTIAL (S03) |
| INF-MVP-027 | DOC-009 | Разделить конфигурацию инфраструктуры, окружения, приложения, Rules/Policy и secrets | MVP | S03; S11; S13; S32 | PARTIAL (S03) |
| INF-MVP-028 | DOC-009 | Валидировать конфигурацию до запуска | MVP | S03; S11; S13; S32 | PARTIAL (S03: policy-проверки Compose; typed settings — S02) |
| INF-MVP-029 | DOC-009 | Хранить секреты только зашифрованными в Git | MVP | S03; S11; S13; S32 | PARTIAL (S03: нет общих секретов; dev per-machine, ADR-045) |
| INF-MVP-030 | DOC-009 | Передавать runtime secrets через Compose secrets | MVP | S03; S11; S13; S32 | TESTED (S03) |
| INF-MVP-031 | DOC-009 | Фиксировать container images по digest | MVP | S03; S11; S13; S32 | TESTED (S03) |
| INF-MVP-032 | DOC-009 | Формировать Release Manifest | MVP | S03; S11; S13; S32 | PARTIAL (S03: формат+генератор) |
| INF-MVP-033 | DOC-009 | Использовать Renovate для предложений обновлений | MVP | S03; S11; S13; S32 | PARTIAL (DEP-01 DONE: config VERIFIED pinned Renovate + pre-pr/CI; hosted App evidence NOT VERIFIED, G-31) |
| INF-MVP-034 | DOC-009 | Проверять обновления до развёртывания | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-035 | DOC-009 | Разделять процедуры миграций | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-036 | DOC-009 | Поддержать безопасный rollback/forward-fix | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-037 | DOC-009 | Формировать SBOM для release images | MVP | S03; S11; S13; S32 | TESTED (S03: SBOM локально) |
| INF-MVP-038 | DOC-009 | Сканировать образы и зависимости | MVP | S03; S11; S13; S32 | TESTED (S03: own blocking, third-party report-only) |
| INF-MVP-039 | DOC-009 | Подписывать собственные release images | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INF-MVP-040 | DOC-009 | Вести Runbooks эксплуатации | MVP | S03; S11; S13; S32 | PARTIAL (S03: local-stack) |
| INF-MVP-041 | DOC-009 | Связывать Release Manifest с Recovery Manifest | MVP | S03; S11; S13; S32 | NOT_STARTED |
| INT-MVP-001 | DOC-009 | Система должна вести реестр подключений и версий адаптеров | MVP | S29 | NOT_STARTED |
| INT-MVP-002 | DOC-009 | Адаптеры должны реализовывать общий типизированный контракт | MVP | S29 | NOT_STARTED |
| INT-MVP-003 | DOC-009 | В MVP внешние интеграции должны быть read-only | MVP | S29 | NOT_STARTED |
| INT-MVP-004 | DOC-009 | Поддержать read-only подключение выбранных GitHub/GitLab repositories | MVP | S29 | NOT_STARTED |
| INT-MVP-005 | DOC-009 | Поддержать импорт OpenAPI/Swagger как контролируемого источника | MVP | S29 | NOT_STARTED |
| INT-MVP-006 | DOC-009 | Для каждого внешнего объекта хранить стабильный external ID и mapping | MVP | S29 | NOT_STARTED |
| INT-MVP-007 | DOC-009 | Проверять права на каждый connector operation и retrieval | MVP | S29 | NOT_STARTED |
| INT-MVP-008 | DOC-009 | Хранить credentials вне LLM-контекста и логов | MVP | S29 | NOT_STARTED |
| INT-MVP-009 | DOC-009 | Поддержать ручное обновление и ограниченный polling | MVP | S29 | NOT_STARTED |
| INT-MVP-010 | DOC-009 | Сохранять sync checkpoint и внешние version markers | MVP | S29 | NOT_STARTED |
| INT-MVP-011 | DOC-009 | Обеспечить идемпотентность повторных событий/запросов | MVP | S29 | NOT_STARTED |
| INT-MVP-012 | DOC-009 | Реализовать ограниченные retries/backoff и классификацию ошибок | MVP | S29 | NOT_STARTED |
| INT-MVP-013 | DOC-009 | Маркировать partial sync отдельно от success | MVP | S29 | NOT_STARTED |
| INT-MVP-014 | DOC-009 | Формировать Source Version/Change Set при изменении внешнего источника | MVP | S29 | NOT_STARTED |
| INT-MVP-015 | DOC-009 | Запускать Impact Assessment при содержательном изменении | MVP | S29 | NOT_STARTED |
| INT-MVP-016 | DOC-009 | Не менять Context Package активного Worker Run | MVP | S29 | NOT_STARTED |
| INT-MVP-017 | DOC-009 | Отображать статус подключения, свежесть и понятные ошибки | MVP | S29 | NOT_STARTED |
| INT-MVP-018 | DOC-009 | Вести аудит существенных операций интеграции | MVP | S29 | NOT_STARTED |
| INT-MVP-019 | DOC-009 | Поддержать отключение интеграции без молчаливого удаления истории | MVP | S29 | NOT_STARTED |
| INT-MVP-020 | DOC-009 | Фильтровать поиск и контекст по ACL/tenant/project | MVP | S29 | NOT_STARTED |
| INT-MVP-021 | DOC-009 | Сопоставлять неизвестные внешние статусы без догадки | MVP | S29 | NOT_STARTED |
| INT-MVP-022 | DOC-009 | Не использовать last-write-wins без явно утверждённой политики | MVP | S29 | NOT_STARTED |
| INT-MVP-023 | DOC-009 | Использовать webhook как сигнал, а не доверенный snapshot | MVP ограниченно | S29 | NOT_STARTED |
| INT-MVP-024 | DOC-009 | Выполнять reconciliation для обнаружения пропущенных событий | MVP ограниченно | S29 | NOT_STARTED |
| INT-MVP-025 | DOC-009 | Не выполнять внешние write/delete без отдельной политики и подтверждения | MVP | S29 | NOT_STARTED |
| LC-DEC-01 | DOC-003 | Использовать гибридный подход регистрации: автоматически создавать предварительные записи кандидатов и предост | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-02 | DOC-003 | Разделять исходное утверждение источника, кандидата, требование проекта и утверждённое требование. | Предлагается принять | S26 | NOT_STARTED |
| LC-DEC-03 | DOC-003 | Подтверждение корректности извлечения не означает бизнес-утверждения требования. | Предлагается принять | S26 | NOT_STARTED |
| LC-DEC-04 | DOC-003 | Поддерживать каталог типов требований, но не требовать от пользователя заранее предоставлять требования всех т | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-05 | DOC-003 | Использовать диалог с аналитиком и стейкхолдером как основной механизм постепенного выявления и уточнения треб | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-06 | DOC-003 | Применять комбинированную модель elicitation: аналитик предоставляет максимально полный доступный контекст и м | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-07 | DOC-003 | Аналитик инициирует создание задачи и начинает взаимодействие с AI RES; автоматическая коммуникация со стейкхо | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-08 | DOC-003 | Поддерживать два способа создания задач: аналитик создаёт их самостоятельно, Manager выявляет и предлагает зад | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-09 | DOC-003 | Manager должен декомпозировать потребности и сложные требования, а также выявлять необходимые задачи для дальн | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-10 | DOC-003 | Предложения задач Manager должны оставаться контролируемыми аналитиком; предложение задачи само по себе не озн | Предлагается принять | S26 | NOT_STARTED |
| LC-DEC-11 | DOC-003 | Manager самостоятельно определяет необходимые направления аналитической работы, формирует и адаптирует план за | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-12 | DOC-003 | Использовать интеллектуальную оркестрацию: Manager определяет пользователем зависимости и последовательное/пар | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-13 | DOC-003 | Manager не выполняет специализированные задачи самостоятельно: он распределяет их между специализированными Wo | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-14 | DOC-003 | Поддерживать контролируемое взаимодействие Worker-to-Worker пользователем в рамках целей, полномочий и огранич | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-15 | DOC-003 | Использовать комбинированную проверку результатов Workers: Manager проверяет каждый результат; независимая про | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-16 | DOC-003 | При несогласии независимого проверяющего Worker с исходным результатом Manager не выбирает автоматически одну  | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-17 | DOC-003 | При невозможности выполнения задачи Manager выбирает стратегию восстановления по причине неудачи: повторная по | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-18 | DOC-003 | Worker вправе сигнализировать Manager о нехватке данных, противоречиях, рисках и блокировках, запрашивать разр | Подтверждено | S26 | NOT_STARTED |
| LC-DEC-19 | DOC-003 | Manager обязан проводить и фиксировать проверку готовности пользователем каждой задачи до запуска Worker. Пров | Подтверждено | S26 | NOT_STARTED |
| LT-01 | DOC-033 | Interactive workspace | — | S38 | NOT_STARTED |
| LT-02 | DOC-033 | Plan creation | — | S38 | NOT_STARTED |
| LT-03 | DOC-033 | Worker pool mixed capabilities | — | S38 | NOT_STARTED |
| LT-04 | DOC-033 | Ingestion burst | — | S38 | NOT_STARTED |
| LT-05 | DOC-033 | Artifact generation/export | — | S38 | NOT_STARTED |
| LT-06 | DOC-033 | Change impact | — | S38 | NOT_STARTED |
| LT-07 | DOC-033 | QA and evaluation batch | — | S38 | NOT_STARTED |
| LT-08 | DOC-033 | Provider degradation | — | S38 | NOT_STARTED |
| LT-09 | DOC-033 | Worker restart | — | S38 | NOT_STARTED |
| LT-10 | DOC-033 | Temporal outage/restart | — | S38 | NOT_STARTED |
| LT-11 | DOC-033 | PostgreSQL/MinIO pressure | — | S38 | NOT_STARTED |
| LT-12 | DOC-033 | Mixed peak + optional component outage | — | S38 | NOT_STARTED |
| OBS-ALR-001 | DOC-025 | Alert rule содержит name, severity, scope, condition, evaluation window/for, owner, runbook, user impact, auto | — | S13 | IMPLEMENTED (promtool) |
| OBS-ALR-002 | DOC-025 | Alerts дедуплицируются и подавляют flapping; paging только для пользовательского impact, integrity или securit | — | S13 | NOT_STARTED |
| OBS-ALR-003 | DOC-025 | Alert отделяет обнаруженный факт от гипотезы причины. | — | S13 | NOT_STARTED |
| OBS-ALR-004 | DOC-025 | Alert не может автоматически approve requirements, publish artifacts, expand permissions, change model/provide | — | S13 | IMPLEMENTED (auto_action none) |
| OBS-ALR-005 | DOC-025 | Автоматическое восстановление только заранее разрешёнными, ограниченными, обратимыми действиями с audit/trace. | — | S13 | NOT_STARTED |
| OBS-ALR-006 | DOC-025 | До production-like запуска назначить owner и escalation route каждому критичному alert. | — | S13 | BLOCKED_BY_OWNER (OD-02; получателей нет) |
| OBS-ALR-007 | DOC-025 | Низкоуровневые alerts нормализуются для Workspace; не создавать пользователю поток инфраструктурного шума. | — | S13 | NOT_STARTED |
| OBS-MON-001 | DOC-025 | MUST | Собирать health/availability | S13 | PARTIAL (хост/диск G-127, сервер PostgreSQL G-125) |
| OBS-MON-002 | DOC-025 | MUST | Собирать distributed traces  | S13 | PARTIAL (trace через Outbox не идёт, G-126) |
| OBS-MON-003 | DOC-025 | MUST | Структурированные логи содер | S13 | PARTIAL |
| OBS-MON-004 | DOC-025 | MUST | Измерять длительность, outco | S13 | NOT_STARTED |
| OBS-MON-005 | DOC-025 | MUST | Измерять latency/errors/time | S13 | NOT_STARTED |
| OBS-MON-006 | DOC-025 | MUST | Собирать provider/model, LLM | S13 | NOT_STARTED |
| OBS-MON-007 | DOC-025 | MUST | Отражать Temporal backlog, s | S13 | NOT_STARTED |
| OBS-MON-008 | DOC-025 | MUST | Отражать Readiness Gate, Man | S13 | NOT_STARTED |
| OBS-MON-009 | DOC-025 | MUST | Коррелировать события с rele | S13 | NOT_STARTED |
| OBS-MON-010 | DOC-025 | MUST | Предоставить dashboards Plat | S13 | PARTIAL (3 из 6 дашбордов, G-128) |
| OBS-MON-011 | DOC-025 | MUST | Для критичных отказов иметь  | S13 | NOT_STARTED |
| OBS-MON-012 | DOC-025 | MUST | Логи, metrics и traces испол | S13 | NOT_STARTED |
| OBS-MON-013 | DOC-025 | MUST | Обнаруживать деградацию tele | S13 | NOT_STARTED |
| OBS-MON-014 | DOC-025 | MUST | Недоступность telemetry back | S13 | IMPLEMENTED (runtime-тест деградации) |
| OBS-MON-015 | DOC-025 | MUST | Буферы и retries telemetry о | S13 | IMPLEMENTED (runtime-тест деградации) |
| OBS-MON-016 | DOC-025 | MUST | Поддерживать P50/P95/P99 для | S13 | NOT_STARTED |
| OBS-MON-017 | DOC-025 | SHOULD | Сравнивать поведение по верс | S13 | NOT_STARTED |
| OBS-MON-018 | DOC-025 | SHOULD | Сохранять sanitized producti | S13 | NOT_STARTED |
| OBS-MON-019 | DOC-025 | SHOULD | Собирать явную и ограниченны | S13 | NOT_STARTED |
| OBS-MON-020 | DOC-025 | POST-MVP | Drift analysis по выбранным  | S13 | NOT_STARTED |
| OBS-MON-021 | DOC-025 | POST-MVP | Shadow comparison новой моде | S13 | NOT_STARTED |
| OBS-MON-022 | DOC-025 | POST-MVP | Canary rollout только при tr | S13 | NOT_STARTED |
| OBS-MON-030 | DOC-025 | Для каждой критичной метрики определить смысл, единицу, источник, окно, владельца, baseline и action. | — | S13 | NOT_STARTED |
| OBS-MON-031 | DOC-025 | Технический успех должен отличаться от семантического качества и принятия результата. | — | S13 | NOT_STARTED |
| OBS-MON-032 | DOC-025 | `ACCEPTED_FOR_ORCHESTRATION`, `VERIFIED`, `VERIFIED_WITH_LIMITATIONS`, `DISPUTED`, `UNVERIFIED`, QA и human ap | — | S13 | NOT_STARTED |
| OBS-MON-033 | DOC-025 | Средние значения не использовать без распределения/percentile и sample size там, где важны хвостовые задержки. | — | S13 | NOT_STARTED |
| OBS-MON-034 | DOC-025 | `project_id`, `task_id`, `worker_run_id`, `trace_id` и прочие high-cardinality IDs запрещены в Prometheus labe | — | S13 | NOT_STARTED |
| OBS-MON-035 | DOC-025 | LLM cost маркировать `estimated`, если расчёт сделан по локальному pricing, а не provider billing. | — | S13 | NOT_STARTED |
| OBS-MON-036 | DOC-025 | Отсутствующая оценка качества не означает нулевое качество или успешность. | — | S13 | NOT_STARTED |
| OBS-SEC-001 | DOC-025 | MUST | Запретить в telemetry passwo | S13 | IMPLEMENTED (canary-тесты redaction) |
| OBS-SEC-002 | DOC-025 | MUST | По умолчанию не записывать f | S13 | NOT_STARTED |
| OBS-SEC-003 | DOC-025 | MUST | Redaction выполнять до telem | S13 | IMPLEMENTED (canary-тесты redaction) |
| OBS-SEC-004 | DOC-025 | MUST | Scrub stack traces и error m | S13 | NOT_STARTED |
| OBS-SEC-005 | DOC-025 | MUST | Ограничить dashboards/logs/t | S13 | NOT_MET (G-130) |
| OBS-SEC-006 | DOC-025 | MUST | Отделить Domain/Security Aud | S13 | NOT_STARTED |
| OBS-SEC-007 | DOC-025 | MUST | Установить отдельные retenti | S13 | BLOCKED_BY_OWNER (OD-02) |
| OBS-SEC-008 | DOC-025 | MUST | Ограничить просмотр/экспорт  | S13 | NOT_STARTED |
| OBS-SEC-009 | DOC-025 | MUST | Temporal Web UI и observabil | S13 | NOT_STARTED |
| OBS-SEC-010 | DOC-025 | MUST | LLM content capture только п | S13 | NOT_STARTED |
| OBS-SEC-011 | DOC-025 | MUST | Telemetry не используется дл | S13 | NOT_STARTED |
| PERF-001 | DOC-031 | Классификация нагрузки | — | S38 | NOT_STARTED |
| PERF-002 | DOC-031 | Разделение API и длительных задач | — | S38 | NOT_STARTED |
| PERF-003 | DOC-031 | Изоляция control plane | — | S38 | NOT_STARTED |
| PERF-004 | DOC-031 | Worker concurrency | — | S38 | NOT_STARTED |
| PERF-005 | DOC-031 | Queue backpressure | — | S38 | NOT_STARTED |
| PERF-006 | DOC-031 | Fairness | — | S38 | NOT_STARTED |
| PERF-007 | DOC-031 | Приоритеты и starvation | — | S38 | NOT_STARTED |
| PERF-008 | DOC-031 | Resource budgets | — | S38 | NOT_STARTED |
| PERF-009 | DOC-031 | API performance telemetry | — | S38 | NOT_STARTED |
| PERF-010 | DOC-031 | Workflow performance telemetry | — | S38 | NOT_STARTED |
| PERF-011 | DOC-031 | Database efficiency | — | S38 | NOT_STARTED |
| PERF-012 | DOC-031 | Connection budget | — | S38 | NOT_STARTED |
| PERF-013 | DOC-031 | Async bulk processing | — | S38 | NOT_STARTED |
| PERF-014 | DOC-031 | Object/document processing | — | S38 | NOT_STARTED |
| PERF-015 | DOC-031 | Context efficiency | — | S38 | NOT_STARTED |
| PERF-016 | DOC-031 | LLM efficiency | — | S38 | NOT_STARTED |
| PERF-017 | DOC-031 | Cache correctness | — | S38 | NOT_STARTED |
| PERF-018 | DOC-031 | Capacity envelope | — | S38 | NOT_STARTED |
| PERF-019 | DOC-031 | SLO definitions | — | S38 | NOT_STARTED |
| PERF-020 | DOC-031 | Percentile reporting | — | S38 | NOT_STARTED |
| PERF-021 | DOC-031 | Capacity headroom | — | S38 | NOT_STARTED |
| PERF-022 | DOC-031 | Scale-out compatibility | — | S38 | NOT_STARTED |
| PERF-023 | DOC-031 | State consistency | — | S38 | NOT_STARTED |
| PERF-024 | DOC-031 | Resource saturation behavior | — | S38 | NOT_STARTED |
| PERF-025 | DOC-031 | Load test coverage | — | S38 | NOT_STARTED |
| PERF-026 | DOC-031 | No invented SLO | — | S38 | NOT_STARTED |
| PERSIST-001 | DOC-072 | Alembic upgrade empty DB | Reaches expected head | S04, S05 | TESTED (S04: Testcontainers PG16.15; live stack) |
| PERSIST-002 | DOC-072 | Upgrade previous supported revision | Data preserved, no drift | S04, S05 | PARTIAL (S04: одна ревизия; полноценно — S05) |
| PERSIST-003 | DOC-072 | One head / revision graph | No accidental branches | S04, S05 | TESTED (S04) |
| PERSIST-004 | DOC-072 | Offline SQL review | SQL matches reviewed revisio | S04, S05 | TESTED (S04: offline --sql + autocommit_block/CONCURRENTLY, test-only ревизия) |
| PERSIST-005 | DOC-072 | Runtime role DDL attempt | Permission denied | S04, S05 | PARTIAL (S04: DDL denied под login-ролями; на доменных таблицах — S05) |
| PERSIST-006 | DOC-072 | Runtime role TRUNCATE/DELETE protected rows | Permission denied | S04, S05 | PARTIAL (S04: TRUNCATE/DELETE/SELECT на объекте owner denied; доменные таблицы — S05) |
| PERSIST-007 | DOC-072 | Owner/BYPASSRLS flags | Runtime has neither | S04, S05 | TESTED (S04: catalog + audit gate) |
| PERSIST-008 | DOC-072 | Tenant A reads Tenant B | Zero rows / denied | S04, S05 | PARTIAL (S04: probe-таблица; доменные — S05) |
| PERSIST-009 | DOC-072 | Missing tenant context | Default deny | S04, S05 | PARTIAL (S04: probe-таблица; доменные — S05) |
| PERSIST-010 | DOC-072 | Connection pool context reuse | No tenant leakage | S04, S05 | PARTIAL (S04: pool reuse на одном соединении; доменные — S05) |
| PERSIST-011 | DOC-072 | Cross-project forged IDs | Denied by Policy + RLS | S04, S05 | NOT_STARTED |
| PERSIST-012 | DOC-072 | Event sequence concurrent updates | Unique contiguous sequence p | S04, S05 | NOT_STARTED |
| PERSIST-013 | DOC-072 | Idempotency same key/fingerprint concurrency | One resource, same response | S04, S05 | NOT_STARTED |
| PERSIST-014 | DOC-072 | Same key, different fingerprint | `IDEMPOTENCY_KEY_REUSED` | S04, S05 | NOT_STARTED |
| PERSIST-015 | DOC-072 | Outbox crash after publish before mark | Duplicate delivery safely de | S04, S05, S10 | TESTED (test_event_delivery) |
| PERSIST-016 | DOC-072 | Inbox crash before commit | No partial local effect | S04, S05, S10 | TESTED (test_event_delivery) |
| PERSIST-017 | DOC-072 | Backfill stop/restart | Safe resume, no duplicate ma | S04, S05 | NOT_STARTED |
| PERSIST-018 | DOC-072 | FK NOT VALID then VALIDATE | Validation detects orphan | S04, S05 | NOT_STARTED |
| PERSIST-019 | DOC-072 | Concurrent index interrupted | Invalid index detected and r | S04, S05 | NOT_STARTED |
| PERSIST-020 | DOC-072 | Alembic lock timeout | Deployment fails safely, no  | S04, S05 | NOT_STARTED |
| PERSIST-021 | DOC-072 | Backup restore rehearsal | Recovery manifest reconciled | S04, S05 | NOT_STARTED |
| PERSIST-022 | DOC-072 | Secret rotation | New credentials work; old re | S04, S05 | NOT_STARTED |
| PERSIST-023 | DOC-072 | Manager/Worker Runtime DB access | No secret and no network pat | S04, S05 | PARTIAL (S04: у api/прочих нет DB credentials; сетевой путь Manager/Worker — S11/S23) |
| PERSIST-024 | DOC-072 | Schema drift | CI fails | S04, S05 | TESTED (S04: reviewed snapshot + drift test) |
| PROC-MVP-001 | DOC-009 | Project initiation | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-002 | DOC-009 | Evidence-aware elicitation | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-003 | DOC-009 | Candidate requirement lifecycle | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-004 | DOC-009 | Adaptive Manager planning | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-005 | DOC-009 | Immutable PlanVersion | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-006 | DOC-009 | Dependency graph validation | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-007 | DOC-009 | Controlled plan approval | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-008 | DOC-009 | Impact-based replanning | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-009 | DOC-009 | Mandatory Readiness Gate | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-010 | DOC-009 | Gate staleness protection | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-011 | DOC-009 | Immutable WorkerRun context | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-012 | DOC-009 | Controlled Worker handoff | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-013 | DOC-009 | Worker result validation | MVP | S12, S20–S32 | PARTIAL (S14 TESTED локально: валидация результата в двух точках и принадлежность run/task/роли из реестра; приёмка Manager и независимый QA — S23/S25) |
| PROC-MVP-014 | DOC-009 | Separate verification levels | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-015 | DOC-009 | Risk-based independent QA | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-016 | DOC-009 | Source ingestion pipeline | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-017 | DOC-009 | Separate change assessment | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-018 | DOC-009 | Hybrid impact analysis | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-019 | DOC-009 | Artifact lifecycle orchestration | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-020 | DOC-009 | Change Request and Baseline | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-021 | DOC-009 | Classified recovery | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-022 | DOC-009 | Safe pause/cancel/resume | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-023 | DOC-009 | Parallelism and join rules | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-024 | DOC-009 | Manager next-action policy | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-025 | DOC-009 | Process domain events | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-026 | DOC-009 | Process observability | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-027 | DOC-009 | Process evaluation sets | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-028 | DOC-009 | Process deployment gates | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-029 | DOC-009 | Typed Worker Coordination Request | MVP | S12, S20–S32 | PARTIAL (S14: форма `WorkerCoordinationRequest` проверяется внутри `WorkerNotice`; Manager decision, Policy и новый Gate — S24, G-139) |
| PROC-MVP-030 | DOC-009 | Mediated Worker-to-Worker coordination | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-031 | DOC-009 | Per-Run scope and readiness | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-032 | DOC-009 | Manager adjudication by risk tier | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-033 | DOC-009 | Separate orchestration acceptance and verification | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-034 | DOC-009 | Independent QA blind-first | MVP | S12, S20–S32 | NOT_STARTED |
| PROC-MVP-035 | DOC-009 | Platform-mediated Blackboard | MVP | S12, S20–S32 | NOT_STARTED |
| REL-001 | DOC-032 | Durable workflow | — | S32, S38 | NOT_STARTED |
| REL-002 | DOC-032 | Разделение источников истины | — | S32, S38 | NOT_STARTED |
| REL-003 | DOC-032 | Bounded retries | — | S32, S38 | NOT_STARTED |
| REL-004 | DOC-032 | Cancellation propagation | — | S32, S38 | NOT_STARTED |
| REL-005 | DOC-032 | Idempotent Activities | — | S32, S38 | NOT_STARTED |
| REL-006 | DOC-032 | External side effects | — | S32, S38 | NOT_STARTED |
| REL-007 | DOC-032 | Transactional event consistency | — | S32, S38 | NOT_STARTED |
| REL-008 | DOC-032 | Circuit breaker | — | S32, S38 | NOT_STARTED |
| REL-009 | DOC-032 | Bulkheads | — | S32, S38 | NOT_STARTED |
| REL-010 | DOC-032 | Graceful degradation | — | S32, S38 | NOT_STARTED |
| REL-011 | DOC-032 | Audit fail-closed | — | S32, S38 | NOT_STARTED |
| REL-012 | DOC-032 | Storage dependency | — | S32, S38 | NOT_STARTED |
| REL-013 | DOC-032 | Temporal outage | — | S32, S38 | NOT_STARTED |
| REL-014 | DOC-032 | Provider outage | — | S32, S38 | NOT_STARTED |
| REL-015 | DOC-032 | Retry amplification control | — | S32, S38 | NOT_STARTED |
| REL-016 | DOC-032 | Health/readiness | — | S32, S38 | NOT_STARTED |
| REL-017 | DOC-032 | Recovery manifest | — | S32, S38 | NOT_STARTED |
| REL-018 | DOC-032 | Independent backup domains | — | S32, S38 | NOT_STARTED |
| REL-019 | DOC-032 | RPO/RTO targets | — | S32, S38 | NOT_STARTED |
| REL-020 | DOC-032 | Recovery reconciliation | — | S32, S38 | NOT_STARTED |
| REL-021 | DOC-032 | DR drills | — | S32, S38 | NOT_STARTED |
| REL-022 | DOC-032 | Single-node limitation | — | S32, S38 | NOT_STARTED |
| REL-023 | DOC-032 | Rollback safety | — | S32, S38 | NOT_STARTED |
| REL-024 | DOC-032 | Partial failure tests | — | S32, S38 | NOT_STARTED |
| REL-025 | DOC-032 | Data integrity | — | S32, S38 | NOT_STARTED |
| REL-026 | DOC-032 | Recovery audit | — | S32, S38 | NOT_STARTED |
| REL-027 | DOC-032 | Degraded mode visibility | — | S32, S38 | NOT_STARTED |
| REL-028 | DOC-032 | Security boundary | — | S32, S38 | NOT_STARTED |
| RULE-MVP-01 | DOC-009 | Разделение ответственности | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-02 | DOC-009 | Реестр правил | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-03 | DOC-009 | Иерархия правил | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-04 | DOC-009 | Жизненный цикл | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-05 | DOC-009 | Предложение Manager Обязательно | Manager создаёт | S18 | PARTIAL — MANAGER DRAFT/rationale persistence VERIFIED; authenticated runtime Manager intake G158 |
| RULE-MVP-06 | DOC-009 | Автоматическая валидация | Обязательно, | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-07 | DOC-009 | Детерминированное исполнение | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-08 | DOC-009 | Конфликт правил | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-09 | DOC-009 | Безопасный формат | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-10 | DOC-009 | Исключения | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-11 | DOC-009 | Аудит и воспроизводимость | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-12 | DOC-009 | Независимая авторизация | Обязательно | S18 | VERIFIED — S18 internal mechanism; production binding G158 |
| RULE-MVP-13 | DOC-009 | Simulation/dry run | Желательно для | S18 | IMPLEMENTED — pure evaluation/authorized validation, без publication |
| RULE-MVP-14 | DOC-009 | Визуальный конструктор правил | Позже | S36 | DEFERRED — UI вне S18 |
| SEC-001 | DOC-020 | Каждый API endpoint, работающий с объектом, MUST выполнять object-level authorization | P0 | S02–S37 (по области); S37 верификация | PARTIAL (S07: Policy Engine + enforcer + conceal-404 протестированы; применение к доменным endpoint — S08+); S08: object-level ACL на всех 12 GET, IDOR → один 404 (ADR-075) |
| SEC-002 | DOC-020 | ACL MUST применяться до retrieval, graph traversal, cache response, summarization и export | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED; S08: object-level ACL на всех 12 GET, IDOR → один 404 (ADR-075) |
| SEC-003 | DOC-020 | Каждая Worker Run MUST иметь scoped grants с expiry; права не наследуются автоматически | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-004 | DOC-020 | Каждый tool/connector side effect MUST проходить независимую policy authorization перед исполнением | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-005 | DOC-020 | Worker/Manager MUST NOT иметь прямой произвольный доступ к provider credentials | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-006 | DOC-020 | Secrets MUST NOT appear in prompts, Context Packages, Worker Results, Temporal History, logs or traces | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-007 | DOC-020 | LLM requests MUST route through AI RES LLM Gateway Adapter and approved Gateway | P0 | S02–S37 (по области); S37 верификация | PARTIAL (S15 TESTED локально: порт — единственный путь, import-linter запрещает SDK вне adapters; верификация — S37) |
| SEC-008 | DOC-020 | Provider/model routing MUST enforce data classification and egress policy | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-009 | DOC-020 | Fallback MUST use only explicitly allowed provider/model profiles and MUST re-evaluate data policy | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-010 | DOC-020 | External writes MUST be deny-by-default in MVP unless separately approved and scoped | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-011 | DOC-020 | Untrusted source/tool output MUST NOT modify system/org/project rules or grants | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-012 | DOC-020 | MCP servers and tools MUST be registered, versioned, allowlisted and policy-checked | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-013 | DOC-020 | Services MUST use separate service identities and least-privilege credentials | P0 | S02–S37 (по области); S37 верификация | PARTIAL (S07: отдельные ключи и токены сервисов, библиотека; сервисы-потребители — S11/S23) |
| SEC-014 | DOC-020 | PostgreSQL, Temporal, MinIO and Redis MUST NOT be publicly exposed | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-015 | DOC-020 | Only Reverse Proxy MUST expose user-facing ingress in MVP | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-016 | DOC-020 | Runtime containers MUST be non-root, non-privileged and MUST NOT mount Docker Socket | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-017 | DOC-020 | Runtime resources, file sizes, execution time, concurrency and retries MUST be bounded | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-018 | DOC-020 | URL fetchers/connectors MUST prevent SSRF, private IP access and unsafe redirects | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-019 | DOC-020 | Domain audit MUST record actor, action, resource, scope, policy decision and correlation IDs | P0 | S02–S37 (по области); S37 верификация | PARTIAL (S07: audit writer в одной транзакции, policy_version, fail-closed; покрытие остальных доменных действий — по этапам) |
| SEC-020 | DOC-020 | Audit data MUST be protected from ordinary application update/delete paths | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-021 | DOC-020 | Telemetry MUST redact secrets and sensitive payloads by default | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-022 | DOC-020 | Admin interfaces MUST be restricted to authorized administrators | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-023 | DOC-020 | Temporal Signals/Updates MUST be authorized by Backend before dispatch | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-024 | DOC-020 | Generated HTML/Markdown/SQL/OpenAPI/diagrams MUST be validated/safely rendered before use | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-025 | DOC-020 | Container images MUST be pinned by digest for reproducible deployment | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-026 | DOC-020 | Release images SHOULD have SBOM, vulnerability scan and provenance/signature evidence | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-027 | DOC-020 | Secret rotation/revocation MUST have documented owner and runbook | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-028 | DOC-020 | Backups containing sensitive data MUST be encrypted and access-controlled | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-029 | DOC-020 | Critical approval MUST bind to exact object version/hash | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-030 | DOC-020 | Security-relevant events MUST be monitored and alertable | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-031 | DOC-020 | Security incidents MUST have containment, credential revocation, evidence preservation and recovery runbooks | P1 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-032 | DOC-020 | AI evaluation suite MUST include prompt injection, data exfiltration, cross-project leakage and tool misuse ca | P0 | S02–S37 (по области); S37 верификация | NOT_STARTED |
| SEC-MVP-001 | DOC-009 | Object-level authorization на API и всех путях доступа к доменным объектам | MUST | S07; S37 | PARTIAL (S07: см. SEC-001) |
| SEC-MVP-002 | DOC-009 | ACL до retrieval/search/graph/cache/export | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-003 | DOC-009 | Scoped, expiring Worker Run grants | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-004 | DOC-009 | Per-operation authorization для tool/connector calls | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-005 | DOC-009 | LLM Gateway Adapter; отсутствие прямых provider calls из Runtime | MUST | S07; S37 | PARTIAL (S15: нет прямых provider-вызовов, architecture test; S37 верификация) |
| SEC-MVP-006 | DOC-009 | Data classification и egress/model routing policy | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-007 | DOC-009 | Secret isolation from prompts, context, Temporal and telemetry | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-008 | DOC-009 | Deny-by-default external writes in MVP | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-009 | DOC-009 | Prompt injection and tool misuse evaluation cases | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-010 | DOC-009 | SSRF protection for URL/document/connectors | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-011 | DOC-009 | Non-root containers, no privileged, no Docker Socket | MUST | S07; S37 | TESTED (S03) |
| SEC-MVP-012 | DOC-009 | Internal data services not publicly exposed | MUST | S07; S37 | TESTED (S03) |
| SEC-MVP-013 | DOC-009 | Security audit events and correlation | MUST | S07; S37 | PARTIAL (S07: см. SEC-019) |
| SEC-MVP-014 | DOC-009 | Authorized Temporal Signals/Updates | MUST | S07; S37 | NOT_STARTED |
| SEC-MVP-015 | DOC-009 | Encrypted, access-controlled backups | MUST | S07; S37 | NOT_STARTED |
| THR-001 | DOC-017 | Indirect prompt injection в PDF/Markdown/репозитории заставляет агента раскрыть данные или вызвать инструмент | Утечка/несанкционированное д | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-002 | DOC-017 | Worker использует права сервисной учётной записи шире Task/Run scope | Межпроектный доступ/изменени | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-003 | DOC-017 | Ошибка ACL в RAG/графе/кеше возвращает чужие фрагменты или summary | Утечка данных | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-004 | DOC-017 | Prompt/tool output содержит секрет и он попадает в LLM, Temporal, logs или result | Компрометация credentials | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | PARTIAL (S15: секрет в prompt блокируется/редактируется до провайдера; остаточный риск G-147; остальные области — по этапам) |
| THR-005 | DOC-017 | SSRF через URL/document parser/connector вызывает доступ к metadata/internal services | Захват внутренних сервисов/д | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-006 | DOC-017 | Подмена MCP server/tool schema или supply-chain package | Произвольные действия/утечка | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-007 | DOC-017 | BOLA/IDOR в API позволяет обратиться к чужому Project/Epic/Artifact | Утечка/изменение | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-008 | DOC-017 | Подделка Temporal Signal/Update или прямой доступ к Temporal UI | Несанкционированное изменени | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-009 | DOC-017 | Злоумышленник использует egress/LLM для exfiltration через модельные prompts | Утечка корпоративных данных | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-010 | DOC-017 | Слишком широкие tool permissions и excessive agency | Внешнее/необратимое действие | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-011 | DOC-017 | Poisoning memory/exemplar/evaluation data | Систематическое ухудшение ре | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-012 | DOC-017 | Недоверенный generated SQL/HTML/Markdown/diagram/code исполняется или рендерится небезопасно | XSS/инъекция/компрометация | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-013 | DOC-017 | Компрометация Docker host или чрезмерные privileges контейнера | Полный компромисс среды | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-014 | DOC-017 | Секреты попадают в backup/config repository | Длительная компрометация | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-015 | DOC-017 | Audit Log изменён/удалён администратором или атакующим | Потеря доказательств | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-016 | DOC-017 | Resource exhaustion через циклы агентов, большие файлы, retries или tool calls | DoS/рост расходов | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-017 | DOC-017 | Подмена образа/зависимости/Compose config | Выполнение вредоносного кода | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-018 | DOC-017 | Утечка данных через Langfuse/observability dashboards | Раскрытие prompt/payload | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-019 | DOC-017 | Model fallback переключает запрос на неподходящий provider/location | Нарушение data residency/pol | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| THR-020 | DOC-017 | Ошибка восстановления связывает Workflow с неверной версией контекста/артефакта | Некорректные действия/порча  | S03, S05, S07, S16, S17, S23, S37 (по области угрозы) | NOT_STARTED |
| UX-ART-01 | DOC-009 | Единый Artifact Registry | MVP | S31, S36 | NOT_STARTED |
| UX-ART-02 | DOC-009 | Стабильная идентичность | MVP | S31, S36 | NOT_STARTED |
| UX-ART-03 | DOC-009 | Тип артефакта | MVP | S31, S36 | NOT_STARTED |
| UX-ART-04 | DOC-009 | Назначение и аудитория | MVP | S31, S36 | NOT_STARTED |
| UX-ART-05 | DOC-009 | Source of Truth Mode | MVP | S31, S36 | NOT_STARTED |
| UX-ART-06 | DOC-009 | Неизменяемая версия | MVP | S31, S36 | NOT_STARTED |
| UX-ART-07 | DOC-009 | Представления | MVP | S31, S36 | NOT_STARTED |
| UX-ART-08 | DOC-009 | Provenance генерации | MVP | S31, S36 | NOT_STARTED |
| UX-ART-09 | DOC-009 | Шаблоны и версии | MVP | S31, S36 | NOT_STARTED |
| UX-ART-10 | DOC-009 | Generate | MVP | S31, S36 | NOT_STARTED |
| UX-ART-11 | DOC-009 | Update | MVP | S31, S36 | NOT_STARTED |
| UX-ART-12 | DOC-009 | Import | MVP | S31, S36 | NOT_STARTED |
| UX-ART-13 | DOC-009 | Compose/Export | MVP | S31, S36 | NOT_STARTED |
| UX-ART-14 | DOC-009 | Универсальная валидация | MVP | S31, S36 | NOT_STARTED |
| UX-ART-15 | DOC-009 | Типоспецифические валидаторы | MVP | S31, S36 | NOT_STARTED |
| UX-ART-16 | DOC-009 | Отдельный Validation Report | MVP | S31, S36 | NOT_STARTED |
| UX-ART-17 | DOC-009 | Review lifecycle | MVP | S31, S36 | NOT_STARTED |
| UX-ART-18 | DOC-009 | Approval lifecycle | MVP | S31, S36 | NOT_STARTED |
| UX-ART-19 | DOC-009 | Publication lifecycle | MVP | S31, S36 | NOT_STARTED |
| UX-ART-20 | DOC-009 | Ручное редактирование | MVP | S31, S36 | NOT_STARTED |
| UX-ART-21 | DOC-009 | Конфликты ручных и AI-изменений | MVP | S31, S36 | NOT_STARTED |
| UX-ART-22 | DOC-009 | Связь с трассируемостью | MVP | S31, S36 | NOT_STARTED |
| UX-ART-23 | DOC-009 | Impact Analysis | MVP | S31, S36 | NOT_STARTED |
| UX-ART-24 | DOC-009 | Локальная регенерация | MVP | S31, S36 | NOT_STARTED |
| UX-ART-25 | DOC-009 | Полная проверка | MVP | S31, S36 | NOT_STARTED |
| UX-ART-26 | DOC-009 | Baseline | MVP | S31, S36 | NOT_STARTED |
| UX-ART-27 | DOC-009 | Каталог UX | MVP | S31, S36 | NOT_STARTED |
| UX-ART-28 | DOC-009 | Карточка артефакта | MVP | S31, S36 | NOT_STARTED |
| UX-ART-29 | DOC-009 | Разделение ролей | MVP | S31, S36 | NOT_STARTED |
| UX-ART-30 | DOC-009 | Аудит | MVP | S31, S36 | NOT_STARTED |
| UX-ART-31 | DOC-009 | Markdown/DOCX/PDF | MVP | S31, S36 | NOT_STARTED |
| UX-ART-32 | DOC-009 | OpenAPI | MVP | S31, S36 | NOT_STARTED |
| UX-ART-33 | DOC-009 | Mermaid/PlantUML | MVP | S31, S36 | NOT_STARTED |
| UX-ART-34 | DOC-009 | BPMN-native | После MVP | S31, S36 | DEFERRED (post-MVP) |
| UX-ART-35 | DOC-009 | AsyncAPI/Protobuf/Avro | После MVP | S31, S36 | DEFERRED (post-MVP) |
| UX-ART-36 | DOC-009 | Внешняя синхронизация | После MVP | S31, S36 | DEFERRED (post-MVP) |
| UX-ART-37 | DOC-009 | Пакетная генерация | После MVP | S31, S36 | DEFERRED (post-MVP) |
| UX-ART-38 | DOC-009 | Локализация | После MVP | S31, S36 | DEFERRED (post-MVP) |
| UX-ART-39 | DOC-009 | Электронная подпись/retention | Открыто | S31, S36 | OPEN (не решено) |
| UX-ART-40 | DOC-009 | Матрица approval | Открыто | S31, S36 | OPEN (не решено) |
| UX-ART-41 | DOC-009 | Шаблоны организации | Открыто | S31, S36 | OPEN (не решено) |
| UX-ART-42 | DOC-009 | Редактор | Открыто | S31, S36 | OPEN (не решено) |
| UX-DUR-01 | DOC-009 | Типизированный реестр | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-02 | DOC-009 | Автоматическое выявление | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-03 | DOC-009 | Provenance | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-04 | DOC-009 | Разделение предложения и решения | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-05 | DOC-009 | Pending Decision | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-06 | DOC-009 | Управление допущениями | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-07 | DOC-009 | Пересмотр допущения | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-08 | DOC-009 | Risk vs Issue | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-09 | DOC-009 | Оценка риска | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-10 | DOC-009 | Остаточный риск | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-11 | DOC-009 | Неизвестные | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-12 | DOC-009 | Гипотезы | Желательно | S26, S36 | NOT_STARTED |
| UX-DUR-13 | DOC-009 | Конфликты | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-14 | DOC-009 | Decision Proposal | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-15 | DOC-009 | Decision Record / ADR | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-16 | DOC-009 | Пересмотр решения | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-17 | DOC-009 | Владельцы | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-18 | DOC-009 | Эскалация | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-19 | DOC-009 | Приоритизация | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-20 | DOC-009 | Честная неопределённость | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-21 | DOC-009 | Локальная блокировка | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-22 | DOC-009 | Меры риска | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-23 | DOC-009 | Статус по evidence Обязательно | Автоизменение статуса основа | S26, S36 | NOT_STARTED |
| UX-DUR-24 | DOC-009 | Полномочия | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-25 | DOC-009 | Контекст Worker | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-26 | DOC-009 | Оспаривание | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-27 | DOC-009 | Уведомления | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-28 | DOC-009 | Аудит | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-29 | DOC-009 | Проверяемость классификации | Обязательно | S26, S36 | NOT_STARTED |
| UX-DUR-30 | DOC-009 | Калибровка оценок | Желательно | S26, S36 | NOT_STARTED |
| UX-DUR-31 | DOC-009 | SLA реакции | Открыто | S26, S36 | OPEN (не решено) |
| UX-DUR-32 | DOC-009 | Внешние реестры | Открыто | S26, S36 | OPEN (не решено) |
| UX-MVP-01 | DOC-009 | Hybrid Workspace Обязательно | Структурированные | S35, S36 | NOT_STARTED |
| UX-MVP-02 | DOC-009 | Project Overview Обязательно | Пользователь видит | S35, S36 | NOT_STARTED |
| UX-MVP-03 | DOC-009 | Attention Center Обязательно | Блокировки, | S35, S36 | NOT_STARTED |
| UX-MVP-04 | DOC-009 | Manager Plan Transparency | Обязательно | S35, S36 | NOT_STARTED |
| UX-MVP-05 | DOC-009 | Worker Execution Обязательно Status | Видны стадия, | S35, S36 | NOT_STARTED |
| UX-MVP-06 | DOC-009 | Contextual Manager Panel | Обязательно | S35, S36 | NOT_STARTED |
| UX-MVP-07 | DOC-009 | Autonomy Transparency | Обязательно | S35, S36 | NOT_STARTED |
| UX-MVP-08 | DOC-009 | Approval Guardrails | Обязательно | S35, S36 | NOT_STARTED |
| UX-MVP-09 | DOC-009 | Async Continuity Обязательно | Длительная работа | S35, S36 | NOT_STARTED |
| UX-MVP-10 | DOC-009 | Useful Notifications | Желательно для | S35, S36 | NOT_STARTED |
| UX-MVP-11 | DOC-009 | Provenance & Uncertainty | Обязательно | S35, S36 | NOT_STARTED |
| UX-MVP-12 | DOC-009 | Failure Recovery Обязательно | Ошибка объясняется; | S35, S36 | NOT_STARTED |
| UX-MVP-13 | DOC-009 | Technical Diagnostics Separation | Желательно для | S35, S36 | NOT_STARTED |
| UX-MVP-14 | DOC-009 | Responsive Workspace | Обязательно | S35, S36 | NOT_STARTED |
| UX-MVP-15 | DOC-009 | User Continuity | Обязательно | S35, S36 | NOT_STARTED |
| UX-PLAN-01 | DOC-009 | Plan как самостоятельная сущность | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-02 | DOC-009 | Версионирование плана | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-03 | DOC-009 | Состав плана | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-04 | DOC-009 | Обоснование предложений | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-05 | DOC-009 | Разделение Plan Item и Task | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-06 | DOC-009 | Управление предложениями | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-07 | DOC-009 | Частичное подтверждение | Желательно для | S21, S36 | NOT_STARTED |
| UX-PLAN-08 | DOC-009 | Видимость зависимостей | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-09 | DOC-009 | Статусы плана/задачи/Run | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-10 | DOC-009 | Динамическое перепланирование | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-11 | DOC-009 | Классификация изменений плана | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-12 | DOC-009 | Человеческое подтверждение | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-13 | DOC-009 | Новые задачи от Manager | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-14 | DOC-009 | Параллельное выполнение | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-15 | DOC-009 | Контроль прогресса Обязательно | Показываются | S21, S36 | NOT_STARTED |
| UX-PLAN-16 | DOC-009 | Восстановление выполнения | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-17 | DOC-009 | Пауза и отмена | Обязательно | S21, S36 | NOT_STARTED |
| UX-PLAN-18 | DOC-009 | Уведомления о плане | Желательно для | S21, S36 | NOT_STARTED |
| UX-PLAN-19 | DOC-009 | Возобновление работы | Обязательно | S21, S36 | NOT_STARTED |
| UX-REQ-01 | DOC-009 | Единый раздел требований | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-02 | DOC-009 | Простое создание | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-03 | DOC-009 | Несколько источников создания | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-04 | DOC-009 | Предварительная регистрация | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-05 | DOC-009 | Автоматическая классификация | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-06 | DOC-009 | Автозаполнение метаданных | Желательно | S26, S36 | NOT_STARTED |
| UX-REQ-07 | DOC-009 | Карточка требования | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-08 | DOC-009 | Простое редактирование | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-09 | DOC-009 | AI-помощь в формулировке | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-10 | DOC-009 | Сохранение оригинала | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-11 | DOC-009 | Автономная нормализация | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-12 | DOC-009 | Защита утверждённых требований | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-13 | DOC-009 | Декомпозиция | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-14 | DOC-009 | Поиск дублей | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-15 | DOC-009 | Контролируемое объединение | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-16 | DOC-009 | Выявление противоречий | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-17 | DOC-009 | Автономное разрешение конфликтов | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-18 | DOC-009 | Предложение связей | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-19 | DOC-009 | Provenance связей Обязательно | Для автоматических содержате | S26, S36 | NOT_STARTED |
| UX-REQ-20 | DOC-009 | Контекстная проверка качества | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-21 | DOC-009 | Понятная готовность | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-22 | DOC-009 | Автоматическая подготовка согласования | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-23 | DOC-009 | Ролевое утверждение | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-24 | DOC-009 | Разделение принятия и Baseline | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-25 | DOC-009 | Массовые операции Желательно | Поддержаны безопасные группо | S26, S36 | NOT_STARTED |
| UX-REQ-26 | DOC-009 | Версии и история | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-27 | DOC-009 | Анализ влияния | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-28 | DOC-009 | Архивирование вместо потери | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-29 | DOC-009 | Упрощённый список Обязательно | Основной список показывает т | S26, S36 | NOT_STARTED |
| UX-REQ-30 | DOC-009 | Одно следующее действие | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-31 | DOC-009 | Автономная обработка рутины | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-32 | DOC-009 | Контроль автономности | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-33 | DOC-009 | Уведомления по значимым событиям | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-34 | DOC-009 | Поиск и фильтрация | Обязательно | S26, S36 | NOT_STARTED |
| UX-REQ-35 | DOC-009 | Восстановление версии | Желательно | S26, S36 | NOT_STARTED |
| UX-RESULT-01 | DOC-009 | Уведомление о готовности | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-02 | DOC-009 | Краткое представление | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-03 | DOC-009 | Единая карточка результата | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-04 | DOC-009 | Подробности по запросу | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-05 | DOC-009 | Происхождение выводов | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-06 | DOC-009 | Типы сведений | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-07 | DOC-009 | Неопределённость и ограничения | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-08 | DOC-009 | Комментарии к результату | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-09 | DOC-009 | Возврат на доработку Обязательно | Аналитик может запросить | S25, S36 | NOT_STARTED |
| UX-RESULT-10 | DOC-009 | Отклонение результата | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-11 | DOC-009 | Независимая QA-проверка | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-12 | DOC-009 | Прозрачный итог QA | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-13 | DOC-009 | Разделение принятия и утверждения | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-14 | DOC-009 | Ролевое бизнес-утверждение | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-15 | DOC-009 | Передача downstream | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-16 | DOC-009 | Предварительные результаты | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-17 | DOC-009 | Версионирование результата | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-18 | DOC-009 | Сравнение версий | Желательно для Пользователь  | S25, S36 | NOT_STARTED |
| UX-RESULT-19 | DOC-009 | Влияние изменений источника | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-20 | DOC-009 | Устаревание результата | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-21 | DOC-009 | Точечная перепроверка | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-22 | DOC-009 | Сдержанные уведомления | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-23 | DOC-009 | Простота статусов | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-24 | DOC-009 | Восстановление и история | Обязательно | S25, S36 | NOT_STARTED |
| UX-RESULT-25 | DOC-009 | Отсутствие перегрузки | Обязательно | S25, S36 | NOT_STARTED |
| UX-SRC-01 | DOC-009 | Единая точка добавления источника | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-02 | DOC-009 | Автоматическое определение метаданных | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-03 | DOC-009 | Сохранение оригинала | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-04 | DOC-009 | Версионирование | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-05 | DOC-009 | Надёжная идентификация | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-06 | DOC-009 | Базовая автоматическая обработка | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-07 | DOC-009 | Статус и ограничения | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-08 | DOC-009 | Глубокий контекстный анализ | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-09 | DOC-009 | Сравнение версий | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-10 | DOC-009 | Типизированный diff Желательно | Для OpenAPI/схем доступны | S27, S36 | NOT_STARTED |
| UX-SRC-11 | DOC-009 | Извлечение новых утверждений | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-12 | DOC-009 | Поиск затронутых объектов | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-13 | DOC-009 | Объяснимость влияния | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-14 | DOC-009 | Классификация impact | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-15 | DOC-009 | Гибридная оценка impact | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-16 | DOC-009 | Перепланирование Manager | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-17 | DOC-009 | Точечная перепроверка | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-18 | DOC-009 | QA критических изменений | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-19 | DOC-009 | Неизменяемый контекст Worker Run | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-20 | DOC-009 | Новая версия контекста | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-21 | DOC-009 | Защита утверждённых Обязательно объектов | Источник не переписывает | S27, S36 | NOT_STARTED |
| UX-SRC-22 | DOC-009 | Human-in-the-loop по риску | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-23 | DOC-009 | Независимые ветви | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-24 | DOC-009 | Групповые уведомления | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-25 | DOC-009 | Аудит | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-26 | DOC-009 | Контроль доступа | Обязательно | S27, S36 | NOT_STARTED |
| UX-SRC-27 | DOC-009 | Brownfield: факт vs Обязательно намерение | Факт реализации не подменяет | S27, S36 | NOT_STARTED |
| UX-SRC-28 | DOC-009 | Восстановление после ошибок | Обязательно | S27, S36 | NOT_STARTED |
| UX-START-01 | DOC-009 | Минимальное создание проекта | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-02 | DOC-009 | Тип проекта | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-03 | DOC-009 | Необязательная загрузка источников | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-04 | DOC-009 | Адаптивное уточнение контекста | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-05 | DOC-009 | Последовательные вопросы | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-06 | DOC-009 | Разделение фактов и неизвестного | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-07 | DOC-009 | Предложение начального плана | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-08 | DOC-009 | Подтверждение плана | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-09 | DOC-009 | Readiness Gate | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-10 | DOC-009 | Обработка ошибок старта | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-11 | DOC-009 | Возобновление начальной работы | Обязательно | S20, S35 | NOT_STARTED |
| UX-START-12 | DOC-009 | Состояние первых задач | Обязательно | S20, S35 | NOT_STARTED |
| UX-TRC-01 | DOC-009 | Типизированный граф | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-02 | DOC-009 | Типы связей | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-03 | DOC-009 | Статус связи | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-04 | DOC-009 | Provenance связи | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-05 | DOC-009 | Версионная применимость | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-06 | DOC-009 | Различение зависимостей | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-07 | DOC-009 | Проверка типов связей | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-08 | DOC-009 | Обзор трассируемости | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-09 | DOC-009 | Карточка объекта | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-10 | DOC-009 | Путь влияния | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-11 | DOC-009 | Сравнение версий | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-12 | DOC-009 | Триггеры Impact Analysis | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-13 | DOC-009 | Детерминированный анализ | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-14 | DOC-009 | Семантическая оценка | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-15 | DOC-009 | Классификация влияния | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-16 | DOC-009 | Обоснование воздействия | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-17 | DOC-009 | Неполнота графа | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-18 | DOC-009 | Минимальная переработка | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-19 | DOC-009 | Независимые ветви | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-20 | DOC-009 | Контекст Worker Run | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-21 | DOC-009 | QA Impact Plan | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-22 | DOC-009 | Подтверждение связей | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-23 | DOC-009 | Оспаривание вывода | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-24 | DOC-009 | Baseline через CR | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-25 | DOC-009 | Аудит | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-26 | DOC-009 | ACL графового обхода | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-27 | DOC-009 | UX списка влияния | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-28 | DOC-009 | Тестирование качества | MVP | S30, S36 | NOT_STARTED |
| UX-TRC-29 | DOC-009 | Графовая СУБД | После MVP | S30, S36 | DEFERRED (post-MVP) |
| UX-TRC-30 | DOC-009 | GraphRAG | После MVP | S30, S36 | DEFERRED (post-MVP) |
| UX-TRC-31 | DOC-009 | Интерактивный граф | После MVP | S30, S36 | DEFERRED (post-MVP) |
| UX-TRC-32 | DOC-009 | Cross-project traceability | После MVP | S30, S36 | DEFERRED (post-MVP) |
| UX-TRC-33 | DOC-009 | Численные пороги качества | Открыто | S30, S36 | OPEN (не решено) |
| UX-TRC-34 | DOC-009 | Матрица полномочий | Открыто | S30, S36 | OPEN (не решено) |
| UX-TRC-35 | DOC-009 | Политика хранения связей | Открыто | S30, S36 | OPEN (не решено) |
| UX-TRC-36 | DOC-009 | SLA Impact Analysis | Открыто | S30, S36 | OPEN (не решено) |
| WS-MVP-01 | DOC-009 | Project-centric модель | Обязательно | S35 | NOT_STARTED |
| WS-MVP-02 | DOC-009 | Epic как область результата | Обязательно | S35 | NOT_STARTED |
| WS-MVP-03 | DOC-009 | Отдельная сущность Task | Обязательно | S35 | NOT_STARTED |
| WS-MVP-04 | DOC-009 | Отдельная сущность Requirement Обязательно | Требование имеет ID, | S35 | NOT_STARTED |
| WS-MVP-05 | DOC-009 | Many-to-many связи | Обязательно | S35 | NOT_STARTED |
| WS-MVP-06 | DOC-009 | Source Registry | Обязательно | S35 | NOT_STARTED |
| WS-MVP-07 | DOC-009 | Artifact Registry | Обязательно | S35 | NOT_STARTED |
| WS-MVP-08 | DOC-009 | Decisions / Assumptions / Risks | Обязательно | S35 | NOT_STARTED |
| WS-MVP-09 | DOC-009 | Reviews & Approvals | Обязательно | S35 | NOT_STARTED |
| WS-MVP-10 | DOC-009 | Agent Activity | Обязательно | S35 | NOT_STARTED |
| WS-MVP-11 | DOC-009 | Traceability | Обязательно | S35 | NOT_STARTED |
| WS-MVP-12 | DOC-009 | Change Impact | Обязательно | S35 | NOT_STARTED |
| WS-MVP-13 | DOC-009 | Audit History | Обязательно | S35 | NOT_STARTED |
| WS-MVP-14 | DOC-009 | Role-aware access | Обязательно | S35 | NOT_STARTED |
| WS-MVP-15 | DOC-009 | Unified Search | Желательно для Поиск по осно | S35 | NOT_STARTED |
| WS-MVP-16 | DOC-009 | Technical diagnostics view | Желательно для Уполномоченны | S35 | NOT_STARTED |
| WS-MVP-17 | DOC-009 | Portfolio / My Work | Желательно для Пользователь  | S35 | NOT_STARTED |
| WS-MVP-18 | DOC-009 | Extensible artifact types | Обязательно | S35 | NOT_STARTED |
| WS-MVP-19 | DOC-009 | Greenfield/Brownfield/Hybrid support | Обязательно | S35 | NOT_STARTED |
| WS-MVP-20 | DOC-009 | Event notifications | Желательно для Критические | S35 | NOT_STARTED |
| WS-MVP-21 | DOC-009 | UX continuity | После MVP / UX Пользователь  | S35 | DEFERRED (post-MVP) |
| WS-MVP-22 | DOC-009 | Configurable workspace views | После MVP | S35 | DEFERRED (post-MVP) |

## G156 / ADR136 — development host checkpoint2026-11-18

DOC076§3.1/5/7, secrets/runtime separation → ADR136 host binding/freshness/claim/accounting boundaries → candidate_host/composition/account_reader → unit host77 + affected142 + realPG22; локально TESTED, actual topology/mutable config/live/humanG156 NOT VERIFIED.

## G156 / ADR136 — native isolation audit2026-11-18

DOC076§5/7, DOC015§8/9, secrets baseline → actual renderer/mount-namespace digests, selected live+DB policy, auth/model/direct-key/network/log negatives → `test_bifrost_effective_isolation.py`6nativePASS. Inspector Mounts-order defect → reorder+Source regression/host78PASS,fast1390PASS. **Effective-integrity requirement не выполнено:** native admin mutation меняет live/SQLite при unchanged config file/image/inspect; guard enforcement остаётся до key/live. [Отчёт](increments/G02_bifrost_effective_isolation_REPORT.md), G156 OPEN, product/model coverage не повышено.

## G156 / ADR137 — candidate configuration integrity2026-11-18

DOC076§5/7, DOC015§8/9, secrets/runtime boundaries → fresh exact inputs+compiletime route denial+sticky actual file/live/logical SQLite invariants → new integrity.patch/build и host0.2 namespace/health/boot binding. Go8+42normal/racePASS/typedcollisions/WAL/readfailure; native12PASS(file/DB/admin/restart/atomic/proxy/preclaim+settlement/2successfulSSE), legacy65PASS; fast1419PASS. [Отчёт](increments/G02_candidate_configuration_integrity_REPORT.md), G156 OPEN: локальный technicalconditionTESTED не повышает model/profile/live/product coverage и не даёт human approval.

## G02 · 2026-11-18

- S17 / DOC-011 §9 / SEC-003, SEC-004, SEC-012: versioned registry, fresh
  grants, bounded gateway и точный MCP allowlist. Связь с PostgreSQL и
  отрицательными тестами в [отчёте S17](increments/S17_tool_registry_tool_gateway_REPORT.md).
- S20 / DOC-006 §7.2 / DOC-068 v1.2 / DOC-084 v0.2: внутренний signed request,
  nonce и execution assignment boundary. Registry/manifest обновлены по
  scoped одобрению владельца, public contract сохранил прежние версии.
  Runtime подтверждение ADR-129/G-107 остаётся отдельным gate.


### G03 · DOC-001 §3.1 и §3.6 · ADR-234/235

Действие чтения Plan v2 выдает только ссылки на готовое назначение
доверенного Backend. Финальный Gate заново проверяется при первом
защищённом старте. Транзакция связывает событие, проекцию и допущенные
ссылки входа с текущей Activity. Реализация S24/S25 продолжает отдельные
решения и допуски для каждого производного Run.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).


### G03 · S24 · NCP-24

Manager получает точную неизменяемую заявку по Policy, возвращает
решение по её hash и может подтвердить только подготовленного
доменным Backend кандидата в своём Epic. Права нового Run,
лимиты и Readiness Gate проверяются отдельно.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанные-команды-manager).
