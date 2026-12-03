# G03 · S24 · NCP-35 · внутренний вызов точного History shard

**2026-12-01 · ADR-333.** Checkout `AI-RES-G02`, ветка
`feat/g03-worker-execution`, HEAD `96647370e090bf4ffba5319b6c84a844e8b90e9c`
с рабочим diff. S24 и G03 остаются IN_PROGRESS / IMPLEMENTATION NOT VERIFIED.

## Реализация

- `infra/temporal_auth_poc/consultation-history.patch` вызывает
  `Observe` из History engine, который штатный Handler уже выбрал
  по namespace и Workflow ID. Один shard предоставляет lease,
  authoritative state, часы и подтверждение владения. Точный Workflow Run
  обязателен. [Маршрутизация в закреплённом History handler](https://raw.githubusercontent.com/temporalio/temporal/v1.29.7/service/history/handler.go#L872-L899)
- `consultation_activity/routing.go` ограничивает специальный кадр
  внутренним History RPC. Проверяются точные идентификаторы, предел кадра,
  канонический protobuf и JSON и полный набор полей. Клиент принимает
  только явное true или false и отклоняет обычный ответ Describe,
  ответ с метаданными, пустой, некорректный и неоднозначный ответ.
  Штатный публичный Describe сохраняет прежний обработчик.
- Вызов доступен только в сборке `temporal_postgres_probe`. Обычная и
  `temporal_runtime` сборки отклоняют специальный запрос до Activity lookup.
  Штатный frontend observer и его права сохранены. Новых listener,
  внешних endpoints и credentials для продуктовых ролей нет.
- `postgres_probe_test.go` в изолированном HANDOFF после штатной
  подписанной регистрации обращается к настоящему History по текущему
  internode mTLS. Фикстура проверяет живую точную попытку, отказ
  для подменённого request ID и отказ при недостаточном запасе до таймера.
  Fixture использует идентичность только что зарегистрированного старта.
  Backend-адаптер чтения сохранённой квитанции остаётся отдельной задачей.

Изменений публичных HTTP/SDK контрактов, БД, миграций, ролей и
обычного описания Workflow в этом срезе нет.

## Ревью и границы доказательства

- Code review проверило маршрут, каноничность кадра и сохранение
  stock Describe. Замечание LOW по тегу и длине закрыто.
- Security review подтвердило раздельные mTLS границы и отключение
  специального вызова в обычном бинарнике. Открытых замечаний по срезу нет.
- Native evidence относится к одному History listener. Смена владельца
  shard, закрытие между двумя наблюдениями и непрерывность окна при
  расхождении часов требуют отдельных доказательств. Штатный маршрут
  CONSULTATION выключен до Backend-авторизации по сохранённой квитанции,
  актуальной ACL и сквозной приёмки.

## Проверки

macOS, Docker Linux arm64, Go 1.27.4, Python 3.13.5, PostgreSQL 16.15,
Temporal v1.29.7. Native HANDOFF использует тестовый Gateway.

| Команда | Результат |
|---|---|
| `docker build --target postgres-test --progress=plain -t ai-res/temporal-auth-poc-postgres:g03-consultation-history-final infra/temporal_auth_poc` | Exit 0. Go tests History routing, authorization и tagged build прошли. Manifest digest `sha256:cec117ba4bddf97cef925f0e87a9c0205d5e2985fde585425df4c30f421ab438`. |
| `G02_NATIVE_PROBE_IMAGE=ai-res/temporal-auth-poc-postgres:g03-consultation-history-final infra/.venv/bin/python -B -m infra.temporal_auth_poc.compose_candidate --network --handoff` | Exit 0. 1 passed in 130.97s. Проверены точный старт, другой request ID и недостаточный запас на реальном History. |
| `docker build --target native-runtime --progress=plain -t ai-res/temporal-native:g03-consultation-history-disabled infra/temporal_auth_poc` | Exit 0. Тесты штатной сборки прошли, готов локальный образ с закрытым маршрутом. Manifest digest `sha256:2b4a5afe5f41ee2d73209d5e4b7ed1b9b59981696e944e6585a5cdcde16ae030`. |
| `UV_NO_SYNC=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 make -j1 pre-push-fast infra-scan-secrets` | Exit 0, 2402 passed, 3 warnings in 17.92s. Сканер секретов — 0 находок. |
| `git diff --check` и `gofmt -l infra/temporal_auth_poc/consultation_activity/*.go` | Exit 0, вывод пуст. |

Полный `pre-pr` и Linux CI остаются открытыми.
