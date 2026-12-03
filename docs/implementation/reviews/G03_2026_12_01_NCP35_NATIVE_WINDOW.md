# G03 · S24 · NCP-35 · одноразовое окно History

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- Backend выдаёт новый UUID каждому чтению CONSULTATION и подписывает
  его для двух наблюдений. Первый вызов передаёт требуемый интервал,
  второй подтверждает тот же UUID после локальной ACL/grant проверки.
  Backend сохраняет собственную монотонную границу раскрытия.
- Frontend требует подписанный `windowId` и передаёт в History
  SHA-256 связки assignment/digest. History связывает окно с этой
  квитанцией, точным Workflow Run/Activity start и поколением
  владельца shard под той же блокировкой Workflow. Переход поколения,
  включая обновление диапазона у того же владельца, даёт отказ.
- `consultation_activity/window.go` сохраняет верхние границы по
  монотонным и настенным часам History. Серверный интервал закрепляется
  первым положительным чтением. Поздний heartbeat и повтор открытия
  не продлевают его в том же процессе. Второй вызов одновременно
  перепроверяет текущее состояние и использует окно однократно.
- Тестовый реестр ограничен 1024 записями. Идентификатор удерживается
  до истечения максимального Backend-интервала даже после подтверждения,
  поэтому повтор открытия в том же процессе не оживляет окно.
  Переполнение даёт отказ. Изменён только частный формат наблюдения,
  оба наблюдения по-прежнему возвращают один признак. Публичные
  контракты, БД, роли и миграции сохраняют совместимость.

## Ревью и границы

Независимые read-only code review и security review проверили привязку
к поколению, однократное подтверждение, сроки, ограничение памяти и wire.
Для одного процесса подтверждены отказ по несовпадающей квитанции,
новому диапазону, истечению и повтору. Native HANDOFF проверяет
отказ без открытия, успешную пару, дубликаты, истечение, чужой
start/ключ/mTLS и закрытие Activity.

**Условия штатной активации остаются открытыми.** Таблица локальна
History-процессу. Перенос/рестарт без повторного открытия лишает
второй вызов окна. Повтор первого подписанного запроса после переноса
может создать запись в новом процессе, поэтому требуется общая защита
от повторов или механизм привязки подтверждения к первоначальному
владельцу. Сравнение двух показаний часов не обнаруживает скачок
настенных часов вперёд и обратно между обращениями. Для штатного допуска
нужны проверенная гарантия часов на весь интервал либо необратимый
признак истечения. Возможность повторно использовать старый подписанный
запрос после очистки локальной отметки при сбое wall TTL входит в эту
границу. Штатный runtime продолжает отклонять специальные запросы.

Остаются согласование тайм-аутов наблюдения и ACL, штатная ACL Policy и
сквозной native CONSULTATION. Прогон HANDOFF использует тестовый Gateway
и проверяет только транспорт и факты Activity.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Python 3.13.5, PostgreSQL 16.15,
Temporal v1.29.7.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-window infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest digest `sha256:ec770583952f5a736c664b864dccc67186ac4f10b14f7bfd03a52568906805a5`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-window infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Первый запуск exit 1, 1 failed in 221.41s. Проверки окна прошли, затем Manager не записал QA review. Повтор на том же образе и diff exit 0, 1 passed in 134.28s. Причина первого сбоя не подтверждена. |
| `cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/integration/postgres/test_worker_coordination.py -k test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0, 2 passed, 22 deselected in 39.56s. Activity observer подменён двойником. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 20.15s. Сканер секретов — 0 находок. |
| `git diff --check` и `gofmt -l infra/temporal_auth_poc/consultation_activity/*.go` | Exit 0. |

Общие `pre-pr` и Linux CI остаются открытыми.
