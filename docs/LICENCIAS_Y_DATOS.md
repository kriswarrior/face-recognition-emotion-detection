# Licencias, datos y conservación

## Alcance elegido

El proyecto está preparado para pruebas personales de investigación no comercial, según la elección del usuario. Los pesos públicos de InsightFace tienen esa restricción, aunque el código de su biblioteca esté publicado bajo MIT. Ejecutar el sistema en localhost no convierte automáticamente cualquier uso en investigación ni autoriza uso comercial.

No se redistribuyen pesos en el código fuente. El instalador los obtiene del repositorio oficial. Para una futura utilización comercial se deben obtener los derechos correspondientes o elegir pesos con condiciones adecuadas.

- [Modelos y licencias oficiales](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md).
- [Licenciamiento comercial de InsightFace](https://www.insightface.ai/solutions/face-recognition-licensing).
- [Licencia de ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE).
- [Licencia de FastAPI](https://github.com/fastapi/fastapi/blob/master/LICENSE).

Las dependencias mantienen sus licencias y avisos propios dentro de los paquetes instalados. El proyecto usa FastAPI, Starlette, Pydantic, Uvicorn, websockets, NumPy, Pillow y ONNX Runtime; las pruebas añaden pytest y httpx. No incluye pesos entrenados propios ni derechos sobre imágenes de terceros.

## Datos conservados

| Dato | Ubicación | Conservación |
|---|---|---|
| Fotogramas del vídeo | Memoria durante análisis | No se escriben a disco |
| Clasificaciones de expresión y puntuaciones | Memoria del fotograma / preview de su sesión | No se guardan en SQLite ni historial |
| Capturas recientes | Memoria de sesión | Máximo 60 s, con límite de entradas |
| Caras importadas pendientes | Memoria temporal, sin fotos originales | Máximo 30 min / 500 caras; se purgan al guardar, descartar o revisar estado |
| URL de vídeo | Memoria y argumentos de FFmpeg | Mientras la fuente está conectada; sin persistencia en SQLite/configuración |
| Fotos registradas | BLOB SQLite | Hasta borrar la muestra/persona |
| Vectores faciales | BLOB SQLite | Hasta borrar la muestra/persona |
| ID, nombre y activación de historial | SQLite | Hasta borrar la persona |
| Apariciones y puntuaciones | SQLite | Retención configurable, 90 días iniciales |
| Configuración | `config.local.json` | Hasta modificar/borrar el archivo |
| Copias de seguridad | Ruta elegida, normalmente `data/` | Hasta eliminarlas manualmente |

La base se crea con permisos `600`. Los scripts aplican `umask 077`. No se cifra a nivel de aplicación: el cifrado de disco, protección de la cuenta y almacenamiento de copias pertenecen al entorno del usuario.

La eliminación desde la web borra los registros y relaciones de la base activa. No garantiza borrado forense de sectores, WAL, SSD, snapshots del sistema o backups. La retención de historial no elimina copias previas ni las muestras de referencia.

## Operación local

La aplicación no envía fotos o embeddings a APIs faciales. La instalación sí descarga dependencias y pesos desde sus proveedores. La interfaz no tiene recursos CDN, analítica ni fuentes remotas.

Cuando eliges una fuente por URL, FFmpeg se conecta a ese origen para recibir vídeo. El análisis facial continúa en localhost. Las credenciales de la URL pueden ser visibles en los argumentos del proceso para usuarios con permisos suficientes. Los archivos originales importados desde carpetas no se modifican ni se copian a disco; solo se guardan los recortes que confirmas manualmente.

Antes de cargar ONNX Runtime se configura la desactivación de telemetría y se invoca su API `disable_telemetry_events()`. El resultado depende también del runtime instalado; no se ha hecho una auditoría independiente de tráfico en este entorno sin red.

Los logs ordinarios no incluyen fotos ni vectores. Los errores de inferencia pueden incluir rutas y detalles técnicos de ONNX Runtime. El diagnóstico enumera versiones y dispositivos; revisa cualquier archivo antes de compartirlo.

## Límites de uso

El reconocimiento puede equivocarse. Se mantiene la categoría desconocida cuando falta confianza y se exige confirmación durante varios análisis. Esas medidas reducen errores, pero no los eliminan.

No hay detección de presencia real ni protección contra fotografías, pantallas o suplantación sofisticada. Esta versión se orienta a investigación; no debe interpretarse como un sistema validado de acceso físico, autenticación o decisiones sobre personas.

Registra únicamente las personas que participen en tus pruebas y gestiona sus muestras de forma acordada. La aplicación permite consultar y borrar los datos, pero no sustituye las obligaciones que puedan corresponder al contexto de uso.
