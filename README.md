# Lviv Kava Bot

Telegram bot for a coffee shop (demo project).

## Features
- Menu with inline buttons
- Order flow with a name step (FSM)
- Orders saved to SQLite
- Order notifications for the owner
- `/orders` for customers, `/stats` for the owner

## Tech
Python, aiogram 3, SQLite

## Run locally
1. `python -m venv venv` and activate it
2. `pip install -r requirements.txt`
3. Create `.env` with `BOT_TOKEN=...` and `OWNER_ID=...`
4. `python main.py`

