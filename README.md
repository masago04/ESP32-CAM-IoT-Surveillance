# 📷 ESP32-CAM · Sistema de vigilancia IoT

**Monitorización de cambios en imágenes con MicroPython, alertas fotográficas por Telegram, notificaciones MQTT y control remoto.**

![Plataforma](https://img.shields.io/badge/Plataforma-ESP32--CAM-315A7A?style=for-the-badge)
![Lenguaje](https://img.shields.io/badge/Lenguaje-MicroPython-3178C6?style=for-the-badge)
![Protocolos](https://img.shields.io/badge/Protocolos-Wi--Fi%20%7C%20HTTPS%20%7C%20MQTT-138A76?style=for-the-badge)
![Estado](https://img.shields.io/badge/Estado-Prototipo%20acad%C3%A9mico-E8A33F?style=for-the-badge)

> Un pequeño dispositivo capaz de observar una escena, identificar cambios relevantes y comunicar lo ocurrido sin necesidad de transmitir vídeo de forma continua.

![Arquitectura general del sistema](docs/img/arquitectura_general.png)

## ✨ Funcionalidades

| 📌 Función | ⚙️ Implementación |
|---|---|
| **Vigilancia periódica** | Capturas QVGA (320 × 240) en escala de grises, con intervalo configurable (3 s por defecto). |
| **Detección de cambios** | Comparación píxel a píxel con umbrales y segunda captura de confirmación. |
| **Alertas visuales** | Generación de PNG de 160 × 120 y envío mediante `sendPhoto` de Telegram. |
| **Eventos MQTT** | Publicación de metadatos de detecciones y del estado de envío a Telegram. |
| **Control remoto** | Comandos de Telegram para cambiar el muestreo, pausar, reanudar y consultar el estado. |
| **Recuperación** | Estabilización de la cámara, renovación de referencia, rearme y reintentos limitados. |
| **Gestión de recursos** | Límite de capturas guardadas, rotación de logs y liberación de memoria. |

## 🧭 ¿Cómo funciona?

```mermaid
flowchart TD
    A["ESP32-CAM: captura periódica"] --> B["Comparación con referencia"]
    B --> C{"¿Cambio significativo?"}
    C -- "No" --> A
    C -- "Sí" --> D["Segunda captura de confirmación"]
    D --> E{"¿Se confirma?"}
    E -- "No" --> A
    E -- "Sí" --> F["Guardar imagen PNG"]
    F --> G["Publicar evento MQTT"]
    G --> H["Enviar fotografía por Telegram"]
    H --> I["Publicar resultado MQTT"]
    I --> J["Renovar referencia y rearmar"]
    J --> A
    K["Comandos de Telegram"] -. "Consulta periódica" .-> L["Cambiar intervalo / pausar / reanudar"]
    L -. "Control" .-> A
```

**Nota técnica:** la detección identifica *cambios entre imágenes*, que pueden deberse a movimiento o a variaciones de iluminación. Las llamadas HTTPS son bloqueantes y pueden retrasar el intervalo de muestreo configurado.

<details>
<summary><strong>🔎 Ver el diagrama detallado de vigilancia</strong></summary>

![Flujo de vigilancia](docs/img/flujo_vigilancia.png)

</details>

## 🛠️ Tecnologías

| Componente | Uso |
|---|---|
| **ESP32-CAM + OV2640** | Adquisición de imágenes y ejecución del programa. |
| **MicroPython** | Lógica de vigilancia y gestión de recursos. |
| **Wi-Fi + NTP** | Acceso a la red y sincronización horaria. |
| **Telegram Bot API (HTTPS)** | Fotografías, avisos y órdenes remotas. |
| **MQTT (`umqtt.simple`)** | Publicación ligera de eventos en un broker. |
| **Thonny + USB-UART** | Instalación, desarrollo y pruebas. |

## 🎛️ Control remoto desde Telegram

| Comando | Acción |
|---|---|
| `/intervalo 5` | Cambia el intervalo de muestreo a 5 segundos. |
| `/dormir 30` | Pausa la vigilancia durante 30 segundos. |
| `/despertar` | Reanuda la vigilancia antes del fin de la pausa. |
| `/estado` | Consulta estado, intervalo y umbral. |
| `/ayuda` | Muestra los comandos disponibles. |

> `/dormir` realiza una **pausa lógica**, no activa `deep sleep`: la placa continúa encendida para poder recibir `/despertar`.

## 📂 Evolución del proyecto

Las versiones conservan los pasos principales del desarrollo incremental:

| Archivo | Evolución incorporada |
|---|---|
| [`01_prueba_captura_jpeg.py`](01_prueba_captura_jpeg.py) | Captura y guardado JPEG. |
| [`02_prueba_comparacion_manual.py`](02_prueba_comparacion_manual.py) | Comparación manual mediante pulsador. |
| [`03_prueba_comparacion_bmp.py`](03_prueba_comparacion_bmp.py) | Guardado BMP y resultados. |
| [`04_prueba_comparacion_avanzada.py`](04_prueba_comparacion_avanzada.py) | Optimización con `@micropython.viper`. |
| [`05_prueba_comparacion_telegram.py`](05_prueba_comparacion_telegram.py) | Primeras notificaciones a Telegram. |
| [`06_vigilante_telegram.py`](06_vigilante_telegram.py) | Vigilancia automática y confirmación de alertas. |
| [`07_vigilante_mqtt_bmp.py`](07_vigilante_mqtt_bmp.py) | Publicación de eventos mediante MQTT. |
| [`08_vigilante_mqtt_png.py`](08_vigilante_mqtt_png.py) | Fotografías PNG visibles en Telegram. |
| **[`09_vigilante_mqtt_png_control_telegram.py`](09_vigilante_mqtt_png_control_telegram.py)** | **Versión integrada: vigilancia, MQTT, PNG y control remoto.** |

## 🚀 Puesta en marcha

1. **Preparar el hardware.** Conectar la ESP32-CAM al ordenador mediante un adaptador USB-UART, utilizando niveles lógicos UART de 3,3 V. El puente `GPIO0–GND` se utiliza únicamente para entrar en modo de grabación del firmware.
2. **Instalar el firmware.** Utilizar una versión de MicroPython con soporte de cámara, como la disponible en [lemariva/micropython-camera-driver](https://github.com/lemariva/micropython-camera-driver). El proyecto se probó con `micropython_v1.21.0_camera_no_ble.bin`.
3. **Preparar MicroPython.** Abrir Thonny, seleccionar el intérprete **MicroPython (ESP32)** e instalar `umqtt.simple` si no está disponible.
4. **Configurar servicios.** En una copia local del archivo `09_vigilante_mqtt_png_control_telegram.py`, completar los valores de Wi-Fi, token y chat de Telegram y, si procede, los del broker y los *topics* MQTT.
5. **Ejecutar.** Transferir el programa a la placa y comprobar la salida de la consola. Para iniciarlo automáticamente al encender la placa, se puede adaptar como `main.py`.

> 🔐 **Nunca publiques tus claves reales.** El código compartido en GitHub debe contener solo valores de ejemplo. Si alguna contraseña o token ya estuvo expuesto, debe renovarse.

## 📡 Comunicación MQTT

MQTT transporta **metadatos, no fotografías**. El programa publica un evento cuando se confirma un cambio y otro mensaje con el resultado del envío a Telegram.

```text
pruebas/esp32cam/<identificador>/alertas
pruebas/esp32cam/<identificador>/telegram
```

Estos *topics* son ilustrativos; hay que configurar los mismos valores en el programa y en el cliente suscrito. Para una demostración puede emplearse un broker público, pero **no deben transmitirse datos privados** por un broker de pruebas sin autenticación.

## 📸 Galería de la demostración

Para documentar el montaje y las pruebas, se recomienda añadir a `docs/img/`:

- `montaje.jpg`: fotografía del montaje físico ESP32-CAM + USB-UART.
- `telegram.png`: captura del aviso con fotografía recibida en Telegram (sin datos privados).
- `mqttx.png`: captura de MQTTX Web mostrando los mensajes de detección y resultado.

Cuando estén preparadas, se pueden incluir aquí:

<!--
![Montaje del prototipo](docs/img/montaje.jpg)
![Alerta recibida en Telegram](docs/img/telegram.png)
![Eventos recibidos en MQTTX](docs/img/mqttx.png)
-->

## 📄 Memoria técnica

La memoria del proyecto describe el montaje, la instalación del firmware, la evolución de las pruebas, la arquitectura final y las decisiones de diseño. Cuando esté publicada, enlazarla aquí, por ejemplo como `docs/memoria.pdf`.

## ⚠️ Limitaciones conocidas

- **No es un sistema de reconocimiento de personas:** detecta cambios visuales significativos.
- Las capturas no son continuas; los movimientos breves entre muestras pueden pasar desapercibidos.
- Las solicitudes HTTPS a Telegram son **bloqueantes** y pueden retrasar las capturas.
- El firmware de cámara utilizado puede mostrar avisos de desbordamiento del controlador, como `EV-EOF-OVF`.
- Un broker MQTT público es apropiado para pruebas, **no para vigilancia privada en producción**.

## 📜 Licencia y atribuciones

Consultar el archivo [`LICENSE`](LICENSE) para las condiciones del código original de este repositorio, una vez incorporado. El firmware de cámara y las bibliotecas de terceros mantienen sus respectivas licencias. La memoria técnica puede distribuirse bajo condiciones diferentes a las del software.

