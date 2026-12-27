"""Renderizado y protección de las interfaces inline del bot."""

from collections import OrderedDict
from functools import wraps
import logging
from threading import Lock, RLock
from time import monotonic
from weakref import WeakValueDictionary
from main.despacho import comando_actual

import requests
from telebot import types
from telebot.apihelper import ApiException, ApiTelegramException

log = logging.getLogger(__name__)
_KEEP = object()
_LIMIT = 4096
_REPLACE_ERRORS = (
    "message to edit not found", "message can't be edited",
    "message can not be edited", "there is no text in the message to edit",
    "there is no media in the message to edit", "message identifier is not specified",
    "message_id_invalid",
)
_MEDIA_ERRORS = (
    "failed to get http url content", "wrong type of the web page content",
    "wrong file identifier/http url specified", "webpage_curl_failed",
    "webpage_media_empty", "photo_invalid_dimensions",
)


def navegacion(bot):
    # La instancia se inicializa al registrar los handlers, antes del polling.
    if not hasattr(bot, "navegacion"):
        bot.navegacion = Navegacion(bot)
    return bot.navegacion


def volver(markup=None, destino="volver_inicio", principal=False):
    if markup is None:
        markup = types.InlineKeyboardMarkup()
    markup.row(types.InlineKeyboardButton("⬅️ Volver", callback_data=destino))
    if principal and destino != "volver_inicio":
        markup.row(types.InlineKeyboardButton("🏠 Menú principal", callback_data="volver_inicio"))
    return markup


def responder(bot, call, texto=None, alerta=False):
    try:
        bot.answer_callback_query(call.id, text=texto, show_alert=alerta)
    except (ApiException, requests.RequestException) as exc:
        log.debug("No se pudo responder el callback: %s", type(exc).__name__)


def proteger_callback(bot):
    ui = navegacion(bot)

    def decorar(funcion):
        @wraps(funcion)
        def ejecutar(call):
            if not call.message:
                responder(bot, call, "Abre el menú en el chat con el bot.", True)
                return
            chat = call.message.chat.id
            clave = (chat, call.message.message_id)
            lock = ui._lock_para(ui.callback_locks, clave, Lock)
            if not lock.acquire(blocking=False):
                responder(bot, call)
                return
            try:
                with ui.lock:
                    estado = ui.vistas.get(clave)
                    caducado = clave in ui.reemplazos
                    if estado is not None:
                        caducado |= call.data not in estado["acciones"]
                    pulsacion = (clave, call.from_user.id, call.data)
                    ahora = monotonic()
                    repetida = ahora - ui.pulsaciones.get(pulsacion, -10) < 0.8
                    if not repetida and not caducado:
                        ui._guardar(ui.pulsaciones, pulsacion, ahora)
                if caducado:
                    responder(bot, call, "Este menú ya no está vigente. Escribe el comando nuevamente.", True)
                    return
                if repetida:
                    responder(bot, call)
                    return
                bot.cancelar_paso(chat, call.from_user.id)
                return funcion(call)
            finally:
                lock.release()
        return ejecutar
    return decorar


