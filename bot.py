import html
import os
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from db import add_track, create_playlist, get_playlists, get_tracks, init_db
from deezer_client import search_tracks

# Botones fijos en la parte inferior del chat
MAIN_MENU = ReplyKeyboardMarkup(
    [
        ["📂 Mis Playlists", "➕ Nueva Playlist"],
        ["❓ Ayuda"],
    ],
    resize_keyboard=True,
)


def format_duration(seconds: int) -> str:
    mins, secs = divmod(max(0, seconds), 60)
    return f"{mins}:{secs:02d}"


async def post_init(app: Application) -> None:
    """Registra el menú visual de comandos (el botón 'Menú' en Telegram)."""
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Abrir menú principal"),
            BotCommand("playlists", "Ver y cargar mis playlists"),
            BotCommand("nueva_playlist", "Crear una nueva playlist"),
            BotCommand("buscar", "Buscar una canción"),
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if context.user_data is not None:
        context.user_data.pop("awaiting_playlist_name", None)
    await update.message.reply_text(
        "🎧 <b>Buscador Musical</b>\n\n"
        "• <b>Para buscar:</b> escribe directamente el nombre de la canción o artista.\n"
        "• <b>Para organizar:</b> usa los botones de abajo para crear o cargar tus playlists.",
        parse_mode=ParseMode.HTML,
        reply_markup=MAIN_MENU,
    )


async def nueva_playlist(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    name = " ".join(context.args).strip()
    if not name:
        if context.user_data is not None:
            context.user_data["awaiting_playlist_name"] = True
        await update.message.reply_text(
            "¿Qué nombre le quieres poner a la nueva playlist?\n(Escríbelo en el siguiente mensaje)"
        )
        return

    user_id = update.effective_user.id
    if create_playlist(user_id, name):
        await update.message.reply_text(
            f"✅ Playlist <b>{html.escape(name)}</b> creada.",
            parse_mode=ParseMode.HTML,
            reply_markup=MAIN_MENU,
        )
    else:
        await update.message.reply_text(
            f"⚠️ Ya existe una playlist llamada <b>{html.escape(name)}</b>.",
            parse_mode=ParseMode.HTML,
            reply_markup=MAIN_MENU,
        )


async def ejecutar_busqueda(
    update: Update, context: ContextTypes.DEFAULT_TYPE, query: str
) -> None:
    if not update.message:
        return
    query = query.strip()
    if not query:
        await update.message.reply_text("Escribe el nombre de una canción o artista.")
        return

    try:
        tracks = await search_tracks(query, limit=5)
    except Exception:
        await update.message.reply_text(
            "No pude consultar el catálogo ahora mismo. Intenta de nuevo."
        )
        return

    if not tracks:
        await update.message.reply_text("No encontré resultados para esa búsqueda.")
        return

    if context.user_data is not None:
        context.user_data["last_results"] = {t["id"]: t for t in tracks}

    for t in tracks:
        title = html.escape(t["title"])
        artist = html.escape(t["artist"])
        url = html.escape(t["url"], quote=True)
        duration = format_duration(t["duration"])

        text = (
            f"🎵 <b>{title}</b>\n"
            f"👤 {artist} ({duration})\n"
            f'🔗 <a href="{url}">Abrir en Deezer</a>'
        )
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "➕ Guardar en playlist",
                        callback_data=f"pick:{t['id']}",
                    )
                ]
            ]
        )
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )


async def buscar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = " ".join(context.args).strip()
    await ejecutar_busqueda(update, context, query)


