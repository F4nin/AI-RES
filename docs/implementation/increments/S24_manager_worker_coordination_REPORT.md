# S24 — Manager–Worker coordination

## Техническая приёмка G03 · 2026-12-03

**VERIFIED / DONE.** Native CONSULTATION, HANDOFF и scoped coordination. Локальная приёмка и Linux-проверки
завершены в согласованном синтетическом объёме G03. [PR #40](https://github.com/F4nin/AI-RES/pull/40) влит в `main`.
[Общий отчёт о проверках](../groups/G03_WORK.md).

## ADR-341/342 · терминальный HANDOFF и дочерняя CONSULTATION · 2026-12-03

PostgreSQL проверил сохранённый DENY и победу подписанного Result до
записи Policy. До снятия исходного Run native timeout сверяет точный
Scheduled Event и последнюю попытку. Для CONSULTATION проверены отдельные
native Activity и независимый QA, пробуждение Manager и replay.
[Проверки и ограничения](../reviews/G03_2026_12_03_PROTECTED_WORKER_AND_COORDINATION.md).

## ADR-337 · отказ Policy по HANDOFF · 2026-12-03

Отказ завершает точный не стартовавший резерв, связывает отмену с
событием DENY и оставляет исходный Run ответственным за Task. Проверены
отзыв полномочия преемника в той же транзакции, повтор, откат при сбое
аудита и свёртка после принятого QA. Статус этапа IN_PROGRESS.
[Команды, ревью и ограничения](../reviews/G03_2026_12_03_HANDOFF_POLICY_DENIAL.md).

## Общая приёмка G03 · 2026-12-03

Выдача CONSULTATION повторно проверяет дополнительный Policy после native FINISH. REJECT и DENY точной заявки не удерживают Task с принятым Result и QA. Остаются HANDOFF timeout, зарезервированный Run после DENY и штатная композиция.
Статус этапа IN_PROGRESS. [Команды, ревью и ограничения](../reviews/G03_2026_12_03_ACCEPTANCE_REVIEW.md).

## Общая приёмка G03

Точный native сценарий CONSULTATION запускается в Linux CI.
Обе проверки миграции 0141 прошли с PostgreSQL 16.
[Срез и результаты](../reviews/G03_2026_12_01_ACCEPTANCE.md)

## Native CONSULTATION

Штатный Worker listener по HTTPS выдаёт принятую проекцию с SQL ACL
живой исходной Temporal Activity. После закрытия этой Activity PostgreSQL
всё ещё разрешает точную проекцию. Ответ по HTTPS становится 404.
CONSULTATION использует одну History и отдельный сценарий Compose.
[Проверки и ревью](../reviews/G03_2026_12_01_NATIVE_CONSULTATION.md)


## Отзывный допуск CONSULTATION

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


## NCP-35 · закрытый отказ и перезапуск History

После подтверждённой остановки наблюдение через Temporal Frontend
возвращает UNAVAILABLE. После перезапуска сверяются новый владелец,
прежнее окно и свежее подтверждение той же Activity.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_HISTORY_RESTART.md)

## NCP-35 · проверка маршрута Temporal Frontend

Native HANDOFF проверяет стабильный маршрут mTLS для старого
и свежего окна после управляемой передачи History lease и возврата.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_FRONTEND_ROUTE.md)

## NCP-35 · сверка range перед положительным ответом

Приватное History наблюдение требует проверки RangeID
в PostgreSQL под той же Workflow lease. Отдельная native проверка
обращается к прежнему владельцу в пределах исходного окна.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_PERSISTED_RANGE.md)

## NCP-35 · отдельное окно наблюдения

Worker listener требует явное окно до 5 секунд вместе с Policy и
observer. Общий дедлайн закрывает выдачу при зависании History или
повторной ACL. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_WINDOW_LIMIT.md)

## NCP-35 · перенос History lease второму процессу

Native HANDOFF проверяет новый адрес владельца и RangeID, отказ
старого окна и подтверждение свежего окна для той же попытки.
Процессы используют общую тестовую БД и статические адреса.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_HISTORY_PEER.md)

## NCP-35 · регрессия после смены History RangeID

Native HANDOFF использует тестовый internode mTLS для закрытия шарда.
Проверка сверяет увеличение RangeID в PostgreSQL, отклонённое
подтверждение старого окна до его дедлайна и подтверждение нового
окна той же Activity. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_SHARD_RANGE.md)

## NCP-35 · отмена окна по сигналу Linux

History сверяет часы шарда с защищённым интервалом одного realtime
timerfd. Отмена или потеря таймера закрывает связанные окна,
а переоткрытие таймера выдаёт новое поколение. Изменение ограничено
Linux probe. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_CLOCK_WATCH.md)

## NCP-35 · однократное открытие через auth-control

Frontend использует ID подписанного окна как nonce. PostgreSQL
фиксирует его до допуска связанного Workflow Run. Приватный вызов
History сохраняет маршрутизацию shard и допускает одну отправку.
Публичные контракты, роли и схема БД сохраняют совместимость.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_OPEN_ADMISSION.md)

## NCP-35 · окно для двух наблюдений

Backend использует общий случайный ID. History сохраняет границы
окна на своих монотонных и настенных часах, сверяет точную попытку
и поколение владельца. Одноразовое подтверждение следует за
локальным допуском. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_NATIVE_WINDOW.md)

## NCP-35 · Backend observer через приватный Frontend

Python подписывает точные параметры квитанции. Go проверяет mTLS,
подпись, привязку к RPC и Workflow Run и срок, затем направляет
проверку на History shard. Ответ содержит один признак. Включение
ограничено тестовым бинарником. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_FRONTEND_TRANSPORT.md)

## NCP-35 · точная native-квитанция для наблюдателя Backend

0140 сохраняет результат и привилегии существующей функции.
При успешном чтении она дополнительно передаёт метаданные
точного старта внутри авторизованной транзакции. Backend
повторно сверяет привязку, удаляет временное значение и
отдаёт observer только метаданные. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_BACKEND_RECEIPT.md)

## NCP-35 · внутреннее наблюдение на точном History shard

Закреплённый Temporal направляет точный Workflow Run в History
по namespace и Workflow ID. Тестовый вызов получает один бит,
вычисленный существующей проверкой Activity под Workflow lease.
В обычной сборке маршрут закрыт. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_HISTORY_ROUTING.md)

## NCP-35 · сохранение точного native start

Внутренний патч Temporal v1.29.7 переносит принятый start от Matching
до native-авторизации. Auth-control v1.9 и миграция 0139 сохраняют
start request ID и Stamp в том же неизменяемом receipt, что и digest.
Повтор с изменённой парой отклоняется. Legacy-путь принимает прежнюю форму.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_NATIVE_START_RECEIPT.md)

## NCP-35 · Go reader точной Activity

Локальный пакет Temporal History проверяет одну точную Activity
под Workflow lease, сверяет identity и таймеры и возвращает один
признак. Backend ограничивает свой допуск интервалом до таймеров.
Приватный транспорт и захват identity на принятом native старте
ещё не собраны. [Ревью и команды](../reviews/G03_2026_12_01_NCP35_NATIVE_READER.md)

## NCP-35 · native-наблюдение после финального локального допуска

Локальные ACL, grant и проекция подтверждаются в транзакции между
двумя наблюдениями одной native-попытки. После второго вызова
повторно проверяются сроки. PostgreSQL-регрессии моделируют закрытие,
недоступность и истечение. Штатная активация остаётся открытой.
[Ревью и команды](../reviews/G03_2026_12_01_NCP35_FINAL_OBSERVATION.md)

## HANDOFF · отказ свёртки при неоднозначной истории

В `plan_completion.py` добавлена проверка сохранённых связей
HANDOFF в tenant, Operation и Task. В native-сценарии реально
принятое решение Manager завершает Run, но при конфликтующей
истории не завершает Task. Отдельно проверена свёртка Operation
при наличии подлинного `task.completed`. Положительный случай
подтверждает штатное завершение обеих проекций.
[Ревью и команды](../reviews/G03_2026_12_01_HANDOFF_COMPLETION.md)

## HANDOFF · два преемника и цепочка во входе QA

Установлен отказ при неоднозначной или цепной истории HANDOFF.
Native Temporal сочетает позитивное завершение одношагового
HANDOFF с отрицательными проверками PostgreSQL-селектора.
[Ревью и evidence](../reviews/G03_2026_12_01_HANDOFF_QA_LINEAGE.md)

## NCP-35 · наблюдение вне транзакции

Backend повторно проверяет точную попытку, grant и текущий ACL после
наблюдения Temporal вне транзакции. Штатный адаптер активности
остаётся открытым. PostgreSQL также подтверждает порядок блокировок
первого входа HANDOFF при конкуренции с отменой.
[Ревью и evidence](../reviews/G03_2026_12_01_NCP35_LIVENESS.md)

## G-160 · native HANDOFF с опросом host · ADR-332

Host проецирует результат в REVIEW_PENDING до окончания записи checkpoint.
Temporal сохраняет штатную квитанцию Worker Activity. В той же сквозной
проверке поздний результат отменённого источника отклоняется без сохранения
Result и Outbox, а неверное назначение или событие Task оставляет Operation
в RUNNING при уже закрытой Task. Фикстурный Gateway сохраняет ограничения OD-21.
[Результаты и команды](../reviews/G03_2026_12_01_G160_REVIEWS.md).

## Независимый QA и завершение Task после HANDOFF

**ADR-331 · 30.11.2026 · IN_PROGRESS.** Рабочая папка `AI-RES-G02`,
ветка `feat/g03-worker-execution`, рабочий diff. Native-сценарий после
чтения review Manager запускает штатный `PlanQAExecution` для
преемника, принимает QA PASS и оба решения Manager, затем завершает
Task. QA readiness, старт QA-Activity и вызовы control — фикстуры, как
в PostgreSQL-сценариях S25. Guard описан в ADR-331.

| Проверка | Результат |
|---|---|
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed, 28 с. Task остаётся READY при живых резервах, после их снятия завершается один раз, повтор идемпотентен, источник CANCELLED с отозванными grants. |
| `pytest tests/integration/postgres/test_plan_worker_result_consumer.py test_plan_qa_execution.py test_plan_worker_start_facts.py test_worker_coordination.py -k "not native"` | 86 passed, 3 deselected, 355 с. |
| `make pre-push-fast infra-scan-secrets`, `git diff --check` | 2395 passed, 0 находок, exit 0. |

Дополнение: при первом старте преемника штатно снимаются соседние
резервы (`_retire_unstarted_candidates`, ADR-331). Native HANDOFF —
1 passed, 40 с; набор из 239 PostgreSQL/unit тестов без native — passed,
`make pre-push-fast` 2395 passed. Защищённый производный Run проверен.

Operation после HANDOFF завершается на native (`SUCCEEDED` от точного
`task.completed`, одно событие Outbox и один аудит); сценарий без
постороннего Task (`wrong_task_cases=False`), эти отказы остаются в
PostgreSQL-тестах. Набор 263 passed без native, `pre-push-fast` 2395
passed.

Backend host, этап 1 (прокси): `deferred_manager_readiness.py` — тестовые
отложенные `readiness`/`readiness_input` для слушателя Platform; без привязки
отвечают как отсутствующий ресурс (fail-closed). Native: 1 passed, 41 с, вход
готовности до привязки даёт `PlatformWorkerReadinessPending`; unit 6 passed.
Этап 1б: настоящие `ManagerReadinessInputControl`/`ManagerReadinessControl` привязываются
после `qa_setup`, Manager-worker получает `ManagerReadinessConfig` (Gateway — тестовый двойник,
маршрут фикстурный, OD-21 не затронут); native 1 passed, 43 с. Выявлен G-159: вход готовности
QA для преемника HANDOFF не открывается (Context отличается), поэтому решение QA в native
остаётся вставкой фикстуры.
G-159 (ранее ошибочно G-156) закрыт частично: `_handoff_successor` в `manager_readiness_input.py`; security-review вслепую REJECT (conditional, без CRITICAL), F1 (стейл-результат при REWORK от преемника) и F3 (привязка к решению Manager) исправлены, F2 (id автора в хэше, меняет нормативный контракт) — решение владельца. Native 1 passed, 72 с; решение QA записывает настоящая активность Manager (Gateway — двойник); 50 PG-тестов + `pre-push-fast` 2401 passed. Ожидание native ≈30 с определяется `_CANCELLATION_RECHECK` Workflow.
Backend host, этап 2: QA-Run готовит страница host (`process_page`), Workflow сам диспетчеризует его, QA-Worker исполняется настоящим путём Worker (вход QA через слушатель, `WorkerReasoning`, Gateway — двойник, результат через HTTP); ручные `process_submission` и `_start_signed_qa` убраны. Native 1 passed, 108 с; 43 PG-теста и `pre-push-fast` 2401 passed. Отклонение: вместо опроса цикла одна явная страница host из-за G-160.

Backend host, этап 3: решения по QA-результату и результату автора принимают настоящие активности Manager (`review_plan_worker_result`): `ManagerWorkerReviewReasoning` с двойником Gateway (две оценки: QA, затем автор) и фикстурными сборщиками входа `build_review_input` / `build_qa_review_input`; платформенный контроль ревью привязан через отложенный прокси `DeferredWorkerReview`. Прямые `consume_decision`-подмены решений убраны: потребление решения идёт после записанных активностью решений, отрицательные ветки guard сохранены. Native 1 passed, 128 с; 68 PG-тестов и `pre-push-fast` 2402 passed; сканер секретов 0 находок. Маршрут и профиль модели в сборщиках — фикстура (OD-21), Gateway — тестовый двойник. В фикстуру назначения добавлено действие `manager.record_qa_result_review` (в production оно включается флагом `enable_qa_result_review` при создании Operation; в этом сценарии флаг не задавался, поэтому QA-результат читался как обычный и пропускался).

Открыто: негативные тесты свёртки Operation и цепочки A→B→C;
на native, PostgreSQL-тесты отрицательных веток guard, штатный Backend
host для QA, общий `make pre-pr`, Linux CI.

## Проекция результата преемника HANDOFF для Manager

**ADR-330 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0,
native Temporal 1.29.7.

- `backend/tests/integration/postgres/native_handoff_scenario.py`
  передаёт точное событие уже записанного результата преемника
  штатному PlanWorkerResultConsumer. Отзыв Policy при финальной
  проверке сохраняет RESULT_SUBMITTED. После разрешения потребитель
  переводит Run в REVIEW_PENDING. Повтор возвращает тот же статус с
  единственным событием review_requested, привязанным к исходному
  result_submitted.
- Тестовый драйвер через штатный PlatformControlClient отправляет
  подписанное чтение DOC-091 на HTTPS listener выделенной платформенной
  роли. Другой Result ID, другой Workflow Run и отзыв Policy отклоняются
  одинаково. Разрешённый ответ содержит результат преемника и точный
  hash сохранённого плана независимой проверки. QA Review ещё отсутствует.
- Два независимых read-only review оценили проекцию, полномочия
  назначения и границы доказательства. Добавлена негативная проверка
  другого Workflow Run. HIGH/CRITICAL открытых нет.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-330--проекция-результата-handoff-для-manager).
- Обновлены тест, ADR, handoff, status, gaps, паспорт группы,
  traceability, ECC и отчёт. API, контракты, права и миграции
  без изменений.

| Проверка | Результат |
|---|---|
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Первый прогон exit 1, 1 failed. Тест ожидал ACCESS_DENIED, исправлено на контрактный RESOURCE_NOT_FOUND с явной проверкой вызова Policy. Итоговый exit 0, 1 passed, 0 skipped, 34.17 с pytest. `/tmp/aires-g03-330-native-final.log` |
| `make pre-push-fast infra-scan-secrets` | Exit 0, Ruff, mypy, import-linter, 2395 passed, 0 skipped, 3 прежних предупреждения OpenTelemetry. 0 находок сканера. `/tmp/aires-g03-330-fast-final.log` |
| `backend/.venv/bin/ruff check backend/tests/integration/postgres/native_handoff_scenario.py` и `git diff --check` | Exit 0 |

В тесте использованы подготовленный Plan, локальный ответ модели и
синтетические Policy. Вызовы Backend-потребителя и DOC-091 делает
тестовый драйвер. Штатный host с управляемым запуском QA, Manager
Activity с решением, завершение Plan и остальные ветки S24 открыты.
Штатная публикация HANDOFF выключена. Групповые pre-pr и Linux CI
ещё не выполнены.

## LangGraph и контрольная точка преемника HANDOFF

**ADR-329 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0,
native Temporal 1.29.7.

- `backend/tests/integration/postgres/native_handoff_scenario.py`
  запускает штатный WorkerReasoning через worker_runtime_worker.
  Вход и результат используют подписанный приватный Worker API.
  LangGraph читает и сохраняет контрольные точки через выделенную
  роль Backend. После сохранения результата контрольная точка
  содержит один канал с его ID. Запрос к этому checkpoint с хешем
  токена источника получает HTTP 404 без контрольной точки.
- Тестовый LLMGatewayPort проверяет вызов для точного назначения,
  профиля и назначения модели HANDOFF. Повтор WorkerReasoning
  возвращает ранее записанную квитанцию после чтения existing_result_id.
  Gateway вызывается один раз. Сохраняются защищённая отмена,
  повтор записи результата, квитанция native Activity и replay.
- Два независимых read-only review проверили выполнение графа,
  полномочия попытки и содержимое checkpoint/history. Добавлен
  негативный случай чтения checkpoint. HIGH/CRITICAL открытых нет.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-329--запуск-langgraph-преемника-handoff).
- Изменены тест, ADR, отчёт, статус, handoff, gaps, паспорт группы,
  traceability и ECC. Маршруты, права, контракты и миграции без правок.

| Проверка | Результат |
|---|---|
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed, 31.43 с pytest, 0 skipped. `/tmp/aires-g03-329-native-final.log` |
| `make pre-push-fast infra-scan-secrets` | Exit 0, Ruff, mypy, import-linter, 2395 passed, 0 skipped, 3 прежних предупреждения OpenTelemetry. 0 находок сканера. `/tmp/aires-g03-329-fast-final.log` |
| `backend/.venv/bin/ruff check backend/tests/integration/postgres/native_handoff_scenario.py` и `git diff --check` | Exit 0 |

Тест использует подготовленный Plan, тестовую Policy и локальный
ответ Gateway. Проверка бюджета выполняется отдельно от вызова
Gateway. Повторный вход проверяет сохранённый Result. Восстановление
прерванного LangGraph, штатная сборка Backend и producer, реальный
вызов модели и Manager/QA приёмка остаются открытыми. Остальные
ветки S24, групповой pre-pr и Linux CI ещё не закрыты.

## Сохранение результата преемника HANDOFF

**ADR-328 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0,
native Temporal 1.29.7.

- `backend/tests/integration/postgres/native_handoff_scenario.py`
  после подтверждённой отмены источника отправляет синтетический
  WorkerResult через закрытый DOC-088. Запрос к преемнику с хешем
  токена исходной Activity получает HTTP 404 до записи результата.
  Повтор разрешённого запроса с тем же телом и ключом возвращает
  исходный ID. PostgreSQL подтверждает RESULT_SUBMITTED и одну
  запись результата с одним событием Outbox.
- Native Temporal принимает квитанцию точной Activity преемника.
  Неприведённый к dataclass payload содержит только ID WorkerRun и
  WorkerResult. Сохраняются проверки отмены точной исходной Activity
  и replay истории.
