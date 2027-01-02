import asyncio
import sqlite3
import os
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile

BOT_TOKEN = "8631472833:AAHzjHOK58r7xaaJy_vcwA-ak2PvuVCLd9o"
ADMIN_GROUP_ID = -1005970546505
ADMIN_IDS = {9094224169, 8666377784, 7642906793}

CARD_NUMBER = "9112 3800 5449 9365"
CARD_HOLDER = "Анджелика Михайловна Эчмочпочмакова"

PRICE_PER_100_RU = 220.0
PRICE_PER_100_BY = 8.0
WITHDRAW_MIN_GOLD = 20
FEE_PERCENT = 20

EXAMPLE_PHOTO = "example.jpg" if os.path.exists("example.jpg") else ("example.png" if os.path.exists("example.png") else None)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

bot_running = True
waiting_support = set()
waiting_custom_gold = set()
waiting_receipt = {}
waiting_withdraw = set()
withdraw_step = {}

DB_PATH = "zerex.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cur = conn.cursor()

cur.execute("""CREATE TABLE IF NOT EXISTS users(
    uid INTEGER PRIMARY KEY,
    username TEXT,
    currency TEXT DEFAULT 'RU',
    balance_ru REAL DEFAULT 0,
    balance_by REAL DEFAULT 0,
    gold_balance REAL DEFAULT 0
)""")
cur.execute("""CREATE TABLE IF NOT EXISTS orders(
    oid TEXT PRIMARY KEY,
    uid INTEGER,
    username TEXT,
    type TEXT,
    item TEXT,
    amount REAL,
    price REAL,
    currency TEXT,
    receipt TEXT,
    status TEXT
)""")
cur.execute("""CREATE TABLE IF NOT EXISTS tickets(
    tid TEXT PRIMARY KEY,
    uid INTEGER,
    username TEXT,
    text TEXT,
    status TEXT DEFAULT 'open'
)""")
cur.execute("""CREATE TABLE IF NOT EXISTS bot_stock(
    id INTEGER PRIMARY KEY CHECK (id = 1),
    gold REAL DEFAULT 0
)""")
cur.execute("INSERT OR IGNORE INTO bot_stock(id, gold) VALUES(1, 0)")
conn.commit()

try:
    cur.execute("ALTER TABLE users ADD COLUMN gold_balance REAL DEFAULT 0")
    conn.commit()
except Exception:
    pass

def ensure_user(uid, username=""):
    cur.execute("SELECT uid FROM users WHERE uid=?", (uid,))
    if not cur.fetchone():
        cur.execute("INSERT INTO users(uid, username) VALUES(?,?)", (uid, username))
        conn.commit()

def get_user(uid):
    cur.execute("SELECT currency, gold_balance FROM users WHERE uid=?", (uid,))
    row = cur.fetchone()
    if not row:
        ensure_user(uid)
        row = ("RU", 0.0)
    return {"currency": row[0], "gold_balance": row[1]}

def set_currency(uid, code):
    cur.execute("UPDATE users SET currency=? WHERE uid=?", (code, uid))
    conn.commit()

def get_gold_balance(uid):
    return get_user(uid)["gold_balance"]

def update_gold_balance(uid, amount):
    ensure_user(uid)
    cur.execute("UPDATE users SET gold_balance = gold_balance + ? WHERE uid=?", (amount, uid))
    conn.commit()

def get_stock():
    cur.execute("SELECT gold FROM bot_stock WHERE id=1")
    row = cur.fetchone()
    return row[0] if row else 0.0

def update_stock(delta):
    cur.execute("UPDATE bot_stock SET gold = gold + ? WHERE id=1", (delta,))
    conn.commit()

def next_oid():
    cur.execute("SELECT COUNT(*) FROM orders")
    return f"ORD{cur.fetchone()[0]+1:04d}"

def next_tid():
    cur.execute("SELECT COUNT(*) FROM tickets")
    return f"TKT{cur.fetchone()[0]+1:04d}"

def price_for_gold(gold, code):
    base = PRICE_PER_100_RU if code == "RU" else PRICE_PER_100_BY
    return round(gold * base / 100.0, 2)

def currency_label(code):
    return "руб. РФ" if code == "RU" else "бел. руб."

