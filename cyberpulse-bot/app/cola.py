"""Cola de publicación: revisión humana, franjas horarias y tope diario.

Cada alerta renderizada se guarda como paquete en `media/revision-alertas/<ts>/`
y entra en la tabla `cola_publicacion`. Desde ahí:

    pendiente_revision --aprobar--> aprobada --franja--> publicando --> publicada
            |                          |                     +-------> fallida | ambigua
            +--rechazar--> rechazada <-+

Se publica exactamente el paquete revisado (mismas imágenes y caption), sin volver
a llamar a la IA. Con DRY_RUN=true nada sale a Meta: las aprobadas esperan.

CLI (no publica salvo `publicar-ahora` con DRY_RUN=false):
    python -m app.cola listar [--todas]
    python -m app.cola ver ID
    python -m app.cola aprobar ID
    python -m app.cola rechazar ID --motivo "..."
    python -m app.cola reprogramar ID [--para "AAAA-MM-DD HH:MM"]
    python -m app.cola publicar-ahora ID
    python -m app.cola confirmar ID --post POST_ID
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from app import config
from app.historial_db import _conectar, _timestamp_sql, actualizar_estado

logger = logging.getLogger(__name__)

ESTADOS = ("pendiente_revision", "aprobada", "publicando", "publicada",
           "rechazada", "fallida", "ambigua")
ABIERTOS = ("pendiente_revision", "aprobada", "publicando", "fallida", "ambigua")

# Siglas frecuentes que no identifican un tema concreto.
_SIGLAS_GENERICAS = {
    "cve", "cvss", "cisa", "kev", "fbi", "nsa", "nist", "usa", "rce", "xss", "sql",
    "api", "vpn", "mfa", "poc", "ceo", "cto", "ciso", "apt", "ddos", "iot", "ics",
    "ot", "ai", "ia", "uk", "eu", "us", "pdf", "url", "http", "https", "dns",
}


# ----------------------------------------------------------------- esquema ---
def inicializar(db_path=None) -> None:
    """Migración aditiva: crea la tabla si no existe. No toca `publicaciones`."""
    estados = ", ".join(f"'{e}'" for e in ESTADOS)
    with _conectar(db_path) as conexion:
        conexion.execute(
            f"""
            CREATE TABLE IF NOT EXISTS cola_publicacion (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clave_historial TEXT NOT NULL UNIQUE,
                titulo TEXT NOT NULL,
                paquete TEXT NOT NULL,
                severidad TEXT,
                temas TEXT NOT NULL DEFAULT '[]',
                aviso TEXT,
                estado TEXT NOT NULL CHECK (estado IN ({estados})),
                programada_para TIMESTAMP,
                publicada_en TIMESTAMP,
                meta_post_id TEXT,
                motivo TEXT,
                creado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conexion.execute(
            "CREATE INDEX IF NOT EXISTS idx_cola_estado ON cola_publicacion (estado, programada_para)"
        )
        columnas = {f[1] for f in conexion.execute("PRAGMA table_info(cola_publicacion)")}
        if "tipo" not in columnas:
            # Migración aditiva: lo existente son carruseles.
            conexion.execute("ALTER TABLE cola_publicacion ADD COLUMN tipo TEXT NOT NULL "
                             "DEFAULT 'carrusel'")


def _leer_sql(valor: str | None) -> datetime | None:
    if not valor:
        return None
    return datetime.strptime(valor, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def _filas(sql: str, parametros=(), db_path=None) -> list[dict]:
    inicializar(db_path)
    with _conectar(db_path) as conexion:
        conexion.row_factory = sqlite3.Row
        return [dict(f) for f in conexion.execute(sql, parametros).fetchall()]


def obtener(ident: int, db_path=None) -> dict | None:
    filas = _filas("SELECT * FROM cola_publicacion WHERE id = ?", (ident,), db_path)
    return filas[0] if filas else None


def listar(*, todas: bool = False, db_path=None) -> list[dict]:
    if todas:
        return _filas("SELECT * FROM cola_publicacion ORDER BY id DESC", db_path=db_path)
    marcas = ", ".join("?" for _ in ABIERTOS)
    return _filas(
        f"SELECT * FROM cola_publicacion WHERE estado IN ({marcas}) "
        "ORDER BY COALESCE(programada_para, creado_en), id",
        ABIERTOS, db_path,
    )


def _cambiar(ident: int, desde: tuple[str, ...], db_path=None, **campos) -> bool:
    """UPDATE atómico condicionado al estado actual; devuelve si cambió la fila."""
    inicializar(db_path)
    asignaciones = ", ".join(f"{c} = ?" for c in campos)
    marcas = ", ".join("?" for _ in desde)
    with _conectar(db_path) as conexion:
        cursor = conexion.execute(
            f"UPDATE cola_publicacion SET {asignaciones}, actualizado_en = CURRENT_TIMESTAMP "
            f"WHERE id = ? AND estado IN ({marcas})",
            (*campos.values(), ident, *desde),
        )
    return cursor.rowcount == 1


# ------------------------------------------------------------------- temas ---
def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())


def temas_de(datos: dict, titulo: str = "") -> list[str]:
    """Claves deterministas del tema: CVE, organización, nombre de la vulnerabilidad
    y nombres propios inequívocos del titular (CamelCase o siglas)."""
    alerta = datos.get("alerta") or {}
    meta = datos.get("meta") or {}
    temas = set()
    for cve in (meta.get("cves") or alerta.get("cves") or []):
        temas.add(f"cve:{str(cve).upper()}")
    for campo, prefijo in (("organizacion", "org"), ("nombre_vulnerabilidad", "vuln")):
        valor = _normalizar(alerta.get(campo, ""))
        if len(valor) >= 3:
            temas.add(f"{prefijo}:{valor}")
    for palabra in re.findall(r"\b[A-Za-z0-9]*[a-z][A-Z][A-Za-z0-9]*\b|\b[A-Z]{3,}\b", titulo or ""):
        valor = _normalizar(palabra)
        if valor and valor not in _SIGLAS_GENERICAS:
            temas.add(f"ent:{valor}")
    return sorted(temas)


def repetidos(temas: list[str], clave: str, *, ahora: datetime, db_path=None) -> list[dict]:
    """Elementos de la cola de los últimos días que comparten algún tema."""
    if not temas:
        return []
    desde = _timestamp_sql(ahora - timedelta(days=config.VENTANA_TEMA_REPETIDO_DIAS))
    candidatos = _filas(
        "SELECT * FROM cola_publicacion WHERE clave_historial != ? AND estado != 'rechazada' "
        "AND (creado_en >= ? OR publicada_en >= ?)",
        (clave, desde, desde), db_path,
    )
    propios = set(temas)
    return [c for c in candidatos if propios & set(json.loads(c["temas"]))]


# ----------------------------------------------------------------- franjas ---
def _ocupadas(db_path=None, excluir: int | None = None, tipo: str = "carrusel") -> list[datetime]:
    filas = _filas(
        "SELECT id, estado, programada_para, publicada_en FROM cola_publicacion "
        "WHERE estado IN ('aprobada', 'publicando', 'publicada') AND tipo = ?",
        (tipo,), db_path=db_path,
    )
    instantes = []
    for f in filas:
        if f["id"] == excluir:
            continue
        valor = f["publicada_en"] if f["estado"] == "publicada" else f["programada_para"]
        if (instante := _leer_sql(valor)) is not None:
            instantes.append(instante)
    return instantes


def siguiente_franja(ahora: datetime, ocupadas: list[datetime], *,
                     franjas=None, zona=None, tope=None) -> datetime:
    """Primera franja futura libre cuyo día local no haya alcanzado el tope."""
    franjas = franjas or config.FRANJAS_PUBLICACION
    zona = zona or config.ZONA_HORARIA_PUBLICACION
    tope = tope or config.TOPE_DIARIO_PUBLICACIONES
    local = ahora.astimezone(zona)
    ocupadas_local = [o.astimezone(zona) for o in ocupadas]
    for dias in range(0, 366):
        dia = (local + timedelta(days=dias)).date()
        del_dia = [o for o in ocupadas_local if o.date() == dia]
        if len(del_dia) >= tope:
            continue
        for hora, minuto in franjas:
            candidata = datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=zona)
            if candidata <= local:
                continue
            if any(abs(o - candidata) < timedelta(minutes=1) for o in del_dia):
                continue
            return candidata.astimezone(timezone.utc)
    raise RuntimeError("No hay franjas libres en el próximo año; revisa FRANJAS_PUBLICACION")


