# G03 · S24 · NCP-35 · однократное открытие окна

**2026-12-01 · ADR-333 2h.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `consultation_frontend.go` проверяет подписанный UUIDv4 окна после mTLS.
  Для открытия он использует этот UUID в существующем `authorize-bound-status`.
  Platform фиксирует `(TEMPORAL_AUTH_CONTROL, nonce)` в отдельной транзакции
  PostgreSQL и проверяет точный связанный Workflow Run. Ответ `204` разрешает
  отправку, повтор или отказ дают `PermissionDenied`, сбой зависимости
  закрывает вызов. Срок входной подписи перепроверяется после auth-control.
  Подтверждение использует существующую запись в History, точную Activity
  и владельца shard. Оно не расходует второй nonce.
- `consultation_activity/frontend.go`, `routing.go` и
  `consultation-frontend.patch` создают общий ограничитель отправки до
  внутренних повторов Frontend. Он сохраняется в дочерних контекстах.
  Temporal пропускает клиентский backoff для помеченного Describe и разрешает
  одну отправку после маршрутизации, включая повтор при смене адреса shard.
  gRPC получает пустой буфер повторной передачи для этого RPC. Обычный
  Describe сохраняет повторы и перенаправления.
- `assigned_start.go` извлекает общий подписанный HTTP-вызов с nonce.
  Существующие операции по-прежнему генерируют случайный nonce на каждый
  запрос. Миграций и изменений SQL-ролей, публичных API, событий, контрактов
  и содержимого ответа нет. Приватный статус по-прежнему содержит один бит.
  Наблюдение доступно только в сборке `temporal_postgres_probe`.

## Ревью и границы

Два независимых read-only reviewer проверили совместимость, SQL-гонку,
проверки полномочий, pinned Temporal и gRPC. Security review выявил повтор
внутри Frontend после auth-control. Общий ограничитель создаётся до retry,
а CAS расходует попытку перед отправкой. Повторное ревью подтвердило
исправление. Новых блокирующих замечаний по изменённому коду нет.

Go-тест в `consultation-frontend.patch`, включённый в `Dockerfile`, проверяет
backoff, второй вызов при перенаправлении, повторный вход с тем же родительским
контекстом и прежнее поведение обычного Describe. Порядок установки контекста
во Frontend проверен статически. Native HANDOFF проверяет параллельные открытия
с разными действительными подписями и одним ID, одну запись PostgreSQL,
однократное подтверждение и отказ при повторном открытии. Фикстура использует
один Frontend. Физический failover и сетевой сбой непосредственно во время
передачи не моделировались.

Штатная выдача требует проверки непрерывности часов, реального failover,
согласованных тайм-аутов наблюдения и ACL, штатной ACL Policy и полного
native CONSULTATION. Перед подключением нужно проверить код ответа при
отзыве родительского назначения между локальной проверкой и открытием.
Текущий `PermissionDenied` преобразуется в dependency `503`; проекция
в этом случае закрыта. `pre-pr` и Linux CI относятся к общей приёмке группы.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Python 3.13.5, PostgreSQL 16.15,
Temporal v1.29.7. Команды выполнены в указанной рабочей копии.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-dispatch-guard infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest list `sha256:f189e48556224f6a153a1ed286c2a9c3f627f0218eee4b52d8209b790e8058ab`. |
| `docker build --target native-runtime --progress=plain -t ai-res/temporal-native:g03-consultation-dispatch-guard-disabled infra/temporal_auth_poc` | Exit 0. Go tests с `temporal_runtime` и сборка прошли. Manifest list `sha256:732f38b97870ad8f745eab482590649349ed6c0a2958da6994e90cff86c36330`. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_native_auth_control.py tests/integration/postgres/test_platform_request_nonces.py` | Exit 0, 12 passed in 53.17s. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-dispatch-guard infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 133.47s. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 16.52s. Сканер секретов — 0 находок. |
| `git diff --check`, `git apply --check` на pinned Temporal, `gofmt -l` на изменённых Go-файлах и `backend/.venv/bin/ruff check backend/tests/integration/postgres/native_handoff_scenario.py` | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-dispatch-guard-*.log`
и `/private/tmp/g03-consultation-nonce-pg.log`.
