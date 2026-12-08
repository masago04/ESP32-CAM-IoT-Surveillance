# Codigo que toma dos fotos por boton y manda las imagenes via telegram si encuentra diferencia

import camera
import gc
import os
import struct
import time
import network
import json
from machine import Pin

try:
    import urequests as requests
except ImportError:
    import requests

# ---------- Configuración ----------
PIN_BOTON = 13          # Botón entre GPIO13 y GND
RESOLUCION = "QVGA"     # "QQVGA" (160x120), "QVGA" (320x240) o "VGA" (640x480)
UMBRAL_PIXEL = 25       # Cuánto debe cambiar un píxel (0-255) para contarlo como "distinto"
UMBRAL_AVISO = 5.0      # % de píxeles distintos a partir del cual se avisa de cambio

WIFI_SSID = "NOMBRE-WIFI"
WIFI_PASS = "CONTRASENA-WIFI"
TELEGRAM_TOKEN = "TOKEN-TELEGRAM"
TELEGRAM_CHAT_ID = "CHAT-ID-TELEGRAM"
ENVIAR_SIEMPRE = True   # True: avisa siempre (útil para probar). False: solo si hay cambios
ENVIAR_FOTO = True      # True: además del mensaje, envía la foto 2 como archivo

RESOLUCIONES = {
    "QQVGA": (160, 120, camera.FRAME_QQVGA),
    "QVGA":  (320, 240, camera.FRAME_QVGA),
    "VGA":   (640, 480, camera.FRAME_VGA),
}
ANCHO, ALTO, FRAMESIZE = RESOLUCIONES[RESOLUCION]

boton = Pin(PIN_BOTON, Pin.IN, Pin.PULL_UP)


# ---------- Limpieza ----------
def limpiar():
    """Borra archivos de ejecuciones anteriores y libera memoria."""
    borrados = 0
    for nombre in os.listdir():
        if (nombre.endswith(".jpg") or nombre.endswith(".raw")
                or nombre.endswith(".bmp") or nombre == "resultados.txt"):
            os.remove(nombre)
            borrados += 1
    gc.collect()
    print("Limpieza hecha: %d archivos borrados, memoria libre: %d bytes" % (borrados, gc.mem_free()))


# ---------- Wi-Fi y Telegram ----------
def conectar_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("Conectando a WiFi...")
        wlan.connect(WIFI_SSID, WIFI_PASS)
        t0 = time.ticks_ms()
        while not wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), t0) > 20000:
                print("No se pudo conectar a la WiFi (20 s)")
                return False
            time.sleep_ms(200)
    print("WiFi conectado, IP:", wlan.ifconfig()[0])
    return True


def wifi_activo():
    return network.WLAN(network.STA_IF).isconnected()


def enviar_mensaje(texto):
    url = "https://api.telegram.org/bot%s/sendMessage" % TELEGRAM_TOKEN
    try:
        cuerpo = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": texto}).encode("utf-8")
        r = requests.post(url, data=cuerpo,
                          headers={"Content-Type": "application/json"})
        print("Telegram (mensaje): código", r.status_code)
        print("Respuesta:", r.text)
        ok = (r.status_code == 200)
        r.close()
        return ok
    except Exception as e:
        print("Error enviando mensaje:", e)
        return False


def enviar_archivo(nombre, caption):
    """Envía un archivo como documento (Telegram lo acepta en cualquier formato)."""
    url = "https://api.telegram.org/bot%s/sendDocument" % TELEGRAM_TOKEN
    try:
        with open(nombre, "rb") as f:
            datos = f.read()
        b = "----esp32cambound"
        cabecera = (
            "--%s\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n%s\r\n"
            "--%s\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n%s\r\n"
            "--%s\r\nContent-Disposition: form-data; name=\"document\"; filename=\"%s\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n"
        ) % (b, TELEGRAM_CHAT_ID, b, caption, b, nombre)
        cuerpo = cabecera.encode() + datos + ("\r\n--%s--\r\n" % b).encode()
        r = requests.post(url, data=cuerpo,
                          headers={"Content-Type": "multipart/form-data; boundary=" + b})
        print("Telegram (archivo): código", r.status_code)
        ok = (r.status_code == 200)
        r.close()
        del cuerpo, datos
        gc.collect()
        return ok
    except Exception as e:
        print("Error enviando archivo:", e)
        return False


# ---------- Cámara ----------
def iniciar_camara():
    try:
        camera.deinit()
    except Exception:
        pass
    time.sleep_ms(200)
    camera.init(0,
                format=camera.GRAYSCALE,
                framesize=FRAMESIZE,
                xclk_freq=camera.XCLK_10MHz,
                fb_location=camera.PSRAM)
    for _ in range(5):                               # calentamiento del sensor
        camera.capture()
        time.sleep_ms(150)
    print("Cámara lista (%dx%d)" % (ANCHO, ALTO))


def tomar_foto():
    for intento in range(3):
        for _ in range(5):
            frame = camera.capture()
            if frame:
                img = bytes(frame)      # copia, para que no se sobrescriba
                gc.collect()
                return img
            time.sleep_ms(150)
        print("  Captura fallida, reiniciando cámara (intento %d)..." % (intento + 1))
        iniciar_camara()
    raise RuntimeError("La cámara no devuelve imagen")


