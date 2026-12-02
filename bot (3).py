import asyncio
import sqlite3

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
    ReactionTypeEmoji,
)

# ====== НАСТРОЙКИ ======
TOKEN = "9245936682:AAGu4NjolHVv726UlZWhWmGz8olgRLn2cZM"   # токен от @BotFather, в кавычках

ADMINS = [i for i in (
    8541647692,   # вы
    8337274175,            # второй админ: замените 0 на его ID (число, без кавычек)
) if i]

# Ссылки, которые добавляются внизу каждого поста
FOOTER = (
    '<a href="https://t.me/chernosliva_bot">Сделать пост 🚀</a>\n'
    '<a href="https://t.me/+XwXhKvmHDXhhMGIy">Ссылка на канал🔥</a>'
)
# =======================

bot = Bot(TOKEN)
dp = Dispatcher()

db = sqlite3.connect("bot.db")
db.execute(
    "CREATE TABLE IF NOT EXISTS inbox ("
    "admin_id INTEGER, msg_id INTEGER, user_id INTEGER, "
    "PRIMARY KEY (admin_id, msg_id))"
)
db.commit()


def save(admin_id: int, msg_id: int, user_id: int):
    db.execute("INSERT OR REPLACE INTO inbox VALUES (?, ?, ?)", (admin_id, msg_id, user_id))
    db.commit()


def find_user(admin_id: int, msg_id: int):
    row = db.execute(
        "SELECT user_id FROM inbox WHERE admin_id = ? AND msg_id = ?", (admin_id, msg_id)
    ).fetchone()
    return row[0] if row else None


def origin_text(m: Message) -> str:
    fo = m.forward_origin
    if not fo:
        return ""
    name = None
    if fo.type == "channel":
        name = fo.chat.title
    elif fo.type == "user":
        name = fo.sender_user.full_name
    elif fo.type == "hidden_user":
        name = fo.sender_user_name
    elif fo.type == "chat":
        name = fo.sender_chat.title
    return f"\n📨 Переслано из: {name}" if name else ""


def profile_card(m: Message) -> str:
    u = m.from_user
    lines = [
        f"👤 {u.full_name}",
        f"🔗 @{u.username}" if u.username else "🔗 username: нет",
        f"🆔 {u.id}",
    ]
    if u.language_code:
        lines.append(f"🌐 {u.language_code}")
    if u.is_premium:
        lines.append("⭐ Premium")
    return "\n".join(lines) + origin_text(m)


async def send_post_with_footer(admin: int, m: Message) -> Message:
    """Копия поста со ссылками внизу. Если тип сообщения не поддерживает
    подпись (голосовое, стикер, альбом и т.п.) — отправляется обычная копия."""
    if m.media_group_id is None:
        body = m.html_text or ""
        text = f"{body}\n\n{FOOTER}" if body else FOOTER
        try:
            if m.text:
                return await bot.send_message(
                    admin, text, parse_mode="HTML",
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
            if m.photo:
                return await bot.send_photo(admin, m.photo[-1].file_id, caption=text, parse_mode="HTML")
            if m.video:
                return await bot.send_video(admin, m.video.file_id, caption=text, parse_mode="HTML")
            if m.animation:
                return await bot.send_animation(admin, m.animation.file_id, caption=text, parse_mode="HTML")
            if m.document:
                return await bot.send_document(admin, m.document.file_id, caption=text, parse_mode="HTML")
            if m.audio:
                return await bot.send_audio(admin, m.audio.file_id, caption=text, parse_mode="HTML")
        except TelegramBadRequest:
            pass  # например, слишком длинная подпись — шлём без ссылок
    return await bot.copy_message(admin, m.chat.id, m.message_id)


@dp.message(CommandStart(), F.from_user.id.in_(ADMINS))
async def start_admin(m: Message):
    await m.answer(
        "Готово. Сообщения пользователей будут приходить сюда.\n"
        "Чтобы ответить — сделайте Reply на нужное сообщение."
    )


@dp.message(CommandStart())
async def start_user(m: Message):
    await m.answer("Привет! Напишите сообщение или перешлите пост — я передам его.")


# --- пользователь -> все админы ---
@dp.message(F.chat.type == "private", ~F.from_user.id.in_(ADMINS))
async def from_user(m: Message):
    u = m.from_user
    url = f"https://t.me/{u.username}" if u.username else f"tg://user?id={u.id}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Открыть профиль", url=url)]]
    )
    card = profile_card(m)

    try:
        photos = await bot.get_user_profile_photos(u.id, limit=1)
        photo_id = photos.photos[0][-1].file_id if photos.total_count else None
    except TelegramBadRequest:
        photo_id = None

    for admin in ADMINS:
        try:
            header = None
            if photo_id:
                try:
                    header = await bot.send_photo(admin, photo_id, caption=card, reply_markup=kb)
                except TelegramBadRequest:
                    header = None
            if header is None:
                header = await bot.send_message(admin, card, reply_markup=kb)
            save(admin, header.message_id, u.id)

            post = await send_post_with_footer(admin, m)
            save(admin, post.message_id, u.id)
        except (TelegramForbiddenError, TelegramBadRequest):
            # админ ещё не нажал /start у бота
            continue


# --- ответ админа (Reply) -> пользователю + копия другим админам ---
@dp.message(F.from_user.id.in_(ADMINS), F.reply_to_message)
async def from_admin(m: Message):
    user_id = find_user(m.chat.id, m.reply_to_message.message_id)
    if not user_id:
        await m.reply("Не нашёл, кому это адресовано. Ответьте на сообщение пользователя.")
        return
    try:
        await bot.copy_message(user_id, m.chat.id, m.message_id)
    except TelegramForbiddenError:
        await m.reply("Пользователь заблокировал бота.")
        return
    except TelegramBadRequest as e:
        await m.reply(f"Не удалось отправить: {e}")
        return

    try:
        await m.react([ReactionTypeEmoji(emoji="👍")])
    except TelegramBadRequest:
        pass

    for admin in ADMINS:
        if admin == m.chat.id:
            continue
        try:
            await bot.send_message(
                admin, f"↩️ {m.from_user.full_name} ответил(а) пользователю {user_id}:"
            )
            await bot.copy_message(admin, m.chat.id, m.message_id)
        except (TelegramForbiddenError, TelegramBadRequest):
            continue


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
