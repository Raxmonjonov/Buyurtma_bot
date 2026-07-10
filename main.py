"""
🍔 Buyurtma Bot — Production-Ready
Aiogram 3.x + aiosqlite + Throttling Middleware
"""

import asyncio
import html
import logging
import os
import time
from collections import defaultdict
from datetime import datetime

import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    Message,
    TelegramObject,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv

# ─── Konfiguratsiya ────────────────────────────────────────────────
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
DB_PATH = os.getenv("DB_PATH", "buyurtma.db")
THROTTLE_RATE = float(os.getenv("THROTTLE_RATE", "0.5"))

# ─── Logging ────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("buyurtma-bot")

# ─── Menyu (production uchun DB dan o'qish mumkin) ──────────────────
MENU: dict[str, dict] = {
    "1": {"name": "🍔 Burger", "price": 25000, "emoji": "🍔"},
    "2": {"name": "🍕 Pitsa", "price": 45000, "emoji": "🍕"},
    "3": {"name": "🍟 Kartoshka fri", "price": 15000, "emoji": "🍟"},
    "4": {"name": "🌭 Hot-dog", "price": 18000, "emoji": "🌭"},
    "5": {"name": "🥤 Coca-Cola", "price": 8000, "emoji": "🥤"},
    "6": {"name": "☕ Kofe", "price": 12000, "emoji": "☕"},
    "7": {"name": "🍗 Qanotlar", "price": 22000, "emoji": "🍗"},
    "8": {"name": "🥗 Salat", "price": 18000, "emoji": "🥗"},
    "9": {"name": "🍦 Muzqaymoq", "price": 10000, "emoji": "🍦"},
    "10": {"name": "🧃 Sharbat", "price": 9000, "emoji": "🧃"},
}


# ─── Database ────────────────────────────────────────────────────────
async def init_db():
    """Bazani ishga tushirish va jadvallarni yaratish."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT,
                items TEXT NOT NULL,
                total INTEGER NOT NULL,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()
    logger.info("Database muvaffaqiyatli ishga tushirildi: %s", DB_PATH)


async def save_user(user_id: int, username: str | None, full_name: str | None):
    """Foydalanuvchini bazaga saqlash (agar yo'q bo'lsa)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?, ?, ?)",
            (user_id, username, full_name),
        )
        await db.commit()


async def save_order(
    user_id: int,
    username: str | None,
    full_name: str | None,
    items_text: str,
    total: int,
    name: str,
    phone: str,
    address: str,
) -> int:
    """Buyurtmani bazaga saqlash."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO orders
               (user_id, username, full_name, items, total, name, phone, address)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, username, full_name, items_text, total, name, phone, address),
        )
        await db.commit()
        order_id = cursor.lastrowid
    logger.info("Yangi buyurtma #%s — %s so'm (%s)", order_id, total, name)
    return order_id


async def get_order_stats() -> dict:
    """Buyurtmalar statistikasi."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*), COALESCE(SUM(total), 0) FROM orders") as cur:
            row = await cur.fetchone()
            count, total_sum = row[0], row[1]
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            user_count = (await cur.fetchone())[0]
    return {"orders": count, "total_sum": total_sum, "users": user_count}


