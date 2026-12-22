import asyncio
import logging
from datetime import datetime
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
LARGE_AMOUNT_THRESHOLD = 30000  # порог для индивидуального курса

RATES = {
    "RUB": {500: 12.9, 1000: 12.85, 3000: 12.8, 10000: 12.75, 30000: 12.7},
    "USDT": {500: 6.7, 1000: 6.75, 3000: 6.8, 10000: 6.85, 30000: 6.9},
}

MIN_AMOUNT = 500
NEW_CLIENT_DISCOUNT = 0.05
MAX_ORDERS_PER_HOUR = 15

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
}


def get_client_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Запустить бота", callback_data="menu_start")],
        [InlineKeyboardButton(text="💱 Калькулятор курса", callback_data="menu_calc")],
        [InlineKeyboardButton(text="📝 Создать заявку", callback_data="menu_order")],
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
    print(f"📊 Счётчик: {done} выполненных из {total} всего")
    return done


# ===== ФУНКЦИЯ ОТПРАВКИ УВЕДОМЛЕНИЯ КЛИЕНТУ С ЧЕКОМ =====

async def send_completion_notification(user_id, order_id, receipt_file_id=None, receipt_text=None):
    """Отправляет клиенту уведомление о выполнении + чек (если есть)"""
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
        notification_text += (
            f"📄 <b>Чек об оплате:</b>\n"
            f"{receipt_text}\n\n"
        )
    
    notification_text += (
        f"📹 <b>Пожалуйста, запишите короткий видео-отзыв:</b>\n"
        f"1. Откройте экран получения юаней (AliPay/WeChat)\n"
        f"2. Запишите видео 10-15 секунд\n"
        f"3. Отправьте в канал: {REVIEW_CHANNEL}\n\n"
        f"Ваш отзыв поможет другим клиентам решиться на перевод! 💪\n\n"
        f"Спасибо за доверие! 🙏"
    )
    
    try:
        if receipt_file_id:
            await bot.send_photo(
                user_id,
                photo=receipt_file_id,
                caption=notification_text,
                reply_markup=review_keyboard,
                parse_mode="HTML"
            )
        else:
            await bot.send_message(
                user_id,
                notification_text,
                reply_markup=review_keyboard,
                parse_mode="HTML"
            )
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
                logger.info(f"Реферал: {referrer_id} → {message.from_user.id}")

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
        "⚠️ Мы НЕ берём комиссию за «гарант».\n"
        "Наш заработок — разница курсов (прозрачно).\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "👋 Добро пожаловать!\n\n"
        "Выберите действие в меню ниже 👇"
    )
    keyboard = get_admin_menu() if is_admin(message.from_user.id) else get_client_menu()
    img = get_image("welcome.png")
    if img:
        await message.answer_photo(photo=img, caption=text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    logger.info(f"Пользователь {message.from_user.id} запустил /start (ref={ref_code})")


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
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
        "⚠️ Мы НЕ берём комиссию за «гарант».\n"
        "Наш заработок — разница курсов (прозрачно).\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "👋 Добро пожаловать!\n\n"
        "Выберите действие в меню ниже 👇"
    )
    keyboard = get_admin_menu() if is_admin(message.from_user.id) else get_client_menu()
    img = get_image("welcome.png")
    if img:
        await message.answer_photo(photo=img, caption=text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    logger.info(f"Пользователь {message.from_user.id} запустил /start")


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
        f"🔗 <b>Ваша ссылка:</b>\n"
        f"<code>{ref_link}</code>\n\n"
        f"📋 <b>Как это работает:</b>\n"
        f"1. Отправьте ссылку другу\n"
        f"2. Друг создаёт заявку через вашу ссылку\n"
        f"3. После выполнения его заявки — вам начисляется {REFERRAL_BONUS} ₽\n"
        f"4. Бонус применяется как скидка на следующий перевод"
    )
    try:
        await callback.message.edit_text(text, parse_mode="HTML")
    except:
        await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.message(Command("ref"))
async def cmd_ref(message: Message):
    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}"
    from db import get_referral_stats
    stats = await get_referral_stats(message.from_user.id)
    text = (
        "🎁 <b>ВАША РЕФЕРАЛЬНАЯ ССЫЛКА</b>\n\n"
        f"💰 Бонус: {REFERRAL_BONUS} ₽ за друга\n"
        f"👥 Приглашено: {stats['count']}\n"
        f"💵 Заработано: {stats['total']:,.0f} ₽\n\n"
        f"🔗 Ссылка:\n<code>{ref_link}</code>"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("reviews"))
