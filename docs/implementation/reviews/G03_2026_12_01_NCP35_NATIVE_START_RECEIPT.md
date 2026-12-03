# G03 · S24 · NCP-35 · квитанция точного старта Activity

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `infra/temporal_auth_poc/activity-issuance.patch` и `activity_issuance/`
  переносят request ID и Stamp после принятого History
  `RecordActivityTaskStarted`. Matching передаёт их во внутреннем
  protobuf-поле. Frontend связывает пару с SHA-256 фактически
  выдаваемого токена в контексте одного Worker poll и собирает прежний
  ответ SDK. Отсутствующая, повторная, некорректная или привязанная
  к другому токену пара приводит к отказу до подписанной регистрации.
  Существующий mTLS и ar2 auth-control покрывают те же байты запроса,
  включая новый объект. [Старт Activity в Matching](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/matching/matching_engine.go) · [Принятый History start](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/recordactivitytaskstarted/api.go)
- WORKING `contracts/internal/platform-native-auth-control.v1.yaml` v1.9
  и Backend допускают необязательный объект `nativeStart` только в
  регистрации Worker. При наличии требуются оба поля. Явный null,
  посторонние ключи и недопустимый Stamp отклоняются. Worker API, SDK,
  события и прежняя SQL-сигнатура сохраняют совместимость.
- Миграция 0139 добавляет nullable пару в неизменяемый
  `platform.worker_activity_receipts`. Родительская привязка,
  digest, scheduled event и attempt проверяются прежней регистрацией
  в той же транзакции. Повтор с новой парой отказан. Legacy-запрос
  сохраняет прежнюю семантику. Квитанции без пары пригодны для старых
  операций, новый наблюдатель должен отклонять их как доказательство
  точной native-попытки. Backend откатывает регистрацию, если БД
  приняла digest без подтверждения сохранённой пары.
- Роли, RLS и привилегии не расширены. Обзор схемы подтвердил только
  переход регистрации и пару колонок. Downgrade берёт блокировку таблицы
  и отказывается удалять поля, если уже сохранено доказательство.
  Прямой тест конкурентного downgrade остаётся вне этого среза.
- Совместимый порядок сборки и применения — 0139 → Backend v1.9 →
  согласованная пара Temporal Matching/Frontend. Новый native
  frontend требует доказательство для непустого Worker poll.
  Применение к штатной среде и смешанный rollout вне тестов.

## Ревью

Независимые code review и security review проверили получение пары
после принятого History start, изоляцию от Worker SDK, подписанный
путь, конфликтные повторы и совместимость ролей. Замечания по
контракту и конкурентному downgrade исправлены и перепроверены.
Блокирующих замечаний по регистрации нет.

Открыты защищённый вызов из Backend по этой квитанции, согласование
окна наблюдения между History и Backend, штатная ACL Policy и
сквозная приёмка CONSULTATION. Действующий маршрут выдачи выключен.

## Проверки

macOS, Python 3.13.5, PostgreSQL 16.15 в тестовых контейнерах.
Temporal v1.29.7, Go 1.27.4 в Linux arm64 builder. Native HANDOFF
сравнивает записанный request ID с точным событием ActivityTaskStarted
из истории Temporal. Модельный Gateway тестовый.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-native-start-capture infra/temporal_auth_poc` | Exit 0. Go tests прошли, закреплённые модули и locks проверены. Manifest digest `sha256:2db67264ca39e0213ec3a0e391027022d10c95b17a2b9a8e4dcedabba290bf17`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-start-capture infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0. 1 passed in 134.64s. Сохранённый request ID совпал с History. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_native_auth_control.py` | Exit 0, 5 passed in 46.51s. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_schema_drift.py tests/integration/postgres/test_migrations.py -k 'test_migrated_schema_matches_committed_snapshot or test_snapshot_is_deterministic_and_secret_free or test_native_start_receipt_upgrade_preserves_platform_role_and_rls or test_worker_authority_has_no_native_or_worker_table_grants'` | Exit 0, 4 passed, 64 deselected in 8.86s. Схема с нуля и upgrade 0138 → 0139, drift, grants и RLS. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast contracts-check contracts-test infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 19.68s. Шесть проверок контрактов прошли, 82 теста контрактов прошли за 10.46s. Сканер секретов — 0 находок. |
| `git diff --check` | Exit 0. |

Полный `pre-pr` и Linux CI остаются открытыми.
