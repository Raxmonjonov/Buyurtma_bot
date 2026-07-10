import asyncio
import html
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

MENU = {
    "1": {"name": "🍔 Burger", "price": 25000},
    "2": {"name": "🍕 Pitsa", "price": 45000},
    "3": {"name": "🍟 Kartoshka fri", "price": 15000},
    "4": {"name": "🌭 Hot-dog", "price": 18000},
    "5": {"name": "🥤 Coca-Cola", "price": 8000},
    "6": {"name": "☕ Kofe", "price": 12000},
}

# Foydalanuvchi savati: {user_id: {item_id: qty}}
carts: dict[int, dict[str, int]] = {}


class Order(StatesGroup):
    name = State()
    phone = State()
    address = State()


dp = Dispatcher(storage=MemoryStorage())


def menu_keyboard():
    builder = InlineKeyboardBuilder()
    for item_id, item in MENU.items():
        builder.button(
            text=f"{item['name']} — {item['price']:,} so'm",
            callback_data=f"add:{item_id}",
        )
    builder.button(text="🛒 Savat", callback_data="cart")
    builder.adjust(1)
    return builder.as_markup()


def cart_text(user_id: int):
    cart = carts.get(user_id, {})
    if not cart:
        return "🛒 Savat bo'sh.", 0
    lines = ["🛒 <b>Savatingiz:</b>\n"]
    total = 0
    for item_id, qty in cart.items():
        item = MENU[item_id]
        cost = item["price"] * qty
        total += cost
        lines.append(f"{item['name']} × {qty} = {cost:,} so'm")
    lines.append(f"\n💰 <b>Jami: {total:,} so'm</b>")
    return "\n".join(lines), total


def cart_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    if carts.get(user_id):
        builder.button(text="✅ Buyurtma berish", callback_data="checkout")
        builder.button(text="🗑 Tozalash", callback_data="clear")
    builder.button(text="⬅️ Menyu", callback_data="menu")
    builder.adjust(1)
    return builder.as_markup()


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🍔 <b>Buyurtma Bot</b>ga xush kelibsiz!\n\nMenyudan taom tanlang:",
        reply_markup=menu_keyboard(),
    )


@dp.callback_query(F.data == "menu")
async def show_menu(callback: CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("Menyudan taom tanlang:", reply_markup=menu_keyboard())


@dp.callback_query(F.data.startswith("add:"))
async def add_item(callback: CallbackQuery):
    item_id = callback.data.split(":")[1]
    cart = carts.setdefault(callback.from_user.id, {})
    cart[item_id] = cart.get(item_id, 0) + 1
    await callback.answer(f"{MENU[item_id]['name']} qo'shildi ✅")


@dp.callback_query(F.data == "cart")
async def show_cart(callback: CallbackQuery):
    await callback.answer()
    text, _ = cart_text(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=cart_keyboard(callback.from_user.id))


@dp.callback_query(F.data == "clear")
async def clear_cart(callback: CallbackQuery):
    carts[callback.from_user.id] = {}
    await callback.answer("Savat tozalandi")
    await callback.message.edit_text("🛒 Savat bo'sh.", reply_markup=cart_keyboard(callback.from_user.id))


@dp.callback_query(F.data == "checkout")
async def checkout(callback: CallbackQuery, state: FSMContext):
    if not carts.get(callback.from_user.id):
        await callback.answer("Savat bo'sh", show_alert=True)
        return
    await callback.answer()
    await state.set_state(Order.name)
    await callback.message.answer("👤 Ismingizni yozing:")


@dp.message(Order.name)
async def order_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(Order.phone)
    await message.answer("📞 Telefon raqamingizni yozing:")


@dp.message(Order.phone)
async def order_phone(message: Message, state: FSMContext):
    await state.update_data(phone=message.text)
    await state.set_state(Order.address)
    await message.answer("📍 Yetkazib berish manzilini yozing:")


@dp.message(Order.address)
async def order_address(message: Message, state: FSMContext):
    await state.update_data(address=message.text)
    data = await state.get_data()
    text, _ = cart_text(message.from_user.id)
    await message.answer(
        "✅ <b>Buyurtmangiz qabul qilindi!</b>\n\n"
        f"{text}\n\n"
        f"👤 {html.escape(data['name'])}\n"
        f"📞 {html.escape(data['phone'])}\n"
        f"📍 {html.escape(data['address'])}\n\n"
        "Tez orada operatorimiz siz bilan bog'lanadi. Rahmat! 🙏"
    )
    carts[message.from_user.id] = {}
    await state.clear()


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN topilmadi. .env faylini to'ldiring.")
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
