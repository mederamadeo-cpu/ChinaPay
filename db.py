import aiosqlite
from datetime import datetime, timedelta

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
                created_at TEXT,
                referrer_id INTEGER
            )
        """)
        try:
            await db.execute("ALTER TABLE orders ADD COLUMN referrer_id INTEGER")
        except Exception:
            pass
        await db.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER,
                referred_id INTEGER,
                bonus_rub REAL DEFAULT 0,
                created_at TEXT
            )
        """)
        await db.commit()
        print(f"✅ База данных инициализирована: {DB_PATH}")


async def add_order(user_id, username, amount_yuan, currency, rate, total,
                    requisites, contact, qr="", referrer_id=None):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO orders
               (user_id, username, amount_yuan, currency, rate, total,
                requisites, contact, qr, status, created_at, referrer_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)""",
            (user_id, username, amount_yuan, currency, rate, total,
             requisites, contact, qr, datetime.now().isoformat(), referrer_id)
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
        print(f"✅ Статус заявки #{order_id} изменён на: {status}")


# ===== ЗАЩИТА ОТ СПАМА =====

async def get_orders_last_hour(user_id):
    hour_ago = (datetime.now() - timedelta(hours=1)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = ? AND created_at > ?",
            (user_id, hour_ago)
        )
        row = await cursor.fetchone()
        return row[0]


async def has_active_order(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = ? AND status IN ('new', 'pending_payment', 'paid', 'in_work')",
            (user_id,)
        )
        row = await cursor.fetchone()
        return row[0] > 0


# ===== РЕФЕРАЛЬНАЯ ПРОГРАММА =====

async def add_referral(referrer_id, referred_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT id FROM referrals WHERE referred_id = ?", (referred_id,)
        )
        if await cursor.fetchone():
            return False
        await db.execute(
            "INSERT INTO referrals (referrer_id, referred_id, created_at) VALUES (?, ?, ?)",
            (referrer_id, referred_id, datetime.now().isoformat())
        )
        await db.commit()
        return True


async def get_referral_stats(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) as count, COALESCE(SUM(bonus_rub), 0) as total FROM referrals WHERE referrer_id = ?",
            (user_id,)
        )
        row = await cursor.fetchone()
        return {"count": row[0], "total": row[1]}


async def get_referrer_id(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT referrer_id FROM referrals WHERE referred_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        return row[0] if row else None


async def add_referral_bonus(referrer_id, amount):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE referrals SET bonus_rub = bonus_rub + ? WHERE referrer_id = ?",
            (amount, referrer_id)
        )
        await db.commit()


# ===== ЭКСПОРТ =====

async def export_orders_csv():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders ORDER BY id DESC")
        rows = await cursor.fetchall()
    lines = ["id,user_id,username,amount_yuan,currency,rate,total,requisites,contact,status,created_at"]
    for r in rows:
        lines.append(f"{r['id']},{r['user_id']},{r['username']},{r['amount_yuan']},{r['currency']},{r['rate']},{r['total']},\"{r['requisites']}\",\"{r['contact']}\",{r['status']},{r['created_at']}")
    return "\n".join(lines)


# ===== ПРОВЕРКА БД =====

async def check_db():
    """Проверить количество записей в БД"""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM orders")
        total = (await cursor.fetchone())[0]
        cursor = await db.execute("SELECT COUNT(*) FROM orders WHERE status = 'done'")
        done = (await cursor.fetchone())[0]
        print(f"📊 В базе данных: {total} заявок, {done} выполнено")
        return total, done