- Два независимых read-only review проверили полномочия, запись и
  границу истории. Исправлены LOW по точному HTTP-отказу и проверке
  полей квитанции. HIGH/CRITICAL открытых нет.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-328--результат-преемника-handoff).
- Изменены тест, отчёт и implementation ADR, статус, handoff, gaps,
  паспорт G03, traceability и ECC. Изменений API, контрактов, прав
  и миграций нет.

| Проверка | Результат |
|---|---|
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed, 27.76 с pytest, 0 skipped. `/tmp/aires-g03-328-native-final.log` |
| `make pre-push-fast infra-scan-secrets` | Exit 0, Ruff, mypy, import-linter, 2395 passed, 0 skipped, 3 прежних предупреждения OpenTelemetry. Сканирование секретов: 0 находок. `/tmp/aires-g03-328-fast.log` |
| `backend/.venv/bin/ruff check backend/tests/integration/postgres/native_handoff_scenario.py`, `git diff --check` | Exit 0 |

Прогон использует подготовленный Plan, тестовую Policy и
синтетический WorkerResult. Вызов модели, штатная сборка producer
и Worker host, native recovery и приёмка Manager/QA с завершением
Operation остаются открыты. Штатная публикация HANDOFF выключена.
Групповые `make pre-pr` и Linux CI ещё не выполнены для этого diff.

## Первый вход HANDOFF через закрытый Worker Platform

**ADR-327 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0,
native Temporal 1.29.7.

- `backend/tests/integration/postgres/native_handoff_scenario.py`
  отправляет запросы с хешами настоящих токенов Temporal Activity
  через HTTPS и выделенную Backend-роль. Запрос к назначению
  преемника с хешем токена источника получает HTTP 404 без envelope.
  В PostgreSQL подтверждено отсутствие запуска и записанного Gate.
  Штатный Worker-клиент получает вход с точной подписью преемника,
  повторяет чтение с новой подписью и получает тот же вход. Модельный
  профиль сверяется с реестром, парные hold привязаны к Run и grant.
- Сценарий сохраняет проверку адресной остановки источника, доменный
  CANCELLED, causation ID и replay native истории. Два независимых
  review выявили неточную проверку HTTP-отказа, гонку в повторном
  wake, потерю причины сбоя и пропуск освобождения бюджета на ошибке.
  Замечания исправлены. Проверка дедупликации внутри Workflow остаётся
  в тестах ADR-325.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-327--первый-вход-handoff-через-worker-https).
- Изменены тест и implementation ADR, handoff, status, gaps, паспорт
  группы, traceability, ECC и отчёт. Изменений API, контрактов, прав
  или миграций нет.

| Проверка | Результат |
|---|---|
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed, 27.29 с pytest, 0 skipped. `/tmp/aires-g03-327-native.log` |
| `make pre-push-fast` | Exit 0, Ruff, mypy, import-linter, 2395 passed, 0 skipped, 3 прежних предупреждения OpenTelemetry. `/tmp/aires-g03-327-fast-final.log` |
| `backend/.venv/bin/ruff check backend/tests/integration/postgres/native_handoff_scenario.py` и `git diff --check` | Exit 0 |

Сценарий использует подготовленный Plan, тестовую Policy, fixture
Worker Activity и явную сборку HTTPS-приложения. Штатный producer и
сборка host, отказ и повторный запуск преемника на native Temporal,
вызов модели и сохранение конечного результата остаются открытыми.
Штатная публикация HANDOFF выключена. Для S24 также остаются
native CONSULTATION и материализация DELEGATED_SUBTASK. Групповые
`make pre-pr` и Linux CI ещё не выполнены для этого diff.

## Защищённый сквозной HANDOFF с подтверждённой остановкой

**ADR-326 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с текущим рабочим diff. Darwin arm64, Docker 29.2.0. Native Temporal
1.29.7, Python SDK 1.36.0, PostgreSQL 16, контейнерный тест.

- Новый `native_handoff_scenario.py` запускается через Compose
  `--network --handoff`. Повторно использует подготовку Plan/Task,
  актуальный Gate и Policy binding из PostgreSQL fixtures. Фактический Start,
  Worker scheduling и poll используют защищённые Temporal identities.
  Преемник получает подписанный допуск по хэшу реального токена
  Activity, проходит `WorkerInputStart` и записывает hold бюджета
  продукта и Run под точным grant. Пробный Model Policy синтетический.
- Существующий подписанный HTTPS-маршрут берёт lease Outbox,
  доставляет адресную отмену и подтверждает `CANCELLED`. Проверены
  причинное событие в домене, единственная исходная Activity в
  истории, `ActivityTaskCanceled` и replay. Повтор вызова Backend
  по тому же wake использует сохранённую отметку доставки.
- Реальный frontend отклонял `RecordMarker`, когда SDK добавлял
  неявное поле event group входящего сигнала. `manager_workflows.py`
  теперь записывает существующий stop patch без этого поля. Пустой
  `Context` применяется только к записи маркера. Проверка токена
  Workflow Task, точного scheduled event и подписанного утверждения
  остановки остаётся на native стороне. Диагностические Go-правки
  удалены. Итоговый прогон использовал тот же Go-авторизатор ADR-325.
- Обновлены ADR, статус, паспорт G03, gaps, handoff, traceability и ECC.
  Новых контрактов, выдачи прав и миграций нет. Два независимых
  read-only review подтвердили границы теста и исправление маркера.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-326--защищённый-сквозной-handoff).

| Проверка | Результат |
|---|---|
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed, 29.08 с pytest. Источник CANCELLED по событию из реальной истории, бюджеты подтверждены на PostgreSQL. `/tmp/aires-g03-326-native-final.log` |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'active_handoff_reopens or (active_handoff_wake and cancel)' --tb=short` | Exit 0, 6 passed, 43 deselected. Отмена, recovery и replay. `/tmp/aires-g03-326-temporal.log` |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_worker_start_facts.py -k 'handoff_reserves or configured_gate_reaches_ready' --tb=short` | Exit 0, 4 passed, 27 deselected. Три варианта резерва HANDOFF и Gate. `/tmp/aires-g03-326-postgres.log` |
| `make pre-push-fast` | Exit 0, 2395 passed, Ruff, mypy, import-linter. Три прежних предупреждения OpenTelemetry. `/tmp/aires-g03-326-fast-final.log` |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 82 passed, шесть контрактных проверок, 0 находок. `/tmp/aires-g03-326-contracts.log` |
| `make infra-check` и `git diff --check` | Exit 0, четыре профиля Compose без нарушений. `/tmp/aires-g03-326-infra.log` |

Сценарий заканчивается на доменной остановке исходного Run.
Подготовка Plan и Manager решения выполняется тестовой композицией.
Проверка WorkerInputStart выполняется через подписанную авторизацию
в Backend без отдельного Worker HTTP процесса. Вызов реальной модели,
итоговый результат преемника и закрытие Operation вне доказательства
этого прогона. Штатная публикация HANDOFF выключена. Для закрытия S24
остаются штатная композиция, native CONSULTATION и точная
материализация DELEGATED_SUBTASK. Групповые pre-pr и Linux CI открыты.

## Восстановление HANDOFF после ошибки Activity преемника

**ADR-325 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Go 1.27.4,
Docker 29.2.0, Temporal CLI dev и native Temporal 1.29.7.

- `manager_workflows.py` сохраняет wake, пока Activity преемника
  открыта. После terminal ActivityError Plan снова обрабатывает
  координацию и читает подписанное назначение для ещё живого источника.
  Ранее запланированные WorkerRun остаются в наборе попыток.
  Квитанции каждого Run продолжают обрабатываться обычным путём.
- Завершение источника, общая отмена и точная адресная остановка
  прекращают чтение нового назначения. Ответ PENDING после stop не
  запускает платный review. Тайм-аут или потеря ответа Activity
  сами по себе не подтверждают исход передачи. Backend и native
  frontend требуют действующий источник и точный новый dispatch.
- Native принимает новый marker из allowlist Plan v2. Перед
  активацией Manager Workflow обновляется native frontend.
  Старые истории сохраняют прежний порядок ожидания. Новых API,
  схемы, миграций, действий или grants нет.
- Обновлены ADR, статус, паспорт, известные пробелы, handoff,
  traceability и ECC. Два независимых read-only review подтвердили
  совместимость, точную остановку и ограничение команд. MEDIUM по
  ответу PENDING закрыт, новых CRITICAL/HIGH нет.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-325--восстановление-после-сбоя-преемника-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'active_handoff or retry_preflight or resolves_duplicate_coordination' --tb=short` | Exit 0, 16 passed, 32 deselected. Прогон начат до добавления отдельного сценария остановки при PENDING. `/tmp/aires-g03-325-temporal.log` |
| Та же команда с `-k active_handoff_reopens` | Exit 0, 5 passed, 44 deselected. Новый wake до и после отказа, дублирование, replay старой истории, точный stop во время lookup и PENDING. `/tmp/aires-g03-325-recovery.log` |
| `make pre-push-fast` | Exit 0, Ruff, mypy, import-linter и 2395 passed. Три прежних предупреждения OpenTelemetry. `/tmp/aires-g03-325-fast.log` |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 82 passed, 0 находок. `/tmp/aires-g03-325-contracts.log` |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/temporal_auth_poc` | Exit 0, оба Go-прогона зелёные. `/tmp/aires-g03-325-go.log` |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-successor-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed. Защищённый smoke с повторной доставкой Outbox. `/tmp/aires-g03-325-native.log` |
| `git diff --check` | Exit 0. |

Temporal dev проверяет настоящий Workflow history с тестовыми портами.
Полная цепочка HANDOFF, отдельный `make pre-pr` и Linux CI входят
в оставшуюся групповую приёмку.

Пока Temporal считает Activity преемника открытой, wake ждёт её
исхода. Штатная публикация HANDOFF выключена. Следующий шаг —
сквозная приёмка HANDOFF с бюджетом и подтверждённой остановкой
на защищённом native стеке.

## Истечение Policy и бюджет преемника HANDOFF

**ADR-324 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с текущим рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, PostgreSQL 16 Testcontainers.

- `manager_coordination_control.py` проверяет срок прежнего Policy
  binding в пределах текущего окна заявки. Резерв ещё не начатого
  преемника с истёкшим допуском перестаёт блокировать новый выбор по
  отдельной подписанной заявке. Точный повтор прежней команды
  возвращает сохранённое решение. Старое назначение по-прежнему
  отклоняется на wake, регистрации Activity и записи binding.
- `test_worker_coordination.py` на реальных ролях PostgreSQL проверяет
  этот переход при ещё действующих grant и lease. Тест проверяет
  фактические hold на продукт и Run для конкретного grant преемника
  после подтверждённой передачи и истечения старого Policy binding.
  При смене Activity attempt старый hold отклоняется. Текущая попытка
  может создать свой hold. Отзыв grant прекращает допуск к dispatch.
  `test_plan_worker_start_facts.py` добавляет оплачиваемый только в
  тестовых данных профиль с фиксированными расценками.
- Модельная Policy в тесте синтетическая. Транспорт и провайдер в тесте
  не вызываются. API, миграции, данные и grants продуктивной среды
  не менялись. Обновлены ADR, статус, паспорт, gaps, handoff,
  traceability и ECC. Два независимых review. LOW по текущему окну
  заявки устранён. Новых CRITICAL/HIGH нет.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-324--policy-и-бюджет-преемника-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Exit 0, 3 passed, 19 deselected. Истечение lease до binding, отказ по Policy до старта, новый резерв, передача, парный hold и смена попытки. `/tmp/aires-g03-324-pg-verified.log` |
| `make pre-push-fast` | Exit 0, Ruff, mypy, import-linter и 2395 passed. Три прежних предупреждения OpenTelemetry. `/tmp/aires-g03-324-fast-final.log` |
| `git diff --check` | Exit 0. |

Сквозной native HANDOFF, `make pre-pr` и Linux CI входят в оставшуюся
групповую приёмку. Отдельные миграционные и wire-contract изменения
в этой дельте отсутствуют.

Если отказ получен после планирования Activity преемника, Plan
пока ждёт исходную Activity. Следующий шаг — возобновление активного
чтения в этом случае и сквозное подтверждение HANDOFF на защищённом
стеке. Штатная публикация HANDOFF выключена.

## HANDOFF во время таймера координации

**ADR-323 · 2026-11-29 · IN_PROGRESS.** Worktree `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с текущим рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, Go 1.27.4, Temporal CLI dev и native Temporal 1.29.7.

- `manager_workflows.py` использует один отдельный таймер в активном
  Plan v2. Он запускается в собственной Workflow Task. Если wake
  приходит во время таймера или вместе с его окончанием, Plan v2
  делает точное чтение назначения на доступной активации. Истечение
  таймера без wake возобновляет координацию. Завершение источника
  и отмена Operation проверяются перед обработкой.
- Новый Temporal patch сохраняет прежнюю ветку при replay.
  `assigned_completion.go` допускает marker только в существующем
  allowlist Plan v2. Сохраняются ограничения команды таймера, формата
  metadata и одного действия за Workflow Task.
- Новая ветка использует 30 секунд и для первого PREFLIGHT_WAITING.
  До patch этот повтор использовал секундный интервал. Native уже требует
  30 секунд для START_TIMER. Действующие Policy, lease и бюджет
  преемника проверяются по существующим правилам.
- Обновлены тесты Backend и Go, ADR, статус, паспорт группы, gaps,
  handoff, traceability и ECC. API, миграции и grants не менялись.
  Два read-only review, MEDIUM по совместной активации устранён.
  Новых CRITICAL/HIGH нет.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-323--handoff-во-время-таймера-координации).

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0. Ruff, mypy, 15 import contracts, 2395 passed, 3 прежних предупреждения OpenTelemetry. `/tmp/aires-g03-323-fast.log` |
| `cd backend && uv run --locked pytest -q tests/unit/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 24 passed. Включает два сценария одной активации с таймером и без wake. `/tmp/aires-g03-323-unit.log` |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'active_handoff_wake or retry_preflight or resolves_duplicate_coordination' --tb=short` | Exit 0, 12 passed, 32 deselected. Новый и старый timer replay, первая preflight попытка, один action и не более одного marker на Workflow Task. `/tmp/aires-g03-323-timer.log` |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-coordination-timer infra/temporal_auth_poc` | Exit 0. Оба Go-прогона прошли. Допуск точного marker и 30-секундного timer, отказ для сокращённой команды. `/tmp/aires-g03-323-go.log` |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 82 passed, 0 находок сканера. `/tmp/aires-g03-323-contracts.log` |
| `git diff --check` | Exit 0. |

Новый инкремент проверен на Temporal dev server, native authorizer в Go
и модульном сценарии совместной активации. Сквозной HANDOFF на защищённом
стеке, общий `make pre-pr` и Linux CI остаются частью итоговой приёмки.

Перед rollout Workflow обновляется native frontend с новым marker.
Штатная публикация HANDOFF выключена. Следующий шаг — покрыть срок
Policy/lease и бюджет, затем проверить весь HANDOFF и адресную остановку
источника на защищённом стеке.

## Восстановление чтения назначения HANDOFF

**ADR-322 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с текущим рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker 29.2.0, Go 1.27.4, Temporal 1.29.7 для native и Temporal CLI dev.

- `manager_workflows.py` сохраняет прежний Activity ID первого чтения.
  После тайм-аута или типизированной временной ошибки Workflow делает
  одно дополнительное чтение, пока исходный Run активен и Operation
  не отменена. Каждая Activity ограничена существующим 30-секундным окном.
- `manager_activities.py` и native `assigned_completion.go` принимают
  точный суффикс `/2` для чтения тех же wake и source WorkerRun.
  Авторизатор требует подписанное подтверждение wake, точного назначения
  и права планирования. При отказе по wake результат скрывает dispatch.
  При недоступной проверке Activity resume не проходит. Некорректный
  Activity ID отклоняется и при планировании, и при завершении.
- Повторный сигнал дедуплицируется. Ответ WAITING, постоянная ошибка,
  завершение источника и отмена Operation прекращают повтор чтения.
  Миграций, новых ролей, изменений DOC-089 и публичного API нет.
  Для новой версии Workflow предварительно обновляются native frontend
  и Manager Activity workers. Штатная публикация HANDOFF выключена.
- Обновлены ADR, handoff, status, известные пробелы, traceability и ECC.
  Два независимых review без новых CRITICAL/HIGH.
  [Ревью ADR-322](../reviews/G03_2026_11_29_REVIEWS.md#adr-322--восстановление-чтения-назначения-handoff).

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | exit 0, Ruff, mypy, import-linter и 2393 теста, 3 DeprecationWarning OpenTelemetry. `/tmp/aires-g03-322-fast.log` |
| `cd backend && uv run --locked pytest -q tests/unit/test_manager_worker_review_workflow.py --tb=short` | exit 0, 22 passed. Из них семь вариантов временной ошибки, тайм-аута, постоянного отказа, завершения источника, отмены и режима без patch. `/tmp/aires-g03-322-unit.log` |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py --tb=short` | exit 0, 41 passed. Этот прогон собрал тесты до добавления сценария истории без patch. `/tmp/aires-g03-322-temporal.log` |
| Та же команда с `-k active_handoff_wake` | exit 0, 5 passed, 37 deselected. Включает replay с успешным восстановлением, ожиданием и историей без patch. `/tmp/aires-g03-322-temporal-handoff.log` |
| `make contracts-check contracts-test infra-scan-secrets` | exit 0, 82 passed, шесть контрактных проверок, 0 находок сканера. `/tmp/aires-g03-322-contracts.log` |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-handoff-wake-recovery infra/temporal_auth_poc` | exit 0, оба запуска Go test завершились успешно, включая точную авторизацию `/2` и отказ для ошибочных суффиксов. Build выводит статус пакета. `/tmp/aires-g03-322-go.log` |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-wake-recovery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | exit 0, 1 passed. Smoke защищённого стека с повторной доставкой Outbox. Сквозной HANDOFF с восстановлением чтения остаётся отдельной проверкой. `/tmp/aires-g03-322-native.log` |
| `git diff --check` | exit 0. |

`make pre-pr` и Linux CI остаются групповыми воротами перед VERIFIED.

Следующий шаг — обработать сохранённый wake во время уже запущенного
координационного таймера в пределах действующего native правила одной
команды на Workflow Task. Затем проверить срок Policy и lease вместе
с точным successor dispatch и отменой источника на защищённом стеке.

## Защищённая доставка и запись отмены HANDOFF

**ADR-321 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16 Testcontainers, Temporal 1.29.7 и Temporal CLI dev.

- 0137 добавляет namespace и точное назначение для HANDOFF Outbox.
  INSERT trigger заполняет маршрут и для старого writer. Миграция
  связывает ранее ожидающие записи после проверки exact stop authority.
  Обычный dispatcher продолжает их исключать. Подписанный dispatcher
  использует прежний lease ID, owner, attempt, replay generation,
  срок и nonce. Новых grants или запросов в публичном API нет.
- Backend отправляет компактный сигнал и ожидает факт остановки.
  Native poll проверяет ActivityTaskCanceled, точный scheduled event
  и причинную команду отмены. Подтверждение хранится под отдельным
  хэшем в существующих квитанциях. Backend повторно сверяет источник
  под блокировкой и атомарно пишет CANCELLED, `worker_run.cancelled`
  и аудит. При FAILED или TIMED_OUT сохранённый исход остаётся.
- Позднее подтверждение возвращает проверенную запись в очередь
  один раз, меняет поколение lease и не вызывает повторный сигнал.
  Оба порядка прихода факта и карантина используют блокировку одной
  строки. Второе исчерпание после возврата оставляет операционный карантин.
- Два независимых read-only review нашли и закрыли MEDIUM по потере
  ответа и позднему факту. Ревью подтвердило обратный порядок по коду.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-321--защищённая-доставка-и-подтверждение-остановки).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Exit 0, 2 passed, 19 deselected, 0 skipped, 66.95 с. Реальные PostgreSQL, роли и подписанные lease и receipt. Temporal RPC подменён. Отказы чужому namespace и старому lease, карантин до receipt, ровно одна запись отмены и повтор 204. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k active_handoff_wake --tb=short` | Exit 0, 3 passed, 37 deselected, 0 skipped, 13.68 с. Реальный dev Temporal подтвердил причинную ссылку ActivityTaskCanceled и replay. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_assigned_delivery_api.py tests/integration/postgres/test_event_delivery.py --tb=short` | Exit 0, 28 passed, 0 skipped, 31.18 с. Legacy signed delivery, lease, retries. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 18.02 с. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 82 passed, 0 skipped, pytest 12.55 с, 0 находок. |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-handoff-delivery infra/temporal_auth_poc` | Exit 0. Основные и PostgreSQL tagged Go-тесты включая точную причинность и отказ чужой Activity. |
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or handoff_outbox_route_upgrade or upgrade_from_empty' --tb=short` | Exit 0, 9 passed, 61 deselected, 0 skipped, 22.36 с. Upgrade с 0136 и с пустой базы, drift, grants и RLS. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-delivery infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed, 0 skipped, 92.57 с. Прежний native workflow через mTLS и PostgreSQL 0137. |
| `git diff --check` | Exit 0. |

