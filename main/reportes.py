from main.navegacion import navegacion, proteger_callback
import os
import re
import json
import time
from threading import RLock
from functools import wraps
import unicodedata
import requests

from telebot import types
from html import escape
from datetime import datetime, timezone


# ============================================================
# CONFIGURACIÓN
# ============================================================

# TU ID PRINCIPAL (DUEÑO DEL BOT - SIEMPRE ES SUPER ADMIN)
ADMIN_ID = 8635600472

# ID DEL GRUPO PRINCIPAL
GRUPO_PRINCIPAL_ID = -1005766067657

# Archivos JSON locales (persisten aunque reinicies el bot)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ADMINS_JSON_PATH = os.path.join(BASE_DIR, "admins_bot.json")
MENSAJES_JSON_PATH = os.path.join(BASE_DIR, "mensajes_grupo.json")


API_USERS = "https://bot-apis-zkmk.vercel.app/api/users"
API_BANEADOS = "https://bot-apis-zkmk.vercel.app/api/baneados"


# Palabras o frases prohibidas (comparadas sin tildes y en minúsculas)
PALABRAS_PROHIBIDAS = [
    "adm",
    "privado",
    "/privado",
    "al dm",
    "a su perfil",
    "lleva a su perfil",
    "llevado a su perfil",
    "mi descripcion",
    "mira mi descripcion",
    "cp",
    "a mi privado",
    "escribeme al privado",
    "escribeme al dm",
    "hablame al privado",
    "hablame al dm",
    "mira mi perfil",
    "ve a mi perfil",
    "revisa mi perfil",
    "entra a mi perfil",
    "al interno",
]

# Configuración Anti-Spam de Comandos en el grupo
SPAM_CMD_VENTANA_SEGUNDOS = 20   # Tiempo en el que se evalúa la ráfaga
SPAM_CMD_MIN_MENSAJES = 3        # Mínimo de mensajes repetidos para considerar spam
SPAM_CMD_MIN_USUARIOS = 2        # O mínimo de personas distintas repitiendo el comando


# ============================================================
# GESTIÓN DE ADMINS EN BASE DE DATOS JSON
# ============================================================

_LOCK_JSON = RLock()
_LOCK_SPAM = RLock()


def _sincronizar(lock):
    def decorar(fn):
        @wraps(fn)
        def ejecutar(*args, **kwargs):
            with lock:
                return fn(*args, **kwargs)
        return ejecutar
    return decorar


@_sincronizar(_LOCK_JSON)
def cargar_admins_json() -> list[int]:
    if not os.path.exists(ADMINS_JSON_PATH):
        datos_iniciales = {"admins": [int(ADMIN_ID)]}
        guardar_admins_json(datos_iniciales["admins"])
        return [int(ADMIN_ID)]

    try:
        with open(ADMINS_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            lista = [int(x) for x in data.get("admins", [])]
            if int(ADMIN_ID) not in lista:
                lista.insert(0, int(ADMIN_ID))
                guardar_admins_json(lista)
            return lista
    except Exception as error:
        print("⚠️ Error leyendo admins_bot.json:", error)
        return [int(ADMIN_ID)]


@_sincronizar(_LOCK_JSON)
def guardar_admins_json(lista_ids: list[int]):
    unicos = []
    for uid in lista_ids:
        uid_int = int(uid)
        if uid_int not in unicos:
            unicos.append(uid_int)
    if int(ADMIN_ID) not in unicos:
        unicos.insert(0, int(ADMIN_ID))

    with open(ADMINS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"admins": unicos}, f, indent=4, ensure_ascii=False)


def es_admin_bot(user_id: int) -> bool:
    if int(user_id) == int(ADMIN_ID):
        return True
    return int(user_id) in cargar_admins_json()


def es_admin_o_staff(bot, chat_id: int, user_id: int) -> bool:
    """Devuelve True si el usuario es admin del bot (JSON) o admin/creador del grupo."""
    if es_admin_bot(user_id):
        return True
    try:
        miembro = bot.get_chat_member(int(chat_id), int(user_id))
        if miembro.status in ["administrator", "creator"]:
            return True
    except Exception:
        pass
    return False


@_sincronizar(_LOCK_JSON)
def agregar_admin_json(nuevo_id: int) -> bool:
    lista = cargar_admins_json()
    nuevo_id = int(nuevo_id)
    if nuevo_id in lista:
        return False
    lista.append(nuevo_id)
    guardar_admins_json(lista)
    return True


@_sincronizar(_LOCK_JSON)
def eliminar_admin_json(objetivo_id: int) -> bool:
    objetivo_id = int(objetivo_id)
    if objetivo_id == int(ADMIN_ID):
        return False
    lista = cargar_admins_json()
    if objetivo_id not in lista:
        return False
    lista.remove(objetivo_id)
    guardar_admins_json(lista)
    return True


# Inicializar archivo JSON al cargar el módulo
cargar_admins_json()


# ============================================================
# REGISTRO PERSISTENTE DE MENSAJES POR USUARIO (JSON + MEMORIA)
# ============================================================

avisos_en_memoria = {}
mensajes_en_memoria = {}
autor_por_mensaje = {}
mensajes_de_admins = set()

# historial_comandos[(chat_id, comando_base)] = [(timestamp, user_id, message_id), ...]
historial_comandos = {}


@_sincronizar(_LOCK_JSON)
def registrar_mensaje_admin(chat_id: int, message_id: int):
    mensajes_de_admins.add((int(chat_id), int(message_id)))
    if len(mensajes_de_admins) > 5000:
        recientes = sorted(mensajes_de_admins)[-3000:]
        mensajes_de_admins.clear()
        mensajes_de_admins.update(recientes)


