# G03 · S24 · NCP-35 · подписанный путь Backend → History

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `backend/src/ai_res/application/consultation_observer.py` реализует
  порт `ConsultationActivityLiveness`. Клиент использует только прямой
  Temporal mTLS с явными CA, именем сервера и клиентской парой.
  На каждый вызов подписывает выделенным Ed25519-ключом точное назначение,
  digest, namespace, Workflow Run, scheduled event, attempt, start request
  ID, Stamp, окно и срок. Интервал округляется вверх в наносекундах.
- `infra/temporal_auth_poc/consultation_frontend.go` требует mTLS
  observer и действительную подпись для точного запроса. Подпись с
  неверным методом, дублирующийся заголовок, другой Workflow Run
  и истёкший запрос отклоняются. Отказ не переводится на обычный
  Describe. Подписанный заголовок удаляется перед обращением к History.
- `consultation-frontend.patch` вызывает имеющийся внутренний
  маршрутизатор History. Внутренний ответ остаётся однобитным.
  Первый native-прогон выявил потерю неизвестного protobuf-поля
  в Python SDK. После исправления Frontend передаёт один
  типизированный статус-маркер. Go и Python сверяют полный ответ с
  двумя допустимыми шаблонами без других полей. Такой ответ доступен
  только в специальной ветке. Обычный описатель Workflow сохраняет
  прежнюю форму.
- Публичный ключ для специального вызова устанавливается только
  изолированной native-фикстурой. Она получает реальные поля из
  сохранённой квитанции, проверяет живой точный старт, другой request ID,
  отсутствие допуска чужого ключа и сертификата Worker и повторно
  наблюдает исходную Activity после отмены. Новый публичный endpoint,
  публичные контракты, миграции и новые runtime-роли не потребовались.

## Ревью и границы

Независимые read-only code review и security review проверили подпись,
mTLS, привязку к точному запросу и отказ без переключения на общий
Describe. Повторное ревью проверило типизированный ответ и требования
к TLS клиента. Блокирующих замечаний по тестовому транспорту нет.

Срок подписанного запроса ограничен пятью секундами. Допущенная mTLS
идентичность может повторить точный билет до его истечения, каждый повтор
выполняет новое наблюдение History. Пара assignment/digest подписана,
а её достоверность зависит от доверенного Backend, который читает
неизменяемую квитанцию. History отдельно сверяет точный Activity start.

Для штатного подключения остаются закреплённая сервисная
конфигурация сертификата и ключа, совместимость окна с heartbeat и
тайм-аутами Policy, непрерывность окна при расхождении часов, штатная ACL
и полный native CONSULTATION. Прогон этого среза проверяет транспорт в
HANDOFF. Штатный runtime отказывает специальному запросу.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Python 3.13.5, PostgreSQL 16.15,
Temporal v1.29.7. Native HANDOFF использует тестовый Gateway.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-frontend-typed infra/temporal_auth_poc` | Exit 0. Go tests и tagged build прошли. Manifest digest `sha256:a1627e4beb6cd292954dbef4e0968720b12cb323259121cfde27aa6d371a493b`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-frontend-typed infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0. 1 passed in 133.60s. Подтверждены живой старт, три отказа и закрытая попытка после HANDOFF. |
| `docker build --target native-runtime --progress=plain -t ai-res/temporal-native:g03-consultation-frontend-disabled infra/temporal_auth_poc` | Exit 0. Go tests и штатная сборка прошли. Manifest digest `sha256:05e7ac6fd4c8f2300b5ce27b38bea64a69550a9fbcda23bf78d770792a909ec5`. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 19.31s. Сканер секретов — 0 находок. |
| `git diff --check` | Exit 0. |

Общие `pre-pr` и Linux CI остаются открытыми.
