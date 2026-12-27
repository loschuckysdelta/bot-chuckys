# Auditoría y reparación del despacho de Telegram

## Causa raíz
- pyTelegramBotAPI 4.38.0 consume los next-step handlers antes de los handlers normales y de sus middlewares de clase. Un comando escrito durante una espera de contenido podía ser consumido como si fuera ese contenido.
- La navegación reutilizaba el ID guardado de una vista por ámbito; una nueva ejecución del mismo comando podía editar una vista antigua o no producir ninguna llamada de envío.
- Los caminos de verificación privada, antispam y permisos tenían salidas silenciosas. Algunos callbacks no tenían una respuesta asegurada en caso de error.
- Dos módulos registraban /miid; tras la eliminación autorizada del módulo de comprobantes quedó un único handler.

## Cambios
- Nuevo módulo main/despacho.py: prioridad de los comandos, limpieza de pasos propios y legados, aislamiento por usuario/chat, cola FIFO por usuario y procesamiento paralelo entre usuarios. Los comandos de otros bots no cancelan estados.
- Nuevo módulo main/registro.py: registro único de módulos en producción y pruebas.
- main/navegacion.py: nueva vista para cada ejecución de un comando cuando se usa el mismo ámbito, conservando edición dentro de los callbacks; las vistas anteriores se reconocen como caducadas. Recuperación de errores de edición y media; locks por chat/mensaje.
- main/alerta.py y main/grupo_free.py: migración de las esperas al nuevo despachador, con identidad de usuario. Las difusiones activas y borradores no se borran al salir de otros módulos.
- main/guardar.py: limpieza de intercambios temporales al cambiar de comando, conservando el comportamiento de /cancelar y los registros persistentes; sincronización de acceso a sus datos.
- main/reportes.py y main/verificar_privado.py: se conserva la validación de permisos y el antispam, pero cuando hay una limitación se proporciona una respuesta. Se sincronizan accesos compartidos a datos locales.
- Por autorización expresa se eliminó main/vaucher.py, su registro, las pruebas específicas del módulo y sus archivos compilados. /miid permanece mediante reportes.py. No se borran los archivos de datos del bot.
- Las tres opciones relacionadas con Yape conservan sus rutas y distribución de botones. Sus destinos de terceros se sustituyeron por páginas oficiales de Yape y se ajustaron los textos que identificaban una APK, beta o grupo externo.
- Se conservan las credenciales y conexiones de los módulos restantes, la arquitectura y el diseño de las otras botoneras. El ZIP no incluye cachés de Python.

## Pruebas
Python 3.12 y las versiones originales de requirements.txt.
Comandos restantes (20):
/start /vip /vip_lista /vip_miembros /vip_estado /vip_usuario /registro /guardar /cancelar /alerta /miid /addadmin /deladmin /admins /privado /block /bloq /unbloq /reportar /reporte.

Se probaron los 20 tres veces seguidas y luego intercalados; se comprobó también que todos tienen prioridad sobre pasos pendientes, incluidos pasos legados. Pruebas adicionales: lote mixto callback/comando, callbacks desconocidos/excepciones, UI anterior, media inaccesible, cambio de chat, hilos y aislamiento, cancelación de intercambios, antispam, verificación privada y menús VIP/alerta.

Resultado: 20 pruebas automatizadas correctas. Los transportes Telegram y HTTP se simularon; no se hicieron envíos reales, cambios de usuarios, llamadas externas, ni despliegue. Las operaciones reales dependen de la disponibilidad de Telegram, de las API y de los permisos de la cuenta. El antispam, límites y autorizaciones siguen aplicándose.

## Instalación
Extraer el ZIP, abrir la carpeta bot-chuckys-main, y ejecutar:

    python -m pip install -r requirements.txt
    python -m unittest discover -v
    python main.py

En un servidor que ya ejecuta el bot, detener la instancia previa antes de iniciar la nueva. Conservar los archivos JSON persistentes y dirigir el servicio a la carpeta nueva. No reemplazar ni reiniciar los datos existentes. Si se actualiza copiando archivos encima del proyecto previo, eliminar manualmente main/vaucher.py y sus archivos .pyc del directorio anterior. Recomendación de seguridad: mantener el token fuera del código usando la variable BOT_TOKEN y rotar los tokens que hayan sido compartidos; no se rotaron ni modificaron en esta entrega.

