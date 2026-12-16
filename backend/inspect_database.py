import sqlite3

connection = sqlite3.connect("booking.db")

tables = connection.execute(
    "SELECT name FROM sqlite_master WHERE type='table' "
    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
).fetchall()

for (table,) in tables:
    count = connection.execute(
        f'SELECT COUNT(*) FROM "{table}"'
    ).fetchone()[0]
    print(f"{table}: {count}")

print("\nDatabase-level triggers:")
for name, sql in connection.execute(
    "SELECT name, sql FROM sqlite_master WHERE type='trigger'"
):
    print(name, sql)