async def playlists_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    user_id = update.effective_user.id
    pls = get_playlists(user_id)
    if not pls:
        await update.message.reply_text(
            "Aún no tienes playlists. Toca <b>➕ Nueva Playlist</b> para crear la primera.",
            parse_mode=ParseMode.HTML,
            reply_markup=MAIN_MENU,
        )
        return

    buttons = [
        [InlineKeyboardButton(f"📂 {name}", callback_data=f"load:{pid}")]
        for pid, name in pls
    ]
    await update.message.reply_text(
        "Elige una playlist para ver sus canciones:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Maneja los botones del teclado inferior, creación de playlist y búsqueda directa."""
    if not update.message or not update.message.text or not update.effective_user:
        return

    text = update.message.text.strip()

    if text == "📂 Mis Playlists":
        if context.user_data is not None:
            context.user_data.pop("awaiting_playlist_name", None)
        await playlists_cmd(update, context)
        return

    if text == "➕ Nueva Playlist":
        if context.user_data is not None:
            context.user_data["awaiting_playlist_name"] = True
        await update.message.reply_text(
            "Escribe el nombre para tu nueva playlist (por ejemplo: <i>Ambient</i> o <i>Gym</i>):",
            parse_mode=ParseMode.HTML,
        )
        return

    if text == "❓ Ayuda":
        if context.user_data is not None:
            context.user_data.pop("awaiting_playlist_name", None)
        await start(update, context)
        return

    # Si estaba esperando el nombre de una playlist nueva
    if context.user_data and context.user_data.pop("awaiting_playlist_name", False):
        user_id = update.effective_user.id
        if create_playlist(user_id, text):
            await update.message.reply_text(
                f"✅ Playlist <b>{html.escape(text)}</b> creada. Ya puedes guardar canciones en ella.",
                parse_mode=ParseMode.HTML,
                reply_markup=MAIN_MENU,
            )
        else:
            await update.message.reply_text(
                f"⚠️ Ya existe una playlist llamada <b>{html.escape(text)}</b>.",
                parse_mode=ParseMode.HTML,
                reply_markup=MAIN_MENU,
            )
        return

    # Cualquier otro texto se busca directamente como canción
    await ejecutar_busqueda(update, context, text)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message or not update.effective_user:
        return
    await query.answer()

    data = query.data or ""
    user_id = update.effective_user.id

    if data.startswith("pick:"):
        track_id = data.split(":", 1)[1]
        pls = get_playlists(user_id)
        if not pls:
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text(
                "Primero toca <b>➕ Nueva Playlist</b> para crear una lista.",
                parse_mode=ParseMode.HTML,
            )
            return

        buttons = [
            [InlineKeyboardButton(name[:40], callback_data=f"save:{pid}:{track_id}")]
            for pid, name in pls
        ]
        await query.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(buttons)
        )

    elif data.startswith("save:"):
        parts = data.split(":", 2)
        if len(parts) != 3:
            return
        _, pid_str, track_id = parts
        results = (
            context.user_data.get("last_results", {})
            if context.user_data is not None
            else {}
        )
        track = results.get(track_id)
        if not track:
            await query.message.reply_text(
                "La búsqueda expiró; escribe el nombre de la canción de nuevo."
            )
            return

        added = add_track(
            int(pid_str),
            track["id"],
            track["title"],
            track["artist"],
            track["url"],
        )
        await query.edit_message_reply_markup(reply_markup=None)
        if added:
            await query.message.reply_text(
                f"✅ Guardado: <b>{html.escape(track['title'])}</b> — {html.escape(track['artist'])}",
                parse_mode=ParseMode.HTML,
            )
        else:
            await query.message.reply_text(
                f"Ya estaba en esa playlist: {track['title']} — {track['artist']}"
            )

    elif data.startswith("load:"):
        pid = int(data.split(":", 1)[1])
        tracks = get_tracks(pid)
        if not tracks:
            await query.message.reply_text("Esta playlist está vacía.")
            return

        lines = [
            f'• {html.escape(title)} — {html.escape(artist)} (<a href="{html.escape(url, quote=True)}">enlace</a>)'
            for title, artist, url in tracks[:20]
        ]
        await query.message.reply_text(
            "\n".join(lines),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("Define TELEGRAM_BOT_TOKEN en tus variables de entorno.")

    init_db()
    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("nueva_playlist", nueva_playlist))
    app.add_handler(CommandHandler("buscar", buscar))
    app.add_handler(CommandHandler("playlists", playlists_cmd))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.run_polling()


if __name__ == "__main__":
    main()
