# G03 · S24 · NCP-35 · отмена окна при уведомлении часов

**2026-12-01 · ADR-333 2i.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `clock_watch*.go` использует один неблокирующий Linux timerfd с
  `CLOCK_REALTIME`, `TFD_TIMER_ABSTIME` и `TFD_TIMER_CANCEL_ON_SET`.
  Дескриптор создаётся при первом обращении. Истечение, уведомление об
  отмене или сбой при чтении закрывают его. Следующий успешный вызов
  получает отдельное поколение. Установка недоступного таймера даёт отказ.
- `observe.go` требует реальные часы History шарда. При открытии оба
  чтения состояния таймера по разные стороны замера должны относиться
  к одному поколению. `window.go` хранит его вместе с существующей
  привязкой к попытке и владельцу. Подтверждение после замера проверяет
  то же поколение и оба дедлайна. Открытие выполнено только в Linux
  сборке probe, общий Workflow observer сохраняет совместимость.
- Тесты сверяют отказ при недоступном таймере, закрытие старых окон при
  отмене и восстановление новых окон. Модель передаёт одинаковые
  wall/monotonic интервалы до и после скачка вперёд и обратно.
  Linux-тест подтверждает постановку настоящего timerfd и получение
  уведомления об истечении. Тесты с флагом probe добавлены в существующую
  сборку PostgreSQL. Использован уже закреплённый `golang.org/x/sys`.
  Миграций и изменений SQL-ролей, API, событий и формата ответа нет.

## Ревью и границы

Два независимых read-only reviewer проверили часы закреплённого Temporal,
закрытие дескрипторов, конкурентное чтение и fail-closed. Первый запуск
Linux-теста вернул `EAGAIN` до доставки события истечения. Тест теперь
ограниченно ждёт готовности через `poll` перед чтением.

Security review оставил MEDIUM как условие активации. Ядро публикует
новое время перед уведомлением timerfd. Обработчик сравнивает текущее
смещение с сохранённым. Уведомление может задержаться, а конкурентные
изменения со совпадающими итоговыми смещениями могут остаться без
наблюдаемой отмены. Обработка resume отдельно отложена в ядре.
Системные часы Docker VM в тесте сохранялись, реальное уведомление
`ECANCELED` при изменении времени проверяется пока только моделью.
[Linux timerfd](https://man7.org/linux/man-pages/man2/timerfd_create.2.html)
[Уведомления ядра Linux](https://github.com/torvalds/linux/blob/v6.12/fs/timerfd.c#L90-L123)
[Порядок обновления часов Linux](https://github.com/torvalds/linux/blob/v6.12/kernel/time/timekeeping.c#L1366-L1375).

Штатный маршрут выключен. Для включения требуется проверка модели
часов и suspend/resume в целевой среде. Остаются реальный failover
History, штатная ACL, тайм-ауты, сквозной native CONSULTATION и общая
приёмка G03 через `pre-pr` и Linux CI.

## Проверки

macOS, Docker Linux arm64 `6.12.67-linuxkit`, Go 1.27.4,
Temporal v1.29.7. Сценарий HANDOFF использует PostgreSQL 16.15.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-clock infra/temporal_auth_poc` | Первый запуск exit 1 из-за немедленного чтения в тесте истечения. После ожидания через `poll` exit 0. Go tests и tagged build прошли. Manifest list `sha256:761e6e297fe37b3af1e8574265659050c42a7b36cc7c68c95b008938850cb177`. |
| `docker build --target native-runtime --progress=plain -t ai-res/temporal-native:g03-consultation-clock-disabled infra/temporal_auth_poc` | Exit 0. Go tests с `temporal_runtime` и сборка прошли. Manifest list `sha256:3d7856f71903ed5deb05a374fb9bd59527a3196d6b46fec48c7acf868cb1207a`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-clock infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0, 1 passed in 132.08s. Штатный ход открывает и подтверждает окно с реальным timerfd. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 15.66s. Сканер секретов — 0 находок. |
| `git diff --check` и `gofmt -l` изменённых Go-файлов | Exit 0. |

Локальные журналы находятся в `/private/tmp/g03-consultation-clock-*.log`.
