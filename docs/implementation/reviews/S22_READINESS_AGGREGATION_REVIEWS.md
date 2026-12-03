# G03 · независимое review текущих срезов S22 и S23

## ADR-209 · сохранённая оценка READY

`readiness_review` независимо проверил миграцию, RLS, ACL, append-only,
блокировки Task и Run, порядок загрузки вердиктов и совместимость Plan v1.
Замечание LOW к содержимому полей хеша закрыто проверкой точного формата
SHA-256 при записи и загрузке. Сохранение прежнего `COMPLETED/READY` и
отказ от новой lease Plan v2 без снимка подтверждены раздельными тестами
PostgreSQL. Открытых блокирующих замечаний к срезу нет. Живой producer
Rules, Tools, Runtime и Manager assessment остаётся предметом интеграции.

**2026-11-24.** База `a4a9e5d78f1d058e8448c27c6d7458b6477135b4`.
Ревьюеры читали код, тесты и contracts независимо, с ограничением read-only.
Изменения после каждой проверки проверены основным исполнителем.

| Область | Вывод и исправление |
|---|---|
| Агрегация и модель результата | Точный тип и enum-checks закрывают повреждённый вход. Статус вычисляется из outcome. Семантический verdict выводится из оценки, привязанной к Run, Task, Plan, Context, policy и evidence. |
| SQL, порядок и история | Запись READY требует полного набора согласованных checks. WorkerRun блокируется при проверке номера оценки. События, указатель, проверки и аудит в одной UoW. GET проверяет ACL и RLS. |
| Контракты | Старые сообщения сравниваются с v1.6. История сохраняет legacy JSON, отдельно согласует error representation и приоритеты Accept. Pending writes передают task identity и порядок. |
| Lease и backward compatibility | HIGH первоначального review по обходу через отсутствующий event stream исправлен. Новый первый старт требует действующую lease и hash независимо от потока. Совместимость привязана к реальной паре Run/evaluation, записанной на момент миграции. Legacy EVALUATOR_ERROR сохраняется, новый INSERT проходит guard. |
| Результат и history | HIGH по неподтверждённым ссылкам исправлен проверкой схемы, scoped evidence, target/version/payload и точной evaluation. Unexpected Activity errors переходят в фиксированную Temporal failure. |

Ревью охватывает агрегатор, snapshot, запись/чтение, lease, output binding,
ar2 и отдельные компоненты Runtime. Приёмка полной группы требует продолжить
review с активной transport composition, PostgreSQL checkpoint broker,
current assignment/grant/nonce, ACL источниками и отменой.
