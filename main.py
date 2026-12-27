import asyncio
import os
from collections import defaultdict, deque
from contextvars import ContextVar
from datetime import datetime, timedelta

from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.methods import SendMessage, SendPhoto
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    MenuButtonCommands,
    WebAppInfo,
)
from dotenv import load_dotenv

import config
import db
from config import CATEGORIES, MENU

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
WEBAPP_URL = os.getenv("WEBAPP_URL", "")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


class Order(StatesGroup):
    waiting_for_name = State()


# ---------- НОВЕ: облік повідомлень для очищення чату ----------

trash = defaultdict(lambda: deque(maxlen=300))  # chat_id -> id повідомлень
last_confirmation = {}                          # chat_id -> id останнього підтвердження
NO_TRACK = ContextVar("no_track", default=False)


class TrackIncoming(BaseMiddleware):
    """Запам'ятовує повідомлення користувача і повідомлення, де натиснули кнопку."""

    async def __call__(self, handler, event, data):
        if isinstance(event, CallbackQuery) and event.message:
            trash[event.message.chat.id].append(event.message.message_id)
        elif isinstance(event, Message):
            trash[event.chat.id].append(event.message_id)
        return await handler(event, data)


class TrackOutgoing(BaseRequestMiddleware):
    """Запам'ятовує повідомлення, які надсилає бот."""

    async def __call__(self, make_request, bot, method):
        response = await make_request(bot, method)
        if isinstance(method, (SendMessage, SendPhoto)) and not NO_TRACK.get():
            sent = getattr(response, "result", None)
            if isinstance(sent, Message):
                trash[sent.chat.id].append(sent.message_id)
        return response


bot.session.middleware(TrackOutgoing())
dp.message.middleware(TrackIncoming())
dp.callback_query.middleware(TrackIncoming())


async def cleanup(chat_id: int, extra: set):
    ids = sorted(set(trash.pop(chat_id, [])) | extra)
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        try:
            await bot.delete_messages(chat_id=chat_id, message_ids=chunk)
        except Exception:
            for message_id in chunk:
                try:
                    await bot.delete_message(chat_id=chat_id, message_id=message_id)
                except Exception:
                    pass


async def notify_owner(text: str):
    if not OWNER_ID:
        return
    token = NO_TRACK.set(True)  # сповіщення власнику не видаляємо
    try:
        await bot.send_message(OWNER_ID, text)
    except Exception as e:
        print("Не вдалося надіслати сповіщення:", e)
    finally:
        NO_TRACK.reset(token)


# ---------- допоміжні функції ----------

def cart_count(cart: dict) -> int:
    return sum(cart.values())


def cart_total(cart: dict) -> int:
    return sum(MENU[key][1] * qty for key, qty in cart.items())


def cart_text(cart: dict) -> str:
    lines = [
        f"{MENU[key][0]} × {qty} = {MENU[key][1] * qty} грн"
        for key, qty in cart.items()
    ]
    return "\n".join(lines) + f"\n\nРазом: {cart_total(cart)} грн"


def items_for_db(cart: dict) -> str:
    return ", ".join(f"{MENU[key][0]} × {qty}" for key, qty in cart.items())


def category_of(key: str) -> str:
    for cat_id, (_, keys) in CATEGORIES.items():
        if key in keys:
            return cat_id
    return next(iter(CATEGORIES))


def estimate_ready(cart: dict):
    minutes = config.READY_BASE_MIN
    for key, qty in cart.items():
        minutes += config.READY_MIN_PER_ITEM.get(category_of(key), 2) * qty

    active = db.count_active_orders(config.ACTIVE_ORDER_WINDOW_MIN)
    minutes += min(active * config.READY_QUEUE_MIN_PER_ORDER, config.READY_QUEUE_CAP_MIN)

    step = config.READY_ROUND_TO
    if step > 1:
        minutes = -(-minutes // step) * step

    ready_at = datetime.now(config.TZ) + timedelta(minutes=minutes)
    return minutes, ready_at


def ready_text(cart: dict) -> str:
    minutes, ready_at = estimate_ready(cart)
    return f"⏱ Орієнтовний час готовності: ~{minutes} хв (близько {ready_at:%H:%M})"


async def answer_with_photo(target: Message, path: str, text: str, kb: InlineKeyboardMarkup):
    full_path = os.path.join(BASE_DIR, path)
    if os.path.exists(full_path):
        await target.answer_photo(FSInputFile(full_path), caption=text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


async def show_screen(callback: CallbackQuery, text: str, kb: InlineKeyboardMarkup):
    try:
        await callback.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest:
        await callback.message.answer(text, reply_markup=kb)


# ---------- клавіатури ----------

def cart_button(cart: dict) -> list:
    return [InlineKeyboardButton(text=f"🛒 Кошик ({cart_count(cart)})", callback_data="cart")]


def start_keyboard(cart: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📋 Меню", callback_data="menu")],
            [
                InlineKeyboardButton(text="📍 Локація", callback_data="location"),
                InlineKeyboardButton(text="ℹ️ Про нас", callback_data="about"),
            ],
            cart_button(cart),
        ]
    )


def menu_keyboard(cart: dict) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=title, callback_data=f"cat:{cat_id}")]
        for cat_id, (title, _) in CATEGORIES.items()
    ]
    rows.append(cart_button(cart))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def category_keyboard(cat_id: str, cart: dict) -> InlineKeyboardMarkup:
    _, keys = CATEGORIES[cat_id]
    rows = [
        [InlineKeyboardButton(
            text=f"{MENU[key][0]} — {MENU[key][1]} грн", callback_data=f"add:{key}"
        )]
        for key in keys
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Категорії", callback_data="cats")])
    rows.append(cart_button(cart))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cart_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Оформити", callback_data="checkout")],
            [
                InlineKeyboardButton(text="⬅️ Меню", callback_data="menu"),
                InlineKeyboardButton(text="🗑 Очистити", callback_data="clear"),
            ],
        ]
    )


def confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Підтвердити", callback_data="confirm"),
                InlineKeyboardButton(text="❌ Скасувати", callback_data="cancel"),
            ]
        ]
    )


def cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Скасувати", callback_data="cancel")]]
    )


# ---------- команди (мають бути вище за обробники станів) ----------

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    await answer_with_photo(message, config.PHOTO_CAFE, config.WELCOME_TEXT, start_keyboard(cart))


@dp.message(Command("menu"))
async def show_menu(message: Message, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    await message.answer("Меню:", reply_markup=menu_keyboard(cart))


@dp.message(Command("orders"))
async def my_orders(message: Message):
    rows = db.get_user_orders(message.from_user.id)
    if not rows:
        await message.answer("У вас ще немає замовлень. Натисніть /menu")
        return
    lines = [
        f"№{week_no or oid}: {MENU.get(item, (item,))[0]} — {price} грн ({created})"
        for oid, item, price, created, week_no in rows
    ]
    await message.answer("Ваші останні замовлення:\n" + "\n".join(lines))


@dp.message(Command("app"))
async def open_app(message: Message):
    if not WEBAPP_URL:
        await message.answer("Адреса Mini App не налаштована в .env")
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌐 Відкрити меню", web_app=WebAppInfo(url=WEBAPP_URL))]
        ]
    )
    await message.answer("Натисніть кнопку, щоб відкрити меню:", reply_markup=kb)


@dp.message(Command("stats"))
async def stats(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("Ця команда доступна лише власнику.")
        return
    count, total = db.get_stats()
    await message.answer(f"📊 Замовлень: {count}\n💰 Сума: {total} грн")


# ---------- категорії, локація, про нас ----------

@dp.callback_query(F.data.startswith("cat:"))
async def show_category(callback: CallbackQuery, state: FSMContext):
    cat_id = callback.data.split(":", 1)[1]
    if cat_id not in CATEGORIES:
        await callback.answer("Такої категорії немає", show_alert=True)
        return
    data = await state.get_data()
    cart = data.get("cart", {})
    await show_screen(callback, f"{CATEGORIES[cat_id][0]}:", category_keyboard(cat_id, cart))
    await callback.answer()


@dp.callback_query(F.data == "cats")
async def show_categories(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    await show_screen(callback, "Меню:", menu_keyboard(cart))
    await callback.answer()


@dp.callback_query(F.data == "location")
async def show_location(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📍 Google Maps", url=config.GOOGLE_MAPS_URL)],
            [InlineKeyboardButton(text="🍎 Apple Maps", url=config.apple_maps_url())],
            [InlineKeyboardButton(text="⬅️ Меню", callback_data="menu")],
        ]
    )
    text = f"📍 {config.CAFE_NAME}\n{config.ADDRESS}"
    await answer_with_photo(callback.message, config.PHOTO_LOCATION, text, kb)
    await callback.answer()


@dp.callback_query(F.data == "about")
async def show_about(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Instagram", url=config.INSTAGRAM_URL),
                InlineKeyboardButton(text="TikTok", url=config.TIKTOK_URL),
            ],
            [InlineKeyboardButton(text="⬅️ Меню", callback_data="menu")],
        ]
    )
    text = (
        f"ℹ️ {config.CAFE_NAME}\n\n"
        f"📞 {config.PHONE_DISPLAY}\n"
        f"📸 Instagram: @{config.INSTAGRAM}\n"
        f"🎵 TikTok: {config.TIKTOK}\n"
        f"🤖 Telegram-бот: @{config.BOT_USERNAME}"
    )
    await callback.message.answer(text, reply_markup=kb)
    await callback.answer()


# ---------- кошик (логіка без змін) ----------

@dp.callback_query(F.data.startswith("add:"))
async def add_item(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":", 1)[1]
    if key not in MENU:
        await callback.answer("Такої позиції немає", show_alert=True)
        return
    data = await state.get_data()
    cart = data.get("cart", {})
    cart[key] = cart.get(key, 0) + 1
    await state.update_data(cart=cart)
    await callback.message.edit_reply_markup(
        reply_markup=category_keyboard(category_of(key), cart)
    )
    await callback.answer(f"Додано: {MENU[key][0]}")


