# S26 · срез B · Decision, Assumption, Risk

**IN_PROGRESS, не выше TESTED.** Реализованы три обязательных для MVP типа (WS-MVP-08). Issue, Unknown, Hypothesis и Conflict остаются на срез B2.

**Что сделано.** Отдельные таблицы и жизненные циклы по DOC-051 §5, общий движок переходов только по замороженной спецификации типа.
Регистрация (`register*`) и переход (`transition*`), все под `humanOnly`. Утверждающие рёбра (Decision APPROVED, REJECTED, REVOKED, SUPERSEDED; Assumption ACTIVE; Risk ACCEPTED)
требуют отдельного права `uncertainty.decide` (REVIEWER_APPROVER) и человека, отличного от создателя. Остальные переходы
идут под `uncertainty.manage` (ANALYST, PROJECT_ADMIN). Граф взят буквально из §5; любое ребро сверх этого (например, закрыть допущение из ACTIVE) решает владелец.
Полнота цели проверяется до записи: решению нужны выбор, обоснование и триггер пересмотра, допущению последствия, критерий и триггер, риску оценка (не UNKNOWN), мера и остаточный риск.
Если готовых полей нет, их задаёт сам человек при переходе. Поле статуса, создатель, утверждающий и версия не принимаются от клиента.
Риск не может перейти в TRIGGERED или REOPENED, пока нет Issue (B2): сработавший риск обязан связывать Issue.

**Файлы.** `modules/decisions/registry.py`, `api/write_api.py`, политика `2026-12-12.2` (+ сумма), `modules/readmodel/queries.py`, `pyproject.toml` (слой модуля), overlay `openapi/extensions/typed_objects.yaml`, тесты `test_typed_objects_http.py` (9), матрица `test_policy_engine.py`.

**Миграции.** Нет. Статус и граф держатся только приложением: БД знает статусы как свободные заглавные токены, прямая запись под ролью API обошла бы граф (остаточный риск, нужен триггер после решения владельца).

**Тесты.** 9 новых на PostgreSQL; вместе с политикой, срезом A, unit, architecture, contract: 2621 passed. `ruff`, `mypy`, import-linter, `contracts-check` зелёные, `contracts-test` 82 passed. Полный backend и Linux CI не запускались.

**Не сделано и пробелы.** Нет чтения (GET) этих объектов и списков, нет событий и Outbox (AsyncAPI не описывает события Decision, Assumption, Risk, нужен контракт и таблицы событий), нет редактирования черновика, нет агентской регистрации, связи типизированных объектов, `status_reason`.

**Вопросы владельцу.** Шкала probability и impact; нужен ли EXPIRED как утверждающее ребро; связь SUPERSEDED с заменяющим решением; колонка причины отзыва; события для этих объектов; допустимы ли рёбра сверх §5.
[Review](../reviews/S26_slice_B_REVIEW.md).
