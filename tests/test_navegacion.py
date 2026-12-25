from copy import copy
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException

from main import alerta, botones, grupo_free, grupo_vip, guardar, reportes, start, vaucher, vip
from main.navegacion import navegacion, volver


def error_telegram(description, code=400):
    return ApiTelegramException("edit", None, {"error_code": code, "description": description})


class TelegramSimulado(telebot.TeleBot):
    def __init__(self):
        super().__init__("1:testing", threaded=False)
        self.mensajes = {}
        self.eventos = []
        self.secuencia = 100
        self.error_edicion = None
        self.respuestas = []
        self.ban_chat_member = Mock()
        self.unban_chat_member = Mock()
        self.restrict_chat_member = Mock()
        self.create_chat_invite_link = Mock(return_value=SimpleNamespace(invite_link="https://t.me/+test"))

    def guardar(self, operacion, chat, texto, tipo, markup, id_mensaje=None):
        if id_mensaje is None:
            self.secuencia += 1
            id_mensaje = self.secuencia
        chat_info = SimpleNamespace(id=chat, type="private" if chat > 0 else "supergroup")
        mensaje = SimpleNamespace(message_id=id_mensaje, chat=chat_info, content_type=tipo,
                                 reply_markup=markup, texto=texto, photo=None, video=None)
        if tipo == "photo":
            mensaje.photo = [SimpleNamespace(file_id=f"foto_{id_mensaje}_{len(self.eventos)}")]
        if tipo == "video":
            mensaje.video = SimpleNamespace(file_id=f"video_{id_mensaje}_{len(self.eventos)}")
        self.eventos.append(operacion)
        self.mensajes[chat, id_mensaje] = mensaje
        return mensaje

    def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        return self.guardar("send_message", chat_id, text, "text", reply_markup)

    def send_photo(self, chat_id, photo, caption="", reply_markup=None, **kwargs):
        return self.guardar("send_photo", chat_id, caption, "photo", reply_markup)

    def send_video(self, chat_id, video, caption="", reply_markup=None, **kwargs):
        return self.guardar("send_video", chat_id, caption, "video", reply_markup)

    def editar(self, operacion, chat, id_mensaje, texto, tipo, markup):
        if self.error_edicion is not None:
            error, self.error_edicion = self.error_edicion, None
            raise error
        if (chat, id_mensaje) not in self.mensajes:
            raise error_telegram("message to edit not found")
        return self.guardar(operacion, chat, texto, tipo, markup, id_mensaje)

    def edit_message_text(self, text, chat_id, message_id, reply_markup=None, **kwargs):
        previo = self.mensajes.get((chat_id, message_id))
        if previo and previo.content_type != "text":
            raise error_telegram("there is no text in the message to edit")
        return self.editar("text", chat_id, message_id, text, "text", reply_markup)

    def edit_message_caption(self, caption, chat_id, message_id, reply_markup=None, **kwargs):
        previo = self.mensajes.get((chat_id, message_id))
        if previo and previo.content_type == "text":
            raise error_telegram("there is no media in the message to edit")
        return self.editar("caption", chat_id, message_id, caption,
                           previo.content_type if previo else "photo", reply_markup)

    def edit_message_media(self, media, chat_id, message_id, reply_markup=None):
        return self.editar("media", chat_id, message_id, media.caption, media.type, reply_markup)

    def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None):
        previo = self.mensajes[chat_id, message_id]
        return self.editar("markup", chat_id, message_id, previo.texto, previo.content_type, reply_markup)

    def delete_message(self, chat_id, message_id, **kwargs):
        self.mensajes.pop((chat_id, message_id), None)
        self.eventos.append("delete")

    def answer_callback_query(self, id, text=None, show_alert=False, **kwargs):
        self.respuestas.append((id, text, show_alert))