def siguiente_franja_reel(ahora: datetime, ocupadas: list[datetime], *,
                          franjas=None, zona=None) -> datetime:
    """Primera franja semanal de reels futura y libre (un reel por franja)."""
    franjas = franjas or config.FRANJAS_REELS
    zona = zona or config.ZONA_HORARIA_PUBLICACION
    local = ahora.astimezone(zona)
    for dias in range(0, 366):
        dia = (local + timedelta(days=dias)).date()
        for dia_semana, hora, minuto in franjas:
            if dia.weekday() != dia_semana:
                continue
            candidata = datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=zona)
            if candidata <= local or any(abs(o - candidata) < timedelta(hours=1) for o in ocupadas):
                continue
            return candidata.astimezone(timezone.utc)
    raise RuntimeError("No hay franjas de reels libres en el próximo año; revisa FRANJAS_REELS")


def _programar(ident: int, ahora: datetime, desde: tuple[str, ...], db_path=None,
               cuando: datetime | None = None) -> datetime | None:
    tipo = _filas("SELECT tipo FROM cola_publicacion WHERE id = ?", (ident,), db_path)
    if cuando:
        instante = cuando
    elif tipo and tipo[0]["tipo"] == "reel":
        instante = siguiente_franja_reel(ahora, _ocupadas(db_path, excluir=ident, tipo="reel"))
    else:
        instante = siguiente_franja(ahora, _ocupadas(db_path, excluir=ident))
    ok = _cambiar(ident, desde, db_path, estado="aprobada",
                  programada_para=_timestamp_sql(instante), motivo=None)
    return instante if ok else None


