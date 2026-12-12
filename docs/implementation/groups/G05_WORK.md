# G05 — Управляемые требования и Baseline

**Дата старта:** 2026-12-12. **Статус:** IN_PROGRESS (только S26). **Фаза:** план S26.

Владелец поручил идти по группам последовательно. G04 доставляется в
[PR #43](https://github.com/F4nin/AI-RES/pull/43) и ещё не влита, поэтому
S28 и S29 не DONE. По карте групп это блокирует S30, а S31 ждёт S30.
Стартовать можно только S26, ему нужен лишь S25 (DONE в G03).

Worktree `../AI-RES-G05`, ветка `feat/g05-s26-requirements`, база
`origin/main` `e6ae45b`. Работа G04 не затрагивается.

| Этап | Зависимости | Состояние |
|---|---|---|
| S26 — lifecycle требований, approvals, decisions | S25 DONE | IN_PROGRESS |
| S30 — source change, traceability, Impact | S28, S29, S25 | ждёт слияния G04 |
| S31 — Artifact, Change Request, Baseline | S30, S26 | ждёт S30 |

## Что уже есть в `main` для S26

- Таблицы `requirements.requirement_versions` (статусы EXTRACTED, CANDIDATE,
  CONFIRMED, APPROVED, IN_BASELINE, SUPERSEDED, REJECTED), `governance.approvals`
  (insert-only, решение человека на точную версию), схема `decisions.*`
  (decisions, assumptions, risks, issues, unknowns, hypotheses, conflicts).
- Триггер БД: версия становится APPROVED только при существующем APPROVED
  approval человека на эту версию; решение о версии в статусе REJECTED,
  SUPERSEDED или ARCHIVED не записывается.
- `RequirementRepository.confirm`, `record_approval`, `mark_approved`:
  репозиторные операции без HTTP-команд.
- Публичные `registerRequirementCandidate` и `proposeRequirementVersion`.
  Они создают только CANDIDATE.
- Общий механизм решений человека `platform/human_approval.py`:
  `require_human_approver` и `require_approval_binding` с запретом
  самоутверждения. Его же используют решения по Plan и Manager Proposal.

## План срезов S26

1. **Срез A — подтверждение и решение по версии требования.** Контракт в
   `contracts/openapi/extensions/` (WORKING) до handler по ADR-009/038; команды
   confirm и decide над точной `RequirementVersion`, не через PATCH статуса;
   действия Policy по образцу `plan.decide` (`humanOnly`); `If-Match` по
   `row_version` требования (устаревший — 412); версия должна быть текущей
   (иначе 409); `Idempotency-Key`; approval и смена статуса, событие и Outbox в
   одной транзакции. Worker, Manager и сервисные идентичности не могут
   утверждать. Разделение автора и утверждающего через существующий
   `excluded_approver` (OD-14 остаётся открытым, значения не придумываются).
2. **Срез B — типизированные Decision, Assumption, Risk, Issue, Unknown,
   Hypothesis, Conflict.** Отдельные сервисы и команды, не общая таблица заметок
   (DOC-051). Количественная калибровка рисков и матрица полномочий организации
   — WORKING, числовые пороги не вводятся.
3. **Срез C — качество, конфликты и автономность низкого риска (ADR-029).**
   Только детерминированные проверки и разрешение, которое уже делегировано
   правилом; средний и высокий риск остаются за человеком. Неизвестный тип
   требования остаётся UNKNOWN.

Обязательные тесты этапа: Worker и Manager не могут APPROVE; устаревшая версия
даёт 412 или 409; неизвестный тип требования остаётся UNKNOWN; нарушение
разделения обязанностей отклоняется. Плюс cross-project IDOR без раскрытия
существования, повтор по `Idempotency-Key` без дубля approval, терминальная
версия не открывается заново.

## Открытые вопросы

- OD-14: словарь статусов и политика разделения автора и утверждающего для
  правил и артефактов. Для S26 используется существующий флаг
  `require_separation`, новое значение по умолчанию не вводится.
- Семантика «утверждено» для требования внутри Baseline принадлежит S31.
  S26 не включает версии в Baseline.

## Прогресс 2026-12-12

- Срез A (решение человека по версии требования): реализован, review пройдено, отчёт [S26](../increments/S26_requirements_lifecycle_REPORT.md).
- Срез B (Decision, Assumption, Risk): реализован, review пройдено, отчёт [срез B](../increments/S26_requirements_lifecycle_REPORT_B.md).
- B2 частично: Unknown и Hypothesis реализованы; Issue и Conflict ждут решений владельца (словарь статусов Issue, реестр типов ссылок).
- Чтение требований: `GET /requirements/{id}` (ETag) и `GET /requirement-versions/{id}` (статус, isCurrent) реализованы и проверены в `test_read_api.py` (156 passed).
- Чтение типизированных объектов (5 видов, list и get с ETag): реализовано, действие `uncertainty.read` добавлено в политику (WORKING, роли как у `requirement.read`, версия `2026-12-12.3`). Полный набор полей в ответе и роли `uncertainty.read` (как у `requirement.read`) подтверждены владельцем 2026-12-12.
- Остаётся: события для типизированных объектов, срез C, Linux CI, решения владельца из отчётов.
- Локально проверено только затронутое (2621 теста, контракты). Полный backend и CI на этом дереве не запускались.
