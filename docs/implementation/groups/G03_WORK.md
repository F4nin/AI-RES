# G03 — Выполнение и независимый QA

## Гонка обработчиков независимого QA · 2026-12-04

На `3baa465` оба варианта HANDOFF достигали `REVIEW_PENDING` без решения
Manager. При локальном воспроизведении на пересобранных образах обе Worker
Activity завершились. Следующие Manager Activity возвращали `WAITING`:
проекция автора читалась, а чтение QA завершалось 404 без сохранённого finding.
[Hosted PR](https://github.com/F4nin/AI-RES/actions/runs/47210060536) ·
[Hosted push](https://github.com/F4nin/AI-RES/actions/runs/47210049043).

Обычная проекция могла первой перевести независимый QA в `REVIEW_PENDING`
без finding. Специализированный consumer выбирал только
`RESULT_SUBMITTED` и `VALIDATING`. Регрессионный PostgreSQL-тест на
исходном коде зафиксировал оба дефекта: неожиданный переход и отсутствие
finding после прохода специализированного обработчика (2 failed, exit 1).

Обычная проекция теперь пропускает независимый QA. Для уже записанного
`REVIEW_PENDING` специализированный consumer сверяет точный подписанный
submission, причинное системное событие, Run, Result, Gate и evidence.
Он записывает finding через прежний tenant UoW без второго события review.
Отдельный тест проверяет отказ для причинного события другого submission.
Независимые code/Python и security/database review не нашли блокеров.

Первый локальный `compose_candidate --network --handoff` на итоговом
diff прошёл, 1 passed за 141,07 с. `make pre-push-fast` дал 2 421 passed,
3 warnings. Contracts — 82 passed, 21 проверенный digest без расхождений,
скан репозитория — 0 находок. Полный `pre-pr`, повторы native и
проверки GitHub оцениваются отдельно.

## Регрессия нативной проверки HANDOFF и QA · 2026-12-04

В CI PR #42 на `279d707a86b4` G02 native, включая откат Temporal, прошёл.
В G03 упал обычный HANDOFF с `PlatformWorkerReviewPending` при чтении
результата независимого QA. Терминальный вариант HANDOFF и скан native
образа были пропущены после падения. [Лог Linux](https://github.com/F4nin/AI-RES/actions/runs/47206112234/job/144610607555).

После проекции QA проверочный HTTPS-запрос и Activity Manager читали один
Result. Если Activity фиксировала решение между двумя транзакциями
проверочного чтения, версия QA Run и `qaRunDecisionId` менялись и Backend
возвращал 404 при финальной проверке Policy. Лог фиксирует этот 404.
Сами границы транзакций восстанавливаются по коду.

Сценарий требует 404 до проекции, ждёт сохранённых решений Manager и
сверяет точные ID Review и решения по HTTPS. Проверки Gate, подписанных
результатов, остановки источника, replay и единственного завершения Task
и Operation сохраняются. Изменения касаются теста и CI. Независимое
read-only ревью проверило порядок транзакций, точную привязку QA, ACL и
блокирующий результат CI. Блокирующих замечаний нет.
[ADR-343](../decisions/ADR-343-backend-test-execution.md#независимое-выполнение-native-проверок--2026-12-04).

`make pre-push-fast` на Darwin arm64 с Python 3.13.5 и uv 0.11.31
прошёл с кодом 0: 2 421 passed, 3 warnings. `actionlint` 1.7.12 и
`git diff --check` прошли. Два локальных запуска native HANDOFF с
пересобранным Temporal завершились раньше фазы QA: отказ при повторной
проверке native окна модели и тайм-аут ожидания исходной Activity.
Финальную проверку выполнять на новом SHA в Linux CI PR #42.

## Техническое закрытие · PR #40 · 2026-12-03

**G03 DONE.** S22–S25 **VERIFIED / DONE** в согласованном техническом
объёме. [PR #40](https://github.com/F4nin/AI-RES/pull/40) влит в `main` коммитом `7796e2e540c19931fefbb0f57aeb804664b257d4`.
Git-дерево проверенного SHA `20693d6594278c5f4f6233cfd814e6952cc3d383` и merge-коммита
совпадает (`ac58d0c83a54a0009a3f597b29198570cd4444c6`).

| Gate | Результат |
|---|---|
| G1, G2, G4 | Ruff, mypy и import-linter прошли. Contracts 82 passed, Renovate 10 passed. Локальный `pre-pr` прошёл по совокупности проверок после продолжения с места падения. |
| G3, G6 | Linux Core 4 434 passed и 4 skipped, Bifrost 80 passed. Два Compose-сценария проверены в отдельном native job на том же SHA. Два локальных варианта стенда с SQLite и PostgreSQL не запускались на этом SHA. Infra static 248 passed, runtime 148 passed, synthetic LLM PoC 19 passed. PostgreSQL-история миграций, drift, grants и RLS проверены. |
| G5 | Native Temporal подтвердил mTLS, ограниченные credentials, replay, CONSULTATION, синтетический Worker Gateway и два HANDOFF с QA. Аудит 112 runtime-зависимостей прошёл, scanner не нашёл секретов. У четырёх собственных runtime-образов и native Temporal 0 исправляемых HIGH/CRITICAL. |
| G7 | Независимые code, coordination, database и security reviews выполнены. Блокирующие замечания исправлены и перепроверены. |
| G8, G9 | Обновлены статусы, roadmap, индекс промптов и отчёты S22–S25. [Отчёт и локальные журналы](../reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md). |

[Linux CI](https://github.com/F4nin/AI-RES/actions/runs/47195686508) и [Contracts](https://github.com/F4nin/AI-RES/actions/runs/47195686760) успешны на точном SHA PR. Core занял 29:36,
Bifrost 13:28, Native 13:45. Все три задания запущены параллельно.
Проверки общего runtime и скана также завершены успешно. В `pre-pr`
каждый инфраструктурный тест теперь запускается один раз.
Дополнительные прогоны после слияния: [CI merge-коммита](https://github.com/F4nin/AI-RES/actions/runs/47201267196) · [Contracts merge-коммита](https://github.com/F4nin/AI-RES/actions/runs/47201267009).

В G03 использован синтетический профиль OD-21. Допуск реального профиля
и включение CONSULTATION в целевом окружении остаются отдельными
решениями по OD-21 и NCP-35. Миграции до 0144 прошли в проверенной
изолированной среде. Статусы переносимых сценариев и правила доступа
зафиксированы в [traceability](../REQUIREMENTS_TRACEABILITY.md).

## 2026-12-03 · защищённый Worker и сквозной CONSULTATION

G03 IN_PROGRESS. NCP-38 проверен с отдельным Worker и синтетическим
Gateway. Native CONSULTATION покрыла отдельные Activity консультации
и её независимого QA. HANDOFF после сохранённого DENY, победа Result
и финальный тайм-аут источника проверены целевыми сценариями.
Локальный `pre-pr` — PASS по совокупности проверок после продолжения.
Ветка включает ускорение CI (ADR-343). Linux CI итогового SHA открыт.
[Проверки и ограничения](../reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## 2026-12-03 · Восстановление Worker и PRIMARY

G03 IN_PROGRESS. HEAD `96647370e09`, `feat/g03-worker-execution`,
рабочий diff. NCP-37 проверен локально по DOC-091 v1.5. Для NCP-36 есть
точное native наблюдение, повторная tenant-сверка и атомарная запись
доменного исхода. DOC-091 v1.6 подтверждает записанный исход. На активных
ветвях координации переход ожидает сверку эффектов. Штатный Compose,
приёмка HANDOFF/CONSULTATION и общие G1–G9 открыты.
[Проверки и состояние](../reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## 2026-12-03 · HANDOFF после Policy DENY

G03 IN_PROGRESS на `feat/g03-worker-execution`, HEAD `96647370e09`,
внешние зависимости S14/S15/S17/S18/S19/S21 закрыты. В новом запросе
окончательный DENY освобождает точный незапущенный резерв атомарно.
Сверка причинного события сохраняет блокировку при чужой причине.
Отдельно остаются тайм-аут источника после передачи и гонка с его
результатом до commit Policy. [Ревью и проверки](../reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## 2026-12-03 · Исправления по общей приёмке

G03 IN_PROGRESS, S22–S25 IMPLEMENTATION NOT VERIFIED. Ветка
`feat/g03-worker-execution`, HEAD `96647370e09`, base `a4a9e5d78f1d`.
S14/S15/S17/S18/S19/S21 DONE. Три независимых ревью выявили проблемы
первого старта, выдачи CONSULTATION и завершения Task после отказа.
Исправления прошли повторное review и целевые проверки. G7 в полном
scope открыт из-за штатной композиции, native lifecycle и оставшихся
HANDOFF/QA случаев. Границы NCP-36 и NCP-37 на этом checkpoint были на согласовании.
[Отчёт с командами, результатами и остатком G1–G9](../reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md)

## Общая приёмка · 2026-12-01

Linux CI содержит отдельные прогоны native CONSULTATION и HANDOFF с QA.
Две проверки схемы PostgreSQL актуализированы под 0141. Для локального
`pre-pr` поднят отдельный dev Compose project. G03 IN_PROGRESS.
[Срез приёмки](../reviews/G03_2026_12_01_ACCEPTANCE.md)

## NCP-35 · native CONSULTATION

Штатный Worker listener по HTTPS выдаёт принятую проекцию с SQL ACL
живой исходной Temporal Activity. После закрытия этой Activity PostgreSQL
всё ещё разрешает точную проекцию. Ответ по HTTPS становится 404.
CONSULTATION использует одну History и отдельный сценарий Compose.
[Проверки и ревью](../reviews/G03_2026_12_01_NATIVE_CONSULTATION.md)


## NCP-35 · отзывный допуск CONSULTATION

Миграция 0141 применяет операторский ACL к точному тексту и всем ссылкам.
Операторская запись и отзыв привязаны к scoped login и активной MFA.
После native FINISH Backend сверяет прежний ACL ID в новой транзакции.
Сквозной native CONSULTATION и целевое включение остаются открытыми.
[Проверки и ревью](../reviews/G03_2026_12_01_CONSULTATION_DISCLOSURE_ACL.md)


## G03 · DELEGATED_SUBTASK · точный одобренный PlanItem

Backend связывает заявку с хешем одобренной версии плана, материализует
Task и готовит кандидат для отдельного coordination Gate и Policy admission.
В PostgreSQL проверены штатная роль Manager, конкурирующая заявка,
другой тип запроса, повтор и отсутствие dispatch до независимой Policy.

[Отчёт](../reviews/G03_2026_12_01_DELEGATED_PLAN_ITEM.md)


## NCP-35 · перезапуск History

Дочерний History завершается и запускается на прежнем адресе.
Temporal Frontend закрывает наблюдение во время простоя. Новый
владелец отклоняет старое окно и подтверждает свежее.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_HISTORY_RESTART.md)

## NCP-35 · смена маршрута Temporal Frontend

Подписанные запросы одного Backend-клиента проходят через Temporal
Frontend к последовательно назначенным владельцам. Тест сверяет
owner и RangeID и проверяет отказ повтора открытия. Топология HA
отдельна от одноузлового Compose MVP по DOC-015.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_FRONTEND_ROUTE.md)

## NCP-35 · проверка прежнего владельца в PostgreSQL

В закреплённом Temporal общий SQL-метод AssertShardOwnership
возвращает успех без чтения. Приватный observer выполняет
`FOR SHARE` и сверяет текущий RangeID. Тест проверяет адрес старого
владельца после передачи. [Ревью и evidence](../reviews/G03_2026_12_01_NCP35_PERSISTED_RANGE.md)

## NCP-35 · предел окна Backend

Окно native подтверждения задаётся отдельно от тайм-аута Policy.
При истечении Backend откатывает повторную проверку и закрывает выдачу.
Штатная ACL, failover и сквозной CONSULTATION остаются открытыми.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_WINDOW_LIMIT.md)

## NCP-35 · перенос между History-процессами

Второй процесс на отдельном loopback-адресе получает реальный lease
в PostgreSQL. Свежая пара для той же Activity подтверждает наблюдение,
а старое окно получает отказ. Автоматический failover и штатная
выдача открыты. [Ревью и evidence](../reviews/G03_2026_12_01_NCP35_HISTORY_PEER.md)

## NCP-35 · повторное получение History shard

Изолированный native тест открывает окно, закрывает shard и
подтверждает отказ по старому окну после увеличения RangeID.
Свежая контрольная пара наблюдений использует ту же живую попытку.
Межпроцессный failover остаётся открытым.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_SHARD_RANGE.md)

## NCP-35 · уведомление Linux о скачке времени

Окно привязано к одному timerfd с флагом `CANCEL_ON_SET`. При отмене,
истечении или ошибке новый таймер создаёт новое поколение. Условия
работы часов в целевой среде, native failover и штатная выдача открыты.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_CLOCK_WATCH.md)

## NCP-35 · одноразовый допуск открытия

Подписанный ID окна потребляется через действующий auth-control.
Дубликат отклоняется до History. Для наблюдения отключены повторы
Temporal и повторная отправка при перенаправлении на другой shard host.
Открыты native failover, непрерывность часов, штатный ACL и CONSULTATION.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_OPEN_ADMISSION.md)

## NCP-35 · одноразовое окно на стороне History

Открытие и подтверждение подписываются с одним ID и сверяются с
точной квитанцией, native-попыткой и поколением shard. Окно хранится
в памяти тестового процесса. Открыты защита от повторов между
процессами, тайм-ауты штатной сборки и native CONSULTATION.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_NATIVE_WINDOW.md)

## NCP-35 · подписанный транспорт к History

Путь от Backend к тестовому History проверяет отдельный подписанный
запрос поверх mTLS. Только разрешённый режим возвращает признак
активности. Открыты непрерывность окна, штатное подключение ACL
и приёмка CONSULTATION. [Ревью и evidence](../reviews/G03_2026_12_01_NCP35_FRONTEND_TRANSPORT.md)

## NCP-35 · получение квитанции Backend

Готово чтение точного старта из неизменяемой квитанции через
существующий допуск CONSULTATION. Отказ для legacy покрыт
PostgreSQL. До включения нужны транспорт, непрерывность окна,
штатная ACL и сквозной native-сценарий.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

## NCP-35 · внутренний вызов History

Добавлен маршрутизируемый History-вызов одной точной попытки.
Тестовый бинарник соединяет уже подписанную регистрацию с настоящим
History по internode mTLS. Открыты штатный читатель квитанции,
Backend-авторизация вызова, ACL и гарантия непрерывности окна.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_HISTORY_ROUTING.md)

## NCP-35 · квитанция принятого native start

Matching передаёт start request ID и Stamp по внутреннему пути.
Защищённая регистрация связывает их с digest точной попытки.
Миграция 0139 сохраняет старые квитанции. Reader ещё требуется
подключить к этому источнику и к штатной ACL.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

## NCP-35 · точный native start и проверки дедлайнов

Go reader проверяет Workflow Run, владельца shard, точный
старт Activity и сроки. Backend требует окно до таймеров и
отклоняет результат после исчерпания окна. Открыта привязка
native start к квитанции выдачи и фактический вызов из Backend.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_NATIVE_READER.md)

## NCP-35 · финальное наблюдение за исходной попыткой

Проверки активности выполняются до и после транзакции ACL и grant.
Закрытие или недоступность попытки и истечение credential до выдачи
проверены PostgreSQL-сценарием с тестовым наблюдателем. Открыты
native-адаптер и актуальный ACL для штатной выдачи.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_FINAL_OBSERVATION.md)

