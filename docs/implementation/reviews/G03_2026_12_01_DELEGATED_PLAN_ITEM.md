# G03 · S24 · DELEGATED_SUBTASK из одобренного PlanItem

**2026-12-01 · ADR-334.** `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. Локально проверено. G03 и S24 остаются IN_PROGRESS.

- WORKING overlay API добавляет необязательный `delegatedCoordination`
  в черновик и снимок версии плана. Backend проверяет точный Run,
  запрос и Epic в tenant, вычисляет исходную Task и включает эти данные
  в хеш одобряемой версии. У старых планов прежняя форма и хеш.
- Штатный Manager материализует Task под `ai_res_platform_api`.
  Producer подготавливает Run, grant и бюджет. Manager preflight
  ждёт готового кандидата до вызова модели. Gate требует точную
  резервацию. Dispatch публикуется отдельным шагом после допуска Policy.
- Миграций и изменений SQL-ролей нет. План читается по `plan.read`
  и `worker_run.read` для источников. Публичный `POST /tasks` оставляет
  делегированные элементы назначенному Manager.
- Независимые ECC code review и security review проверили SQL-права,
  совместимость, точную резервацию, изоляцию типов и tenant, preflight
  и Gate. Исправлены доступ роли материализации, допуск других типов
  координации и пропуск кандидата при раннем notice.

## Проверки

macOS, Docker Linux arm64, PostgreSQL 16, Python 3.13.
При запуске использованы `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1`.

| Команда | Результат |
|---|---|
| `make -j1 pre-push-fast contracts-check contracts-test infra-scan-secrets` | Exit 0. Итоговый быстрый набор 2402 passed, 3 warnings in 15.67s. Контракты 82 passed in 9.83s, сканер 0 finding(s). |
| Из `backend`, `uv run --locked pytest -q -x tests/integration/postgres/test_worker_coordination.py::test_delegated_subtask_stages_and_reserves_only_the_approved_request` | Exit 0, 1 passed in 10.75s. Ранняя заявка, точная резервация, отказ другой заявке и CONSULTATION, READY и единственная публикация после Policy. |
| Из `backend`, `uv run --locked pytest -q -x tests/integration/postgres/test_planning_http.py` | Exit 0, 6 passed in 9.68s. Отказ неизвестному origin и входному `sourceTaskId`. |
| Из `backend`, `uv run --locked pytest -q -x tests/integration/postgres/test_worker_coordination.py tests/integration/postgres/test_planning_http.py tests/integration/postgres/test_plan_primary_producer.py tests/integration/postgres/test_plan_execution.py tests/integration/postgres/test_platform_manager_commands.py` | Exit 0, 80 passed in 233.65s. Выполнено до последних проверок preflight и причины ожидания. |
| Из `backend`, `uv run --locked pytest -q -x tests/integration/postgres/test_worker_coordination.py::test_delegated_subtask_stages_and_reserves_only_the_approved_request tests/integration/postgres/test_worker_coordination.py::test_configured_target_plan_gate_and_signed_coordination_input` | Exit 0, 3 passed in 41.97s на итоговом коде. |
| `git diff --check` | Exit 0. |

CONSULTATION по NCP-35 ждёт отдельного актуального допуска к тексту и
версии каждой ссылки. Действующий допуск WorkerRun и подписанный выбор
Manager проверяют собственные границы. Штатная выдача остаётся выключенной.
Целевой native CONSULTATION, полный `pre-pr` и Linux CI остаются открыты.
