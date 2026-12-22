import asyncio
import logging
import json
import urllib.parse
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, FSInputFile, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from dotenv import load_dotenv
import os

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))
CHANNEL_ID = os.getenv("CHANNEL_ID")
WALLET_ADDRESS = os.getenv("WALLET_ADDRESS", "")
USDT_RUB_RATE = float(os.getenv("USDT_RUB_RATE", "90"))
SBP_PHONE = os.getenv("SBP_PHONE", "")
SBP_BANK = os.getenv("SBP_BANK", "")
REVIEW_CHANNEL = os.getenv("REVIEW_CHANNEL", "@AmadeoMeder")
REFERRAL_BONUS = 50
BYBIT_USERNAME = os.getenv("BYBIT_USERNAME", "")
BYBIT_P2P_LINK = os.getenv("BYBIT_P2P_LINK", "")
LEGAL_STATUS = os.getenv("LEGAL_STATUS", "")
LEGAL_INN = os.getenv("LEGAL_INN", "")
OFFER_LINK = os.getenv("OFFER_LINK", "")
LARGE_AMOUNT_THRESHOLD = 30000
ORDER_EXPIRE_MINUTES = 30

RATES = {
    "RUB": {500: 12.9, 1000: 12.85, 3000: 12.8, 10000: 12.75, 30000: 12.7},
    "USDT": {500: 6.7, 1000: 6.75, 3000: 6.8, 10000: 6.85, 30000: 6.9},
}

MIN_AMOUNT = 500
NEW_CLIENT_DISCOUNT = 0.05
MAX_ORDERS_PER_HOUR = 15
BOT_USERNAME = ""

bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
router = Router()
dp.include_router(router)


class CalcState(StatesGroup):
    choosing_currency = State()
    entering_amount = State()


class OrderState(StatesGroup):
    waiting_amount = State()
    waiting_receiver_type = State()
    waiting_requisites = State()
    waiting_qr = State()
    waiting_contact = State()


class AdminState(StatesGroup):
    waiting_new_rate = State()
    waiting_receipt = State()


def is_admin(user_id):
    return user_id == ADMIN_ID


def get_image(path):
    if os.path.exists(path):
        return FSInputFile(path)
    return None


STATUS_MAP = {
    "new": "🆕 Новая",
    "pending_payment": "💳 Ожидает оплаты",
    "paid": "✅ Оплата получена",
    "in_work": "⏳ В работе",
    "done": "✅ Выполнена",
    "cancelled": "❌ Отменена",
    "expired": "⌛ Истекла",
}

RECEIVER_MAP = {
    "alipay": "🔵 AliPay",
    "wechat": "🟢 WeChat Pay",
    "card": "🟡 Банковская карта",
}


def get_client_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Запустить бота", callback_data="menu_start")],
        [InlineKeyboardButton(text="💱 Калькулятор курса", callback_data="menu_calc")],
        [InlineKeyboardButton(text="📝 Создать заявку", callback_data="menu_order")],
        [InlineKeyboardButton(text="⭐ Мой уровень", callback_data="menu_level")],
        [InlineKeyboardButton(text="🎁 Пригласить друга", callback_data="menu_ref")],
        [InlineKeyboardButton(text="⭐ Отзывы", url=f"https://t.me/{REVIEW_CHANNEL.replace('@','')}")],
        [InlineKeyboardButton(text="❓ Помощь", url="https://t.me/AmadeoMeder")],
    ])


def get_admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Запустить бота", callback_data="menu_start")],
        [InlineKeyboardButton(text="💱 Калькулятор", callback_data="menu_calc")],
        [InlineKeyboardButton(text="📝 Создать заявку", callback_data="menu_order")],
        [InlineKeyboardButton(text="📋 Мои заявки", callback_data="menu_my_orders")],
        [InlineKeyboardButton(text="🛠️ Админ-панель", callback_data="admin_panel")],
        [InlineKeyboardButton(text="📊 Все заявки", callback_data="admin_orders_btn")],
        [InlineKeyboardButton(text="📥 Экспорт CSV", callback_data="admin_export_btn")],
        [InlineKeyboardButton(text="❓ Помощь", url="https://t.me/AmadeoMeder")],
    ])


def get_admin_panel():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
            InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats_btn"),
        ],
        [
            InlineKeyboardButton(text="⚙️ Обновить курс", callback_data="admin_set_rate_btn"),
            InlineKeyboardButton(text="📈 Текущие курсы", callback_data="admin_status_btn"),
        ],
        [
            InlineKeyboardButton(text="📥 Экспорт CSV", callback_data="admin_export_btn"),
            InlineKeyboardButton(text="🎁 Рефералы", callback_data="admin_ref_btn"),
        ],
        [InlineKeyboardButton(text="◀️ Назад в меню", callback_data="menu_back")],
    ])


def get_currency_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇷🇺 Рубли → Юани", callback_data="calc_rub")],
        [InlineKeyboardButton(text="💵 USDT → Юани", callback_data="calc_usdt")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu_back")],
    ])


def get_receiver_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔵 AliPay", callback_data="recv_alipay")],
        [InlineKeyboardButton(text="🟢 WeChat Pay", callback_data="recv_wechat")],
        [InlineKeyboardButton(text="🟡 Банковская карта", callback_data="recv_card")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu_back")],
    ])


def get_back_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu_back")],
    ])


def get_qr_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⏭️ Пропустить QR", callback_data="skip_qr")],
    ])


def get_payment_keyboard(order_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Я оплатил", callback_data=f"paid_{order_id}")],
        [InlineKeyboardButton(text="◀️ В меню", callback_data="menu_back")],
    ])


def get_payment_confirm_keyboard(order_id, user_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Оплата получена", callback_data=f"confirm_{order_id}"),
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
        ],
        [InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={user_id}")],
    ])


def get_order_actions(order_id, user_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⏳ В работу", callback_data=f"work_{order_id}"),
            InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_{order_id}"),
        ],
        [
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
        ],
        [InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={user_id}")],
    ])


def find_rate(amount, currency):
    rates = RATES.get(currency)
    if not rates:
        return None
    for threshold in sorted(rates.keys(), reverse=True):
        if amount >= threshold:
            return rates[threshold]
    return None


async def get_completed_orders_count():
    from db import check_db
    total, done = await check_db()
    return done


