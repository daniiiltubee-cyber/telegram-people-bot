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


def get_admin_id(variable):
    value = os.getenv(variable, "").strip()

    if not value:
        return 0

    try:
        return int(value)
    except ValueError:
        raise RuntimeError(
            f"Переменная {variable} должна содержать Telegram ID!"
        )


ADMIN_ID_1 = get_admin_id("ADMIN_ID_1")
ADMIN_ID_2 = get_admin_id("ADMIN_ID_2")

ADMINS = {
    admin_id
    for admin_id in (ADMIN_ID_1, ADMIN_ID_2)
    if admin_id != 0
}

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Railway Variables!")

if not ADMINS:
    raise RuntimeError("Не заданы ADMIN_ID_1 и ADMIN_ID_2!")

# Оба файла находятся в одном Railway Volume.
# DATA_DIR должен указывать на /data.
DATA_DIR = os.getenv("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)

FILES = {
    "main": os.path.join(DATA_DIR, "people.json"),
    "peak": os.path.join(DATA_DIR, "people_peak.json"),
}

LIST_COOLDOWN = 12 * 60 * 60  # 2 часа

# Общий cooldown для всех не-администраторов.
# У основного списка и Peak отдельные таймеры.
list_cooldowns = {
    "main": 0,
    "peak": 0,
}

# Последнее отправленное сообщение со списком в каждом чате.
# Сохраняем ссылку и название списка, чтобы дать ссылку в предупреждении.
last_list_links = {}

# Для каждого администратора хранится ожидающее добавление.
pending_add = {}

bot = Bot(token=TOKEN)
dp = Dispatcher()


# ==========================================
# НАЗВАНИЯ И СПИСКИ
# ==========================================

LIST_NAMES = {
    "main": "основной список",
    "peak": "Peak",
}


def normalize_name(name):
    return " ".join(str(name).strip().split()).casefold()


def normalize_year(year):
    year = str(year).strip()

    if not year.isdigit() or len(year) != 4:
        return None

    year_number = int(year)

    if year_number < 2000 or year_number > 2100:
        return None

    return str(year_number)


def get_people(list_key):
    """Возвращает данные нужного списка."""
    return people[list_key]


# ==========================================
# ПОДГОТОВКА ЗАПИСИ
# ==========================================

def prepare_person(item):
    if isinstance(item, str):
        text = item.strip()

        if not text:
            return None

        return {
            "score": 0,
            "text": text,
            "html": escape(text),
        }

    if not isinstance(item, dict):
        return None

    text = str(item.get("text", "")).strip()

    if not text:
        return None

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

    try:
        score = int(item.get("score", 0))
    except (ValueError, TypeError):
        score = 0

    return {
        "score": score,
        "text": text,
        "html": html_text,
    }


# ==========================================
# ЗАГРУЗКА И СОХРАНЕНИЕ ДВУХ БАЗ
# ==========================================

def load_one_list(file_path, migrate_old_format=False):
    if not os.path.exists(file_path):
        return {}

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            loaded = json.load(f)

        # Старый people.json был обычным списком.
        # Переносим все старые записи в 2026 год.
        if isinstance(loaded, list):
            if not migrate_old_format:
                raise ValueError(
                    f"Неверный формат базы данных: {file_path}"
                )

            print(
                "Обнаружен старый формат основного списка. "
                "Переносим записи в 2026 год."
            )

            result = {"2026": []}

            for item in loaded:
                person = prepare_person(item)
                if person:
                    result["2026"].append(person)

            return result

        if not isinstance(loaded, dict):
            raise ValueError(
                f"Неверный формат базы данных: {file_path}"
            )

        result = {}

        for year, records in loaded.items():
            year = normalize_year(year)

            if not year or not isinstance(records, list):
                continue

            result[year] = []
            seen = set()

            for item in records:
                person = prepare_person(item)

                if not person:
                    continue

                key = normalize_name(person["text"])

                if not key or key in seen:
                    continue

                result[year].append(person)
                seen.add(key)

        return result

    except Exception as e:
        print(f"Ошибка загрузки базы {file_path}: {e}")
        raise


def save_one_list(list_key):
    file_path = FILES[list_key]
    temp_file = file_path + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(
            people[list_key],
            f,
            ensure_ascii=False,
            indent=4,
        )

    os.replace(temp_file, file_path)


people = {
    "main": load_one_list(FILES["main"], migrate_old_format=True),
    "peak": load_one_list(FILES["peak"]),
}


def sort_one_list(list_key):
    for year in people[list_key]:
        people[list_key][year].sort(
            key=lambda person: person["score"],
            reverse=True,
        )


def sort_all_lists():
    for list_key in people:
        sort_one_list(list_key)


sort_all_lists()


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
# ПОЛУЧЕНИЕ ТЕКСТА И HTML
# ==========================================

def get_formatted_message(message: Message):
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


async def delete_message_after_60_seconds(message: Message):
    """Удаляет сообщение-предупреждение через 60 секунд."""
    await asyncio.sleep(60)
    try:
        await message.delete()
    except Exception as error:
        # Если бот не может удалить сообщение или оно уже удалено — продолжаем работу.
        print(f"Не удалось удалить временное сообщение: {error}")


def get_message_link(message: Message):
    """Возвращает ссылку на сообщение в публичной группе или супергруппе."""
    chat = message.chat

    # Публичная группа/супергруппа с username.
    if chat.username:
        return f"https://t.me/{chat.username}/{message.message_id}"

    # Приватная супергруппа: ссылка формата t.me/c/ID/номер_сообщения.
    chat_id = str(chat.id)
    if chat.type == "supergroup" and chat_id.startswith("-100"):
        internal_chat_id = chat_id[4:]
        return f"https://t.me/c/{internal_chat_id}/{message.message_id}"

    # У обычных (не преобразованных в супергруппу) групп
    # Telegram не предоставляет стандартную ссылку на отдельное сообщение.
    return None


async def send_cooldown_notice(message: Message, list_key: str, remaining: float):
    """Отправляет предупреждение со ссылкой на последний вызванный список."""
    total_seconds = max(0, int(remaining))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        wait_text = f"{hours} ч. {minutes} мин."
    elif minutes:
        wait_text = f"{minutes} мин. {seconds} сек."
    else:
        wait_text = f"{seconds} сек."

    last_list = last_list_links.get(message.chat.id)

    if last_list:
        last_title = last_list["title"]
        last_url = last_list["url"]
        link_line = (
            f'Последний вызванный список: '
            f'<a href="{escape(last_url, quote=True)}">{escape(last_title)}</a>.'
        )
    else:
        link_line = "Ссылка на предыдущий список пока недоступна."

    notice = await message.answer(
        "⏳ <b>Список временно недоступен для пользователей.</b>\n"
        f"Повторить попытку можно через <b>{wait_text}</b>.\n\n"
        f"{link_line}",
        parse_mode="HTML",
        disable_web_page_preview=True,
    )

    # Удаляем только предупреждение, исходный запрос и сам список не трогаем.
    asyncio.create_task(delete_message_after_60_seconds(notice))


def remember_list_message(message: Message, list_key: str):
    """Запоминает ссылку на последнее сообщение со списком в этом чате."""
    link = get_message_link(message)
    if link:
        last_list_links[message.chat.id] = {
            "url": link,
            "title": LIST_NAMES[list_key],
        }


# ==========================================
# ПОКАЗАТЬ СПИСОК
# /list [год]
# /list_peak [год]
# ==========================================

async def show_list_for(message: Message, command: CommandObject, list_key):
    # Удаляем команду /list или /list_peak из общего чата через 60 секунд.
    # Если у бота нет прав на удаление, обработчик продолжит работу.
    asyncio.create_task(delete_message_after_60_seconds(message))

    user_id = message.from_user.id if message.from_user else None

    if user_id not in ADMINS:
        if user_id is None:
            return

        now = time.time()
        last_used = list_cooldowns[list_key]
        remaining = LIST_COOLDOWN - (now - last_used)

        if remaining > 0:
            await send_cooldown_notice(message, list_key, remaining)
            return

        # Запускаем общий двухчасовой откат для всех не-администраторов.
        # Администраторы таймер не запускают и не ограничиваются им.
        list_cooldowns[list_key] = now

    selected_people = get_people(list_key)
    args = (command.args or "").strip()

    # Просмотр конкретного года
    if args:
        year = normalize_year(args)

        if not year:
            command_name = "list" if list_key == "main" else "list_peak"
            await message.answer(
                "Используй:\n\n"
                f"/{command_name} — все годы\n"
                f"/{command_name} 2026 — конкретный год"
            )
            return

        records = selected_people.get(year, [])

        if not records:
            sent = await message.answer(
                f"📅 <b>{year} год</b>\n\n"
                "В этом году пока нет записей.",
                parse_mode="HTML",
            )
            remember_list_message(sent, list_key)
            return

        result = f"📅 <b>{year} год</b>\n\n"

        for i, person in enumerate(records, 1):
            result += f"{i}. {person['html']}\n\n"

    else:
        # Показываем только годы, в которых есть записи
        non_empty_years = {
            year: records
            for year, records in selected_people.items()
            if records
        }

        if not non_empty_years:
            sent = await message.answer("Список пока пуст.")
            remember_list_message(sent, list_key)
            return

        result = ""

        for year in sorted(
            non_empty_years.keys(),
            key=int,
            reverse=True,
        ):
            records = non_empty_years[year]
            result += f"📅 <b>{year} год</b>\n\n"

            for i, person in enumerate(records, 1):
                result += f"{i}. {person['html']}\n\n"

    # Разбиваем длинные сообщения
    chunks = []
    current = ""

    for line in result.splitlines(keepends=True):
        if len(current) + len(line) > 3800 and current:
            chunks.append(current)
            current = ""

        current += line

    if current:
        chunks.append(current)

    for index, chunk in enumerate(chunks):
        sent = await message.answer(
            chunk,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )

        # Ссылка ведёт на первое сообщение списка — начало списка.
        if index == 0:
            remember_list_message(sent, list_key)


@dp.message(Command("list"))
async def show_main_list(message: Message, command: CommandObject):
    await show_list_for(message, command, "main")


@dp.message(Command("list_peak"))
async def show_peak_list(message: Message, command: CommandObject):
    await show_list_for(message, command, "peak")


# ==========================================
# ДОБАВИТЬ ЗАПИСЬ
# /add 2026 220
# /add_peak 2026 220
# ==========================================

async def start_add_for(message: Message, command: CommandObject, list_key):
    if not is_admin(message):
        return

    args = (command.args or "").split()

    command_name = "add" if list_key == "main" else "add_peak"

    if len(args) != 2:
        await message.answer(
            "Используй:\n\n"
            f"/{command_name} 2026 220\n"
            f"/{command_name} 2025 150\n"
            f"/{command_name} 2027 300\n\n"
            "Первое число — год.\n"
            "Второе число — рейтинг."
        )
        return

    year = normalize_year(args[0])

    if not year:
        await message.answer(
            f"⚠️ Неверный год. Пример: /{command_name} 2026 220"
        )
        return

    try:
        score = int(args[1])
    except ValueError:
        await message.answer("⚠️ Рейтинг должен быть целым числом.")
        return

    if score < 0:
        await message.answer("⚠️ Рейтинг не может быть отрицательным.")
        return

    user_id = message.from_user.id

    pending_add[user_id] = {
        "list_key": list_key,
        "year": year,
        "score": score,
    }

    await message.answer(
        f"✍️ Отправь следующим сообщением запись.\n\n"
        f"Список: <b>{LIST_NAMES[list_key]}</b>\n"
        f"📅 Год: <b>{year}</b>\n"
        f"Рейтинг: <b>{score}</b>\n\n"
        "Я сохраню текст, форматирование и встроенные ссылки.\n\n"
        "Для отмены отправь /cancel.",
        parse_mode="HTML",
    )


@dp.message(Command("add"))
async def add_main_person(message: Message, command: CommandObject):
    await start_add_for(message, command, "main")


@dp.message(Command("add_peak"))
async def add_peak_person(message: Message, command: CommandObject):
    await start_add_for(message, command, "peak")


# ==========================================
# ОТМЕНИТЬ ДОБАВЛЕНИЕ
# /cancel
# ==========================================

@dp.message(Command("cancel"))
async def cancel_add(message: Message):
    if not is_admin(message):
        return

    user_id = message.from_user.id

    if user_id in pending_add:
        list_key = pending_add[user_id]["list_key"]
        del pending_add[user_id]
        await message.answer(
            f"❌ Добавление в список «{LIST_NAMES[list_key]}» отменено."
        )
    else:
        await message.answer("Нет ожидающего добавления.")


# ==========================================
# ПРОВЕРИТЬ ID И ПРАВА
# /myid
# ==========================================

@dp.message(Command("myid"))
async def show_my_id(message: Message):
    user_id = message.from_user.id if message.from_user else 0

    await message.answer(
        f"Твой Telegram ID: {user_id}\n"
        f"ID администраторов: {ADMINS}\n"
        f"Ты администратор: {is_admin(message)}"
    )


# ==========================================
# УДАЛИТЬ ЗАПИСЬ
# /remove 2026 3
# /remove_peak 2026 3
# ==========================================

async def remove_person_from(message: Message, command: CommandObject, list_key):
    if not is_admin(message):
        return

    args = (command.args or "").split()
    command_name = "remove" if list_key == "main" else "remove_peak"

    if len(args) != 2:
        await message.answer(
            "Используй:\n\n"
            f"/{command_name} 2026 3 — удалить запись №3 за 2026 год\n"
            f"/{command_name} 2025 1 — удалить запись №1 за 2025 год"
        )
        return

    year = normalize_year(args[0])

    if not year:
        await message.answer("⚠️ Неверный год.")
        return

    try:
        number = int(args[1])
    except ValueError:
        await message.answer("⚠️ Укажи номер записи.")
        return

    selected_people = get_people(list_key)
    records = selected_people.get(year, [])

    if not 1 <= number <= len(records):
        await message.answer(
            f"⚠️ Записи №{number} за {year} год в этом списке нет."
        )
        return

    removed = records.pop(number - 1)
    save_one_list(list_key)

    await message.answer(
        "🗑 <b>Запись удалена!</b>\n\n"
        f"Список: {LIST_NAMES[list_key]}\n"
        f"Год: {year}\n"
        f"{escape(removed['text'])}",
        parse_mode="HTML",
    )


@dp.message(Command("remove"))
async def remove_main_person(message: Message, command: CommandObject):
    await remove_person_from(message, command, "main")


@dp.message(Command("remove_peak"))
async def remove_peak_person(message: Message, command: CommandObject):
    await remove_person_from(message, command, "peak")


# ==========================================
# ОЧИСТИТЬ СПИСОК
# /clear [год]
# /clear_peak [год]
# ==========================================

async def clear_list_for(message: Message, command: CommandObject, list_key):
    if not is_admin(message):
        return

    selected_people = get_people(list_key)
    args = (command.args or "").strip()
    command_name = "clear" if list_key == "main" else "clear_peak"

    if args:
        year = normalize_year(args)

        if not year:
            await message.answer(f"Используй /{command_name} 2026")
            return

        if year not in selected_people:
            await message.answer(f"За {year} год записей в этом списке нет.")
            return

        selected_people[year] = []
        save_one_list(list_key)

        await message.answer(
            f"🗑 Все записи за {year} год в списке "
            f"«{LIST_NAMES[list_key]}» удалены!"
        )
    else:
        selected_people.clear()
        save_one_list(list_key)

        await message.answer(
            f"🗑 Список «{LIST_NAMES[list_key]}» полностью очищен!"
        )


@dp.message(Command("clear"))
async def clear_main_list(message: Message, command: CommandObject):
    await clear_list_for(message, command, "main")


@dp.message(Command("clear_peak"))
async def clear_peak_list(message: Message, command: CommandObject):
    await clear_list_for(message, command, "peak")


# ==========================================
# ДОБАВИТЬ ПУСТОЙ ГОД
# /addyear 2027
# /addyear_peak 2027
# ==========================================

async def add_year_to(message: Message, command: CommandObject, list_key):
    if not is_admin(message):
        return

    year = normalize_year(command.args or "")
    command_name = "addyear" if list_key == "main" else "addyear_peak"

    if not year:
        await message.answer(f"Используй: /{command_name} 2027")
        return

    selected_people = get_people(list_key)

    if year in selected_people:
        await message.answer(f"Год {year} в этом списке уже существует.")
        return

    selected_people[year] = []
    save_one_list(list_key)

    await message.answer(
        f"✅ Год {year} добавлен в список «{LIST_NAMES[list_key]}»!"
    )


@dp.message(Command("addyear"))
async def add_main_year(message: Message, command: CommandObject):
    await add_year_to(message, command, "main")


@dp.message(Command("addyear_peak"))
async def add_peak_year(message: Message, command: CommandObject):
    await add_year_to(message, command, "peak")


# ==========================================
# ОБРАБОТЧИК ПОЛУЧЕНИЯ ЗАПИСИ
# ДОЛЖЕН БЫТЬ ПОСЛЕДНИМ!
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

    if message.text and message.text.startswith("/"):
        return

    plain_text, html_text = get_formatted_message(message)

    if not plain_text:
        await message.answer(
            "⚠️ Пришли текстовое сообщение или изображение с подписью."
        )
        return

    pending = pending_add[user_id]
    list_key = pending["list_key"]
    year = pending["year"]
    score = pending["score"]

    selected_people = get_people(list_key)

    if year not in selected_people:
        selected_people[year] = []

    records = selected_people[year]
    new_key = normalize_name(plain_text)

    # Обновление существующей записи в этом же списке и году.
    for person in records:
        if normalize_name(person["text"]) == new_key:
            old_score = person["score"]

            person["score"] = score
            person["html"] = html_text

            sort_one_list(list_key)
            save_one_list(list_key)
            del pending_add[user_id]

            await message.answer(
                "🔄 <b>Запись обновлена!</b>\n\n"
                f"Список: {LIST_NAMES[list_key]}\n"
                f"Год: {year}\n"
                f"Рейтинг: {old_score} → {score}\n\n"
                "Текст, форматирование и ссылки сохранены.",
                parse_mode="HTML",
            )
            return

    # Добавление новой записи.
    records.append({
        "score": score,
        "text": plain_text,
        "html": html_text,
    })

    sort_one_list(list_key)
    save_one_list(list_key)
    del pending_add[user_id]

    position = next(
        i for i, person in enumerate(selected_people[year], 1)
        if normalize_name(person["text"]) == new_key
    )

    await message.answer(
        "✅ <b>Запись успешно добавлена!</b>\n\n"
        f"Список: {LIST_NAMES[list_key]}\n"
        f"Год: {year}\n"
        f"Рейтинг: {score}\n"
        f"Место в году: {position}\n\n"
        "Текст, форматирование и ссылки сохранены.",
        parse_mode="HTML",
    )


# ==========================================
# ЗАПУСК
# ==========================================

async def main():
    print("Бот запущен!")
    print(f"Администраторов: {len(ADMINS)}")

    for list_key, file_path in FILES.items():
        total = sum(len(records) for records in people[list_key].values())
        years = sorted(people[list_key].keys(), reverse=True)

        print(f"Список: {LIST_NAMES[list_key]}")
        print(f"Записей: {total}")
        print(f"Годы: {years}")
        print(f"Файл данных: {file_path}")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
