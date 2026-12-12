# CONTEXT_HANDOFF — сохранённый checkpoint

## G04 · 2026-12-12 · перенос на main и закрытие review

Ветка `feat/g04-on-main` (worktree `../AI-RES-G04-main`) от `origin/main`
`e6ae45b`, HEAD `3e16f7a`, не запушена, PR нет. S27–S29 перенесены, миграции
0145–0147 от `ac312dc00144`, backend 4706 passed и контракты 87 passed локально,
CRITICAL/HIGH review закрыты (ADR-345). Остаток infra/LLM PoC локально NOT
VERIFIED из-за пароля старого тома Postgres, том не тронут. Следующий шаг:
пуш и PR только по команде владельца, затем Linux CI.
[Паспорт](groups/G04_WORK.md), [review](reviews/G04_2026_12_12_INTEGRATION_REVIEWS.md).

## G03 · Исправление обработки независимого QA · 2026-12-04

После успешного отката Temporal в PR #42 два Linux-прогона застряли
на независимом QA. PostgreSQL-регрессия подтвердила гонку между
проекцией автора и фиксацией finding. Consumer восстанавливает ранее
застрявший QA по точному исходному событию.
Обычный HANDOFF и откат прошли на обоих Linux-прогонах `ef96756`.
Дополнительное падение в ожидании финальной исходной Activity
локализовано отдельно. Терминальный сценарий сохраняет native-сверку
выдачи и выполняется без отдельной смены владельца History.
[Паспорт и доказательства](groups/G03_WORK.md#гонка-обработчиков-независимого-qa--2026-12-04).

На `f5d75a8` оба Linux CI прошли полностью. Полный локальный прогон
выявил слишком короткий суммарный тайм-аут одного HTTP-теста допуска QA.
Сбой воспроизведён контролируемой задержкой. Клиент теста использует
лимит штатного Worker из `Settings`.
[Проверки](groups/G03_WORK.md#регрессия-тайм-аута-http-теста-допуска-qa).

На `29d4f0e` push выявил сбой смены владельца History после доставки
исходной Activity. Фикстура меняет маршрут перед приобретением диапазона
вторым History и записывает фиксированную фазу ошибки.
[Проверки](groups/G03_WORK.md#смена-владельца-history-в-обычном-handoff).

## G03 · Регрессия теста HANDOFF и QA · 2026-12-04

В CI PR #42 откат Temporal прошёл. В тесте HANDOFF проверочное чтение
попадало в окно записи решения Manager по независимому QA. Проверка
теперь привязана к сохранённому решению. Оба варианта HANDOFF и native
скан выполняются после успешной сборки даже при падении соседнего шага.
[Паспорт и доказательства](groups/G03_WORK.md#регрессия-нативной-проверки-handoff-и-qa--2026-12-04).

## G03 DONE · 2026-12-03

S22–S25 **VERIFIED / DONE** в синтетическом техническом объёме. [PR #40](https://github.com/F4nin/AI-RES/pull/40)
влит в `main` (`7796e2e540c19931fefbb0f57aeb804664b257d4`), дерево совпадает с проверенным SHA.
Локальные prerequisites `pre-pr` прошли после продолжения. [Linux CI](https://github.com/F4nin/AI-RES/actions/runs/47195686508) и
[Contracts](https://github.com/F4nin/AI-RES/actions/runs/47195686760) успешны, включая native Temporal, PostgreSQL, Bifrost и
сканы образов. Ускорение CI влито вместе с G03.
Для G05 по-прежнему требуются S28 и S29 из G04. Целевой допуск
CONSULTATION и реального профиля остаётся по NCP-35 и OD-21.
[Паспорт и доказательства](groups/G03_WORK.md).

## G03 · 2026-12-03 · ускоренная доставка

По поручению владельца проверенное разбиение Linux CI перенесено в ветку
G03. Итоговый `backend` требует Core, Bifrost и Native Temporal.
Локальный `pre-pr` — PASS по совокупности проверок после продолжения:
backend 4 514 passed и 4 skipped, инфраструктура 396 passed, LLM PoC
19 passed. Повтор runtime убран из Makefile. G03 IN_PROGRESS до Linux CI.
В первом Linux CI найдено перекрытие импорта в native-фикстуре и 10 HIGH
в системных пакетах четырёх образов. Native-сценарий после исправления
прошёл локально. Обновлённые по ADR-344 образы прошли 18 целевых
runtime-тестов и скан с 0 исправляемых HIGH/CRITICAL.
[Отчёт и журналы](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · 2026-12-03 · защищённое исполнение и координация

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD `96647370e09` и рабочий diff.
NCP-38 проверен на отдельном Worker в защищённом Compose с синтетическим
Gateway и парой PostgreSQL-бюджетов. Дочерняя CONSULTATION и отдельный
QA завершились через native Temporal. ADR-341 закрывает сохранённый DENY,
гонку Result и остановку источника HANDOFF по финальному тайм-ауту.
S22–S25 IN_PROGRESS до Linux CI итогового SHA.
[Проверки и ограничения](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · 2026-12-03 · восстановление после утраты квитанции

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD `96647370e09` и рабочий diff.
Владелец поручил реализовать NCP-36 и NCP-37 в рамках MVP. DOC-091 v1.5
и Manager восстановили PRIMARY в сценарии `REQUIRE_REWORK`. NCP-36
получил native наблюдатель точной попытки, атомарную Backend-сверку и
квитанцию для Plan v2. Координация с открытыми эффектами остаётся на
сверке. Открыты общие gates и включение в штатном защищённом запуске.
G03 IN_PROGRESS. [Проверки](reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## G03 · 2026-12-03 · окончательный отказ Policy по HANDOFF

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD `96647370e09` и рабочий
diff. Закрытие не стартовавшего резерва HANDOFF связано с точным DENY.
PostgreSQL покрыл отзыв grant только у преемника, повтор, откат при сбое
аудита и связанное завершение Task/Operation с QA. G03 IN_PROGRESS.
Открыты тайм-аут источника после передачи, гонка с результатом источника
во время Policy, штатная композиция, NCP-36/NCP-37 и общая приёмка.
[Проверки и ограничения](reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## G03 · 2026-12-03 · регрессии общей приёмки

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD `96647370e09` и рабочий diff.
Исправлены отказ первому входу после смены версии Plan, отзыв Policy
CONSULTATION во время native FINISH и завершение Task после REJECT/DENY.
Есть независимое повторное review и PostgreSQL evidence. Начатый до
этих правок `pre-pr` остановлен на 540 passed. S22–S25 IN_PROGRESS.
Открыты штатная композиция, HANDOFF reconciliation, точный native исход
без Result и PRIMARY-квитанция. Нужны решения NCP-36/NCP-37, завершение
штатных сценариев и общий `pre-pr`/Linux CI итоговой версии.
[Проверки и блокеры](reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md)

## G03 · 2026-12-01 · общая приёмка

Native CONSULTATION и HANDOFF с QA добавлены в Linux CI. Исправлены два точных ожидания
наборов таблиц после миграции 0141. Изолированный dev Compose поднят с
отдельным префиксом `app` и точным доверием API к адресу прокси.
Прошли локальный HANDOFF и 148 runtime-тестов. Полный `pre-pr`
прошёл PostgreSQL и выявил устаревшие Temporal фикстуры. После
исправлений backend покрыт раздельными прогонами. Единый зелёный
`pre-pr`, Linux CI и целевое включение остаются открытыми.
[Проверки](reviews/G03_2026_12_01_ACCEPTANCE.md)

## G03 · 2026-12-01 · NCP-35 · native CONSULTATION

Штатный Worker listener по HTTPS выдаёт принятую проекцию с SQL ACL
живой исходной Temporal Activity. После закрытия этой Activity PostgreSQL
всё ещё разрешает точную проекцию. Ответ по HTTPS становится 404.
CONSULTATION использует одну History и отдельный сценарий Compose.
[Проверки и ревью](reviews/G03_2026_12_01_NATIVE_CONSULTATION.md)


## G03 · 2026-12-01 · NCP-35 · отзывный допуск CONSULTATION

Миграция 0141 применяет операторский ACL к точному тексту и всем ссылкам.
Операторская запись и отзыв привязаны к scoped login и активной MFA.
После native FINISH Backend сверяет прежний ACL ID в новой транзакции.
Сквозной native CONSULTATION подтверждён следующим срезом. Целевое
включение остаётся открытым.
[Проверки и ревью](reviews/G03_2026_12_01_CONSULTATION_DISCLOSURE_ACL.md)


## G03 · 2026-12-01 · DELEGATED_SUBTASK · точный одобренный PlanItem

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Добавлена штатная привязка заявки к неизменяемому одобренному PlanItem.
Backend вычисляет исходную Task при записи плана. Штатный Manager
материализует производную Task под ролью `ai_res_platform_api`.
Подготовка, exact reservation, Gate и Policy admission прошли
локальный PostgreSQL-сценарий. [ADR-334](ARCHITECTURE_DECISION_LOG.md#adr-334--привязка-delegated_subtask-к-одобренному-planitem)

Штатная CONSULTATION выдача ждёт отдельного актуального ACL текста и
ссылок. Предложена отзывная точная запись Policy. Полный `pre-pr`,
Linux CI и общая приёмка S22–S25 открыты.

## G03 · 2026-12-01 · NCP-35 · остановка и перезапуск History

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Native HANDOFF проверяет подтверждённую остановку History, отказ
через Temporal Frontend во время простоя, нового владельца на том
же адресе и отклонение прежнего окна до истечения. Новое окно
подтверждается на той же Activity. Точный повтор Native HANDOFF
прошёл целиком. Первый прогон итогового образа прошёл проверку
перезапуска и остановился на тайм-ауте Manager QA.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_RESTART.md)

Штатная выдача выключена. Для CONSULTATION остаются штатная ACL
проекции и точных ссылок, целевая модель часов и сквозной сценарий.
Для DELEGATED_SUBTASK остаётся доверенная связь заявки и одобренного
PlanItem. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · повторное наблюдение через Temporal Frontend

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Тестовый Backend использует один mTLS-клиент Temporal Frontend.
После управляемой смены владельца тест проверяет отказ старого окна
и повтора открытия. Свежая пара подтверждается на новом владельце
и после возврата обратно. Полный native HANDOFF прошёл.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_ROUTE.md)

DOC-015 §11.7 определяет текущий Compose MVP как одноузловой.
В приоритете закрытый отказ и восстановление после рестарта
в существующей топологии. Для CONSULTATION остаются штатные ACL,
часы и сквозная выдача. Для DELEGATED_SUBTASK остаётся доверенная
связь заявки и одобренного PlanItem. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · RangeID в PostgreSQL

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Приватное наблюдение получает действующий RangeID из строки
Temporal PostgreSQL под `FOR SHARE`. Штатная SQL-реализация
`AssertShardOwnership` для прочих вызовов сохраняется. Native fixture
обращается прямо к прежнему адресу после передачи шарда.
Native HANDOFF прошёл, прежний владелец вернул `ShardOwnershipLost`.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_PERSISTED_RANGE.md)

Штатный маршрут выключен. Для CONSULTATION остаются автоматическое
переключение Frontend, условия часов, штатная ACL и сквозной сценарий.
Для DELEGATED_SUBTASK остаётся доверенная связь заявки и одобренного
PlanItem. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · предел окна Backend

`AI-RES-G02`, `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Настроенный Worker listener требует отдельное окно до 5 секунд.
Оно ограничивает оба History RPC и повторную транзакцию ACL.
Истечение закрывает выдачу и освобождает блокировки. PostgreSQL
и быстрые проверки прошли.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_WINDOW_LIMIT.md)

Штатный маршрут выключен. Для CONSULTATION остаются штатная ACL,
параметр окна для целевой среды, автоматический failover, проверка часов
и сквозная выдача. Для DELEGATED_SUBTASK остаётся получение точной
доверенной привязки заявки к одобренному PlanItem при создании Task.
S22–S25 ждут общей приёмки. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · перенос между History-процессами

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Native HANDOFF проверяет принудительную передачу lease второму
History-процессу. В PostgreSQL меняются адрес владельца и RangeID.
Новый владелец отклоняет подтверждение старого окна до его дедлайна
и подтверждает свежую пару для той же Activity. Полный native HANDOFF
прошёл на повторе после сбоя в проверке QA.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_PEER.md)

Штатный маршрут выключен. Для активации остаются автоматическая
перемаршрутизация Frontend при failover, проверка старого владельца,
модель часов целевой среды, штатный ACL и тайм-ауты, сквозной
CONSULTATION, `pre-pr` и Linux CI.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · повторное получение History shard

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Native HANDOFF проверяет `CloseShard`, увеличение сохранённого
`RangeID`, отказ по старому окну до его дедлайна и успешное
подтверждение свежего окна той же попытки. Native HANDOFF прошёл.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_SHARD_RANGE.md)

Штатный маршрут выключен. Для активации остаются межпроцессный
failover, модель часов целевой среды, штатный ACL и тайм-ауты,
сквозной CONSULTATION, `pre-pr` и Linux CI.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · отмена окна при уведомлении часов

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Каждое окно тестового History привязано к одному Linux timerfd.
Доставленная ядром отмена, истечение таймера или ошибка закрывает
окна этого поколения. Повторное создание таймера открывает новое
поколение. Linux-тесты и native HANDOFF прошли.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_CLOCK_WATCH.md)

Штатный маршрут выключен. Для активации остаются проверенная модель
часов в целевом окружении, реальный failover, штатные тайм-ауты и ACL,
сквозной CONSULTATION, `pre-pr` и Linux CI.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · одноразовый допуск открытия

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Frontend использует подписанный ID окна как одноразовый nonce
существующего auth-control. Открытие в History проходит после
фиксации nonce в PostgreSQL. Приватный internode-вызов ограничен
одной отправкой, включая смену адреса shard. Native HANDOFF и
12 тестов PostgreSQL прошли.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_OPEN_ADMISSION.md)

Следующий шаг — доказать непрерывность времени окна. Открыты
физический failover в native-стенде, штатные тайм-ауты и ACL,
сквозной CONSULTATION, `pre-pr` и Linux CI.
Штатный маршрут выключен. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · окно на стороне History

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Первый подписанный вызов открывает окно для точной попытки и поколения
History shard. Второй подтверждает его однократно. Поздний heartbeat и
повтор открытия в том же процессе окно не продлевают.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_WINDOW.md)

Штатный маршрут выключен. Открыты защита от повтора открытия после
переноса или рестарта процесса и обнаружение скачков часов между
вызовами. Штатная конфигурация окна, ACL и сквозной native
CONSULTATION открыты. `pre-pr` и Linux CI открыты.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · подписанный путь Backend → History

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Добавлен Backend-клиент точной попытки. Тестовый Frontend проверяет
mTLS observer и подписанный запрос, затем получает один признак
от History. Штатный runtime сохраняет закрытый маршрут.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_TRANSPORT.md)

Далее — доказательство непрерывности окна, настройка совместимого
тайм-аута, штатная ACL и сквозной native CONSULTATION. Промышленное
подключение и доставка не выполнялись. `pre-pr` и Linux CI открыты.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · чтение точной квитанции в Backend

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Миграция 0140 связывает native start из неизменяемой квитанции с точной
разрешённой проекцией. Backend получает поля в транзакции действующего
допуска, очищает временное значение и передаёт типизированную квитанцию
только наблюдателю. Legacy-квитанция и старая схема закрывают выдачу.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

Далее — приватный авторизованный транспорт Backend → native History,
непрерывность окна, штатная ACL и сквозной native CONSULTATION.
Штатный маршрут выключен. `pre-pr` и Linux CI открыты.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · маршрутизация в History shard

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Добавлен внутренний History-вызов для точной попытки. Положительный
ответ использует lease, часы и владение того же shard. Ответ содержит
один бит. Вызов включён только в `temporal_postgres_probe`.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_ROUTING.md)

Далее — приватный Backend-адаптер с разрешением по точной
сохранённой квитанции, гарантия непрерывности окна, штатная ACL
и native CONSULTATION. Сквозная приёмка, `pre-pr` и Linux CI открыты.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · квитанция точного native start

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Принятый History start проходит внутри Temporal до защищённой
регистрации и вместе с digest сохраняется миграцией 0139.
Роль, сигнатура SQL и Worker SDK сохраняют совместимость.
Штатный rollout требует БД → Backend → совместимые Matching/Frontend.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

Далее — приватный авторизованный вызов из Backend в текущий History shard
по сохранённой квитанции, гарантия непрерывности окна, штатная ACL
и native CONSULTATION. Маршрут выдачи выключен. `pre-pr` и Linux CI
открыты. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · чтение в Temporal History

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Добавлен приватный Go reader под Workflow lease и с подтверждением
владения shard. Он сверяет точный native start, состояние и дедлайны.
Backend требует запас до native-таймера и отклоняет выдачу, если
процесс допуска вышел за монотонное окно. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_READER.md)

Далее — зафиксировать start request ID и Stamp на принятом старте
и связать с квитанцией, подключить узкий авторизованный вызов из
Backend, доказать непрерывность окна при смене владельца и часов.
Штатный ACL-адаптер, сквозной native CONSULTATION, `pre-pr` и Linux CI
открыты. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 · финальное наблюдение после ACL

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Backend проверяет ту же native-попытку до и после транзакции,
которая подтверждает ACL, grant и проекцию. Оба наблюдения
вне транзакции. Отрицательный ответ, сбой или истечение срока
останавливают выдачу. Проверено в PostgreSQL с тестовым наблюдателем.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FINAL_OBSERVATION.md)

Штатный маршрут закрыт. Следующий срез по ADR-333 — приватный
native-адаптер с неизменяемой идентичностью попытки и проверками
закрытия, отмены и истечения. Штатный ACL-адаптер, сквозной
native-прогон, общий `pre-pr` и Linux CI открыты.
G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · свёртка Task и Operation при HANDOFF

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
Свёртка Operation отклоняет второй стартовавший HANDOFF и оба
направления цепочки, даже если у Task есть причинно подтверждённое
событие завершения. Существующая защита Task покрыта отдельными
регрессиями. [Ревью и evidence](reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

Следующий срез — NCP-35, доказательство активности точной попытки
CONSULTATION в native Temporal с финальной проверкой закрытия.
Общая приёмка и Linux CI открыты. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · неоднозначный и цепной HANDOFF перед QA

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
QA-вход проверяет единственность стартовавшего преемника до выбора
Context и отклоняет цепочку HANDOFF. Native HANDOFF проверяет
штатное завершение одношагового сценария и отказ селектора для двух
преемников и цепочки. Негативная свёртка Task/Operation для этих
двух исторических проекций остаётся открытой.
[Ревью и evidence](reviews/G03_2026_12_01_HANDOFF_QA_LINEAGE.md)

NCP-35 открыт. Уточнено по исходникам v1.29.7, что для проверки
требуется прямое подтверждение точной попытки в native Temporal.
Общая приёмка и CI открыты. G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · NCP-35 и порядок блокировок HANDOFF

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
В NCP-35 Backend вызывает наблюдение точной попытки вне транзакции,
затем повторно проверяет grant, ACL и локальное состояние.
Локальный срез проверен. Маршрут остаётся выключенным до появления
точного native-доказательства текущей попытки и рабочего ACL-адаптера.
Проверен порядок блокировок первого входа HANDOFF при конкуренции
с отменой. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_LIVENESS.md)

Далее — native-проверка точной неизменяемой попытки по ADR-333.
Независимые остатки — два преемника и цепочки HANDOFF.
G03 остаётся IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## G03 · 2026-12-01 · G-161 и решения ADR-333

Рабочая папка `AI-RES-G02`, ветка `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
G-161 реализован и проверен локально. Доверенный approval-конфиг
включает обязательный QA только для назначенного Plan v2. Точный
Manager assignment получает QA-действие при создании Operation.
Старые назначения проверяются при попытке создать QA и при обработке
уже диспетчеризованного QA. Native HANDOFF использует действие,
полученное в штатной транзакции создания Operation.
[Проверки и ревью](reviews/G03_2026_12_01_G161_REVIEWS.md)

По ADR-333 разрешена разработка узкого native liveness для NCP-35,
техническая приёмка G03 идёт с тестовым Gateway. Отдельная реальная
проверка требует допуска OD-21. G03 и S22–S25 остаются IN_PROGRESS /
IMPLEMENTATION NOT VERIFIED. Далее NCP-35, остаток HANDOFF и общая
приёмка. Порядок Git-доставки указан в прежнем handoff.

## G03 · 2026-12-01 · G-160

`AI-RES-G02`, `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
**G-160 закрыт локально**, G03 и S22–S25 остаются
**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.

Обе команды записи checkpoint собственного Run проходят в
`RESULT_SUBMITTED`, `VALIDATING`, `REVIEW_PENDING` при точном результате,
действующих grant и текущей попытке. После security review выделена
отдельная авторизация записи. Замечания code review закрыты синхронной
фиксацией родительского checkpoint и совместимым обновлением provision.
На native-запуске с опросом host Activity штатно завершилась после проекции.
Дополнительно проверены поздний результат отменённого источника и неверные
causation event и assignment при свёртке Operation.

Локальные результаты, команды и ограничения в [отчёте G-160](reviews/G03_2026_12_01_G160_REVIEWS.md).
Остаются два преемника, цепочки, порядок блокировок и общая приёмка G03.
Для соответствующих сценариев нужны решения владельца по NCP-35, OD-21
и G-161. Порядок Git-доставки указан в записи ниже.

## G03 · 2026-12-01 · конец дня, ADR-332

Рабочая папка `AI-RES-G02`, ветка `feat/g03-worker-execution`, изменения
не закоммичены (commit/push — только по просьбе владельца). Группа и S22–S25
— IN_PROGRESS, IMPLEMENTATION NOT VERIFIED.

**Сделано в этой сессии:** Operation SUCCEEDED после HANDOFF на native
(`plan_completion.py`); отложенные прокси `deferred_manager_readiness.py`
(readiness, readiness input, worker review); настоящая активность Manager
по готовности QA, включая преемника HANDOFF (`manager_readiness_input.py`,
`_handoff_successor`); QA-Run готовит страница host и исполняет
`Probe.run_qa` через настоящий путь Worker; ревью QA и автора — настоящие
активности (`ManagerWorkerReviewReasoning`, тестовый Gateway); снятие
BLOCKED/QUEUED-резервов (`worker_handoff_transfer.py`); отрицательные
случаи Task completion (кандидат стартовал и отменён; преемник derived).
Лимит `docker compose run` для `--handoff` — 360 с.

**Принятые решения (ADR-332):** F2 принят как риск; G-160 — целевое решение
после security-review; цепочки A→B→C — ограничение MVP.

**Evidence:** native `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` — 1 passed, 128 с;
PG (test_worker_coordination, test_plan_qa_execution, test_manager_readiness_control, `-k "not native"`) — 50 passed;
`make pre-push-fast infra-scan-secrets` — 2402 passed, 0 находок.

**Следующий шаг:** G-160 (security-review → реализация → проверка цикла
host с опросом), затем негативные тесты (два преемника, цепочки, поздний
результат отменённого источника, негативы свёртки Operation, порядок
блокировок), `make pre-pr`, независимое review, Linux CI, итоговый отчёт.
Ждут владельца: NCP-35, OD-21, G-161 (где проверять флаг QA-действия).

## G03 · 2026-11-30 · ADR-331

Guard завершения Task для HANDOFF реализован по решению владельца;
native HANDOFF с независимым QA — 1 passed. Открыты: снятие
неиспользованных резервов, отрицательные PG-тесты guard, Operation на
native, штатный host QA, pre-pr, Linux CI, NCP-35, OD-21.
[ADR-331](ARCHITECTURE_DECISION_LOG.md), [ревью](reviews/G03_2026_11_29_REVIEWS.md).

## G03 · 2026-11-29 · пауза после ADR-330

По поручению владельца разработка приостановлена до возобновления.
Группа и S22–S25 остаются IN_PROGRESS. Рабочая папка `AI-RES-G02`,
ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочими изменениями.

Последняя проверенная точка: HANDOFF на native Temporal прошёл
до REVIEW_PENDING и подписанного чтения Manager с точным планом
независимого QA. Native Compose — 1 passed, быстрые проверки —
2395 passed, сканирование секретов — 0 находок. Общий pre-pr и
Linux CI итогового SHA открыты.

Точка возобновления — штатная постановка независимого QA для
преемника HANDOFF и решение Manager. Отдельно открыты native
recovery, liveness CONSULTATION и материализация DELEGATED_SUBTASK.
[Сводка всей работы и условия возобновления](groups/G03_WORK.md#пауза-по-поручению-владельца--2026-11-29).

## G03 · 2026-11-29 · ADR-330

S24 проверяет обработку результата преемника HANDOFF до
REVIEW_PENDING и чтение назначенным Manager через DOC-091 HTTPS.
Проверены отзыв Policy, чужие Result ID и Workflow Run, повтор
проекции и план независимого QA. Открыты запуск QA через штатный
Backend host, решение Manager, native recovery и остальные ветки S24.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-329

S24 проводит преемника HANDOFF через штатный WorkerReasoning,
LangGraph и защищённый checkpoint API. В checkpoint остаётся только
ID результата, второй вход возвращает ту же квитанцию. Исходный токен
не получает checkpoint преемника. Вызов модели имитируется через
LLMGatewayPort. Открыты штатный producer и Backend execution host,
native recovery, Manager/QA, CONSULTATION и DELEGATED_SUBTASK.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-328

Native HANDOFF подтверждает отмену источника и запись результата
преемника через закрытый DOC-088. При повторе получен прежний ID.
PostgreSQL содержит один результат и одно событие Outbox. В истории
Temporal проверена квитанция из двух ID и replay. Остались штатная
сборка producer и Worker host, native recovery после сбоя Activity,
приёмка результата Manager/QA, CONSULTATION и DELEGATED_SUBTASK.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-327

S24 подтвердил первый вход преемника HANDOFF через закрытый Worker
Platform HTTPS на native Temporal. Хеш токена исходной Activity
получил HTTP 404, преемник остался WAITING_FOR_GATE. Его точная
попытка получила вход и повторила запрос с новой подписью. Парные
резервы и адресная остановка источника проверены в том же сценарии.
Открыты штатный producer, итоговый результат преемника, native
CONSULTATION и материализация DELEGATED_SUBTASK.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-326

Защищённый Compose-прогон подтвердил передачу HANDOFF на подготовленном
Plan v2. Подписанный первый вход запускает преемника и резервирует
бюджет продукта и Run. Native фиксирует остановку точной исходной
Activity, Outbox завершает её доменной записью CANCELLED.
Исправлена совместимость patch marker с закреплённым frontend.
S24 остаётся IN_PROGRESS. Открыты штатная композиция сценария,
native CONSULTATION и материализация связи DELEGATED_SUBTASK.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-325

В S24 Plan сохраняет новый wake во время Activity преемника и
после сбоя снова читает назначение для ещё живого исходного Run.
Подтверждённая остановка имеет приоритет над чтением и оценкой.
Native frontend принимает новый marker. Его нужно обновить до
Manager Workflow. Следующий шаг — защищённый сквозной HANDOFF
с первым входом, бюджетом, адресной доставкой остановки и
доменным подтверждением.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-324

В S24 истёкший Policy binding незапущенного HANDOFF больше не
удерживает резерв источника при новой подписанной заявке.
Старое назначение отклоняется, для новой попытки требуется собственный Gate.
PostgreSQL проверяет резерв бюджета продукта и Run после передачи
полномочий, смену Activity attempt и отзыв grant. Следующий шаг —
повтор HANDOFF после отказа уже запланированной Activity преемника
и сквозной прогон на защищённом стеке.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-323

В S24 HANDOFF wake может разбудить активный Plan v2 до окончания
таймера координации. При совместной активации wake имеет приоритет.
Native принимает новый patch marker вместе с существующей командой
таймера. Перед развёртыванием Workflow обновляется native frontend.
Дальше — Policy/lease и бюджет преемника, затем защищённый сквозной
HANDOFF с подтверждённой отменой источника.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#handoff-во-время-таймера-координации).

## G03 · 2026-11-29 · ADR-322

В S24 после исчерпания первого чтения из-за временной ошибки или
тайм-аута сохраняется возможность одного чтения по тому же wake и
источнику. Manager и native frontend используют имеющиеся проверки
DOC-089 и повторно подтверждают право планирования.
При обновлении сначала подготовить native frontend и Manager Activity
workers, распознающие `/2`. Следующий шаг — обработка wake во время
координационного таймера и проверка срока Policy и lease, затем
позитивный HANDOFF через защищённый native стек.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-321

Защищённый dispatcher доставляет HANDOFF через существующую подписанную
аренду Outbox. 0137 привязывает маршрут к namespace и точному назначению.
Frontend выводит факт остановки из ActivityTaskCanceled. Backend сохраняет
CANCELLED, событие и аудит после точной проверки. Поздний факт возвращает
команду из карантина один раз и инвалидирует предыдущую аренду.

При развёртывании порядок migration → listener/native authorizer →
dispatcher. Позитивная сквозная проверка HANDOFF на защищённом стеке
ещё нужна. Штатное создание HANDOFF выключено до этой проверки и
закрытия восстановления wake и бюджета. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-320

Владелец утвердил DOC-068 v1.18 и один узкий EXECUTE для нативного
HANDOFF. 0136 и подписанный auth-control сверяют Outbox, назначение,
источник и последнюю выданную Activity. Go frontend использует
cancel identity, историю и точный Scheduled Event ID. Пустой heartbeat
отозванного источника имеет отдельную проверку.

Открыты включение защищённого маршрута Outbox, запись
`worker_run.cancelled` по подтверждённому исходу, восстановление wake,
общий бюджет и позитивный сквозной native HANDOFF. Публикация выключена.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-319

Продолжение внутри G03 поручено владельцем без отдельных команд на
каждый этап. Backend разрешает исходную Activity по сохранённому HANDOFF,
формирует минимальный сигнал точного Plan Workflow Run, а Workflow
отменяет только активный handle источника и ждёт подтверждение.

Следующий срез по S24 включает допуск защищённой команды Outbox,
проверку native scheduled event ID и исход остановки. После отзыва
grant существующая heartbeat-проверка требует живой grant и
блокирует доставку отмены Worker. Общий dispatcher сохраняет команду в Outbox до подключения адресной
доставки. На допуск роли запрошено отдельное решение.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-318

Активный Plan Workflow читает точное назначение по сохранённому wake и
запускает одного преемника через существующую Worker Activity. Temporal
проверяет подпись и привязку через Backend и 0135. Новый Backend требует
подтверждение новой SQL-проверки даже на смешанных версиях.

Штатная публикация HANDOFF выключена. Для включения остаются адресная
отмена источника по уже атомарно сохранённой команде первого входа,
восстановление после пропущенного lookup, общий бюджет и полный
native позитивный сценарий. Координационный таймер может задержать
активное чтение до 30 секунд. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · 2026-11-29 · ADR-317

По согласованию владельца DOC-089 v1.3 и миграция 0134 добавили
подписанное чтение HANDOFF по точным wake и исходному Run. Несовпавший
селектор возвращает WAITING. Штатный Workflow сохраняет прежнее
поведение. Дальше подключение активной обработки и запуска, отзыв
и подтверждение адресной отмены, восстановление истёкшего допуска.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#точное-чтение-преемника-по-wake).

## G03 · 2026-11-29 · ADR-316

Backend scanner регистрирует точный HANDOFF dispatch в той же Plan
Operation по явному режиму. Штатные read и wake находят его. Worker
Host оставляет режим выключенным, пока активный Workflow не умеет
адресно принять преемника. Далее восстановление срока, live Temporal
и адресная отмена источника. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#публикация-назначения-преемника-handoff).

## G03 · 2026-11-29 · ADR-315

PostgreSQL и Backend по существующему DOC-088 подтверждают первый вход
точного преемника HANDOFF. Отложенный триггер требует атомарного факта
передачи и ожидающей адресной отмены. Сканер назначения ещё закрыт для
HANDOFF. Дальше публикация и восстановление, сквозной Temporal и
подтверждение остановки источника. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#защищённый-первый-вход-handoff).

## G03 · 2026-11-29 · ADR-314

После записи HANDOFF существующие SQL-маршруты повторного входа и
бюджета используют сохранённый факт передачи и полномочия преемника.
Native первый вход и фоновый сканер закрыты. Перед включением нужны
точная native выдача первого входа, согласование его финальной проверки
с пост-стартовыми сроками, восстановление резерва и адресная отмена.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-преемника-после-передачи-handoff).

## G03 · 2026-11-29 · ADR-313

Команда первого старта HANDOFF записывает старт, отзыв grants источника,
переход в CANCEL_REQUESTED, адресный Outbox и аудит в общей транзакции.
PostgreSQL-сценарий не имитирует доставку Temporal. Для активации нужны
отдельная пост-стартовая авторизация преемника, доставка отмены по точному
assignment и восстановление при истечении допуска.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарная-передача-при-первом-старте-handoff).

## G03 · 2026-11-29 · ADR-312

Binder сохраняет точный отдельный допуск Policy для HANDOFF и audit.
Проверяет назначение и полномочия readiness до и после обращения к Policy.
Миграция 0131 сохраняет RLS и состав grants. Запуск HANDOFF по обычному
или native пути закрыт. Дальше атомарный первый старт с отзывом источника,
восстановление при истечении допуска и публикация точной команды отмены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-policy-для-точного-резерва-handoff).

## G03 · 2026-11-29 · ADR-311

Checkout `AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
Plan Workflow запускает оценку HANDOFF через существующие Activity
во время исходной Worker Activity. Digest-only lookup и общий набор
оценённых входов защищают от повторного платного вызова. Поддержаны
потеря квитанции и ограниченный повтор preflight. Открыты отдельный
Policy binding, первый старт, отзыв источника и адресная отмена.
Новый marker требует обновлённого native валидатора до Python runtime.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#оценка-handoff-во-время-исходной-activity).

## G03 · 2026-11-29 · ADR-310

Checkout `AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
DOC-089 подписанно выдаёт точный вход оценки HANDOFF в opt-in
конфигурации и принимает оценку по её свежему digest с отдельной
Policy. Закрыты legacy-обход и повтор Context прежнего резерва.
Проверено Backend HTTP → запись → отдельный Gate.
Открыты автоматический запуск assessment в Temporal во время
исходной Activity, Policy binding, атомарная передача и адресная
отмена. NCP-35 ждёт ACL и отдельного native liveness.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанная-оценка-преемника-по-doc-089).

## G03 · 2026-11-29 · ADR-309

Ветка `feat/g03-worker-execution`, checkout `AI-RES-G02`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
Сканер Backend оценивает точный резерв HANDOFF после актуальной оценки
Manager по собственному Context. Проверены отдельный READY и lease,
отказ чужому/заменённому резерву и повторы технической ошибки и истёкшего
lease. Источник остаётся RUNNING. Runtime вход новой оценки в штатном
назначенном DOC-089, Policy binding, атомарная передача и native отмена
остаются открытыми. NCP-35 ждёт отдельного native liveness и ACL.
G03 **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#отдельный-readiness-gate-преемника-handoff).

## G03 · 2026-11-29 · ADR-308

Checkout `AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
Backend резервирует точного подготовленного преемника HANDOFF в
той же Task и Plan Operation в явно включённой конфигурации. Сверены
самостоятельные Context, grant и budget, утверждённые критерии, связь
источника с назначенным Workflow Run. Сохраняются источник и его grant.
Следующий срез покрывает отдельный Gate и Policy binding, supersession,
атомарный первый старт и отмену исходной Activity после commit.
По NCP-35 остаются ACL и согласование отдельного native liveness.
G03 остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#резервирование-преемника-handoff).

## G03 · 2026-11-29 · ADR-307

Checkout `AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
Manager Runtime передаёт проверенное распоряжение HANDOFF через
существующий подписанный Activity. Положительное мнение разрешается
только доверенным маршрутом, выключено по умолчанию. PostgreSQL
подтвердил отказ при недоступном преемнике с сохранением Run и grant.
Temporal dev-server подтвердил replay и историю без содержимого.
Следующий срез реализует защищённое назначение преемника в той же
Task и Operation, собственный Gate и атомарный первый старт.
G03 остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#формирование-распоряжения-handoff-в-manager-runtime).

## G03 · 2026-11-29 · ADR-306 и native liveness

Checkout `AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.
DOC-090 v1.2, Backend и клиент подписывают и проверяют
`CANCEL_ON_SUCCESSOR_START` для одобренного HANDOFF. Исходник
RUNNING и действующий grant сохранены при недоступном преемнике.
Положительный путь требует отдельного согласованного Gate,
назначения в той же Operation и атомарной передачи с адресной отменой.

Для NCP-35 действующий `boundRunStatusOnly` намеренно исключает
PendingActivities. Запрошено решение владельца об отдельном native
действии, которое возвращает единственный признак текущей попытки.
Права действующего observer и Worker остаются прежними. Группа
**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#подписанное-распоряжение-handoff).

## G03 · 2026-11-29 · ADR-304/305

Checkout `AI-RES-G02`, `feat/g03-worker-execution`, базовый
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
В S24 Manager Runtime формирует подписанный выбор проекции
по DOC-091 v1.4. Владелец утвердил узкий EXECUTE, закреплённый
DOC-068 v1.17 и Alembic 0130. DOC-088 v0.2 содержит подписанное
чтение. Сконфигурированный HTTP listener проверен с PostgreSQL,
тестовыми Policy, моделью и liveness. Дедлайн и grant повторно
сверяются перед выдачей. Маршрут по умолчанию выключен.

**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** Для активации Worker
нужны рабочий ACL adapter и подтверждение живой попытки в native Temporal,
включая закрытие или timeout до появления новой квитанции. После этого
нужен сквозной native приёмочный тест и подключение результата к
правильной исходной обработке Worker. Положительный HANDOFF (NCP-34),
модельный допуск и общая приёмка остаются открытыми.
[Срез S24](increments/S24_manager_worker_coordination_REPORT.md#выбор-manager-и-выдача-консультации).

## G03 · 2026-11-29 · ADR-303 · подписанный выбор проекции

Владелец утвердил сохранение выбора NCP-35 в существующем подписанном
решении Manager. В рабочем diff `AI-RES-G02`, `feat/g03-worker-execution`
на HEAD `9664737`, DOC-091 v1.3 и Backend связывают выбор и digest
с точным CONSULTATION, неизменяемым Result и Gate. DOC-091 v1.2
сохранён. Миграций и новых прав записи нет. Следующий срез NCP-35 —
формирование выбора в Manager Runtime и защищённая выдача по DOC-088
только живой исходной Activity после проверки точного события принятия и
актуального ACL. G03 остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
[Проверки и границы](increments/S24_manager_worker_coordination_REPORT.md#подписанный-выбор-проекции-консультации).

## G03 · 2026-11-29 · ADR-301/302

Checkout `AI-RES-G02`, ветка `feat/g03-worker-execution`, базовый HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff сохранён.
В S24 подтверждено штатное принятие CONSULTATION до Outbox. Событие несёт
идентификаторы и статус. В S25 проверено восстановление после потери ответа
Manager и позднего завершения Operation, повторы модели отсутствуют.
Изменения используют прежние схемы и миграции. Выполнены изолированные
PostgreSQL и Temporal dev server тесты с replay и независимое review дельт.
Основной checkout `AI-RES` и его изменения G02 сохранены.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#принятие-результата-консультации-и-outbox) ·
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#восстановление-review-при-отложенном-завершении-operation).

**G03 IN_PROGRESS.** Следующий срез NCP-35 требует точного сохраняемого
допуска Manager к выбранной версии проекции и подписанного чтения
DOC-088 для живого исходного Worker. На этом checkpoint требовалось
согласовать формат выбора. Решение владельца и реализация приведены в ADR-303. Положительный HANDOFF по NCP-34, точный
модельный допуск и общая приёмка S22–S25 остаются открытыми.

## G03 · ADR-298 · назначенный coordination Run

Рабочий checkout `AI-RES-G02`, `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` плюс рабочий diff.
Для заранее подготовленного одобренного кандидата Backend связывает заявку,
решение Manager, новый purpose-bound Gate, отдельный Allow Policy,
назначение дочерней Plan v2, подписанный READ_INPUT и бюджет модели.
PostgreSQL подтверждает назначенный старт CONSULTATION и отказы.
Прямой сценарий DELEGATED_SUBTASK использует подготовленную связь Task.
Владелец утвердил бизнес-семантику NCP-34 для положительного HANDOFF.
Для NCP-34 выбран технический подход с явным решением Manager, отзывом
полномочий при старте преемника и адресной отменой исходной Activity.
Открыты версионирование контрактов, реализация и приёмка.
Владелец утвердил состав результата CONSULTATION и подписанное чтение
живой исходной попыткой по NCP-35. Открыты версия DOC-088, реализация
и security acceptance. Общая приёмка требует
проверить сквозную доставку результата и предусмотренный модельный допуск.
Цели локального `pre-pr` выполнены на одном срезе в двух запусках.
Backend дал 4 378 passed, остальные цели после восстановления Caddy
завершились с exit 0, включая 148 live runtime и 19 no-paid PoC.
Linux CI итогового SHA остаётся частью приёмки.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#назначенный-запуск-в-дочерней-plan-v2).

## G03 · ADR-297 · проверка первого старта

Текущая ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff. Перед
первым стартом S24 проверяется и удерживается текущая authority источника.
Обычный native-путь исключает Run с сохранённой Manager reservation.
Следующий срез S24 — положительное native назначение и READ_INPUT,
привязанные к точному coordination purpose, обязательному Gate и Policy.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-при-первом-старте).

## G03 · ADR-296 · допуск производного WorkerRun

`feat/g03-worker-execution`, worktree `AI-RES-G02`, HEAD `9664737` и локальный diff.
Настроенный Backend подбирает уже подготовленного кандидата из сохранённого
решения Manager и exact Gate/grant/budget, отдельно вызывает Policy и пишет
binding. Проверена гонка отзыва полномочия и Backend revalidation Gate.
Открыты штатная подготовка кандидата, native dispatch и защищённый READ_INPUT
для coordination purpose, живой маршрут и общая приёмка. **G03 IN_PROGRESS.**
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-подготовленного-производного-workerrun).

## G03 · ADR-295 · решение Manager по координации

`feat/g03-worker-execution`, worktree `AI-RES-G02`, HEAD `9664737` и локальный diff.
Настроенная Activity рассматривает `PENDING` через DOC-090 и заданный Gateway.
Тесты используют синтетическую модель, PostgreSQL подтверждает запись
подписанных REJECT и APPROVE. История Temporal содержит только ссылки и статус.
Открыты штатное подключение модельного маршрута, завершение положительного
сценария от отдельного гранта и Gate до результата производного Run,
и общая приёмка G03. **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#решение-manager-по-заявке-координации).

## G03 · ADR-294 · доставка и чтение статуса координации

`feat/g03-worker-execution`, worktree `AI-RES-G02`, HEAD `9664737` и локальный diff.
S24 включает tenant-scoped scanner, подтверждение доставки и точный
Temporal signal. Manager может прочитать статус во время Worker Activity
и после её завершения. Дубликаты подавляются, временная недоступность
перепроверяется в пределах текущего бюджета. **G03 IN_PROGRESS.**
Открыты содержательное рассмотрение `PENDING`, штатный допуск профиля и
бюджета, интеграционная приёмка native server и общие gates.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#доставка-уведомления-и-чтение-статуса-координации).

## G03 · ADR-293 · назначенная семантическая оценка Readiness

`feat/g03-worker-execution`, worktree `AI-RES-G02`, HEAD `9664737` и локальный diff.
Task с доступным NCP-32A входом может быть оценена настроенным Manager Runtime.
Workflow передаёт ссылки и digest, Activity повторно сверяет вход, LangGraph
выдаёт typed opinion через Gateway, Backend принимает решение по DOC-089.
Профиль, классификация, egress и бюджет должны поступить от доверенной композиции.
Открыты доставка и обработка coordination, приёмка полного native/runtime пути,
восстановление после длительной недоступности без wake и групповые gates.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[ADR-293 и проверки](increments/S22_readiness_gate_REPORT.md#назначенная-оценка-readiness-в-manager-runtime).

## G03 · ADR-292 · Завершение после REWORK

`feat/g03-worker-execution`, worktree `AI-RES-G02`, базовый HEAD `9664737` и локальный diff.
В S25 принятая итоговая попытка завершает Task и Plan Operation после сверки
всей цепочки REWORK, исходных независимых QA FAIL и итогового QA PASS.
Точные повторы исторических команд проверяют причинность и действующую Policy.
При потере ответа Activity Temporal возвращает уже записанное терминальное состояние
той же Operation после read-only перепроверки.

**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** Открыты штатные Manager
Activities для readiness/coordination, решение о purpose-bound профиле и бюджете,
и общий набор приёмки. Случай, когда платный PRIMARY review записан, но фоновый
consumer ещё не завершил Operation к перепроверке, остаётся открытым.
[Отчёт ADR-292](increments/S25_independent_qa_rework_REPORT.md#завершение-task-и-plan-после-rework).

## G03 · ADR-291 · независимая фаза readiness для QA

`feat/g03-worker-execution`, worktree `AI-RES-G02`, HEAD `9664737`.
Настроенный backend выдаёт отдельный NCP-32A вход после сохранения результата
текущей попытки автора. QA producer требует свежую оценку и использует свой
Gate. Точная квитанция PRIMARY доступна в фазе QA. **G03 IN_PROGRESS**.
Открыты штатные Manager Activities, допуск профиля/egress/бюджета, завершение
производных Task/Operation и общая приёмка.
[Отчёт](increments/S25_independent_qa_rework_REPORT.md#назначенный-readiness-вход-независимого-qa).

## G03 · ADR-289/290 · 2026-11-28

Ветка `feat/g03-worker-execution`, worktree `AI-RES-G02`, HEAD `9664737`.
G03 (S22–S25) остаётся **IN_PROGRESS / IMPLEMENTATION NOT VERIFIED**.
Вариант A NCP-32 выбран по делегированию владельца. Добавлены два
конфигурируемых назначенных чтения для закрытого Platform API и решение,
связанное с хэшем входа, с миграцией 0127. Backend восстанавливает незапущенный
PRIMARY/REWORK после истечения lease собственным новым Gate; Temporal может
принять новое назначение после ошибки прежней Activity.
Далее идут штатные Manager Activities, governed model authority, completion
производных попыток и общая приёмка G03.
[Текущий checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

## G03 · ADR-288 · 2026-11-27

Ветка `feat/g03-worker-execution`, HEAD `9664737`, worktree `AI-RES-G02`.
Configured Worker Execution Host готовит REWORK точного PlanItem, выполняет
отдельный Gate и публикует dispatch при READY. Подписанный первый вход
транзакционно перепроверяет полномочия. Технический повтор сохраняет
grant и бюджет этого Run. Открыты штатная переоценка Manager, восстановление
после потери актуальности ранее успешного Gate, derived completion,
NCP-32A, допущенный provider и общая приёмка.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-gate-и-dispatch-повторной-попытки)

## G03 · ADR-287 · 2026-11-27

Ветка `feat/g03-worker-execution`, HEAD `9664737`, worktree `AI-RES-G02`.
Штатный Backend scanner с configured PRIMARY поддерживает подготовку
точного Plan v2 REWORK. Ему нужна новая подписанная assessment от того же
назначенного Manager. Grant и бюджет привязаны к дочернему Run. Открыты
получение assessment через штатный Manager workflow, configured первый
Gate и dispatch REWORK, completion производных ветвей, NCP-32A и общие gates.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#подготовка-повторной-попытки-primary)

## G03 · ADR-286 · 2026-11-27

Ветка `feat/g03-worker-execution`, HEAD `9664737`, worktree `AI-RES-G02`.
Backend завершает opt-in Plan v2 по полному набору принятых Task и DAG
в транзакции последней приёмки. Temporal ограниченно перепроверяет
позднее завершение. Открыты completion производных ветвей, долгий
terminal reconciliation, отклонённые QA, допущенный model builder,
NCP-32A и общие gates. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#завершение-operation-по-принятым-задачам).

## G03 · ADR-285 · 2026-11-27

Ветка `feat/g03-worker-execution`, HEAD `9664737`, worktree `AI-RES-G02`.
NCP-33A явно утверждён. Реализованы подписанный QA Result → Review pending,
отдельная атомарная приёмка отчёта в DOC-091 v1.2 и refs-only неплатное
восстановление её квитанции. Новое действие доступно для opt-in Plan v2.
Открыты отдельный допущенный model builder, recovery после отклонённого QA,
производные ветви и Operation outcome, NCP-32A, pre-pr и Linux CI.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#принятие-результата-qa-run-по-ncp-33a).

## G03 · ADR-284 · 2026-11-27

Ветка `feat/g03-worker-execution`, HEAD `9664737`, worktree `AI-RES-G02`.
Группа IN_PROGRESS / IMPLEMENTATION NOT VERIFIED. Подтверждённый PRIMARY
для текущего Task Plan v2 может провести Task через утверждённый lifecycle.
Миграция 0125 расширяет CHECK для двух существующих событий DOC-008.
Точный повтор после завершения QA подключён к обоим bounded сканерам.
Открытый HIGH из независимого review: штатный QA consumer сохраняет
finding без завершения QA Run. Следующий срез — штатная финализация QA,
completion производных ветвей и DAG/Operation outcome. NCP-32A ожидает
решения для штатных входов S22/S24. Общий pre-pr, CI и merge впереди.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доменное-завершение-task-plan-v2).

## G03 · возобновление · 2026-11-27

Ветка `feat/g03-worker-execution`, HEAD `9664737`, worktree `AI-RES-G02`.
Исправлен интеграционный тест lifespan Worker listener. QA dispatch теперь
поступает из фонового сканера, что устраняет гонку с искусственным вторым
вызовом из теста. Группа IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.
Решение по NCP-32A запрошено для assigned readiness input и разрешения
coordination event. Открыты model-call bridge, Task/DAG/Operation completion,
общее review, pre-pr и Linux CI. [Проверки и границы evidence](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#возобновление-и-проверка-qa-listener).

## G03 · остановка по просьбе владельца · 2026-11-27 · ADR-277–283

**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** Ветка `feat/g03-worker-execution`.
Проверенная база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`; накопленный G03 diff
сохраняется локальным WIP-коммитом. Его SHA брать из `git log -1`.
[Актуальный подробный checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md)
имеет приоритет над историческими «следующими шагами» ниже.

**Владелец попросил закончить текущий пункт и остановиться на сегодня.** Текущий
пункт — программная композиция PRIMARY/QA authority, transactional first start,
owned QA scanner/result consumer в lifespan Worker listener. Новую реализацию
после checkpoint не начинать до следующей команды.

NCP-30A/NCP-31A утверждены и реализованы: DOC091v1.1/DOC068v1.14/Registry/manifestv1.18,
подписанное review, receipt recovery без повторного Worker/model call. Миграции0119–0124,
QA runtime-profile envelope forward fix, текущий snapshot и обычный drift gate готовы.
Независимые HIGH/MEDIUM bounded review исправлены; это не финальный G7 всей группы.

Final fast: exit0, 2353 passed, Ruff/mypy426/import-linter PASS.
Последняя общая целевая Gate/start regression: 59 PostgreSQL passed, exit0;
schema drift0124: 3 passed, exit0; secrets: 0 findings. Host listener lifespan/shared ar2/final start: 3PG passed, exit0.
Ранее: QA execution12PG, content66PG/41unit, receipt+consumer45PG и дополнительный
HTTP replay1PG, NCP31 recovery88unit/8actualTemporal, native Go tests/build exit0,
contracts81+validators. Counts разных прогонов не суммировать. Synthetic модели,
DB issuance и отдельный Temporal test server не являются provider/native full-stack acceptance.

Остаются NCP-32 (PROPOSED, approval нет), credentialless model-call bridge и Manager
purpose-bound budget, S24 coordination runtime, Task/DAG/Operation completion, затем
общий G7/pre-pr/migration/security/supply-chain/Linux CI и доставка. Completion только
обсуждён: новых completion модулей, task.completed и миграции0125 нет. Task COMPLETED
не выводить из одного Run COMPLETED. Не повышать статусы S22–S25: DONE/VERIFIED 0/4.
Push/PR/merge сегодня не выполнялись. Платных provider calls и deployment не было.
Прежние посторонние tooling/image-digest изменения сохранены вне checkpoint-коммита.

## G03 · ADR-276 · 2026-11-26

Внутренний producer S22 сохраняет сбой вычисления Rules как
`EVALUATOR_ERROR` и переоценивает только текущий `EVALUATOR_ERROR` или
`BLOCKED` по явному ID. Повторы используют тот же Run, grant и ledger;
устаревший ID отклоняется. Штатный сканер восстанавливает только
техническую ошибку в пределах исходного grant и изолирует отказ кандидата.
`make pre-push-fast` exit 0, 2141 passed;
целевая PostgreSQL-проверка exit 0, 45 passed на рабочем diff
ветки `feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).
G03 остаётся IN_PROGRESS / IMPLEMENTATION NOT VERIFIED. Для допуска
нужны авторитетные данные полноты, риска/QA, проверки критериев и
живого runtime, а также serialization model deprecation. Общий backend
прогон ADR-275 прерван по таймауту. Диагностический `-x` локализовал
старый fixture другого grant; после исправления 61 проверка связанных
сценариев прошла. Полный backend-набор запущен повторно с `-x`.
Далее сквозной путь S23–S25 и общая приёмка.

## G03 · ADR-275 · 2026-11-26

Первый fail-closed Gate PRIMARY подключён через опциональный планировщик
Plan v2. Rules читают факты из запечатанного Context; grant проходит
повторную Policy, а лимиты проверяются по ledger. При недоказанных условиях
записывается `BLOCKED` без lease/dispatch и без автоматического повтора.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-fail-closed-gate-в-plan-v2).
Ветка `feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`;
рабочие изменения сохранены локально. Статика exit 0 и 36 PostgreSQL
тестов прошли; общий backend-прогон запущен. G03 · IN_PROGRESS /
IMPLEMENTATION NOT VERIFIED: далее связать явно разрешённую переоценку
и восстановление после ошибки evaluator, подключить источники полноты,
риска/QA, методов проверки критериев и живого runtime. Затем возможна
проверка положительного dispatch и сквозных S24/S25; pre-pr, review и CI
выполняются на объединённом результате.

## G03 · ADR-274 · OpenCode · 2026-11-26

После ADR-273 завершён отдельный срез: идемпотентная выдача grant,
авторитетная Policy/ACL и producer grant+budget. Producer использует
последнее решение Manager, существующие candidate/preparation команды и
финальную Policy revalidation. Конфигурация `PlanApprovalSchedule.primary`
явно задаёт модель и лимиты. Повторы не дублируют grant или аудит; после
сбоя бюджета повтор завершает только его запись. Gate и dispatch намеренно
не создаются до подключения остальных авторитетных фактов.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget).

Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, существующий G03 diff сохранён.
Проверки: `make pre-push-fast` exit 0 (2141 passed, 3 warnings, mypy 401,
15 imports); целевые PostgreSQL — 12 passed, совместимость manager/readiness —
9 passed; `git diff --check` exit 0. Отпечаток исходников вне implementation
docs `bbf0fb87596489c6c2a03e3d6943424f1584b1cb34950df0dbfa2b04e7f430f5`.
Следующий шаг после возобновления — источники `RULES`, `COMPLETENESS`, `RISK`,
`RUNTIME`, output/verification methods и остального Gate. Сквозной dispatch,
S24/S25, полный pre-pr, Linux CI и независимое review Codex не начинались.

## G03 · ADR-273 · 2026-11-26

Первый Gate проходит с доказанным `PREPARING`, точными grant и
бюджетом и последним применимым решением Manager. Запрос с ID
оценки, исход и аудит сохраняются атомарно. Поддержан отдельный
повтор после `EVALUATOR_ERROR` этой цепочки с сохранением истории.
Далее нужны идемпотентная штатная выдача grant и подключение
источников Policy/ACL, лимитов и оставшихся фактов Gate.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-gate-из-подтверждённого-preparing).

## G03 · ADR-272 · 2026-11-26

Корневой PRIMARY переходит `CREATED → PREPARING` после свежей
сверки сохранённого решения и причинной связи событий. Для
доказанного кандидата Plan v2 ledger сохраняет лимит по его grant
во время ожидания. Штатная выдача grant и источники живых фактов
остаются открыты.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#переход-primary-к-подготовке-и-фиксация-лимита).

## G03 · ADR-271 · 2026-11-26

Backend материализует один корневой PRIMARY в `CREATED` из
последнего применимого решения NCP-27. Проверяются Plan v2,
актуальную Task, закреплённый Plan, Context и WorkerDefinition, с причинной
привязкой события к `task.ready` и аудитом ID решения.
Для штатной цепочки нужны живые источники Policy/ACL и остальных фактов Gate.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подготовка-корневого-primary-из-решения-manager).

## G03 · ADR-270 · 2026-11-26

Корневой PRIMARY Plan v2 можно повторно оценить после `BLOCKED`
при неизменных назначении и контрактах и с действующим точным
grant и его бюджетом. Старая оценка остаётся в истории.
Штатному вызову повторной оценки нужны доверенные источники ACL,
Policy и runtime.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#повторная-оценка-заблокированного-primary).

## G03 · ADR-269 · 2026-11-26

Первичный Gate Plan v2 сохраняет причины блокировки при недействительном
grant, расхождении его ресурсов с Context или несовпадении счёта ledger.
Если счёт ещё не создан, подготовку можно завершить и повторить вызов.
Открыты штатная выдача грантов, объектная авторизация Policy, источники
профилей и лимитов и композиция проверок в producer.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#проверка-grant-и-бюджетной-записи-в-первичном-gate).

## G03 · ADR-268 · 2026-11-25

Перед записью первичной оценки Plan v2 Backend проверяет
WorkerDefinition, acceptance schema, scope и манифест Context,
evidence Manager и состояния исходных объектов. Положительный
допуск зависит от самостоятельных источников Policy, правил и runtime.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#сверка-workerdefinition-и-context-в-первичном-gate).

## G03 · ADR-267 · 2026-11-25

Первичный Gate выводит PLAN и DEPENDENCIES из утверждённого PlanItem
и актуальных зависимостей в PostgreSQL. Расхождение Task блокирует
оценку. Требуются источники оставшихся фактов и подключение producer.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#факты-plan-и-предшественников-из-postgresql).

## G03 · ADR-266 · 2026-11-25

Ledger принимает точный лимит для ожидающего PRIMARY в допущенном
Plan v2. После проверки привязки и grant лимит фиксируется вместе с
аудитом. Резерв расхода требует подтверждённого запуска. Следующий
шаг — штатная композиция Policy, авторитетных лимитов и фактов Gate.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-бюджета-worker-в-ожидании-plan-v2).

## G03 · ADR-265 · 2026-11-25

Подготовка корневого PRIMARY может снять ожидание после материализации
Plan v2 в одной транзакции с READY, lease и dispatch. Выдача учитывает
последний переход и correlation назначения. Для штатной композиции
нужно подключить Policy и живые детерминированные факты, а также
установить точный бюджет, пока Operation ждёт. Сегодня ledger требует
RUNNING даже для записи лимита.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#возобновление-plan-v2-после-успешного-gate).

## G03 · ADR-264 · 2026-11-25

Доверенный Backend готовит материализованные Task по точному
утверждённому Plan v2. Готовность зависит от критериев и завершения
предшественников. Переходы, аудит и Outbox записываются вместе.
Следующий шаг — связать действующие факты Gate с производителем
назначения и возобновить Operation, когда тот может продвинуть работу.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-задач-plan-v2).

## G03 · ADR-263 · 2026-11-25

Доверенный consumer утверждений поддерживает явный выбор Plan v2.
При отсутствии поля версии используется v1. Версия фиксируется при создании
назначения, повторы сохраняют существующую привязку. Для штатной
активации защищённого исполнения нужны подготовка исполнимой Task и
авторитетные факты Gate.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#выбор-версии-plan-workflow-при-обработке-утверждения).

## G03 · ADR-262 · 2026-11-25

Первичная подготовка корневого PRIMARY читает последнее подписанное
решение Manager из PostgreSQL. Низкоуровневый lease требует запись
для назначений с действием NCP-27 и сверяет утверждённую версию Plan.
Открыты штатный выбор Plan v2 после approval, подготовка исполнимой
Task и подключение источников детерминированных фактов Gate.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#потребление-подписанного-решения-в-первичном-gate).

## G03 · ADR-261 · 2026-11-25

Первый подписанный вход PRIMARY, rework и независимого QA повторно
получает факты Gate после допуска модели. В транзакции старта
проверяются сохранённая оценка и исходный lease. Подтверждённый
повтор использует сохранённый конверт. Следующий шаг для S22/S23 —
подключить штатные источники фактов и точный запуск Plan v2.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторное-получение-фактов-gate-после-допуска-модели).

## G03 · NCP-27–29 · 2026-11-25

Владелец утвердил все три рекомендованных варианта. В ветке
`feat/g03-worker-execution` (worktree `AI-RES-G02`, база
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`) добавлены ADR-256–258,
миграции 0115–0117 и согласованные нормативные редакции. Подписанный
rework PRIMARY перепроверяет lineage и использует собственные Gate,
grant, конверт и бюджет. Частично реализованы запись решения Manager
и native-граница уведомления о заявке с точным подтверждением доставки.
Группа IN_PROGRESS. Штатная композиция live фактов, readiness Policy
и потребителя решения в Gate, обработка уведомления внутри Plan v2,
штатные назначения QA/rework и общая приёмка остаются открытыми.
[Паспорт G03](groups/G03_WORK.md) · [Решение владельца](DECISIONS_PENDING.md#g03--ncp-27-ncp-28-и-ncp-29).

ADR-259 отклоняет QA PASS с блокерами и защищает уже назначенный Review
от пропуска при новой оценке. ADR-260 сверяет последнее подписанное
решение Manager для корневого PRIMARY. Целевые проверки этих изменений
149 и 6 случаев соответственно. Подтверждены контракты (54), быстрый
слой (2140), изолированное native окружение (5) и OCI pins (21/0).
Полный backend gate сохраняет ограничение из-за локальной сборки
Bifrost fixtures. Общая приёмка, CI и доставка остаются открытыми.

Ниже сохранена история прежних проверок и рабочих блокеров. Статус
согласования NCP-27–29 определяется приведённым решением владельца.

## G03 · Данные кандидата DOC-090 · 2026-11-25

ADR-255 проверяет точные версии запрошенных данных в Context
исходного Run и кандидата до записи решения Manager. Та же проверка
используется при подготовке исполнения. Проверяется манифест и при
пустом списке ссылок. Штатный подбор кандидата,
Policy и native доставка по NCP-29 остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#сверка-версий-данных-кандидата-перед-одобрением).

## G03 · Проверка кандидата DOC-090 · 2026-11-25

ADR-254 сверяет кандидата с выходной схемой, Task, RUNNING Operation
и актуальной версией WorkerDefinition до записи решения. Занятая
целевая Operation даёт повторяемый отказ без записи. Штатный выбор
кандидата, Policy и доставка через NCP-29 остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-кандидата-до-записи-решения-manager).

## G03 · Проекция DOC-090 в Manager Runtime · 2026-11-25

ADR-253 проверяет проект, версию и полную проекцию предложения в
клиенте Manager Runtime. Отдельные проверки охватывают HTTPS и
связанную цепочку подписанного вызова через ASGI и PostgreSQL.
Native доставка по-прежнему зависит от NCP-29.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-проекции-doc-090-в-manager-runtime).

## G03 · Маршрут уведомления о координации · 2026-11-25

ADR-252 определяет активное назначение Plan v2 по сохранённому событию.
Связь используется для подписанного маршрута DOC-090. Policy
перепроверяется при чтении. Native доставка уведомления не подключена.
Точное разрешение сигнала описано в NCP-29. Штатный адаптер Policy
и подготовка кандидата остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#маршрут-уведомления-о-заявке-к-активному-plan-v2).

## G03 · Целостность заявки DOC-090 · 2026-11-25

ADR-251 связывает содержимое сохранённой заявки с SHA-256 и её
серверными метаданными в подписанном маршруте Manager. PostgreSQL
подтверждает отказ чтения и записи решения до Policy для неверного
checksum. Штатный адаптер Policy и доставка заявки остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#проверка-целостности-заявки-перед-policy).

## G03 · Порядок блокировок координации Manager · 2026-11-25

ADR-250 синхронизирует порядок блокировок DOC-090 с отменой и допуском.
Подписанный запрос в PostgreSQL ждёт точное назначение и оставляет
Operation доступной для отмены. Штатный Policy adapter, подготовка
кандидата и доставка заявки остаются открытыми.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#порядок-блокировок-команды-координации-manager).

## G03 · Первая оценка Gate для rework · 2026-11-25

ADR-249 привязывает отдельную начальную оценку к точному решению rework
и новому Run. Сценарий PostgreSQL проверяет атомарность и BLOCKED без
grant и dispatch. NCP-28 описывает согласование формы защищённого входа
для производного Run. NCP-27 остаётся открытым для первичного запуска.
Штатное получение авторизованного кандидата и общий native прогон открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

## G03 · Создание производного Run по решению о доработке · 2026-11-25

ADR-248 добавляет идемпотентную материализацию точного rework-кандидата.
Используются сохранённое решение, существующие права и проверки lineage.
Штатная доставка решения Manager, формирование кандидата и запуск через
новый Gate остаются открытыми. NCP-27 блокирует штатный первичный запуск.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

## G03 · Атомарное решение о STANDARD-доработке · 2026-11-25

ADR-247 соединяет существующее сохранение Manager Review и переход
исходного WorkerRun в `REWORK_REQUIRED`. При сбое откатываются Review
и его аудит. Повтор связан с точным историческим событием. Команда
внутренняя, с уже авторизованной личностью Manager. Требуются штатная
доставка решения, создание назначения и отдельный Gate производного
Run. NCP-27 остаётся предложением.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

## G03 · Подключение фоновой обработки QA · 2026-11-25

Для ADR-246 добавлен интеграционный сценарий через ASGI lifespan
`delivery-control`. В манифесте отсутствие флага оставляет обработчик
выключенным, явное включение запускает запись finding из подписанного
результата в PostgreSQL. Выход из lifespan отменяет задачу. Native
Temporal и TLS транспорта остаются частью общей проверки. NCP-27,
штатное назначение QA и rework открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#проверка-запуска-обработчика-qa-через-delivery-control).

## G03 · Подписанный результат независимого QA · 2026-11-25

ADR-246 связывает `STORE_RESULT` через сохранённое событие с
идемпотентной записью findings точного Review. Опциональный обработчик
в delivery-control использует явные tenant scopes. Manager approval,
автоматическая композиция rework, штатное назначение QA и запуск в
общем native сценарии остаются открытыми.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#обработка-подписанного-результата-qa).

## G03 · Первый подписанный вход независимого QA · 2026-11-25

ADR-245 использует существующий DOC-088 для независимого QA
при явной конфигурации первого входа. Проверка связывает точный
Review и blind-first конверт с подтверждённой Activity. Состояние
RUNNING фиксируется после допуска модели. PostgreSQL проверяет
единственный старт, конкурентный повтор и отказы без доменного эффекта.
Штатная оркестрация назначения и запуска, NCP-27 и общая приёмка открыты.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

## G03 · Первый подписанный PRIMARY READ_INPUT · 2026-11-25

ADR-244 подключает первый DOC-088 вход при явных trusted
источниках Gate и модели. Допуск модели предшествует фиксации
`RUNNING`. Доменная транзакция сверяет факты, версию профиля
и срок допуска. После конкурентного старта действует точный
resume. Код проверяется на подписанных запросах и PostgreSQL.
Штатный producer зависит от NCP-27, общая приёмка G03 открыта.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

## G03 · Два бюджета для запроса PRIMARY · 2026-11-25

ADR-243 и 0114 проводят точный PRIMARY через существующий резерв
Run и продукта и финальную проверку перед транспортом.
PostgreSQL и локальный тестовый транспорт подтверждают исполнение
в этом срезе. Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Штатный первый DOC-088 вход и producer фактов Gate остаются открыты.
NCP-27 находится на согласовании.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

## G03 · Подписанный повтор PRIMARY READ_INPUT · 2026-11-25

ADR-242 и 0113 подключают повторное чтение сохранённого PRIMARY
к существующему DOC-088 при явном источнике допуска тех же данных
и модели. Проверки выполняются до и после разрешения профиля.
Выделенная Worker Backend-роль получает только EXECUTE нового reader.
Штатная доставка зависит от первого допуска, источника фактов Gate
и привязки модели и бюджетов PRIMARY. NCP-27 открыт.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

## G03 · Первичный конверт Worker в Backend · 2026-11-25

ADR-241 подключает сборку конверта `PRIMARY` к транзакции
подтверждённого старта. Источники — утверждённая PlanItem, точные
версии Task/Definition/Context и методы из сохранённого OUTPUT check.
Проверены неизменяемый повтор под Worker Backend-ролью, отказ
устаревшей Activity и откат при ошибке старта. Статус G03 IN_PROGRESS.
Штатная выдача требует источника фактов, рассматриваемого в NCP-27,
и подключения доменной команды к DOC-088.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

## G03 · Первичное назначение Worker в Backend · 2026-11-25

Ветка `feat/g03-worker-execution`, база
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. ADR-240 добавляет
команду первичного Gate и защищённого dispatch в одной транзакции.
PostgreSQL, подписанное чтение DOC-089, доставка wake с тестовым
транспортом и независимое повторное review прошли. Нет миграций,
правок публичных контрактов или новых прав БД.

Штатный producer ещё требует доверенного источника решения Manager
и живых фактов Gate. Для новой private границы открыт NCP-27.
Также остаются первый DOC-088 `READ_INPUT`, доставка координации,
независимый QA/rework и общая приёмка G03.
[Паспорт G03](groups/G03_WORK.md) · [Отчёт S22](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

## G03 · Восстановление Plan v2 после отказа native schedule · 2026-11-25

NCP-26 утверждён владельцем. ADR-239, 0112 и private native
auth-control v1.6.0 добавляют точный сигнал доверенного Backend.
После записи READY и отзыва grant native отклонил schedule.
Сигнал привёл к новому чтению и replay без выдачи Worker Activity.
Backend sender использует сохранённый UUID и отмечает подтверждение
лишь после RPC. Optional scanner настраивается по существующему
файлу reconciliation с явным `plan_dispatch_wake` для проектов.
Профильный прогон PostgreSQL и Temporal дал 127 passed. Миграции,
схема, контракты и быстрые проверки прошли на рабочем diff.
G03 остаётся IN_PROGRESS до штатного producer, первого входа,
координации и независимого QA/rework.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#восстановление-plan-v2-после-отказа-schedule).

## G03 · Приватные команды координации S24 · 2026-11-25

Ветка `feat/g03-worker-execution` в `AI-RES-G02`, база
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, работа в локальном diff.
ADR-238 и 0111 подключают DOC-090 с точными ar2 и Workflow Run,
nonce, повторной Policy и ACL, чтением заявки и идемпотентной записью
решения. Положительное решение требует подготовленного Backend
кандидата. Повтор использует сохранённый child. Worker Runtime
не получает новых прав. Producer заявки и runtime-политика Manager
остаются отдельной композицией. S24/S25 остаются IN_PROGRESS.
Целевой PostgreSQL и TLS: 15 passed. Контракты: 53 passed.
Согласованный доверенный сигнал для повторного чтения описан в
[NCP-26](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-26--пробуждение-и-повторное-чтение-dispatch-в-plan-v2).
[Паспорт](groups/G03_WORK.md) · [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанные-команды-manager).

## G03 · Нативная интеграция подготовленного назначения · 2026-11-25

Ветка `feat/g03-worker-execution` в `AI-RES-G02`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4` с локальным diff.
Plan v2 вызывает DOC-089 через Manager Activity. Native Temporal
проверяет receipt чтения, затем допуск самого планирования;
прогон использует настоящий Workflow и replay, подготовленное
назначение и тестовые источники Gate. До публикации устаревший
результат сводится к ожиданию. Ошибка чтения после отмены повторно
сверяется с состоянием Operation.

0108–0109 сохраняют обычный immutable Envelope и проверяют точную
привязку координации. Внутренний повтор под Worker Backend-ролью
возвращает точный Envelope и ID ранее записанного результата.
S24 получил внутреннюю проекцию ожидающей заявки с проверкой refs
и без quote, locator и ключа идемпотентности.

Группа IN_PROGRESS. До включения нужно разрешить устойчивое
возобновление между записью READY и native scheduling, запустить
штатную подготовку Task/Manager evidence, подключить первый
DOC-088 READ_INPUT и обе команды Manager S24. QA/rework проверяются
после этих компонентов в том же групповом цикле.
[Паспорт](groups/G03_WORK.md) · [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#plan-v2-в-native-temporal-и-повтор-входа).

## G03 · Продолжение после решения владельца · 2026-11-25

Рабочий каталог `/Users/ekaterinamarusova/AI-RES-Workspace/AI-RES-G02`,
ветка `feat/g03-worker-execution`, проверенная база
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Ранее сохранённый diff
G03 продолжен в этом worktree. В соседнем `AI-RES` свой рабочий diff
G02, его перенос не требуется.

Владелец утвердил рекомендации по NCP-23, NCP-24 и NCP-25 с учётом
DOC-001. Manager оценивает готовность и определяет решение, а Backend
сверяет полномочия и технически допускает каждый Run. Worker получает
только закреплённый вход. QA остаётся отдельным blind-first Run.
ADR-234/235 добавили подтверждённый старт доверенного Backend и
подписанное чтение подготовленного назначения. Миграции 0105–0106
ограничивают SQL-чтение и первый переход для новых Plan v2.
Следующий шаг в G03 — подключить штатный producer в Plan v2, текущие
факты Gate и первый `READ_INPUT` под отдельной Worker Backend-ролью.
Затем подключить узкие операции Manager по NCP-24 и штатные QA/rework.
[Паспорт](groups/G03_WORK.md) · [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).

## G03 — IN_PROGRESS · 2026-11-24

По поручению владельца открыт G03 в существующем worktree на ветке
`feat/g03-worker-execution` от актуального `main` `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Внешние зависимости S14/S15/S17/S18/S19/S21 подтверждены. Владелец утвердил
NCP-20, OD-22, scope NCP-21 и форматы DOC-007 v1.1 по NCP-04. S22 включает
точный снимок, оценку Manager, запись с Outbox, ACL-историю, выдачу lease и
перепроверку Task, PlanItem, предшественников, manifest и output schema.
S23 включает DOC-088, ar2, Activity с refs, LangGraph, проверку результата,
блокировку создания WorkerRun во время отмены и локальное оформление
первого старта с повторной проверкой в одной транзакции (0059–0061).
Изменение статуса WorkerDefinition сериализовано с допуском её версии.
Владелец утвердил вариант A [NCP-22](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-22--полномочия-защищённого-worker-dispatch-и-platform-api).
Отдельная Backend-роль Worker Platform API закреплена в DOC-068 v1.8.
0062 добавляет точечный EXECUTE для одноразового Worker nonce.
G-134 закрыт по делегированию владельца. ADR-191 закрепляет обязательную
ссылку на evidence для FACT, SOURCE_ASSERTION и CONCLUSION.
0063–0065 проверяют разрешение ScheduleActivity, выдачу токена, точный
WorkerResult и heartbeat. Go frontend подключён к этим проверкам.
Изолированный Compose подтвердил две попытки одной Worker Activity,
один сохранённый результат и отказ heartbeat после отзыва grant.
0066 и ADR-194 вводят неизменяемую версию назначения Plan v2. Backend
восстанавливает её по ссылке Outbox и хешу назначения. Worker dispatch
ограничен v2. Штатный запуск утверждённых планов выбирает v1.
0067 и ADR-195 связывают первый старт Plan v2 с последней фактической
выдачей Activity в транзакции финального Gate. Изолированный native стек
передал доказательство из реальной Activity SDK. Отдельный тест PostgreSQL
выполнил Backend-команду старта с доверенными тестовыми входами Gate.
0068 и ADR-196 закрывают предварительную проверку Worker `READ_INPUT`.
ar2 подписывает digest текущей Activity, одноразовый nonce потребляется
под выделенной Backend-ролью. Resolver получает точный tenant и lease
из PostgreSQL. 0069 и ADR-197 разрешают повтор для уже начатого Run
с последней issuance и актуальной Gate evaluation. Resolver возвращает
ссылку на сохранённый Result. Native probe покрывает потерю завершения
после commit результата, retry и replay. 0070 и ADR-198 повторяют
проверку после блокировок в Worker Backend UoW. Двухсессионные проверки
охватывают конкурентный commit Result, новой выдачи и отзыва grant.
0071 и ADR-199 добавляют проверку первого входа после блокировок.
Владелец UoW получает точный lease только для текущей выдачи и grant.
PostgreSQL покрывает смену выдачи и истечение ar2 во время ожидания.
ADR-200 связывает защищённую оценку с точным Run grant и перечитывает
его под блокировкой при выдаче lease и повторной проверке перед стартом.
Проверяется право чтения входа. Срок lease ограничен grant и Run deadline.
0072 и ADR-201 подключают обязательное решение Policy для `READ_INPUT`.
0074 и ADR-202 сверяют ACL и закрывают гонку с архивированием ресурсов
закреплённого Context. ADR-203 и 0077 добавляют broker для четырёх
checkpoint-команд через TLS с двумя раздельными ролями PostgreSQL.
Подписанный клиент охватывает чтение входа и отправку результата DOC-088.
0082 подтверждает полномочие `STORE_RESULT` текущей попытки до и после
блокировки. 0083 фиксирует допущенные ссылки вместе со стартом.
0084–0085 записывают через закрытый DOC-088 immutable результат, receipt,
переход `RESULT_SUBMITTED`, событие, Outbox и аудит в одной транзакции.
0086 и ADR-209 сохраняют снимок `READY` и требуют совпадения всех
вердиктов при выдаче lease и первом старте Plan v2. Старый снимок служит
основанием для сравнения с живыми результатами доверенного Backend.
0087 и ADR-210 подключают приватный `STORE_NOTICE` для семи типов Notice.
Текущие ar2, Gate, grant и ссылки из первого входа проверяются до записи.
Notice, receipt с HMAC и аудит атомарны. Вложенная заявка S24 требует
собственной атомарной записи и доставки Manager.
0088 добавляет транзакционный Outbox `aires.worker.coordination.requested.v1`
для существующего Backend writer. Событие содержит метаданные и серверный
идентификатор, проверяемые при commit. Для штатного Manager Runtime открыт
[NCP-24](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-24--чтение-и-решение-по-заявке-координации-в-manager-runtime).
0089 и ADR-212 подключают те же заявки из подписанного WorkerNotice при
явных лимитах. Сохраняются Notice, receipt, `REQUESTED`, два аудита и Outbox.
Штатная композиция и доставка Manager остаются открыты.
0090 и ADR-213 добавляют в поток заявки `decision_recorded` для
сохранённых решений Manager и Policy. Решение, аудит и Outbox атомарны.
Если решение Manager предшествует миграции, Policy продолжает существующий
поток с sequence 2. Действующий dispatcher обслуживает Start/Cancel.
Доставка решений и запуск производного Run остаются частью штатной
композиции.
0091 и ADR-214 подключают метаданные успешного завершения к уже
принятому `worker_run.completed` дочернего Run. Сверяются точная
привязка Gate, WorkerResult, переход и предшествующий `result_submitted`.
0092 и ADR-215 освобождают лимит исходного Run после подтверждённого
успешного завершения. Backend и DOC-088 используют общий счётчик под
блокировкой исходного Run. Штатное решение о приёмке, доставка родителю
и завершение других исходов остаются открыты.
0093 и ADR-216 привязывают новый rework Run к точному `REWORK_REQUIRED`,
сохранённому исходному Result и Review с findings. При завершённой исходной
Operation Backend требует новую root Operation и производную Task.
Собственный Gate и Result подтверждены в PostgreSQL. Штатное решение
и планирование rework в Temporal остаются открыты.
0094 и ADR-217 добавляют запись явного QA-backed решения Manager
в существующий Backend-переход. История, project Outbox и аудит
закрывают переход атомарно. Условие Review общее с 0093.
0095 и ADR-218 подключают отдельный `STANDARD` Manager Review в доверенном
Backend при сохранённом `LOW`. На записи и решении сверяются актуальные
ресурсы, более новая оценка и назначение QA. Штатный источник
детерминированного риска, авторизация и доставка команды из Manager Runtime
и планирование в Temporal остаются открыты.
ADR-219 добавляет четыре исхода независимого QA из LangGraph с точными
ссылками. ADR-220 и 0096 связывают допуск native QA Plan v2 с сохранённым
Review и назначением. ADR-221 собирает blind-first envelope в транзакции
первого старта по утверждённому PlanItem и допущенным ссылкам QA.
ADR-222 и 0097 сохраняют этот envelope атомарно и возвращают его
после commit из подписанного сервиса повтора с актуальной проверкой
receipt, Policy, Gate, grant и ресурсов. ADR-223 и 0098 подключают
приватный HTTP-повтор QA при явном доверенном источнике допуска.
ADR-224 закрепляет точный профиль при отправке из Worker и проверяет
идентичность ответа. NCP-25 фиксирует расхождение событий старта и
предлагает единое событие для подтверждённого `RUNNING` нового входа.
ADR-225 и 0099 закрывают подготовленный observed receipt при отказе до
отправки. Записи после claim и прежние `LEGACY` проходят сверку исхода.
ADR-226 и 0100 добавляют комбинированный резерв для назначенного QA
после отдельной Policy и актуальной сверки попытки, envelope, модели,
Gate, grant и срока. ADR-227 передаёт фактический запрос и профиль в резерв.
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
ADR-229 и 0102 добавляют выбор настроенного профиля из реестра и финальную
проверку текущего статуса при выдаче QA input.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#выбор-модели-для-выдачи-входа-qa).
ADR-228 проверяет Policy, живой grant и открытые резервы после observed claim
перед транспортом. При отказе резервы освобождаются, а записанный
`CLAIMED` остаётся на сверку. Открыта штатная активация.
Для штатного пути остаются узкая команда первого старта, подтверждение
`RUNNING` для текущей Activity, provenance первичного текста, включение
одобренного профиля и планирование QA через Temporal.
0073, 0079 и 0081 обеспечивают атомарный долгосрочный учёт лимитов
продукта и WorkerRun. S24 и S25 начаты по групповому порядку §11,
с результатами отдельных PostgreSQL-прогонов.
Продолжение начинается со штатного Plan v2, атомарного первого старта
и чтения входа под Worker Backend-ролью. Интеграция также включает
штатную доставку предложений S24, выдачу grant, модельный допуск, отмену,
сверку доменных эффектов, запуск координации и QA через Temporal.
Для штатной выдачи подготовлен [NCP-23](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-23--передача-готового-worker-dispatch-в-plan-v2).
Рабочий diff сохранён в ветке группы.
Группа **IMPLEMENTATION NOT VERIFIED**. [Паспорт G03](groups/G03_WORK.md),
[S22](increments/S22_readiness_gate_REPORT.md), [S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md),
[S24](increments/S24_manager_worker_coordination_REPORT.md), [S25](increments/S25_independent_qa_rework_REPORT.md).

## G02 — DONE · 2026-11-24

Технический объём S17/S20/S21 завершён и влит в `main` через
[PR #36](https://github.com/F4nin/AI-RES/pull/36), merge SHA
`ae8da4e346216b8a5be105f0efb830c547a94179`. На
`8c0c2ebbc6d4618eec3e5e9946bd1acde7d6996f` прошли обязательные Linux
[ci](https://github.com/F4nin/AI-RES/actions/runs/45288225047) и
[contracts](https://github.com/F4nin/AI-RES/actions/runs/45288224465).
После merge Git подтвердил совпадение деревьев. Код проверен общим локальным
`make pre-pr` и независимым review. Целевой G-107 принят для Manager и Plan.
[Общая матрица gates и отчёты](groups/G02_WORK.md).

Падение cutover после merge и проверка исправления описаны в
[паспорте G02](groups/G02_WORK.md#регрессия-проверки-plaintext-при-cutover).

Штатный `MANAGER_INTAKE` выключен. Его отдельное включение требует
допуска точного входа, подтверждения профиля через MFA и долговременного
лимита G-145. Новый инкремент или группа начинается по новому поручению.

## История · подготовка доставки G02 · 2026-11-24

Владелец поручил завершить G02. Рабочая ветка `feat/g02-tool-registry-manager`
в worktree `AI-RES-G02`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
1225 файлов вне `docs/implementation/` совпадают по манифесту с локальным
срезом Ubuntu. Полный `make pre-pr` завершён с exit 0, включая 3419 Backend,
51 contract и 393 infra tests. Четыре native-варианта прошли выделенные
проверки. Команды, результаты и независимое review привязаны
к [паспорту G02](groups/G02_WORK.md) и [отчёту S20](increments/S20_project_epic_intake_manager_REPORT.md).

Текущий шаг — draft PR и обязательный Linux CI общего SHA S17/S20/S21.
G02 **IN_PROGRESS**. Для штатного producer ещё нужны целевой G-107,
допуск точного входа и managed-профиля `MANAGER_INTAKE` через MFA,
применение лимита OD-21 через G-145. В этой приёмке использовались
синтетические данные, платных вызовов нет.

## Контрольная точка G02 · ADR-184/185 · 2026-11-24

Работа в `feat/g02-tool-registry-manager` от `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
Проверена репетиция stock → native → stock на одном временном PostgreSQL.
Две закрытые истории и namespace сохранены, один выполнявшийся Activity
завершён перед переключением. Отдельный ожидающий legacy Run защищённый
сервер не отдаёт, stock после отката завершает этот же Run. Рабочий переход
требует остановки legacy Start и завершения открытых legacy Run.

`compose_assigned_manager` связывает выделенные Manager mTLS, ar2 и v0.5
с доверенным построителем и gateway. Подмена текста, история и посторонние
выдержки закрыты до gateway. Независимое review и тесты записаны в отчёте.
Уведомления используют отдельные B-tree границы для продолжения. Поиск
исторических недоставленных событий сохраняет MEDIUM по нагрузке.

ADR-185 обновил native сборку до Go 1.27.4 и закрепил исправленные модули
в альтернативных locks. Отдельный блокирующий скан на Ubuntu проверил
139 Go-пакетов, исправляемых HIGH/CRITICAL 0. Проверка включена в CI.

Владелец подтвердил расходы на нужную новую проверку с оговоркой о повторе.
SLICE-01 для требований уже пройден. MANAGER_INTAKE имеет другой managed
scope. Для live пути остаются доказательство допуска точного входа и
managed-конфигурации, исполнение утверждённого лимита OD-21 через G-145
и общая приёмка G-107. Платные вызовы 0.

G02 **IN_PROGRESS**. Финальный локальный `make pre-pr` прошёл на
отдельном Linux Docker Engine. Отклонение отозванного доступа Manager,
Proposal и Plan повторно проверено до атомарной записи. Relay G156
продолжал работать. Проверки, ограничения и log paths зафиксированы
в [отчёте S20](increments/S20_project_epic_intake_manager_REPORT.md).

## Контрольная точка G02 · защищённая композиция и доставка · 2026-11-23

`feat/g02-tool-registry-manager`, база и HEAD `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
Рабочий diff G02 сохранён локально. ADR-183 добавил opt-in Compose, приватные
Platform и assigned delivery listeners, native Temporal, scoped namespace job,
отдельную подпись Dispatcher и проверяемые dev credentials. `api` принимает
доверенный reconciliation manifest и точную identity observer.
На временном PostgreSQL проверены реальные entrypoints Temporal, Platform,
Delivery и Dispatcher. Fixture Manager использовал отдельную TLS identity и
синтетическую модель. В сценарии прошли Proposal, approval consumer → Plan →
Task, Cancel и replay. После ACK и моделируемого отказа отдельная сверка
перевела Plan Operation в FAILED с одной записью аудита. Prometheus доступен
на выделенной сети. SOPS/age проверены на
временных пакетах с повторным запуском и восстановлением без выдачи pins.

ADR-182 реализован в Backend. Миграция 0055 и WORKING OpenAPI добавляют
персональную ленту и настройки частоты, политика проверяет точные источники.
Доставка включается доверенным `AI_RES_NOTIFICATION_SCHEDULE_FILE`. Приёмка
проверяет изоляцию получателей, отзыв роли во время PUT, сохранение
обязательного уведомления при сбое сводки и сводку без дублей. Независимое
ревью ADR-182 оставило MEDIUM по производительности на длинной истории.
Текущий срез и результаты описаны в [S20](increments/S20_project_epic_intake_manager_REPORT.md).

Группа **IN_PROGRESS**. Открыты штатное подключение допустимого контекста
и провайдера Manager, включение producer после целевого G-107, переход
со старой Temporal history и общая приёмка. В текущем Docker контексте проект
`ai-res` содержит действующий relay G156 и фиксированную сеть `172.28.20.0/24`.
Полный общий `make pre-pr` требует изолированного Docker окружения или
координации общего стека. Сценарии G02 запускались в отдельных сетях и БД.
[Паспорт G02](groups/G02_WORK.md).

## Текущий checkpoint G02 · ADR-181/182 · 2026-11-23

`feat/g02-tool-registry-manager`, HEAD `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
Существующий рабочий diff G02 сохранён, commit отсутствует. Реализованы и
локально проверены standalone `native-runtime`, допуск exact leaf на входе
и перед выдачей ответа, отдельный Compose smoke и `AI_RES_PLATFORM_LISTENER_BIND_HOST`.
Отдельный PostgreSQL 16 стенд сохранил ID `ai-res` после restart. Изолированный
Manager/Plan кандидат прошёл повтор Start, post-ACK timeout и replay исчерпанного
Start по подтверждению администратора проекта. `make pre-push-fast` — 1977 PASS,
контракты — 51 PASS, targeted v0.4/уведомления — 11 PASS. Точные команды и
независимые review записаны в [отчёте S20](increments/S20_project_epic_intake_manager_REPORT.md).

Владелец делегировал решения. [ADR-182](ARCHITECTURE_DECISION_LOG.md#adr-182--доставка-проактивных-уведомлений-и-допуск-истории-manager)
закрепляет персональную ленту Workspace, проектные границы частоты и обязательную
доставку. v0.4 продолжает исключать историю без классификации точного текста.
Новый public API и миграции для доставки ещё не добавлены.

G02 **IN_PROGRESS**. Следующая техническая работа — подключение штатных
сертификатов, secret mounts и приватных сервисов, G-107 на их общей композиции.
Для положительной выдачи исторического текста отсутствует штатная команда ответа
и классифицированный immutable источник с доказанной связью. Полная группа
ожидает реализацию доставки, `make pre-pr`, review итогового diff и Linux CI.
[Паспорт G02](groups/G02_WORK.md).

## Актуальный checkpoint G02 · ADR-180 · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, базовый и текущий HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da`; существующий большой рабочий
diff сохранён, commit не создан. На сегодня завершён локальный срез ADR-180;
точные файлы и команды перечислены в [отчёте S20](increments/S20_project_epic_intake_manager_REPORT.md).

В `reconcile_scheduler.py` устранено неявное расширение типов при
`include_post_ack`: trusted schedule использует явный `admitted_operation_types`,
а повторяющиеся JSON keys отклоняются. Legacy default остаётся
`MANAGER_MESSAGE`; Plan fixture перечисляет `PLAN_EXECUTION`. Ruff, mypy,
17 unit, PostgreSQL/Temporal Plan post-ACK и combined networked native
Plan+Manager-timeout candidate прошли. Blind-first code/security review
APPROVE после закрытия findings. Следующий пункт G02 — native Temporal target
для штатного Compose: default PoC binary ограничен SQLite, PostgreSQL
entrypoint test-tagged, stock image не настроен на frontend mTLS/native auth.
Production identity profile и mounts ещё не реализованы. G-104/G-106/G-107/G-111
и штатная активация остаются OPEN.

## Предыдущий checkpoint G02 · ADR-179 · 2026-11-21

Продолжается `feat/g02-tool-registry-manager` от
`7f0c29f9519217dba722ad1f5b6396d8a02216da`; рабочее дерево содержит
незакоммиченный diff G02. ADR-179 добавил отдельный Outbox signing seed
и публичный allowlist только для listener назначенной доставки; dev secret
upgrade сохраняет значения и fail-closed проверяет пару. После исправлений
focused backend 11/11, infra 12/12, mypy 281 файлов, 15 import contracts,
networked native candidate 1/1 и secret scanner 0 findings. Оба независимых
review APPROVE. Следующий технический блокер подтверждён по
`infra/compose.yaml`: базовый Temporal — stock 1.29.7 image без frontend
mTLS/native authorization. Сначала требуется target native Temporal server
образ и PostgreSQL-backed config на базе pinned source/ADR-129; только после
его acceptance подключать отдельные Compose mounts/networks для Dispatcher и
Backend. Затем закрывать разрешимые G-107 пункты и явно сохранять вопросы
источника v0.4/каналов, где отсутствует утверждённая классификация. Далее
общий `make pre-pr` и точный Linux CI. G02 **IN_PROGRESS**.
[Паспорт G02](groups/G02_WORK.md), [отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md),
[ADR-179](ARCHITECTURE_DECISION_LOG.md).

## G02 · межпроцессная доставка Outbox · NCP-19

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff.
NCP-19 принят после поручения продолжить реализацию. DOC-087 и
DOC-068 v1.7 описывают подписанный вызов и узкий DB EXECUTE.
0054 `28a56a9341ce` фиксирует nonce, exact lease и audit. Backend
listener и штатный Outbox CLI запускаются раздельно в сетевом стенде.
Потеря 204 после Start воспроизведена. Повтор с новым lease сохранил Run.
Открыты настройки и изоляция credentials целевого стека, допуск
истории v0.4, уведомления и общие gates. G02 **IN_PROGRESS**.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · Backend-композиция доставки · ADR-177

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff. Новый
`AssignedDeliveryBackend` вызывает проверенный native Start и
привязывает его Run. Config проверяет один точный namespace, один
доверенный endpoint и разные mTLS сертификаты для Start и Cancel.
Потеря ответа и повтор отмены проверены сетевым стендом.
Для штатного разделения процессов ожидается NCP-19, private ar2
передача активного lease и узкий доступ Backend к проверке одной
записи. G02 **IN_PROGRESS**.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · маршрутизация защищённого Outbox · ADR-176

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff.
0053 `7c4cb218720a` сохраняет точный namespace назначения для Start и
Cancel. Claim и карантин lease ограничены namespace диспетчера.
Неразрешимые исторические записи в карантине. Replay сверяет точную
сохранённую привязку. PostgreSQL проверил upgrade, RLS, grants и
schema drift, два read-only review дали APPROVE. Изолированный native
Temporal прошёл повтор из карантина и сценарий потери ответа Start с отменой.
Следующая задача в защищённом контуре — штатная композиция Backend
для prepare/bind и отдельный runtime доставки с exact mTLS identity.
G02 **IN_PROGRESS**. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · private v5 проверен на native Temporal · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff.
DOC-086 v0.5, DOC-068 v1.6, Registry и manifest v1.8 отражают ADR-175.
0052 `4dd4da8ee5c2` атомарно выдаёт неизменяемый снимок и пишет аудит.
Proposal содержит ссылку точного Run и включает её в SHA-256. v5
проверен с настоящим Platform role, PostgreSQL, ar2 HTTPS и native
Temporal. Локально 46 интеграционных, 1957 быстрых, 50 контрактных
тестов и два APPROVE. Снимок и его ID исключены из Temporal history.
G02 **IN_PROGRESS**. Открыты штатная композиция ADR-129/G-107,
допуск v0.4 истории, доставка уведомлений, `make pre-pr` и Linux CI.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · SQL-снимок для ADR-175 · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff. Снимок
назначенного Epic выделен в узкий PostgreSQL-запрос. Тесты подтверждают
одно назначение после перехода Operation, изоляцию и работоспособность
после отзыва широкого SELECT. Локально 12 точечных, 1956 быстрых,
48 контрактных тестов и независимые review. В NCP-18 зафиксирован
проект двух private маршрутов и минимальных SQL-прав. Для обновления
`docs/architecture/` нужно явное указание владельца по AGENTS.md §8.
Существующий Manager/Plan прошёл один isolated native сценарий с replay.
Группа **IN_PROGRESS**, остаются private wiring, immutable snapshot
для Proposal, доставка уведомлений, штатная композиция и общие gates.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · решения о Start replay и контексте Epic · 2026-11-21

По делегированию владельца приняты ADR-174 и ADR-175. Ветка
`feat/g02-tool-registry-manager`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
`PROJECT_ADMIN` того же проекта с MFA утверждает exact Start replay
через версионные GET/POST. Миграция 0051 связывает обновление Outbox
и человеческий audit и блокирует общий replay назначенного Start.
Backend формирует ограниченные метаданные Epic для указанной Operation.
Открыты private выдача этого снимка Manager, запись связи Proposal со
снимком, доставка уведомлений, штатная композиция и общая приёмка.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · сверка отмены и группировка уведомлений · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff. ADR-171 закрывает
подтверждённую отмену точного Run до ACK. ADR-172 добавляет проверенный
алгоритм сводок, включая UTC, срочность и scope, ADR-173 даёт
воспроизводимую внутреннюю версию Epic. G02 **IN_PROGRESS**.
Linux workflow включает изолированные native сценарии. Оба сценария
прошли локально, CI итогового SHA ожидает общей доставки.
Локальные проверки выполнены отдельными наборами после прерванного
монолитного Backend-прогона: 1351 тест до прерывания, 97 верхнеуровневых
интеграций, 1956 быстрых, 48 контрактных, 224 инфраструктурных
при 148 runtime skips. Точные команды и ограничения в отчёте.
Открыты штатные полномочия replay и NCP-18, исходы бессрочно
неподтверждённого Start, допустимая история v0.4, журнал и канал
уведомлений, штатная композиция и итоговая приёмка.
[Паспорт G02](groups/G02_WORK.md), [отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · отмена Plan после создания задач · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`, рабочий diff.
Изолированный PostgreSQL/Temporal подтвердил защищённую отмену Plan Run
после материализации Task, завершение Operation и replay. G02 **IN_PROGRESS**.
S20 требует сводки проактивных сообщений. Каналы, частота и пороги
эскалации остаются открытыми по DOC-001. Для штатной доставки остаются
также решения по replay и доступу Manager и общие gates.
[Паспорт G02](groups/G02_WORK.md), [отчёт S21](increments/S21_plan_task_orchestration_REPORT.md).

## G02 · защищённая доставка Start и отмены · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da` и рабочий diff. ADR-168 связывает
отмену с точным Run и отдельной identity. ADR-169 подтверждает initial Run
при Start и повторе. ADR-170 сериализует раннюю отмену и допуск исходящего
Start в Backend. Изменения БД только через 0049/0050. G02 **IN_PROGRESS**.
Изолированный точечный replay допущенного Start после карантина доказан.
Штатный допуск replay ожидает решения по DOC-061 §18. Для использования
проекции Epic в Manager подготовлен scope NCP-18. Открыты также штатные
подключения, допустимая история v0.4 и общая приёмка.
[Паспорт G02](groups/G02_WORK.md), [отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · Proposal → PlanVersion и маршрутизация Outbox · 2026-11-21

Владелец делегировал выбор роли. ADR-166 закрепил отдельного аналитика того
же проекта, исключив автора сообщения. Реальный S20/S21 сценарий проходит
`Manager intake → Proposal → human decision → PlanVersion → отдельный Plan approval → Tasks`.
ADR-167 разделяет выдачу и карантин START Outbox по признаку назначения,
сохраняя существующий destination и SQL intent. Ветка
`feat/g02-tool-registry-manager`, `7f0c29f9519217dba722ad1f5b6396d8a02216da` и рабочий diff.

G02 **IN_PROGRESS**. Требуются штатный защищённый dispatcher и защищённая
отмена Run, использование проекции Manager, доказанная история v0.4,
проактивная группировка и общая приёмка. Роль Proposal согласована по
делегированию. [Паспорт G02](groups/G02_WORK.md), [отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · возобновление и черновик PlanVersion · 2026-11-21

Ветка `feat/g02-tool-registry-manager`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`,
рабочий diff. `POST /epics/{epicId}/plans` создаёт immutable PlanVersion по
точному `expectedVersion`. HTTP-цепочка до утверждения, Temporal и Tasks
проверена на реальном PostgreSQL/Temporal. Native Compose-кандидат также
получил исходную версию через HTTP. Backend-запрос S20 восстанавливает
текущую проекцию Epic в одном снимке PostgreSQL.

G02 **IN_PROGRESS**. Граница дальнейшей работы — человеческое решение по
Manager Proposal и связанный producer, потребитель проекции в Manager,
доказанная provenance для истории v0.4, группировка проактивных сообщений,
штатный защищённый runtime и общая приёмка. Запрошено решение владельца о
роли, уполномоченной принимать решение по версии Manager Proposal.
[Паспорт G02](groups/G02_WORK.md), [S20](increments/S20_project_epic_intake_manager_REPORT.md),
[S21](increments/S21_plan_task_orchestration_REPORT.md).

## G02 · предыдущая пауза владельца после ADR-164

В `feat/g02-tool-registry-manager`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`,
в рабочем diff завершена и локально проверена сборка многостраничной History
внутри защищённого Workflow Task poll. Есть два независимых APPROVE.
G02 стоит на паузе по поручению владельца, статус **IN_PROGRESS**. Следующая
смена scope и общая доставка ожидают возобновления.
[Паспорт G02](groups/G02_WORK.md), [отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · native Manager timeout после ACK · 2026-11-20

В `feat/g02-tool-registry-manager`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`,
изолированный ADR-163 runtime подтвердил реальный `START_TO_CLOSE` после ACK.
Прочитана точная persisted History, проверены terminal Run, replay и одна
запись для расследования неоднозначного эффекта. Сценарий остановлен перед
вызовом модели, тестовые флаги влияют только на native Compose-кандидат.
G02 **IN_PROGRESS**, остаются штатное подключение, многостраничный replay
и приёмка состава группы. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · доставка отказа через native Temporal · 2026-11-20

ADR-163 исправил застревание Plan после ACK. Native frontend принимает
ошибку от Manager только для выданной Activity Task и проверяет отдельный
receipt из событий History перед `FAIL_WORKFLOW_EXECUTION`. Единственное
поле совместимости SDK `cause=3` снимается для закреплённого сервера.
Отрицательный сценарий в networked Compose дал `FAILED` точному Run,
записал единственную коррекцию ADR-162 в PostgreSQL и прошёл replay
сохранённой очищенной истории.

Ветка `feat/g02-tool-registry-manager`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
Срез **TESTED**. G02 **IN_PROGRESS**. Открыты штатное подключение защищённого
native runtime, многостраничная History, интеграционные проверки native
таймаутов и общие gates группы. [Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · доменные эффекты после ACK · 2026-11-20

ADR-162 связал exact Temporal Describe с текущим PostgreSQL эффектом под
блокировками и повторной проверкой версии. Для Plan без локальных эффектов
возможна техническая коррекция. Для Manager неопределённый внешний вызов
остаётся для расследования. Случаи сохраняются в аудите без повторов.
Backend включается явно через `include_post_ack` в конфигурации.

Рабочая ветка `feat/g02-tool-registry-manager`, база `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
G02 остаётся IN_PROGRESS. Реальный Temporal dev server подтвердил Plan
TERMINATED → PostgreSQL FAILED после ACK. Штатный native runtime требует
защищённой доставки failure reply и полного G-107 acceptance.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md),
[паспорт](groups/G02_WORK.md).

## G02 · решения по статусу Run и происхождению истории · 2026-11-20

Владелец делегировал оба решения по G02. ADR-160 разрешает чтение узкого
статуса активного exact Run, ADR-161 требует классифицированной версии
источника и доказанной привязки текста. DOC-068 v1.5, DOC-082 v1.7 и NCP-17
фиксируют принятую редакцию. Публичные команды продолжают требовать
действующие полномочия человека.

Рабочая ветка `feat/g02-tool-registry-manager` на `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
0048 и private ar2 проверяют назначение, состояние и отзыв. Native frontend
проецирует минимальный ответ и требует локальный кластер без redirection.
Следующая часть G-107 требует авторитетного подтверждения доменных эффектов
и штатного protected wiring. Для DOC-086 требуется доказуемая привязка
текста к версии источника и актуальный ACL. Общая приёмка G02 остаётся открытой.
[Паспорт](groups/G02_WORK.md), [отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 · Plan approval, потерянный ответ Start и v0.4 · 2026-11-20

Владелец поручил завершить G02 (S17 → S20 → S21). Ветка
`feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da`.
ADR-158 подключает обработку зафиксированного Plan approval к opt-in
Backend lifespan. Подтверждён путь HTTP → approval consumer → real Temporal
→ private ar2 → PROPOSED Tasks. Manager namespace сам по себе Plan consumer
не включает. Сетевой вариант ADR-157 подтвердил потерю первого успешного
ответа Start до привязки и повтор с тем же Run. Подписанный ar2 v0.4 и
opt-in клиент проверены локально. Backend возвращает пустую историю до
введения допуска каждой записи по Policy/ACL и классификации. ADR-159
объединяет проверки утверждения Proposal и PlanVersion. Репозиторий
Proposal и публичный Plan decision проверены целевыми PostgreSQL тестами.

G02 остаётся IN_PROGRESS. Открыты целевой защищённый dispatcher и G-107
после ACK, отдельный native допуск для Plan, Policy/ACL и классификация
контекста v0.4, проекция Epic, проактивная группировка, продуктовая цепочка
Proposal → PlanVersion и общая приёмка.
Штатный Compose остаётся на stock Temporal. Строки об ожидании решений
заменены принятыми ADR-160/161 в checkpoint выше.
[Паспорт G02](groups/G02_WORK.md), [решения](DECISIONS_PENDING.md).

## G02 / S20 · сети Compose и повтор Outbox · 2026-11-20

`AI-RES-G02`, `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da`. ADR-157 добавляет opt-in
сетевой сценарий Compose. После потери отметки доставки для связанного Run
реальный диспетчер забрал ту же запись второй раз, поставил `PUBLISHED`
и сохранил исходную историю, один Run и один draft.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

Сверена родительская копия `~/AI-RES-Workspace/AI-RES`, HEAD
`47468cde88d66014110f0aa4b36c78377d16c454`. Она содержит штатный
диспетчер S11, более поздние protected publisher и сверка находятся в G02.
S20/G02 IN_PROGRESS. Открыты переключение штатных сервисов, восстановление
до привязки на целевой identity, сверка после ACK, общий pre-pr и Linux CI.

## G02 / S20 · private ar2 и PostgreSQL verify-full · 2026-11-20

`AI-RES-G02`, `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da`. ADR-156 использует отдельный
Compose с текущими PostgreSQL, provision, temporal-schema и migrate.
Реальный ar2 listener авторизовал native Manager Workflow. Exact Run завершился,
сетевые проверки подтвердили PostgreSQL TLS в обеих базах Temporal и для ar2.
Native-контейнер получает только свою фикстуру и CA.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

S20/G02 IN_PROGRESS. Открыты подключение к штатным сервисам и сетям, system
Worker, G-107 replay Outbox и сверка после ACK, общий `pre-pr` и Linux CI.

## G02 / S20 · восстановление Run в тестовом Compose · 2026-11-20

`AI-RES-G02`, `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da`. ADR-155 использует Linux
target `postgres-test` и отдельный тестовый Compose. История точного Run
совпадает в источнике, после восстановления PostgreSQL и после перезапуска
Temporal. Visibility и ACL/mTLS проверены до и после перезапуска.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

Открыты целевая композиция с работающим ar2, TLS к PostgreSQL, G-107 delivery
и сверка после ACK, общий `pre-pr` и Linux CI. S20/G02 IN_PROGRESS.

## G02 / S20 · PostgreSQL и internode mTLS · 2026-11-20

`AI-RES-G02`, `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da` совпал с проверенным `origin/main`.
ADR-154 добавляет временный PostgreSQL для native Temporal с отдельными history
и visibility. Native Workflow завершился, PostgreSQL сохранил исход точного Run.
gRPC History и Matching приняли internode identity и отклонили подключения без
сертификата и с сертификатом от frontend CA.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

S20/G02 IN_PROGRESS. Целевой Compose использует stock Temporal. Открыты
интеграция native build с реальными identities и secrets, TLS к базе,
restart/restore, потерянный Start на целевом транспорте, replay Outbox,
post-ACK и общие gates.

## G02 / S20 · Linux-образ native PoC · 2026-11-20

Worktree `AI-RES-G02`, ветка `feat/g02-tool-registry-manager`, HEAD и
проверенный remote main `7f0c29f9519217dba722ad1f5b6396d8a02216da`.
ADR-153 вводит сборку `infra/temporal_auth_poc/Dockerfile` из Temporal v1.29.7
и закреплённого Go. Модульный кэш наполняется до копирования расширения.
Тесты и компиляция выполняются без сети. Образ фиксирует хэши входов и
бинарника. Probe отвергает неактивный TLS, диагностические listeners,
TLS host overrides, non-loopback и хранилища кроме SQLite.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

Целевой Compose использует stock Temporal. Для целевого native build остаются
PostgreSQL и mTLS композиция, внутренние identities, restore/restart и
supply-chain evidence. S20/G02 IN_PROGRESS. Потерянный Start на целевом
транспорте, replay Outbox, post-ACK, общий pre-pr и Linux CI открыты.

## G02 / S20 · планировщик сверки до ACK · 2026-11-20

`AI-RES-G02`, `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da` совпал с `origin/main`.
ADR-152 добавляет опциональный планировщик в Backend lifespan. JSON-конфигурация
задаёт доверенные проекты, лимиты и отдельную mTLS identity. Курсоры независимы.
Тайм-аут кандидата продвигает обход, следующий круг возвращается к отложенному
Run. Сбой выборки сохраняет курсор. Целевые тесты подтвердили Backend →
native Temporal по mTLS → PostgreSQL audit и коррекцию TERMINATED до ACK.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

Целевой Compose использует исходный Temporal 1.29.7. Нужны отдельная native
сборка для целевого окружения, транспорт/секреты наблюдателя и проверка
deployment-конфигурации. G-107 также требует восстановления потерянного Start
на целевом транспорте, повтора Outbox и сверки эффектов после ACK. S20/G02
остаются IN_PROGRESS. Общий pre-pr и Linux CI открыты.

## G02 / S20 · допуск наблюдателя в native Temporal · 2026-11-20

В `AI-RES-G02`, ветка `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da` совпадает с проверенным `origin/main`.
ADR-151, WORKING native auth-control overlay и migration 0047 `13f3c5d9b7a2`
дают отдельному mTLS-наблюдателю в изолированной сборке Temporal Describe
точного активного Manager Run до ACK. Backend сверяет назначение и пишет
аудит, для 503 native RPC возвращает безопасный UNAVAILABLE. Targeted native,
PostgreSQL upgrade/drift, contracts и быстрые проверки прошли.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

Дальше для G-107 нужны целевая конфигурация observer identity, источник
доверенных областей сканирования и планировщик, повторная доставка Outbox и
сверка побочных эффектов после ACK. Для v0.4 остаются Policy/ACL и подтверждённая
классификация источника. S20/G02 IN_PROGRESS. Общий pre-pr и Linux CI открыты.

## G02 / S20 · пакетная сверка до ACK · 2026-11-20

Worktree `AI-RES-G02`, ветка `feat/g02-tool-registry-manager`, HEAD
`7f0c29f9519217dba722ad1f5b6396d8a02216da` совпал с `origin/main` на GitHub.
Существующий незакоммиченный diff на входе включал 147 путей в обычном status.
ADR-150 добавляет вызов сверки по странице одного проекта. После выборки
каждый точный Run проверяется существующей командой ADR-149. PostgreSQL
и изолированный Temporal подтвердили изоляцию, курсор, атомарный переход
и безопасный повтор. Быстрые проверки и независимые general/Python/security
review прошли для этого среза. [Отчёт и команды](increments/S20_project_epic_intake_manager_REPORT.md).

Следующий шаг S20 — допуск отдельной identity наблюдателя к exact read/describe
по ADR-129 и подключение планировщика к проверенному Backend scope. Затем
повторная доставка и сверка последствий после ACK. Для v0.4 остаются Policy/ACL
и источник подтверждённой классификации. S20/G02 в работе. Общий pre-pr,
Linux CI и Git-доставка ждут общей приёмки. [Паспорт](groups/G02_WORK.md).

## G02 · продолжение в отдельном worktree · 2026-11-19

Рабочая папка `../AI-RES-G02`, ветка `feat/g02-tool-registry-manager`, база
`7f0c29f9519217dba722ad1f5b6396d8a02216da` и существующий незакоммиченный
diff 142 путей на входе. Предыдущий checkpoint ниже сохраняет историю.
Исходный checkout `AI-RES` продолжает содержать прежние локальные правки.
Сверен послемержевый CI SLICE-01 [44367265491](https://github.com/F4nin/AI-RES/actions/runs/44367265491)
на `f5b3211`, conclusion success.

Владелец согласовал вариант NCP-14 с отдельной версией контекста вопросов
для назначенных Epic и Run. Добавлены DOC-086 v0.4, DOC-068 v1.4, manifest v1.6,
зеркало, контрактные тесты и типизированный вход Manager reasoning. Маршрут
v0.4 ждёт защищённого чтения с текущим Policy/ACL и классификацией исходного
ответа. В имеющемся журнале ответ ссылается на interaction, без отдельного
подтверждения классификации текста или product-команды точного ответа.
Нужно подключить источники и границу человека до передачи текста из истории.

Manager Activity повторно проверяет exact ar2 и состояние после чтения.
Зафиксированная отмена между чтением и inference исключает вызов и черновик.

G-107 получил команду reconciliation до подтверждения старта. Реальные
PostgreSQL и изолированный Temporal подтвердили точный Run и атомарный FAILED
для TERMINATED. Состояние сохраняется при отзыве, новом ACK, неверной области
или неоднозначном наблюдении. Остаются production observer admission, периодический
reconciler и post-start/cancel с учётом побочных эффектов. S20/S21 в работе,
условия native ADR-129 и G-107 сохраняются до первого реального producer.
Целевые PostgreSQL/Temporal, native PoC, contracts и независимые review
прошли в описанном локальном scope. Full pre-pr/Linux CI ждут общей
приёмки и отдельного окружения. Штатный Compose активен.
[Паспорт](groups/G02_WORK.md), [отчёт](increments/S20_project_epic_intake_manager_REPORT.md).

## G02 в работе · 2026-11-19

Текущее поручение владельца — реализовать следующую группу G02. Предшествующий
SLICE-01 доставлен PR #34, документация PR #35. Проверенный origin/main и база
отдельного worktree `../AI-RES-G02` — `7f0c29f9519217dba722ad1f5b6396d8a02216da`,
ветка `feat/g02-tool-registry-manager`. Исходный checkout и его локальные правки
сохранены. [Паспорт](groups/G02_WORK.md).

- S17 — локальный Tool Gateway и версия `project.metadata.read/1.0`, текущая
  per-call Policy, отзыв и лимит grant, versioned schemas, аудит, идемпотентный
  путь для будущих локальных команд, MCP adapter по точному allowlist.
  Миграция 0027 `6e23a65c9ce0`. Два независимых повторных review локального среза
  дали APPROVE и 0 CRITICAL/HIGH. Runtime вход и выдача grant относятся к
  следующим стадиям Gate/WorkerRun. Полная приёмка группы ещё впереди.
- S20 — реализованы изолированная проекция вопросов и кодек ar2. Владелец
  явно разрешил изменение нормативной карты ролей и защищённого внутреннего
  контракта. DOC-068 v1.2, DOC-084 v0.2, DOC-082 v1.4 и зеркало обновлены.
  Native Temporal PoC прошёл для mTLS, SAN, queue ACL и permit/deny по
  PostgreSQL receipt. Код v2 Operation controller прошёл изолированный ASGI/PG
  тест. Intake и раздельное решение человека сохраняются в PostgreSQL.
  LangGraph 1.2.22 использует LLMGatewayPort, детерминированный gateway только в тестах.
  Private TLS client/listener и проверка обязательной подписи реализованы отдельно.
  После согласия владельца DOC-068 v1.3/DOC-085 v0.3 ограничивают три команды:
  чтение назначенного сообщения, сохранение черновика, материализация только
  утверждённых задач. PostgreSQL role/RLS и ASGI endpoint проверены с ар2.
  0040–0041 добавляют scoped grants и обязательную связь Task с одобренным
  пунктом при commit. 0042–0046 хранят digest выданных задач, сверяют точное
  назначение и аудируют native action. Native Temporal успешно подтвердил
  Start, зарегистрировал выдачу Workflow Task и Activity через PostgreSQL,
  принял completion и подтвердил `SUCCEEDED` в нативной истории и Operation.
  Тест проверил отсутствие текста сообщения и черновика в истории.
  Отдельный локальный сквозной тест провёл
  публичный 202 → PostgreSQL + Outbox → Temporal → потерянный ACK и
  восстановление Run по первому событию → private TLS/ar2 → draft. До
  восстановления ACK получил отказ и LLM-вызовы были 0, после — одна
  попытка через детерминированный gateway. Повтор Outbox узнал Run без Start.
  Legacy ar1 отказывает назначенным операциям. До первого реального producer
  нужны полная авторизация команд в native Temporal, отдельная Compose-сеть
  и связанный G-107 service. Штатная запись и проактивная выдача вопросов
  остаются в S20. DOC-085 v0.3 отвечает только `operationId` и `message`.
  Версионированный контекст предыдущих вопросов и ответов для Manager
  ожидает отдельного согласования владельца.
- S21 IN_PROGRESS. Scoped owner decision по NCP-08 сохраняет createTask v1.3/201
  и вводит 409 при отсутствии/неоднозначности утверждённого PlanItem. Добавлены
  read/decision overlay, DAG, exact approval, операции и Task mapping.
  PostgreSQL HTTP-проверки, private TLS и Temporal replay прошли. Сквозной
  тест провёл событие уже зафиксированного решения человека через backend
  preparation и PlanExecutionWorkflow. PLAN_EXECUTION, назначение и START
  Outbox записываются атомарно. Созданы две выбранные задачи в PROPOSED,
  закрыта отмена, WorkerRun отсутствует. Подключение доставщика event consumer,
  native cancel/read enforcement и общие runtime gates открыты.
  [Отчёт](increments/S21_plan_task_orchestration_REPORT.md).
- Проверки: полный backend на предыдущем срезе 3289 passed/540 warnings;
  последующие targeted PostgreSQL/Temporal/TLS/migrations 56 passed/1 warning,
  широкий targeted срез до последних исправлений 245 passed/1 warning,
  contracts 37 passed, infra 221 passed и 148 runtime skipped с рабочей
  защитой по Compose working_dir. Ранний infra-test затронул мониторинг
  исходного dev Compose-проекта. Шесть сервисов восстановлены из исходного
  checkout, проверены состояния и исходная schema revision c97e3bf386f1.
  Тот прогон не считается evidence. Дальнейшие тесты используют изолированные
  контейнеры и штатную защиту от другого checkout. После 0046 прошли 22 проверки
  PostgreSQL, включая миграции и drift, и 3 проверки сценария Manager → Plan.
  Полный pre-pr требует отдельного Docker daemon и отдельного host loopback
  из-за общих портов, сетей и образов, которые используют runtime тесты.
- Текущий diff включает изменения backend, internal contracts, нормативный
  scope по отдельному согласию и изолированный PoC. Платные модельные вызовы,
  публичный маршрут Manager и новый production credential не запускались.
  Общая доставка в одном PR после реализации, review и полного CI по §11.

Ниже исторические остановки до нового поручения.

**SLICE-01 ЗАВЕРШЁН: VERIFIED, 2026-11-18. STOP по прямому указанию владельца.**
Владелец обновит контекст и отдельно даст approval на следующую разработку.
S17/G02 и следующий этап группы НЕ НАЧИНАТЬ; обещание будущего approval не является разрешением.

Реальный V3 прошёл: один FR о списке статей главной страницы, exact source quote в
строке7, WorkerResult1.1/provenance/type/secret checks PASS. Результат предъявлен
владельцу. [Result](reviews/SLICE-01_RESULT.json), [report](increments/SLICE-01_requirements_experiment_REPORT.md).
Это кандидат из публичного MIT RealWorld, не утверждённое требование AI RES.

Общий SLICE account10USD: 6KNOWNcalls, used0.0032058USD, remaining9.9967942,
UNKNOWN/pending/blocked0. Бюджет/регионcn уже утверждены, обычные INTERNAL без ПДн/тайны.
Старый technicalaccount/runtime сохранён. Личная MFA/profile/identity acceptance
фактические: APPROVEDprofile1/version1, currentgeneration3, один profile approval audit.
Actor approvals выполнены человеком в Terminal; агент не вводил OTP/ПРИНИМАЮ.

V1 diagnostic cause утрачен; V2 quarantine выявил два JSON-docs вместо outer object
и locator12 вместо actual15. V3 prompt даёт явную структуру/numberedLines, validator
не исправляет/не ослабляет ответ. Private source-v1/v2, планы/история сохранены.
V3manifest a2405a10…, prompt71a2791d…, source hashes в TOOLING_EVIDENCE_V3.json.
Один wallet с append AUTHORIZE_VERSION; oldrefs retired. Private current artifacts
infra/secrets/slice01/authorization-2026-11-18/versions/3/results; wallet в корне.
НЕ reset/init/replay. Все три owned SLICE runtime остановлены, volumes/основной стек
не удалялись. Новых model calls не нужно. Product/src/canonical/contracts/schema не менялись.

Полный localpre-pr exit0: contracts22/Renovate10/backend3228(541warnings)/infra369/
runtime148/PoC19; audit0vulns,21imagepins/0mismatch,secrets0. Fast1896PASS/4warnings,
V3affected87PASS, explicitmypy10PASS; MFAcompat28PASS и independent APPROVE/open0.
45startupfiles прочитаны доlive; ранний порядок чтения до первой реализации нарушен,
это явно записано. Все final source reviews APPROVE/open0, evidence не подменяет semantic QA.

Код commit54730eb1d19b2f2443fe4ba53888bbb32938ab4f pushed и MERGED PR34:
https://github.com/F4nin/AI-RES/pull/34. Mergef5b3211b4496cfa9fb10934af3023129923cbd0f,
дерево dba5f6a4808f80abdf3b6254f59a1e740231143b идентично проверенному source.
PrimaryLinuxCI44363805060 SUCCESS: backend3228/541warnings/908.55s, infra-static221,
runtime148/152.84s,PoC19,audit/secrets/digests/hadolint/actionlint/own-imageSCM PASS.
Contracts44363804982 SUCCESS. DuplicatepushCI44363791071 CANCELLED, неPASS.
Postmerge44367265491 был RUNNING при проверке; не приписывать ему SUCCESS;
postmergecontracts44367265219 SUCCESS. При новой команде проверить его актуальное состояние.
[CI evidence](reviews/SLICE-01_CI_EVIDENCE.json) фиксирует разные SHA/run IDs честно.

Финальные implementation docs оформляются отдельным docs-only closeout без новой
разработки/повтора runtime tests; source54730eb неизменен. Рабочая ветка
feat/g02-manager-tools-planning, main fetched в origin/main; ветка не переключалась.
Исходный user diff сохранён отдельно: старые префиксы HANDOFF/STATUS/KNOWN_GAPS,
G02_WORK/report/hash evidence. candidate_tariff.json не stage. Эти изменения не
включены в SLICE source commit. Ниже сохранённая история прежнего STOP, не текущий статус.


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

**Остановка2026-11-18 по просьбе владельца:** текущие тесты закончены, сохранить
продолжение и сообщить, чтобы владелец обновилконтекст. Новую работу/интеграцию
до продолжения не начинать. Общее поручение остаётся: закончить допуск Flash как
конечный MVP-результат, затем вернуться к группам; не создавать новые prepстадии.
G156 IN_PROGRESS, G02/S17/S20/S21 NOT_STARTED; profile/human/SLICE ещёнепройдены.

**Исправление после замечания владельца:** push документационного checkpoint был
лишним: он автоматически запустил повторный PR CI44312593429 на docsHEAD1e971f5.
Повтор отменён, GitHub подтвердил COMPLETED/CANCELLED. Это не PASS нового SHA.
Проверенный runtime-код остаётся38f5955 (оба CI SUCCESS), sourcebyte-identical1e.
До новой команды владельца не запускать работу, тесты, commit/push или CI;
не перезапускать CI только ради сохранения контекста. Последние правки handoff,
status/report сохранены ЛОКАЛЬНО без commit/push. Владелец обновляет контекст.
Contracts1e44312593676/44312587592PASS. Untracked runtimeinput
infra/llm_poc/candidate_tariff.json намеренно не committed. WIP373 не интегрирован.

**Проверенный CODEHEAD38f5955b4c363b5a0a38c6e1db69de5daeb97aff**, ветка
feat/g02-manager-tools-planning, draft[PR34](https://github.com/F4nin/AI-RES/pull/34),
не merged. [PRCI44308595231](https://github.com/F4nin/AI-RES/actions/runs/44308595231)
ALLJOBS SUCCESS: backend2740/541warnings/1186.47s(19:46), dependencyauditclean.
[PushCI44308586420](https://github.com/F4nin/AI-RES/actions/runs/44308586420)alljobsPASS,
backend2740/870.89s(14:30); оба contracts38PASS(44308595171/44308586258).
Static/runtime/supplychainPASS; старые896FAIL/abeCANCELLED не засчитываются.
Full localpre-pr ранееPASS:backend2740/infra369/runtime148/poc19/contracts22.
Current3fileGo fix: normal/race8parent+42sub twicePASS,vet0,native12PASS/152.32s,
secret0. Exact source hashes [artifact](reviews/G02_CONFIGURATION_INTEGRITY_ROUTING_CODE_HASHES.json).
Документационныйcheckpointпосле38 не меняетэтотcode; не приписыватьему CIновогоSHA.

**Concretebug закрыт technicalevidence:** optionalroutingstore=nil сохраняет основной
ConfigStore/governance/auth и fullSQL/stickyguard, убирает unused15minregistryGC.
Imagec52717deb74c85d4980e0710464a76942ec091daacdb1e11d266ab1e068864a9,
binary2915a33294b510562bfd16a4083b70c77afac34f4ca99ebebe220285d1b49212.
[922.37s/182healthchecksPASS](reviews/G02_CONFIGURATION_INTEGRITY_ROUTING_IDLE_EVIDENCE.json),
0providercalls/controlsunchanged.2independentsourceAPPROVE/open0. Diagnostic clone
удалён; finalownedBF/control/relay +mainstack сохраненыдляпродолжения, volumesretained.

**Provider/budget:** [6realcases](reviews/G02_FLASH_LIVE_EVIDENCE.json).
TEXT/JSON/TOOL/SSE COMPLETE/capabilitytrue/stablefingerprint
bc19ba97cbe016479903222bb1578db6, allmodelIDsdeepseek-flash/providerdeepseek.
CANCELclosed: initialCLIunconfirmed, laterSETTLEDUNKNOWN/full0.6003072reserve.
TIMEOUTdefault10s completedfast: timeoutNOTOBSERVED,notPASS.6of8attemptsused,
used+reserved0.6005034USD,remaining9.3994966,pendingfalse/blockedfalse; actualbilling
notverified. NOreset/newwallet/autoretry. Originalaccount/setup/evidence in ignored
infra/secrets/candidate/setup-location.json; providerplaintext0600 ONLYrelay,
SOPSarchivekept, no keyprinted. Main24secretsunchanged. PrivateTLS401/signed400PASS.
Helper-local Dockerobserver required(MacDockerAPI Config.OnBuild differs).
Relayextra_hosts llm-poc-control=172.29.156.10, TLS/SAN/CA unchanged;18+10isolation
checksAPPROVE. Actualfinalcandidatepreparedc527+descriptor38; afterdocsHEAD1e sourceRevisioncheck
будетfailclosed: пересоздатьactualsourcebindingтолькопередразрешённымследующимcall; no morepaid since6.
Initial/tmp preflight script asserts0attempts: DO NOTreuse/reset; futurebalance must
honourcurrent6/remaining2. Before any furthercall checkcurrentactualsource/descriptor,
image/boot/tariff/account; currentstoredphase mayneedexplicitoperatorresume.

**Separateproductwiring DRAFT saved in LOCALGIT, not integrated/published:** branch
wip/g156-observed-wiring-checkpoint, commit37338251fc2525a5b9bfb378b9bd1d19ceba9fb4,
worktree /tmp/g156-observed-wiring-38f5955. [Checkpoint+14hashes/commands/logs](reviews/G02_OBSERVED_WIRING_DRAFT_CHECKPOINT.json).
Pure1495PASS/4warnings/10.50s,Ruff0,mypy198,imports15; NO PG/pre-pr/LinuxCI/provider/
independentreview forDRAFT. Root38 doesNOTcontainthiscode. KnownHIGH: SSEidentity
X→approvedY canfinalizeVALIDATED(Y) despiteoutputrefusal, notdurablyblockingnextcall.
FIRST nextfix: onanyintra-streamidentity/ref inconsistency finalizemalformed/no
observation +reverse-drift regression. Then independentgeneral/securityreview,
integration+affectedproducttests/fullpre-pr/newexactCI inSAMEMVPpoint. Draftobserved
SSE buffers withinexistingmax_stream_bytes untildurablefinalize; immutable incremental.

**Do notfakecomplete:** normalproductfactory/port implementation is stillDRAFT.
Real fullprofileactivation/globalhumanapproval CLI currentlymissing, existingidentity
executor onlyACCEPT_IDENTITY/BLOCK and doesnotsetprofileAPPROVED. Owner/migrator may
provisionCANDIDATE perADR106, butcredential/chat is nothumanAuthSession. Before actual
activation requireexacthuman/Bifrost/profileacceptance, realowneraccount/session/MFA/
binding+explicitpolicypermissions (packagedpolicycurrentlydeniesmodelactions); admin
bootstrap hasNOTbeen authorized. Classification/egresslabels+exactoperatingbudget
remainOD21;10USDtechnicalbudget doesnotauthorizeSLICE/production. Do notinventALLOW,
businessvalues, monthly50WORKING, ornewgrants. Finishnecessarycode withdefaultdeny;
askonlyconcretenondelegableownerdecisions afterreviewableresult. Mainrelease/deployment
notauthorized. SLICEdata/license/separatebudget beforeS17, ADR129/G107 beforeS20.

Исторические checkpoints ниже сохраняются как evidence, не очередь новых стадий.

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

**Git/сохранность:** `feat/g02-manager-tools-planning`, HEAD `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`; исходные108локальных файлов сохранены. Новый host-scope в uncommitted worktree, commit/push/PR/newCI не было. Frozen0020–24/SDK patch/build/canonical/main stack/secrets не менялись этим срезом. PG tests только disposable Testcontainers; контейнеры завершены, основной runtime сохранён. FullG156/pre-pr/LinuxCI/live/approval NOT VERIFIED. Final checks ниже в отчёте; временные логи не обязательны для восстановления.

Записи ниже — исторические checkpoints; прежние «остановиться/дальше host» относятся к состоянию до указанного возобновления.

**ОСТАНОВКА ПО ПРОСЬБЕ ВЛАДЕЛЬЦА,2026-11-18 (Москва):** закончить текущий пункт и продолжить завтра после новой команды. Текущий пункт **ADR135 SDK/build/native-fixture локально TESTED**, не весь G156. Никакую следующую реализацию сегодня не начинать. G02/S17/S20/S21 NOT_STARTED и требуют нового явного согласия после фактического завершения подготовки.

**Точка возобновления:** прочитать полный AGENTS/CONTEXT_RETENTION, этот handoff, [G02_WORK](groups/G02_WORK.md), [план](groups/G02_FLASH_ADMISSION.md) и фактический Git. SDK patch/сборку с нуля не повторять без новой причины: Go normal/race11parents+134subPASS,vet0; cold image/provenance PASS278.63s; pure14PASS и joint native32PASS(24patched+8official,27deselected),35.70s. Source-only Go/general/security review всех компонентов APPROVE/open0, actual runtime исполняли авторы отдельно. [Полный отчёт/точные команды](increments/G02_bifrost_candidate_patch_REPORT.md), [review](reviews/G02_BIFROST_PATCH_REVIEWS.md), [proof](reviews/G02_BIFROST_BUILD_PROVENANCE.json), [9file hashes](reviews/G02_BIFROST_PATCH_CODE_HASHES.json). Original official-image fingerprint-loss negative сохранён; исправленный candidate native SSE VALUE/ABSENT/NULL и drift/auth/cancel/timeout прошли на fake provider. Это не реальные model metadata/approval.

**Дальше только подготовка:** ближайший unfinished seam — concrete development host composition/gate для готового candidate runner: fixed original account/manifest, actual source/config/image binding, tariff freshness без придуманногоTTL, final revalidation, безопасные secret mounts и закрытие ресурсов. Сначала уточнить точный plan по существующим interfaces/ADR134, затем реализовать уже разрешённый scope. Не создавать real account/tariff/profile approval или включать provider key без готового setup; значение ключа не просить в чате. Product admission/owner lifecycle/wiring остаётся своим блоком. Всего до G02/S17 остаются5крупных блоков: admission/wiring; trustedhost/freshness/key setup; final security/regression/pre-pr/LinuxCI; real technical calls+human acceptance; SLICE01(data/license/separatebudget). До S20 отдельно ADR129/G107. Дата продолжения не обнуляет original10USD/8attempt authorization2026-11-17.

**Git/runtime:** `feat/g02-manager-tools-planning`, HEAD `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`, всё в uncommitted worktree; commit/push/PR/merge/newCI не было. Исходные NCP16/OD19/canonical/mirror changes сохранены и не включаются автоматически в будущий commit. Temporary runtime cleanup/release выполнен, SDK/source/build caches оставлены; main stack/API/official image tags/данные/секреты не менялись текущим пунктом. Current candidate image `sha256:ab781fd7c8032ead0009e62b577c40e29503b73e47e84742f4dd1670a8a62615`, actual binary `08a355456ba9947a1fe009587e2eb4525cf1b3a0158649d968adc9a1cd4f99b8`, SDK patch `ec45313c57bb94c75fbec20725b5b41205159012ed131547ccadb4ba7355b025`, linux/arm64. Cache/tmp не обязательны: checked build tooling поддерживает fresh source fetch/build. Modelcalls/spend0, реальные keys/accounts/profile approvals отсутствуют.

Final docs/scope checks:74canonical/73hashes0mismatch,339localfilelinks0missing,9currentSDK/build/testhashes0mismatch; original40files30byte-identical+10authorizeddocedits/0missing. Diffcheck0/secrets0. После owner stop выполнялись только сохранение документации и проверки её/сохранности, не новая реализация/runtime.

**Актуальная граница поручения, 2026-11-17:** владелец разрешил продолжать только подготовительные шаги и попросил обязательно сообщить об их завершении; **G02 не начинать без нового явного согласия**. S17/S20/S21 NOT_STARTED; статус продуктовой группы NOT_STARTED, подготовка G156 IN_PROGRESS. Старые ниже формулировки G02 IN_PROGRESS относились к подготовке и не дают автоматического разрешения начать S17 после SLICE. Готовность подготовки ещё не заявлена: guard foundation и honest observed representation локально TESTED; owner lifecycle/ledger/probe/live acceptance/SLICE остаются своими условиями.

**ADR135, завершающий checkpoint:** SDK/build/native fixtures локально TESTED; подробности/следующий шаг в новой сводке выше. Закрыты SDK compile/integrity/mixed-family findings, build promisor/env/binary-proof findings и fixture auth/postdispatch evidence gaps; scoped findings0. Final fast1281passed/4warnings,mypy191files,15importsKEPT; infra4Compose/0violations,secrets0. Полный G156/pre-pr/LinuxCI/live/human/SLICE NOT VERIFIED. Работу остановить до новой команды владельца.

**Текущая работа / ADR134,2026-11-18: candidate egress IN_PROGRESS.** Codec/private control/TLS/client/relay/profileless probe/runner локально TESTED. Fast exit0:1281passed/4warnings,Ruff0,mypy191files,15importsKEPT. Runner29unit+14realPG=43passed7.43s, independent security re-review APPROVE/open0 после source-discovery и fd/flock fixes. RealTLS/PG18passed отдельным run; relay78unit. **Actual official Bifrost2.5.1 теряет fingerprint в synthetic terminal SSE chunk**: adapter правильно отказывает; fixture8passed включает этот negative case, не SSE readiness. TEXT/JSON/TOOL fake-upstream проходят. Primary-source SDK cause локализована, patch/image upgrade не применялись. Portable fixture own-image build+21cases PASS(13bootstrap/security+8actualBifrost), security re-review APPROVE/open0; runtime освобождён, main stack не перезапускался. Concrete trusted host/freshness/key setup, product observed wiring/owner lifecycle, live acceptance и SLICE остаются. Product apps/factory/immutable guards и frozen0020–24 не менялись; keys/calls/real accounts/tariffs/spend0. Общий pre-pr/Linux CI/Git delivery текущего diff отсутствуют. [Отчёт](increments/G02_candidate_egress_preparation_REPORT.md), [review](reviews/G02_CANDIDATE_EGRESS_REVIEWS.md). Подготовка не завершена; G02/S17/S20/S21 NOT_STARTED до нового согласия. Старые ниже «runner отсутствует/только план» — исторические checkpoints.

**G156 / ADR133 — paid ledger локально TESTED, 2026-11-17.**0024 `a75c0eb164d9` frozen после disposable PG apply; один original authorization budget≤10USD/≤8attempts, durable reserve/onceclaim, UNKNOWN full hold, block/audit и permanent bodyhash uniqueness. Автор34PGcases; root40PGcases с отдельными процессами/logical restore, fast957passed/4warnings/mypy182files/15contractsKEPT и actual drift/upgrades/security6passed; всё exit0. Два final independent database/Python и security APPROVE/open0. Snapshot reviewed: total657add/1del к HEAD, включая предыдущие guard/mode changes. [Отчёт](increments/G02_flash_paid_ledger_REPORT.md), [review](reviews/G02_PAID_LEDGER_REVIEWS.md). Следующий незавершённый шаг — private-TLS candidate egress claim у relay + bounded runner; он только спланирован read-only. Ledger не даёт live authority; keys/calls/spend0, real accounts/tariffs не seed-ились. Full pre-pr/Linux CI текущего diff нет; подготовка не завершена, G02/S17/S20/S21 не начинаются. Ветка/HEAD прежние, все исходные локальные изменения сохранены; Git delivery не выполнялась.

**G156 durable foundation / ADR132, 2026-11-17:** реализованы0020–0022 и отключённый backend guard: immutable generations, profile-wide pending barrier, sticky block, metadata-only audit, narrow grants/FORCE RLS. Targeted PostgreSQL16:32passed/0failed/skipped, отдельные процессы и настоящий logical dump/restore; independent database/Python и security final APPROVE/open0. Full backend run:1901passed/3failed (legacy expectations); после точечных исправлений все3 + upgrades/drift/offline gates:11passed,exit0. Полный backend повторно ещё не объявлен PASS; pre-pr/Linux CI нет. 0023 honest observed mode/readonly reference теперь локально TESTED:56PGpassed,fast957passed/mypy180files,actual drift/upgrades/legacy7passed;два independent APPROVE. Nullable pin только exact Flash explicit mode, pinned DTO/factory/Bifrost guard не включены. Следующий шаг — ledger/isolated candidate permit/runner. Ledger/candidate runner/key/live/human approval/SLICE остаются. [Отчёт](increments/G02_model_admission_persistence_REPORT.md), [review](reviews/G02_MODEL_ADMISSION_REVIEWS.md). Исторические ниже «no DB/runtime» относятся к раннему validator checkpoint; основной dev-стек/secrets/платные вызовы не затронуты, применялись только disposable PG tests.

**G02 / ADR131 — делегированный выбор состава metadata реализован, 2026-11-17.** Владелец поручил принять решение по концепции AI RES и реализовать. Выбран обязательный fingerprint VALUE для Flash expectation; candidate observations сохраняют ABSENT/NULL как факты. Новый contract0.2/schema/parser/direct constructor; историческая schema0.1 сохранена, активный parser её отвергает. Прежний вопрос optional/mandatory CLOSED, повторно не спрашивать. Точные live values/evidence и Bifrost/profile всё ещё требуют отдельной человеческой приёмки. [ADR131](decisions/ADR-131-flash-required-fingerprint.md), [план](groups/G02_FLASH_ADMISSION.md). Сводки ниже — предыдущие checkpoints0.1; PENDING относится только к фактическим значениям/допуску после этого уточнения.

База/ветка прежние: `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`, `feat/g02-manager-tools-planning`; на старте38локальных файлов сохранены. TDD RED5failed, GREEN121targetedpassed; независимые Python/code и security reviewAPPROVE/open0. Финальные fast/contracts/документы и SHA256 дельты — в [отчёте](increments/G02_flash_admission_preparation_REPORT.md). No DB/public API/secret/runtime changes и modelcalls0. Группа IN_PROGRESS: следующий разрешённый scope — durable G156/ledger/probe, затем реальные evidence/approval и отдельно SLICE01 перед S17; ADR129/G107 до S20. Ни одна внешняя предпосылка не закрыта наличием этого решения.

Delta0.2 final:fast957passed/4warnings,ruff0,mypy174files0issues,15importcontractsKEPT; contracts-check6/6+22passed;prompts40/0,secrets0,diffcheck0,exit0. Registry74canonical/73hashes0mismatch,242localfilelinks0missing. Initial38files:23byte-identical+15authorizededits0unexpected; oldschema0.1 unchanged. Security docs delta finalAPPROVE/open0 отдельно от code verdict. Полный pre-pr/LinuxCI/product admission не выполнялись; hashes/точные команды в текущем checkpoint отчёта, нижние0.1results исторические.

**G02, поручение 2026-11-17: подготовка IN_PROGRESS.** Паспорт впервые создан: [G02_WORK](groups/G02_WORK.md). Состав S17→S20→S21 сохранён, все три NOT_STARTED. Ближайшая незавершённая предпосылка — G156 Flash admission по ADR128 → затем SLICE01 с отдельным бюджетом → S17. OD19/ADR129 enforcement и G107 reconciler+allowlist нужны до первого producer S20; это не замена SLICE. S16/G01/ARCH01/DEP01 не повторять.

Offline validator local evidence: targeted245passed (108new), общий `make pre-push-fast` exit0/944passed/4warnings,ruff0,mypy174files0issues,15importcontractsKEPT; contracts-check6/6 +22tests; два независимых finalAPPROVE/openfindings0. Prompts40/0,secrets0,diffcheck0;74canonical/73hashes/0mismatch,224localfilelinks/0missing на финальном checkpoint. Original29files:20byte-identical,9implementationdocs дополнены/уточнены без удаления исходных записей. Никакой product admission/runtime/DB verification или LinuxCI этим не заявлены. Ответ владельца на один текущий вопрос о metadata составе ещё PENDING; контекст вопроса — DECISIONS_PENDING и план§2.

Ветка `feat/g02-manager-tools-planning` создана от проверенного `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`; исходные29локальных файлов NCP16/OD19 сохранены. Текущий срез — новый WORKING observation/expectation contract, чистый parser/comparison и tests (ADR130), без product wiring/DB/secret/model calls. **Полный G156 IMPLEMENTATION NOT VERIFIED**: durable generation/block/audit/reapproval/ledger/candidate path ещё не реализованы. [Точный scope/минимальный paid plan](groups/G02_FLASH_ADMISSION.md), [отчёт](increments/G02_flash_admission_preparation_REPORT.md). Цена проверена по официальным docs; план≤8attempts,верхнийрезерв4.8024576USD в существующем общем потолке10USD; это расчёт, расход0. Ключ не подключён; schema/metadata и значения требуют human acceptance до включения, первый ответ не autoapproval. Новое CI/commit/PR/merge не выполнялись; результаты текущих локальных проверок — в отчёте, исторический CI им не приписывать.

Текущий безопасный шаг — завершать отключённый G156 по плану, сверяя границы с owner acceptance metadata. До live calls нужны проверенные ledger/probe/key setup, а до включения — весь evidence и отдельные owner approvals. Вопросы владельца по одному; не требовать повторного выбора ADR128/129 или нового разрешения на уже утверждённый10USD technical scope. Ниже сохранены исторические checkpoints; актуальна эта сводка.

**OD-19, делегирование владельца 2026-11-17:** выбор технического механизма принят Implementation Lead в [ADR-129](decisions/ADR-129-runtime-transport-and-authority.md) с учётом уже реализованных узлов. Сохраняются1Temporal namespace/2queues, отдельные Manager/Worker Runtime и общий pool9специализаций. Выбраны mTLS+native RPC/resource authorizer с durable task-issuance receipts; Platform API privateTLS+Ed25519 request binding, отдельный audience, durable nonces и server-owned execution assignments, узкая DB role/RLS/audit. **Это решение и план, не реализация:** protocolPoC NOT VERIFIED, код/контракты/миграции/секреты не менялись; G104/G106/G111 остаются OPEN до evidence, G107 reconciler+allowlist обязателен до первого producer. Owner-вопрос выбора механизма закрыт делегированием; rights/BASELINED/human/model/budget/SLICE gates не расширены.

OD19 checkpoint: `docs/ncp16-flash-identity-exception`, HEAD/base `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`,29локальных изменённых/новых файлов вместе с исходным NCP16 scope. ADR129 independent initial+delta APPROVE,2MEDIUM исправлены/open0; prompts40/0,secret0,diffcheck0,manifest74canonical/73hashes0mismatch,147local links0missing; команды exit0. Отчёт `increments/OD19_runtime_auth_decision_REPORT.md`, review `reviews/OD19_RUNTIME_AUTH_REVIEW.md`. Runtime/DB/wire/secret changes и платных calls нет; commit/push/PR не выполнялись. Дальнейший шаг — protocol PoC и реализация по отдельному поручению, с прежними G02/SLICE/model/security предпосылками.


**NCP-16, решение владельца 2026-11-17: ACCEPTED вариант B только для DeepSeek Flash первого среза.** Нормативная развилка закрыта; DOC-075/076/078 v1.1 и manifest v1.3 фиксируют исключение. Управляемые версии AI RES неизменяемы; наблюдаемая provider identity отделена, drift блокирует результат и дальнейшие вызовы затронутого профиля до повторной человеческой приёмки. Скрытый drift/возврат прежней модели не гарантируются. Это документационное изменение: identity/admission/drift runtime NOT IMPLEMENTED/NOT VERIFIED, профиль/Bifrost не утверждены, платные вызовы не разрешены. G-156 сохраняет технические условия допуска; SLICE-01 и G02 не разблокированы автоматически. Доступ к кабинету DeepSeek есть, владелец может создать ключ в любой момент; значение ключа не получено/не подключено. Последующим прямым решением владельца установлен общий потолок 10 USD на технический прогон допуска Flash/Bifrost, включая retries/ошибки с возможным списанием. Это не целевой расход и не лимит на каждый запуск; SLICE-01 автоматически не включён. До вызовов подготовить минимальный план с актуальными тарифами/верхней оценкой и контролем остатка; ключ ещё не подключён. [ADR-128](decisions/ADR-128-flash-observed-identity-exception.md).

Checkpoint записи решения: ветка `docs/ncp16-flash-identity-exception`, проверенная база `db8d4af34b0933aa2562adcf072b717eb0e3e3e9`,26изменённых/новых файлов docs+manifest-pointer, до начала дерево чистое; commit/push/PR не выполнялись. Contracts-check6/6 и contracts-test22passed exit0, prompts40/0,secret0,diffcheck0; manifest74canonical/73hashes и133local links0issues; независимое finalAPPROVE/openfindings0. Отчёт `increments/NCP16_flash_identity_exception_REPORT.md`, review `reviews/NCP16_EXCEPTION_REVIEW.md`. Код/wire/данные/runtime не менялись, модельных calls0. Остальные вопросы G02 ещё не решены.


**Текущий процесс, ADR127:** по новому прямому поручению владельца сначала реализуется весь состав группы, затем общая отладка/review/gates и один PR; внутренние контракты не требуют промежуточного DONE/merge, внешние зависимости требуют DONE. Код S18 не меняется; PR33 также доставляет согласованные групповые правила. Предыдущие12 governance hunks исходно исключались из source7dd8475, теперь относящиеся к групповому процессу файлы включены по новому поручению, без перезаписи истории.

**Завершение G01, 2026-11-17:** S19 VERIFIED/DONE (PR31 merge99e5ec1, closeout PR32 d5342ac); S18 VERIFIED/DONE поADR032: source7dd847526fb7d713b6149d1dc37b12d0e9999ada,localpre-pr exit0,finaltargeted186,3independentAPPROVE,all8Linuxpush/PRchecksSUCCESS (backend1751/infra-static221/runtime148/contracts22/PoC19). [PR33](https://github.com/F4nin/AI-RES/pull/33) доставляет source и эту закрывающую docs-only дельту; после успешных finalchecks/merge G01 DONE. Точный финальный head/merge и post-merge CI сверяются по PR/Git; source/schema/tests не меняются после7dd8475. [Отчёт](increments/S18_rules_registry_rules_engine_REPORT.md), [review](reviews/S18_IMPLEMENTATION_REVIEWS.md), [паспорт](groups/G01_WORK.md). Остановиться после delivery, другую группу не выбирать. G157/G158 production binding/catalogue/permissions/OD14/pool admission и полная готовность продукта остаются открыты. Source7dd8475 исключал исходные12 governance изменений; новое поручение ADR127 включает group-process scope, как указано выше. Ниже сохранены предыдущие checkpoints; текущая сводка имеет приоритет для восстановления этапа.


**Сверено:** 2026-11-17 по отчётам этапов, Git и фактическим локальным приёмочным проверкам Codex. Evidence и ограничения — `DECISIONS_PENDING.md`, «Локальная приёмка Codex и публикация результатов». Результат Linux CI проверять по SHA опубликованного коммита, не выводить из локального PASS. `.claude/hooks/session-brief.mjs` подставляет первые 60 строк только в Claude Code; Codex должен читать этот файл явно.

## Текущее состояние

- **G01 IN_PROGRESS: S19 VERIFIED/DONE, S18 NOT_STARTED.** Прямое поручение владельца на S19 → S18 сохраняется. [S19 report](increments/S19_context_package_versioning_REPORT.md), [reviews](reviews/S19_IMPLEMENTATION_REVIEWS.md), [паспорт](groups/G01_WORK.md), ADR125. PR31 MERGED15:17:13UTC, head a2752087d8a40189a44667ef770c0f3665301942, merge99e5ec15cfb2343022cd972f0b66e4adfccbe435; fetch/diff подтвердил identical trees.
- S19 local pre-pr exit0: backend1565/541warnings,infra369,отдельныйruntime148,contracts22,Renovate10,PoC19,failed/errors/skipped0; targeted107,fast695/14kept,audit0knownvulns,digests21/0mismatch,secrets24/0written. Все8 exact-head Linux checks success (ci44110008365/44110036973, contracts44110008513/44110037177). Отдельные exact-merge ci44112572923/contracts44112573004 success: backend1565,infra-static221,runtime148,PoC19,contracts22,Renovate10; audits/digests/SBOM/secret gates success. 3 independent blind-first reviews + delta APPROVE/openfindings0; mutation старого lock order обнаружена2/2.
- Текущая docs/s19-closeout от99e5ec1 меняет только evidence/status; её доставку/HEAD/CI проверить через Git перед S18. Initial12 governance docs сохранены отдельно unstaged, не включать автоматически. Нет новых model calls/permissions/public routes; G157 — будущий caller authorization/pool-pressure, остальные G72/G73 не закрыты. Следующий безопасный шаг — завершить docs closeout, затем S18 с повторной проверкой S06/S07 и canonical/rules; авторизация группы уже есть. Подготовленное ранее «ни одна группа не запущена» ниже — исторический snapshot.

- **Групповой подход принят владельцем 2026-11-17 (ADR-124):** [DEVELOPMENT_GROUPS.md](DEVELOPMENT_GROUPS.md) объединяет оставшиеся S17–S39 в G01–G08, сохраняя градацию и все gates Sxx. Команда на группу разрешает переходы внутри неё после завершения текущего этапа и DONE зависимостей; «следующий пункт» остаётся одним инкрементом. [Шаблон паспорта](tooling/GROUP_WORK_TEMPLATE.md), правила AGENTS §11/CONTEXT_RETENTION. Несколько окон — отдельные worktrees, координатор общих файлов и последовательное владение текущим runtime. S16 DONE/real-profile NOT VERIFIED и SLICE-01 перед S17 сохраняются. Сейчас выполнено только документирование, ни одна группа не запущена. Исходная чистая база main `745e7d989a75b5457497742e371f60aa8e33ffc0`; текущий HEAD/diff/доставку проверять через Git. Следующий шаг — явное поручение на выбранную группу; рекомендуемый независимый пилот G01 + foundation S35 из G06 требует отдельного запуска.

- **S16 DONE по прямому решению владельца2026-11-17 в уточнённом техническом scope (ADR-123).** Основной результат — механизм LLM Gateway/подключения провайдеров: HTTP/SSE transport, fixed relay, unknown-billing seam, pinned Bifrost2.5.1 isolated opt-in Compose, tests/Make/CI. Технический срез TESTED local+Linux+post-merge; real DeepSeek path NOT VERIFIED, profile admission BLOCKED. Полный исходный live-provider DoD не объявлен выполненным; deferred gates — [отчёт§17](increments/S16_bifrost_poc_provider_profile_REPORT.md#17-закрытие-владельцем-и-отложенная-приёмка). Поддержка всех провайдеров runtime не проверена. [Review](reviews/S16_IMPLEMENTATION_REVIEWS.md), ADR-122/123.
- **Заключительный pre-pr PASS:** exit0 на72865e8+кодовый diff, опубликованный как153e3bb; contracts22,Renovate10,backend1461/540warnings,infra369,отдельныйruntime148,PoC19passed,failed/errors/skipped0,secret scan0; `/private/tmp/s16-pre-pr-final.log`. Первый exit2 на scanner formatting findings сохранён в отчёте, исправлен без ослабления scanner. pre-push-fast625passed/14kept, remote digests21/0mismatch. Все8 Linux push/PR checks точного153e3bb success: [ci44088750057](https://github.com/F4nin/AI-RES/actions/runs/44088750057)/[44088757779](https://github.com/F4nin/AI-RES/actions/runs/44088757779), [contracts44088749897](https://github.com/F4nin/AI-RES/actions/runs/44088749897)/[44088757869](https://github.com/F4nin/AI-RES/actions/runs/44088757869): backend1461,infra-static221,runtime148,PoC19,contracts22,Renovate10passed;failed/errors/skipped0; дополнительные audit/digest/scanner/SBOM gates success. Third-party CVE report-only, G-24 открыт; Bifrost0 fixable HIGH/CRITICAL не означает отсутствие всех CVE.
- **Git checkpoint / доставка:** [PR28](https://github.com/F4nin/AI-RES/pull/28) MERGED13:24:12UTC; head153e3bb330951d9ea761d72b56e28468f48ddbae, merge091b97681d9ca182c916bbf57bbe4b710b69b817, trees идентичны после fetch/diff. Отдельные post-merge [ci44092373653](https://github.com/F4nin/AI-RES/actions/runs/44092373653)/[contracts44092373554](https://github.com/F4nin/AI-RES/actions/runs/44092373554) точного091b976 **success**: backend1461,infra-static221,runtime148,PoC19,contracts22,Renovate10passed;failed/errors/skipped0, дополнительные audit/digest/SBOM gates success. Ветка docs/s16-foundation-evidence / [PR29](https://github.com/F4nin/AI-RES/pull/29) меняет только8 implementation Markdown; независимое docs review0findings, prompts40/links92/issues0,secret0,diff PASS. Текущие HEAD/чистоту/доставку этого docs checkpoint устанавливать через Git; runtime tree относительно091b976 неизменен. База37b9a37, исходный docs-only head72865e8 и его CI — история, не evidence кода.
- **Перед включением профиля остаются [NCP-16](decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-16--deepseek-flash-и-immutable-model-pinning)/G-156 и реальные provider/approval gates.** Закрытие S16 не принимает исключение B и не утверждает Flash/Bifrost. Factory unconfigured, bindings пусты, aliases отказ до HTTP, relay disabled без provider key. [План проб](reviews/S16_PAID_TEST_PLAN.md): вызовов0/расход0USD, прежний лимит10USD без автоматического переноса на другой инкремент. Ключ полезен для реальных ответов/tools/stream/usage; пока не подключён. Письмо в поддержку не требуется для DONE технического этапа. Dev credentials сохранены.
- **Следующее действие:** после новой команды восстановить следующую работу по существующему ROADMAP/ADR-115, не повторять закрытый S16 и не переставлять очередь. SLICE-01 требует допущенного реального профиля и своих условий расходов; PROF-01/SLICE-01/S17 автоматически не запускать. Closeout ветка docs/s16-owner-closeout от чистого main288be77444a1ff347dd5fb4b985df178f6e238a6 (fetch подтвердил origin/main), только implementation Markdown; точный итоговый HEAD/PR/CI/чистоту устанавливать через Git. PR29 MERGED288be77, contracts44094553990success. Canonical/Registry/доменные contracts/DB не менялись. Local-model отложена. Existing lodash alerts high/medium сохраняются вне scope.

- **DEP-01: DONE по прямому решению владельца; конфигурация VERIFIED (2026-11-17).** Владелец выбрал DEP-01 и отдельно поручил установку Renovate агенту. Конфиг weekly/14d/limits/no automerge, native/custom managers, linked MinIO/Caddy refs, pinned offline validator/API acceptance и расширенный digest scan доставлены [PR #25](https://github.com/F4nin/AI-RES/pull/25). Product code/API/DB/dependency versions не менялись. [Промпт](increments/prompts/DEP-01_renovate_dependency_updates.md), [отчёт](increments/DEP-01_renovate_dependency_updates_REPORT.md), ADR-121.
- **DEP-01 gates PASS:** strict Renovate44.249.0 +10 checks/18 deps, pre-push-fast465, 14 kept/0 broken; code/security и delta reviews0 findings. Полный pre-pr exit0: contracts22, backend1301, infra307, отдельный runtime148 passed, failed/errors/skipped0; secrets21/0 written. Registry20 pins/0 mismatch (первый transient registry=None не объявляется PASS). База823decd была чистой и сверена с remote. Все восемь push/PR checks head `b5177cf161c64c4fccb61377400ad0444e6ef6fb` success: [ci44071088445](https://github.com/F4nin/AI-RES/actions/runs/44071088445)/[44071117953](https://github.com/F4nin/AI-RES/actions/runs/44071117953), [contracts44071088800](https://github.com/F4nin/AI-RES/actions/runs/44071088800)/[44071117805](https://github.com/F4nin/AI-RES/actions/runs/44071117805).
- **DEP-01 merge:** PR #25 MERGED11:20:10UTC, `89d5a8697c93d48e1c62ee4e344e16cb9bb36222`, tree идентичен head. Отдельные post-merge [ci44073088218](https://github.com/F4nin/AI-RES/actions/runs/44073088218)/[contracts44073088257](https://github.com/F4nin/AI-RES/actions/runs/44073088257) **success**: Renovate10, backend1301, infra-static159, runtime148, contracts22 passed, failed/errors/skipped0; дополнительные audit/digest/hadolint/actionlint/scan/SBOM/vulnerability gates success. Итоговый checkpoint `docs/dep-01-closeout` меняет только implementation evidence/status, runtime/config относительно проверенного merge неизменны; текущий HEAD/доставку устанавливать через Git.
- **DEP-01 закрытие и App follow-up:** после сообщения об оставшемся подтверждении владелец прямо поручил перевести этап в выполненные перед очисткой контекста. DEP-01 DONE; прежнее IN_PROGRESS снято, реализацию не повторять. Это не подтверждение настроек Mend: App installation/onboarding и первый hosted run остаются NOT VERIFIED, G-31 PARTIAL как отдельное ограничение evidence. Разрешение на установку только AI-RES уже есть; GitHub API403 и Chrome JS disabled, настройки не менялись, UI-эксперименты прекращены. GitHub vulnerability alerts включены/GET-verified. Следующий этап — только по новой команде и действующим ROADMAP/ADR/блокерам.

- **ARCH-01 VERIFIED/DONE (2026-11-17):** новые layers + independence для 14 модулей/9 peers, exhaustive, 10 behavioral tests. ADR-120 уточняет состав ADR-114; все 12 прежних контрактов сохранены. Продуктовый код/API/миграции/зависимости/Compose/CI не менялись. [Промпт](increments/prompts/ARCH-01_domain_import_contracts.md), [отчёт](increments/ARCH-01_domain_import_contracts_REPORT.md), [review](reviews/ARCH-01_REVIEWS.md). Начальная чистая база `4bdd904` сверена с удалённым main; implementation head `1a45c4e874bec82ea073faad618113eaa2235dac`.
- **ARCH-01 локальные gates:** целевой pytest 10 passed; `make -j1 pre-push-fast` exit 0, 465 passed, 14 kept/0 broken. Полный `make -j1 pre-pr` **exit 0**: contracts 22, backend 1301, infra 307, отдельный runtime 148 passed; 0 failed/errors/skipped, scan 0 findings. Architect до реализации; два независимых blind-first review — 0 findings, 3/3 мутации обнаружены. Первоначальная попытка с неполным временным npm — exit 2, затем тот же Node 22.23.5 восстановлен из checksum-verified архива. Existing secrets сохранены (0 written), volumes не удалялись.
- **ARCH-01 реализация доставлена:** [PR #23](https://github.com/F4nin/AI-RES/pull/23) **MERGED** 10:08:12 UTC, `fe8b79b02863cf223f61f1a0916aec62877aa738`. Все восемь push/PR checks на `1a45c4e` success: [ci 44060255903](https://github.com/F4nin/AI-RES/actions/runs/44060255903)/[44060321034](https://github.com/F4nin/AI-RES/actions/runs/44060321034), [contracts 44060255864](https://github.com/F4nin/AI-RES/actions/runs/44060255864)/[44060321079](https://github.com/F4nin/AI-RES/actions/runs/44060321079); отдельный post-merge [ci 44061994966](https://github.com/F4nin/AI-RES/actions/runs/44061994966)/[contracts 44061994778](https://github.com/F4nin/AI-RES/actions/runs/44061994778) на `fe8b79b` также **success**. В обоих проверенных срезах Linux backend 1301, infra-static 159, runtime 148, contracts 22 passed, 0 failed/errors/skipped; audit/digests/hadolint/actionlint/scan/SBOM/vulnerability success. `git diff --exit-code 1a45c4e origin/main` после fetch — exit 0 (идентичные trees). Итоговый checkpoint `docs/arch-01-closeout` меняет только четыре implementation evidence/status файла; актуальные branch/HEAD/чистоту/доставку этого checkpoint устанавливать через Git. Новых проектных согласований Git/pre-pr не требуется, владелец повторно подтвердил это в сессии; sandbox approvals не расширяются файлом.

- **Постоянный процесс Codex согласован 2026-11-17:** короткая команда разрешает полный цикл одного инкремента; сначала продолжать незавершённый, затем выбирать по ROADMAP и owner/ADR решениям о мини-этапах. Постоянные разрешения на Git (commit/push/PR/merge после gates), dev/test-действия, зависимости и временные Serena/Context7 — `AGENTS.md` §10; подробности восстановления/остановки — `tooling/CONTEXT_RETENTION.md`; запись решения — завершающий раздел `DECISIONS_PENDING.md`. Повторного разрешения на эти согласованные действия не нужно; human approval и специальные ограничения сохраняются. Это документирование процесса, продуктовый инкремент не запускался. Исходная проверка: `main`, HEAD `ab5e75439f0201bbec3bb0c910ef86d031f58e8a`, чистое дерево; последующее состояние доставки устанавливать через Git.
- **Перед очисткой контекста:** ARCH-01 и DEP-01 закрыты. База документационного закрытия — чистый main `61b0bcd8f5b10bb7e3b6f0c5b7d57a1add425133`, fetch подтвердил origin/main; PR #26 merged, contracts44076186958 success. Ветка `docs/dep-01-done` содержит только закрытие статусов/решение владельца; точный итоговый HEAD и чистоту проверить через Git. Новый этап здесь не начат; после новой команды восстановить очередь по ROADMAP/ADR, не возвращаться к DEP-01 из-за App follow-up. S17 ждёт S16/SLICE-01, условия S16 ниже сохраняются.
- **Правила процесса и исправление Caddy доставлены через [PR #21](https://github.com/F4nin/AI-RES/pull/21):** MERGED 2026-11-17, merge `5cd3d17db2e887017ac3a1f89ee552f33d193bb6`, проверенный head `6fe0176f2506d0090bb164d931e19a89baecf16e`; trees идентичны (`git diff --exit-code 6fe0176 HEAD` после fast-forward — exit 0). Все 8 PR/push checks head — success. Отдельный post-merge [ci 44054525105](https://github.com/F4nin/AI-RES/actions/runs/44054525105) и [contracts 44054525039](https://github.com/F4nin/AI-RES/actions/runs/44054525039) на `5cd3d17` также success: backend 1291, infra-static 159, runtime 148, contracts 22 passed, test failures/errors/skips 0; audit/digests/hadolint/actionlint/secret/SBOM/vulnerability gates прошли. Dry run, независимые review без открытых findings и точные результаты — `reviews/CODEX_PROCESS_REVIEW.md`. Продуктовый инкремент не запускался. Последующий checkpoint меняет только implementation evidence/handoff; актуальные refs устанавливать через Git.
- **CI blocker Caddy устранён по поручению владельца 2026-11-17:** «Давай закроем этот CI блокер. Решим с ним проблему». Окончательно выбран официальный `caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0`: те же 7 Linux manifests и 7 attestations, без Windows; Windows-only обновления общего тега больше не меняют выбранный индекс. Версия Caddy 2.11.9 и own-image `ai-res/caddy:2.11.9` сохранены, checker/gates не ослаблены. Независимые общее/security review уточнения — 0 findings. Tag всё ещё mutable: будущая перепубликация Linux-варианта потребует нового проверенного pin. Промежуточный refresh общего индекса (`b02634f`) и окончательный head (`6fe0176`) проверены отдельно, результаты не смешиваются. Evidence — `reviews/CODEX_PROCESS_REVIEW.md`.

- **Миграция Claude Code → Codex закрыта в согласованном scope (2026-11-17):** на `54758d6e05aa03637a1a3983e737ca5c57612703` оба Linux workflow success: [ci 43980042822](https://github.com/F4nin/AI-RES/actions/runs/43980042822) и [contracts 43980042953](https://github.com/F4nin/AI-RES/actions/runs/43980042953). Тесты: backend 1291, infra-static 159, runtime 148, contracts 22; failures/errors/skips — 0. Dependency audit, все 15 image digests, hadolint/actionlint, secret scans и SBOM/vulnerability scan прошли. Вместе с локальным `pre-pr` и MCP evidence это подтверждает готовность продолжать разработку с Codex. Владелец поручил после CI закрыть этап и слить всё в `main`; последующая запись итогов меняет только implementation-документы.
- **Отдельная отложенная задача, не блокирующая закрытие миграции по решению владельца:** резервная копия и два дополнительных инфраструктурных сценария остаются NOT VERIFIED. Последнее прямое поручение — «Эту задачу не нужно сейчас выполнять. Нужно закрывать этап миграции после проверки Ci и заливать все в main». Проверки не считаются выполненными; их запуск не разрешён этим закрытием. Подробности — завершающий раздел `DECISIONS_PENDING.md`.
- **CI при публикации миграции:** коммит `260fb23` опубликован; contracts success (22), backend job success (1291). В `ci` выявлен сдвиг index digest `caddy:2.11.9`; владелец отдельно разрешил обновление только digest, запись evidence и повторный CI. Все 7 Linux manifests и их attestations идентичны; изменены Windows-варианты индекса. Подробности/ссылки — `DECISIONS_PENDING.md`, «Обновление manifest index Caddy при закрытии миграции». Закрытие требует success CI на версии с исправлением; исходный fail и пропущенные вслед за ним шаги не объявляются PASS.
- **Локальная приёмка Codex 2026-11-17 — PASS в проверенном scope:** Context7/Serena — 6 реальных вызовов PASS, оба сервера остаются выключенными по умолчанию; четыре чистые установки зависимостей PASS. Заключительный `make -j1 pre-pr` — exit 0, 635,48 с: contracts 22, backend 1291, infra 307, отдельный runtime 148; failed/errors/skipped — 0. Проверены текущие файлы и доступная история Git: подтверждённых утечек нет в указанном охвате. Сохранены исходники, canonical, lock-файлы, migration head и секреты. Два игнорируемых файла кэша import-linter обновлены тестами; runtime-тесты за все попытки оставили три синтетических организации/проекта/операции. Полная неизменность данных не заявляется.
- **Публикация миграции:** владелец разрешил обновление результатов, commit и push ветки `migration/codex` для завершения этапа. Linux CI (`ci` и `contracts`, включая дополнительные security/supply-chain jobs) обязателен на опубликованной версии; его фактический статус и run URL фиксируются в итоговом отчёте с точным SHA. Локальный PASS не заменяет CI. Ранее отложенные резервная копия и два дополнительных инфраструктурных сценария остаются NOT VERIFIED, их запуск этим поручением не возобновляется. Состояние реализации S01–S15/CI-01 сохраняется; новые продуктовые инкременты не начинались.
- **Критерии финальной приёмки миграции на Codex, решение владельца 2026-11-16:** пункт 5 аудита (Roadmap) принят как PASS для diff `22c3660..d5403e2`: план сохранён, согласованные обновления статусов и условий старта допустимы. Исторические результаты Claude Code сохраняются для проверенных версий/scope. Для приёмки обязательны фактический проверочный запуск Context7 и Serena (после него оба выключены по умолчанию), чистая установка backend/contracts/infra из lock-файлов во временном каталоге, локальный скан текущих файлов и всей доступной истории Git без вывода секретов, один заключительный `make pre-pr` и Linux CI на итоговой версии. Mac — текущая среда проверки; переносимость сохраняется, новая матрица ОС/проверка Windows не вводилась. План двух инфраструктурных сценариев и защиты данных остаётся в силе. Подробности — `DECISIONS_PENDING.md`, раздел «Критерии финальной приёмки миграции на Codex». На этапе согласования критериев разрешалась только запись в эти два документа; последующее отдельное поручение на подготовку MCP и её офлайн-проверки отражено выше. Установка, runtime-запуски и Git commit/push требуют отдельного поручения. На момент согласования критериев миграция ещё не была принята; актуальное закрытие и evidence приведены выше.
- **Обсуждение MCP и локальной инфраструктуры 2026-11-16:** владелец согласовал план сохранения Context7/Serena для разработки и план проверки двух сценариев локального запуска с изоляцией smoke-проекта и защитой данных основного стека. Подробности и границы — в `DECISIONS_PENDING.md`, разделы «MCP-инструменты разработки при переходе на Codex» и «Проверка локальной инфраструктуры и воспроизводимости запуска». Это не поручение устанавливать MCP, менять Compose/секреты, останавливать контейнеры или запускать миграции; runtime-прогон не выполнялся.
- **Обсуждение переноса инструкций, 2026-11-16:** согласованы все четыре обсуждённых пункта. (1) Полезные компетенции ECC применяются во всём цикле разработки (`AGENTS.md` §7). (2) Опора — утверждённая архитектура, требования и выполненная реализация; BASELINED без явного согласования владельца не менять; замену фреймворка обосновывать с оценкой влияния и отката, изменение требований — через NCP (§1). (3) При устаревшей инструкции искать явное действующее решение владельца по тому же вопросу/scope; повторного approval не требовать, если неопределённость уже закрыта без конфликта с canonical требованиями. Дата, код и ACCEPTED сами по себе baseline не отменяют; неясность/нормативный конфликт — владельцу (§2). (4) Исходные Brownfield-системы для продукта read-only; внутренние артефакты AI RES — по lifecycle/approval. Codex исследует read-only и разрабатывает сам AI RES по явному поручению; это не расширяет права продукта (§1). Подробности — четыре соответствующих раздела решений в `DECISIONS_PENDING.md`. Закрытие этих вопросов не подтверждает автоматическую загрузку инструкций, MCP или runtime. Конкретная замена стека не предлагалась; Git commit/push не выполнялись.
- Сверка готовности 2026-11-16, согласовано владельцем: S18, S19, S27, S35 — READY по выполненным зависимостям; реализация NOT_STARTED и требует отдельного поручения. Для S27 реальные embeddings закрыты до OD-01; READY не разрешает обход OD-19/G-107 при подключении реального маршрута Operation. S17 ждёт ARCH-01 (ADR-114); очередь SLICE-01 перед S17 (ADR-115) сохранена.
- S00 IMPLEMENTED; **S01–S15 VERIFIED/DONE** по зафиксированным результатам этапов, независимым review, `make pre-pr` и Linux CI. Статус этапа не означает готовность всего продукта или закрытие всех gaps.
- **История2026-11-16, прежний статус S16 BLOCKED до поручения на реализацию:** Flash выбран для PoC, Pro — CANDIDATE, model pinning оставлен для исследования. Этот статус заменён реализацией PR28, Linux/post-merge CI и последующим DONE технического milestone по решению владельца ADR-123; не использовать его для повторного открытия S16. Открытые product/profile gates сохранены в актуальной сводке выше, DECISIONS_PENDING/G-156 и отчёте§17. Прежний лимит10USD не переносится на SLICE-01; ~50USD/мес остаётся WORKING ориентиром продукта.
- **CI-01 VERIFIED/DONE**; локальная ссылка `origin/main` содержит merge PR #20 (`0556444`). Текущее состояние удалённого GitHub отдельно не проверялось. Рабочая ветка и незакоммиченные файлы устанавливаются заново в каждой сессии через Git.

## Хронология этапов

Записи ниже сохраняют контекст на дату соответствующего этапа. Старые фразы «следующий этап» и инструкции о ветке не являются текущим поручением.
- S00 IMPLEMENTED, **S01–S04 VERIFIED/DONE**. S03 — локальный Compose-стек (TLS Postgres, SOPS/age, CI). **S04 (2026-11-11)** — Alembic env + PDB-0001 (18 схем, роли, USAGE-гранты), provisioning ролей (`infra/config/postgres/provision_roles.sql`), одноразовая служба `migrate`, `db/` (engine, Unit of Work, tenant context), audit SQL + `audit.sh` gate, reviewed `backend/ops/postgres/schema_snapshot.sql`. Тесты: backend 159 (PostgreSQL 16.15 Testcontainers), runtime 95, infra static 77, contracts 19. Отчёт: `increments/S04_persistence_foundation_REPORT.md`; review: `reviews/S04_REVIEWS.md` (0 HIGH/CRITICAL); ADR-046…049.
- **S05 DONE/VERIFIED и влит в `main`** (PR #3, merge 3221578, 2026-11-11): ревизии `0002`–`0006`, ADR-050…055, `db/cas.py`, `modules/{events,operations,tasks,worker_runs,readiness,idempotency}/`; backend 297 passed, runtime 95, GitHub Actions на Linux зелёный; три раунда review (`reviews/S05_REVIEWS.md`), отчёт `increments/S05_core_tenant_execution_schema_rls_REPORT.md`. Открытые gaps после S05: G-48…G-68 (`KNOWN_GAPS.md`); для S06 важны G-59 (индексы под FK), G-60/G-61 (Gate/переходы), правило «каждая новая tenant-таблица: RLS ENABLE+FORCE + политика + owner-политика `p_<table>_owner_migration` (иначе падает `rls_coverage.sql`)». **Решение владельца (2026-11-11):** OD-13 (формы `dataschema`/`source`) и NCP-09…11 решаются перед этапами, на которые влияют (событийные: не позднее S10), не сейчас — S06 их не блокирует. **Следующий этап: S06** (Domain content schema): ветку `feat/s06-domain-content-schema` создать от актуального `main` (после слияния PR с этим handoff). Перед PR — `make pre-pr`.
- **S06 VERIFIED по решению владельца и влит в `main` (PR #5, 2026-11-11):** ревизии `0007`–`0011` (requirements, sources, knowledge.extraction_records, artifacts, governance, context, decisions, traceability, event history), репозитории `modules/{requirements,sources}`, ADR-056…060, G-69…G-74, OD-14; три review (`reviews/S06_REVIEWS.md`; дельта последнего не пересматривалась); Linux CI зелёный (runs 43074829225, 43074859429); backend 331, runtime 95. Открыто: репозитории остальных агрегатов (G-69), outbox новых агрегатов (G-70, OD-13 не позднее S10), словарь статусов артефакта (OD-14). **Следующий этап: S07** (Identity, Local Auth, Policy Engine, Audit, Idempotency); ветку создать от актуального `main`; перед PR — `make pre-pr`.
- Стек может быть поднят (`make up` теперь запускает и `migrate`); `make down` сохраняет тома, `make reset CONFIRM=yes` удаляет. Если правите `entrypoint.sh` (pg_hba) — `docker compose … restart postgres`. Секреты: `~/.config/ai-res/age/keys.txt` (резервная копия вне репозитория!), `infra/secrets/encrypted/local.enc.yaml` per-machine; `make secrets-dev` добавляет только недостающие секреты.
- Правила S05: каждая новая таблица — RLS ENABLE+FORCE + политика + запись в `rls_coverage.sql` `exempt` только с причиной; `make db-snapshot` и разбор diff; sabotage-тест на каждое новое нарушение; PERSIST-002 (previous revision) и PERSIST-005..014 на доменных таблицах.

- **S07 VERIFIED по решению владельца и влит в `main` (PR #6, 2026-11-12):** identity/local auth/MFA/bootstrap/Policy Engine/audit/idempotency/service tokens, миграции 0012–0013, ADR-061…073, OD-16. Два прохода независимого review (`reviews/S07_REVIEWS.md` §5–§6): CRITICAL/HIGH нет; Linux CI зелёный (runs 43111752244, 43111759690). Открыто: NCP-12 (PROPOSED), OD-15 (матрица политик WORKING до проверки на S08+), G-75…G-83, подсеть app 172.28.20.0/24 (WORKING). **Следующий этап: S08**; ветку создать от актуального `main`. Порядок на будущее (решение владельца): реализация → ревью → исправления → ОДИН `make pre-pr` и CI.

- **S08 VERIFIED (2026-11-12), PR #7 (`feat/s08-read-only-api-slices`), Linux CI зелёный (ci 43186306478/43186313460, contracts 43186306145/43186313578); влить в `main` по решению владельца:** 12 GET, ADR-074…077, политика read 2026-11-12.1 (только члены проекта + org AUDITOR, WORKING), `make pre-pr` ok (backend 872). Review: `reviews/S08_REVIEWS.md`. Pin `caddy:2.11.9` обновлён (Docker Hub переопубликовал индекс; Linux-манифесты идентичны). Следующий этап: **S09** (ветку создать от актуального `main` после слияния PR #7). Открыто: G-84…G-90, OD-17.

- **S09 VERIFIED (2026-11-12), PR #8, Linux CI зелёный (ci 43203466196/43203684744, contracts 43203466171/43203684738), влит в `main`:** 6 команд записи, миграция 0014, ADR-078…083, G-91…G-97, OD-18, политика 2026-11-12.2 (WORKING), секрет `idempotency_keyring`. `make pre-pr` ok (backend 924, infra 186, runtime 99), review без CRITICAL/HIGH (`reviews/S09_REVIEWS.md`). `createTask` — S21. Следующий этап: S10 (сначала OD-13). Загрузки в стеке отвечают 503 до S27 (G-92).

- **S10 VERIFIED (2026-11-12), PR #9 (`feat/s10-outbox-dispatcher-inbox-cloudevents`), Linux CI зелёный (ci 43220712053/43220722294, contracts 43220712147/43220722299); влить в `main` по решению владельца:** OD-13 решён (ADR-084), миграция 0015, dispatcher/consumer/contract/CLI, ADR-085/086, G-98…G-103, NCP-13, runbook `docs/runbooks/outbox.md`; `make pre-pr` ok (backend 964, infra 186, runtime 99, contracts 22); review без CRITICAL/HIGH. Dispatcher не в Compose (G-98) — закроется первым consumer'ом (S12). Следующий этап: S11 (ветку создать от актуального `main` после слияния PR #9). Нестабильный тест S08 исправлен (PR #10, смержен, `derandomize` + `crc32`).
- **S11 VERIFIED (2026-11-12), PR #11, Linux CI зелёный (PR #11, ci 43233885212/43233901267: backend, infra-runtime, infra-static, contracts — success; contracts 43233885308/43233901331), влит в `main` (b0991a5):** пакеты `orchestration`/`runtime` без БД, внутренний Platform API (:8001, service-токены), `OperationWorkflow`-skeleton (ack → терминальный FAILED `ORCHESTRATION_NOT_IMPLEMENTED`), dispatcher с фильтром destination, Compose-сервисы `platform-api`/`outbox-dispatcher`/`manager-runtime`/`worker-runtime`, сеть `workflow`; ADR-087…090, G-104…G-111, NCP-14, OD-19, runbook `docs/runbooks/temporal.md`, `reviews/S11_REVIEWS.md`, отчёт этапа. Открыто: аутентификация Temporal (G-104), reconciler и производитель start-команды (G-107) — до них реальные Operation на маршрут не направлять. Следующее: S12; до первого производителя start-команды закрыть G-107 и решить G-104/OD-19.
- **S12 VERIFIED (2026-11-12), Linux CI зелёный (PR #13: ci 43260641203/43260655454, contracts 43260641383/43260655429; PR #14 с исправлениями review: ci 43270400409/43270476037, contracts 43270400514/43270475542 — backend, infra-runtime, infra-static, contracts success), влит в `main` (6ee65da, 397692e):** getOperation, cancel (CANCEL_REQUESTED + reconciliation; реальная ошибка побеждает отложенную отмену), completeUpload (проверка объекта хранилищем → SOURCE_INGESTION, сервис `sources/completion.py`), SSE `GET /projects/{id}/events` (курсор, gap, ACL на каждом опросе); ADR-091…094, G-112…G-122; HIGH G-117/G-107 — reconciler обязателен до S23. Следующий шаг: S13.
- **S13 VERIFIED (2026-11-13), PR #16 (`feat/s13-observability-stack`), Linux CI зелёный (PR #16: ci 43301634548/43301768127, contracts 43301634628/43301768417 — backend, infra-runtime, infra-static, contracts success); влить в `main` по решению владельца:** Collector (allowlist-redaction) → Prometheus/Loki/Tempo/Grafana/Alertmanager, 7 дашбордов, 16 алертов (пороги пусты — инертны, OD-02), экспорт из процессов fail-open, Temporal-трассировка; ADR-095…099, NCP-15, G-123…G-133, `reviews/S13_REVIEWS.md` (CRITICAL 1 и HIGH исправлены), runbook `docs/runbooks/observability.md`, отчёт этапа. Не закрыто: сквозной trace через Outbox (G-126), TLS/auth внутренних путей (G-123), решения владельца по порогам/retention/получателям (DECISIONS_PENDING). Ярлыки «S13» у старых gaps (G-53, G-60, G-61, G-107…) относятся к старому «Increment 13» (Gate), не к этому этапу. Следующий этап: S14.

- **S14 VERIFIED (2026-11-13), Linux CI зелёный (PR #18: ci 43428029283/43428039248, contracts 43428029128/43428039135 — backend, infra-runtime, infra-static, contracts success), влит в `main` (PR #18, `feat/s14-worker-contracts`):** пакет `ai_res.worker_contracts` (4 точки, fail-closed), реестр WorkerDefinition (миграция 0016), `modules/worker_runs/results.py`; ADR-101…104, G-134…G-143; OD-20 решён владельцем (ADR-104: проза «слово-секрет: слово» принимается, остаточный риск `password: tiger`); `make pre-pr` ok (backend 1236, infra 307, runtime 148, contracts 22); review `reviews/S14_REVIEWS.md` (CRITICAL 0). Pin `caddy:2.11.9` обновлён (Docker Hub переопубликовал индекс; манифесты amd64/arm64 идентичны). Перед S22/S23: G-135 (подключить схему в процессы), G-137 (Gate проверяет статус/контракты версии), G-142. Следующий этап: S15 (ветку создать от актуального `main`).

- **S15 VERIFIED (2026-11-13), PR #19 (`feat/s15-llm-gateway-port`), linux CI зелёный (PR #19: ci 43476639282/43476718776, contracts 43476639070/43476719560 — backend, infra-runtime, infra-static, contracts success); влить в `main` по решению владельца:** пакет `ai_res.llm` (порт, реестр, routing/fallback, бюджет вне модели, охрана промптов, breaker/retry), test double в `backend/testkit/ai_res_testkit` (вне `src/`), миграция 0017 `platform.model_profiles`, `modules/model_registry`; ADR-105…110, G-144…G-152, OD-21, `reviews/S15_REVIEWS.md` (CRITICAL 0, HIGH 5 исправлены). Реестр пуст и правил маршрутизации нет — любой вызов отклоняется до решения OD-01/OD-21. Перед S22/S23: G-145 (durable бюджет, размещение шлюза), G-150 (классификация из ContextPackage). Следующий этап: S16 (Bifrost PoC; блокирован OD-01) — иначе S17+ по зависимостям.

- **OD-01/OD-21 решены частично (2026-11-14, владелец):** первый профиль DeepSeek (flash/pro), остальные CANDIDATE (Kimi, OpenAI, Anthropic; Ollama последним), egress разрешён (обычные данные), приёмка Bifrost и утверждение профиля — владелец лично, бюджет ~50 USD/мес (WORKING). Профили решены 2026-11-14 (ADR-111): в S16 один APPROVED + второй DeepSeek как CANDIDATE, затем вариант C (два APPROVED + routing, через NCP) — по решению владельца. Открыто: какой профиль утверждать первым и ID моделей, словарь классификации, замена Bifrost, точный бюджет. Детали: `DECISIONS_PENDING.md`, «Дополнение к OD-01/OD-21».

- **К обсуждению со владельцем (запрошено 2026-11-14, ничего не решено):** (1) четыре опасения по проекту: поздняя обратная связь по качеству/тонкий сквозной срез, число компонентов стека, ранний небольшой evaluation set, накладные расходы процесса; (2) CI: ускорение, параллельные потоки; (3) закрепление всех Docker-образов по digest; (4) модульный монолит подробнее; (5) остатки OD-01/OD-21 — пункт про один/два профиля обсуждён и решён (ADR-111); п.1–4 ещё не обсуждались (раннюю оценку качества владелец уже отклонил в части сравнения flash/pro).

- **CI-01 — VERIFIED (2026-11-14), ADR-112/118/119; merge PR #20 виден в локальной ссылке `origin/main` (`0556444`):** ветка `ci/ci-01-faster-pipeline` запушена (поверх `docs/od01-profiles-adr-111`, коммит ADR-111 `b0db577` тоже опубликован), PR #20 был создан и слит; актуальность удалённого GitHub отдельно не проверялась. Run `ci` 43587914784 и `contracts` 43587914832 зелёные: wall-clock 25 → 9,4 мин; `backend` 13,7 → 4,4 мин (`backend-test` 802 → 247 с, 1291 passed); `infra-runtime` 11,4 → 9,4 мин. Что сделано: шаг 0 профиль (миграция на каждый тест = 73% времени DB-тестов), шаг 1 (убран `needs` у `infra-runtime`), 2a (Trivy один раз на образ, −77 с), 3 (`paths-ignore: docs/implementation/**` в `ci.yml`; `docs/architecture` не игнорируется — зеркальные проверки контрактов и тест state machine читают её), 4 (шаблонная БД: `migrated` клонирует БД, мигрированную один раз за сессию; два слепых review — CRITICAL/HIGH 0, средние исправлены; `reviews/CI-01_step4_REVIEWS.md`), 6 (`make pre-push-fast` ≈ 8 с). Локально backend-набор 977 → 275 с. Отложено по решению владельца «остановиться»: ускорение `infra-runtime` (G-155), xdist (нужны G-153, G-154). Фильтр путей проверен на GitHub (пуш `12e869e` только с `docs/implementation/**`: `ci` не запустился, `contracts` run 43589025391 success). `make pre-pr` целиком локально — exit 0 (592 с); CI на PR #20 зелёный. Слияние PR #20 отражено в локальной истории Git. Отчёт: `increments/CI-01_faster_ci_pipeline_REPORT.md`.

- **DEP-01 (мини-этап вне нумерации S, ADR-113, решение владельца 2026-11-14):** Renovate открывает PR автоматически, автослияния нет, сливает владелец после зелёного CI. Порядок: CI-01 → DEP-01 (правки `renovate.json`, валидатор, G-31/G-24) → владелец сам устанавливает приложение Renovate. До завершения DEP-01 приложение не устанавливать. Параметры WORKING: раз в неделю, `minimumReleaseAge` 14 дней, security без задержки, лимит одновременных PR выбирает DEP-01. Промпт DEP-01 пишется при старте этапа. Пункт повестки 3 (закрепление образов) закрыт: сторонние образы, Dockerfile, сканеры и actions уже закреплены по digest/SHA.

- **ARCH-01 (мини-этап вне нумерации S, ADR-114, решение владельца 2026-11-14):** вариант A — контракты import-linter между доменными модулями (слои: events/audit → idempotency/iam/operations → доменные; независимость равноправных). Идёт после CI-01 и до S17. Граф на 2026-11-14: 17 межмодульных импортов, циклов нет. Вариант B (публичная поверхность модуля) и решение D (условия пересмотра модульного монолита) владельцем пока не подтверждены — не фиксировать. Промпт ARCH-01 пишется при старте этапа.

- **SLICE-01 и PROF-01 (решения владельца 2026-11-14, ADR-115, ADR-116):** SLICE-01 — экспериментальный прогон Requirements Worker с реальным DeepSeek между S16 и S17 (инструмент, не продуктовый путь; настоящий сквозной прогон возможен только после S23). Источники данных — `TEST_DATA_SOURCES.md` (не проверены; пополняется, лицензии проверять до использования). PROF-01 — профили Compose: dev-минимум (PostgreSQL, MinIO, Temporal, API, Worker, dispatcher + OTel/Prometheus/Grafana) и полный; дашборды должны быть читаемы любым человеком. Из повестки по пункту 1 приняты приоритеты: A (SLICE-01) → D (архивация закрытых gaps/OD, лёгкие отчёты для мини-этапов) → B (PROF-01) → C (ранний оценочный набор для регрессии промптов; отложен до первых реальных промптов). Пункт D ещё без ADR и без реализации.

- **Ветка `dev` (ADR-117, 2026-11-14):** создана локально от `origin/main`, не опубликована. Только для экспериментов/спайков; в `main` — только отдельным PR с зелёным CI. Публикация и использование — по явной просьбе владельца, с отметкой здесь «создана для эксперимента X». На 2026-11-14 экспериментов в ней нет.

- **Итоги обсуждения 2026-11-14 (повестка владельца, все пункты рассмотрены):** (1) приоритеты: тонкий срез SLICE-01 (ADR-115) → архивация закрытых gaps/OD и лёгкие отчёты для мини-этапов (пункт D, ADR ещё нет) → профили Compose PROF-01 (ADR-116) → ранний оценочный набор (отложен до первых реальных промптов); (2) CI — сделан как CI-01; (3) образы закреплены по digest/SHA уже сейчас, обновления — Renovate через DEP-01 (ADR-113; приложение не устанавливать до завершения DEP-01); (4) модульный монолит: вариант A → ARCH-01 (ADR-114), вариант B и решение D (условия пересмотра монолита) владельцем не подтверждены; (5) профили DeepSeek: ADR-111. Git-ветка `dev` (ADR-117) создана локально, не опубликована. Источники тестовых данных — `TEST_DATA_SOURCES.md` (не проверены, пополняется).
- **Очередь мини-этапов (порядок между ARCH-01/PROF-01/DEP-01 определяется при старте):** после CI-01 → ARCH-01 (до S17) → PROF-01 → DEP-01 → установка Renovate владельцем → SLICE-01 после S16. S16 по-прежнему блокирован OD-01 (точный бюджет, идентификатор модели, какой профиль DeepSeek утверждать первым).

## Порядок действий в новой сессии
1. Явно прочитать `AGENTS.md` §2/§10 и `tooling/CONTEXT_RETENTION.md`, затем обязательные источники; сверить ветку/HEAD/diff и evidence с текущими файлами.
2. Сначала продолжить незавершённый инкремент. Новый выбирать с учётом мини-этапов/ADR и фактических зависимостей DONE (ADR-032); промпт — `increments/prompts/<ID>_*.md`, для мини-этапа может писаться при старте по принятому scope. Не начинать следующий автоматически.
3. Инструменты и постоянные разрешения — `tooling/README.md`, `AGENTS.md` §10; при остановке сохранить точный следующий шаг и невыполненные gates.

## Ключевые решения (полный список — ARCHITECTURE_DECISION_LOG.md, ADR-001…041)
- Стек: Python 3.13, uv, FastAPI async, SQLAlchemy 2 + psycopg 3 + Alembic, React+TS+Vite, Caddy, Testcontainers.
- Контракты: `contracts/` — зеркало canonical (ADR-009); недостающие endpoint — overlay WORKING (ADR-038); breaking-diff собственный (ADR-039).
- Checkpointer — через broker в API (ADR-036); P0-этапы S03/S05/S07/S37 — независимая проверка ADR-037; createTask — внутри активной Operation (ADR-012, NCP-08).

## Команды
`make contracts-check` · `make contracts-test` · `make backend-check` · `make backend-test` · `make up` · `make down` · `make reset CONFIRM=yes` · `make migrate` · `make test-integration` · `make backend-test-unit` · `make db-snapshot` · `make infra-check` · `make infra-test` · `make infra-test-runtime` · `make infra-verify-digests` · `make backend-audit` · `infra/scripts/supply_chain.sh` · `python3 docs/implementation/tools/gen.py .` · `…/check_prompts.py`. STATUS не перегенерируется (ведётся вручную); промпты/ROADMAP/ADL — из `tools/stages.py`, `adrs.py`.

## Открытое (владелец)
OD-01 провайдер LLM/egress (S16) · OD-02 SLO/пороги/retention (S33, S38) · OD-03 wire names, Bifrost security review · OD-04 NCP-01…08 · OD-05 risk calibration · OD-06 git commit. Подробно: `DECISIONS_PENDING.md`.

## Перед PR (урок S05)
`make pre-pr` — contracts, backend, infra static, скан секретов, `make up` с миграциями на ЛОКАЛЬНУЮ dev-БД и runtime-набор. Он не включает CI-only dependency audit, проверку remote image digests, hadolint/actionlint и SBOM/vulnerability scan; проверять также jobs `.github/workflows/`. Изменение миграций/схемы/контрактов влияет на проверки вне `backend/` (в S05 runtime-тест зашил head S04 и упал только в CI). Не зашивать в тесты номера ревизий/версий: вычислять из источника. Сбои внешних сервисов при сборке образов (sum.golang.org, git clone) — повторяются внутри Dockerfile (`retry`), проверка пинов и GOSUMDB остаются включёнными.

## Известные ограничения среды
Проверенная локальная среда: Darwin 25.6.0 arm64, Python 3.13.5, uv 0.11.31, временный Node 22.23.5/npm 10.9.9, OpenSSL 3.6.3, Codex 0.169.0. Системный Node 26 не использовался; системный LibreSSL 3.3.6 не выполнил используемый вызов преобразования Ed25519, поэтому OpenSSL 3 выбран через PATH только процесса проверки. Глобальная конфигурация не менялась. Mac — проверенная машина, не единственная поддерживаемая ОС. Serena фактически проверена через MCP Codex; это не чистая установка Serena/LSP на новой машине. oasdiff отсутствует (G-20/G-21); Testcontainers без TLS остаётся отдельным ограничением от Compose runtime.

## Правила, которые легко потерять
Не менять `docs/architecture/`; не изобретать WORKING-значения; Readiness Gate перед каждым WorkerRun; Worker без DB credentials; не отправлять код/идентификаторы AI RES во внешние сервисы (Context7 — только имена библиотек и общие вопросы).
