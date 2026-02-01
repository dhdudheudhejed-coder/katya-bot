import os
import asyncio
import sqlite3
from datetime import datetime
from typing import Optional, List, Tuple

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# =========================
# 1) НАСТРОЙКИ
# =========================
ADMIN_ID = 8212335054
ONLY_KATYA_MODE = True
KATYA_USERNAME = "Gorachka_faf"  # без @

DB_NAME = "wishes.db"

TOKEN = "8487951867:AAEYNsQf3Vm8EhmsVfhecKWww6xWKu937pA"


# =========================
# 2) БАЗА ДАННЫХ (SQLite)
# =========================
def connect():
    return sqlite3.connect(DB_NAME)

def init_db():
    with connect() as con:
        cur = con.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS wishes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_user_id INTEGER NOT NULL,
            from_name TEXT NOT NULL,
            from_username TEXT,
            category TEXT NOT NULL,
            text TEXT NOT NULL,
            deadline TEXT,
            status TEXT NOT NULL DEFAULT 'new',
            created_at TEXT NOT NULL
        )
        """)
        con.commit()

def add_wish(from_user_id: int, from_name: str, from_username: Optional[str],
             category: str, text: str, deadline: Optional[str], created_at: str) -> int:
    with connect() as con:
        cur = con.cursor()
        cur.execute("""
        INSERT INTO wishes (from_user_id, from_name, from_username, category, text, deadline, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (from_user_id, from_name, from_username, category, text, deadline, created_at))
        con.commit()
        return cur.lastrowid

def update_status(wish_id: int, status: str):
    with connect() as con:
        cur = con.cursor()
        cur.execute("UPDATE wishes SET status=? WHERE id=?", (status, wish_id))
        con.commit()

def get_wish(wish_id: int) -> Optional[Tuple]:
    with connect() as con:
        cur = con.cursor()
        cur.execute("""
        SELECT id, from_user_id, from_name, from_username, category, text, deadline, status, created_at
        FROM wishes WHERE id=?
        """, (wish_id,))
        return cur.fetchone()

def list_wishes(status: Optional[str] = None, limit: int = 20) -> List[Tuple]:
    with connect() as con:
        cur = con.cursor()
        if status:
            cur.execute("""
            SELECT id, category, text, deadline, status, created_at
            FROM wishes
            WHERE status=?
            ORDER BY id DESC
            LIMIT ?
            """, (status, limit))
        else:
            cur.execute("""
            SELECT id, category, text, deadline, status, created_at
            FROM wishes
            ORDER BY id DESC
            LIMIT ?
            """, (limit,))
        return cur.fetchall()

# =========================
# 3) FSM (шаги добавления желания)
# =========================
class WishFlow(StatesGroup):
    choosing_category = State()
    entering_text = State()
    entering_deadline = State()

