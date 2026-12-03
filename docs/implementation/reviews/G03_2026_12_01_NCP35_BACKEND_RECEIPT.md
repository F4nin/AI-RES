# G03 · S24 · NCP-35 · чтение точной native-квитанции в Backend

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- Миграция 0140 использует существующую функцию
  `platform.read_worker_consultation_projection`. Она сначала
  подтверждает подписанную попытку, текущее назначение и разрешённую
  проекцию, затем возвращает метаданные неизменяемой квитанции по точным
  assignment и digest через настройку текущей транзакции. При отказе
  настройка пуста. Сигнатура, тип результата, OID, владелец, SECURITY
  DEFINER, grants и RLS остаются прежними. Изменение снимка схемы
  ограничено телом функции. Новых грантов, таблиц и backfill нет.
- `worker_consultation_delivery.py` очищает настройку до вызова SQL
  и сразу после чтения. Старый SQL и legacy-квитанции без start
  request ID/Stamp закрывают выдачу. Повторный локальный допуск
  сверяет ту же квитанцию вместе с прежним ACL binding. У
  наблюдателя только параметры точной попытки и digest, у ACL
  прежние входные данные. При повторном ACL временное значение
  уже очищено. Worker получает согласованную проекцию в DOC-088.
- PostgreSQL проверяет передачу точного native start, отказ для
  legacy-квитанции до ACL/observer, очистку старого значения при
  чужом запросе, неизменный HTTP-ответ, отзыв grant и истечение
  credential. Проверка Activity в этом сценарии использует двойник
  порта. Новый тест миграции сверяет прежние OID, ACL, владельца,
  признак SECURITY DEFINER и возвращаемый тип.

Совместимый порядок — 0140 перед Backend, который требует квитанцию.
Откат миграции направлен на forward-fix. Публичные HTTP/SDK и
доменные контракты сохраняют прежние форматы.

## Независимое ревью и остающиеся проверки

Read-only code review и security review проверили SQL scope, порядок
блокировок, возврат метаданных после успешной проекции, отказ legacy и
границы DTO. Замечания по фикстуре expiry и передаче receipt в ACL
устранены. Включена отдельная проверка очистки временного значения
перед повторной ACL. Открытых замечаний по локальному срезу нет.

Штатный маршрут CONSULTATION выключен. Для включения остаются
авторизованный транспорт Backend → History, непрерывность окна
при расхождении часов, штатная ACL и сквозной native CONSULTATION.

## Проверки

macOS, Docker Linux arm64, Python 3.13.5, PostgreSQL 16.15,
Temporal v1.29.7. Native HANDOFF использует тестовый Gateway.

| Команда | Результат |
|---|---|
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_worker_coordination.py -k test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0, 2 passed, 22 deselected in 34.28s. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'test_migrated_schema_matches_committed_snapshot or test_snapshot_is_deterministic_and_secret_free or test_consultation_receipt_binding_preserves_projection_authority or test_worker_authority_has_no_native_or_worker_table_grants'` | Exit 0, 4 passed, 65 deselected in 9.76s. Проверены upgrade с нуля и 0139 → 0140, drift, grants и RLS. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-history-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 131.80s. Регрессия HANDOFF на схеме 0140. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 17.70s. Сканер секретов — 0 находок. |
| `git diff --check` | Exit 0. |

Общие `pre-pr` и Linux CI остаются открытыми.