При выкладке сначала миграция, затем listener и native authorizer,
затем dispatcher. Позитивный HANDOFF с реальным native RPC на всём
стеке ещё не доказан. Штатное создание HANDOFF закрыто до проверки,
восстановления wake и общего бюджета. `make pre-pr` и Linux CI
относятся к финальной проверке группы.

## Узкий native допуск отмены HANDOFF

**ADR-320 · 2026-11-29 · IN_PROGRESS.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers, зафиксированный Temporal 1.29.7.

- Владелец разрешил DOC-068 v1.18 и один `EXECUTE` для Platform API.
  Редакция, Registry и manifest v1.25 обновлены. Рабочий внутренний
  контракт native auth-control v1.8 сохраняет прежние пути и добавляет
  `authorize-handoff-source-stop` с ответом 204 без тела.
- 0136 сверяет точную запись Outbox, причинный первый старт, HANDOFF,
  исходный dispatch и последнюю native квитанцию под прежними границами
  RLS. Другие роли не получают новых прав. Аудит успешного допуска
  использует текущие nonce и authorization audit. Backfill отсутствует.
- Go принимает сигнал только от cancellation identity. Poll сверяет
  сигнал с открытым Activity в выданной истории и регистрирует
  подтверждение для конкретной Workflow Task и Scheduled Event ID.
  Допускается одна команда. Пустой heartbeat источника использует этот
  допуск после явного отказа обычной проверки. Backend-доступ Worker
  к данным, моделям и результату остаётся закрытым.
- Два независимых read-only review проверили изоляцию SQL и историю.
  MEDIUM по позднему сигналу исправлен. Команда для уже допущенного
  события остаётся применимой к тому же открытому Activity после
  терминального доменного перехода или карантина. Новый сигнал и
  heartbeat при этих состояниях отклоняются. [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-320--native-допуск-отмены-источника).

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 32.67 с. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 82 passed, 0 skipped, pytest 14.46 с, 0 находок. |
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or handoff_stop_authority or upgrade_from_empty' --tb=short` | Exit 0, 9 passed, 60 deselected, 0 skipped, 25.95 с. Empty/0135, SQL drift, RLS и единственный разрешённый EXECUTE. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Последовательный повтор exit 0, 2 passed, 19 deselected, 0 skipped, 45.71 с. Signed ar2, неправильные ссылки, устаревшая квитанция, карантин и поздний терминальный переход. Предыдущий параллельный прогон получил 403 в проверке wake до первого старта. |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-handoff-stop infra/temporal_auth_poc` | Exit 0. Go-тесты прошли с обычной и PostgreSQL tagged сборками. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-handoff-stop infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Повтор exit 0, 1 passed, 0 skipped, 81.59 с. Temporal, PostgreSQL, mTLS, обычный Worker и отказ heartbeat после отзыва вне HANDOFF. Первый прогон завершился таймаутом в Worker transport. |
| `git diff --check` | Exit 0. |

Штатная доставка HANDOFF закрыта до защищённого маршрута Outbox,
подтверждения `worker_run.cancelled` и позитивного end-to-end прогона.
Полный `make pre-pr` и Linux CI относятся к общей приёмке G03.

## Адресная отмена источника HANDOFF

**ADR-319 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers, закреплённый Temporal CLI dev server.

- `handoff_cancellation.py` разрешает только исходный Run и dispatch
  по событию отмены с причинным первым стартом преемника. Проверяются
  tenant, тот же Plan/Task/Workflow Run, явное Manager решение,
  `CANCEL_REQUESTED` и отзыв исходного grant. Транзакция завершается
  перед RPC. Сигнал содержит три ссылки и использует ID события
  как стабильный Temporal request ID.
- `orchestration/manager_workflows.py` проверяет точный source Run и его
  dispatch, ждёт завершения отмены и продолжает обрабатывать преемника.
  Повторы не добавляют команд отмены. Поддерживается replay. Локальный
  Workflow тест использует реальный Temporal с тестовым Backend.
- `outbox_repository.py` сохраняет pending команду HANDOFF до
  подключения защищённого маршрута. Общий claim и replay её обходят.
  Миграции, публичные контракты и полномочия ролей для текущего среза
  не менялись.
- Два независимых read-only review проверили связку источника,
  повторы и границу native. MEDIUM до включения. Пустой heartbeat
  блокируется после отзыва grant, поэтому требуется отдельный узкий
  контрольный путь остановки. Авторизация native команды требует
  подтверждения точного scheduled event ID. [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-319--адресная-отмена-источника-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k active_handoff_wake --tb=short` | Exit 0, 3 passed, 37 deselected, 0 skipped, 13.33 с. Точный источник/dispatch, повтор сигнала, ожидание отмены и replay. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Exit 0, 2 passed, 19 deselected, 0 skipped, 39.63 с. RLS, точный источник, отказ чужому маршруту, rollback первого входа, повтор RPC, защита pending Outbox. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 21.16 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_assigned_delivery_api.py --tb=short` | Exit 0, 1 passed, 0 skipped, 12.64 с. Совместимость текущего допуска Outbox. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 40 passed, 0 skipped, 230.92 с. Финальный повтор на фиксированном исходнике после смешанной загрузки файлов в первом прогоне. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_event_delivery.py --tb=short` | Exit 0, 27 passed, 0 skipped, 21.94 с. Прежние claim, leased delivery, replay. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 81 passed, 0 skipped, 10.67 с, 0 находок. |
| `git diff --check` | Exit 0. |

Штатный native путь отмены и публикация HANDOFF закрыты. Следующий
срез проверит сохранённый Outbox, выданную Activity и точную команду
нативной авторизации. Авторизованный ответ Worker/Temporal потребуется
для записи `worker_run.cancelled`. Полный `make pre-pr` и Linux CI
относятся к приёмке группы.

## Запуск преемника в активном Workflow

**ADR-318 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `manager_workflows.py` запускает до одного точного преемника через
  существующую Worker Activity, пока источник продолжает работу.
  `manager_activities.py` передаёт DOC-089 v1.3 сохранённый wake и точный
  исходный Run. История содержит только ссылки. Повторный wake, WAITING,
  завершившийся источник и отозванное назначение ограничивают запуск.
  Старые истории учитываются patch-маркером.
- `assigned_completion.go` связывает результат с тем же wake, источником,
  dispatch и Workflow Run через существующий подписанный auth-control.
  После этого применяется обычная проверка допуска к Worker Activity.
  При устаревшем результате история получает WAITING. Ошибка доступа к
  авторизатору остаётся повторяемой.
- Backend и 0135 сохраняют SQL-сигнатуру и grants. Пара селекторов
  действует в транзакции и требует подтверждение от обновлённой
  функции. Схема до 0135 не может подтвердить точную проверку.
  Изменены функция и snapshot. Backfill и правки canonical-контрактов
  для этого инкремента не требуются.
- Два независимых read-only review проверили determinism, ACL и
  смешанные версии. Замечание по смешанным версиям исправлено.
  Таймер координации может задержать wake до 30 секунд. После
  исчерпания повторов чтения нужна отдельная доставка.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-318--запуск-преемника-в-активном-workflow).

| Проверка | Результат |
|---|---|
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 17.16 с. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, 81 passed, 0 skipped, pytest 8.24 с, 0 находок. |
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or active_handoff' --tb=short` | Exit 0, 9 passed, 59 deselected, 0 skipped, 14.82 с. Сохранены OID, ACL, owner, grants и RLS. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Exit 0, 2 passed, 19 deselected, 0 skipped, 38.55 с. Реальные роли, атомарный вход и подписанный auth-control, неверный dispatch, источник и неполная связка. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'active_handoff_wake or handoff_readiness_runs' --tb=short` | Exit 0, 10 passed, 29 deselected, 0 skipped, 13.53 с. Локальный Temporal, Backend double, старт до завершения источника, READY/WAITING, повторный wake и replay. |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-active-handoff infra/temporal_auth_poc` | Exit 0. Go-тесты прошли в основной и PostgreSQL tagged сборках. Проверены точные ссылки, отказ, недоступность и запрет выбрать источник. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 39 passed, 0 skipped, 221.88 с. Включает полный набор replay и прежние сценарии Manager. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_plan_dispatch_wake.py tests/integration/postgres/test_migrations.py::test_persist_001_upgrade_from_empty_reaches_head --tb=short` | Exit 0, 6 passed, 0 skipped, 13.60 с. Прежние wake и чистая установка. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-active-handoff infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed, 0 skipped, 77.53 с. Прежний assigned workflow в Temporal 1.29.7, PostgreSQL и mTLS с 0135. |
| `git diff --check` | Exit 0. |

Штатная публикация HANDOFF выключена. Для её включения остаются
адресная отмена по команде атомарного первого входа, восстановление
доставки и истёкшего допуска, сквозное резервирование бюджета и
позитивный прогон HANDOFF через native Temporal и PostgreSQL. Полный
`make pre-pr` и Linux CI относятся к приёмке группы.

## Точное чтение преемника по wake

**ADR-317 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- Утверждённый DOC-089 v1.3 принимает `wakeEventId` и
  `sourceWorkerRunId` только вместе в существующем ar2 действии.
  Старый запрос и формы READY/WAITING сохраняются. Обновлены
  canonical DOC-089, зеркало, Registry, manifest v1.24 и NCP-34.
- `platform_v2.py`, `platform_control.py` и
  `platform_control_client.py` поддерживают парный режим.
  Миграция 0134 использует прежнее SQL действие и закрытый helper.
  Проверяются exact assignment, Operation, Workflow Run, source,
  положительный committed wake и действующая native eligibility.
  Выданный, неверный или устаревший dispatch даёт WAITING для
  действующего назначения. Права ролей, таблицы и данные сохранены.
- PostgreSQL и подписанный ASGI проверяют точный READY, чужое назначение,
  другой Workflow Run, неверные или неполные селекторы, изменение
  подписанного тела, обычный запрос после WAITING, отсутствие read
  после выдачи и отказ прямого EXECUTE закрытого helper.
- Два независимых read-only review завершены. [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-317--точное-чтение-handoff-по-wake).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or active_handoff_dispatch_upgrade' --tb=short` | Exit 0, 8 passed, 59 deselected, 0 skipped, 8.74 с. Empty/0133 upgrade, drift, grants и RLS. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_dispatch_wake.py tests/integration/postgres/test_worker_execution_host.py --tb=short` | Exit 0, 30 passed, 0 skipped, 133.63 с. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-active-readiness-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed, 0 skipped, 76.13 с. Прежний Workflow/read dispatch с 0134 в изолированных Temporal 1.29.7, PostgreSQL и mTLS. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 13.63 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 7.89 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Обработка wake в активном Workflow, native schedule преемника и
адресная отмена остаются отдельными срезами. Восстановление истёкшего
допуска и сквозной бюджет остаются открыты. Полный `make pre-pr` и
финальный Linux CI относятся к приёмке группы.

## Публикация назначения преемника HANDOFF

**ADR-316 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `coordination_execution_admission.py` принимает точные HANDOFF
  candidates только с двумя явными флагами. Сверяются Task, Plan
  Operation, READY Gate и ID решения. Сканер может связать допуск
  и опубликовать dispatch, а также завершить публикацию ранее
  сохранённого живого binding без повторного Policy.
- Перед записью блокируются Plan assignment и Operation, затем
  исходный и дочерний Run и grants. Повторно проверяются действия
  Manager, актуальность резерва, Policy и Gate lease. Источник
  сохраняет RUNNING и grant до первого входа преемника.
- PostgreSQL проверяет штатные assign/read и committed wake. Точный
  повтор возвращает прежний event ID, а другой Workflow Run получает
  отказ. Использованы существующие контракты, схема и права ролей.
- Штатный Worker Host сохраняет режим по умолчанию. Для включения
  нужны выбор точного преемника в активном Workflow, восстановление
  истёкшего binding и адресная отмена. Здесь проверяется подготовка
  wake в PostgreSQL. Отправка сигнала и сквозной native HANDOFF
  входят в последующие проверки.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-316--публикация-назначения-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Exit 0, 2 passed, 19 deselected, 0 skipped, 36.39 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_dispatch_wake.py tests/integration/postgres/test_worker_execution_host.py --tb=short` | Exit 0, 30 passed, 0 skipped, 135.67 с. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 16.96 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 9.18 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Полный `make pre-pr` и финальный Linux CI остаются частью приёмки G03.

## Защищённый первый вход HANDOFF

**ADR-315 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `plan_worker_start_facts.py`, `readiness_dispatch.py` и
  `worker_input_start.py` повторно строят Gate точного резерва.
  Связь проверяется внутри транзакции перед первым подтверждением
  по назначению, grant, lease, собственному Context и сроку.
  Действующий срок источника и Policy проверяется до передачи.
  Срок использования модели после передачи ограничен собственным
  grant, дедлайном, Policy модели и credential преемника.
- Миграция `0133` допускает выдачу только точного живого HANDOFF.
  Первый старт с подлинной квитанцией и записанным входом откатывается
  без атомарной передачи. Отложенный триггер требует адресную команду
  со статусом PENDING и точным конвертом. Триггер применяется к
  явному HANDOFF APPROVE с self-reference, включая совместимость
  с историческими ссылками. Добавлен в аудит owner-only триггеров
  с проверкой отсутствия прямого EXECUTE у runtime.
  Новых grants, внешних API, колонок и backfill нет.
- PostgreSQL тест регистрирует первую и следующую квитанции штатной
  SQL-функцией под Platform ролью. Использует подписанный
  Worker API credential и реальный Backend prepare/confirm без
  отключения триггеров. Проверяет чужой Workflow, отказ commit
  при отсутствии передачи, искажённый конверт, сбой аудита,
  точную отмену в Outbox, отзыв источника и устойчивый повтор.
  Конкретный task token и факт планирования поставляет fixture.
- Независимые code и Runtime/DB review завершены. MEDIUM по
  содержимому конверта устранён. [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-315--защищённый-первый-вход-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k 'handoff_reserves or prepared_coordination' --tb=short --maxfail=1` | Exit 0, 14 passed, 7 deselected, 0 skipped, 73.63 с. Регрессия исторических HANDOFF-ссылок исправлена. |
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or handoff_first_entry_upgrade' --tb=short` | Exit 0, 8 passed, 58 deselected, 0 skipped, 9.87 с. Проверены empty и upgrade с 0132, schema drift и закрытый триггер. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_worker_execution_host.py --tb=short` | Exit 0, 34 passed, 0 skipped, 141.51 с. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-active-readiness-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed, 0 skipped, 75.10 с. Изолированный native Temporal 1.29.7, PostgreSQL и mTLS. Регрессия существующего Workflow и квитанций на 0133. Положительный HANDOFF не планируется этим fixture. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 15.48 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 9.04 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Фоновый scanner HANDOFF остаётся закрытым. Сквозной live Temporal,
восстановление истёкшего допуска, резервирование бюджета нового
HANDOFF и доставка и подтверждение отмены входят в дальнейшую работу.
Полный `make pre-pr` и финальный Linux CI относятся к приёмке группы.

## Полномочия преемника после передачи HANDOFF

**ADR-314 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- Миграция 0132 связывает HANDOFF с точным immutable решением,
  парой событий WorkerRun по causation, исходным отозванным grant
  и собственным назначением, Gate и grant преемника. Общие проверки
  действующей последней квитанции, текущего Gate, grant, Context и
  профиля остаются обязательными. Legacy coordination продолжает
  требовать действующий источник и период исходного Policy.
- Повторный вход и существующая модельная проверка бюджета используют
  сохранённый HANDOFF envelope. Python распознаёт HANDOFF при
  чтении и в существующем model ledger. Схема данных, внешние API и
  права ролей сохранены. Отражены внутренние SQL-функции в snapshot.
- PostgreSQL-сценарий проверяет точный факт передачи, подмену
  идентификаторов, отзыв прав преемника, неверный digest, переход
  источника в FAILED и истечение прежнего допуска. Выдачу проверяет
  действующая роль `ai_res_worker_platform_api`. Первый вход в этом
  сценарии моделируется синтетической квитанцией и двумя временно
  отключёнными native-триггерами. Проверка бюджетного входа не
  включает новую резервацию и вызов модели.
- Два независимых read-only review завершены. MEDIUM по зависимости
  от статуса источника закрыт. [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-314--полномочия-преемника-после-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k 'handoff_reserves and expired_deadline' --tb=short` | Exit 0, 1 passed, 20 deselected, 0 skipped, 20.54 с. |
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or handoff_successor_upgrade' --tb=short` | Exit 0, 8 passed, 57 deselected, 0 skipped, 14.18 с. Проверены empty и upgrade с 0131, schema drift, grants и RLS. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_assigned_worker_model_budget.py --tb=short` | Exit 0, 66 passed, 0 skipped, 201.25 с. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 18.02 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 9.45 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Перед включением нужны native первый вход с согласованным сроком его
финальной проверки, возобновление новой Activity, сквозной бюджет,
восстановление истёкшего допуска и доставка/подтверждение отмены.
Полный `make pre-pr` и финальный Linux CI остаются частью приёмки G03.

## Атомарная передача при первом старте HANDOFF

**ADR-313 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `worker_handoff_transfer.py` подтверждает старт и проверяет точный
  HANDOFF binding, совпадение Task/Operation, назначение и актуальный
  Policy lease. В той же точке сохранения отзывает действующие grants
  источника, переводит его в CANCEL_REQUESTED, создаёт доменное событие,
  адресную запись Outbox и аудит. Grant преемника действует.
  `readiness_dispatch.py` вызывает эту команду после revalidation.
- Запись Outbox содержит ссылки на точные Plan assignment,
  Workflow Run и Worker dispatch источника. Causation указывает на
  событие старта, созданное внутри команды. PostgreSQL schema, роли и
  API-контракты сохранены. Состояние Operation остаётся RUNNING.
- Сначала тест проверяет отказ действующих DB-ограничений первого
  входа. Для проверки доменной транзакции он затем в изолированной
  БД имитирует admission, временно отключая два native-триггера.
  Проверены чужое назначение, rollback при отказе аудита даже при
  перехвате ошибки внутри внешней транзакции, точные ссылки Outbox
  и отказ повторного старта. Это evidence доменной транзакции.
- Фоновая активация остаётся закрытой. До сквозного теста нужны
  native первый вход, повторное чтение и бюджет по собственному
  допуску преемника после передачи, обработка истёкшего допуска,
  адресная доставка команды и подтверждение отмены. Полный
  `make pre-pr` и финальный Linux CI входят в общую приёмку.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-313--транзакция-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_worker_start_facts.py --tb=short` | Exit 0, 30 passed, 0 skipped, 112.29 с. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 14.83 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 9.15 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

## Допуск Policy для точного резерва HANDOFF

**ADR-312 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `worker_coordination.py` использует существующий Backend binder и
  отдельную Policy. До и после Policy он проверяет точное назначение
  Plan v2 с правом координации и действиями readiness, живой резерв
  той же Task и Operation, READY с ID решения HANDOFF, lease, grant,
  scope и бюджет преемника. Решение, binding и audit записываются
  одной транзакцией. Точный повтор использует прежнюю запись.
- `0131_handoff_execution_binding.py` расширяет правила существующей
  таблицы. Новых ролей, grants, wire-полей и backfill нет. SQL
  сверяет точный снимок, новую попытку и живое назначение. Native
  dispatch SQL и `readiness_dispatch.py` блокируют первый старт.
  Сканер оставлен закрытым для нового binding до атомарной активации.
- Два независимых read-only ревью подтвердили закрытие MEDIUM после
  добавления повторного контроля прав readiness. Тест отзывает право
  во время вызова Policy, проверяет отсутствие записи, точный повтор
  после восстановления и действующий grant исходного Worker.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-312--допуск-policy-для-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` до реализации | RED exit 1, 2 failed, 19 deselected, 22.85 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py --tb=short` | Exit 0, 21 passed, 0 skipped, 89.44 с. |
| `cd backend && uv run --locked pytest -q tests/unit/test_migration_graph.py tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'migration_graph or schema_drift or handoff_binding_upgrade' --tb=short` | Exit 0, 8 passed, 56 deselected, 0 skipped, 11.28 с. Проверены empty и upgrade с 0130, schema drift, grants и RLS. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_worker_runtime_readiness.py tests/integration/postgres/test_plan_primary_producer.py --tb=short` | Exit 0, 53 passed, 0 skipped, 58.59 с. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 15.44 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 8.88 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Нужны атомарный старт и отзыв полномочий источника, восстановление
после истечения допуска, доставка адресной отмены и сквозное native
подтверждение. Полный `make pre-pr`, финальный Linux CI и production
Policy для нового пути остаются условиями приёмки.

## Оценка HANDOFF во время исходной Activity

**ADR-311 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Локальная среда Darwin arm64 и изолированный Linux
контейнер с Go 1.27.4 и Temporal 1.29.7.

- `manager_workflows.py` запускает существующую оценку DOC-089 во время
  исходной Activity по точному уведомлению о координации. Потеря
  квитанции записи также допускает чтение. Backend определяет
  доступность входа по живому резерву и назначению. Повторное
  уведомление с тем же хешем и потеря ответа платной Activity сохраняют
  ограничение на повторный вызов модели.
- `manager_activities.py` использует ограниченный режим чтения, который
  возвращает только хеш либо ожидание. Другой dispatch не скрывает
  активный вход оценки. Максимум два цикла чтения на уведомление,
  каждый с существующей политикой повторов временных ошибок.
  Если вход всё ещё недоступен, нужен следующий подходящий сигнал.
- `assigned_completion.go` принимает новый replay marker и проверяет
  формат ID, назначение, предельный таймаут, форму результата и хеш.
  Выкладка валидатора должна предшествовать включению обновлённого
  Manager Runtime. Публичные контракты, миграции и grants не менялись.
- Два независимых read-only review завершены. По замечаниям исправлены
  коллизия с другим dispatch и восстановление после временного ожидания.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-311--оценка-handoff-во-время-исходной-activity).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k handoff_readiness_runs_once_during_source_activity --tb=short` | Exit 0, 8 passed, 29 deselected, 0 skipped, 11.85 с. Локальный Temporal, тестовые Backend и модель. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 37 passed, 0 skipped, 220.57 с. |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-active-readiness-final infra/temporal_auth_poc` | Exit 0. Go-тесты с обычной и `temporal_postgres_probe` сборками прошли. Digest образа `sha256:a64dadc97e44a44386158f9a0f8e7d680f95e3a3edbb2e043b9197fa5e15a5bf`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-active-readiness-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed, 0 skipped, 74.04 с. Temporal, PostgreSQL и mTLS. Два lookup с ожидающим результатом приняты валидатором при отказе в координации и живой исходной Activity. Assessment отсутствует. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, три предупреждения OpenTelemetry, pytest 18.12 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 8.26 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Положительная оценка проверена в локальном Temporal с тестовыми Backend
и моделью. Сквозная активация преемника требует отдельного допуска
Policy, атомарного первого старта с отзывом grant источника и адресной
отмены. Полный `make pre-pr`, финальный Linux CI и production модель
в этом срезе не проверялись.

## Подписанная оценка преемника по DOC-089

**ADR-310 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `manager_readiness_input.py` поддерживает явную конфигурацию
  Context, определения Worker и срока заявки для HANDOFF. Backend
  выбирает живой резерв той же Task и Operation под блокировками.
  Точный Context уже входит в `inputSha256` DOC-089. Срок выдачи
  ограничен текущими полномочиями источника и преемника.
- `manager_coordination_control.py` исключает Context прежнего резерва
  в той же Operation. `manager_readiness_control.py` требует для
  HANDOFF существующие read/record и точный хеш. Сверяются input Policy
  и отдельная decision Policy. Точный повтор и параллельный точный повтор
  возвращают одну квитанцию. Поздняя запись с новым ID получает конфликт.
- `readiness_dispatch.py` сверяет действие чтения у назначенного
  Manager при допуске Gate. Audit связывает чтение и запись с ID резерва.
  Реализовано через действующий DOC-089 v1.2, совместимо с прежними
  клиентами. Потребности в миграции или новых DB grants нет.
- Подписанный ASGI/PostgreSQL тест охватывает чужое назначение,
  Workflow Run, отключённую конфигурацию, недействующий старый резерв,
  повтор старого Context, запрет Policy, подмену хеша и legacy-обход.
  Оценка проходит от подписанного POST до READY без dispatch. Policy
  в проверке тестовая. Ревью обнаружило legacy-обход и неполную защиту
  от повторного Context. Применены исправления и регрессии.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-310--подписанная-оценка-преемника).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_manager_readiness_control.py tests/integration/postgres/test_plan_worker_start_facts.py --tb=short` | Exit 0, 37 passed, 0 skipped, 142.41 с до уточнения конкурентного повтора. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` | Exit 0, 2 passed, 19 deselected, 0 skipped, 20.43 с на финальной дельте с конкурентным повтором. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, pytest 15.85 с. Три предупреждения OpenTelemetry. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 10.26 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Следующий срез связывает подтверждение резерва с запуском assessment
