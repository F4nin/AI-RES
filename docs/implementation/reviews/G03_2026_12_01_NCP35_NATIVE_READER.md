# G03 · S24 · NCP-35 · чтение точной попытки в Temporal History

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `infra/temporal_auth_poc/consultation_activity/observe.go` берёт lease
  определённого Workflow Run, читает точный scheduled event и получает один
  признак активности. Сверяются WorkerRun, Activity type/queue, номер
  попытки, start request ID и Stamp. Отмена Workflow или Activity, пауза,
  reset, закрытие, замена и неустановленный срок дают отказ. На пути к
  положительному результату проверяется текущее владение History shard.
- Native reader использует время shard и проверяет запас до schedule-to-close,
  start-to-close и heartbeat deadline. Последняя проверка применима даже
  при задержке обработки тайм-аута. Двойники History проверяют точный lease,
  порядок проверки владельца и снятие lease, включая ошибку владельца.
- `backend/src/ai_res/application/worker_consultation_delivery.py` запрашивает
  этот запас перед финальной транзакцией. Backend мерит время от начала
  первого вызова и отклоняет выдачу при истечении интервала до или во время
  второго вызова. Исходные тайм-ауты отдельных вызовов сохранены.
  PostgreSQL-сценарий подтверждает два параметра окна и отказ при его
  истечении даже при двух положительных ответах.
- `infra/temporal_auth_poc/Dockerfile` и `.dockerignore` подключают пакет к
  тестовой сборке Temporal v1.29.7. Исходники входят в provenance сборки.

Изменился внутренний Python-порт. HTTP, события, SQL, роли и миграции
сохраняют совместимость. Go reader пока не вызывается штатным runtime.

## Ревью и условия активации

Code review и security review проверили условия дедлайнов, смену попытки,
порядок обращений к lease и полноту отрицательной фикстуры. Добавили
проверку владения shard и запас до native таймеров. Причина проверки окна:
Temporal может принять поздний heartbeat до обработки тайм-аута и
продлить дедлайн в той же попытке. [Обработка heartbeat](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/recordactivitytaskheartbeat/api.go) · [Таймеры Activity](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/workflow/timer_sequence.go) · [Проверка владельца shard](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/shard/context_impl.go)

- **HIGH до активации.** Привязать start request ID и Stamp к квитанции
  принятого старта. В стандартном task token этих полей нет. Native вызов
  должен получать источник времени, cache и проверку владельца от одного
  текущего History shard. [Принятый native start](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/api/recordactivitytaskstarted/api.go) · [Формат токена](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/proto/internal/temporal/server/api/token/v1/message.proto)
- **HIGH до активации.** Перенести измерение непрерывного окна в
  авторитетный native протокол либо доказать допустимый запас между
  native wall clock и монотонным временем Backend с учётом скачков,
  скорости часов и приостановки процесса. Преобразование интервала
  в native duration не должно округлять его вниз.
- **MEDIUM до штатной сборки.** Существующий лимит `policy_timeout_seconds`
  допускает до 30 с, heartbeat в Plan v2 равен 10 с. Требуется совместимая
  настройка интервала с запасом на те же часы и транспорт.
- Нужны штатная ACL Policy и native CONSULTATION с отказами после
  завершения, отмены, дедлайна и повторного старта. HANDOFF smoke
  проверяет соседний маршрут на пересобранном native-образе.

## Проверки

macOS. Backend Python 3.13.5, PostgreSQL 16.15 в тестовых контейнерах.
Go 1.27.4 в Linux arm64 builder, Temporal v1.29.7.

| Команда | Результат |
|---|---|
| `docker build --target builder --progress=plain -t ai-res/temporal-auth-poc-local:g03-consultation-observation infra/temporal_auth_poc` | Exit 0. Go packages `cmd/aires-auth-poc` и `service/history/api/consultationactivity` прошли. Модули и 4 lock-файла проверены. |
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-observation infra/temporal_auth_poc` | Exit 0. Собран изолированный postgres-test, manifest digest `sha256:3d02148e8135185096779ba52b7ec66ab08968900e05c5c7c35913a4f18a9433`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-observation infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0. 1 passed in 130.55s. Проверен HANDOFF. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_worker_coordination.py -k test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0. 1 passed, 22 deselected in 24.87s. Native-порт подменён двойником. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0. 2402 passed, 3 warnings in 18.82s. Сканер секретов — 0 находок. |
| `git diff --check` и `gofmt -l infra/temporal_auth_poc/consultation_activity/*.go` | Exit 0, вывод пуст. |

Полный `pre-pr` и Linux CI остаются открытыми.