async def get_recent_orders(limit: int = 10) -> list[tuple]:
    """Oxirgi buyurtmalar."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id, full_name, total, status, created_at FROM orders ORDER BY id DESC LIMIT ?",
            (limit,),
        ) as cur:
            return await cur.fetchall()


# ─── Throttling Middleware ──────────────────────────────────────────
class ThrottlingMiddleware:
    """Foydalanuvchilarning juda tez-tez xabar yuborishini cheklaydi."""

    def __init__(self, rate_limit: float = 0.5):
        self.rate_limit = rate_limit
        self.last_call: dict[int, float] = defaultdict(float)

    async def __call__(self, handler, event: TelegramObject, data: dict):
        user_id = getattr(getattr(event, "from_user", None), "id", None)
        if user_id is None:
            return await handler(event, data)

        now = time.monotonic()
        if now - self.last_call[user_id] < self.rate_limit:
            if isinstance(event, Message):
                await event.answer("⚠️ Iltimos, biroz kutib turing...")
            elif isinstance(event, CallbackQuery):
                await event.answer("⚠️ Iltimos, biroz kutib turing...", show_alert=False)
            return None

        self.last_call[user_id] = now
        return await handler(event, data)


# ─── Error Handling Middleware ──────────────────────────────────────
class ErrorMiddleware:
    """Barcha xatolarni ushlaydi va logging qiladi."""

    async def __call__(self, handler, event: TelegramObject, data: dict):
        try:
            return await handler(event, data)
        except TelegramBadRequest as e:
            logger.warning("TelegramBadRequest: %s", e)
        except TelegramNetworkError as e:
            logger.error("TelegramNetworkError: %s", e)
        except Exception as e:
            logger.exception("Kutilmagan xatolik: %s", e)
            user_id = getattr(getattr(event, "from_user", None), "id", "N/A")
            logger.error("User: %s, Error: %s", user_id, e)
        return None


# ─── FSM Holatlar ────────────────────────────────────────────────────
class Order(StatesGroup):
    name = State()
    phone = State()
    address = State()
    confirm = State()


# ─── Savat (in-memory — production uchun Redis/DB ishlatish mumkin) ───
carts: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))


# ─── Yordamchi funksiyalar ─────────────────────────────────────────
def escape(text: str) -> str:
    """HTML xavfsiz matn."""
    return html.escape(str(text)) if text else ""


def format_price(price: int) -> str:
    """Narxni formatlash."""
    return f"{price:,}".replace(",", " ")


def cart_text(user_id: int) -> tuple[str, int]:
    """Savat matnini yaratish."""
    cart = carts.get(user_id, {})
    if not cart:
        return "🛒 <b>Savatingiz bo'sh.</b>\n\nMenyudan taom tanlang:", 0

    lines = ["🛒 <b>Savatingiz:</b>\n"]
    total = 0
    for item_id, qty in cart.items():
        if item_id not in MENU:
            continue
        item = MENU[item_id]
        cost = item["price"] * qty
        total += cost
        lines.append(f"  {item['emoji']} {item['name']} × {qty} = {format_price(cost)} so'm")
    lines.append(f"\n💰 <b>Jami: {format_price(total)} so'm</b>")
    return "\n".join(lines), total


def items_summary(user_id: int) -> str:
    """Savat qisqacha ma'lumoti (DB uchun)."""
    cart = carts.get(user_id, {})
    parts = []
    for item_id, qty in cart.items():
        if item_id in MENU:
            parts.append(f"{MENU[item_id]['name']}×{qty}")
    return ", ".join(parts)


# ─── Keyboardlar ────────────────────────────────────────────────────
def menu_keyboard() -> InlineKeyboardMarkup:
    """Asosiy menyu klaviaturasi."""
    builder = InlineKeyboardBuilder()
    for item_id, item in MENU.items():
        builder.button(
            text=f"{item['emoji']} {item['name']} — {format_price(item['price'])} so'm",
            callback_data=f"add:{item_id}",
        )
    builder.adjust(2)
    builder.row(InlineKeyboardButton(text="🛒 Savat", callback_data="cart"))
    builder.row(InlineKeyboardButton(text="📋 Buyurtmalarim", callback_data="my_orders"))
    return builder.as_markup()


