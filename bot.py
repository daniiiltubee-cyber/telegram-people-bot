import time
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

# Время последнего использования /list
list_cooldowns = {}

LIST_COOLDOWN = 5 * 60  # 5 минут

ADMINS = {
    admin_id
    for admin_id in [ADMIN_ID_1, ADMIN_ID_2]
    if admin_id != 0
}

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
# ЗАГОЛОВОК СПИСКА
# =========================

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


# =========================
# НОРМАЛИЗАЦИЯ ЗАПИСЕЙ
# =========================

def normalize_name(name):
    return " ".join(name.strip().split()).casefold()


# =========================
# ЗАГРУЗКА СПИСКА
# =========================

def load_people():
    if not os.path.exists(FILE):
        return []

    with open(FILE, "r", encoding="utf-8") as f:
        loaded = json.load(f)

    unique_people = []
    seen = set()

    for item in loaded:

        # Поддержка старого формата people.json
        if isinstance(item, str):
            person = {
                "score": 0,
                "text": item
            }

        elif isinstance(item, dict):
            person = {
                "score": int(item.get("score", 0)),
                "text": str(item.get("text", "")).strip()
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


# =========================
# СОРТИРОВКА И СОХРАНЕНИЕ
# =========================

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


# Сортировка и сохранение при запуске
sort_people()
save_people()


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
                f"⏳ Следующий просмотр списка будет доступен "
                f"через {minutes} мин. {seconds} сек."
            )
            return

        list_cooldowns[user_id] = now

    # Показываем список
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
            f"{escape(person['text'])}\n"
        )

    await message.answer(result, parse_mode="HTML")


# =========================
# ДОБАВИТЬ / ОБНОВИТЬ ЗАПИСЬ
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("add"))
async def add_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    args = (command.args or "").strip()

    if not args:
        await message.answer(
            "Используй:\n"
            "/add 220 Содержимое записи"
        )
        return

    parts = args.split(maxsplit=1)

    if len(parts) != 2:
        await message.answer(
            "⚠️ Укажи число рейтинга и содержимое.\n\n"
            "Пример:\n"
            "/add 220 @username Описание"
        )
        return

    try:
        score = int(parts[0])
    except ValueError:
        await message.answer(
            "⚠️ Первым должно идти целое число!\n\n"
            "Пример: /add 220 @username Описание"
        )
        return

    if score < 0:
        await message.answer(
            "⚠️ Число рейтинга не может быть отрицательным."
        )
        return

    name = parts[1].strip()

    if not name:
        await message.answer(
            "⚠️ Содержимое записи не может быть пустым."
        )
        return

    # Проверяем, существует ли такая запись
    new_key = normalize_name(name)

    for person in people:

        if normalize_name(person["text"]) == new_key:

            old_score = person["score"]

            # Обновляем рейтинг существующей записи
            person["score"] = score

            sort_people()
            save_people()

            await message.answer(
                f"🔄 <b>Рейтинг обновлён!</b>\n\n"
                f"Было: {old_score}\n"
                f"Стало: {score}\n\n"
                f"📋 {escape(name)}",
                parse_mode="HTML"
            )
            return

    # Добавляем новую запись
    people.append({
        "score": score,
        "text": name
    })

    sort_people()
    save_people()

    position = next(
        i for i, p in enumerate(people, 1)
        if normalize_name(p["text"]) == new_key
    )

    await message.answer(
        f"✅ <b>Запись добавлена!</b>\n\n"
        f"Рейтинг: {score}\n"
        f"Место в списке: {position}\n"
        f"📋 {escape(name)}",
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
        await message.answer(
            "Используй: /remove Содержимое записи"
        )
        return

    target = normalize_name(name)

    for person in people:

        if normalize_name(person["text"]) == target:

            removed = person["text"]
            people.remove(person)

            save_people()

            await message.answer(
                f"🗑 <b>{escape(removed)}</b> удалён из списка!",
                parse_mode="HTML"
            )
            return

    await message.answer("⚠️ Такой записи нет в списке.")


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

    await message.answer("🗑 Список полностью очищен!")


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
            "⚠️ Максимальная длина заголовка — 100 символов."
        )
        return

    old_title = list_title
    list_title = new_title

    save_title()

    await message.answer(
        f"✅ Заголовок изменён!\n\n"
        f"Было: {escape(old_title)}\n"
        f"Стало: <b>{escape(list_title)}</b>",
        parse_mode="HTML"
    )


# =========================
# ПОКАЗАТЬ ЗАГОЛОВОК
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
    print(f"Записей в списке: {len(people)}")
    print(f"Заголовок: {list_title}")
    print(f"Файл данных: {FILE}")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
import asyncio
import json
import os
import time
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

ADMINS = {
    admin_id for admin_id in [ADMIN_ID_1, ADMIN_ID_2]
    if admin_id != 0
}

