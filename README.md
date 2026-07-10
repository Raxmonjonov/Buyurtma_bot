# 🍔 Buyurtma Bot

Taom yoki mahsulotlarni tanlab buyurtma berish imkonini yaratuvchi Telegram bot.

## ✨ Imkoniyatlar
- Menyudan taomlarni tanlash (inline tugmalar)
- Savat: mahsulotlar, sonlari va umumiy narx
- Buyurtma rasmiylashtirish: ism, telefon, manzil (FSM)
- Savatni tozalash

## 🛠 Texnologiyalar
- Python 3.11+
- [aiogram 3.x](https://docs.aiogram.dev/) (FSM — holatlar bilan)

## 🚀 O'rnatish

1. Kutubxonalarni o'rnating:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate      # Windows
   pip install -r requirements.txt
   ```

2. `.env.example` dan nusxa olib `.env` yarating:
   ```
   BOT_TOKEN=...
   ```
   `BOT_TOKEN` ni [@BotFather](https://t.me/BotFather) dan oling.

3. Ishga tushiring:
   ```bash
   python main.py
   ```

## 💬 Foydalanish
- `/start` — menyuni ochish
- Taomlarni savatga qo'shing → 🛒 Savat → ✅ Buyurtma berish
- Ism, telefon va manzilni kiriting → buyurtma qabul qilinadi

> Menyuni `main.py` ichidagi `MENU` lug'atidan o'zgartirishingiz mumkin.
