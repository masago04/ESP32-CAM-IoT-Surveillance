import camera
import gc
import os
import time
from machine import Pin

# ---------- Configuración ----------
PIN_BOTON = 13          # Botón entre GPIO13 y GND
UMBRAL_PIXEL = 25       # Cuánto debe cambiar un píxel (0-255) para contarlo como "distinto"
UMBRAL_AVISO = 5.0      # % de píxeles distintos a partir del cual se avisa de cambio

boton = Pin(PIN_BOTON, Pin.IN, Pin.PULL_UP)


# ---------- Limpieza ----------
def limpiar():
    """Borra fotos de ejecuciones anteriores y libera memoria."""
    borrados = 0
    for nombre in os.listdir():
        if nombre.endswith(".jpg") or nombre.endswith(".raw"):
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
    # Calentamiento: las primeras capturas salen mal mientras el sensor ajusta la exposición
    for _ in range(5):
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


def esperar_pulsacion():
    # Mientras esperamos, seguimos leyendo fotogramas para que la cámara no se quede parada
    while boton.value() == 1:       # sin pulsar = 1 (pull-up)
        camera.capture()            # el resultado se descarta
        time.sleep_ms(100)
    time.sleep_ms(50)               # antirrebote
    while boton.value() == 0:       # esperar a que se suelte
        time.sleep_ms(10)
    time.sleep_ms(50)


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

while True:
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
    print("(comparación: %d ms)" % time.ticks_diff(time.ticks_ms(), t0))
    print("Diferencia media: %.2f / 255" % media)
    print("Píxeles que han cambiado: %.2f %%" % porcentaje)

    if porcentaje >= UMBRAL_AVISO:
        print("*** AVISO: hay diferencias notables entre las dos imágenes ***")
    else:
        print("Sin cambios importantes.")

    del foto1, foto2
    gc.collect()
