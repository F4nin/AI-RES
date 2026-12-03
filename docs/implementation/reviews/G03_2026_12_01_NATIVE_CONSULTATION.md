# G03 · S24 · NCP-35 · native CONSULTATION

**2026-12-01 · ADR-335.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.

## Сценарий

Исходный назначенный Plan Workflow запускается через доставку Outbox.
Настоящий Temporal Worker получает Activity token. Backend сохраняет
точную native-квитанцию через штатный путь и подтверждает первый вход
WorkerRun с сохранением допущенного контекста. Тестовый Worker продолжает
heartbeat. Тестовый клиент подписывает DOC-088 запрос с digest этой
попытки и обращается по HTTPS с проверкой CA.

Штатный `create_worker_checkpoint_listener` запускается с SQL ACL,
Temporal observer и явным окном. У хранилища checkpoint и Worker Backend
отдельные роли и TLS `verify-full`. Конфигурация проверки подписи содержит
только публичный ключ Worker. Тестовый operator подключается по TLS к
одноразовому PostgreSQL. Его роль допущена в изолированном сценарии
через opt-in HBA для группы. Команда выдачи использует настоящие SQL
проверки проектной привязки и MFA proofs.

До принятия и без ACL выдача закрыта. Принятая проекция возвращается с
`Cache-Control: no-store`. Повтор со свежей подписью возвращает тот же
результат, replay подписи даёт 401, неверный digest и отзыв ACL дают 404.
После повторной выдачи ACL новая подпись работает. После завершения
точной Activity тест сверяет сохранённый terminal event History, исходный
WorkerRun по-прежнему RUNNING и SQL возвращает решение для того же ACL.
HTTPS возвращает 404 через проверку History. Синтетическая формулировка
вывода отсутствует в исходной Workflow History и Domain Outbox.

В CONSULTATION задействована одна History. Сценарий HANDOFF отдельно
использует перенос владельца и тестовый перезапуск. У CONSULTATION нет
управляющего mount для этих действий. Публичный API и границы выдачи
ACL сохраняются. Миграций в этом срезе нет.

## Ревью и границы

Независимые ECC code review и security review проверили условия,
при которых тест может ошибочно пройти, scoped operator ingress,
native receipt, отзыв и содержимое ответа. Исправлена зависимость
одноузлового сценария от ожидания переключения владельца HANDOFF.
Ревью повторено после исправления.

Подготовка исходного Gate в сценарии опирается на тестовую конфигурацию.
Дочерний Plan, попытка и независимый QA подготовлены существующей
PostgreSQL-фикстурой. Приём результата использует реальные Backend
сервисы, подписанные команды и сохранённое решение. Проверка History
относится к исходному Workflow. Standalone Temporal прошёл проверку
перезапуска с выключенной выдачей консультаций. Подключение ключа
в standalone, целевая конфигурация операторских доступов, проверка времени
и suspend/resume в целевой среде, полный `pre-pr` и Linux CI остаются
открытыми. G03 и S24 сохраняют IN_PROGRESS.

## Проверки

macOS, Docker Linux arm64, Temporal 1.29.7, PostgreSQL 16.15,
Go 1.27.4, Python 3.13.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-native-consultation-final infra/temporal_auth_poc` | Exit 0. Go tests и tagged image прошли. Manifest list `sha256:79f68f9a616e5ac91b8170809cf0e36d6a9809b53222bc1757b69464b5897047`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-consultation-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --consultation` | Оба запуска exit 0. 1 passed in 20.84s и 1 passed in 17.82s. Журналы `/private/tmp/g03-native-consultation-listener.log` и `/private/tmp/g03-native-consultation-listener-repeat.log`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-consultation-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Первый запуск exit 1, 1 failed in 222.37s. В ветке `expired_deadline` истёк тайм-аут регистрации Manager review, QA остался в `REVIEW_PENDING`. Повтор на том же образе exit 0, 1 passed in 128.04s. Причина нестабильности не установлена. Журналы `/private/tmp/g03-native-consultation-handoff-regression.log` и `/private/tmp/g03-native-consultation-handoff-retry.log`. |
| Из `backend`, `uv run --locked pytest -q -x tests/integration/postgres/test_worker_checkpoint_authority.py tests/integration/postgres/test_worker_result_input_scope.py tests/integration/postgres/test_worker_notice_submission.py tests/integration/postgres/test_worker_coordination.py::test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0. 17 passed in 98.92s. Журнал `/private/tmp/g03-native-consultation-pg-final.log`. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0. 2403 passed и 3 warnings, 82 контрактных теста. Четыре варианта Compose прошли, 0 findings. Журнал `/private/tmp/g03-native-consultation-gates-final.log`. |
| `G02_NATIVE_RUNTIME_IMAGE=ai-res/temporal-native:g03-consultation-clock-disabled backend/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --native-runtime` | Exit 0. Пять проверок прошли, включая отзыв сертификата и сохранение namespace после перезапуска. Журнал `/private/tmp/g03-native-consultation-standalone-smoke-backend.log`. |
| Scoped Ruff, `bash -n infra/config/postgres/entrypoint.sh`, `git diff --check` | Exit 0. |
