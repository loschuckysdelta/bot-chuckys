"""Regresión real de handlers en pyTelegramBotAPI con transporte simulado."""
from contextlib import ExitStack
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from telebot import types

from main import alerta, grupo_free, guardar, reportes, start, vip, verificar_privado
from main.registro import registrar_modulos
from tests.test_navegacion import TelegramSimulado, error_telegram


ADMIN = alerta.ADMIN_IDS[0]
GROUP = -10009999


def mensaje(texto=None, usuario=ADMIN, chat=None, mid=1, **datos):
    chat = usuario if chat is None else chat
    return types.Message.de_json({
        "message_id": mid, "date": 0,
        "chat": {"id": chat, "type": "private" if chat > 0 else "supergroup"},
        "from": {"id": usuario, "first_name": "Prueba", "username": "tester", "is_bot": False},
        **({"text": texto} if texto is not None else {}), **datos,
    })


def callback(bot, dato, chat, mid, uid=ADMIN, cid="cb"):
    return SimpleNamespace(id=cid, data=dato,
                           message=bot.mensajes[chat, mid],
                           from_user=SimpleNamespace(id=uid, first_name="Prueba"))


class DespachoTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch("requests.sessions.Session.request",
                                       side_effect=AssertionError("HTTP externo prohibido en pruebas")))
        self.stack.enter_context(patch("telebot.apihelper._make_request",
                                       side_effect=AssertionError("Telegram real prohibido en pruebas")))
        self.stack.enter_context(patch.object(vip.threading, "Thread"))
        self.stack.enter_context(patch.object(start, "registrar_usuario_api"))
        self.stack.enter_context(patch.object(start, "esta_en_canal", return_value=True))
        self.stack.enter_context(patch.object(guardar, "usuario_registrado_contactos", return_value=True))
        self.stack.enter_context(patch.object(guardar, "usuario_registrado_users", return_value=True))
        self.stack.enter_context(patch.object(reportes, "registrar_mensaje_admin"))
        self.stack.enter_context(patch.object(reportes, "cargar_admins_json", return_value=[ADMIN]))
        self.stack.enter_context(patch.object(reportes, "agregar_admin_json", return_value=True))
        self.stack.enter_context(patch.object(reportes, "eliminar_admin_json", return_value=True))
        self.stack.enter_context(patch.object(reportes, "es_admin_o_staff", return_value=True))
        self.stack.enter_context(patch.object(vip, "api", return_value={
            "memberships": [{"telegramUserId": "123", "permanent": True}],
            "membership": {"telegramUserId": "123", "permanent": True},
        }))
        self.stack.enter_context(patch.dict(alerta.alertas, clear=True))
        self.stack.enter_context(patch.dict(alerta.difusiones, clear=True))
        self.stack.enter_context(patch.dict(guardar.contenidos_pendientes, clear=True))
        self.bot = TelegramSimulado()
        self.bot.nombre_bot = "PruebaBot"
        self.bot.get_me = Mock(return_value=SimpleNamespace(username="PruebaBot", id=1))
        self.bot.send_chat_action = Mock(return_value=True)
        self.bot.get_chat_member = Mock(return_value=SimpleNamespace(status="member"))
        registrar_modulos(self.bot)

    def ejecutar(self, comando, chat=ADMIN, uid=ADMIN, esperado=None):
        anterior = self.bot.secuencia
        self.bot.process_new_messages([mensaje(comando, uid, chat)])
        self.assertGreater(self.bot.secuencia, anterior, (comando, chat))
        texto = self.bot.mensajes[chat, self.bot.secuencia].texto
        self.assertNotIn("No pude completar la operación", texto, comando)
        if esperado:
            self.assertIn(esperado, texto, comando)
        return self.bot.secuencia

    def test_todos_los_comandos_registrados_consecutivos_y_alternados(self):
        casos = {
            "start": (ADMIN, "", "MENÚ PRINCIPAL"),
            "vip": (ADMIN, "", "PANEL DE MEMBRESÍAS VIP"),
            "vip_lista": (ADMIN, "", "MIEMBROS VIP"),
            "vip_miembros": (ADMIN, "", "MIEMBROS VIP"),
            "vip_estado": (ADMIN, "", "VIP"),
            "vip_usuario": (ADMIN, " 123", "CONSULTA VIP"),
            "registro": (ADMIN, "", "YA ESTÁS HABILITADO"),
            "guardar": (ADMIN, "", "DEBES RESPONDER"),
            "cancelar": (ADMIN, "", "NO TIENES NINGÚN INTERCAMBIO"),
            "alerta": (ADMIN, "", "CENTRAL DE DIFUSIONES"),
            "miid": (ADMIN, "", "Tu ID"),
            "addadmin": (ADMIN, " 123", "Admin agregado"),
            "deladmin": (ADMIN, " 123", "Admin eliminado"),
            "admins": (ADMIN, "", "ADMINISTRADORES AUTORIZADOS"),
            "privado": (GROUP, "", "Comando no disponible"),
            "block": (GROUP, "", "Uso correcto"),
            "bloq": (GROUP, "", "Uso correcto"),
            "unbloq": (GROUP, "", "Usa"),
            "reportar": (GROUP, "", "Debes responder"),
            "reporte": (GROUP, "", "Debes responder"),
        }
        registrados = [c for h in self.bot.message_handlers for c in h["filters"].get("commands", [])]
        self.assertCountEqual(registrados, casos.keys())
        for nombre, (chat, args, esperado) in casos.items():
            for _ in range(3):
                with self.subTest(comando=nombre, repetido=True):
                    self.ejecutar("/" + nombre + args, chat, esperado=esperado)
        for nombre, (chat, args, esperado) in reversed(list(casos.items())):
            with self.subTest(comando=nombre, alternado=True):
                self.ejecutar("/" + nombre + args, chat, esperado=esperado)

    def test_todos_los_comandos_prioritarios_sobre_pasos_legados_y_propios(self):
        paso = Mock()
        comandos = [c for h in self.bot.message_handlers for c in h["filters"].get("commands", [])]
        for nombre in comandos:
            self.bot.register_next_step_handler_by_chat_id(ADMIN, paso)
            self.bot.esperar_paso(ADMIN, ADMIN, paso)
            self.ejecutar("/" + nombre)
            self.assertIsNone(self.bot.cancelar_paso(ADMIN, ADMIN))
            self.assertFalse(self.bot.next_step_backend.get_handlers(ADMIN))
        paso.assert_not_called()

    def test_paso_alerta_no_consume_nuevo_comando(self):
        for campo in ("foto", "video", "texto", "botones"):
            mid = self.ejecutar("/alerta")
            self.bot.process_new_callback_query([callback(self.bot, "alerta_" + campo, ADMIN, mid, cid=campo)])
            self.assertIn((ADMIN, ADMIN), self.bot._pasos)
            self.ejecutar("/start")
            self.assertNotIn((ADMIN, ADMIN), self.bot._pasos)
            self.ejecutar("/vip")
            self.assertEqual(alerta.alertas[ADMIN][campo], [] if campo == "botones" else None)

    def test_contacto_free_no_consume_comando(self):
        grupo_free._solicitar_contacto_usuario(self.bot, SimpleNamespace(id=ADMIN))
        self.assertIn((ADMIN, ADMIN), self.bot._pasos)
        self.ejecutar("/start")
        self.ejecutar("/registro")
        self.assertNotIn((ADMIN, ADMIN), self.bot._pasos)

    def test_lote_mixto_callback_y_comando_en_orden_de_recepcion(self):
        mid = self.ejecutar("/alerta")
        call = callback(self.bot, "alerta_texto", ADMIN, mid, cid="paso")
        lote = [types.Update(1001, callback_query=call),
                types.Update(1002, message=mensaje("/start"))]
        self.bot.process_new_updates(lote)
        self.assertNotIn((ADMIN, ADMIN), self.bot._pasos)
        self.assertIn("MENÚ PRINCIPAL", self.bot.mensajes[ADMIN, self.bot.secuencia].texto)
        self.assertEqual(self.bot.respuestas[-1][0], "paso")

    def test_estado_de_guardar_no_interfiere_y_cancelar_confirma(self):
        guardar.contenidos_pendientes[ADMIN] = {"tipo": "video"}
        self.ejecutar("/cancelar", esperado="INTERCAMBIO CANCELADO")
        guardar.contenidos_pendientes[ADMIN] = {"tipo": "video"}
        guardar.contenidos_pendientes[77] = {"tipo": "video"}
        self.ejecutar("/start")
        self.assertNotIn(ADMIN, guardar.contenidos_pendientes)
        self.assertIn(77, guardar.contenidos_pendientes)

    def test_pasos_aislados_en_grupo_y_lote_ordenado(self):
        paso1, paso2 = Mock(), Mock()
        self.bot.esperar_paso(GROUP, 101, paso1)
        self.bot.esperar_paso(GROUP, 102, paso2)
        self.bot.process_new_messages([mensaje("/miid", 101, GROUP), mensaje("texto", 102, GROUP)])
        paso1.assert_not_called()
        paso2.assert_called_once()
        self.assertNotIn((GROUP, 101), self.bot._pasos)

    def test_cambio_de_chat_cancela_solo_pasos_del_mismo_usuario(self):
        paso = Mock()
        self.bot.esperar_paso(ADMIN, ADMIN, paso)
        self.bot.esperar_paso(GROUP, ADMIN, paso)
        self.bot.esperar_paso(GROUP, 101, paso)
        self.ejecutar("/miid", GROUP)
        self.assertNotIn((ADMIN, ADMIN), self.bot._pasos)
        self.assertNotIn((GROUP, ADMIN), self.bot._pasos)
        self.assertIn((GROUP, 101), self.bot._pasos)
        paso.assert_not_called()

    def test_nueva_vista_y_callback_antiguo_reconocido(self):
        anterior = self.ejecutar("/start")
        nuevo = self.ejecutar("/start")
        self.assertNotEqual(anterior, nuevo)
        self.bot.process_new_callback_query([callback(self.bot, "menu_free", ADMIN, anterior, cid="viejo")])
        self.assertEqual(self.bot.respuestas[-1][0], "viejo")
        self.assertTrue(self.bot.respuestas[-1][2])
        self.bot.process_new_callback_query([callback(self.bot, "menu_free", ADMIN, nuevo, cid="nuevo")])
        self.assertIn("MENÚ FREE", self.bot.mensajes[ADMIN, nuevo].texto)

    def test_callback_desconocido_y_excepcion_siempre_responden(self):
        mid = self.ejecutar("/start")
        self.bot.process_new_callback_query([callback(self.bot, "desconocido", ADMIN, mid, cid="desconocido")])
        self.assertEqual(self.bot.respuestas[-1][0], "desconocido")
        @self.bot.callback_query_handler(func=lambda c: c.data == "error")
        def error(call):
            raise RuntimeError("fallo simulado")
        self.bot.process_new_callback_query([callback(self.bot, "error", ADMIN, mid, cid="error")])
        self.assertEqual(self.bot.respuestas[-1][0], "error")
        self.assertTrue(self.bot.respuestas[-1][2])
        self.ejecutar("/start")

    def test_comando_dirigido_a_otro_bot_no_cancela_paso(self):
        paso = Mock()
        self.bot.esperar_paso(ADMIN, ADMIN, paso)
        self.bot.process_new_messages([mensaje("/start@OtroBot")])
        self.assertIn((ADMIN, ADMIN), self.bot._pasos)
        self.ejecutar("/start@PruebaBot")
        paso.assert_not_called()

    def test_antispam_y_verificacion_privada_responden_sin_saltar_permisos(self):
        self.bot.send_chat_action.side_effect = error_telegram("Forbidden: bot was blocked by the user", 403)
        self.ejecutar("/miid", GROUP, esperado="privado")
        self.ejecutar("/miid", GROUP, esperado="privado")
        self.bot.send_chat_action.side_effect = None
        with patch.object(reportes, "es_admin_o_staff", return_value=False), \
             patch.object(reportes, "evaluar_y_limpiar_spam_comando", return_value=True):
            self.ejecutar("/miid", GROUP, esperado="Demasiados")
            self.ejecutar("/reportar", GROUP, esperado="Demasiados")
        self.ejecutar("/vip", uid=123, chat=123, esperado="Comando no disponible")


