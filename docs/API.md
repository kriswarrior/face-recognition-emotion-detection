# API local

Base: `http://localhost:8000`. Respuestas JSON salvo fotos, CSV, documentos y estados 204. La referencia de las rutas y esquemas se genera en `/docs`, con recursos locales; `/openapi.json` devuelve el esquema completo.

Las escrituras requieren `X-Local-App: 1`. Si envías `Origin`, debe coincidir exactamente con esquema, host y puerto de la página local. Los cuerpos JSON de escritura no pueden superar 8192 bytes; la ruta específica de análisis de imágenes admite hasta 20 MiB de contenido binario. No se admiten orígenes remotos.

## Rutas HTTP

| Método | Ruta | Función |
|---|---|---|
| GET | `/api/status` | Estado loading/ready/error, proveedor, contrato y parámetros activos |
| GET | `/api/people` | Personas, número de muestras, portada y última aparición |
| POST | `/api/captures/pin` | Fijar una captura recibida desde la sesión de vídeo |
| POST | `/api/enroll` | Crear persona o añadir muestra; devuelve 201 |
| POST | `/api/imports/analyze` | Recibir una imagen binaria JPG/PNG/WebP y devolver sus caras para revisión |
| POST | `/api/imports/enroll` | Registrar una de las caras importadas; devuelve 201 |
| DELETE | `/api/imports/{import_id}` | Descartar caras pendientes de esa imagen, sin borrar muestras ya guardadas; 204 |
| PATCH | `/api/people/{id}` | Editar nombre y activación del historial |
| DELETE | `/api/people/{id}` | Borrar persona, muestras y eventos; 204 |
| GET | `/api/people/{id}/samples` | Metadatos de muestras, sin vectores |
| GET | `/api/samples/{id}/image` | Foto JPEG guardada |
| DELETE | `/api/samples/{id}` | Borrar foto y vector; 204 |
| GET | `/api/events` | Historial paginado |
| GET | `/api/events.csv` | Exportación CSV UTF-8 con BOM y fechas UTC |
| DELETE | `/api/events` | Vaciar todo el historial, sin borrar personas; 204 |
| PATCH | `/api/settings` | Validar, guardar y aplicar configuración |
| PATCH | `/api/sessions/{session_id}/emotions` | Activar/desactivar expresiones de esa conexión de cámara |

Parámetros de `/api/events`: `person_id` opcional, `offset` ≥ 0 y `limit` de 1 a 500. Respuesta: `{"total": 0, "items": []}`. CSV acepta `person_id`; está limitado a 100.000 registros.

`PATCH /api/settings` recibe el objeto **completo** de `settings` obtenido en `/api/status`. No lo utilices como parche parcial: las propiedades omitidas recuperarían sus valores iniciales. Cambios de modelo, proveedor, tamaño/umbral del detector o hilos se rechazan con 409; se realizan en el JSON y requieren reinicio.

### Ejemplos

```bash
curl http://localhost:8000/api/status
curl 'http://localhost:8000/api/events?limit=50&offset=0'
```

Editar una persona, sustituyendo el ID por uno real:

```bash
curl -X PATCH http://localhost:8000/api/people/P-ID_REAL \
  -H 'X-Local-App: 1' -H 'Content-Type: application/json' \
  --data '{"name":"Carlos","monitored":true}'
```

Fijar captura:

```json
{"session_id":"SESION_DEL_WEBSOCKET","capture_token":"TOKEN_DEL_FOTOGRAMA"}
```

Crear persona desde esa captura:

```json
{
  "session_id": "SESION_DEL_WEBSOCKET",
  "capture_token": "TOKEN_DEL_FOTOGRAMA",
  "name": "Carlos",
  "person_id": null
}
```

Para añadir un ejemplo, utiliza el ID destino en `person_id`. `name` solo se aplica al crear una persona. Los tokens no contienen fotos ni vectores, pertenecen a la conexión activa y se consumen al guardar. No se puede registrar desde una sesión desconectada.

## WebSocket `/ws/live`

La conexión debe enviar `Origin` del mismo localhost y puerto. El navegador lo añade automáticamente.

Primera respuesta:

```json
{"type":"ready","session_id":"TOKEN_ALEATORIO"}
```

El cliente envía un mensaje binario JPEG o PNG por fotograma. Debe esperar la respuesta antes del siguiente envío. No se envía JSON base64 del fotograma.

Respuesta de análisis —valores ilustrativos, no una medición real—:

```json
{
  "type": "frame",
  "width": 1280,
  "height": 720,
  "inference_ms": 42.0,
  "faces": [
    {
      "track_id": "T-0001",
      "person_id": "P-ABCDEF123456",
      "label": "Carlos",
      "box": [100, 100, 240, 280],
      "similarity": 0.71,
      "detection_score": 0.98,
      "sharpness": 120.0,
      "usable": true,
      "reason": "",
      "confirmed": true,
      "capture_token": "TOKEN_DE_CAPTURA",
      "thumbnail": "data:image/jpeg;base64,..."
    }
  ]
}
```