def cart_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Savat klaviaturasi."""
    builder = InlineKeyboardBuilder()
    cart = carts.get(user_id, {})
    for item_id, qty in cart.items():
        if item_id not in MENU:
            continue
        item = MENU[item_id]
        builder.button(text=f"{item['emoji']} {item['name']} ({qty})", callback_data="noop")
        builder.button(text="➖", callback_data=f"dec:{item_id}")
        builder.button(text="➕", callback_data=f"inc:{item_id}")
    builder.adjust(3)
    if cart:
        builder.row(InlineKeyboardButton(text="✅ Buyurtma berish", callback_data="checkout"))
        builder.row(
            InlineKeyboardButton(text="🗑 Tozalash", callback_data="clear"),
            InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu"),
        )
    else:
        builder.row(InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu"))
    return builder.as_markup()


def admin_keyboard() -> InlineKeyboardMarkup:
    """Admin klaviaturasi."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Statistika", callback_data="admin:stats")
    builder.button(text="📋 Oxirgi buyurtmalar", callback_data="admin:recent")
    builder.button(text="🔄 Yangilash", callback_data="admin:refresh")
    builder.adjust(1)
    return builder.as_markup()


# ─── Handlerlar ─────────────────────────────────────────────────────
router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    """Botni ishga tushirish."""
    await state.clear()
    await save_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.full_name,
    )
    text = (
        f"🍔 <b>Buyurtma Bot</b>ga xush kelibsiz, {escape(message.from_user.first_name)}!\n\n"
        "Menyudan taom tanlang yoki savatga qo'shing 👇"
    )
    await message.answer(text, reply_markup=menu_keyboard())
    logger.info("Yangi foydalanuvchi: %s (@%s)", message.from_user.id, message.from_user.username)


@router.message(Command("help"))
async def cmd_help(message: Message):
    """Yordam."""
    text = (
        "🍔 <b>Buyurtma Bot</b> — Yordam\n\n"
        "<b>Buyruqlar:</b>\n"
        "  /start — Menyuni ochish\n"
        "  /help — Shu yordam\n"
        "  /bekor — Buyurtmani bekor qilish\n\n"
        "<b>Qanday ishlaydi:</b>\n"
        "  1️⃣ Taomni tanlang → savatga qo'shiladi\n"
        "  2️⃣ 🛒 Savat → ➕/➖ bilan sonini o'zgartiring\n"
        "  3️⃣ ✅ Buyurtma berish → Ism, telefon, manzil\n"
        "  4️⃣ Operator siz bilan bog'lanadi\n\n"
        "❓ Savol bo'lsa, @admin ga yozing."
    )
    await message.answer(text)


@router.message(Command("bekor"))
async def cmd_cancel(message: Message, state: FSMContext):
    """Buyurtmani bekor qilish."""
    current_state = await state.get_state()
    if current_state is not None:
        await state.clear()
        await message.answer("❌ Buyurtma bekor qilindi.\n\n/yana boshlash uchun /start")
    else:
        await message.answer("Bekor qilinadigan amal yo'q.\n\nMenyuni ko'rish: /start")


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    """Admin panel."""
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Sizda admin huquqi yo'q.")
        return
    await message.answer("🔧 <b>Admin Panel</b>", reply_markup=admin_keyboard())


# ─── Callback Handlerlar ────────────────────────────────────────────
@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()


@router.callback_query(F.data == "menu")
async def cb_menu(callback: CallbackQuery):
    await callback.answer()
    try:
        await callback.message.edit_text(
            "Menyudan taom tanlang 👇", reply_markup=menu_keyboard()
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("add:"))
async def cb_add(callback: CallbackQuery):
    """Mahsulotni savatga qo'shish."""
    item_id = callback.data.split(":")[1]
    if item_id not in MENU:
        await callback.answer("❌ Noto'g'ri mahsulot", show_alert=True)
        return

    item = MENU[item_id]
    cart[callback.from_user.id][item_id] += 1
    qty = cart[callback.from_user.id][item_id]
    await callback.answer(f"{item['emoji']} {item['name']} — {qty} ta qo'shildi ✅")
    logger.debug("User %s qo'shdi: %s × %s", callback.from_user.id, item["name"], qty)


