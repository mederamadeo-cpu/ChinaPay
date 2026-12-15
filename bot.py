import asyncio
import logging
from datetime import datetime
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, FSInputFile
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
REVIEW_CHANNEL = os.getenv("REVIEW_CHANNEL", "@chinapay_reviews")

# Сетка из 5 порогов (дешевле рынка конкурента 13.45+)
RATES = {
    "RUB": {500: 12.9, 1000: 12.85, 3000: 12.8, 10000: 12.75, 30000: 12.7},
    "USDT": {500: 6.7, 1000: 6.75, 3000: 6.8, 10000: 6.85, 30000: 6.9},
}

MIN_AMOUNT = 500
NEW_CLIENT_DISCOUNT = 0.05  # 5 копеек скидки за юань первому клиенту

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
        [InlineKeyboardButton(text="❓ Помощь", url="https://t.me/AmadeoMeder")],
    ])


def get_admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Запустить бота", callback_data="menu_start")],
        [InlineKeyboardButton(text="💱 Калькулятор", callback_data="menu_calc")],
        [InlineKeyboardButton(text="📝 Создать заявку", callback_data="menu_order")],
        [InlineKeyboardButton(text="📋 Мои заявки", callback_data="menu_my_orders")],
        [InlineKeyboardButton(text="🛠️ Админ-панель", callback_data="admin_panel")],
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
    from db import get_all_orders
    orders = await get_all_orders()
    return sum(1 for o in orders if o['status'] == 'done')


# ===== /start =====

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
            f"🎁 Первым — скидка 5 коп (применится в заявке)\n"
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


# ===== ЗАЯВКИ (с выбором способа оплаты СБП/USDT) =====

@router.message(Command("order"))
async def cmd_order(message: Message, state: FSMContext):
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

    # Определяем нового клиента (нет прошлых заявок)
    from db import add_order, get_user_orders
    past_orders = await get_user_orders(message.from_user.id)
    is_new = (len(past_orders) == 0)

    discount_text = ""
    if is_new:
        discount = amount * NEW_CLIENT_DISCOUNT
        total_rub = round(total_rub - discount, 2)
        discount_text = f"\n🎁 <b>Скидка нового клиента: −{discount:,.2f} ₽</b>"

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
    )

    await state.clear()
    completed_count = await get_completed_orders_count()

    # Формируем блок оплаты (СБП + USDT)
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
    if not SBP_PHONE and not WALLET_ADDRESS:
        pay_block += "⚠️ Способы оплаты не настроены. Свяжитесь с @AmadeoMeder\n\n"

    result_text = (
        f"✅ <b>Заявка #{order_id} создана!</b>\n\n"
        f"💰 К получению: <b>{amount:,.2f} ¥</b>\n"
        f"💳 К оплате: <b>{total_rub:,.2f} ₽</b>\n"
        f"💱 Курс: <code>{effective_rate} ₽/¥</code>{discount_text}\n\n"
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

    # Уведомление админу
    admin_keyboard = get_payment_confirm_keyboard(order_id, message.from_user.id)
    admin_text = (
        f"🆕 <b>Новая заявка #{order_id}!</b>\n\n"
        f"👤 <b>От:</b> @{message.from_user.username or 'без username'}{' 🎁НОВЫЙ' if is_new else ''}\n"
        f"💰 <b>Сумма:</b> {amount:,.2f} ¥\n"
        f"💳 <b>К оплате:</b> {total_rub:,.2f} ₽ ({usdt_amount} USDT)\n"
        f"💱 <b>Курс:</b> {effective_rate} ₽/¥\n\n"
        f"📋 <b>Реквизиты получателя:</b>\n{data['requisites']}\n\n"
        f"📞 <b>Контакт:</b> {message.text}\n\n"
        f"📊 <b>Статус:</b> 💳 Ожидает оплаты\n\n"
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
    logger.info(f"Создана заявка #{order_id} (новый={is_new})")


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
        await message.answer("📋 Нет заявок")
        return
    for o in orders:
        s = STATUS_MAP.get(o['status'], "")
        text = (
            f"📋 <b>#{o['id']}</b>\n👤 @{o['username']}\n"
            f"💰 {o['amount_yuan']:,.0f} ¥\n💳 {o['total']:,.0f} ₽\n📊 {s}"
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
async def cb_done(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    await update_order_status(order_id, "done")
    order = await get_order(order_id)
    kb = get_order_actions(order_id, order['user_id'])
    try:
        if callback.message.caption:
            await callback.message.edit_caption(caption=callback.message.caption + "\n\n✅ Статус: Выполнена", reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(callback.message.text + "\n\n✅ Статус: Выполнена", reply_markup=kb, parse_mode="HTML")
    except:
        pass
    try:
        await bot.send_message(order['user_id'], f"✅ Заявка #{order_id} выполнена! Спасибо. ⭐ Оставьте отзыв: {REVIEW_CHANNEL}")
    except:
        pass
    await callback.answer("✅ Обновлено")
    logger.info(f"Заявка #{order_id} → Выполнена")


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
    new_count = sum(1 for o in orders if o['status'] == 'new')
    done_count = sum(1 for o in orders if o['status'] == 'done')
    text = (
        "📊 <b>СТАТИСТИКА</b>\n\n"
        f"📋 Всего: <b>{len(orders)}</b>\n🆕 Новых: <b>{new_count}</b>\n"
        f"✅ Выполнено: <b>{done_count}</b>\n\n💰 Оборот: {total_sum:,.0f} ¥ / {total_rub:,.0f} ₽"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "❓ <b>ПОМОЩЬ</b>\n\n"
        "🇨🇳 <b>ChinaPay</b> — переводы в Китай\n\n"
        "📋 <b>Команды:</b>\n"
        "/calc — курс\n/order — заявка\n/my_orders — мои заявки\n/help — справка\n\n"
        "💰 Минимум: 500 ¥\n⏱️ Время: 5-15 мин\n🕐 Работаем: <b>24/7</b>\n"
        "💳 Оплата: <b>СБП</b> или <b>USDT</b>\n🎁 Первым — скидка 5 коп\n\n"
        "🛡️ <b>Гарант:</b> деньги заморожены до подтверждения получения юаней\n\n"
        f"⭐ Отзывы: {REVIEW_CHANNEL}\n📞 Поддержка: @AmadeoMeder"
    )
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
    try:
        await bot.send_message(CHANNEL_ID, text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Ошибка: {e}")


async def scheduled_post():
    while True:
        await asyncio.sleep(3600)
        await post_rates_to_channel()


async def main():
    from db import init_db
    print("Запуск бота...")
    await init_db()
    print("База данных готова.")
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
