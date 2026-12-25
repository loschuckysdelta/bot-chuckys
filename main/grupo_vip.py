
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from urllib.parse import quote
from main.navegacion import navegacion, proteger_callback, responder, volver

IMAGEN_VIP = "https://i.postimg.cc/q7MX4Vdb/image.png"
VENDEDOR = "ReinaDark_x"

def enlace_compra(nombre, precio):
    mensaje = f"Hola, quiero comprar el plan VIP de {nombre} por S/ {precio}. ¿Cómo puedo pagar?"
    return f"https://t.me/{VENDEDOR}?text={quote(mensaje, safe='')}"


PLANES_VIP = {
    "7": ("7 DÍAS", 5),
    "30": ("30 DÍAS", 20),
    "60": ("2 MESES", 35),
    "permanente": ("PAGO ÚNICO", 50)
}


# ==================================================
# MOSTRAR MENÚ VIP
# ==================================================

def ejecutar_grupo_vip(bot, call):

    chat_id = call.message.chat.id

    markup = InlineKeyboardMarkup(row_width=1)

    markup.add(
        InlineKeyboardButton(
            "💰 S/ 5 — 7 DÍAS",
            url=enlace_compra("7 DÍAS", 5)
        ),
        InlineKeyboardButton(
            "🔥 S/ 20 — 30 DÍAS 👑 MÁS VENDIDO",
            url=enlace_compra("30 DÍAS", 20)
        ),
        InlineKeyboardButton(
            "💎 S/ 35 — 2 MESES",
            url=enlace_compra("2 MESES", 35)
        ),
        InlineKeyboardButton(
            "♾️ S/ 50 — PAGO ÚNICO ⭐",
            url=enlace_compra("PAGO ÚNICO", 50)
        )
    )

    texto = (
        "👑 <b>GRUPO VIP — ACCESO EXCLUSIVO</b>\n\n"
        "🔥 <b>¡ELIGE TU PLAN VIP!</b>\n\n"
        "✅ Acceso a contenidos exclusivos\n"
        "✅ Acceso a los grupos incluidos\n"
        "✅ Videos completos\n"
        "✅ Soporte y actualizaciones\n\n"
        "👇 <b>Selecciona un plan para continuar:</b>"
    )

    navegacion(bot).mostrar(chat_id, texto, foto=IMAGEN_VIP,
                            markup=volver(markup), origen=call.message)


# ==================================================
# REGISTRAR BOTONES VIP
# ==================================================

def registrar_planes_vip(bot):

    @bot.callback_query_handler(
        func=lambda call: (
            (call.data or "").startswith("vip_plan_")
            or call.data == "vip_volver_planes"
        )
    )
    @proteger_callback(bot)
    def manejar_plan_vip(call):
        if call.message.chat.type != "private":
            responder(bot, call)
            return
        chat_id = call.message.chat.id
        if call.data == "vip_volver_planes":
            responder(bot, call)
            ejecutar_grupo_vip(bot, call)
            return
        plan = PLANES_VIP.get(call.data.removeprefix("vip_plan_"))
        if not plan:
            responder(bot, call, "❌ Plan no encontrado.", True)
            return
        try:
            nombre, precio = plan

            print(
                f"✅ PLAN VIP SELECCIONADO: "
                f"{nombre} — S/ {precio}"
            )

            solicitud = (
                f"Hola, quiero comprar el plan VIP "
                f"{nombre} de S/ {precio}."
            )

            texto = (
                "👑 <b>PLAN VIP SELECCIONADO</b>\n\n"
                f"📦 <b>Plan:</b> {nombre}\n"
                f"💰 <b>Precio:</b> S/ {precio}\n\n"
                "🎁 <b>BENEFICIOS:</b>\n"
                "✅ Acceso al grupo VIP\n"
                "✅ Contenido exclusivo\n"
                "✅ Videos completos\n\n"
                "📲 <b>PARA COMPRAR:</b>\n"
                "Copia tu solicitud y contacta "
                "con el administrador.\n\n"
                f"💬 <b>Solicitud:</b>\n{solicitud}"
            )

            markup = InlineKeyboardMarkup(row_width=1)

            markup.add(
                InlineKeyboardButton(
                    "💳 COMPRAR ESTE PLAN",
                    url=enlace_compra(nombre, precio)
                ),
                InlineKeyboardButton(
                    "📋 COPIAR SOLICITUD",
                    copy_text=__import__("telebot").types.CopyTextButton(text=solicitud)
                )
            )

            navegacion(bot).mostrar(
                chat_id, texto, markup=volver(markup, "vip_volver_planes", principal=True),
                origen=call.message,
            )
            responder(bot, call)
        except Exception:
            responder(bot, call, "❌ No se pudo procesar el plan VIP.", True)

    print("✅ BOTONES DE PLANES VIP REGISTRADOS")
