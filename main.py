import asyncio
import io
import json
import logging
import os

import aiohttp
import qrcode
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
)

# ============ НАСТРОЙКИ ============
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
PORT = int(os.environ.get("PORT", 8080))
# Публичный URL мини-приложения (bothost обычно даёт его в env, но можно вписать вручную)
WEBAPP_URL = os.environ.get("WEBAPP_URL", "").strip()
# ===================================

if not BOT_TOKEN:
    raise SystemExit("❌ BOT_TOKEN не задан.")

dp = Dispatcher()
bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


# ---------- Генерация QR ----------
def make_qr(data: str) -> bytes:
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


# ---------- Загрузка фото на хостинг ----------
async def upload_photo(file_bytes: bytes, filename: str) -> str:
    hosts = [
        ("https://envs.sh", "file", "envs.sh"),
        ("https://0.vern.cc", "file", "0.vern.cc"),
        ("https://uguu.se/upload", "files[]", "uguu.se"),
        ("https://tmpfiles.org/api/v1/upload", "file", "tmpfiles.org"),
    ]

    last_error = None
    async with aiohttp.ClientSession() as session:
        for url, field_name, host_name in hosts:
            try:
                logging.info(f"Пробую загрузить на {host_name}...")
                form = aiohttp.FormData()
                form.add_field(field_name, file_bytes, filename=filename)

                async with session.post(
                    url, data=form, headers={"User-Agent": "Mozilla/5.0"}, timeout=20
                ) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"статус {resp.status}")

                    text = (await resp.text()).strip()

                    if text.startswith("http"):
                        logging.info(f"✅ Загружено на {host_name}: {text}")
                        return text

                    if host_name == "uguu.se" and text.startswith("{"):
                        try:
                            data = json.loads(text)
                            link = data.get("files", [{}])[0].get("url")
                            if link:
                                return link
                        except (json.JSONDecodeError, IndexError, KeyError):
                            pass

                    if host_name == "tmpfiles.org" and text.startswith("{"):
                        try:
                            data = json.loads(text)
                            link = data.get("data", {}).get("url")
                            if link:
                                return link
                        except (json.JSONDecodeError, KeyError):
                            pass

                    raise RuntimeError(f"неожиданный ответ: {text[:100]}")

            except Exception as e:
                logging.warning(f"❌ {host_name}: {e}")
                last_error = e
                continue

    raise RuntimeError(f"Все хостинги недоступны. Ошибка: {last_error}")


# ================= ВЕБ-СЕРВЕР =================
async def handle_index(request: web.Request) -> web.Response:
    """Отдаёт HTML мини-приложения."""
    return web.FileResponse("./webapp/index.html")


async def handle_generate(request: web.Request) -> web.Response:
    """Принимает текст, возвращает PNG с QR."""
    try:
        data = await request.post()
        qr_text = (data.get("text") or "").strip()

        if not qr_text:
            return web.json_response(
                {"ok": False, "error": "Пустой текст"}, status=400
            )
        if len(qr_text) > 2000:
            return web.json_response(
                {"ok": False, "error": "Слишком длинный текст"}, status=400
            )

        qr_png = make_qr(qr_text)
        return web.Response(
            body=qr_png,
            content_type="image/png",
            headers={"Cache-Control": "no-store"},
        )
    except Exception as e:
        logging.exception("generate error")
        return web.json_response({"ok": False, "error": str(e)}, status=500)


async def handle_generate_photo(request: web.Request) -> web.Response:
    """Принимает фото, загружает на хостинг, возвращает PNG с QR."""
    try:
        reader = await request.multipart()
        photo_bytes = None

        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "photo":
                photo_bytes = await part.read()
                break

        if not photo_bytes:
            return web.json_response(
                {"ok": False, "error": "Фото не получено"}, status=400
            )

        url = await upload_photo(photo_bytes, "photo.jpg")
        qr_png = make_qr(url)
        return web.Response(
            body=qr_png,
            content_type="image/png",
            headers={
                "Cache-Control": "no-store",
                "X-Photo-Url": url,
            },
        )
    except Exception as e:
        logging.exception("photo error")
        return web.json_response({"ok": False, "error": str(e)}, status=500)


async def start_webapp():
    app = web.Application(client_max_size=20 * 1024 * 1024)  # 20 МБ
    app.router.add_get("/", handle_index)
    app.router.add_post("/generate", handle_generate)
    app.router.add_post("/generate_photo", handle_generate_photo)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logging.info(f"🌐 Веб-сервер запущен на порту {PORT}")


# ================= БОТ =================
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    if WEBAPP_URL:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🚀 Открыть приложение",
                        web_app=WebAppInfo(url=WEBAPP_URL),
                    )
                ]
            ]
        )
        await message.answer(
            "👋 Привет! Я делаю QR-коды.\n\n"
            "Открой приложение кнопкой ниже — там удобно:\n"
            "📷 загрузить фото\n"
            "📝 ввести текст или ссылку\n\n"
            "Или просто пришли мне текст/фото прямо сюда.",
            reply_markup=kb,
        )
    else:
        await message.answer(
            "👋 Привет! Отправь мне текст, ссылку или фото — сделаю QR."
        )


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    await message.answer(
        "Отправь текст, ссылку или фото — получишь QR-код.\n"
        "Или открой мини-приложение через /start."
    )


@dp.message(F.photo)
async def handle_photo(message: types.Message):
    wait = await message.answer("⏳ Обрабатываю фото...")
    try:
        photo = message.photo[-1]
        file = await bot.get_file(photo.file_id)

        buf = io.BytesIO()
        await bot.download_file(file.file_path, buf)

        url = await upload_photo(buf.getvalue(), "photo.jpg")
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
        await message.answer("⚠️ Слишком длинный текст (макс ~2000).")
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
    await message.answer("🤔 Отправь текст, ссылку или фото.")


# ================= ЗАПУСК =================
async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    # Запускаем веб-сервер и бота параллельно
    await start_webapp()
    logging.info("🤖 Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