@router.callback_query(F.data.startswith("inc:"))
async def cb_inc(callback: CallbackQuery):
    """Savatdagi mahsulot sonini oshirish."""
    item_id = callback.data.split(":")[1]
    if item_id not in MENU:
        await callback.answer("❌ Noto'g'ri mahsulot", show_alert=True)
        return
    cart[callback.from_user.id][item_id] += 1
    await callback.answer()
    await _show_cart(callback)


@router.callback_query(F.data.startswith("dec:"))
async def cb_dec(callback: CallbackQuery):
    """Savatdagi mahsulot sonini kamaytirish."""
    item_id = callback.data.split(":")[1]
    if item_id not in MENU:
        await callback.answer("❌ Noto'g'ri mahsulot", show_alert=True)
        return
    if cart[callback.from_user.id][item_id] > 1:
        cart[callback.from_user.id][item_id] -= 1
    else:
        del cart[callback.from_user.id][item_id]
    await callback.answer()
    await _show_cart(callback)


@router.callback_query(F.data == "cart")
async def cb_cart(callback: CallbackQuery):
    """Savatni ko'rsatish."""
    await callback.answer()
    await _show_cart(callback)


@router.callback_query(F.data == "clear")
async def cb_clear(callback: CallbackQuery):
    """Savatni tozalash."""
    carts[callback.from_user.id].clear()
    await callback.answer("🗑 Savat tozalandi")
    try:
        await callback.message.edit_text(
            "🛒 <b>Savatingiz bo'sh.</b>\n\nMenyudan taom tanlang:",
            reply_markup=menu_keyboard(),
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data == "checkout")
async def cb_checkout(callback: CallbackQuery, state: FSMContext):
    """Buyurtma berish jarayonini boshlash."""
    if not carts.get(callback.from_user.id):
        await callback.answer("🛒 Savat bo'sh!", show_alert=True)
        return
    await callback.answer()
    await state.set_state(Order.name)
    await callback.message.answer(
        "📝 <b>Buyurtma berish</b>\n\n"
        "👤 Ismingizni kiriting:\n"
        "<i>(/bekor — bekor qilish)</i>"
    )


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(callback: CallbackQuery):
    """Foydalanuvchining buyurtmalari."""
    await callback.answer()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id, items, total, status, created_at FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 5",
            (callback.from_user.id,),
        ) as cur:
            orders = await cur.fetchall()

    if not orders:
        await callback.message.answer("📭 Sizda hali buyurtmalar yo'q.")
        return

    lines = ["📋 <b>Oxirgi buyurtmalaringiz:</b>\n"]
    status_emoji = {"pending": "⏳", "confirmed": "✅", "delivered": "🚚", "cancelled": "❌"}
    for oid, items, total, status, created_at in orders:
        emoji = status_emoji.get(status, "❓")
        lines.append(
            f"  #{oid} | {emoji} {status}\n"
            f"  📦 {items}\n"
            f"  💰 {format_price(total)} so'm | 📅 {created_at}\n"
        )
    await callback.message.answer("\n".join(lines))


# ─── FSM Handlerlar ─────────────────────────────────────────────────
@router.message(Order.name)
async def order_name(message: Message, state: FSMContext):
    """Ismini qabul qilish."""
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Iltimos, ismingizni <b>matn</b> ko'rinishida yozing:")
        return
    name = message.text.strip()
    if len(name) < 2 or len(name) > 100:
        await message.answer("⚠️ Ism 2-100 belgi orasida bo'lishi kerak:")
        return
    await state.update_data(name=name)
    await state.set_state(Order.phone)
    await message.answer(
        f"👤 <b>{escape(name)}</b>\n\n"
        "📞 Telefon raqamingizni kiriting:\n"
        "<i>Masalan: +998901234567</i>"
    )


