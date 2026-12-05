"""Reels educativos semanales: Claude Code escribe el guion, el bot lo renderiza y lo encola.

Flujo en archivos bajo BORRADORES_DIR/reels:

1. Si hay menos de REELS_EN_CURSO reels abiertos (en cola o pedidos), el bot escribe
   `solicitudes/<tema>.json` con el tema, las instrucciones, el esquema y un ejemplo.
2. Claude Code (tarea programada) escribe el guion en `respuestas/<tema>.json`.
3. El bot valida el guion. Si no pasa, deja la corrección en la solicitud. Si pasa,
   renderiza el MP4 con edge-tts y subtítulos por palabra, y lo encola como reel.
   Un reel siempre espera revisión y sale en las franjas de FRANJAS_REELS.

CLI (no publica nada):
    python -m app.reels_programados estado
    python -m app.reels_programados preparar
    python -m app.reels_programados procesar
    python -m app.reels_programados validar   # comprueba respuestas sin renderizar
"""

import argparse
import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from app import cola, config
from app.alertas_v3 import errores_apertura
from app.borradores import Rutas
from app.historial_db import marcar_tema_usado, tema_ya_usado
from app.reel_educativo import PILOT, Guion, exportar
from app.temas_educativos import TEMAS_EDUCATIVOS
from app.voz_educativa import DEFAULT_MODEL

logger = logging.getLogger(__name__)

REELS_EN_CURSO = 2
MAX_INTENTOS = 3
MAX_PALABRAS_NARRACION = 150  # unos 60 segundos de voz
VIDEO = "reel-subtitled.mp4"

INSTRUCCIONES = """\
Escribe el guion de un reel educativo vertical de 45 a 60 segundos para @cyberpulse89.

- Audiencia: público general hispanohablante, no técnicos. Si el tema es técnico,
  explícalo con un ejemplo cotidiano y una consecuencia concreta para la persona.
- Estructura: 5 o 6 escenas. Gancho, ejemplo, explicación, riesgo o error común,
  qué hacer (acciones concretas y verificables) y cierre con invitación a guardar.
- Narración: frases cortas, para leer en voz alta. En total, como máximo 150 palabras.
- Exactitud: nada inventado. Usa solo prácticas reconocidas y cita 1 a 3 fuentes
  oficiales en `sources` (CISA, INCIBE, OWASP, NIST, documentación del fabricante).
  Los ejemplos son ficticios y deben decirlo.
- Tarjetas: `cards` son 1 a 3 rótulos en MAYÚSCULAS y `notes` el subtítulo de cada una
  (misma cantidad). `visual` es uno de accounts, leak, chain, mail, protect, cta.
- Caption: no empieces con «¡Atención!», «Alerta» ni 🚨. Abre con un gancho concreto
  dirigido a la persona, y termina con una pregunta.
- `id` debe ser exactamente el id de la solicitud.
- Responde SOLO con el JSON del guion en respuestas/<id>.json.
"""


def rutas(base: Path | None = None) -> Rutas:
    return Rutas(Path(base) if base is not None else config.BORRADORES_DIR / "reels").crear()


def _clave(tema_id: str) -> str:
    return f"reel:{tema_id}"


def _leer(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def _escribir(ruta: Path, datos: dict) -> None:
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)


def _archivar(ruta: Path, r: Rutas, sufijo: str) -> None:
    marca = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    shutil.move(str(ruta), str(r.procesadas / f"{ruta.stem}-{marca}.{sufijo}.json"))


def temas_pendientes(db_path=None) -> list[dict]:
    return [t for t in TEMAS_EDUCATIVOS if not tema_ya_usado(_clave(t["id"]), db_path)]


def preparar_solicitud(r: Rutas | None = None, db_path=None) -> Path | None:
    """Pide un guion nuevo si hay menos de REELS_EN_CURSO reels en marcha."""
    r = r or rutas()
    abiertas = list(r.solicitudes.glob("*.json"))
    if cola.reels_abiertos(db_path) + len(abiertas) >= REELS_EN_CURSO:
        return None
    pedidas = {p.stem for p in abiertas}
    tema = next((t for t in temas_pendientes(db_path) if t["id"] not in pedidas), None)
    if tema is None:
        logger.info("Reels: no quedan temas educativos sin usar")
        return None
    ruta = r.solicitudes / f"{tema['id']}.json"
    _escribir(ruta, {
        "tipo": "reel", "id": tema["id"], "tema": tema,
        "instrucciones": INSTRUCCIONES,
        "esquema": Guion.model_json_schema(),
        "ejemplo": _leer(PILOT),
        "creada_en": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "intentos": 0, "correccion": None,
    })
    logger.info("Reels: solicitud de guion creada (%s)", tema["id"])
    return ruta


def validar_guion(texto: str, id_esperado: str, recientes: list[str] | None = None) -> Guion:
    """Guion válido o ValueError con todos los problemas encontrados."""
    try:
        guion = Guion.model_validate_json(texto)
    except ValidationError as exc:
        raise ValueError(f"El JSON no cumple el esquema: {exc}") from None
    problemas = []
    if guion.id != id_esperado:
        problemas.append(f"id debe ser {id_esperado!r}")
    palabras = sum(len(s.narration.split()) for s in guion.scenes)
    if palabras > MAX_PALABRAS_NARRACION:
        problemas.append(f"La narración tiene {palabras} palabras; máximo {MAX_PALABRAS_NARRACION}")
    if any(not re.match(r"^https://", s) for s in guion.sources):
        problemas.append("Cada fuente debe ser una URL https")
    for escena in guion.scenes:
        if escena.notes is not None and len(escena.notes) != len(escena.cards):
            problemas.append(f"Escena «{escena.label}»: notes debe tener tantos elementos como cards")
    problemas += errores_apertura(guion.caption, recientes or [])
    if problemas:
        raise ValueError("; ".join(problemas))
    return guion