## HANDOFF · свёртка Task и Operation

При втором стартовавшем преемнике или цепочке Task остаётся
открытой. Operation отдельно проверяет историю HANDOFF даже при
доказанном `task.completed`. Штатная передача закрывает Task и
Operation. Открыты NCP-35 и общая приёмка.
[Ревью и evidence](../reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

## HANDOFF · единственный одношаговый преемник для QA

Проверено отклонение двух стартовавших преемников и цепочки до
выдачи входа QA. Отдельная проверка свёртки Task/Operation для
неоднозначной истории, NCP-35 и общая приёмка остаются открытыми.
[Ревью и evidence](../reviews/G03_2026_12_01_HANDOFF_QA_LINEAGE.md)

## NCP-35 · Backend-проверки и блокировки HANDOFF

Двухфазная проверка выдачи CONSULTATION и порядок блокировок первого
входа HANDOFF проверены локально. Открыты точное native-наблюдение,
финальная защита от native closure, актуальный ACL-адаптер и
сквозная приёмка. [Ревью и evidence](../reviews/G03_2026_12_01_NCP35_LIVENESS.md)

## G-161 и решения ADR-333 · 2026-12-01

G-161 закрыт локально. Первым шагом после этого среза идёт уже
разрешённая реализация NCP-35, включая native liveness, текущую ACL
и приёмку. Технические тесты выполняются с тестовым Gateway. Реальный
модельный профиль и egress принимаются отдельно по OD-21.
Группа остаётся IN_PROGRESS. [Ревью и evidence](../reviews/G03_2026_12_01_G161_REVIEWS.md)

## Итог сессии · 2026-12-01

Оценка готовности (экспертная, не измеренная): S22 ~92%, S23 ~88%,
S24 ~85%, S25 ~90%, сквозная верификация ~50%; группа ~80–85%.
Статус — IN_PROGRESS. G-160 закрыт локально, native host проверен
с опросом. Проверены поздний результат отменённого источника и отказы
свёртки Operation при неверном assignment или событии Task. Остаются
отрицательные тесты двух преемников, цепочек и порядка блокировок,
приёмка полного diff, Linux CI, отчёты и решения владельца NCP-35, OD-21,
G-161. [Ревью и evidence G-160](../reviews/G03_2026_12_01_G160_REVIEWS.md).
[ADR-332](../ARCHITECTURE_DECISION_LOG.md), [CONTEXT_HANDOFF](../CONTEXT_HANDOFF.md).

## Пауза по поручению владельца · 2026-11-29

Разработка G03 приостановлена после ADR-330. Статус реализации
S22–S25 и группы — **IN_PROGRESS**. Рабочая папка `AI-RES-G02`,
ветка `feat/g03-worker-execution`, база
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочими изменениями.
Самый свежий checkpoint включает тест и документацию результата
HANDOFF после остановки источника. Рабочие изменения сохранены локально.

| Этап | Выполненная работа и evidence | Что требуется для закрытия |
|---|---|---|
| S22 · Readiness Gate | Точная назначенная оценка Manager, отдельный детерминированный Gate, финальная revalidation, замена истёкшего lease, отдельный Gate для QA и преемника HANDOFF. [Отчёт S22](../increments/S22_readiness_gate_REPORT.md) | Общая штатная композиция Plan v2 и приёмка на итоговом diff. |
| S23 · WorkerRun и LangGraph | Подписанный первый вход и повторное чтение, точные grant, scope и модельный профиль, бюджет Run и продукта, хранение результата и recovery квитанции. У преемника HANDOFF проверен штатный WorkerReasoning с приватным checkpoint API. [Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md) | Сборка штатного окружения, разрешённый модельный профиль и egress по OD-21, общий сквозной прогон. |
| S24 · Координация | Назначенное решение Manager, отдельно Policy, запуск производного Run и защищённая передача HANDOFF. Для CONSULTATION добавлены opt-in review, подписанный выбор вывода и ограничений и узкий DOC-088 маршрут. Для DELEGATED_SUBTASK проверены точная Task/Gate и вход подготовленного производного Run. [Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md) | Штатный Backend host и producer, native recovery, независимое QA и решение Manager для результата HANDOFF. Для CONSULTATION нужны отдельный допуск native liveness и текущая ACL. Штатный путь DELEGATED_SUBTASK от одобренной Task до dispatch проверен локально. Общая приёмка группы открыта. |
| S25 · Независимый QA и rework | Отдельный QA Run/Gate и blind-first вход, назначенное принятие QA, новый Gate для REWORK и завершение Task/Plan после проверенной цепочки. Восстановление review при отложенном завершении Operation. [Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md) | Единый защищённый сценарий Worker → QA → решение Manager → завершение Operation на native Temporal. |

### Изменения S24 по порядку

| ADR | Что изменилось |
|---|---|
| 294–299, 302 | Доставка уведомления о заявке, назначенное решение Manager, отдельный допуск Policy, первый старт производного Run и связанное завершение координации. Совместимость закреплённого native Temporal replay. |
| 303–305 | Выбор проекции CONSULTATION в существующем подписанном решении Manager, версия DOC-091 v1.4, ограниченное чтение DOC-088, DOC-068 v1.17 и миграция 0130. Текущая ACL и отдельная проверка живой попытки остаются условиями штатного включения. |
| 306–315 | Явное распоряжение об остановке источника, резерв преемника в той же Task, отдельный Gate и Policy, атомарная передача при первом успешном старте и отзыв полномочий источника. DOC-090 v1.2 и миграции 0131–0133. |
| 316–325 | Точное назначение по активному wake в DOC-089 v1.3, адресная отмена через подписанный Outbox, допуск native отмены по DOC-068 v1.18, переоценка при истечении Policy и восстановление после ошибок Activity. Миграции 0134–0137. |
| 326–330 | Один защищённый native сценарий связывает первый HTTPS-вход, парный бюджет, адресную отмену источника, WorkerResult преемника, LangGraph checkpoint, повтор выдачи результата, проекцию REVIEW_PENDING и подписанное чтение Manager. Проверены отказы по токену источника, чужому Result ID, чужому Workflow Run и отзыву Policy. |

Точные изменения кода, схем, миграций, тестов и совместимости
сохранены в [журнале ADR](../ARCHITECTURE_DECISION_LOG.md),
[карте контрактов](../CONTRACT_TRACEABILITY_MAP.md),
[трассировке требований](../REQUIREMENTS_TRACEABILITY.md) и
[отчётах независимых ревью](../reviews/G03_2026_11_29_REVIEWS.md).
Последние ADR-327–330 меняют только сквозной тест и implementation
документацию. Нормативные изменения более ранних шагов отражены
в Registry и привязаны к решениям владельца.

На ADR-330 изолированный native Compose — **1 passed / 0 skipped**,
`make pre-push-fast infra-scan-secrets` — **2395 passed / 0 skipped**,
0 находок, `git diff --check` — exit 0. Два независимых ревью
среза завершены. Отдельные контрактные проверки на ADR-326 —
82 passed. Результаты привязаны к рабочим изменениям в
[отчёте S24](../increments/S24_manager_worker_coordination_REPORT.md).
Прогон использовал подготовленный Plan, локальный ответ модели,
тестовые Policy и вызов Backend-обработчика из тестового драйвера.
Общий `make pre-pr`, Linux CI итогового SHA и доставка G03 открыты.

После возобновления начать с результата преемника в
`REVIEW_PENDING`: подключить штатный запуск независимого QA в
Backend, провести решение Manager в Temporal и проверить доменное
завершение на точных связях Plan. Для CONSULTATION отдельно
остаётся решение владельца по native liveness, для штатной модели —
действующая процедура допуска профиля. [Открытые решения](../DECISIONS_PENDING.md)

## ADR-330 · результат HANDOFF передан на review

Точная проекция переводит преемника в REVIEW_PENDING. Manager
читает результат и обязательство QA по подписанному DOC-091.
G03 IN_PROGRESS. Открыты штатная обработка и результат QA,
решение Manager и завершение Plan.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-329 · запуск LangGraph преемника HANDOFF

Преемник формирует результат штатным LangGraph через тестовый
Gateway. Защищённый checkpoint хранит ID, повторный вход отдаёт
тот же результат. G03 IN_PROGRESS. Открыты штатная Backend-сборка,
native recovery, приёмка Manager/QA и остальные ветки S24.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-328 · результат преемника HANDOFF

После отмены источника преемник через DOC-088 сохраняет WorkerResult.
Повтор возвращает тот же ID, а Temporal сохраняет квитанцию для точной
Activity. G03 IN_PROGRESS. Открыты штатная композиция, приёмка
результата и остальные ветки S24.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-327 · первый вход HANDOFF через закрытый Worker API

Преемник получает вход по HTTPS только с токеном своей Activity.
Проверены отказ с токеном источника, повтор чтения, бюджет и
адресная остановка. G03 IN_PROGRESS. Открыта штатная композиция и
приёмка остальных веток S24.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-326 · защищённый HANDOFF с остановкой источника

Локальный Compose-прогон связал первый запуск преемника, парный бюджет,
адресную остановку и доменный результат отмены. Использованы тестовые
Policy и подготовленный Plan. G03 IN_PROGRESS. Штатная композиция,
остальные ветки S24 и общая приёмка открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-325 · новый HANDOFF после ошибки Activity преемника

Plan v2 сохраняет wake до терминального исхода преемника. При ошибке
он может прочитать следующее точное назначение для живого источника.
Адресная остановка прекращает восстановление. Группа IN_PROGRESS.
Дальше — защищённый сквозной HANDOFF и приёмка остальных веток S24.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-324 · истечение Policy и бюджет HANDOFF

S24 допускает новую подписанную заявку после истечения резерва
незапущенного преемника. PostgreSQL проверяет парный hold продукта
и Run для точной Activity преемника после передачи полномочий.
Группа IN_PROGRESS. Дальше — восстановление из уже запланированной
Activity и защищённый сквозной HANDOFF.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-323 · HANDOFF во время таймера

Активный Plan v2 обрабатывает точный wake до окончания таймера.
При совместной активации с окончанием таймера wake имеет приоритет.
Группа IN_PROGRESS. Следующая работа включает проверку срока
Policy/lease, бюджета преемника и сквозной native HANDOFF.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#handoff-во-время-таймера-координации).

## ADR-322 · восстановление чтения назначения

Plan Workflow делает одно повторное чтение после временной ошибки
или тайм-аута, пока исходный WorkerRun активен. Native frontend
снова проверяет точную связь wake, источника и назначения. Статус
G03 IN_PROGRESS. Штатная публикация HANDOFF выключена.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md).

