import camera
import gc
import os
import struct
import time
from machine import Pin

# ---------- Configuración ----------
PIN_BOTON = 13          # Botón entre GPIO13 y GND
UMBRAL_PIXEL = 25       # Cuánto debe cambiar un píxel (0-255) para contarlo como "distinto"
UMBRAL_AVISO = 5.0      # % de píxeles distintos a partir del cual se avisa de cambio
ANCHO = 160
ALTO = 120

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

# ---------- Cámara ----------
def iniciar_camara():
    try:
        camera.deinit()
    except Exception:
        pass
    time.sleep_ms(200)
    camera.init(0,
                format=camera.GRAYSCALE,
                framesize=camera.FRAME_QQVGA,        # 160x120
                xclk_freq=camera.XCLK_10MHz,
                fb_location=camera.PSRAM)
    for _ in range(5):                               # calentamiento del sensor
        camera.capture()
        time.sleep_ms(150)
    print("Cámara lista")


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
    # Mientras esperamos, seguimos leyendo fotogramas para que la cámara no se quede parada
    while boton.value() == 1:
        camera.capture()
        time.sleep_ms(100)
    time.sleep_ms(50)               # antirrebote
    while boton.value() == 0:
        time.sleep_ms(10)
    time.sleep_ms(50)


# ---------- Guardado ----------
def guardar_bmp(nombre, datos):
    """Guarda una imagen en gris (1 byte por píxel) como BMP de 8 bits."""
    if len(datos) != ANCHO * ALTO:
        raise ValueError("Tamaño inesperado: %d bytes" % len(datos))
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


def guardar_resultados(media, porcentaje, aviso):
    with open("resultados.txt", "w") as f:
        f.write("Diferencia media: %.2f / 255\n" % media)
        f.write("Pixeles cambiados: %.2f %%\n" % porcentaje)
        f.write("Umbral de pixel: %d\n" % UMBRAL_PIXEL)
        f.write("Umbral de aviso: %.1f %%\n" % UMBRAL_AVISO)
        f.write("Resultado: %s\n" % ("DIFERENCIAS NOTABLES" if aviso else "Sin cambios importantes"))
    print("Guardado: resultados.txt")


# ---------- Comparación ----------
def comparar(a, b):
    n = min(len(a), len(b))
    suma = 0
    distintos = 0
    for i in range(n):
        d = a[i] - b[i]
        if d < 0:
            d = -d
        suma += d
        if d > UMBRAL_PIXEL:
            distintos += 1
    return suma / n, distintos * 100 / n


# ---------- Programa principal ----------
limpiar()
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
media, porcentaje = comparar(foto1, foto2)
aviso = porcentaje >= UMBRAL_AVISO
print("Diferencia media: %.2f / 255" % media)
print("Píxeles que han cambiado: %.2f %%" % porcentaje)
if aviso:
    print("*** AVISO: hay diferencias notables entre las dos imágenes ***")
else:
    print("Sin cambios importantes.")

print("\nGuardando archivos...")
guardar_bmp("foto1.bmp", foto1)
guardar_bmp("foto2.bmp", foto2)
guardar_resultados(media, porcentaje, aviso)

camera.deinit()
del foto1, foto2
gc.collect()

print("\nPrograma finalizado. Archivos en la placa:")
for nombre in os.listdir():
    print("  ", nombre)
print("Descárgalos desde Thonny: Ver > Archivos, clic derecho > Descargar a...")
