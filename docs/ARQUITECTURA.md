# Arquitectura

## Componentes

```text
Navegador
  getUserMedia → vídeo local fluido
              → JPEG de un fotograma → WebSocket → servidor Python
  recuadros y etiquetas ← JSON de resultados ← detección y reconocimiento
  personas / muestras / historial ← API HTTP → SQLite local
```

| Archivo | Responsabilidad |
|---|---|
| `config.py` | Valores iniciales, validación y persistencia JSON |
| `vision.py` | Lectura segura de imágenes, SCRFD, alineación facial, ArcFace, calidad |
| `recognition.py` | Galería, similitud, margen, seguimiento, confirmación y capturas |
| `imports.py` | Revisión temporal acotada de caras importadas, caducidad y consumo de tokens |
| `sources.py` | Validación de URLs, FFmpeg, decodificación JPEG y cola del fotograma reciente |
| `db.py` | Esquema, transacciones, CRUD, apariciones, purga y backup |
| `main.py` | Aplicación FastAPI, seguridad local, HTTP y WebSocket |
| `__main__.py` | Lanzamiento, descarga de pesos, diagnóstico y benchmark |
| `static/` | Interfaz JavaScript, HTML, CSS, icono y referencia API offline |
| `tests/` | Pruebas aisladas con bases temporales y salidas sintéticas del motor |

Se utiliza ONNX Runtime directamente, sin instalar el SDK completo de InsightFace ni OpenCV. Esto evita las dependencias de entrenamiento y permite controlar explícitamente los pasos de preprocesamiento. Los pesos, arquitecturas y normalización corresponden a los paquetes oficiales especificados; no se admiten modelos arbitrarios.

## Inferencia

1. El navegador solicita vídeo, sin audio, idealmente 1280×720 a 30 FPS. La resolución final la negocia la cámara.
2. Se extrae un fotograma con un ancho máximo configurable y se comprime a JPEG. La vista de espejo solo cambia la presentación; no invierte la imagen enviada.
3. Solo hay una solicitud en vuelo. La siguiente se envía después de recibir respuesta y respetar la frecuencia máxima. No se acumulan fotogramas antiguos en el cliente.
4. El servidor valida formato, dimensiones y tamaño antes de decodificar la imagen RGB.
5. SCRFD recibe una imagen cuadrada con padding negro abajo/derecha. Su salida se decodifica en tres escalas, se filtra por puntuación y se aplica NMS.
6. Los cinco puntos faciales se alinean por una transformación de similitud de mínimos cuadrados al patrón ArcFace de 112×112.
7. ArcFace produce un embedding de 512 componentes. Se rechazan valores no finitos y vectores nulos, y se normaliza L2.
8. Se comprueba tamaño y enfoque. Un rostro de mala calidad no se identifica ni puede registrarse desde esa captura.
9. Para cada persona se toma la mayor similitud coseno entre sus muestras compatibles. Se exige umbral, margen frente a la segunda persona y confirmación temporal.
10. Se devuelven coordenadas, etiqueta, puntuaciones y miniatura. El navegador adapta las coordenadas al vídeo contenido y al espejo opcional.

La inferencia inicial prueba ambos modelos con entradas vacías antes de declarar el motor listo. Esto comprueba carga y ejecución, pero no mide precisión facial.

## Seguimiento e identidades

Los seguimientos se asocian uno a uno por apariencia y solapamiento geométrico. La afinidad combina 70% de coseno y 30% de IoU; se admite una pareja si su coseno es al menos 0.35 y hay IoU de al menos 0.05, o si el coseno alcanza 0.65. La asignación es greedy por afinidad descendente.

Cada seguimiento lleva su propio candidato y número de coincidencias consecutivas. Una observación sin coincidencia, de mala calidad o ausente interrumpe esa confirmación. Tras el TTL, el seguimiento se descarta. Una persona registrada se puede recuperar después por sus muestras aunque reciba otro seguimiento temporal.

Dentro de un mismo fotograma, una persona registrada solo etiqueta a la cara con la mayor puntuación. Las otras caras que reclamen ese ID quedan sin confirmar. Esto reduce etiquetas duplicadas, pero no resuelve todos los casos de gemelos, rostros muy similares o cruces.

No se reconoce identidad por cuerpo, ropa, edad o género. No se incluyen inferencias de atributos personales.

## Registro de muestras

Cada resultado genera un token aleatorio ligado a una captura inmutable del servidor: foto recortada, embedding y huella de modelo. Al abrir el diálogo, la web fija ese token para que la renovación de la caché de vídeo no cambie la cara elegida. El token caduca a los 60 s desde la detección.

Guardar el registro consume el token. La API comprueba la calidad, existencia del ID destino y límite de muestras. Si la cara coincide claramente con otro ID, devuelve un conflicto para evitar crear un duplicado accidental. El usuario sigue siendo responsable de revisar las muestras al añadir variaciones difíciles.

No se conserva cada fotograma. Las miniaturas recientes permanecen solo en memoria y se eliminan al caducar o cerrar la sesión. Solo las muestras registradas explícitamente pasan a disco.