## ADR-321 · защищённая доставка отмены

Новый маршрут использует прежний signed lease. Подтверждённая остановка
источника фиксируется в домене и Outbox. Поздний proof обрабатывается
через одноразовую новую аренду. Статус G03 остаётся IN_PROGRESS.
Штатный HANDOFF закрыт до сквозного прогона и остальных условий.

## ADR-320 · native допуск отмены источника

Утверждённые DOC-068 v1.18 и 0136 дают Platform API одну точечную
проверку. Frontend сверяет историю, команду и пустой heartbeat
с исходным назначением. Статус группы IN_PROGRESS.
Дальше защищённый Outbox-маршрут и доменное подтверждение.

## ADR-319 · адресная отмена источника

Владелец разрешил продолжать входящие этапы G03 самостоятельно по DAG.
Текущий S24 подключил Backend-выбор источника, форму Temporal-сигнала
и отмену точной Activity. Статус группы IN_PROGRESS. Штатный путь
отмены закрыт до допуска защищённой Outbox-доставки, проверки native
команды, heartbeat остановки и доменного подтверждения.

## ADR-318 · запуск преемника в активном Workflow

Manager использует DOC-089 v1.3 для точного чтения по сохранённому wake.
Temporal проверяет привязку к источнику, dispatch и действующей
попытке в Backend. Миграция 0135 реализует точное подтверждение
без расширения роли. Статус G03 остаётся IN_PROGRESS.