в Temporal, пока выполняется исходная Activity. Отдельный Policy binding,
первый старт, атомарный отзыв grant и адресная отмена входят в дальнейшую
активацию. Native HANDOFF, production модель, полный pre-pr и Linux CI
ещё требуют общей приёмки G03.

## Отдельный Readiness Gate преемника HANDOFF

**ADR-309 · 2026-11-29 · IN_PROGRESS.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 Testcontainers.

- `coordination_execution_admission.py` выбирает точный резерв, а
  `worker_coordination_authority.py` под блокировками назначенного Plan
  и исходного Run перепроверяет Task, Plan Operation, назначение,
  срок заявки, актуальный источник и отсутствие заменившего резерва.
- `plan_primary_gate.py`, `readiness_dispatch.py` и
  `modules/readiness/snapshot.py` требуют новую точную оценку Manager
  после резервирования. Gate связывает её с самостоятельными Context,
  grant и budget преемника. ID решения HANDOFF входит в snapshot digest.
  Для прежних снимков формат совпадает. Wire, миграции и роли сохранены.
- `worker_dispatch.py` и `readiness.py` сохраняют проверяемый повтор
  после `EVALUATOR_ERROR` и обновляют истёкший READY по точному снимку
  до создания отдельного Policy binding. Lease учитывает срок заявки,
  полномочия источника, собственные grant и дедлайн преемника.
  Gate не публикует native dispatch. Источник и его grant действуют.
- PostgreSQL покрывает чужой и заменённый резерв, отсутствие новой
  оценки, технический сбой, READY и обновление истёкшего READY.
  Тест записывает оценку через `ManagerReadinessControl` в прежнем
  режиме без assigned input hash и использует тестовую Policy. Это
  подтверждает серверную запись и Gate при действующей оценке.
  Штатный профиль DOC-089 ещё не выдаёт вход для оценки преемника.
- Read-only code review и профильное review выявили два случая
  восстановления. Добавлены проверки и регрессии. Пробел штатной
  выдачи входа остаётся условием активации.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-309--отдельный-readiness-gate-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` до реализации | RED exit 1, 2 failed, 19 deselected, 15.28 с. Преемник не получал Gate после записи оценки. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_primary_producer.py tests/integration/postgres/test_plan_worker_start_facts.py --tb=short` | Exit 0, 50 passed, 0 skipped, 133.73 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k handoff_reserves --tb=short` после проверки запрета dispatch | Exit 0, 2 passed, 19 deselected, 0 skipped, 19.70 с. |
| `make pre-push-fast` | Exit 0, 2386 passed, 0 skipped, 3 предупреждения OpenTelemetry, pytest 17.44 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 10.43 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без ошибок whitespace и находок. |

Native HANDOFF остаётся закрытым до защищённого Policy binding,
атомарного первого старта с отзывом источника и адресной отмены.
Production модель, native Temporal для нового пути, общий pre-pr и
Linux CI в этом срезе не запускались.

## Резервирование преемника HANDOFF

**ADR-308 · 2026-11-29 · IN_PROGRESS.** Ветка `feat/g03-worker-execution`,
HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c` с локальным diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16 Testcontainers.

- `manager_coordination_control.py` в тестовой opt-in конфигурации
  резервирует уникального подготовленного преемника в той же Task и
  Plan Operation. Сверяет назначенный Workflow, Context и его scope,
  отдельные grant и budget, capability, output schema, утверждённые
  критерии и методы проверки. Совпадающий Context и неоднозначный выбор
  закрывают путь. Действующий источник и кандидат блокируются до записи.
- `worker_coordination.py` связывает явное распоряжение со ссылкой
  на собственное неизменяемое решение. Переход преемника в WAITING_FOR_GATE
  и audit/Outbox решения фиксируются в одной транзакции. Повтор
  воспроизводит сохранённое решение. После отзыва grant или истечения
  дедлайна другая уже принятая заявка может зарезервировать нового
  преемника. Приём новых заявок по-прежнему ограничивает общая квота
  outstanding по 0092. Тест резервирования использует две принятые заявки.
- `modules/worker_coordination/admission.py` проверяет сохранение Task
  также на уровне доменного допуска. DOC-090 v1.2, схема БД, роли и
  совместимые прежние запросы сохраняются. Положительный путь выключен
  по умолчанию. Штатный Gate и native dispatch требуют отдельного binding.
- PostgreSQL тест использует настоящие Runtime роли и источник, прошедший
  текущий Gate, с тестовыми Policy и native квитанцией. Проверяет чужую
  Task, неверно привязанный Context, конкурентный повтор, откат записи,
  запрет Gate и замену недействующего резерва. Исходный Run остаётся
  RUNNING со своим grant. Независимые code и Runtime review выполнены.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-308--резервирование-преемника-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/unit/test_worker_coordination.py -k handoff_preserves` | RED exit 1, 1 failed и 18 deselected. Доменный допуск принимал другую Task. |
| `cd backend && uv run --locked pytest -q tests/unit/test_worker_coordination.py` | Exit 0, 19 passed, 0 skipped, 0.04 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py --tb=short` | Exit 0, 21 passed, 0 skipped, 88.89 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k 'handoff_reserves or configured_target_plan_gate' --tb=short` | Exit 0, 3 passed, 18 deselected, 0 skipped, 28.61 с на финальной дельте с доменным инвариантом. |
| `make pre-push-fast` | Exit 0, 2385 passed, 0 skipped, 3 предупреждения OpenTelemetry, pytest 15.93 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 10.43 с. |
| `git diff --check`, `make infra-scan-secrets` | Exit 0, без whitespace ошибок и находок. |

Следующий срез связывает актуальный резерв с собственным Gate и Policy
преемника, проверяет срок и замену старого резерва и атомарно фиксирует первый
старт и отзыв источника. Повторный вход преемника использует доказанный
собственный допуск. Native Temporal, адресная отмена после commit и общий
`pre-pr` с Linux CI относятся к последующей приёмке.

## Формирование распоряжения HANDOFF в Manager Runtime

**ADR-307 · 2026-11-29 · IN_PROGRESS.** Рабочая ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с локальным diff. Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop
29.2.0, PostgreSQL 16 и pinned Temporal CLI 1.5.1 в Testcontainers.

- `manager_coordination_reasoning.py` добавляет opt-in доверенного
  маршрута. Для положительного HANDOFF ответ модели обязан содержать
  `CANCEL_ON_SUCCESSOR_START`. Проверенный вид заявки определяет
  допустимые исходы. При другом исходе или виде ненулевое поле отклоняется.
- `manager_activities.py` передаёт типизированное распоряжение
  существующему подписанному клиенту DOC-090 v1.2. Старые запросы
  сохраняют wire. Миграции, права и канонические контракты сохраняются.
  В Temporal остаётся прежняя квитанция по ссылкам. Лимит вызовов
  модели и политика retry Activity сохраняются.
- PostgreSQL/ASGI с тестовой Policy подтверждает доставку распоряжения
  из Manager Runtime через подпись, `OPERATION_NOT_READY` и сохранение
  исходного Run, grant и pending заявки. Temporal dev-server с тестовыми
  gateway и Backend подтверждает условный допуск, пропуск распоряжения,
  неизвестное распоряжение, отказ с распоряжением и его подстановку в
  CONSULTATION. Проверены повтор сигнала, replay и отсутствие распоряжения,
  обоснования и текста заявки в истории.
- Независимые code/security review и отдельное профильное Runtime review
  завершены. Замечание LOW о формулировке формата ответа устранено.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-307--распоряжение-handoff-из-manager-runtime).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'coordination_once and handoff' --tb=short` | RED exit 1, 3 failed, 1 passed, 23 deselected, 5.51 с. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k coordination_once --tb=short` | Exit 0, 13 passed, 16 deselected, 0 skipped, 13.77 с. |
| `cd backend && uv run --locked pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py --tb=short` | Exit 0, 27 passed, 0 skipped, 207.09 с на версии перед уточнением prompt и двумя дополнительными случаями. Финальная версия проверена целевым прогоном выше. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py --tb=short` | Exit 0, 19 passed, 0 skipped, 82.65 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k signed_manager_coordination_commands_bind_version_policy_and_workflow --tb=short` | Exit 0, 1 passed, 18 deselected, 0 skipped, 15.39 с после уточнения prompt. |
| `cd backend && uv run --locked pytest -q tests/integration/test_platform_control_tls.py --tb=short` | Exit 0, 3 passed, 0 skipped, 1.29 с. Подписанный клиент проверен через локальный TLS listener. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped, pytest 9.99 с. Проверены mirror, схемы, lint и compatibility. |
| `make pre-push-fast` | Exit 0, 2384 passed, 0 skipped, 3 предупреждения OpenTelemetry, pytest 17.61 с. |
| `make backend-check`, `git diff --check` и `make infra-scan-secrets` | Exit 0, 15 import contracts, без whitespace ошибок, 0 findings. |

Включение положительного маршрута по умолчанию ждёт защищённого
назначения преемника в той же Task и Plan Operation, собственного
Gate и атомарной передачи с адресной отменой. Production model call,
положительная native приёмка, общий pre-pr и Linux CI остаются открытыми.

## Подписанное распоряжение HANDOFF

**ADR-306 · 2026-11-29 · технический срез IN_PROGRESS.** Ветка
`feat/g03-worker-execution` в `AI-RES-G02`, базовый HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` с рабочим diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0,
PostgreSQL 16 Testcontainers.

- DOC-090 v1.2 добавляет необязательное поле `sourceRunDisposition`
  в существующий подписанный запрос. `platform_v2.py` и
  `platform_control_client.py` передают типизированное распоряжение.
  `manager_coordination_control.py` проверяет его после Policy и
  повторной проверки контекста. Только APPROVE сохранённого HANDOFF
  требует `CANCEL_ON_SUCCESSOR_START`. Null или отсутствие поля
  сохраняют wire для прежних допустимых решений.
- Точный валидный запрос HANDOFF сейчас получает OPERATION_NOT_READY,
  пока кандидат не поддержан. Клиент не выбирает преемника. Исходный
  Run и grant, прежние методы API, таблицы и миграции сохраняются.
- Реальный PostgreSQL/ASGI тест использует подписанное назначение и
  текущую тестовую Policy. Проверяет 404 для закрытой заявки,
  422 для неправильного распоряжения, 401 для подмены тела и отказ
  без решения, отзыва grant или смены статуса. Прежний REJECT работает.
- Независимое read-only review не нашло HIGH/CRITICAL. По замечанию
  проверяющего неподдерживаемый HANDOFF отклоняется до чтения прежнего
  кандидата. Scope review заканчивается на подготовке распоряжения.
  [Ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-306--подписанное-распоряжение-handoff).

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k signed_manager_coordination_commands_bind_version_policy_and_workflow --tb=short` | RED exit 1, 1 failed, 18 deselected, 10.98 с. Отсутствующее распоряжение дошло до выбора кандидата. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k 'signed_manager_coordination_commands_bind_version_policy_and_workflow or configured_target_plan_gate_and_signed_coordination_input' --tb=short` | Exit 0, 2 passed, 17 deselected, 28.74 с. HTTP, PostgreSQL, совместимость CONSULTATION и отсутствие эффектов неподдержанного HANDOFF. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py --tb=short` | Exit 0, 19 passed, 0 skipped, 86.08 с. Полный набор S24 на финальной дельте. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped. Mirror, OpenAPI, AsyncAPI, JSON Schema, lint и compatibility. |
| SHA-256 и размер по manifest v1.23 | 107 записей, 0 расхождений. |
| `make pre-push-fast` | Exit 0, 2 384 passed, 0 skipped, 3 предупреждения OpenTelemetry, pytest 18.02 с. |
| `make infra-scan-secrets`, `git diff --check` | Exit 0, 0 findings и whitespace ошибок. |

**Следующая граница.** В текущем Plan Workflow обработка coordination
уведомления во время Activity возможна, чтение следующего защищённого
dispatch ждёт выхода исходного Worker. Положительный HANDOFF требует
разрешить запуск точного преемника в той же Plan Operation до отмены
источника. Подтверждение первого старта и отзыв прав должны пройти
атомарно, после чего доставка отмены адресует исходную Activity.
Конфигурируемая выдача CONSULTATION всё ещё зависит от native liveness.
Действующий reconciliation observer возвращает только статус Workflow.
Локальная проверка pinned SDK показала, что PendingActivityInfo включает
Activity ID, состояние, номер попытки и сроки, но не scheduled event ID.
Точное связывание с выданной попыткой остаётся обязанностью native
защиты в дополнение к проверке свежести. Новое native право ожидает
решения владельца. Native runtime, полномасштабный pre-pr и Linux CI
в этом срезе не запускались.

## Выбор Manager и выдача консультации

**ADR-304/305 · 2026-11-29 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Рабочая ветка `feat/g03-worker-execution` в `AI-RES-G02`, базовый HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` плюс рабочий diff. Darwin arm64,
Python 3.13.5, uv 0.11.31, Docker Desktop 29.2.0, PostgreSQL 16 Testcontainers.

