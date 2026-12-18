# Importación de imágenes y fuentes por URL

## Registrar personas desde fotografías

En **Personas**, pulsa **Importar imágenes**. Puedes elegir:

- **Elegir imágenes**: uno o varios archivos de una carpeta.
- **Elegir carpeta**: los archivos compatibles de la carpeta elegida y sus subcarpetas, si el navegador admite selección de directorios. Si no, utiliza la selección de varios archivos.

Los archivos se analizan uno a uno. Cada imagen presenta las miniaturas de sus caras, aunque haya varias personas en la misma foto. No se crea ningún registro hasta pulsar **Guardar cara**, revisar el recorte y confirmar:

- **Nueva persona**: asigna un nombre opcional y genera un ID permanente.
- **Persona existente**: añade la cara como otra muestra de ese ID. Su nombre se puede editar desde el registro de Personas.

Las coincidencias sugeridas requieren revisión manual. Si intentas crear otra persona para una cara que coincide claramente con un ID existente, la aplicación pide utilizar ese ID. Esto aplica las mismas reglas de calidad, duplicados y máximo de muestras que el registro desde cámara.

Las personas registradas mediante imágenes se reconocen desde webcams y fuentes por URL sin realizar pasos adicionales. Importar una foto no genera una aparición en el historial: las apariciones se registran durante el análisis en vivo de una identidad confirmada.

### Revisión y límites

| Elemento | Límite / comportamiento |
|---|---|
| Formatos | JPEG/JPG, PNG y WebP; no HEIC, GIF ni archivos de vídeo |
| Selección de la interfaz | Hasta 50 imágenes por revisión |
| Tamaño de archivo | Hasta 20 MiB por imagen |
| Resolución original | Hasta 50 megapíxeles, al menos 32 px por lado |
| Orientación | Se corrige con EXIF antes de detectar |
| Imagen de análisis | Lado mayor máximo 4096 px; se conserva la proporción |
| WebP animado | Se analiza el primer fotograma |
| Caras por imagen | `max_faces` de Configuración: 20 inicialmente, hasta 50 |
| Revisión temporal | 30 minutos desde el análisis de cada imagen |
| Caras pendientes en servidor | Hasta 500 entre todas las revisiones; no se expulsan capturas válidas al alcanzar el límite |
| Registro definitivo | Solo al confirmar cada cara; mismos límites de muestras que en cámara |

Los archivos no compatibles de una carpeta se omiten y se informa de su número. Los errores de una imagen no impiden procesar las siguientes. **Detener cola** deja terminar la imagen en curso y omite las restantes. **Limpiar revisión** o quitar una imagen descarta las capturas pendientes; no borra los archivos originales ni las muestras que ya se hayan guardado.

Las fotos originales se procesan en memoria y no se conservan en disco. Mientras revisas, el servidor retiene únicamente recortes y vectores temporales. Los tokens caducan a los 30 minutos; se liberan al guardar, descartar, consultar el estado o realizar otra operación de importación que purgue las entradas caducadas. Cerrar o recargar la página pierde la revisión de la interfaz; los restos temporales caducan en el servidor. Las muestras confirmadas permanecen en SQLite.

Si varias fotos muestran a la misma persona, guarda la primera como un nuevo registro y selecciona ese mismo ID al guardar las siguientes. No hay agrupación automática que sustituya tu revisión.

## Fuentes de vídeo

En **Cámara en vivo**, los controles están **encima del preview**. Las métricas de caras visibles, reconocidas, análisis por segundo y latencia están **debajo del preview y del panel de detecciones**.

### Webcam conectada

Selecciona **Webcam conectada**, escoge el dispositivo y pulsa **Activar cámara**. El navegador pide permiso. El vídeo se reproduce localmente y se envían fotogramas al servidor de localhost para analizarlos.

### Cámara o vídeo por URL

Selecciona **Cámara o vídeo por URL**, escribe la dirección completa y pulsa **Conectar fuente**.

Ejemplos de formato —sustituye las direcciones y rutas por las de tu cámara—:

```text
rtsp://192.168.1.20:554/stream1
rtsp://usuario:clave@192.168.1.20:554/stream1
https://camara.example/video.mjpg
http://192.168.1.20:8080/video
https://servidor.example/directo/index.m3u8
https://servidor.example/video.mp4
```

Se admiten RTSP/RTSPS y vídeo HTTP/HTTPS que pueda decodificar FFmpeg, incluyendo MJPEG, HLS y archivos de vídeo compatibles. Debe ser la **URL directa del vídeo**, no la página de YouTube, un panel de administración, una página HTML o un enlace que requiera iniciar sesión en el navegador. No se implementa WebRTC ni negociación ONVIF. El acceso RTSP utiliza transporte TCP.

Las fuentes por URL requieren **FFmpeg** en el sistema. Ya se encontró `/usr/bin/ffmpeg`, versión 9.0.2, durante esta revisión. En otro equipo Linux con apt, puede instalarse con:

```bash
sudo apt install ffmpeg
```

El navegador se conecta únicamente a localhost. Python abre la fuente mediante FFmpeg, recibe JPEG y devuelve el preview y los resultados por WebSocket. Esto permite leer RTSP y cámaras que no habilitan CORS en su interfaz web. No se solicita permiso de webcam para este modo.

### Reconocimiento y operación

- La vista de espejo es opcional; por defecto se activa para webcam y se desactiva al elegir URL.
- Las caras de ambas fuentes se guardan con **Guardar cara / Añadir muestra**, con nombres e IDs de la misma biblioteca.
- El preview por URL avanza con los fotogramas analizados, inicialmente hasta 8 por segundo. El vídeo de webcam puede reproducirse a más FPS que los análisis.
- La cola de decodificación conserva únicamente el fotograma más reciente para evitar acumular retraso. Los archivos de vídeo se acompasan con su tiempo de reproducción.
- Hay un máximo compartido de cuatro sesiones de vídeo entre webcams y URLs. Todas utilizan el mismo motor de reconocimiento.
- Los parámetros de captura de FFmpeg se toman al conectar; para aplicar un nuevo ancho/FPS a esa captura, detén y reconecta la fuente.
- **Detener** cierra la sesión y termina el proceso FFmpeg. Una desconexión del navegador también interrumpe una fuente que esté esperando datos.
- Si termina un vídeo finito o la fuente no responde, se muestra un error y puedes conectar de nuevo. No se reinicia automáticamente el vídeo desde el principio.

La URL no se guarda en configuración, SQLite o logs de aplicación. Si incluye credenciales, se mantiene en memoria y se pasa como argumento a FFmpeg; otro proceso con permisos suficientes en el equipo podría consultar sus argumentos. Al detener se elimina de la sesión del servidor; el campo del navegador conserva su texto para permitir reconectar, hasta que lo borres o cierres la página. No compartas URLs con contraseñas. HTTPS/RTSPS exige certificados válidos y de confianza para el sistema.

La aplicación no se publica en la red. Solo cambia el origen del vídeo: el reconocimiento continúa en tu equipo. El modo URL necesita conectividad con la cámara o servidor elegido; webcams, fotografías, interfaz y documentación pueden funcionar sin Internet tras instalar los modelos.

Referencia de los protocolos y sus opciones: [documentación oficial de FFmpeg](https://ffmpeg.org/ffmpeg-protocols.html).
