from main.start import botonera_principal, esta_en_canal, mensaje_unirse
from main.navegacion import navegacion, proteger_callback, responder
from main.grupo_free import ejecutar_grupo_free
from main.grupo_vip import ejecutar_grupo_vip
from main.yape_free import ejecutar_yape_free
from main.yape_app import ejecutar_yape_app

from main.menu_free import ejecutar_menu_free
from main.bot_yape_free import ejecutar_bot_yape_free


def registrar_botones(bot):
    rutas = {
        "grupo_free": ejecutar_grupo_free,
        "grupo_vip": ejecutar_grupo_vip,
        "yape_free": ejecutar_yape_free,
        "yape_app": ejecutar_yape_app,
        "menu_free": ejecutar_menu_free,
        "bot_yape_free": ejecutar_bot_yape_free,
    }

    @bot.callback_query_handler(func=lambda call: call.data in rutas or call.data == "volver_inicio")
    @proteger_callback(bot)
    def navegar(call):
        if call.message.chat.type != "private":
            responder(bot, call)
            return
        if call.data == "grupo_free":
            ejecutar_grupo_free(bot, call)
            return
        responder(bot, call)
        if call.data == "volver_inicio":
            if esta_en_canal(bot, call.from_user.id):
                navegacion(bot).mostrar(
                    call.message.chat.id, "🏠 <b>MENÚ PRINCIPAL</b>\n\n👇 Selecciona una opción:",
                    foto="https://i.postimg.cc/R0YhtDCr/image.png", markup=botonera_principal(),
                    origen=call.message, ambito="principal",
                )
            else:
                mensaje_unirse(bot, call.message.chat.id, origen=call.message)
            return
        rutas[call.data](bot, call)
