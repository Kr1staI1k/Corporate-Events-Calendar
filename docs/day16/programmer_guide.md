# Руководство программиста

## 1. Стек и версии
Python 3.11 и новее (проверено на 3.13), Flask 3, SQLite через стандартный модуль `sqlite3`, tzdata. Тесты: pytest, pytest-cov. Стиль: ruff. Тестовая почта: aiosmtpd. Зависимости: `requirements.txt` (работа) и `requirements-dev.txt` (разработка и тесты).

## 2. Структура
```
run.py                 точка входа: run, init-db, seed-demo, send-reminders
src/
  __init__.py          фабрика create_app(config)
  config.py            настройки из переменных окружения и .env
  db.py                подключение, схема, транзакция write_tx (BEGIN IMMEDIATE)
  schema.sql           схема БД (6 таблиц, user_version = 1)
  domain/              сущности и ошибки; от других слоёв не зависит
  services/            бизнес-правила: события, подписки, напоминания, права, валидация
  repositories/        SQL с параметрами
  web/                 маршруты Flask (routes.py), шаблоны Jinja2, помощники
  notifications/       почта: SmtpMailer, MemoryMailer
  export/formats.py    CSV (UTF-8 BOM, `;`) и iCal (RFC 5545)
  seed.py              демонстрационные данные
tests/                 pytest: unit, интеграция, web, экспорт, SMTP, производительность
scripts/               run_tests.sh/.bat, blackbox_run.py, bench_month.py
docs/                  документы по этапам
```

Зависимости слоёв: web → services → repositories → SQLite. Обратного пути нет.

## 3. Ключевые решения
- **Время.** В БД строки `YYYY-MM-DDTHH:MM:SSZ` (UTC). Ввод и показ в `APP_TIMEZONE`. Строки в одном формате сравниваются как моменты времени.
- **Пересечения.** Полуинтервалы: конфликт при `new.start < old.end AND new.end > old.start`. Касание границ не конфликт. Отменённые события место не занимают. Проверка и запись в одной транзакции `write_tx`, поэтому два одновременных создания не займут одно место.
- **Ограничение диапазона лет (2000–2100)** введено после BUG-02/03/04: при сдвиге часового пояса крайние даты давали OverflowError.
- **Напоминания.** Таблица `reminders` с уникальностью `(subscription_id, remind_before_minutes)` защищает от дублей. Статусы pending, sent, failed. До 3 попыток. Сбой SMTP не останавливает остальные письма.
- **Поиск событий по диапазону.** Нижняя граница по `starts_at` (`MAX_EVENT_DAYS = 31`) позволяет индексу `idx_events_starts_at` читать окно, а не историю.
- **CSRF.** Токен в сессии, проверяется на всех POST. Параметр `next` при входе принимается только внутри сайта (защита от открытого перенаправления).

## 4. Конфигурация
| Переменная | По умолчанию |
|---|---|
| APP_SECRET_KEY | change-me (заменить в эксплуатации) |
| APP_DATABASE_PATH | instance/calendar.db |
| APP_TIMEZONE | UTC |
| SMTP_HOST, SMTP_PORT | localhost, 1025 |
| SMTP_USER, SMTP_PASSWORD | пусто (STARTTLS и логин включаются, если логин задан) |
| MAIL_FROM | calendar@test.local |
| REMINDER_DEFAULT_MINUTES | 60 |

Шаблон: `.env.example`. Реальный `.env` в Git не попадает.

## 5. Сборка и запуск
```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python run.py init-db
python run.py seed-demo      # по желанию: демо-данные
python run.py                # http://127.0.0.1:5000
```
Рассылка напоминаний: `python run.py send-reminders` по расписанию раз в минуту.

## 6. Тесты и проверки
| Команда | Что делает |
|---|---|
| `bash scripts/run_tests.sh` | ruff, pytest с предупреждениями как ошибками и отчётом покрытия |
| `bash scripts/run_tests.sh быстро` | то же без отчёта покрытия |
| `scripts\run_tests.bat` | вариант для Windows |
| `python scripts/blackbox_run.py . результат.json` | 12 кейсов чёрного ящика по живому серверу с тестовым SMTP |
| `python scripts/bench_month.py 1000 10000` | замер производительности |

CI: `.github/workflows/ci.yml`, Python 3.11 и 3.13, порог покрытия 85 %.

## 7. Как добавить функцию
1. Правило - в `services/`, с тестом в `tests/test_*_unit.py`.
2. SQL - в `repositories/`, параметризованный.
3. Маршрут - в `web/routes.py`, шаблон - в `web/templates/`.
4. Изменение схемы - новый файл миграции и увеличение `user_version` (миграции пока не автоматизированы, см. ограничения).
5. Проверка: `scripts/run_tests.sh`.

## 8. Известные ограничения
См. `docs/day7-12/02_defects.md` (L-1…L-7). Кратко: вход без пароля, рассылка по расписанию, возможный дубль письма при сбое между отправкой и пометкой, нет экрана справочников, нет повторяющихся событий.