class DespachoThreadedTests(unittest.TestCase):
    def test_fifo_por_usuario_y_paralelismo_entre_usuarios(self):
        bot = TelegramSimulado(threaded=True)
        self.addCleanup(bot.stop_bot)
        entrada, liberar, otro = Event(), Event(), Event()
        pasos = []
        @bot.message_handler(commands=["primero"])
        def primero(msg):
            entrada.set()
            if not liberar.wait(3):
                raise TimeoutError("Bloqueo de prueba")
            bot.esperar_paso(msg.chat.id, msg.from_user.id, pasos.append)
            bot.send_message(msg.chat.id, "primero")
        @bot.message_handler(commands=["segundo"])
        def segundo(msg):
            bot.send_message(msg.chat.id, "segundo")
            if msg.from_user.id == 102:
                otro.set()
        try:
            bot.process_new_messages([mensaje("/primero", 101)])
            self.assertTrue(entrada.wait(2))
            bot.process_new_messages([mensaje("/segundo", 101), mensaje("/segundo", 102)])
            self.assertTrue(otro.wait(2), "Otro usuario se quedó bloqueado")
        finally:
            liberar.set()
        limite = monotonic() + 3
        while bot._colas and monotonic() < limite:
            sleep(0.01)
        self.assertFalse(bot._colas)
        self.assertEqual([m.texto for (chat, _), m in bot.mensajes.items() if chat == 101],
                         ["primero", "segundo"])
        self.assertFalse(pasos)
        self.assertNotIn((101, 101), bot._pasos)
