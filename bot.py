"""
TaskFlow Bot - Telegram bot for tasks and reminders.

A production-style Telegram bot that lets users:
  /start      - register and see a welcome message
  /task add   - add a new task
  /tasks      - list all open tasks
  /done       - mark a task as completed
  /del        - delete a task
  /remind     - schedule a reminder (e.g. /remind 10m Buy milk)

Storage: SQLite (stdlib only, no external DB required).
Reminders: background thread that polls the database every 20 seconds.

Author: Eduard
License: MIT
"""

import html
import json
import logging
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import telebot
from telebot import types

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CONFIG_PATH = Path(__file__).parent / "config.json"

if not CONFIG_PATH.exists():
    raise SystemExit(
        "config.json not found. Copy config.example.json to config.json "
        "and put your Telegram Bot Token there (get it from @BotFather)."
    )

with CONFIG_PATH.open(encoding="utf-8") as fh:
    CONFIG = json.load(fh)

TOKEN = CONFIG["bot_token"]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
log = logging.getLogger("taskflow")

# ---------------------------------------------------------------------------
# Database layer
# ---------------------------------------------------------------------------

DB_PATH = Path(__file__).parent / "tasks.db"


def get_db() -> sqlite3.Connection:
    """Open a database connection (one per call, thread-safe)."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                text       TEXT    NOT NULL,
                done       INTEGER NOT NULL DEFAULT 0,
                remind_at  TEXT,
                created_at TEXT    NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_user ON tasks(user_id, done)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_remind ON tasks(remind_at)"
        )
        # Migration: track delivery attempts so a failing reminder
        # does not retry forever.
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "remind_attempts" not in cols:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN remind_attempts "
                "INTEGER NOT NULL DEFAULT 0"
            )


# ---------------------------------------------------------------------------
# Reminder parsing helpers
# ---------------------------------------------------------------------------

UNIT_ALIASES = {
    "s": "seconds", "sec": "seconds", "second": "seconds", "seconds": "seconds",
    "m": "minutes", "min": "minutes", "minute": "minutes", "minutes": "minutes",
    "h": "hours", "hr": "hours", "hour": "hours", "hours": "hours",
    "d": "days", "day": "days", "days": "days",
}


def parse_duration(raw: str):
    """Turn '10m', '2h', '1d 30m' into a timedelta. Returns None if invalid."""
    raw = raw.strip().lower()
    if not raw:
        return None

    total = timedelta()
    num = ""
    for ch in raw:
        if ch.isdigit():
            num += ch
        elif ch.isalpha():
            if not num:
                return None
            unit = UNIT_ALIASES.get(ch)
            if unit is None:
                return None
            total += timedelta(**{unit: int(num)})
            num = ""
        elif ch in " \t":
            continue
        else:
            return None

    if num:  # trailing number without a unit
        return None
    return total if total.total_seconds() > 0 else None


# ---------------------------------------------------------------------------
# Bot setup
# ---------------------------------------------------------------------------

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")


def welcome_text() -> str:
    return (
        "👋 <b>TaskFlow Bot</b> — твои задачи и напоминания в Telegram.\n\n"
        "Команды:\n"
        "➕ <code>/task Купить молоко</code> — добавить задачу\n"
        "📋 <code>/tasks</code> — список открытых задач\n"
        "✅ <code>/done 3</code> — закрыть задачу №3\n"
        "🗑 <code>/del 3</code> — удалить задачу №3\n"
        "⏰ <code>/remind 30m Позвонить врачу</code> — напоминание\n\n"
        "Поддерживаются единицы: <code>s m h d</code> (например "
        "<code>1h 30m</code>, <code>2d</code>)."
    )


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


@bot.message_handler(commands=["start", "help"])
def cmd_start(message: types.Message) -> None:
    bot.reply_to(message, welcome_text())


@bot.message_handler(commands=["task", "add"])
def cmd_add(message: types.Message) -> None:
    text = message.text.split(None, 1)
    if len(text) < 2 or not text[1].strip():
        bot.reply_to(
            message,
            "⚠️ Укажи текст задачи: <code>/task Купить молоко</code>",
        )
        return

    task_text = text[1].strip()
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (user_id, text, created_at) VALUES (?, ?, ?)",
            (message.from_user.id, task_text, datetime.now().isoformat()),
        )
        task_id = cur.lastrowid

    log.info("task #%s added by %s", task_id, message.from_user.id)
    bot.reply_to(
        message,
        f"✅ Задача #{task_id} добавлена:\n<i>{html.escape(task_text)}</i>\n\n"
        f"Закрой её командой <code>/done {task_id}</code>",
    )


@bot.message_handler(commands=["tasks", "list"])
def cmd_list(message: types.Message) -> None:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, text, remind_at FROM tasks "
            "WHERE user_id = ? AND done = 0 ORDER BY id",
            (message.from_user.id,),
        ).fetchall()

    if not rows:
        bot.reply_to(message, "📭 Пока нет открытых задач. Добавь: <code>/task ...</code>")
        return

    lines = ["📋 <b>Открытые задачи:</b>\n"]
    for r in rows:
        remind = ""
        if r["remind_at"]:
            remind = f"  ⏰ {r['remind_at'][:16].replace('T', ' ')}"
        lines.append(f"<b>#{r['id']}</b> — {html.escape(r['text'])}{remind}")

    bot.reply_to(message, "\n".join(lines))


@bot.message_handler(commands=["done"])
def cmd_done(message: types.Message) -> None:
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(message, "⚠️ Использование: <code>/done 3</code>")
        return

    with get_db() as conn:
        cur = conn.execute(
            "UPDATE tasks SET done = 1, remind_at = NULL "
            "WHERE id = ? AND user_id = ? AND done = 0",
            (int(parts[1]), message.from_user.id),
        )
        changed = cur.rowcount

    if changed:
        bot.reply_to(message, f"🎉 Задача #{parts[1]} закрыта!")
    else:
        bot.reply_to(message, "❌ Задача не найдена (или уже закрыта).")


@bot.message_handler(commands=["del", "delete"])
def cmd_delete(message: types.Message) -> None:
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(message, "⚠️ Использование: <code>/del 3</code>")
        return

    with get_db() as conn:
        cur = conn.execute(
            "DELETE FROM tasks WHERE id = ? AND user_id = ?",
            (int(parts[1]), message.from_user.id),
        )
        changed = cur.rowcount

    if changed:
        bot.reply_to(message, f"🗑 Задача #{parts[1]} удалена.")
    else:
        bot.reply_to(message, "❌ Задача не найдена.")


@bot.message_handler(commands=["remind"])
def cmd_remind(message: types.Message) -> None:
    parts = message.text.split(None, 2)
    if len(parts) < 3:
        bot.reply_to(
            message,
            "⚠️ Использование: <code>/remind 30m Позвонить врачу</code>\n"
            "Единицы: <code>s m h d</code>",
        )
        return

    delta = parse_duration(parts[1])
    if delta is None:
        bot.reply_to(
            message,
            "❌ Не понял время. Примеры: <code>45s</code>, <code>30m</code>, "
            "<code>2h</code>, <code>1d 3h</code>",
        )
        return

    remind_at = datetime.now() + delta
    task_text = parts[2].strip()

    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (user_id, text, remind_at, created_at) "
            "VALUES (?, ?, ?, ?)",
            (message.from_user.id, task_text, remind_at.isoformat(),
             datetime.now().isoformat()),
        )
        task_id = cur.lastrowid

    bot.reply_to(
        message,
        f"⏰ Напоминание #{task_id} установлено на "
        f"<b>{remind_at.strftime('%d.%m %H:%M')}</b>:\n<i>{html.escape(task_text)}</i>",
    )


# ---------------------------------------------------------------------------
# Reminder engine (background thread)
# ---------------------------------------------------------------------------

MAX_REMIND_ATTEMPTS = 3
REMIND_RETRY_DELAY = timedelta(minutes=5)


def reminder_loop() -> None:
    """Poll the DB and send reminders when their time comes."""
    log.info("reminder engine started")
    while True:
        try:
            now = datetime.now().isoformat()
            with get_db() as conn:
                due = conn.execute(
                    "SELECT id, user_id, text, remind_attempts FROM tasks "
                    "WHERE done = 0 AND remind_at IS NOT NULL AND remind_at <= ?",
                    (now,),
                ).fetchall()

            for row in due:
                try:
                    bot.send_message(
                        row["user_id"],
                        f"⏰ <b>Напоминание #{row['id']}</b>\n"
                        f"{html.escape(row['text'])}",
                    )
                    with get_db() as conn:
                        conn.execute(
                            "UPDATE tasks SET remind_at = NULL, "
                            "remind_attempts = 0 WHERE id = ?",
                            (row["id"],),
                        )
                    log.info("reminder #%s sent", row["id"])
                except Exception as exc:  # noqa: BLE001 - keep the loop alive
                    attempts = (row["remind_attempts"] or 0) + 1
                    if attempts >= MAX_REMIND_ATTEMPTS:
                        with get_db() as conn:
                            conn.execute(
                                "UPDATE tasks SET remind_at = NULL, "
                                "remind_attempts = 0 WHERE id = ?",
                                (row["id"],),
                            )
                        log.error(
                            "reminder #%s dropped after %s failed attempts: %s",
                            row["id"], attempts, exc,
                        )
                    else:
                        # Back off instead of retrying every 20 seconds forever.
                        retry_at = (datetime.now() + REMIND_RETRY_DELAY).isoformat()
                        with get_db() as conn:
                            conn.execute(
                                "UPDATE tasks SET remind_attempts = ?, "
                                "remind_at = ? WHERE id = ?",
                                (attempts, retry_at, row["id"]),
                            )
                        log.warning(
                            "failed to send reminder #%s (attempt %s/%s): %s",
                            row["id"], attempts, MAX_REMIND_ATTEMPTS, exc,
                        )
        except Exception as exc:  # noqa: BLE001
            log.error("reminder loop error: %s", exc)

        time.sleep(20)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    init_db()
    threading.Thread(target=reminder_loop, daemon=True).start()
    log.info("TaskFlow Bot starting (long polling)...")
    bot.infinity_polling(timeout=30, long_polling_timeout=30)


if __name__ == "__main__":
    main()
