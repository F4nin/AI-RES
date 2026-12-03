# G03 · S24 · NCP-35 · повторное получение History shard

**2026-12-01 · ADR-333 2j.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Проверенное поведение

`infra/temporal_auth_poc/postgres_probe_test.go` один раз в native HANDOFF
проверяет смену RangeID до выдачи первого Worker-токена. Тест использует
существующий тестовый internode mTLS и тот же приватный запрос History.

1. Прочитать исходный сохранённый RangeID. Открыть окно активной попытки
   и сверить сохранённое поколение повторно.
2. Вызвать `CloseShard` на точном шарде. Новое открытие для той же
   Activity должно получить положительный ответ. Оно заставляет History
   получить shard заново. Сохранённый RangeID должен увеличиться.
3. Подтверждение старого окна должно вернуть явное отрицание. Подтверждение
   нового окна должно вернуть положительный ответ. Вся последовательность
   должна уложиться в дедлайн, измеренный от момента до первого открытия.

Новый код компилируется в tagged тестовый бинарник. Использованы ранее
доступные локальные admin RPC и сертификаты фикстуры. Изменения затрагивают
только тестовый код. API, контракты, миграции, роли и продуктовые
разрешения сохраняют прежнюю конфигурацию.

## Ревью и границы

Два независимых read-only reviewer проверили область тестового admin RPC,
привязку к реальному сохранённому RangeID, дедлайн и контрольное окно.
Блокирующих замечаний по изменённому коду нет. Ошибка RPC, неверная форма
ответа, неактивная попытка или истечение окна проваливают тест.

Тест охватывает повторное получение шарда одним действующим процессом с
тем же приватным реестром окон. Однобитный ответ подтверждает отказ,
причина определяется только отдельной unit-проверкой RangeID в
`consultation_activity/window_test.go`. Передача владения между двумя
процессами, перезапуск, подтверждение модели целевых часов и suspend/resume
остаются открытыми. Штатный CONSULTATION остаётся закрытым до этих
проверок, штатного ACL и сквозной приёмки. Общие `pre-pr` и Linux CI
относятся к приёмке группы.

## Проверки

macOS, Docker Linux arm64 `6.12.67-linuxkit`, Go 1.27.4,
Temporal v1.29.7, PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-shard-range infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest list `sha256:bcdc6581c3e315e59373c585cdbbd4c845d1d0e63cba9c24d5ccc2123d6141e0`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-shard-range infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 136.26s. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 16.00s. Сканер секретов — 0 находок. |
| `git diff --check` и `gofmt -l infra/temporal_auth_poc/postgres_probe_test.go` | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-shard-range-*.log`.
