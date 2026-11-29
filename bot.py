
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
ADMIN_ID = int(os.getenv("ADMIN_ID", "5560980087"))

# Постоянное хранилище Railway
DATA_DIR = os.getenv("DATA_DIR", ".")
os.makedirs(DATA_DIR, exist_ok=True)

FILE = os.path.join(DATA_DIR, "people.json")

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в настройках Railway!")

bot = Bot(token=TOKEN)
dp = Dispatcher()


# =========================
# РАБОТА СО СПИСКОМ
# =========================

def load_people():
    if os.path.exists(FILE):
        with open(FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_people():
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(people, f, ensure_ascii=False, indent=4)


people = load_people()


# =========================
# ПОКАЗАТЬ СПИСОК
# =========================

@dp.message(Command("list"))
async def show_list(message: Message):

    if not people:
        await message.answer("📋 Список пока пуст.")
        return

    result = "📋 <b>Список людей:</b>\n\n"

    for i, person in enumerate(people, 1):
        result += f"{i}. {escape(person)}\n"

    await message.answer(result, parse_mode="HTML")


# =========================
# ДОБАВИТЬ ЧЕЛОВЕКА
# =========================

@dp.message(Command("add"))
async def add_person(message: Message, command: CommandObject):

    if message.chat.type != "private":
        return

    if not message.from_user or message.from_user.id != ADMIN_ID:
        return

    name = (command.args or "").strip()

    if not name:
        await message.answer("Используй: /add Имя")
        return

    if name.casefold() in [p.casefold() for p in people]:
        await message.answer("⚠️ Этот человек уже есть в списке.")
        return

    people.append(name)
    save_people()

    await message.answer(
        f"✅ <b>{escape(name)}</b> добавлен в список!",
        parse_mode="HTML"
    )


# =========================
# УДАЛИТЬ ЧЕЛОВЕКА
# =========================

@dp.message(Command("remove"))
async def remove_person(message: Message, command: CommandObject):

    if message.chat.type != "private":
        return

    if not message.from_user or message.from_user.id != ADMIN_ID:
        return

    name = (command.args or "").strip()

    if not name:
        await message.answer("Используй: /remove Имя")
        return

    for person in people:
        if person.casefold() == name.casefold():
            people.remove(person)
            save_people()

            await message.answer(
                f"🗑 <b>{escape(person)}</b> удалён из списка!",
                parse_mode="HTML"
            )
            return

    await message.answer("⚠️ Такого человека нет в списке.")


# =========================
# ОЧИСТИТЬ СПИСОК
# =========================

@dp.message(Command("clear"))
async def clear_list(message: Message):

    if message.chat.type != "private":
        return

    if not message.from_user or message.from_user.id != ADMIN_ID:
        return

    people.clear()
    save_people()

    await message.answer("🗑 Список полностью очищен!")


# =========================
# ЗАПУСК БОТА
# =========================

async def main():
    print(f"Бот запущен! Файл данных: {FILE}")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

