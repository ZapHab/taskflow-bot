# TaskFlow Bot 🤖

Telegram bot for task management and reminders. Built as a portfolio project
demonstrating clean Python, SQLite storage and background scheduling.

## ✨ Features

- Add, list, complete and delete tasks
- Timed reminders (`/remind 30m Call the dentist`) with human-friendly units
  (`s`, `m`, `h`, `d`, combined like `1h 30m`)
- Background reminder engine (thread + SQLite polling, no external queue)
- Per-user data isolation — every user only sees their own tasks
- Persistent storage in SQLite (stdlib only, zero external database)
- Structured logging, defensive error handling

## 🖼 Demo

```
/user: /task Buy milk
/bot : ✅ Задача #1 добавлена: Buy milk

/user: /tasks
/bot : 📋 Открытые задачи:
       #1 — Buy milk

/user: /remind 2h Standup meeting
/bot : ⏰ Напоминание #2 установлено на 08.12 15:30: Standup meeting

       ... 2 hours later ...
/bot : ⏰ Напоминание #2
       Standup meeting
```

## 🚀 Quick start

```bash
git clone https://github.com/pedrosin/taskflow-bot.git
cd taskflow-bot

python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

pip install -r requirements.txt

copy config.example.json config.json   # Windows
# cp config.example.json config.json   # macOS/Linux
```

Put your Telegram bot token (from [@BotFather](https://t.me/BotFather))
into `config.json`, then:

```bash
python bot.py
```

## 🧪 Testing the reminder parser

```python
from bot import parse_duration
from datetime import timedelta

assert parse_duration("30m")   == timedelta(minutes=30)
assert parse_duration("1h 30m") == timedelta(hours=1, minutes=30)
assert parse_duration("2d")    == timedelta(days=2)
assert parse_duration("abc")   is None
```

## 📁 Project structure

```
taskflow-bot/
├── bot.py                 # bot logic, handlers, reminder engine
├── requirements.txt
├── config.example.json    # copy to config.json and add your token
├── .gitignore
└── README.md
```

## 🔧 Tech stack

- Python 3.11+
- [pyTelegramBotAPI](https://github.com/eternnoir/pyTelegramBotAPI) — Telegram Bot API wrapper
- SQLite — embedded relational storage (stdlib `sqlite3`)
- `threading` — non-blocking reminder scheduler

## 📄 License

MIT