class NavegacionTests(unittest.TestCase):
    def setUp(self):
        self.bot = TelegramSimulado()
        self.ui = navegacion(self.bot)
        self.usuario = SimpleNamespace(id=20, first_name="Nombre", last_name="", username="prueba")
        self.chat = SimpleNamespace(id=20, type="private")
        self.id_callback = 0

    def comando(self, comando):
        msg = types.Message.de_json({
            "message_id": 1, "date": 0, "text": "/" + comando,
            "chat": vars(self.chat), "from": {**vars(self.usuario), "is_bot": False},
        })
        self.bot.process_new_messages([msg])
        return self.bot.secuencia

    def pulsar(self, dato, mensaje, reiniciar_doble_toque=True):
        if reiniciar_doble_toque:
            self.ui.pulsaciones.clear()
        if isinstance(mensaje, int):
            mensaje = self.bot.mensajes[self.chat.id, mensaje]
        self.id_callback += 1
        call = SimpleNamespace(data=dato, id=str(self.id_callback), message=mensaje, from_user=self.usuario)
        handlers = [h for h in self.bot.callback_query_handlers if h["filters"]["func"](call)]
        self.assertEqual(len(handlers), 1, dato)
        handlers[0]["function"](call)
        return self.bot.secuencia

    def botones(self, mensaje):
        markup = self.bot.mensajes[self.chat.id, mensaje].reply_markup
        return [boton for fila in markup.keyboard for boton in fila] if markup else []

    def test_seleccion_de_metodo_y_recuperacion(self):
        inicial = self.ui.mostrar(20, "uno", ambito="principal")
        self.ui.mostrar(20, "dos", ambito="principal")
        self.ui.mostrar(20, "dos", markup=volver(), ambito="principal")
        self.ui.mostrar(20, "dos", markup=volver(), ambito="principal")
        self.ui.mostrar(20, "tres", foto="foto-1", ambito="principal")
        self.ui.mostrar(20, "cuatro", foto="foto-1", ambito="principal")
        self.ui.mostrar(20, "cinco", foto="foto-2", ambito="principal")
        self.bot.error_edicion = error_telegram("message is not modified")
        self.assertEqual(self.ui.mostrar(20, "seis", ambito="principal"), inicial)
        self.assertEqual(self.bot.eventos, ["send_message", "text", "markup", "media", "caption", "media"])

        self.bot.error_edicion = error_telegram("Too Many Requests", 429)
        with self.assertRaises(ApiTelegramException):
            self.ui.mostrar(20, "siete", ambito="principal")
        self.assertEqual(self.bot.secuencia, inicial)

        self.bot.mensajes.pop((20, inicial))
        nuevo = self.ui.mostrar(20, "siete", ambito="principal")
        self.assertGreater(nuevo, inicial)
        self.assertEqual(self.bot.mensajes[20, nuevo].content_type, "photo")
        self.assertEqual(self.ui.mostrar(20, "ocho", message_id=inicial), nuevo)

    def test_foto_inaccesible_conserva_navegacion(self):
        inicial = self.ui.mostrar(20, "Menú", foto="foto-1", ambito="principal")
        self.bot.error_edicion = error_telegram("failed to get HTTP URL content")
        self.assertEqual(self.ui.mostrar(20, "Submenú", foto="foto-2", markup=volver(),
                                        ambito="principal"), inicial)
        self.assertEqual(self.bot.eventos, ["send_photo", "caption"])
        self.assertEqual(self.bot.mensajes[20, inicial].texto, "Submenú")
        self.assertEqual(self.botones(inicial)[0].callback_data, "volver_inicio")

    def test_menu_publico_y_verificacion(self):
        start.registrar_start(self.bot)
        botones.registrar_botones(self.bot)
        grupo_vip.registrar_planes_vip(self.bot)
        with patch.object(start, "registrar_usuario_api"), \
             patch.object(start, "esta_en_canal", side_effect=[False, False, True]), \
             patch.object(botones, "esta_en_canal", return_value=True):
            mensaje = self.comando("start")
            self.assertEqual(self.pulsar("verificar_canal", mensaje), mensaje)
            self.assertTrue(self.bot.respuestas[-1][2])
            self.assertEqual(self.pulsar("verificar_canal", mensaje), mensaje)
            rutas = [b.callback_data for b in self.botones(mensaje) if b.callback_data]
            self.assertEqual(len(rutas), 6)
            with patch.object(grupo_free, "_puede_acceder_free", return_value=True), \
                 patch.object(grupo_free, "_es_miembro_grupo", return_value=False), \
                 patch.object(grupo_free, "_solicitar_contacto_usuario") as solicitar:
                for ruta in rutas:
                    self.assertEqual(self.pulsar(ruta, mensaje), mensaje, ruta)
                    self.assertIn("volver_inicio", [b.callback_data for b in self.botones(mensaje)])
                    self.assertEqual(self.pulsar("volver_inicio", mensaje), mensaje, ruta)
                solicitar.assert_called_once()
            # Compatibilidad con teclados previos que aún tengan callbacks de planes.
            for plan in grupo_vip.PLANES_VIP:
                self.ui.vistas.clear()
                self.assertEqual(self.pulsar(f"vip_plan_{plan}", mensaje), mensaje)
                self.assertEqual(self.pulsar("vip_volver_planes", mensaje), mensaje)
            self.assertTrue(all(b.url for b in self.botones(mensaje)[:4]))

    def test_vip_admin_y_operaciones(self):
        self.usuario.id = self.chat.id = next(iter(vip.ADMIN_IDS))
        with patch.object(vip.threading, "Thread"):
            vip.register_vip(self.bot)
        members = [{"telegramUserId": str(uid), "permanent": True} for uid in range(1, 8)]
        with patch.object(vip, "api", return_value={"memberships": members}):
            mensaje = self.comando("vip")
            for accion in ("vipadmin:ayuda", "vipadmin:estado", "vipadmin:generar"):
                self.assertEqual(self.pulsar(accion, mensaje), mensaje)
                self.pulsar("vipadmin:volver", mensaje)
            for plan in vip.PLANS:
                self.pulsar("vipadmin:generar", mensaje)
                viejo = copy(self.bot.mensajes[self.chat.id, mensaje])
                self.pulsar(f"vipplan:{plan}", mensaje)
                self.pulsar(f"vipplan:{plan}", viejo, reiniciar_doble_toque=False)
                self.pulsar("vipadmin:volver", mensaje)
            self.assertEqual(self.bot.create_chat_invite_link.call_count, len(vip.PLANS))
            for dato in ("viplist:0", "viplist:1", "viplist:0", "vipdetail:1:0",
                         "vipremove:1:0", "vipdetail:1:0", "vipremove:1:0",
                         "viplist:0", "vipdetail:1:0", "vipremove:1:0", "vipconfirm:1:0"):
                self.assertEqual(self.pulsar(dato, mensaje), mensaje, dato)
            self.bot.ban_chat_member.assert_called_once()
            self.bot.unban_chat_member.assert_called_once()

    def test_panel_de_difusion_y_datos(self):
        self.usuario.id = self.chat.id = alerta.ADMIN_IDS[0]
        alerta.registrar_alerta(self.bot)
        mensaje = self.comando("alerta")
        for campo in ("foto", "video", "texto", "botones"):
            self.pulsar(f"alerta_ver_{campo}", mensaje)
            self.assertTrue(self.bot.respuestas[-1][2])
            self.assertEqual(self.pulsar(f"alerta_{campo}", mensaje), mensaje)
            self.assertEqual(self.pulsar(f"alerta_quitar_{campo}", mensaje), mensaje)
        for campo, contenido in (
            ("foto", {"photo": [{"file_id": "foto", "file_unique_id": "f", "width": 1, "height": 1}]}),
            ("video", {"video": {"file_id": "video", "file_unique_id": "v", "width": 1, "height": 1, "duration": 1}}),
            ("texto", {"text": "Texto de difusión"}),
            ("botones", {"text": "Botón | https://example.org"}),
        ):
            self.pulsar(f"alerta_{campo}", mensaje)
            msg = types.Message.de_json({
                "message_id": 2, "date": 0, "chat": vars(self.chat),
                "from": {**vars(self.usuario), "is_bot": False}, **contenido,
            })
            self.bot.process_new_messages([msg])
            self.assertEqual(self.bot.secuencia, mensaje)
            self.assertIn("guardad", self.bot.mensajes[self.chat.id, mensaje].texto)
            self.pulsar(f"alerta_ver_{campo}", mensaje)
            self.assertEqual(self.bot.secuencia, mensaje)
            mensaje = self.pulsar("alerta_regresar", mensaje)

        self.pulsar("alerta_fijar", mensaje)
        self.pulsar("alerta_preview", mensaje)
        mensaje = self.pulsar("alerta_regresar", mensaje)
        self.pulsar("alerta_siguiente", mensaje)
        self.pulsar("alerta_regresar", mensaje)
        self.pulsar("alerta_siguiente", mensaje)
        with patch.object(alerta.threading, "Thread") as hilo:
            self.pulsar("alerta_enviar", mensaje)
            hilo.return_value.start.assert_called_once()
        self.pulsar("alerta_pausar", mensaje)
        self.assertTrue(alerta.difusiones[self.usuario.id]["pausada"])
        self.ui.mostrar(self.chat.id, "Pausada", message_id=mensaje,
                       markup=alerta.markup_control_difusion(self.usuario.id))
        self.pulsar("alerta_continuar", mensaje)
        self.pulsar("alerta_cancelar_envio", mensaje)
        self.assertTrue(alerta.difusiones.pop(self.usuario.id)["cancelada"])
        self.comando("alerta")
        self.pulsar("alerta_cancelar", mensaje)
        self.assertNotIn(self.usuario.id, alerta.alertas)

    def test_carrusel_completo(self):
        vaucher.registrar_vaucher(self.bot)
        botones.registrar_botones(self.bot)
        with patch.object(vaucher, "solicitar_voucher_api", return_value=(b"imagen", None)):
            mensaje = self.comando("ejemplos")
            self.pulsar("ejemplo_nada", mensaje)
            for indice in (*range(1, len(vaucher.NOMBRES_SERVICIOS)), 0):
                self.assertEqual(self.pulsar(f"ejemplo_{indice}", mensaje), mensaje)
            self.pulsar("ejemplo_cerrar", mensaje)
            self.assertNotIn((self.chat.id, mensaje), self.bot.mensajes)
            mensaje = self.comando("ejemplos")
            with patch.object(botones, "esta_en_canal", return_value=True):
                self.assertEqual(self.pulsar("volver_inicio", mensaje), mensaje)

    def test_pulsacion_concurrente_e_invalidez_del_mensaje_reemplazado(self):
        entrado, continuar = Event(), Event()

        def abrir(bot, call):
            entrado.set()
            if not continuar.wait(timeout=2):
                raise TimeoutError("No se liberó el primer callback")
            self.ui.mostrar(20, "Submenú", markup=volver(), origen=call.message)

        with patch.object(botones, "ejecutar_menu_free", side_effect=abrir) as ejecutar:
            # El registro captura el handler vigente al construir el mapa de rutas.
            botones.registrar_botones(self.bot)
            start.mostrar_menu(self.bot, self.chat.id, self.usuario)
            mensaje = self.bot.mensajes[self.chat.id, self.bot.secuencia]
            hilo = Thread(target=self.pulsar, args=("menu_free", mensaje, False))
            hilo.start()
            try:
                self.assertTrue(entrado.wait(timeout=2))
                self.pulsar("menu_free", mensaje, reiniciar_doble_toque=False)
                self.bot.mensajes.pop((self.chat.id, mensaje.message_id))
            finally:
                continuar.set()
                hilo.join(timeout=2)
            self.assertFalse(hilo.is_alive())
            self.assertGreater(self.bot.secuencia, mensaje.message_id)
            self.pulsar("menu_free", mensaje)
            ejecutar.assert_called_once()

    def test_registro_y_moderacion_independientes(self):
        guardar.registrar_guardar(self.bot)
        reportes.registrar_reportes(self.bot)
        self.usuario.id = self.chat.id = reportes.ADMIN_ID
        aviso = self.bot.send_message(self.chat.id, "Registro")
        with patch.object(guardar, "usuario_registrado_contactos", return_value=False), \
             patch.object(guardar, "usuario_registrado_users", return_value=True):
            self.pulsar("completar_registro_contacto", aviso)
            self.assertIsInstance(self.bot.mensajes[self.chat.id, self.bot.secuencia].reply_markup,
                                  types.ReplyKeyboardMarkup)
        with patch.object(reportes, "es_admin_o_staff", return_value=False), \
             patch.object(reportes, "borrar_todo_contenido_usuario", return_value=1), \
             patch.object(reportes, "asegurar_usuario_api", return_value=True), \
             patch.object(reportes, "banear_usuario_api", return_value=(True, {})), \
             patch.object(reportes, "limpiar_estado_usuario_memoria"), \
             patch.object(self.bot, "get_chat_member", return_value=SimpleNamespace(user=self.usuario)):
            for dato in ("rban:-1:2:3", "rmute:-1:2"):
                aviso = self.bot.send_message(self.chat.id, "Reporte")
                self.pulsar(dato, aviso)
                self.pulsar(dato, aviso)
            self.bot.ban_chat_member.assert_called_once()
            self.bot.restrict_chat_member.assert_called_once()