@_sincronizar(_LOCK_JSON)
def _cargar_mensajes_json():
    global mensajes_en_memoria, autor_por_mensaje
    if not os.path.exists(MENSAJES_JSON_PATH):
        return
    try:
        with open(MENSAJES_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for clave_str, ids in data.items():
            partes = clave_str.split(":")
            if len(partes) == 2:
                cid = int(partes[0])
                uid = int(partes[1])
                if es_admin_bot(uid):
                    continue
                lista_ids = [int(x) for x in ids]
                mensajes_en_memoria[(cid, uid)] = lista_ids
                for mid in lista_ids:
                    autor_por_mensaje[(cid, mid)] = uid
    except Exception as error:
        print("⚠️ Error cargando mensajes_grupo.json:", error)


@_sincronizar(_LOCK_JSON)
def _guardar_mensajes_json():
    try:
        serializable = {
            f"{cid}:{uid}": ids[-500:]
            for (cid, uid), ids in mensajes_en_memoria.items()
            if ids and not es_admin_bot(uid)
        }
        with open(MENSAJES_JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(serializable, f, ensure_ascii=False)
    except Exception as error:
        print("⚠️ Error guardando mensajes_grupo.json:", error)


_cargar_mensajes_json()


@_sincronizar(_LOCK_JSON)
def registrar_mensaje_memoria(chat_id: int, user_id: int, message_id: int):
    cid = int(chat_id)
    uid = int(user_id)
    mid = int(message_id)

    if es_admin_bot(uid):
        registrar_mensaje_admin(cid, mid)
        return

    clave = (cid, uid)
    lista = mensajes_en_memoria.setdefault(clave, [])
    if mid not in lista:
        lista.append(mid)
    if len(lista) > 500:
        mensajes_en_memoria[clave] = lista[-500:]

    autor_por_mensaje[(cid, mid)] = uid
    _guardar_mensajes_json()


@_sincronizar(_LOCK_JSON)
def sumar_aviso_memoria(chat_id: int, user_id: int) -> int:
    clave = (int(chat_id), int(user_id))
    actuales = avisos_en_memoria.get(clave, 0) + 1
    avisos_en_memoria[clave] = actuales
    return actuales


@_sincronizar(_LOCK_JSON)
def limpiar_estado_usuario_memoria(chat_id: int, user_id: int):
    cid = int(chat_id)
    uid = int(user_id)
    clave = (cid, uid)
    avisos_en_memoria.pop(clave, None)
    ids_viejos = mensajes_en_memoria.pop(clave, [])
    for mid in ids_viejos:
        autor_por_mensaje.pop((cid, mid), None)
    _guardar_mensajes_json()


def borrar_todo_contenido_usuario(
    bot,
    chat_id: int,
    user_id: int,
    mensaje_actual_id: int = None,
    proteger_message_id: int = None
) -> int:
    cid = int(chat_id)
    uid = int(user_id)

    # Jamás borrar mensajes de un admin del bot o admin del grupo
    if es_admin_o_staff(bot, cid, uid):
        return 0

    clave = (cid, uid)
    ids_a_borrar = set(mensajes_en_memoria.get(clave, []))

    for (c_id, m_id), autor_id in list(autor_por_mensaje.items()):
        if c_id == cid and autor_id == uid:
            ids_a_borrar.add(m_id)

    if mensaje_actual_id is not None:
        mid_objetivo = int(mensaje_actual_id)
        ids_a_borrar.add(mid_objetivo)
        for offset in range(-15, 16):
            candidato = mid_objetivo + offset
            if candidato <= 0:
                continue
            if (cid, candidato) in mensajes_de_admins:
                continue
            dueno = autor_por_mensaje.get((cid, candidato))
            if dueno == uid:
                ids_a_borrar.add(candidato)

    ids_limpios = set()
    for mid in ids_a_borrar:
        if proteger_message_id is not None and int(mid) == int(proteger_message_id):
            continue
        if (cid, int(mid)) in mensajes_de_admins:
            continue
        dueno_mid = autor_por_mensaje.get((cid, int(mid)))
        if dueno_mid is not None and dueno_mid != uid:
            continue
        ids_limpios.add(int(mid))

    lista_ordenada = sorted(ids_limpios, reverse=True)
    borrados = 0

    for i in range(0, len(lista_ordenada), 100):
        lote = lista_ordenada[i:i + 100]
        try:
            bot.delete_messages(chat_id=cid, message_ids=lote)
            borrados += len(lote)
        except Exception:
            for mid in lote:
                try:
                    bot.delete_message(chat_id=cid, message_id=mid)
                    borrados += 1
                except Exception:
                    pass

    limpiar_estado_usuario_memoria(cid, uid)
    return borrados


# ============================================================
# DETECTOR DE SPAM DE COMANDOS (/comando) EN EL GRUPO
# ============================================================

def extraer_comando_base(texto: str) -> str:
    if not texto:
        return ""
    primer_token = texto.strip().split()[0].lower()
    if not primer_token.startswith("/"):
        return ""
    return primer_token.split("@")[0]


def evaluar_y_limpiar_spam_comando(bot, message) -> bool:
    chat_id = int(message.chat.id)
    user_id = int(message.from_user.id)
    msg_id = int(message.message_id)

    if es_admin_o_staff(bot, chat_id, user_id):
        registrar_mensaje_admin(chat_id, msg_id)
        return False

    cmd_base = extraer_comando_base(message.text or "")
    if not cmd_base:
        return False

    ahora = time.time()
    clave = (chat_id, cmd_base)
    with _LOCK_SPAM:
        registros = historial_comandos.setdefault(clave, [])

        registros = [
            item for item in registros
            if (ahora - item[0]) <= SPAM_CMD_VENTANA_SEGUNDOS
        ]
        registros.append((ahora, user_id, msg_id))
        historial_comandos[clave] = registros

        total_mensajes = len(registros)
        usuarios_distintos = len({item[1] for item in registros})

        es_spam = (
            usuarios_distintos >= SPAM_CMD_MIN_USUARIOS
            and total_mensajes >= SPAM_CMD_MIN_MENSAJES
        ) or (total_mensajes >= (SPAM_CMD_MIN_MENSAJES + 1))

    if not es_spam:
        return False

    ids_a_borrar = []
    for _, _, m_id in registros:
        if (chat_id, m_id) not in mensajes_de_admins:
            ids_a_borrar.append(m_id)

    if ids_a_borrar:
        unicos = sorted(set(ids_a_borrar), reverse=True)
        try:
            bot.delete_messages(chat_id=chat_id, message_ids=unicos)
        except Exception:
            for m_id in unicos:
                try:
                    bot.delete_message(chat_id=chat_id, message_id=m_id)
                except Exception:
                    pass

    return True


# ============================================================
# NORMALIZACIÓN Y DETECCIÓN DE PALABRAS PROHIBIDAS
# ============================================================

def normalizar_texto(texto):
    if not texto:
        return ""
    texto_limpio = unicodedata.normalize("NFD", texto.lower())
    texto_limpio = "".join(
        ch for ch in texto_limpio if unicodedata.category(ch) != "Mn"
    )
    return re.sub(r"\s+", " ", texto_limpio).strip()


def detectar_palabra_prohibida(texto):
    normalizado = normalizar_texto(texto)
    if not normalizado:
        return None

    for prohibida in PALABRAS_PROHIBIDAS:
        if " " not in prohibida:
            patron = r"(?<![a-z0-9_])" + re.escape(prohibida) + r"(?![a-z0-9_])"
            if re.search(patron, normalizado):
                return prohibida
        else:
            if prohibida in normalizado:
                return prohibida

    return None


def formatear_mencion_html(user):
    nombre = escape(user.first_name or "Usuario")
    return f'<a href="tg://user?id={user.id}">{nombre}</a>'


def formatear_baneado_por(user):
    nombre = user.first_name or "Administrador"
    if user.username:
        return f"{nombre} (@{user.username})"
    return nombre


# ============================================================
# FECHA UTC
# ============================================================

def fecha_actual():
    return (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


# ============================================================
# BUSCAR USUARIO EN API
# ============================================================

def buscar_usuario_api(telegram_id):
    try:
        response = requests.get(
            API_USERS,
            params={
                "buscar": str(telegram_id)
            },
            timeout=15
        )

        if response.status_code != 200:
            return None

        data = response.json()
        usuarios = data.get("usuarios", [])

        for usuario in usuarios:
            if str(usuario.get("telegramId")) == str(telegram_id):
                return usuario

        return None

    except Exception as error:
        print("❌ Error buscando usuario:", error)
        return None


# ============================================================
# REGISTRAR USUARIO SI NO EXISTE
# ============================================================

def registrar_usuario_api(
    telegram_id,
    nombre,
    username
):
    try:
        ahora = fecha_actual()

        payload = {
            "telegramId": int(telegram_id),
            "botBloqueado": False,
            "fechaBloqueo": None,
            "fechaRegistro": ahora,
            "nombre": nombre or "Sin nombre",
            "username": username or "",
            "ultimaActividad": ahora,
            "ultimaActualizacion": ahora
        }

        response = requests.post(
            API_USERS,
            json=payload,
            timeout=15
        )

        if response.status_code in [200, 201, 409]:
            return True

        return False

    except Exception as error:
        print("❌ Error registrando usuario:", error)
        return False


# ============================================================
# ASEGURAR QUE EXISTA EN /API/USERS
# ============================================================

def asegurar_usuario_api(
    telegram_id,
    nombre,
    username
):
    usuario = buscar_usuario_api(telegram_id)

    if usuario:
        return True

    return registrar_usuario_api(
        telegram_id=telegram_id,
        nombre=nombre,
        username=username
    )


# ============================================================
# BANEAR EN API
# ============================================================

def consultar_bloqueo_api(telegram_id):
    """Busca el registro en la lista paginada. Lanza un error si la consulta es incompleta."""
    pagina = 1
    vistos = set()
    paginacion = None
    registro = None
    while True:
        respuesta = requests.get(API_BANEADOS, params={"page": pagina}, timeout=(4, 8))
        respuesta.raise_for_status()
        datos = respuesta.json()
        if not isinstance(datos, dict) or datos.get("success") is not True:
            raise ValueError("Respuesta inválida de la API de baneados")

        total = datos.get("total")
        paginas = datos.get("pages")
        baneados = datos.get("baneados")
        if (
            type(total) is not int or total < 0
            or type(paginas) is not int or paginas < 0
            or (total > 0 and paginas < pagina)
            or datos.get("page") != pagina or not isinstance(baneados, list)
            or (paginacion is not None and paginacion != (total, paginas))
        ):
            raise ValueError("Paginación inválida o modificada durante la consulta")
        paginacion = (total, paginas)

        for item in baneados:
            if not isinstance(item, dict):
                raise ValueError("Registro de bloqueo inválido")
            uid = item.get("telegramId")
            if type(uid) is not int and not (
                isinstance(uid, str) and uid.isascii() and uid.isdecimal()
            ):
                raise ValueError("telegramId inválido")
            uid = int(uid)
            if uid <= 0 or uid in vistos or type(item.get("botBloqueado")) is not bool:
                raise ValueError("Registro de bloqueo inválido o repetido")
            vistos.add(uid)
            if uid == telegram_id:
                registro = item

        if pagina >= paginas:
            if len(vistos) != total:
                raise ValueError("La lista de baneados está incompleta")
            return registro
        pagina += 1


def banear_usuario_api(
    telegram_id,
    baneado_por,
    motivo
):
    try:
        payload = {
            "telegramId": int(telegram_id),
            "baneadoPor": baneado_por,
            "motivoBloqueo": motivo
        }

        response = requests.post(
            API_BANEADOS,
            json=payload,
            timeout=15
        )

        print("🚫 API BANEADOS:", response.status_code, response.text[:300])

        if response.status_code in [200, 201]:
            try:
                return True, response.json()
            except Exception:
                return True, {}

        return False, {
            "status": response.status_code,
            "error": response.text
        }

    except Exception as error:
        print("❌ ERROR API BANEADOS:", error)
        return False, {
            "error": str(error)
        }


# ============================================================
# PROCESO CENTRAL DE MODERACIÓN (AVISO 1 / BANEO 2)
# ============================================================

def procesar_infraccion_palabra(bot, message, palabra_detectada):
    usuario = message.from_user
    usuario_id = usuario.id
    chat_id = message.chat.id

    if es_admin_o_staff(bot, chat_id, usuario_id):
        registrar_mensaje_admin(chat_id, message.message_id)
        return

    nombre_usuario = usuario.first_name or "Sin nombre"
    username_usuario = usuario.username or ""
    mencion_html = formatear_mencion_html(usuario)
    nombre_grupo = escape(message.chat.title or "Grupo")
    motivo = f"Palabra/comando prohibido: {palabra_detectada}"

    numero_aviso = sumar_aviso_memoria(chat_id, usuario_id)

    try:
        bot.delete_message(chat_id=chat_id, message_id=message.message_id)
    except Exception as err_del:
        print("⚠️ No pude borrar mensaje infractor:", err_del)

    # ----------------------------------------------------
    # 1ER AVISO: aviso al DM/privado + aviso en grupo
    # ----------------------------------------------------
    if numero_aviso == 1:
        texto_aviso = (
            "⚠️ <b>AVISO (1/2):</b> Esa palabra o comando no está permitido en el grupo "
            f"(<code>{escape(palabra_detectada)}</code>). "
            "Si lo vuelves a hacer por segunda vez, se borrarán tus mensajes, "
            "serás expulsado del grupo y baneado en la API."
        )

        try:
            bot.send_message(
                chat_id=usuario_id,
                text=(
                    f"{texto_aviso}\n\n"
                    f"🏠 <b>Grupo:</b> {nombre_grupo}"
                )
            )
        except Exception as err_dm:
            print(f"ℹ️ No pude enviar DM de aviso a {usuario_id}: {err_dm}")

        try:
            bot.send_message(
                chat_id=chat_id,
                text=f"⚠️ {mencion_html} — {texto_aviso}"
            )
        except Exception as err_grp:
            print("⚠️ No pude enviar aviso en grupo:", err_grp)

        return

    # ----------------------------------------------------
    # 2DO INTENTO: borrar todos sus mensajes + expulsar + banear en API
    # ----------------------------------------------------
    mensajes_borrados = borrar_todo_contenido_usuario(
        bot=bot,
        chat_id=chat_id,
        user_id=usuario_id,
        mensaje_actual_id=message.message_id
    )

    expulsado_ok = False
    try:
        bot.ban_chat_member(
            chat_id=chat_id,
            user_id=usuario_id
        )
        expulsado_ok = True
    except Exception as err_ban:
        print("❌ Error expulsando/baneando en Telegram:", err_ban)

    asegurar_usuario_api(
        telegram_id=usuario_id,
        nombre=nombre_usuario,
        username=username_usuario
    )

    api_ok, _ = banear_usuario_api(
        telegram_id=usuario_id,
        baneado_por="AutoModerador (2do aviso)",
        motivo=f"2do aviso - {motivo}"
    )

    limpiar_estado_usuario_memoria(chat_id, usuario_id)

    texto_ban_final = (
        "🚫 <b>EXPULSADO Y BANEADO (2/2):</b> Volviste a usar una palabra o comando prohibido "
        f"(<code>{escape(palabra_detectada)}</code>). Tus mensajes fueron eliminados, "
        "fuiste expulsado del grupo y registrado en la lista de baneados."
    )

    try:
        bot.send_message(
            chat_id=usuario_id,
            text=(
                f"{texto_ban_final}\n\n"
                f"🏠 <b>Grupo:</b> {nombre_grupo}"
            )
        )
    except Exception:
        pass

    try:
        bot.send_message(
            chat_id=chat_id,
            text=f"🚫 {mencion_html} — {texto_ban_final}"
        )
    except Exception:
        pass

    try:
        bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "🔨 <b>BANEO AUTOMÁTICO POR 2DO AVISO</b>\n\n"
                f"👤 <b>Usuario:</b> {escape(nombre_usuario)} "
                f"({('@' + escape(username_usuario)) if username_usuario else 'Sin username'})\n"
                f"🆔 <b>ID:</b> <code>{usuario_id}</code>\n"
                f"🏠 <b>Grupo:</b> {nombre_grupo} (<code>{chat_id}</code>)\n"
                f"🛑 <b>Detectado:</b> <code>{escape(palabra_detectada)}</code>\n"
                f"🗑 <b>Mensajes borrados:</b> {mensajes_borrados}\n"
                f"🔨 <b>Expulsado Telegram:</b> {'✅' if expulsado_ok else '❌'}\n"
                f"🌐 <b>API baneados:</b> {'✅' if api_ok else '⚠️'}"
            )
        )
    except Exception:
        pass


# ============================================================
# EJECUTOR DIRECTO DE /BLOCK Y /BLOQ
# ============================================================

def ejecutar_comando_block(bot, message):
    chat_id = message.chat.id
    ejecutor = message.from_user

    print(
        f"📥 CMD {message.text} recibido | chat={chat_id} | "
        f"user={ejecutor.id} | reply={bool(message.reply_to_message)}"
    )

    if es_admin_o_staff(bot, chat_id, ejecutor.id):
        registrar_mensaje_admin(chat_id, message.message_id)

    if getattr(message, "sender_chat", None) or not es_admin_bot(ejecutor.id):
        evaluar_y_limpiar_spam_comando(bot, message)
        return

    if (
        not message.reply_to_message or not message.reply_to_message.from_user
        or getattr(message.reply_to_message, "sender_chat", None)
    ):
        bot.reply_to(
            message,
            "⚠️ <b>Uso correcto:</b>\n"
            "Responde al mensaje, sticker, foto o video de la persona y escribe <code>/block</code> o <code>/bloq</code>."
        )
        return

    mensaje_objetivo = message.reply_to_message
    usuario_objetivo = mensaje_objetivo.from_user
    usuario_id = usuario_objetivo.id

    if es_admin_o_staff(bot, chat_id, usuario_id):
        registrar_mensaje_admin(chat_id, mensaje_objetivo.message_id)
        bot.reply_to(
            message,
            f"❌ <b>{escape(usuario_objetivo.first_name or 'Este usuario')}</b> es administrador del grupo/bot y no puede ser bloqueado."
        )
        return

    partes_cmd = (message.text or "").split(maxsplit=1)
    motivo = (
        partes_cmd[1].strip()
        if len(partes_cmd) > 1 and partes_cmd[1].strip()
        else "Bloqueado por administración"
    )

    # Telegram puede revocar el historial del usuario sin depender del índice local.
    expulsado_ok = False
    error_telegram = ""
    try:
        expulsado_ok = bot.ban_chat_member(
            chat_id=chat_id,
            user_id=usuario_id,
            revoke_messages=True
        ) is True
        if not expulsado_ok:
            error_telegram = "Telegram no confirmó la operación"
    except Exception as err_ban:
        error_telegram = str(err_ban)
        print("❌ ERROR EN /BLOCK TELEGRAM:", type(err_ban).__name__)

    # 3. Asegurar usuario en /api/users y banear en /api/baneados
    nombre_usuario = usuario_objetivo.first_name or "Sin nombre"
    username_usuario = usuario_objetivo.username or ""
    baneado_por = formatear_baneado_por(ejecutor)

    asegurar_usuario_api(
        telegram_id=usuario_id,
        nombre=nombre_usuario,
        username=username_usuario
    )

    banear_usuario_api(
        telegram_id=usuario_id,
        baneado_por=baneado_por,
        motivo=motivo
    )

    try:
        registro = consultar_bloqueo_api(usuario_id)
        api_ok = bool(registro and registro["botBloqueado"])
    except (requests.RequestException, ValueError) as error_api:
        print("⚠️ No se pudo verificar /BLOCK en la API:", type(error_api).__name__)
        api_ok = False

    if expulsado_ok:
        limpiar_estado_usuario_memoria(chat_id, usuario_id)
        estado_telegram = "✅ Baneo confirmado con eliminación del historial del usuario solicitada a Telegram."
    else:
        estado_telegram = (
            "⚠️ Telegram no confirmó el baneo ni el borrado completo. "
            "Se intentó borrar el contenido identificado; puede quedar historial."
        )
        try:
            borrar_todo_contenido_usuario(
                bot=bot,
                chat_id=chat_id,
                user_id=usuario_id,
                mensaje_actual_id=mensaje_objetivo.message_id,
                proteger_message_id=message.message_id
            )
        except Exception as error_borrado:
            print("⚠️ Error en la limpieza de respaldo /BLOCK:", type(error_borrado).__name__)
            estado_telegram = "⚠️ Telegram no confirmó el baneo y la limpieza de respaldo falló."

    nombre_grupo = escape(message.chat.title or "Grupo")
    mencion_html = formatear_mencion_html(usuario_objetivo)
    username_texto = f"@{escape(username_usuario)}" if username_usuario else "Sin username"
    estado_api = "✅ Bloqueo confirmado" if api_ok else "⚠️ Bloqueo sin confirmar"

    bot.reply_to(
        message,
        f"👤 {mencion_html}\n"
        f"<b>Telegram</b> · {estado_telegram}\n"
        f"<b>API baneados</b> · {estado_api}"
    )

    try:
        detalle_error = (
            f"\n⚠️ <b>Error TG:</b> <code>{escape(error_telegram[:120])}</code>"
            if error_telegram
            else ""
        )
        bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "🚫 <b>RESULTADO DE /BLOQ</b>\n\n"
                f"👤 <b>Nombre:</b> {escape(nombre_usuario)}\n"
                f"📱 <b>Usuario:</b> {username_texto}\n"
                f"🆔 <b>ID:</b> <code>{usuario_id}</code>\n"
                f"🏠 <b>Grupo:</b> {nombre_grupo} (<code>{chat_id}</code>)\n\n"
                f"🔨 <b>Telegram:</b> {estado_telegram}\n"
                f"🌐 <b>API baneados:</b> {estado_api}\n"
                f"🛡 <b>Ejecutado por:</b> {escape(baneado_por)} (<code>{ejecutor.id}</code>)\n"
                f"📝 <b>Motivo:</b> {escape(motivo)}"
                f"{detalle_error}"
            )
        )
    except Exception:
        pass


