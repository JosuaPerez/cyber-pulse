# Código legacy

Estos módulos ya no se usan en el pipeline: ningún módulo de `app/` ni ningún test los importa. Se guardan aquí como referencia en lugar de borrarlos.

| Módulo | Qué hacía | Qué lo sustituye |
|---|---|---|
| `creador_reels.py` | Grababa un vídeo vertical con Playwright y Tailwind por CDN, y lo montaba con moviepy. | `app/reel_educativo.py` |
| `motor_audio.py` | Generaba la voz en off con edge-tts. | `app/voz_educativa.py` |
| `creador_banner.py` | Generaba el banner de X con Playwright y Tailwind por CDN. | — (se usó una sola vez) |
| `crear_logo.py` | Generaba la foto de perfil. **Se ejecuta al importarlo.** | — (se usó una sola vez) |
| `ver_modelos.py` | Listaba los modelos de Gemini disponibles. | — |

No forman parte del pipeline activo. Si necesitas recuperar alguno, muévelo de vuelta a `app/` y añade sus tests.