`box` usa `[x1,y1,x2,y2]` en el fotograma enviado, antes del espejo y escalado visual. `person_id` es null hasta confirmar una identidad. `label` es entonces el ID temporal. `usable` exige calidad suficiente; `reason` explica rechazos o coincidencias pendientes.

Errores recuperables: `{"type":"error","detail":"Motivo"}`. Origen no permitido cierra con 1008; fotograma excesivo cierra con 1009. Motor no disponible o exceso de sesiones devuelve error y cierre 1013.

No se exponen embeddings por HTTP o WebSocket. Sí se incluyen dentro de la base SQLite y sus backups.

### Expresiones opcionales

`PATCH /api/sessions/{session_id}/emotions` recibe `{"enabled":true}` o `{"enabled":false}`, con booleano estricto y sin campos adicionales. Requiere las mismas protecciones de origen y cabecera que las demás escrituras. La sesión debe seguir conectada; en caso contrario devuelve 409. La carga fallida devuelve 503. Respuesta: `{"enabled":true,"revision":1,"model":"enet_b0_8_best_afew","provider":"CPU"}`.

Cada JSON de fotograma incluye `emotions: {enabled, revision, error}` y cada cara incluye `emotion: null` o `emotion: {label, confidence}`. `confidence` es la puntuación softmax máxima, no una probabilidad calibrada de estado emocional real. Un valor menor de 0,45 produce la etiqueta `Incierta`. La revisión cambia al activar, desactivar o fallar el modelo; permite descartar expresiones de resultados anteriores a un cambio de selección. Un fallo de expresiones desactiva esa función y conserva el fotograma y el reconocimiento.

El modelo se comparte entre sesiones activadas y se libera al desactivar o desconectar su última sesión. No se calculan expresiones en importaciones ni se guardan en la base de datos. El contrato también se aplica a `/ws/remote`.

## Importación de imágenes

`POST /api/imports/analyze` recibe el archivo directamente como cuerpo binario, con `Content-Type: application/octet-stream` y `X-Local-App: 1`. No utiliza multipart ni base64. Admite hasta 20 MiB / 50 MP, corrige orientación EXIF y limita el lado mayor a 4096 px.

Devuelve `import_id`, `faces`, dimensiones de análisis, `face_limit` y `expires_in_seconds: 1800`. Si no hay caras, `import_id` es null y no se crea una revisión. Cada cara contiene `capture_token`, `face_number`, `box`, `thumbnail`, calidad y una posible `suggested_person_id`. Una sugerencia no es un registro automático ni una aparición en vivo.

Guardar manualmente mediante `POST /api/imports/enroll`:

```json
{"import_id":"REVISION","capture_token":"CARA","name":"Carlos","person_id":null}
```

Para añadir una muestra a una persona existente, utiliza su ID en `person_id`. El registro consume solo el token de esa cara. Un error de validación no consume el token. Los vectores se guardan bajo el mismo contrato que en cámara; las muestras importadas son reconocibles en cualquier fuente de vídeo.

La revisión admite hasta 500 caras pendientes en total; devuelve 429 al alcanzar la capacidad sin expulsar revisiones válidas. Los tokens caducan a los 30 minutos o al reiniciar el servidor. `DELETE /api/imports/{import_id}` es idempotente y no elimina personas ni muestras guardadas.

## WebSocket `/ws/remote`

Comparte origen, límites de sesiones, registro e historial con `/ws/live`. Primera solicitud del navegador:

```json
{"url":"rtsp://192.168.1.20:554/stream1"}
```

El servidor valida esquema/host, abre FFmpeg y devuelve `{"type":"ready","session_id":"…","source":"remote"}`. El cliente envía el texto `next` para solicitar cada análisis. Recibe **un mensaje binario JPEG de preview**, seguido del JSON `type: frame` con las mismas propiedades que en webcam. Debe esperar ambos antes de enviar el siguiente `next`.

Un cierre interrumpe lectura y proceso FFmpeg. Las fuentes que fallan, se agotan o no producen datos en 20 s devuelven un error y se cierran. El código 1013 indica fuente/estado no disponible; 1008 rechaza orígenes ajenos. La URL no forma parte de las respuestas o logs.

`/api/status` incluye `network_sources.available`, protocolos y límites de importación para habilitar controles de interfaz.

## Estados de error HTTP

- 400: captura caducada, vector/imagen no válido o límite de muestras.
- 403: host, origen o cabecera de escritura no permitidos.
- 404: persona o muestra inexistente.
- 409: sesión desconectada, posible persona duplicada o cambio de motor desde la web.
- 413: cuerpo de solicitud excesivo.
- 422: datos fuera del esquema o parámetros fuera de rango.
- 429: capacidad de caras importadas pendientes alcanzada.
- 503: motor no disponible para analizar o registrar importaciones.

## Extender el proyecto

`create_app(settings, store, engine_factory)` permite inyectar un motor y una base aislados en pruebas. El ejecutable de producción siempre usa `Engine`; los dobles sintéticos solo existen bajo `tests/`. Cualquier backend futuro debe devolver observaciones compatibles y utilizar un contrato distinto para evitar mezclar representaciones faciales.