- DOC-091 v1.4, `manager_worker_review_control.py`, `manager_worker_review_reasoning.py`
  и клиент Manager добавляют opt-in контекст. Хэш расширенной проекции включает
  ссылку на CONSULTATION. Backend под блокировками препятствует записи второго
  решения через базовую форму. Manager Runtime строит digest выбранных выводов,
  ограничений и ссылок. Чужой выбор отклоняется. Принудительная эскалация
  убирает разрешение на выдачу. Поддержка нового запроса включается явной
  конфигурацией после обновления Backend.
- DOC-088 v0.2, `worker_runtime_contract.py` и `worker_platform_client.py`
  связывают подписанный запрос с assigned Worker, Gate, grant и ID запроса.
  Строгий ответ отклоняет чужую заявку, текст цитаты в evidence и null checksum.
- DOC-068 v1.17, миграция 0130, schema snapshot и grants audit добавляют один
  утверждённый `EXECUTE` для роли Worker Backend. SQL разрешает только точный
  исходный WorkerRun, принятый дочерний Result и выбранные Manager поля.
  Upgrade аддитивный, backfill отсутствует. Табличные grants и public API
  остаются прежними.
- `worker_consultation_delivery.py` и private listener проверяют дважды
  точную попытку, digest и срок. Separate Policy обязана разрешить полный
  текст и все ссылки. Финальная проверка принимает только буквальный `True`
  от Policy и независимого native liveness provider. Маршрут отсутствует
  в штатной композиции без обоих провайдеров. Никаких новых модельных
  вызовов, доменных событий с содержимым или дубликатов результата.
- PostgreSQL/HTTP тест использует реальные назначение/роль и подпись,
  действующий consumer и тестовые Gateway, ACL и native-liveness. Подтверждены
  точный ответ, отказ до принятия, чужой запрос, чужой digest, неверный и
  отозванный grant, отказ в тексте или одной ссылке, отзыв ACL при
  revalidation, истечение дедлайна и ответ отказа от liveness. Точный
  повтор с новой nonce сохраняет проекцию, старая nonce отклоняется.

| Проверка | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/unit/test_manager_worker_review_reasoning.py -k consultation_disclosure --tb=short` | RED exit 1, 3 failed, 1 passed, 38 deselected. Прежняя схема не принимала ссылку на консультацию. |
| `cd backend && uv run --locked pytest -q tests/unit/test_worker_platform_client.py -k consultation_read --tb=short` | RED exit 1, 4 failed, 7 deselected, метод клиентского чтения отсутствовал. |
| `cd backend && uv run --locked pytest -q tests/unit/test_worker_platform_client.py tests/unit/test_manager_worker_review_client.py tests/unit/test_manager_worker_review_reasoning.py tests/unit/test_manager_worker_review_activity.py tests/unit/test_manager_worker_review_routes.py --tb=short` | Exit 0, 125 passed, 0 skipped, 0.88 с. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_migrations.py -k 'configured_target_plan_gate_and_signed_coordination_input or consultation_read_upgrade or persist_001_upgrade_from_empty or worker_authority_has_no_native' --tb=short` | Exit 0, 4 passed, 71 deselected, 32.23 с. Upgrade от 0129 и пустой БД, grants/RLS, PostgreSQL/HTTP, ACL/liveness и сроки. |
| `make db-snapshot` | Exit 0, ожидаемый 1 skipped при записи. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_manager_worker_review_control.py tests/integration/postgres/test_schema_drift.py --tb=short` | Exit 0, 40 passed, 0 skipped, 115.11 с. Schema drift = 0 на финальной миграции. |
| `make pre-push-fast` | Exit 0, 2 384 passed, 3 предупреждения OpenTelemetry, 0 skipped, pytest 17.46 с. Прежний прогон обнаружил тест, закреплённый за DOC-088 v0.1. Тест сверяет действия с v0.2 и проверяет сохранение всех v0.1 маршрутов. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped. OpenAPI, AsyncAPI, JSON Schema, mirror, lint и compatibility. |
| SHA-256 и размер по manifest v1.22 | 106 записей, 0 расхождений. |
| `make backend-check && git diff --check && make infra-scan-secrets` | Exit 0. Ruff, mypy 439 файлов, 15 import contracts, scanner 0 findings. |

**Граница приёмки.** Требуются рабочий ACL adapter и независимая
native liveness с закрытием/timeout попытки, сквозное использование
проекции исходным Worker, затем положительный HANDOFF и общие gates.
Полный pre-pr и Linux CI будут отнесены к общей приёмке G03. Срез
не подтверждает запуск на живом Temporal или реальном профиле модели.
[Независимое ревью](../reviews/G03_2026_11_29_REVIEWS.md#adr-305--worker-backend-одна-функция-и-точный-ответ).

## Подписанный выбор проекции консультации

**ADR-303 · 2026-11-29 · технический срез IN_PROGRESS.**
Ветка `feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff `AI-RES-G02`. Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker Desktop 29.2.0 и закреплённый PostgreSQL 16 Testcontainers.

После решения владельца DOC-091 v1.3 добавляет `consultationDisclosure`
к подписанной команде принятия WorkerResult. Публичный API сохраняется.
Предыдущий запрос и ответ, версия v1.2 и fingerprints прежних решений
сохраняются. Выбор применим к точной CONSULTATION. Backend строит
проекцию из уже авторизованного неизменяемого результата. Ограничения
выбранных выводов включаются в digest. Выбор и digest хранятся в
существующей неизменяемой записи решения. Миграций, backfill и
расширения DB grants в этом срезе нет.

Затронуты DOC-091 v1.3, Registry, baseline manifest v1.21, mirror и
его валидатор, DTO `manager_worker_review_contract.py` и обработчик
`manager_worker_review_control.py`. Обновлены NCP-35, статус,
handoff, паспорт группы и обе трассировки. Тесты покрывают правильный
digest, чужую заявку, отсутствующие вывод и ограничение, подмену
digest, точный повтор и конфликт при valid изменении выбора. Сравнение
подписанных запросов проверяет старый формат и новый объект.
Полный состав данных Outbox подтверждает отсутствие выводов и ограничений.

| Команда | Результат |
|---|---|
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k configured_target_plan_gate_and_signed_coordination_input --tb=short` | RED exit 1, 1 failed, 18 deselected, 18.64 с. Прежний DTO отклонял поле `consultationDisclosure`. |
| `cd backend && uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_manager_worker_review_control.py -k 'configured_target_plan_gate_and_signed_coordination_input or review_control' --tb=short` | GREEN exit 0, 19 passed, 18 deselected, 45.63 с. Проверены штатный PostgreSQL путь и предыдущие Manager решения. |
| `cd backend && uv run --locked pytest -q tests/unit/test_manager_worker_review_client.py tests/unit/test_manager_worker_review_routes.py tests/unit/test_manager_worker_review_reasoning.py --tb=short` | Exit 0, 90 passed, 0 skipped, 0.79 с. |
| `make contracts-check contracts-test` | Exit 0, 81 passed, 0 skipped. Mirror, OpenAPI, AsyncAPI, JSON Schema, lint и compatibility checks прошли. |
| Проверка файлов manifest через Python SHA-256 и размер | Exit 0, 103 записи, 0 расхождений. |
| `make backend-check` | Exit 0, Ruff PASS, mypy 437 файлов, 15 import contracts kept, 0 broken. |
| `make infra-scan-secrets && git diff --check` | Exit 0, 0 findings, diff без whitespace ошибок. |

Независимый review APPROVE, 0 CRITICAL/HIGH. Реальных модельных
вызовов не было. Для завершения NCP-35 штатному Manager Runtime нужен
точный контекст консультации и формирование выбора. DOC-088 проверяет
терминальный `worker_run.completed` и точный `causationId` решения,
собственную живую Worker Activity, текущий grant и ACL всей проекции.
Если один ACL отозван, ответ отклоняется целиком. Общий pre-pr, native
приёмка и Linux CI остаются на итоговом diff группы.
[Review](../reviews/G03_2026_11_29_REVIEWS.md#adr-303--подписанный-выбор-проекции).

## Принятие результата консультации и Outbox

**ADR-302 · 2026-11-29 · технический срез IN_PROGRESS.**
Ветка `feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff в `AI-RES-G02`. Darwin arm64, Python 3.13.5, uv 0.11.31,
Docker Desktop 29.2.0 и закреплённый PostgreSQL 16 Testcontainers.

`plan_worker_result_consumer.py` переносит ID проверенного результата из
точного binding в `worker_run.completed`. Триггер 0091 проверяет неизменяемый
Result и причинную связь с его подачей и пишет аудит/Outbox в той же транзакции.
Расширен `test_worker_coordination.py`. Общий fixture
`test_manager_worker_review_control.py::supply_qa` получил режим точной
привязки к профилю и определению Worker из сохранённого verification plan.
Тест использует подписанный вход, подписанную запись Result, штатный consumer,
назначенный Manager review и явно синтетические Policy/QA. Проверяются
отказ чужому digest, повтор чтения решения без дублей, точный состав Outbox
и активный исходный Run. Используется предусмотренный DOC-061 `resultRef`
в существующем событии. Схемы, контракты и миграции отсутствуют в дельте.

| Команда из `backend` | Результат |
|---|---|
| `uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k configured_target_plan_gate_and_signed_coordination_input --tb=short` | RED exit 1, 1 failed, 18 deselected. Штатный переход откатывался с `Coordination Outbox has no matching completed execution`. GREEN exit 0, 1 passed, 18 deselected, 16.91 с, включая проверку полного состава события после review. |
| `uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_worker_result_consumer.py -k 'configured_target_plan_gate_and_signed_coordination_input or exact_manager_opinion_consumes_real_verification or allow_bad_result_ref' --tb=short` | Exit 0, 5 passed, 50 deselected, 32.80 с. Покрыты отказы триггера и прежние PRIMARY outcomes. |

Независимый Backend/SQL review дал APPROVE, 0 HIGH/CRITICAL по дельте.
По замечанию проверяющего тест сверяет весь объект `data` Outbox. Реальный
модельный вызов и сквозная выдача CONSULTATION не входили в проверку.
Полные pre-pr/Linux CI на итоговом SHA запланированы для группы.

### Оставшееся исполнение NCP-35

Запрос DOC-088 v0.2 передаёт существующий подписанный scope и один ID заявки.
Backend выбирает точный принятый дочерний WorkerResult через сохранённый
binding и терминальную историю. Авторизуется та же текущая Worker Activity
и grant источника. Ответ формируется из сохранённого допуска Manager к
проекции. Policy проверяет целиком текст и все типизированные ссылки.
Nonce и подписание связывают запрос с одной попыткой. Повтор чтения не
создаёт ещё одного допуска или результата. События и Temporal history
передают ID и статус.

На этом checkpoint DOC-091 v1.2 подписывал решение Manager по результату
целиком. Владелец затем утвердил совместимое добавление выбора в ADR-303.
Приёмка чтения покрывает неверные Run/Activity, истёкший grant,
непринятый результат, замещённый допуск, отзыв одного ACL, отказ Policy,
дубликат запроса и отсутствие результата в телеметрии и истории.

## Назначенный запуск в дочерней Plan v2

**ADR-298 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` плюс рабочие изменения.
Darwin arm64, Python 3.13.5, PostgreSQL 16 Testcontainers, Docker 29.2.0.
Отдельный Compose native использует закреплённые Temporal 1.29.7 и Go 1.27.4.

- `manager_coordination_control.py`, `plan_primary_gate.py` и
  `coordination_execution_admission.py` связывают единственный допустимый
  подготовленный Run с точной готовой Task и одобренной версией Plan.
  Назначенный Manager резервирует его транзакционно. Gate учитывает цель,
  критерии и методы проверки из утверждённой конфигурации.
  Policy допускает только новый Gate с правильным purpose и методами
  OUTPUT. После допуска scanner публикует dispatch владельцу дочерней
  Operation. Повтор видит сохранённую связь.
- `readiness_dispatch.py`, `worker_input_start.py`,
  `worker_result_input_scope.py`, `worker_qa_input_delivery.py` и
  `assigned_worker_model_budget.py` проецируют дочерний envelope,
  подтверждают старт по native receipt и сверяют ту же версию входа
  для повтора и бюджета. Только дочерний Task, Context, grant, бюджет
  и точные parent/request refs попадают в envelope. При малом
  остатке срока Policy старт откатывается.
- Миграции `0128_coordination_native_dispatch_fence.py` и
  `0129_coordination_bound_worker_input.py` уточняют проверки действующих
  функций. Роли, внешние API и версия схемы envelope сохраняются.
  Существующий dispatch остаётся привязан к своему владельцу. Source
  locks удерживаются после проверки подписанной попытки и до выдачи
  input/резерва бюджета или отказа. Обновлён `schema_snapshot.sql`.
- Положительный сценарий CONSULTATION использует подписанную заявку
  Worker, назначенную команду Manager, штатный Gate, независимый Allow,
  проверку native-роли в PostgreSQL и настоящий facts source
  `PlanWorkerExecutionHost`. Отдельные низкоуровневые сценарии используют
  подготовленные проверки для обеих целей и подтверждают Outbox завершения.
  Policy и модели в тестах синтетические. Native Temporal сервер не входит
  в этот PostgreSQL-сценарий.
- Negatives включают просроченную заявку, неподходящую цель, несовпадающий
  метод верификации, прежний PRIMARY Gate, чужие Workflow Run, namespace
  и grant, отзыв разрешения Manager, блокировку источника и слишком короткий
  допуск Policy. До решения [NCP-34](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-34--судьба-исходного-run-при-положительном-handoff)
  положительный HANDOFF остаётся закрыт.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q --tb=short tests/integration/postgres/test_worker_coordination.py -k 'configured_target or native_delegation or allow_signed'` | Exit 0, 6 passed, 13 deselected. |
| Совместный PostgreSQL/Temporal набор `test_worker_coordination.py`, `test_worker_execution_host.py`, `test_worker_qa_input.py`, `test_plan_worker_start_facts.py`, `test_schema_drift.py`, `test_plan_qa_gate.py`, `test_plan_worker_workflow.py` | Exit 0, 50 passed на рабочем diff ADR-298, включая DELEGATED_SUBTASK. |
| `cd backend && .venv/bin/pytest -q --tb=short tests/integration/postgres/test_worker_coordination.py -k configured_target` | Exit 0, 1 passed, 18 deselected. Подписанная попытка дочернего Run принимает WorkerResult, повтор возвращает тот же результат, другой digest отклонён, сохранено одно событие. |
| `pytest -q tests/integration/postgres/test_migrated_template.py::test_a_clone_is_identical_to_a_fresh_migration tests/integration/postgres/test_schema_drift.py` | Exit 0, 4 passed, прямое совпадение схемы и template clone. |
| `make pre-push-fast` | Exit 0, 2 366 быстрых тестов и обязательные статические проверки. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_repositories.py -k readiness_evaluation_and_canonical_events_commit_together` | Exit 0, 61 passed, 26 deselected. Отрицательный случай проверяет отказ на входе Backend до записи неавторизованного envelope. |
| `make contracts-check contracts-test infra-scan-secrets infra-check` | Exit 0, 81 контрактный тест, 0 находок, четыре Compose профиля проверены. |
| `make backend-audit`, `make infra-verify-digests` | Exit 0, известных уязвимостей в проверенных Python-зависимостях нет, 21 digest совпал. |
| `docker build --target postgres-test -t ai-res/temporal-auth-poc-postgres:g03-nov28-patch-final infra/temporal_auth_poc` | Exit 0, пакет Go и закреплённые зависимости прошли проверку. |
| `docker build --target native-runtime` и `infra/scripts/supply_chain.sh --g02-native-only` с локальным тегом этой сборки | Exit 0, 139 пакетов в SBOM, 0 исправимых HIGH/CRITICAL. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-nov28-patch-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network` | Exit 0, 1 passed за 44.35 s. Изолированный Linux Compose, native Temporal, настоящее mTLS, Plan v2 cancellation и replay. |
| Повтор той же команды с проверкой активной координации | Exit 0, 1 passed за 78.75 s. Подписанная заявка дошла через native Temporal. Неизвестный event ID отклонён. Назначенный Manager записал один REJECT до сохранения исходного WorkerResult. Текст решения отсутствует в истории. Replay прошёл. |
| Docker Hadolint и actionlint с pinned CI images | Exit 0, без ошибок. |
| `env PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" make infra-test` | Exit 0, 245 passed, 148 runtime skipped без общего Compose dev-стека. |
| `COMPOSE_PROJECT_NAME=ai-res-g03-nov28 make up` с локальным Compose overlay | Exit 0. В новой подсети адрес Caddy и доверенный API CIDR изменены вместе. Сети и данные исходного проекта `ai-res` сохранены. |
| `COMPOSE_PROJECT_NAME=ai-res-g03-nov28 COMPOSE_FILE=… make infra-test-runtime` | Exit 0, 148 passed за 141.23 s, без пропусков. Реальные роли и TLS PostgreSQL, живые сервисы, изоляция сетей и рестарт telemetry прошли. |
| `COMPOSE_PROJECT_NAME=ai-res-g03-nov28 COMPOSE_FILE=… make infra-test` | Exit 0, 393 passed за 193.79 s, без пропусков. |
| `make llm-poc-check` после изолированного `docker compose up -d --no-build --wait llm-gateway bifrost-poc` | Exit 0, 19 passed, 0 failed. Использована локальная сборка того же `ai-res/api:dev`. Relay выключен, внешних модельных запросов нет. |
| Native Compose `--network --paginate-history`, `--network --lose-start-response --paginate-history --manager-timeout`, `--network --replay-exhausted-start --paginate-history` | Exit 0, по одному тесту за 46.77 s, 72.22 s и 40.38 s. |
| Native Compose `--network --native-runtime` | Exit 0. Проверены точные mTLS роли, сети, отзыв сертификата и сохранение namespace после рестарта. |
| Повтор live suite после проверки происхождения Compose и secret mounts | Exit 0, 148 passed за 207.40 s. Повтор PoC дал 19 passed, 0 failed. Секреты нового dev-проекта сгенерированы отдельно, в копии изменены только конфликтующие локальные подсети. |
| Проверки MinIO и слоёв после обновления Debian | Exit 0, 15 passed, 133 deselected. Проверены MinIO, mc и четыре образа, на которых запущен стек. |
| Первый полный backend-прогон в `make pre-pr`, log `/tmp/ai-res-g03-nov28-pre-pr-isolated.log` | Exit 1, 4 325 passed, 4 skipped, 53 setup errors. Ошибки пяти модулей Bifrost относятся к исчерпанию Docker IPAM. Четыре optional native fixtures skipped в этом запуске. Отдельные Compose и native-runtime результаты указаны выше. |
| Повтор пяти модулей Bifrost на рабочем diff после освобождения тестовых сетей | Exit 0, 80 passed за 386.84 s. Полный повтор `pre-pr` использует отдельный checkout на том же HEAD с копией рабочего diff и локально изменённым адресом app-сети для изоляции. |
| Backend в повторе `make pre-pr`, log `/tmp/ai-res-g03-nov28-pre-pr-clean.log` | Exit 0, 4 378 passed, 4 optional fixtures skipped, 540 warnings за 2 359.65 s. Следующая цель `up` остановилась на сетевом EOF при загрузке закреплённого digest Caddy. Повторная загрузка digest прошла. |
| `make -o backend-test pre-pr` в том же worktree после успешного backend, log `/tmp/ai-res-g03-nov28-pre-pr-resume.log` | Exit 0. 81 контрактный тест, 10 Renovate checks, 396 infrastructure, 148 обязательных live runtime, 19 no-paid PoC, 0 находок secret scan. Все локальные цели `pre-pr` выполнены в двух запусках на одном коде. Linux CI для итогового SHA остаётся открыт. |
| `AI_RES_SCAN_LLM_POC=1 infra/scripts/supply_chain.sh` после ADR-300 | Exit 0. SBOM и Trivy дали ноль блокирующих HIGH/CRITICAL для четырёх собственных образов. Установленные версии пяти обновлённых пакетов сверены в API, MinIO и mc. Отчёты сторонних образов сохранены в `infra/releases/scan/`. |
| `make renovate-check`, тесты PoC preflight и слоёв после re-review | Exit 0. 10 Renovate checks, 7 unit-тестов preflight, 4 сканирования по точным IDs образов. |

