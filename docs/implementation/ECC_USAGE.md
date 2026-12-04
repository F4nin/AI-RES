# ECC_USAGE — использование Everything Claude Code

## G03 / PR #42 · Обработка независимого QA · 2026-12-04

Исполнитель применил `python-testing` и `verification-loop` к
воспроизведению зависшего HANDOFF, PostgreSQL-регрессии и проверкам CI.
Независимый `handoff_review` локализовал гонку обработчиков и выполнил
code/Python review. `final_code_review` сверил итоговые шесть файлов.
Отдельный `qa_security_review` проверил причинную связь, RLS, блокировки,
повтор обработки и безопасность диагностики. Review прошли без
блокирующих замечаний. Runtime выполнялся
исполнителем. [Доказательства](groups/G03_WORK.md#гонка-обработчиков-независимого-qa--2026-12-04).

## G03 · Системные пакеты образов · 2026-12-03

Независимый read-only security reviewer проверил ограниченность обновления
Debian и Alpine, наличие точных пинов для amd64/arm64 и сохранение
непривилегированного запуска, file capabilities и Compose hardening.
Блокирующих замечаний нет. Отдельно выполнены 18 runtime-проверок и
SBOM/Trivy четырёх собранных образов. [Проверки](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · Ускорение Linux CI · 2026-12-03

Независимый read-only review проверил перенос CI-разделения в G03,
обязательные native сценарии и агрегирующий gate. Полнота Core/Bifrost
и локального PostgreSQL-разделения проверена по множествам node ID.
[Проверки](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · Защищённый Worker и восстановление координации

ECC planner и architect проверили границы NCP-38 и native восстановления.
TDD применён к сохранённому DENY и гонке с действительным подписанным
Result. Независимые security и database reviews закрыли замечания по
native окну, синтетическому транспорту, повторной выдаче и смешанным
версиям SQL. Coordination review проверило привязку точного PlanItem,
разделение Gate и Policy, аудит `operation.resumed` и replay таймера.
[Проверки и ограничения](reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## G03 · Восстановление Worker Activity и PRIMARY

Независимое read-only security review покрыло подписанный Backend маршрут,
грань текущих полномочий и смешанные версии Manager/Backend. Проверка привела
к явному включению режима DOC-091 v1.5 и тесту восстановленного
`REQUIRE_REWORK` с активной Operation. Профильное Go/Temporal review
сопоставило историю, retry и тайм-аут с закреплённым сервером. Native
Security review проверило mTLS, подпись, разделение обычного Describe и
повторную авторизацию после чтения. Исправления используют объявленное
protobuf поле и проверяют точную нативную попытку. Применены локальные
ECC `systematic-debugging` и `verification-loop`.
[Ревью и команды](reviews/G03_2026_12_03_WORKER_RECOVERY.md).

## G03 · Независимое ревью завершения резерва HANDOFF

Code review и security/database review в Codex независимо проверили
повторный допуск, транзакционные блокировки, causal event и tenant-границу
свёрток Task и Operation. `systematic-debugging`, `verification-loop` и
`verification-before-completion` использованы как локальные чек-листы
воспроизведения, проверок и отчёта. Serena и Context7 в сессии отсутствуют.
Пути найдены через `rg`, транзакционное поведение проверено на PostgreSQL.
[Результаты](reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## G03 · Итоговое ревью и регрессии 2026-12-03

Три независимых агента Codex применили ECC code/Python, профильное code/Go
и security/database review. Blind-first чтение кода, SQL, canonical и
тестов выявило блокеры. Повторное read-only review точечных исправлений
прошло. `verification-loop`, `systematic-debugging` и
`verification-before-completion` применены как прочитанные локальные
чек-листы для воспроизведения, diff, запуска проверок и отчёта по exit code.
Serena и Context7 не предоставлены в этой сессии. Навигация выполнена
через `rg` и прямое чтение, поведение проверено существующими PostgreSQL
и native Temporal сценариями. Команды и охват в [отчёте](reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

## G03 · Общая приёмка

Независимый ECC code review проверил подключение native сценария к
Linux CI, обе точные таблицы 0141 и разрешённые параметры dev Compose.
Security review проверил изоляцию и привязку доверенного Caddy `/32`,
а также локализовал исторический тайм-аут HANDOFF до вызова модели.
Code review отдельно проверил исправления heartbeat и async handle
в двух Temporal-фикстурах. После исправлений повторены целевые проверки.
[Срез приёмки](reviews/G03_2026_12_01_ACCEPTANCE.md)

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

Профильные ECC code review и security review выполнены независимыми агентами. [Отчёт](reviews/G03_2026_12_01_DELEGATED_PLAN_ITEM.md)


## G03 · NCP-35 · остановка и перезапуск History

Независимые code review и security review проверили жизненный цикл
процесса, закрытый отказ и ограничения временного bind mount.
Исправлена проверка простоя через независимое подтверждение `Wait`.
Повторное ревью проверило изоляцию и дедлайн.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_RESTART.md)

## G03 · NCP-35 · смена маршрута Temporal Frontend

Два независимых read-only reviewer проверили сигнальные файлы,
mTLS и точность проверки смены маршрута. Закрыты замечания по порядку
выгрузки target, точному сохранённому владельцу, свежему окну после
возврата и моменту возобновления heartbeat. Serena и Context7
недоступны, использованы `rg` и исходники закреплённого Temporal.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_ROUTE.md)

## G03 · NCP-35 · RangeID в PostgreSQL

Независимые code review и security review проверили SQL-свидетельство,
смену владельца и контекст вызова. Исправлено влияние временной ошибки
чтения на повторный захват шарда. Повторное ревью проверило контекст
отмены и штатный путь. Serena и Context7 недоступны, навигация выполнена
через `rg` и закреплённый исходник Temporal.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_PERSISTED_RANGE.md)

## G03 · NCP-35 · предел окна Backend

Независимые code review и security review проверили истечение,
форму отказа, выделенную роль и освобождение транзакционных блокировок.
Добавлены доказательство отмены внутри ACL и тест медленного observer.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_WINDOW_LIMIT.md)

## G03 · NCP-35 · перенос History lease второму процессу

Два независимых read-only reviewer проверили жизненный цикл
дочернего процесса, изоляцию закрытого тестового допуска, PostgreSQL
ownership и отрицательное/положительное наблюдения. Serena и
Context7 недоступны. Навигация выполнена через `rg`, семантика владения
сверена с исходниками закреплённого Temporal.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_PEER.md)

## G03 · NCP-35 · повторное получение History shard

Два независимых read-only reviewer проверили Go-фикстуру,
admin RPC в тестовом бинарнике, привязку к реальному RangeID и состав
контрольных наблюдений. Serena и Context7 недоступны в этой сессии.
Семантика CloseShard и GetShard сверена по закреплённому исходнику
Temporal. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_SHARD_RANGE.md)

## G03 · NCP-35 · уведомление часов

Независимые read-only code review и security review проверили
lifecycle таймера, часы Temporal, гонки и границы доказательства.
После первого прогона испытание истечения ждёт события ядра через
ограниченный `poll`. Непрерывность при произвольных изменениях времени
остаётся условием активации. Навигация выполнена через `rg` и исходники
закреплённого Temporal. Serena и Context7 недоступны в этой сессии.
Семантика timerfd сверена с Linux man-pages и исходниками ядра.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_CLOCK_WATCH.md)

## G03 · NCP-35 · одноразовый допуск открытия

Два независимых read-only reviewer применили code-reviewer и
security-reviewer к допуску auth-control и закреплённому вызову History.
Security review выявил повтор в серверном Frontend. Общий guard
закрыл его перед отправкой, оба reviewer перепроверили исправление.
Локальный verification-loop использовал сборку Go, проверки Backend,
PostgreSQL, native-фикстуру, скан секретов и проверку diff по инструментам
репозитория. Тест полноты проверяет guard на уровне клиента. Реальный
failover и общий G7 этапа остаются открытыми.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_OPEN_ADMISSION.md)

## G03 · NCP-35 · окно History

Независимые read-only code review и security review проверили
сроки, повторы, владение shard, ограничение памяти и тестовый допуск.
Открытые условия для штатной эксплуатации сохранены в отчёте.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_WINDOW.md)

## G03 · NCP-35 · подписанный транспорт

Независимые read-only code review и security review проверили
двойную авторизацию, привязку запроса, формат ответа, проверку
срока и отсутствие перехода на обычный Describe.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_FRONTEND_TRANSPORT.md)

## G03 · NCP-35 · чтение квитанции Backend

Независимые read-only code review и security review проверили
точную привязку receipt, scope SECURITY DEFINER, совместимость
и отсутствие новых данных у ACL/Worker. Замечания по фикстуре
истечения и изоляции временного значения закрыты.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

## G03 · NCP-35 · маршрутизация History

Независимые read-only code review и security review проверили
внутренний транспорт, точный shard, отсутствие метаданных,
сохранение Describe и блокировку маршрута в обычной сборке.
По code review усилена каноничность protobuf-кадра.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_HISTORY_ROUTING.md)

## G03 · NCP-35 · квитанция native start

Независимые read-only code review и security review проверили
принятый History start, передачу до подписанной регистрации,
совместимость, DB grants и сохранение доказательства при downgrade.
Замечания по контракту и конкурентному downgrade исправлены.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

## G03 · NCP-35 · native reader

Независимые read-only code review и security review проверили
чтение в lease, идентичность старта, владение shard и сроки.
По результатам уточнены проверка владельца и окно для позднего
heartbeat. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_NATIVE_READER.md)

## G03 · NCP-35 · финальная проверка Activity

Независимые read-only code review и security review проверили
условия однозначной активности попытки в момент локальной
авторизации, границы транзакций и отказы без проекции. Code review
уточнило тест истечения срока во втором вызове и изоляцию подмены
часов. [Ревью и evidence](reviews/G03_2026_12_01_NCP35_FINAL_OBSERVATION.md)

## G03 · свёртка Task и Operation после HANDOFF

Независимые read-only code review и security review проверили
отказы по causation и истории, scope SQL, порядок блокировок и
изоляцию фикстуры. По замечанию code review входящая связь
проверяется отдельно от условия второго стартовавшего Run.
[Ревью и evidence](reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

## G03 · HANDOFF QA lineage

Независимые read-only code и security review проверили scope
HANDOFF, единственность кандидата, отказ цепочки и изоляцию фикстуры.
Закреплённые исходники Temporal использованы для уточнения
границы NCP-35. [Ревью и evidence](reviews/G03_2026_12_01_HANDOFF_QA_LINEAGE.md)

## G03 · NCP-35 · локальный допуск CONSULTATION

Отдельное read-only security review проверило соответствие
native-фактов точной выданной попытке и выявило оставшуюся гонку
закрытия Activity. Code review проверило локальные границы
транзакций, ACL, отзыв grant и диагностический ответ.
[Ревью и evidence](reviews/G03_2026_12_01_NCP35_LIVENESS.md)

## G03 · G-161 · ADR-333

Read-only security и code review проверили серверный источник требования QA,
точную привязку назначения, контрактную совместимость, idempotent replay
и отказ использования незавершённых findings. Исправления повторно сверены
с целевыми PostgreSQL и native проверками.
[Ревью и команды](reviews/G03_2026_12_01_G161_REVIEWS.md)

## G03 · G-160 · ADR-332

Отдельный read-only security reviewer проверил предлагаемое изменение
перед реализацией и повторно прошёл границы SQL, Policy и аудита после неё.
Отдельный code reviewer проверил реализацию и повторно подтвердил исправление
порядка записи и обновления provision. Superpowers `systematic-debugging`
применён к несовпадению SQL в миграции и тестовому интервалу опроса.
`verification-before-completion` применён при сверке результатов тестов.
Serena и Context7 недоступны в текущей Codex-сессии. Использованы `rg`,
локальный исходный код LangGraph 1.2.22 и lock-файл.
[Ревью и evidence](reviews/G03_2026_12_01_G160_REVIEWS.md).

## G03 · ADR-330 · проекция результата HANDOFF для Manager

Общее и профильное security review выполнены read-only по коду.
Добавлена проверка чужого Workflow Run, а повторный вызов Policy
проверен явно. Первый прогон выявил неверное ожидание кода ошибки,
исправленное по контракту fail-closed. Serena и Context7 в Codex
отключены, применены rg и чтение исходного кода.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-330--проекция-результата-handoff-для-manager).

## G03 · ADR-329 · WorkerReasoning преемника HANDOFF

Два read-only review проверили Runtime и границы attempt/checkpoint.
Добавлен точный отказ чтения checkpoint чужой попыткой. Основной
исполнитель проверил локальную композицию native Temporal и
PostgreSQL. Навигация выполнена через rg и чтение кода, Serena и
Context7 в Codex отключены.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-329--запуск-langgraph-преемника-handoff).

## G03 · ADR-328 · результат преемника HANDOFF

Основной исполнитель переиспользовал DOC-088, отдельную роль
Backend и проверку replay. Два независимых read-only review оценили
границы токена и доказательство результата в истории. Уточнены
ассерты точного HTTP 404 и двух полей квитанции.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-328--результат-преемника-handoff).

## G03 · ADR-327 · первый вход HANDOFF через Worker HTTPS

Два независимых read-only review проверили привязку попытки и
достоверность сквозного сценария. Исправлены проверка точного
отказа, гонка повторного wake, передача исключения из Activity и
очистка бюджетного резерва при сбое. Основной исполнитель
перепроверил результат на native Compose и прогнал быстрые gates.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-327--первый-вход-handoff-через-worker-https).

## G03 · ADR-326 · защищённый сквозной HANDOFF

Основной исполнитель применил изоляцию Compose, проверку pinned
SDK, Temporal replay и диагностику native command shape. Два
независимых read-only review оценили сценарий и коррекцию marker.
При повторной подаче wake проверена идемпотентность Backend.
Workflow-дедупликация покрыта отдельными Temporal сценариями.
Serena и Context7 выключены в Codex. Использовано чтение файлов
и установленного SDK.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-326--защищённый-сквозной-handoff).

## G03 · ADR-325 · восстановление Plan после сбоя преемника

Два независимых read-only review проверили Python/Temporal replay,
очередь wake, порядок отмены и native допуск. Проверено поведение
pinned SDK при совместной активации сигнала и ответа Activity.
Добавлены регрессии остановки во время чтения и ответа PENDING.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-325--восстановление-после-сбоя-преемника-handoff).

## G03 · ADR-324 · Policy и модельный бюджет HANDOFF

Применены сценарии с реальными Backend и PostgreSQL ролями и
тестовой модельной Policy. Два независимых read-only review
проверили блокировки, tenant scope, срок резерва и привязку hold
к попытке. Уточнена проверка текущего срока заявки после LOW
по изменению max_request_age.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-324--policy-и-бюджет-преемника-handoff).

## G03 · ADR-323 · ожидание координации

Два независимых read-only review проверили Python/Temporal replay и
ограничения native команд. Основной исполнитель проверил код SDK,
разбор history и точные положительные и отрицательные команды Go.
После review добавлен приоритет HANDOFF на совместной активации
с окончанием таймера и модульный тест этого случая.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-323--handoff-во-время-таймера-координации).

## G03 · ADR-322 · NCP-34

