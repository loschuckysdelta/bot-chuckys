from main.navegacion import navegacion, volver


def ejecutar_menu_free(bot, call):
    navegacion(bot).mostrar(call.message.chat.id, "📋 MENÚ FREE",
                            markup=volver(), origen=call.message)