# --------------------------------------------------------------- operaciones ---
def ruta_paquete(item: dict) -> Path:
    return config.MEDIA_DIR / item["paquete"]


def encolar(clave: str, titulo: str, datos: dict, paquete: Path, *,
            ahora: datetime | None = None, db_path=None) -> dict:
    """Registra un paquete renderizado. En modo auto lo programa salvo tema repetido."""
    ahora = ahora or datetime.now(timezone.utc)
    inicializar(db_path)
    temas = temas_de(datos, titulo)
    previos = repetidos(temas, clave, ahora=ahora, db_path=db_path)
    aviso = None
    if previos:
        aviso = "Tema repetido en los últimos %d días: %s" % (
            config.VENTANA_TEMA_REPETIDO_DIAS,
            "; ".join(f"#{p['id']} {p['titulo']}" for p in previos[:3]),
        )
    if (datos.get("meta") or {}).get("enfoque") == "informativo":
        # Los avisos informativos no traen medidas de la fuente: siempre los revisa una persona.
        aviso = "; ".join(filter(None, [aviso, "Aviso informativo: revisión obligatoria"]))
    try:
        relativa = Path(paquete).resolve().relative_to(config.MEDIA_DIR.resolve())
    except ValueError:
        relativa = Path(paquete)
    severidad = (datos.get("meta") or {}).get("severidad")
    with _conectar(db_path) as conexion:
        conexion.execute(
            """
            INSERT INTO cola_publicacion (clave_historial, titulo, paquete, severidad, temas, aviso, estado)
            VALUES (?, ?, ?, ?, ?, ?, 'pendiente_revision')
            ON CONFLICT(clave_historial) DO UPDATE SET
                titulo = excluded.titulo, paquete = excluded.paquete,
                severidad = excluded.severidad, temas = excluded.temas, aviso = excluded.aviso,
                estado = 'pendiente_revision', programada_para = NULL, motivo = NULL,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE cola_publicacion.estado IN ('rechazada', 'fallida')
            """,
            (clave, titulo, relativa.as_posix(), severidad, json.dumps(temas), aviso),
        )
    item = _filas("SELECT * FROM cola_publicacion WHERE clave_historial = ?", (clave,), db_path)[0]
    if config.MODO_PUBLICACION == "auto" and not aviso and item["estado"] == "pendiente_revision":
        _programar(item["id"], ahora, ("pendiente_revision",), db_path)
        item = obtener(item["id"], db_path)
    if aviso:
        logger.warning("Cola #%s: %s", item["id"], aviso)
    return item


def encolar_reel(clave: str, titulo: str, paquete: Path, *, db_path=None) -> dict:
    """Registra un reel renderizado. Siempre espera revisión, también en modo auto."""
    inicializar(db_path)
    try:
        relativa = Path(paquete).resolve().relative_to(config.MEDIA_DIR.resolve())
    except ValueError:
        relativa = Path(paquete)
    with _conectar(db_path) as conexion:
        conexion.execute(
            """
            INSERT INTO cola_publicacion (clave_historial, titulo, paquete, temas, aviso, estado, tipo)
            VALUES (?, ?, ?, '[]', 'Reel: revisión obligatoria', 'pendiente_revision', 'reel')
            ON CONFLICT(clave_historial) DO UPDATE SET
                titulo = excluded.titulo, paquete = excluded.paquete,
                estado = 'pendiente_revision', programada_para = NULL, motivo = NULL,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE cola_publicacion.estado IN ('rechazada', 'fallida')
            """,
            (clave, titulo, relativa.as_posix()),
        )
    return _filas("SELECT * FROM cola_publicacion WHERE clave_historial = ?", (clave,), db_path)[0]


