# G03 · S24 · NCP-35 · отзывный допуск CONSULTATION

**2026-12-01 · ADR-335.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`, рабочий diff.

## Изменение

Миграция 0141 добавляет две таблицы с FORCE RLS и узкую
`platform.set_consultation_disclosure`. Выдача и отзыв ограничены
`session_user`, заранее сопоставленным с человеком, организацией и
проектом. PostgreSQL проверяет исходный session digest, отдельно проверяет
CSRF proof, статус MFA и срок сессии под блокировками. У операторской
группы есть EXECUTE команды, доступа к таблицам нет. Provision подготавливает
NOLOGIN-группу. Конкретный login, членство и привязка поставляются
административным контуром на целевой среде.

Хранимый допуск включает точный source Run/grant, заявку, решение
и digest проекции. Для каждого возвращаемого evidence ref требуется
совпадение всего объекта, включая checksum при его наличии. Решения
и результаты совместимы со старым хранилищем. Сам по себе исторический
результат не получает ACL. Подпись Worker, исходное полномочие Run и
native liveness остаются условиями выдачи. Публичный API и форма DOC-088
сохранены. ACL ID и точный результат сверяются после FINISH. Параллельная
замена допуска закрывает текущую выдачу. Ограничение окна действует
до завершения последней транзакции.

`python -m ai_res.cli.consultation_disclosure --command-file <file>`
печатает канонические метаданные команды и `command_sha256`.
Для записи используется `--execute --confirm-command-sha256 <hash>`.
Команда `GRANT` содержит `disclosure_id`, `organization_id`,
`project_id`, `owner_user_id`, `source_worker_run_id`,
`source_grant_id`, `coordination_request_id`, `review_decision_id`,
`projection_sha256`, `expires_at` и `evidence_refs`. REVOKE использует
те же идентификаторы и тот же digest. Срок и ссылки для него опускаются.
Решение принимает человек. CLI принимает opaque session token скрытым
вводом и передаёт производные доказательства по TLS операторского
подключения. Значения этих параметров защищены как чувствительные.
Публичного административного HTTP endpoint нет.

## Ревью

Выполнены независимые ECC code review и security review. Исправлены
проверка доказательств MFA непосредственно в SQL, подтверждение всего
содержимого команды и повторная сверка ACL после native FINISH.
Финальный монотонный дедлайн проверяется после закрытия транзакции.
Grants audit проверяет точную сигнатуру оператора, owner, конфигурацию
SECURITY DEFINER, отсутствие доступа к доменным таблицам и полномочий
runtime.

## Ограничения

Штатная композиция может явно включить SQL ACL через
`enable_consultation=True`, с настроенными liveness и пределом окна.
По умолчанию маршрут выключен. Native HANDOFF проверяет работоспособность
существующей связки Temporal и Backend. PostgreSQL/HTTP-тесты выдачи
CONSULTATION используют управляемую liveness и реальную SQL ACL.
Целевой native CONSULTATION, настройка часов, окончательная security
acceptance, полный `pre-pr` и Linux CI открыты.

## Проверки

macOS, PostgreSQL 16.15 в Docker Linux arm64, Python 3.13.

Для локальных команд установлены
`UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1`.

| Команда | Результат |
|---|---|
| `make -j1 pre-push-fast contracts-check contracts-test infra-check infra-scan-secrets` | Exit 0, 2403 passed, 3 warnings in 17.20s, 82 контрактных теста за 9.79s. Четыре варианта Compose прошли, сканер нашёл 0 находок. До последнего уточнения типов ссылок в SQL. Журнал `/private/tmp/g03-acl-final-checks.log`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-history-restart-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 132.15s. Образ Go из checkpoint рестарта History. Прогон предшествует добавлению проверки JSON-типа операторского checksum. Журнал `/private/tmp/g03-acl-final-native-handoff.log`. |
| `make db-snapshot` | Изменения в snapshot проверены относительно состояния до задачи. Генератор ожидаемо сообщил один skip. Прогон schema drift без режима генерации учитывается отдельно. |
| `git diff --check` | Exit 0. |
| Из `backend`, `uv run --locked pytest -q -x tests/unit/test_consultation_disclosure_cli.py tests/integration/postgres/test_worker_coordination.py::test_configured_target_plan_gate_and_signed_coordination_input tests/integration/postgres/test_migrations.py::test_consultation_receipt_binding_preserves_projection_authority tests/integration/postgres/test_schema_drift.py` | Exit 0, 7 passed in 49.15s на итоговом diff. В том числе отказ без допуска, с неверным checksum, при числовом checksum и дубликатах, при истечении или замене ACL во время FINISH. Проверены оба доказательства MFA независимо, права реального PostgreSQL login и совпадение schema snapshot. Журнал `/private/tmp/g03-acl-typed-evidence.log`. |
