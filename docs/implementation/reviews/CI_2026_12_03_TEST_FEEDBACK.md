# Ускорение обратной связи тестов

**2026-12-03 · `chore/test-feedback-speed`, база `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.**

Backend jobs разделены в отдельном worktree. `backend` требует успеха
всех параллельных jobs. Статические проверки, PostgreSQL, Bifrost, native
Temporal, аудит зависимостей и блокирующий scan сохранены. Изменений
продуктового API, контрактов, БД и ролей нет.

| Проверка | Результат |
|---|---|
| Исторический Linux CI `45367401642` | `backend` 32 мин 51 с, из них pytest 23 мин 35 с. Две Bifrost-подготовки заняли 323.81 и 258.72 с. |
| `PYTEST_ADDOPTS=--collect-only make backend-test`, затем `backend-test-core` и `backend-test-bifrost` | 3 423 всего, 3 343 Core и 80 Bifrost. Равенство множеств node ID, 0 потерянных и 0 пересечения. |
| `make backend-test-bifrost BIFROST_TESTS=` | Ожидаемый exit 2 до pytest. |
| `actionlint .github/workflows/ci.yml`, Ruff для трёх файлов, `git diff --check` | Exit 0. |
| `pytest -n 0` и `pytest -n 2 --dist loadfile` с тремя файлами G-153/G-154 | Одни и те же 57 passed. Последовательно 12.24 с, 2 процесса 18.10 с, оба exit 0. Временный pytest-xdist 3.8.0, lock проекта сохранён. |
| `make pre-push-fast`, `make infra-scan-secrets` | 1 984 passed за 20.03 с, статические проверки прошли, scanner 0 находок. |
| Две Bifrost-проверки с уже собранными образами | 2 passed за 64.92 с. Setup 53.21 с и 7.65 с. Тёплый Docker Desktop и холодный Linux CI измерялись в разных средах. |
| Пилот транспорта Bifrost cache | `docker image save` и `gzip -1`, 175 555 347 байт за 4.48 с локально. `gzip -t` и manifest подтверждают ровно два тега, вычисленных из закреплённых входов тестовых сборок. Загрузка и восстановление архива через кеш GitHub не измерялись. |
| PostgreSQL G03, `pytest-xdist -n 0` и `-n 2 --dist loadfile` | Те же 75 node ID, 75 passed, 0 skipped и 0 errors в каждом прогоне. Pytest 427.45 с и 240.03 с, сокращение на 43.8%. Замер на `96647370e09` с рабочим G03 diff, Python 3.13.5, pytest 9.2.0, Docker Desktop. |
| Linux CI ветки ускорения, `eecb1db3635d80230ba4e0055fcda0f170560489` | Core 7:09, 3 339 passed и 4 skipped, dependency audit чист. Native 7:29, шесть сценариев прошли, blocking scan 0 находок. Bifrost 11:45, 80 passed. Все три запущены в одну секунду. Агрегат `backend` прошёл через 11:52 после старта. Контракты прошли. [CI](https://github.com/F4nin/AI-RES/actions/runs/47175164539) · [Контракты](https://github.com/F4nin/AI-RES/actions/runs/47175164502). |

Уточнены два fixture cleanup в тестах PostgreSQL и стабильный набор UUID
для проверки G-154. Вызов `dispose()` перенесён в `finally`. Это проверено
на поддерживаемых сценариях. Общий анализ межтестовой изоляции остаётся
частью более широкого прогона PostgreSQL. Independent ECC code review в
Codex проверило правила отбора, сохранение job `backend`, перенос native
и остальные обязательные проверки. Замечание по пустому списку закрыто.

Локальный пилот `xdist` проведён с временным окружением и overlay
`pytest-xdist==3.8.0`. По два процесса полезны для проверенного тяжёлого
набора. Короткий набор быстрее последовательно. Продолжительность всего
`pre-pr` по выборке не оценивалась. В обязательных jobs сохраняется
последовательный pytest согласно ADR-119 до отдельного сравнения xdist на
Linux CI. В двух замерах Linux CI backend-критический путь сократился с
32:51 до 11:52 при полном составе тестов. Результат CI целиком имеет статус
failure. `infra-static` отклонил два registry digest Go и Python на базовом
`main`. `infra-runtime` отклонил существующие образы после SBOM/Trivy.
Блокирующие задания сохранены. Слияние ветки ожидает обновления образов и
зелёного CI по актуальной базе.

Локальные команды сравнения выполнялись в worktree G03 с префиксом
`uv run --locked --directory backend --with pytest-xdist==3.8.0`. После
префикса запускались `pytest -q -n 0` и `pytest -q -n 2 --dist loadfile`
на одном и том же списке. Каждый прогон сохранял JUnit XML и времена
setup/call/teardown. Набор:

- `tests/integration/postgres/test_worker_coordination.py`
- `tests/integration/postgres/test_native_auth_control.py`
- `tests/integration/postgres/test_worker_execution_host.py`
- `tests/integration/postgres/test_assigned_worker_model_budget.py`