def main_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 Каталог", callback_data="catalog")],
        [InlineKeyboardButton(text="👤 Профиль", callback_data="profile")],
        [InlineKeyboardButton(text="💸 Вывести Голду", callback_data="withdraw")],
        [InlineKeyboardButton(text="💬 Поддержка", callback_data="support")],
    ])

def catalog_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="50 голды", callback_data="gold_50"),
         InlineKeyboardButton(text="100 голды", callback_data="gold_100")],
        [InlineKeyboardButton(text="150 голды", callback_data="gold_150"),
         InlineKeyboardButton(text="200 голды", callback_data="gold_200")],
        [InlineKeyboardButton(text="✏️ Своё количество", callback_data="gold_custom")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")],
    ])

def currency_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Российские рубли (RU)", callback_data="cur_RU")],
        [InlineKeyboardButton(text="Белорусские рубли (BY)", callback_data="cur_BY")],
    ])

def back_kb(target="main_menu"):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀️ Назад", callback_data=target)]])

def review_kb(oid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Принять", callback_data=f"accept_{oid}")],
        [InlineKeyboardButton(text="❌ Отменить", callback_data=f"cancel_{oid}")],
    ])

def ticket_reply_kb(tid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Ответить", callback_data=f"reply_{tid}")]
    ])

def text_menu(uid):
    u = get_user(uid)
    label = "Российские рубли" if u["currency"] == "RU" else "Белорусские рубли"
    return (
        "SAINT MARKET\n\n"
        "Добро пожаловать! Выберите раздел:\n\n"
        f"Валюта: {label}\n"
        f"Баланс голды: {u['gold_balance']:.2f}"
    )

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    global bot_running
    if message.chat.id == ADMIN_GROUP_ID:
        bot_running = True
        await message.answer("Бот запущен.")
        return
    if message.chat.type != "private":
        return
    if not bot_running:
        await message.answer("🛠 Сейчас идут технические работы.\nБот временно недоступен. Попробуйте позже.")
        return
    uid = message.from_user.id
    ensure_user(uid, message.from_user.username or "")
    await message.answer("SAINT MARKET\n\nВыберите валюту:", reply_markup=currency_kb())

@dp.message(Command("stop"))
async def cmd_stop(message: types.Message):
    global bot_running
    if message.chat.id != ADMIN_GROUP_ID:
        return
    bot_running = False
    await message.answer("⛔ Бот остановлен.")

@dp.message(Command("ras"))
async def cmd_ras(message: types.Message):
    if message.chat.id != ADMIN_GROUP_ID:
        return
    text = message.text.replace("/ras", "", 1).strip()
    if not text:
        await message.answer("Использование: /ras текст")
        return
    cur.execute("SELECT uid FROM users")
    rows = cur.fetchall()
    sent = failed = 0
    for (uid,) in rows:
        try:
            await bot.send_message(uid, text)
            sent += 1
        except Exception:
            failed += 1
    await message.answer(f"📢 Рассылка завершена. Отправлено: {sent}, ошибок: {failed}.")

@dp.message(Command("pop"))
async def cmd_pop(message: types.Message):
    if message.chat.id != ADMIN_GROUP_ID:
        return
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer("Использование: /pop СУММА_ГОЛДЫ")
        return
    try:
        amount = float(parts[1])
    except Exception:
        await message.answer("Сумма должна быть числом.")
        return
    update_stock(amount)
    await message.answer(f"✅ Склад пополнен на {amount:.2f} голды. Всего на складе: {get_stock():.2f}")

@dp.message(Command("stock"))
async def cmd_stock(message: types.Message):
    if message.chat.id != ADMIN_GROUP_ID:
        return
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer(f"📦 Голды на складе: {get_stock():.2f}")

@dp.message(Command("reset"))
async def cmd_reset(message: types.Message):
    if message.chat.id != ADMIN_GROUP_ID:
        return
    if message.from_user.id not in ADMIN_IDS:
        return
    cur.execute("UPDATE users SET gold_balance=0")
    cur.execute("UPDATE bot_stock SET gold=0 WHERE id=1")
    conn.commit()
    await message.answer("✅ Все балансы голды и склад обнулены.")

@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if message.chat.id != ADMIN_GROUP_ID:
        return
    cur.execute("SELECT COUNT(*) FROM users"); users = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM orders"); orders = cur.fetchone()[0]
    await message.answer(f"📊 Статистика\n\n👥 Пользователей: {users}\n🧾 Заказов: {orders}\n📦 На складе: {get_stock():.2f} голды")

