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
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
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


async def upload_photo(file_bytes: bytes, filename: str) -> str:
    """Пробует загрузить файл на несколько хостингов по очереди."""
    # Список хостингов: (URL, ключ поля, имя хостинга)
    # 1. 0x0.st (работает без регистрации)
    # 2. tmpfiles.org (работает без регистрации)
    # 3. file.io (работает без регистрации)
    hosts = [
        ("https://0x0.st", "file", "0x0.st"),
        ("https://tmpfiles.org/api/v1/upload", "file", "tmpfiles.org"),
        ("https://file.io", "file", "file.io"),
    ]

    last_error = None
    async with aiohttp.ClientSession() as session:
        for url, field_name, host_name in hosts:
            try:
                logging.info(f"Пробую загрузить на {host_name}...")
                form = aiohttp.FormData()
                form.add_field(field_name, file_bytes, filename=filename)

                headers = {"User-Agent": "Mozilla/5.0"}
                async with session.post(url, data=form, headers=headers, timeout=20) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"{host_name} вернул статус {resp.status}")

                    text = (await resp.text()).strip()

                    # 0x0.st и tmpfiles.org возвращают просто ссылку
                    if text.startswith("http"):
                        logging.info(f"Успешно загружено на {host_name}: {text}")
                        return text

                    # file.io возвращает JSON
                    if host_name == "file.io" and '"link"' in text:
                        try:
                            import json
                            data = json.loads(text)
                            link = data.get("link")
                            if link:
                                logging.info(f"Успешно загружено на {host_name}: {link}")
                                return link
                        except json.JSONDecodeError:
                            pass

                    raise RuntimeError(f"{host_name} вернул неожиданный ответ: {text[:100]}")

            except Exception as e:
                logging.warning(f"Не удалось загрузить на {host_name}: {e}")
                last_error = e
                continue

    # Если все хостинги упали
    raise RuntimeError(f"Все хостинги недоступны. Последняя ошибка: {last_error}")


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        "👋 Привет! Я делаю QR-коды.\n\n"
        "📷 Фото → QR со ссылкой\n"
        "🔗 Ссылка → QR\n"
        "📝 Текст → QR\n\n"
        "Просто отправь что-нибудь!"
    )


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    await message.answer(
        "Отправь мне фото, ссылку или текст — получишь QR-код.\n\n"
        "📷 Фото загружается на хостинг, QR ведёт на картинку.\n"
        "🔗 Ссылка кодируется напрямую.\n"
        "📝 Текст кодируется как есть."
    )


@dp.message(F.photo)
async def handle_photo(message: types.Message, bot: Bot):
    wait = await message.answer("⏳ Обрабатываю фото...")
    try:
        photo = message.photo[-1]
        file = await bot.get_file(photo.file_id)

        buf = io.BytesIO()
        await bot.download_file(file.file_path, buf)
        raw = buf.getvalue()

        # Пробуем загрузить на несколько хостингов
        url = await upload_photo(raw, "photo.jpg")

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
    print("Бот запущен. Ожидаю сообщения...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
