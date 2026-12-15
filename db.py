import aiosqlite

DB_PATH = "chinapay.db"


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                amount_yuan REAL,
                currency TEXT,
                rate REAL,
                total REAL,
                requisites TEXT,
                contact TEXT,
                qr TEXT,
                status TEXT DEFAULT 'new',
                created_at TEXT
            )
        """)
        # Безопасно добавляем колонку qr в существующую базу
        try:
            await db.execute("ALTER TABLE orders ADD COLUMN qr TEXT")
        except Exception:
            pass  # колонка уже есть
        await db.commit()


async def add_order(user_id, username, amount_yuan, currency, rate, total,
                    requisites, contact, qr=""):
    from datetime import datetime
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO orders
               (user_id, username, amount_yuan, currency, rate, total,
                requisites, contact, qr, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)""",
            (user_id, username, amount_yuan, currency, rate, total,
             requisites, contact, qr, datetime.now().isoformat())
        )
        await db.commit()
        return cursor.lastrowid


async def get_user_orders(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC",
            (user_id,)
        )
        return await cursor.fetchall()


async def get_all_orders():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders ORDER BY id DESC")
        return await cursor.fetchall()


async def get_order(order_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        return await cursor.fetchone()


async def update_order_status(order_id, status):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        await db.commit()
