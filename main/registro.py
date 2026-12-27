"""Registro único de módulos; compartido por producción y pruebas."""
from main.start import registrar_start
from main.botones import registrar_botones
from main.grupo_free import registrar_canje_free
from main.guardar import registrar_guardar
from main.alerta import registrar_alerta
from main.reportes import registrar_reportes
from main.vip import register_vip
from main.grupo_vip import registrar_planes_vip
from main.verificar_privado import registrar_verificacion_privado


def registrar_modulos(bot):
    registrar_verificacion_privado(bot)
    register_vip(bot)
    registrar_start(bot)
    registrar_botones(bot)
    registrar_canje_free(bot)
    registrar_planes_vip(bot)
    registrar_guardar(bot)
    registrar_alerta(bot)
    registrar_reportes(bot)