@router.message(Order.phone)
async def order_phone(message: Message, state: FSMContext):
    """Telefon raqamini qabul qilish."""
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Iltimos, telefon raqamni <b>matn</b> ko'rinishida yozing:")
        return
    phone = message.text.strip()
    if len(phone) < 7 or len(phone) > 20:
        await message.answer("⚠️ Telefon raqami 7-20 belgi orasida bo'lishi kerak:")
        return
    await state.update_data(phone=phone)
    await state.set_state(Order.address)
    await message.answer(
        f"📞 <b>{escape(phone)}</b>\n\n"
        "📍 Yetkazib berish manzilini kiriting:\n"
        "<i>Ko'cha, uy, xona, qavat</i>"
    )


@router.message(Order.address)
async def order_address(message: Message, state: FSMContext):
    """Manzilni qabul qilish va buyurtmani tasdiqlash."""
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Iltimos, manzilni <b>matn</b> ko'rinishida yozing:")
        return
    address = message.text.strip()
    if len(address) < 5 or len(address) > 300:
        await message.answer("⚠️ Manzil 5-300 belgi orasida bo'lishi kerak:")
        return
    await state.update_data(address=address)
    data = await state.get_data()
    cart_text_str, total = cart_text(message.from_user.id)

    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash", callback_data="confirm_order")
    builder.button(text="❌ Bekor qilish", callback_data="cancel_order")
    builder.adjust(2)

    await message.answer(
        f"📋 <b>Buyurtma tasdiqlash</b>\n\n"
        f"{cart_text_str}\n\n"
        f"👤 <b>Ism:</b> {escape(data['name'])}\n"
        f"📞 <b>Telefon:</b> {escape(data['phone'])}\n"
        f"📍 <b>Manzil:</b> {escape(data['address'])}\n\n"
        f"Buyurtmani tasdiqlaysizmi?",
        reply_markup=builder.as_markup(),
    )
    await state.set_state(Order.confirm)


@router.callback_query(F.data == "confirm_order", Order.confirm)
async def cb_confirm_order(callback: CallbackQuery, state: FSMContext):
    """Buyurtmani tasdiqlash."""
    data = await state.get_data()
    user_id = callback.from_user.id
    cart_data = carts.get(user_id, {})

    if not cart_data:
        await callback.answer("🛒 Savat bo'sh!", show_alert=True)
        await state.clear()
        return

    # Buyurtma matnini yaratish
    items_parts = []
    total = 0
    for item_id, qty in cart_data.items():
        if item_id in MENU:
            item = MENU[item_id]
            cost = item["price"] * qty
            total += cost
            items_parts.append(f"{item['name']}×{qty}")

    items_text = ", ".join(items_parts)

    # Bazaga saqlash
    order_id = await save_order(
        user_id=user_id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
        items_text=items_text,
        total=total,
        name=data["name"],
        phone=data["phone"],
        address=data["address"],
    )

    # Tasdiqlash xabarini yuborish
    await callback.message.edit_text(
        f"✅ <b>Buyurtma #{order_id} qabul qilindi!</b>\n\n"
        f"📦 <b>Buyurtma:</b> {escape(items_text)}\n"
        f"💰 <b>Jami:</b> {format_price(total)} so'm\n\n"
        f"👤 {escape(data['name'])}\n"
        f"📞 {escape(data['phone'])}\n"
        f"📍 {escape(data['address'])}\n\n"
        f"⏳ <b>Holat:</b> Kutilmoqda\n\n"
        f"Tez orada operatorimiz siz bilan bog'lanadi.\n"
        f"Rahmat! 🙏"
    )

    # Adminga xabar
    for admin_id in ADMIN_IDS:
        try:
            await callback.bot.send_message(
                admin_id,
                f"🆕 <b>Yangi buyurtma #{order_id}</b>\n\n"
                f"👤 {escape(data['name'])}\n"
                f"📞 {escape(data['phone'])}\n"
                f"📍 {escape(data['address'])}\n"
                f"📦 {escape(items_text)}\n"
                f"💰 {format_price(total)} so'm",
            )
        except Exception as e:
            logger.error("Adminga xabar yuborilmadi (%s): %s", admin_id, e)

    # Savatni tozalash
    carts[user_id].clear()
    await state.clear()
    logger.info("Buyurtma #%s tasdiqlandi — %s so'm", order_id, total)


