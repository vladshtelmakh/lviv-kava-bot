import asyncio
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from dotenv import load_dotenv

import db

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

MENU = {
    "latte": ("☕ Лате", 85),
    "cappuccino": ("☕ Капучино", 80),
    "croissant": ("🥐 Круасан", 60),
}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


class Order(StatesGroup):
    waiting_for_name = State()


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


# ---------- клавіатури ----------

def menu_keyboard(cart: dict) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{name} — {price} грн", callback_data=f"add:{key}")]
        for key, (name, price) in MENU.items()
    ]
    rows.append(
        [InlineKeyboardButton(text=f"🛒 Кошик ({cart_count(cart)})", callback_data="cart")]
    )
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


# ---------- команди (мають бути вище за обробники станів) ----------

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    await message.answer(
        "Вітаємо у «Львівській Каві» ☕\nОберіть, що замовити:",
        reply_markup=menu_keyboard(cart),
    )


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
        f"№{oid}: {MENU.get(item, (item,))[0]} — {price} грн ({created})"
        for oid, item, price, created in rows
    ]
    await message.answer("Ваші останні замовлення:\n" + "\n".join(lines))


@dp.message(Command("stats"))
async def stats(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("Ця команда доступна лише власнику.")
        return
    count, total = db.get_stats()
    await message.answer(f"📊 Замовлень: {count}\n💰 Сума: {total} грн")


# ---------- кнопки ----------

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
    await callback.message.edit_reply_markup(reply_markup=menu_keyboard(cart))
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


@dp.callback_query(F.data == "checkout")
async def checkout(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    if not cart:
        await callback.answer("Кошик порожній", show_alert=True)
        return
    await state.set_state(Order.waiting_for_name)
    await callback.message.answer("Як вас звати?")
    await callback.answer()


# ---------- ім'я і збереження замовлення ----------

@dp.message(Order.waiting_for_name, F.text)
async def get_name(message: Message, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", {})
    if not cart:
        await state.clear()
        await message.answer("Кошик порожній. Натисніть /menu")
        return

    customer = message.text.strip()
    total = cart_total(cart)
    items_text = items_for_db(cart)

    order_id = db.save_order(message.from_user.id, customer, items_text, total)
    summary = cart_text(cart)
    await state.clear()

    await message.answer(
        f"Дякуємо, {customer}! Замовлення №{order_id}:\n\n{summary}\n\n"
        "Чекаємо на вас ☕\nЩе щось? Натисніть /menu"
    )

    if OWNER_ID:
        try:
            await bot.send_message(
                OWNER_ID,
                f"🔔 Нове замовлення №{order_id}\n{summary}\nКлієнт: {customer}",
            )
        except Exception as e:
            print("Не вдалося надіслати сповіщення:", e)


@dp.message()
async def fallback(message: Message):
    await message.answer("Не зрозумів 🤔 Натисніть /menu, щоб обрати напій.")


async def main():
    await dp.start_polling(bot)


asyncio.run(main())