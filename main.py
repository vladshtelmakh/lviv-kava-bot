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


def menu_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{name} — {price} грн", callback_data=f"item:{key}")]
        for key, (name, price) in MENU.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Вітаємо у «Львівській Каві» ☕\nОберіть, що замовити:",
        reply_markup=menu_keyboard(),
    )


@dp.message(Command("menu"))
async def show_menu(message: Message):
    await message.answer("Меню:", reply_markup=menu_keyboard())


@dp.callback_query(F.data.startswith("item:"))
async def choose_item(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":", 1)[1]
    if key not in MENU:
        await callback.answer("Такої позиції немає", show_alert=True)
        return
    name, price = MENU[key]
    await state.update_data(item=key)
    await state.set_state(Order.waiting_for_name)
    await callback.message.answer(f"Ви обрали {name} ({price} грн).\nЯк вас звати?")
    await callback.answer()


@dp.message(Order.waiting_for_name, F.text)
async def get_name(message: Message, state: FSMContext):
    data = await state.get_data()
    key = data["item"]
    name, price = MENU[key]
    customer = message.text.strip()

    order_id = db.save_order(message.from_user.id, customer, key, price)
    await state.clear()

    await message.answer(
        f"Дякуємо, {customer}! Замовлення №{order_id}: {name}, {price} грн. "
        "Чекаємо на вас ☕\n\nЩе щось? Натисніть /menu"
    )

    if OWNER_ID:
        await bot.send_message(
            OWNER_ID,
            f"🔔 Нове замовлення №{order_id}\n{name} — {price} грн\nКлієнт: {customer}",
        )


@dp.message(Command("orders"))
async def my_orders(message: Message):
    rows = db.get_user_orders(message.from_user.id)
    if not rows:
        await message.answer("У вас ще немає замовлень. Натисніть /menu")
        return
    lines = [
        f"№{oid}: {MENU[item][0]} — {price} грн ({created})"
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


@dp.message()
async def fallback(message: Message):
    await message.answer("Не зрозумів 🤔 Натисніть /menu, щоб обрати напій.")


async def main():
    await dp.start_polling(bot)


asyncio.run(main())
#.\venv\Scripts\python.exe main.py