# ============================================================
# REGISTRAR MÓDULO
# ============================================================

def ejecutar_comando_unbloq(bot, message):
    ejecutor = message.from_user
    if not ejecutor or getattr(message, "sender_chat", None) or not es_admin_bot(ejecutor.id):
        bot.reply_to(message, "⛔ Solo los administradores autorizados pueden usar /unbloq.")
        return

    registrar_mensaje_admin(message.chat.id, message.message_id)
    partes = (message.text or "").split()
    respuesta = message.reply_to_message
    objetivo = getattr(respuesta, "from_user", None)
    if len(partes) == 1 and objetivo and not getattr(respuesta, "sender_chat", None):
        usuario_id = objetivo.id
    elif len(partes) == 2 and partes[1].isascii() and partes[1].isdecimal() and len(partes[1]) <= 16:
        usuario_id = int(partes[1])
        if respuesta and (not objetivo or getattr(respuesta, "sender_chat", None) or objetivo.id != usuario_id):
            usuario_id = 0
    else:
        usuario_id = 0

    if not 0 < usuario_id < 2**52:
        bot.reply_to(
            message, "⚠️ Usa <code>/unbloq ID</code> o responde al mensaje del usuario con <code>/unbloq</code>."
        )
        return

    try:
        registro = consultar_bloqueo_api(usuario_id)
    except (requests.RequestException, ValueError):
        bot.reply_to(message, "⚠️ No se pudo verificar el bloqueo en la API. Inténtalo de nuevo.")
        return

    if not registro or not registro["botBloqueado"]:
        bot.reply_to(message, "ℹ️ El usuario no tiene un bloqueo activo en la aplicación.")
        return

    motivo = registro.get("motivoBloqueo")
    fecha = registro.get("fechaBloqueo")
    # La API no indica gravedad. Solo el motivo estándar del bloqueo administrativo
    # se reconoce como apto para desbloqueo directo; los demás requieren revisión.
    if motivo != "Bloqueado por administración" or not isinstance(fecha, str) or not fecha.strip():
        bot.reply_to(message, "🛡 Este bloqueo requiere una revisión autorizada.")
        return

    try:
        cambio = requests.delete(API_BANEADOS, json={"telegramId": usuario_id}, timeout=(4, 8))
        cambio.raise_for_status()
        if cambio.status_code != 204:
            datos = cambio.json()
            if not isinstance(datos, dict) or datos.get("success") is not True:
                raise ValueError("La API no confirmó el desbloqueo")

        registro = consultar_bloqueo_api(usuario_id)
        if registro and registro["botBloqueado"]:
            raise ValueError("El bloqueo sigue activo en la API")
    except (requests.RequestException, ValueError):
        bot.reply_to(message, "⚠️ No se pudo confirmar el desbloqueo en la API. Revisa su estado antes de repetirlo.")
        return

    try:
        resultado = bot.unban_chat_member(message.chat.id, usuario_id, only_if_banned=True)
        if resultado is not True:
            raise ValueError("Telegram no confirmó el desbloqueo")
    except Exception:
        bot.reply_to(message, "⚠️ El desbloqueo quedó confirmado en la aplicación. Revisa el bloqueo del grupo en Telegram.")
        return

    bot.reply_to(message, f"✅ Usuario <code>{usuario_id}</code> desbloqueado en la aplicación y en este grupo.")


