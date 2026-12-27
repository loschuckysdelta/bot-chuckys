# Versión optimizada

## Qué cambia

- `/start` y la verificación del canal sincronizan el perfil en segundo plano: el menú no espera al POST de `/api/users`. La pertenencia al canal sigue verificándose antes de dar acceso.
- Dos trabajadores independientes procesan las sincronizaciones de perfiles; la cola admite 64 pendientes y agrupa solicitudes del mismo usuario mientras su sincronización está pendiente. No se usa esta cola para guardar contactos, pagos, bloqueos o conceder permisos. Si el proceso se cierra, las sincronizaciones pendientes no son persistentes; una nueva visita a `/start` vuelve a intentarlo.
- Las consultas de usuarios, contactos, reportes, grupo FREE y VIP reutilizan una sesión HTTP por hilo para evitar abrir conexiones nuevas en cada petición. No se comparten sesiones mutables entre trabajadores.
- Esas consultas usan límites de 3 segundos para conectar y 6 para leer; antes varias esperaban 10, 15 o 20 segundos. Son límites de conexión/lectura de requests, no una garantía de tiempo total. No se reintentan automáticamente escrituras.
- Las búsquedas de registro no vuelven a consultar el mismo servidor tras un timeout, un error 429 o un error 5xx. La búsqueda alternativa se conserva para respuestas inconclusas.
- `/guardar` sin responder a un mensaje explica inmediatamente cómo usarlo, sin consultar la base de datos. La entrega de contenido sigue exigiendo la verificación de registro.
- Los enlaces al privado reutilizan el nombre del bot ya obtenido al arrancar.

No se ha cambiado el orden de los mensajes de cada usuario ni se han eliminado las verificaciones de acceso. El long polling se mantiene: su espera de 30 segundos no retrasa una actualización que Telegram ya tiene disponible.

## Instalar y arrancar

Se recomienda Python 3.10 o superior. Dentro de esta carpeta:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export BOT_TOKEN='TU_TOKEN_DE_BOTFATHER'
python main.py
```

El token se lee de la variable de entorno `BOT_TOKEN`. Se quitó la credencial incrustada en el código original. El programa no carga archivos `.env` automáticamente. Configura esta variable en el panel de tu hosting si lo usas. Como el ZIP original contenía una credencial, conviene renovarla en BotFather.

Detén la versión anterior antes de arrancar esta para evitar dos procesos haciendo polling con el mismo token. Si ya tienes archivos JSON con datos, conserva esos archivos al reemplazar el código. En el ZIP solo se incluyen los archivos de datos originales.

## Comprobaciones

```bash
python -m unittest discover -v
```

28 pruebas pasan con las dependencias originales. Incluyen una API de registro bloqueada mientras el menú ya se muestra, preservación de la restricción del canal, fallos de API sin segunda búsqueda, búsqueda alternativa, aislamiento de sesiones por hilo y límites de la cola. Las pruebas anteriores cubren navegación, comandos, moderación, pasos conversacionales y orden de despacho.

Se usaron transportes simulados, sin iniciar el bot real ni modificar el backend. No se midió la latencia de tu hosting. Telegram, la API externa y las imágenes remotas todavía pueden influir en el tiempo final; los cambios eliminan esperas del código, pero no garantizan respuestas instantáneas si esos servicios fallan.

`AUDITORIA.md` es el documento recibido en el ZIP original. Este archivo describe los cambios de esta revisión.
