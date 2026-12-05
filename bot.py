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
