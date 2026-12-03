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

Уточнены два fixture cleanup в тестах PostgreSQL и стабильный набор UUID
для проверки G-154. Вызов `dispose()` перенесён в `finally`. Это проверено
на поддерживаемых сценариях. Общий анализ межтестовой изоляции остаётся
частью более широкого прогона PostgreSQL. Independent ECC code review в
Codex проверило правила отбора, сохранение job `backend`, перенос native
и остальные обязательные проверки. Замечание по пустому списку закрыто.

Точный Linux CI на новой ветке требуется для подтверждения скорости.
В качестве базовой линии сохраняются время job, длительность cold/warm
setup, полный набор node ID и counts passed/failed/skipped. Пилот `xdist`
на G03 выполняется в отдельном окружении и не определяет результат gates.
