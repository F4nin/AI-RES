# G03 · bounded reviews checkpoint · 2026-11-27

## ADR-288 · S25 · rework Gate и первый вход

Проверен рабочий diff ветки `feat/g03-worker-execution` на HEAD
`96647370e090bf4ffba5319b6c84a844e8b90e9c`. Независимые Codex
reviewers работали read-only. `task_completion_review` оценил
SQL lineage, Policy и повторную сверку Gate/lease/start.
`qa_review_projection` проверил scope фонового сканера, повтор
после ошибок и тестовое покрытие.

| Findings | Исправление и повторная сверка |
|---|---|
| HIGH. Tenant/namespace scanner мог подготовить rework соседнего PlanItem с бюджетом текущего host. | Host передаёт PlanAcceptanceBinding. Выборка сверяет PlanVersion/hash/PlanItem, транзакция подготовки повторяет сверку и проверяет критерии до durable эффектов. Внутренний producer требует привязку для rework. |
| MEDIUM. Таймаут всего page мог оставить cursor перед кандидатом, который повторяет ошибку. | Выполнение кандидата ограничено по времени. Ошибка выбранного кандидата продвигает cursor. В тесте с внедрённым таймаутом следующая выборка начинается после его позиции. |

Повторное review подтвердило устранение findings, новых CRITICAL/HIGH
не выявило. Покрытие ограничено configured host и действующей
контрактной поверхностью. Регрессионные команды записаны в S25.

**Scope:** рабочий G03 diff ветки `feat/g03-worker-execution` поверх
`a4a9e5d78f1d058e8448c27c6d7458b6477135b4`; ADR-277–283.
Это журнал отдельных независимых проверок в цикле разработки, **не финальный G7**
всего накопленного diff и не evidence VERIFIED. Read-only review выполнялось отдельно
от реализации проверяемой части; последующие исправления и тесты — авторами/root.

## Роли и границы независимости

| Агент | Независимый scope | Исключённое собственное авторство |
|---|---|---|
| model_fence_review | Ранний model lifecycle fence; позднее receipt controller/result consumer, API glue0123 и0124, QA execution retry | Собственные Manager controller/content integration/client recovery/native изменения |
| completeness_source | Content admission/prompt/ledger; PRIMARY/QA listener Host root | Собственные completeness/QA producer/QA execution/client/reasoner части |
| gate_sources_plan | NCP31 canonical/native/API/0123 и forward QA envelope0124 | Собственные authority/content/receipt/consumer модули |

ECC code/backend/database/security/TDD/LLM инструкции использовались как прочитанные
checklist и ограниченные задания доступным Codex агентам, не как якобы запущенные
Claude slash commands. Общая интеграция и окончательное решение по findings — root.

## Находки и исправления

| Severity | Evidence / влияние | Исправление / проверка |
|---|---|---|
| HIGH | API роль не имеет требуемого прямого FOR SHARE над model profile | Узкая SELECT-only security-definer lock function0119, права/конкуренция проверены; model-targeted71PG |
| MEDIUM | OUTPUT принимал отсутствие approved expected_output | Exact mapping + непустой approved expected_output; gate source/acceptance PG |
| MEDIUM | Unicode secret detection / byte bound review hash | Unicode scan до экспорта, byte-bound exact hash projection; Manager18PG и content66PG |
| MEDIUM | Deterministic RISK refusal терял Gate outcome | Ожидаемый отказ сохраняет BLOCKED; storage/conflicts не маскируются; risk12PG |
| MEDIUM | Rules/QA/model могли измениться между source UoW и final start | Transactional callback и согласованный порядок locks; start8PG и combined59PG |
| MEDIUM | QA receipt получал DOC091404 и прерывал Workflow | Exact read-after-findings, QA opinion запрещён; review18PG |
| MEDIUM | Pending Manager review останавливался после15мин | Unpaid polling живёт при pending receipt;7Temporal/8unit |
| MEDIUM | COMPLETENESS versionId не принадлежит указанному root | Tenant-scoped exact version/root binding, real RED→24PG GREEN |
| MEDIUM | QA BLOCKED/EVALUATOR_ERROR возвращали старый Gate без retry | Явный previous evaluation ID и разделение explicit BLOCKED/technical retry; QA execution12PG |
| MEDIUM | Host и QA consumer могли использовать разные output catalogs | Constructor требует тот же экземпляр catalog; real RED `/private/tmp/g03-worker-host-red.log`; GREEN3PG,18.11s в `/private/tmp/g03-worker-host-green.log` |

Дополнительные integration дефекты: configured QA runtimeProfileVersion отвергался
старой SQL envelope формой — forward migration0124, отсутствующий/чужой профиль
отклоняется; потеря Temporal receipt после commit Result закрыта **утверждённым**
NCP-31A, без расширения permission по инициативе reviewer.

Финальный bounded read-only review receipt/consumer/API0123/0124 не нашёл иных
подтверждённых CRITICAL/HIGH/MEDIUM. Review NCP31/native/canonical также без новых
C/H/M. QA retry MEDIUM исправлен отдельным автором и проверен regression; Host
catalog finding исправлен root, 3PG GREEN; reviewer подтвердил отсутствие других
C/H/M в bounded Host/listener scope. Scoped Ruff/mypy PASS: `/private/tmp/g03-worker-host-ruff.log`,
`/private/tmp/g03-worker-host-mypy.log`. Полного независимого повторного G7 всех новых
авторских модулей не было: требуется при общей приёмке G03.

## Проверки и ограничения

[Общий checkpoint](../groups/G03_AUTHORITATIVE_GATE_AND_REVIEW_PROGRESS.md) хранит
команды, counts, логи, API/migration scope и текущие gaps. Synthetic provider,
DB issuance и Temporal test server обозначены явно. Testcontainers подтверждает
PostgreSQL semantics, но не живой native/provider full-stack. Текущие targeted
checks не заменяют полный pre-pr, Linux CI и supply-chain jobs.

Task/DAG/Operation aggregation не проверялась как готовая реализация: её ещё нет.
NCP-32 только PROPOSED. Реализация остановлена после текущего пункта по просьбе
владельца; новые компетенции/проверки для следующего пункта не запускались.
