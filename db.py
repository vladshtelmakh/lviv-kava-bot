import sqlite3
from datetime import datetime

conn = sqlite3.connect("orders.db", check_same_thread=False)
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
conn.commit()


def save_order(user_id, customer_name, item, price):
    cur = conn.execute(
        "INSERT INTO orders (user_id, customer_name, item, price, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, customer_name, item, price, datetime.now().strftime("%d.%m.%Y %H:%M")),
    )
    conn.commit()
    return cur.lastrowid


def get_user_orders(user_id, limit=5):
    cur = conn.execute(
        "SELECT id, item, price, created_at FROM orders "
        "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )
    return cur.fetchall()
def get_stats():
    cur = conn.execute("SELECT COUNT(*), COALESCE(SUM(price), 0) FROM orders")
    return cur.fetchone()