async def cmd_reviews(message: Message):
    await message.answer(
        f"⭐ <b>Отзывы клиентов</b>\n\n"
        f"Читайте реальные отзывы в канале:\n"
        f"👉 {REVIEW_CHANNEL}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⭐ Открыть отзывы", url=f"https://t.me/{REVIEW_CHANNEL.replace('@','')}")],
        ]),
        parse_mode="HTML"
    )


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
    text += "\n💎 <b>От 30 000¥</b> — индивидуальный курс, напишите @AmadeoMeder"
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
    csv_bytes = csv_data.encode("utf-8")
    filename = f"chinapay_orders_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    file = BufferedInputFile(csv_bytes, filename=filename)
    await callback.message.answer_document(
        document=file,
        caption=f"📥 <b>Экспорт заявок</b>\n\nВсего: {total} | Выполнено: {done}",
        parse_mode="HTML"
    )
    await callback.answer("Экспорт готов")
    logger.info(f"Админ {callback.from_user.id} выгрузил CSV ({total} заявок)")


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
        "🎁 <b>РЕФЕРАЛЬНАЯ СТАТИСТИКА</b>\n\n"
        f"📋 Заявок с рефералом: <b>{len(ref_orders)}</b>\n"
        f"✅ Выполнено (бонус начислен): <b>{total_bonuses // REFERRAL_BONUS}</b>\n"
        f"💰 Всего бонусов: <b>{total_bonuses} ₽</b>\n\n"
        f"💵 Бонус за друга: <b>{REFERRAL_BONUS} ₽</b>"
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
    
    # Для крупных сумм — предлагаем индивидуальный курс
    if amount_yuan >= LARGE_AMOUNT_THRESHOLD:
        result = (
            "💎 <b>КРУПНАЯ СУММА — ИНДИВИДУАЛЬНЫЙ КУРС</b>\n\n"
            f"Вы указали <b>{amount_yuan:,.0f} ¥</b> — это крупная сумма.\n\n"
            f"Для таких переводов мы предлагаем <b>индивидуальный курс</b>,\n"
            f"который будет выгоднее стандартного!\n\n"
            f"📞 Напишите лично: @AmadeoMeder\n"
            f"Или оставьте заявку — менеджер свяжется с вами."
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
            f"🎁 Первым — скидка 5 коп\n"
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
        await message.answer(f"⚠️ Лимит: {MAX_ORDERS_PER_HOUR} заявок в час. Попробуйте позже.", parse_mode="HTML")
        return
    await state.set_state(OrderState.waiting_amount)
    await message.answer(f"📝 <b>ЗАЯВКА</b>\n\nСумма в юанях:\nМинимум: {MIN_AMOUNT} ¥\n\n💎 Для сумм от 30 000¥ — индивидуальный курс, напишите @AmadeoMeder", parse_mode="HTML")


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
    
    # Для крупных сумм — предупреждение об индивидуальном курсе
    if amount >= LARGE_AMOUNT_THRESHOLD:
        await message.answer(
            f"💎 <b>Крупная сумма: {amount:,.0f} ¥</b>\n\n"
            f"Для таких переводов действует <b>индивидуальный курс</b>,\n"
            f"который будет выгоднее стандартного!\n\n"
            f"Продолжите оформление — менеджер свяжется с вами\n"
            f"и согласует лучший курс.\n\n"
            f"Или напишите лично: @AmadeoMeder",
            parse_mode="HTML"
        )
    
    await state.update_data(amount_yuan=amount)
    await state.set_state(OrderState.waiting_requisites)
    await message.answer(
        "✅ Сумма принята.\n\n📋 <b>Реквизиты получателя в Китае:</b>\n"
        "- Номер AliPay или WeChat\n- ФИО получателя",
        parse_mode="HTML"
    )


@router.message(OrderState.waiting_requisites)
async def order_requisites(message: Message, state: FSMContext):
    await state.update_data(requisites=message.text)
    await state.set_state(OrderState.waiting_qr)
    await message.answer(
        "✅ Реквизиты приняты.\n\n📷 <b>Отправьте фото QR-кода магазина</b>\n"
        "(AliPay / WeChat QR для оплаты)\n\n"
        "Я оплачу перевод по этому QR.\nЕсли QR нет — нажмите «Пропустить».",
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
    qr_file_id = message.photo[-1].file_id
    await state.update_data(qr=qr_file_id)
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
    base_rate = find_rate(amount, "RUB")
    total_rub = amount * base_rate

    from db import add_order, get_user_orders, get_referrer_id, add_referral_bonus
    past_orders = await get_user_orders(message.from_user.id)
    is_new = (len(past_orders) == 0)

    referrer_id = await get_referrer_id(message.from_user.id)
    referrer_bonus = 0
    if referrer_id:
        referrer_bonus = REFERRAL_BONUS
        await add_referral_bonus(referrer_id, referrer_bonus)
        logger.info(f"Начислен бонус {referrer_bonus} ₽ рефереру {referrer_id}")

    discount_text = ""
    if is_new:
        discount = amount * NEW_CLIENT_DISCOUNT
        total_rub = round(total_rub - discount, 2)
        discount_text = f"\n🎁 <b>Скидка нового клиента: −{discount:,.2f} ₽</b>"
    if referrer_bonus > 0:
        total_rub = round(total_rub - referrer_bonus, 2)
        discount_text += f"\n🎁 <b>Бонус за друга: −{referrer_bonus} ₽</b>"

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
    )

    await state.clear()
    completed_count = await get_completed_orders_count()

    pay_block = "━━━━━━━━━━━━━━━━━━━━\n🔐 <b>ОПЛАТА (выберите способ):</b>\n\n"
    if SBP_PHONE:
        pay_block += (
            f"1️⃣ <b>СБП — рубли, мгновенно:</b>\n"
            f"   🏦 Банк: <b>{SBP_BANK}</b>\n"
            f"   📱 Телефон: <code>{SBP_PHONE}</code>\n"
            f"   💳 Сумма: <b>{total_rub:,.2f} ₽</b>\n\n"
        )
    if WALLET_ADDRESS:
        pay_block += (
            f"2️⃣ <b>USDT (TRC20):</b>\n"
            f"   📍 Адрес: <code>{WALLET_ADDRESS}</code>\n"
            f"   💵 Сумма: <b>{usdt_amount} USDT</b>\n\n"
        )
    if BYBIT_USERNAME:
        pay_block += (
            f"3️⃣ <b>Bybit P2P — эскроу платформы:</b>\n"
            f"   🟡 Ваши USDT заморожены Bybit до получения юаней\n"
            f"   📱 Ник продавца: <b>{BYBIT_USERNAME}</b>\n"
        )
        if BYBIT_P2P_LINK:
            pay_block += f"   🔗 Ссылка: {BYBIT_P2P_LINK}\n"
        else:
            pay_block += f"   🔗 Ссылка: https://p2p.bybit.com\n"
        pay_block += (
            f"   💵 Сумма: <b>{usdt_amount} USDT</b>\n"
            f"   ⚡ Комиссия: 0%\n\n"
        )
    if not SBP_PHONE and not WALLET_ADDRESS and not BYBIT_USERNAME:
        pay_block += "⚠️ Способы оплаты не настроены. Свяжитесь с @AmadeoMeder\n\n"

    # Добавляем пометку для крупных сумм
    large_amount_note = ""
    if amount >= LARGE_AMOUNT_THRESHOLD:
        large_amount_note = (
            f"💎 <b>Крупная сумма!</b> Менеджер свяжется с вами\n"
            f"и согласует <b>индивидуальный курс</b>.\n\n"
        )

    result_text = (
        f"✅ <b>Заявка #{order_id} создана!</b>\n\n"
        f"💰 К получению: <b>{amount:,.2f} ¥</b>\n"
        f"💳 К оплате: <b>{total_rub:,.2f} ₽</b>\n"
        f"💱 Курс: <code>{effective_rate} ₽/¥</code>{discount_text}\n\n"
        f"{large_amount_note}"
        f"{pay_block}"
        f"После оплаты нажмите «💳 Я оплатил».\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🛡️ <b>ГАРАНТИИ:</b>\n"
        f"✅ Выполнено сделок: <b>{completed_count}</b>\n"
        f"⭐ Отзывы: {REVIEW_CHANNEL}\n"
        f"💬 Поддержка: @AmadeoMeder\n\n"
        f"⏱️ Среднее время: 5-15 минут"
    )

    img = get_image("order.png")
    keyboard = get_payment_keyboard(order_id)
    if img:
        await message.answer_photo(photo=img, caption=result_text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await message.answer(result_text, reply_markup=keyboard, parse_mode="HTML")

    admin_keyboard = get_payment_confirm_keyboard(order_id, message.from_user.id)
    
    # Пометка для админа о крупной сумме
    large_admin_note = ""
    if amount >= LARGE_AMOUNT_THRESHOLD:
        large_admin_note = "\n💎 <b>КРУПНАЯ СУММА</b> — согласовать индивидуальный курс!"
    
    admin_text = (
        f"🆕 <b>Новая заявка #{order_id}!</b>\n\n"
        f"👤 <b>От:</b> @{message.from_user.username or 'без username'}{' 🎁НОВЫЙ' if is_new else ''}"
        f"{' (реферал)' if referrer_id else ''}\n"
        f"💰 <b>Сумма:</b> {amount:,.2f} ¥\n"
        f"💳 <b>К оплате:</b> {total_rub:,.2f} ₽ ({usdt_amount} USDT)\n"
        f"💱 <b>Курс:</b> {effective_rate} ₽/¥\n\n"
        f"📋 <b>Реквизиты получателя:</b>\n{data['requisites']}\n\n"
        f"📞 <b>Контакт:</b> {message.text}\n\n"
        f"📊 <b>Статус:</b> 💳 Ожидает оплаты\n\n"
        f"{large_admin_note}"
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
        if qr and qr.startswith("http"):
            admin_text += f"\n\n🔗 <b>QR:</b> {qr}"
        await bot.send_message(ADMIN_ID, admin_text, reply_markup=admin_keyboard, parse_mode="HTML")
    logger.info(f"Создана заявка #{order_id} (новый={is_new}, реферал={referrer_id}, крупная={amount >= LARGE_AMOUNT_THRESHOLD})")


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
        await message.answer("🔒 Доступ запрещён.")
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        await message.answer("📋 Заявок пока нет.")
        return
    for o in orders:
        s = STATUS_MAP.get(o['status'], "")
        large_mark = " 💎" if o['amount_yuan'] >= LARGE_AMOUNT_THRESHOLD else ""
        text = (
            f"📋 <b>#{o['id']}{large_mark}</b>\n👤 @{o['username']}\n"
            f"💰 {o['amount_yuan']:,.0f} ¥\n💳 {o['total']:,.0f} ₽\n📊 {s}"
        )
        await message.answer(text, parse_mode="HTML")


@router.message(Command("export"))
async def cmd_export(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒 Доступ запрещён.")
        return
    from db import export_orders_csv, check_db
    total, done = await check_db()
    if total == 0:
        await message.answer("📥 Нет заявок для экспорта.")
        return
    csv_data = await export_orders_csv()
    csv_bytes = csv_data.encode("utf-8")
    filename = f"chinapay_orders_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    file = BufferedInputFile(csv_bytes, filename=filename)
    await message.answer_document(
        document=file,
        caption=f"📥 <b>Экспорт заявок</b>\n\nВсего: {total} | Выполнено: {done}",
        parse_mode="HTML"
    )
    logger.info(f"Админ {message.from_user.id} выгрузил CSV ({total} заявок)")


# ===== КНОПКИ ОПЛАТЫ =====

@router.callback_query(F.data.startswith("paid_"))
async def cb_paid(callback: CallbackQuery):
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    order = await get_order(order_id)
    if callback.from_user.id != order['user_id']:
        await callback.answer("Это не ваша заявка", show_alert=True)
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
    admin_msg = f"💳 <b>Клиент подтвердил оплату!</b>\n\nЗаявка #{order_id}\n@{order['username']}\nПроверьте СБП/USDT и подтвердите."
    qr = order['qr'] if 'qr' in order.keys() else ""
    if qr and not qr.startswith("http"):
        try:
            await bot.send_photo(ADMIN_ID, photo=qr, caption=admin_msg, reply_markup=admin_keyboard, parse_mode="HTML")
        except:
            await bot.send_message(ADMIN_ID, admin_msg, reply_markup=admin_keyboard, parse_mode="HTML")
    else:
        await bot.send_message(ADMIN_ID, admin_msg, reply_markup=admin_keyboard, parse_mode="HTML")
    await callback.answer("Отправлено менеджеру")
    logger.info(f"Заявка #{order_id} → ожидает проверки оплаты")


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
    logger.info(f"Заявка #{order_id} → оплата получена")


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
    logger.info(f"Заявка #{order_id} → В работе")


@router.callback_query(F.data.startswith("done_"))
async def cb_done(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import update_order_status, get_order, add_referral_bonus
    order_id = int(callback.data.split("_")[1])
    order = await get_order(order_id)
    print(f"🔧 Админ {callback.from_user.id} нажал 'Выполнена' для заявки #{order_id}")
    await update_order_status(order_id, "done")

    # Публичный лог сделки в канал
    total_done = await get_completed_orders_count()
    log_text = (
        f"✅ <b>Сделка #{order_id} завершена!</b>\n\n"
        f"💰 Сумма: <b>{order['amount_yuan']:,.0f} ¥</b>\n"
        f"💳 Оплачено: <b>{order['total']:,.0f} ₽</b>\n"
        f"⏱️ Выполнено за ~10 минут\n"
        f"📊 Всего выполнено сделок: <b>{total_done}</b>\n\n"
        f"⭐ Клиент, оставьте видео-отзыв: {REVIEW_CHANNEL}"
    )
    try:
        await bot.send_message(CHANNEL_ID, log_text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Не удалось опубликовать лог: {e}")

    # Начисляем бонус рефереру
    referrer_id = order['referrer_id'] if 'referrer_id' in order.keys() else None
    if referrer_id:
        await add_referral_bonus(referrer_id, REFERRAL_BONUS)
        try:
            await bot.send_message(
                referrer_id,
                f"🎁 <b>Бонус {REFERRAL_BONUS} ₽ начислен!</b>\n\n"
                f"Ваш друг завершил сделку #{order_id}.\n"
                f"Бонус будет применён как скидка на следующий перевод.",
                parse_mode="HTML"
            )
        except:
            pass

    kb = get_order_actions(order_id, order['user_id'])
    try:
        if callback.message.caption:
            await callback.message.edit_caption(
                caption=callback.message.caption + "\n\n✅ Статус: Выполнена",
                reply_markup=kb,
                parse_mode="HTML"
            )
        else:
            await callback.message.edit_text(
                callback.message.text + "\n\n✅ Статус: Выполнена",
                reply_markup=kb,
                parse_mode="HTML"
            )
        print(f"✅ Сообщение обновлено для заявки #{order_id}")
    except Exception as e:
        print(f"❌ Ошибка обновления сообщения: {e}")
        try:
            await callback.message.answer("✅ Заявка выполнена!", reply_markup=kb)
        except:
            pass

    # Запрашиваем чек у админа (клиенту ещё ничего не отправляем!)
    await state.set_state(AdminState.waiting_receipt)
    await state.update_data(receipt_order_id=order_id, receipt_user_id=order['user_id'])
    receipt_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⏭️ Пропустить чек", callback_data="skip_receipt")],
    ])
    await callback.message.answer(
        f"📄 <b>Отправьте чек об оплате для заявки #{order_id}</b>\n\n"
        f"После получения чека бот автоматически отправит клиенту уведомление о выполнении + чек.\n"
        f"Если чека нет — нажмите «Пропустить».",
        reply_markup=receipt_keyboard,
        parse_mode="HTML"
    )

    await callback.answer("✅ Обновлено")
    logger.info(f"Заявка #{order_id} → Выполнена (ждём чек)")


@router.callback_query(AdminState.waiting_receipt, F.data == "skip_receipt")
async def skip_receipt(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    order_id = data.get('receipt_order_id')
    user_id = data.get('receipt_user_id')
    
    await send_completion_notification(user_id, order_id, None)
    
    await state.clear()
    await callback.message.edit_text("⏭️ Чек пропущен. Клиент уведомлён о выполнении.")
    await callback.answer()


@router.message(AdminState.waiting_receipt, F.photo)
async def admin_receipt_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    order_id = data.get('receipt_order_id')
    user_id = data.get('receipt_user_id')
    receipt_file_id = message.photo[-1].file_id
    
    await send_completion_notification(user_id, order_id, receipt_file_id)
    
    await state.clear()
    await message.answer(f"✅ Чек отправлен клиенту заявки #{order_id} вместе с уведомлением о выполнении.")


@router.message(AdminState.waiting_receipt, F.text)
async def admin_receipt_text(message: Message, state: FSMContext):
    data = await state.get_data()
    order_id = data.get('receipt_order_id')
    user_id = data.get('receipt_user_id')
    
    await send_completion_notification(user_id, order_id, None, receipt_text=message.text)
    
    await state.clear()
    await message.answer(f"✅ Чек отправлен клиенту заявки #{order_id} вместе с уведомлением о выполнении.")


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
    logger.info(f"Заявка #{order_id} → Отменена")


# ===== АДМИН-КОМАНДЫ =====

@router.message(Command("set_rate"))
async def cmd_set_rate(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    await state.set_state(AdminState.waiting_new_rate)
    await message.answer("⚙️ <b>Курс RUB</b>\n\nФормат:\n<code>500:12.9, 1000:12.85, 3000:12.8, 10000:12.75, 30000:12.7</code>\n\n💎 От 30 000¥ — индивидуальный курс", parse_mode="HTML")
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
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


@router.message(Command("status"))
async def cmd_status(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒")
        return
    await message.answer(f"📊 RUB: {RATES['RUB']}\n\n💵 USDT: {RATES['USDT']}\n\n💎 От 30 000¥ — индивидуальный курс")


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
    new_count = sum(1 for o in orders if o['status'] == 'new')
    done_count = sum(1 for o in orders if o['status'] == 'done')
    large_count = sum(1 for o in orders if o['amount_yuan'] >= LARGE_AMOUNT_THRESHOLD)
    text = (
        "📊 <b>СТАТИСТИКА</b>\n\n"
        f"📋 Всего: <b>{len(orders)}</b>\n🆕 Новых: <b>{new_count}</b>\n"
        f"✅ Выполнено: <b>{done_count}</b>\n💎 Крупных (от 30к¥): <b>{large_count}</b>\n\n"
        f"💰 Оборот: {total_sum:,.0f} ¥ / {total_rub:,.0f} ₽"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "❓ <b>ПОМОЩЬ</b>\n\n"
        "🇨🇳 <b>ChinaPay</b> — переводы в Китай\n\n"
        "📋 <b>Команды:</b>\n"
        "/calc — курс\n/order — заявка\n/my_orders — мои заявки\n/ref — пригласить друга\n/reviews — отзывы\n/help — справка\n\n"
        "💰 Минимум: 500 ¥\n⏱️ Время: 5-15 мин\n🕐 Работаем: <b>24/7</b>\n"
        "💳 Оплата: <b>СБП</b> / <b>USDT</b> / <b>Bybit P2P</b>\n🎁 Первым — скидка 5 коп\n\n"
        "💎 <b>Крупные суммы (от 30 000¥):</b>\n"
        "Индивидуальный курс — напишите @AmadeoMeder\n\n"
        "🛡️ <b>Гарант:</b> деньги заморожены до подтверждения получения юаней\n\n"
        f"⭐ Отзывы: {REVIEW_CHANNEL}\n"
        f"📞 Поддержка: @AmadeoMeder"
    )
    if LEGAL_STATUS:
        text += f"\n\n⚖️ <b>Юридическая информация:</b>\n"
        text += f"   {LEGAL_STATUS}\n"
        if LEGAL_INN:
            text += f"   ИНН: <code>{LEGAL_INN}</code>\n"
        if OFFER_LINK:
            text += f"   📄 Договор оферты: {OFFER_LINK}\n"
    await message.answer(text, reply_markup=get_client_menu(), parse_mode="HTML")


async def post_rates_to_channel():
    if not CHANNEL_ID:
        return
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    text = f"📊 <b>Курсы ChinaPay на {now}</b>\n\n🇷🇺 <b>Рубли → Юани:</b>\n"
    for t, r in sorted(RATES["RUB"].items()):
        text += f"  от {t:,}¥ — {r} ₽/¥\n"
    text += "\n💵 <b>USDT → Юани:</b>\n"
    for t, r in sorted(RATES["USDT"].items()):
        text += f"  от {t:,}¥ — {r} ¥/USDT\n"
    text += "\n💎 <b>От 30 000¥</b> — индивидуальный курс, напишите @AmadeoMeder"
    try:
        await bot.send_message(CHANNEL_ID, text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка: {e}")


async def scheduled_post():
    while True:
        await asyncio.sleep(3600)
        await post_rates_to_channel()


async def main():
    from db import init_db, check_db
    print("Запуск бота...")
    await init_db()
    print("База данных готова.")
    total, done = await check_db()
    print(f"📊 В базе: {total} заявок, {done} выполнено")
    try:
        me = await bot.get_me()
        print(f"Подключено! Бот: @{me.username}")
    except Exception as e:
        print(f"ОШИБКА: {e}")
        return
    print("БОТ ЗАПУЩЕН!")
    asyncio.create_task(scheduled_post())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