@dp.message(Command("orders"))
async def cmd_orders(message: types.Message):
    if message.chat.id != ADMIN_GROUP_ID:
        return
    cur.execute("SELECT oid, uid, item, price, currency, status FROM orders ORDER BY rowid DESC LIMIT 10")
    rows = cur.fetchall()
    if not rows:
        await message.answer("Заказов нет.")
        return
    text = "🧾 Последние заказы:\n\n" + "\n".join(f"{o} | {u} | {i} | {p:.2f} {c} | {s}" for o, u, i, p, c, s in rows)
    await message.answer(text)

@dp.callback_query()
async def cb_handler(callback: types.CallbackQuery):
    data = callback.data
    uid = callback.from_user.id
    if not bot_running and uid not in ADMIN_IDS:
        await callback.answer("🛠 Сейчас идут технические работы.", show_alert=True)
        return
    ensure_user(uid, callback.from_user.username or "")

    if data.startswith("cur_"):
        set_currency(uid, data.replace("cur_", ""))
        await callback.message.edit_text(text_menu(uid), reply_markup=main_menu_kb())
        await callback.answer()

    elif data == "main_menu":
        await callback.message.edit_text(text_menu(uid), reply_markup=main_menu_kb())
        await callback.answer()

    elif data == "catalog":
        u = get_user(uid)
        label = currency_label(u["currency"])
        text = (
            "🛒 Каталог — Купить Голду\n\n"
            f"50 голды — {price_for_gold(50, u['currency']):.2f} {label}\n"
            f"100 голды — {price_for_gold(100, u['currency']):.2f} {label}\n"
            f"150 голды — {price_for_gold(150, u['currency']):.2f} {label}\n"
            f"200 голды — {price_for_gold(200, u['currency']):.2f} {label}\n\n"
            "Выберите пакет:"
        )
        await callback.message.edit_text(text, reply_markup=catalog_kb())
        await callback.answer()

    elif data.startswith("gold_"):
        code = data.replace("gold_", "")
        u = get_user(uid)
        cur_code = u["currency"]
        label = currency_label(cur_code)

        if code == "custom":
            waiting_custom_gold.add(uid)
            await callback.message.edit_text(
                f"Введите количество голды (целое число, минимум {WITHDRAW_MIN_GOLD}):",
                reply_markup=back_kb("catalog"))
            await callback.answer()
            return

        gold = int(code)
        price = price_for_gold(gold, cur_code)

        if get_stock() < gold:
            await callback.answer("На складе недостаточно голды. Ожидайте пополнения.", show_alert=True)
            return

        oid = next_oid()
        cur.execute(
            "INSERT INTO orders(oid, uid, username, type, item, amount, price, currency, status) VALUES(?,?,?,?,?,?,?,?,?)",
            (oid, uid, callback.from_user.username or "", "buy_gold", f"{gold} голды", gold, price, cur_code, "pending")
        )
        conn.commit()
        waiting_receipt[uid] = oid
        await callback.message.edit_text(
            f"Заказ {oid}\n\nТовар: {gold} голды\nСумма: {price:.2f} {label}\n\n"
            "Реквизиты для перевода:\n"
            f"Получатель: {CARD_HOLDER}\nНомер карты: {CARD_NUMBER}\n\n"
            "📸 Отправьте скриншот чека в этот чат."
        )
        await callback.answer()

    elif data == "profile":
        u = get_user(uid)
        label = "Российские рубли" if u["currency"] == "RU" else "Белорусские рубли"
        text = (
            f"👤 Профиль\n\nID: {uid}\nUsername: @{callback.from_user.username or 'нет'}\n"
            f"Валюта: {label}\n"
            f"Баланс голды: {u['gold_balance']:.2f}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Изменить валюту", callback_data="change_currency")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")],
        ])
        await callback.message.edit_text(text, reply_markup=kb)
        await callback.answer()

    elif data == "change_currency":
        await callback.message.edit_text("Выберите валюту:", reply_markup=currency_kb())
        await callback.answer()

    elif data == "support":
        waiting_support.add(uid)
        await callback.message.edit_text("💬 Поддержка\n\nНапишите ваш вопрос одним сообщением.", reply_markup=back_kb("main_menu"))
        await callback.answer()

    elif data == "withdraw":
        bal = get_gold_balance(uid)
        await callback.message.edit_text(
            f"💸 Вывод Голды\n\n"
            f"Ваш баланс голды: {bal:.2f}\n"
            f"Минимум — {WITHDRAW_MIN_GOLD} голды.\n"
            f"Комиссия — {FEE_PERCENT}%.\n\n"
            f"Напишите количество голды (от {WITHDRAW_MIN_GOLD}):",
            reply_markup=back_kb("main_menu")
        )
        waiting_withdraw.add(uid)
        withdraw_step[uid] = {"step": "amount"}
        await callback.answer()

    elif data.startswith("accept_") or data.startswith("cancel_"):
        await handle_decision(callback)

    else:
        await callback.answer()

