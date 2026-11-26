# G03 — Выполнение и независимый QA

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
| S22 · Readiness Gate | S14, S17, S18, S19, S21 VERIFIED/DONE | IN_PROGRESS. Допуск сверяет PlanItem, обязательных предшественников, Context, схему, evidence Manager, бюджет и точные вердикты сохранённой оценки Plan v2. Требуются штатные источники живых фактов и оценки Manager. [Отчёт](../increments/S22_readiness_gate_REPORT.md) |
| S23 · WorkerRun и LangGraph | S15 VERIFIED/DONE, далее интеграция Gate S22 | IN_PROGRESS. Приватные checkpoint-команды, запись immutable результата и обычного Notice по DOC-088 реализованы. Scope evidence фиксируется вместе с первым стартом. Запись результата атомарно переводит Run в `RESULT_SUBMITTED`. Остаются штатный Plan v2 и Backend input, подключение LLM Gateway и управление дальнейшим статусом. [Отчёт](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md) |
| S24 · Координация | S23 | IN_PROGRESS. Подписанный приём трёх типов вложенной заявки, упорядоченный Outbox заявки, решений и успешного завершения, аудит и отдельный Gate производного Run. Штатный Manager Runtime и остальной lifecycle открыты. [Отчёт](../increments/S24_manager_worker_coordination_REPORT.md) |
| S25 · Независимый QA | S24 | IN_PROGRESS. Независимый QA Review и итог верификации, проверки blind-first, QA-результат из LangGraph, отдельный Run для доработки. Штатная передача решения, защищённое назначение QA и планирование остаются открыты. [Отчёт](../increments/S25_independent_qa_rework_REPORT.md) |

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
