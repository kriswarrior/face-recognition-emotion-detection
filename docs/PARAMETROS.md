# Parámetros y calibración

Los valores iniciales están en `config.example.json`. El archivo efectivo es `config.local.json`; se crea durante la instalación. Las propiedades desconocidas o valores fuera de rango se rechazan. Los cambios desde la web se guardan mediante reemplazo atómico del JSON.

Los valores de similitud no son porcentajes de certeza. El umbral y margen iniciales son propuestas de partida; deben calibrarse con tus propias cámaras, distancias e iluminación.

## Todos los parámetros

| Clave | Inicial | Rango / valores | Efecto y unidad | Cambio |
|---|---:|---|---|---|
| `model_pack` | `buffalo_l` | `buffalo_l`, `antelopev2` | Paquete de pesos | JSON y reinicio |
| `provider` | `auto` | `auto`, `cpu`, `cuda` | Aceleración; `cuda` exige GPU operativa | JSON y reinicio |
| `detector_size` | 640 | 320–1280, múltiplo de 32 | Lado de entrada cuadrada SCRFD en px | JSON y reinicio |
| `detection_threshold` | 0.65 | 0.10–0.99 | Puntuación mínima del detector | JSON y reinicio |
| `similarity_threshold` | 0.48 | 0.10–0.95 | Coseno mínimo para un candidato facial | Web / JSON |
| `ambiguity_margin` | 0.08 | 0–0.50 | Diferencia mínima respecto a la segunda persona | Web / JSON |
| `confirmation_frames` | 3 | 1–20 | Análisis consecutivos que deben coincidir | Web / JSON |
| `min_face_size` | 60 | 20–400 | Lado menor del rostro, en px del fotograma enviado | Web / JSON |
| `min_sharpness` | 25 | 0–1000 | Varianza del Laplaciano del recorte escalado a 112×112 | Web / JSON |
| `max_faces` | 20 | 1–50 | Máximo de rostros tras NMS por análisis | Web / JSON |
| `analysis_fps` | 8 | 1–30 | Máximo de análisis por segundo y sesión | Web / JSON |
| `frame_width` | 1280 | 320–1920 | Ancho máximo enviado por el navegador, en px | Web / JSON |
| `track_ttl_seconds` | 1.5 | 0.2–10 | Tiempo de conservación de un seguimiento ausente, en s | Web / JSON |
| `event_gap_seconds` | 10 | 2–3600 | Ausencia máxima para continuar la misma aparición | Web / JSON |
| `retention_days` | 90 | 1–3650 | Antigüedad máxima del historial, en días | Web / JSON |
| `max_samples_per_person` | 30 | 1–100 | Máximo de ejemplos por ID; no elimina muestras previas al reducirlo | Web / JSON |
| `inference_threads` | 6 | 1–24 | Hilos intraoperación de ONNX Runtime | JSON y reinicio |

El umbral más el margen no puede superar 1. Con una sola persona registrada no hay segundo candidato; se utiliza solamente el umbral. Los ejemplos de la misma persona se agrupan antes de calcular el margen: dos muestras parecidas de un ID no se consideran dos personas.

La retención elimina eventos antiguos al arrancar, al guardar configuración y aproximadamente cada hora de análisis activo. No borra personas ni muestras. Si la aplicación permanece abierta sin analizar vídeo, la purga periódica espera al siguiente análisis o reinicio.

## Límites internos

