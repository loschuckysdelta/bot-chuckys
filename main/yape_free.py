from main.navegacion import navegacion, volver
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

def ejecutar_yape_free(bot, call):
    chat_id = call.message.chat.id
    imagen_url = "https://i.postimg.cc/CxC4hk6t/image.png"

    # Creación de la botonera
    markup = InlineKeyboardMarkup()
    btn_link = InlineKeyboardButton(text="📲 YAPE GRATIS ", url="https://www.yape.com.pe/preguntas-frecuentes/crear-tu-cuenta-yape/como-puedo-descargar-yape")
    markup.add(btn_link)

    # Texto con el formato solicitado
    caption_text = (
        "💚 <b>YAPE FREE</b>\n\n"
        "Descarga Yape gratis desde las tiendas oficiales de aplicaciones."
    )


    navegacion(bot).mostrar(chat_id, caption_text, foto=imagen_url,
                            markup=volver(markup), origen=call.message)