Las fotografías entran por una ruta binaria separada, con límites propios, corrección EXIF y reducción de tamaño. `ImportQueue` conserva únicamente observaciones por token durante 30 minutos, con un máximo global de 500 caras. `Runtime.save_face` centraliza las reglas de calidad, duplicados, contrato y muestras para webcam, URL y fotografías. Detectar una foto nunca actualiza eventos de presencia.

Las fuentes por URL utilizan FFmpeg como subproceso sin shell. Solo se admiten protocolos de red especificados; se excluyen entradas locales y concatenaciones de archivos. Un lector continuo conserva el último JPEG en una cola de tamaño uno; el filtro de tiempo real acompasa vídeos finitos. El navegador solicita análisis con `next` y recibe JPEG + JSON. Al desconectar se cancela la lectura y se termina/recolecta el subproceso. La URL no se persiste ni se registra en logs de aplicación.

## Contrato de modelo

La clave de una muestra contiene el paquete, un SHA-256 calculado sobre los archivos detector/reconocedor en orden y la versión de preprocesamiento `rgb-align-v1`.

La galería compara exclusivamente muestras con la misma clave activa. Cambiar pesos, detector o preprocesamiento genera otro contrato; las muestras previas se conservan, se muestran como incompatibles y necesitan nuevos ejemplos para el modelo activo. Esta separación es deliberadamente conservadora.

## Esquema SQLite, versión 1

| Tabla | Datos |
|---|---|
| `people` | ID, nombre opcional, registro de apariciones activado y fecha de alta |
| `samples` | ID, persona, contrato, embedding float32 little-endian, JPEG, enfoque y fecha |
| `events` | Persona, sesión, primera/última detección, número de observaciones y similitud máxima |
| `metadata` | Versión de esquema |

Se habilitan claves foráneas, borrado en cascada, WAL, índices por persona/fecha y transacciones. Las consultas utilizan parámetros; los únicos fragmentos SQL variables son cláusulas fijas controladas por el programa. Una versión de esquema desconocida se rechaza para evitar degradaciones silenciosas.

El ID permanente usa un prefijo `P-` y 12 dígitos hexadecimales aleatorios. El nombre se consulta del registro actual: renombrar una persona también cambia el nombre presentado en su historial anterior; el historial no conserva una copia del nombre antiguo.

## Apariciones

Una detección reconocida y confirmada actualiza el evento de esa persona y sesión. Si han pasado más de `event_gap_seconds` desde la última observación confirmada, crea una aparición nueva. Una pestaña o reconexión nueva abre otra sesión y, por tanto, otra aparición.

El contador representa análisis confirmados, no fotogramas totales del vídeo ni segundos de presencia. La diferencia entre primera y última observación no demuestra presencia continua. No se guarda historial de desconocidos. Desactivar el historial de una persona no impide reconocerla.

## Concurrencia y recuperación

- Un proceso Uvicorn; no usar varios workers porque sesiones, capturas y galería están en memoria.
- Hasta cuatro sesiones de cámara. Todas comparten el motor y una exclusión mutua que serializa la inferencia y los cambios de galería.
- La inferencia ocurre fuera del bucle asíncrono, en un hilo. SQLite usa conexiones cortas y un bloqueo reentrante.
- El límite de FPS es por sesión. Varias pestañas compiten por el mismo motor y pueden reducir el rendimiento.
- Fotogramas inválidos producen un error recuperable; un fallo interno de inferencia termina el ciclo y permite reintentar.
- La página intenta tres reconexiones de transporte. El permiso y la captura los gestiona el navegador del usuario.
- Un fallo de carga deja accesibles la biblioteca, historial, configuración y documentación; la cámara de análisis queda deshabilitada y se muestra el motivo.

## Alcance de seguridad local

El análisis opcional de expresiones usa `EmotionAnalyzer`, con EmotiEffLib ONNX en CPU y pesos locales verificados por SHA-256. El estado está en cada `Session`; la carga, inferencia y liberación se serializan bajo `Runtime.guard`, fuera del bucle asíncrono. Se carga al marcar el checkbox en una conexión activa y se libera al no quedar consumidores. Las expresiones se adjuntan por índice a las mismas detecciones del fotograma actual, después del reconocimiento; no entran en capturas ni almacenamiento. Un fallo del modelo opcional desactiva sus consumidores sin finalizar sus cámaras. Véase [EMOCIONES.md](EMOCIONES.md).

No hay cuentas ni autenticación remota. Se restringen enlace y Host a localhost, se verifica Origin, no se habilita CORS y las escrituras HTTP requieren una cabecera que impide envíos simples desde otras páginas. Las imágenes y el JSON llevan `no-store`; la CSP restringe recursos al origen local y bloquea iframes. El CSV neutraliza nombres que podrían interpretarse como fórmulas.

Estas medidas no protegen frente a otro proceso malicioso de la misma cuenta. La base y los backups contienen biometría, no están cifrados por la aplicación y deben permanecer privados. No publiques el puerto ni añadas un túnel para exponerlo.
