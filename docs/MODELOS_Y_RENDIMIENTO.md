# Modelos y rendimiento

Esta página explica qué modelos usa Face Registry, por qué se eligieron y cómo medir el rendimiento en tu propio equipo.

## Requisitos orientativos

| Componente | Mínimo razonable | Recomendado |
|---|---|---|
| CPU | 4 núcleos modernos | 8+ núcleos |
| RAM | 8 GB | 16 GB |
| GPU | No necesaria (ruta CPU) | NVIDIA con CUDA 12/13 para acelerar detección y reconocimiento |
| Cámara | Cualquier webcam UVC | 720p o superior con buena iluminación |
| Sistema | Linux x86_64 (validado) | Linux x86_64 |

Esto es una valoración de capacidad, no una garantía de FPS. El rendimiento depende de la resolución, el número de caras visibles, la iluminación, el límite térmico/energético del equipo y el runtime ONNX activo. La detección y el reconocimiento pueden usar CUDA (`./activar_gpu.sh`); el análisis de expresiones siempre usa CPU.

## Elección inicial: buffalo_l

El sistema necesita dos tareas diferentes: localizar rostros y comparar su identidad con los ejemplos registrados.

| Paquete | Detector | Reconocedor | Decisión |
|---|---|---|---|
| `buffalo_l` | SCRFD-10GF | ResNet50@WebFace600K, ArcFace | Paquete inicial implementado |
| `antelopev2` | SCRFD-10GF | ResNet100@Glint360K | Alternativa configurable para una comparación medida |
| YuNet + SFace | YuNet | SFace / MobileFaceNet | Alternativa estudiada; no incluida como backend |

Se elige `buffalo_l` como punto de partida por su madurez, disponibilidad de pesos y combinación de coste/precisión. La documentación oficial de InsightFace lo mantiene como paquete predeterminado de `FaceAnalysis()`. La decisión no implica que sea el mejor modelo absoluto ni que supere a todos los modelos recientes en tu escenario.

Los paquetes incluyen otros modelos de landmarks y atributos; esta aplicación descarga y ejecuta únicamente detección y reconocimiento. No se necesita entrenamiento adicional por usuario ni un modelo de lenguaje.

Las métricas de verificación publicadas en conjuntos como LFW no describen directamente la búsqueda de identidades desconocidas en una webcam. No utilizamos esas cifras como porcentaje de certeza de las etiquetas.

InsightFace también documenta paquetes Raccoon y Cheetah. No se añadieron a esta versión porque requerirían otro contrato de carga/preprocesamiento o tareas adicionales, y no se dispone de una comparación medida que justifique cambiar la elección para este proyecto.

## Protocolo para medir el rendimiento

1. Ejecutar `./instalar.sh` y comprobar `./iniciar.sh verify`.
2. Comprobar proveedor CPU o CUDA en la interfaz después de iniciar el motor.
3. Probar a 1280×720 con 1, 3 y 5 personas, usando muestras distintas de las de registro.
4. Anotar mediana y percentil 95 de inferencia, tasa de análisis, caras omitidas y asignaciones incorrectas.
5. Repetir en condiciones de luz y distancia representativas. Mantener el portátil en el mismo modo energético durante las comparaciones.
6. Comparar CPU/CUDA y, si procede, `buffalo_l`/`antelopev2`; cada modelo debe tener su propia galería de muestras.

Un benchmark reproducible de inferencia sobre una imagen propia:

```bash
./iniciar.sh benchmark --image /ruta/imagen.jpg --iterations 50 --output resultado.json
```

El comando no mide el transporte, renderizado ni cámara y no equivale al FPS total del sistema. Los contadores de la interfaz distinguen la tasa de análisis de la reproducción del vídeo.

## Fuentes primarias

- [Catálogo y condiciones de modelos InsightFace](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md).
- [Código oficial de referencia SCRFD](https://github.com/deepinsight/insightface/blob/master/python-package/insightface/model_zoo/scrfd.py).
- [Código oficial de referencia ArcFace ONNX](https://github.com/deepinsight/insightface/blob/master/python-package/insightface/model_zoo/arcface_onnx.py).
- [Proveedor CUDA de ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html).
- [Tutorial oficial de detección y reconocimiento de OpenCV](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html).
- [Condiciones de licencias InsightFace](https://www.insightface.ai/solutions/face-recognition-licensing).
