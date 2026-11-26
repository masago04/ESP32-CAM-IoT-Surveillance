# ESP32-CAM: deteccion, alerta Telegram y notificaciones MQTT para panel PC.
# Incluye timeout de socket en sendPhoto y sendMessage para diagnosticar SSL.
# El timeout de socket NO garantiza un maximo de tiempo total HTTPS.
# MQTT solo publica metadatos, NO transmite PNG ni video.
# MQTT persistente: evita abrir/cerrar la conexion en cada mensaje.
# Tras una alerta se descartan capturas, se renueva la referencia y se
# exige estabilidad antes del siguiente aviso. Compatible con la API original.
# La red y Telegram siguen siendo BLOQUEANTES con urequests.
# AVISO: MQTT no garantiza suprimir EV-EOF-OVF ni elimina las pausas HTTPS.
# MicroPython bloquea mientras requests.post() transmite por HTTPS; si
# el driver del firmware sigue generando eventos, solo el driver/firmware
# o detener el hardware durante el envio eliminan ese origen del problema.
import camera
import gc
import os
import struct
import time
import network
import json
import ntptime
import micropython

try:
    import urequests as requests
except ImportError:
    import requests

# =====================================================================
#  CONFIGURACIÓN
# =====================================================================
RESOLUCION = "QVGA"     # "QQVGA" (160x120), "QVGA" (320x240) o "VGA" (640x480)
UMBRAL_PIXEL = 25       # Cambio mínimo (0-255) para contar un píxel como "distinto"
UMBRAL_AVISO = 5.0      # % de píxeles distintos a partir del cual hay ALERTA

INTERVALO_S = 3         # Cada cuantos segundos se compara una foto con la anterior
INTERVALO_REARME_MS = 1000  # Revisiones mas frecuentes solo al rearmar
ESTABILIZACION_S = 3    # Segundos de espera al arrancar para que la exposición se ajuste
ENFRIAMIENTO_S = 10     # Minimo entre alertas enviadas
CONFIRMAR_ALERTA = True # Exigir una segunda captura antes de avisar
ESPERA_CONFIRMACION_MS = 600 # Tiempo entre la deteccion y la confirmacion
# No desinicializar la camara durante el envio HTTPS.
# La peticion es bloqueante: el driver sigue inicializado, pero Python NO
# puede llamar a camera.capture() mientras urequests.post() esta esperando.
MANTENER_CAMARA_EN_ENVIO = True
# Para evitar reinicios repetidos, el controlador se mantiene inicializado.
# Esto NO garantiza eliminar EOF: durante HTTPS el driver sigue activo.
# Envia PNG visible en Telegram; deteccion sigue en escala de grises QVGA.
REDUCCION_IMAGEN_ALERTA = 2  # 1: imagen 320x240; 2: 160x120 (recomendado)
# Solo si el firmware acepta fb_count; si no, vuelve a API original.
INTENTAR_FB_UNICO = True
RECUPERACION_ENVIO_S = 2     # Segundos de capturas descartadas despues de Telegram
ESTABILIZACION_REINICIO_S = 4 # Solo para recuperacion de errores de captura
MUESTRAS_ESTABLES_REARME = 3   # Cuantas comparaciones tranquilas se exigen para rearmar
UMBRAL_ESTABLE = 2.0           # % maximo de pixeles cambiados para considerar escena estable

# --- Gestión del almacenamiento ---
MAX_ALERTAS = 5         # Cuántas imágenes de alerta se conservan en la placa (las más recientes)
MIN_LIBRE_KB = 300      # Si queda menos espacio libre, se borran las alertas más antiguas
LOG_MAX_KB = 60         # Tamaño máximo de log.txt; al superarlo pasa a log_anterior.txt
UMBRAL_LOG = 0.0        # % mínimo de cambio para escribir una línea en el log (0 = registra todo;
                        # las alertas y los errores siempre se registran)

# --- Hora (para el log) ---
ZONA_HORARIA = 1        # Horas respecto a UTC en invierno (España peninsular = 1)
HORARIO_VERANO_AUTO = True   # Aplica el cambio de hora europeo automáticamente

# --- Wi-Fi y Telegram ---
# Rellena estas credenciales en tu ESP32-CAM.
# IMPORTANTE: renueva el token del bot antes de volver a utilizarlo.
WIFI_SSID = "NOMBRE-WIFI"
WIFI_PASS = "CONTRASENA-WIFI"
TELEGRAM_TOKEN = "TOKEN-TELEGRAM"
TELEGRAM_CHAT_ID = "CHAT-ID-TELEGRAM"
TELEGRAM_ACTIVO = True  # False: solo registra en el log, sin enviar nada

# --- Control remoto mediante mensajes Telegram ---
TELEGRAM_COMANDOS_ACTIVOS = True
TELEGRAM_CONSULTA_S = 30    # Comprobar comandos cada 30 s (HTTPS bloqueante; evita pausas tan frecuentes)
TELEGRAM_HTTP_TIMEOUT_S = 6  # Tiempo maximo de inactividad de socket en HTTPS (no es tiempo total)
TELEGRAM_FOTO_TIMEOUT_S = 12  # Tiempo limite por operacion de socket al enviar foto
TELEGRAM_MENSAJE_TIMEOUT_S = 8  # Mensajes de texto a Telegram
TELEGRAM_REINTENTO_INICIO_S = 45  # Si falla la primera conexion, esperar antes de reintentar
INTERVALO_MIN_S = 1         # Limites para /intervalo (o /muestreo)
INTERVALO_MAX_S = 60
DORMIR_MAX_S = 3600         # Limite para /dormir (1 hora)


# --- MQTT publico de demostracion (sin Mosquitto en el PC) ---
MQTT_ACTIVO = True
MQTT_BROKER = "test.mosquitto.org"  # Broker publico SOLO PARA PRUEBAS
MQTT_PUERTO = 1883
MQTT_USUARIO = None  # No hay usuario ni contrasena en el broker publico
MQTT_PASSWORD = None
MQTT_TOPIC_ALERTAS = b"pruebas/esp32cam/ID-DISPOSITIVO/alertas"
MQTT_TOPIC_TELEGRAM = b"pruebas/esp32cam/ID-DISPOSITIVO/telegram"
MQTT_KEEPALIVE_S = 120       # Cubre los envios HTTPS (habitualmente 8-35 s)
MQTT_PING_INTERVALO_S = 40  # Mantiene la sesion viva en periodos sin movimiento
MQTT_REINTENTO_S = 20      # Evita reconexiones continuas si falla el broker

