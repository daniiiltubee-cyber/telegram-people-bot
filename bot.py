
import asyncio
import json
import os
import time
from html import escape

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandObject
from aiogram.types import Message


# ==========================================
# НАСТРОЙКИ
# ==========================================

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_ID_1 = int(os.getenv("ADMIN_ID_1", "0"))
ADMIN_ID_2 = int(os.getenv("ADMIN_ID_2", "0"))

ADMINS = {
    admin_id
    for admin_id in (ADMIN_ID_1, ADMIN_ID_2)
    if admin_id != 0
}

# Постоянное хранилище Railway Volume
DATA_DIR = os.getenv("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)

FILE = os.path.join(DATA_DIR, "people.json")
TITLE_FILE = os.path.join(DATA_DIR, "title.txt")

DEFAULT_TITLE = "Список людей"

# Ограничение просмотра списка
LIST_COOLDOWN = 5 * 60
list_cooldowns = {}

# Ожидающие добавления
pending_add = {}

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Railway Variables!")

bot = Bot(token=TOKEN)
dp = Dispatcher()


# ==========================================
# ЗАГОЛОВОК
# ==========================================

def load_title():
    if os.path.exists(TITLE_FILE):
        with open(TITLE_FILE, "r", encoding="utf-8") as f:
            return f.read().strip() or DEFAULT_TITLE

    return DEFAULT_TITLE


def save_title():
    temp_file = TITLE_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        f.write(list_title)

    os.replace(temp_file, TITLE_FILE)


list_title = load_title()


# ==========================================
# НОРМАЛИЗАЦИЯ
# ==========================================

def normalize_name(name):
    return " ".join(name.strip().split()).casefold()


# ==========================================
# ЗАГРУЗКА ЗАПИСЕЙ
# ==========================================

def load_people():

    if not os.path.exists(FILE):
        return []

    with open(FILE, "r", encoding="utf-8") as f:
        loaded = json.load(f)

    unique_people = []
    seen = set()

    for item in loaded:

        # Поддержка старого формата
        if isinstance(item, str):
            text = item.strip()

            person = {
                "score": 0,
                "text": text,
                "html": escape(text)
            }

        elif isinstance(item, dict):

            text = str(item.get("text", "")).strip()

            if not text:
                continue

            old_url = str(item.get("url", "")).strip()

            if item.get("html"):
                html_text = str(item["html"])

            elif old_url:
                html_text = (
                    f'<a href="{escape(old_url, quote=True)}">'
                    f'{escape(text)}</a>'
                )

            else:
                html_text = escape(text)

            person = {
                "score": int(item.get("score", 0)),
                "text": text,
                "html": html_text
            }

        else:
            continue

        key = normalize_name(person["text"])

        if not key or key in seen:
            continue

        unique_people.append(person)
        seen.add(key)

    return unique_people


people = load_people()


# ==========================================
# СОХРАНЕНИЕ И СОРТИРОВКА
# ==========================================

def sort_people():

    people.sort(
        key=lambda person: person["score"],
        reverse=True
    )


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


sort_people()
save_people()


# ==========================================
# ПРОВЕРКА АДМИНИСТРАТОРА
# ==========================================

def is_admin(message: Message):

    return (
        message.chat.type == "private"
        and message.from_user is not None
        and message.from_user.id in ADMINS
    )


# ==========================================
# ПОЛУЧЕНИЕ ФОРМАТИРОВАННОГО ТЕКСТА
# ==========================================

def get_formatted_message(message: Message):

    # Telegram entities автоматически преобразуются
    # в HTML, включая встроенные гиперссылки.

    if message.text:
        plain_text = message.text
        html_text = message.html_text

    elif message.caption:
        plain_text = message.caption
        html_text = message.html_caption

    else:
        return None, None

    if not html_text:
        html_text = escape(plain_text)

    return plain_text, html_text


# ==========================================
# ПОКАЗАТЬ СПИСОК
# ДОСТУПНО ВСЕМ
# ==========================================

@dp.message(Command("list"))
async def show_list(message: Message):

    user_id = message.from_user.id if message.from_user else None

    # Администраторы без ограничений
    if user_id not in ADMINS:

        if user_id is None:
            return

        now = time.time()

        last_used = list_cooldowns.get(user_id, 0)

        remaining = LIST_COOLDOWN - (now - last_used)

        if remaining > 0:

            minutes = int(remaining // 60)
            seconds = int(remaining % 60)

            await message.answer(
                f"⏳ Следующий просмотр доступен "
                f"через {minutes} мин. {seconds} сек."
            )

            return

        list_cooldowns[user_id] = now

    if not people:

        await message.answer(
            f"📋 <b>{escape(list_title)}</b>\n\n"
            "Список пока пуст.",
            parse_mode="HTML"
        )

        return

    result = f"📋 <b>{escape(list_title)}</b>\n\n"

    for i, person in enumerate(people, 1):

        result += (
            f"{i}. <b>{person['score']}</b> — "
            f"{person['html']}\n"
        )

    await message.answer(
        result,
        parse_mode="HTML",
        disable_web_page_preview=True
    )


# ==========================================
# НАЧАТЬ ДОБАВЛЕНИЕ
# ТОЛЬКО АДМИНЫ
# ==========================================

@dp.message(Command("add"))
async def add_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    args = (command.args or "").strip()

    if not args:

        await message.answer(
            "Используй: /add 220\n\n"
            "После этого отправь готовое сообщение "
            "со встроенными ссылками."
        )

        return

    try:
        score = int(args)

    except ValueError:

        await message.answer(
            "⚠️ Укажи только целое число рейтинга.\n\n"
            "Пример: /add 220"
        )

        return

    if score < 0:

        await message.answer(
            "⚠️ Рейтинг не может быть отрицательным."
        )

        return

    user_id = message.from_user.id

    pending_add[user_id] = score

    await message.answer(
        f"✍️ Отправь следующим сообщением запись "
        f"с рейтингом <b>{score}</b>.\n\n"
        "Я сохраню текст, форматирование "
        "и все встроенные ссылки.\n\n"
        "Для отмены отправь /cancel.",
        parse_mode="HTML"
    )


# ==========================================
# ОТМЕНИТЬ ДОБАВЛЕНИЕ
# ==========================================

@dp.message(Command("cancel"))
async def cancel_add(message: Message):

    if not is_admin(message):
        return

    user_id = message.from_user.id

    if user_id in pending_add:

        del pending_add[user_id]

        await message.answer(
            "❌ Добавление отменено."
        )

    else:

        await message.answer(
            "Нет ожидающего добавления."
        )

@dp.message(Command("myid"))
async def show_my_id(message: Message):

    await message.answer(
        f"Твой Telegram ID: {message.from_user.id}\n"
        f"ID администраторов: {ADMINS}\n"
        f"Ты администратор: {is_admin(message)}"
    )



# ==========================================
# ПОЛУЧИТЬ СООБЩЕНИЕ И СОХРАНИТЬ ССЫЛКИ
# ==========================================

@dp.message()
async def receive_person(message: Message):

    if not is_admin(message):
        return

    if not message.from_user:
        return

    user_id = message.from_user.id

    if user_id not in pending_add:
        return

    plain_text, html_text = get_formatted_message(message)

    if not plain_text:

        await message.answer(
            "⚠️ Пришли текстовое сообщение "
            "или изображение с подписью."
        )

        return

    score = pending_add[user_id]

    new_key = normalize_name(plain_text)

    # Проверка существующих записей
    for person in people:

        if normalize_name(person["text"]) == new_key:

            old_score = person["score"]

            person["score"] = score
            person["html"] = html_text

            sort_people()
            save_people()

            del pending_add[user_id]

            await message.answer(
                "🔄 <b>Запись обновлена!</b>\n\n"
                f"Рейтинг: {old_score} → {score}\n\n"
                "Текст, форматирование и ссылки сохранены.",
                parse_mode="HTML"
            )

            return

    # Добавление новой записи
    people.append({
        "score": score,
        "text": plain_text,
        "html": html_text
    })

    sort_people()
    save_people()

    del pending_add[user_id]

    position = next(
        i for i, person in enumerate(people, 1)
        if normalize_name(person["text"]) == new_key
    )

    await message.answer(
        "✅ <b>Запись успешно добавлена!</b>\n\n"
        f"Рейтинг: {score}\n"
        f"Место в списке: {position}\n\n"
        "Текст, форматирование и ссылки сохранены.",
        parse_mode="HTML"
    )


# ==========================================
# УДАЛИТЬ ЗАПИСЬ
# ==========================================


# ==========================================
# УДАЛИТЬ ЗАПИСЬ
# ПО НОМЕРУ, USERNAME ИЛИ ЧАСТИ ТЕКСТА
# ==========================================

@dp.message(Command("remove"))
async def remove_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    name = (command.args or "").strip()

    if not name:
        await message.answer(
            "Используй:\n\n"
            "/remove 4 — удалить запись №4\n"
            "/remove @ME — поиск по username\n"
            "/remove amdawd — поиск по тексту"
        )
        return

    # 1. УДАЛЕНИЕ ПО НОМЕРУ
    if name.isdigit():

        number = int(name)

        if 1 <= number <= len(people):

            removed = people.pop(number - 1)
            save_people()

            await message.answer(
                "🗑 <b>Запись удалена!</b>\n\n"
                f"{escape(removed['text'])}",
                parse_mode="HTML"
            )
            return

    # 2. ПОИСК ПО ТЕКСТУ И USERNAME
    target = normalize_name(name)

    # Сначала ищем полное совпадение
    matches = [
        (i, person)
        for i, person in enumerate(people, 1)
        if normalize_name(person["text"]) == target
    ]

    # Если полного совпадения нет — ищем часть текста
    if not matches:

        matches = [
            (i, person)
            for i, person in enumerate(people, 1)
            if target in normalize_name(person["text"])
        ]

    # Ничего не найдено
    if not matches:

        await message.answer(
            f"⚠️ Запись по запросу "
            f"<b>{escape(name)}</b> не найдена.",
            parse_mode="HTML"
        )
        return

    # Несколько совпадений — просим уточнить номер
    if len(matches) > 1:

        result = "🔎 <b>Найдено несколько записей:</b>\n\n"

        for number, person in matches:

            result += (
                f"<b>{number}.</b> "
                f"{escape(person['text'][:150])}\n\n"
            )

        result += (
            "Уточни номер:\n"
            "Например: /remove 4"
        )

        await message.answer(
            result,
            parse_mode="HTML"
        )
        return

    # Удаляем единственное совпадение
    position, person = matches[0]

    removed = people.pop(position - 1)

    save_people()

    await message.answer(
        "🗑 <b>Запись удалена!</b>\n\n"
        f"{escape(removed['text'])}",
        parse_mode="HTML"
    )


# ==========================================
# ОЧИСТИТЬ СПИСОК
# ==========================================

@dp.message(Command("clear"))
async def clear_list(message: Message):

    if not is_admin(message):
        return

    people.clear()

    save_people()

    await message.answer(
        "🗑 Список полностью очищен!"
    )


# ==========================================
# ИЗМЕНИТЬ ЗАГОЛОВОК
# ==========================================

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
            "⚠️ Максимум 100 символов."
        )

        return

    old_title = list_title

    list_title = new_title

    save_title()

    await message.answer(
        "✅ Заголовок изменён!\n\n"
        f"Было: {escape(old_title)}\n"
        f"Стало: <b>{escape(list_title)}</b>",
        parse_mode="HTML"
    )


# ==========================================
# ПОСМОТРЕТЬ ЗАГОЛОВОК
# ==========================================

@dp.message(Command("gettitle"))
async def get_title(message: Message):

    if not is_admin(message):
        return

    await message.answer(
        "📋 Текущий заголовок:\n"
        f"<b>{escape(list_title)}</b>",
        parse_mode="HTML"
    )


# ==========================================
# ЗАПУСК
# ==========================================

async def main():

    print("Бот запущен!")
    print(f"Администраторов: {len(ADMINS)}")
    print(f"Записей: {len(people)}")
    print(f"Заголовок: {list_title}")
    print(f"Файл данных: {FILE}")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
