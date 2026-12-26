import db

for row in db.conn.execute("SELECT * FROM orders"):
    print(row)