# G03 · Завершение резерва HANDOFF после Policy DENY

**2026-12-03 · S24/S25 · IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.**
Ветка `feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
и рабочий diff `AI-RES-G02`. Remote `main` указывает на базу `a4a9e5d78f1d`.
Действуют NCP-34, DOC-055 §11, DOC-061 §6–8 и ADR-331–337.

## Реализация

- `worker_coordination.py` после финальной транзакционной проверки Policy
  связывает отмену точного не стартовавшего кандидата с сохранённым DENY.
  Отзыв grants кандидата, переход, Outbox и audit записываются атомарно.
  Исходный Worker сохраняет `RUNNING` и свой grant. После сохранённого
  DENY повтор отклоняется до обращения к Policy.
- `plan_completion.py` распознаёт точный terminal факт кандидата по
  связке tenant, Operation, Task, источника, резерва Manager и DENY.
  Свёртка требует отсутствие старта, dispatch, execution и открытого
  grant. `plan_worker_result_consumer.py` применяет ту же проверку к Task.
- `test_worker_coordination.py` проверяет штатный резерв и отказ, точечный
  отзыв, причинную ссылку, отсутствие dispatch, повтор и откат при сбое
  аудита. `test_plan_worker_result_consumer.py` проверяет Task и Operation
  с fixture QA. При неподтверждённой причинной ссылке они остаются открыты.

Применены существующие API, схемы событий, роли и переходы WorkerRun.
Новых миграций нет. Временные PostgreSQL поднимаются до действующей 0141.
Дополнительная запись в существующем audit связывает `candidateCancelledEventId`
с ID события отмены. Модельные вызовы отсутствуют.

## Проверки

Darwin 25.6.0 arm64, Docker 29.2.0, Python 3.13.5, uv 0.11.31,
PostgreSQL 16.15 и Temporal 1.29.7 для native сценария. Запуски из корня.

| Команда | Результат |
|---|---|
| `uv run --locked --directory backend pytest -q --tb=short 'tests/integration/postgres/test_worker_coordination.py::test_handoff_reserves_only_same_task_successor_and_preserves_source[policy_denied]'` | До исправления exit 1, 1 failed в 15.10 с, кандидат остался `WAITING_FOR_GATE`. С исправлением, включая пробу сбоя audit, exit 0, 1 passed, 0 skipped в 13.39 с. |
| `uv run --locked --directory backend pytest -q --tb=short tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_plan_worker_result_consumer.py -k 'handoff_reserves_only or distinguishes_denied_and_open_coordination or allow_before_concurrent_deny or policy_case'` | Exit 0, 12 passed, 57 deselected, 0 skipped в 110.21 с до усиления теста отката и прямого утверждения статуса Operation. |
| `uv run --locked --directory backend pytest -q --tb=short tests/integration/postgres/test_plan_worker_result_consumer.py -k HANDOFF` | Exit 0, 2 passed, 41 deselected, 0 skipped в 14.20 с. Проверены `COMPLETED`/`SUCCEEDED` и `READY`/`RUNNING`. Фикстура возвращает исходный QA action после тестового прогона через legacy QA подложку. |
| `uv run --locked --directory backend pytest -q --tb=short tests/integration/postgres/test_plan_worker_result_consumer.py` | Exit 0, 43 passed, 0 skipped, 175.59 с на итоговом коде и фикстурах. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-native-consultation-final python3 -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Положительный native HANDOFF, exit 0, 1 passed, 0 skipped в 136.91 с. Перенос, точная отмена источника, результат и независимый QA. Probe `sha256:79f68f9a616e5ac91b8170809cf0e36d6a9809b53222bc1757b69464b5897047`, текущие код и тесты через read-only mounts. |
| `make -j1 backend-check infra-scan-secrets` и `git diff --check` | Exit 0. Ruff, mypy 454 файла, 15 правил импортов, 0 findings в охвате сканера. |

## Независимое ревью и оставшиеся условия

Общее ECC code review и отдельное security/database review проведены
read-only в Codex. Проверены транзакционные блокировки, RLS scope,
неизменяемость DENY, сохранение ранее записанного ALLOW, последний event
кандидата, отсутствие новых полномочий и повтор. Для нового DENY при
активном источнике блокирующих CRITICAL/HIGH в проверенном срезе нет.

Ревью подтвердило ранее существовавшую гонку. Если источник отправляет
Result пока Policy отвечает, финальный допуск перестаёт видеть жизнеспособный
HANDOFF и отклоняет запись решения. Поздняя свёртка ожидает разрешённой
заявки. Также остаются архивные DENY без события отмены, тайм-аут исходной
Activity после успешной передачи и штатное подключение Worker. Сценарии
восстановления без Result и потери PRIMARY-квитанции ждут NCP-36 и NCP-37.
Полный общий `pre-pr`, Linux CI и delivery остаются до итоговой версии.