class Navegacion:
    def __init__(self, bot):
        self.bot = bot
        self.lock = RLock()
        self.render_locks = WeakValueDictionary()
        self.callback_locks = WeakValueDictionary()
        self.vistas = OrderedDict()
        self.entradas = OrderedDict()
        self.reemplazos = OrderedDict()
        self.pulsaciones = OrderedDict()
        self.archivos = OrderedDict()

    def _lock_para(self, cache, clave, fabrica):
        with self.lock:
            lock = cache.get(clave)
            if lock is None:
                lock = fabrica()
                cache[clave] = lock
            return lock

    @staticmethod
    def _guardar(cache, clave, valor):
        cache[clave] = valor
        cache.move_to_end(clave)
        if len(cache) > _LIMIT:
            cache.popitem(last=False)

    def mostrar(self, chat, texto, *, markup=None, foto=_KEEP, video=_KEEP,
                clave_media=None, origen=None, message_id=None, ambito=None,
                parse_mode="HTML"):
        """Edita una vista y devuelve el ID vigente, incluso tras recuperarla."""
        ctx = comando_actual(chat)
        nueva_entrada = bool(ctx and origen is None and message_id is None and ambito not in ctx["ambitos"])
        with self._lock_para(self.render_locks, chat, RLock):
            with self.lock:
                entrada_anterior = self.entradas.get((chat, ambito)) if nueva_entrada and ambito is not None else None
                if origen is not None:
                    message_id = origen.message_id
                elif message_id is None and ambito is not None and not nueva_entrada:
                    message_id = self.entradas.get((chat, ambito))
                clave = (chat, message_id)
                while self.reemplazos.get(clave) is not None:
                    clave = (chat, self.reemplazos[clave])
                anterior = self.vistas.get(clave)
                if clave in self.reemplazos and self.reemplazos[clave] is None:
                    clave = (chat, None)
            vigente = clave[1]
            if origen is not None and vigente != origen.message_id:
                origen = None

            tipo_anterior = anterior["tipo"] if anterior else getattr(origen, "content_type", None)
            if tipo_anterior not in ("photo", "video"):
                tipo_anterior = None
            tipo, archivo = tipo_anterior, None
            if foto is not _KEEP:
                tipo, archivo = ("photo", foto) if foto else (None, None)
            elif video is not _KEEP:
                tipo, archivo = ("video", video) if video else (None, None)
            media_anterior = anterior["media"] if anterior else None
            if archivo is None and tipo:
                archivo = anterior["archivo"] if anterior else None
                if archivo is None and origen is not None:
                    contenido = getattr(origen, tipo, None)
                    if contenido:
                        archivo = (contenido[-1] if tipo == "photo" else contenido).file_id
            media = clave_media if clave_media is not None else (
                media_anterior if foto is _KEEP and video is _KEEP else archivo
            )
            clave_archivo = (tipo, media) if tipo and isinstance(media, (str, tuple)) else None
            if clave_archivo:
                with self.lock:
                    archivo = self.archivos.get(clave_archivo, archivo)
            firma = markup.to_json() if markup is not None else None
            acciones = {
                boton.callback_data for fila in markup.keyboard for boton in fila
                if boton.callback_data
            } if markup is not None else set()
            estado = dict(tipo=tipo, archivo=archivo, media=media, texto=texto,
                          firma=firma, acciones=acciones, parse_mode=parse_mode)

            if vigente is not None:
                try:
                    resultado = self._editar(chat, vigente, estado, anterior, tipo_anterior, markup)
                except ApiTelegramException as error:
                    descripcion = error.description.lower()
                    if error.error_code == 400 and "message is not modified" in descripcion:
                        resultado = None
                    elif error.error_code == 400 and "caption is too long" in descripcion:
                        return self.mostrar(chat, texto, markup=markup, foto=None, origen=origen,
                                            message_id=vigente, ambito=ambito, parse_mode=parse_mode)
                    elif error.error_code == 400 and any(x in descripcion for x in _MEDIA_ERRORS):
                        with self.lock:
                            self.archivos.pop(clave_archivo, None)
                        if tipo_anterior == "photo" and tipo == "photo" and foto is not _KEEP:
                            return self.mostrar(chat, texto, markup=markup, origen=origen,
                                                message_id=vigente, ambito=ambito, parse_mode=parse_mode)
                        return self.mostrar(chat, texto, markup=markup, foto=None, origen=origen,
                                            message_id=vigente, ambito=ambito, parse_mode=parse_mode)
                    elif error.error_code == 400 and any(x in descripcion for x in _REPLACE_ERRORS):
                        resultado = self._enviar(chat, estado, markup)
                        self._retirar(chat, vigente)
                    else:
                        raise
                else:
                    if resultado is _KEEP:
                        resultado = self._enviar(chat, estado, markup)
                        self._retirar(chat, vigente)
            else:
                resultado = self._enviar(chat, estado, markup)

            nuevo = getattr(resultado, "message_id", vigente)
            if resultado is not None and estado["tipo"]:
                contenido = getattr(resultado, estado["tipo"], None)
                if contenido:
                    estado["archivo"] = (contenido[-1] if estado["tipo"] == "photo" else contenido).file_id

            with self.lock:
                if nueva_entrada and entrada_anterior is not None and entrada_anterior != nuevo:
                    antigua = (chat, entrada_anterior)
                    while self.reemplazos.get(antigua) is not None:
                        antigua = (chat, self.reemplazos[antigua])
                    if antigua[1] != nuevo:
                        self._guardar(self.reemplazos, antigua, None)
                        self.vistas.pop(antigua, None)
                if ctx is not None:
                    ctx["ambitos"].add(ambito)
                if vigente is not None and vigente != nuevo:
                    self._guardar(self.reemplazos, (chat, vigente), nuevo)
                    self.vistas.pop((chat, vigente), None)
                self._guardar(self.vistas, (chat, nuevo), estado)
                if clave_archivo and estado["tipo"] and isinstance(estado["archivo"], str):
                    self._guardar(self.archivos, clave_archivo, estado["archivo"])
                if ambito is not None:
                    self._guardar(self.entradas, (chat, ambito), nuevo)
            return nuevo

    def _editar(self, chat, message_id, estado, anterior, tipo_anterior, markup):
        tipo = estado["tipo"]
        texto = estado["texto"]
        formato = estado["parse_mode"]
        if tipo is None and tipo_anterior:
            # Telegram permite añadir medios a texto, pero no retirarlos mediante edición.
            return _KEEP
        params = dict(chat_id=chat, message_id=message_id, reply_markup=markup)
        if tipo and (tipo != tipo_anterior or (
            estado["archivo"] is not None and (
                not anterior and estado["media"] is not None
                or anterior and estado["media"] != anterior["media"]
            )
        )):
            clase = types.InputMediaPhoto if tipo == "photo" else types.InputMediaVideo
            opciones = {"supports_streaming": True} if tipo == "video" else {}
            return self.bot.edit_message_media(
                media=clase(estado["archivo"], caption=texto, parse_mode=formato, **opciones),
                **params,
            )
        if anterior and texto == anterior["texto"] and formato == anterior["parse_mode"]:
            if estado["firma"] != anterior["firma"]:
                return self.bot.edit_message_reply_markup(**params)
            return None
        if tipo:
            return self.bot.edit_message_caption(caption=texto, parse_mode=formato, **params)
        return self.bot.edit_message_text(texto, parse_mode=formato, **params)

    def _enviar(self, chat, estado, markup):
        tipo = estado["tipo"]
        archivo = estado["archivo"]
        opciones = dict(reply_markup=markup, parse_mode=estado["parse_mode"])
        if tipo and archivo is not None:
            if hasattr(archivo, "seek"):
                archivo.seek(0)
            enviar = self.bot.send_photo if tipo == "photo" else self.bot.send_video
            if tipo == "video":
                opciones["supports_streaming"] = True
            try:
                return enviar(chat, archivo, caption=estado["texto"], **opciones)
            except ApiTelegramException as error:
                if error.error_code != 400 or not any(x in error.description.lower() for x in (*_MEDIA_ERRORS, "caption is too long")):
                    raise
        opciones.pop("supports_streaming", None)
        estado.update(tipo=None, archivo=None, media=None)
        return self.bot.send_message(chat, estado["texto"], **opciones)

    def _retirar(self, chat, message_id):
        try:
            self.bot.delete_message(chat, message_id)
        except Exception:
            try:
                self.bot.edit_message_reply_markup(chat_id=chat, message_id=message_id)
            except Exception:
                log.debug("No se pudo retirar la vista anterior")

    def cerrar(self, chat, message_id):
        with self._lock_para(self.render_locks, chat, RLock):
            self._retirar(chat, message_id)
            with self.lock:
                self.vistas.pop((chat, message_id), None)
                self._guardar(self.reemplazos, (chat, message_id), None)

    def desactivar(self, chat, message_id):
        """Invalida los botones de una operación ya ejecutada."""
        with self.lock:
            self._guardar(self.reemplazos, (chat, message_id), None)
        try:
            self.bot.edit_message_reply_markup(chat_id=chat, message_id=message_id)
        except Exception:
            log.debug("No se pudo retirar el teclado de la operación")
