"""Despacho de comandos prioritarios y pasos conversacionales aislados.

Adaptado a pyTelegramBotAPI 4.38.0: process_new_messages llama a los next-step
ANTES de los handlers y middlewares. La prioridad se resuelve antes de esa fase.
"""
from collections import deque
from contextvars import ContextVar
from threading import RLock
import logging
import traceback
from pathlib import Path

from main.segundo_plano import SegundoPlano

import telebot

log = logging.getLogger(__name__)


def _registrar_error(operacion, exc):
    frames = traceback.extract_tb(exc.__traceback__)
    ubicacion = " > ".join(f"{Path(f.filename).name}:{f.lineno}" for f in frames[-5:])
    log.error("%s: %s (%s)", operacion, type(exc).__name__, ubicacion)
_contexto = ContextVar("contexto_despacho", default=None)


def comando_actual(chat):
    ctx = _contexto.get()
    return ctx if ctx and ctx["tipo"] == "comando" and ctx["chat"] == chat else None


class BotDespacho(telebot.TeleBot):
    """Un actor se procesa en FIFO; distintos usuarios pueden avanzar en paralelo."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._despacho_lock = RLock()
        self._colas = {}
        self._pasos = {}
        self._limpiadores = []
        self.nombre_bot = None
        self.sincronizaciones = SegundoPlano()

    def agregar_limpieza_comando(self, funcion):
        self._limpiadores.append(funcion)

    def esperar_paso(self, chat, usuario, callback, *args, **kwargs):
        """Un único paso, ligado a chat Y usuario, no al chat completo."""
        with self._despacho_lock:
            self._pasos[chat, usuario] = (callback, args, kwargs)

    def cancelar_paso(self, chat, usuario):
        with self._despacho_lock:
            return self._pasos.pop((chat, usuario), None)

    def cancelar_pasos_usuario(self, usuario):
        with self._despacho_lock:
            for clave in [clave for clave in self._pasos if clave[1] == usuario]:
                self._pasos.pop(clave, None)

    def _encolar(self, actor, funcion, dato):
        if not self.threaded:
            funcion(dato)
            return
        with self._despacho_lock:
            if actor in self._colas:
                self._colas[actor].append((funcion, dato))
                return
            self._colas[actor] = deque([(funcion, dato)])
        self.worker_pool.put(self._trabajar, actor)

    def _trabajar(self, actor):
        with self._despacho_lock:
            funcion, dato = self._colas[actor].popleft()
        try:
            funcion(dato)
        except Exception as exc:
            _registrar_error("Error de despacho", exc)
        finally:
            with self._despacho_lock:
                siguiente = bool(self._colas[actor])
                if not siguiente:
                    del self._colas[actor]
            if siguiente:
                self.worker_pool.put(self._trabajar, actor)

    @staticmethod
    def _actor(dato):
        usuario = getattr(dato, "from_user", None)
        chat = getattr(dato, "chat", None) or getattr(getattr(dato, "message", None), "chat", None)
        return ("usuario", usuario.id) if usuario else ("chat", getattr(chat, "id", 0))

    def process_new_updates(self, updates):
        # TeleBot agrupa por tipo (mensajes antes de callbacks), alterando su orden.
        # Conservar el orden de recepción también para lotes mixtos.
        for update in updates:
            super().process_new_updates([update])

    def process_new_messages(self, new_messages):
        for message in new_messages:
            self._encolar(self._actor(message), self._despachar_mensaje, message)

    def process_new_callback_query(self, new_callback_queries):
        for call in new_callback_queries:
            self._encolar(self._actor(call), self._despachar_callback, call)

    def _exec_task(self, task, *args, **kwargs):
        # Dentro de un turno, los handlers de TeleBot deben finalizar antes de
        # liberar la cola; así no se reinstala un paso después de otro comando.
        ctx = _contexto.get()
        if ctx is not None and ctx["bot"] is self:
            return task(*args, **kwargs)
        return super()._exec_task(task, *args, **kwargs)

    def _despachar_mensaje(self, message):
        chat = message.chat.id
        uid = getattr(message.from_user, "id", None)
        if not uid or getattr(message.from_user, "is_bot", False):
            return
        texto = (message.text or "").lstrip()
        comando = texto.startswith("/")
        if comando:
            token_comando = texto.split(maxsplit=1)[0]
            nombre, _, destino = token_comando[1:].partition("@")
            if destino and self.nombre_bot and destino.casefold() != self.nombre_bot.casefold():
                return
            # Telegram envía los comandos en minúsculas normalmente. Preservar los argumentos.
            message.text = "/" + nombre.lower() + ("@" + destino if destino else "") + texto[len(token_comando):]
        ctx = dict(bot=self, tipo="comando" if comando else "mensaje",
                   chat=chat, usuario=uid, respondido=False, ambitos=set())
        token = _contexto.set(ctx)
        try:
            if comando:
                self.cancelar_pasos_usuario(uid)
                # Compatibilidad con pasos legados de la librería.
                self.clear_step_handler_by_chat_id(chat)
                for limpiar in self._limpiadores:
                    limpiar(message, nombre.lower())
            else:
                paso = self.cancelar_paso(chat, uid)
                if paso:
                    callback, args, kwargs = paso
                    callback(message, *args, **kwargs)
                    return
            if comando:
                self._notify_command_handlers(self.message_handlers, [message], "message")
            else:
                super().process_new_messages([message])
            if comando and not ctx["respondido"]:
                self.send_message(chat, "⚠️ Comando no disponible en este chat o para tu usuario.")
        except Exception as exc:
            _registrar_error("Error procesando comando" if comando else "Error procesando mensaje", exc)
            if not ctx["respondido"]:
                try:
                    self.send_message(chat, "⚠️ No pude completar la operación. Inténtalo nuevamente.")
                except Exception as error:
                    log.warning("No se pudo notificar el error: %s", type(error).__name__)
        finally:
            _contexto.reset(token)

    def _despachar_callback(self, call):
        chat = getattr(getattr(call.message, "chat", None), "id", None)
        ctx = dict(bot=self, tipo="callback", chat=chat, usuario=call.from_user.id,
                   callback_id=call.id, respondido=False)
        token = _contexto.set(ctx)
        error = False
        try:
            super().process_new_callback_query([call])
        except Exception as exc:
            error = True
            _registrar_error("Error procesando callback", exc)
            if ctx["respondido"] and chat is not None:
                try:
                    self.send_message(chat, "⚠️ No pude completar la acción. Inténtalo nuevamente.")
                except Exception as aviso:
                    log.warning("No se pudo notificar el error: %s", type(aviso).__name__)
        finally:
            try:
                if not ctx["respondido"]:
                    self.answer_callback_query(call.id, text="No se pudo completar la acción." if error else None,
                                               show_alert=error)
            except Exception as exc:
                log.warning("Telegram no aceptó la respuesta del callback: %s", type(exc).__name__)
            finally:
                _contexto.reset(token)

    def registrar_respuesta(self, chat_id):
        ctx = _contexto.get()
        if ctx and ctx["bot"] is self and ctx["tipo"] != "callback" and str(ctx["chat"]) == str(chat_id):
            ctx["respondido"] = True

    def registrar_respuesta_callback(self, callback_id):
        ctx = _contexto.get()
        if ctx and ctx["bot"] is self and ctx["tipo"] == "callback" and ctx["callback_id"] == callback_id:
            ctx["respondido"] = True

    def send_message(self, chat_id, *args, **kwargs):
        result = super().send_message(chat_id, *args, **kwargs)
        self.registrar_respuesta(chat_id)
        return result

    def send_photo(self, chat_id, *args, **kwargs):
        result = super().send_photo(chat_id, *args, **kwargs)
        self.registrar_respuesta(chat_id)
        return result

    def send_video(self, chat_id, *args, **kwargs):
        result = super().send_video(chat_id, *args, **kwargs)
        self.registrar_respuesta(chat_id)
        return result

    def answer_callback_query(self, callback_query_id, *args, **kwargs):
        result = super().answer_callback_query(callback_query_id, *args, **kwargs)
        self.registrar_respuesta_callback(callback_query_id)
        return result