| Parámetro interno | Valor |
|---|---:|
| Tamaño máximo de fotograma codificado | 1.500.000 bytes |
| Píxeles máximos | 1920 × 1080 = 2.073.600 |
| Formatos de fotogramas de webcam | JPEG, PNG |
| JPEG del navegador | Calidad 0.82 |
| Resolución solicitada a la webcam | 1280×720, ideal 30 FPS |
| NMS SCRFD | IoU 0.40 |
| Normalización del detector RGB | `(pixel - 127.5) / 128` |
| Entrada de reconocimiento | 112×112 RGB alineada por cinco puntos |
| Normalización ArcFace | `(pixel - 127.5) / 127.5` |
| Dimensión de embedding | 512, normalizado L2 |
| Foto de muestra guardada | Recorte máximo 224×224, JPEG calidad 88 |
| Sesiones simultáneas | 4, inferencia serializada entre sesiones |
| Fotogramas en cola del navegador | 1 solicitud en vuelo |
| Cola WebSocket del servidor lanzado por el script | 1 mensaje |
| Capturas recientes por sesión | Hasta 200, máximo 60 s |
| Capturas fijadas para registro | Hasta 8, máximo 60 s desde la detección |
| Fotos / vectores en historial | Ninguno; se conservan solo en muestras explícitas |
| Eventos por página web | 50 |
| Límite por página API | 500 |
| Límite exportación CSV | 100.000 eventos; filtrar por persona si se supera |
| Límite cuerpo HTTP de escritura | 8192 bytes |
| Nombre de persona | Máximo 100 caracteres |

Los IDs temporales no son identidades biométricas permanentes. El seguimiento usa geometría y similitud entre análisis. Cruces, oclusiones y cambios bruscos pueden cambiar un ID temporal; los registros permanentes se recuperan mediante reconocimiento.

La excepción al límite HTTP de 8192 bytes es `/api/imports/analyze`: acepta fotografías de hasta 20 MiB / 50 MP, las orienta según EXIF y limita su lado mayor a 4096 px. La revisión temporal conserva hasta 500 caras durante un máximo de 30 minutos; no registra nada sin confirmación. Los umbrales de calidad y límite `max_faces` también se aplican a fotos. El tamaño de cara se mide en la imagen de análisis ya redimensionada. Detalles en [Importación y fuentes](IMPORTACION_Y_FUENTES.md).

Para fuentes por URL, FFmpeg toma `analysis_fps` y `frame_width` al conectar, reduce la altura a un máximo de 1080 px y conserva la proporción. El timeout de red es de 15 s y el tiempo máximo de espera de un fotograma de 20 s. Se requiere detener/reconectar para aplicar nuevos parámetros a la decodificación. La cola retiene solo un fotograma reciente; el preview tiene la frecuencia de análisis.

## Calibración recomendada

1. Empieza con una persona, 5–10 muestras nítidas y luz estable. Añade algo de variación de ángulo, evitando perfiles extremos.
2. Prueba a la persona registrada con capturas nuevas y después a personas no registradas. Anota aceptaciones y rechazos; no evalúes únicamente con las fotos de referencia.
3. Si una persona equivocada recibe nombre, aumenta `similarity_threshold` en pasos de 0.02 y/o `ambiguity_margin`. Revisa también si hay ejemplos mal asignados.
4. Si la persona correcta queda desconocida, mejora las muestras y la luz antes de bajar el umbral. Baja el umbral poco a poco y repite las pruebas con desconocidos.
5. Prueba con 3 y 5 personas, intercambiando posiciones. Comprueba los recuadros, etiquetas y eventos; el máximo configurado no equivale a un rendimiento garantizado.
6. Para caras lejanas, aumenta el ancho enviado o la entrada del detector. Esto añade carga; la calidad original de la webcam sigue siendo el límite.
7. Para reducir carga, baja `analysis_fps` o la resolución. La vista del vídeo es independiente de los análisis.

No se puede trasladar un umbral de SFace a ArcFace ni entre contratos de modelo sin volver a calibrar. Un porcentaje de verificación en un benchmark público tampoco predice la precisión de una búsqueda abierta con múltiples personas en tu cámara.

## Variables de entorno

| Variable | Función |
|---|---|
| `FACE_CONFIG` | Ruta alternativa al JSON de configuración |
| `FACE_DATA_DIR` | Carpeta de base de datos y backups por defecto |
| `FACE_MODELS_DIR` | Carpeta que contiene los paquetes de pesos |
| `ORT_DISABLE_TELEMETRY` | Se establece a `1` por defecto antes de cargar ONNX Runtime |

Las rutas alternativas de datos y modelos se resuelven como absolutas. Las rutas por defecto son relativas a la carpeta del proyecto, no al directorio desde el que se ejecute el comando.
