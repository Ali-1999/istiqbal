"""SQLite storage. The booking trigger is what makes double booking impossible."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config


def path():
    p = Path(os.environ.get("DB_PATH") or config.ROOT / "data" / ("demo.db" if config.demo() else "istiqbal.db"))
    p.parent.mkdir(parents=True, exist_ok=True)
    return str(p)


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('owner','staff')), password TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(key TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS clicks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, source TEXT NOT NULL, campaign TEXT NOT NULL DEFAULT '',
  term TEXT NOT NULL DEFAULT '', gclid TEXT NOT NULL DEFAULT '', other_id TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS staff(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, name_ar TEXT NOT NULL DEFAULT '',
  services TEXT NOT NULL DEFAULT '[]', hours TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS timeoff(
  id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id INTEGER REFERENCES staff(id) ON DELETE CASCADE,
  first TEXT NOT NULL, last TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS inbox(
  id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, body TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0, next_at INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS outbox(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, chat_id INTEGER, message_id INTEGER, body TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0, next_at INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS inbox_todo ON inbox(done, id);
CREATE INDEX IF NOT EXISTS outbox_todo ON outbox(done, id);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS services(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name_en TEXT NOT NULL, name_ar TEXT NOT NULL DEFAULT '',
  aliases TEXT NOT NULL DEFAULT '', price INTEGER NOT NULL, minutes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS customers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT UNIQUE, bsuid TEXT UNIQUE,
  name TEXT NOT NULL DEFAULT '', wa_name TEXT NOT NULL DEFAULT '', remind INTEGER NOT NULL DEFAULT 1,
  click_id INTEGER REFERENCES clicks(id) ON DELETE SET NULL,
  lang TEXT NOT NULL DEFAULT 'en', interest TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chats(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL UNIQUE REFERENCES customers(id) ON DELETE CASCADE,
  channel TEXT NOT NULL DEFAULT 'demo',
  status TEXT NOT NULL DEFAULT 'ai' CHECK(status IN ('ai','needs','team','closed')),
  unread INTEGER NOT NULL DEFAULT 0, draft TEXT NOT NULL DEFAULT '{}', updated TEXT NOT NULL,
  last_in INTEGER NOT NULL DEFAULT 0, alerted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  sender TEXT NOT NULL CHECK(sender IN ('customer','ai','team')), text TEXT NOT NULL, at TEXT NOT NULL,
  by_name TEXT NOT NULL DEFAULT '', wa_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS message_chat ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS bookings(
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  service_en TEXT NOT NULL, service_ar TEXT NOT NULL, price INTEGER NOT NULL,
  start TEXT NOT NULL, end TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'confirmed' CHECK(status IN ('confirmed','cancelled')),
  created TEXT NOT NULL DEFAULT '', made_by TEXT NOT NULL DEFAULT 'ai', reminded TEXT NOT NULL DEFAULT '',
  click_id INTEGER REFERENCES clicks(id) ON DELETE SET NULL);
CREATE INDEX IF NOT EXISTS booking_time ON bookings(status, start);
"""

# Columns added after the first release: old databases get them on start.
ADDED = [
    ("bookings", "staff_id", "INTEGER REFERENCES staff(id) ON DELETE SET NULL"), ("bookings", "service_id", "INTEGER"),
    ("bookings", "outcome", "TEXT NOT NULL DEFAULT ''"), ("bookings", "review", "TEXT NOT NULL DEFAULT ''"),
    ("customers", "note", "TEXT NOT NULL DEFAULT ''"), ("customers", "promo", "INTEGER NOT NULL DEFAULT 0"), ("customers", "comeback", "TEXT NOT NULL DEFAULT ''"),
]

# One person can't be in two places; without named staff, the "appointments at the same time" number is the limit.
RULE = """WHEN NEW.status='confirmed' AND CASE WHEN NEW.staff_id IS NOT NULL
  THEN EXISTS(SELECT 1 FROM bookings b WHERE b.id<>coalesce(NEW.id,-1) AND b.status='confirmed' AND b.staff_id=NEW.staff_id AND b.start<NEW.end AND b.end>NEW.start)
  ELSE (SELECT count(*) FROM bookings b WHERE b.id<>coalesce(NEW.id,-1) AND b.status='confirmed' AND b.start<NEW.end AND b.end>NEW.start)
    >= max((SELECT CAST(value AS INTEGER) FROM settings WHERE key='capacity'), (SELECT count(*) FROM staff)) END
BEGIN SELECT RAISE(ABORT, 'slot taken'); END;
"""
TRIGGERS = f"""
DROP TRIGGER IF EXISTS no_double_booking;
DROP TRIGGER IF EXISTS no_double_booking_edit;
CREATE TRIGGER no_double_booking BEFORE INSERT ON bookings {RULE}
CREATE TRIGGER no_double_booking_edit BEFORE UPDATE OF start, end, status ON bookings {RULE}
"""


@contextmanager
def tx():
    """One write transaction: commits on success, rolls back on any error."""
    con = sqlite3.connect(path(), timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def init():
    con = sqlite3.connect(path())
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    for table, column, kind in ADDED:
        if column not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    con.executescript(TRIGGERS)
    con.close()
