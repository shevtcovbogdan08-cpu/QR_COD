import asyncio
import io
import logging
import os

import aiohttp
import qrcode
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import BufferedInputFile

# ============ НАСТРОЙКИ ============
# Токен берётся ТОЛЬКО из переменной окружения (задаётся в панели bothost.ru)
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()

CATBOX_API = "https://catbox.moe/user/api.php"
# ===================================

if not BOT_TOKEN:
    raise SystemExit(
        "❌ BOT_TOKEN не задан.\n"
        "Добавьте переменную окружения BOT_TOKEN в настройках бота на bothost.ru."
    )

dp = Dispatcher()


def make_qr(data: str) -> bytes:
    """Генерирует PNG с QR-кодом для строки."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def upload_to_catbox(file_bytes: bytes, filename: str) -> str:
    """Загружает файл на catbox.moe, возвращает прямую ссылку."""
    async with aiohttp.ClientSession() as session:
        form = aiohttp.FormData()
        form.add_field("reqtype", "fileupload")
        form.add_field("fileToUpload", file_bytes, filename=filename)
        async with session.post(CATBOX_API, data=form) as resp:
            text = (await resp.text()).strip()
            if not text.startswith("http"):
                raise RuntimeError(f"Не удалось загрузить: {text}")
            return text


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        "👋 Привет!\n\n"
        "Отправь мне:\n"
        "📷 <b>фото</b> — загружу на хостинг и сделаю QR со ссылкой на него\n"
        "🔗 <b>ссылку</b> — сделаю QR\n"
        "📝 <b>текст</b> — сделаю QR\n"
    )


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    await message.answer(
        "Просто отправь фото, ссылку или текст — и получишь QR-код.\n"
        "Для фото сначала загружается картинка на хостинг, потом QR ведёт на неё."
    )


@dp.message(F.photo)
async def handle_photo(message: types.Message, bot: Bot):
    wait = await message.answer("⏳ Обрабатываю фото...")
    try:
        # берём самое большое фото
        photo = message.photo[-1]
        file = await bot.get_file(photo.file_id)

        buf = io.BytesIO()
        await bot.download_file(file.file_path, buf)
        raw = buf.getvalue()

        # загружаем и получаем ссылку
        url = await upload_to_catbox(raw, "photo.jpg")

        # генерируем QR
        qr_bytes = make_qr(url)

        await message.answer_photo(
            BufferedInputFile(qr_bytes, filename="qr.png"),
            caption=f"✅ Готово!\nQR ведёт на: {url}",
        )
    except Exception as e:
        logging.exception("photo error")
        await message.answer(f"❌ Ошибка: {e}")
    finally:
        try:
            await wait.delete()
        except Exception:
            pass


@dp.message(F.text)
async def handle_text(message: types.Message):
    text = message.text.strip()
    if not text:
        return
    if len(text) > 2000:
        await message.answer("⚠️ Слишком длинный текст (макс ~2000 символов).")
        return

    try:
        qr_bytes = make_qr(text)
        await message.answer_photo(
            BufferedInputFile(qr_bytes, filename="qr.png"),
            caption="✅ QR готов!",
        )
    except Exception as e:
        logging.exception("text error")
        await message.answer(f"❌ Не получилось: {e}")


@dp.message()
async def fallback(message: types.Message):
    await message.answer(
        "🤔 Не понял. Отправь фото, ссылку или текст, и я сделаю QR."
    )


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    print("Бот запущен на bothost.ru. Ожидаю сообщения...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())