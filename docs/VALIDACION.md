# Validación y pruebas

Estado de la validación del proyecto: qué se comprueba automáticamente, qué se ha verificado manualmente y qué límites tiene.

## Ejecutar las pruebas

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt   # una sola vez
./probar.sh
```

`probar.sh` ejecuta, por este orden: la batería `pytest` (**86 pruebas**), la comprobación de sintaxis de ambos ficheros JavaScript (`node --check`), la integración estática HTML/DOM (`scripts/check_static.py`) y la sintaxis de los scripts Bash. El mismo conjunto se ejecuta en cada *push* mediante GitHub Actions (`.github/workflows/ci.yml`), sin necesidad de descargar pesos de modelos.

Una advertencia de deprecación de Starlette sobre el transporte `httpx` del cliente de pruebas es esperada y no indica un fallo de la aplicación.

## Qué cubren las pruebas

- **Almacenamiento**: persistencia SQLite, IDs estables, límites de muestras, transacciones, borrado en cascada, retención, copia de seguridad consistente y rechazo de esquemas futuros.
- **Reconocimiento**: normalización de vectores, candidatos por persona, margen de ambigüedad, rechazo de desconocidos, confirmación en varios fotogramas, seguimiento y exclusión de etiquetas duplicadas.
- **Capturas**: caducidad, fijación del fotograma elegido y tokens de un solo uso aislados por sesión.
- **Visión**: preprocesamiento RGB, alineación, decodificación SCRFD y dimensiones ArcFace con salidas sintéticas controladas; rechazo de imágenes vacías, corruptas o excesivas.
- **API HTTP y WebSocket** (transporte ASGI en memoria): registro, reconocimiento, historial, muestras, borrado, recuperación ante fotogramas inválidos, límite de sesiones y validación de parámetros.
- **Seguridad**: rechazo de hosts y orígenes ajenos, cabecera obligatoria en escrituras, límites de cuerpo, neutralización de fórmulas en el CSV exportado y validación de URL de vídeo (se rechazan `file://`, `concat:`, inyección de saltos de línea, etc.).
- **Expresiones faciales**: activación independiente por sesión, liberación del modelo al desconectar la última sesión, recuperación tras fallos y descarga con verificación SHA-256.
- **Importación y fuentes por URL**: varias caras por foto, EXIF, límites de tamaño, sugerencias de duplicados, ejecución real de FFmpeg sobre vídeo sintético y fuente de red simulada.

Las pruebas crean sus datos en directorios temporales; no usan fotos de personas reales. El doble de motor `FakeEngine` existe solo en `tests/conftest.py` y no está accesible desde la aplicación en ejecución.

## Verificación manual realizada

- Carga y ejecución real de los modelos `buffalo_l` y EmotiEffLib en CPU (`./iniciar.sh verify`, `./iniciar.sh verify-emotions`).
- Interfaz en Chromium con vídeo sintético: activación de expresiones, etiquetas por cara, liberación del modelo y reactivación; sin errores de JavaScript; sin desbordamiento horizontal en escritorio (1440 px) y móvil (390 px).

## Límites de lo verificado

- No se mide la **precisión** de reconocimiento ni de expresiones sobre conjuntos de caras reales. Las cifras públicas de los modelos (LFW, AffectNet…) no equivalen al comportamiento en tu cámara.
- No se publican **FPS** de referencia: dependen de tu hardware. Usa `./iniciar.sh benchmark` (ver [Modelos y rendimiento](MODELOS_Y_RENDIMIENTO.md)).
- La ruta **CUDA** y las **cámaras de red** reales dependen del entorno del usuario y no forman parte de la integración continua.
- No hay detección de presencia real (*liveness*): una fotografía podría producir una coincidencia.

## Lista de comprobación para tu equipo

1. `./instalar.sh` y `./iniciar.sh verify`.
2. `./iniciar.sh` abre el servicio local y el navegador.
3. Selección de cámara, espejo y liberación al detener.
4. Registrar una persona con varias muestras y comprobar el reconocimiento tras reiniciar.
5. Probar 1, 3 y 5 personas con iluminación y distancias representativas.
6. Activar GPU (`./activar_gpu.sh`) y confirmar **CUDA** en la cabecera.
7. Importar fotos o carpetas y revisar las detecciones antes de guardarlas.
8. Conectar una URL de cámara real y comprobar vista previa, etiquetas y cierre.