Проверки стека и PoC учитывают `COMPOSE_PROJECT_NAME`. Повторное ревью
уточнило границу секретов. Перед чтением проверяются каталог и полный
список штатных Compose файлов выбранных контейнеров. PoC также проверяет
фактические secret mounts обеих служб и выполняет probe по проверенному
ID. Слои сканируются по фактическому ID образа. Результаты с временным
overlay относятся к ранее проверенной конфигурации.

Независимое ревью проверило source authority, порядок блокировок,
точную цель и методы OUTPUT, откат при коротком сроке.
ADR-299 исправил выявленный Compose отказ Workflow Task. Pinned SDK
присылает marker и служебный `TemporalChangeVersion` одной пачкой с
рабочей командой. Native-правило допускает только точный системный
атрибут с каноническим JSON и прежним лимитом рабочих команд.
Цели локального `pre-pr` выполнены в двух запусках. Сквозной native
Temporal сценарий с возвратом результата источнику по NCP-35 и Linux CI
итогового SHA остаются частью общей приёмки.
[Ревью](../reviews/G03_2026_11_28_REVIEWS.md#adr-298--назначенный-запуск-координации).

## Полномочия при первом старте

**ADR-297 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0,
PostgreSQL 16 в Testcontainers с закреплённым образом Compose.

- `worker_coordination_authority.py` выносит общий guard исходного
  Run. `worker_coordination.py` блокирует незапущенный Run перед
  новым решением о его использовании в координации.
- `readiness_dispatch.py` сверяет сохранённые Gate, lease и grant
  с binding, удерживает исходное назначение Plan v2 и повторно
  проверяет его authority. Operation блокируются в порядке UUID
  с NOWAIT. Собственный Gate и ресурсы ContextPackage дочернего
  Run перепроверяются перед атомарным стартом.
- `worker_dispatch.py` проверяет reservation после блокировки Run.
  `worker_input_start.py` исключает этот Run из обычного native
  READ_INPUT. Успешный запуск и завершение проверены через
  доверенный Backend-вход. Синтетическая Policy работает в тесте.
- Проверены reservation до Allow, просроченный Allow, отзыв
  действия Manager, изменение исходной Task после Allow, удержание
  Operation конкурентной транзакцией, отказ при отрицательном
  дочернем Gate и отказ обычной native ветке. Заблокированный старт
  сохраняет Run без started evaluation и события Outbox.
- Повторное независимое general/compatibility и security/PostgreSQL
  review подтвердило исправления кода. В тесте конкурентная
  транзакция удерживается явно. Схема БД, grants ролей, HTTP и
  версии контрактов сохраняются.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q --tb=short tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_worker_execution_host.py tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_derived_manager_readiness.py` | Exit 0, 34 passed, без пропусков. |
| `make pre-push-fast` | Exit 0, Ruff, mypy, import-linter и 2 366 passed, без пропусков. Три предупреждения deprecation OpenTelemetry. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, validators и compatibility прошли, 81 passed, 0 findings. |
| `git diff --check` | Exit 0. |

Положительное назначение дочерней Worker Activity и READ_INPUT
по coordination purpose остаются в работе. Полный `make pre-pr`
и Linux CI относятся к общей проверке перед доставкой группы.
[Запись ревью](../reviews/G03_2026_11_28_REVIEWS.md#adr-297--полномочия-при-первом-старте).

## Допуск подготовленного производного WorkerRun

**ADR-296 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0.
PostgreSQL проверен в Testcontainers.

- `coordination_execution_admission.py` и `worker_execution_host.py`
  подключают опциональное восстановление подготовленной заявки в пределах
  tenant, namespace и страницы. Используются точный исходный dispatch,
  сохранённые решение Manager, Gate, lease, grant и бюджет кандидата.
  Просроченные и отозванные записи отсеиваются.
- `worker_coordination.py` в обоих UoW сверяет действующий Workflow Run
  и право Manager. Policy вызывается между транзакциями. Если разрешение
  отозвали во время вызова, запись Policy и binding отсутствует. После
  подтверждения действующей authority допуск записывается один раз.
- PostgreSQL fixture использует отдельную утверждённую Task и собственные
  grant, budget, Gate и lease производного Run. Проверены
  `record_current_evaluation`, `issue_dispatch_lease`, отказ запуска при
  отрицательной финальной проверке и Backend-путь `start_worker_run`.
  После успешной revalidation fixture записывает и принимает результат,
  а имеющиеся транзакционные механизмы выпускают событие завершения.
  Child использует контролируемый Backend-вход без native Worker
  scheduling/READ_INPUT. Policy и исходные check facts в сценарии синтетические.
- Во время смежной проверки исправлена тестовая квитанция QA в
  `test_worker_execution_host.py`. Тест регистрации и сохранения результата
  использует один общий способ приготовления точного digest.
- Контракты, миграции и runtime permissions сохраняются. Тестовый путь
  использует существующие транзакции и независимый Policy adapter.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_worker_coordination.py -k allow_signed --tb=short` | Exit 0, 1 passed, 12 deselected. Подготовка отдельного Gate и успешный Backend-старт с binding. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_worker_execution_host.py tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_plan_worker_start_facts.py --tb=short` | Exit 0, 32 passed. Полный целевой набор PostgreSQL после исправления общей QA fixture. |
| `make pre-push-fast` | Exit 0, 2 366 passed, Ruff, mypy и 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть контрактных проверок, 81 passed, 0 findings. |
| `git diff --check` | Exit 0. |

Два независимых read-only рецензента проверили SQL, concurrency и полномочия.
Устранены повторные Policy вызовы по просроченным заявкам и некорректная
конфигурация, которая могла остановить соседние задачи. [Review](../reviews/G03_2026_11_28_REVIEWS.md#adr-296--допуск-производного-workerrun).

Штатный native dispatch и Worker READ_INPUT для производных coordination
purpose ещё не подключены. Открыты actual provider, разрешение профиля и
бюджета, групповые `pre-pr` и Linux CI. В тестах модельные вызовы отсутствовали.

## Решение Manager по заявке координации

**ADR-295 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0.
Native Docker build использует Go 1.27.4 и Temporal 1.29.7.

- `manager_workflows.py` запускает отдельную Activity после `PENDING`, сохраняя
  ADR-294 replay без нового marker. Temporal получает только ссылки и статус.
  Подтверждённый выход до Gateway допускает ограниченный повтор. При потере
  ответа после возможного вызова событие не создаёт повторного платного запроса
  в том же Workflow Run. Native проверяет назначение, event ID, номер попытки,
  формат квитанции, 30-секундный предел и одну попытку Activity.
- `manager_coordination_reasoning.py`, `manager_activities.py`,
  `assigned_manager.py` и `platform_control_client.py` связывают опциональный
  доверенный модельный маршрут и действующее назначение DOC-090. Activity
  повторно читает точное событие/предложение после получения маршрута. Модель
  возвращает типизированное решение и краткое основание. Шлюз использует
  точный профиль, без fallback и транспортного повтора.
- Сопоставление исходов следует Backend. Консультация допускает `APPROVE`,
  делегированная подзадача допускает `CONVERT_TO_TASK`, пока положительный
  HANDOFF не поддерживается конфигурацией кандидата. Подписанная запись
  использует точный digest и повторную проверку Policy. PostgreSQL подтвердил
  `REJECT` и `APPROVE` для синтетического маршрута, включая refusal кандидата и
  принятие корректного кандидата. Отдельные grant, бюджет и Gate остаются
  предпосылками производного Run.
- Внешняя поверхность HTTP, миграции, роли и зависимости сохраняются.
  Обновлены ADR, handoff, статус, паспорт группы, gaps, traceability и review.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q tests/integration/{postgres/test_worker_coordination.py,temporal/test_manager_worker_review_workflow.py} -k 'reviews_pending_coordination or signed_manager_coordination or resolves_duplicate_coordination' --tb=short` | Exit 0, 11 passed, 24 deselected. Подписанная запись, устаревший digest, запрещённый исход, безопасный preflight retry, потеря ответа и replay старого PENDING без нового marker. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_worker_coordination.py tests/integration/temporal/test_manager_worker_review_workflow.py tests/integration/temporal/test_plan_worker_workflow.py --tb=short` | Exit 0, 41 passed. Полные наборы координации, Manager review и Plan dispatch. |
| `docker build --target native-runtime -t ai-res/temporal-native:g03-coordination-review-final infra/temporal_auth_poc` | Exit 0, Go tests с обычными и runtime tags, проверка lock-файлов. ID `sha256:075531756b9b3f9239af3f143db40a2a6bd2c5a98f4ef71bb6b4accce0bad60b`. |
| `make pre-push-fast` | Exit 0, 2 366 passed, Ruff, mypy, 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 81 passed, 0 findings. |
| `git diff --check` | Exit 0. |

Два независимых read-only reviewer подтвердили исправление применимых
замечаний. Синтетический Gateway не отправлял данные внешнему провайдеру.
Разрешения живого маршрута, classification/egress и бюджета требуются
отдельно. Открыты штатное положительное исполнение производного Run и
групповые `pre-pr` и Linux CI.
[Review](../reviews/G03_2026_11_28_REVIEWS.md#adr-295--решение-manager-по-координации).

## Доставка уведомления и чтение статуса координации

**ADR-294 · G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Darwin arm64, Python 3.13.5, Docker 29.2.0.
Native Docker build использует Go 1.27.4 и Temporal 1.29.7.

- `serve_assigned_delivery.py` и `reconcile_scheduler.py` включают сканер через
  явную настройку `plan_coordination_notice` для допущенного Plan execution.
  `coordination_routing.py` и `plan_coordination_notice.py` ограничивают страницы
  tenant/namespace, фильтруют истёкшие и legacy заявки и повторно сверяют
  назначение перед отправкой. Temporal получает устойчивый request ID.
  PostgreSQL сохраняет подтверждение точного события, assignment и Workflow Run
  после ответа Temporal. При неоднозначном ответе тот же event ID допустим повторно.
- `manager_workflows.py` и `manager_activities.py` читают назначенный DOC-090
  через `platform_control_client.py` во время Worker Activity или в основном
  цикле Plan после неё. Дубликаты сводятся к одному event ID. При отсутствии
  результата или временной недоступности чтение повторяется в рамках прежнего
  бюджета Workflow; одна Activity ограничена 30 секундами. History содержит
  только идентификаторы и статус. После получения `PENDING` решение по заявке
  здесь не принимается.
- Нативные проверки в `assigned_completion.go` и `assigned_poll.go` привязывают
  Activity к Plan v2, event ID и точному назначению. Планирование Worker и
  резолвера вынесены в разные активации. Старая история с сигналом до
  добавления обработчика воспроизводится без новой Activity.
- HTTP-контракты, миграции, роли и зависимости сохраняются. Обновлены ADR,
  паспорт группы, handoff, статус, gaps, traceability и независимое review.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_worker_coordination.py --tb=short` | Exit 0, 13 passed. Сценарии PostgreSQL, подписанная маршрутизация, legacy и чужой tenant, потеря ответа и сохранение подтверждения. |
| `cd backend && .venv/bin/pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py -k 'coordination or replays_actual_history' --tb=short` | Exit 0, 6 passed, 9 deselected. Реальный Temporal dev server и тестовый Platform port. Активная Worker Activity, поздний сигнал, восстановление чтения, дубликат и pre-patch replay. |
| `cd backend && .venv/bin/pytest -q tests/integration/temporal/test_manager_worker_review_workflow.py tests/integration/temporal/test_plan_worker_workflow.py --tb=short` | Exit 0, 21 passed. Полные наборы Manager review и Plan dispatch. |
| `docker build --target native-runtime -t ai-res/temporal-native:g03-coordination-notice infra/temporal_auth_poc` | Exit 0, Go tests с обычными и runtime tags, сверка lock-файлов. Локальный образ `sha256:511a586d262282a5e4eb2d9332e8da99f44038d0c7af025c81de94045a946519`. |
| `make pre-push-fast` | Exit 0, 2 366 passed, Ruff, mypy, 15 import contracts. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок контрактов, 81 passed, 0 findings. |
| `env PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" make infra-check` | Exit 0, Ruff и четыре Compose профиля, 0 нарушений. |
| `git diff --check` | Exit 0. |

Независимые code/Temporal и security reviewers подтвердили исправления
поздних сигналов, ограничения нативных команд, повторной проверки и legacy replay.
Открытых HIGH в проверенном срезе нет.
[Review](../reviews/G03_2026_11_28_REVIEWS.md#adr-294--доставка-и-чтение-статуса-координации).

Открыты содержательное рассмотрение `PENDING` с отдельным допуском маршрута
модели, цельный сценарий с защищённым native server и групповые `pre-pr` и CI.
В ходе проверки модельные вызовы не выполнялись.

## Checkpoint 28 ноября · ADR-290

Назначенное private чтение coordination event возвращает ссылки и статус
PENDING/RESOLVED. Сверяются текущие Policy/ACL, grant и срок действия.
Открыты штатная Activity Manager и полный native сценарий.
[Общий отчёт и команды](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md#проверки-28-ноября).

**2026-11-24 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
[Промпт](prompts/S24_manager_worker_coordination.md) · [G03](../groups/G03_WORK.md).

## 1. Что реализовано

Backend принимает точный WorkerCoordinationRequest, сохраняет решения Manager
и Policy и связывает подготовленный дочерний Run с исходным. ContextPackageVersion,
Gate, grant и бюджет производного Run проверяются отдельно. Состояние запросов и
решений восстанавливается из PostgreSQL. Точный повтор сохраняет прежнюю
привязку. Новый ID или ключ при том же задании и доказательствах не открывает
повторный запрос.

## 2. Нормативная база

Spec v1.22 Add. v1.2, DOC-007 v1.1, разделы WorkerCoordinationRequest в API
v1.10 и Domain Model v1.9, lifecycle §7.4–7.5 и ADR-029.
[Registry v4.1](../../architecture/AI_RES_Document_Registry_v4.1.md).

## 3. Файлы

| Файл | Изменение |
|---|---|
| `backend/src/ai_res/modules/worker_coordination/{admission,contracts}.py` | Типы, проверка запроса, risk-tier и область допуска |
| `backend/src/ai_res/application/worker_coordination.py` | PostgreSQL-команды с повторной проверкой после Policy, переходами и аудитом |
| `backend/src/ai_res/db/migrations/versions/0076_*.py`, `0080_*.py` | Запросы, решения и привязка производного Run |
| `backend/tests/{unit,integration/postgres}/test_worker_coordination.py` | Проверки структуры и поведения под реальными ролями |

## 4. Контракты

Производная привязка возвращает канонические `runPurpose`,
`parentWorkerRunId` и `coordinationRequestId`. Публичная поверхность сохранена.
Штатная отправка уведомлений и переходы coordination/outbox ещё открыты.

## 5. Миграции

0076 (`5bf21c38d076`) и 0080 (`87c21d540080`) добавляют append-only таблицы,
tenant FORCE RLS, составные FK и отказ commit отдельного нового `ALLOW`.
История сохраняется. Связь сверяет точные lease/evaluation, grant, ресурсы,
версию Policy и срок допуска.

## 6. Техническое решение

ADR-205. Policy вызывается вне транзакции. Backend заново сверяет факты
и блокирует ресурсы Context перед записью. Отдельный Manager и Policy
сохраняются как самостоятельные решения.

## 7. Несогласованности

HANDOFF требует закреплённого решения о судьбе исходного Run. До реализации
такой записи HANDOFF допускается как предложение и закрыт на этапе исполнения.

## 8. ECC

`authority_review` применил planner, architect, TDD и профильную проверку PostgreSQL
как отдельный исполнитель. `qa_review` провёл независимый blind-first
security/architecture/code review и повторную проверку. Общий перечень и
ограничения приведены в [ECC_USAGE](../ECC_USAGE.md).

## 9. Проверки

`cd backend && uv run --locked pytest -p no:cacheprovider -q --tb=short tests/unit/test_worker_coordination.py tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_migrations.py -k 'coordination or upgrade_from_empty_reaches_head or upgrade_preserves_project_from_previous_head'` — 25 passed, 33 deselected, 21.15 s на Darwin arm64, Python 3.13.5, PostgreSQL 16.15/Testcontainers; exit 0 до дополнительного теста конкурентного решения. [Сводка общего среза](S23_worker_run_lifecycle_langgraph_REPORT.md#автономное-продолжение-g03).

`cd backend && uv run --locked pytest -p no:cacheprovider -q --tb=short tests/unit/test_worker_coordination.py tests/integration/postgres/test_worker_coordination.py` — 24 passed, exit 0 за 13.22 с после исправления конкурентного решения Policy. Повтор на итоговом коде сравнения evidence — 24 passed за 15.47 с, exit 0.

## 10. Авторизация

Проверены cross-project отказы, несовпадающие grant/lease/scope, отдельный
`ALLOW` без связи, архивирование ресурса во время Policy и точный повтор
для `DENY`. PostgreSQL не удостоверяет независимое происхождение Policy UUID.

## 11. Независимое review

Найдены слабая привязка lease, отсутствие проверки живых Context resources,
непроверяемый HANDOFF, отсутствие записи `DENY` и гонка двух решений.
Отдельное подтверждение происхождения Policy остаётся условием включения.
[Review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md).

## 12. Ограничения

Доступна привязка уже подготовленного дочернего Run по ссылкам на целые
версии Context. Остались штатные Policy, подготовка и запуск производного
Run, handoff, lifecycle/outbox и проверка восстановления Manager.
Повторы проверяются по точным данным задания, ресурса и полномочий.

## 13. Документы

Обновлены [статус](../IMPLEMENTATION_STATUS.md), [handoff](../CONTEXT_HANDOFF.md),
[ADR](../ARCHITECTURE_DECISION_LOG.md), [traceability требований](../REQUIREMENTS_TRACEABILITY.md),
[traceability контрактов](../CONTRACT_TRACEABILITY_MAP.md) и [gaps](../KNOWN_GAPS.md).

## 14. DoD

Профильные G1–G6 выполнены для указанного среза. Матрица Add. v1.2, наблюдаемость
штатного Workflow, закрытие G7 и общая проверка G9 остаются открытыми.

## 15. Продолжение

S25 продолжается в составе G03 по §11 AGENTS.md. Для завершения S24 требуются
штатный источник Policy и Temporal-композиция после рабочего Plan v2/Gate.

## Атомарное событие заявки координации

**2026-11-24 · ADR-211 · технический срез S24.** Ветка
`feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
SHA-256 diff и новых путей в `backend/`, `infra/`, `contracts/` и `Makefile`
`c48a111ac1f4faa7bbe36a5159c626d938eaf0a2354fd71fe484a7955dffbc98`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 и изолированный native Temporal 1.29.7.

- 0088 привязывает `aires.worker.coordination.requested.v1` к immutable
  `REQUESTED`. PostgreSQL назначает собственный UUID события и потока.
  Клиентский `coordinationRequestId` остаётся в исходном scope WorkerRun.
  Заявка, Outbox и аудит фиксируются одной транзакцией. Старые записи
  сохраняются с `NULL` в новых колонках без публикации задним числом.
- `application/worker_coordination.py` выполняет прежние проверки живых
  Run, Gate, grant, лимитов и ссылок и передаёт валидный текущий span
  при его наличии. SQL проверяет точные tenant, Run → Task → Epic и весь
  envelope при commit. Триггеры действуют с правами вызывающего, а для
  остальных событий сохраняется действующий deferred guard.
- `modules/events/contract.py` и `envelope.py` подключают legacy `$ref`
  сообщения и точную идентичность Outbox. Проверяются закрытые поля
  `data`, компетенция из DOC-007, версия `1` и формат `traceparent`.
  Текст заявки, критерии и input refs остаются только внутри доменной
  записи. Канонические файлы и поверхность API сохраняют форматы.

| Проверка | Результат |
|---|---|
| Регрессия контракта | `backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml backend/tests/contract/test_event_envelope.py -k coordination_requested --tb=short` до исправления exit 1 `UNKNOWN_EVENT_TYPE`. После исправления тест входит в прошедший быстрый слой. |
| `make pre-push-fast` | Exit 0, 2103 passed, 3 предупреждения OTel, 0 failed/skipped. Ruff, strict mypy в 351 файле и 15 import contracts. Offline Alembic проверяет обе стороны замены deferred trigger. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 37 passed за 73.60 с. Реальная роль диспетчера получила точный envelope, прошли rollback при сбое аудита, повтор и отказ с чужим tenant или Task. |
| Миграции и роли PostgreSQL | Вторая и третья команды ниже, exit 0, 5 passed и 35 passed. Empty/head, 0087→0088, отсутствие событий у старых заявок, разные серверные события и аудит для одинакового внешнего ID из разных Runs, FORCE RLS, grants и drift. `make db-snapshot` имел один ожидаемый skip режима записи. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. |
| Изолированный native Temporal + PostgreSQL TLS | Exit 0, 1 passed за 41.50 с. Регрессия существующих WorkerNotice, WorkerResult, checkpoint и native replay. Этот прогон не подключает доставку coordination Manager. |
| `make infra-check infra-scan-secrets`, `git diff --check` | Exit 0, четыре Compose модели, 0 нарушений и 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Независимое review подтвердило scoped RLS, разделение новых и старых
маршрутов, атомарность и точный метаданный формат. Замечания к читателю
и trace устранены. Доверенный SQL-контур сохраняет прежние права вставки,
которые сами по себе не удостоверяют живость Run/Gate/grant. Эту проверку
делает штатная команда приложения. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-211).

Штатный CLI dispatcher обслуживает только Start/Cancel. Уведомление о
координации сохраняется в Outbox и проверено отдельным PostgreSQL reader.
Чтение живым Manager Runtime и запись решения требуют
[NCP-24](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-24--чтение-и-решение-по-заявке-координации-в-manager-runtime).
Вложенный DOC-088 подключён для проверяемой композиции в ADR-212.
Полный `make pre-pr` и Linux CI относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Вложенная заявка через WorkerNotice

**2026-11-24 · ADR-212 · технический срез S23/S24.** Ветка
`feat/g03-worker-execution`, HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
SHA-256 рабочего diff и новых путей в `backend/`, `infra/`, `contracts/`,
`Makefile` — `77d97414ba4506b2f7ec9e6fe52e7ab2bd2a252ca6615b653ecb6b699d679034`.
Среда Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 и изолированный Temporal 1.29.7.

- Приватный DOC-088 `STORE_NOTICE` принимает `CONSULTATION`,
  `DELEGATED_SUBTASK` и `HANDOFF` под текущим подписанным допуском.
  `worker_checkpoints.py` фиксирует серверное время приёма перед Policy.
  `worker_notice_submission.py` валидирует DOC-007, канонизирует вложенную
  заявку и повторно проверяет снимок до передачи в 0089. Включение listener
  требует явных `CoordinationLimits`. Публичные и приватные контракты
  сохраняют прежнюю форму.
- 0089 вводит ссылку Notice на точную заявку с FK tenant/Run. Команда
  Worker Backend держит текущий Run/Gate/grant и сверяет scoped evidence
  обеих частей. Новый эффект требует `RUNNING`, актуальный срок,
  допускаемые depth и outstanding, отсутствие цикла и смыслового повтора.
  Receipt хранит два HMAC. Вложенный ID/ключ проверяются отдельно.
- Приём подтверждает `REQUESTED`, связанный Notice, receipt, два аудита
  и метаданный Outbox одной транзакцией. `SET CONSTRAINTS` выполняет
  deferred guard под владельцем до возврата роли, а существующие прямые
  права на таблицы сохранены. Старые обычные Notice остаются с ссылкой
  `NULL`. После Result при наличии действующего допуска разрешён точный
  повтор существующего receipt.

| Проверка | Результат |
|---|---|
| Red/Green signed HTTP | Первый `test_coordination_notice_stores_linked_proposal_and_outbox_once` завершился exit 1 до настройки сервиса. После реализации все три параметризации входят в PostgreSQL-набор. |
| `make pre-push-fast` | Exit 0, Ruff, strict mypy 352 файлов, 15 import contracts, 2103 passed, 3 предупреждения OTel, 0 failed/skipped. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 50 passed за 178.53 с, 0 failed/skipped. Все три типа, задержанный `ALLOW`, отзыв grant, чужие evidence, отказ при повторе и конфликте, ограничения и откат аудита. |
| Миграции и доступ | Вторая команда ниже, exit 0, 7 passed за 76.70 с, 33 deselected. Проверены empty/head, переход с 0088 с сохранением старого Result и обычного Notice, точные права `EXECUTE` и отсутствие прямых прав Worker Backend. `make db-snapshot` дал один ожидаемый skip режима записи. |
| Схема и RLS | Третья команда ниже, exit 0, 35 passed за 30.35 с, 0 failed/skipped. Сверены фактические сигнатуры и схема после генерации snapshot. |
| Изолированный native Temporal + PostgreSQL TLS | Exit 0, 1 passed за 48.62 с. Реальная Activity через приватный listener приняла вложенную заявку, после потери завершения и commit Result повтор сохранил исходный ID, а старая выдача получила отказ. На источник первоначального входа использовалась тестовая композиция. |
| `make contracts-check contracts-test` | Exit 0, 53 passed, 0 failed/skipped. |
| `make infra-check infra-scan-secrets`, `git diff --check` | Exit 0, четыре Compose модели, 0 нарушений, 0 находок. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_notice_submission,worker_result_submission,worker_result_input_scope,worker_checkpoint_authority,worker_coordination,event_delivery,native_auth_control}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-plan-v2-fenced \
  infra/.venv/bin/python -m infra.temporal_auth_poc.compose_candidate --network
```

Независимое ревью закрыло замечание о сроке, начинавшемся после задержки
Policy. Проверено, что новая запись отклоняется после истечения лимита,
а точный повтор использует ранее связанную заявку. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s23s24--adr-212).

Первый штатный допуск Worker, доставка заявки Manager и его решение
остаются открытыми по NCP-23/24. При текущем штатном запуске вложенный путь
отключён. Полный `make pre-pr` и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## События решений Manager и Policy

**2026-11-24 · ADR-213 · S24.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff и новых
путей в `backend/`, `infra/`, `contracts/`, `Makefile` —
`adde01b4036fe38cd34f4a118f119f0342a8295125a2a56342e20d93ef02dc6b`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `0090_coordination_decision_outbox.py` добавляет запись события и
  аудита к обеим таблицам решений. Manager получает версию 2 с `PENDING`.
  Это означает отсутствие решения Policy также для `REJECT` и
  `NEEDS_CLARIFICATION`. Отдельный факт `ALLOW`/`DENY` получает
  версию 3. Прямой `ALLOW` требует точной связи с дочерним исполнением
  по существующему отложенному ограничению.
- Новый Policy факт продолжает существующий поток с версии 2, если
  решение Manager сохранено до 0090. Для запросов до 0088, у которых
  отсутствует поток, сохраняется аудит новых решений. Старые строки
  и история не переписываются. Новые идентификаторы событий и время
  выделяет PostgreSQL. Старый и новый авторы решений не запускаются
  одновременно в текущей первой поставке G03, поскольку аудит перенесён
  из приложения в триггер.
- `worker_coordination.py` передаёт текущий traceparent. `EventContract`
  принимает существующий канонический тип DOC-008. Deferred guard
  проверяет точный tenant, метаданные, sequence и событие-источник.
  Публичная и приватная API-поверхность, форматы контрактов, права и
  штатная маршрутизация без изменений.
- Обновлены PostgreSQL snapshot, тесты миграций и Outbox, ADR-213,
  handoff, status, gaps, паспорт G03, две карты трассируемости и ECC.

| Проверка | Результат |
|---|---|
| Red/green независимых решений | До 0090 один `requested` вместо трёх фактов, exit 1. Первый PostgreSQL прогон после реализации — exit 0, 6 passed. |
| `make pre-push-fast` | Exit 0, 2103 passed, 3 предупреждения OTel, Ruff, strict mypy 353 файлов, 15 import contracts. Проверка SQL допускает точную транзакционную замену триггера и сохраняет запрет остальных DROP. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 42 passed за 83.70 с, 0 failed/skipped. Проверены порядок, повторы, откат аудита, подмена tenant и неизвестный тип, отказ несвязанного ALLOW, WorkerNotice, WorkerResult и Outbox. |
| Миграции и права | Вторая команда ниже, exit 0, 7 passed за 28.20 с, 33 deselected. Пустая база, 0087 → 0089 → 0090, сохранение исторических строк, продолжение потока, RLS и grants. |
| Схема | `make db-snapshot` — exit 0, один ожидаемый skip в режиме обновления. Третья команда ниже — exit 0, 35 passed за 31.73 с, 0 failed/skipped. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed, 4 Compose модели, 0 нарушений, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое ревью подтвердило синхронный аудит, защиту от подмены
Outbox и совместимость потока. Доверенная роль Backend сохранила прежние
INSERT-права, а проверка живого допуска и точного исхода остаётся в
защищённой команде приложения.
[Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-213).

Штатный dispatcher обслуживает Start/Cancel. Доставка заявки, её
чтение и решение штатным Manager Runtime остаются открыты по NCP-24.
Для этого среза не запускались отдельный native Temporal прогон,
`make pre-pr` и Linux CI. Последние два относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Событие успешного завершения координации

**2026-11-24 · ADR-214 · S24.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`b07eba15ca30ef88f2336cc798147ba697ed937808d113bfe00ee217ac26f216`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0, PostgreSQL 16.15.

- `0091_coordination_completion_outbox.py` добавляет серверный
  идентификатор к новой записи `worker_run.completed` связанного Run.
  Проверяются точные tenant и Gate, актуальная терминальная проекция,
  принятый результат и checksum ранее сохранённого `result_submitted`.
  Принятый результат должен принадлежать тому же Run, Task и версии
  контракта. Несовпадение откатывает терминальный переход.
- Аудит и канонический Outbox `aires.worker.coordination.completed.v1`
  фиксируются атомарно при `resultStatus=COMPLETED`. Событие продолжает
  предыдущие факты заявки, использует новый UUID и указывает на исходный
  WorkerRun event через `causationid`. Аудит и event сохраняют correlation
  заявки. Активный W3C `traceparent` через этот переход не передаётся.
  В Outbox входят только метаданные.
- Старые строки истории сохраняются без ретроспективной публикации.
  При существующем потоке без старых маркеров решений используется
  следующий sequence от фактически сохранённых событий. Для заявки
  без потока допустимое новое завершение оставляет аудит.
- `EventContract` валидирует точный тип DOC-008, identity, sequence,
  destination и causation. Публичная и приватная API-поверхность,
  canonical schemas и grants сохраняют прежние форматы. Изменены schema
  snapshot, offline SQL gate, PostgreSQL-тесты, ADR, status/handoff,
  gap, карта требований и контрактов, паспорт, ECC и review.

| Проверка | Результат |
|---|---|
| Red/green | Целевая проверка bound child на 0090 — exit 1 из-за отсутствующего Outbox. После 0091 — exit 0, 1 passed, затем 10 passed в профильном S24 файле. |
| `make pre-push-fast` | Exit 0, 2103 passed, 3 предупреждения OTel, Ruff, strict mypy, 15 import contracts. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 70 passed за 122.23 с, 0 failed/skipped. История результата, отказ неправильной ссылки, точный `PARTIAL`, аудит и откат, подмена Outbox в своём и чужом tenant, регрессии Notice, Result, QA и dispatcher. |
| Миграции и роли | Вторая команда ниже, exit 0, 8 passed за 37.77 с, 33 deselected. Empty/head, 0090 → 0091, сохранение терминальной истории, grants и RLS. |
| Схема и доступ | `make db-snapshot` — exit 0, один ожидаемый skip при записи. Третья команда ниже — exit 0, 35 passed за 30.79 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 13.10 с, 4 Compose модели, 0 нарушений и 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,worker_result_service,worker_reviews,worker_verification,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_result_submission_upgrade_preserves_legacy_result or g03_coordination_upgrade_keeps_legacy_request or g03_completion_upgrade_preserves_prior_terminal_history or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое review подтвердило исправления проверки точной ссылки
и RLS. Положительный тест использует существующий доверенный Backend
приём результата S14 с канонической схемой и выходным контрактом Gate.
Сам переход приёмки в тесте инициируется из репозитория, что покрывает
производный Outbox и не даёт evidence о штатном Manager или protected
receipt DOC-088 в этой цепочке. Тест completion фиксирует sequence 4.
Legacy sequence 2/3 и аудит успешного запроса без stream проверены
на уровне кода. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-214).

Открыты штатная приёмка Manager, доставка допустимого результата
родителю, жизненный цикл остальных исходов и освобождение outstanding
в обоих путях приёма. Для этого среза не запускались native Temporal,
`make pre-pr` и Linux CI. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Общий лимит незакрытых заявок

**2026-11-24 · ADR-215 · S24.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. SHA-256 рабочего diff
и новых путей `backend/`, `infra/`, `contracts/`, `Makefile` —
`8205b2be0583d911f8f617e64f9dfc2790ccab932275910052e512befcb82b7c`.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0 и PostgreSQL 16.15.

- `0092_coordination_outstanding_quota.py` добавляет scoped
  `SECURITY INVOKER` счётчик PostgreSQL для Backend и защищённого
  DOC-088. Он исключает отказы `REJECT`/`DENY` и теперь освобождает
  место при подтверждённом успешном завершении
  с точными Run, Gate, WorkerResult и маркером 0091. `PARTIAL`, откат
  и завершения до 0091 без маркера сохраняют место занятым.
- Обе команды считают после блокировки исходного Run в `READ COMMITTED`.
  Статус доставки Outbox на лимит не влияет. Повтор с тем же точным
  идентификатором обрабатывается ранее, а повтор смысла продолжает
  отклоняться после освобождения места. Binding исключает саму
  рассматриваемую заявку.
- Миграция меняет одно выражение в функции 0089. При несовпадении
  фрагмента upgrade прерывается. Защищённая функция сохраняет OID,
  owner, grants, настройки, security mode и volatility. Счётчик
  доступен Backend API по текущему RLS. Прямой вызов из ролей Worker
  и Manager отклоняется. HTTP и AsyncAPI сохраняют прежние форматы.
- Обновлены `worker_coordination.py`, schema snapshot, тесты
  координации и миграции, ADR, status/handoff, gaps, обе карты
  трассируемости, паспорт группы и ECC.

| Проверка | Результат |
|---|---|
| Red/green | До 0092 Backend отклонил новую заявку после commit успешного результата, exit 1. После 0092 профильный файл на первом прогоне дал 10 passed. |
| Подписанный приём | Первая команда ниже с `-k allow_signed`, exit 0, 1 passed за 18.47 с. Подписанный запрос сначала отклоняется, после завершения принимается. В смешанной гонке двух путей одно свободное место занимает ровно одна заявка. |
| `make pre-push-fast` | Exit 0, 2103 passed за 24.56 с, 3 предупреждения OTel, Ruff, strict mypy 355 файлов и 15 импортных контрактов. |
| Профильный PostgreSQL | Первая команда ниже, exit 0, 59 passed за 114.45 с, 0 failed/skipped. Совместное заполнение лимита, успешное и частичное завершение, откат, точный повтор и RLS. |
| Миграции и роли | Вторая команда ниже, exit 0, 5 passed за 48.10 с, 37 deselected. Upgrade пустой БД и с 0091, сохранение существующих прав и ранее записанных данных. |
| Схема | `make db-snapshot` — exit 0, один ожидаемый skip в режиме записи. Третья команда ниже — exit 0, 35 passed за 41.18 с, drift 0. |
| `make contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 53 passed за 16.20 с, 4 Compose модели, 0 нарушений, 0 находок. `git diff --check` — exit 0. |

```sh
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{worker_coordination,worker_notice_submission,worker_result_submission,worker_result_service,event_delivery}.py --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_migrations.py -k 'upgrade_from_empty_reaches_head or g03_coordination_upgrade_keeps_legacy_request or g03_completion_upgrade_preserves_prior_terminal_history or g03_quota_upgrade_preserves_protected_notice_authority or worker_authority_has_no_native_or_worker_table_grants' --tb=short
backend/.venv/bin/python -B -m pytest -q -c backend/pyproject.toml \
  backend/tests/integration/postgres/test_{schema_drift,agents_execution_schema}.py --tb=short
```

Независимое ревью подтвердило точный tenant/Run и сохранение узких
полномочий защищённого intake. Смешанная гонка покрыта по замечанию
ревьюера. [Результаты review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-215).

Тест подписанного приёма использует реальные роли PostgreSQL и подписанную
команду. Сценарий приёмки дочернего результата вызывает существующий
Backend с тестовыми данными. Штатная приёмка Manager и безопасная
передача результата родителю остаются открыты. Полный `make pre-pr`
и Linux CI относятся к общей приёмке. **G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**


## Решение владельца по приватному доступу Manager

2026-11-25 владелец утвердил NCP-24 с отдельными подписанными
командами чтения одной заявки и записи решения по её точной версии.
Решение Manager определяет необходимость и целевую компетенцию по
DOC-001 §3.6. Backend отдельно доказывает scope и ACL каждого входа,
Policy проверяет разрешение на производный Run, который проходит
свой Readiness Gate. Реализация private actions, доставка заявки
штатному Manager и приёмка по-прежнему в работе.


## Проекция ожидающей заявки для Manager

Доверенная Backend-команда принимает уже разрешённые ссылки и точный
хеш сохранённой заявки. Она сверяет текущие source Run и grant,
исключает заявки с решением и не раскрывает ключ идемпотентности
или inline quote/locator. Для штатного доступа осталось подключить
узкий ar2 private caller с проверкой Manager assignment и текущей
Policy для классификации текста и отдельных входных ссылок.


## Подписанные команды Manager

**ADR-238 · NCP-24.** Приватные маршруты DOC-090 принимают ar2
Manager с одноразовым nonce. Platform API восстанавливает tenant
из текущего назначения. После Policy доменный Backend проверяет
точный Workflow Run, source Run, grant, версию заявки, живые
ресурсы и актуальную ACL. Выдача текста разрешена только когда
Policy явно подтверждает его неизменённое содержание. Отказы
по assignment/ACL дают безопасный 404 и reason-only аудит.

Запись решения идемпотентна по точной версии и полномочию. Для
APPROVE/CONVERT требуется доверенный Backend кандидат в том же
Epic, другой ContextPackageVersion и точная выбранная компетенция.
Решение сохраняется отдельно от независимого Policy разрешения
на запуск. Включение пути HANDOFF требует disposition. MVP публикация
и публичный контракт остаются прежними.

Основные файлы: `application/manager_coordination_control.py`,
`application/platform_control.py`, `api/platform_v2.py`,
`api/serve_platform_v2.py`, `runtime/platform_control_client.py`.
Миграция 0111 расширяет allowlist будущих Plan v2 и сохраняет
существующие назначения. Прямых прав роли Platform API на доменные
таблицы миграция не выдаёт. DOC-068 v1.10, DOC-090, Registry,
manifest v1.13, зеркало и traceability обновлены.

Проверенная база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4` и
локальный diff `feat/g03-worker-execution`. Среда Darwin arm64,
Python 3.13.5, PostgreSQL 16.15 в Testcontainers.

| Проверка | Результат |
|---|---|
| PostgreSQL, профильные тесты coordination, Manager Platform, миграций и grants | Exit 0, 100 passed, 42 исключены фильтром. |
| `cd backend && .venv/bin/pytest -q tests/integration/test_platform_control_tls.py` | Exit 0, 3 passed. Реальный TLS с тестовым контроллером. Проверены свежие nonce, обязательные поля, точные ссылки и классификация HTTP 409. |
| `make pre-push-fast` | Exit 0, 2136 passed. Ruff, mypy 379 файлов, import-linter. Три предупреждения OTel. |
| `cd backend && .venv/bin/pytest -q tests/integration/test_platform_control_tls.py tests/integration/postgres/test_worker_coordination.py` | Exit 0, 15 passed. Проверены глубоко вложенный JSON и конфликт изменения REJECT на APPROVE без кандидата. |
| `cd backend && .venv/bin/pytest -q tests/integration/postgres/test_migrations.py::test_g03_coordination_upgrade_preserves_issued_manager_actions tests/integration/postgres/test_schema_drift.py` | Exit 0, 4 passed. Проверены upgrade 0110 → 0111, сохранение старых действий, изоляция Plan v1/Intake, grants и RLS. |
| `make db-snapshot` | Exit 0, ожидаемый skip режима обновления снимка. |
| `make contracts-check contracts-test` | Exit 0, 53 passed. |

Ответ `OPERATION_NOT_READY` допускает повтор с новым nonce.
Конфликт с уже записанным решением завершает запрос постоянной ошибкой.
Ревью и остатки
в [G03 review](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-238).
До штатного подключения остаются Policy adapter, доставка заявки,
доменная подготовка кандидата и последующая композиция QA/rework.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Порядок блокировок команды координации Manager

ADR-250 меняет `backend/src/ai_res/application/manager_coordination_control.py`.
В обеих фазах DOC-090 Backend сначала блокирует точное допустимое
назначение Plan v2 и затем активную Operation. Сверка tenant, workflow,
действия, заявки и гранта выполняется по сохранённым данным. Между
фазами Policy вызывается вне транзакции. Порядок совпадает с путями
подтверждения отмены, выдачи назначения и первого входа Worker.

Сценарий через подписанный ASGI запрос и PostgreSQL удерживает
назначение после выхода из внешнего Platform resolver. После
подтверждения ожидания в PostgreSQL он берёт блокировку Operation
с `NOWAIT`. Тест сохранил проверки чужого Workflow Run, отзыва
назначения, отказов Policy и идемпотентного решения.
[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-250)
выявило возможный ложноположительный результат в начальной версии
теста. Точка синхронизации исправлена, блокирующих замечаний нет.

API, форматы событий, SQL grants и миграции не менялись. Обновлены
ADR, handoff, status, traceability, паспорт G03 и ECC. Сценарий
использует Policy test double. Штатный Policy adapter, доставка
заявки и подготовка кандидата остаются открытыми.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`ef65dbf010f43245a8f0b33b0495ffe4aa0db3a45d62af93dd6983f31857a616`,
`test_worker_coordination.py` =
`89dba76b657606691dfeca27c725b5506f0756d904ac9c90c70ddacce985129e`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_operation_cancellation.py tests/integration/postgres/test_plan_dispatch_wake.py
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая PostgreSQL-команда до уточнения точки синхронизации | Exit 0, 25 passed, 0 failed/skipped, 38.37 с. |
| Первая PostgreSQL-команда на финальном diff | Exit 0, 25 passed, 0 failed/skipped, 40.49 с. |
| Вторая PostgreSQL-команда на финальном diff | Exit 0, 1 passed, 11 deselected, 10.15 с. |
| Контроль обратного порядка в процессе pytest | Exit 1 ожидаемо, 1 failed, 11 deselected, 7.89 с. Через `uv run --locked python -` временно обёрнут `_resolve`. Тот же тест взял блокировку Operation до родительского назначения и получил `LockNotAvailable` при `NOWAIT`. Файлы не менялись. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 387 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI ещё нужны для общей приёмки G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка целостности заявки перед Policy

ADR-251 обновляет `backend/src/ai_res/application/manager_coordination_control.py`.
Подписанный маршрут Manager сверяет канонический SHA-256 сохранённого
JSON и идентификаторы заявки, WorkerRun, проекта, Task, Epic и типа.
Проверка повторяется при перечитывании привязки после Policy.
Несогласованная заявка даёт 404 до передачи содержимого в Policy.

Регрессия в `test_worker_coordination.py` сохраняет синтетическую
заявку с согласованными полями scope и с хешем другого тела.
Подписанные чтение и решение отклоняются. Счётчик вызовов Policy
не увеличивается, число сохранённых решений не меняется. Тот же
тест покрывает исходный signed Worker → signed Manager путь,
корректное решение и повтор. В этом прогоне Policy заменена
тестовым адаптером. Исторический writer проверен сравнением кода
канонизации. Миграции, SQL grants и версии контрактов сохранены.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-251)
проверило область полномочий и совместимость хеширования.
Блокирующих замечаний нет. Обновлены ADR, паспорт G03,
handoff, status, traceability и ECC.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`1992f0ac98d8993934bb9967adc725ccc5fac876d51a58458a478eb9f1f7df00`,
`test_worker_coordination.py` =
`469646aa080f250afcb245122e61b112b1ef57a3bf3e36759ca7f1a244d40aac`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_operation_cancellation.py
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая PostgreSQL-команда | Exit 0, 26 passed, 0 failed/skipped, 64.30 с. |
| Вторая PostgreSQL-команда | Exit 0, 1 passed, 11 deselected, 10.54 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 387 файлов и import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок контрактов, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Штатный адаптер Policy, доставка заявки и подготовка кандидата остаются
открытыми. Полный `make pre-pr` и Linux CI входят в общую приёмку.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Маршрут уведомления о заявке к активному Plan v2

ADR-252 добавляет `backend/src/ai_res/application/coordination_routing.py`.
Доверенный Backend в tenant UoW получает ID сохранённого
`worker.coordination.requested` и разрешает его в точное назначение
Plan v2, исходный Run и заявку. Сверяются активная Operation,
namespace, Workflow Run, очередь, действующий grant и оба действия
DOC-090. Сохранённое решение закрывает маршрут. Повтор запроса
возвращает те же идентификаторы при актуальной привязке.

PostgreSQL-сценарий использует событие от подписанного WorkerNotice
и результаты resolver для подписанного чтения Manager. Проверены
чужой tenant и namespace, неизвестное событие, недостающие действия,
отзыв назначения и принятое решение. При отказе Policy маршрут
остаётся определимым, а подписанное чтение отклоняется. Policy
представлена test double. Доставка в реальный Temporal и отдельные
отрицательные сценарии истечения и отзыва source grant не выполнялись.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-252)
подтвердило границы resolver. Блокирующих замечаний нет. API,
контракты, миграции и SQL-права не менялись. Обновлены ADR, handoff,
status, gaps, traceability, ECC и паспорт G03. Native ingress вынесен
в [NCP-29](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-29--доставка-уведомления-о-координации-в-plan-v2)
со статусом PROPOSED. Текущий backend resolver не отправляет сигнал.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `coordination_routing.py` =
`6a1fd3f101d188fe1ab976effb136663d7eac54ac1954d0566b673795d0b888e`,
`test_worker_coordination.py` =
`e3c5438f2f6bddde856907d0d4f33f3cdbae5f92ae1f80d3349151e4b2c31892`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_operation_cancellation.py
```

| Проверка | Результат |
|---|---|
| PostgreSQL-команда выше | Exit 0, 26 passed, 0 failed/skipped, 63.79 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 388 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI относятся к общей приёмке. Native
доставка, штатная Policy и подготовка кандидата открыты.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка проекции DOC-090 в Manager Runtime

ADR-253 проверяет в клиенте Manager проект, точную заявку и исходный
WorkerRun. Чистая типизированная модель общих полей DOC-007 переиспользуется
для записи WorkerNotice и чтения DOC-090. Модель Manager отклоняет
поля вне проекции, в том числе вложенные поля в критериях и схеме
результата, цитаты, локаторы и ключ идемпотентности. Worker сохраняет
свою специализацию. Хеширование канонического JSON сохраняется.

В `test_platform_control_tls.py` проверены корректный полный ответ,
чужой проект, отсутствие проекта, неподдерживаемая версия, посторонние
поля и вложенные данные. Этот сценарий использует настоящий HTTPS и
тестовый контроллер. `test_worker_coordination.py` использует штатный
клиент Manager, реальные подписи и PostgreSQL через ASGI с тестовой
Policy. Сетевой TLS и native Temporal в этом сценарии не задействованы.
API, версии контрактов, схема БД и SQL-права сохранены.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-253)
выявило пробел во вложенной валидации, закрытый общей моделью.
Блокирующих замечаний нет. Обновлены ADR, статус, handoff, traceability,
gaps, ECC и паспорт G03.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `runtime/platform_control_client.py` =
`79f15b1e661cad72fddf77d6a1703f6113ab8abe89fad94e4e382fe997c1a568`,
`worker_contracts/coordination.py` =
`0ab9ab53f38e11af1091153d1d9fec4b489c37c5bc77e7b3dff160fe91b40d26`,
`modules/worker_coordination/contracts.py` =
`905693191c78fe0475be988f60658d49ef511f71bbc8a8e9ec65ec046f03f54e`.

```sh
cd backend
uv run --locked pytest -q tests/integration/test_platform_control_tls.py tests/unit/test_worker_coordination.py --tb=short
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py --tb=short
```

| Проверка | Результат |
|---|---|
| Первая команда pytest | Exit 0, 21 passed, 0 failed/skipped, 0.67 с. |
| Вторая команда pytest | Exit 0, 18 passed, 0 failed/skipped, 61.15 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry, mypy 389 файлов, 15 проверок import-linter. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть проверок, 53 passed, 0 failed/skipped, 0 находок. |
| `git diff --check` | Exit 0. |

Штатная Policy и native доставка по NCP-29 остаются открытыми.
Полный `make pre-pr` и Linux CI относятся к общей приёмке.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Проверка кандидата до записи решения Manager

ADR-254 усиливает `ManagerCoordinationControl._approved_candidate`.
Перед записью нового положительного решения Backend сверяет Task,
Operation, роль, версию определения и выходную схему с сохранённой
заявкой. Кандидат ожидает Gate, имеет отдельный Context, ещё не стартовал
и не связан с другим исходным запуском. Сохранённые решения
воспроизводятся по существующей привязке кандидата.

Целевая Operation должна оставаться RUNNING. Её блокировка
`FOR SHARE NOWAIT` не позволяет ждать взаимной блокировки между
двумя Operation. PostgreSQL SQLSTATE `55P03` превращается в
существующий `OPERATION_NOT_READY`, транзакция откатывается.
Advisory-блокировка согласована с lifecycle версии WorkerDefinition.
Task и WorkerRun блокируются в той же транзакции. Исполнение
по-прежнему требует отдельную Policy и свой Gate.

Подписанный тест с PostgreSQL проверяет неверную версию выходной
схемы, PROPOSED Task, неактивную и занятую целевую Operation.
Отказ не фиксирует решение. Корректный кандидат одобряется и
точный повтор воспроизводит решение. Используется тестовый selector
заранее подготовленных кандидатов и тестовая Policy. Штатный selector
и native доставка остаются открытыми. API, события, миграции и SQL
grants не менялись. Обновлены ADR, handoff, status, traceability,
gaps, ECC и паспорт группы.

[Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-254)
выявило пробел для целевой Operation. После исправления блокирующих
замечаний нет.

**Evidence.** Ветка `feat/g03-worker-execution`, HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`1533fb9d290a95cfadbcd3e276f69a70b69af05b091650569d32eaa4c760cdaf`,
`test_worker_coordination.py` =
`39fc02840858f33a641a2a7d2d18a4dc8c4ff585bae77e6fac0164764bd0d6fa`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py \
  tests/integration/postgres/test_operation_cancellation.py --tb=short
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая команда PostgreSQL | Exit 0, 26 passed, 0 failed/skipped, 65.82 с. |
| Вторая команда PostgreSQL | Exit 0, 1 passed, 11 deselected, 11.58 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 389 файлов и 15 проверок import-linter. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть статических проверок, 53 passed, 0 failed/skipped, 0 находок. Выполнено до добавления блокировки целевой Operation. |
| `git diff --check` | Exit 0. |

Штатный selector, Policy и native доставка по NCP-29 остаются открытыми.
Полный `make pre-pr` и Linux CI относятся к общей приёмке G03.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Сверка версий данных кандидата перед одобрением

ADR-255 проверяет закреплённый Context кандидата до записи нового
положительного решения DOC-090. Если заявка содержит inputRefs,
точные версии в исходном и кандидатном Context сопоставляются по типу,
объекту, версии и checksum при наличии. Фрагменты, цитаты и локаторы
не становятся входом производного запуска. Общая функция
`shared_coordination_input_refs` применяется также при подготовке
исполнения.

Context кандидата загружается с проверкой манифеста и для заявки
без inputRefs. Отсутствующий или неподходящий манифест даёт
`OPERATION_NOT_READY`. Решение не записывается. Повтор уже
сохранённого решения опирается на исходную привязку. Обязательные
проверки Policy, grant, бюджета и Gate при исполнении сохраняются.

Подписанный сценарий с PostgreSQL отклоняет кандидата со своим
корректным, но несвязанным Context и кандидата с исторической
версией без `builder_manifest` для заявки без inputRefs. Кандидат
с запрошенными версиями одобряется. Тест использует тестовый selector
и Policy. [Независимое ревью](../reviews/G03_COORDINATION_AND_QA_REVIEW.md#s24--adr-255)
выявило пропуск проверки пустых inputRefs. Повторное ревью
подтвердило исправление без блокирующих замечаний.

API, контракты, миграции и SQL grants сохранены. Обновлены ADR,
handoff, status, gaps, traceability, ECC и паспорт G03. Штатные
подбор кандидата, Policy и доставка через NCP-29 остаются открытыми.

**Evidence.** Ветка `feat/g03-worker-execution`, базовый HEAD
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`, рабочий diff.
Darwin arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
PostgreSQL 16.15 (Testcontainers).
SHA-256 `manager_coordination_control.py` =
`bd097f8cb4e4440cf6cb2cf723fd5920e9b8402b3821ac3d36e4f1d6edcc47ab`,
`worker_coordination.py` =
`5bc23aaecc115316ec73528a29330c765cb3782761ba39a5966d2baa9e461f6e`,
`test_worker_coordination.py` =
`e4d23ecef15c1e9a16e34f470ec1c1ae56a1f72ae9b95d145c8ea364f3cb6c57`.

