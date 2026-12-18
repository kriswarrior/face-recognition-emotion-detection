# Instalación y operación

## Entorno previsto

Linux x86_64, Python 3.12 y navegador actual con `getUserMedia` y WebSocket. Se recomienda CPython 3.12 (versión con la que se valida el proyecto); el instalador no toca el Python del sistema y trabaja en un entorno virtual propio (`.venv`). No se necesita Node para usar la aplicación; `probar.sh` utiliza Node para revisar la sintaxis JavaScript.

No se instalan paquetes con `sudo`, servicios del sistema, controladores ni herramientas en otros proyectos. Los scripts resuelven su propia carpeta, por lo que pueden invocarse desde otra ubicación.

## Instalación normal

```bash
git clone https://github.com/kriswarrior/face-recognition-emotion-detection.git
cd face-recognition-emotion-detection
./instalar.sh
./iniciar.sh
```

`instalar.sh` crea `.venv` si es necesario, instala `requirements.lock` con `uv` —o con pip si no hay uv—, crea `config.local.json` y descarga los pesos. Se requiere que Python incluya soporte `venv` y pip, o que esté disponible uv.

El script acepta el uso de los pesos para investigación personal, conforme al alcance de este proyecto (investigación no comercial). No concede derechos de uso comercial.

Tras la descarga ejecuta `verify`: carga los modelos y prueba su ejecución antes de anunciar instalación completada. También puedes ejecutar esa comprobación con `./iniciar.sh verify`.

El instalador añade también las dependencias y pesos de EmotiEffLib y ejecuta `verify-emotions`. En una instalación existente, vuelve a ejecutar `./instalar.sh`, reinicia el servidor y recarga la web para disponer del checkbox. Las expresiones usan CPU y el reconocimiento conserva su proveedor; consulta [Expresiones faciales](EMOCIONES.md).

Para comprobar versiones o reparar manualmente el entorno CPU:

```bash
uv pip install --python .venv/bin/python -r requirements.lock
uv pip check --python .venv/bin/python
```

No ejecutes esa reparación CPU después de activar CUDA sin revisar primero el apartado siguiente: los dos runtimes comparten el módulo `onnxruntime`.

En un entorno GPU, `uv pip check` puede señalar que EmotiEffLib pide la distribución `onnxruntime`. El módulo lo proporciona `onnxruntime-gpu`; no instales la distribución CPU para eliminar ese aviso. Comprueba la ejecución con `./iniciar.sh verify-emotions`.

## GPU NVIDIA

```bash
./activar_gpu.sh
./iniciar.sh doctor
./iniciar.sh
```

El script instala `onnxruntime-gpu[cuda,cudnn]` y retira la distribución CPU. Al retirar CPU se eliminan archivos compartidos; por eso reinstala después únicamente el paquete GPU. Las bibliotecas CUDA/cuDNN quedan dentro del entorno virtual. No instala ni cambia el controlador del kernel.

Con `provider: "auto"`, el motor usa CUDA si las dos sesiones ONNX lo tienen operativo; si no, muestra CPU y un aviso. Con `provider: "cuda"`, la ausencia de CUDA produce un error explícito. El motor ejecuta una inferencia inicial con ambos modelos antes de declararse listo.

Verifica la etiqueta **CUDA** en la interfaz, no solamente la lista de proveedores del diagnóstico. Una lista con CUDA no garantiza que se hayan cargado sus bibliotecas o que los modelos funcionen.

Para volver a CPU si la instalación GPU falla:

```bash
uv pip uninstall --python .venv/bin/python onnxruntime-gpu
uv pip install --python .venv/bin/python --reinstall-package onnxruntime -r requirements.lock
```

Pon `provider` en `auto` o `cpu` y reinicia. No mantengas instaladas simultáneamente las distribuciones CPU y GPU.

## Pesos y funcionamiento sin Internet

La estructura esperada es:

```text
models/
  buffalo_l/
    det_10g.onnx
    w600k_r50.onnx
    manifest.local.json   # Generado por el descargador; no es obligatorio para carga manual
```

El descargador intenta las publicaciones oficiales `model-zoo` y `v0.7` de:

https://github.com/deepinsight/insightface/releases

Solo extrae los dos archivos esperados por nombre; ignora las rutas internas del ZIP y el resto de modelos. Impone límites de tamaño, verifica el CRC al leer el ZIP y guarda hashes SHA-256 locales. Estos hashes identifican los archivos descargados; no son firmas del editor ni una certificación de autenticidad independiente de HTTPS.