DATA_DIR = os.getenv("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)

FILE = os.path.join(DATA_DIR, "people.json")
TITLE_FILE = os.path.join(DATA_DIR, "title.txt")

DEFAULT_TITLE = "Список людей"

LIST_COOLDOWN = 5 * 60
list_cooldowns = {}

# Ожидающие добавления записей
pending_add = {}

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Railway Variables!")

bot = Bot(token=TOKEN)
dp = Dispatcher()


# =========================
# ЗАГОЛОВОК
# =========================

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


# =========================
# НОРМАЛИЗАЦИЯ
# =========================

def normalize_name(name):
    return " ".join(name.strip().split()).casefold()


# =========================
# ЗАГРУЗКА СПИСКА
# =========================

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
            person = {
                "score": 0,
                "text": item,
                "html": escape(item)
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


# =========================
# СОХРАНЕНИЕ И СОРТИРОВКА
# =========================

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


# =========================
# ПРОВЕРКА АДМИНА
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


# =========================
# НАЧАТЬ ДОБАВЛЕНИЕ
# ТОЛЬКО АДМИНЫ
# =========================

@dp.message(Command("add"))
async def add_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    args = (command.args or "").strip()

    if not args:
        await message.answer(
            "Используй: /add 220\n\n"
            "После этого отправь готовый текст "
            "со встроенными ссылками."
        )
        return

    try:
        score = int(args)
    except ValueError:
        await message.answer(
            "⚠️ Укажи только целое число рейтинга.\n"
            "Например: /add 220"
        )
        return

    if score < 0:
        await message.answer(
            "⚠️ Рейтинг не может быть отрицательным."
        )
        return

    if not message.from_user:
        return

    pending_add[message.from_user.id] = score

    await message.answer(
        f"✍️ Отправь следующим сообщением запись "
        f"с рейтингом <b>{score}</b>.\n\n"
        "Я сохраню текст и все встроенные ссылки.\n\n"
        "Для отмены отправь /cancel.",
        parse_mode="HTML"
    )


# =========================
# ОТМЕНИТЬ ДОБАВЛЕНИЕ
# =========================

@dp.message(Command("cancel"))
async def cancel_add(message: Message):

    if not is_admin(message):
        return

    if not message.from_user:
        return

    if message.from_user.id in pending_add:
        del pending_add[message.from_user.id]

        await message.answer("❌ Добавление отменено.")
    else:
        await message.answer("Нет ожидающего добавления.")


# =========================
# ПОЛУЧИТЬ ГОТОВЫЙ ТЕКСТ
# СОХРАНИТЬ ВСТРОЕННЫЕ ССЫЛКИ
# =========================

@dp.message()
async def receive_person(message: Message):

    if not is_admin(message):
        return

    if not message.from_user:
        return

    user_id = message.from_user.id

    if user_id not in pending_add:
        return

    # Получаем текст или подпись к изображению
    plain_text = message.text or message.caption

    if not plain_text:
        await message.answer(
            "⚠️ Пришли текстовое сообщение "
            "или изображение с подписью."
        )
        return

    score = pending_add[user_id]

    # aiogram преобразует Telegram entities
    # в HTML, сохраняя встроенные ссылки
    html_text = message.html_text or message.html_caption

    if not html_text:
        html_text = escape(plain_text)

    new_key = normalize_name(plain_text)

    # Проверяем дубликаты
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
                f"Рейтинг: {old_score} → {score}\n"
                "Текст и ссылки сохранены.",
                parse_mode="HTML"
            )
            return

    # Добавляем новую запись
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
        f"Место в списке: {position}\n"
        "Текст и встроенные ссылки сохранены.",
        parse_mode="HTML"
    )


# =========================
# УДАЛИТЬ ЗАПИСЬ
# =========================

@dp.message(Command("remove"))
async def remove_person(message: Message, command: CommandObject):

    if not is_admin(message):
        return

    name = (command.args or "").strip()

    if not name:
        await message.answer(
            "Используй: /remove Текст записи"
        )
        return

    target = normalize_name(name)

    for person in people:

        if normalize_name(person["text"]) == target:

            removed = person["text"]
            people.remove(person)
            save_people()

            await message.answer(
                f"🗑 <b>{escape(removed)}</b> удалён!",
                parse_mode="HTML"
            )
            return

    await message.answer(
        "⚠️ Такой записи нет в списке."
    )


# =========================
# ОЧИСТИТЬ СПИСОК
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
            "⚠️ Максимум 100 символов."
        )
        return

    list_title = new_title
    save_title()

    await message.answer(
        f"✅ Заголовок изменён!\n"
        f"<b>{escape(list_title)}</b>",
        parse_mode="HTML"
    )


# =========================
# ПОСМОТРЕТЬ ЗАГОЛОВОК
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
# ЗАПУСК
# =========================

async def main():

    print("Бот запущен!")
    print(f"Администраторов: {len(ADMINS)}")
    print(f"Записей: {len(people)}")
    print(f"Заголовок: {list_title}")
    print(f"Файл: {FILE}")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
