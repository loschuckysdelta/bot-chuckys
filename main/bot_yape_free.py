from main.navegacion import navegacion, volver
import telebot


# ============================================================
# CONFIGURACIÓN
# ============================================================

LINK_GRUPO = "https://www.yape.com.pe/"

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
        text="🔗 Visitar sitio oficial",
        url=LINK_GRUPO
    )
    markup.add(btn_unirse)

    caption_text = (
        "🤖 <b>BOT YAPE FREE</b>\n\n"
        "💚 <b>INFORMACIÓN OFICIAL DE YAPE</b>\n\n"
        "Consulta los servicios y la ayuda oficial de Yape:\n\n"
        f"🔗 {LINK_GRUPO}\n\n"
        "⚠️ <b>Usa únicamente los canales oficiales.</b>"
    )

    navegacion(bot).mostrar(chat_id, caption_text, foto=IMAGEN_YAPE_FREE,
                            markup=volver(markup), origen=call.message)