def _empaquetar(guion: Guion, carpeta: Path) -> None:
    (carpeta / "analisis.json").write_text(guion.model_dump_json(indent=2), encoding="utf-8")
    (carpeta / "caption.txt").write_text(guion.caption, encoding="utf-8")
    (carpeta / "manifest.json").write_text(
        json.dumps({"tipo": "reel", "video": VIDEO, "imagenes": []}), encoding="utf-8")


def renderizar(guion: Guion, carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    exportar(guion, carpeta, None, 1080, False, "edge", DEFAULT_MODEL, True)
    if not (carpeta / VIDEO).is_file():
        raise RuntimeError("El render no produjo el vídeo")


def procesar_respuestas(r: Rutas | None = None, *, render=renderizar, db_path=None) -> int:
    """Valida, renderiza y encola los guiones recibidos. Devuelve cuántos se encolaron."""
    r = r or rutas()
    encolados = 0
    for respuesta in sorted(r.respuestas.glob("*.json")):
        ident = respuesta.stem
        ruta_solicitud = r.solicitudes / f"{ident}.json"
        if not ruta_solicitud.exists():
            logger.warning("Reels: respuesta sin solicitud (%s); se archiva", ident)
            _archivar(respuesta, r, "huerfana")
            continue
        solicitud = _leer(ruta_solicitud)
        try:
            guion = validar_guion(respuesta.read_text(encoding="utf-8"), ident,
                                  cola.aperturas_recientes(db_path=db_path))
        except ValueError as exc:
            solicitud["intentos"] = solicitud.get("intentos", 0) + 1
            solicitud["correccion"] = str(exc)[:3000]
            _archivar(respuesta, r, "rechazada")
            if solicitud["intentos"] >= MAX_INTENTOS:
                logger.error("Reels: guion %s rechazado %d veces; se abandona el tema",
                             ident, solicitud["intentos"])
                marcar_tema_usado(_clave(ident), db_path)
                _escribir(ruta_solicitud, solicitud)
                _archivar(ruta_solicitud, r, "abandonada")
            else:
                logger.warning("Reels: guion %s rechazado; corrección pedida: %s", ident, exc)
                _escribir(ruta_solicitud, solicitud)
            continue
        marca = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        carpeta = config.MEDIA_DIR / "revision-reels" / f"{marca}-{ident}"
        try:
            render(guion, carpeta)
            _empaquetar(guion, carpeta)
        except Exception as exc:
            # Fallo transitorio (red de Edge, Playwright): se reintenta en otro ciclo.
            solicitud["fallos_render"] = solicitud.get("fallos_render", 0) + 1
            logger.error("Reels: no se pudo renderizar %s (%s: %s)", ident, type(exc).__name__, exc)
            if solicitud["fallos_render"] >= MAX_INTENTOS:
                _archivar(respuesta, r, "sin-render")
                _escribir(ruta_solicitud, solicitud)
                _archivar(ruta_solicitud, r, "sin-render")
            else:
                _escribir(ruta_solicitud, solicitud)
            continue
        item = cola.encolar_reel(_clave(ident), guion.title, carpeta, db_path=db_path)
        marcar_tema_usado(_clave(ident), db_path)
        _archivar(respuesta, r, "aceptada")
        _archivar(ruta_solicitud, r, "atendida")
        logger.info("Reels: «%s» encolado como #%s (espera revisión)", guion.title, item["id"])
        encolados += 1
    return encolados


def ciclo(db_path=None) -> None:
    """Gancho del centinela: nunca lanza."""
    if not config.REELS_ACTIVOS:
        return
    try:
        procesar_respuestas(db_path=db_path)
        preparar_solicitud(db_path=db_path)
    except Exception:
        logger.exception("Fallo en el flujo de reels")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Reels educativos con Claude Code")
    sub = parser.add_subparsers(dest="orden", required=True)
    sub.add_parser("estado", help="Solicitudes y respuestas pendientes")
    sub.add_parser("preparar", help="Crea una solicitud si hay hueco")
    sub.add_parser("procesar", help="Valida, renderiza y encola las respuestas")
    sub.add_parser("validar", help="Comprueba las respuestas sin renderizar")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    r = rutas()
    if args.orden == "estado":
        print(json.dumps({
            "solicitudes": sorted(p.stem for p in r.solicitudes.glob("*.json")),
            "respuestas": sorted(p.stem for p in r.respuestas.glob("*.json")),
            "reels_en_cola": cola.reels_abiertos(),
            "temas_libres": len(temas_pendientes()),
        }, ensure_ascii=False, indent=2))
    elif args.orden == "preparar":
        print(preparar_solicitud(r) or "No hace falta otra solicitud")
    elif args.orden == "validar":
        fallos = 0
        for respuesta in sorted(r.respuestas.glob("*.json")):
            try:
                validar_guion(respuesta.read_text(encoding="utf-8"), respuesta.stem,
                              cola.aperturas_recientes())
                print(f"{respuesta.stem}: VALIDADO")
            except ValueError as exc:
                fallos += 1
                print(f"{respuesta.stem}: RECHAZADO: {exc}")
        return 1 if fallos else 0
    else:
        print(json.dumps({"encolados": procesar_respuestas(r)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
