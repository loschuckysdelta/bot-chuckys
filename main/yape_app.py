from main.navegacion import navegacion, volver
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

def ejecutar_yape_app(bot, call):
    chat_id = call.message.chat.id
    imagen_url = "https://i.postimg.cc/R0YhtDCr/image.png"

    # Creación del botón con enlace
    markup = InlineKeyboardMarkup()
    boton_descarga = InlineKeyboardButton(
        text="📲 Descargar Yape Gratis", 
        url="https://www.yape.com.pe/preguntas-frecuentes/crear-tu-cuenta-yape/como-puedo-descargar-yape"
    )
    markup.add(boton_descarga)

    caption_text = (
        "📱 <b>YAPE APP - DESCARGA OFICIAL</b>\n\n"
        "Obtén la aplicación original totalmente gratis para transferir dinero, "
        "pagar servicios y realizar recargas de forma 100% segura.\n\n"
        "👉 Haz clic en el botón de abajo para ir a la descarga oficial:"
    )

    navegacion(bot).mostrar(chat_id, caption_text, foto=imagen_url,
                            markup=volver(markup), origen=call.message)
