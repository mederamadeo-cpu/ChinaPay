import asyncio
import logging
from datetime import datetime
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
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

RATES = {
    "RUB": {500: 12.9, 5000: 12.8, 10000: 12.7},
    "USDT": {500: 6.7, 1000: 6.75, 5000: 6.8},
}

MIN_AMOUNT = 500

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
    waiting_contact = State()


class AdminState(StatesGroup):
    waiting_new_rate = State()


def is_admin(user_id):
    return user_id == ADMIN_ID


# ===== КЛАВИАТУРЫ =====

def get_client_menu():
    """Меню для клиентов"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀  Запустить бота", callback_data="menu_start")],
        [InlineKeyboardButton(text="💱  Калькулятор курса", callback_data="menu_calc")],
        [InlineKeyboardButton(text="📝  Создать заявку", callback_data="menu_order")],
        [InlineKeyboardButton(text="❓  Помощь", url="https://t.me/AmadeoMeder")],
    ])


def get_admin_menu():
    """Меню для админа"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀  Запустить бота", callback_data="menu_start")],
        [InlineKeyboardButton(text="💱  Калькулятор", callback_data="menu_calc")],
        [InlineKeyboardButton(text="📝  Создать заявку", callback_data="menu_order")],
        [InlineKeyboardButton(text="📋  Мои заявки", callback_data="menu_my_orders")],
        [InlineKeyboardButton(text="🛠️  Админ-панель", callback_data="admin_panel")],
        [InlineKeyboardButton(text="❓  Помощь", url="https://t.me/AmadeoMeder")],
    ])