@dp.message(lambda m: m.chat.type == "private" and m.text)
async def text_handler(message: types.Message):
    if not bot_running:
        return
    uid = message.from_user.id
    txt = message.text.strip()

    if uid in waiting_support:
        waiting_support.discard(uid)
        tid = next_tid()
        cur.execute("INSERT INTO tickets(tid, uid, username, text) VALUES(?,?,?,?)",
                    (tid, uid, message.from_user.username or "", txt))
        conn.commit()
        await bot.send_message(
            ADMIN_GROUP_ID,
            f"💬 ТИКЕТ {tid}\nПользователь: @{message.from_user.username or 'без_username'} (ID: {uid})\n\n{txt}",
            reply_markup=ticket_reply_kb(tid)
        )
        await message.answer("✅ Сообщение отправлено в поддержку. Ожидайте ответа.", reply_markup=main_menu_kb())
        return

    if uid in waiting_custom_gold and txt.isdigit():
        waiting_custom_gold.discard(uid)
        gold = int(txt)
        if gold < WITHDRAW_MIN_GOLD:
            await message.answer(f"Минимум — {WITHDRAW_MIN_GOLD} голды.", reply_markup=back_kb("catalog"))
            return
        u = get_user(uid)
        cur_code = u["currency"]
        price = price_for_gold(gold, cur_code)
        if get_stock() < gold:
            await message.answer("❌ На складе недостаточно голды.")
            return
        oid = next_oid()
        cur.execute(
            "INSERT INTO orders(oid, uid, username, type, item, amount, price, currency, status) VALUES(?,?,?,?,?,?,?,?,?)",
            (oid, uid, message.from_user.username or "", "buy_gold", f"{gold} голды", gold, price, cur_code, "pending")
        )
        conn.commit()
        waiting_receipt[uid] = oid
        await message.answer(
            f"Заказ {oid}\n\nТовар: {gold} голды\nСумма: {price:.2f} {currency_label(cur_code)}\n\n"
            "Реквизиты для перевода:\n"
            f"Получатель: {CARD_HOLDER}\nНомер карты: {CARD_NUMBER}\n\n"
            "📸 Отправьте скриншот чека в этот чат."
        )
        return

    if uid in waiting_withdraw:
        step = withdraw_step[uid]["step"]
        if step == "amount":
            if not txt.isdigit() or int(txt) < WITHDRAW_MIN_GOLD:
                await message.answer(f"Введите число от {WITHDRAW_MIN_GOLD}.")
                return
            amount = int(txt)
            bal = get_gold_balance(uid)
            if bal < amount:
                await message.answer(
                    f"❌ Недостаточно голды на балансе.\nУ тебя: {bal:.2f}, запрошено: {amount}."
                )
                waiting_withdraw.discard(uid)
                withdraw_step.pop(uid, None)
                return
            withdraw_step[uid]["amount"] = amount
            withdraw_step[uid]["step"] = "photo"
            await message.answer(
                "📸 Выстави оружие на рынок и пришли скриншот, как на примере:\n\n"
                "На скриншоте должно быть видно:\n"
                "• Оружие\n"
                "• Наклейку\n"
                "• Твой аватар"
            )
            if EXAMPLE_PHOTO:
                try:
                    await bot.send_photo(uid, FSInputFile(EXAMPLE_PHOTO),
                                         caption="Пример скриншота: оружие, наклейка, аватар.")
                except Exception:
                    await message.answer("Картинка-пример не загружена.")
            else:
                await message.answer("Картинка-пример не загружена.")
        return