# ---------- Botón ----------
def esperar_pulsacion():
    ultimo = time.ticks_ms()
    while boton.value() == 1:           # sin pulsar = 1 (pull-up)
        # Cada 300 ms leemos un fotograma para que la cámara no se quede parada
        if time.ticks_diff(time.ticks_ms(), ultimo) > 300:
            camera.capture()
            ultimo = time.ticks_ms()
        time.sleep_ms(5)                # el botón se lee cada 5 ms
    time.sleep_ms(50)                   # antirrebote
    while boton.value() == 0:           # esperar a que se suelte
        time.sleep_ms(10)
    time.sleep_ms(50)


# ---------- Guardado ----------
def guardar_bmp(nombre, datos):
    """Guarda una imagen en gris (1 byte por píxel) como BMP de 8 bits."""
    if len(datos) != ANCHO * ALTO:
        raise ValueError("Tamaño inesperado: %d bytes (esperados %d)" % (len(datos), ANCHO * ALTO))
    offset = 14 + 40 + 1024
    tam = offset + ANCHO * ALTO
    cabecera = b"BM" + struct.pack("<IHHI", tam, 0, 0, offset)
    info = struct.pack("<IiiHHIIiiII", 40, ANCHO, ALTO, 1, 8, 0, ANCHO * ALTO, 2835, 2835, 256, 0)
    paleta = bytearray(1024)
    for i in range(256):
        paleta[i * 4] = i
        paleta[i * 4 + 1] = i
        paleta[i * 4 + 2] = i
    with open(nombre, "wb") as f:
        f.write(cabecera)
        f.write(info)
        f.write(paleta)
        for fila in range(ALTO - 1, -1, -1):        # el BMP guarda las filas de abajo a arriba
            f.write(datos[fila * ANCHO:(fila + 1) * ANCHO])
    print("Guardado: %s" % nombre)


def guardar_resultados(media, porcentaje, aviso, ms):
    with open("resultados.txt", "w") as f:
        f.write("Resolucion: %dx%d\n" % (ANCHO, ALTO))
        f.write("Diferencia media: %.2f / 255\n" % media)
        f.write("Pixeles cambiados: %.2f %%\n" % porcentaje)
        f.write("Umbral de pixel: %d\n" % UMBRAL_PIXEL)
        f.write("Umbral de aviso: %.1f %%\n" % UMBRAL_AVISO)
        f.write("Tiempo de comparacion: %d ms\n" % ms)
        f.write("Resultado: %s\n" % ("DIFERENCIAS NOTABLES" if aviso else "Sin cambios importantes"))
    print("Guardado: resultados.txt")


# ---------- Comparación (compilada con viper para que sea rápida) ----------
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
    n = min(len(a), len(b))
    out = bytearray(8)
    _comparar_viper(a, b, n, UMBRAL_PIXEL, out)
    suma, distintos = struct.unpack("<II", out)
    return suma / n, distintos * 100 / n


# ---------- Programa principal ----------
limpiar()
wifi_ok = conectar_wifi()
iniciar_camara()

print("\n>>> Pulsa el botón para tomar la FOTO 1")
esperar_pulsacion()
foto1 = tomar_foto()
print("Foto 1 tomada (%d bytes)" % len(foto1))

print(">>> Cambia la escena y pulsa el botón para tomar la FOTO 2")
esperar_pulsacion()
foto2 = tomar_foto()
print("Foto 2 tomada (%d bytes)" % len(foto2))

print("Comparando...")
t0 = time.ticks_ms()
media, porcentaje = comparar(foto1, foto2)
ms = time.ticks_diff(time.ticks_ms(), t0)
aviso = porcentaje >= UMBRAL_AVISO
print("(comparación: %d ms)" % ms)
print("Diferencia media: %.2f / 255" % media)
print("Píxeles que han cambiado: %.2f %%" % porcentaje)
if aviso:
    print("*** AVISO: hay diferencias notables entre las dos imágenes ***")
else:
    print("Sin cambios importantes.")

print("\nGuardando archivos...")
guardar_bmp("foto1.bmp", foto1)
guardar_bmp("foto2.bmp", foto2)
guardar_resultados(media, porcentaje, aviso, ms)

camera.deinit()
del foto1, foto2
gc.collect()

# ---------- Aviso por Telegram ----------
if aviso or ENVIAR_SIEMPRE:
    if not wifi_ok or not wifi_activo():
        print("\nReconectando WiFi para enviar el aviso...")
        wifi_ok = conectar_wifi()
    if wifi_ok:
        print("\nEnviando aviso a Telegram...")
        if aviso:
            texto = "🚨 AVISO: diferencias notables detectadas"
        else:
            texto = "✅ Sin cambios importantes"
        texto += "\nPíxeles cambiados: %.2f %%\nDiferencia media: %.2f / 255" % (porcentaje, media)
        if enviar_mensaje(texto) and ENVIAR_FOTO:
            gc.collect()
            enviar_archivo("foto1.bmp", "Foto 1 (referencia)")
            time.sleep(1)
            gc.collect()
            enviar_archivo("foto2.bmp", "Foto 2 (%.1f %% de píxeles distintos)" % porcentaje)
    else:
        print("Sin WiFi: no se envía el aviso")

print("\nPrograma finalizado. Archivos en la placa:")
for nombre in os.listdir():
    print("  ", nombre)
print("Descárgalos desde Thonny: Ver > Archivos, clic derecho > Descargar a...")
