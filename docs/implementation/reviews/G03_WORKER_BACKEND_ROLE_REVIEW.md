# G03 — ревью отдельной Backend-роли Worker Platform API

**2026-11-24 · read-only, blind-first.** Ветка `feat/g03-worker-execution`,
HEAD `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`. Независимое ревью
по ECC `security-reviewer` и `database-reviewer` охватило provisioning,
0062, nonce store, SQL-аудиты и PostgreSQL тесты.

| Finding | Исправление и повторная проверка |
|---|---|
| При ожидании уникального индекса credential мог истечь до вставки | 0062 повторно сравнивает срок с часами PostgreSQL. Тест двух сессий ждёт реальной блокировки, освобождает её после expiry и получает отказ. |
| Обновление работающего стека зависело от созданной заранее роли | `make migrate` запускает provisioning перед миграцией и пересобирает её образ. Проверен порядок команд, PostgreSQL update проверен на отдельном Testcontainers. |
| Аудит мог пропустить эффективное право через наследование Worker-группы | Добавлены обратный membership, проверка точного EXECUTE и режима NOLOGIN для группы. Тест намеренно выдаёт Manager наследуемое членство и проверяет отчёт аудита. |

Повторное независимое ревью подтвердило исправления. Проверенный scope
ограничен Backend-ролью и Worker nonce. Runtime-проверки выполнены
исполнителем и приведены в [отчёте S23](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md).
