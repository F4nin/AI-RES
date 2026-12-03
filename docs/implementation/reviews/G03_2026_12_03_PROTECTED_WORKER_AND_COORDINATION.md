# G03 · Защищённый Worker и восстановление координации

**2026-12-03 · S23–S25 IN_PROGRESS.** Проверенный рабочий diff от HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, ветка
`feat/g03-worker-execution`, worktree `AI-RES-G02`.

## Изменения

- NCP-38 и DOC-088 v0.3. Подписанный `CALL_MODEL` привязывает запрос к
  точной живой Plan v2 Worker Activity, отдельному действию grant и
  сохранённому входу. Backend восстанавливает параметры модели, проверяет
  Policy, подтверждает native окно между двумя SQL-проверками и ведёт
  единый парный резерв лимитов WorkerRun и продукта. Неподтверждённое
  состояние закрывает вызов. Синтетическая композиция использует
  отдельный контейнер Worker с сетями workflow и platform. При открытии
  нового окна History может один раз запустить новый timerfd после
  `ECANCELED`. Подтверждение и повторная проверка текущего окна требуют
  прежнее поколение. Свежий timerfd не подтверждает старое окно.
- NCP-34. Архивный DENY и принятый до передачи Result сходятся под
  блокировками при свёртке точного Task. Отмена кандидата получает
  причинное событие Policy или принятого исходного Run. Последняя
  терминальная попытка источника после commit HANDOFF может подтвердить
  ранее запрошенную отмену, если эффекты закрыты. Переиспользуется
  доставка NCP-34 по точному Outbox.
- CONSULTATION. Допуск отдельной целевой Operation использует
  утверждённые PlanItem и материализацию Task. Gate возобновляет Operation
  с причинным событием и Audit. Публикация назначения следует за Policy.
  Manager обрабатывает подтверждённый wake и cancel до срабатывания
  таймера. Новый Temporal patch сохраняет прежнюю ветку replay для
  историй без маркера. Native probe проверяет фактические Activity
  целевого Run и его независимого QA.

Публичный OpenAPI сохранён. DOC-088 v0.3 совместим с v0.2.
0143 и 0144 уточняют действующие ограниченные SQL-функции без новых
GRANT и изменения данных. Schema snapshot обновлён и проверен.
Backend ожидает 0143 для включения модели и подтверждение 0144 для
разрешения терминального тайм-аута. При обновлении сначала применяются
миграции, затем Backend, затем Temporal и opt-in Runtime.

## Проверки и ревью

