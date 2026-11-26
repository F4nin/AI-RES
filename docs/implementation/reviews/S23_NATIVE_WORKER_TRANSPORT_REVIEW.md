# S23 · Независимое ревью native Worker transport

Дата 2026-11-24. Рабочая ветка `feat/g03-worker-execution`.
Два read-only проверяющих изучили Go/RPC и PostgreSQL/ACL независимо от
отчёта автора. Повторная проверка Go охватила устойчивость к outage,
допуск повторной попытки и SDK-совместимость.

| Находка | Исправление и доказательство |
|---|---|
| MEDIUM. Отказ backend verifier и его недоступность давали одинаковый результат | Проверка текущего Workflow Task и проверка Worker schedule возвращают unavailable на 5xx. Go-тест проверяет обе ошибки и отдельный отказ 403. |
| MEDIUM. Schedule допускал бесконечные повторы с короткими интервалами | Конечное число попыток и интервал от 1 секунды внутри существующего потолка native расписания. |
| MEDIUM. Несовместимость с запуском и failure закреплённого SDK | Worker SAN читает ровно свой namespace. Failure допускает пустой heartbeat envelope и нормализует сообщения SDK. Go-тест проверяет очистку stack trace. |
| LOW. Smoke и revoked-heartbeat имели слабый отрицательный контроль | Smoke предъявляет корректный Manager poll под Worker SAN. После отзыва grant Operation сохраняет RUNNING до проверки запрета heartbeat. |
| LOW. DB ACL audit мог пропустить отсутствие функции при проверке head | Отдельная проверка привилегий требует существующую сигнатуру и точный EXECUTE. Проверка upgrade сохраняет Worker audit из 0064. |

Ревью завершено для транспорта. Для штатной композиции проверяющий
выделил риск записи сырого task token в Rust SDK при гонке завершения.
Обработка этих сообщений перед выводом или экспортом входит в приёмку
producer вместе с DOC-088, отменой активной Activity и восстановлением
уже записанного результата после потери токена.

[Код Go](../../../infra/temporal_auth_poc/assigned_worker.go) ·
[Миграция 0065](../../../backend/src/ai_res/db/migrations/versions/0065_worker_activity_heartbeat.py) ·
[Синтетический сценарий](../../../backend/tests/integration/postgres/test_native_assigned_workflow.py) ·
[Сводка проверок](../increments/S23_worker_run_lifecycle_langgraph_REPORT.md).
