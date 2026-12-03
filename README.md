# CyberPulse 🛡️

Sistema automatizado de threat intelligence y alertas tempranas de ciberseguridad, en español, para la comunidad InfoSec, estudiantes y equipos de Blue Team.

**[@CyberPulse89 en Instagram](https://www.instagram.com/cyberpulse89/)**

## Qué hace

CyberPulse monitorea fuentes de noticias de ciberseguridad en inglés, analiza cada hallazgo con un modelo de lenguaje (con validación anti-alucinación contra la fuente original), genera un carrusel visual y lo publica automáticamente en Instagram.

1. **Monitoreo** — Lee RSS de fuentes como The Hacker News, BleepingComputer, Krebs on Security, Dark Reading y SecurityWeek.
2. **Análisis con verificación** — Gemini extrae y traduce el hallazgo al español, pero cada CVE, CVSS y versión mencionados se valida contra el texto original de la fuente antes de aceptarse. Si el modelo no puede justificar un dato con la fuente, se rechaza y se reintenta.
3. **Generación visual** — Un frontend en React + Vite renderiza las 5 slides del carrusel; Playwright las captura como imágenes.
4. **Publicación** — Las imágenes se suben a Cloudflare R2 y se publican como carrusel en Instagram vía la Graph API de Meta.
5. **Persistencia** — Cada noticia se registra en SQLite con su estado (detectada → analizada → renderizada → publicada), evitando duplicados y permitiendo reintentos seguros ante fallos.

## Arquitectura

```
cyberpulse-bot/          # Backend Python: monitoreo, análisis, publicación
  app/
    lector_rss.py        # Lectura y deduplicación de feeds RSS
    analizador.py         # Prompt + validación anti-alucinación con Gemini
    esquemas.py            # Esquema Pydantic de la salida del análisis
    glosario.py            # Reglas de traducción y estilo español
    generador.py            # Orquesta a Playwright para renderizar las slides
    almacenamiento_r2.py     # Subida de imágenes a Cloudflare R2
    historial_db.py           # Persistencia de estado en SQLite
    bot_cyberpulse.py          # Orquestación del ciclo y publicación en Meta
    config.py                   # Configuración centralizada (variables de entorno)
  tests/                  # Suite de tests (pytest)

cyberpulse-templates/    # Frontend React + Vite: plantillas visuales del carrusel
```

Ambos servicios corren en contenedores Docker separados, conectados por una red interna (`docker-compose.yml`).

## Stack

- **Backend:** Python, Google Gemini API, SQLite, Playwright, Docker
- **Frontend:** React, Vite, Tailwind CSS
- **Almacenamiento:** Cloudflare R2 (S3-compatible)
- **Publicación:** Meta Graph API (Instagram)

## Principios de diseño

- **Nunca publicar sin verificar.** Ningún CVE, CVSS o afirmación específica se publica si no aparece literalmente en la fuente original.
- **Nunca inflar severidad.** El nivel de certeza de la fuente (confirmado / posible / sin evidencia) se preserva en la traducción.
- **Fail-safe, no fail-silent.** Cada etapa del pipeline (red, IA, renderizado, publicación) tiene manejo explícito de errores, reintentos con backoff, y el estado queda siempre registrado.

## Configuración local

1. Copia `.env.example` a `.env` en `cyberpulse-bot/` y completa tus credenciales (ver esa plantilla para la lista completa).
2. `docker compose up --build` desde `cyberpulse-bot/`.
3. El valor predeterminado del código es `DRY_RUN=true`, pero `.env` puede activarlo en modo de publicación. Comprueba el modo antes de arrancar. Los borradores completos se conservan en `media/revision-alertas/<fecha-UTC>/`, con imágenes, análisis, caption y manifiesto. `media/post_pendiente.txt` sigue apuntando al último resultado para compatibilidad.

### Comprobación y primer ciclo

Desde `cyberpulse-bot/`, con Docker Desktop disponible, construye los servicios y ejecuta la comprobación aislada.

```powershell
docker compose build
docker compose up -d plantillas-vite
docker compose run --rm -e DRY_RUN=true bot-python python -m app.comprobar_arranque
```

Esta comprobación verifica configuración mínima, escritura en disco, Chromium y carga de las plantillas. La presencia de credenciales requiere una comprobación externa adicional para confirmar permisos y vigencia.

Genera como máximo un borrador y termina el proceso.

```powershell
docker compose run --rm -e DRY_RUN=true bot-python python -m app.bot_cyberpulse --once
```

Si Gemini devuelve un error temporal (por ejemplo 503), tras los reintentos cortos
la noticia queda pendiente durante al menos 15 minutos, sin consumir intentos
editoriales ni publicar. `--once` termina: para reintentar hay que ejecutar el
comando de nuevo una vez vencida la espera. En modo continuo se reevalúa en los
ciclos posteriores. Los rechazos editoriales y los bloqueos de publicación
ambigua conservan sus controles.

Para usar respaldos de texto, configura en `.env`:
`GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-3.6-flash`.
Se prueban en ese orden tras el principal ante 429, 500, 502, 503, 504 o modelo
no encontrado (404). Cada respuesta debe pasar el mismo esquema y verificación
contra la fuente; un rechazo editorial no activa otro modelo. Si todos fallan
temporalmente, la noticia se aplaza. La API no garantiza cuota disponible por
listar un modelo; la selección se basa en respuestas reales y no cambia voces.
Los respaldos deben estar habilitados en tu cuenta y conservan sus tarifas.
Un valor vacío desactiva el respaldo. El modelo que completó el análisis queda
registrado en `meta.modelo_ia` y en el registro de ejecución.

Las noticias nuevas distinguen `enfoque=accionable` (predeterminado: requiere
medidas específicas respaldadas) de `informativo` (incidentes de terceros sin
CVEs ni recomendaciones concretas). Una informativa requiere al menos dos citas,
acciones vacías y conserva las comprobaciones de identidad, temporalidad y fuente.
Su carrusel se identifica como «Noticias en contexto» y cierra con seguimiento
de la fuente, sin severidad visible ni checklist de mitigaciones. No se convierte
una vulnerabilidad o un rechazo de validación en informativa para publicarlo.

Revisa la nueva carpeta en `media/revision-alertas/`. El manifiesto se escribe después de copiar todas las imágenes y permite distinguir paquetes completos de una exportación interrumpida. La noticia queda marcada para revisión en SQLite. Cambiar posteriormente a modo real no aprueba ni publica ese borrador automáticamente.

Para un primer ciclo de publicación real de una noticia nueva, una vez revisados el modo y los permisos, usa la misma entrada con `DRY_RUN=false`.

```powershell
docker compose run --rm -e DRY_RUN=false bot-python python -m app.bot_cyberpulse --once
```

Evita ejecutar el ciclo único a la vez que el servicio continuo, porque comparten el directorio de render. El ciclo predeterminado continuo escanea cada 900 segundos y actualmente carece de un límite diario de publicaciones. Para habilitarlo tras el piloto, usa `docker compose up -d bot-python` y observa `docker compose logs -f bot-python`. Puedes detenerlo con `docker compose stop bot-python`.

## Estado del proyecto

Proyecto activo y en desarrollo, mantenido por su autor como parte de su formación en ciberseguridad.

## Desarrollo y seguridad

- [Arquitectura y límites de confianza](ARCHITECTURE.md)
- [Guía para contribuir](CONTRIBUTING.md)
- [Política de seguridad](SECURITY.md)

Antes de abrir un pull request, ejecuta las pruebas y controles descritos en
`CONTRIBUTING.md`. Nunca adjuntes el archivo `.env`, tokens, bases de datos locales
ni respuestas completas de APIs en commits, issues o logs públicos.

## Licencia

MIT — ver [LICENSE](LICENSE).