def reels_abiertos(db_path=None) -> int:
    """Reels que aún no salieron: pendientes de revisión, aprobados o publicándose."""
    return len(_filas("SELECT id FROM cola_publicacion WHERE tipo = 'reel' AND estado IN "
                      "('pendiente_revision', 'aprobada', 'publicando')", db_path=db_path))


def aprobar(ident: int, *, ahora: datetime | None = None, db_path=None) -> datetime | None:
    return _programar(ident, ahora or datetime.now(timezone.utc), ("pendiente_revision",), db_path)


def reprogramar(ident: int, *, cuando: datetime | None = None,
                ahora: datetime | None = None, db_path=None) -> datetime | None:
    # "ambigua" solo debe reprogramarse tras comprobar en Instagram que el post no salió.
    return _programar(ident, ahora or datetime.now(timezone.utc),
                      ("aprobada", "fallida", "ambigua"), db_path, cuando=cuando)


def confirmar(ident: int, meta_post_id: str, *, ahora: datetime | None = None,
              db_path=None) -> bool:
    """Cierra una publicación ambigua tras encontrar el post en Instagram."""
    item = obtener(ident, db_path)
    ahora = ahora or datetime.now(timezone.utc)
    if not item or not _cambiar(ident, ("ambigua", "publicando"), db_path, estado="publicada",
                                publicada_en=_timestamp_sql(ahora), meta_post_id=meta_post_id,
                                motivo=None):
        return False
    actualizar_estado(item["clave_historial"], "publicada_meta", db_path, meta_post_id=meta_post_id)
    return True


def rechazar(ident: int, motivo: str, db_path=None) -> bool:
    item = obtener(ident, db_path)
    if not item or not _cambiar(ident, ("pendiente_revision", "aprobada", "fallida"), db_path,
                                estado="rechazada", motivo=motivo, programada_para=None):
        return False
    # La noticia queda cerrada: el selector no la vuelve a generar.
    actualizar_estado(item["clave_historial"], "descartada", db_path,
                      ultimo_error=f"Rechazada en revisión: {motivo}")
    return True


def aperturas_recientes(n: int = 10, db_path=None) -> list[str]:
    """Primera frase del caption de los últimos `n` paquetes no rechazados."""
    from app.alertas_v3 import primera_frase

    filas = _filas("SELECT paquete FROM cola_publicacion WHERE estado != 'rechazada' "
                   "ORDER BY id DESC LIMIT ?", (n,), db_path)
    frases = []
    for f in filas:
        try:
            texto = (config.MEDIA_DIR / f["paquete"] / "caption.txt").read_text(encoding="utf-8")
        except OSError:
            continue
        if frase := primera_frase(texto):
            frases.append(frase)
    return frases


def contar_pendientes_revision(db_path=None) -> int:
    return len(_filas("SELECT id FROM cola_publicacion WHERE estado = 'pendiente_revision'",
                      db_path=db_path))


def cargar_paquete(item: dict) -> tuple[list[Path], str, dict]:
    """Imágenes, caption y análisis exactamente como se revisaron."""
    carpeta = ruta_paquete(item)
    manifiesto = json.loads((carpeta / "manifest.json").read_text(encoding="utf-8"))
    nombres = [manifiesto["video"]] if manifiesto.get("video") else manifiesto["imagenes"]
    rutas = [carpeta / nombre for nombre in nombres]
    faltan = [r.name for r in rutas if not r.is_file()]
    if faltan:
        raise FileNotFoundError(f"Faltan imágenes del paquete: {', '.join(faltan)}")
    caption = (carpeta / "caption.txt").read_text(encoding="utf-8")
    datos = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
    return rutas, caption, datos


# Firma: publicar(item, rutas, caption, datos) -> (resultado: str, meta_post_id | None)
# resultado ∈ {"publicada", "fallida", "ambigua"}.
Publicador = Callable[[dict, list, str, dict], tuple]


