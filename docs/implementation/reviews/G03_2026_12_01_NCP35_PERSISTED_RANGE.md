# G03 · S24 · NCP-35 · сверка range прежнего владельца

**2026-12-01 · ADR-333 2m.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. G03 и S24 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Исправление

В закреплённом Temporal 1.29.7 общий SQL `AssertShardOwnership`
возвращает успех без чтения. Бывший владелец шарда может ещё иметь
локальную копию Workflow и старое открытое окно. Приватный History путь
помечает вызов внутри процесса. SQL переиспользует `readLockShard`
и под `FOR SHARE` сравнивает точный `RangeID`. Сверка следует за
замером времени и выполняется под Workflow lease. Совпадение
сохранённого RangeID подтверждает владение на момент проверки.

Маркер устанавливается после допуска приватного маршрута. Обычный
SQL путь сохраняет прежнюю совместимость. Приватная проверка передаёт
контекст вызова в PostgreSQL. Отмена и временный сбой возвращают отказ
без изменения жизненного цикла шарда. Только подтверждённое расхождение
RangeID передаётся существующему обработчику потери владения.
Миграций и изменений API, формата ответа, ролей и полномочий нет.

## Ревью и границы

Независимые code review и security review нашли влияние временного
сбоя чтения на обработку штатных операций. Исправлены запуск повторного
захвата шарда при временной ошибке, а также искусственное продление
контекста SQL-чтения. Повторное ревью не выявило блокирующих замечаний.

Native тест обращается к прежнему адресу после принудительной передачи
шарда ещё до истечения окна. Требуется типизированный `ShardOwnershipLost`.
Новый адрес отклоняет старое окно и подтверждает свежую пару для той же
живой попытки. Прогон проверяет прямые mTLS History RPC между двумя
процессами со статическими адресами. Автоматический маршрут Frontend,
часы целевой среды, штатная ACL и сквозной CONSULTATION остаются открытыми.
Условия закрытия для DELEGATED_SUBTASK включают точную доверенную привязку
заявки к одобренному PlanItem. Общие `pre-pr` и Linux CI относятся
к приёмке группы.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Temporal 1.29.7, PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-persisted-range-bounded infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest list `sha256:b9aec33ec97d3718980c165240c29041e5fd16b1e8bbdc2fd9aba2b1c98620dc`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-persisted-range-bounded infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 131.22s. Прежний владелец вернул `ShardOwnershipLost`, новый подтвердил свежее окно. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 17.38s. Сканер секретов — 0 находок. |
| `git diff --check`, `gofmt -l` и `git apply --check` на закреплённых исходниках | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-persisted-range-*.log`.
