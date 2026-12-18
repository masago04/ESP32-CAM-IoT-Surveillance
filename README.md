# 📷 ESP32-CAM - Sistema de vigilancia IoT

**Monitorización de cambios en imágenes con MicroPython, alertas fotográficas por Telegram, notificaciones MQTT y control remoto.**

![Plataforma](https://img.shields.io/badge/Plataforma-ESP32--CAM-315A7A?style=for-the-badge)
![Lenguaje](https://img.shields.io/badge/Lenguaje-MicroPython-3178C6?style=for-the-badge)
![Protocolos](https://img.shields.io/badge/Protocolos-Wi--Fi%20%7C%20HTTPS%20%7C%20MQTT-138A76?style=for-the-badge)
![Estado](https://img.shields.io/badge/Estado-Prototipo%20acad%C3%A9mico-E8A33F?style=for-the-badge)

---

<h2 align="center">👨‍💻 Autores</h2>

<p align="center">
  <strong>Mario Sánchez Gómez</strong>
  &nbsp;&nbsp;•&nbsp;&nbsp;
  <strong>Francisco Javier Postigo Capellán</strong>
</p>

<p align="center">
  🎓 <strong>Universidad de Córdoba</strong><br>
  Máster en Inteligencia Computacional e Internet de las Cosas<br>
  Asignatura de Internet de las Cosas (IoT)<br>
  Curso académico 2026/2027
</p>

---

## 📖 Introducción

Este proyecto tiene como objetivo el diseño, desarrollo e implementación de un **sistema de vigilancia inteligente de bajo coste basado en Internet de las Cosas (IoT)**, utilizando una placa ESP32-CAM y el lenguaje de programación MicroPython.

El sistema es capaz de monitorizar un entorno de forma autónoma mediante la captura periódica de imágenes y su procesamiento local, identificando cambios significativos en la escena mediante técnicas de comparación de píxeles. Cuando se confirma una detección, el dispositivo envía automáticamente una alerta fotográfica a través de un bot de **Telegram** y publica información relativa al evento mediante el protocolo **MQTT**.

Además, se incorpora un mecanismo de comunicación bidireccional que permite al usuario controlar y configurar el dispositivo de forma remota desde Telegram, pudiendo modificar la frecuencia de muestreo, suspender y reanudar la vigilancia o consultar el estado del sistema.

El desarrollo se ha realizado de manera incremental, desde las primeras pruebas de adquisición y comparación de imágenes hasta la integración de todos los servicios de comunicación y control remoto. Durante este proceso, se han abordado diferentes desafíos relacionados con las limitaciones de memoria, la capacidad de procesamiento, el almacenamiento y la estabilidad de las comunicaciones del dispositivo.

Finalmente, el sistema se ha sometido a diferentes pruebas experimentales en un entorno real, evaluando su funcionamiento y la influencia de los parámetros de detección.

> 💡 **La finalidad del proyecto es demostrar cómo un dispositivo de recursos
> limitados puede integrar procesamiento de imágenes, comunicaciones IoT y
> control remoto en una solución de vigilancia autónoma, sin necesidad de
> transmitir vídeo de forma continua.**

![Montaje del sistema](docs/img/ESP32-CAM_3.jpeg)
![Montaje del sistema](docs/img/ESP32-CAM_3.jpeg)

## Funcionalidades

| Función | Implementación |
|---|---|
| **Vigilancia periódica** | Capturas QVGA (320 × 240) en escala de grises, con intervalo configurable (3 s por defecto). |
| **Detección de cambios** | Comparación píxel a píxel con umbrales y segunda captura de confirmación. |
| **Alertas visuales** | Generación de PNG de 160 × 120 y envío mediante `sendPhoto` de Telegram. |
| **Eventos MQTT** | Publicación de metadatos de detecciones y del estado de envío a Telegram. |
| **Control remoto** | Comandos de Telegram para cambiar el muestreo, pausar, reanudar y consultar el estado. |
| **Recuperación** | Estabilización de la cámara, renovación de referencia, rearme y reintentos limitados. |
| **Gestión de recursos** | Límite de capturas guardadas, rotación de logs y liberación de memoria. |

## ¿Cómo funciona?

![Arquitectura general del sistema](docs/img/arquitectura.png)

**Nota técnica:** la detección identifica *cambios entre imágenes*, que pueden deberse a movimiento o a variaciones de iluminación. Las llamadas HTTPS son bloqueantes y pueden retrasar el intervalo de muestreo configurado.

## Tecnologías

| Componente | Uso |
|---|---|
| **ESP32-CAM + OV2640** | Adquisición de imágenes y ejecución del programa. |
| **MicroPython** | Lógica de vigilancia y gestión de recursos. |
| **Wi-Fi + NTP** | Acceso a la red y sincronización horaria. |
| **Telegram Bot API (HTTPS)** | Fotografías, avisos y órdenes remotas. |
| **MQTT (`umqtt.simple`)** | Publicación ligera de eventos en un broker. |
| **Thonny + USB-UART** | Instalación, desarrollo y pruebas. |

## Control remoto desde Telegram

| Comando | Acción |
|---|---|
| `/intervalo 5` | Cambia el intervalo de muestreo a 5 segundos. |
| `/dormir 30` | Pausa la vigilancia durante 30 segundos. |
| `/despertar` | Reanuda la vigilancia antes del fin de la pausa. |
| `/estado` | Consulta estado, intervalo y umbral. |
| `/ayuda` | Muestra los comandos disponibles. |


## Evolución del proyecto

Las versiones conservan los pasos principales del desarrollo incremental (se encuentran en la carpeta `codigos_prueba`):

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

## Puesta en marcha

1. **Preparar el hardware.** Conectar la ESP32-CAM al ordenador mediante un adaptador USB-UART, utilizando niveles lógicos UART de 3,3 V. El puente `GPIO0–GND` se utiliza únicamente para entrar en modo de grabación del firmware.
2. **Instalar el firmware.** Utilizar una versión de MicroPython con soporte de cámara, como la disponible en [lemariva/micropython-camera-driver](https://github.com/lemariva/micropython-camera-driver). El proyecto se probó con `micropython_v1.21.0_camera_no_ble.bin`.
3. **Preparar MicroPython.** Abrir Thonny, seleccionar el intérprete **MicroPython (ESP32)** e instalar `umqtt.simple` si no está disponible.
4. **Configurar servicios.** En una copia local del archivo `09_vigilante_mqtt_png_control_telegram.py`, completar los valores de Wi-Fi, token y chat de Telegram y, si procede, los del broker y los *topics* MQTT.
5. **Ejecutar.** Transferir el programa a la placa y comprobar la salida de la consola. Para iniciarlo automáticamente al encender la placa, se puede adaptar como `main.py`.

> **Nunca publiques tus claves reales.** El código compartido en GitHub debe contener solo valores de ejemplo. Si alguna contraseña o token ya estuvo expuesto, debe renovarse.

## Comunicación MQTT

MQTT transporta **metadatos, no fotografías**. El programa publica un evento cuando se confirma un cambio y otro mensaje con el resultado del envío a Telegram.

```text
pruebas/esp32cam/<identificador>/alertas
pruebas/esp32cam/<identificador>/telegram
```

Estos *topics* son ilustrativos; hay que configurar los mismos valores en el programa y en el cliente suscrito. Para una demostración puede emplearse un broker público, pero **no deben transmitirse datos privados** por un broker de pruebas sin autenticación.


## Memoria técnica

La memoria del proyecto describe el montaje, la instalación del firmware, la evolución de las pruebas, la arquitectura final y las decisiones de diseño.



<p align="center">
  <a href="./Memoria_IoT_ESP32CAM_MarioSanchez_FranciscoPostigo.pdf">
    <img src="./docs/img/Portada_memoria.jpg"
         alt="Portada de la memoria"
         width="300">
  </a>
</p>


**📖 [Consultar memoria completa (PDF)](./Memoria_IoT_ESP32CAM_MarioSanchez_FranciscoPostigo.pdf)**


## Licencia y atribuciones

Consultar el archivo [`LICENSE`](LICENSE) para las condiciones del código original de este repositorio, una vez incorporado. El firmware de cámara y las bibliotecas de terceros mantienen sus respectivas licencias. La memoria técnica puede distribuirse bajo condiciones diferentes a las del software.