| Проверка | Результат |
|---|---|
| PostgreSQL Worker model host, auth, race и QA | 4 passed, exit 0. Два подписанных запроса конкурируют за один резерв. Отзыв grant при native подтверждении даёт отказ до транспорта, резервы освобождаются. Проверки модели используют подставной observer. |
| Protected Compose `--network --worker-model` | 1 passed, 15.25 с, exit 0. Отдельный контейнер Worker, HTTPS, Temporal mTLS и native Activity, точный Result и парное списание. Журнал `/tmp/g03-native-worker-model-acceptance-check.log`. |
| PostgreSQL исторический HANDOFF и Result-won | 6 passed в целевом срезе вместе с model host; отдельный race с настоящей signed записью Result во время Policy — 1 passed. |
| PostgreSQL 0144 signed auth control | 1 passed, exit 0. Актуальная попытка, чужой start и attempt, карантин, незакрытый резерв и несовместимое тело. |
| PostgreSQL snapshot и grants audit | 3 passed, exit 0 после регенерации snapshot. |
| Native CONSULTATION `--network --consultation` | 1 passed, 26.15 с, exit 0. Отдельная дочерняя Plan v2 и её independent QA записывают точные native receipts. Журнал `/tmp/g03-native-consultation-acceptance-check.log`. |
| PostgreSQL Gate CONSULTATION и resume Audit | 3 passed, 24 deselected, 57.86 с, exit 0. Exact/legacy receipt, Gate/Policy, корреляция audit/outbox и signed Result-won. Журнал `/tmp/g03-consultation-waiting-audit.log`. |
| Temporal wake, cancel и replay | 6 passed, 54 deselected, 10.31 с, exit 0. Реальный Temporal ждёт запись TimerStarted, обрабатывает сигнал до TimerFired и повторяет историю. Проверены чтение позднего статуса, wake в idle и replay прежнего Workflow. Журнал `/tmp/g03-dispatch-wake-replay-final.log`. |
| Native Go images | Сборки `postgres-test` и `native-runtime` прошли с закреплённым Temporal v1.29.7. Go проверил native authorization, Consultation History, Activity issuance, protobuf routing и смену поколения timerfd без восстановления старого окна. Журналы `/tmp/g03-native-window-renewal-build.log` и `/tmp/g03-native-window-renewal-runtime-build.log`. |
| Native HANDOFF `--network --handoff` | 1 passed, 126.11 с, exit 0. Signed модель и списание для преемника и QA, точный stop, Manager Review, Task и Operation. Журнал `/tmp/g03-native-handoff-final-fixture.log`. |
| Native HANDOFF `--handoff-timeout`, первый прогон с новым timerfd | Два Result и два списания записаны. Manager Review остался в ожидании, exit 1. Повтор с явной проверкой подписанной проекции QA прошёл за 115.07 с, exit 0. Журналы `/tmp/g03-native-handoff-timeout-renewed-window.log` и `/tmp/g03-native-handoff-timeout-final-fixture.log`. |
| Раздельные patch markers и review replay | 8 passed, 45 deselected, 105.05 с, exit 0. Первый поздний опрос в старой истории отделяет два patch markers и сохраняет ограничение native Frontend на Workflow Task. Журнал `/tmp/g03-review-marker-targeted.log`. |
| `actionlint .github/workflows/ci.yml` | Exit 0, actionlint 1.7.12. |
| `make backend-audit` | Exit 0, 112 зависимостей runtime, известных уязвимостей scanner не вернул. Журнал `/tmp/g03-group-snapshot-backend-audit.log`. |
| `make -j1 pre-pr`, предыдущий snapshot | Manifest `9f6131f1c9ca666ffa3f03e7066222afb4b1795adb965a833a489152fe63d25e`. Contracts 82 passed, Renovate 10 passed, backend-check прошёл. Backend exit 1 по прежнему ожиданию числа Temporal markers, 1 failed, 1 958 passed, 4 skipped. Точное ожидание обновлено и проверено отдельным replay. Журнал `/tmp/g03-group-snapshot-pre-pr.log`. |
| `make -j1 pre-pr`, snapshot с исправлением markers | Manifest `fc2a1f78aea6f2910cc7aed3731c5b7a579f456b0a55980d5b8911e725a57117`. Backend завершился с 1 failed, 3 301 passed, 4 skipped за 44:37. Unit-фикстура вызвала `workflow.patched` вне Temporal event loop. Журнал `/tmp/g03-group-marker-final-pre-pr.log`. |
| `make pre-push-fast` с исправленными unit-фикстурами | 2 421 passed за 15.34 с, 3 warnings, exit 0. Журнал `/tmp/g03-combined-pre-push-fast.log`. |
| Разделение CI в G03 | `actionlint`, Ruff и `git diff --check` прошли. Сверка node ID: 4 518 всего, 4 438 Core и 80 Bifrost, пересечений и потерь 0. Независимое read-only review подтвердило четыре G03 native сценария, шесть G02 native сценариев, SBOM и итоговый gate `backend`. |
| Эксперимент с локальным параллельным PostgreSQL | Сверка 4 518 node ID без пересечений и потерь, `pytest-xdist 3.8.0`. Повтор остановлен по поручению владельца: 747 passed, exit 2 после SIGINT. Этот запуск не включён в приёмку. Журнал `/tmp/g03-pre-pr-postgres-parallel.7Syfsz/pre-pr.log`. |
| Backend после продолжения с места падения | 4 514 passed, 4 skipped по совокупности журналов: 2 097 интеграционных случаев (2 093 passed и 4 skipped) завершились до падения unit-фикстуры, затем 2 421 быстрый тест, включая исправленную фикстуру, прошли. Два изменённых PostgreSQL-файла отдельно дали 15 passed за 9.98 с, exit 0. Повторно проверенные случаи учтены один раз. Журналы `/tmp/g03-group-marker-final-pre-pr.log`, `/tmp/g03-combined-pre-push-fast.log`, `/tmp/g03-pre-pr-continuation.FoAgpw/changed-postgres.log`. |
| `infra-check`, `infra-scan-secrets`, `up`, `infra-test` | Ruff, Compose validation и сканирование секретов прошли. Изолированный Compose проект `ai-res-g03-acceptance` запущен с миграциями до 0144. `infra-test` дал 396 passed за 181.65 с без пропусков. Сверка коллекции: 248 статических и 148 runtime-случаев без пропусков и пересечений. Повтор runtime остановлен во время загрузки pytest; старый make завершён exit 2. Журналы `/tmp/g03-pre-pr-continuation.FoAgpw/infra-and-compose-retry.log` и `duplicate-runtime-guard.log` в том же каталоге. |
| `make -j1 -o secrets-dev -o infra-check llm-poc-up llm-poc-check` | 19 passed, 0 failed, exit 0, 19.54 с. Использованы ранее проверенные prerequisites и изолированный стек. Внешнего запроса к модели не было. Журнал `/tmp/g03-pre-pr-continuation.FoAgpw/llm-poc-continuation.log`. |
| `make infra-verify-digests` | Exit 0, 21 проверенный pin, 0 расхождений. Журнал `/tmp/g03-combined-ci-digests-retry.log`. |
| Локальный `pre-pr` — PASS по совокупности проверок | По поручению владельца продолжены непроверенные prerequisites после исправления unit-фикстуры. Contracts 82 passed, Renovate 10 passed, backend и инфраструктура подтверждены строками выше. Непрерывный запуск `make pre-pr` завершился на указанной unit-фикстуре, а итоговый статус основан на успешных проверках составляющих. Linux CI проверяет SHA доставки. |

