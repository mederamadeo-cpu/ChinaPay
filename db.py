import asyncpg
from datetime import datetime, timedelta
import os

DATABASE_URL = os.getenv("DATABASE_URL")
pool = None


async def init_db():
    global pool
    if not DATABASE_URL:
        raise Exception("❌ DATABASE_URL не задан! Добавьте переменную в Railway.")
    pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
    async with pool.acquire() as conn:
        await conn.execute("""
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
        await conn.execute("""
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
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO orders
               (user_id, username, amount_yuan, currency, rate, total,
                requisites, contact, qr, status, created_at, referrer_id)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'new', $10, $11)
               RETURNING id""",
            user_id, username, amount_yuan, currency, rate, total,
            requisites, contact, qr, datetime.now().isoformat(), referrer_id
        )
        return row['id']


async def get_user_orders(user_id):
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM orders WHERE user_id = $1 ORDER BY id DESC", user_id
        )


async def get_all_orders():
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT * FROM orders ORDER BY id DESC")


async def get_order(order_id):
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT * FROM orders WHERE id = $1", order_id)


async def update_order_status(order_id, status):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE orders SET status = $1 WHERE id = $2", status, order_id)
        print(f"✅ Статус заявки #{order_id} изменён на: {status}")


# ===== ЗАЩИТА ОТ СПАМА =====

async def get_orders_last_hour(user_id):
    hour_ago = (datetime.now() - timedelta(hours=1)).isoformat()
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM orders WHERE user_id = $1 AND created_at > $2",
            user_id, hour_ago
        )


async def has_active_order(user_id):
    async with pool.acquire() as conn:
        count = await conn.fetchval(
            "SELECT COUNT(*) FROM orders WHERE user_id = $1 AND status IN ('new', 'pending_payment', 'paid', 'in_work')",
            user_id
        )
        return count > 0


# ===== РЕФЕРАЛЬНАЯ ПРОГРАММА =====

async def add_referral(referrer_id, referred_id):
    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            "SELECT id FROM referrals WHERE referred_id = $1", referred_id
        )
        if existing:
            return False
        await conn.execute(
            "INSERT INTO referrals (referrer_id, referred_id, created_at) VALUES ($1, $2, $3)",
            referrer_id, referred_id, datetime.now().isoformat()
        )
        return True


async def get_referral_stats(user_id):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) as count, COALESCE(SUM(bonus_rub), 0) as total FROM referrals WHERE referrer_id = $1",
            user_id
        )
        return {"count": row['count'], "total": row['total']}


async def get_referrer_id(user_id):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT referrer_id FROM referrals WHERE referred_id = $1", user_id
        )
        return row['referrer_id'] if row else None


async def add_referral_bonus(referrer_id, amount):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE referrals SET bonus_rub = bonus_rub + $1 WHERE referrer_id = $2",
            amount, referrer_id
        )


# ===== ЭКСПОРТ =====

async def export_orders_csv():
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM orders ORDER BY id DESC")
    lines = ["id,user_id,username,amount_yuan,currency,rate,total,requisites,contact,status,created_at"]
    for r in rows:
        lines.append(f"{r['id']},{r['user_id']},{r['username']},{r['amount_yuan']},{r['currency']},{r['rate']},{r['total']},\"{r['requisites']}\",\"{r['contact']}\",{r['status']},{r['created_at']}")
    return "\n".join(lines)


# ===== ПРОВЕРКА БД =====

async def check_db():
    async with pool.acquire() as conn:
        total = await conn.fetchval("SELECT COUNT(*) FROM orders")
        done = await conn.fetchval("SELECT COUNT(*) FROM orders WHERE status = 'done'")
    print(f"📊 В базе данных: {total} заявок, {done} выполнено")
    return total, done
