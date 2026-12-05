# Reels educativos

Dos reels por semana, **martes y jueves a las 12:00 (-05:00)**, sobre los temas de `app/temas_educativos.py`. Pasan por la misma cola que las alertas y **siempre esperan aprobación**, también en modo `auto`.

```text
bot ──solicitud──> data/borradores/reels/solicitudes/<tema>.json
Claude Code (tarea programada) ──guion──> data/borradores/reels/respuestas/<tema>.json
bot: valida → voz edge-tts + subtítulos por palabra → MP4 1080×1920 → cola (tipo reel)
aprobar → franja mar/jue 12:00 → R2 → Meta (media_type=REELS) → publicada
```

- **Guion:** sigue el formato de `content/reels/password-reuse.json`: 5 o 6 escenas, como máximo 150 palabras de narración (unos 60 s), fuentes https y un caption sin aperturas genéricas. Cada escena puede llevar `notes`, el subtítulo de cada tarjeta.
- **Voz y subtítulos:** la voz es edge-tts (`es-CO-GonzaloNeural`). Edge devuelve la posición de cada palabra, así que los subtítulos ya no dependen de Gemini. Esto requiere `edge-tts` 7.4.2: la 7.2.8 recibe un 403 de Microsoft.
- **En curso:** como mucho hay dos reels a la vez, entre los que esperan en la cola y los guiones pedidos.
- **Errores:** un guion rechazado vuelve a la solicitud con `correccion`. Tras 3 rechazos, el tema se abandona. Un fallo de render (por ejemplo, Edge caído) se reintenta en el siguiente ciclo, hasta 3 veces.
- **Paquete:** cada reel se guarda en `media/revision-reels/<ts>-<tema>/`. Ahí están `reel-subtitled.mp4`, `caption.txt`, `subtitles.srt`, `analisis.json` (el guion) y `manifest.json`.
- **Tope diario:** los reels no cuentan en el tope diario de alertas y tienen sus propias franjas. Nunca salen dos reels en la misma franja.

## Revisar

```bash
docker compose exec bot-python python -m app.cola listar          # los reels aparecen como REEL
docker compose exec bot-python python -m app.panel --host 0.0.0.0 # el panel reproduce el vídeo
docker compose exec bot-python python -m app.cola aprobar ID      # pasa a la próxima franja mar/jue
```

## Configuración

| Variable | Por defecto | Para qué |
|---|---|---|
| `REELS_ACTIVOS` | `true` | Pedir, renderizar y encolar reels |
| `FRANJAS_REELS` | `mar 12:00,jue 12:00` | Días (`lun`…`dom`) y horas locales |
| `META_REEL_POLL_TIMEOUT` | `600` | Segundos que se espera a que Meta procese el vídeo |

`DRY_RUN=true` sigue mandando: los reels se encolan y se pueden aprobar, pero no salen a Meta.

## Comandos

```bash
python -m app.reels_programados estado     # solicitudes, respuestas y temas libres
python -m app.reels_programados validar    # comprueba respuestas sin renderizar
python -m app.reels_programados procesar   # valida, renderiza y encola ya
```

## Migración

- **SQLite:** migración aditiva. Se añade a `cola_publicacion` la columna `tipo`, con valor por defecto `'carrusel'`. Lo que ya estaba en la cola se trata como carrusel. Los temas usados se guardan en la tabla `temas_educativos_usados`, que ya existía, con el prefijo `reel:`.
- **Dependencias:** `edge-tts` pasa de 7.2.8 a 7.4.2. Hay que reconstruir la imagen:

  ```bash
  docker compose up -d --build
  ```

## Rollback

1. Haz `git revert` y reconstruye la imagen.
2. La columna `tipo` queda inerte. Los reels que haya en la cola dejan de publicarse bien, así que recházalos antes: `python -m app.cola rechazar ID --motivo rollback`.
3. Para pausar los reels sin revertir nada, pon `REELS_ACTIVOS=false`.
