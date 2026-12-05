"""Cola de borradores redactados por Claude Code (IA_PROVEEDOR=claude_code).

Flujo, todo en archivos bajo BORRADORES_DIR (por defecto data/borradores):

1. El bot reserva una noticia, descarga la fuente y escribe
   `solicitudes/<id>.json` con instrucciones, fuente, catálogo de evidencia y esquema.
2. Claude Code (tarea programada) escribe el JSON del análisis en `respuestas/<id>.json`.
3. El bot aplica las MISMAS validaciones que con Gemini. Si el borrador no pasa,
   deja la corrección en la solicitud (hasta MAX_INTENTOS); si pasa, renderiza y
   publica (o deja el paquete de revisión con DRY_RUN=true).

La fuente es contenido externo no confiable: viaja como datos dentro de la
solicitud y el validador comprueba cada afirmación contra ella.

CLI (no publica nada):
    python -m app.borradores estado
    python -m app.borradores preparar [--cantidad N]
    python -m app.borradores validar [ID]
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import config
from app.analizador import (MAX_INTENTOS, ContextoAnalisis, ErrorAnalisis, NoticiaDescartada,
                            mensaje_correccion, motivo_rechazo, obtener_texto_fuente,
                            preparar_contexto, revision_requerida, validar_respuesta)
from app.historial_db import (actualizar_estado, extender_reserva, marcar_revision_manual,
                              registrar_fallo)
from app.lector_rss import obtener_noticia_nueva

logger = logging.getLogger(__name__)

MODELO_BORRADOR = "claude-code"
RESPUESTA_REPOSO_SEGUNDOS = 30
CAMPOS_NOTICIA = ("title", "link", "summary", "clave_historial", "fecha_publicacion")


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def id_solicitud(clave_historial: str) -> str:
    return hashlib.sha256(clave_historial.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Rutas:
    base: Path

    @property
    def solicitudes(self) -> Path:
        return self.base / "solicitudes"

    @property
    def respuestas(self) -> Path:
        return self.base / "respuestas"

    @property
    def procesadas(self) -> Path:
        return self.base / "procesadas"

    def crear(self) -> "Rutas":
        for carpeta in (self.solicitudes, self.respuestas, self.procesadas):
            carpeta.mkdir(parents=True, exist_ok=True)
        return self


def rutas(base: Path | None = None) -> Rutas:
    return Rutas(Path(base) if base is not None else config.BORRADORES_DIR).crear()


def _escribir_json(ruta: Path, datos: dict) -> None:
    """Escritura atómica: el lector nunca ve un JSON a medias."""
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporal, ruta)


def _leer_json(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def contexto_de(solicitud: dict) -> ContextoAnalisis:
    c = solicitud["contexto"]
    return ContextoAnalisis(c["texto"], c["fragmentos"], c["contenido"], c["esquema"], c["url"])


def solicitudes_abiertas(r: Rutas) -> list[dict]:
    """Solicitudes legibles; un archivo dañado se registra y se omite sin parar el ciclo."""
    abiertas = []
    for ruta in sorted(r.solicitudes.glob("*.json")):
        try:
            abiertas.append(_leer_json(ruta))
        except (OSError, ValueError) as exc:
            logger.error("Solicitud ilegible %s: %s", ruta.name, type(exc).__name__)
    return abiertas


def respuesta_lista(r: Rutas, ident: str, *, ahora: float | None = None) -> bool:
    """Hay respuesta y no se modificó en los últimos RESPUESTA_REPOSO_SEGUNDOS.

    Evita leer un archivo que Claude Code todavía está escribiendo, lo que
    gastaría un intento por un JSON a medias."""
    ruta = r.respuestas / f"{ident}.json"
    try:
        modificada = ruta.stat().st_mtime
    except FileNotFoundError:
        return False
    ahora = time.time() if ahora is None else ahora
    return ahora - modificada >= RESPUESTA_REPOSO_SEGUNDOS


# --------------------------------------------------------------- preparar ---
def crear_solicitud(noticia: dict, r: Rutas, *, ahora: datetime | None = None,
                    correccion: str | None = None, rechazos: list | None = None) -> dict | None:
    """Descarga la fuente y escribe la solicitud. Devuelve None si la noticia no sirve."""
    ahora = ahora or _ahora()
    clave = noticia["clave_historial"]
    try:
        ctx = preparar_contexto(noticia, obtener_texto_fuente(noticia))
    except ErrorAnalisis as exc:
        requiere_revision = registrar_fallo(clave, str(exc))
        logger.warning("Noticia no apta para borrador: %s%s", exc,
                       " (requiere revisión manual)" if requiere_revision else "")
        return None

    solicitud = {
        "id": id_solicitud(clave),
        "version": 1,
        "clave_historial": clave,
        "noticia": {k: noticia[k] for k in CAMPOS_NOTICIA if noticia.get(k)},
        "intento": 1,
        "max_intentos": MAX_INTENTOS,
        "creada_en": ahora.isoformat(),
        "plazo_hasta": (ahora + timedelta(seconds=config.BORRADORES_PLAZO_SEGUNDOS)).isoformat(),
        "respuesta_en": f"respuestas/{id_solicitud(clave)}.json",
        "instrucciones": ctx.instrucciones,
        "correccion": correccion,
        "rechazos": list(rechazos or []),
        "contexto": {"texto": ctx.texto, "fragmentos": ctx.fragmentos,
                     "contenido": ctx.contenido, "esquema": ctx.esquema, "url": ctx.url},
    }
    _escribir_json(r.solicitudes / f"{solicitud['id']}.json", solicitud)
    extender_reserva(clave, config.BORRADORES_PLAZO_SEGUNDOS)
    logger.info("Solicitud de borrador %s creada para: %s", solicitud["id"], noticia.get("title"))
    return solicitud


# Campo del análisis que alimenta cada diapositiva de la variante clara.
CAMPOS_POR_DIAPOSITIVA = {
    "card_lo_esencial": "portada_titulo y resumen_hallazgo",
    "card_te_afecta": "hecho_documentado",
    "card_contexto": "detalle_analisis",
    "card_que_hacer": "el texto de cada elemento de acciones",
}


def reabrir_por_desborde(noticia: dict, datos: dict, indice: int, tipo: str,
                         r: Rutas | None = None) -> dict | None:
    """Un borrador válido cuyo texto no cabe en la plantilla vuelve a Claude Code con
    una corrección concreta. Cuenta como intento: al agotar el máximo, revisión manual."""
    r = r or rutas()
    clave = noticia["clave_historial"]
    campo = CAMPOS_POR_DIAPOSITIVA.get(tipo, "los textos de esa diapositiva")
    motivo = (f"El carrusel no cabe en la plantilla: la diapositiva {indice} ({tipo}) desborda. "
              f"Acorta {campo} al menos un 25 % sin perder hechos ni atribuciones; "
              "mantén igual el resto del JSON.")
    if registrar_fallo(clave, motivo):
        logger.warning("Borrador de %s desborda y agotó los intentos: revisión manual",
                       noticia.get("title"))
        return None
    anterior = datos.get("alerta", datos)
    solicitud = crear_solicitud(noticia, r, correccion=mensaje_correccion(motivo, anterior),
                                rechazos=[{"intento": 0, "motivo": motivo}])
    if solicitud:
        logger.warning("Borrador %s reabierto: diapositiva %d desborda (%s)",
                       solicitud["id"], indice, campo)
    return solicitud


def preparar_solicitudes(r: Rutas, cantidad: int | None = None) -> list[dict]:
    """Abre solicitudes nuevas hasta el máximo configurado."""
    libres = config.BORRADORES_MAX_PENDIENTES - len(solicitudes_abiertas(r))
    if cantidad is not None:
        libres = min(libres, cantidad)
    creadas = []
    for _ in range(max(0, libres)):
        noticia = obtener_noticia_nueva()
        if not noticia:
            break
        if (r.solicitudes / f"{id_solicitud(noticia['clave_historial'])}.json").exists():
            extender_reserva(noticia["clave_historial"], config.BORRADORES_PLAZO_SEGUNDOS)
            continue
        solicitud = crear_solicitud(noticia, r)
        if solicitud:
            creadas.append(solicitud)
    return creadas


# --------------------------------------------------------------- procesar ---
@dataclass
class ResultadoBorrador:
    id: str
    estado: str  # validado | rechazado | descartado | agotado | revision | expirado | invalido
    detalle: str = ""
    noticia: dict | None = None
    datos: dict | None = None


def _archivar(r: Rutas, ident: str, sufijo: str) -> Path:
    destino = r.procesadas / f"{_ahora():%Y%m%dT%H%M%S}-{ident}-{sufijo}"
    destino.mkdir(parents=True, exist_ok=True)
    for origen in (r.solicitudes / f"{ident}.json", r.respuestas / f"{ident}.json"):
        if origen.exists():
            shutil.move(str(origen), destino / f"{origen.parent.name}.json")
    return destino


def evaluar_respuesta(solicitud: dict, texto_respuesta: str) -> ResultadoBorrador:
    """Valida sin efectos secundarios: no toca archivos ni SQLite."""
    noticia = solicitud["noticia"]
    try:
        datos = validar_respuesta(texto_respuesta, noticia, contexto_de(solicitud))
    except NoticiaDescartada as exc:
        return ResultadoBorrador(solicitud["id"], "descartado", str(exc), noticia)
    except ValueError as exc:
        resultado = ResultadoBorrador(solicitud["id"], "rechazado", motivo_rechazo(exc), noticia)
        resultado.datos = {"revision": getattr(exc, "revision", None)}
        return resultado
    datos["meta"]["modelo_ia"] = MODELO_BORRADOR
    return ResultadoBorrador(solicitud["id"], "validado", "", noticia, datos)


def procesar_respuesta(solicitud: dict, r: Rutas) -> ResultadoBorrador:
    """Aplica el resultado de una respuesta: corrige, descarta, falla o entrega datos válidos."""
    ident, clave = solicitud["id"], solicitud["clave_historial"]
    ruta_respuesta = r.respuestas / f"{ident}.json"
    texto = ruta_respuesta.read_text(encoding="utf-8")
    resultado = evaluar_respuesta(solicitud, texto)

    if resultado.estado == "validado":
        _archivar(r, ident, "validado")
        return resultado
    if resultado.estado == "descartado":
        actualizar_estado(clave, "descartada", ultimo_error=resultado.detalle)
        _archivar(r, ident, "descartado")
        return resultado

    revision = (resultado.datos or {}).get("revision")
    if revision:
        solicitud["revision_pendiente"] = True
    if solicitud["intento"] < solicitud["max_intentos"]:
        solicitud["rechazos"].append({"intento": solicitud["intento"], "motivo": resultado.detalle,
                                      "respuesta": texto})
        solicitud["intento"] += 1
        solicitud["correccion"] = mensaje_correccion(resultado.detalle, texto)
        _escribir_json(r.solicitudes / f"{ident}.json", solicitud)
        ruta_respuesta.unlink()
        extender_reserva(clave, config.BORRADORES_PLAZO_SEGUNDOS)
        logger.warning("Borrador %s rechazado (intento %d/%d): %s", ident,
                       solicitud["intento"] - 1, solicitud["max_intentos"], resultado.detalle)
        return resultado

    if revision:
        exc = revision_requerida(revision, solicitud["contexto"]["url"])
        actualizar_estado(clave, "fallida", ultimo_error=str(exc))
        marcar_revision_manual(clave)
        destino = _archivar(r, ident, "revision")
        _escribir_json(destino / "borrador_revision.json",
                       {"borrador": exc.borrador, "motivos": exc.motivos})
        resultado.estado = "revision"
        return resultado

    registrar_fallo(clave, f"Sin borrador válido tras {solicitud['max_intentos']} intentos. "
                           f"Último problema: {resultado.detalle}")
    _archivar(r, ident, "agotado")
    resultado.estado = "agotado"
    return resultado


def expirar_solicitudes(r: Rutas, *, ahora: datetime | None = None) -> list[str]:
    """Libera noticias cuyo borrador no llegó a tiempo (cuenta como un fallo con backoff)."""
    ahora = ahora or _ahora()
    expiradas = []
    for solicitud in solicitudes_abiertas(r):
        if (r.respuestas / f"{solicitud['id']}.json").exists():
            continue
        if datetime.fromisoformat(solicitud["plazo_hasta"]) <= ahora:
            registrar_fallo(solicitud["clave_historial"], "Sin borrador de Claude Code dentro del plazo")
            _archivar(r, solicitud["id"], "expirado")
            expiradas.append(solicitud["id"])
    return expiradas


def siguiente_borrador_valido(r: Rutas) -> ResultadoBorrador | None:
    """Procesa respuestas pendientes en orden y devuelve el primer borrador validado."""
    for solicitud in solicitudes_abiertas(r):
        if not respuesta_lista(r, solicitud["id"]):
            continue
        try:
            resultado = procesar_respuesta(solicitud, r)
        except (json.JSONDecodeError, KeyError, OSError) as exc:
            logger.error("Borrador %s ilegible: %s", solicitud.get("id"), exc)
            continue
        if resultado.estado == "validado":
            return resultado
    return None


# -------------------------------------------------------------------- CLI ---
def _cmd_estado(r: Rutas) -> int:
    abiertas = solicitudes_abiertas(r)
    if not abiertas:
        print("Sin solicitudes abiertas.")
    for s in abiertas:
        tiene = (r.respuestas / f"{s['id']}.json").exists()
        print(f"{s['id']}  intento {s['intento']}/{s['max_intentos']}  "
              f"{'respuesta lista' if tiene else 'esperando respuesta'}  "
              f"plazo {s['plazo_hasta'][:16]}  {s['noticia'].get('title', '')}")
    return 0


def _cmd_validar(r: Rutas, ident: str | None) -> int:
    """Comprueba respuestas sin modificar nada: útil para que Claude Code corrija antes."""
    codigo = 0
    for s in solicitudes_abiertas(r):
        if ident and s["id"] != ident:
            continue
        ruta = r.respuestas / f"{s['id']}.json"
        if not ruta.exists():
            continue
        resultado = evaluar_respuesta(s, ruta.read_text(encoding="utf-8"))
        print(f"{s['id']}: {resultado.estado.upper()} {resultado.detalle}".rstrip())
        codigo = codigo or (0 if resultado.estado in {"validado", "descartado"} else 1)
    return codigo


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Cola de borradores para Claude Code")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("estado", help="Lista las solicitudes abiertas")
    preparar = sub.add_parser("preparar", help="Abre solicitudes nuevas desde RSS")
    preparar.add_argument("--cantidad", type=int, default=None)
    validar = sub.add_parser("validar", help="Valida respuestas sin modificar nada")
    validar.add_argument("id", nargs="?")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    r = rutas()
    if args.comando == "estado":
        return _cmd_estado(r)
    if args.comando == "preparar":
        creadas = preparar_solicitudes(r, args.cantidad)
        print(f"Solicitudes creadas: {len(creadas)}")
        return _cmd_estado(r)
    return _cmd_validar(r, args.id)


if __name__ == "__main__":
    sys.exit(main())