@dp.callback_query(F.data == "cart")
async def show_cart(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    if not cart:
        await callback.answer("Кошик порожній", show_alert=True)
        return
    await callback.message.answer(
        "🛒 Ваш кошик:\n\n" + cart_text(cart), reply_markup=cart_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data == "menu")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    await callback.message.answer("Меню:", reply_markup=menu_keyboard(cart))
    await callback.answer()


@dp.callback_query(F.data == "clear")
async def clear_cart(callback: CallbackQuery, state: FSMContext):
    await state.update_data(cart={})
    await callback.message.answer("Кошик очищено.", reply_markup=menu_keyboard({}))
    await callback.answer()


# ---------- оформлення (підсумок → підтвердження → ім'я) ----------

@dp.callback_query(F.data == "checkout")
async def checkout(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    if not cart:
        await callback.answer("Кошик порожній", show_alert=True)
        return
    await callback.message.answer(
        "🧾 Ваше замовлення:\n\n"
        f"{cart_text(cart)}\n\n"
        f"{ready_text(cart)}\n\n"
        "Підтвердити замовлення?",
        reply_markup=confirm_keyboard(),
    )
    await callback.answer()


@dp.callback_query(F.data == "confirm")
async def confirm_order(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    if not cart:
        await callback.answer("Кошик порожній", show_alert=True)
        return
    await state.set_state(Order.waiting_for_name)
    await callback.message.answer(
        "Вкажіть, будь ласка, ваше ім'я (або прізвище та ім'я):",
        reply_markup=cancel_keyboard(),
    )
    await callback.answer()


@dp.callback_query(F.data == "cancel")
async def cancel_order(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)  # кошик у даних лишається
    data = await state.get_data()
    cart = data.get("cart", {})
    await callback.message.answer(
        "Оформлення скасовано. Кошик збережено, його можна змінити в меню.",
        reply_markup=menu_keyboard(cart),
    )
    await callback.answer()


@dp.message(Order.waiting_for_name, F.text)
async def get_name(message: Message, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    if not cart:
        await state.clear()
        await message.answer("Кошик порожній. Натисніть /menu")
        return

    customer = message.text.strip()
    if not 2 <= len(customer) <= 60:
        await message.answer(
            "Вкажіть ім'я довжиною від 2 до 60 символів або натисніть «Скасувати».",
            reply_markup=cancel_keyboard(),
        )
        return

    total = cart_total(cart)
    items_text = items_for_db(cart)
    summary = cart_text(cart)
    minutes, ready_at = estimate_ready(cart)

    order_id = db.save_order(message.from_user.id, customer, items_text, total, cart=cart)
    number = db.get_week_number(order_id)
    await state.clear()

    # НОВЕ: прибираємо службові повідомлення (і попереднє підтвердження, якщо так налаштовано)
    chat_id = message.chat.id
    extra = set()
    if config.KEEP_ONLY_LAST_CONFIRMATION and chat_id in last_confirmation:
        extra.add(last_confirmation[chat_id])
    await cleanup(chat_id, extra)

    sent = await message.answer(
        f"Дякуємо, {customer}! Замовлення №{number}:\n\n{summary}\n\n"
        f"⏱ Орієнтовно буде готове близько {ready_at:%H:%M} (~{minutes} хв)\n"
        "Чекаємо на вас ☕\nЩе щось? Натисніть /menu"
    )
    trash.pop(chat_id, None)  # саме підтвердження не видаляємо
    last_confirmation[chat_id] = sent.message_id

    await notify_owner(
        f"🔔 Нове замовлення №{number} (id {order_id})\n{summary}\n"
        f"Клієнт: {customer}\n"
        f"⏱ Готовність: близько {ready_at:%H:%M}"
    )


@dp.message()
async def fallback(message: Message):
    await message.answer("Не зрозумів 🤔 Натисніть /menu, щоб обрати напій.")


# ---------- НОВЕ: список команд і опис бота ----------

PUBLIC_COMMANDS = [
    BotCommand(command="start", description="Почати"),
    BotCommand(command="menu", description="Меню"),
    BotCommand(command="orders", description="Мої замовлення"),
]
OWNER_COMMANDS = PUBLIC_COMMANDS + [
    BotCommand(command="stats", description="Статистика (для власника)"),
]


async def setup_bot():
    try:
        await bot.set_my_commands(PUBLIC_COMMANDS)
        if OWNER_ID:
            await bot.set_my_commands(
                OWNER_COMMANDS, scope=BotCommandScopeChat(chat_id=OWNER_ID)
            )
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
        await bot.set_my_description(config.BOT_DESCRIPTION)
        await bot.set_my_short_description(config.BOT_SHORT_DESCRIPTION)
    except Exception as e:
        print("Не вдалося налаштувати команди або опис:", e)


async def main():
    await setup_bot()
    await dp.start_polling(bot)


asyncio.run(main())