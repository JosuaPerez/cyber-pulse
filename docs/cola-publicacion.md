# Cola de publicación y aprobación

El bot ya no publica en el mismo ciclo en que genera una alerta. Cada carrusel renderizado se guarda como paquete en `media/revision-alertas/<ts>/` y entra en la tabla `cola_publicacion`. Desde ahí sale **en su franja horaria**, con un **tope diario**, y se publica **exactamente el paquete revisado**: las mismas imágenes y el mismo caption, sin volver a llamar a la IA.

```text
pendiente_revision --aprobar--> aprobada --llega la franja--> publicando --> publicada
        |                          |                               +-----> fallida | ambigua
        +------rechazar------> rechazada <--+
```

- **fallida:** Meta rechazó la publicación o el paquete está incompleto. No se reintenta sola: usa `reprogramar`.
- **ambigua:** no se sabe si Meta publicó, porque la respuesta se perdió o hubo un error inesperado. Comprueba Instagram. Si el post salió, usa `confirmar`; si no salió, usa `reprogramar`.
- **publicando:** el bot la marca justo antes de llamar a Meta. Si el proceso muere a mitad, el elemento se queda así y no se vuelve a publicar solo. Trátalo como si fuera `ambigua`.

## Configuración

En `cyberpulse-bot/.env` (todas las variables son opcionales y se muestran con su valor por defecto):

```bash
MODO_PUBLICACION=revision          # revision | auto
FRANJAS_PUBLICACION=19:00          # HH:MM separadas por comas, p. ej. 12:00,19:00
ZONA_HORARIA_PUBLICACION=-05:00    # desfase fijo ±HH:MM de las franjas
TOPE_DIARIO_PUBLICACIONES=1        # máximo de alertas por día local
VENTANA_TEMA_REPETIDO_DIAS=7       # días en los que un tema cuenta como repetido
RETRASO_MAXIMO_FRANJA_MINUTOS=120  # una franja perdida por más tiempo se reprograma
```

- **`revision`:** todo espera `aprobar`. Al aprobar, el elemento recibe la siguiente franja libre.
- **`auto`:** lo validado se programa solo, salvo los temas repetidos, que esperan revisión.
- **Temas repetidos:** una alerta comparte tema con otra de la cola de los últimos `VENTANA_TEMA_REPETIDO_DIAS` días cuando coincide alguno de estos datos: un CVE, la organización, el nombre de la vulnerabilidad o un nombre propio inequívoco del titular (por ejemplo `ShinyHunters` o `LockBit`). En ese caso, `listar` muestra un `AVISO`.
- **Avisos informativos** (`enfoque: informativo`: filtraciones, campañas de estafa, estudios, leyes): siempre esperan revisión, también en modo `auto`, porque la fuente no trae medidas verificadas.
- **`DRY_RUN=true` sigue mandando:** se encola, se aprueba y se programa, pero nada sale a Meta.

## Comandos

Desde `cyberpulse-bot/`. Con Docker, antepón `docker compose exec bot-python`:

```bash
python -m app.cola listar                 # abiertas; --todas para el histórico
python -m app.cola ver 12                 # estado, ruta del paquete y caption
python -m app.cola aprobar 12             # programa en la siguiente franja libre
python -m app.cola rechazar 12 --motivo "Demasiado técnica"   # la noticia queda descartada
python -m app.cola reprogramar 12 [--para "2026-12-06 19:00"] # hora local de publicación
python -m app.cola publicar-ahora 12      # solo una aprobada y con DRY_RUN=false
python -m app.cola confirmar 12 --post 1789...   # cierra una ambigua encontrada en Instagram
```

### Panel local

Si prefieres revisar en el navegador en lugar de por CLI:

```bash
docker compose exec bot-python python -m app.panel --host 0.0.0.0
```

Después abre <http://127.0.0.1:8765/>. Verás cada elemento abierto con sus imágenes, el caption, el aviso y los botones **Aprobar** y **Rechazar** (este último con motivo). Para cerrarlo, pulsa Ctrl+C.

- **Solo localhost:** docker-compose publica el puerto en `127.0.0.1` del anfitrión, nunca en la red local.
- **Peticiones ajenas:** el panel rechaza cualquier cabecera `Host` que no sea local, para protegerse del DNS rebinding.
- **Acciones protegidas:** las acciones exigen un token CSRF nuevo en cada arranque y un `Origin` local.
- **Imágenes:** solo sirve las imágenes que aparecen en el `manifest.json` del paquete.
- **Sin Docker:** también funciona desde `cyberpulse-bot/` con `python -m app.panel`, que escucha en `127.0.0.1`.

Las imágenes del paquete están en `cyberpulse-bot/media/revision-alertas/<ts>/`. Esa carpeta está montada en Docker, así que también la ves desde Windows. En cada ciclo, el log dice cuántas publicaciones esperan revisión.

## Comportamiento del centinela

Cada ciclo hace esto, en orden:
1. Publica como máximo **un** elemento aprobado cuya franja haya llegado. Si el bot estuvo parado y la franja pasó hace más de `RETRASO_MAXIMO_FRANJA_MINUTOS`, lo reprograma a la siguiente franja libre en lugar de publicar a deshora. También lo reprograma si ya se alcanzó el tope del día.
2. Genera como máximo una alerta nueva y la encola.

Un fallo en la cola no detiene la generación de borradores.

## Migración

- **SQLite:** es una migración **aditiva**. Al primer uso se crea la tabla `cola_publicacion` con `CREATE TABLE IF NOT EXISTS`. La tabla `publicaciones` no cambia. Las noticias en cola conservan `requiere_revision=1`, igual que antes con `DRY_RUN`, así que el selector no las vuelve a generar.
- **Configuración:** son seis variables nuevas, todas opcionales (ver arriba y `.env.example`).
- **Cambio de comportamiento:** con `DRY_RUN=false`, el bot ya **no** publica al instante. Publica desde la cola, tras la aprobación y en su franja.
- **Paquetes de antes:** los paquetes que ya había en `media/revision-alertas/` no entran en la cola. Para publicar alguno, devuelve la noticia al flujo para que se genere de nuevo y entre en la cola: `python scripts/reconciliar_publicacion_meta.py reintentar <clave_historial> --confirmo-no-publicada`.
- **Activar:** reinicia el bot reconstruyendo la imagen:

  ```bash
  docker compose up -d --build
  ```

## Rollback

1. Haz `git revert` del merge y reconstruye la imagen con `docker compose up -d --build`.
2. La tabla `cola_publicacion` queda inerte. Puedes borrarla con `DROP TABLE cola_publicacion;`, aunque no hace falta.
3. Las noticias que estaban en la cola siguen con `requiere_revision=1`, como los paquetes de `DRY_RUN` de antes. Si quieres publicar alguna con el flujo anterior, usa `scripts/reconciliar_publicacion_meta.py reintentar <clave_historial> --confirmo-no-publicada`.
