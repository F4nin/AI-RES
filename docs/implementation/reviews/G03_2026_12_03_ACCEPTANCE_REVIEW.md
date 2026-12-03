# G03 · Независимое ревью и регрессии S22–S25

**2026-12-03 · IN_PROGRESS · IMPLEMENTATION NOT VERIFIED.** Рабочее дерево
`AI-RES-G02`, ветка `feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c` и рабочий diff. Проверенный
remote `main` указывает на базу `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Внешние зависимости S14/S15/S17/S18/S19/S21 закрыты до G03. PR группы
отсутствует. Registry v4.1 §2, 82 пути проверены, отсутствующих нет.

## Исправления с регрессионными проверками

| Scope | Изменение и evidence |
|---|---|
| S22/S23 · HIGH | `application/readiness_dispatch.py` проверяет текущую редакцию Plan и блокирует её до commit. PostgreSQL-тест в `test_plan_worker_start_facts.py` публикует новую версию между подготовкой и подтверждением первого входа. Проверены `VERSION_CONFLICT` при подтверждении и выдаче lease, отсутствие входного scope и состояние `WAITING_FOR_GATE`. Планирование ранее выданного native dispatch может дойти до отказа первого входа. |
| S24 · MEDIUM | `application/worker_consultation_delivery.py` повторно проверяет дополнительный Policy после native FINISH, в пределах прежнего окна. `test_worker_coordination.py` проверяет HTTP 404 без проекции, когда Policy отозван, а SQL ACL сохранён. Новое чтение после восстановления допуска возвращает исходную проекцию. |
| S24/S25 · HIGH | `application/plan_worker_result_consumer.py` исключает из блокеров завершения заявки с точным Manager REJECT или Policy DENY. `test_plan_worker_result_consumer.py` проверяет принятый QA, два повтора, единственное `task.completed` и сохранение блокировки при нерешённой, отправленной на уточнение или одобренной заявке. Случай отдельного зарезервированного HANDOFF Run остаётся открытым. |

Решения и границы зафиксированы в ADR-336. Изменений API, DTO, событий,
схем, миграций, прав PostgreSQL и совместимости в этом срезе нет. Миграция
исходного G03 diff до 0141 выполняется в тестовых PostgreSQL. Нормативные
файлы, зеркало контрактов и пользовательские правки tooling в этом срезе
не редактировались.

## Проверки

Darwin 25.6.0 arm64, Python 3.13.5, uv 0.11.31, Docker 29.2.0,
Docker Compose v5.0.2, OpenSSL 3.6.3, PostgreSQL 16.15, Temporal 1.29.7.
Команды из корня репозитория. Точечные pytest инструкции содержат `--tb=short`.

| Команда | Результат |
|---|---|
| `PATH="/opt/homebrew/opt/openssl@3/bin:$PATH" COMPOSE_PROJECT_NAME=ai-res-g03-acceptance LOCAL_APP_SUBNET_PREFIX=172.29.155 PYTEST_ADDOPTS='--tb=short -r fE -x' make -j1 pre-pr` | На исходном diff contracts 82 passed, Renovate 10 passed, backend-check exit 0. Остановлен SIGINT на backend-test после правок, exit 2, 540 passed, 1 warning, 0 ошибок тестов к моменту остановки. Стек в этом прогоне не запускался. |
| `uv run --locked --directory backend pytest -q --tb=short 'tests/integration/postgres/test_plan_worker_start_facts.py::test_first_start_revalidates_current_facts_in_its_own_transaction[plan_version]'` | До исправления exit 1, 1 failed, успешный первый старт со старой версией. После исправления и дополнения проверки lease exit 0, 1 passed, 0 skipped, 10.08 с. |
| `uv run --locked --directory backend pytest -q --tb=short tests/integration/postgres/test_plan_worker_start_facts.py tests/integration/postgres/test_worker_coordination.py::test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0, 12 passed, 0 skipped, 76.90 с. Изолированная регрессия `exact-receipt` до исправления Policy дала exit 1, 1 failed, HTTP 200 вместо 404. |
| `uv run --locked --directory backend pytest -q --tb=short tests/integration/postgres/test_plan_worker_result_consumer.py -k distinguishes_denied_and_open_coordination` | На исходной логике exit 1, 2 failed, 3 passed, 36 deselected. Обе отвергнутые заявки оставляли Task в READY. Первая версия фикстуры не прошла триггер согласования Outbox. Повтор с полным связанным набором ID воспроизвёл целевой дефект. |
| `uv run --locked --directory backend pytest -q --tb=short tests/integration/postgres/test_plan_worker_result_consumer.py` | Итоговый обработчик, exit 0, 41 passed, 0 skipped, 170.01 с. |
| `make -j1 backend-check infra-scan-secrets` и `git diff --check` | Exit 0. Ruff, mypy 454 файла, 15 правил импортов и проверка diff. Сканер секретов 0 findings. |
| `make backend-audit` | Exit 0, 112 пакетов в lock export, pip-audit не нашёл известных уязвимостей. |
| `make infra-verify-digests` | Exit 0, 21 image pin, 0 mismatches. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-consultation-final python3 -B -m infra.temporal_auth_poc.compose_candidate --network --consultation` | Exit 0, 1 passed, 0 skipped, 20.58 с. Проверка выдачи по HTTPS живой исходной попытке и отказа после её завершения. Дочерняя попытка и QA подготовлены фикстурой. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-consultation-final python3 -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed, 0 skipped, 134.27 с. Проверены защищённая передача, подтверждённая отмена источника, независимый QA и решение Manager. |

Оба native прогона использовали образ probe с digest
`sha256:79f68f9a616e5ac91b8170809cf0e36d6a9809b53222bc1757b69464b5897047`
и текущий Python-код/тесты из read-only bind mounts. Compose удалил
временные контейнеры сценариев по завершении.

## Независимое ревью и открытые границы

Три независимых read-only проверяющих начали с кода, SQL, canonical и
тестов. Code/Python проверили Gate, выдачу попытки, атомарный Result,
повторы и двойной бюджет. Профильное code/Go/Python проверило HANDOFF,
CONSULTATION, QA, replay и фактическое покрытие CI. Security/database
проверили native receipts, подписи и nonce, смену полномочий, миграции
0136 и 0138–0141, FORCE RLS, роли и привязку operator login к MFA.
Проверяющие повторно рассмотрели все три исправления. Остались блокеры.

| Этап | Finding / ограничение | Что требуется |
|---|---|---|
| S23 · HIGH | `manager_workflows.py` после окончательного `ActivityError` оставляет `pending_recoveries`. Когда Result отсутствует, NCP-31 возвращает `WAITING`, а доменный Run может остаться `RUNNING`. Потерянный ответ при записанном Result и реальное завершение без Result требуют разных доказательств. | [NCP-36](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-36--сверка-терминального-исхода-worker-activity) и тесты точного terminal event, сохранённого Result и побочных эффектов. |
| S23/S24/S25 · HIGH | `infra/compose.yaml` запускает S11 Worker entrypoint. В `compose.g02.yaml` Worker выключен профилем. `compose_assigned_worker`, listener и `PlanWorkerExecutionHost` не связаны штатным запуском. Durable ledger и классификация фактического Context остаются G-145/G-150. | Защищённая композиция Backend, Runtime и gateway со scoped identity и действующими Policy. Отдельная приёмка точной конфигурации/egress по OD-21 для реальной модели. |
| S24 · HIGH | Продуктовый Worker graph не отправляет Notice и не читает CONSULTATION. Native CONSULTATION проверяет реальную Activity источника и HTTPS, а дочерний Run и QA подготовлены PostgreSQL-фикстурой. Standalone `temporal_runtime` не загружает ключ и закрывает native History observer для CONSULTATION. | Довести штатный цикл запуска дочернего Run и выдачи через живую исходную попытку. NCP-35 сохраняет проверку часов и suspend/resume, операторский доступ после `postgres-provision` и целевую security acceptance. |
| S24 · HIGH | Источник HANDOFF может завершиться native timeout после commit передачи и до сигнала. Native proof текущей реализации принимается для `ActivityTaskCanceled` после точного запроса отмены. Без proof источник остаётся `CANCEL_REQUESTED` и блокирует дальнейшую оценку преемника. | Подтвердить точный окончательный исход в пределах NCP-34, проверить последнюю попытку и сверку эффектов, затем покрыть timeout/retry/replay. |
| S24/S25 · HIGH | После DENY по HANDOFF в той же Task может остаться не запущенный зарезервированный преемник, учитываемый отдельной проверкой списка WorkerRuns. | Воспроизвести сценарий с фактическим резервом и определить судьбу именно этого кандидата и его grant. |
| S25 · OPEN | При записи PRIMARY `REQUIRE_REWORK`, потерянном ответе и активной Operation точная квитанция отсутствует. | [NCP-37](../decisions/NORMATIVE_CHANGE_PROPOSALS.md#ncp-37--квитанция-primary-решения-после-потери-ответа). |

G1/G4 статические проверки и G5 dependency/digest подтверждены в указанном
охвате. G3 и G5 имеют точечное PostgreSQL evidence. G7 открыл блокирующие
замечания. Полный `pre-pr`, совокупное G5/G6, Linux CI и SBOM/scan итоговых
образов требуются на финальном diff после исправлений. Реальные модельные
вызовы, новые grants и включение целевой среды не выполнялись.
