# G03 · S24 · NCP-35 · перенос lease между History-процессами

**2026-12-01 · ADR-333 2k.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Проверенное поведение

- `infra/temporal_auth_poc/postgres_probe_test.go` запускает отдельный
  History-процесс из того же tagged тестового executable. Проведена
  проверка профиля изолированного Compose HANDOFF. History доступен
  на втором IPv4 loopback-адресе. Прямые RPC используют прежний
  internode mTLS и общую PostgreSQL фикстуры. Процесс подготавливается
  до запуска основного сервера, и фикстура ждёт его реальной записи
  владельца в PostgreSQL.
- Основной процесс принимает Worker Activity. Тест сначала повторяет
  контроль смены RangeID в том же процессе, затем открывает отдельное
  окно перед принудительной передачей. Второй процесс освобождает
  свой устаревший контекст, получает новый lease и записывает в
  PostgreSQL свой адрес владельца и увеличенный RangeID.
- До исходного дедлайна новый владелец отклоняет подтверждение старого
  окна и подтверждает свежую пару для той же активной попытки.
  Ошибка RPC, неверная форма ответа, неверный владелец, отсутствие
  роста RangeID и истечение старого окна приводят к падению теста.
  Затем дочерний процесс завершается, и основной History вновь
  подтверждает, что исходная попытка активна. HANDOFF продолжается.
- Срез затрагивает тестовый код. API, контракты, форматы ответов,
  миграции и продуктовые полномочия сохраняют прежнюю конфигурацию.

## Ревью и границы

Два независимых read-only reviewer проверили жизненный цикл процесса,
изоляцию запуска, TLS, привязку к владельцу и контрольные наблюдения.
Блокирующих замечаний по изменённому коду нет.

Тест проверяет принудительную передачу lease двум реальным
OS-процессам в одном контейнере с прямыми History RPC и статическим
membership. Автоматический failover, обновление адреса в Frontend
через динамический membership, сетевая партиция и запрос к прежнему
владельцу во время владения вторым остаются открытыми. Штатная выдача
также требует проверки модели часов и suspend/resume в целевом
окружении, штатной ACL, тайм-аутов и сквозного native CONSULTATION.
Общие `pre-pr` и Linux CI относятся к приёмке группы.

## Проверки

macOS, Docker Linux arm64 `6.12.67-linuxkit`, Go 1.27.4,
Temporal v1.29.7, PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-history-peer infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest list `sha256:a32e013d351c0030d08aa483fe0af6c98d063c8549a2b613b2e4890f8088083c`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-history-peer infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Первый запуск exit 1, 1 failed in 100.60s. Передача шарда и возврат основному процессу прошли. Сценарий позже упал на проверке пары `INDEPENDENT_REVIEW` / `RESULT_SUBMITTED`. Причина расхождения не установлена. Повтор на том же образе и diff exit 0, 1 passed in 134.56s. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 16.03s. Сканер секретов — 0 находок. |
| `git diff --check` и `gofmt -l infra/temporal_auth_poc/postgres_probe_test.go` | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-history-peer-*.log`.
