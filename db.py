import psycopg
from psycopg.rows import dict_row
from datetime import datetime, timedelta
import os

DATABASE_URL = os.getenv("DATABASE_URL")
pool = None


async def init_db():
    global pool
    if not DATABASE_URL:
        raise Exception("❌ DATABASE_URL не задан в Railway Variables!")
    try:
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
                    referrer_id BIGINT,
                    receiver_type TEXT DEFAULT 'alipay'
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
            await cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    total_yuan DOUBLE PRECISION DEFAULT 0,
                    level TEXT DEFAULT 'bronze',
                    updated_at TEXT
                )
            """)
            await cur.execute("""
                CREATE TABLE IF NOT EXISTS rate_history (
                    id SERIAL PRIMARY KEY,
                    rub_rate DOUBLE PRECISION,
                    usdt_rate DOUBLE PRECISION,
                    created_at TEXT
                )
            """)
            try:
                await cur.execute("ALTER TABLE orders ADD COLUMN receiver_type TEXT DEFAULT 'alipay'")
            except Exception:
                pass
        print("✅ База данных PostgreSQL готова")
    except Exception as e:
        print(f"❌ Ошибка подключения к БД: {e}")
        raise


async def add_order(user_id, username, amount_yuan, currency, rate, total,
                    requisites, contact, qr="", referrer_id=None, receiver_type="alipay"):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """INSERT INTO orders
               (user_id, username, amount_yuan, currency, rate, total,
                requisites, contact, qr, status, created_at, referrer_id, receiver_type)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', %s, %s, %s)
               RETURNING id""",
            (user_id, username, amount_yuan, currency, rate, total,
             requisites, contact, qr, datetime.now().isoformat(), referrer_id, receiver_type)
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


# ===== УРОВНИ КЛИЕНТОВ =====

LEVELS = {
    "bronze": {"min": 0, "discount": 0.0, "label": "🥉 Bronze", "next": 50000},
    "silver": {"min": 50000, "discount": 0.05, "label": "🥈 Silver", "next": 200000},
    "gold": {"min": 200000, "discount": 0.10, "label": "🥇 Gold", "next": 500000},
    "platinum": {"min": 500000, "discount": 0.15, "label": "💎 Platinum", "next": None},
}


def calc_level(total_yuan):
    if total_yuan >= LEVELS["platinum"]["min"]:
        return "platinum"
    if total_yuan >= LEVELS["gold"]["min"]:
        return "gold"
    if total_yuan >= LEVELS["silver"]["min"]:
        return "silver"
    return "bronze"


async def get_user_total(user_id):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT COALESCE(SUM(amount_yuan),0) as total FROM orders WHERE user_id = %s AND status = 'done'",
            (user_id,)
        )
        row = await cur.fetchone()
        return row['total'] if row else 0


async def get_user_level(user_id):
    total = await get_user_total(user_id)
    level = calc_level(total)
    return {"total": total, "level": level, **LEVELS[level]}


async def update_user_total(user_id):
    total = await get_user_total(user_id)
    level = calc_level(total)
    async with pool.cursor() as cur:
        await cur.execute(
            """INSERT INTO users (user_id, total_yuan, level, updated_at)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (user_id) DO UPDATE SET total_yuan=%s, level=%s, updated_at=%s""",
            (user_id, total, level, datetime.now().isoformat(), total, level, datetime.now().isoformat())
        )
    return {"total": total, "level": level}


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


# ===== ПОИСК ЗАЯВОК =====

async def search_orders(query):
    """Поиск заявок по ID, сумме (¥/₽), username, контакту"""
    query = query.strip()
    q_lower = query.lower()
    results = {}

    if query.startswith('#'):
        try:
            order = await get_order(int(query.lstrip('#')))
            if order:
                results[order['id']] = order
        except:
            pass
        return list(results.values())

    if query.isdigit():
        num = int(query)
        try:
            order = await get_order(num)
            if order:
                results[order['id']] = order
        except:
            pass
        async with pool.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT * FROM orders WHERE amount_yuan = %s ORDER BY id DESC LIMIT 20",
                (float(num),)
            )
            for row in await cur.fetchall():
                results[row['id']] = row
        async with pool.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT * FROM orders WHERE total = %s ORDER BY id DESC LIMIT 20",
                (float(num),)
            )
            for row in await cur.fetchall():
                results[row['id']] = row
        async with pool.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT * FROM orders WHERE contact LIKE %s OR LOWER(username) LIKE %s ORDER BY id DESC LIMIT 20",
                (f"%{query}%", f"%{q_lower}%")
            )
            for row in await cur.fetchall():
                results[row['id']] = row
        return list(results.values())

    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """SELECT * FROM orders 
               WHERE LOWER(username) LIKE %s 
                  OR LOWER(contact) LIKE %s 
                  OR LOWER(requisites) LIKE %s
               ORDER BY id DESC LIMIT 20""",
            (f"%{q_lower}%", f"%{q_lower}%", f"%{q_lower}%")
        )
        return await cur.fetchall()


# ===== ИСТОРИЯ КУРСОВ =====

async def save_rate_snapshot(rub_rate, usdt_rate):
    async with pool.cursor() as cur:
        await cur.execute(
            "INSERT INTO rate_history (rub_rate, usdt_rate, created_at) VALUES (%s, %s, %s)",
            (rub_rate, usdt_rate, datetime.now().isoformat())
        )


async def get_rate_history(limit=24):
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT * FROM rate_history ORDER BY id DESC LIMIT %s", (limit,)
        )
        rows = await cur.fetchall()
    return list(reversed(rows))


# ===== ЭКСПОРТ =====

async def export_orders_csv():
    async with pool.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM orders ORDER BY id DESC")
        rows = await cur.fetchall()
    lines = ["id,user_id,username,amount_yuan,currency,rate,total,requisites,contact,status,receiver_type,created_at"]
    for r in rows:
        lines.append(f"{r['id']},{r['user_id']},{r['username']},{r['amount_yuan']},{r['currency']},{r['rate']},{r['total']},\"{r['requisites']}\",\"{r['contact']}\",{r['status']},{r['receiver_type']},{r['created_at']}")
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
