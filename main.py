
import os

import requests
from main.despacho import BotDespacho
from telebot.apihelper import ApiException, ApiTelegramException

from main.registro import registrar_modulos

# ============================================================
# CONFIGURACIÓN DEL BOT
# ============================================================

TOKEN = os.getenv(
    "BOT_TOKEN",
    "8849210272:AAExrOlfIk3B2UhfwOLnOU0FtJTNp3Z7PME"

).strip()

if not TOKEN or TOKEN == "PEGA_AQUI_TU_TOKEN_NUEVO":
    print("❌ CONFIGURA TU NUEVO TOKEN DE BOTFATHER")
    raise SystemExit(1)

bot = BotDespacho(
    TOKEN,
    parse_mode="HTML",
    num_threads=8,
)

# ============================================================
# INICIAR BOT
# ============================================================

if __name__ == "__main__":

    # Verificar token antes de registrar módulos
    try:
        info = bot.get_me()
        bot.nombre_bot = info.username
        print(f"✅ BOT AUTORIZADO: @{info.username}")

    except ApiTelegramException as error:
        print(f"❌ TELEGRAM RECHAZÓ LA VERIFICACIÓN DEL BOT (código {error.error_code})")
        raise SystemExit(1) from None
    except (ApiException, requests.RequestException):
        print("❌ NO SE PUDO CONECTAR CON TELEGRAM PARA VERIFICAR EL BOT")
        raise SystemExit(1) from None

    registrar_modulos(bot)

    print("=" * 45)
    print("🤖 BOT LOS CHUCKYS INICIADO")
    print("👑 SISTEMA VIP ACTIVADO")
    print("🌐 API: bot-apis-zkmk.vercel.app")
    print("=" * 45)

    try:
        bot.infinity_polling(
            skip_pending=True,
            timeout=30,
            long_polling_timeout=30,
            allowed_updates=[
                "message",
                "callback_query",
                "chat_member"
            ]
        )

    except KeyboardInterrupt:
        print("🛑 BOT DETENIDO")

    except Exception as error:
        print(f"❌ ERROR DEL BOT: {error}")
        raise
