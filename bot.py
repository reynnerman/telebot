import asyncio
import html
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

DOWNLOAD_DIR = Path(os.environ.get("DOWNLOAD_DIR", "downloads"))


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format: str, *args) -> None:
        return


def start_health_server() -> None:
    port = int(os.environ.get("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return cleaned[:100] or "track"


def _format_duration(seconds: int) -> str:
    mins, secs = divmod(max(0, seconds), 60)
    return f"{mins}:{secs:02d}"


async def search_deezer(query: str, limit: int = 5) -> list[dict]:
    url = "https://api.deezer.com/search"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params={"q": query, "limit": limit})
        resp.raise_for_status()
        payload = resp.json()

    items = []
    for item in payload.get("data", []):
        items.append(
            {
                "id": str(item.get("id", "")),
                "title": item.get("title", "Sin título"),
                "artist": (item.get("artist") or {}).get("name", "Desconocido"),
                "duration": int(item.get("duration") or 0),
                "url": item.get("link", ""),
                "preview": item.get("preview", ""),
            }
        )
    return items


async def download_preview(track: dict) -> Path:
    preview_url = track.get("preview", "")
    if not preview_url:
        raise ValueError("Esta canción no tiene preview disponible en Deezer.")

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(urlparse(preview_url).path).suffix or ".mp3"
    label = _sanitize_filename(f"{track['artist']} - {track['title']}")
    output_path = DOWNLOAD_DIR / f"{label}{ext}"
    temp_path = output_path.with_suffix(output_path.suffix + ".part")

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            async with client.stream("GET", preview_url) as resp:
                resp.raise_for_status()
                with temp_path.open("wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        if chunk:
                            fh.write(chunk)
        temp_path.replace(output_path)
        return output_path
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await update.message.reply_text(
        "⬇️ <b>Bot de Descarga (Previews Deezer)</b>\n\n"
        "Escribe el nombre de una canción o artista y toca <b>Descargar</b>.",
        parse_mode=ParseMode.HTML,
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    query = update.message.text.strip()
    if not query:
        return

    try:
        tracks = await search_deezer(query, limit=5)
    except Exception:
        await update.message.reply_text("Error al consultar Deezer. Intenta de nuevo.")
        return

    if not tracks:
        await update.message.reply_text("No encontré resultados.")
        return

    if context.user_data is not None:
        context.user_data["results"] = {t["id"]: t for t in tracks}

    for t in tracks:
        title = html.escape(t["title"])
        artist = html.escape(t["artist"])
        duration = _format_duration(t["duration"])
        link = html.escape(t["url"], quote=True)

        text = (
            f"🎵 <b>{title}</b>\n"
            f"👤 {artist} ({duration})\n"
            f'🔗 <a href="{link}">Ver en Deezer</a>'
        )
        keyboard = InlineKeyboardMarkup(
            [[InlineKeyboardButton("⬇️ Descargar", callback_data=f"dl:{t['id']}")]]
        )
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return
    await query.answer()

    data = query.data or ""
    if not data.startswith("dl:"):
        return

    track_id = data.split(":", 1)[1]
    results = (
        context.user_data.get("results", {})
        if context.user_data is not None
        else {}
    )
    track = results.get(track_id)
    if not track:
        await query.message.reply_text("La búsqueda expiró. Escribe el tema de nuevo.")
        return

    status_msg = await query.message.reply_text("Descargando...")
    file_path: Path | None = None
    try:
        file_path = await download_preview(track)
        with file_path.open("rb") as audio_file:
            await query.message.reply_audio(
                audio=audio_file,
                title=track["title"],
                performer=track["artist"],
            )
        await status_msg.delete()
    except Exception as exc:
        await status_msg.edit_text(f"No se pudo descargar: {exc}")
    finally:
        if file_path and file_path.exists():
            file_path.unlink(missing_ok=True)


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("Define TELEGRAM_BOT_TOKEN en tus variables de entorno.")

    start_health_server()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
