
# Календарь корпоративных событий

Веб-модуль корпоративного календаря: сотрудники видят общий план мероприятий и обучений, подписываются на события и получают напоминания по e-mail; ответственные создают события, администратор назначает роли. Данные хранятся в SQLite, письма отправляются на тестовый почтовый сервер.

Индивидуальное задание № 19, практика ПМ.01, 01.12–21.12.2026.

## Команда
- Тумин Данил, Аналитик и Руководитель проекта
- Махнев Никита, Разработчик
- Шипунов Егор, Тестировщик

## Технологии
Python 3.11+, Flask, SQLite, pytest, Mailhog

## Статус
Этап II (дни 4–6): проектирование и подготовка среды. Готовы архитектура по слоям, ER-модель, диаграммы классов и последовательности, схема БД и скелет приложения: стартовая страница «Hello, world», `/health` и smoke-тесты.

## Установка
```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env             # Windows: copy .env.example .env
```
Пароли и ключи хранятся только в `.env`. Он в `.gitignore` и в репозиторий не попадает.

## Настройки (.env)
| Переменная | Назначение | По умолчанию |
|---|---|---|
| APP_SECRET_KEY | ключ сессий | change-me |
| APP_DATABASE_PATH | файл базы SQLite | instance/calendar.db |
| APP_TIMEZONE | часовой пояс отображения | Asia/Barnaul |
| SMTP_HOST, SMTP_PORT | тестовый почтовый сервер | localhost, 1025 |
| SMTP_USER, SMTP_PASSWORD | логин и пароль SMTP | пусто |
| MAIL_FROM | адрес отправителя | calendar@test.local |
| REMINDER_DEFAULT_MINUTES | напоминание за N минут | 60 |

## Запуск приложения
```
python run.py
```
Приложение откроется на http://127.0.0.1:5000. Создать пустую базу без запуска сервера: `python run.py init-db`. Проверка работоспособности: http://127.0.0.1:5000/health.

## Структура
```
src/calendar_app/
  web/            маршруты Flask и шаблоны
  services/       бизнес-логика
  repositories/   доступ к данным (SQLite)
  domain/         сущности и ошибки
  notifications/  отправка писем
  export/         CSV и iCal
  config.py       настройки из переменных окружения
  db.py           подключение к БД
  schema.sql      схема БД
tests/            pytest
docs/day1-3/      ТЗ, user stories, WBS, план 
docs/day4-6/      архитектура, ER, диаграммы, среда, защита
```
