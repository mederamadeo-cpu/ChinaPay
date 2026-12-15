import psycopg
from psycopg.rows import dict_row
from datetime import datetime, timedelta
import os

DATABASE_URL = os.getenv("DATABASE_URL")
pool = None


async def init_db():
    global pool
    if not DATABASE_URL:
        raise Exception("❌ DATABASE_URL не задан! Добавьте переменную в Railway.")
    pool = await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)
    async with pool.cursor() as cur:
        await cur.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                username TEXT,
                amount_yuan DOUBLE PRECISION,
                currency TEXT,
                rate DOUBLE PRECISION,
                total DOUBLE PRECISION,
                requisites TEXT,
                contact TEXT,
                qr TEXT,
                status TEXT DEFAULT 'new',
                created_at TEXT,
                referrer_id BIGINT
            )
        """)
        await cur.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                id SERIAL PRIMARY KEY,
                referrer_id BIGINT,
                referred_id BIGINT,
                bonus_rub DOUBLE PRECISION DEFAULT 0,
                created_at TEXT
            )
        """)
    print("✅ База данных PostgreSQL готова")


async def add_order(user_id, username, amount_yuan, currency, rate, total,
                    requisites, contact, qr="", referrer_id=None):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """INSERT INTO orders
               (user_id, username, amount_yuan, currency, rate, total,
                requisites, contact, qr, status, created_at, referrer_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', %s, %s)
               RETURNING id""",
            (user_id, username, amount_yuan, currency, rate, total,
             requisites, contact, qr, datetime.now().isoformat(), referrer_id)
        )
        row = await cur.fetchone()
        return row['id']


async def get_user_orders(user_id):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT * FROM orders WHERE user_id = %s ORDER BY id DESC", (user_id,)
        )
        return await cur.fetchall()


async def get_all_orders():
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM orders ORDER BY id DESC")
        return await cur.fetchall()


async def get_order(order_id):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM orders WHERE id = %s", (order_id,))
        return await cur.fetchone()


async def update_order_status(order_id, status):
    async with pool.cursor() as cur:
        await cur.execute("UPDATE orders SET status = %s WHERE id = %s", (status, order_id))
        print(f"✅ Статус заявки #{order_id} изменён на: {status}")


# ===== ЗАЩИТА ОТ СПАМА =====

async def get_orders_last_hour(user_id):
    hour_ago = (datetime.now() - timedelta(hours=1)).isoformat()
    async with pool.cursor() as cur:
        await cur.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = %s AND created_at > %s",
            (user_id, hour_ago)
        )
        return (await cur.fetchone())[0]


async def has_active_order(user_id):
    async with pool.cursor() as cur:
        await cur.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = %s AND status IN ('new', 'pending_payment', 'paid', 'in_work')",
            (user_id,)
        )
        return (await cur.fetchone())[0] > 0


# ===== РЕФЕРАЛЬНАЯ ПРОГРАММА =====

async def add_referral(referrer_id, referred_id):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id FROM referrals WHERE referred_id = %s", (referred_id,)
        )
        if await cur.fetchone():
            return False
        await cur.execute(
            "INSERT INTO referrals (referrer_id, referred_id, created_at) VALUES (%s, %s, %s)",
            (referrer_id, referred_id, datetime.now().isoformat())
        )
        return True


async def get_referral_stats(user_id):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT COUNT(*) as count, COALESCE(SUM(bonus_rub), 0) as total FROM referrals WHERE referrer_id = %s",
            (user_id,)
        )
        row = await cur.fetchone()
        return {"count": row['count'], "total": row['total']}


async def get_referrer_id(user_id):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT referrer_id FROM referrals WHERE referred_id = %s", (user_id,)
        )
        row = await cur.fetchone()
        return row['referrer_id'] if row else None


async def add_referral_bonus(referrer_id, amount):
    async with pool.cursor() as cur:
        await cur.execute(
            "UPDATE referrals SET bonus_rub = bonus_rub + %s WHERE referrer_id = %s",
            (amount, referrer_id)
        )


# ===== ЭКСПОРТ =====

async def export_orders_csv():
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM orders ORDER BY id DESC")
        rows = await cur.fetchall()
    lines = ["id,user_id,username,amount_yuan,currency,rate,total,requisites,contact,status,created_at"]
    for r in rows:
        lines.append(f"{r['id']},{r['user_id']},{r['username']},{r['amount_yuan']},{r['currency']},{r['rate']},{r['total']},\"{r['requisites']}\",\"{r['contact']}\",{r['status']},{r['created_at']}")
    return "\n".join(lines)


# ===== ПРОВЕРКА БД =====

async def check_db():
    async with pool.cursor() as cur:
        await cur.execute("SELECT COUNT(*) FROM orders")
        total = (await cur.fetchone())[0]
        await cur.execute("SELECT COUNT(*) FROM orders WHERE status = 'done'")
        done = (await cur.fetchone())[0]
    print(f"📊 В базе данных: {total} заявок, {done} выполнено")
    return total, done
