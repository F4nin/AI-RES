# S26 · независимое review чтений (blind-first) · 2026-12-12

**Область.** `GET /requirements/{id}`, `GET /requirement-versions/{id}`, list и get для Decision, Assumption, Risk, Unknown, Hypothesis; действие `uncertainty.read` в политике `2026-12-12.3`. Основание: изменение границы авторизации (`ecc-precedence.md`, пункт 2). Агент `security-reviewer`, read-only, отчёт автора не читал, тесты и БД не запускал.

**Результат.** CRITICAL 0, HIGH 0, MEDIUM 0, LOW 4. Разбор по коду: IDOR и единый 404 (локатор проверяет только читаемые проекты), ACL и аудит до данных, allowlist таблиц `TYPED_COLUMNS` для SQL из f-строк, привязка курсора к пользователю, организации и маршруту, явный allowlist полей DTO (provenance, user id, row_version не отдаются), роли `uncertainty.read` равны `requirement.read`, контрольная сумма политики совпадает, конфликтов маршрутов нет.

**LOW (не блокируют, отложены).**
1. Контракт `typed_objects.yaml`: часть обязательных колонок объявлена nullable (например `riskEvent`); контракт мягче схемы БД. Ужесточить при решении владельца о строгости контракта.
2. Для `GET /requirement-versions/{id}` запрос политики и аудита идёт с типом ресурса `REQUIREMENT` и id версии. Выделить `REQUIREMENT_VERSION`, если аудит-запросы будут коррелировать по id.
3. Лишняя пустая строка в `policy_config.json` (косметика, SHA её покрывает).
4. Вывод имён операций через `removesuffix('s')` хрупок для будущих видов.

**Что агент не проверил.** Существование всех колонок `TYPED_COLUMNS` в БД и RLS FORCE на `decisions.*`; это закрывают интеграционные тесты `test_typed_objects_http.py` (17 passed) и проверка RLS-покрытия в полном прогоне.