ESPERA_BUCLE_MS = 100    # Espera pasiva: NO captura mientras no toque analizar
DIAGNOSTICAR_RETRASOS = True    # Imprime operaciones lentas en la consola
RETRASO_AVISO_MS = 800          # Solo avisar si hay >= 0.8 s de retraso
LOG = "log.txt"
LOG_ANTERIOR = "log_anterior.txt"

RESOLUCIONES = {
    "QQVGA": (160, 120, camera.FRAME_QQVGA),
    "QVGA":  (320, 240, camera.FRAME_QVGA),
    "VGA":   (640, 480, camera.FRAME_VGA),
}
ANCHO, ALTO, FRAMESIZE = RESOLUCIONES[RESOLUCION]

# ---------- Estado global ----------
hora_ok = False         # True cuando se ha sincronizado la hora por NTP
buffer_log = []         # Líneas pendientes de escribir en el log
n_alertas = 0           # Contador de alertas de esta ejecución
ultima_alerta = None    # Instante (ticks_ms) del último intento de envío
fb_unico_disponible = None  # None: sin probar; False: firmware no admite parametro
mqtt_cliente = None          # Sesion persistente con el broker
mqtt_ultimo_ping = None      # Ultima actividad MQTT (ticks_ms)
mqtt_ultimo_intento = None   # Control de reconexiones fallidas
telegram_offset = None          # Ultima actualizacion procesada + 1
telegram_ultima_consulta = None # Marca de tiempo de la ultima consulta al bot
dormir_hasta = None             # Fin de la pausa simulada (ticks_ms)
rearmar_tras_pausa = False      # Exige renovar la referencia al despertar



# =====================================================================
#  HORA
# =====================================================================
def sincronizar_hora():
    global hora_ok
    for _ in range(3):
        try:
            ntptime.settime()           # deja el reloj interno en UTC
            hora_ok = True
            print("Hora sincronizada por NTP")
            return True
        except Exception as e:
            print("NTP falló:", e)
            time.sleep(1)
    print("Sin hora NTP: el log usará segundos desde el arranque")
    return False


def _ultimo_domingo(anio, mes):
    """Día del mes del último domingo (válido para marzo y octubre, de 31 días)."""
    t = time.mktime((anio, mes, 31, 1, 0, 0, 0, 0))
    wd = time.localtime(t)[6]           # 0 = lunes ... 6 = domingo
    return 31 - ((wd + 1) % 7)


def offset_horario(utc):
    if HORARIO_VERANO_AUTO:
        anio = time.localtime(utc)[0]
        ini = time.mktime((anio, 3, _ultimo_domingo(anio, 3), 1, 0, 0, 0, 0))
        fin = time.mktime((anio, 10, _ultimo_domingo(anio, 10), 1, 0, 0, 0, 0))
        if ini <= utc < fin:
            return (ZONA_HORARIA + 1) * 3600
    return ZONA_HORARIA * 3600