def registrar_reportes(bot):
    print(f"✅ Módulo reportes.py cargado | Grupo principal: {GRUPO_PRINCIPAL_ID}")

    # ========================================================
    # /MIID
    # ========================================================

    @bot.message_handler(commands=["miid"])
    def comando_miid(message):
        if message.chat and message.chat.type in ["group", "supergroup"]:
            if es_admin_o_staff(bot, message.chat.id, message.from_user.id):
                registrar_mensaje_admin(message.chat.id, message.message_id)
            else:
                if evaluar_y_limpiar_spam_comando(bot, message):
                    bot.send_message(message.chat.id, "⏳ Demasiados comandos repetidos. Espera unos segundos.")
                    return

        bot.reply_to(
            message,
            "🆔 <b>Tu ID:</b>\n\n"
            f"<code>{message.from_user.id}</code>"
        )


    # ========================================================
    # GESTIÓN DE ADMINS DEL BOT EN JSON (/addadmin, /deladmin, /admins)
    # ========================================================

    @bot.message_handler(commands=["addadmin"])
    def comando_addadmin(message):
        if message.chat and message.chat.type in ["group", "supergroup"]:
            if es_admin_o_staff(bot, message.chat.id, message.from_user.id):
                registrar_mensaje_admin(message.chat.id, message.message_id)

        if int(message.from_user.id) != int(ADMIN_ID):
            return

        nuevo_id = None

        if message.reply_to_message and message.reply_to_message.from_user:
            nuevo_id = message.reply_to_message.from_user.id
        else:
            partes = (message.text or "").split()
            if len(partes) >= 2 and partes[1].isdigit():
                nuevo_id = int(partes[1])

        if not nuevo_id:
            bot.reply_to(
                message,
                "⚠️ <b>Uso correcto de /addadmin:</b>\n"
                "• Escribe: <code>/addadmin 123456789</code>\n"
                "• O responde a un mensaje con <code>/addadmin</code>"
            )
            return

        agregado = agregar_admin_json(nuevo_id)
        if agregado:
            bot.reply_to(
                message,
                f"✅ <b>Admin agregado a la base JSON:</b>\n"
                f"🆔 ID: <code>{nuevo_id}</code>\n"
                f"🔐 Ya puede usar <code>/block</code> y <code>/bloq</code> en el grupo."
            )
        else:
            bot.reply_to(
                message,
                f"ℹ️ El ID <code>{nuevo_id}</code> ya estaba registrado como admin."
            )


    @bot.message_handler(commands=["deladmin"])
    def comando_deladmin(message):
        if message.chat and message.chat.type in ["group", "supergroup"]:
            if es_admin_o_staff(bot, message.chat.id, message.from_user.id):
                registrar_mensaje_admin(message.chat.id, message.message_id)

        if int(message.from_user.id) != int(ADMIN_ID):
            return

        objetivo_id = None

        if message.reply_to_message and message.reply_to_message.from_user:
            objetivo_id = message.reply_to_message.from_user.id
        else:
            partes = (message.text or "").split()
            if len(partes) >= 2 and partes[1].isdigit():
                objetivo_id = int(partes[1])

        if not objetivo_id:
            bot.reply_to(
                message,
                "⚠️ <b>Uso correcto de /deladmin:</b>\n"
                "• Escribe: <code>/deladmin 123456789</code>\n"
                "• O responde a un mensaje con <code>/deladmin</code>"
            )
            return

        if int(objetivo_id) == int(ADMIN_ID):
            bot.reply_to(message, "❌ No puedes eliminar al administrador principal.")
            return

        eliminado = eliminar_admin_json(objetivo_id)
        if eliminado:
            bot.reply_to(
                message,
                f"🗑 <b>Admin eliminado del JSON:</b>\n"
                f"🆔 ID: <code>{objetivo_id}</code>"
            )
        else:
            bot.reply_to(
                message,
                f"ℹ️ El ID <code>{objetivo_id}</code> no estaba en la lista de admins."
            )


    @bot.message_handler(commands=["admins"])
    def comando_listar_admins(message):
        if message.chat and message.chat.type in ["group", "supergroup"]:
            if es_admin_o_staff(bot, message.chat.id, message.from_user.id):
                registrar_mensaje_admin(message.chat.id, message.message_id)

        if not es_admin_bot(message.from_user.id):
            return

        lista = cargar_admins_json()
        lineas = []
        for uid in lista:
            etiqueta = " 👑 (Principal)" if int(uid) == int(ADMIN_ID) else ""
            lineas.append(f"• <code>{uid}</code>{etiqueta}")

        bot.reply_to(
            message,
            "🛡 <b>ADMINISTRADORES AUTORIZADOS (JSON):</b>\n\n"
            + "\n".join(lineas)
        )


    # ========================================================
    # /PRIVADO (BLOQUEADO COMO COMANDO DIRECTO PARA NO-ADMINS)
    # ========================================================

    @bot.message_handler(
        commands=["privado"],
        func=lambda message: (
            message.chat
            and message.chat.type in ["group", "supergroup"]
            and message.from_user
            and not message.from_user.is_bot
        )
    )
    def comando_privado_bloqueado(message):
        if es_admin_o_staff(bot, message.chat.id, message.from_user.id):
            registrar_mensaje_admin(message.chat.id, message.message_id)
            return

        registrar_mensaje_memoria(message.chat.id, message.from_user.id, message.message_id)
        procesar_infraccion_palabra(bot, message, "/privado")


    # ========================================================
    # /BLOCK Y /BLOQ (FUNCIONA EN -1004375169075 Y CUALQUIER SUPERGRUPO)
    # ========================================================

    @bot.message_handler(
        commands=["block", "bloq"],
        func=lambda message: (
            message.chat
            and (
                int(message.chat.id) == int(GRUPO_PRINCIPAL_ID)
                or message.chat.type in ["group", "supergroup"]
            )
            and message.from_user
        )
    )
    def handler_block_y_bloq(message):
        ejecutar_comando_block(bot, message)

    @bot.message_handler(commands=["unbloq"], chat_types=["group", "supergroup"])
    def handler_unbloq(message):
        ejecutar_comando_unbloq(bot, message)


    # ========================================================
    # /REPORTAR
    # ========================================================

    @bot.message_handler(
        commands=[
            "reportar",
            "reporte"
        ]
    )
    def comando_reportar(message):
        if message.chat and message.chat.type in ["group", "supergroup"]:
            if es_admin_o_staff(bot, message.chat.id, message.from_user.id):
                registrar_mensaje_admin(message.chat.id, message.message_id)
            else:
                if evaluar_y_limpiar_spam_comando(bot, message):
                    bot.send_message(message.chat.id, "⏳ Demasiados comandos repetidos. Espera unos segundos.")
                    return

        if not message.reply_to_message:
            bot.reply_to(
                message,
                "⚠️ <b>Debes responder al contenido que quieres reportar.</b>\n\n"
                "Responde al video, foto, audio o mensaje y escribe:\n"
                "<code>/reportar</code>"
            )
            return

        mensaje_reportado = message.reply_to_message
        usuario_reportado = mensaje_reportado.from_user

        if not usuario_reportado:
            bot.reply_to(
                message,
                "❌ No pude identificar quién envió ese contenido."
            )
            return

        chat_origen = message.chat.id
        mensaje_original_id = mensaje_reportado.message_id
        usuario_reportado_id = usuario_reportado.id
        reportador_id = message.from_user.id

        if usuario_reportado_id == reportador_id:
            bot.reply_to(
                message,
                "⚠️ No puedes reportar tu propio contenido."
            )
            return

        if es_admin_o_staff(bot, chat_origen, usuario_reportado_id):
            registrar_mensaje_admin(chat_origen, mensaje_original_id)
            bot.reply_to(
                message,
                "❌ No puedes reportar contenido de un administrador."
            )
            return

        try:
            contenido_privado = bot.forward_message(
                chat_id=ADMIN_ID,
                from_chat_id=chat_origen,
                message_id=mensaje_original_id
            )
        except Exception as error_forward:
            print("⚠️ Forward falló:", error_forward)
            try:
                contenido_privado = bot.copy_message(
                    chat_id=ADMIN_ID,
                    from_chat_id=chat_origen,
                    message_id=mensaje_original_id
                )
            except Exception as error_copy:
                print("❌ Copy también falló:", error_copy)
                bot.reply_to(
                    message,
                    "❌ No pude enviar el contenido al administrador."
                )
                return

        nombre_reportado = escape(usuario_reportado.first_name or "Sin nombre")
        username_reportado = (
            f"@{escape(usuario_reportado.username)}"
            if usuario_reportado.username
            else "Sin username"
        )

        nombre_reportador = escape(message.from_user.first_name or "Sin nombre")
        username_reportador = (
            f"@{escape(message.from_user.username)}"
            if message.from_user.username
            else "Sin username"
        )

        nombre_grupo = escape(message.chat.title or "Grupo")

        markup = types.InlineKeyboardMarkup(row_width=2)

        btn_banear = types.InlineKeyboardButton(
            "🔨 Banear",
            callback_data=(
                f"rban:"
                f"{chat_origen}:"
                f"{usuario_reportado_id}:"
                f"{mensaje_original_id}"
            )
        )

        btn_mutear = types.InlineKeyboardButton(
            "🔇 Mutear",
            callback_data=(
                f"rmute:"
                f"{chat_origen}:"
                f"{usuario_reportado_id}:"
                f"{mensaje_original_id}"
            )
        )

        markup.add(btn_banear, btn_mutear)

        texto = (
            "🚨 <b>NUEVO REPORTE</b>\n\n"
            "👤 <b>USUARIO REPORTADO</b>\n"
            f"├ Nombre: {nombre_reportado}\n"
            f"├ Usuario: {username_reportado}\n"
            f"└ ID: <code>{usuario_reportado_id}</code>\n\n"
            "📢 <b>REPORTADO POR</b>\n"
            f"├ Nombre: {nombre_reportador}\n"
            f"├ Usuario: {username_reportador}\n"
            f"└ ID: <code>{reportador_id}</code>\n\n"
            "🏠 <b>GRUPO</b>\n"
            f"├ Nombre: {nombre_grupo}\n"
            f"└ ID: <code>{chat_origen}</code>\n\n"
            "⚠️ <b>El contenido todavía NO fue eliminado.</b>\n\n"
            "👇 Selecciona una acción:"
        )

        bot.send_message(
            chat_id=ADMIN_ID,
            text=texto,
            reply_to_message_id=contenido_privado.message_id,
            reply_markup=markup
        )

        bot.reply_to(
            message,
            "✅ <b>Reporte enviado.</b>\n\n"
            "El administrador revisará el contenido."
        )


    # ========================================================
    # 🔨 BOTÓN BANEAR
    # ========================================================

    @bot.callback_query_handler(
        func=lambda call: (
            call.data
            and call.data.startswith("rban:")
        )
    )
    @proteger_callback(bot)
    def callback_banear(call):
        if not es_admin_bot(call.from_user.id):
            bot.answer_callback_query(
                call.id,
                "❌ No tienes permiso.",
                show_alert=True
            )
            return

        try:
            partes = call.data.split(":")
            chat_origen = int(partes[1])
            usuario_id = int(partes[2])
            mensaje_id = int(partes[3])
        except Exception:
            bot.answer_callback_query(
                call.id,
                "❌ Datos inválidos.",
                show_alert=True
            )
            return

        if es_admin_o_staff(bot, chat_origen, usuario_id):
            bot.answer_callback_query(
                call.id,
                "❌ No puedes banear a un administrador.",
                show_alert=True
            )
            return

        nombre_usuario = "Sin nombre"
        username_usuario = ""

        try:
            miembro = bot.get_chat_member(chat_origen, usuario_id)
            usuario_telegram = miembro.user
            nombre_usuario = usuario_telegram.first_name or "Sin nombre"
            username_usuario = usuario_telegram.username or ""
        except Exception as error:
            print("⚠️ No pude obtener datos Telegram:", error)

        try:
            bot.ban_chat_member(
                chat_id=chat_origen,
                user_id=usuario_id
            )
        except Exception as error:
            print("❌ ERROR BANEANDO:", error)
            bot.answer_callback_query(
                call.id,
                (
                    "❌ No pude banear al usuario.\n"
                    f"{str(error)[:150]}"
                ),
                show_alert=True
            )
            return

        mensajes_borrados = borrar_todo_contenido_usuario(
            bot=bot,
            chat_id=chat_origen,
            user_id=usuario_id,
            mensaje_actual_id=mensaje_id
        )

        usuario_api_ok = asegurar_usuario_api(
            telegram_id=usuario_id,
            nombre=nombre_usuario,
            username=username_usuario
        )

        baneado_por = formatear_baneado_por(call.from_user)
        api_baneado = False
        api_respuesta = {}

        if usuario_api_ok:
            api_baneado, api_respuesta = banear_usuario_api(
                telegram_id=usuario_id,
                baneado_por=baneado_por,
                motivo="Contenido reportado"
            )
        else:
            print("❌ No se pudo asegurar usuario en API USERS.")

        limpiar_estado_usuario_memoria(chat_origen, usuario_id)

        navegacion(bot).desactivar(call.message.chat.id, call.message.message_id)

        estado_contenido = (
            f"✅ {mensajes_borrados} borrado(s)"
            if mensajes_borrados > 0
            else "⚠️ No eliminado"
        )

        estado_api = "✅ Baneado" if api_baneado else "⚠️ Error"
        username_texto = f"@{escape(username_usuario)}" if username_usuario else "Sin username"

        resultado = (
            "🚫 <b>USUARIO BANEADO</b>\n\n"
            f"👤 <b>Nombre:</b> {escape(nombre_usuario)}\n"
            f"📱 <b>Usuario:</b> {username_texto}\n"
            f"🆔 <b>ID:</b> <code>{usuario_id}</code>\n\n"
            "🔨 <b>Telegram:</b> ✅ Baneado\n"
            f"🗑 <b>Contenido:</b> {estado_contenido}\n"
            f"🌐 <b>API baneados:</b> {estado_api}\n\n"
            f"🛡 <b>Baneado por:</b> {escape(baneado_por)}\n"
            "📝 <b>Motivo:</b> Contenido reportado"
        )

        bot.send_message(ADMIN_ID, resultado)

        if api_baneado:
            bot.answer_callback_query(
                call.id,
                "✅ Usuario baneado correctamente.",
                show_alert=True
            )
        else:
            error_api = (
                api_respuesta.get("error", "")
                if isinstance(api_respuesta, dict)
                else ""
            )
            print("❌ ERROR FINAL API:", error_api)
            bot.answer_callback_query(
                call.id,
                "⚠️ Baneado en Telegram, pero la API respondió con error.",
                show_alert=True
            )


    # ========================================================
    # 🔇 BOTÓN MUTEAR
    # ========================================================

    @bot.callback_query_handler(
        func=lambda call: (
            call.data
            and call.data.startswith("rmute:")
        )
    )
    @proteger_callback(bot)
    def callback_mutear(call):
        if not es_admin_bot(call.from_user.id):
            bot.answer_callback_query(
                call.id,
                "❌ No tienes permiso.",
                show_alert=True
            )
            return

        try:
            partes = call.data.split(":")
            chat_origen = int(partes[1])
            usuario_id = int(partes[2])
        except Exception:
            bot.answer_callback_query(
                call.id,
                "❌ Datos inválidos.",
                show_alert=True
            )
            return

        if es_admin_o_staff(bot, chat_origen, usuario_id):
            bot.answer_callback_query(
                call.id,
                "❌ No puedes mutear a un administrador.",
                show_alert=True
            )
            return

        permisos = types.ChatPermissions(
            can_send_messages=False,
            can_send_audios=False,
            can_send_documents=False,
            can_send_photos=False,
            can_send_videos=False,
            can_send_video_notes=False,
            can_send_voice_notes=False,
            can_send_polls=False,
            can_send_other_messages=False,
            can_add_web_page_previews=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False
        )

        try:
            bot.restrict_chat_member(
                chat_id=chat_origen,
                user_id=usuario_id,
                permissions=permisos
            )
        except Exception as error:
            print("❌ ERROR MUTEANDO:", error)
            bot.answer_callback_query(
                call.id,
                (
                    "❌ No pude mutear.\n"
                    f"{str(error)[:140]}"
                ),
                show_alert=True
            )
            return

        navegacion(bot).desactivar(call.message.chat.id, call.message.message_id)

        bot.answer_callback_query(
            call.id,
            "🔇 Usuario muteado en el grupo.",
            show_alert=True
        )

        bot.send_message(
            ADMIN_ID,
            (
                "🔇 <b>USUARIO MUTEADO</b>\n\n"
                f"👤 ID: <code>{usuario_id}</code>\n\n"
                "✅ Ya no puede enviar mensajes "
                "ni contenido en el grupo.\n\n"
                "📸 El contenido reportado "
                "<b>NO fue eliminado</b>.\n\n"
                "🌐 La API de baneados "
                "<b>NO fue modificada</b>."
            )
        )


    # ========================================================
    # 🔍 ANTI-SPAM DE CUALQUIER OTRO COMANDO (/comando) EN EL GRUPO
    # ========================================================

    @bot.message_handler(
        func=lambda message: (
            message.chat
            and message.chat.type in ["group", "supergroup"]
            and message.from_user
            and not message.from_user.is_bot
            and bool(message.text and message.text.strip().startswith("/"))
        ),
        content_types=["text"]
    )
    def controlar_spam_comandos_grupo(message):
        evaluar_y_limpiar_spam_comando(bot, message)


    # ========================================================
    # ⚠️ FILTRO: 1ER AVISO -> AL 2DO INTENTO BORRA TODO, EXPULSA Y BANEA EN API
    # ========================================================

    @bot.message_handler(
        func=lambda message: (
            message.chat
            and message.chat.type in ["group", "supergroup"]
            and message.from_user
            and not message.from_user.is_bot
            and not (message.text and message.text.strip().startswith("/"))
        ),
        content_types=[
            "text",
            "caption",
            "photo",
            "video",
            "document",
            "audio",
            "voice",
            "animation",
            "sticker"
        ]
    )
    def moderar_palabras_prohibidas(message):
        usuario = message.from_user
        usuario_id = usuario.id
        chat_id = message.chat.id

        if es_admin_o_staff(bot, chat_id, usuario_id):
            registrar_mensaje_admin(chat_id, message.message_id)
            return

        registrar_mensaje_memoria(chat_id, usuario_id, message.message_id)

        texto_analizar = message.text or message.caption or ""
        palabra_detectada = detectar_palabra_prohibida(texto_analizar)

        if not palabra_detectada:
            return

        procesar_infraccion_palabra(bot, message, palabra_detectada)