До штатной публикации требуются адресная отмена источника, восстановление
доставки и сквозное испытание native пути.

## ADR-317 · точное чтение HANDOFF по wake

**IN_PROGRESS.** DOC-089 v1.3 доступен Backend и Runtime client.
Активное планирование добавлено в ADR-318.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#точное-чтение-преемника-по-wake).

## ADR-316 · публикация назначения HANDOFF

**IN_PROGRESS.** Сканер по явному режиму сохраняет точный dispatch
преемника в той же Operation. Проверены штатные read и committed wake.
Для включения нужны обработка в активном Workflow, восстановление
истёкшего binding и адресная отмена.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#публикация-назначения-преемника-handoff).

## ADR-315 · защищённый первый вход HANDOFF

**IN_PROGRESS.** Штатные PostgreSQL-регистрация и Backend подтверждают
точный первый вход, атомарный перенос и повторную попытку. Публикация в
активный Plan, восстановление и адресная отмена ещё открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#защищённый-первый-вход-handoff).

## ADR-314 · полномочия преемника после HANDOFF

**IN_PROGRESS.** Миграция 0132 связывает повторный доступ и выбор
бюджета с собственными Gate и grant преемника после подтверждённой
передачи. Native первый вход и адресная отмена ещё закрыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#полномочия-преемника-после-передачи-handoff).

## ADR-313 · атомарная запись перехода HANDOFF

**IN_PROGRESS.** В транзакцию первого старта включены отзыв grants
источника, состояние CANCEL_REQUESTED, адресный Outbox и аудит. Включение
требует защищённой выдачи, отдельного допуска преемника после передачи,
восстановления допуска и native отмены исходной Activity.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#атомарная-передача-при-первом-старте-handoff).

## ADR-312 · допуск Policy для HANDOFF

**IN_PROGRESS.** Точный допуск сохранён в Backend binder. Отзыв прав
назначения между проверками блокирует запись. Сканер и старт HANDOFF
остаются закрыты до атомарного перехода и адресной отмены.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#допуск-policy-для-точного-резерва-handoff).

## ADR-311 · оценка HANDOFF во время исходной Activity

**IN_PROGRESS.** Точное событие активно работающего источника запускает
существующие lookup и assessment. Обработка повторов и потерянной
квитанции сохраняет ограничение платной оценки. Открыты отдельный допуск
Policy, атомарный первый старт и адресная отмена.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#оценка-handoff-во-время-исходной-activity).

## ADR-310 · назначенная оценка HANDOFF по DOC-089

**IN_PROGRESS.** В настроенном Backend существующие подписанные
read/record DOC-089 связывают оценку с точным новым Context и живым
резервом. Проверены Policy, хеш, повтор квитанции и отказ legacy-маршрута.
READY остаётся промежуточным. Открыты автоматический запуск оценки
в Temporal, отдельный допуск и атомарный первый старт.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#подписанная-оценка-преемника-по-doc-089).

## ADR-309 · отдельный Readiness Gate HANDOFF

