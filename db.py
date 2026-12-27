import os
import sqlite3
from datetime import datetime, time, timedelta

import config

TZ = config.TZ
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orders.db")

conn = sqlite3.connect(DB_PATH, check_same_thread=False)

conn.execute("""
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    customer_name TEXT,
    item TEXT,
    price INTEGER,
    created_at TEXT
)
""")
conn.execute("""
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    item_key TEXT NOT NULL,
    qty INTEGER NOT NULL,
    line_total INTEGER NOT NULL
)
""")
conn.commit()


def week_start_ts(dt: datetime) -> int:
    """Unix-час понеділка 00:00 (Europe/Kyiv) тижня, до якого належить dt."""
    monday = dt.date() - timedelta(days=dt.weekday())
    return int(datetime.combine(monday, time.min, tzinfo=TZ).timestamp())


def _migrate():
    cols = {row[1] for row in conn.execute("PRAGMA table_info(orders)")}

    if "created_ts" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN created_ts INTEGER")
    if "week_order_number" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN week_order_number INTEGER")
    if "status" not in cols:
        conn.execute("ALTER TABLE orders ADD COLUMN status TEXT DEFAULT 'new'")
        # усі наявні (старі) замовлення вважаємо виданими
        conn.execute("UPDATE orders SET status = 'issued'")
    conn.commit()

    # Unix-час для старих рядків (за київським часом із created_at)
    rows = conn.execute(
        "SELECT id, created_at FROM orders WHERE created_ts IS NULL ORDER BY id"
    ).fetchall()
    for order_id, created_at in rows:
        try:
            dt = datetime.strptime(created_at, "%d.%m.%Y %H:%M").replace(tzinfo=TZ)
        except (TypeError, ValueError):
            dt = datetime.now(TZ)
        conn.execute(
            "UPDATE orders SET created_ts = ? WHERE id = ?", (int(dt.timestamp()), order_id)
        )

    # номери тижня для старих рядків
    rows = conn.execute(
        "SELECT id, created_ts FROM orders WHERE week_order_number IS NULL ORDER BY id"
    ).fetchall()
    counters = {}
    for order_id, ts in rows:
        key = week_start_ts(datetime.fromtimestamp(ts, TZ))
        counters[key] = counters.get(key, 0) + 1
        conn.execute(
            "UPDATE orders SET week_order_number = ? WHERE id = ?", (counters[key], order_id)
        )
    conn.commit()


_migrate()


def save_order(user_id, customer_name, item, price, cart=None):
    """Зберігає замовлення, повертає первинний id (як і раніше)."""
    now = datetime.now(TZ)
    cur = conn.execute(
        "INSERT INTO orders "
        "(user_id, customer_name, item, price, created_at, created_ts, status, week_order_number) "
        "VALUES (?, ?, ?, ?, ?, ?, 'new', "
        "(SELECT COALESCE(MAX(week_order_number), 0) + 1 FROM orders WHERE created_ts >= ?))",
        (
            user_id,
            customer_name,
            item,
            price,
            now.strftime("%d.%m.%Y %H:%M"),
            int(now.timestamp()),
            week_start_ts(now),
        ),
    )
    order_id = cur.lastrowid

    if cart:
        for key, qty in cart.items():
            unit_price = config.MENU.get(key, (key, 0))[1]
            conn.execute(
                "INSERT INTO order_items (order_id, item_key, qty, line_total) "
                "VALUES (?, ?, ?, ?)",
                (order_id, key, qty, unit_price * qty),
            )
    conn.commit()
    return order_id


def get_week_number(order_id):
    row = conn.execute(
        "SELECT week_order_number FROM orders WHERE id = ?", (order_id,)
    ).fetchone()
    return row[0] if row and row[0] is not None else order_id


def count_active_orders(window_min):
    since = int((datetime.now(TZ) - timedelta(minutes=window_min)).timestamp())
    row = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE status = 'new' AND created_ts >= ?", (since,)
    ).fetchone()
    return row[0]


def get_user_orders(user_id, limit=5):
    cur = conn.execute(
        "SELECT id, item, price, created_at, week_order_number FROM orders "
        "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )
    return cur.fetchall()


def get_stats():
    cur = conn.execute("SELECT COUNT(*), COALESCE(SUM(price), 0) FROM orders")
    return cur.fetchone()