# G03 · S24 · NCP-35 · остановка и перезапуск History

**2026-12-01 · ADR-333 2o.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. G03 и S24 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Проверка

Backend открывает окно через действующий Temporal Frontend. Go-фикстура
останавливает только изолированный дочерний History-процесс и ждёт
его завершения. Подтверждение публикуется через приватный каталог
фикстуры. Python читает каталог через read-only mount и отправляет
подписанный FINISH до команды запуска. Temporal Frontend должен
вернуть `UNAVAILABLE` при недоступном History на том же адресе.

Замена запускается из того же тестового бинарника с прежним
loopback-адресом и mTLS. PostgreSQL должен сохранить новый RangeID
и отличный идентификатор владельца. Тест в пределах четырёх секунд
завершает прежнее пятиисекундное окно отрицательным ответом и
подтверждает новое окно той же активной попытки. Временно
недоступный транспорт после запуска допускает новый отдельный вызов
в том же дедлайне. Для каждого вызова Backend создаёт короткую
подпись, штатный SDK retry у observer выключен.

Compose overlay подключается только к изолированному HANDOFF.
Временный каталог создаётся пустым, Go пишет подтверждение, Python
имеет доступ только на чтение. Валидация Compose сверяет имена
сервисов, точные пути, тип и режим монтирования. Штатный runtime,
публичные API, миграции и продуктовые полномочия сохраняют прежнюю
конфигурацию.

## Ревью и границы

Независимые code review и security review проверили цикл дочернего
процесса и доказательство запроса во время остановки. Подтверждение
завершения отделено от сетевой ошибки после замечания о ложном PASS.
Первый прогон выявил временный `UNAVAILABLE` уже после записи нового
владельца. Исправлена проверка восстановления канала с тем же общим
дедлайном. Повторное ревью не выявило блокирующих замечаний.

Сценарий проверяет один History listener и действующий Frontend на
статической тестовой топологии. Рестарт полного одноузлового стека
со штатной выдачей требует целевого сквозного прогона. Для CONSULTATION
открыты отдельная ACL текста проекции и точных evidence refs,
целевая модель часов и штатное включение. Текущая WorkerInputPolicy
проверяет право Run на действие и точный Context. Нормативный NCP-35
требует дополнительно независимый допуск текста при чтении.
DELEGATED_SUBTASK ждёт доверенной привязки заявки к одобренному
PlanItem. Общая приёмка S22–S25, `pre-pr` и Linux CI открыты.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Temporal 1.29.7, PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-history-restart-final infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest list `sha256:97376e797aa43b30cf2be859c43c93c121f61240a52bfe00d2edcd67e624538c`. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 17.62s, 0 находок сканера. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 contracts-check contracts-test infra-check` | Exit 0. Шесть проверок контрактов, 82 теста, четыре конфигурации Compose без нарушений. |
| Из `backend`: `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 uv run --locked pytest -q tests/integration/postgres/test_worker_coordination.py` | Exit 0, 24 passed in 193.40s. В том числе подписанная выдача CONSULTATION с тестовыми Policy и liveness, отрицательные ACL и подготовленный DELEGATED_SUBTASK. |
| Ruff для Python-фикстуры и Compose runner, `git diff --check`, `gofmt -l` | Exit 0. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-history-restart-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Первый прогон с итоговым образом проверил остановку и восстановление History. Exit 1, 1 failed in 224.88s на последующем ожидании Manager QA. Точный повтор на том же образе, exit 0, 1 passed in 131.69s. |

Журналы начального прогона и двух прогонов итогового образа сохранены локально
в `/private/tmp/g03-consultation-history-restart-native.log`,
`/private/tmp/g03-consultation-history-restart-final-native.log` и
`/private/tmp/g03-consultation-history-restart-retry.log`.
В первом прогоне итогового образа QA дошёл до REVIEW_PENDING, а Manager
не вызывал review gateway и не записал решение до дедлайна теста.
Причина этого сбоя остаётся открытой.
