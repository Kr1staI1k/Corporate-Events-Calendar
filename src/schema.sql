PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    email       TEXT    NOT NULL UNIQUE,
    full_name   TEXT    NOT NULL CHECK (length(trim(full_name)) > 0),
    role        TEXT    NOT NULL DEFAULT 'employee'
                CHECK (role IN ('employee', 'organizer', 'admin')),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name  TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    color TEXT NOT NULL DEFAULT '#4f81bd'
);

CREATE TABLE IF NOT EXISTS locations (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    address  TEXT,
    capacity INTEGER CHECK (capacity IS NULL OR capacity > 0)
);

CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT    NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 200),
    description   TEXT,
    category_id   INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    location_id   INTEGER NOT NULL REFERENCES locations(id)  ON DELETE RESTRICT,
    organizer_id  INTEGER NOT NULL REFERENCES users(id)      ON DELETE RESTRICT,
    starts_at     TEXT    NOT NULL,
    ends_at       TEXT    NOT NULL,
    status        TEXT    NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active', 'cancelled')),
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (ends_at > starts_at)
);

-- Выборка по диапазону дат и поиск пересечений в одном месте
CREATE INDEX IF NOT EXISTS idx_events_starts_at     ON events(starts_at);
CREATE INDEX IF NOT EXISTS idx_events_location_time ON events(location_id, starts_at, ends_at);
CREATE INDEX IF NOT EXISTS idx_events_category      ON events(category_id);
CREATE INDEX IF NOT EXISTS idx_events_organizer     ON events(organizer_id);

CREATE TABLE IF NOT EXISTS subscriptions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id)  ON DELETE CASCADE,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (event_id, user_id)               
);

CREATE TABLE IF NOT EXISTS reminders (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id        INTEGER NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
    remind_before_minutes  INTEGER NOT NULL CHECK (remind_before_minutes > 0),
    remind_at              TEXT    NOT NULL,   -- вычисляется: events.starts_at - N минут
    status                 TEXT    NOT NULL DEFAULT 'pending'
                           CHECK (status IN ('pending', 'sent', 'failed')),
    attempts               INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    sent_at                TEXT,
    last_error             TEXT,
    UNIQUE (subscription_id, remind_before_minutes)  
);

CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, remind_at);