def _publicadas_hoy(ahora: datetime, db_path=None) -> int:
    zona = config.ZONA_HORARIA_PUBLICACION
    hoy = ahora.astimezone(zona).date()
    # Los reels tienen sus propias franjas semanales y no consumen el tope diario.
    filas = _filas("SELECT publicada_en FROM cola_publicacion WHERE estado = 'publicada' "
                   "AND tipo = 'carrusel'", db_path=db_path)
    return sum(1 for f in filas
               if (p := _leer_sql(f["publicada_en"])) and p.astimezone(zona).date() == hoy)


def publicar_item(item: dict, publicar: Publicador, *, ahora: datetime, db_path=None) -> str:
    """Publica un elemento aprobado. Marca `publicando` antes de tocar Meta: si el
    proceso muere a mitad, el elemento no se vuelve a publicar solo."""
    if not _cambiar(item["id"], ("aprobada",), db_path, estado="publicando"):
        return "omitida"
    try:
        rutas, caption, datos = cargar_paquete(item)
    except (OSError, ValueError, KeyError) as exc:
        _cambiar(item["id"], ("publicando",), db_path, estado="fallida",
                 motivo=f"Paquete ilegible: {type(exc).__name__}: {exc}")
        logger.error("Cola #%s: paquete ilegible (%s)", item["id"], exc)
        return "fallida"
    try:
        resultado, post_id = publicar(item, rutas, caption, datos)
    except Exception as exc:
        # No sabemos si Meta llegó a publicar: se exige comprobarlo a mano.
        _cambiar(item["id"], ("publicando",), db_path, estado="ambigua",
                 motivo=f"Error inesperado al publicar: {type(exc).__name__}")
        logger.exception("Cola #%s: error inesperado al publicar; queda como ambigua", item["id"])
        return "ambigua"
    if resultado == "publicada":
        _cambiar(item["id"], ("publicando",), db_path, estado="publicada",
                 publicada_en=_timestamp_sql(ahora), meta_post_id=post_id, motivo=None)
        logger.info("Cola #%s publicada en Meta (post %s)", item["id"], post_id)
    elif resultado == "ambigua":
        _cambiar(item["id"], ("publicando",), db_path, estado="ambigua",
                 motivo="Meta no confirmó media_publish; revisa Instagram y reconcilia")
        logger.critical("Cola #%s: resultado ambiguo; verifica Instagram antes de reintentar",
                        item["id"])
    else:
        _cambiar(item["id"], ("publicando",), db_path, estado="fallida",
                 motivo="Meta rechazó la publicación; consulta el log")
        logger.error("Cola #%s: la publicación falló; usa `reprogramar` para reintentar",
                     item["id"])
    return resultado


def publicar_pendientes(publicar: Publicador, *, dry_run: bool | None = None,
                        ahora: datetime | None = None, db_path=None) -> str | None:
    """Publica como máximo un elemento cuya franja haya llegado. Devuelve el resultado o None."""
    dry_run = config.DRY_RUN if dry_run is None else dry_run
    ahora = ahora or datetime.now(timezone.utc)
    limite = timedelta(minutes=config.RETRASO_MAXIMO_FRANJA_MINUTOS)
    vencidas = _filas(
        "SELECT * FROM cola_publicacion WHERE estado = 'aprobada' AND programada_para <= ? "
        "ORDER BY programada_para, id",
        (_timestamp_sql(ahora),), db_path,
    )
    for item in vencidas:
        programada = _leer_sql(item["programada_para"])
        if ahora - programada > limite:
            nueva = reprogramar(item["id"], ahora=ahora, db_path=db_path)
            logger.warning("Cola #%s perdió su franja (%s UTC); reprogramada para %s UTC",
                           item["id"], item["programada_para"], nueva)
            continue
        if (item.get("tipo") != "reel"
                and _publicadas_hoy(ahora, db_path) >= config.TOPE_DIARIO_PUBLICACIONES):
            nueva = reprogramar(item["id"], ahora=ahora, db_path=db_path)
            logger.info("Cola #%s: tope diario alcanzado; pasa a %s UTC", item["id"], nueva)
            continue
        if dry_run:
            logger.info("DRY_RUN: la franja de la cola #%s llegó, pero no se publica (%s)",
                        item["id"], item["titulo"])
            return None
        return publicar_item(item, publicar, ahora=ahora, db_path=db_path)
    return None


def avisar_pendientes(db_path=None) -> int:
    n = contar_pendientes_revision(db_path)
    if n:
        logger.info("%d publicación(es) esperan revisión: python -m app.cola listar", n)
    return n


