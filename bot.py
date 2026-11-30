
import asyncio
import json
import os
from html import escape

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandObject
from aiogram.types import Message


# =========================
# НАСТРОЙКИ
# =========================

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_ID_1 = int(os.getenv("ADMIN_ID_1", "0"))
ADMIN_ID_2 = int(os.getenv("ADMIN_ID_2", "0"))

ADMINS = [
    admin_id
    for admin_id in [ADMIN_ID_1, ADMIN_ID_2]
    if admin_id != 0
]

# ПОСТОЯННОЕ ХРАНИЛИЩЕ RAILWAY
DATA_DIR = os.getenv("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)

FILE = os.path.join(DATA_DIR, "people.json")
TITLE_FILE = os.path.join(DATA_DIR, "title.txt")

DEFAULT_TITLE = "Список людей"

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Railway Variables!")

bot = Bot(token=TOKEN)
dp = Dispatcher()


# =========================
# ЗАГРУЗКА ЗАГОЛОВКА
# =========================

def load_title():
    if os.path.exists(TITLE_FILE):
        with open(TITLE_FILE, "r", encoding="utf-8") as f:
            title = f.read().strip()
            return title if title else DEFAULT_TITLE

    return DEFAULT_TITLE


def save_title():
    temp_file = TITLE_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        f.write(list_title)

    os.replace(temp_file, TITLE_FILE)


list_title = load_title()


# =========================
# НОРМАЛИЗАЦИЯ ИМЕНИ
# =========================

def normalize_name(name):
    return " ".join(
        name.strip().lstrip("@").split()
    ).casefold()


# =========================
# РАБОТА СО СПИСКОМ
# =========================

def load_people():
    if os.path.exists(FILE):
        with open(FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)

        unique_people = []
        seen = set()

        for person in loaded:
            key = normalize_name(person)

            if key and key not in seen:
                unique_people.append(person)
                seen.add(key)

        return unique_people

    return []


def save_people():
    temp_file = FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(
            people,
            f,
            ensure_ascii=False,
            indent=4
        )

    os.replace(temp_file, FILE)


people = load_people()


# =========================
# ПРОВЕРКА АДМИНИСТРАТОРА
# =========================

def is_admin(message: Message):
    return (
        message.chat.type == "private"
        and message.from_user is not None
        and message.from_user.id in ADMINS
    )


# =========================
# ПОКАЗАТЬ СПИСОК
# ДОСТУПНО ВСЕМ
# =========================

@dp.message(Command("list"))
async def show_list(message: Message):

    if not people:
        await message.answer(
            f"📋 <b>{escape(list_title)}</b>\n\n"
            "Список пока пуст.",
            parse_mode="HTML"
        )
        return

    result = f"📋 <b>{escape(list_title)}</b>\n\n"

    for i, person in enumerate(people, 1):
        result += f"{i}. {escape(person)}\n"

    await message.answer(result, parse_mode="HTML")


# =========================
# ДОБАВИТЬ ЧЕЛОВЕКА
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("add"))
async def add_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    name = (command.args or "").strip()

    if not name:
        await message.answer("Используй: /add Имя")
        return

    new_key = normalize_name(name)

    if new_key in [normalize_name(p) for p in people]:
        await message.answer(
            "⚠️ Этот человек уже есть в списке!"
        )
        return

    people.append(name)
    save_people()

    await message.answer(
        f"✅ <b>{escape(name)}</b> добавлен в список!",
        parse_mode="HTML"
    )


# =========================
# УДАЛИТЬ ЧЕЛОВЕКА
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("remove"))
async def remove_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    name = (command.args or "").strip()

    if not name:
        await message.answer("Используй: /remove Имя")
        return

    target = normalize_name(name)

    for person in people:
        if normalize_name(person) == target:
            people.remove(person)
            save_people()

            await message.answer(
                f"🗑 <b>{escape(person)}</b> удалён из списка!",
                parse_mode="HTML"
            )
            return

    await message.answer(
        "⚠️ Такого человека нет в списке."
    )


# =========================
# ОЧИСТИТЬ СПИСОК
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("clear"))
async def clear_list(message: Message):

    if not is_admin(message):
        return

    people.clear()
    save_people()

    await message.answer(
        "🗑 Список полностью очищен!"
    )


# =========================
# ИЗМЕНИТЬ ЗАГОЛОВОК
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("title"))
async def change_title(message: Message, command: CommandObject):

    global list_title

    if not is_admin(message):
        return

    new_title = (command.args or "").strip()

    if not new_title:
        await message.answer(
            "Используй: /title Новое название"
        )
        return

    if len(new_title) > 100:
        await message.answer(
            "⚠️ Заголовок не должен быть длиннее 100 символов."
        )
        return

    list_title = new_title
    save_title()

    await message.answer(
        f"✅ Заголовок списка изменён!\n\n"
        f"📋 <b>{escape(list_title)}</b>",
        parse_mode="HTML"
    )


# =========================
# ПОКАЗАТЬ ТЕКУЩИЙ ЗАГОЛОВОК
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("gettitle"))
async def get_title(message: Message):

    if not is_admin(message):
        return

    await message.answer(
        f"📋 Текущий заголовок:\n"
        f"<b>{escape(list_title)}</b>",
        parse_mode="HTML"
    )


# =========================
# ЗАПУСК БОТА
# =========================

async def main():

    print("Бот запущен!")
    print(f"Администраторов: {len(ADMINS)}")
    print(f"Людей в списке: {len(people)}")
    print(f"Заголовок: {list_title}")
    print(f"Файл данных: {FILE}")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
