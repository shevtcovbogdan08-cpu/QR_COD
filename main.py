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
WEBAPP_URL = os.environ.get("WEBAPP_URL", "").strip()
# ===================================

if not BOT_TOKEN:
    raise SystemExit("❌ BOT_TOKEN не задан.")

dp = Dispatcher()
bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


# ================= ГЕНЕРАЦИЯ QR =================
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


# ================= ЗАГРУЗКА ФОТО =================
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


# ================= HTML МИНИ-ПРИЛОЖЕНИЯ =================
INDEX_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>QR Генератор</title>
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <style>
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: var(--tg-theme-bg-color, #ffffff);
            color: var(--tg-theme-text-color, #000000);
            margin: 0; padding: 16px; min-height: 100vh;
        }
        h1 { font-size: 1.4rem; margin: 0 0 16px; text-align: center; }
        .tabs {
            display: flex; gap: 8px; margin-bottom: 16px;
            background: var(--tg-theme-secondary-bg-color, #f0f0f0);
            padding: 4px; border-radius: 10px;
        }
        .tab {
            flex: 1; padding: 10px; text-align: center; border-radius: 8px;
            font-size: 0.95rem; font-weight: 600; cursor: pointer;
            color: var(--tg-theme-hint-color, #888);
        }
        .tab.active {
            background: var(--tg-theme-button-color, #2481cc);
            color: var(--tg-theme-button-text-color, #ffffff);
        }
        .panel { display: none; }
        .panel.active { display: block; }
        textarea, input[type=text] {
            width: 100%; padding: 14px; margin-bottom: 12px;
            border-radius: 10px; border: 1px solid var(--tg-theme-hint-color, #ccc);
            background: var(--tg-theme-secondary-bg-color, #f0f0f0);
            color: var(--tg-theme-text-color, #000); font-size: 1rem;
            font-family: inherit; resize: none;
        }
        button {
            width: 100%; padding: 14px; border: none; border-radius: 10px;
            background: var(--tg-theme-button-color, #2481cc);
            color: var(--tg-theme-button-text-color, #fff);
            font-size: 1rem; font-weight: 600; cursor: pointer;
        }
        button:active { opacity: 0.7; }
        .file-label {
            display: block; padding: 14px; border-radius: 10px;
            border: 2px dashed var(--tg-theme-hint-color, #ccc);
            text-align: center; cursor: pointer; margin-bottom: 12px;
            font-size: 0.95rem; color: var(--tg-theme-hint-color, #888);
        }
        input[type=file] { display: none; }
        #qr-result { margin-top: 20px; text-align: center; }
        #qr-result img { max-width: 100%; border-radius: 12px; background: #fff; padding: 8px; }
        .error { color: #ff4d4d; margin-top: 12px; text-align: center; font-size: 0.9rem; }
        .loader { text-align: center; margin-top: 16px; color: var(--tg-theme-hint-color, #888); }
        .download-btn {
            margin-top: 12px;
            background: var(--tg-theme-secondary-bg-color, #f0f0f0);
            color: var(--tg-theme-text-color, #000);
        }
    </style>
</head>
<body>
    <h1>QR Генератор</h1>
    <div class="tabs">
        <div class="tab active" onclick="switchTab('text')">📝 Текст</div>
        <div class="tab" onclick="switchTab('photo')">📷 Фото</div>
    </div>
    <div class="panel active" id="panel-text">
        <textarea id="qr-text" rows="4" placeholder="Введите текст или ссылку..."></textarea>
        <button onclick="generateText()">Создать QR</button>
    </div>
    <div class="panel" id="panel-photo">
        <label class="file-label" for="photo-input" id="file-label">Нажмите, чтобы выбрать фото</label>
        <input type="file" id="photo-input" accept="image/*">
        <button onclick="generatePhoto()">Загрузить и создать QR</button>
    </div>
    <div id="qr-result"></div>
    <div id="error" class="error"></div>
    <div id="loader" class="loader" style="display:none;">⏳ Генерирую...</div>
    <script>
        const tg = window.Telegram?.WebApp;
        if (tg) { tg.ready(); tg.expand(); }
        let selectedFile = null;
        function switchTab(tab) {
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
            event.target.classList.add('active');
            document.getElementById('panel-' + tab).classList.add('active');
        }
        function showError(m) { document.getElementById('error').textContent = m; }
        function clearResult() {
            document.getElementById('qr-result').innerHTML = '';
            document.getElementById('error').textContent = '';
        }
        async function generateText() {
            const text = document.getElementById('qr-text').value.trim();
            clearResult();
            if (!text) { showError('Введите текст'); return; }
            document.getElementById('loader').style.display = 'block';
            try {
                const r = await fetch('/generate', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
                    body: new URLSearchParams({text})
                });
                if (!r.ok) { const e = await r.json().catch(()=>({})); throw new Error(e.error || 'Ошибка'); }
                showQrImage(await r.blob());
            } catch (e) { showError(e.message); }
            finally { document.getElementById('loader').style.display = 'none'; }
        }
        document.getElementById('photo-input').addEventListener('change', (e) => {
            selectedFile = e.target.files[0] || null;
            document.getElementById('file-label').textContent =
                selectedFile ? '✅ ' + selectedFile.name : 'Нажмите, чтобы выбрать фото';
        });
        async function generatePhoto() {
            clearResult();
            if (!selectedFile) { showError('Выберите фото'); return; }
            document.getElementById('loader').style.display = 'block';
            try {
                const fd = new FormData();
                fd.append('photo', selectedFile);
                const r = await fetch('/generate_photo', { method: 'POST', body: fd });
                if (!r.ok) { const e = await r.json().catch(()=>({})); throw new Error(e.error || 'Ошибка'); }
                showQrImage(await r.blob());
            } catch (e) { showError(e.message); }
            finally { document.getElementById('loader').style.display = 'none'; }
        }
        function showQrImage(blob) {
            const url = URL.createObjectURL(blob);
            document.getElementById('qr-result').innerHTML =
                `<img src="${url}" alt="QR"><button class="download-btn" onclick="downloadQr('${url}')">💾 Скачать</button>`;
        }
        function downloadQr(url) {
            const a = document.createElement('a');
            a.href = url; a.download = 'qr.png'; a.click();
        }
    </script>
</body>
</html>"""


# ================= ВЕБ-СЕРВЕР =================
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INDEX_PATH = BASE_DIR / "index.html"


async def handle_index(request: web.Request) -> web.Response:
    if INDEX_PATH.exists():
        html_content = INDEX_PATH.read_text(encoding="utf-8")
        return web.Response(
            text=html_content,
            content_type="text/html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
    return web.Response(text=INDEX_HTML, content_type="text/html")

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
            headers={"Cache-Control": "no-store", "X-Photo-Url": url},
        )
    except Exception as e:
        logging.exception("photo error")
        return web.json_response({"ok": False, "error": str(e)}, status=500)


async def start_webapp():
    app = web.Application(client_max_size=20 * 1024 * 1024)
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
    await start_webapp()
    logging.info("🤖 Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