# --------------------------------------------------------------------- CLI ---
def _local(valor: str | None) -> str:
    instante = _leer_sql(valor)
    if not instante:
        return "-"
    return instante.astimezone(config.ZONA_HORARIA_PUBLICACION).strftime("%Y-%m-%d %H:%M")


def _imprimir(items: list[dict]) -> None:
    if not items:
        print("La cola está vacía.")
        return
    for it in items:
        etiqueta = "REEL" if it.get("tipo") == "reel" else (it["severidad"] or "-")
        print(f"#{it['id']:<4} {it['estado']:<18} {_local(it['programada_para']):<16} "
              f"{etiqueta:<8} {it['titulo'][:70]}")
        if it["aviso"]:
            # Sin emoji: las consolas de Windows con cp1252 no lo pueden imprimir.
            print(f"      AVISO: {it['aviso']}")
        if it["motivo"]:
            print(f"      · {it['motivo']}")


def _parse_local(texto: str) -> datetime:
    try:
        local = datetime.strptime(texto, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise SystemExit("Usa el formato \"AAAA-MM-DD HH:MM\" (hora local de publicación).") from exc
    return local.replace(tzinfo=config.ZONA_HORARIA_PUBLICACION).astimezone(timezone.utc)


def _publicador_bot() -> Publicador:
    from app.bot_cyberpulse import CyberPulseBot, publicador_para
    return publicador_para(CyberPulseBot())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cola", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="orden", required=True)
    p = sub.add_parser("listar", help="elementos abiertos (o todos con --todas)")
    p.add_argument("--todas", action="store_true")
    for nombre in ("ver", "aprobar", "publicar-ahora"):
        sub.add_parser(nombre).add_argument("id", type=int)
    p = sub.add_parser("rechazar")
    p.add_argument("id", type=int)
    p.add_argument("--motivo", required=True)
    p = sub.add_parser("reprogramar")
    p.add_argument("id", type=int)
    p.add_argument("--para", help="\"AAAA-MM-DD HH:MM\" en hora local; por defecto, la próxima franja libre")
    p = sub.add_parser("confirmar", help="marca como publicada una ambigua encontrada en Instagram")
    p.add_argument("id", type=int)
    p.add_argument("--post", required=True, help="id del post en Instagram")
    args = parser.parse_args(argv)

    if args.orden == "listar":
        _imprimir(listar(todas=args.todas))
        return 0

    item = obtener(args.id)
    if not item:
        print(f"No existe el elemento #{args.id}.")
        return 1

    if args.orden == "ver":
        _imprimir([item])
        carpeta = ruta_paquete(item)
        print(f"\nPaquete: {carpeta}")
        caption = carpeta / "caption.txt"
        if caption.is_file():
            print("\n" + caption.read_text(encoding="utf-8"))
        return 0

    if args.orden == "aprobar":
        instante = aprobar(args.id)
        if not instante:
            print(f"#{args.id} no está pendiente de revisión (estado: {item['estado']}).")
            return 1
        print(f"#{args.id} aprobada; se publicará el {_local(_timestamp_sql(instante))}.")
        if config.DRY_RUN:
            print("Aviso: DRY_RUN=true, así que no se publicará nada hasta desactivarlo.")
        return 0

    if args.orden == "rechazar":
        if not rechazar(args.id, args.motivo):
            print(f"#{args.id} no se puede rechazar en estado {item['estado']}.")
            return 1
        print(f"#{args.id} rechazada; la noticia queda descartada.")
        return 0

    if args.orden == "reprogramar":
        cuando = _parse_local(args.para) if args.para else None
        instante = reprogramar(args.id, cuando=cuando)
        if not instante:
            print(f"#{args.id} no se puede reprogramar en estado {item['estado']}.")
            return 1
        print(f"#{args.id} programada para el {_local(_timestamp_sql(instante))}.")
        return 0

    if args.orden == "confirmar":
        if not confirmar(args.id, args.post):
            print(f"#{args.id} no está ambigua (estado: {item['estado']}).")
            return 1
        print(f"#{args.id} registrada como publicada (post {args.post}).")
        return 0

    # publicar-ahora
    if config.DRY_RUN:
        print("DRY_RUN=true: no se publica nada. Cambia DRY_RUN=false en .env para publicar.")
        return 1
    if item["estado"] != "aprobada":
        print(f"#{args.id} debe estar aprobada para publicarse (estado: {item['estado']}).")
        return 1
    resultado = publicar_item(item, _publicador_bot(), ahora=datetime.now(timezone.utc))
    print(f"#{args.id}: {resultado}")
    return 0 if resultado == "publicada" else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
