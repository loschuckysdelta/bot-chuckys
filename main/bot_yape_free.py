from main.navegacion import navegacion, volver
import telebot


# ============================================================
# CONFIGURACIÓN
# ============================================================

LINK_GRUPO = "https://t.me/yapefakefree"

IMAGEN_YAPE_FREE = "https://i.postimg.cc/ZKyM3jPQ/image.png"


# ============================================================
# BOT YAPE FREE (ENVÍO DIRECTO DE ENLACE)
# ============================================================

def ejecutar_bot_yape_free(bot, call):

    # ========================================================
    # BOTÓN INLINE PARA UNIRSE AL GRUPO
    # ========================================================

    chat_id = call.message.chat.id
    markup = telebot.types.InlineKeyboardMarkup()
    btn_unirse = telebot.types.InlineKeyboardButton(
        text="🔗 Unirme al Grupo",
        url=LINK_GRUPO
    )
    markup.add(btn_unirse)

    caption_text = (
        "🤖 <b>BOT YAPE FREE</b>\n\n"
        "💚 <b>ACCESO AL GRUPO YAPE FREE</b>\n\n"
        "Aquí tienes el enlace directo para unirte al grupo:\n\n"
        f"🔗 {LINK_GRUPO}\n\n"
        "⚠️ <b>¡Disfruta del contenido gratuito!</b>"
    )

    navegacion(bot).mostrar(chat_id, caption_text, foto=IMAGEN_YAPE_FREE,
                            markup=volver(markup), origen=call.message)