def get_admin_panel():
    """Админ-панель с командами"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📋  Все заявки", callback_data="admin_orders_btn"),
            InlineKeyboardButton(text="📊  Статистика", callback_data="admin_stats_btn"),
        ],
        [
            InlineKeyboardButton(text="⚙️  Обновить курс", callback_data="admin_set_rate_btn"),
            InlineKeyboardButton(text="📈  Текущие курсы", callback_data="admin_status_btn"),
        ],
        [InlineKeyboardButton(text="◀️  Назад в меню", callback_data="menu_back")],
    ])


def get_currency_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇷🇺  Рубли → Юани", callback_data="calc_rub")],
        [InlineKeyboardButton(text="💵  USDT → Юани", callback_data="calc_usdt")],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="menu_back")],
    ])


def get_back_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️  Назад", callback_data="menu_back")],
    ])


def get_order_actions_keyboard(order_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⏳ В работу", callback_data=f"work_{order_id}"),
            InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_{order_id}"),
        ],
        [
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
        ],
        [
            InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={order_id}"),
        ],
    ])


def find_rate(amount, currency):
    rates = RATES.get(currency)
    if not rates:
        return None
    for threshold in sorted(rates.keys(), reverse=True):
        if amount >= threshold:
            return rates[threshold]
    return None


# ===== КОМАНДЫ =====

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    
    text = (
        "🇨🇳 <b>CHINAPAY — ПЕРЕВОДЫ В КИТАЙ</b>\n\n"
        "⚡ <b>5 МИНУТ</b> — средний перевод\n"
        "🛡️ <b>ГАРАНТ</b> — эскроу-защита\n"
        "💹 <b>ВЫГОДНЫЙ КУРС</b> — от 12.7 ₽/¥\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "👋 Добро пожаловать!\n\n"
        "Выберите действие в меню ниже 👇"
    )
    
    # Разное меню для админа и клиента
    if is_admin(message.from_user.id):
        keyboard = get_admin_menu()
    else:
        keyboard = get_client_menu()
    
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    logger.info(f"Пользователь {message.from_user.id} запустил /start")


@router.callback_query(F.data == "menu_back")
async def menu_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    text = (
        "🇨🇳 <b>CHINAPAY — ПЕРЕВОДЫ В КИТАЙ</b>\n\n"
        "⚡ <b>5 МИНУТ</b> — средний перевод\n"
        "🛡️ <b>ГАРАНТ</b> — эскроу-защита\n"
        "💹 <b>ВЫГОДНЫЙ КУРС</b> — от 12.7 ₽/¥\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "👋 Добро пожаловать!\n\n"
        "Выберите действие в меню ниже 👇"
    )
    
    if is_admin(callback.from_user.id):
        keyboard = get_admin_menu()
    else:
        keyboard = get_client_menu()
    
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "menu_start")
async def menu_start(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    text = (
        "🚀 <b>БОТ ЗАПУЩЕН</b>\n\n"
        "🇨🇳 <b>ChinaPay</b> готов к работе!\n\n"
        "Выберите действие в меню ниже 👇"
    )
    
    if is_admin(callback.from_user.id):
        keyboard = get_admin_menu()
    else:
        keyboard = get_client_menu()
    
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data == "menu_calc")
async def menu_calc(callback: CallbackQuery, state: FSMContext):
    await state.set_state(CalcState.choosing_currency)
    await callback.message.edit_text(
        "💱 <b>КАЛЬКУЛЯТОР КУРСА</b>\n\n"
        "Выберите направление обмена:",
        reply_markup=get_currency_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "menu_order")
async def menu_order(callback: CallbackQuery, state: FSMContext):
    await state.set_state(OrderState.waiting_amount)
    await callback.message.edit_text(
        "📝 <b>СОЗДАНИЕ ЗАЯВКИ</b>\n\n"
        "Введите сумму в юанях, которую нужно получить:\n"
        f"Минимум: {MIN_AMOUNT} ¥",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "menu_my_orders")
async def menu_my_orders(callback: CallbackQuery):
    from db import get_user_orders
    orders = await get_user_orders(callback.from_user.id)
    if not orders:
        text = "📋 <b>МОИ ЗАЯВКИ</b>\n\nУ вас пока нет заявок.\nСоздайте через меню 'Создать заявку'."
    else:
        text = "📋 <b>МОИ ЗАЯВКИ</b>\n\n"
        for o in orders:
            status_ru = {"new": "🆕 Новая", "in_work": "⏳ В работе", "done": "✅ Выполнена", "cancelled": "❌ Отменена"}.get(o['status'], o['status'])
            text += f"#{o['id']} | {o['amount_yuan']:,.0f} ¥ | {o['total']:,.0f} ₽ | {status_ru}\n"
    await callback.message.edit_text(text, parse_mode="HTML")


# ===== АДМИН-ПАНЕЛЬ =====

@router.callback_query(F.data == "admin_panel")
async def admin_panel(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    text = (
        "🛠️ <b>АДМИН-ПАНЕЛЬ</b>\n\n"
        "Выберите действие:"
    )
    await callback.message.edit_text(text, reply_markup=get_admin_panel(), parse_mode="HTML")


@router.callback_query(F.data == "admin_orders_btn")
async def admin_orders_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        text = "📋 <b>Все заявки</b>\n\nЗаявок пока нет."
    else:
        text = "📋 <b>Все заявки:</b>\n\n"
        for o in orders:
            status_ru = {"new": "🆕 Новая", "in_work": "⏳ В работе", "done": "✅ Выполнена", "cancelled": "❌ Отменена"}.get(o['status'], o['status'])
            text += f"#{o['id']} | {o['amount_yuan']:,.0f} ¥ | {o['total']:,.0f} ₽ | {status_ru}\n"
    await callback.message.edit_text(text, parse_mode="HTML")


@router.callback_query(F.data == "admin_stats_btn")
async def admin_stats_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        text = "📊 <b>Статистика</b>\n\nЗаявок пока нет."
    else:
        total_sum = sum(o['amount_yuan'] for o in orders)
        total_rub = sum(o['total'] for o in orders)
        new_count = sum(1 for o in orders if o['status'] == 'new')
        done_count = sum(1 for o in orders if o['status'] == 'done')
        text = (
            "📊 <b>СТАТИСТИКА</b>\n\n"
            f"📋 Всего заявок: <b>{len(orders)}</b>\n"
            f"🆕 Новых: <b>{new_count}</b>\n"
            f"✅ Выполнено: <b>{done_count}</b>\n\n"
            f"💰 <b>Общий оборот:</b>\n"
            f"{total_sum:,.0f} ¥\n"
            f"{total_rub:,.0f} ₽"
        )
    await callback.message.edit_text(text, parse_mode="HTML")


@router.callback_query(F.data == "admin_set_rate_btn")
async def admin_set_rate_btn(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    await state.set_state(AdminState.waiting_new_rate)
    await callback.message.edit_text(
        "⚙️ <b>Обновление курса RUB</b>\n\n"
        "Введите новые курсы в формате:\n"
        "<code>500:12.9, 5000:12.8, 10000:12.7</code>\n\n"
        "(через запятую, порог:курс)",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin_status_btn")
async def admin_status_btn(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    text = (
        "📊 <b>Текущие курсы</b>\n\n"
        "🇷🇺 <b>Рубли → Юани:</b>\n"
    )
    for threshold, rate in sorted(RATES["RUB"].items()):
        text += f"  от {threshold:,}¥ — <code>{rate}</code> ₽/¥\n"
    text += "\n💵 <b>USDT → Юани:</b>\n"
    for threshold, rate in sorted(RATES["USDT"].items()):
        text += f"  от {threshold:,}¥ — <code>{rate}</code> ¥/USDT\n"
    text += "\n<i>Обновлено: " + datetime.now().strftime("%d.%m.%Y %H:%M") + "</i>"
    await callback.message.edit_text(text, parse_mode="HTML")


# ===== КАЛЬКУЛЯТОР =====

@router.message(Command("calc"))
async def cmd_calc(message: Message, state: FSMContext):
    await state.set_state(CalcState.choosing_currency)
    await message.answer(
        "💱 <b>КАЛЬКУЛЯТОР КУРСА</b>\n\n"
        "Выберите направление обмена:",
        reply_markup=get_currency_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(CalcState.choosing_currency, F.data == "calc_rub")
async def on_rub_selected(callback: CallbackQuery, state: FSMContext):
    await state.update_data(currency="RUB")
    await state.set_state(CalcState.entering_amount)
    await callback.message.edit_text(
        "🇷🇺 <b>Рубли → Юани</b>\n\n"
        "Введите сумму в юанях, которую хотите получить.\n"
        f"Минимум: {MIN_AMOUNT} ¥\n\n"
        "Пример: 1500",
        reply_markup=get_back_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(CalcState.choosing_currency, F.data == "calc_usdt")
async def on_usdt_selected(callback: CallbackQuery, state: FSMContext):
    await state.update_data(currency="USDT")
    await state.set_state(CalcState.entering_amount)
    await callback.message.edit_text(
        "💵 <b>USDT → Юани</b>\n\n"
        "Введите сумму в юанях, которую хотите получить.\n"
        f"Минимум: {MIN_AMOUNT} ¥\n\n"
        "Пример: 1500",
        reply_markup=get_back_keyboard(),
        parse_mode="HTML",
    )


@router.message(CalcState.entering_amount)
async def process_amount(message: Message, state: FSMContext):
    text = message.text.strip().replace(",", ".").replace(" ", "")
    try:
        amount_yuan = float(text)
    except ValueError:
        await message.answer(
            "❌ Это не число. Введите сумму цифрами, например: 1500",
            reply_markup=get_back_keyboard(),
        )
        return
    if amount_yuan < MIN_AMOUNT:
        await message.answer(
            f"⚠️ Минимальная сумма - {MIN_AMOUNT} ¥. Введите больше.",
            reply_markup=get_back_keyboard(),
        )
        return
    data = await state.get_data()
    currency = data.get("currency")
    rate = find_rate(amount_yuan, currency)
    if rate is None:
        await message.answer(
            "❌ Не удалось подобрать курс. Попробуйте другую сумму.",
            reply_markup=get_back_keyboard(),
        )
        return
    if currency == "RUB":
        total = amount_yuan * rate
        result = (
            "✅ <b>РАСЧЁТ ГОТОВ</b>\n\n"
            f"💰 Вы получите: <b>{amount_yuan:,.2f} ¥</b>\n"
            f"💳 К оплате: <b>{total:,.2f} ₽</b>\n"
            f"💱 Курс: <code>{rate} ₽/¥</code>\n\n"
            f"⏱️ Время перевода: <i>5-15 минут</i>\n\n"
            f"Для оформления заявки нажмите кнопку ниже 👇"
        )
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 Оформить заявку", callback_data="menu_order")],
            [InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu_back")],
        ])
    else:
        total = amount_yuan / rate
        result = (
            "✅ <b>РАСЧЁТ ГОТОВ</b>\n\n"
            f"💰 Вы получите: <b>{amount_yuan:,.2f} ¥</b>\n"
            f"💳 К оплате: <b>{total:,.2f} USDT</b>\n"
            f"💱 Курс: <code>{rate} ¥/USDT</code>\n\n"
            f"⏱️ Время перевода: <i>5-15 минут</i>\n\n"
            f"Для оформления заявки нажмите кнопку ниже 👇"
        )
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 Оформить заявку", callback_data="menu_order")],
            [InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu_back")],
        ])
    await state.clear()
    await message.answer(result, reply_markup=keyboard, parse_mode="HTML")


# ===== ЗАЯВКИ =====

@router.message(Command("order"))
async def cmd_order(message: Message, state: FSMContext):
    await state.set_state(OrderState.waiting_amount)
    await message.answer(
        "📝 <b>СОЗДАНИЕ ЗАЯВКИ</b>\n\n"
        "Введите сумму в юанях, которую нужно получить:\n"
        f"Минимум: {MIN_AMOUNT} ¥",
        parse_mode="HTML",
    )


@router.message(OrderState.waiting_amount)
async def order_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 1500")
        return
    if amount < MIN_AMOUNT:
        await message.answer(f"⚠️ Минимум {MIN_AMOUNT} ¥.")
        return
    await state.update_data(amount_yuan=amount)
    await state.set_state(OrderState.waiting_requisites)
    await message.answer(
        "✅ Сумма принята.\n\n"
        "Отправьте реквизиты получателя в Китае:\n"
        "- Номер AliPay или WeChat\n"
        "- Имя получателя"
    )


@router.message(OrderState.waiting_requisites)
async def order_requisites(message: Message, state: FSMContext):
    await state.update_data(requisites=message.text)
    await state.set_state(OrderState.waiting_contact)
    await message.answer(
        "✅ Принято.\n\n"
        "Оставьте ваш контакт для связи (@username или телефон):"
    )


@router.message(OrderState.waiting_contact)
async def order_contact(message: Message, state: FSMContext):
    data = await state.get_data()
    amount = data["amount_yuan"]
    rate = find_rate(amount, "RUB")
    total = amount * rate

    from db import add_order
    order_id = await add_order(
        user_id=message.from_user.id,
        username=message.from_user.username or "no_username",
        amount_yuan=amount,
        currency="RUB",
        rate=rate,
        total=total,
        requisites=data["requisites"],
        contact=message.text,
    )

    await state.clear()
    await message.answer(
        f"✅ <b>Заявка #{order_id} создана!</b>\n\n"
        f"💰 Сумма: <b>{amount:,.2f} ¥</b>\n"
        f"💳 К оплате: <b>{total:,.2f} ₽</b>\n"
        f"💱 Курс: <code>{rate} ₽/¥</code>\n\n"
        f"⏱️ Менеджер свяжется с вами в течение 30 минут.",
        reply_markup=get_client_menu(),
        parse_mode="HTML",
    )

    # Кнопки действий для админа
    admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⏳ В работу", callback_data=f"work_{order_id}"),
            InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_{order_id}"),
        ],
        [
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
        ],
        [
            InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={message.from_user.id}"),
        ],
    ])

    await bot.send_message(
        ADMIN_ID,
        f"🆕 <b>Новая заявка #{order_id}!</b>\n\n"
        f"👤 <b>От:</b> @{message.from_user.username or 'без username'}\n"
        f"💰 <b>Сумма:</b> {amount:,.2f} ¥\n"
        f"💳 <b>К оплате:</b> {total:,.2f} ₽\n"
        f"💱 <b>Курс:</b> {rate} ₽/¥\n\n"
        f"📋 <b>Реквизиты:</b>\n{data['requisites']}\n\n"
        f"📞 <b>Контакт:</b> {message.text}\n\n"
        f"⏰ <i>{datetime.now().strftime('%d.%m.%Y %H:%M')}</i>",
        reply_markup=admin_keyboard,
        parse_mode="HTML",
    )
    logger.info(f"Создана заявка #{order_id} от @{message.from_user.username}")

    if CHANNEL_ID:
        try:
            await bot.send_message(
                CHANNEL_ID,
                f"🆕 Новая заявка #{order_id}\n"
                f"👤 От: @{message.from_user.username}\n"
                f"💰 Сумма: {amount:,.0f} ¥\n"
                f"💳 К оплате: {total:,.0f} ₽",
            )
        except Exception as e:
            logger.error(f"Ошибка публикации в канал: {e}")


@router.message(Command("my_orders"))
async def cmd_my_orders(message: Message):
    from db import get_user_orders
    orders = await get_user_orders(message.from_user.id)
    if not orders:
        await message.answer("📋 У вас пока нет заявок.\nСоздайте через /order", parse_mode="HTML")
        return
    text = "📋 <b>Ваши заявки:</b>\n\n"
    for o in orders:
        status_ru = {"new": "🆕 Новая", "in_work": "⏳ В работе", "done": "✅ Выполнена", "cancelled": "❌ Отменена"}.get(o['status'], o['status'])
        text += f"#{o['id']} | {o['amount_yuan']:,.0f} ¥ | {o['total']:,.0f} ₽ | {status_ru}\n"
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
        status_ru = {"new": "🆕 Новая", "in_work": "⏳ В работе", "done": "✅ Выполнена", "cancelled": "❌ Отменена"}.get(o['status'], o['status'])
        text = (
            f"📋 <b>Заявка #{o['id']}</b>\n"
            f"👤 От: @{o['username']}\n"
            f"💰 Сумма: {o['amount_yuan']:,.0f} ¥\n"
            f"💳 К оплате: {o['total']:,.0f} ₽\n"
            f"💱 Курс: {o['rate']}\n"
            f"📋 Реквизиты: {o['requisites']}\n"
            f"📞 Контакт: {o['contact']}\n"
            f"📊 Статус: {status_ru}"
        )
        await message.answer(text, reply_markup=get_order_actions_keyboard(o['id']), parse_mode="HTML")


# ===== ОБРАБОТЧИКИ КНОПОК АДМИНА =====

@router.callback_query(F.data.startswith("work_"))
async def cb_work(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    await update_order_status(order_id, "in_work")
    order = await get_order(order_id)
    
    admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⏳ В работу", callback_data=f"work_{order_id}"),
            InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_{order_id}"),
        ],
        [
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
        ],
        [
            InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={order['user_id']}"),
        ],
    ])
    
    await callback.message.edit_text(
        callback.message.text + "\n\n⏳ Статус изменён на: В работе",
        reply_markup=admin_keyboard,
        parse_mode="HTML",
    )
    try:
        await bot.send_message(
            order['user_id'],
            f"⏳ Заявка #{order_id} принята в работу!\nМенеджер скоро свяжется с вами.",
        )
    except Exception:
        pass
    await callback.answer("Статус обновлён")
    logger.info(f"Заявка #{order_id} переведена в 'В работе'")


@router.callback_query(F.data.startswith("done_"))
async def cb_done(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    await update_order_status(order_id, "done")
    order = await get_order(order_id)
    
    admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⏳ В работу", callback_data=f"work_{order_id}"),
            InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_{order_id}"),
        ],
        [
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
        ],
        [
            InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={order['user_id']}"),
        ],
    ])
    
    await callback.message.edit_text(
        callback.message.text + "\n\n✅ Статус изменён на: Выполнена",
        reply_markup=admin_keyboard,
        parse_mode="HTML",
    )
    try:
        await bot.send_message(
            order['user_id'],
            f"✅ Заявка #{order_id} выполнена!\nСпасибо за обращение.",
        )
    except Exception:
        pass
    await callback.answer("Статус обновлён")
    logger.info(f"Заявка #{order_id} выполнена")


@router.callback_query(F.data.startswith("cancel_"))
async def cb_cancel(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🔒 Доступ запрещён.", show_alert=True)
        return
    from db import update_order_status, get_order
    order_id = int(callback.data.split("_")[1])
    await update_order_status(order_id, "cancelled")
    order = await get_order(order_id)
    
    admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⏳ В работу", callback_data=f"work_{order_id}"),
            InlineKeyboardButton(text="✅ Выполнена", callback_data=f"done_{order_id}"),
        ],
        [
            InlineKeyboardButton(text="❌ Отменена", callback_data=f"cancel_{order_id}"),
            InlineKeyboardButton(text="📋 Все заявки", callback_data="admin_orders_btn"),
        ],
        [
            InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={order['user_id']}"),
        ],
    ])
    
    await callback.message.edit_text(
        callback.message.text + "\n\n❌ Статус изменён на: Отменена",
        reply_markup=admin_keyboard,
        parse_mode="HTML",
    )
    try:
        await bot.send_message(
            order['user_id'],
            f"❌ Заявка #{order_id} отменена.\nПо вопросам обращайтесь к менеджеру.",
        )
    except Exception:
        pass
    await callback.answer("Статус обновлён")
    logger.info(f"Заявка #{order_id} отменена")


# ===== АДМИН-КОМАНДЫ ЧЕРЕЗ ТЕКСТ =====

@router.message(Command("set_rate"))
async def cmd_set_rate(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("🔒 Доступ запрещён.")
        return
    await state.set_state(AdminState.waiting_new_rate)
    await message.answer(
        "⚙️ <b>Обновление курса RUB</b>\n\n"
        "Введите новые курсы в формате:\n"
        "<code>500:12.9, 5000:12.8, 10000:12.7</code>\n\n"
        "(через запятую, порог:курс)",
        parse_mode="HTML",
    )


@router.message(AdminState.waiting_new_rate)
async def process_new_rate(message: Message, state: FSMContext):
    try:
        pairs = message.text.strip().split(",")
        new_rates = {}
        for pair in pairs:
            threshold, rate = pair.strip().split(":")
            new_rates[int(threshold)] = float(rate)
        RATES["RUB"] = new_rates
        await state.clear()
        await message.answer(
            f"✅ Курс RUB обновлён:\n{new_rates}"
        )
        logger.info(f"Курс RUB обновлён: {new_rates}")
        await post_rates_to_channel()
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}\nПопробуйте ещё раз.")


@router.message(Command("status"))
async def cmd_status(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒 Доступ запрещён.")
        return
    await message.answer(
        "📊 <b>Текущие курсы RUB:</b>\n" + str(RATES["RUB"]) + "\n\n"
        "💵 <b>Текущие курсы USDT:</b>\n" + str(RATES["USDT"]),
        parse_mode="HTML",
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("🔒 Доступ запрещён.")
        return
    from db import get_all_orders
    orders = await get_all_orders()
    if not orders:
        await message.answer("📊 Заявок пока нет.")
        return
    total_sum = sum(o['amount_yuan'] for o in orders)
    total_rub = sum(o['total'] for o in orders)
    new_count = sum(1 for o in orders if o['status'] == 'new')
    done_count = sum(1 for o in orders if o['status'] == 'done')
    text = (
        "📊 <b>СТАТИСТИКА</b>\n\n"
        f"📋 Всего заявок: <b>{len(orders)}</b>\n"
        f"🆕 Новых: <b>{new_count}</b>\n"
        f"✅ Выполнено: <b>{done_count}</b>\n\n"
        f"💰 <b>Общий оборот:</b>\n"
        f"{total_sum:,.0f} ¥\n"
        f"{total_rub:,.0f} ₽"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "❓ <b>ПОМОЩЬ</b>\n\n"
        "🇨🇳 <b>ChinaPay</b> — быстрые переводы в Китай\n\n"
        "📋 <b>Команды:</b>\n"
        "/calc — рассчитать курс\n"
        "/order — создать заявку\n"
        "/my_orders — мои заявки\n"
        "/help — эта справка\n\n"
        "💰 <b>Минимум:</b> 500 юаней\n"
        "⏱️ <b>Время:</b> 5-15 минут\n"
        "🔒 <b>Гарантия:</b> эскроу-защита\n\n"
        "📞 <b>Нужна помощь?</b> Напишите лично:\n"
        "👉 @AmadeoMeder"
    )
    await message.answer(text, reply_markup=get_client_menu(), parse_mode="HTML")


# ===== АВТОПОСТИНГ КУРСОВ =====

async def post_rates_to_channel():
    if not CHANNEL_ID:
        return
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    text = (
        f"📊 <b>Курсы ChinaPay на {now}</b>\n\n"
        f"🇷🇺 <b>Рубли → Юани:</b>\n"
    )
    for threshold, rate in sorted(RATES["RUB"].items()):
        text += f"  от {threshold:,}¥ — {rate} ₽/¥\n"
    text += "\n💵 <b>USDT → Юани:</b>\n"
    for threshold, rate in sorted(RATES["USDT"].items()):
        text += f"  от {threshold:,}¥ — {rate} ¥/USDT\n"
    try:
        await bot.send_message(CHANNEL_ID, text, parse_mode="HTML")
        logger.info(f"Курсы опубликованы в канал {CHANNEL_ID}")
    except Exception as e:
        logger.error(f"Ошибка публикации в канал: {e}")


async def scheduled_post():
    while True:
        await asyncio.sleep(3600)
        await post_rates_to_channel()


# ===== ЗАПУСК =====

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
    print("БОТ ЗАПУЩЕН! Напишите /start в Telegram")
    asyncio.create_task(scheduled_post())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