def marca_tiempo():
    if hora_ok:
        utc = time.time()
        t = time.localtime(utc + offset_horario(utc))
        return "%04d-%02d-%02d %02d:%02d:%02d" % (t[0], t[1], t[2], t[3], t[4], t[5])
    return "T+%ds" % (time.ticks_ms() // 1000)


# =====================================================================
#  ALMACENAMIENTO Y LOG
# =====================================================================
def limpiar():
    """Borra solo las capturas de alerta de ejecuciones anteriores.

    Se respetan los demás JPG/BMP/RAW de la placa.
    """
    borrados = 0
    for nombre in os.listdir():
        if nombre.startswith("alerta_") and (nombre.endswith(".png") or nombre.endswith(".bmp")):
            try:
                os.remove(nombre)
                borrados += 1
            except OSError as e:
                print("No se pudo borrar", nombre, e)
    gc.collect()
    print("Limpieza hecha: %d alertas borradas, memoria libre: %d bytes" %
          (borrados, gc.mem_free()))


def espacio_libre():
    st = os.statvfs("/")
    return st[1] * st[3]                # tamaño de bloque * bloques libres


def archivos_alerta():
    return sorted([n for n in os.listdir() if n.startswith("alerta_") and (n.endswith(".png") or n.endswith(".bmp"))])


def liberar_espacio(reserva=0):
    """Borra las alertas más antiguas si hay demasiadas o queda poco espacio."""
    ficheros = archivos_alerta()
    while ficheros and (len(ficheros) + reserva > MAX_ALERTAS
                        or espacio_libre() < MIN_LIBRE_KB * 1024):
        viejo = ficheros.pop(0)
        os.remove(viejo)
        escribir_log("%s | borrada %s (liberar espacio)" % (marca_tiempo(), viejo))


def volcar_log():
    """Escribe en la flash las líneas pendientes y rota el archivo si es muy grande."""
    if not buffer_log:
        return
    try:
        try:
            if os.stat(LOG)[6] > LOG_MAX_KB * 1024:
                try:
                    os.remove(LOG_ANTERIOR)
                except OSError:
                    pass
                os.rename(LOG, LOG_ANTERIOR)
        except OSError:
            pass                        # log.txt todavía no existe
        with open(LOG, "a") as f:
            for linea in buffer_log:
                f.write(linea + "\n")
        del buffer_log[:]
    except Exception as e:
        print("Error escribiendo el log:", e)


def escribir_log(linea, forzar=False):
    """Guarda la línea en memoria y la vuelca a la flash cada 10 líneas (o si se fuerza)."""
    print(linea)
    buffer_log.append(linea)
    if forzar or len(buffer_log) >= 10:
        volcar_log()


# =====================================================================
#  WI-FI Y TELEGRAM
# =====================================================================
def conectar_wifi():
    wlan = network.WLAN(network.STA_IF)
    for intento in range(3):
        try:
            wlan.active(False)              # reinicia la radio para limpiar estados raros
            time.sleep_ms(500)
            wlan.active(True)
            time.sleep_ms(500)
            print("Conectando a WiFi (intento %d)..." % (intento + 1))
            wlan.connect(WIFI_SSID, WIFI_PASS)
            t0 = time.ticks_ms()
            while not wlan.isconnected():
                if time.ticks_diff(time.ticks_ms(), t0) > 15000:
                    break
                time.sleep_ms(200)
            if wlan.isconnected():
                print("WiFi conectado, IP:", wlan.ifconfig()[0])
                return True
            wlan.disconnect()
        except OSError as e:
            print("Error WiFi:", e)
            time.sleep(1)
    print("No se pudo conectar a la WiFi")
    return False


def wifi_activo():
    return network.WLAN(network.STA_IF).isconnected()


def enviar_mensaje(texto):
    """Envia mensaje breve con limite de espera en operaciones de red."""
    url = "https://api.telegram.org/bot%s/sendMessage" % TELEGRAM_TOKEN
    r = None
    try:
        cuerpo = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": texto}).encode("utf-8")
        r = requests.post(
            url,
            data=cuerpo,
            headers={"Content-Type": "application/json", "Connection": "close"},
            timeout=TELEGRAM_MENSAJE_TIMEOUT_S,
        )
        print("Telegram (mensaje): codigo", r.status_code)
        ok = (r.status_code == 200)
        if not ok:
            print("Respuesta:", r.text)
        return ok
    except Exception as e:
        print("Error enviando mensaje:", e)
        return False
    finally:
        if r is not None:
            try:
                r.close()
            except Exception:
                pass
        gc.collect()


def enviar_archivo(nombre, caption):
    """Envia PNG como foto, con timeout para evitar bloqueos prolongados.

    La espera se aplica a operaciones del socket. No es un cronometro total:
    DNS, establecimiento de TLS y algunos firmwares pueden demorar mas.
    No se reintenta automaticamente para evitar posibles fotos duplicadas
    cuando Telegram recibe el archivo pero la respuesta se pierde.
    """
    url = "https://api.telegram.org/bot%s/sendPhoto" % TELEGRAM_TOKEN
    r = None
    inicio = time.ticks_ms()
    try:
        with open(nombre, "rb") as f:
            datos = f.read()
        boundary = "----esp32cambound"
        cabecera = (
            "--%s\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n%s\r\n"
            "--%s\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n%s\r\n"
            "--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"%s\"\r\n"
            "Content-Type: image/png\r\n\r\n"
        ) % (boundary, TELEGRAM_CHAT_ID, boundary, caption, boundary, nombre)
        cuerpo = cabecera.encode("utf-8") + datos + ("\r\n--%s--\r\n" % boundary).encode()
        del datos
        gc.collect()
        print("Telegram: iniciando envio de %s (%d bytes); timeout de socket %d s" %
              (nombre, len(cuerpo), TELEGRAM_FOTO_TIMEOUT_S))
        r = requests.post(
            url,
            data=cuerpo,
            headers={
                "Content-Type": "multipart/form-data; boundary=" + boundary,
                "Connection": "close",
            },
            timeout=TELEGRAM_FOTO_TIMEOUT_S,
        )
        print("Telegram (foto PNG): codigo", r.status_code)
        ok = (r.status_code == 200)
        if not ok:
            print("Telegram: respuesta:", r.text)
        return ok
    except Exception as e:
        print("Error enviando foto PNG:", e)
        return False
    finally:
        if r is not None:
            try:
                r.close()
            except Exception:
                pass
        print("Telegram: llamada sendPhoto %.1f s" %
              (time.ticks_diff(time.ticks_ms(), inicio) / 1000))
        gc.collect()


# =====================================================================
#  COMANDOS TELEGRAM: /intervalo, /dormir, /despertar, /estado, /ayuda
# =====================================================================
def telegram_inicializar_comandos():
    """Empieza desde los mensajes nuevos para no repetir ordenes antiguas.

    offset=-1 pide el mensaje mas reciente que hubiera antes de arrancar.
    No lo ejecutamos: solo lo usamos para calcular el siguiente offset.
    """
    global telegram_offset, telegram_ultima_consulta
    if not TELEGRAM_COMANDOS_ACTIVOS or not TELEGRAM_ACTIVO or not wifi_activo():
        return False
    r = None
    try:
        url = ("https://api.telegram.org/bot%s/getUpdates?offset=-1&limit=1&timeout=0"
               % TELEGRAM_TOKEN)
        # timeout=0 en la URL = sin long polling en Telegram;
        # timeout=... en requests = tiempo limite de operaciones del socket.
        r = requests.get(url, timeout=TELEGRAM_HTTP_TIMEOUT_S)
        if r.status_code != 200:
            print("Telegram comandos: error HTTP", r.status_code)
            return False
        respuesta = r.json()
        if not respuesta.get("ok"):
            print("Telegram comandos: error de API")
            return False
        ultimos = respuesta.get("result", [])
        telegram_offset = (int(ultimos[-1]["update_id"]) + 1) if ultimos else 0
        telegram_ultima_consulta = time.ticks_ms()
        print("Telegram: comandos activos (/intervalo, /dormir, /despertar, /estado, /ayuda)")
        return True
    except Exception as e:
        print("Telegram comandos: no se pudo iniciar:", e)
        return False
    finally:
        if r is not None:
            try:
                r.close()
            except Exception:
                pass
        # IMPORTANTE: se actualiza tambien cuando falla la inicializacion.
        # De lo contrario se reintenta getUpdates en cada captura (cada 3 s).
        telegram_ultima_consulta = time.ticks_ms()
        gc.collect()


def telegram_ejecutar_comando(texto):
    """Solo se llama para mensajes procedentes del chat autorizado."""
    global INTERVALO_S, dormir_hasta, rearmar_tras_pausa
    partes = texto.strip().split()
    if not partes:
        return
    orden = partes[0].split("@", 1)[0].lower()

    if orden in ("/intervalo", "/muestreo"):
        if len(partes) != 2 or not partes[1].isdigit():
            enviar_mensaje("Uso: /intervalo 5 (entre %d y %d segundos)" %
                           (INTERVALO_MIN_S, INTERVALO_MAX_S))
            return
        segundos = int(partes[1])
        if not INTERVALO_MIN_S <= segundos <= INTERVALO_MAX_S:
            enviar_mensaje("Intervalo permitido: %d-%d segundos." %
                           (INTERVALO_MIN_S, INTERVALO_MAX_S))
            return
        INTERVALO_S = segundos
        rearmar_tras_pausa = True  # Descartar referencia anterior a HTTPS
        print("Telegram: nuevo intervalo de captura:", segundos, "s")
        enviar_mensaje("Tiempo de muestreo actualizado: %d segundos." % segundos)

    elif orden == "/dormir":
        if len(partes) != 2 or not partes[1].isdigit():
            enviar_mensaje("Uso: /dormir 30 (entre 1 y %d segundos)" % DORMIR_MAX_S)
            return
        segundos = int(partes[1])
        if not 1 <= segundos <= DORMIR_MAX_S:
            enviar_mensaje("Pausa permitida: 1-%d segundos." % DORMIR_MAX_S)
            return
        rearmar_tras_pausa = False
        enviar_mensaje("Vigilancia pausada %d segundos (sin deep sleep). /despertar para reanudar." % segundos)
        dormir_hasta = time.ticks_add(time.ticks_ms(), segundos * 1000)
        escribir_log("%s | PAUSA simulada solicitada por Telegram: %d s" %
                     (marca_tiempo(), segundos), True)

    elif orden == "/despertar":
        if dormir_hasta is None:
            enviar_mensaje("La vigilancia ya esta activa.")
        else:
            dormir_hasta = None
            rearmar_tras_pausa = True
            enviar_mensaje("Despertando. Renovando la referencia antes de vigilar.")

    elif orden == "/estado":
        if dormir_hasta is None:
            estado = "Vigilando"
        else:
            restantes = time.ticks_diff(dormir_hasta, time.ticks_ms()) // 1000
            estado = "Pausada (%d segundos restantes)" % max(0, restantes)
        enviar_mensaje("ESP32-CAM: %s\nMuestreo: %d s\nUmbral: %.1f %%" %
                       (estado, INTERVALO_S, UMBRAL_AVISO))

    elif orden == "/ayuda" or orden == "/start":
        enviar_mensaje("Comandos:\n/intervalo 5 - muestreo cada 5 s\n"
                       "/dormir 30 - pausar 30 s\n"
                       "/despertar - reanudar\n"
                       "/estado - consultar estado\n/ayuda - ver ayuda")


def telegram_revisar_comandos():
    """Consulta nuevos comandos sin dejar abierta la respuesta al responder.

    La consulta HTTPS es bloqueante, pero solo se efectua cada N segundos.
    Si falla el arranque de Telegram, tambien se respeta un periodo de espera.
    """
    global telegram_offset, telegram_ultima_consulta
    if not TELEGRAM_COMANDOS_ACTIVOS or not TELEGRAM_ACTIVO or not wifi_activo():
        return
    # Comprobar el tiempo ANTES de reintentar una inicializacion fallida.
    # Antes, si telegram_offset era None, se reintentaba en cada captura.
    ahora = time.ticks_ms()
    espera_s = (TELEGRAM_REINTENTO_INICIO_S if telegram_offset is None
                else TELEGRAM_CONSULTA_S)
    if (telegram_ultima_consulta is not None and
            time.ticks_diff(ahora, telegram_ultima_consulta) < espera_s * 1000):
        return
    if telegram_offset is None:
        telegram_inicializar_comandos()
        return
    telegram_ultima_consulta = ahora
    r = None
    ordenes = []
    try:
        url = ("https://api.telegram.org/bot%s/getUpdates?offset=%d&limit=10&timeout=0"
               % (TELEGRAM_TOKEN, telegram_offset))
        # timeout=0 en la URL = sin long polling en Telegram;
        # timeout=... en requests = tiempo limite de operaciones del socket.
        r = requests.get(url, timeout=TELEGRAM_HTTP_TIMEOUT_S)
        if r.status_code != 200:
            print("Telegram getUpdates: HTTP", r.status_code)
            return
        respuesta = r.json()
        if not respuesta.get("ok"):
            print("Telegram getUpdates: error API")
            return
        for update in respuesta.get("result", []):
            nuevo_offset = int(update["update_id"]) + 1
            # Ignorar por seguridad cualquier actualizacion ya confirmada.
            if nuevo_offset <= telegram_offset:
                continue
            telegram_offset = nuevo_offset
            mensaje = update.get("message", {})
            chat = mensaje.get("chat", {})
            if str(chat.get("id", "")) != str(TELEGRAM_CHAT_ID):
                continue  # Nunca aceptar ordenes de otros chats
            texto = mensaje.get("text", "")
            if isinstance(texto, str) and texto.startswith("/"):
                ordenes.append(texto)
    except Exception as e:
        print("Telegram: error consultando comandos:", e)
        return
    finally:
        if r is not None:
            try:
                r.close()
            except Exception:
                pass
        gc.collect()

    # Enviar las respuestas DESPUES de cerrar getUpdates (menos sockets/heap).
    for texto in ordenes:
        try:
            print("Telegram: comando recibido:", texto)
            telegram_ejecutar_comando(texto)
        except Exception as e:
            print("Telegram: error procesando comando:", e)


# =====================================================================
#  MQTT: publicacion de eventos pequenos hacia broker de pruebas
# =====================================================================
def mqtt_cerrar():
    """Libera la conexion MQTT para poder reconectar mas adelante."""
    global mqtt_cliente
    cliente = mqtt_cliente
    mqtt_cliente = None
    if cliente is not None:
        try:
            cliente.disconnect()
        except Exception:
            try:
                if cliente.sock is not None:
                    cliente.sock.close()
            except Exception:
                pass


def mqtt_conectar():
    """Reutiliza una sesion MQTT; reconecta solo si hace falta."""
    global mqtt_cliente, mqtt_ultimo_ping, mqtt_ultimo_intento
    if not MQTT_ACTIVO or not wifi_activo():
        return False
    if mqtt_cliente is not None:
        return True

    ahora = time.ticks_ms()
    if (mqtt_ultimo_intento is not None and
            time.ticks_diff(ahora, mqtt_ultimo_intento) < MQTT_REINTENTO_S * 1000):
        return False
    mqtt_ultimo_intento = ahora
    cliente = None
    try:
        from umqtt.simple import MQTTClient
        import machine
        from ubinascii import hexlify
        # ID propio de cada ESP32: evita colisiones de Client ID.
        client_id = b"esp32cam_" + hexlify(machine.unique_id())
        cliente = MQTTClient(
            client_id=client_id,
            server=MQTT_BROKER,
            port=MQTT_PUERTO,
            user=MQTT_USUARIO.encode() if MQTT_USUARIO else None,
            password=MQTT_PASSWORD.encode() if MQTT_PASSWORD else None,
            keepalive=MQTT_KEEPALIVE_S,
        )
        cliente.connect()
        mqtt_cliente = cliente
        mqtt_ultimo_ping = time.ticks_ms()
        print("MQTT: conectado (sesion persistente)")
        return True
    except Exception as e:
        print("MQTT: no se pudo conectar a %s:%d: %s" % (MQTT_BROKER, MQTT_PUERTO, e))
        if isinstance(e, IndexError):
            print("MQTT: respuesta vacia o incompleta del broker al conectar")
        elif str(e) == "3":
            print("MQTT: broker no disponible (CONNACK 3)")
        elif "ECONNRESET" in str(e):
            print("MQTT: conexion cerrada por servidor o red")
        if cliente is not None:
            try:
                if cliente.sock is not None:
                    cliente.sock.close()
            except Exception:
                pass
        return False


def mqtt_publicar(topic, datos):
    """Publica metadatos sin reconectar en cada alerta ni afectar Telegram."""
    global mqtt_ultimo_ping
    if not mqtt_conectar():
        print("MQTT: mensaje no enviado (sin conexion al broker)")
        return False
    try:
        payload = json.dumps(datos).encode("utf-8")
        mqtt_cliente.publish(topic, payload, qos=0)
        mqtt_ultimo_ping = time.ticks_ms()
        print("MQTT: publicado", topic)
        return True
    except Exception as e:
        print("MQTT: fallo al publicar; se reconectara en otro intento:", e)
        mqtt_cerrar()
        return False


def mqtt_mantenimiento():
    """Envia PING de forma poco frecuente para conservar la sesion ociosa.

    No intenta conectar en cada vuelta del bucle: las conexiones iniciales
    y las reconexiones se intentan al arrancar o al publicar una alerta.
    """
    global mqtt_ultimo_ping
    if mqtt_cliente is None:
        return
    if not wifi_activo():
        mqtt_cerrar()
        return
    ahora = time.ticks_ms()
    if (mqtt_ultimo_ping is not None and
            time.ticks_diff(ahora, mqtt_ultimo_ping) < MQTT_PING_INTERVALO_S * 1000):
        return
    try:
        # Si el broker envio un PINGRESP anterior, se descarta sin bloquear.
        mqtt_cliente.check_msg()
        mqtt_cliente.ping()
        mqtt_ultimo_ping = ahora
    except Exception as e:
        print("MQTT: conexion perdida; se reconectara:", e)
        mqtt_cerrar()


def mqtt_resultado_telegram(evento_id, estado):
    mqtt_publicar(MQTT_TOPIC_TELEGRAM, {
        "id": evento_id,
        "estado": estado,
        "fecha": marca_tiempo(),
    })


# =====================================================================
#  CÁMARA
# =====================================================================
def iniciar_camara():
    """Inicializa y prueba capturas sin asumir que el firmware soporta fb_count."""
    global fb_unico_disponible
    for intento in range(3):
        try:
            try:
                camera.deinit()
            except Exception:
                pass
            gc.collect()
            time.sleep_ms(500)
            if INTENTAR_FB_UNICO and fb_unico_disponible is not False:
                try:
                    resultado = camera.init(0,
                                            format=camera.GRAYSCALE,
                                            framesize=FRAMESIZE,
                                            xclk_freq=camera.XCLK_10MHz,
                                            fb_location=camera.PSRAM,
                                            fb_count=1)
                    fb_unico_disponible = True
                    if resultado is False:
                        raise RuntimeError("camera.init(fb_count=1) devolvio False")
                    print("Camara: fb_count=1 aceptado por firmware")
                except TypeError as e:
                    # La API antigua del modulo 'camera' a menudo no expone
                    # fb_count, incluso si el driver C usa un unico buffer.
                    fb_unico_disponible = False
                    print("Firmware sin opcion fb_count=1; se usa configuracion original:", e)
                    try:
                        camera.deinit()
                    except Exception:
                        pass
                    time.sleep_ms(250)
                    resultado = camera.init(0,
                                            format=camera.GRAYSCALE,
                                            framesize=FRAMESIZE,
                                            xclk_freq=camera.XCLK_10MHz,
                                            fb_location=camera.PSRAM)
            else:
                resultado = camera.init(0,
                                        format=camera.GRAYSCALE,
                                        framesize=FRAMESIZE,
                                        xclk_freq=camera.XCLK_10MHz,
                                        fb_location=camera.PSRAM)
            if resultado is False:
                raise RuntimeError("camera.init() devolvio False")
            time.sleep_ms(500)
            for i in range(4):
                frame = camera.capture()
                if frame and len(frame) == ANCHO * ALTO:
                    frame = None
                    print("Camara lista (%dx%d)" % (ANCHO, ALTO))
                    return
                frame = None
                time.sleep_ms(350)
            raise RuntimeError("capturas iniciales vacias o incompletas")
        except Exception as e:
            print("Fallo al iniciar la camara (%d/3): %s" % (intento + 1, e))
            time.sleep_ms(700)
    raise RuntimeError("No se ha podido iniciar la camara")


def tomar_foto():
    """Devuelve una captura gris valida, en bytes independientes del driver."""
    ultimo_error = "sin captura"
    for intento in range(3):
        try:
            frame = camera.capture()
            if frame:
                if len(frame) == ANCHO * ALTO:
                    # Copia independiente del buffer del controlador.
                    # bytearray(frame) fuerza una copia incluso si ya era bytes.
                    return bytearray(frame)
                ultimo_error = "fotograma incompleto: %d bytes" % len(frame)
            else:
                ultimo_error = "captura vacia"
        except Exception as e:
            ultimo_error = str(e)
        time.sleep_ms(350)
    raise RuntimeError("Error de camara tras 3 intentos: " + ultimo_error)


# Tabla CRC32 para PNG. Calculada una sola vez y reutilizada.
_PNG_CRC_TABLA = None


def _crc32_png(datos):
    global _PNG_CRC_TABLA
    if _PNG_CRC_TABLA is None:
        tabla = []
        for i in range(256):
            c = i
            for _ in range(8):
                if c & 1:
                    c = 0xEDB88320 ^ (c >> 1)
                else:
                    c >>= 1
            tabla.append(c)
        _PNG_CRC_TABLA = tabla
    crc = 0xFFFFFFFF
    for byte in datos:
        crc = _PNG_CRC_TABLA[(crc ^ byte) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def _adler32_png(datos):
    a = 1
    b = 0
    for pos in range(0, len(datos), 5552):
        fin = min(pos + 5552, len(datos))
        for i in range(pos, fin):
            a += datos[i]
            b += a
        a %= 65521
        b %= 65521
    return (b << 16) | a


def _escribir_chunk_png(f, tipo, datos):
    f.write(struct.pack(">I", len(datos)))
    f.write(tipo)
    f.write(datos)
    f.write(struct.pack(">I", _crc32_png(tipo + datos)))


def guardar_png(nombre, datos):
    """Convierte GRAYSCALE 8 bits a PNG sin librerias externas.

    PNG usa DEFLATE con bloques sin compresion: se genera de forma sencilla
    en MicroPython sin instalar PIL, zlib ni cambiar camera.GRAYSCALE.
    La foto se ve en el chat de Telegram con sendPhoto.
    """
    if len(datos) != ANCHO * ALTO:
        raise ValueError("Tamano de imagen inesperado: %d" % len(datos))
    factor = REDUCCION_IMAGEN_ALERTA
    if factor not in (1, 2):
        raise ValueError("REDUCCION_IMAGEN_ALERTA debe valer 1 o 2")
    w = ANCHO // factor
    h = ALTO // factor

    # Cada fila de un PNG en escala de grises comienza con 0 (filtro None).
    raw = bytearray((w + 1) * h)
    pos = 0
    for y in range(h):
        origen = y * factor * ANCHO
        # raw[pos] = 0 por defecto (sin filtro)
        for x in range(w):
            raw[pos + 1 + x] = datos[origen + x * factor]
        pos += w + 1

    # Flujo zlib valido: cabecera 78 01 + DEFLATE tipo almacenado + Adler32.
    zdata = bytearray(b"\x78\x01")
    tam = len(raw)
    pos = 0
    while pos < tam:
        n = min(65535, tam - pos)
        es_ultimo = 1 if pos + n == tam else 0
        zdata.append(es_ultimo)
        zdata.extend(struct.pack("<HH", n, 65535 - n))
        zdata.extend(raw[pos:pos + n])
        pos += n
    zdata.extend(struct.pack(">I", _adler32_png(raw)))

    with open(nombre, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
        _escribir_chunk_png(f, b"IHDR", ihdr)
        _escribir_chunk_png(f, b"IDAT", zdata)
        _escribir_chunk_png(f, b"IEND", b"")
    del raw, zdata
    gc.collect()
    print("PNG alerta %dx%d: %d bytes" % (w, h, os.stat(nombre)[6]))


# =====================================================================
#  COMPARACIÓN (compilada con viper para que sea rápida)
# =====================================================================
@micropython.viper
def _comparar_viper(a, b, n: int, umbral: int, out):
    pa = ptr8(a)
    pb = ptr8(b)
    res = ptr32(out)
    suma = 0
    distintos = 0
    for i in range(n):
        x = int(pa[i])
        y = int(pb[i])
        if x > y:
            d = x - y
        else:
            d = y - x
        suma += d
        if d > umbral:
            distintos += 1
    res[0] = suma
    res[1] = distintos


def comparar(a, b):
    n = ANCHO * ALTO
    if len(a) != n or len(b) != n:
        raise ValueError("Comparacion con fotograma incompleto")
    out = bytearray(8)
    _comparar_viper(a, b, n, UMBRAL_PIXEL, out)
    suma, distintos = struct.unpack("<II", out)
    return suma / n, distintos * 100 / n


# =====================================================================
#  ALERTAS
# =====================================================================
def en_enfriamiento():
    """Comprueba si todavia no puede emitirse otra alerta."""
    return (ultima_alerta is not None and
            time.ticks_diff(time.ticks_ms(), ultima_alerta) < ENFRIAMIENTO_S * 1000)


def gestionar_alerta(actual, media, porcentaje):
    """Una alerta confirmada: notificacion MQTT y luego fotografia Telegram."""
    global n_alertas, ultima_alerta
    if en_enfriamiento():
        return "ALERTA (no enviada: enfriamiento)"
    n_alertas += 1
    nombre = "alerta_%04d.png" % n_alertas
    liberar_espacio(1)
    guardar_png(nombre, actual)
    ultima_alerta = time.ticks_ms()

    # ID unico para asociar la deteccion y el resultado posterior de Telegram.
    # El PC recibe el evento ANTES del envio HTTPS, que puede durar segundos.
    evento_id = "%s_%04d" % (str(time.time()), n_alertas)
    mqtt_publicar(MQTT_TOPIC_ALERTAS, {
        "id": evento_id,
        "fecha": marca_tiempo(),
        "porcentaje": round(porcentaje, 2),
        "media": round(media, 2),
        "archivo": nombre,
    })

    if not TELEGRAM_ACTIVO:
        mqtt_resultado_telegram(evento_id, "desactivado")
        return "ALERTA guardada (%s; Telegram desactivado)" % nombre
    if not wifi_activo() and not conectar_wifi():
        mqtt_resultado_telegram(evento_id, "sin_wifi")
        return "ALERTA guardada (%s; sin WiFi)" % nombre

    caption = "Cambio detectado\n%s\nPixeles cambiados: %.2f %%\nDiferencia media: %.2f / 255" % (
        marca_tiempo(), porcentaje, media)
    inicio_http = time.ticks_ms()
    ok = enviar_archivo(nombre, caption)
    print("Telegram: envio HTTP %.1f s" %
          (time.ticks_diff(time.ticks_ms(), inicio_http) / 1000))
    ultima_alerta = time.ticks_ms()
    mqtt_resultado_telegram(evento_id, "enviado" if ok else "error")
    if ok:
        return "ALERTA enviada (%s)" % nombre
    return "ALERTA guardada (%s; error al enviar)" % nombre


# =====================================================================
#  BUCLE DE VIGILANCIA
# =====================================================================
def estabilizar_camara(segundos, descripcion="Estabilizando exposicion"):
    """Descarta capturas durante un periodo medido desde la ultima inicializacion.

    Un frame del tamano correcto puede tener iluminacion/exposicion inestable.
    Devolver la ultima foto valida no garantiza que este quieta; por ello
    tambien se aplica un rearme por comparaciones tranquilas en vigilar().
    """
    print("%s (%d s)..." % (descripcion, segundos))
    t0 = time.ticks_ms()
    validas = 0
    while time.ticks_diff(time.ticks_ms(), t0) < segundos * 1000:
        try:
            frame = camera.capture()
            if frame and len(frame) == ANCHO * ALTO:
                validas += 1
            frame = None
        except Exception as e:
            print("  Captura de estabilizacion fallida:", e)
        time.sleep_ms(600)
    foto = tomar_foto()
    print("Referencia actualizada despues de estabilizar (%d capturas validas descartadas)" % validas)
    return foto


def vigilar():
    global dormir_hasta, rearmar_tras_pausa
    # Primera referencia despues del calentamiento, no al iniciar el driver.
    previo = estabilizar_camara(ESTABILIZACION_S)
    escribir_log("%s | INICIO vigilancia (%dx%d, cada %d s, umbral %.1f %%)" % (
        marca_tiempo(), ANCHO, ALTO, INTERVALO_S, UMBRAL_AVISO), True)
    ultima_captura = time.ticks_ms()
    errores = 0
    enviando_alerta = False

    # Tras cualquier alerta o reinicio, NO reactivar hasta comprobar
    # varias comparaciones consecutivas con la escena estable.
    armado = True
    muestras_estables = 0

    while True:
        # MQTT y Telegram utilizan red; una llamada bloqueante puede posponer
        # la siguiente foto aunque INTERVALO_S sea 3.
        t_red = time.ticks_ms()
        mqtt_mantenimiento()
        retraso_mqtt = time.ticks_diff(time.ticks_ms(), t_red)
        if DIAGNOSTICAR_RETRASOS and retraso_mqtt >= RETRASO_AVISO_MS:
            print("TIEMPOS: MQTT mantenimiento %.2f s" % (retraso_mqtt / 1000))

        # Mientras /dormir esta activo, seguimos comprobando /despertar.
        if dormir_hasta is not None:
            t_red = time.ticks_ms()
            telegram_revisar_comandos()
            retraso_telegram = time.ticks_diff(time.ticks_ms(), t_red)
            if DIAGNOSTICAR_RETRASOS and retraso_telegram >= RETRASO_AVISO_MS:
                print("TIEMPOS: Telegram getUpdates/comandos %.2f s" % (retraso_telegram / 1000))
            # Un comando /despertar puede haber anulado dormir_hasta.
            if dormir_hasta is not None:
                if time.ticks_diff(time.ticks_ms(), dormir_hasta) < 0:
                    time.sleep_ms(ESPERA_BUCLE_MS)
                    continue
                # Ha terminado la pausa; avisamos antes de tomar nueva referencia.
                dormir_hasta = None
                rearmar_tras_pausa = True
                escribir_log("%s | Fin de pausa simulada" % marca_tiempo(), True)
                if TELEGRAM_ACTIVO and wifi_activo():
                    enviar_mensaje("Fin de la pausa. Reanudando vigilancia.")

        if rearmar_tras_pausa:
            # No comparar un frame antiguo con el nuevo tras la pausa/HTTPS.
            rearmar_tras_pausa = False
            previo = estabilizar_camara(
                RECUPERACION_ENVIO_S,
                "Actualizando referencia despues de la pausa")
            ultima_captura = time.ticks_ms()
            armado = False
            muestras_estables = 0
            errores = 0
            escribir_log("%s | Vigilancia en rearme tras pausa" % marca_tiempo(), True)
            continue

        # El estado "enviando" tambien se mantiene explicito, aunque
        # urequests.post es bloqueante y no puede coincidir con este bucle.
        if enviando_alerta:
            time.sleep_ms(ESPERA_BUCLE_MS)
            continue
        intervalo_ms = (INTERVALO_S * 1000 if armado else INTERVALO_REARME_MS)
        restante = intervalo_ms - time.ticks_diff(time.ticks_ms(), ultima_captura)
        if restante > 0:
            time.sleep_ms(min(restante, ESPERA_BUCLE_MS))
            continue
        ahora_captura = time.ticks_ms()
        desfase = time.ticks_diff(ahora_captura, ultima_captura) - intervalo_ms
        if DIAGNOSTICAR_RETRASOS and desfase >= RETRASO_AVISO_MS:
            print("TIEMPOS: siguiente captura se retraso %.2f s (objetivo %d s)" %
                  (desfase / 1000, intervalo_ms // 1000))
        ultima_captura = ahora_captura

        try:
            t_foto = time.ticks_ms()
            actual = tomar_foto()
            demora_foto = time.ticks_diff(time.ticks_ms(), t_foto)
            if DIAGNOSTICAR_RETRASOS and demora_foto >= RETRASO_AVISO_MS:
                print("TIEMPOS: camera.capture %.2f s" % (demora_foto / 1000))
            media, porcentaje = comparar(previo, actual)
            estado = "ok"
            referencia_renovada = False

            if not armado:
                # Tras reiniciar el sensor hay fotogramas que, aunque tengan
                # 320x240 bytes, pueden estar desajustados. NO son alertas.
                if porcentaje <= UMBRAL_ESTABLE:
                    muestras_estables += 1
                    if muestras_estables >= MUESTRAS_ESTABLES_REARME:
                        armado = True
                        muestras_estables = 0
                        estado = "REARMADA (escena estable)"
                    else:
                        estado = "estabilizando (%d/%d)" % (
                            muestras_estables, MUESTRAS_ESTABLES_REARME)
                else:
                    muestras_estables = 0
                    estado = "esperando estabilidad (sin alerta)"

            elif porcentaje >= UMBRAL_AVISO:
                pico = porcentaje
                confirmada = True
                if CONFIRMAR_ALERTA:
                    time.sleep_ms(ESPERA_CONFIRMACION_MS)
                    # Se compara contra la MISMA referencia previa estable.
                    actual = tomar_foto()
                    media, porcentaje = comparar(previo, actual)
                    confirmada = porcentaje >= UMBRAL_AVISO

                if not confirmada:
                    estado = "descartada (pico %.1f %%, no se confirma)" % pico
                else:
                    # El evento ya ha ocurrido. NO volver a enviar la misma
                    # escena tras el cooldown ni durante la recuperacion.
                    armado = False
                    muestras_estables = 0
                    # El envio se hace sin apagar ni reinicializar el driver.
                    # IMPORTANTE: urequests.post() bloquea este hilo, de modo
                    # que NO hay capturas simultaneas mientras se envia.
                    va_a_enviar = (MANTENER_CAMARA_EN_ENVIO and
                                   TELEGRAM_ACTIVO and
                                   not en_enfriamiento())
                    if va_a_enviar:
                        inicio_envio = time.ticks_ms()
                        enviando_alerta = True
                        escribir_log("%s | ENVIO Telegram; camara sigue inicializada; deteccion suspendida" %
                                     marca_tiempo(), True)
                        try:
                            estado = gestionar_alerta(actual, media, porcentaje)
                        finally:
                            enviando_alerta = False
                            # Los fotogramas de antes de HTTPS ya NO sirven
                            # como referencia: puede haber cambiado la escena
                            # o quedar un fotograma viejo en el controlador.
                            actual = None
                            previo = None
                            gc.collect()
                            previo = estabilizar_camara(
                                RECUPERACION_ENVIO_S,
                                "Renovando referencia tras Telegram (sin reiniciar camara)")
                            ultima_captura = time.ticks_ms()
                            referencia_renovada = True
                            armado = False
                            muestras_estables = 0
                            duracion = time.ticks_diff(time.ticks_ms(), inicio_envio) / 1000
                            escribir_log("%s | VIGILANCIA REANUDADA (envio + recuperacion %.1f s; esperando estabilidad)" %
                                         (marca_tiempo(), duracion), True)
                    else:
                        # Telegram desactivado, en enfriamiento o modo alternativo.
                        # Seguimos desarmados hasta observar una escena estable.
                        estado = gestionar_alerta(actual, media, porcentaje)

            if estado != "ok" or porcentaje >= UMBRAL_LOG:
                escribir_log("%s | media %.2f | cambiados %.2f %% | %s" % (
                    marca_tiempo(), media, porcentaje, estado), estado != "ok")

            if not referencia_renovada:
                # Importante: incluso con alertas bloqueadas, renovar referencia
                # para que una escena que se ha quedado quieta no dispare spam.
                previo = actual
            errores = 0
            gc.collect()

        except Exception as e:
            errores += 1
            escribir_log("%s | ERROR (%d): %s" % (marca_tiempo(), errores, e), True)
            if errores >= 3:
                try:
                    print("Recuperando la camara despues de un error...")
                    iniciar_camara()
                    previo = estabilizar_camara(
                        ESTABILIZACION_REINICIO_S,
                        "Estabilizando camara despues de un error")
                    ultima_captura = time.ticks_ms()
                    errores = 0
                    armado = False
                    muestras_estables = 0
                    escribir_log("%s | Camara reiniciada; esperando estabilidad" %
                                 marca_tiempo(), True)
                except Exception as e2:
                    escribir_log("%s | Reinicio fallido: %s" % (marca_tiempo(), e2), True)
                    if errores >= 10:
                        raise RuntimeError("Camara irrecuperable tras 10 errores")
            time.sleep_ms(500)

        # CONSULTAR COMANDOS DESPUES de cada ciclo de captura, nunca justo
        # antes de la fotografia programada. Si aun no toca consultar,
        # telegram_revisar_comandos() vuelve inmediatamente sin usar HTTPS.
        t_red = time.ticks_ms()
        telegram_revisar_comandos()
        retraso_telegram = time.ticks_diff(time.ticks_ms(), t_red)
        if DIAGNOSTICAR_RETRASOS and retraso_telegram >= RETRASO_AVISO_MS:
            print("TIEMPOS: Telegram getUpdates/comandos %.2f s" % (retraso_telegram / 1000))


# =====================================================================
#  PROGRAMA PRINCIPAL
# =====================================================================
try:
    limpiar()
    wifi_ok = conectar_wifi()
    if wifi_ok:
        sincronizar_hora()
    # Aviso de arranque ANTES de activar el controlador de la camara.
    if TELEGRAM_ACTIVO and wifi_activo():
        enviar_mensaje("ESP32-CAM conectada; iniciando vigilancia\n%s" % marca_tiempo())
    # Iniciar recepcion de comandos ANTES de encender el sensor.
    if TELEGRAM_COMANDOS_ACTIVOS and TELEGRAM_ACTIVO and wifi_activo():
        telegram_inicializar_comandos()
    # MQTT se conecta antes de iniciar el driver de la camara.
    if MQTT_ACTIVO and wifi_activo():
        mqtt_conectar()
    iniciar_camara()
    vigilar()
except KeyboardInterrupt:
    print("\nVigilancia detenida por el usuario")
except Exception as e:
    escribir_log("%s | ERROR FATAL: %s" % (marca_tiempo(), e), True)
    raise
finally:
    volcar_log()
    mqtt_cerrar()
    try:
        camera.deinit()
    except Exception:
        pass
    print("Archivos en la placa:")
    for nombre in os.listdir():
        print("  ", nombre)