@router.callback_query(F.data == "cancel_order", Order.confirm)
async def cb_cancel_order(callback: CallbackQuery, state: FSMContext):
    """Buyurtmani bekor qilish."""
    await state.clear()
    await callback.message.edit_text(
        "❌ Buyurtma bekor qilindi.\n\nMenyuni ko'rish: /start"
    )
    await callback.answer()


# ─── Admin Handlerlar ───────────────────────────────────────────────
@router.callback_query(F.data.startswith("admin:"))
async def cb_admin(callback: CallbackQuery):
    """Admin callback handlerlari."""
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ Ruxsat yo'q", show_alert=True)
        return

    action = callback.data.split(":")[1]

    if action == "stats":
        stats = await get_order_stats()
        text = (
            f"📊 <b>Statistika</b>\n\n"
            f"📦 Buyurtmalar: {stats['orders']}\n"
            f"💰 Jami summa: {format_price(stats['total_sum'])} so'm\n"
            f"👥 Foydalanuvchilar: {stats['users']}"
        )
        await callback.answer()
        await callback.message.edit_text(text, reply_markup=admin_keyboard())

    elif action == "recent":
        orders = await get_recent_orders(10)
        if not orders:
            await callback.answer("Buyurtmalar yo'q", show_alert=True)
            return
        lines = ["📋 <b>Oxirgi 10 ta buyurtma:</b>\n"]
        status_emoji = {"pending": "⏳", "confirmed": "✅", "delivered": "🚚", "cancelled": "❌"}
        for oid, name, total, status, created_at in orders:
            emoji = status_emoji.get(status, "❓")
            lines.append(f"  #{oid} | {emoji} {status} | {name} | {format_price(total)} so'm | {created_at}")
        await callback.answer()
        await callback.message.edit_text("\n".join(lines), reply_markup=admin_keyboard())

    elif action == "refresh":
        await callback.answer("🔄 Yangilandi")
        await callback.message.edit_text("🔧 <b>Admin Panel</b>", reply_markup=admin_keyboard())


# ─── Bot ishga tushirish ────────────────────────────────────────────
async def main():
    """Asosiy funksiya."""
    if not BOT_TOKEN:
        logger.critical("BOT_TOKEN topilmadi! .env faylini tekshiring.")
        raise RuntimeError("BOT_TOKEN topilmadi. .env faylini to'ldiring.")

    # Bazani ishga tushirish
    await init_db()

    # Bot yaratish
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    # Dispatcher yaratish
    dp = Dispatcher(storage=MemoryStorage())

    # Middleware'larni qo'shish
    dp.message.middleware(ErrorMiddleware())
    dp.callback_query.middleware(ErrorMiddleware())
    dp.message.middleware(ThrottlingMiddleware(THROTTLE_RATE))
    dp.callback_query.middleware(ThrottlingMiddleware(THROTTLE_RATE))

    # Routerlarni ro'yxatdan o'tkazish
    dp.include_router(router)

    # Shutdown hook
    async def on_shutdown(bot: Bot):
        logger.info("Bot to'xtatilmoqda...")
        await bot.session.close()

    dp.shutdown.register(on_shutdown)

    # Botni ishga tushirish
    logger.info("🤖 Buyurtma Bot ishga tushdi! (@%s)", (await bot.get_me()).username)
    try:
        await dp.start_polling(bot)
    except KeyboardInterrupt:
        logger.info("Bot foydalanuvchi tomonidan to'xtatildi.")
    finally:
        await on_shutdown(bot)


if __name__ == "__main__":
    asyncio.run(main())