Основной исполнитель применил проверки Temporal replay, fail-closed
обработки и точной привязки попытки. Два независимых read-only review
проверили Workflow recovery и native границу полномочий. Зафиксированы
оставшаяся задержка координационного таймера и порядок обновления
компонентов.
[Ревью](reviews/G03_2026_11_29_REVIEWS.md#adr-322--восстановление-чтения-назначения-handoff).

## G03 · ADR-321 · NCP-34

- Два независимых read-only review проверили SQL lease, namespace,
  proof истории и поздние исходы. После замечаний маршрут вычисляется
  в БД при вставке, подтверждённый повтор использует ту же запись,
  поздний proof возвращает строку из карантина один раз.
  [Ревью](reviews/G03_2026_11_29_REVIEWS.md) · [Отчёт](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · ADR-320 · NCP-34

- Независимые read-only роли проверили PostgreSQL ACL, signed API
  и native Temporal proof по истории. MEDIUM по гонке закрыт сужением
  поздней команды до того же открытого scheduled event. Повторное
  security review подтвердило ACL и ограничение heartbeat.
  [Ревью](reviews/G03_2026_11_29_REVIEWS.md) · [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · ADR-319 · NCP-34

- Две профильные роли ECC применены как независимые read-only задания.
  Ревью Backend проверило связку событий, tenant RLS и точный маршрут.
  Security/runtime review проверило replay, подтверждение Activity
  и допустимость heartbeat после отзыва grant. Замечание вынесено
  в условия включения native.
- Локальные сценарии PostgreSQL и Temporal проверяют отрицательные
  селекторы, повтор команды и отдельно целевую Activity.
  [Ревью](reviews/G03_2026_11_29_REVIEWS.md) · [Отчёт](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · ADR-318 · NCP-34

- Две профильные роли ECC применены через отдельные read-only задания.
  Ревью Workflow проверило native ограничения команд, replay и обработку
  wake. Ревью security проверило SQL ACL, точную привязку native receipt
  и смешанные версии. Результаты и открытое замечание описаны в журнале.
- Инженерная проверка объединила Temporal replay, тест нативной
  авторизации на Go, PostgreSQL и подписанный Backend HTTP.
  [Ревью](reviews/G03_2026_11_29_REVIEWS.md) · [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md).

## G03 · ADR-317 · NCP-34

- Code и Runtime/DB reviewers проверили scope, подписанное тело,
  transactional routing, исходный и дочерний Run, отсутствие fallback,
  сохранение прав и прежние вызовы. Ревью выполнено чтением.
- Улучшена регрессия следующего legacy запроса после неверного селектора.
  PostgreSQL и ASGI проверяют подмену ссылки, подпись и разные роли.
  [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#точное-чтение-преемника-по-wake).

## G03 · ADR-316 · NCP-34

- Независимые code и Runtime/DB reviewers проверили opt-in, полномочия,
  старые ветки и точное wake. LOW по гонке отзыва grant устранён
  блокировкой преемника и его grant до commit.
- PostgreSQL проверяет создание binding и dispatch сканером, повтор,
  штатный адресный read и отказ wake для чужого Workflow.
  [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#публикация-назначения-преемника-handoff).

## G03 · ADR-315 · NCP-34

- Независимые code и Runtime/DB reviewers проверили разрешение
  квитанции, повторное связывание Gate, перенос и отложенный триггер.
  MEDIUM по целостности конверта отмены устранён в SQL.
- PostgreSQL-тест использует реальные Backend роли, первую и вторую
  SQL-регистрации и подписанный Backend. Сбой audit и отдельная порча
  конверта проверяют rollback. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#защищённый-первый-вход-handoff).

## G03 · ADR-314 · NCP-34

- Независимые code и Runtime/DB reviewers проверили сохранённое
  причинное доказательство, tenant/assignment/attempt, собственные
  сроки, legacy-пути и закрытый native первый допуск. MEDIUM по
  зависимости от последующего статуса источника устранён.
- Проверка PostgreSQL проходит под выделенной Worker Platform ролью.
  Подготовленная квитанция имитирует native первый вход. Review
  выполнено чтением. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#полномочия-преемника-после-передачи-handoff).

## G03 · ADR-313 · NCP-34

- Code и Runtime reviewers независимо проверили транзакцию, привязки,
  аудит и отрицательные сценарии. LOW по вызову с ранее сохранённым
  событием закрыт после переноса создания события внутрь команды.
- PostgreSQL fixture проверяет отрицательный native вход и отдельно
  транзакцию Backend с имитацией admission. Review выполнялось
  чтением. [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарная-передача-при-первом-старте-handoff).

## G03 · ADR-312 · NCP-34

- Независимые code и Runtime reviewers проверили транзакции Policy,
  SQL-триггер, совместимость и первые старты чтением. Оба нашли
  возможность записи при отозванном ранее допустимом readiness.
  Добавлены повторная проверка назначения, блокировка строки и регрессия.
  Повторные ревью подтвердили исправление.
- TDD применён через регрессию PostgreSQL. До реализации оба сценария
  отказали при записи точной привязки. Миграционный guard проверяет
  конкретные замены constraints, drift и сохранение RLS.
  [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#допуск-policy-для-точного-резерва-handoff).

## G03 · ADR-311 · NCP-34

ECC TDD применён к Temporal active-source сценарию RED→GREEN.
Два read-only reviewer проверили replay, дедупликацию, блокировки
полномочий и native разрешения. По их замечаниям введены ограниченный
повтор и отдельный digest-only режим существующей Activity.
Verification-loop включает тесты Temporal и Go, статический и быстрый
слои. Serena и Context7 в каталоге отсутствуют. Применён `rg`.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#оценка-handoff-во-время-исходной-activity).

## G03 · ADR-310 · NCP-34

Применены ECC verification-loop, signed ASGI/PostgreSQL сценарии,
pinned unit/contract и static checks. Два независимых read-only reviewer
выявили legacy-обход и несогласованное повторное использование Context.
Исправлены оба случая, повторно проверены прежние решения и границы
Policy. Native trigger задокументирован отдельно. Serena/Context7
недоступны в этом каталоге инструментов. Применён `rg`.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанная-оценка-преемника-по-doc-089).

## G03 · ADR-309 · NCP-34

Применены ECC TDD в PostgreSQL сценарии RED→GREEN и verification-loop.
Два read-only reviewer проверили точный резерв, сроки, совместимость
снимков и защиту от запуска. По MEDIUM добавлены повтор оценщика и
обновление истёкшего READY. Для записи оценки задействован существующий
ManagerReadinessControl с тестовой Policy. Пробел штатного DOC-089
сохранён в KNOWN_GAPS. Serena/Context7 отсутствовали в каталоге Codex.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#отдельный-readiness-gate-преемника-handoff).

## G03 · ADR-308 · NCP-34

ECC TDD применён к инварианту той же Task и реальному PostgreSQL
сценарию резервирования. Verification-loop включает pinned pytest,
типизацию, статические ограничения импортов, contract checks и secret
scan. Два независимых reviewer проверили код, порядок блокировок,
совместимость и границы допуска. Исправлены проверка активного
резерва, проверка Task/Epic контекста и случаи отката и замены.
Serena и Context7 в этой сессии отсутствовали. Использованы `rg`,
локальные исходники и существующие pinned проверки.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#резервирование-преемника-handoff).

## G03 · ADR-307 · NCP-34

ECC TDD применён к расширению Temporal сценария с RED и GREEN.
Verification-loop применён через независимые PostgreSQL и Temporal
проверки, быстрый слой, проверку контрактов, diff и secret scan.
Отдельный read-only reviewer применил code-reviewer и security-reviewer
к дельте Runtime и проверил допуск маршрута, paid retry, прежний wire и
Temporal history. Уточнена общая формулировка ответа модели по LOW.
Второй reviewer независимо проверил совместимость Temporal и Policy.
Serena и Context7 отсутствовали в каталоге Codex. Навигация выполнена
через `rg`, версии сверены с локальными pin.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#формирование-распоряжения-handoff-в-manager-runtime).

## G03 · ADR-306 · NCP-34

Применены TDD в подписанном PostgreSQL/ASGI сценарии и verification-loop
через pinned contracts, быстрый слой, diff и secret scan. Отдельный
read-only reviewer сверил границы DOC-090, текущую Policy, неизменяемый
тип и отсутствие эффектов. Открытых HIGH/CRITICAL в дельте нет.
Уточнение о согласованном отказе для уже сохранённой низкоуровневой
положительной записи внесено до этапа резервирования. Serena/Context7
заменены чтением исходников и `rg`.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанное-распоряжение-handoff).

## G03 · ADR-304/305 · 2026-11-29

Применены ECC TDD и verification-loop через red/green pytest,
проверку миграций и ACL PostgreSQL, mirror/manifest и scoped diff.
Два отдельных read-only агента независимо проверили срезы Runtime/
контрактов и Worker SQL/Backend. Исправлены совместимость rollout,
строгий checksum, непрерывность проверки срока и обязательный
отдельный liveness gate. Native liveness остаётся открытым на уровне
активации. Serena/Context7 недоступны в этой сессии, навигация выполнена
через `rg` и чтение исходников. Реальные вызовы модели отсутствовали.
[Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#выбор-manager-и-выдача-консультации).

## G03 · ADR-303 · NCP-35

Применены TDD и verification-loop через RED PostgreSQL-сценарий,
проверку закреплённых OpenAPI/mirror и контроль подписи ar2 в transport test.
Отдельный read-only agent проверил границы новой записи и совместимость
DOC-091. APPROVE, 0 HIGH/CRITICAL. Рекомендация покрытия изменённого
повтора реализована. Формирование выбора Manager Runtime и чтение Worker
остаются за пределами этого review.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#подписанный-выбор-проекции-консультации).

## G03 · ADR-301/302 · 2026-11-29

Применены инструкции ECC `tdd-workflow` и `verification-loop` через
pytest, закреплённые проверки проекта и дифф. Red подтвердил отложенный
терминальный переход и отказ PostgreSQL при отсутствии точного
`resultRef`. Два отдельных read-only агента независимо проверили
S24 Backend/SQL и S25 Python/Temporal до чтения отчётов автора.
S25 review выявил два HIGH в промежуточных вариантах. Перенос повторов
в recovery Activity и подтверждение канонической отмены исправили их.
Финальные проверки обеих дельт дали APPROVE, 0 открытых HIGH/CRITICAL.
Serena и Context7 отсутствовали в каталоге текущей сессии. Для навигации
применены `rg` и прямое чтение. Новых зависимостей, модельных запросов,
MCP и Claude slash commands не запускалось.
[Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#принятие-результата-консультации-и-outbox) ·
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#восстановление-review-при-отложенном-завершении-operation).

## G03 · ADR-299/300

- Verification-loop применён к двум обнаруженным сбоям на Linux Compose.
  Native Temporal проверен на реальных Workflow Task и replay. SBOM и Trivy
  определили точный набор обновлений Debian для трёх образов.
- Независимый read-only security review проверил разрешённые marker payload,
  pinning пакетов, Compose selectors и границу секретов. После повторного
  review закрыты замечания к выбору стека и проверке образов по тегам.
  [Журнал ревью](reviews/G03_2026_11_28_REVIEWS.md#adr-300--образы-и-проверка-секретов-compose).

## G03 · ADR-298

- Planner и architect работали в read-only режиме. Сверили точные
  refs SQL/Temporal, принадлежность child Workflow и существующую
  поставку input/budget. Сохранили инфраструктуру Go и wire refs.
- Security/PostgreSQL reviewer проверил миграции, ACL, source locks,
  Policy horizon и границы fail-closed. General/Python reviewer
  проверил configured Gate, composed host, запись scope и методы
  criteria. Исправления перепроверены теми же независимыми ролями.
- TDD и verification-loop применены через реальные PostgreSQL fixtures,
  fail-first тесты старого Gate и устаревшей/чужой заявки, targeted
  runtime и статические проверки. Результаты в отчёте S24.

## G03 · ADR-297

- Blind-first general/compatibility review сверило штатные entry points,
  поведение native dispatch и регрессионные сценарии. После блокировки
  Run добавлена отдельная проверка reservation.
- Blind-first security/PostgreSQL review сверило точность полномочий,
  актуальность исходного Gate и конкурирующие операции. Старт
  переиспользует каноническую проверку источника, обе Operation берутся
  в порядке UUID. При повторном review уточнена транзакция test fixture.
- Детерминированные проверки Ruff, mypy, import-linter, Postgres
  Testcontainers и validators выполнены основным исполнителем.
  [Журнал ревью](reviews/G03_2026_11_28_REVIEWS.md#adr-297--полномочия-при-первом-старте).

## G03 · ADR-296

Независимые read-only code/SQL concurrency и security reviewers проверили
привязку назначения, транзакции вокруг Policy, возраст и права.
Проверяются PostgreSQL сценарии и смежный Worker Execution Host.
[Review](reviews/G03_2026_11_28_REVIEWS.md#adr-296--допуск-производного-workerrun).

## G03 · ADR-295

Два независимых read-only Codex reviewer проверили архитектуру,
Python, security, Temporal versioning и fail-closed. Исправлены
сопоставление outcomes с типом запроса и подтверждённый выход до модели.
Применены штатные PostgreSQL/Temporal проверки и native Docker build.
[Review](reviews/G03_2026_11_28_REVIEWS.md#adr-295--решение-manager-по-координации).

## G03 · ADR-294

Общее/Python, Temporal replay, security и fail-closed review выполнено
независимыми Codex reviewers в read-only режиме. Целевые тесты покрывают
tenant/assignment сканера, потерю подтверждения, дубликаты, поздний сигнал
и временный отказ чтения. Serena и Context7 отсутствуют в каталоге сессии.
[Review](reviews/G03_2026_11_28_REVIEWS.md#adr-294--доставка-и-чтение-статуса-координации).

## G03 · ADR-293

Общее/Python, Temporal compatibility, security и silent-failure review выполнено
двумя независимыми Codex reviewers в режиме чтения. Замечания исправлены
в фазах readiness, no-retry Gateway и native allowlist. Read-only planner
уточнил зависимости S24. `verification-loop` применён штатными Make,
PostgreSQL, Temporal и native Docker проверками. Serena и Context7 отсутствуют
в каталоге Codex сессии. Навигация по коду выполнена локальным чтением и `rg`.
[Исправления review](reviews/G03_2026_11_28_REVIEWS.md#adr-293--readiness-в-manager-runtime).

## G03 · ADR-292

Применены планирование причинности S25, Python/PostgreSQL поведенческие проверки,
review совместимости и `verification-loop` через Makefile и целевые тесты.
Два независимых read-only Codex reviewers разобрали lifecycle, Python, SQL,
авторизацию, скрытые отказы и совместимость Temporal. Замечания по нескольким
попыткам и повторам закрыты. Результаты ограничены этим срезом. Нативные
Claude commands, глобальная установка ECC и внешние MCP не использовались.
[Запись review](reviews/G03_2026_11_28_REVIEWS.md#adr-292--завершение-после-rework).

## G03 · ADR-291

Применены поведенческие PostgreSQL проверки отдельно для разрешения
фазы, конкурентных блокировок и повтора решения. Два независимых
read-only Codex reviewer применили общее и профильное review.
[Замечания и исправления](reviews/G03_2026_11_28_REVIEWS.md#adr-291--отдельная-фаза-qa).

## G03 · ADR-289/290 · 2026-11-28

Цикл RED–GREEN воспроизвёл отсутствие нового назначения после истечения
lease. `verification-loop` применён через штатные команды для Ruff, mypy,
import contracts, тестов, контрактов и security scan. Общий и профильный
Codex reviewers независимо проверили lifecycle, изоляцию, гонки Policy и
совместимость миграции. [Review](reviews/G03_2026_11_28_REVIEWS.md).
Отдельно применена компетенция planner через read-only разбор S25.
Подтверждены разрыв в QA readiness selection и причинные условия
завершения Task/Operation после REWORK.
Serena и Context7 отсутствовали в каталоге сессии, навигация выполнена
локальным чтением и `rg`. Нативные Claude команды не запускались.

## G03 · ADR-288 · S25

ECC `tdd-workflow` применён к отсутствовавшему dispatch REWORK. До реализации
целевой сценарий завершился отсутствием назначения. `postgres-patterns`
применён к RLS scope, причинной истории и блокировкам Plan/Run.
Два отдельных read-only Codex reviewer выполнили blind-first профильное
security/code и тестовое review. Закрыты HIGH по границе PlanItem и MEDIUM
по продвижению cursor после сбоя отдельного кандидата. Нативные Claude
команды и hooks не применялись. Serena и Context7 отсутствуют в текущем
каталоге Codex. Навигация выполнена через `rg` и чтение исходников.
[Review G03](reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md#adr-288--s25--rework-gate-и-первый-вход) · [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-gate-и-dispatch-повторной-попытки)

## G03 · ADR-287 · S25

ECC `tdd-workflow` применён к проверке устаревшей readiness assessment
и отдельным grant/budget. `postgres-patterns` применён к tenant joins,
lineage, фиксации границ транзакций и роли приложения. Независимый Codex
reviewer `task_completion_review` выполнил blind-first code/security review
и повторную сверку исправлений. Нативные Claude команды не выполнялись.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#подготовка-повторной-попытки-primary).

## G03 · ADR-286 · S25

ECC `tdd-workflow` применён к финишу Operation: RED в signed QA/PRIMARY
PG сценарии, затем положительная проверка и отрицательный случай
несопоставленной задачи. `plan_completion_review` проверил границу
Policy, SQL locks и Temporal convergence в read-only blind-first review.
Добавлен ограниченный повтор существующего status read.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#завершение-operation-по-принятым-задачам).

## G03 · ADR-285 · S25

Применён ECC `tdd-workflow` для подписанного QA Result и перехода в
REVIEW_PENDING. Агент `qa_review_projection` выполнил отдельное blind-first
review Backend, миграции и Runtime. Два HIGH касались восстановления
квитанции и парной активации полномочия/отдельного builder; исправления
проверяются PostgreSQL, Temporal replay и контролем native binding.
Serena/Context7 отсутствуют в effective tools, навигация через `rg`.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#принятие-результата-qa-run-по-ncp-33a).

## G03 · ADR-284 · S25

ECC `tdd-workflow` применён в цикле RED → GREEN для Task completion,
позднего QA и stale Task. Агент `task_completion_review` выполнил
независимое blind-first чтение кода, SQL, миграции и тестов с компетенциями
code/database/security, затем повторно проверил исправления. Закрыты два
HIGH по траектории Task и повторному выбору PRIMARY. Оставшийся HIGH
касается штатного terminal QA. Serena/Context7 отсутствовали в доступном
каталоге Codex, навигация выполнялась через `rg`. Полный G7 G03 открытый.
[Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доменное-завершение-task-plan-v2).

## G03 · возобновление · 2026-11-27

ECC `tdd-workflow` применён для воспроизведения сбоя PostgreSQL listener,
исправления теста и повтора связанного набора. Из database-reviewer
применён checklist конкурентного доступа для сопоставления отказа
с транзакционным revalidate. Serena/Context7 отсутствовали в каталоге
инструментов Codex, локальные Superpowers skills не найдены в проверенных
каталогах. Использованы `rg` и чтение; внешних запросов с проектным контентом
не было. Независимое review общего производственного diff остаётся отдельным
гейтом. [Результаты проверки](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#возобновление-и-проверка-qa-listener).

## G03 · остановочный checkpoint · 2026-11-27

Продолжение применяет прочитанные ECC code/backend/database/security/TDD/LLM checklist
и отдельные bounded задачи Codex agents, разрешённые AGENTS§7. Исполнители и независимые
scope разделены в [review](reviews/G03_2026_11_27_CHECKPOINT_REVIEWS.md); авторское
тестирование не называется независимым review. Полный G7 всей группы ещё не выполнен.
Serena/Context7 отсутствовали в effective tools; использованы rg/локальное чтение,
проектные данные наружу не передавались. Claude slash commands не запускались.
Final fast2353 и целевые PostgreSQL/Temporal/native проверки сохранены в
[checkpoint](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md). На просьбе владельца
новые задачи остановлены, Task/Plan completion остался только обсуждённым дизайном.

## G03 · ADR-276 · OpenCode · S22

Serena `find_symbol` нашла `_facts` и границу вызова Rules. Brainstorming
сверил повтор с ранее принятыми ADR-270/273; TDD воспроизвёл две регрессии
до реализации и при исправлении findings, verification-before-completion
подтвердил 45 целевых PostgreSQL-тестов и `pre-push-fast`. Context7
сверил поведение `Draft202012Validator.check_schema` по jsonschema 4.26.0,
без проектных данных. Независимый read-only reviewer проверил историю
retry, удержание grant и доступность сканера; findings и ограничения
зафиксированы в отчёте. Итоговый объединённый diff ещё не принят.
[Отчёт](increments/S22_readiness_gate_REPORT.md#явная-повторная-оценка-primary).

## G03 · ADR-275 · OpenCode · S22

Serena: после проверки четырёх доступных read-only инструментов
`get_symbols_overview` выделил `RulesApplicationService` и S18 `FACT_SCHEMA`;
`initial_instructions` отсутствовал в разрешённом каталоге. Для продолжения
использовано локальное чтение. Нового library/API-вопроса для Context7
в этом срезе не возникло. Superpowers: brainstorming и writing-plans
помогли ограничить план существующим fail-closed путём; systematic-debugging
и test-driven-development — воспроизвести регрессии выборки, Rules и
бюджета на PostgreSQL; verification-before-completion — проверить итоговый
diff статикой и PostgreSQL. Независимые профильные reviewers и
финальный verification-loop остаются в общем цикле G03.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-fail-closed-gate-в-plan-v2).

## G03 · ADR-274 · OpenCode · S22/S23

Отдельный read-only explore-агент проследил фактический путь и подтвердил
место остановки producer: создание PRIMARY, grant и budget существуют как
Backend-команды, но не связаны штатной композицией. Он предложил начать с
идемпотентного grant+budget, не создавая синтетический READY. Второй
explore-запуск для S24/S25 был недоступен из-за лимита модели и не считается
выполненным; этот scope восстановлен основным исполнителем по коду.
Навигация основным исполнителем использовалась без новых MCP или глобальных
настроек.

Явно загружены и применены `tdd-workflow`, `python-patterns`, `python-testing`,
`error-handling` и `eval-harness`: заданы поведенческие критерии до кода,
проведены RED для идемпотентности grant, отсутствующей Policy и producer,
затем GREEN и рефакторинг с mypy/Ruff. Отдельные независимые review не
запускались; самопроверка и explore-агент таким review не являются.
Проверки: 12 профильных PostgreSQL, 9 manager/readiness, `make pre-push-fast`
(2141 passed). [Отчёт S22](increments/S22_readiness_gate_REPORT.md#opencode--идемпотентный-grant-и-подготовка-budget).

## G03 · ADR-273 · S22/S23

Read-only planner сверил архитектурный путь первой оценки,
ошибок и предусловия допуска. TDD, Python Testing и Verification
Loop применены к PostgreSQL, Temporal и AsyncAPI. Независимые
blind-first code/security и Python/PostgreSQL review выявили
пробел в восстановлении после ошибки и проверке ресурсов grant.
Оба исправления перепроверены.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#первый-gate-из-подтверждённого-preparing).

## G03 · ADR-272 · S22/S23

Read-only planner сверил причинность подготовки и порядок
блокировок ledger. TDD, Python Testing и Verification Loop
применены к переходу, бюджету и контрактам. Независимые
blind-first code/security и Python/PostgreSQL проверили
неизменяемость лимита, повтор и границу резерва. Замечания MEDIUM
по алиасам фикстуры и негативному сценарию устранены и перепроверены.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#переход-primary-к-подготовке-и-фиксация-лимита).

## G03 · ADR-271 · S22/S23

Read-only planner и architect сверили NCP-27, точную привязку Task,
границу кандидата и дальнейшие переходы. TDD, Python Testing
и Verification Loop применены к PostgreSQL и AsyncAPI.
Независимые blind-first code/security и Python/PostgreSQL проверили
блокировки, повтор, provenance и транзакционный аудит. MEDIUM по
независимому черновику исправлен и перепроверен.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подготовка-корневого-primary-из-решения-manager).

## G03 · ADR-270 · S22/S23

Read-only planner сверил DOC-055, существующие переходы и границы
повторного использования grant и бюджета. TDD, Python Testing и
Verification Loop применены к PostgreSQL и контрактам событий.
Независимые blind-first code/security и Python/test reviewers
проверили сериализацию, неизменность назначения, ссылки grant
и откат новой оценки. Исправления прошли повторное review.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#повторная-оценка-заблокированного-primary).

## G03 · ADR-269 · S22/S23

Read-only planner сверил точность grant и порядок блокировок.
Python Testing, TDD и Verification Loop применены к PostgreSQL
сценариям отказа и повтору первой оценки после создания бюджета.
Независимые blind-first code/security и Python/test reviews выявили
блокировку восстановления при незавершённой подготовке бюджета.
Исправление перепроверено отдельным reviewer. Для комплексного
G7 штатной цепочки G03 действует прежний scope.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#проверка-grant-и-бюджетной-записи-в-первичном-gate).

## G03 · ADR-268 · S22/S23

Read-only planner сверил порядок блокировок и условия положительного
Gate. Python Testing и Verification Loop применены к реальным строкам
WorkerDefinition, Context и источников. Независимое blind-first review
выявило необходимость отдельной проверки пустой acceptance schema и
уточнения fixture неизменяемого Context. Обе проверки добавлены.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#сверка-workerdefinition-и-context-в-первичном-gate).

## G03 · ADR-267 · S22/S23

Read-only planner сверил границы фактических проверок и отказа по
полномочиям. Python Testing и Verification Loop применены к точной
привязке Plan, состояниям и отсутствию предшественников, drift Task
и существующему допуску lease. Независимое blind-first review
проверило блокировки и происхождение вердиктов. Замечание LOW
закрыто повторной проверкой хеша, графа и утверждённого набора.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#факты-plan-и-предшественников-из-postgresql).

## G03 · ADR-266 · S22/S23

Read-only planner проверил установку лимита до Gate и границу
резервирования. Python Testing и Verification Loop применены к
действующему grant, несовпадениям tenant, лимита и назначения,
конкурентному повтору и откату аудита.
Blind-first review проверило порядок блокировок, срок grant и
отдельную границу расхода. CRITICAL, HIGH и MEDIUM не обнаружены.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-бюджета-worker-в-ожидании-plan-v2).

## G03 · ADR-265 · S22/S23

Read-only planner сверил порядок блокировок и определил зависимость
бюджета от RUNNING. Python Testing и Verification Loop применены к
сценариям ожидания, READY, блокировки и отката в PostgreSQL.
Blind-first security/code review проверило назначение, событие,
lease и бюджет. CRITICAL, HIGH и MEDIUM не обнаружены. Повторное
review нашло пограничное время в тесте истечения credential.
Тест теперь отсчитывает TTL от момента проверки.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#возобновление-plan-v2-после-успешного-gate).

## G03 · ADR-264 · S22/S23

Read-only planner сверил модель переходов, контракт событий и
DB-полномочия. Python Testing и Verification Loop применены для
подписанной материализации, PostgreSQL, миграции, RLS и статических
проверок. Blind-first review проверило привязку Plan/Task и порядок
блокировок. Замечание MEDIUM по задержке страницы устранено через
пропуск занятых строк и проверки конкуренции в PostgreSQL.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#подготовка-задач-plan-v2).

## G03 · ADR-263 · S22/S23

Read-only planner сверил передачу major до назначения и восстановление
Start по digest. Python Testing применён к запуску consumer, запрету
недопустимых значений и повторам. Verification Loop применён для
статики, тестов, сканирования секретов и diff. Независимое blind-first
review проверило происхождение версии и повторы. Замечание LOW
по дубликатам ключей JSON исправлено и покрыто сценарием запуска.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#выбор-версии-plan-workflow-при-обработке-утверждения).

## G03 · ADR-262 · S22/S23

Read-only planner оценил materialization Plan v2 и выбрал привязку
подписанного решения к первичной оценке с учётом блокировок и совместимости.
Blind-first reviewer проверил версии, tenant scope и порядок блокировок.
Замечание MEDIUM по отсутствующей записи закрыто проверкой сохранённого
действия NCP-27 у назначения. Python Testing применён к PostgreSQL
сценариям выдачи и запрета. Verification Loop применён к статике,
быстрому набору, сканированию секретов и diff.
[Отчёт S22](increments/S22_readiness_gate_REPORT.md#потребление-подписанного-решения-в-первичном-gate).

## G03 · ADR-261 · S22/S23

Read-only planner проверил повторное чтение фактов, сроки существующего
lease и обработку уже подтверждённого входа. Python Testing применён к
регрессии подписанного запроса с PostgreSQL. Verification Loop применён
к статике, тестам, сканированию секретов и diff. Независимый blind-first
reviewer проверил код и безопасность цепочки первого старта и повтора,
включая проверки границ срока. CRITICAL и HIGH не обнаружены.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#повторное-получение-фактов-gate-после-допуска-модели).

## G03 · ADR-259/260 · дополнительное review

Независимые архитектурный, security/database и QA reviewers проследили
штатные входы S22–S25. Проверены условия появления более нового
решения Manager, возможность пропустить назначенный Review и
семантический PASS с блокерами. Исправления закрывают конкретные
пограничные случаи. Отдельно записаны условия активации реальных
Workflow и модели. [Отчёт review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#приёмка-штатной-цепочки-g03).

## G03 · NCP-27–29 · ADR-256–258

Read-only planner/architect применены отдельно для точной передачи
решения перед Gate, rework и native координации. Они выделили границы
доверия, обязательный собственный Gate, несовпадение статусов
материализованной Task и готового dispatch, а также ограничение native
frontend на одну команду Workflow Task. Применены python-testing и
verification-loop к подписанным сценариям, миграциям, проверкам ролей,
контрактам, статике и Go. Независимое blind-first общее и профильное
review выявило сохранение диагностической совместимости, полноту
signed rework evidence, одинаковый отказ для недоступного Context,
диапазон taskVersion и точную SQL-привязку append-only записей.
[Замечания, исправления и граница review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#ncp-2729--проверка-подписанных-границ).

## G03 · S24 · ADR-255

ECC python-testing, error-handling и verification-loop применены
для согласования ранней проверки и подготовки исполнения, а также
проверки отказа через подписанный маршрут. Независимое blind-first
review проверяло immutable Context и изоляцию.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-255).

## G03 · S24 · ADR-254

ECC python-testing, error-handling и verification-loop применены к
проверке кандидатов и конкурентных блокировок. Независимое
blind-first review выявило проверку только исходной Operation.
Добавлены явная проверка и блокировка целевой Operation.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-254).

## G03 · S24 · ADR-253

ECC python-testing и verification-loop применены к TLS и PostgreSQL.
Независимое blind-first review выявило недостаточную проверку
вложенного содержания. Общая модель DOC-007 и расширенные тесты
закрывают замечание.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-253).

## G03 · S24 · ADR-252

ECC python-testing, error-handling и verification-loop применены для
проверки маршрута, изоляции проекта и срока привязки. Независимое
read-only review проверило исходное событие, привязку и роль DOC-090.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-252).

## G03 · S24 · ADR-251

ECC python-testing, error-handling и verification-loop применены к
проверке несовместимой сохранённой записи до Policy и регрессии штатного
подписанного пути. Независимое read-only review проверило источники
канонического checksum и границы проверки.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-251).

## G03 · S24 · ADR-250

ECC python-testing и verification-loop применены к тесту конкурентных
блокировок и отрицательным сценариям Policy. Независимое read-only
review выявило возможный ложноположительный результат из-за отдельного
Platform resolver. В тест добавлена точка синхронизации после его UoW.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-250).

## G03 · S22/S25 · ADR-249

Применены ECC python-testing, error-handling и verification-loop
к атомарности, конкуренции и отрицательному Gate. Независимое
blind-first review выявило нарушение хронологии событий двух
агрегатов. Исправление покрыто PostgreSQL тестом.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22s25--adr-249).

## G03 · S25 · ADR-248

ECC python-testing, error-handling и verification-loop применены
к параллельному повтору, проверке изоляции транзакции и lineage закрытой
Operation. Независимое blind-first review выявило зависимость повтора
от свежего snapshot. Добавлена проверка READ COMMITTED и отрицательный
сценарий PostgreSQL.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-248).

## G03 · S25 · ADR-247

Применены ECC python-testing, error-handling и verification-loop к
конкурентному повтору, отказу транзакции, evidence и границам tenant.
Независимый read-only blind-first review выполнен для привязки решения
и безопасного повторного применения.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-247).

## G03 · S25 · ADR-246

В проверке подключения listener использованы ECC python-testing,
tdd-workflow и verification-loop для параметризации штатного сценария
и проверки lifecycle. `g03_qa_result_review` независимо проверил границы
сценария и воспроизводимость. Пробу PostgreSQL перевели на async UoW
по замечанию о дедлайне. Независимое review полного S25 остаётся в общем
цикле G03.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#проверка-lifespan-delivery-control).

Применены ECC error-handling, python-testing и verification-loop при
изоляции сбоя отдельного результата, тестировании подписанной отправки
и повторов на PostgreSQL. Независимый `g03_qa_result_review` провёл
blind-first read-only review привязки, полномочий, конкурентности и
ограничений listener. Замечание по доступности закрыто ограничением
времени обработки события и отдельным regression test.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-246).

## G03 · S23/S25 · ADR-245

Независимый `g03_qa_first_review` провёл blind-first read-only
review авторитетной lineage, границ blind-first, SQL rollback и
совместимости. Подходы ECC python-testing и verification-loop
использованы для подписанных HTTP/PostgreSQL сценариев и проверок.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23s25--adr-245).

## G03 · S23 · ADR-244

Применены ECC python-testing, error-handling и verification-loop
для проверок HTTP, PostgreSQL, изоляции транзакций и отказов.
Независимый `g03_first_input_review` провёл blind-first
проверку первого входа, model admission и порядка блокировок.
После двух исправлений выполнено повторное review.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-244).

## G03 · S23 · ADR-243

Применены ECC python-patterns, python-testing и verification-loop
к детерминированному рендерингу, резервированию и проверкам PostgreSQL.
Независимый `g03_primary_budget_review` выполнил blind-first read-only
проверку границы, привязок запроса, DDL и порядка блокировок.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-243).

## G03 · S23 · ADR-242

Применены `python-testing`, `error-handling` и
`verification-loop` к негативным HTTP/PostgreSQL сценариям,
двухшаговой сверке модели, миграции и аудиту SQL-прав.
Независимый blind-first `g03_primary_read_review` проверил
границу данных, миграцию, неизменность QA и блокировки.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-242).

## G03 · S23 · ADR-241

Локально применены `python-patterns`, `python-testing`,
`error-handling` и `verification-loop` к границам PostgreSQL,
типизированному отказу и проверкам над реальной БД. Независимый
`g03_primary_envelope_review` выполнил слепой read-only анализ
контрактов, области данных, start/receipt и совместимости.
Повторное review проверило две исправленные находки.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-241).

## G03 · S22/S23 · ADR-240

Локально применены `python-patterns` для типизации и композиции UoW,
`python-testing` для PostgreSQL-фикстуры и негативных исходов,
`verification-loop` для статических проверок, тестов и контроля diff.
Независимый `g03_dispatch_review` покрыл роли общего, Python, database и
security review в одном read-only задании с повтором после исправлений.
Claude slash commands не запускались.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s22s23--adr-240) ·
[Проверки](increments/S22_readiness_gate_REPORT.md#первичное-назначение-worker-в-одной-транзакции).

## G03 · S23 · ADR-239

Использованы ECC python-testing и verification-loop для replay, SQL
GUC/RLS, ar2, повторной доставки и проверки конкретного отказа
native schedule. Независимый `g03_review` проверил mTLS, scope,
монотонное устаревание, окно отказа и повтор после ошибки RPC.
Замечания привели к дополнительным проверкам версий Task/Gate,
статуса WorkerDefinition, runner фоновой отправки и сквозному
тесту реального отказа. [Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-239).

## G03 · S24 · ADR-238

Контроллер и контракт проверены по python-testing и verification-loop.
Независимый blind-first `g03_review` рассмотрел согласованность
ar2, tenant, scope, commit/retry, worker isolation и ACL.
[Ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-238).

## G03 · S23/S24 · ADR-236/237

`g03_review` независимо проверил authorization, сохранённую историю,
отмену, повтор и производную lineage. Применены ECC python-testing
к повтору с тем же Result, запросу координации и отмене, verification-loop
к полному профилю локальных проверок и изолированному native Compose.
Оставшиеся findings и их границы зафиксированы в [ревью](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23s24--adr-236237).

## G03 · S22/S23 · ADR-234/235

Координатор применил ECC python-testing к RED/GREEN проверки перехода,
nonce и точных ссылок и verification-loop к scope, статике, контрактам
и PostgreSQL. Независимый агент `g03_review` выполнил blind-first
read-only review кода, контракта, SQL, traceability запуска и рисков
перехода. Повторное review покрыло 0106. Замечания по штатной композиции
сохраняют блокировку сквозной приёмки.
[Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#подтверждённый-старт-и-чтение-назначения-plan-v2).

## G03 · S23 · ADR-233

Координатор воспроизвёл дефект тестом, применил ECC python-testing и
verification-loop. `authority_review` и `qa_review` проверили отмену,
точный ticket и различие состояний receipt. По замечаниям добавлены
закрытие при отмене commit acknowledgement и защита от повторной отмены.
[Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-233).

## G03 · S23 · ADR-232

Координатор применил verification-loop к PostgreSQL, gateway и
schema-сценариям. `authority_review` проверил блокировки, RLS и
границу авторизации. `qa_review` проверил совместимость поведения
обычного профиля и тесты для observed-профиля.
[Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-232).

## G03 · S23 · ADR-231

Координатор применил verification-loop к paired ledger, ролям,
миграции и регрессиям. `authority_review` выполнил независимый
security/database review. `qa_review` проверил совместимость rollout и
покрытие подмен резерва. Неизменяемость отпечатка дополнена защитой от
TRUNCATE.
[Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-231).

## G03 · S23 · ADR-230

Координатор применил ECC python-testing и verification-loop.
`authority_review` проверил источники данных, точный запрос и отказы.
`qa_review` проверил совместимость обычного Worker, повторы и тесты.
Добавлены типизированный отказ для некорректного JSON и проверка реальных
сообщений Worker, переданных шлюзу.
[Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-230).

## G03 · S25 · ADR-229

Координатор применил pytest-параметризацию и verification-loop к
PostgreSQL, проверкам контрактов, статике и diff. `qa_review` проверил
Python-код, границы адаптера и HTTP-сценарий с реальным реестром.
`authority_review` проверил раскрытие данных, сроки и отзыв профиля.
Замечания закрыты узкой структурой фактов и финальной SQL-сверкой.
[Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-229).

## G03 · S23 · ADR-228

Координатор применил ECC python-testing и verification-loop к
предтранспортной проверке и PostgreSQL-регрессиям. `authority_review`
проверил границу разрешений, классификацию ошибок Gateway и порядок claim.
`readiness_review` независимо проверил порядок блокировок, изоляцию проверки
бюджета и сверку сроков. По результатам добавлены отказ для неполного
порта и PostgreSQL-регрессия с observed claim.
[Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-228).

## G03 · S23 · ADR-227

`authority_review` и `readiness_review` проверили внутренний порт, неизменяемость запроса и отсутствие второго пути к резерву. `qa_review` подготовил интеграционные сценарии. Координатор применил verification-loop к PostgreSQL, статическим и контрактным проверкам.

## G03 · S23 · ADR-226

- `authority_review` и `readiness_review` независимо проверили границу
  модельной Policy, точную попытку и запрос, lifecycle locks и rollback
  после ожидания бюджета. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-226).
- `qa_review` разработал шесть PostgreSQL-регрессий на реальной подписи,
  ролях и persisted QA. Координатор добавил подмену входа, срока, запроса
  и сценарий ожидания месячного lock, применил ECC python-testing и
  verification-loop к проверкам и отчёту.

## G03 · S23 · ADR-225

- `authority_review` и `readiness_review` независимо проверили модель
  состояния, lifecycle locks, полномочия, закрытие prepared receipt и
  развилки при отмене и неоднозначном commit. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-225).
- `qa_review` подготовил PostgreSQL-регрессии точного ticket, повторов,
  совместимости прежнего пути и гонки claim/abort. Координатор добавил
  реальные ролевые, audit rollback и upgrade сценарии и применил
  python-testing и verification-loop для проверки среза.

## G03 · S23 · ADR-224

- `authority_review` и `readiness_review` независимо сверили семантику
  `RUNNING` и `worker_run.started` с DOC-055/061 и NCP-22. Провели
  read-only review точного маршрута Worker, повторов, egress и резерва.
- `qa_review` подготовил unit-регрессии шлюза под ECC python-testing.
  Координатор добавил сценарии observed-допуска и отклонения ответа
  Worker, применил verification-loop к типам, тестам, scan и diff.
  [Review и ограничения](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23--adr-224).

## G03 · S25 · ADR-223

- `authority_review` и `readiness_review` независимо разобрали scope
  NCP-22 и DOC-088, затем проверили Python-авторизацию, SQL-проекцию,
  сроки, egress и переходы между транзакциями. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-223).
- `qa_review` подготовил PostgreSQL/ASGI сценарий с реальным Policy,
  OpenAPI-валидацией и штатным Worker-клиентом. Координатор дополнил
  проверки лимитов, Result ID и обновления БД.
- ECC python-testing и verification-loop применены для сценариев отказа,
  ревизии результатов, статических проверок и сверки рабочего diff.

## G03 · S25 · ADR-222

- `authority_review` и `readiness_review` оценили хранение и повтор по DOC-007,
  DOC-068 и DOC-088. В отдельном review проверили авторизацию, гонки,
  происхождение полей и ACL. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-222).
- `qa_review` подготовил отдельный PostgreSQL-тест реального подписанного
  повтора с Policy, нативной выдачей и точным ID существующего результата.
  Проверки raw SQL и перехода между миграциями выполнены координатором.
- Использованы ECC python-testing и verification-loop для фикстур, проверки
  типов, ролевых отказов, регрессий и контроля diff.
  [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#повторная-выдача-сохранённого-входа-qa).

## G03 · S25 · ADR-221

- `authority_review` и `readiness_review` сверили сценарий с DOC-002/007/088,
  проверили SQL, provenance полей и транзакцию первого старта независимо.
  [Результаты review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-221).
- `qa_review` подготовил PostgreSQL-фикстуру с утверждённым Plan,
  сохранённым Review, действующим Gate и native receipt. Координатор
  проверил сценарий первого старта и совместимость текущих путей.
- Python testing и verification-loop применены для проверки
  типизации, изменения области входа, целевого PostgreSQL и регрессий.
  [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#сборка-blind-first-входа-qa).

## G03 · S25 · ADR-220

- `authority_review` и `readiness_review` сверили DOC-002/007/068/088,
  scope миграции, порядок блокировок, SQL-роли и условия повтора.
  Независимое review выявило потребность в сверке нормализованных ресурсов
  и тестах защищённого повтора. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-220).
- `qa_review` параллельно расширил тестовый сценарий Plan v2, добавил
  проверки подмены scope, повтора под Worker Backend и upgrade.
- PostgreSQL patterns, Python testing и verification-loop применены к
  append-only scope, RLS, миграциям и совместимости.
  [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#привязка-защищённого-допуска-qa-к-review).

## G03 · S25 · ADR-219

- `authority_review` применил planner, architect и security review к
  DOC-002/007/088, границе QA-назначения, ошибкам разбора и статусам.
- `qa_review` применил TDD, Python review, code review и анализ тестов.
  `readiness_review` параллельно подготовил PostgreSQL-регрессию в
  отдельном тестовом файле. Интеграцию и прогон выполнил координатор.
- Использованы Python testing и verification-loop. Инструкции LangChain
  по изоляции thread и восстановлению применены к повторному запуску QA
  после сохранения результата. [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#результат-независимого-qa-из-langgraph).
- `authority_review` сверил имеющийся v1 replay и тестовую native v2
  композицию по официальному Temporal Developer Skill. Выделен сценарий
  восстановления после commit QA Result и до ответа Activity с новым
  Worker процессом. [Temporal Developer Skill](https://github.com/temporalio/skill-temporal-developer).

## G03 · S25 · ADR-218

- `authority_review` сверил план с DOC-006/055/061 и ADR-029. Подтвердил
  отдельную запись Manager Review и проверку сохранённого `LOW` в пределах
  доверенного Backend.
- `readiness_review` и `qa_review` провели независимую read-only проверку
  SQL, Python, ACL и конкурентности. Находки об архивных ресурсах и
  совпадении ID покрыты регрессиями. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-218).
- PostgreSQL patterns, Python testing и verification-loop применены для
  проверки RLS, порядка блокировок, upgrade и совместимости. Собственный
  source verification intent в тестах представляет доверенный Backend.
  [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#доработка-в-режиме-standard).

## G03 · S25 · ADR-217

- `authority_review` сверил переход с DOC-006/055/061, разделение
  решения Manager и QA evidence, общий предикат и совместимость 0093.
- `readiness_review` и `qa_review` независимо проверили guard,
  ACL, raw-пути, порядок timestamps и транзакцию. Перенесена проверка
  findings на вставку события, сохранено время старта, дополнительные
  EventSpec refs отклоняются сразу. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-217).
- PostgreSQL patterns, Python testing, TDD и verification-loop применены
  через red/green, проверки PostgreSQL, миграций и прав, Ruff, mypy,
  contract и schema drift.
  [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#запись-решения-о-доработке).

## G03 · S25 · ADR-216

- `authority_review` сверил scope с DOC-055/061 и ADR-034, новый
  Run, ссылки на прежний Result и точную границу Manager Review.
- `readiness_review` и `qa_review` независимо проверили tenant,
  неизменяемость, Operation, Outbox и Gate. После ревью добавлены
  guard двух проектных событий, проверка записанных findings до
  terminal decision и регрессии частичной записи. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s25--adr-216).
- PostgreSQL patterns, Python testing, TDD и verification-loop применены
  в red/green, реальном PostgreSQL, Ruff, mypy, миграциях и schema drift.
  Применимые проверки выполнены инструментами проекта.
  [Отчёт S25](increments/S25_independent_qa_rework_REPORT.md#отдельный-run-для-доработки).

## G03 · S24 · ADR-215

- `authority_review` сверил общий счётчик с DOC-006/088, безопасный
  порядок блокировок, совместимость и точную замену выражения 0089.
- `readiness_review` и `qa_review` независимо проверили RLS,
  роли, атомарность, условие успешного завершения и тесты. Добавлена
  смешанная гонка Backend и подписанного DOC-088. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-215).
- PostgreSQL patterns, Python testing, TDD и verification-loop применены
  в красном и зелёном PostgreSQL-прогонах, тестах миграции и ролей,
  Ruff, mypy и drift. Применимые проверки выполнены инструментами проекта.
  [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#общий-лимит-незакрытых-заявок).

## G03 · S24 · ADR-214

- `authority_review` сверил план с DOC-002/006/008/061, точную
  связь Gate и результата, порядок и границу штатной приёмки.
- `readiness_review` и `qa_review` независимо проверили роли,
  целостность PostgreSQL, обратную совместимость, Python-валидацию
  и тесты. Исправлены молчаливый пропуск некорректного завершения
  и ожидания cross-tenant теста. [Review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-214).
- PostgreSQL patterns, Python testing, TDD и verification-loop применены
  в точечных тестах PostgreSQL, Ruff, mypy, контрактных проверках и drift.
  Claude slash-команды заменены локальными проверками проекта.
  [Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#событие-успешного-завершения-координации).

## G03 · S24 · ADR-213

- `authority_review` применил роли planner и architect к DOC-006/008,
  последовательности на границе миграции и сохранению проверки 0089.
- `readiness_review` и `qa_review` независимо проверили код,
  PostgreSQL, безопасность и негативные сценарии. Замечания по аудиту
  и времени закрыты триггером и проверены повторно. Существующая граница
  доверенного Backend отражена в [review](reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-213).
- PostgreSQL patterns, Python testing, TDD и verification-loop применены
  через проверки red/green, Ruff, mypy, PostgreSQL, AsyncAPI, drift и diff.
  Claude slash-команды в Codex недоступны. Результаты их применимых
  проверок получены локальными инструментами проекта.
  [Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#события-решений-manager-и-policy).

## G03 · S23/S24 · ADR-212

- `authority_review` сверил границу DOC-088, NCP-21/22, прежние правила
  S24 и атомарность Outbox под Worker Backend-ролью.
- `qa_review` реализовал 0089 и запустил профильные PostgreSQL проверки.
- `readiness_review` независимо проверил точное полномочие, составной FK,
  HMAC, лимиты и время. Замечание MEDIUM закрыто серверным временем
  приёма до Policy, сверкой в SQL и регрессией задержанного `ALLOW`.
- TDD и verification использованы для signed HTTP, PostgreSQL, replay
  реального Temporal receipt и drift. [Проверки S24](increments/S24_manager_worker_coordination_REPORT.md#вложенная-заявка-через-workernotice).

## G03 · S24 · ADR-211

- `authority_review` сопоставил AsyncAPI, привязку Outbox и карту полномочий
  Manager. Зафиксированы закрытая схема метаданных, серверный stream ID и
  граница NCP-24. Второй раунд проверил дельту кода и схемы.
- `qa_review` применил PostgreSQL/persistence к 0088 и проверил переход
  с 0087, deferred guard, точный источник и конфликт идентификаторов.
- `readiness_review` независимо проверил целостность, роли, RLS,
  совместимость Outbox и условия отката.
- TDD и verification покрыли красную и зелёную проверку AsyncAPI `$ref`,
  реальную выдачу записи диспетчерской роли, rollback и отказ подмены.
  [Отчёт S24](increments/S24_manager_worker_coordination_REPORT.md#атомарное-событие-заявки-координации).

## G03 · S23 · ADR-210

- `authority_review` проверил нормативный scope Notice, порядок блокировок,
  grants и границу S24. Ревью выявило открытый SHA-256 тела до записи.
  Для 0087 внедрены отдельные HMAC ключа и тела под `key_id`.
- `qa_review` разработал 0087 в ограниченной задаче PostgreSQL и проверил
  прямой SQL. Независимая проверка выполнена другими ролями.
- `readiness_review` независимо сверил auth, current receipt/Gate/grant,
  FORCE RLS, ротацию, payload и обратную совместимость listener. Реализован
  явный opt-in для `STORE_NOTICE`.
- TDD и Python verification покрыли подписанный клиент, HTTP, реальные
  PostgreSQL роли, откат при отказе аудита, профили миграций и native TLS.
  [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#защищённая-запись-workernotice).

## G03 · S22 · ADR-209

- `authority_review` применил архитектурное исследование к штатному
  первому входу Worker. Установлены доступные источники и открытые входы
  для Rules, Tools, Runtime, Policy и семантической оценки Manager.
- `readiness_review` независимо проверил RLS, неизменяемость, совместимость
  хеша, блокировки и отказ Plan v2 без точного снимка. Замечание к формату
  хешей закрыто общей валидацией записи и загрузки.
- Python/TDD и PostgreSQL verification использованы для воспроизведения
  расхождения, теста повторного допуска, сохранения истории при upgrade
  и сверки DDL. [Проверки S22](increments/S22_readiness_gate_REPORT.md#точная-сверка-оценки-ready).

## G03 · S23 · ADR-208

- `authority_review` проверил архитектуру закрытого первого старта и
  атомарной записи, затем независимо проверил код 0084. Отдельная задача
  использовала эту PostgreSQL-компетенцию для 0085.
- `readiness_review` независимо проверил 0083, гранты и API wiring.
  Усилены проверка exact grant и блокировка активных Context ресурсов
  на уровне PostgreSQL.
- `qa_review` реализовал и проверил 0084 в отдельной ECC-задаче.
  Интеграция и независимое review выполнены разными исполнителями.
- TDD, профильные PostgreSQL и native Temporal регрессии проверяют
  область evidence, откат, точный повтор и выходной контракт.
  [Отчёт S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#допуск-входных-ссылок-и-транзакционная-запись-результата).

## G03 · S22–S25 · ADR-202–206

| Роль или порядок проверки | Цель и фактическое применение |
|---|---|
| planner / architect | Сверка Scope, NCP-21/22, DOC-007/055/068/088 и разбиение на Gate/Context, checkpoint, budget, coordination и QA. Применено в задачах отдельным агентам и итоговой интеграции. |
| tdd-guide / python-testing | `readiness_review` реализовал PostgreSQL ledger и атомарную привязку Run/product; `authority_review` добавлял coordination regression, включая воспроизводимую гонку Policy; `qa_review` реализовал S25, включая реальные tenant роли. LangGraph pending writes продемонстрировали отдельную race с commit родителя. |
| code-reviewer / security-reviewer / silent-failure-hunter | `qa_review` независимо проверил S23 checkpoints и S24 guard/Policy. Исправлены аудит после эффекта, расхождение lease/grant, stale Context, потеря DENY и гонка. Открыто удостоверяемое происхождение Policy в S24. Поведенческие тесты исключают ложный PASS для перечисленных защит. |
| architect / code-reviewer | `readiness_review` независимо изучил S25 и отдельный HTTP transport. В S25 выявлены и устранены поздняя привязка SQL, раскрытие по архивированному evidence и потерянная эскалация подтверждённого конфликта. |
| python-review / verification-loop / quality-gate | Строгие Ruff/mypy/import-linter, быстрый слой, контракты, secret scan, PostgreSQL и изолированный Temporal. Точные команды и среда приведены в [S23](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03) и [review](reviews/G03_COORDINATION_AND_QA_REVIEW.md). |

Claude slash-команды в Codex не запускались. Их локальные проверки выполнены
командами репозитория и отдельными review-задачами. Отдельный полный
test-coverage и проверка единой штатной цепочки входят в групповую приёмку.

## G03 · S23 · ADR-201

Два независимых read-only проверяющих сверили план с NCP-21/22 и DOC-088
(`planner`, `architect`), затем проверили SQL ACL, первый вход, повтор,
версию Policy и закрытый отказ (`code-reviewer`, `security-reviewer`,
`database-reviewer`). Устранены замечания по продлению ar2 в промежуточном
объекте и маскированию ошибок адаптера. PostgreSQL и native probe
проверили обе ветки. Полный состав review и verification-loop относится
к общему diff группы. [Ревью](reviews/S23_WORKER_INPUT_POLICY_REVIEW.md).

## G03 · S22/S23 · ADR-200

Два read-only агента выполнили планирование (`planner`, `architect`),
а затем независимо проверили SQL, полномочия и совместимость
(`code-reviewer`, `security-reviewer`, `database-reviewer`). Сверили
источники фактов PostgreSQL и живой Policy. Применён red → green для
отзыва grant. По замечанию ревью точная ссылка на grant включена в
digest snapshot. Unit-тест отдельно проверяет ID и scope hash. В
PostgreSQL проверены обе очередности гонки отзыва и истечение grant под
блокировкой. Полный набор review и verification-loop этапа выполняется
на общем diff группы. [Ревью](reviews/S23_DISPATCH_GRANT_REVALIDATION_REVIEW.md).

## G03 · S23 · ADR-199

Два отдельных read-only агента сверили план по ролям `planner` и
`architect`, затем выполнили независимую проверку кода как
`code-reviewer`, `security-reviewer` и `database-reviewer`. На планировании
проверили источники Policy/Gate, минимальный доступ роли и момент
исполнения deferred constraints. Ревью охватило ACL, порядок блокировок,
срок ar2, точность lease и пределы native fixture. Замечания по SQL-аудиту,
сверке lease и окну гонки исправлены. Проверки Ruff, mypy, PostgreSQL и
native Compose выполнены локально. Общие gates и полный состав review
этапа остаются для итогового diff. [Ревью](reviews/S23_WORKER_FIRST_INPUT_LOCK_REVIEW.md).

## G03 · S23 · ADR-198

`planner` и `architect` сопоставили порядок блокировок с первичным
стартом, cancellation, регистрацией receipt и вставкой Result.
`tdd-workflow` использован для проверки финального повторного чтения.
Два независимых read-only review по `code-reviewer`,
`security-reviewer` и `database-reviewer` проверили READ COMMITTED, ACL,
циклы блокировок и результат в новом снимке после ожидания. По finding
добавлен тест истечения ar2 во время ожидания.
[Ревью](reviews/S23_WORKER_RESUME_LOCK_REVIEW.md).

## G03 · S23 · ADR-197

`planner` и `architect` сверили повтор со статусами native issuance,
Readiness Gate и обязательными полями DOC-088. `tdd-workflow` воспроизвёл
отказ повторного входа после состоявшегося старта. Два независимых
read-only review по `code-reviewer`, `security-reviewer` и
`database-reviewer` проверили срок и tenant scope, ACL, версии, lease и
восстановление точного Result. Конкурентный Result перед фактической
выдачей входа зафиксирован как условие HTTP-интеграции.
[Ревью](reviews/S23_WORKER_INPUT_RESUME_REVIEW.md).

## G03 · S23 · ADR-196

`planner` и `architect` разобрали ar2, требования DOC-088 и SQL-права.
`tdd-workflow` воспроизвёл возможность выпуска ar2 `READ_INPUT` без
доказательства попытки. Профильные независимые read-only review
`code-reviewer`, `security-reviewer`, `database-reviewer` проверили
проверку подписи, срок, exact receipt/lease и сетевую изоляцию.
Проверенный срок внесён в результат Backend, глубокий JSON отклоняется,
список получателей тестового секрета проверяется явно.
[Ревью](reviews/S23_WORKER_INPUT_AUTHORITY_REVIEW.md).

## G03 · S23 · ADR-195

`planner` и `architect` проверили DOC-088, текущие receipt и границы
ролей NCP-22. `tdd-workflow` воспроизвёл первый старт без proof в
PostgreSQL и использован для проверки отказа после 0067. Независимое
read-only review по `security-reviewer`, `code-reviewer` и
`database-reviewer` проверило lock order, ACL и сроки. По findings
закреплены верхняя граница lease и тест двух конкурирующих транзакций.
[Ревью](reviews/S23_WORKER_START_ISSUANCE_REVIEW.md).

## G03 · S23 · ADR-194

`planner` и `architect` сопоставили версию назначения с хешем входа,
совместимостью Outbox и replay. `tdd-workflow` использован для допуска
Plan v2 в PostgreSQL. Два независимых read-only review по
`security-reviewer`, `code-reviewer` и `database-reviewer` проверили
Go, SQL ACL и привязку Run. По findings добавлены ограничение Worker
dispatch до Plan v2, проверка upgrade с существующими v1 назначениями
и повтор Start v2 после потери ответа. [Ревью](reviews/S23_PLAN_WORKFLOW_MAJOR_REVIEW.md).

## G03 · S23 · ADR-193

`planner` и `architect` сопоставили NCP-22 с закреплёнными схемами Go
и Python SDK. `tdd-workflow` применён к расписанию, выдаче и ответам.
Независимое read-only review по `security-reviewer`, `code-reviewer` и
`database-reviewer` выявило семантику outage, пустой heartbeat envelope
при failure и обновление smoke для старта SDK. Правки покрыты тестами Go
и PostgreSQL. Перед штатным включением требуется защита вывода task
token из Rust SDK при гонках. [Отчёт](increments/S23_worker_run_lifecycle_langgraph_REPORT.md).

## G03 · S23 · ADR-192

`planner` и `architect` использованы через отдельный read-only анализ
native command matrix, Worker polling и совместимости Plan histories.
Независимые blind-first ревью Backend diff применили компетенции
`security-reviewer` и `database-reviewer` к Policy binding, FORCE RLS,
сериализации issuance и подтверждению Result. Найденные ошибки
обработки повторов и audit scope исправлены в 0063–0064. Тестовые
фикстуры отделяют real PostgreSQL от синтетических данных Policy/Gate.
[Доказательства и ограничения](increments/S23_worker_run_lifecycle_langgraph_REPORT.md#adr-192--допуск-и-выдача-worker-activity).

## G03 · S23 · G-134

`tdd-workflow`, `python-testing` и `verification-loop` применены к
системной инструкции Worker и существующему валидатору evidence.
Регрессионный тест сначала выявил отсутствие правила в запросе модели,
затем проверил, что инструкция использует классификации из валидатора.
Общее независимое review остаётся в приёмке S23. [Отчёт](increments/S23_worker_run_lifecycle_langgraph_REPORT.md).

## G03 · S23 · NCP-22 вариант A

Применены проектные инструкции `tdd-workflow`, `python-testing` и
`verification-loop` для роли, nonce и миграции. Независимые
`security-reviewer` и `database-reviewer` проверили ACL, FORCE RLS, replay,
expiry, provisioning и обратное членство. Замечания учтены и повторно
проверены. [Ревью](reviews/G03_WORKER_BACKEND_ROLE_REVIEW.md).

## G03 · S22/S23 · локальный допуск и отмена

`planner` и `architect` применены при выборе локального среза допуска и
разборе границы полномочий. `tdd-workflow`, `python-patterns` и
`python-testing` использованы для PostgreSQL RED/GREEN. `verification-loop`
применён к Ruff, mypy, import-linter, pytest, скану секретов и diff.
Отдельные read-only blind-first reviewers применили `code-reviewer`,
`python-reviewer`, `type-design-analyzer`, `pr-test-analyzer`, `architect`
и `security-reviewer`. Найденный старт со старым lease исправлен в 0060.
Проверяющие подтвердили исправление и выявили недостающую нормативную
границу для production wiring. Claude slash commands не запускались.
Полный G7 группы ожидает общей композиции. [Ревью](reviews/G03_WORKER_FIRST_START_REVIEWS.md).

## G03 · S22 · детерминированная агрегация

Read-only `planner` и `architect` сверили зависимости, канонические
расхождения и границу отдельного среза S22. Исполнитель применил
`tdd-workflow`, `python-patterns` и `python-testing` к реестру и отказам,
затем `verification-loop` к Ruff, mypy, архитектурным проверкам, тестам
и diff. Независимые code/Python/type/test и security/silent-failure
reviewers проверили конечные хеши и дали APPROVE для агрегатора.
Следующие blind-first code/security проходы проверили SQL, миграции,
историю, lease, серверную проверку схемы и ссылок результата, worker ar2,
checkpoint saver и ошибки Activity. Находки исправлялись в основном diff.
Claude slash commands в Codex не запускались. Полное review группы ожидает
композиции. [Отчёт](increments/S22_readiness_gate_REPORT.md),
[независимое review](reviews/S22_READINESS_AGGREGATION_REVIEWS.md).

## G02 · регрессия проверки cutover

`verification-loop` применён к точному Git diff, локальному cutover и
проверкам CI. Отдельный read-only reviewer применил инструкции `code-reviewer`
и `security-reviewer` к отрицательной проверке plaintext и положительной
проверке mTLS, проверил подключение сценария в Compose и CI.
Результат APPROVE, 0 замечаний. [Evidence](groups/G02_WORK.md#регрессия-проверки-plaintext-при-cutover).

## G02 · техническое закрытие · 2026-11-24

Контрольный список `verification-loop` применён к Linux CI точного SHA,
целевому запуску G-107 и сравнению Git-деревьев после merge. Доказательства
подтвердили готовность технического объёма S17/S20/S21.
[Матрица gates и результаты](groups/G02_WORK.md).

## G02 · подготовка к Linux CI · 2026-11-24

`verification-loop` прочитан и применён как контрольный список перед
доставкой. Проверены манифест локального Ubuntu-среза, результаты
`make pre-pr`, текущий diff, canonical Registry и границы runtime evidence.
Штатный допуск профиля и целевой G-107 остаются открытыми.
Повторное независимое review этого технического среза не запускалось:
совпавший манифест сохраняет границы ранее записанного code/security
review. [Паспорт G02](groups/G02_WORK.md),
[Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · security сборки native Temporal · 2026-11-24

`g02_native_security_review` и `g02_native_code_review` независимо сверили
применимость находок, совместимость версий и официальный Go module graph.
`g02_native_security_review` восстановил альтернативные locks из архива,
сверил хеши Go SumDB и потребовал доказать фактический охват бинарника
сканером. Основной исполнитель добавил обязательную проверку инвентаризации,
проверил отказ на исходном артефакте и пересобирает образ с обновлениями.
[Отчёт S20](increments/S20_project_epic_intake_manager_REPORT.md).

## S20/S21 · репетиция перехода и Manager · 2026-11-24

`protected_wiring_plan` применил planner и Python integration testing к
трем фазам stock/native/stock. `protected_wiring_review` независимо проверил
изоляцию и охват. `g02_native_security_review` применил security checklist
к полномочиям model/context и отдельно проверил границу mTLS/ar2 и v0.5.
`proactive_delivery` реализовал раздельные seeks и измеримую проверку
PostgreSQL. `g02_native_code_review` подтвердил их семантику и исследовал
безопасную изоляцию общего тестового стека. Основной исполнитель применил
`verification-loop` к build/trust, Ruff, mypy, runtime tests, secret scan
и рабочему diff. [Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · защищённая композиция и доставка · 2026-11-23

`protected_wiring_plan` применил planner к сети, секретам и последовательности
запуска. Затем реализовал изолированный `init-g02` и проверил режимы файлов.
`proactive_delivery` внедрил ADR-182 и применил `python-testing` к миграции и
авторизации на PostgreSQL. Независимые read-only проверки выявили проблемы
на границах Compose, credential recovery, объёма запросов ленты и интервала
сводки. Исполнитель применил `verification-loop` к pinned builds, сценариям
PostgreSQL/Temporal, secret scan и diff. Фактические результаты и открытые
проверки ведутся в [отчёте S20](increments/S20_project_epic_intake_manager_REPORT.md).

## S20/S21 · native runtime и коммуникация · 2026-11-23

`verification-loop` применён как checklist Linux сборки из pinned source,
проверок Go/Python, PostgreSQL/Temporal regression, secret scan и diff review.
Отдельные blind-first read-only `g02_native_code_review` и
`g02_native_security_review` проверили конфигурацию, build tags, trust/transport,
отзыв в полёте и негативные тесты. Findings устранены и повторно проверены.
Те же роли отдельно применили архитектурный/product анализ уведомлений и
проверку источника доказательств v0.4. Профильное review проверило явный bind
Platform. [Материалы review](reviews/G02_S17_S20_REVIEWS.md).

## G-107 · явный reconciliation allowlist · ADR-180

`python-testing` и `verification-loop` применены к форме trusted config,
legacy compatibility и ограничению post-ACK. Проверены duplicate JSON keys,
orthogonal allowlist/flag cases, PostgreSQL/Temporal Plan и combined native
Manager timeout сценарий. `epic_review` и `epic_security` провели blind-first
read-only review; после исправления трёх замечаний оба дали APPROVE.
[Evidence](increments/S20_project_epic_intake_manager_REPORT.md).

## S20 · раздельный ключ назначенной доставки · ADR-179

`verification-loop` применён к конфигурационной границе и производному
Ed25519-реестру. Изменение ограничено загрузчиком ключа и dev secret
tooling; целевые Compose mounts пока не подключены. Blind-first code и
security review выполнили `epic_review` и `epic_security`; после исправления
keypair upgrade и строгого issuer allowlist оба дали APPROVE.

## S20/S21 · NCP-19 и ADR-178

`verification-loop` применён к SQL-модели, схеме, контрактам
и сетевому сценарию раздельных процессов. Blind-first code и
security review выполнены через `epic_review` и `epic_security`.
Изменения по findings проверены отдельным повторным review.
[Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · доставка ADR-177

`verification-loop` применён к проверке транспорта, быстрому набору,
контрактам и native Temporal. `epic_review` и `epic_security`
выполнили независимые read-only проверки. Повторный Cancel без RPC
и отказ дополнительных credentials покрыты тестами по findings.
[Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · маршрут Outbox ADR-176

`verification-loop` применён к миграции, schema drift, grants/RLS,
совместимости доставки, статической проверке и native Temporal.
`epic_review` и `epic_security` выполнили blind-first code и security
review и подтвердили исправление карантина и replay.
[Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20 · private v5, 2026-11-21

`verification-loop` применён через Ruff, mypy, import-linter, PostgreSQL
upgrade и schema drift, contract validation и native Temporal.
`epic_review` и `epic_security` выполнили blind-first code и security
review и подтвердили исправления SQL-границы. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 · узкая проекция ADR-175, 2026-11-21

`python-patterns` применён к общим SQL-связям двух проекций.
`python-testing` применён к проверке неизменности и изоляции снимков
в PostgreSQL. Независимые `epic_review` и `epic_security` выполнили
code/Python и security review. Тест различения Operation усилен по
finding. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · ADR-174/175, 2026-11-21

Code и security review применены через `epic_review` и `epic_security`.
Проверены активная сессия, MFA, границы RLS, audit и конкурентный replay.
Исправлены гонка отзыва и истечение сессии при ожидании Outbox.
`verification-loop` применён к native, миграциям, grants и policy matrix.
[Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · ADR-171–173, 2026-11-21

`python-testing` и `verification-loop` использованы для регрессии
отмены до ACK, версии проекции и границ группировки. `epic_review`
проверил Python, транзакции и интервалы, `epic_security` проверил
границу отмены. Findings по интервалу исправлены. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S21 · отмена Plan Run после создания задачи · 2026-11-21

`verification-loop` применён к изолированному native Compose, точному
сигналу Outbox, подтверждению результата в PostgreSQL и replay. Проверены
регрессии Plan и Manager HTTP. Изменение ограничено тестовым сценарием и
доказательствами. Review механизмов доставки записано в ADR-168–170.
[Evidence](increments/S21_plan_task_orchestration_REPORT.md).

## S20/S21 · replay исчерпанного Start · 2026-11-21

`verification-loop` применён к реальным PostgreSQL, Outbox и pinned
Temporal. Новый режим меняет только test launcher и сценарий.
Использованы существующие проверенные prepare/Start/binding/replay;
профильные review этих путей зафиксированы в ADR-168–170.
[Evidence](increments/S20_project_epic_intake_manager_REPORT.md).

## S20/S21 · ранняя отмена и допуск Start · 2026-11-21

Два read-only review применили code, PostgreSQL/concurrency и security
компетенции. По их findings запись вынесена из native authority в
tenant Backend, отменённый до допуска intent обрабатывается без RPC.
`verification-loop` применён к schema drift, grants/RLS, Idempotency-Key,
native cancel и replay. [Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · подтверждённый старт · 2026-11-21

`verification-loop` применён к pinned Go, повтору Start на PostgreSQL и
Temporal и контрактным проверкам. Code и security компетенции применены
двумя read-only агентами. Отказ при outage исправлен, два APPROVE.
[Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · точный Cancel и ранняя гонка · 2026-11-21

Code/contract/DB и security review выполнены двумя read-only Codex-агентами.
APPROVE относится к привязанному Run после ACK. Обнаружена блокирующая
гонка до binding. `verification-loop` применён к Go native build, real
PostgreSQL, schema drift, grants/RLS, contracts и replay. Claude slash
commands не запускались. [Ревью](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · Proposal approval и START Outbox · 2026-11-21

`python-testing` и `verification-loop` применены для PostgreSQL/Temporal,
bounded ingress, прохода статических и contract checks. Codex-агенты
`epic_review` и `epic_security` независимо применили code/Python,
contract/coverage и security review. Найденные проблемы ограниченного
чтения, ACL `resultRef` и описания lineage исправлены. Повторные review
дали APPROVE в границах ADR-166/167. Claude slash commands не запускались.
[Evidence](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · запрос проекции Epic и создание PlanVersion · 2026-11-21

Чек-листы `python-patterns`, `python-testing` и `verification-loop` применены
к типизации, красным/зелёным интеграционным тестам и контрольным прогонам.
Два Codex-агента read-only, blind-first применили компетенции
`code-reviewer`/`python-reviewer`/`pr-test-analyzer` и `security-reviewer`.
По замечаниям добавлены provenance Proposal, тесты изоляции, CAS `412`,
точные Policy-правила, повторная аутентификация после stream и audit.
Оба повторных review команды дали APPROVE. Проверка касается среза ADR-165.
Claude slash commands в Codex не запускались. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · пагинация native Workflow Task

В проектном verification-loop использованы Go build/test, статические
проверки и отдельный Compose-прогон. Независимые `code-reviewer` и
`security-reviewer` сверили pinned Temporal, закрыли дефект тестовой
настройки и подтвердили границы полномочий. Review было read-only.
[Evidence](reviews/G02_S17_S20_REVIEWS.md).

## S20 · native Manager Activity timeout после ACK

`verification-loop` применён к реальному timeout, точной History и
сверке аудита. Независимое `go-reviewer` проверило изоляцию режима,
реальный ACK, идентификаторы события таймаута и приватность истории.
Уточнения по assertions внесены, scope одобрен. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · защищённая доставка отказа Activity → Workflow

Применены `tdd-workflow` и `verification-loop` к исчезавшему сбою Plan.
Независимые `go-reviewer` и `security-reviewer` в read-only режиме проверили
порядок RPC checks, совместимость закреплённого SDK, исторический receipt,
очистку payload и границы evidence. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · сверка доменного эффекта после ACK · 2026-11-20

`tdd-workflow`, `postgres-patterns` и `verification-loop` применены к
доменным сценариям, блокировкам, аудиту и прогону real Temporal/PG. RED
выявил отсутствие пост-ACK обработки страницы. Независимые code и
security reviewers проверили requeue/ACK, version fencing, audit RLS и
atomicity. [Результаты](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · наблюдение статуса активного Run · 2026-11-20

`tdd-workflow`, `postgres-patterns`, `verification-loop` применены к scope
запроса, fail-closed допуску, миграции 0048 и проверкам upgrade/drift. RED
зафиксировал отсутствие подписанного действия, GREEN подтверждён через
PostgreSQL. Два независимых reviewer проверили Python, Go и SQL. Найденные
redirection/expiry cases закрыты и перепроверены.
[Review](reviews/G02_S17_S20_REVIEWS.md).

## S20/S21 · общий guard утверждения · 2026-11-20

`python-testing` и `verification-loop` применены к PostgreSQL регрессиям
авторизации, срока действия, хэша и SoD. Независимые `code-reviewer` и
`security-reviewer` подтвердили сохранение поведения общего guard и
отметили границы exact Policy и отсутствующего продуктового producer Plan.
[Результаты](reviews/G02_S17_S20_REVIEWS.md).

## S20 · подписанный Manager input v0.4 · 2026-11-20

- Инструкции `python-patterns`, `python-testing` и `verification-loop`
  применены к strict parser, exact Run и существующим real TLS/PG fixtures.
- Независимые `code-reviewer` и `security-reviewer` проверили diff. LOW по
  максимальному Unicode payload и непустому ответу закрыты расширением
  конечного лимита и fixture-тестом. [Review](reviews/G02_S17_S20_REVIEWS.md).

## G02 · S21 consumer и потерянный ответ Start · 2026-11-20

- Инструкции `python-patterns`, `python-testing`, `tdd-workflow` и
  `verification-loop` использованы для consumer, tenant, идемпотентности
  и сбоя Start. RED подтвердил отсутствие обработчика страницы, GREEN
  проверен на целевых сценариях PostgreSQL и Temporal.
- Независимое code review выявило откат целой страницы при deadline и
  недосчёт метрики. Security review выявило смешение допусков Manager/Plan
  и отсутствующий audit подготовки. Все замечания этого среза устранены.
  [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 · сети Compose и повтор Outbox · 2026-11-20

- Инструкции `go-reviewer`, `security-reviewer` и `verification-loop`
  применены к конфигурации межсервисного транспорта, отказу отметки доставки
  и сравнению истории Run и результатов.
- Независимые review проверили fencing репозитория, роли DB, выбор
  входящего интерфейса, exact-origin и границы runtime evidence.
  Добавлен отрицательный тест origin. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 · private ar2 и PostgreSQL verify-full · 2026-11-20

- Применены инструкции `go-reviewer`, `security-reviewer` и
  `verification-loop` к Compose mounts, проверке CA/hostname, startup guard,
  scoped DB roles и runtime evidence.
- Независимые code и security review выявили риски UID/GID и доступа
  native к данным тестового runner. Исправлены standalone Compose, разделение
  контейнеров и mounts, проверка эффективной конфигурации и права UID.
  [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 · восстановление Run в тестовом Compose · 2026-11-20

- Применены `go-reviewer`, `security-reviewer` и `verification-loop`
  к закреплённой Go-сборке, сетевой изоляции, воспроизводимости
  restore/restart и проверке доказательств.
- Независимые code и security review проверили lifecycle, приватные файлы,
  полномочия импорта, доступ проверяющего к ключам и точность evidence.
  Исправления проверены повторным review. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 · PostgreSQL и internode mTLS · 2026-11-20

- Локальные инструкции `go-reviewer` и `verification-loop` применены к
  изоляции test binary, отрицательным сценариям и проверкам Go/Python/Temporal.
- Независимое read-only code review проверило очистку fixture, запись visibility
  и диапазон портов. Security review проверило сетевые границы, два CA и
  обнаружило возможность DSN override. Замечания закрыты валидатором,
  изоляцией PostgreSQL и тестами. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 · Linux-сборка native Temporal PoC · 2026-11-20

- Применены `go-reviewer` и `verification-loop` для плана проверки Go build,
  закреплённых входов, статической линковки, transport и отказов запуска.
- Два независимых read-only review проверили build provenance, source/lock
  hashes, UID, loopback, mTLS и диагностику. Уточнены `/scratch`, OCI metadata,
  startup guards, offline-компиляция и `passwd/group` для CGO-free старта.
  [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 / G-107 · планировщик сверки до ACK · 2026-11-20

- Применены `python-patterns`, `python-testing`, `tdd-workflow` и
  `verification-loop` для Backend lifecycle, конфигурации и тестов. RED
  подтвердил отсутствие scheduler, GREEN проверен на целевых тестах и быстром слое.
- `code-reviewer` / `python-reviewer` обнаружил сброс прогресса на timeout.
  Независимый `security-reviewer` выявил остановку scheduler при неизвестном
  SDK status и пробел native evidence. Исправлены курсор, typed Describe и
  ожидание завершённого span. Оба повторных review APPROVE.
- Применены штатные pytest и `make`, без имитации Claude slash-команд.
  [Review](reviews/G02_S17_S20_REVIEWS.md), [тесты](increments/S20_project_epic_intake_manager_REPORT.md).

## S20 / G-107 · native Describe до ACK · 2026-11-20

- Корневой исполнитель применил `python-patterns`, `python-testing`,
  `tdd-workflow` и `verification-loop` для нового signed action, миграции,
  ревизии snapshot и фактической native проверки. DB и contract RED отработали
  по ожидаемой причине, после исправлений зелёные.
- Независимые `code-reviewer` / `python-reviewer` и `security-reviewer` сверили
  Go authorizer, ar2, SQL/ACL и контракт. Оба нашли пропущенный signed action
  уровня MEDIUM. Enum и conformance тест исправлены. В тест добавлен отдельный
  отказ после committed revocation. Открытых CRITICAL/HIGH/MEDIUM в срезе нет.
- Использованы Go, штатные `make` и pytest. Для общей приёмки S20 сохраняется
  полный набор ролей и gates промпта. [Review](reviews/G02_S17_S20_REVIEWS.md).

## S20 / G-107 · пакетная сверка до ACK · 2026-11-20

- Корневой исполнитель применил `python-patterns`, `python-testing`,
  `tdd-workflow` и `verification-loop`. Выбор курсора проверен против поведения
  изменяющейся выборки, тест подтвердил RED и GREEN на PostgreSQL, общий
  быстрый слой и целевые PostgreSQL/Temporal проверки прошли.
- Независимый агент `code-reviewer` / `python-reviewer` проверил keyset,
  границы транзакций, CAS, поведение повтора и тесты. APPROVE, 0 findings.
- В повторном проходе `pr-test-analyzer` проверил отдельный `QUEUED`, соседний
  проект одной организации и интеграцию страницы с Temporal. APPROVE.
- Независимый `security-reviewer` проверил tenant isolation, allowlist,
  точный Run, повторный scope check, audit и обработку неопределённости.
  APPROVE для внутреннего среза. Верхняя граница страницы относится к
  доверенной конфигурации будущего планировщика.
- Использованы репозиторные `make` и pytest. Claude slash-команды не
  вызывались. Полный набор ролей S20 проверяется при общей приёмке.
  [Review](reviews/G02_S17_S20_REVIEWS.md), [evidence](increments/S20_project_epic_intake_manager_REPORT.md).

**G02 S20/S21, 2026-11-18.** ECC planner/architect подготовили порядок
внутренних срезов, DAG и точные границы полномочий. Независимый
code-reviewer/Python/database/test reviewer проверил записи, DDL, grants и
негативные сценарии. Security/silent-failure reviewer проверил ar2, TLS PoC,
seal вложений, историю Activity и отмену. Исправлены привязка к immutable event,
сериализация исключений, контроли запросов и correlation аудита. Python/testing,
TDD и verification применены как прочитанные инструкции к целевым тестам.
Отдельное runtime review после соединения ещё предстоит, Claude slash
commands не выполнялись. [Review](reviews/G02_S17_S20_REVIEWS.md)

## SLICE-01 — 2026-11-18

| Роль | Фактическая работа | Результат и независимость |
|---|---|---|
| Root | Scope/интеграция/host composition/native fixture, реальные tests/model calls; прочитанные planner/python-testing/verification-loop checklists | Успешный V3; исполнял проверки, не выдавал личные approvals |
| slice_budget_transport | Автор ledger/tests; отдельный read-only security/database review чужих host/producer/owner/requirements/MFA | 83 ledger tests; final APPROVE/open0 на чужом source |
| slice_runtime_plan | Автор relay/tests; read-only architecture/Python/requirements/ledger/host review; полное чтение45startupfiles | 62 relay tests; final delta APPROVE, свои файлы не утверждал |
| slice_requirements_design | Автор requirements/prompts/owner/capture/совместимости MFA и tests; read-only review чужих ledger/relay | Auth/PG/capture/JSON/grounding regressions; свои изменения проверены другими |

Review исправил конкретные дефекты: missing freeze/schema/image binding, потерю
диагностики, live-controls race window, runtime drift во время human review,
JSON-escaped secrets до quarantine, неполную схему промпта и line offset.
V3 validators остались строгими; actual response не нормализовался для принятия.
MFA helper больше не читает localizeddetail и не повторяет OTP автоматически.

Root final local evidence: V2scope371PASS/35.52s, V3affected87PASS/22.35s,
fast1896PASS/4warnings/15.12s, explicitmypy10PASS, scanner0, helper28PASS/0.12s.
Полный pre-pr и exact Linux CI PASS; PR34 merged. Реальные SLICEcalls6, известный
консервативный расход0.0032058USD; роли/review не подменяют эти факты.
[Отчёт](increments/SLICE-01_requirements_experiment_REPORT.md), tooling/live evidenceV1–V3.

Ранний preflight147tests+19disabled-relay checks и MFA resume20tests сохранены в
отдельных evidence, это исторические исполнения с прежними hashes. Авторы не
подменяли независимое review. Native Claude agents/slashcommands/hooks, независимый
продуктовый WorkerQA, semantic quality и production certification не имитировались.

## G156 / ADR141 — observed product wiring и полный human approval path

Root восстановил действующее поручение/known draft, применил прочитанные локальные
python-testing и verification-loop как checklists (behavioral RED→GREEN, scope,
evidence), реализовал fixes/CLI/PG tests и интегрировал. `activation_scope` сначала
отдельно read-only planner/architect анализировал минимальное закрытие missing
profile activation, затем написал только profile_approval.py и его unit tests;
свои файлы не ревьюировал. Новых stages/framework/roles/grants не предложено.

`observed_general_review` — отдельный blind-first code/Python/architecture и
silent-failure source review; `observed_security_review` — независимый security/
database/authorization/locks/replay/path/redaction review. Два final APPROVE/open0,
findings и source hashes — [протокол](reviews/G02_OBSERVED_APPROVAL_REVIEWS.md).
Проверяющие не выполняли runtime; root исполнил actual PG10 observed +21 approval,
pure50 observed +32 approval/CLI; fast1538PASS/4warnings. Full final gates/evidence
уточняются в [текущем отчёте](increments/G02_identity_admission_operator_REPORT.md).
Native Claude slash commands/hooks, product QA и человеческое approval не заявлены.

Закрыты reverse SSE durable block, final reauthorization, Settings composition,
second APPROVED, invalid candidate, unsafe getpass fallback и ошибочные reason-code
assertions. Source review не заменяет Linux CI/live timeout/human acceptance.

## G156 / ADR140 и конечная candidate composition,2026-11-18

Root — author identityoperator/DDL/tests/integrator/runtime operator;
python-testing/verification-loop прочитаны как checklists. executor_plan отдельно
planner/architect+general/Python/database review root executor, затем автор только
candidate_launch.py+unit tests; себя не ревьюировал. executor_normative отдельно
normative reconnaissance+security/architect/silent-failure review обеих реализаций;
launch_general отдельно blind-first general/Python/pr-test review launch.
Native commands/hooks/productQA/human approval не имитируются.

MEDIUM inherited EXECUTE/SQLNULLgeneration и LOWFK исправлены до successfulapply;
owner parameterSET отдельно source-reviewed после полного firstattempt rollback.
Оба finalreview executor APPROVE/open0, finaltiny snapshotformat/catalogue delta
sourceAPPROVE; launch два APPROVE/open0. Root actualjointPG306PASS/fast1434PASS,
authorlaunch22purePASS; [executor](increments/G02_identity_admission_operator_REPORT.md),
[review](reviews/G02_IDENTITY_OPERATOR_REVIEWS.md), [launchreview](reviews/G02_CANDIDATE_LAUNCH_REVIEWS.md).
Fullpre-pr/LinuxCI/realprovider не подменяются source verdict. По уточнению владельца
завершается весь MVP-допуск, промежуточный report не конец текущего поручения.


## G156 / ADR139 — authenticated owner identity-review,2026-11-18

Root — единственный author/integrator/runtime operator; python-testing/verification-
loop прочитаны как checklists (TDD/evidence/scope). `owner_plan` — отдельный read-only
planner/architect, затем general/Python/database/pr-test source review;
`owner_normative` — normative reconnaissance, затем independent security/architect/
silent-failure source review. Native Claude commands/hooks/productQA не имитируются.

Два MEDIUM (session expiry during fence wait, factor/session lock inversion) исправлены,
второй воспроизведён actualPG RED locktimeout. Добавлены real waiter/reset interleave,
active subject change, session/policy staleness и lossless full numeric snapshot.
Оба finalsource APPROVE/open0/4hashes; reviewers не запускали tests/runtime и не
читали author report до выводов. Root newPG42PASS/joint187PASS,unit9PASS,
contracts22PASS; fast/final commands — в [отчёте](increments/G02_owner_review_binding_REPORT.md),
[протокол](reviews/G02_OWNER_REVIEW_REVIEWS.md). Материал review не human approval,
G156/pre-pr/LinuxCI/live/SLICE pending. Обязательные роли bounded seam покрыты;
готовность будущего privileged executor не проверяется текущим source verdict.

## G156 / ADR138 — admission lifecycle fence, 2026-11-18

Root — единственный автор/интегратор/runtime operator; прочитанные python-testing
и verification-loop как checklists. Отдельные read-only admission_plan
(planner/architect, затем general/Python/database/pr-test source review),
admission_normative (canonical/current addenda/Registry/ref/manifest reconnaissance),
lifecycle_security (blind-first security/architect/silent-failure review).
Авторы и reviewers различны; native Claude hooks/commands/productQA не имитируются.

Оба actual DDL reviewers APPROVE до first apply; final4hash/source/test/snapshot
APPROVE/open0. Note о пустом old history закрыт populated receipt/audit fixture.
Root исправил test-only rollback teardown, повторил full scoped suite; finalPG111PASS,
fast1419PASS/4warnings,mypy196/15importsKEPT,contracts22PASS.
[Отчёт](increments/G02_admission_lifecycle_fence_REPORT.md), [протокол](reviews/G02_ADMISSION_LIFECYCLE_REVIEWS.md).
Source review не human approval/runtime reviewer execution; fullG156/live/CI pending.

## G156 / ADR137 — configuration integrity2026-11-18

`config_integrity_plan`: отдельные planner/architect actualsource analysis, затем ограниченное авторство только3path Go patch/tests, gofmt; runtime не запускал, не reviewer себя. Root: build/launcher/Python/sourcebinding/native fixtures/integration/docs, прочитанные python-testing/verification-loop как checklists. Два отдельные blind-first read-only `bifrost_audit_review` (general/Go/Python/test) и `bifrost_isolation_security` (security/Go/architect/silentfailure); .claude/agents/go-reviewer instructions применены, native slash commands/hooks/productQA/human approval не имитировались.

Исправлены MEDIUM typed SQLite collision и proxy-health spoof, LOW sticky-restoration evidence; оба finalsource APPROVE/open0/15hash0mismatch, tiny Cmd/env-i-restoration deltas отдельно APPROVE. Reviewers не запускали Go/Docker/tests, execution — root. Normal/raceGo8parents+42subPASS,vet0; staticcheck unavailable; fast1419PASS/4warnings,mypy195/15imports; build/proofPASS/newnative12PASS/final104.20s,legacy65PASSизjointс1testfixturefailure(исправлен/повторnew12). NoSQLexceptions, source-only verdict не заменяет wholeG156/pre-pr/LinuxCI/live/human. [Report](increments/G02_candidate_configuration_integrity_REPORT.md), [review](reviews/G02_CONFIGURATION_INTEGRITY_REVIEWS.md). Владелец просит после документов остановиться, G02 NOT_STARTED.

## G156 / ADR136 — native config/isolation audit2026-11-18

Root: planner/architect scope по existing interfaces/pinned source; явно прочитанные `python-testing` и `verification-loop` как checklists реальных fixtures/regression/evidence. `contract-first` прочитан для оценки применимости: public/wire contract не меняется, новой schema machinery нет. Два отдельных blind-first read-only agents `bifrost_audit_review` (general/Python/test) и `bifrost_isolation_security` (security/architect/silent-failure) проверили чужие4codefiles до авторского отчёта. Исправлены MEDIUM provider envelope/direct-key opt-in; final delta/mount-order reviews APPROVE/open0. Runtime принадлежал root, reviewers не запускали tests/Docker и не подменяли human acceptance.

Native6PASS/final7.18s,host78PASS/RED1 доfix,fast1390PASS/4warnings,mypy194/15importsKEPT. Actual audit подтвердил OPEN effective-config integrity: admin меняет live/SQLite при unchangedfile/inspect; pass reproduction не означает security acceptance. Mounts-order canonicalization устраняет false-refusal с сохранением всех полей. Нативные slash commands/hooks не запускались, live/pre-pr/LinuxCI/весьG156 не объявлены выполненными. [Report](increments/G02_bifrost_effective_isolation_REPORT.md), [review](reviews/G02_BIFROST_ISOLATION_REVIEWS.md).

## G156 / ADR136 — development host,2026-11-18

`host_plan`: отдельное read-only planner/architect исследование actual interfaces/ADR133–135, затем только candidate_host.py/test_candidate_host.py (прочитанные Python patterns/testing/TDD), RED missing module→GREEN77PASS; автор не reviewer. Root применил integration/Python/TDD/doc-updater checklists: source binding RED5→GREEN5, explicit resource/claim composition, read-only account query, accounting-only standalone factory, tests и контекст. Native Claude commands/hooks не запускались.

`host_python_review`: отдельный blind-first read-only general/Python/database/pr-test-analyzer; `host_security`: отдельный blind-first read-only security/architect/silent-failure всех boundaries. Исправлены root/NNPfalse, boundedstdout, local drift during awaits, Git redirects/hooks/signing, provider-shaped virtual key, checkout/Docker-path/prod guards и gaps control lifecycle tests; finalAPPROVE/open0. Авторы не присваивают себе независимое review. Reviewers только source/AST/Ruff/read-only smoke, не DB/runtime. Rootfast1389PASS/4warnings,mypy194/15KEPT; actualPG22PASS;finalaffected142PASS. [Evidence](increments/G02_candidate_development_host_REPORT.md), [review](reviews/G02_DEVELOPMENT_HOST_REVIEWS.md). Непроверенные live topology/mutable effective SQLite/admin config/provider/human gates не закрыты review; G156IN_PROGRESS,G02NOT_STARTED.

## G156 / ADR135 — SDK metadata integrity и candidate build,2026-11-18

ECC go-reviewer/architect/security/test-analysis применены как прочитанные инструкции и отдельные ограниченные задания. g02_prerequisite_plan автор patch/Go tests, pinned Go runtime; g02_python_contract_review независимый Go/code/test reviewer SDK, одновременно автор separate build/fixture (свои файлы исключены из verdict); g02_scope_security_review независимый read-only security/Go SDK/build reviewer. Root architect/integration/doc-updater/checklists + source inspection build. Native Claude commands/hooks/Go agents не подключались. Golang-testing skill файла в `.claude/skills` нет; компенсация доступным go-reviewer/behavioral TDD/race/vet/отдельными reviewers. Staticcheck отсутствует и не устанавливался.

SDK initial HIGH duplicate declarations и MEDIUM metadata-to-wire/mixedfamily bypass исправлены; два final APPROVE/open0 на exact ec453… . Behavioral RED исходного SDK3presence subFAIL; final normal/race11parents+134subPASS,vet2packages exit0,4locks unchanged. Source Git sparse/1452files/snapshot hash проверен; actualbuild/fixture NOT VERIFIED. Security build review выявил3MEDIUM (promisor freshfetch/Git env redirect/actual binary SHA), послеfixes/review CLOSED, два final source APPROVE/open0. Pure14passed, fresh scripted source acquisition PASS. Общий runtime передан от SDK автора build автору после cleanup, cold image build/provenance PASS278.63s. Actual fixture auth/control outcome MEDIUM gaps исправлены, два final source APPROVE/open0; pure14PASS, actual32PASS(24patched+8official,27deselected),35.70s. Временный runtime очищен/освобождён, owncache retained, по просьбе владельца работа остановлена до новой команды. Modelcalls/spend0, mainstack/officialimage не менялись. [Отчёт](increments/G02_bifrost_candidate_patch_REPORT.md), [review](reviews/G02_BIFROST_PATCH_REVIEWS.md). G156/SLICE/G02 не разблокированы.

## G156 / ADR134 — candidate boundary, native compatibility и runner, 2026-11-18

Применены architect/contract-first/TDD/Python/database/testing/security/silent-failure компетенции. `g02_prerequisite_plan` автор control/runner, `g02_python_contract_review` автор codec/probe/actual-Bifrost fixture; root автор client/relay/TLS/shared schema и интегратор. General cross-review только чужих файлов, отдельный `g02_scope_security_review` blind-first read-only по всем boundaries. Авторы не объявляются reviewers своих компонентов. Native slash commands/hooks не запускались. Root повторно прочитал doc-updater/verification-loop как checklists для context/evidence/ссылок/секретов; формальный набор каталога не запускался.

Исправлены contradictory settlement facts, split/interleaved secret export, TLS-file modes, known-VK echo, source discovery/bounds и malformed JSONL fd/flock; final security delta APPROVE/open0. Fast1281passed/4warnings,mypy191files,15importsKEPT; runner43passed с14realPG. Actual official Bifrost/fake upstream8passed **включает отказ на потере terminal fingerprint**: это открытый compatibility blocker, не SSE readiness. Primary-source SDK investigation использует только generic upstream URLs, без project data; SDK patch не применялся. Portable fixture own-image build и21cases PASS; independent security re-review закрыл MEDIUM pre-check ignorefile read, open0. Main stack/секреты/modelcalls не затронуты; Docker/PG по очереди. [Отчёт](increments/G02_candidate_egress_preparation_REPORT.md), [review](reviews/G02_CANDIDATE_EGRESS_REVIEWS.md). Full pre-pr/Linux CI и G156/live/profile acceptance не заявлены, G02 NOT_STARTED.

## G156 / ADR133 — ledger и независимое review, 2026-11-17

Отдельный g02_prerequisite_plan выполнил actual-code план и ограниченное авторство новых0024/poc_budget.py/mainPGtests; TDD RED missing module, затем real PG34passed. Root добавил отдельные process/restore cases, интеграцию/catalogue/snapshot и получил40PGpassed/fast957/actual drift-upgrades6. Mypy182files0issues,15importcontractsKEPT. Backend host/product gateway не подключены, calls/spend0.

Независимые blind-first read-only g02_python_contract_review (database/Python/code/tests) и g02_scope_security_review (security/code) проверили DDL до первого apply, frozen hash, модуль и обе тестовые дельты, final APPROVE/open0. Исправлены MEDIUM balance snapshot race и LOW malformed reason; owner/money authority не расширена. Авторы и reviewers различны, reviewers не запускали runtime и не читали author report до выводов. [Отчёт](increments/G02_flash_paid_ledger_REPORT.md), [review](reviews/G02_PAID_LEDGER_REVIEWS.md). Native Claude commands/hooks не запускались.

Security reviewer отдельно применил architect/silent-failure analysis будущего sole-egress A/privateTLS backendclaim vs B/offline signedpermit. Рекомендован A, выявлен replay reuse bodyhash; до apply добавлен permanent UNIQUE и future synthetic marker inside body. Это [read-only план§6](groups/G02_FLASH_ADMISSION.md#6-следующий-candidate-egress-seam-ограниченный-технический-план), PROPOSED/NOT_IMPLEMENTED/NOT_SECURITY_ACCEPTED, без Docker/modelcalls/внешней передачи projectdata; не заменяет ADR129 product enforcement.

## G156 / ADR132 — persistence, migrations и failure semantics, 2026-11-17

Отдельный `g02_prerequisite_plan`: planner/architect actual registry/IAM/persistence, затем ограниченное авторство0020/admission.py/PG tests. Root: integration, forward0021/22, migration/process/logical restore cases, snapshot и shared legacy gates. Использованы прочитанные database/Python/testing/security ECC instructions; native slash commands/hooks не запускались. Независимые blind-first read-only `g02_python_contract_review` (database/Python/code/tests) и `g02_scope_security_review` (security/code) оба final APPROVE/open0 после исправления pending generation barrier, restore CHECK и уточнения evidence. Reviewers не запускали Docker/runtime и не являются авторами проверяемых файлов.

Реальные targeted PG32passed; backend-check ruff0/mypy178files0issues/import15KEPT; full backend1901passed/3legacy failures, после обновления точных expectations affected+drift/upgrade11passed. Полный backend green, pre-pr/Linux CI не заявлены. [Отчёт](increments/G02_model_admission_persistence_REPORT.md), [протокол](reviews/G02_MODEL_ADMISSION_REVIEWS.md). Последующий0023 получил отдельные pre-apply и final database/Python/security APPROVE/open0; real PG56cases выполнил ограниченный автор, root выполнил fast957/actual drift-upgrades7 и вручную просмотрел snapshot271add/1deletion. Его code/evidence не засчитываются историческим0022review автоматически. Полный G156 и подготовка NOT VERIFIED, G02 NOT_STARTED до нового согласия.

## G02 / ADR131 — делегированный выбор и реализация0.2, 2026-11-17

`g02_prerequisite_plan` отдельно применил planner/architect read-only к концепции AI RES/DOC076§3.1/ADR128: обязательный expected fingerprint VALUE в scope, candidate ABSENT/NULL сохраняются, точные live values/profile не утверждены; поиск consumers подтвердил отсутствие runtime wiring. Root применил прочитанный TDD-workflow как checklist RED→GREEN (без ECC checkpoint commits/coverage-порогов вместо правил AI RES), сам изменил parser/test и создал schema0.2, историческую0.1 сохранил. RED5failed, GREEN121passed; verification-loop/doc-updater — scope, diff, версия, контекст. Нативные Claude commands/hooks не запускались.

Отдельные blind-first read-only `g02_python_contract_review` (Python/code/test/type) и `g02_scope_security_review` (code/security) проверили фактическую дельту до авторского отчёта: оба APPROVE/openfindings0. Security reviewer сам выполнил read-only schema/positive match+7negative smoke,exit0; другому reviewer запуск не приписывается. Planner не подменяет независимые review и human approval. Runtime/PG review не заявлены: в этой дельте их нет. Применимые проверки: fast957passed/4warnings,ruff0,mypy174files0issues,15contractsKEPT; contracts6/6+22passed; prompts40/0,secrets0,diff0,exit0. [Текущий отчёт](increments/G02_flash_admission_preparation_REPORT.md), [протокол](reviews/G02_FLASH_IDENTITY_REVIEWS.md). Полный G156/G02 NOT VERIFIED; живой профиль не включён.

## G02 / G156 — подготовка и первый отключённый срез, 2026-11-17

Отдельный `g02_prerequisite_plan` применил planner/architect read-only к текущим ADR128/129, DAG и фактическим llm seams; затем получил ограниченное авторство новых observed_identity.py/schema0.1/tests. Прочитанные python-patterns/python-testing/tdd-workflow/contract-first использованы как checklists; фактический RED missing-module exit2, затем targeted245passed (108new), scopedruff/mypy0. Он не reviewer своего кода. Root применил doc-updater/verification-loop к источникам, сохранности29initialfiles, paid plan, статическим проверкам и контексту; общие официальные provider docs без передачи проектного содержимого.

Отдельный `g02_scope_security_review`: blind-first/read-only code/security по плану/границам и затем actual3files, APPROVE/findings0; независимый read-only smoke3positive+8negative exit0. Отдельный `g02_python_contract_review`: blind-first/read-only Python/code/test/type разбор parser/schema, обязательный providerRequestRef и semantic-schema note исправлены; finalAPPROVE/openfindings0. Документационный earlyAPPROVE не выдаётся за review кода. Native Claude commands/hooks не запускались; runtime QA Worker/human acceptance не заменены. DB/runtime review не заявлены, их scope пока не реализован; они сохраняются для durable/transport фазы.

Root `make pre-push-fast` exit0: ruff0,mypy174files0issues,15importcontractsKEPT,944passed/4warnings/0failed/skipped; contracts-check6/6,contracts-test22passed. Полный pre-pr/LinuxCI/runtime/DB не выполнялись в промежуточном срезе, G156/G02 NOT VERIFIED. [Отчёт](increments/G02_flash_admission_preparation_REPORT.md), [review](reviews/G02_FLASH_IDENTITY_REVIEWS.md), [паспорт](groups/G02_WORK.md).

## G01 / S19 — 2026-11-17, выполнение

Отдельный `s19_plan`: planner + tdd-guide/pr-test-analyzer для плана; затем ограниченное авторство pure manifest/tests (python-patterns, python-testing, tdd-workflow как прочитанные checklists) и passport/ADR. `g01_architecture`: read-only нормативная разведка/architect, затем ограниченное авторство module-owned metadata readers, platform port, composition и их PG tests. Эти авторы не считаются независимыми reviewers своего кода. Root: TDD service/migration/negative suites, существующие команды Make/CI и verification-loop checklist; нативные Claude slash commands/hooks не запускались.

Отдельные blind-first/read-only `s19_review` (code-reviewer/python-reviewer/architect/pr-test-analyzer/type-design-analyzer), `s19_security` (security-reviewer/silent-failure-hunter), `s19_database` (database-reviewer/silent-failure-hunter, без Supabase). Initial findings: duplicate-ref integrity, failure audit и lock inversion; исправления и финальная дельта рассмотрены, openfindings0, APPROVE. Обязательные компетенции покрыты отдельными заданиями/checklists; команды /plan, /code-review, /python-review, /quality-gate, /test-coverage не объявляются нативно выполненными. Coverage-порог не заменяет DoD; pytest-cov отсутствует в lock, новую зависимость ради метрики не добавляли. [Review](reviews/S19_IMPLEMENTATION_REVIEWS.md), [report](increments/S19_context_package_versioning_REPORT.md).

## История исходного документирования групп ADR124 — 2026-11-17 (до G01/ADR127)

Документирование принятого владельцем подхода, без запуска продуктовых этапов. Отдельный read-only `parallel_plan` применил `planner` к DAG S17–S39, готовности S19/S35 и конфликтам Compose/runtime; результат — зависимости и кандидаты независимой работы. Root прочитал `doc-updater`/`verification-loop` и применил как checklists scope, источников, ссылок, статусов и секретов. Отдельный `group_review` применил `code-reviewer` blind-first/read-only к фактическому diff и новым файлам: APPROVE, findings 0; сценарии одного инкремента/группы/блокера/нескольких окон/остановки пройдены. Evidence, команды и неприменимость продуктовых suites — [DEVELOPMENT_GROUPS.md §7](DEVELOPMENT_GROUPS.md#7-проверка-документирования). Нативные Claude commands/hooks, продуктовый QA Worker и human approval не имитировались; пробелов обязательного набора узкой docs-задачи нет.

## Постоянный процесс Codex — 2026-11-17

Дополнение по отдельному поручению устранить Caddy CI blocker: `verification-loop` применён как checklist точного scope/registry comparison/digests/static/fast-tests/CI. Повторные отдельные blind-first reviewers `process_review` (`code-reviewer`) и `permission_review` (`security-reviewer` + evidence checklist) проверили однострочный index pin и неизменность Linux artifacts; оба APPROVE/0 findings. Тест на конкретное значение digest не добавлялся; существующие validators и новый CI сохраняются. Evidence/команды/counts/неудачная sandbox/LibreSSL попытка — завершающий раздел [отчёта](reviews/CODEX_PROCESS_REVIEW.md).

Окончательный выбор официального release variant `2.11.9-alpine` повторно проверен теми же двумя независимыми read-only reviewers blind-first: все 7 Linux descriptors и 7 attestations прежние, Windows исключены из выбранного индекса, поддержка multiarch и gates сохранены; оба APPROVE/0 findings. Успешный промежуточный CI `b02634f` отделён от обязательного нового CI окончательного FROM.

Документационная задача по семи решениям владельца, без запуска продуктового инкремента. `doc-updater` применён основным исполнителем как checklist сверки существующих документов с Git/кодом; `verification-loop` — явно прочитанный checklist применимых проверок (diff/ссылки/secret scan/быстрый слой, без переноса чужих команд или coverage-порога). Skill `openai-docs` прочитан для оценки механизма подстановки инструкций; вывод об усечении основан на фактически полученном reviewer фрагменте, не на обещании универсального лимита клиента.

Отдельные read-only агенты: `process_review` использовал `code-reviewer` + checklist `doc-updater` для независимой согласованности и dry run; `permission_review` — `security-reviewer` + evidence/severity `code-reviewer` для постоянных полномочий и approval границ. Blind-first: первоначальные выводы до авторского отчёта. Один MEDIUM по видимости §10 в автофрагменте исправлен bootstrap-указанием в начале AGENTS; повторная проверка — открытых findings нет. Runtime/API/DB review неприменимы: эти поверхности не менялись. Tests/CI не заменяются ECC; продуктовые статусы не повышены. Evidence, команды, counts и ограничения — [reviews/CODEX_PROCESS_REVIEW.md](reviews/CODEX_PROCESS_REVIEW.md).

ECC 2.2.3 (manual project-local install) — dev-time инструментарий (ADR-007; оценка — `reviews/ECC_TRUST_ASSESSMENT.md`). Иерархия: Registry/нормативные документы → `CLAUDE.md` и `.claude/rules/*.md` → ECC (`.claude/rules/ecc-precedence.md`). ECC agents — инструменты разработки, не Runtime Workers AI RES; не заменяют QA Worker и human approval.

Инвентарь (проверено 2026-11-10): 71 agents, 59 skills, 98 commands в `.claude/`; `.claude/rules/ecc/` (development-workflow, git-workflow, python-patterns); hooks не включены; MCP не подключены; нативных плагинов нет. Проектные `.claude/agents/` или `skills/` AI RES не создавались — потребности нет (существующие покрывают компетенции; пробелы ниже компенсируются процессом).

## 1. Карта компетенций → фактические имена

| Компетенция | Agents | Skills | Commands | Ограничения AI RES |
|---|---|---|---|---|
| Архитектура и планирование | `architect`, `planner`, `code-architect`, `code-explorer` | — | `/plan` | Нормативные решения — только владелец |
| Python / backend | `python-reviewer`, `fastapi-reviewer` (ADR-008), `type-design-analyzer` | `python-patterns`, `error-handling` | `/python-review`, `/fastapi-review`, `/build-fix` | — |
| PostgreSQL / миграции | `database-reviewer` | `postgres-patterns`, `database-migrations` | — | Только Alembic; RLS — transaction-local context, не Supabase |
| API / контракты | — (нет агента) | `contract-first`, `api-design` | — | Cursor pagination, RFC 9457; review — `code-reviewer` + `type-design-analyzer` |
| Temporal / LangGraph | — (нет агента) | `eval-harness` (агентные критерии) | — | Компенсация: `architect` + `silent-failure-hunter` + `python-reviewer` |
| Безопасность | `security-reviewer` | — | `/security-review` (встроенная), `/security-scan` (только с согласия: npm) | Внешние сервисы — с согласия владельца |
| Docker / CI / DevOps | — (нет агента); `build-error-resolver` для сборки | `production-audit`, `verification-loop` | `/quality-gate` | Компенсация: `security-reviewer` + `architect` |
| Тестирование / QA | `tdd-guide`, `pr-test-analyzer`, `e2e-runner` | `python-testing`, `tdd-workflow`, `e2e-testing`, `ai-regression-testing` | `/test-coverage`, `/react-test` | DoD — testing-and-verification.md, не 80% coverage |
| Независимое review | `code-reviewer`, `silent-failure-hunter`, `comment-analyzer` | — | `/code-review` (локально) | PR-режим — только с разрешения |
| Frontend | `typescript-reviewer`, `react-reviewer`, `a11y-architect` | `e2e-testing` | `/react-review`, `/react-build`, `/react-test` | `browser-qa` требует browser MCP — не используется |
| Retrieval / evaluation | `rag-pipeline-reviewer`, `mle-reviewer` | `eval-harness` | — | Пороги — OD-02 |
| Performance | `performance-optimizer` | — | — | SLO — OD-02 |
| Документация | `doc-updater` | — | — | Не менять `docs/architecture/` |
| Запрещено без решения владельца | — | `architecture-decision-records` (docs/adr), `continuous-learning*`, `ck`, `delivery-gate`, `plankton-code-quality`, `loop` | `/auto-update`, `/loop-start`, `/evolve`, `/learn*`, `/instinct-*` | ecc-precedence.md |

Обязательный набор на каждый этап задан в промпте этапа (раздел 8).

## 2. Журнал использования

S16 owner closeout (2026-11-17, только implementation docs): doc-updater и verification-loop повторно прочитаны и применены root как checklists статусов/evidence/ссылок/секретов/scope. Отдельный s16_security — blind-first read-only оценка уточнённого milestone и границ приёмки до авторской дельты, затем actual14Markdown review и delta recheck: MEDIUM по ROADMAP reasons/color исправлен, финал APPROVE/openfindings0. DONE по owner decision, real provider NOT VERIFIED и NCP-16 PROPOSED согласованы; live/SLICE/release gates не сняты. После verdict добавлены только протокол/точные checks; evidence — S16_IMPLEMENTATION_REVIEWS/report§17. Обязательные роли кодового S16 уже применены в записи ниже; код/config/API/DB не меняются, повтор runtime review/pre-pr для Markdown неприменим. Нативные Claude commands/hooks и новый product approval не заявляются.

S16 implementation (2026-11-17, продолжение того же этапа): planner/architect и официальные pinned-source исследования применены до независимого кода; python-testing/tdd-workflow — прочитанные checklists с RED/GREEN у исполнителей. code-reviewer/python-reviewer/pr-test-analyzer — reciprocal review чужих файлов (`s16_arch` исключил свои relay/gateway, `s16_docs_review` исключил свой adapter); отдельный `s16_security` выполнил security-reviewer/silent-failure-hunter по всему срезу и delta review исправлений. tdd-guide (`s16_plan`) — retrospective test-design review и4/4 isolated mutations, собственный renderer исключён. Thread limit не позволил новый reviewer thread, компенсировано доступными отдельными reviewers без самопроверки вместо независимости. Два MEDIUM (Unicode parsing и порядок no-paid guard) исправлены; открытых findings0 на отключённом срезе. Verification-loop/doc-updater — checklist root: pre-pr exit0, все8 Linux push/PR checks153e3bb success, PR #28 MERGED091b976, tree equality. Evidence-only closeout не меняет code/config/security boundaries: отдельное новое runtime review не требуется; применяются prompts/link/secret/diff checks и contracts CI, post-merge CI фиксируется в отчёте по его SHA. Нативные slash commands не запускались; профиль, immutable exception и production-like Bifrost не утверждены. Полный evidence — [S16_IMPLEMENTATION_REVIEWS](reviews/S16_IMPLEMENTATION_REVIEWS.md), S16 report. Ранний preflight ниже — история до кодовой реализации.

S16 preflight (2026-11-17, документационный checkpoint, не завершение S16): `planner` (`s16_plan`) — отдельное read-only планирование по промпту; `architect` (`s16_arch`) — независимая оценка pinning/identity/egress и повторная сверка local-model scope; `security-reviewer` (`s16_security`) — blind-first проверка immutable guarantee до отчёта автора. Вывод: immutable selection в документированном API не подтверждён, требуется NCP-16; local-model не блокирует первый срез. `doc-updater` и skill `verification-loop` явно прочитаны/применены исполнителем как checklist ссылок, точности статусов и evidence (без Claude slash commands/hooks). Общее review docs-дельты и security delta — [S16_PREFLIGHT_REVIEWS](reviews/S16_PREFLIGHT_REVIEWS.md). Python/TDD/failure/test роли и skills кодовой реализации пока не применялись: нового кода нет, обязательный набор S16 остаётся на продолжение. Context7/Serena не экспонированы в этой сессии; официальные provider docs и локальное чтение компенсируют навигацию. Никаких project content/credentials во внешние docs-сервисы не передавалось. Runtime acceptance и человеческое approval этим не заменяются.

DEP-01 docs-only закрытие (2026-11-17): `verification-loop` повторно прочитан и применён исполнителем как checklist точности evidence, scope/diff, prompts и secrets; runtime/config не меняются, отдельный reviewer не требуется по AGENTS §7. DONE отражает прямое решение владельца; hosted App не объявляется VERIFIED. Ссылки и команды — DEP report §16.

DEP-01 (2026-11-17): `planner` — отдельное read-only исследование до реализации (native pep621/uv.lock, custom pins, source/image связность и ограничения security alerts). `verification-loop` — явно прочитанный checklist исполнителя. `code-reviewer` + `security-reviewer` — два отдельных blind-first read-only review и отдельный проход финальной дельты HADOLINT/actionlint: 0 findings. Реальные методы применения — Codex agents/checklist, нативные Claude slash commands/hooks не запускались. `plugin-management` — прочитанный skill и фактический поиск доступного механизма установки App; неподключённые GitHub/TinyFish не считаются доступными и не подключались. Обязательный набор промпта применён; runtime DB/Temporal review неприменимы. Evidence — [DEP-01 review](reviews/DEP-01_REVIEWS.md) и отчёт.

| Этап | Инструмент | Зачем | Результат |
|---|---|---|---|
| S00 | — (собственная работа) | Сверка Registry/SHA-256 и валидация контрактов — подходящего ECC инструмента нет | S00 report |
| S00 | `architect` | Независимое review пакета S00 | 15 замечаний (3 HIGH), все учтены (S00 report §7) |
| PREP | инвентаризация `.claude/` (agents/skills/commands/settings/install-state) | Проверка фактической доступности и trust assessment | `reviews/ECC_TRUST_ASSESSMENT.md` |
| PREP | `architect` | Независимое review roadmap, ADR и промптов | 14 замечаний (4 HIGH), `reviews/PREP_PHASE_REVIEW.md` |
| PREP | `database-reviewer` | Review persistence-решений (ADR-011…016, ADR-024) и промптов S04–S06 | см. `reviews/PREP_PHASE_REVIEW.md` |
| PREP | `security-reviewer` | Review security-решений (ADR-015, 017, 020, 022, 031) и промптов S03, S07, S16 | см. `reviews/PREP_PHASE_REVIEW.md` |
| S01 | `code-reviewer`, `silent-failure-hunter` | Независимое review contracts toolchain | 5 HIGH + 8 MEDIUM, исправлено; `reviews/S01_REVIEW.md`. `planner`, `architect`, `verification-loop` не использованы (отклонение, S01 report §8) |

## 3. Дополнительные инструменты (ADR-040)
SessionStart hook `session-brief`, `CONTEXT_HANDOFF.md`, Context7 MCP (через ECC `docs-lookup`), Serena MCP (совместно с `code-explorer`, `code-reviewer`). Промпты и ограничения — `tooling/`. ECC `ck` и `strategic-compact` hook не включались (глобальные записи / скрипт не установлен).
| S02 | `fastapi-reviewer`, `security-reviewer`, `type-design-analyzer` | Независимое review platform primitives | HIGH исправлены, `reviews/S02_REVIEW.md`; повторное review не проводилось |
| S03 | `security-reviewer`, `architect`, `silent-failure-hunter`, `code-reviewer` | Независимое blind-first review инфраструктуры (ADR-037 слой 2); DevOps-агента в ECC нет — компенсация: `security-reviewer` + `architect` | результаты и устранение — `reviews/S03_*.md` |
| S03 | `planner`, `verification-loop`, `production-audit` | `planner`/`/plan` заменены планом по срезам, согласованным с владельцем; `verification-loop`, `production-audit` не запускались | отмечено в S03 report |
| S04 | `code-reviewer`, `database-reviewer`, `security-reviewer`, `silent-failure-hunter` | Независимое параллельное read-only review (ADR-035); `database-reviewer` — с учётом ecc-precedence (без Supabase-RLS) | CRITICAL/HIGH — 0; MEDIUM/LOW исправлены или записаны в gaps, `reviews/S04_REVIEWS.md`; повторного прохода агентов после исправлений не было |
| S04 | `planner`, `architect`, `python-reviewer`, `tdd-guide`, `pr-test-analyzer`; skills `python-patterns`, `python-testing`, `tdd-workflow`, `postgres-patterns`, `database-migrations`, `verification-loop`; commands `/plan`, `/code-review`, `/quality-gate`, `/python-review`, `/test-coverage`, `/security-review` | **Не запускались** (требовались промптом §8). Компенсация: план по вертикальным срезам согласован внутри сессии; тесты писались вместе с кодом и проверены мутациями; профильные проверки Python — ruff/mypy --strict/import-linter; полнота тестов — `silent-failure-hunter` (вакуозные тесты) вместо `pr-test-analyzer`; соответствие архитектуре — прямая сверка с DOC-068/072 и ADR в review `database-reviewer`; `/security-review` заменён `security-reviewer`. Отклонение от порядка применения промпта фиксируется здесь и в отчёте | отмечено |
| S06 | `database-reviewer`, `silent-failure-hunter`; навыки `postgres-patterns`, `database-migrations` — как ориентир, без запуска skill-инструментов | Независимое read-only review (ADR-035); `database-reviewer` с учётом ecc-precedence (без Supabase-RLS). `planner`, `architect`, `code-reviewer`, `python-reviewer`, `tdd-guide`, `pr-test-analyzer`, `type-design-analyzer`, `/plan`, `/quality-gate`, `/test-coverage`, `verification-loop` в этой сессии НЕ запускались: компенсация — тесты вместе с кодом, `make pre-pr`; пробел отмечен в reviews/S06_REVIEWS.md §3 | database-reviewer: 1 CRITICAL, 4 HIGH, 6 MEDIUM, 6 LOW — CRITICAL/HIGH устранены или вынесены в G-72/OD-14 (reviews/S06_REVIEWS.md) |
| S07 | Агенты не запускались (по умолчанию проекта — только по просьбе пользователя); навыки как ориентир без запуска инструментов: `python-testing`, `tdd-workflow` (порядок «тест → код»), `postgres-patterns`/`database-migrations` (миграции 0012–0013), `api-design`/`contract-first` (overlay) | Реализация и самопроверка выполнялись inline (TDD, реальный PostgreSQL 16, мутационные проверки на ключевых инвариантах: advisory lock, mfa-pending) | Независимое review слоя 3 ADR-037 (`security-reviewer`, `code-reviewer`, `python-reviewer`, `silent-failure-hunter`) **не проведено** — ждёт согласия пользователя; статус S07 из-за этого не выше TESTED (`reviews/S07_REVIEWS.md`) |
| S08 | `security-reviewer`, `code-reviewer`, `silent-failure-hunter` (blind-first, read-only) | Независимое review слоя 3 ADR-037 (граница безопасности: матрица политик, разрешение проекта) | `reviews/S08_REVIEWS.md`: CRITICAL 0, HIGH 1 (ETag) исправлен; остальное исправлено или в G-87/G-88/OD-17. Не запускались: planner, architect, fastapi/python-reviewer, tdd-guide, pr-test-analyzer — компенсация inline (TDD, мутационные проверки) |
| S10 | `code-reviewer`, `database-reviewer`, `silent-failure-hunter` (blind-first, read-only) | Независимое review (ecc-precedence п. 2: миграция с RLS/ролями/триггерами, fail-closed доставка) | `reviews/S10_REVIEWS.md`: CRITICAL 0, HIGH 0, замечания исправлены или в G-98…G-103; `planner`/`architect`/`tdd-guide`/`python-reviewer`/`pr-test-analyzer` не запускались |
| S11 | `security-reviewer`, `silent-failure-hunter`, `architect`, `code-reviewer` (blind-first, read-only) | Независимое review (ecc-precedence п. 2: граница безопасности — service-аутентификация и изоляция Runtime, fail-closed доставка; Temporal/LangGraph-специалиста в ECC нет — компенсация `architect` + `silent-failure-hunter` по ECC_USAGE §1) | `reviews/S11_REVIEWS.md`: CRITICAL 0; HIGH сведены к 3 группам (застревание Operation, авторизация Temporal, зависание воркера) — исправлено/зафиксировано (G-104, G-107); `planner`, `database-reviewer`, `python-reviewer`, `tdd-guide`, `pr-test-analyzer` не запускались (изменение SQL ограничено одним фильтром, покрытым тестами; причина пропуска — отчёт S11 §11) |
| S12 | `security-reviewer`, `silent-failure-hunter` (blind-first, read-only) | Независимое review (ecc-precedence п. 2: SSE/ACL, проверка загрузки, fail-closed отмена) | `reviews/S12_REVIEWS.md` |
| S13 | `code-reviewer`, `security-reviewer`, `silent-failure-hunter`, `architect` (blind-first, read-only) | Независимое review (промпт этапа; границы redaction/fail-open, алерты) | `reviews/S13_REVIEWS.md` |
| S14 | `database-reviewer`, `silent-failure-hunter`, `code-reviewer` (blind-first, read-only) | Независимое review (ecc-precedence п. 2: миграция с FK/триггерами и RLS-исключениями, fail-closed валидация); `planner`/`architect`/`tdd-guide`/`python-reviewer` из промпта не запускались — план по срезам и тесты до кода выполнены исполнителем | `reviews/S14_REVIEWS.md`: CRITICAL 0, HIGH 2 (исправлен / граница Gate), MEDIUM исправлены, кроме OD-20 |
| S15 | `code-reviewer`, `security-reviewer`, `silent-failure-hunter` (blind-first, read-only) | Независимое review (DoD промпта; граница безопасности: охрана исходящих промптов, egress, fail-closed бюджет) — CRITICAL 0, HIGH 5 исправлены; `planner`/`architect`/`tdd-guide`/`python-reviewer`/`pr-test-analyzer`/`database-reviewer` не запускались — план и TDD самостоятельно, мутационная проверка тестов; БД-часть (одна справочная таблица по образцу 0016) покрыта интеграционными тестами и security-review | `reviews/S15_REVIEWS.md` |
| ARCH-01 | `architect` (отдельный Codex-агент, read-only) | Исследование до реализации: фактический граф импортов, canonical модульные границы, установленный import-linter/grimp, состав слоёв и защита новых модулей | 14 модулей, 17 edges/9 направлений, циклов нет; уточнение ADR-120; `reviews/ARCH-01_REVIEWS.md` |
| ARCH-01 | `code-reviewer`, `pr-test-analyzer` (два отдельных Codex-агента, blind-first/read-only) | Общее review и профильная проверка чувствительности architecture gate; без отчёта автора и результатов друг друга | Оба — 0 findings; test reviewer обнаружил 3/3 мутации (`exhaustive=false`, peer ignore, обратный порядок layers); `reviews/ARCH-01_REVIEWS.md` |
| ARCH-01 | `verification-loop` (явно прочитанный ECC skill/checklist, вручную) | Makefile/CI → lint/types/tests → secret scan → diff → точный SHA/evidence; без Claude slash command/hook | Результаты в отчёте ARCH-01; security/DB review не требуется: runtime boundaries, SQL/RLS, crypto, migrations не меняются. Пробелов обязательного набора нет. |


S19 closeout: тот же независимый s19_review проверил staged docs после завершения source findings:74 local file targets/0missing; duplicate G157 MEDIUM исправлен, pool-pressure и старый runtime snapshot уточнены. Старый lock-order mutant воспроизвёл DeadlockDetected2/2. Full pre-pr и Linux head/post-merge counts/links сохранены в report; docs-only closeout не приписывает старый CI своему SHA. S18 только read-only planner и предварительный architect/security design assessment, без кода/новых production grants до закрытия S19.


## S18 — фактическое применение, 2026-11-17

Planner/TDD/type-design и Pythonpatterns/testing: отдельный bounded author types/DSL+security acceptance, RED→GREEN и strict immutable invariants. Architect: отдельный author pure engine/validation, canonical I0–I4/hierarchy/exceptions assessment; это author self-check, не independent review. Database competency: отдельный author owned storage/migration/RLS/previous-upgrade tests. Root: application composition/current Policy/session, exact refs/audit/idempotency, acceptance integration и verification-loop checklist. Native Claude slash commands/hooks не запускались; `/plan`, `/python-review`, `/code-review`, `/quality-gate` использованы как явно прочитанные процедуры, не как фактически вызванные команды. Numeric coverage не измерялось (pytest-cov вне lock); behavioral positive/negative cases и import constraints — evidence, не substitute всех gates.

Independent blind-first general/code/Python/types/pr-test-analyzer/architect, security/silent-failure и новый database reviewer отделены от авторов. Финальные findings/hashes/команды — [review](reviews/S18_IMPLEMENTATION_REVIEWS.md), [report](increments/S18_rules_registry_rules_engine_REPORT.md). Финальная приёмка:186targeted,pre-pr exit0,all8sourceLinuxchecksSUCCESS;3independentAPPROVE/openfindings0. ECC не заменяет эти gates. ЗакрытиеG01 доставляется в PR33, без отдельного docsPR.


## Уточнение группового цикла ADR127 — 2026-11-17

По прямому текущему поручению владельца root применил прочитанные doc-updater/verification-loop инструкции как checklists согласованности процесса, scope, evidence и ссылок. Native Claude commands/hooks не запускались. Отдельный read-only reviewer проверяет новую редакцию на сохранение внешних DONE/DoD/product security и отсутствие обязательного per-stage full-cycle барьера. Старые записи parallel_plan/group_review выше относятся к исходному документированию ADR124, не к фактическим запускам текущего уточнения. Gates продуктового кода не заменяются docs review; source7dd8475 не меняется.

ADR127 final independent process review: APPROVE/openfindings0,15files/176links0missing; уточнена точка проверки внешних зависимостей перед соответствующим Sxx. [Evidence](reviews/GROUP_PROCESS_ADR127_REVIEW.md). Root check_prompts40/0,8groups23stages compositionunchanged,secret0,diffcheck0. Product tree unchanged; повторный локальный backend для docs-only scope не запускался.

## NCP-16 B — решение владельца, 2026-11-17

Root прочитал doc-updater и verification-loop, применил как checklists источников/версий/evidence/границ. Отдельный g02_dependencies применил architect/planner read-only к normative impact: три v1.1, сохранение bootstrap Registry, новый полный manifest и неизменные шесть machine mirrors. Машинная схема остаётся pending design; runtime guards не ослаблялись. Независимый ncp16_security_review выполнил security/code/docs blind-first review и delta recheck: исправлен1LOW, финал APPROVE/openfindings0;26files/133links/74canonical/73hashes. Протокол reviews/NCP16_EXCEPTION_REVIEW.md. Native Claude commands/hooks и runtime verification не заявляются.

## OD-19 / ADR-129 — 2026-11-17

Root применил прочитанные architect/doc-updater/verification-loop как checklists совместимости, источников и evidence. Отдельный g02_dependencies: planner/architect read-only по existing service tokens/internal API/domain audit/roles/retries; отдельный od19_temporal_feasibility: pinned official Temporal1.29.7/SDK1.36.0 research без project-content egress, выявлены недостаточность defaultAuthorizer/queue-onlyACL и ранний token parse до custom interceptors. Выбраны неизменный task-token format и issuance receipts, а не неподтверждённый MAC-wrapper. Отдельный ncp16_security_review выполнил blind-first security/architecture review ADR129 до отчёта автора: два MEDIUM (вложенные Workflow Commands и Start intent authorization seam) исправлены; final delta APPROVE, open findings0. Протокол reviews/OD19_RUNTIME_AUTH_REVIEW.md. Native Claude commands/hooks и runtime/paid tests не выполнялись.

## G156 — конкретные runtime/CI исправления и реальные наблюдения,2026-11-18

Root — operator/integrator/реальные guarded probes; прежние python-testing/verification-loop
checklists, без native Claude hooks/commands. executor_plan — source diagnosis и автор
minimal candidate idle/routing fixes; его Go-reviewer инструкции применены как author
checklist, Go skill в каталоге отсутствует (компенсация pinnedsource+Go/native checks).
executor_normative — независимые security/Go/DB reviews + metadata-only actualruntime
inspect:18enabledchecks/10DNSdelta; launch_general — независимый general/Go/CI review.
Securityreviews не читали secretvalues/responsecontent и не делали providercalls.

CI896 nativeDockerpath8FAIL corrected; abe cancelled20m, не PASS. Workflow45m+
verbose/faulthandler diagnostics reviewedAPPROVE; 504 LinuxalljobsPASS. No tests
removed/skipped. Root realTEXT/JSON/TOOL/SSE stableidentity+knownusage; CANCELlate
UNKNOWNreserve measured, TIMEOUTnotobserved explicitly. Technicalevidence не human
approval/immutablepin. Runtime15minSQL_DRIFT isolated to unusedroutingregistry
complexity_semantic_generations and distributedlocks; exact3filefix reviewed
APPROVE/open0 by2non-authors, modulepins+fullSQLguard preserved. Root affected
build/Go/native+longidle/newexactCI pending; do not claim verification before results.

Ownercheckpoint: author executor_plan produced14file observedport draft separately,
1495purePASS/Ruff/mypy/importsPASS, butscopeauditfoundHIGHreverseSSEdrift. Perowner
context-update steering no furtherfix/newworkstarted. Root preservedidentical14hashes
inlocalWIPcommit3733825, nointegration/publication. Thisis NOTindependentreview or
VERIFIED. Firstcontinuation mustfixfinding+regression thenuseindependentgeneral/
securityreview. Roottechnical38CI+922.37shealth evidence doesnotcoverthisdraft.

## G02 / S17–S20 · 2026-11-18

- planner: отдельное read-only планирование S17, каталог, точные grants,
  уровень интеграции и тесты, затем источники и порядок PoC Temporal.
- architect: отдельная проверка границы ADR-129 и необходимости owner decision
  для role map/internal contract, определение независимой проекции S20.
- code-reviewer, python-reviewer, database-reviewer, pr-test-analyzer:
  независимое read-only review миграции, lock order, реального PostgreSQL,
  вызовов и идемпотентности. После исправлений срез S17 и проекция S20 APPROVE.
- security-reviewer, silent-failure-hunter: независимое review per-call
  authorization, MCP/scopes, errors и audit. Повторное APPROVE среза S17.
  Отдельный просмотр ar2/DOC-084 и изоляции PoC дал конкретные корректировки.
- tdd-guide: отдельный исполнитель контрактных тестов DOC-084, 7 PASS.
  Корневой исполнитель применил Python patterns/testing, проверку типизированных
  ошибок и verification-loop к локальным conformance и PostgreSQL тестам.
  Claude slash commands не запускались, использованы `make` и locked pytest.

## G02 / S20–S21 · 2026-11-19

- Architect проверил Process/UX/Manager Concept и закрытую схему DOC-085 v0.3.
  Различены серверный журнал, обязательная проактивная выдача и передача
  предыдущих ответов для reasoning. Отдельное изменение контракта в NCP-14
  ожидает владельца.
- Planner прочитал Makefile, Compose runtime fixtures и PoC checks. Полный
  pre-pr использует общий project, порт, подсети и образы, поэтому нужен
  изолированный Docker daemon с локальным loopback.
- Security reviewer двумя read-only проходами проверил native Task issuance,
  смешение scope, SDK metadata и наблюдение terminal. Подмена scope закрыта
  сверкой digest, статус — проверкой текущего доменного исхода. Poll и вложенные
  protobuf fields получили allowlists и отрицательные тесты, совместный native
  прогон exit 0. Финальный security review всего диффа остаётся в DoD.
- Code reviewer подтвердил необходимость отделить `201` решения человека от
  подготовки длительной Operation и обнаружил отказ при повторе после новой
  PlanVersion. Отдельный обработчик события и replay существующей связи прошли
  4 проверками PostgreSQL/Temporal с exit 0.


## S20 · продолжение 2026-11-19

- `tdd-workflow`, `python-testing` использованы как локальные чеклисты для
  PostgreSQL, схем и Temporal. Отдельно воспроизведён вызов после отмены до
  повторной проверки и подтверждён исправленный case.
- `verification-loop` использован как чеклист статических, целевых и
  контрактных проверок, проверки diff и сканера. Целевые Compose и CI gates
  ожидают общего результата G02 и изолированного runtime.
- Отдельные read-only агенты `g02_local_review` (code-reviewer, python-reviewer)
  и `g02_security_review` (security-reviewer) проверили локальный срез blind-first
  и перепроверили исправления. Итог 0 CRITICAL/HIGH локального scope.
  [Review](reviews/G02_S17_S20_REVIEWS.md). Профильное review развёрнутого
  стека остаётся частью общей приёмки. Claude slash commands не запускались.


## G03 · продолжение Codex 2026-11-27

[Состав ролей, фактическое применение и findings](groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#независимое-review-и-ecc).
Разделяет исполнение и независимое review: автор не подтверждает свой модуль.
Общий G7 и финальная приёмка открыты; targeted tests не заменяют их.