```sh
cd backend
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py \
  tests/integration/postgres/test_worker_notice_submission.py --tb=short
uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py -k signed_manager_coordination --tb=short
```

| Проверка | Результат |
|---|---|
| Первая команда PostgreSQL | Exit 0, 18 passed, 0 failed/skipped, 65.97 с. |
| Вторая команда PostgreSQL на финальном diff | Exit 0, 1 passed, 11 deselected, 12.76 с. |
| `make pre-push-fast` | Exit 0, 2138 passed, 0 failed/skipped, 3 предупреждения OpenTelemetry. mypy 389 файлов, import-linter 15 kept. |
| `make contracts-check contracts-test infra-scan-secrets` | Exit 0, шесть статических проверок, 53 passed, 0 failed/skipped, 0 находок. Выполнено до уточнения проверки пустых inputRefs. |
| `git diff --check` | Exit 0. |

Полный `make pre-pr` и Linux CI относятся к общей приёмке группы.
**G03 IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**

## Native уведомление и подтверждение доставки

Владелец утвердил NCP-29. ADR-258 добавляет
`notify_worker_coordination_v1` и узкий native auth-control v1.7.
Go принимает только dispatcher mTLS, точное назначение Workflow Run
и один канонический ID события. PostgreSQL сверяет v1 Outbox,
живую заявку, источник, активный Plan v2 и grant. 0117 сохраняет ACK
для точного Workflow Run с RLS и проверкой связи по исходному событию.

`test_plan_coordination_notice_requires_exact_event_and_retries_ambiguous_reply`
проверяет реальный подписанный auth-control на PostgreSQL, форму
запроса из Python SDK и повтор после потери ответа на тестовом
транспорте. Go-тест покрывает форму native входа. Штатный publisher,
обработка сигнала в Plan v2 и живой RPC с replay этой истории
остаются в общей приёмке. [Сводка G03](../groups/G03_WORK.md).

Негативные тесты и BLOCKED/QUEUED (2026-12-01): снятие резервов при первом старте преемника теперь охватывает BLOCKED и QUEUED (`worker_handoff_transfer.py`); native: два кандидата в этих состояниях, регрессия без исправления подтверждена падением. Добавлены отрицательные случаи Task completion (кандидат стартовал и отменён; преемник с происхождением). Native 1 passed 128 с; PG 50 passed; `pre-push-fast` 2402 passed; сканер секретов 0 находок. Состояния BLOCKED/QUEUED в тесте выставлены прямым тестовым изменением статуса (`session_replication_role=replica`), а не прохождением Gate и dispatcher.