@dp.message(lambda m: m.chat.type == "private" and m.photo is not None)
async def photo_handler(message: types.Message):
    if not bot_running:
        return
    uid = message.from_user.id
    file_id = message.photo[-1].file_id

    if uid in waiting_receipt:
        oid = waiting_receipt.pop(uid)
        cur.execute("UPDATE orders SET receipt=?, status='pending' WHERE oid=?", (file_id, oid))
        conn.commit()
        await message.answer("✅ Скриншот чека получен. С вами скоро свяжется админ.", reply_markup=main_menu_kb())
        cur.execute("SELECT username, item, amount, price, currency FROM orders WHERE oid=?", (oid,))
        row = cur.fetchone()
        await bot.send_photo(
            ADMIN_GROUP_ID,
            file_id,
            caption=(
                f"🛒 ЗАКАЗ {oid}\nПользователь: @{row[0]} (ID: {uid})\n"
                f"Товар: {row[1]}\nСумма: {row[3]:.2f} {currency_label(row[4])}\n"
                f"📦 На складе: {get_stock():.2f} голды"
            ),
            reply_markup=review_kb(oid)
        )
        return

    if uid in waiting_withdraw and withdraw_step.get(uid, {}).get("step") == "photo":
        w = withdraw_step.pop(uid)
        waiting_withdraw.discard(uid)
        if get_gold_balance(uid) < w["amount"]:
            await message.answer("❌ Недостаточно голды на балансе.")
            return
        amount = w["amount"]
        update_gold_balance(uid, -amount)
        net = round(amount * (100 - FEE_PERCENT) / 100.0, 2)
        await message.answer(
            f"✅ Заявка на вывод {amount} голды отправлена. С вами скоро свяжется админ.",
            reply_markup=main_menu_kb()
        )
        await bot.send_photo(
            ADMIN_GROUP_ID,
            file_id,
            caption=(
                f"💸 ЗАЯВКА НА ВЫВОД ГОЛДЫ\nПользователь: @{message.from_user.username or 'без_username'} (ID: {uid})\n"
                f"Количество: {amount}\n"
                f"Комиссия {FEE_PERCENT}% (на нас): {amount - net:.2f}\n"
                f"Выдать игроку: {net:.2f} голды"
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Принять", callback_data=f"accept_wd_{uid}")],
                [InlineKeyboardButton(text="❌ Отменить", callback_data=f"cancel_wd_{uid}")],
            ])
        )

async def handle_decision(callback: types.CallbackQuery):
    data = callback.data
    if data.startswith("accept_wd_") or data.startswith("cancel_wd_"):
        action = "accept" if data.startswith("accept_wd_") else "cancel"
        target_uid = int(data.split("_")[-1])
        try:
            if action == "accept":
                await bot.send_message(target_uid, "✅ Заявка на вывод голды подтверждена. Ожидайте.")
            else:
                await bot.send_message(target_uid, "❌ Заявка на вывод голды отклонена.")
        except Exception:
            pass
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer()
        return

    action, oid = data.split("_", 1)
    cur.execute("SELECT uid, amount, status FROM orders WHERE oid=?", (oid,))
    row = cur.fetchone()
    if not row:
        await callback.answer("Заказ не найден")
        return
    uid, amount, status = row
    if status != "pending":
        await callback.answer("Уже обработан")
        return
    if action == "accept":
        cur.execute("UPDATE orders SET status='approved' WHERE oid=?", (oid,))
        update_gold_balance(uid, amount)
        update_stock(-amount)
        conn.commit()
        try:
            await bot.send_message(uid, f"✅ Заказ {oid} подтверждён. Начислено {amount:.0f} голды на баланс.")
        except Exception:
            pass
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply(f"Заказ {oid} ПОДТВЕРЖДЁН. Начислено {amount:.0f} голды пользователю {uid}.")
    else:
        cur.execute("UPDATE orders SET status='cancelled' WHERE oid=?", (oid,))
        conn.commit()
        try:
            await bot.send_message(uid, f"❌ Заказ {oid} отклонён.")
        except Exception:
            pass
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply(f"Заказ {oid} ОТМЕНЁН")
    await callback.answer()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