# =========================
# 4) КНОПКИ
# =========================
def categories_kb():
    buttons = [
        [InlineKeyboardButton(text="🎁 Подарок", callback_data="cat:gift")],
        [InlineKeyboardButton(text="🍿 Свидание/время вместе", callback_data="cat:date")],
        [InlineKeyboardButton(text="💬 Внимание/слова", callback_data="cat:care")],
        [InlineKeyboardButton(text="🛠 Помощь/дело", callback_data="cat:help")],
        [InlineKeyboardButton(text="✨ Другое", callback_data="cat:other")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def admin_actions_kb(wish_id: int):
    buttons = [
        [
            InlineKeyboardButton(text="✅ Выполнено", callback_data=f"adm:done:{wish_id}"),
            InlineKeyboardButton(text="⏳ Отложить", callback_data=f"adm:later:{wish_id}")
        ],
        [
            InlineKeyboardButton(text="❌ Отказать", callback_data=f"adm:reject:{wish_id}"),
            InlineKeyboardButton(text="💬 Уточнить", callback_data=f"adm:needinfo:{wish_id}")
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# =========================
# 5) УТИЛИТЫ
# =========================
def is_katya(user_id: int, username: Optional[str]) -> bool:
    if not ONLY_KATYA_MODE:
        return True
    if username and username.lower() == KATYA_USERNAME.lower():
        return True
    return False

def fmt_admin(wish_id: int, from_name: str, from_username: Optional[str],
              category: str, text: str, deadline: Optional[str], created_at: str, status: str = "new") -> str:
    u = f"@{from_username}" if from_username else "(без username)"
    dl = deadline if deadline else "не указан"
    return (
        f"💌 Желание ID: {wish_id}\n"
        f"От: {from_name} {u}\n"
        f"Категория: {category}\n"
        f"Дедлайн: {dl}\n"
        f"Статус: {status}\n"
        f"Текст: {text}\n"
        f"Создано: {created_at}"
    )

# =========================
# 6) БОТ
# =========================
bot = Bot(token=TOKEN)
dp = Dispatcher()

@dp.message(Command("start"))
async def start(message: Message):
    if message.from_user.id == ADMIN_ID:
        await message.answer(
            "Привет, админ 👑\n"
            "Команды:\n"
            "/list — последние желания\n"
            "/show <id> — показать желание\n"
            "/filter <status> — фильтр (new/done/later/rejected/need_info)\n\n"
            "Катя добавляет желания командой /wish."
        )
    else:
        await message.answer(
            "Привет! 💗\n"
            "Это бот желаний.\n"
            "Команда: /wish — добавить желание"
        )

@dp.message(Command("wish"))
async def wish_start(message: Message, state: FSMContext):
    if message.from_user.id == ADMIN_ID:
        await message.answer("Ты админ 🙂 Желания добавляет Катя через /wish.")
        return

    if not is_katya(message.from_user.id, message.from_user.username):
        await message.answer("Извини, этот бот только для Кати 💗")
        return

    await state.set_state(WishFlow.choosing_category)
    await message.answer("Выбери категорию желания:", reply_markup=categories_kb())

@dp.callback_query(F.data.startswith("cat:"))
async def category_chosen(callback: CallbackQuery, state: FSMContext):
    cat_code = callback.data.split(":")[1]
    mapping = {
        "gift": "🎁 Подарок",
        "date": "🍿 Свидание/время вместе",
        "care": "💬 Внимание/слова",
        "help": "🛠 Помощь/дело",
        "other": "✨ Другое",
    }
    category = mapping.get(cat_code, "✨ Другое")

    await state.update_data(category=category)
    await state.set_state(WishFlow.entering_text)
    await callback.message.answer("Теперь напиши желание одним сообщением (что ты хочешь):")
    await callback.answer()

@dp.message(WishFlow.entering_text, F.text)
async def text_entered(message: Message, state: FSMContext):
    text = message.text.strip()
    if len(text) < 2:
        await message.answer("Слишком коротко. Напиши чуть подробнее 🙏")
        return

    await state.update_data(text=text)
    await state.set_state(WishFlow.entering_deadline)
    await message.answer(
        "Дедлайн (необязательно).\n"
        "Напиши как удобно (например: «до пятницы», «14.02», «вечером»).\n"
        "Если дедлайн не нужен — напиши: -"
    )

@dp.message(WishFlow.entering_deadline, F.text)
async def deadline_entered(message: Message, state: FSMContext):
    deadline_raw = message.text.strip()
    deadline = None if deadline_raw == "-" else deadline_raw

    data = await state.get_data()
    category = data["category"]
    text = data["text"]

    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    from_name = message.from_user.full_name
    from_username = message.from_user.username

    wish_id = add_wish(
        from_user_id=message.from_user.id,
        from_name=from_name,
        from_username=from_username,
        category=category,
        text=text,
        deadline=deadline,
        created_at=created_at
    )

    admin_text = fmt_admin(wish_id, from_name, from_username, category, text, deadline, created_at, status="new")
    await bot.send_message(ADMIN_ID, admin_text, reply_markup=admin_actions_kb(wish_id))

    await message.answer("Принято 💗 Я отправил твоё желание.")
    await state.clear()

# ------- Админ: списки -------
@dp.message(Command("list"))
async def admin_list(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    rows = list_wishes(limit=20)
    if not rows:
        await message.answer("Пока желаний нет.")
        return

    lines = ["📌 Последние желания:"]
    for (wish_id, category, text, deadline, status, created_at) in rows:
        short = text[:45] + ("…" if len(text) > 45 else "")
        dl = deadline if deadline else "-"
        lines.append(f"ID {wish_id} | {status} | {category} | до: {dl} | {short}")
    lines.append("\n/show <id> — открыть полностью")
    await message.answer("\n".join(lines))

@dp.message(Command("filter"))
async def admin_filter(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    parts = message.text.split()
    if len(parts) != 2:
        await message.answer("Использование: /filter new  (или done/later/rejected/need_info)")
        return

    status = parts[1].strip()
    rows = list_wishes(status=status, limit=30)
    if not rows:
        await message.answer(f"Ничего не найдено со статусом: {status}")
        return

    lines = [f"📌 Желания со статусом: {status}"]
    for (wish_id, category, text, deadline, st, created_at) in rows:
        short = text[:45] + ("…" if len(text) > 45 else "")
        dl = deadline if deadline else "-"
        lines.append(f"ID {wish_id} | {category} | до: {dl} | {short}")
    await message.answer("\n".join(lines))

@dp.message(Command("show"))
async def admin_show(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Использование: /show 12")
        return

    wish_id = int(parts[1])
    w = get_wish(wish_id)
    if not w:
        await message.answer("Не найдено.")
        return

    (wid, from_uid, from_name, from_username, category, text, deadline, status, created_at) = w
    await message.answer(
        fmt_admin(wid, from_name, from_username, category, text, deadline, created_at, status=status),
        reply_markup=admin_actions_kb(wid)
    )

# ------- Админ: кнопки -------
@dp.callback_query(F.data.startswith("adm:"))
async def admin_action(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    _, action, wish_id_str = callback.data.split(":")
    wish_id = int(wish_id_str)

    w = get_wish(wish_id)
    if not w:
        await callback.answer("Желание не найдено.", show_alert=True)
        return

    (wid, from_uid, from_name, from_username, category, text, deadline, status, created_at) = w

    if action == "done":
        update_status(wish_id, "done")
        await bot.send_message(from_uid, f"✅ Твоё желание (ID {wish_id}) отмечено как выполненное 💗")
        await callback.answer("Выполнено.")

    elif action == "later":
        update_status(wish_id, "later")
        await bot.send_message(from_uid, f"⏳ Желание (ID {wish_id}) отложено. Я вернусь к нему позже 💗")
        await callback.answer("Отложено.")

    elif action == "reject":
        update_status(wish_id, "rejected")
        await bot.send_message(from_uid, f"❌ Желание (ID {wish_id}) пока не могу выполнить. Но я рядом 💗")
        await callback.answer("Отказано.")

    elif action == "needinfo":
        update_status(wish_id, "need_info")
        await bot.send_message(from_uid, f"💬 По желанию (ID {wish_id}) нужно уточнение. Напиши детали одним сообщением.")
        await callback.answer("Запросил уточнение.")

    else:
        await callback.answer("Неизвестное действие.", show_alert=True)

async def main():
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