**IN_PROGRESS.** Сканер формирует отдельный Gate по точному резерву и
свежей оценке преемника. Повторы технического сбоя и истёкшего lease
обновляют Gate. READY сохраняет полномочия исходного Run. Для активации
нужны штатный вход оценки преемника, Policy binding, атомарный первый
старт и адресная отмена. [Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#отдельный-readiness-gate-преемника-handoff).

## ADR-308 · резервирование преемника HANDOFF

**IN_PROGRESS.** Точная подготовленная попытка в исходной Task и Plan
Operation резервируется вместе с решением Manager. Источник
продолжает выполнение с собственным grant. По умолчанию резервирование
выключено. Открыты проверяемый Gate и допуск Policy, атомарный первый
старт и native адресная отмена. [Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#резервирование-преемника-handoff).

## ADR-307 · распоряжение HANDOFF из Manager Runtime

**IN_PROGRESS.** Доверенный маршрут может включить формирование
подписанного HANDOFF APPROVE с явным распоряжением. По умолчанию
положительное мнение выключено. Проверены передача в Policy,
сохранение исходного Run и grant при отказе, отсутствие распоряжения
и обоснования в Temporal history. Положительный старт преемника и
сквозная native приёмка остаются открытыми.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#формирование-распоряжения-handoff-в-manager-runtime).

## ADR-306 · подписанное распоряжение HANDOFF

**IN_PROGRESS.** DOC-090 v1.2 требует явного распоряжения для
HANDOFF APPROVE после Policy и сверки неизменяемого типа заявки.
При недоступном преемнике проверены отказы без доменных эффектов.
Открыты защищённый допуск преемника, отзыв полномочий при первом
старте, адресная отмена и native приёмка. NCP-35 ждёт реализованной
native liveness и ACL. Запрошено решение о новом узком native доступе.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#подписанное-распоряжение-handoff).

## ADR-304/305 · Manager выбор и подписанное чтение CONSULTATION

**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** DOC-091 v1.4 подключает
выбор в настроенном Manager Runtime. DOC-088 v0.2, DOC-068 v1.17
и 0130 добавляют защищённый серверный путь и узкий `EXECUTE`,
утверждённый владельцем. Сконфигурированный PostgreSQL сценарий
проверяет подписанное чтение, полный ACL и отсутствие содержимого
в Outbox. Route выключен по умолчанию. Native liveness, production
ACL adapter, NCP-34 и групповые gates открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#выбор-manager-и-выдача-консультации).

## ADR-303 · выбор проекции CONSULTATION

**IN_PROGRESS.** Владелец 2026-11-29 утвердил добавление выбора
к существующему подписанному решению Manager. DOC-091 v1.3 и Backend
привязывают выбор и digest к точному дочернему Result и собственному Gate.
Версии v1.0–v1.2 сохранены. Остаются формирование выбора Manager Runtime,
чтение по DOC-088 для живого источника, NCP-34 и групповая приёмка.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#подписанный-выбор-проекции-консультации).

## ADR-301/302 · принятие CONSULTATION и восстановление review

**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** Ветка
`feat/g03-worker-execution` в `AI-RES-G02`, HEAD `9664737` с рабочим diff.
S24 проводит подписанный результат CONSULTATION через штатное принятие до
`worker.coordination.completed`. S25 в бюджете recovery Activity наблюдает
позднее завершение назначенной Operation и подтверждает начатую отмену.
Применимые целевые PostgreSQL, Temporal replay и независимые проверки дельт
пройдены. ADR-303 закрыл запись допуска. Для NCP-35 открыты
подписанное чтение DOC-088 и проверка ACL для живого исходного Run.
Для NCP-34 открыты положительный HANDOFF и его сквозная приёмка.
Модельный допуск, общий G7, итоговый pre-pr и Linux CI остаются открытыми.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#принятие-результата-консультации-и-outbox) ·
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#восстановление-review-при-отложенном-завершении-operation).

## ADR-298 · назначенный запуск координации

**IN_PROGRESS.** Настроенная цепочка проходит от подписанной заявки
и назначенного решения Manager до собственного Gate, независимой Policy,
native-верификатора PostgreSQL и READ_INPUT через Worker Execution Host.
Отдельный native Compose подтверждает доставку подписанной заявки,
запись решения Manager во время исходной Activity и replay истории.
Локальные цели `pre-pr` прошли в двух запусках на одном коде.
Требуются общая приёмка S22–S25, работа по NCP-34 для положительного
HANDOFF, реализация утверждённого чтения по NCP-35 для результата CONSULTATION
и подтверждение runtime в границах утверждённого модельного допуска.
Linux CI выполняется для итогового SHA после закрытия scope.
[Проверки S24](../increments/S24_manager_worker_coordination_REPORT.md#назначенный-запуск-в-дочерней-plan-v2).

## ADR-297 · полномочия при первом старте

**IN_PROGRESS.** Trusted Backend проверяет собственный Gate производного
Run, точный допуск Policy и действующую исходную цепочку. Обычные native
dispatch и READ_INPUT блокируют reservation. Штатный запуск дочерней
Activity с coordination purpose остаётся следующим срезом S24.
[Проверки S24](../increments/S24_manager_worker_coordination_REPORT.md#полномочия-при-первом-старте).

## ADR-296 · допуск подготовленного производного Run

**IN_PROGRESS.** Worker Execution Host имеет опциональную композицию для
независимого допуска сохранённого кандидата. Она проверяет привязку исходного
Worker к точному Plan v2 и повторно подтверждает полномочия после Policy.
Отдельный Backend-сценарий использует собственный Gate производного Run.
Защищённый native dispatch и READ_INPUT координации остаются открытыми.
[Проверки S24](../increments/S24_manager_worker_coordination_REPORT.md#допуск-подготовленного-производного-workerrun).

## ADR-295 · решение Manager по координации

**IN_PROGRESS.** Настроенный Plan v2 рассматривает `PENDING` через
отдельную Manager Activity и записывает мнение по действующему DOC-090.
Проверены допустимые исходы, свежесть входа, replay, потеря ответа и
отдельная Backend проверка кандидата. Подключение живого маршрута и
штатное исполнение положительной производной ветки остаются открытыми.
[Проверки](../increments/S24_manager_worker_coordination_REPORT.md#решение-manager-по-заявке-координации).

## ADR-294 · доставка и чтение статуса координации

**IN_PROGRESS.** Опциональный сканер S24 передаёт ID сохранённого события
точному Plan v2. Manager разрешает ссылки во время активной Worker Activity
или в следующем цикле Plan. При временной недоступности действует ограниченный
повтор чтения. Содержательное решение по `PENDING` и групповая приёмка открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#доставка-уведомления-и-чтение-статуса-координации).

## ADR-293 · семантическая оценка в Manager Runtime

**IN_PROGRESS.** Настроенный Manager может получить NCP-32A вход и передать
в Backend отдельную оценку по DOC-089. Temporal history содержит только
ссылки и digest. ADR-292 закрыл доменный срез завершения после REWORK,
включая две последовательные доработки. Для S24 требуются штатная доставка
и параллельная обработка координации во время активного WorkerRun.
[Текущие проверки](../increments/S22_readiness_gate_REPORT.md#назначенная-оценка-readiness-в-manager-runtime).

## ADR-291 · отдельный вход readiness для QA

**IN_PROGRESS.** В текущем worktree G03 backend связывает QA input
с текущей попыткой автора, её результатом и сохранённым QA obligation.
Свежая оценка проходит отдельное назначенное действие и ведёт к отдельному
QA Gate. Выдача штатного Manager и доменное завершение производных попыток
остаются в scope G03.
[Команды и результаты](../increments/S25_independent_qa_rework_REPORT.md#назначенный-readiness-вход-независимого-qa).

## ADR-289/290 · назначенные входы и восстановление Gate · 2026-11-28

**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** Поручение продолжить G03
самостоятельно охватывает S22 → S23 → S24 → S25. Рабочий checkout
`AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD `9664737`,
проверенная база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Принят и реализован конфигурируемый Backend вход NCP-32A, включая
отдельный вход REWORK и проверку хэша при записи решения. Подключено
восстановление истёкшего dispatch с новым Gate. Другие рабочие изменения
сохраняются в существующем worktree. Общие G1–G9 и доставка ещё впереди.
[Проверки и оставшийся scope](G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

## ADR-288 · собственный Gate и dispatch REWORK

Configured Worker Execution Host выполняет этапы от актуальной сохранённой
оценки Manager до защищённого первого входа для REWORK точного PlanItem.
Следующая работа включает Manager workflow, восстановление устаревшего
READY и completion производных попыток.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#отдельный-gate-и-dispatch-повторной-попытки).

## ADR-287 · подготовка повторной попытки

Configured Backend scanner поддерживает REWORK до PREPARING. Требуется
актуальная assessment того же назначенного Manager, записанная после
создания дочернего Run. Первые Gate и dispatch остаются открытыми.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#подготовка-повторной-попытки-primary).

## Завершение корневой Operation · ADR-286 · 2026-11-27

IN_PROGRESS / IMPLEMENTATION NOT VERIFIED. Поддерживается успешное
завершение opt-in Plan v2 для полного проверенного набора принятых Task.
Длительная reconciliation, производные ветви, production model authority
и штатные входы NCP-32A открыты. [Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#завершение-operation-по-принятым-задачам).

## Принятие QA Run · ADR-285 · 2026-11-27

NCP-33A явно утверждён. Для opt-in Plan v2 реализованы отдельное
принятие QA результата и безопасное восстановление точной квитанции.
Группа IN_PROGRESS / IMPLEMENTATION NOT VERIFIED. Production activation
требует отдельной настроенной model authority, NCP-32A остаётся PROPOSED.
Открыты recovery отклонённого QA, derived completion, DAG/Operation
outcome и общие gates. [Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#принятие-результата-qa-run-по-ncp-33a).

## Task completion · ADR-284 · 2026-11-27

**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** Реализована доменная
проекция Task по проверенному корневому PRIMARY и уже завершённому QA,
когда QA обязателен. Штатная терминализация QA, производные ветви и
DAG/Operation outcome открыты. S22/S24 ожидают NCP-32A. Общая приёмка
остаётся открытой, DONE/VERIFIED 0/4.
[Отчёт и review](../increments/S25_independent_qa_rework_REPORT.md#доменное-завершение-task-plan-v2).

## Возобновление · 2026-11-27

**IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.** По поручению «Продолжайа
разработку группы G03» возобновлена работа в `AI-RES-G02` на ветке
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`.
База сверена с `origin/main` через `git ls-remote`: `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Исправлен тест штатного QA-сканера; локальная проверка выполнена с
изолированными Testcontainers. Штатные входы S22/S24 ожидают решения
по NCP-32A. Реальный model-call bridge, Task/DAG/Operation completion и
общие gates G03 остаются открытыми.
[Результаты возобновления](G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#возобновление-и-проверка-qa-listener).

## Предыдущая остановка · 2026-11-27

**G03 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED · 2026-11-27 · ADR-277–283.**
Текущий пункт PRIMARY/QA listener composition закрывается локальным WIP checkpoint.
По просьбе владельца работа остановлена до новой команды. NCP-30A/NCP-31A реализованы;
NCP-32 только PROPOSED. Final fast2353, Gate/start59PG, drift0124 3PG прошли.
Общая приёмка, G7, pre-pr и Linux CI ещё открыты; DONE/VERIFIED 0/4.
[Актуальный checkpoint](G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md).

## Контрольная точка · ADR-276 · 2026-11-26

**IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.** S22: подключены запись
технической ошибки Rules и явная переоценка текущей ошибки/блокировки
с прежним grant и бюджетом. Штатное восстановление технической ошибки
и продолжение страницы после отказа кандидата проверены на PostgreSQL.
Локально 45 целевых тестов и `make pre-push-fast` (2141 passed).
Ветка и порядок G03 прежние.
[Отчёт S22](../increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).

## Контрольная точка · ADR-275 · 2026-11-26

**IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.** S22: Plan v2 вызывает
первый fail-closed Gate подготовленного PRIMARY при явной конфигурации.
Доказаны `RULES` по запечатанному Context и сверка сохранённых лимитов;
положительного dispatch нет. `backend-check` exit 0; PostgreSQL 36 passed.
[Отчёт S22](../increments/S22_readiness_gate_REPORT.md#первый-fail-closed-gate-в-plan-v2).
Состав и общий порядок G03 сохраняются; S23–S25 и объединённая приёмка
открыты. Рабочий diff на `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`
остаётся локальным.

## Контрольная точка OpenCode · ADR-274 · 2026-11-26

**IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.** Продолжена существующая
ветка `feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
После ADR-273 реализованы идемпотентная выдача grant, авторитетная
`PlanWorkerGrantPolicy` и `PlanPrimaryProducer` с явной конфигурацией в
`PlanApprovalSchedule`. Producer создаёт/повторяет PRIMARY `PREPARING`,
повторно проверяет Policy в финальном tenant UoW и устанавливает лимит.
Повторы и конкурентные вызовы не дублируют grant или аудит; сбой бюджета
восстанавливается без нового grant. Gate, lease и dispatch этот срез
намеренно не создаёт.

Проверки: `make pre-push-fast` exit 0 (Ruff, mypy 401 файлов, 15 import
contracts, 2141 passed, 3 warnings). Целевые PostgreSQL-тесты producer,
Policy и Worker budget — 12 passed; совместимость platform manager и
readiness — 9 passed. `git diff --check` exit 0. Отпечаток исходников,
миграций, тестов и контрактов вне `docs/implementation/`:
`bbf0fb87596489c6c2a03e3d6943424f1584b1cb34950df0dbfa2b04e7f430f5`
(287 путей). Полный `make pre-pr`, Linux CI и независимое review Codex не
выполнялись. Следующий шаг после паузы — авторитетные факты остальных
проверок Gate, затем dispatch, coordination и QA/rework.

Прежние checkpoints сохранены ниже.

## Контрольная точка · 2026-11-25

**IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.** Текущее поручение владельца
«Продолжаем разработку группы G03. Завершаем за сегодня данную группу по максимуму».
В этом поручении утверждены рекомендованные NCP-27, NCP-28, NCP-29.
Начальное состояние этой сессии: `feat/g03-worker-execution`, worktree
`AI-RES-G02`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`,
незакоммиченный рабочий срез G03. `origin/main` проверен по `git ls-remote`
на тот же SHA. Соседний worktree G02 содержит собственный diff.

| Этап | Изменение | Остаётся до общей приёмки |
|---|---|---|
| S22 | ADR-257, ADR-262, ADR-264–270, ADR-273. Готовность Task, источник решения, первичный и повторный Gate для корневого PRIMARY | Штатные Policy и producer, источники лимитов и оставшихся фактов Gate |
| S23 | ADR-256, ADR-261, ADR-263, ADR-271–273. Подписанный вход rework, Plan v2, корневой PRIMARY и его защищённая подготовка и допуск | Штатные допуски, производное назначение и общий native сценарий |
| S24 | ADR-258. Native проверка точного события и ACK доставки | Штатная обработка сигнала внутри Plan v2, повторная проверка Policy и подготовка кандидата |
| S25 | ADR-256. Защищённый rework PRIMARY | Штатные назначение independent QA, Manager acceptance и производный dispatch |

Данные проверок в [S22](../increments/S22_readiness_gate_REPORT.md#подписанное-решение-manager-перед-gate),
[ADR-262](../increments/S22_readiness_gate_REPORT.md#потребление-подписанного-решения-в-первичном-gate),
[ADR-263](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#выбор-версии-plan-workflow-при-обработке-утверждения),
[ADR-264](../increments/S22_readiness_gate_REPORT.md#подготовка-задач-plan-v2),
[ADR-265](../increments/S22_readiness_gate_REPORT.md#возобновление-plan-v2-после-успешного-gate),
[ADR-266](../increments/S22_readiness_gate_REPORT.md#подготовка-бюджета-worker-в-ожидании-plan-v2),
[ADR-267](../increments/S22_readiness_gate_REPORT.md#факты-plan-и-предшественников-из-postgresql),
[ADR-268](../increments/S22_readiness_gate_REPORT.md#сверка-workerdefinition-и-context-в-первичном-gate),
[ADR-269](../increments/S22_readiness_gate_REPORT.md#проверка-grant-и-бюджетной-записи-в-первичном-gate),
[ADR-270](../increments/S22_readiness_gate_REPORT.md#повторная-оценка-заблокированного-primary),
[ADR-271](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подготовка-корневого-primary-из-решения-manager),
[ADR-272](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#переход-primary-к-подготовке-и-фиксация-лимита),
[ADR-273](../increments/S22_readiness_gate_REPORT.md#первый-gate-из-подтверждённого-preparing),
[S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторное-получение-фактов-gate-после-допуска-модели),
[S24](../increments/S24_manager_worker_coordination_REPORT.md#native-уведомление-и-подтверждение-доставки)
и [S25](../increments/S25_independent_qa_rework_REPORT.md#защищённый-primary-для-доработки).
Следующая интеграция остаётся внутри G03. Производящий путь обязан
проверять последнее применимое решение, а каждый запуск проходит собственный
Gate и финальную revalidation. Для реального модельного вызова требуются
подтверждённый профиль, классификация входа, egress и действующий бюджет.


### Проверки текущего продолжения

Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16.15. Native Go 1.27.4 и Temporal 1.29.7. База
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Отпечаток рабочего diff исходников, миграций, тестов и контрактов
`d45c74c43ffe25354756926d4db9bef956537dc24018213474197ba44496f9a6` (275 путей). SHA-256 вычислен по отсортированным
`path + NUL + SHA-256(bytes)` для tracked diff и untracked файлов вне
`docs/implementation/`.

| Проверка | Результат и граница |
|---|---|
| `make pre-push-fast` | exit 0. Ruff, mypy, 15 import contracts, 2140 tests, 3 warnings |
| `make contracts-check contracts-test` | exit 0. 54 passed, проверено структурное сохранение путей DOC-089 v1.0 под v1.1 |
| Целевые PostgreSQL + Temporal | 202 passed, 1 warning в срезе 0117 до ADR-259/260. Включены repositories, readiness/coordination, migrations, schema drift, grants и Temporal workflows |
| Отдельный прогон 0115–0117 | Миграционный каталог, изоляция и previous→head, 27 passed в каждом из двух разных целевых наборов. Проверка snapshot без режима перегенерации включена в 202 |
| QA после ADR-259 | `uv run --locked pytest -q tests/unit/test_worker_contracts.py tests/unit/test_worker_verification.py tests/integration/postgres/test_worker_verification.py tests/integration/postgres/test_worker_reviews.py tests/integration/postgres/test_worker_result_submission.py`, exit 0; 149 passed |
| Native | Новый образ собирается с проверенными Go lock-файлами. `G02_NATIVE_RUNTIME_IMAGE=ai-res/temporal-native:g03-repinned-check backend/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --native-runtime` exit 0, 5 smoke-проверок с отдельным PostgreSQL, mTLS и restart |
| Infra и security | `make infra-check infra-scan-secrets` exit 0, 0 находок. Infra pytest 245 passed, 148 skipped для общего dev-стека. `make backend-audit` exit 0, 0 известных уязвимостей. `make renovate-check` exit 0, 10 passed |
| Документы | Registry содержит 81 canonical paths, все на месте, все hashes manifest v1.16 совпадают. `check_prompts.py` сохраняет 26 прежних замечаний вне S22–S25. `git diff --check` exit 0 |

В процессе приёмки обновлены digest текущих тегов Go 1.27.4 и
Python 3.13.18 в четырёх рабочих Dockerfile. Фиксация версий
следует опубликованным OCI index digest. Отдельные профили Model PoC
не затрагивались. Сборка backend и native выполнялась под локальными тегами.

### Файлы и технический scope

- Backend. Private API и связка Manager в
  `platform_v2.py`, `serve_platform_v2.py`, `platform_control.py`,
  `manager_readiness_control.py`, `plan_worker_readiness_contract.py`,
  `platform_control_client.py`, `platform_credentials.py` и `plan_execution.py`.
  Вход PRIMARY и QA в `worker_input_start.py`, `worker_result_input_scope.py`,
  `readiness_dispatch.py`, `worker_reviews.py`, `worker_verification.py`
  и `worker_contracts/validation.py`.
- Native. `plan_coordination_notice.py`, `native_auth_control.py`,
  `platform_auth_control.py`, orchestration `client.py` и `contracts.py`,
  Go frontend `main.go`, `reconciliation_describe.go`, `main_test.go`.
- Схема. Миграции `0115_rework_primary_input`,
  `0116_plan_worker_readiness_decisions`, `0117_plan_coordination_notice`,
  пересмотренные `schema_snapshot.sql` и `grants_audit.sql`.
  Аддитивные миграции сохраняют ранее выданные назначения и историю.
- Контракты и traceability. DOC-006 v1.11, DOC-068 v1.12, DOC-089 v1.1,
  native auth-control v1.7, contract mirror и manifest v1.16.
  Проверены версия контракта, старые маршруты и соответствие DTO.
- Evidence. Целевые тесты `test_manager_readiness_control.py`,
  `test_repositories.py`, `test_worker_coordination.py`,
  `test_worker_reviews.py`, `test_worker_verification.py`,
  `test_worker_contracts.py`, миграционные и contract проверки.
  Обновлены status, handoff, ADL, known gaps, ECC, отчёты S22–S25,
  requirements/contract traceability и ссылки промптов на DOC-006 v1.11.

### Итог локальных проверок

- ADR-260 и производные входы. Целевые S22/S23 тесты
  `test_repositories.py` и `test_worker_qa_input.py` после разделения
  PRIMARY и QA/rework дали 6 passed, 58 deselected. Отдельная проверка
  `TestAssignedBudgetBindingUpgrade` на схеме до head дала 2 passed.
- `uv run --locked pytest -q tests/integration/temporal tests/architecture tests/contract tests/unit`
  дала 2163 passed, 3 warnings. Два интеграционных модуля private TLS
  (`test_candidate_control_tls.py`, `test_platform_control_tls.py`) дали 18 passed.
- Набор PostgreSQL разделён по целым тестовым файлам через inventory
  `uv run --locked pytest --collect-only -qq` на три набора по 516 случаев.
  Наборы дали 516 passed, затем 513 passed / 1 failed / 2 errors,
  затем 512 passed / 4 skipped. Две ошибки старой миграционной схемы
  устранены ограничением ADR-260 на корневой PRIMARY и перепроверены
  на итоговом исходнике (2 passed). Отдельный повтор deadline и legacy
  rework upgrade дал 2 passed. Пропущенные защищённые native fixtures
  требуют отдельной конфигурации. Полный зелёный backend-прогон не засчитан.
- Остальной полный backend-прогон остановлен после 64 passed и 12 setup
  errors в Bifrost fixtures. Docker SDK завершал сборку тестового образа
  ошибкой. Повтор через BuildKit с тем же ограниченным build context
  вручную остановлен после зависания на metadata закреплённых
  registry-входов. Рабочий backend-образ G03 через обычный Dockerfile
  собран. Поздние точечные прогоны выполнялись отдельно.
- `make infra-verify-digests` exit 0, 21 pins, 0 mismatches. Pinned
  Hadolint на backend/caddy/minio и Actionlint завершились с exit 0
  при пороге CI. SBOM и native-only Trivy для образа
  `ai-res/temporal-native:g03-repinned-check` выявили 139 связанных
  Go-пакетов и 0 устранимых HIGH/CRITICAL. Использован локальный экземпляр
  штатного скрипта с точным тегом проверяемого образа.

Целевые команды и полные журналы находятся в `/tmp/aires-g03-accept.Kr6OSi`.
Группа остаётся IN_PROGRESS. Общий dev Compose жёстко использует проект
`ai-res`, где находится отдельный работающий relay и существующие volumes.
Проверки выполнялись через выделенные Testcontainers и изолированный
native Compose. Полный pre-pr, Linux CI и доставка остаются в общей фазе
после закрытия условий из [KNOWN_GAPS](../KNOWN_GAPS.md#g03--обязательные-условия-перед-активацией).

Ниже сохранены предыдущие контрольные точки.

**IN_PROGRESS · 2026-11-24.** Основание — поручение владельца «Реализуй группу G03 по утверждённому плану» и команда продолжения, [карта групп](../DEVELOPMENT_GROUPS.md) и ADR-124/127. Рабочая ветка `feat/g03-worker-execution` в worktree `AI-RES-G02`. База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` сверена через `git ls-remote origin refs/heads/main`. Продолжение выполнено поверх существующего рабочего diff G03.

Владелец 2026-11-25 утвердил рекомендации по NCP-23/24/25 с учётом
DOC-001. ADR-234 и ADR-235 подтверждают два локальных среза через
PostgreSQL (86 профильных, 5 миграционных). Первым продолжается подключение точного Plan v2 и штатного
первого `READ_INPUT`. NCP-24 утверждён для следующей реализации
защищённых операций Manager. Сводка команд и review в [отчёте S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).

ADR-236/237 подключают чтение готового dispatch внутри Plan v2 и
защищённое чтение сохранённого обычного Envelope. S24 проверяет
проекцию точной ожидающей заявки в доверенном Backend. Перед
активацией остаются recovery после записи READY, фактическая выдача
готового назначения, первый DOC-088 вход и private actions Manager.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#plan-v2-в-native-temporal-и-повтор-входа).

ADR-238 добавляет подписанные команды чтения и записи решения Manager.
Тесты охватывают отказ при изменении ACL/assignment и идемпотентный
ответ по точному кандидату. Штатные Policy, доставка, подготовка
кандидата и запуск производного Worker остаются в работе.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#подписанные-команды-manager).
Регрессии общего Backend-прогона по атомарному старту и схеме
исправлены, целевые серии PostgreSQL прошли.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#общая-проверка-исторического-старта-qa).
Владелец утвердил штатное пробуждение и перепроверку Plan v2 по
[NCP-26](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-26--пробуждение-и-повторное-чтение-dispatch-в-plan-v2).

ADR-239 реализует NCP-26. Native authorizer, PostgreSQL и
Plan v2 подтверждают восстановление после отзыва допуска и
повторное чтение. Штатный sender использует явные проектные
scopes и устойчивый к повтору идентификатор. Дальше требуются
штатный producer и вход Worker, доставка координации и полная
композиция независимого QA/rework.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#восстановление-plan-v2-после-отказа-schedule).

ADR-240 сохраняет первичный Gate и готовое назначение в одной
транзакции. Локально прошли PostgreSQL (54), быстрый слой (2136),
контракты (53) и независимое повторное review. Штатный producer
ожидает источник решения Manager и живых фактов Gate. Граница
передачи решения вынесена в предложенный NCP-27.
[Отчёт S22](../increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

## Порядок и приёмка

ADR-255 сверяет версии запрошенных данных в обоих Context до
одобрения. Штатные подбор кандидата, Policy и native доставка открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#сверка-версий-данных-кандидата-перед-одобрением).

ADR-254 отклоняет неподготовленного кандидата до записи
решения Manager. Штатный producer кандидата, Policy и native доставка открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#проверка-кандидата-до-записи-решения-manager).

ADR-253 проверяет DOC-090 в клиенте Manager Runtime. Связанная
ASGI/PostgreSQL цепочка покрыта, native доставка и штатная Policy открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#проверка-проекции-doc-090-в-manager-runtime).

ADR-252 связывает сохранённое событие заявки с активным Plan v2.
Native доставка зависит от NCP-29. Policy и кандидат остаются открытыми.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#маршрут-уведомления-о-заявке-к-активному-plan-v2).

ADR-251 проверяет целостность сохранённой заявки DOC-090 до
Policy. Штатные адаптер Policy и маршрутизация заявки открыты.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#проверка-целостности-заявки-перед-policy).

ADR-250 устраняет инверсию блокировок подписанной команды координации.
Штатные Policy, доставка заявки и подготовка кандидата ещё нужны.
[Отчёт S24](../increments/S24_manager_worker_coordination_REPORT.md#порядок-блокировок-команды-координации-manager).

ADR-249 записывает отдельную начальную оценку Gate для нового rework
Run. Формирование авторизованного кандидата, штатные факты и запуск
остаются открытыми. Для защищённого входа предложен NCP-28.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#отдельная-начальная-оценка-gate-для-доработки).

ADR-248 создаёт новый rework Run из точного сохранённого решения и
авторизованного кандидата. Штатное формирование кандидата и запуск
через отдельный Gate остаются открытыми.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#создание-производного-run-по-решению-о-доработке).

ADR-247 атомарно применяет STANDARD-решение о rework в доверенном
Backend. Штатный вход из Manager Runtime, создание назначения и native
планирование производного Run остаются открытыми.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#атомарное-применение-standard-решения-manager).

ADR-246 записывает finding по подписанному результату QA в точный
Review через защищённый Backend. Штатное назначение QA, Manager
acceptance, автоматизация rework и общий native сценарий открыты.
Подключение к ASGI lifespan `delivery-control` проверено на PostgreSQL.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#проверка-запуска-обработчика-qa-через-delivery-control).

ADR-245 подключает первый подписанный вход independent QA из
точного Review. ADR-246 продолжает этот путь обработкой результата.
Для штатного цикла нужны producer назначения, факты Gate и rework.
[Отчёт S25](../increments/S25_independent_qa_rework_REPORT.md#первый-подписанный-вход-независимого-qa).

ADR-244 подключает первый подписанный DOC-088 вход PRIMARY к
доменному подтверждению при явной конфигурации фактов Gate и
модели. Штатный producer зависит от NCP-27. Общий native сценарий
и приёмка G03 сохраняются.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первый-подписанный-read_input-для-primary).

ADR-243 связывает точный запрос PRIMARY с обоими бюджетами и
финальным допуском перед транспортом. Штатное подключение первого
входа и producer фактов Gate остаются открыты.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#два-бюджета-для-точного-запроса-primary).

ADR-242 и 0113 проводят подписанный повтор PRIMARY через DOC-088 с
проверкой профиля модели и текущей Activity. Первый вход, авторитетные
факты Gate и бюджетное подключение PRIMARY остаются открыты.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подписанный-повтор-первичного-read_input).

ADR-241 собирает первичный конверт из утверждённой PlanItem,
сохранённого OUTPUT check и sealed Context в транзакции старта.
Штатный первый DOC-088 вызов пока требует интеграции с backend
admission и авторитетными источниками Gate.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#первичный-конверт-из-утверждённого-planitem).

| Этап | Зависимости | Состояние |
|---|---|---|
| S22 · Readiness Gate | S14, S17, S18, S19, S21 VERIFIED/DONE | VERIFIED / DONE. Назначенная оценка Manager, текущие факты Plan v2, финальная revalidation и замена истёкшего lease проверены. [Отчёт](../increments/S22_readiness_gate_REPORT.md) |
| S23 · WorkerRun и LangGraph | S15 VERIFIED/DONE, далее интеграция Gate S22 | VERIFIED / DONE. Подписанный вход, неизменяемый Result, synthetic Gateway и точное terminal восстановление проверены в защищённой композиции. Реальный профиль требует OD-21. [Отчёт](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md) |
| S24 · Координация | S23 | VERIFIED / DONE. Native HANDOFF и CONSULTATION проверены с отдельными назначениями и Policy. PostgreSQL подтвердил материализацию делегированной Task из одобренного PlanItem. Целевое включение CONSULTATION следует NCP-35. [Отчёт](../increments/S24_manager_worker_coordination_REPORT.md) |
| S25 · Независимый QA | S24 | VERIFIED / DONE. Независимый QA, новый Gate доработки и восстановление PRIMARY проверены на PostgreSQL и Temporal. [Отчёт](../increments/S25_independent_qa_rework_REPORT.md) |

Владелец 2026-11-24 утвердил новые события с сохранением legacy (NCP-20),
nullable outcome/time только для `EVALUATOR_ERROR` с проверкой совместимости,
обязательную оценку Manager для всех классов MVP (OD-22), узкий Worker
Platform scope (NCP-21) и перевод DOC-007 v1.1 в BASELINED с серверной
привязкой результата (NCP-04). NCP-22 утверждён в варианте A
с отдельной Backend-ролью Worker Platform API. DOC-068 v1.8 и manifest
v1.11 фиксируют решение.

## Владение средой и проверки

Локальная среда Darwin arm64, Python 3.13.5, uv 0.11.31 и Docker Desktop
29.2.0. PostgreSQL использовался только в отдельно выделенных Testcontainers.
Миграции 0056–0058 расширяют `execution`, outbox-проверку, first-start lease
и output binding. История публичных контрактов v1.3 и v1.6 сохранена.
Рабочий срез и отчёты остаются
в одной ветке группы. На текущем срезе `make infra-check` и
`make infra-scan-secrets` завершились с exit 0. `PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" make infra-test`
с OpenSSL 3.6.3 дал 245 passed и 148 skipped за 14.53 с.
Пропуски требуют поднятого dev-стека. Системный LibreSSL 3.3.6
не поддержал Ed25519 в используемой команде, поэтому OpenSSL 3
выбран только для процесса тестирования.
Изолированный Compose с PostgreSQL и native Temporal на 0111
завершился с exit 0, 1 passed за 32.85 с. Использованы локальный образ
`ai-res/temporal-auth-poc-postgres:g03-plan-dispatch-20261125` и
`infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network`.
Нативный сценарий подтверждает прежний защищённый dispatch с новой
миграцией. DOC-090 подтверждён отдельным подписанным PostgreSQL-тестом.

На текущем срезе применяются G1–G8 и отчёт G9 с локальными доказательствами.
Быстрые проверки, контракты, 232 профильных PostgreSQL и 14 Temporal tests
прошли на исходном срезе. Продолжение после 0061 подтверждено отдельным
PostgreSQL-прогоном (124), быстрым слоем (2049) и контрактами (51).
[Точные команды, состав и digest](../increments/S22_readiness_gate_REPORT.md#продолжение--adr-189).
Полный `make pre-pr`, Linux CI точного SHA и общее review относятся к
итоговому diff S22–S25. Реальные модельные вызовы и включение рабочего
профиля требуют отдельного подтверждённого допуска и бюджета.

Срез ADR-208 прошёл быстрый слой (2099), профильный PostgreSQL
(121), обновление с 0082 и с пустой БД (2), сетевой native Compose с
приватным Result и checkpoint API (1), контракты (53) и проверку секретов
(0 находок).

Срез ADR-222 прошёл профильный PostgreSQL (114), целевой QA на итоговом
коде (2), быстрый слой (2120), контракты (53) и проверку секретов
(0 находок). [Точные команды и ограничения](../increments/S25_independent_qa_rework_REPORT.md#повторная-выдача-сохранённого-входа-qa).
Срез ADR-224 прошёл целевые model/Worker unit-тесты (125), быстрый слой
(2132), контракты (53) и проверку секретов (0 находок).
[Проверки ADR-224](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#точный-профиль-модели-worker).
[Среда и команды](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#допуск-входных-ссылок-и-транзакционная-запись-результата).

ADR-209 покрыл расхождение вердиктов при одинаковом `READY` и отсутствие
исторического снимка перед стартом Plan v2.
[Проверки S22](../increments/S22_readiness_gate_REPORT.md#точная-сверка-оценки-ready).

ADR-210 добавил отдельный приём обычного WorkerNotice по утверждённому
DOC-088. ADR-212 добавил приём вложенной заявки с явными лимитами.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#защищённая-запись-workernotice).

ADR-213 добавил аудит и упорядоченные события решений Manager и Policy.
[Проверки S24](../increments/S24_manager_worker_coordination_REPORT.md#события-решений-manager-и-policy).

ADR-214 связал успешное завершение дочернего Run с потоком заявки
и отдельным аудитом.
[Проверки S24](../increments/S24_manager_worker_coordination_REPORT.md#событие-успешного-завершения-координации).

ADR-215 связал этот факт с общим лимитом незакрытых заявок Backend
и подписанного DOC-088.
[Проверки S24](../increments/S24_manager_worker_coordination_REPORT.md#общий-лимит-незакрытых-заявок).

ADR-218 добавил отдельный `STANDARD` Manager Review с проверкой текущих
ресурсов и более новых оценок в момент решения о доработке.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#доработка-в-режиме-standard).

ADR-219 добавил четыре исхода независимой проверки в LangGraph и
проверил передачу результата в Backend и PostgreSQL.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#результат-независимого-qa-из-langgraph).

ADR-220 привязал первый защищённый QA-старт и повтор Plan v2 к Review,
сохранённому в неизменяемом снимке допуска.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#привязка-защищённого-допуска-qa-к-review).

ADR-221 связал первый старт QA со сборкой blind-first envelope по
утверждённым критериям PlanItem и точным ссылкам Context.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#сборка-blind-first-входа-qa).

ADR-222 сохраняет этот envelope и выдаёт его по свежему подписанному
запросу повтора после commit. Сервис сверяет действующие полномочия
и возвращает ID уже сохранённого результата QA, если он существует.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#повторная-выдача-сохранённого-входа-qa).

ADR-223 подключает приватный DOC-088 HTTP-повтор в listener при явном
настроенном источнике допуска к параметрам модели. Открыты штатный
первый вход и подтверждение `RUNNING` точной Activity.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#приватный-http-повтор-входа-qa).

ADR-224 ограничивает модельные вызовы Worker точным профилем и проверяет
его перед отправкой. NCP-25 утверждён и реализован в атомарной команде ADR-234.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#точный-профиль-модели-worker).

ADR-225 и 0099 закрывают подготовленный observed-вызов с аудитом и
сохраняют отдельную сверку после выдачи одноразового права на отправку.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#закрытие-допуска-модели-до-отправки).

ADR-226 и 0100 проверяют точный запрос и текущий допуск QA при резерве
бюджетов Run и продукта. ADR-228 добавляет повторную проверку Policy,
попытки и открытых резервов после observed claim перед транспортом.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторная-проверка-перед-транспортом).
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-бюджета-точной-попытки-qa).

ADR-227 проверяет gateway и оба бюджета на PostgreSQL с тестовым транспортом.
[Отчёт S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#резерв-gateway-по-фактическому-запросу).

ADR-229 и 0102 разрешают выбор настроенного профиля QA только при
совпадении с живым грантом и финальной проверке Model Registry.
[Проверки S25](../increments/S25_independent_qa_rework_REPORT.md#выбор-модели-для-выдачи-входа-qa).

ADR-230 связывает сообщения Worker и допуск Backend с единой проекцией
сохранённого QA-конверта.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#привязка-запроса-модели-к-сохранённому-конверту-qa).

ADR-231 сохраняет доказательство привязки резерва к текущей Activity
и фактическому запросу и проверяет его до транспорта.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сохранённая-привязка-резерва-модели).

ADR-232 повторно проверяет активный observed claim, блокировку и
поколение модели вместе с допуском Worker и бюджетом перед транспортом.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#сверка-observed-claim-перед-отправкой).

ADR-233 закрывает подготовленную заявку observed при отмене во время
claim и сохраняет уже записанный claim для сверки.
[Проверки S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md#отмена-во-время-observed-claim).

## Продолжение автономной реализации

По утверждённому [NCP-22](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-22--полномочия-защищённого-worker-dispatch-и-platform-api)
подключить проверки первого и повторного входа по ADR-196–199 к
версионированному DOC-088 и узкой команде старта Worker Backend-роли.
Команда требует авторитетных текущих данных Policy и Gate.
Проверка записанного grant и его сроков при выдаче lease и первом старте
реализована в ADR-200. Следующая интеграция использует точное решение
Policy и остальные актуальные факты Gate. ADR-201 подключает вызов Policy
к первому и повторному входу и сверяет версию и факты под блокировками.
ADR-202 добавляет проверку ACL точных версий Worker Context и связывает
первый допуск с засвидетельствованными ресурсами и бюджетом. ADR-203
проводит четыре checkpoint-команды через подписанный DOC-088 и отдельную
роль PostgreSQL, включая повтор Activity. ADR-204 добавляет
долговременный учёт продукта и Run. Независимые механизмы S24 и S25
выполнялись параллельно без включения producer.

Следующая обязательная композиция — штатный Plan v2 → финальный Gate →
атомарный первый старт и DOC-088 `READ_INPUT` под Worker Backend-ролью →
coordination и QA через Temporal. Фактическое включение управляемого
профиля требует ранее предусмотренного human/MFA approval, подтверждения
точной конфигурации, состава входа и egress. Полная локальная приёмка,
Linux CI и доставка выполняются по общему diff. Для передачи готового
назначения в штатный Plan v2 утверждён
[NCP-23](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-23--передача-готового-worker-dispatch-в-plan-v2).
**IMPLEMENTATION NOT VERIFIED**.
