-- Money Tracker — SQLite schema
-- Applied idempotently on every startup via Database.initialize().

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS accounts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    type        TEXT    NOT NULL DEFAULT 'cash',
    balance     REAL    NOT NULL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT    NOT NULL UNIQUE,
    icon TEXT
);

CREATE TABLE IF NOT EXISTS transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item        TEXT    NOT NULL,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    amount      REAL    NOT NULL,
    account_id  INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    image_path  TEXT,
    note        TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_tx_created ON transactions(created_at);
CREATE INDEX IF NOT EXISTS idx_tx_account ON transactions(account_id);

CREATE TABLE IF NOT EXISTS account_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    action     TEXT    NOT NULL,   -- created | renamed | balance_adjusted | archived
    old_value  TEXT,
    new_value  TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Generic key/value store for UI preferences (e.g. dashboard widget layout).
-- Separate from `settings` so new prefs never require a column migration.
CREATE TABLE IF NOT EXISTS preferences (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    daily_limit    REAL    NOT NULL DEFAULT 0,
    daily_limit_on INTEGER NOT NULL DEFAULT 0,
    currency       TEXT    NOT NULL DEFAULT 'PHP',
    log_level      TEXT    NOT NULL DEFAULT 'INFO',
    theme_mode     TEXT    NOT NULL DEFAULT 'system'
);

-- Single settings row + a few starter categories.
INSERT OR IGNORE INTO settings (id) VALUES (1);

INSERT OR IGNORE INTO categories (name, icon) VALUES
    ('Food',      'restaurant'),
    ('Transport', 'directions_bus'),
    ('Bills',     'receipt_long'),
    ('Shopping',  'shopping_bag'),
    ('Others',    'category');
