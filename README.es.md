# Face Registry — Reconocimiento facial y detección de emociones en tiempo real

[![CI](https://github.com/kriswarrior/face-recognition-emotion-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/kriswarrior/face-recognition-emotion-detection/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/código-MIT-green.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSocket-009688.svg)
![ONNX Runtime](https://img.shields.io/badge/ONNX%20Runtime-CPU%20%7C%20CUDA-informational.svg)
![Privacidad](https://img.shields.io/badge/privacidad-100%25%20local-success.svg)

**Face Registry** es una aplicación web *local* para **detectar varias caras, reconocerlas a lo largo del tiempo y estimar sus emociones (expresiones faciales) en tiempo real** desde una webcam, una cámara de red o una carpeta de fotos. Las caras se comparan con una galería persistente en **SQLite**, de modo que la app reconoce a la misma persona en sesiones distintas y registra cada aparición en un historial consultable. En directo se estiman **ocho expresiones** para cada cara visible.

Todo se ejecuta en tu equipo: el vídeo, los vectores y las fotos nunca salen de `localhost`.

> 🇬🇧 [Read in English](README.md)

![Vista de cámara en vivo con etiquetas de emoción en tiempo real](docs/images/live-camera-emotions.png)

*Cámara en vivo con vídeo sintético de prueba: un recuadro por cara, IDs temporales para desconocidos y expresión estimada por cara. En las capturas no aparece ninguna persona real.*

## Funciones

| Área | Qué hace |
|---|---|
| **Detección facial** | Detector SCRFD (InsightFace `buffalo_l`) con ONNX Runtime; varias caras por fotograma, filtros de tamaño y nitidez |
| **Reconocimiento facial** | Vectores ArcFace de 512 dimensiones, similitud coseno, margen de ambigüedad y confirmación en varios fotogramas para evitar parpadeos y falsos positivos |
| **Reconocimiento en el tiempo** | IDs permanentes (`P-…`), IDs temporales (`T-…`), varias muestras por persona, historial de apariciones con retención y exportación CSV |
| **Emociones en tiempo real** | EmotiEffLib (EfficientNet-B0) clasifica **8 expresiones**: enfado, desprecio, asco, miedo, alegría, neutral, tristeza y sorpresa. Opcional, carga bajo demanda y liberación al desactivar |
| **Fuentes** | Webcam (`getUserMedia`), flujos RTSP/RTSPS/HTTP(S) con FFmpeg, importación de JPG/PNG/WebP con revisión de varias caras |
| **Hardware** | CPU de serie; aceleración NVIDIA CUDA opcional (`./activar_gpu.sh`) |
| **Privacidad y seguridad** | Solo `127.0.0.1`, cabecera anti-CSRF, comprobación de origen, CSP estricta, subidas acotadas, sin CDN ni analítica ni APIs faciales externas |
| **Ingeniería** | 86 pruebas automáticas, CI con GitHub Actions, dependencias fijadas, CLI de copia de seguridad, diagnóstico y benchmark |

## Cómo funciona

```mermaid
flowchart LR
    A[Webcam / RTSP / Fotos] -->|fotogramas JPEG por WebSocket| B[FastAPI]
    B --> C[Detección SCRFD]
    C --> D[Vector ArcFace]
    D --> E{¿Coincide en la galería SQLite?}
    E -->|sí, confirmada en N fotogramas| F[Persona P-…]
    E -->|no / ambigua| G[Desconocida T-…]
    C --> H[Expresión EmotiEffLib, opcional]
    F --> I[(SQLite: personas, muestras, apariciones)]
    F --> J[Interfaz web: recuadros, nombres, emociones]
    G --> J
    H --> J
```

Más detalle en [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md).

## Inicio rápido

Requisitos: Linux x86_64, Python 3.12 y un navegador actual. FFmpeg es opcional (cámaras de red).

```bash
git clone https://github.com/kriswarrior/face-recognition-emotion-detection.git
cd face-recognition-emotion-detection
./instalar.sh      # crea .venv, instala dependencias fijadas, descarga y verifica los modelos
./iniciar.sh       # sirve http://localhost:8000
```

Abre **http://localhost:8000**, pulsa **Activar cámara** y concede permiso a localhost. Marca **Analizar emociones faciales** para activar las emociones en vivo.

Aceleración NVIDIA opcional: `./activar_gpu.sh && ./iniciar.sh`. La cabecera debe indicar **CUDA**; si muestra **CPU**, se informa tal cual.

Comandos útiles:

```bash
./iniciar.sh --port 8001                 # otro puerto local
./iniciar.sh --no-browser                # no abrir el navegador
./iniciar.sh doctor                      # diagnóstico sin activar la cámara
./iniciar.sh verify                      # carga los modelos y ejecuta una inferencia
./iniciar.sh verify-emotions             # verifica EmotiEffLib en CPU
./iniciar.sh backup                      # copia SQLite consistente (permisos 600)
./iniciar.sh benchmark --image foto.jpg --iterations 20
./probar.sh                              # pruebas automatizadas
```

## Registrar y reconocer

1. Pulsa **Activar cámara** y, en **Caras detectadas**, **Guardar cara**.
2. Deja **Nueva persona**, escribe un nombre opcional y guarda.
3. Añade 5–10 muestras claras con pequeños cambios de ángulo e iluminación eligiendo esa persona en **Guardar como**.
4. Tras tres coincidencias consecutivas el recuadro mostrará el nombre (o el ID permanente). Consulta **Historial** para ver las apariciones.

También puedes ir a **Personas → Importar imágenes**, o elegir **Cámara o vídeo por URL** encima del preview. Guía: [Importación y fuentes](docs/IMPORTACION_Y_FUENTES.md).

## Privacidad por diseño

- Los fotogramas se analizan en memoria y no se escriben en disco.
- Solo se guardan los recortes y vectores que confirmas manualmente, en un SQLite local con permisos `600`.
- Las puntuaciones de emoción **no** se guardan en el historial.
- El repositorio **no** incluye datos biométricos, pesos de modelos ni configuración personal: `data/`, `models/` y `config.local.json` están en `.gitignore` y el instalador descarga los pesos de sus fuentes oficiales con verificación SHA-256.

Más información: [Licencias y datos](docs/LICENCIAS_Y_DATOS.md) · [Política de seguridad](SECURITY.md).

## Documentación

| Documento | Contenido |
|---|---|
| [Instalación](docs/INSTALACION.md) | Python, instalación, CUDA, uso offline y solución de problemas |
| [Imágenes y fuentes por URL](docs/IMPORTACION_Y_FUENTES.md) | Importar fotos/carpetas, registro manual y cámaras RTSP/HTTP |
| [Parámetros](docs/PARAMETROS.md) | Valores, límites, unidades y calibración |
| [Arquitectura](docs/ARQUITECTURA.md) | Flujo del vídeo, modelos, seguimiento, datos y concurrencia |
| [API](docs/API.md) | Rutas HTTP, WebSocket y ejemplos (OpenAPI en `/openapi.json`) |
| [Modelos y rendimiento](docs/MODELOS_Y_RENDIMIENTO.md) | Elección técnica y cómo medir tu equipo |
| [Expresiones faciales](docs/EMOCIONES.md) | Modelo, etiquetas y límites |
| [Validación](docs/VALIDACION.md) | Qué se prueba y qué no |
| [Licencias y datos](docs/LICENCIAS_Y_DATOS.md) | Pesos, dependencias, conservación |

## Tecnologías

Python 3.12 · FastAPI · Starlette · Pydantic · Uvicorn · WebSockets · ONNX Runtime (CPU/CUDA) · InsightFace (SCRFD + ArcFace) · EmotiEffLib · SQLite · NumPy · Pillow · FFmpeg · JavaScript/Canvas sin frameworks ni CDN · pytest · GitHub Actions.

## Límites y uso responsable

El reconocimiento es probabilístico: una cara pequeña, desenfocada, tapada o con mala luz puede quedar desconocida. **No hay prueba de presencia real**: una fotografía podría producir una coincidencia. La expresión facial es una estimación de lo visible, **no el estado emocional real** de la persona. Es un laboratorio de investigación y aprendizaje; no debe usarse para control de acceso, autenticación ni decisiones sobre personas. Registra solo a personas que participen voluntariamente y cumple la normativa de privacidad aplicable.

## Licencia

- **Código fuente:** [MIT](LICENSE).
- **Los pesos de los modelos no se incluyen y tienen sus propias condiciones.** Los pesos `buffalo_l` de InsightFace que descarga el instalador son solo para **investigación no comercial**; los de EmotiEffLib tienen su propia licencia. Consulta [Licencias y datos](docs/LICENCIAS_Y_DATOS.md) antes de cualquier uso comercial.

## Contribuir

Se aceptan *issues* y *pull requests*: lee [CONTRIBUTING.md](CONTRIBUTING.md). Para informar de una vulnerabilidad, sigue [SECURITY.md](SECURITY.md).
