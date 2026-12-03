# G03 · S24 · NCP-35 · повторное наблюдение через Temporal Frontend

**2026-12-01 · ADR-333 2n.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. G03 и S24 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Проверенное поведение

Тестовый Backend использует существующий `TemporalConsultationObserver`,
ключ и mTLS. Веб-интерфейс в сценарии не участвует. `postgres_probe_test.go`
подставляет статическому History resolver два заранее объявленных loopback
адреса через существующий тестовый бинарник. Контролируемый переход
задаётся двумя фиксированными файлами в каталоге фикстуры. Go fixture
выгружает прежний контекст целевого шарда перед обновлением lookup.
После публикации наблюдение в целевом процессе подхватывает новый lease.

Python fixture видит точный новый `RangeID` и владельца в
Temporal PostgreSQL. До исходного дедлайна через тот же Frontend
старое окно возвращает отрицание, повтор открытия отклоняется
постоянным nonce, свежее окно открывается и подтверждается.
При возврате проверяется новый RangeID исходного адреса и ещё одна
положительная пара через тот же Frontend. Heartbeat приостановлен
на время этой последовательности. Изменения относятся к тестовой
композиции. Миграций и изменений API, mTLS-доверия и действующих
полномочий этот diff не добавляет.

## Ревью и границы

Независимые code review и security review проверили изоляцию фикстуры
и выявили гонку между публикацией маршрута и CloseShard. Выгрузка
цели перенесена до публикации. Подтверждение маршрута теперь требует
совпадения сохранённого владельца, увеличенного RangeID, свежей
положительной пары и стабильности поколения в каждом направлении.
Повторное ревью не выявило блокирующих замечаний.

Сценарий проверяет новые подписанные запросы через реальный Frontend
после управляемого изменения lookup в одношардовой фикстуре. Динамическая
сходимость membership, автоматическое обнаружение отказов и судьба
уже отправленного RPC остаются за пределами этого прогона.
DOC-015 §11.7 определяет текущий Compose MVP как одноузловой.
В этой топологии целевая проверка восстановления относится к рестарту
и закрытому отказу, а проверка автоматической HA-топологии относится
к её отдельной активации. Часы целевой среды, штатный ACL и сквозной
native CONSULTATION остаются открытыми. Общие `pre-pr` и Linux CI
относятся к приёмке группы.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Temporal 1.29.7 и PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-frontend-route-final infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest list `sha256:a0a04d712d4823b10a8e28484313276c3d2492e5ea0760ff3913a562a751f203`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-frontend-route-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 131.66s. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 18.11s, 0 находок сканера. |
| Ruff для обновлённых Python-фикстур, `git diff --check`, `gofmt -l`, `git apply --check` | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-frontend-route-*.log`.
