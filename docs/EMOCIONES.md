# Expresiones faciales en vivo

Ejecuta `./instalar.sh` para instalar o actualizar esta función, reinicia el servidor y recarga la página. El instalador mantiene el runtime CUDA existente y añade EmotiEffLib 1.1.1, ONNX, OpenCV y ml-dtypes al entorno del proyecto. No instala PyTorch ni TensorFlow. La instalación sin dependencias automáticas de EmotiEffLib es intencional: `onnxruntime-gpu` proporciona el mismo módulo `onnxruntime`, aunque los metadatos de EmotiEffLib pidan la distribución CPU. No instales ambas distribuciones del runtime simultáneamente.

En **Cámara en vivo**, marca **Analizar emociones faciales**. Puedes marcarlo antes de conectar la cámara: el modelo solo se carga cuando existe una sesión de vídeo. El estado muestra la carga y después `Activo · EmotiEffLib · CPU`. Funciona con webcam y fuentes por URL. El reconocimiento facial conserva su proveedor habitual; las expresiones usan CPU, hasta cuatro hilos, y añaden tiempo al análisis.

La etiqueta `Exp.: …` aparece en una segunda línea junto al recuadro existente y en la tarjeta de la misma cara. Las clases son Alegría, Neutral, Tristeza, Sorpresa, Enfado, Miedo, Asco y Desprecio. Una puntuación softmax máxima inferior a 0,45 se muestra como **Incierta**; ese umbral es una elección inicial, no una calibración de fiabilidad. Las caras rechazadas por calidad o con recortes menores de 32 px muestran **Sin estimación**. No se interpreta automáticamente una mala imagen como expresión neutral.

Desmarcar oculta las etiquetas inmediatamente y solicita detener el análisis de esa sesión. Al completarse la solicitud, no se ejecuta inferencia de expresiones para ella. El modelo compartido se libera cuando ninguna sesión lo utiliza; cerrar la cámara o desconectarse también libera su uso. Las activaciones pertenecen a cada conexión y no se guardan en configuración. Las reconexiones de la interfaz vuelven a aplicar la selección del checkbox.

Si falla la carga, el checkbox vuelve a desactivado y muestra un error. Si falla la inferencia, se desactiva el análisis de expresiones de las sesiones que usaban ese modelo y se libera; la detección y el reconocimiento continúan. Puedes volver a activarlo. Las solicitudes rápidas se serializan y las respuestas de sesiones anteriores no vuelven a mostrar etiquetas.

## Modelo e instalación local

Se utiliza `enet_b0_8_best_afew.onnx`, del [repositorio oficial de EmotiEffLib](https://github.com/sb-ai-lab/EmotiEffLib), fijado al commit `af833487321c3efdcb1768a91a6c656a1986fdf6`. Ruta local: `models/emotiefflib/enet_b0_8_best_afew.onnx`.

SHA-256 esperado: `7aa2ea31c1311f4f8aa9d3fdb085d418dd4e7a48c4b9ed41df8c044f91d0213f`.

La descarga tiene límite de tamaño y se instala atómicamente después de verificar el hash. Se verifica de nuevo antes de cargarlo. El uso de cámaras no descarga archivos ni escribe en la caché global del usuario. Un adaptador del constructor ONNX de EmotiEffLib permite usar el archivo local y limitar hilos; el preprocesamiento RGB, la extracción de características y la clasificación proceden de la biblioteca.

```bash
./iniciar.sh download-emotions  # Descargar o reparar pesos con Internet
./iniciar.sh verify-emotions    # Verificar hash, cargar y ejecutar calentamiento real
```

El código de EmotiEffLib está publicado bajo [Apache-2.0](https://github.com/sb-ai-lab/EmotiEffLib/blob/main/LICENSE). El alcance no comercial de este proyecto por sus pesos de InsightFace se mantiene.

## Interpretación y datos

La salida es una clasificación de apariencia facial, no una medición del estado emocional interno. No permite concluir qué siente la persona. Ninguna etiqueta ni puntuación se incorpora a SQLite, al historial, a las fotos registradas o a la configuración. Se calcula a partir de la detección del fotograma actual y se envía únicamente a su sesión local.

Las pruebas automatizadas comprueban correspondencia de recortes por cara, RGB, calidad, activación por sesión, errores, liberación y fuentes por URL. El calentamiento real valida ejecución del modelo, no su precisión. El rendimiento y la fiabilidad con una webcam real dependen de la imagen y del equipo.