async def expire_order(order_id, user_id):
    await asyncio.sleep(ORDER_EXPIRE_MINUTES * 60)
    from db import get_order, update_order_status
    order = await get_order(order_id)
    if order and order['status'] == 'new':
        await update_order_status(order_id, 'expired')
        try:
            await bot.send_message(
                user_id,
                f"⌛ <b>Инвойс по заявке #{order_id} истёк.</b>\n\n"
                f"Курс мог измениться. Создайте новую заявку, если перевод ещё актуален.",
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Ошибка уведомления об истечении: {e}")
        logger.info(f"Заявка #{order_id} истекла по таймеру")


async def send_completion_notification(user_id, order_id, receipt_file_id=None, receipt_text=None):
    from db import get_order
    order = await get_order(order_id)
    review_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📹 Оставить видео-отзыв", url=f"https://t.me/{REVIEW_CHANNEL.replace('@','')}")],
        [InlineKeyboardButton(text="⭐ Написать текстовый отзыв", url=f"https://t.me/{REVIEW_CHANNEL.replace('@','')}")],
    ])
    notification_text = (
        f"✅ <b>Заявка #{order_id} выполнена!</b>\n\n"
        f"💰 Сумма: <b>{order['amount_yuan']:,.0f} ¥</b>\n"
        f"💳 Оплачено: <b>{order['total']:,.0f} ₽</b>\n"
        f"💱 Курс: <code>{order['rate']} ₽/¥</code>\n\n"
    )
    if receipt_text:
        notification_text += f"📄 <b>Чек об оплате:</b>\n{receipt_text}\n\n"
    notification_text += (
        f"📹 <b>Запишите короткий видео-отзыв:</b>\n"
        f"1. Откройте экран получения юаней\n"
        f"2. Запишите видео 10-15 секунд\n"
        f"3. Отправьте в канал: {REVIEW_CHANNEL}\n\n"
        f"Спасибо за доверие! 🙏"
    )
    try:
        if receipt_file_id:
            await bot.send_photo(user_id, photo=receipt_file_id, caption=notification_text, reply_markup=review_keyboard, parse_mode="HTML")
        else:
            await bot.send_message(user_id, notification_text, reply_markup=review_keyboard, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления клиенту: {e}")


# ===== /start =====

@router.message(CommandStart(deep_link=True))
async def cmd_start_ref(message: Message, state: FSMContext):
    ref_code = message.text.split("_")[1] if "_" in message.text else None
    await state.clear()
    if ref_code and ref_code.isdigit():
        referrer_id = int(ref_code)
        if referrer_id != message.from_user.id:
            from db import add_referral
            added = await add_referral(referrer_id, message.from_user.id)
            if added:
                await bot.send_message(
                    referrer_id,
                    f"🎁 <b>По вашей ссылке зарегистрировался новый клиент!</b>\n\n"
                    f"👤 @{message.from_user.username or message.from_user.id}\n"
                    f"💰 Бонус {REFERRAL_BONUS} ₽ будет начислен после его первой сделки.",
                    parse_mode="HTML"
                )
    await send_welcome(message, is_admin(message.from_user.id))


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await send_welcome(message, is_admin(message.from_user.id))


async def send_welcome(target, admin_flag):
    text = (
        "🇨🇳 <b>CHINAPAY — ПЕРЕВОДЫ В КИТАЙ</b>\n\n"
        "⚡ <b>5 МИНУТ</b> — средний перевод\n"
        "💹 <b>от 12.7 ₽/¥</b> — дешевле рынка\n"
        "🕐 <b>24/7</b> — работаем круглосуточно\n"
        "🎁 <b>Первый перевод — скидка 5 коп</b>\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "🛡️ <b>КАК МЫ РАБОТАЕМ ЧЕСТНО:</b>\n\n"
        "1️⃣ Тестовый перевод от 500¥ — проверьте скорость\n"
        "2️⃣ Видео-отзывы с экраном в канале\n"
        "3️⃣ Публичный лог всех сделок\n"
        "4️⃣ Я — реальный человек: @AmadeoMeder\n"
        "5️⃣ Индивидуальный курс для сумм от 30 000¥\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "👋 Добро пожаловать!\n\n"
        "Выберите действие в меню ниже 👇"
    )
    keyboard = get_admin_menu() if admin_flag else get_client_menu()
    img = get_image("welcome.png")
    if img:
        await target.answer_photo(photo=img, caption=text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await target.answer(text, reply_markup=keyboard, parse_mode="HTML")


# ===== КНОПКИ МЕНЮ =====

@router.callback_query(F.data == "menu_start")
async def menu_start(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    text = "🚀 <b>БОТ ЗАПУЩЕН</b>\n\n🇨🇳 <b>ChinaPay</b> готов к работе!\n\nВыберите действие в меню ниже 👇"
    keyboard = get_admin_menu() if is_admin(callback.from_user.id) else get_client_menu()
    try:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    except:
        await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu_calc")
async def menu_calc(callback: CallbackQuery, state: FSMContext):
    await state.set_state(CalcState.choosing_currency)
    text = "💱 <b>КАЛЬКУЛЯТОР КУРСА</b>\n\nВыберите направление обмена:"
    try:
        await callback.message.edit_text(text, reply_markup=get_currency_keyboard(), parse_mode="HTML")
    except:
        await callback.message.answer(text, reply_markup=get_currency_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu_order")
async def menu_order(callback: CallbackQuery, state: FSMContext):
    from db import get_orders_last_hour
    orders_count = await get_orders_last_hour(callback.from_user.id)
    if orders_count >= MAX_ORDERS_PER_HOUR:
        await callback.answer(f"Лимит: {MAX_ORDERS_PER_HOUR} заявок в час", show_alert=True)
        return
    await state.set_state(OrderState.waiting_amount)
    text = f"📝 <b>СОЗДАНИЕ ЗАЯВКИ</b>\n\nВведите сумму в юанях:\nМинимум: {MIN_AMOUNT} ¥"
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu_my_orders")
async def menu_my_orders(callback: CallbackQuery):
    from db import get_user_orders
    orders = await get_user_orders(callback.from_user.id)
    if not orders:
        text = "📋 <b>МОИ ЗАЯВКИ</b>\n\nУ вас пока нет заявок."
    else:
        text = "📋 <b>МОИ ЗАЯВКИ</b>\n\n"
        for o in orders:
            s = STATUS_MAP.get(o['status'], "")
            text += f"{s} #{o['id']} | {o['amount_yuan']:,.0f} ¥ | {o['total']:,.0f} ₽\n"
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu_level")
async def menu_level(callback: CallbackQuery):
    from db import get_user_level
    info = await get_user_level(callback.from_user.id)
    if info["next"]:
        progress = f"До следующего уровня: <b>{info['next'] - info['total']:,.0f} ¥</b>"
    else:
        progress = "🏆 Максимальный уровень достигнут!"
    text = (
        "⭐ <b>ВАШ УРОВЕНЬ</b>\n\n"
        f"{info['label']}\n\n"
        f"💰 Переведено: <b>{info['total']:,.0f} ¥</b>\n"
        f"🎁 Скидка: <b>{info['discount']:.2f} ₽/¥</b>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>Уровни:</b>\n"
        f"🥉 Bronze — 0-50 000¥ — базовый курс\n"
        f"🥈 Silver — 50 000¥ — скидка 5 коп\n"
        f"🥇 Gold — 200 000¥ — скидка 10 коп\n"
        f"💎 Platinum — 500 000¥ — индивидуальный\n\n"
        f"{progress}"
    )
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu_ref")
async def menu_ref(callback: CallbackQuery):
    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    from db import get_referral_stats
    stats = await get_referral_stats(callback.from_user.id)
    text = (
        "🎁 <b>ПРИГЛАСИ ДРУГА</b>\n\n"
        f"💰 Бонус: <b>{REFERRAL_BONUS} ₽</b> за каждого друга\n"
        f"👥 Приглашено: <b>{stats['count']}</b>\n"
        f"💵 Заработано: <b>{stats['total']:,.0f} ₽</b>\n\n"
        f"🔗 <b>Ваша ссылка:</b>\n<code>{ref_link}</code>"
    )
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu_back")
async def menu_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    text = (
        "🇨🇳 <b>CHINAPAY — ПЕРЕВОДЫ В КИТАЙ</b>\n\n"
        "⚡ 5 МИН | 💹 от 12.7 ₽/¥ | 🕐 24/7 | 🎁 скидка первым\n\n"
        "Выберите действие 👇"
    )
    keyboard = get_admin_menu() if is_admin(callback.from_user.id) else get_client_menu()
    try:
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    except:
        await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


# ===== АДМИН-ПАНЕЛЬ =====

@router.callback_query(F.data == "admin_panel")
async def admin_panel(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    text = "🛠️ <b>АДМИН-ПАНЕЛЬ</b>\n\nВыберите действие:"
    try:
        await callback.message.edit_text(text, reply_markup=get_admin_panel(), parse_mode="HTML")
    except:
        await callback.message.answer(text, reply_markup=get_admin_panel(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "admin_orders_btn")
async def admin_orders_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        text = "📋 <b>Все заявки</b>\n\nЗаявок пока нет."
    else:
        text = "📋 <b>Все заявки:</b>\n\n"
        for o in orders:
            s = STATUS_MAP.get(o['status'], "")
            text += f"{s} #{o['id']} | {o['amount_yuan']:,.0f} ¥ | {o['total']:,.0f} ₽\n"
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "admin_stats_btn")
async def admin_stats_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        text = "📊 Заявок пока нет."
    else:
        total_sum = sum(o['amount_yuan'] for o in orders)
        total_rub = sum(o['total'] for o in orders)
        new_count = sum(1 for o in orders if o['status'] == 'new')
        done_count = sum(1 for o in orders if o['status'] == 'done')
        text = (
            "📊 <b>СТАТИСТИКА</b>\n\n"
            f"📋 Всего: <b>{len(orders)}</b>\n"
            f"🆕 Новых: <b>{new_count}</b>\n"
            f"✅ Выполнено: <b>{done_count}</b>\n\n"
            f"💰 Оборот:\n{total_sum:,.0f} ¥\n{total_rub:,.0f} ₽"
        )
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "admin_set_rate_btn")
async def admin_set_rate_btn(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    await state.set_state(AdminState.waiting_new_rate)
    text = "⚙️ <b>Обновить курс</b>\n\nФормат:\n<code>500:12.9, 1000:12.85, 3000:12.8, 10000:12.75, 30000:12.7</code>"
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "admin_status_btn")
async def admin_status_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    text = "📊 <b>Курсы</b>\n\n🇷🇺 RUB→¥:\n"
    for t, r in sorted(RATES["RUB"].items()):
        text += f"  от {t:,}¥ — {r} ₽\n"
    text += "\n💵 USDT→¥:\n"
    for t, r in sorted(RATES["USDT"].items()):
        text += f"  от {t:,}¥ — {r} ¥\n"
    text += "\n💎 От 30 000¥ — индивидуальный курс"
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "admin_export_btn")
async def admin_export_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import export_orders_csv, check_db
    total, done = await check_db()
    if total == 0:
        await callback.answer("Нет заявок для экспорта", show_alert=True)
        return
    csv_data = await export_orders_csv()
    file = BufferedInputFile(csv_data.encode("utf-8"), filename=f"chinapay_{datetime.now().strftime('%Y%m%d_%H%M')}.csv")
    await callback.message.answer_document(document=file, caption=f"📥 <b>Экспорт</b>\nВсего: {total} | Выполнено: {done}", parse_mode="HTML")
    await callback.answer("Экспорт готов")


@router.callback_query(F.data == "admin_ref_btn")
async def admin_ref_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import get_all_orders
    orders = await get_all_orders()
    ref_orders = [o for o in orders if 'referrer_id' in o.keys() and o['referrer_id']]
    total_bonuses = sum(1 for o in ref_orders if o['status'] == 'done') * REFERRAL_BONUS
    text = (
        "🎁 <b>РЕФЕРАЛЫ</b>\n\n"
        f"📋 С рефералом: <b>{len(ref_orders)}</b>\n"
        f"💰 Всего бонусов: <b>{total_bonuses} ₽</b>"
    )
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


# ===== КАЛЬКУЛЯТОР =====

@router.message(Command("calc"))
async def cmd_calc(message: Message, state: FSMContext):
    await state.set_state(CalcState.choosing_currency)
    await message.answer("💱 <b>КАЛЬКУЛЯТОР</b>\n\nНаправление:", reply_markup=get_currency_keyboard(), parse_mode="HTML")


@router.callback_query(CalcState.choosing_currency, F.data == "calc_rub")
async def on_rub_selected(callback: CallbackQuery, state: FSMContext):
    await state.update_data(currency="RUB")
    await state.set_state(CalcState.entering_amount)
    text = f"🇷🇺 <b>Рубли → Юани</b>\n\nСумма в юанях:\nМинимум: {MIN_AMOUNT} ¥\n\nПример: 1500"
    try:
        await callback.message.edit_text(text, reply_markup=get_back_keyboard(), parse_mode="HTML")
    except:
        await callback.message.answer(text, reply_markup=get_back_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(CalcState.choosing_currency, F.data == "calc_usdt")
async def on_usdt_selected(callback: CallbackQuery, state: FSMContext):
    await state.update_data(currency="USDT")
    await state.set_state(CalcState.entering_amount)
    text = f"💵 <b>USDT → Юани</b>\n\nСумма в юанях:\nМинимум: {MIN_AMOUNT} ¥\n\nПример: 1500"
    try:
        await callback.message.edit_text(text, reply_markup=get_back_keyboard(), parse_mode="HTML")
    except:
        await callback.message.answer(text, reply_markup=get_back_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.message(CalcState.entering_amount)
async def process_amount(message: Message, state: FSMContext):
    text = message.text.strip().replace(",", ".").replace(" ", "")
    try:
        amount_yuan = float(text)
    except ValueError:
        await message.answer("❌ Введите число, например: 1500", reply_markup=get_back_keyboard())
        return
    if amount_yuan < MIN_AMOUNT:
        await message.answer(f"⚠️ Минимум {MIN_AMOUNT} ¥", reply_markup=get_back_keyboard())
        return
    data = await state.get_data()
    currency = data.get("currency")
    rate = find_rate(amount_yuan, currency)
    if amount_yuan >= LARGE_AMOUNT_THRESHOLD:
        result = (
            "💎 <b>КРУПНАЯ СУММА — ИНДИВИДУАЛЬНЫЙ КУРС</b>\n\n"
            f"Вы указали <b>{amount_yuan:,.0f} ¥</b>.\n\n"
            f"Для таких переводов — <b>индивидуальный курс</b> выгоднее стандартного!\n\n"
            f"📞 Напишите: @AmadeoMeder\nИли создайте заявку — менеджер свяжется."
        )
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💬 Написать админу", url="https://t.me/AmadeoMeder")],
            [InlineKeyboardButton(text="📝 Всё равно создать заявку", callback_data="menu_order")],
            [InlineKeyboardButton(text="◀️ В меню", callback_data="menu_back")],
        ])
        await state.clear()
        await message.answer(result, reply_markup=keyboard, parse_mode="HTML")
        return
    if rate is None:
        await message.answer("❌ Не удалось подобрать курс", reply_markup=get_back_keyboard())
        return
    if currency == "RUB":
        total = amount_yuan * rate
        result = (
            "✅ <b>РАСЧЁТ ГОТОВ</b>\n\n"
            f"💰 Получите: <b>{amount_yuan:,.2f} ¥</b>\n"
            f"💳 К оплате: <b>{total:,.2f} ₽</b>\n"
            f"💱 Курс: <code>{rate} ₽/¥</code>\n\n"
            f"⏱️ Время: <i>5-15 минут</i>"
        )
    else:
        total = amount_yuan / rate
        result = (
            "✅ <b>РАСЧЁТ ГОТОВ</b>\n\n"
            f"💰 Получите: <b>{amount_yuan:,.2f} ¥</b>\n"
            f"💳 К оплате: <b>{total:,.2f} USDT</b>\n"
            f"💱 Курс: <code>{rate} ¥/USDT</code>\n\n"
            f"⏱️ Время: <i>5-15 минут</i>"
        )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📝 Оформить заявку", callback_data="menu_order")],
        [InlineKeyboardButton(text="◀️ В меню", callback_data="menu_back")],
    ])
    await state.clear()
    img = get_image("calc.png")
    if img:
        await message.answer_photo(photo=img, caption=result, reply_markup=keyboard, parse_mode="HTML")
    else:
        await message.answer(result, reply_markup=keyboard, parse_mode="HTML")


# ===== ЗАЯВКИ =====

@router.message(Command("order"))
async def cmd_order(message: Message, state: FSMContext):
    from db import get_orders_last_hour
    orders_count = await get_orders_last_hour(message.from_user.id)
    if orders_count >= MAX_ORDERS_PER_HOUR:
        await message.answer(f"⚠️ Лимит: {MAX_ORDERS_PER_HOUR} заявок в час.", parse_mode="HTML")
        return
    await state.set_state(OrderState.waiting_amount)
    await message.answer(f"📝 <b>ЗАЯВКА</b>\n\nСумма в юанях:\nМинимум: {MIN_AMOUNT} ¥", parse_mode="HTML")


@router.message(OrderState.waiting_amount)
async def order_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 1500")
        return
    if amount < MIN_AMOUNT:
        await message.answer(f"⚠️ Минимум {MIN_AMOUNT} ¥")
        return
    await state.update_data(amount_yuan=amount)
    await state.set_state(OrderState.waiting_receiver_type)
    await message.answer(
        "✅ Сумма принята.\n\n📋 <b>Как получатель получит юани?</b>",
        reply_markup=get_receiver_keyboard(),
        parse_mode="HTML"
    )


@router.callback_query(OrderState.waiting_receiver_type, F.data.startswith("recv_"))
async def order_receiver_type(callback: CallbackQuery, state: FSMContext):
    rtype = callback.data.split("_")[1]
    await state.update_data(receiver_type=rtype)
    await state.set_state(OrderState.waiting_requisites)
    await callback.message.edit_text(
        f"✅ Выбран: {RECEIVER_MAP.get(rtype, rtype)}\n\n"
        "📋 <b>Реквизиты получателя в Китае:</b>\n"
        "- Номер AliPay / WeChat / карты\n- ФИО получателя",
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(OrderState.waiting_requisites)
async def order_requisites(message: Message, state: FSMContext):
    await state.update_data(requisites=message.text)
    await state.set_state(OrderState.waiting_qr)
    await message.answer(
        "✅ Реквизиты приняты.\n\n📷 <b>Отправьте фото QR-кода магазина</b>\n"
        "(AliPay / WeChat QR для оплаты)\n\n"
        "Если QR нет — нажмите «Пропустить».",
        reply_markup=get_qr_keyboard(),
        parse_mode="HTML"
    )


@router.callback_query(OrderState.waiting_qr, F.data == "skip_qr")
async def skip_qr(callback: CallbackQuery, state: FSMContext):
    await state.update_data(qr="")
    await state.set_state(OrderState.waiting_contact)
    try:
        await callback.message.edit_text("⏭️ QR пропущен.\n\nОставьте ваш контакт (@username или телефон):")
    except:
        await callback.message.answer("⏭️ QR пропущен.\n\nОставьте ваш контакт (@username или телефон):")
    await callback.answer()


@router.message(OrderState.waiting_qr, F.photo)
async def order_qr_photo(message: Message, state: FSMContext):
    await state.update_data(qr=message.photo[-1].file_id)
    await state.set_state(OrderState.waiting_contact)
    await message.answer("✅ QR получен.\n\nОставьте ваш контакт (@username или телефон):")


@router.message(OrderState.waiting_qr, F.text)
async def order_qr_text(message: Message, state: FSMContext):
    await state.update_data(qr=message.text.strip())
    await state.set_state(OrderState.waiting_contact)
    await message.answer("✅ QR получен.\n\nОставьте ваш контакт (@username или телефон):")


@router.message(OrderState.waiting_contact)
async def order_contact(message: Message, state: FSMContext):
    data = await state.get_data()
    amount = data["amount_yuan"]
    receiver_type = data.get("receiver_type", "alipay")
    base_rate = find_rate(amount, "RUB")
    total_rub = amount * base_rate

    from db import add_order, get_user_orders, get_referrer_id, add_referral_bonus, get_user_level
    past_orders = await get_user_orders(message.from_user.id)
    is_new = (len(past_orders) == 0)

    referrer_id = await get_referrer_id(message.from_user.id)
    referrer_bonus = 0
    if referrer_id:
        referrer_bonus = REFERRAL_BONUS
        await add_referral_bonus(referrer_id, referrer_bonus)

    discount_text = ""
    if is_new:
        discount = amount * NEW_CLIENT_DISCOUNT
        total_rub = round(total_rub - discount, 2)
        discount_text = f"\n🎁 <b>Скидка нового клиента: −{discount:,.2f} ₽</b>"
    if referrer_bonus > 0:
        total_rub = round(total_rub - referrer_bonus, 2)
        discount_text += f"\n🎁 <b>Бонус за друга: −{referrer_bonus} ₽</b>"

    level_info = await get_user_level(message.from_user.id)
    if level_info['discount'] > 0 and not is_new:
        lvl_discount = amount * level_info['discount']
        total_rub = round(total_rub - lvl_discount, 2)
        discount_text += f"\n{level_info['label']} — скидка <b>{lvl_discount:,.2f} ₽</b>"

    usdt_amount = round(total_rub / USDT_RUB_RATE, 2)
    effective_rate = round(total_rub / amount, 2)

    order_id = await add_order(
        user_id=message.from_user.id,
        username=message.from_user.username or "no_username",
        amount_yuan=amount,
        currency="RUB",
        rate=effective_rate,
        total=total_rub,
        requisites=data["requisites"],
        contact=message.text,
        qr=data.get("qr", ""),
        referrer_id=referrer_id,
        receiver_type=receiver_type,
    )

    await state.clear()
    completed_count = await get_completed_orders_count()

    pay_block = "━━━━━━━━━━━━━━━━━━━━\n🔐 <b>ОПЛАТА (выберите способ):</b>\n\n"
    if SBP_PHONE:
        pay_block += (
            f"1️⃣ <b>🟣 СБП — рубли, мгновенно:</b>\n"
            f"   🏦 Банк: <b>{SBP_BANK}</b>\n"
            f"   📱 Телефон: <code>{SBP_PHONE}</code>\n"
            f"   💳 Сумма: <b>{total_rub:,.2f} ₽</b>\n\n"
        )
    if WALLET_ADDRESS:
        pay_block += (
            f"2️⃣ <b>🟢 USDT (TRC20):</b>\n"
            f"   📍 Адрес: <code>{WALLET_ADDRESS}</code>\n"
            f"   💵 Сумма: <b>{usdt_amount} USDT</b>\n\n"
        )
    if BYBIT_USERNAME:
        pay_block += (
            f"3️⃣ <b>🟡 Bybit P2P — эскроу:</b>\n"
            f"   📱 Ник: <b>{BYBIT_USERNAME}</b>\n"
            f"   💵 Сумма: <b>{usdt_amount} USDT</b>\n\n"
        )
    if not SBP_PHONE and not WALLET_ADDRESS and not BYBIT_USERNAME:
        pay_block += "⚠️ Способы оплаты не настроены. Свяжитесь с @AmadeoMeder\n\n"

    large_note = ""
    if amount >= LARGE_AMOUNT_THRESHOLD:
        large_note = "💎 <b>Крупная сумма!</b> Менеджер согласует индивидуальный курс.\n\n"

    result_text = (
        f"✅ <b>Заявка #{order_id} создана!</b>\n\n"
        f"{RECEIVER_MAP.get(receiver_type, receiver_type)}\n"
        f"💰 К получению: <b>{amount:,.2f} ¥</b>\n"
        f"💳 К оплате: <b>{total_rub:,.2f} ₽</b>\n"
        f"💱 Курс: <code>{effective_rate} ₽/¥</code>{discount_text}\n\n"
        f"{large_note}{pay_block}"
        f"После оплаты нажмите «💳 Я оплатил».\n\n"
        f"⏱️ Инвойс действителен: <b>{ORDER_EXPIRE_MINUTES} минут</b>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🛡️ <b>ГАРАНТИИ:</b>\n"
        f"✅ Выполнено сделок: <b>{completed_count}</b>\n"
        f"⭐ Отзывы: {REVIEW_CHANNEL}\n"
        f"💬 Поддержка: @AmadeoMeder\n\n"
        f"⏱️ Среднее время: 5-15 минут"
    )

    keyboard = get_payment_keyboard(order_id)
    img = get_image("order.png")
    if img:
        await message.answer_photo(photo=img, caption=result_text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await message.answer(result_text, reply_markup=keyboard, parse_mode="HTML")

    admin_keyboard = get_payment_confirm_keyboard(order_id, message.from_user.id)
    large_admin_note = "\n💎 <b>КРУПНАЯ СУММА</b> — согласовать индивидуальный курс!" if amount >= LARGE_AMOUNT_THRESHOLD else ""
    admin_text = (
        f"🆕 <b>Новая заявка #{order_id}!</b>\n\n"
        f"👤 <b>От:</b> @{message.from_user.username or 'без username'}{' 🎁НОВЫЙ' if is_new else ''}\n"
        f"📋 <b>Получение:</b> {RECEIVER_MAP.get(receiver_type, receiver_type)}\n"
        f"💰 <b>Сумма:</b> {amount:,.2f} ¥\n"
        f"💳 <b>К оплате:</b> {total_rub:,.2f} ₽ ({usdt_amount} USDT)\n"
        f"💱 <b>Курс:</b> {effective_rate} ₽/¥\n\n"
        f"📋 <b>Реквизиты:</b>\n{data['requisites']}\n\n"
        f"📞 <b>Контакт:</b> {message.text}\n\n"
        f"📊 <b>Статус:</b> 💳 Ожидает оплаты\n{large_admin_note}\n\n"
        f"⏰ <i>{datetime.now().strftime('%d.%m.%Y %H:%M')}</i>"
    )
    qr = data.get("qr", "")
    if qr and not qr.startswith("http"):
        try:
            await bot.send_photo(ADMIN_ID, photo=qr, caption=admin_text, reply_markup=admin_keyboard, parse_mode="HTML")
        except Exception as e:
            logger.error(f"Не удалось отправить QR: {e}")
            await bot.send_message(ADMIN_ID, admin_text, reply_markup=admin_keyboard, parse_mode="HTML")
    else:
        await bot.send_message(ADMIN_ID, admin_text, reply_markup=admin_keyboard, parse_mode="HTML")

    asyncio.create_task(expire_order(order_id, message.from_user.id))
    logger.info(f"Создана заявка #{order_id} (тип={receiver_type}, крупная={amount >= LARGE_AMOUNT_THRESHOLD})")


@router.message(Command("my_orders"))
async def cmd_my_orders(message: Message):
    from db import get_user_orders
    orders = await get_user_orders(message.from_user.id)
    if not orders:
        await message.answer("📋 Нет заявок", parse_mode="HTML")
        return
    text = "📋 <b>Ваши заявки:</b>\n\n"
    for o in orders:
        s = STATUS_MAP.get(o['status'], "")
        text += f"{s} #{o['id']} | {o['amount_yuan']:,.0f} ¥ | {o['total']:,.0f} ₽\n"
    await message.answer(text, parse_mode="HTML")


@router.message(Command("admin_orders"))
async def cmd_admin_orders(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        await message.answer("📋 Заявок пока нет.")
        return
    for o in orders:
        s = STATUS_MAP.get(o['status'], "")
        large_mark = " 💎" if o['amount_yuan'] >= LARGE_AMOUNT_THRESHOLD else ""
        text = f"📋 <b>#{o['id']}{large_mark}</b>\n👤 @{o['username']}\n💰 {o['amount_yuan']:,.0f} ¥\n💳 {o['total']:,.0f} ₽\n📊 {s}"
        await message.answer(text, parse_mode="HTML")


@router.message(Command("export"))
async def cmd_export(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    from db import export_orders_csv, check_db
    total, done = await check_db()
    if total == 0:
        await message.answer("📥 Нет заявок для экспорта.")
        return
    csv_data = await export_orders_csv()
    file = BufferedInputFile(csv_data.encode("utf-8"), filename=f"chinapay_{datetime.now().strftime('%Y%m%d_%H%M')}.csv")
    await message.answer_document(document=file, caption=f"📥 <b>Экспорт</b>\nВсего: {total} | Выполнено: {done}", parse_mode="HTML")


@router.message(Command("find"))
async def cmd_find(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒 Доступ запрещён.")
        return
    query = message.text.replace("/find", "").strip()
    if not query:
        await message.answer(
            "🔍 <b>Поиск заявок</b>\n\n"
            "Используйте:\n"
            "/find @username\n"
            "/find 89012345678\n"
            "/find 3000\n"
            "/find #123\n\n"
            "Найдёт заявки по username, контакту, сумме или ID.",
            parse_mode="HTML"
        )
        return
    from db import search_orders
    results = await search_orders(query)
    if not results:
        await message.answer(f"❌ Ничего не найдено по запросу: <b>{query}</b>", parse_mode="HTML")
        return
    text = f"🔍 <b>Найдено: {len(results)} заявок</b>\n\n"
    for o in results:
        s = STATUS_MAP.get(o['status'], "")
        large_mark = " 💎" if o['amount_yuan'] >= LARGE_AMOUNT_THRESHOLD else ""
        text += (
            f"📋 <b>#{o['id']}{large_mark}</b> {s}\n"
            f"👤 @{o['username']}\n"
            f"💰 {o['amount_yuan']:,.0f} ¥ | 💳 {o['total']:,.0f} ₽\n"
            f"📞 {o['contact']}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
        )
    await message.answer(text, parse_mode="HTML")


# ===== КНОПКИ ОПЛАТЫ =====

@router.callback_query(F.data.startswith("paid_"))
async def cb_paid(callback: CallbackQuery):
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    order = await get_order(order_id)
    if callback.from_user.id != order['user_id']:
        await callback.answer("Это не ваша заявка", show_alert=True)
        return
    if order['status'] == 'expired':
        await callback.answer("Инвойс истёк. Создайте новую заявку.", show_alert=True)
        return
    if order['status'] not in ('new', 'pending_payment'):
        await callback.answer("Заявка уже в обработке.", show_alert=True)
        return
    await update_order_status(order_id, "pending_payment")
    try:
        if callback.message.caption:
            await callback.message.edit_caption(caption=callback.message.caption + "\n\n💳 Оплата подтверждена. Ждём проверки.", parse_mode="HTML")
        else:
            await callback.message.edit_text(callback.message.text + "\n\n💳 Оплата подтверждена. Ждём проверки.")
    except:
        pass
    admin_keyboard = get_payment_confirm_keyboard(order_id, order['user_id'])
    admin_msg = f"💳 <b>Клиент подтвердил оплату!</b>\n\nЗаявка #{order_id}\n@{order['username']}\nПроверьте и подтвердите."
    qr = order['qr'] if 'qr' in order.keys() else ""
    if qr and not qr.startswith("http"):
        try:
            await bot.send_photo(ADMIN_ID, photo=qr, caption=admin_msg, reply_markup=admin_keyboard, parse_mode="HTML")
        except:
            await bot.send_message(ADMIN_ID, admin_msg, reply_markup=admin_keyboard, parse_mode="HTML")
    else:
        await bot.send_message(ADMIN_ID, admin_msg, reply_markup=admin_keyboard, parse_mode="HTML")
    await callback.answer("Отправлено менеджеру")


@router.callback_query(F.data.startswith("confirm_"))
async def cb_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    order = await get_order(order_id)
    await update_order_status(order_id, "paid")
    kb = get_order_actions(order_id, order['user_id'])
    try:
        if callback.message.caption:
            await callback.message.edit_caption(caption=callback.message.caption + "\n\n✅ Оплата получена. Оплатите юани по QR магазина.", reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(callback.message.text + "\n\n✅ Оплата получена.", reply_markup=kb)
    except:
        pass
    try:
        await bot.send_message(order['user_id'], f"✅ Оплата #{order_id} получена! Запускаем перевод в Китай.")
    except:
        pass
    await callback.answer("Подтверждено")


# ===== КНОПКИ АДМИНА =====

@router.callback_query(F.data.startswith("work_"))
async def cb_work(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    await update_order_status(order_id, "in_work")
    order = await get_order(order_id)
    kb = get_order_actions(order_id, order['user_id'])
    try:
        if callback.message.caption:
            await callback.message.edit_caption(caption=callback.message.caption + "\n\n⏳ Статус: В работе", reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(callback.message.text + "\n\n⏳ Статус: В работе", reply_markup=kb, parse_mode="HTML")
    except:
        pass
    try:
        await bot.send_message(order['user_id'], f"⏳ Заявка #{order_id} в работе!")
    except:
        pass
    await callback.answer("✅ Обновлено")


@router.callback_query(F.data.startswith("done_"))
async def cb_done(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import update_order_status, get_order, add_referral_bonus, update_user_total
    order_id = int(callback.data.split("_")[1])
    order = await get_order(order_id)
    await update_order_status(order_id, "done")
    await update_user_total(order['user_id'])

    total_done = await get_completed_orders_count()
    log_text = (
        f"✅ <b>Сделка #{order_id} завершена!</b>\n\n"
        f"💰 Сумма: <b>{order['amount_yuan']:,.0f} ¥</b>\n"
        f"💳 Оплачено: <b>{order['total']:,.0f} ₽</b>\n"
        f"📊 Всего выполнено: <b>{total_done}</b>\n\n"
        f"⭐ Клиент, оставьте видео-отзыв: {REVIEW_CHANNEL}"
    )
    try:
        await bot.send_message(CHANNEL_ID, log_text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Не удалось опубликовать лог: {e}")

    referrer_id = order['referrer_id'] if 'referrer_id' in order.keys() else None
    if referrer_id:
        await add_referral_bonus(referrer_id, REFERRAL_BONUS)
        try:
            await bot.send_message(referrer_id, f"🎁 <b>Бонус {REFERRAL_BONUS} ₽ начислен!</b>\nДруг завершил сделку #{order_id}.", parse_mode="HTML")
        except:
            pass

    kb = get_order_actions(order_id, order['user_id'])
    try:
        if callback.message.caption:
            await callback.message.edit_caption(caption=callback.message.caption + "\n\n✅ Статус: Выполнена", reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(callback.message.text + "\n\n✅ Статус: Выполнена", reply_markup=kb, parse_mode="HTML")
    except:
        pass

    await state.set_state(AdminState.waiting_receipt)
    await state.update_data(receipt_order_id=order_id, receipt_user_id=order['user_id'])
    receipt_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⏭️ Пропустить чек", callback_data="skip_receipt")],
    ])
    await callback.message.answer(
        f"📄 <b>Отправьте чек об оплате для заявки #{order_id}</b>\n\n"
        f"После получения чека бот отправит клиенту уведомление + чек.\nЕсли чека нет — нажмите «Пропустить».",
        reply_markup=receipt_keyboard,
        parse_mode="HTML"
    )
    await callback.answer("✅ Обновлено")


@router.callback_query(AdminState.waiting_receipt, F.data == "skip_receipt")
async def skip_receipt(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await send_completion_notification(data.get('receipt_user_id'), data.get('receipt_order_id'), None)
    await state.clear()
    await callback.message.edit_text("⏭️ Чек пропущен. Клиент уведомлён о выполнении.")
    await callback.answer()


@router.message(AdminState.waiting_receipt, F.photo)
async def admin_receipt_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    order_id = data.get('receipt_order_id')
    user_id = data.get('receipt_user_id')
    await send_completion_notification(user_id, order_id, message.photo[-1].file_id)
    await state.clear()
    await message.answer(f"✅ Чек отправлен клиенту заявки #{order_id}.")


@router.message(AdminState.waiting_receipt, F.text)
async def admin_receipt_text(message: Message, state: FSMContext):
    data = await state.get_data()
    order_id = data.get('receipt_order_id')
    user_id = data.get('receipt_user_id')
    await send_completion_notification(user_id, order_id, None, receipt_text=message.text)
    await state.clear()
    await message.answer(f"✅ Чек отправлен клиенту заявки #{order_id}.")


@router.callback_query(F.data.startswith("cancel_"))
async def cb_cancel(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    await update_order_status(order_id, "cancelled")
    order = await get_order(order_id)
    kb = get_order_actions(order_id, order['user_id'])
    try:
        if callback.message.caption:
            await callback.message.edit_caption(caption=callback.message.caption + "\n\n❌ Статус: Отменена", reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(callback.message.text + "\n\n❌ Статус: Отменена", reply_markup=kb, parse_mode="HTML")
    except:
        pass
    try:
        await bot.send_message(order['user_id'], f"❌ Заявка #{order_id} отменена. По вопросам: @AmadeoMeder")
    except:
        pass
    await callback.answer("✅ Обновлено")


# ===== АДМИН-КОМАНДЫ =====

@router.message(Command("set_rate"))
async def cmd_set_rate(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    await state.set_state(AdminState.waiting_new_rate)
    await message.answer("⚙️ <b>Курс RUB</b>\n\nФормат:\n<code>500:12.9, 1000:12.85, 3000:12.8, 10000:12.75, 30000:12.7</code>", parse_mode="HTML")


@router.message(AdminState.waiting_new_rate)
async def process_new_rate(message: Message, state: FSMContext):
    try:
        pairs = message.text.strip().split(",")
        new_rates = {}
        for pair in pairs:
            t, r = pair.strip().split(":")
            new_rates[int(t)] = float(r)
        RATES["RUB"] = new_rates
        await state.clear()
        await message.answer(f"✅ Курс обновлён:\n{new_rates}")
        await post_rates_to_channel()
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


@router.message(Command("status"))
async def cmd_status(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    await message.answer(f"📊 RUB: {RATES['RUB']}\n\n💵 USDT: {RATES['USDT']}")


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        await message.answer("📊 Нет заявок")
        return
    total_sum = sum(o['amount_yuan'] for o in orders)
    total_rub = sum(o['total'] for o in orders)
    done_count = sum(1 for o in orders if o['status'] == 'done')
    large_count = sum(1 for o in orders if o['amount_yuan'] >= LARGE_AMOUNT_THRESHOLD)
    text = (
        "📊 <b>СТАТИСТИКА</b>\n\n"
        f"📋 Всего: <b>{len(orders)}</b>\n✅ Выполнено: <b>{done_count}</b>\n"
        f"💎 Крупных (от 30к¥): <b>{large_count}</b>\n\n💰 Оборот: {total_sum:,.0f} ¥ / {total_rub:,.0f} ₽"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "❓ <b>ПОМОЩЬ</b>\n\n"
        "🇨🇳 <b>ChinaPay</b> — переводы в Китай\n\n"
        "📋 <b>Команды:</b>\n"
        "/calc — курс\n/order — заявка\n/my_orders — мои заявки\n/level — мой уровень\n/ref — пригласить друга\n/reviews — отзывы\n/help — справка\n\n"
        "💰 Минимум: 500 ¥\n🕐 Работаем: <b>24/7</b>\n"
        "💳 Оплата: <b>🟣 СБП</b> / <b>🟢 USDT</b> / <b>🟡 Bybit P2P</b>\n\n"
        "⭐ <b>Уровни:</b>\n🥉 Bronze / 🥈 Silver / 🥇 Gold / 💎 Platinum\n\n"
        f"📞 Поддержка: @AmadeoMeder"
    )
    if LEGAL_STATUS:
        text += f"\n\n⚖️ <b>Юридическая информация:</b>\n   {LEGAL_STATUS}\n"
        if LEGAL_INN:
            text += f"   ИНН: <code>{LEGAL_INN}</code>\n"
    await message.answer(text, reply_markup=get_client_menu(), parse_mode="HTML")


@router.message(Command("level"))
async def cmd_level(message: Message):
    from db import get_user_level
    info = await get_user_level(message.from_user.id)
    progress = f"До следующего уровня: <b>{info['next'] - info['total']:,.0f} ¥</b>" if info['next'] else "🏆 Максимальный уровень!"
    text = (
        "⭐ <b>ВАШ УРОВЕНЬ</b>\n\n"
        f"{info['label']}\n\n"
        f"💰 Переведено: <b>{info['total']:,.0f} ¥</b>\n"
        f"🎁 Скидка: <b>{info['discount']:.2f} ₽/¥</b>\n\n{progress}"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("post_now"))
async def cmd_post_now(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    await post_rates_to_channel()
    await message.answer("✅ Карточка курсов опубликована в канал.")


# ===== АВТОПОСТИНГ КУРСОВ С ГРАФИКОМ =====

def build_chart_url(history):
    """Строит URL графика через QuickChart.io"""
    if len(history) < 2:
        return None
    labels = []
    rub_data = []
    usdt_data = []
    for h in history:
        try:
            dt = datetime.fromisoformat(h['created_at'])
            labels.append(dt.strftime("%d.%m %H:%M"))
        except:
            labels.append("")
        rub_data.append(h['rub_rate'])
        usdt_data.append(h['usdt_rate'])
    chart_config = {
        "type": "line",
        "data": {
            "labels": labels,
            "datasets": [
                {
                    "label": "₽/¥ (от 10000¥)",
                    "data": rub_data,
                    "borderColor": "#10b981",
                    "backgroundColor": "rgba(16,185,129,0.15)",
                    "fill": True,
                    "tension": 0.3
                },
                {
                    "label": "¥/USDT (от 10000¥)",
                    "data": usdt_data,
                    "borderColor": "#3b82f6",
                    "backgroundColor": "rgba(59,130,246,0.15)",
                    "fill": True,
                    "tension": 0.3
                }
            ]
        },
        "options": {
            "title": {"display": True, "text": "📈 Динамика курса ChinaPay", "fontSize": 18},
            "legend": {"display": True, "position": "bottom"},
            "scales": {"yAxes": [{"ticks": {"beginAtZero": False}}]}
        }
    }
    json_str = json.dumps(chart_config)
    encoded = urllib.parse.quote(json_str)
    return f"https://quickchart.io/chart?c={encoded}&w=800&h=400&bkg=white"


def format_delta(current, previous):
    if previous is None:
        return ""
    diff = current - previous
    if abs(diff) < 0.001:
        return "  ➡️ 0.00"
    if diff > 0:
        return f"  📈 +{diff:.2f}"
    return f"  📉 {diff:.2f}"


async def post_rates_to_channel():
    if not CHANNEL_ID:
        return
    from db import save_rate_snapshot, get_rate_history

    main_rub = RATES["RUB"].get(10000, list(RATES["RUB"].values())[-1])
    main_usdt = RATES["USDT"].get(10000, list(RATES["USDT"].values())[-1])

    history = await get_rate_history(limit=24)
    prev_rub = history[-1]['rub_rate'] if history else None
    prev_usdt = history[-1]['usdt_rate'] if history else None

    await save_rate_snapshot(main_rub, main_usdt)

    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    text = f"📊 <b>КУРСЫ CHINAPAY</b> · {now}\n\n"
    text += "🇷🇺 <b>Рубли → Юани</b>\n"
    for t, r in sorted(RATES["RUB"].items()):
        delta = ""
        if t == 10000:
            delta = format_delta(r, prev_rub)
        text += f"  от {t:,}¥ — {r} ₽/¥{delta}\n"
    text += "\n💵 <b>USDT → Юани</b>\n"
    for t, r in sorted(RATES["USDT"].items()):
        delta = ""
        if t == 10000:
            delta = format_delta(r, prev_usdt)
        text += f"  от {t:,}¥ — {r} ¥/USDT{delta}\n"
    text += "\n💎 От 30 000¥ — индивидуальный курс\n"
    text += f"🔗 Перевод: @{BOT_USERNAME}\n"
    text += f"⭐ Отзывы: {REVIEW_CHANNEL}"

    history = await get_rate_history(limit=24)
    chart_url = build_chart_url(history)

    try:
        if chart_url:
            await bot.send_photo(CHANNEL_ID, photo=chart_url, caption=text, parse_mode="HTML")
        else:
            await bot.send_message(CHANNEL_ID, text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка автопостинга: {e}")


async def scheduled_post():
    while True:
        await asyncio.sleep(3600)
        await post_rates_to_channel()


async def main():
    global BOT_USERNAME
    from db import init_db, check_db
    print("Запуск бота...")
    await init_db()
    print("База данных готова.")
    total, done = await check_db()
    print(f"📊 В базе: {total} заявок, {done} выполнено")
    try:
        me = await bot.get_me()
        BOT_USERNAME = me.username
        print(f"Подключено! Бот: @{me.username}")
    except Exception as e:
        print(f"ОШИБКА: {e}")
        return
    print("БОТ ЗАПУЩЕН!")
    asyncio.create_task(scheduled_post())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