В первом [Linux CI](https://github.com/F4nin/AI-RES/actions/runs/47189192435)
на `96ac2c5f1e9` native G02 остановился до проверки маршрута. Имя
локального объекта `delivery` в G03-ветви перекрывало импорт модуля.
Переименование в `coordination_delivery` меняет только фикстуру.
`python3 -B -m infra.temporal_auth_poc.compose_candidate --network
--paginate-history` с локальным образом `g03-window-renewal` прошёл
на PostgreSQL и native Temporal: 1 passed за 24.43 с, exit 0,
48.10 с со стартом и уборкой стека. Журнал
`/tmp/g03-native-linux-shadow-fix-local.log`. Ruff прошёл.

ECC planner и architect проверили границы защищённого запуска и
восстановления. TDD применён к архивному DENY и Result-won.
Независимый security review выявил стык native окна с SQL, допуск
транспорта, учёт неопределённого dispatch, повтор при старой миграции и
rework lineage. Для исправлений использованы строгий синтетический
транспорт, повторная SQL-проверка с монотонным сроком, durable резерв,
отдельное подтверждение 0144 и точная lineage. Повторное read-only
review timerfd подтвердило открытие с новым поколением после `ECANCELED`
и отказ подтверждать старое окно. Диагностический запуск с временным
локальным Go-образом зафиксировал `operation canceled` при чтении.
Журнал `/tmp/g03-native-qa-errno.log`.

Общая приёмка группы сохраняет обязательные Linux CI и проверку replay
на точном SHA. G03 использует синтетическую модель по OD-21.

Отдельный Linux CI ветки ускорения тестов на `a4a9e5d78f1d` выявил Go/Python
registry drift и блокирующие findings в образах старой базы.
[Linux CI базы](https://github.com/F4nin/AI-RES/actions/runs/47175164539).

На SHA `96ac2c5f1e9` прошли Linux contracts, infra-static, 80 Bifrost
тестов, 148 инфраструктурных runtime-тестов и 19 проверок LLM PoC.
Скан остановил приёмку по 10 HIGH-находкам в API, Caddy, MinIO и mc.
После согласованного [ADR-344](../decisions/ADR-344-container-base-package-refresh.md)
эти четыре образа пересобраны на Darwin arm64. Syft сформировал непустой
SPDX для каждого образа. Trivy с теми же digest, порогом и исключениями,
что и в `infra/scripts/supply_chain.sh`, сообщил 0 HIGH/CRITICAL с
доступным исправлением на все четыре образа, exit 0. Журналы сборок
`/tmp/g03-package-check-build-{api,caddy,minio}.log`, SBOM и JSON скана
`/tmp/g03-package-check-scan.RvhBZ0`. Установленные версии проверены
через `dpkg-query -W zlib1g` и `apk list --installed`.

Изолированный Compose с четырьмя новыми образами поднялся.
`AI_RES_REQUIRE_STACK=1 uv run --locked pytest tests/runtime/test_stack.py -q -rs -k …`
дал 18 passed, 101 deselected, 6.05 с, exit 0. Срез включает HTTPS,
атрибуты hardening, непривилегированные процессы, API и MinIO init.
Hadolint с CI-порогом `error` прошёл, две прежние рекомендации для
MinIO-подготовки сохранились. Независимый security review подтвердил
пины для amd64/arm64 и сохранение file capabilities и Compose hardening.
Журнал runtime `/tmp/g03-package-check-runtime.log`.

На SHA `0f4368e5209` в [PR #40](https://github.com/F4nin/AI-RES/pull/40)
Linux infra-runtime повторно подтвердил 148 passed, 19 проверок LLM PoC и
0 HIGH/CRITICAL с исправлением в каждом обновлённом образе. Контракты и
infra-static прошли. Три G02 native сценария завершились успешно.
Следующий protected Compose запуск остановился на bind отсутствующего
манифеста сверки. Изолированная конфигурация теперь формируется самим
тестовым запуском с временным scope. Фикстура G02 читает только свои
секреты, Worker PostgreSQL-доступ туда не добавлен.
`backend/.venv/bin/python -B -m infra.temporal_auth_poc.protected_candidate`
прошёл локально на PostgreSQL/native Temporal: 1 passed за 17.31 с,
exit 0, 58.75 с со стеком. `compose_cutover` прошёл все три фазы stock,
native и rollback за 86.41 с, exit 0. Журналы
`/tmp/g03-pr40-protected-fixture-final.log` и `/tmp/g03-pr40-cutover_fixture-retry.log`.
[Linux infra-runtime](https://github.com/F4nin/AI-RES/actions/runs/47193378331/job/144564683258).

Доставка ускоренного CI включена в `feat/g03-worker-execution` по поручению
владельца. Исходный замер разбиения выполнен в [ветке ускорения](CI_2026_12_03_TEST_FEEDBACK.md).
Для следующих локальных прогонов `pre-pr` запускает `infra-test-static`
и обязательный `infra-test-runtime` один раз каждый. Самостоятельный
`infra-test` по-прежнему содержит все 396 тестов.
