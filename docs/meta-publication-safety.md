# Publicación segura en Meta

## Autenticación

El token se envía en el encabezado HTTP `Authorization: Bearer ...`. No forma parte de query strings ni payloads, reduciendo la posibilidad de que aparezca en URLs, excepciones o logs.

Única excepción: `GET /debug_token` exige el token en `input_token`. Esa llamada solo la hace `app/meta_graph.py`, que ante un error de red registra únicamente el tipo de excepción, nunca su mensaje ni la URL.

## Errores de Meta

`app/meta_graph.py` convierte el cuerpo `{"error": {...}}` en `MetaError` con `code`, `error_subcode`, `type` y `fbtrace_id`. El log distingue token inválido o caducado (`code` 102/190, nivel CRITICAL), límite de uso (`code` 4/17/32/613) y el resto de rechazos.

## Vigilancia del token

Con `DRY_RUN=false`, el bot consulta `/debug_token` al arrancar y cada 24 horas. Registra la fecha de caducidad, avisa cuando faltan `META_TOKEN_AVISO_DIAS` días o menos (30 por defecto) o falta `instagram_basic`/`instagram_content_publish`, y marca como CRITICAL un token caducado o revocado. Un fallo de esta comprobación no detiene el bot.

Comprobación manual, sin publicar nada:

```bash
python -m app.meta_graph check-token
```

Códigos de salida: `0` válido, `1` aviso, `2` inválido o caducado, `3` no se pudo comprobar.

## Integridad del carrusel

CyberPulse exige el número exacto de imágenes esperado (4 o 5) y un contenedor válido de Meta por imagen. Antes de ensamblar, espera a que cada contenedor hijo llegue a `FINISHED`; `ERROR` o `EXPIRED` en cualquiera cancela la publicación. Si una subida, la creación de un item o su procesamiento falla, no se ensambla ni publica un carrusel parcial. El sondeo usa backoff exponencial desde `META_POLL_INTERVAL` hasta 4 veces ese valor, con `META_POLL_TIMEOUT` como límite total.

## Parada ordenada

`docker stop` envía SIGTERM. El centinela termina el ciclo en curso (incluido el sondeo de Meta y el registro en SQLite) y después sale; no interrumpe una publicación a medias. `docker-compose.yml` fija `stop_grace_period: 3m` para dar tiempo a ese cierre.

## Resultado ambiguo

Antes de invocar `media_publish`, se guarda `meta_creation_id` y se activa `meta_publicacion_pendiente`. Si la petición termina en timeout, error HTTP no interpretable o JSON inválido, el bot:

1. No declara que la publicación falló.
2. No la reintenta automáticamente.
3. La marca para revisión manual.
4. Conserva el `creation_id` para investigar.

Esta política evita que una respuesta perdida provoque un post duplicado.

## Reconciliación

Lista los casos pendientes:

```powershell
cd cyberpulse-bot
python scripts/reconciliar_publicacion_meta.py listar
```

Después de verificar directamente en Instagram:

```powershell
# Si el post existe:
python scripts/reconciliar_publicacion_meta.py confirmar "CLAVE" "META_POST_ID"

# Solo si se confirmó que no existe:
python scripts/reconciliar_publicacion_meta.py reintentar "CLAVE" --confirmo-no-publicada
```

Nunca uses `reintentar` basándote únicamente en un timeout o en el log local. Primero comprueba la cuenta de Instagram.