Si no puedes descargar desde la terminal, descarga `buffalo_l.zip` desde la publicación oficial con tu navegador, descomprime los dos archivos y colócalos en la estructura anterior. Conserva y respeta las condiciones de uso de los pesos.

El arranque del servidor no realiza descargas. Una vez instaladas las dependencias y los pesos, todos los recursos de la página y la referencia API funcionan sin conexión.

Las fuentes de vídeo por URL utilizan FFmpeg del sistema y necesitan conectividad con su origen. La importación de fotos no añade dependencias. El uso, formatos y configuración de estas funciones se explican en [Importación y fuentes](IMPORTACION_Y_FUENTES.md).

### Comparar antelopev2

Detén el servidor y ejecuta:

```bash
./iniciar.sh download --pack antelopev2 --accept-research-license
```

Si ese archivo no está disponible en las publicaciones consultadas, utiliza el enlace de descarga del catálogo oficial de InsightFace. Archivos requeridos:

```text
models/antelopev2/scrfd_10g_bnkps.onnx
models/antelopev2/glintr100.onnx
```

Cambia `model_pack` a `antelopev2` en `config.local.json` y reinicia. Añade muestras nuevas con ese modelo: las muestras del otro contrato se conservan pero no se comparan. No basta con cambiar el nombre de un archivo ONNX arbitrario; el preprocesamiento está implementado para estos dos paquetes concretos.

## Inicio y parada

```bash
./iniciar.sh                          # Puerto 8000, intenta abrir el navegador
./iniciar.sh --no-browser             # Mismo servicio, apertura manual
./iniciar.sh --port 8001              # Si el puerto 8000 está ocupado
```

El servidor enlaza `127.0.0.1`, utiliza un solo proceso y acepta hosts `localhost`, `127.0.0.1` y `::1`. El enlace real es IPv4: usa localhost o 127.0.0.1 en el navegador. No está preparado para publicarse, usarse en una LAN ni detrás de un proxy. No lo arranques con `0.0.0.0`.

Al detener la cámara se cierran sus pistas de vídeo y la conexión de análisis. Al cerrar la pestaña también se liberan. Si el servidor se desconecta, la página intenta reconectar tres veces; luego ofrece volver a activar la cámara.

## Copias y restauración

```bash
./iniciar.sh backup
./iniciar.sh backup --output /ruta/privada/mi-copia.sqlite3
```

Se usa la API de backup de SQLite, compatible con el servidor abierto, y el archivo resultante recibe permisos `600`. No copies solo `registry.sqlite3` mientras el servidor escribe: SQLite utiliza archivos WAL auxiliares.

Para restaurar, detén el servidor, conserva una copia del estado actual y sustituye `data/registry.sqlite3` por el backup. Retira los archivos WAL/SHM antiguos únicamente con el servidor detenido y tras conservar la copia. Restaura también `config.local.json` si necesitas los mismos parámetros. Los pesos van por separado; su huella debe coincidir para reutilizar las muestras.

## Errores habituales

| Mensaje o síntoma | Acción |
|---|---|
| Faltan los modelos | Ejecuta `./instalar.sh` o copia los pesos oficiales manualmente |
| Error DNS o descarga | Ejecuta el instalador desde tu terminal con Internet; revisa DNS y conexión |
| Puerto ocupado | Detén el servidor anterior o usa `--port 8001` |
| Permiso de cámara denegado | Permite la cámara para localhost desde el navegador |
| Webcam ocupada | Cierra otra aplicación que la esté utilizando |
| Imagen negra o infrarroja | Selecciona la cámara de color, no el dispositivo infrarrojo (IR) del portátil |
| CPU en vez de CUDA | Ejecuta `./activar_gpu.sh`, revisa `doctor` y reinicia |
| Cara pequeña o desenfocada | Acércate, mejora la luz y captura una muestra más clara |
| Captura caducada | Selecciona otra vez la cara; el diálogo conserva la captura durante un máximo de 60 s |
| Coincide con otro ID al guardar | Añade la muestra a esa persona o revisa la biblioteca antes de crear un duplicado |
| Página sin servidor | Mantén abierta la terminal de `./iniciar.sh` |

Para conservar un diagnóstico: `./iniciar.sh doctor > diagnostico.json`. No incluye fotos ni vectores. El diagnóstico enumera dispositivos y versiones, pero no activa la webcam.
