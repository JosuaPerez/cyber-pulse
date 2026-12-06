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
import ipaddress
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
from app.reel_educativo import EJEMPLO_DOS_MINUTOS, Guion, exportar
from app.temario import TEMARIO_REELS
from app.voz_educativa import DEFAULT_MODEL

logger = logging.getLogger(__name__)

REELS_EN_CURSO = 2
MAX_INTENTOS = 3
MAX_PALABRAS_NARRACION = 150  # formato clásico: unos 60 segundos de voz
MAX_PALABRAS_DOS_MINUTOS = 260  # unos 100 segundos con edge-tts
FORMATO = "dos_minutos"
VERSION_SOLICITUD = 3  # sube al cambiar instrucciones o esquema; refresca solicitudes abiertas
VIDEO = "reel-subtitled.mp4"

INSTRUCCIONES = """\
Escribe el guion de un reel «CyberPulse en 2 minutos» para @cyberpulse89 (formato dos_minutos).

- Audiencia mixta: gente que empieza en ciberseguridad y gente que ya tiene base. Explica
  cada término la primera vez en pocas palabras y da también el detalle técnico real
  (comando, payload, petición, línea de código). Ajusta la profundidad al `nivel` del tema.
- Gancho: la «portada» se entiende en 1–2 segundos. Su narración (máximo 22 palabras)
  abre con el resultado o la sorpresa («Con esto entras a un login sin contraseña»), nunca
  con «Hoy te explico» ni «En este reel». Si puedes, pon en su `bloque` el payload o comando.
- Ritmo: frases cortas, sin relleno ni repeticiones; cada escena cuenta una sola idea.
  Apunta a 150–220 palabras en total (unos 60–75 segundos).
- Cierre: una idea memorable en el title y una llamada a la acción concreta en la
  narración (comentar una palabra, pedir la segunda parte), no un «sígueme» genérico.
- Estructura: 6 a 9 escenas. Empieza con «portada» (title corto que promete el resultado),
  explica el concepto, muestra el mecanismo paso a paso con código o peticiones reales
  («codigo», «peticion», «resultado»), incluye siempre una escena «defensa» con 1 a 3
  puntos concretos y termina con «cierre» (dónde practicarlo de forma legal y una pregunta).
- `tipo` exige contenido: codigo → bloque, peticion → cambio, resultado → estado,
  defensa → puntos. En `title`, *palabra* se pinta con el acento; en código y peticiones,
  [[fragmento]] resalta lo importante. Máximo 6 líneas de 64 caracteres por bloque.
- `acento`: rojo para el ataque, ambar para lo que se rompe, verde para la defensa, cian
  para conceptos. `serie` es el rótulo corto del tema (SQLi, NMAP, XSS) y `nivel` el del tema.
- Ética: todo ocurre en un laboratorio (CTF, DVWA, Web Security Academy, máquinas propias).
  Usa solo direcciones privadas o de documentación (10.x, 192.168.x, 192.0.2.x) y dominios
  example.com/.test/.htb. Nada de objetivos reales.
- Exactitud: comandos, payloads y código deben funcionar tal como se muestran. Cita 1 a 3
  fuentes en `sources` (OWASP, PortSwigger, MITRE, NIST, documentación oficial).
- Narración: frases cortas para leer en voz alta, como máximo 260 palabras en total.
- Caption: no empieces con «¡Atención!», «Alerta» ni 🚨. Abre con un gancho concreto, indica
  dónde practicar y termina con una pregunta antes de los hashtags.
- `id` debe ser exactamente el id de la solicitud. `formato` debe ser "dos_minutos".
- Responde SOLO con el JSON del guion en respuestas/<id>.json. El ejemplo muestra el formato.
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
    return [t for t in TEMARIO_REELS if not tema_ya_usado(_clave(t["id"]), db_path)]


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
        **_contenido_solicitud(),
        "creada_en": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "intentos": 0, "correccion": None,
    })
    logger.info("Reels: solicitud de guion creada (%s)", tema["id"])
    return ruta


def _contenido_solicitud() -> dict:
    return {"version": VERSION_SOLICITUD, "formato": FORMATO, "instrucciones": INSTRUCCIONES,
            "esquema": Guion.model_json_schema(), "ejemplo": _leer(EJEMPLO_DOS_MINUTOS)}


def actualizar_solicitudes(r: Rutas | None = None) -> int:
    """Pasa al formato vigente las solicitudes abiertas que aún no tienen respuesta."""
    r = r or rutas()
    temas = {t["id"]: t for t in TEMARIO_REELS}
    actualizadas = 0
    for ruta in sorted(r.solicitudes.glob("*.json")):
        solicitud = _leer(ruta)
        if solicitud.get("version") == VERSION_SOLICITUD or (r.respuestas / ruta.name).exists():
            continue
        solicitud.update(_contenido_solicitud())
        solicitud["tema"] = temas.get(solicitud.get("id"), solicitud.get("tema"))
        _escribir(ruta, solicitud)
        actualizadas += 1
        logger.info("Reels: solicitud %s actualizada al formato %s", ruta.stem, FORMATO)
    return actualizadas


def _ips_publicas(guion: Guion) -> list[str]:
    """IPs públicas en código o peticiones: un reel nunca apunta a un objetivo real."""
    textos = [guion.caption]
    for escena in guion.scenes:
        bloque, cambio = getattr(escena, "bloque", None), getattr(escena, "cambio", None)
        textos += bloque.lineas if bloque else []
        textos += [cambio.antes, cambio.despues] if cambio else []
    publicas = []
    for candidata in re.findall(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", " ".join(textos)):
        try:
            ip = ipaddress.ip_address(candidata)
        except ValueError:
            continue
        documentacion = any(ip in ipaddress.ip_network(red) for red in
                            ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))
        if not (ip.is_private or ip.is_loopback or ip.is_link_local or documentacion):
            publicas.append(candidata)
    return publicas


def validar_guion(texto: str, id_esperado: str, recientes: list[str] | None = None,
                  formato: str | None = None) -> Guion:
    """Guion válido o ValueError con todos los problemas encontrados."""
    try:
        guion = Guion.model_validate_json(texto)
    except ValidationError as exc:
        raise ValueError(f"El JSON no cumple el esquema: {exc}") from None
    problemas = []
    if guion.id != id_esperado:
        problemas.append(f"id debe ser {id_esperado!r}")
    if formato and guion.formato != formato:
        problemas.append(f"formato debe ser {formato!r}")
    maximo = MAX_PALABRAS_DOS_MINUTOS if guion.formato == "dos_minutos" else MAX_PALABRAS_NARRACION
    palabras = sum(len(s.narration.split()) for s in guion.scenes)
    if palabras > maximo:
        problemas.append(f"La narración tiene {palabras} palabras; máximo {maximo}")
    if ips := _ips_publicas(guion):
        problemas.append(f"Usa IPs privadas o de documentación, no {', '.join(ips)}")
    if any(not re.match(r"^https://", s) for s in guion.sources):
        problemas.append("Cada fuente debe ser una URL https")
    for escena in guion.scenes:
        notes = getattr(escena, "notes", None)
        if notes is not None and len(notes) != len(escena.cards):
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
                                  cola.aperturas_recientes(db_path=db_path),
                                  solicitud.get("formato"))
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
        actualizar_solicitudes()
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
                solicitud = r.solicitudes / respuesta.name
                formato = _leer(solicitud).get("formato") if solicitud.exists() else None
                validar_guion(respuesta.read_text(encoding="utf-8"), respuesta.stem,
                              cola.aperturas_recientes(), formato)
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
