"""Métricas de las publicaciones de la cola a las 24 y 72 horas, y un informe semanal.

Desactivado por defecto (`METRICAS_ACTIVAS=false`): la Graph API exige el permiso
`instagram_manage_insights`, que el token actual no tiene. Nunca registra el token.

Uso por línea de comandos:

    python -m app.metricas capturar          # captura las mediciones pendientes
    python -m app.metricas informe [--dias 7] # escribe data/informes/semana-AAAA-SS.md
"""

import argparse
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from app import config, meta_graph
from app.historial_db import _conectar, _timestamp_sql

logger = logging.getLogger(__name__)

HORAS_MEDICION = (24, 72)
METRICAS = ("reach", "likes", "comments", "saved", "shares", "total_interactions")
PERMISO = meta_graph.PERMISO_METRICAS


def inicializar(db_path=None) -> None:
    """Migración aditiva: crea la tabla si no existe."""
    with _conectar(db_path) as conexion:
        conexion.execute(
            """
            CREATE TABLE IF NOT EXISTS metricas_publicacion (
                meta_post_id TEXT NOT NULL,
                horas INTEGER NOT NULL,
                capturada_en TIMESTAMP NOT NULL,
                alcance INTEGER,
                me_gusta INTEGER,
                comentarios INTEGER,
                guardados INTEGER,
                compartidos INTEGER,
                interacciones INTEGER,
                PRIMARY KEY (meta_post_id, horas)
            )
            """
        )


def _filas(sql: str, parametros=(), db_path=None) -> list[dict]:
    from app import cola

    cola.inicializar(db_path)
    inicializar(db_path)
    with _conectar(db_path) as conexion:
        conexion.row_factory = sqlite3.Row
        return [dict(f) for f in conexion.execute(sql, parametros).fetchall()]


def pendientes(ahora: datetime, db_path=None) -> list[tuple[dict, int]]:
    """(publicación, horas) cuya medición ya toca y no se ha guardado."""
    resultado = []
    for horas in HORAS_MEDICION:
        limite = _timestamp_sql(ahora - timedelta(hours=horas))
        filas = _filas(
            "SELECT c.* FROM cola_publicacion c WHERE c.estado = 'publicada' "
            "AND c.meta_post_id IS NOT NULL AND c.publicada_en <= ? "
            "AND NOT EXISTS (SELECT 1 FROM metricas_publicacion m "
            "WHERE m.meta_post_id = c.meta_post_id AND m.horas = ?) ORDER BY c.id",
            (limite, horas), db_path,
        )
        resultado.extend((fila, horas) for fila in filas)
    return resultado


def leer_insights(media_id: str, session=None, *, token=None, base_url=None) -> dict:
    """Devuelve {metrica: valor} de /{media_id}/insights. Lanza MetaError si Meta falla."""
    token = token if token is not None else config.META_ACCESS_TOKEN
    base_url = base_url or f"https://graph.facebook.com/{config.META_GRAPH_VERSION}"
    session = session or requests.Session()
    try:
        response = session.get(
            f"{base_url}/{media_id}/insights",
            params={"metric": ",".join(METRICAS)},
            headers={"Authorization": f"Bearer {token}"},
            timeout=config.HTTP_TIMEOUT,
        )
    except requests.RequestException as error:
        # La excepción puede contener la URL; solo se informa el tipo.
        raise meta_graph.MetaError(f"Fallo de red ({type(error).__name__})") from None
    datos = meta_graph.leer_respuesta(response).get("data") or []
    valores = {}
    for item in datos:
        nombre = item.get("name")
        serie = item.get("values") or [{}]
        valor = item.get("total_value", {}).get("value", serie[0].get("value"))
        if nombre in METRICAS and isinstance(valor, int):
            valores[nombre] = valor
    return valores


def guardar(meta_post_id: str, horas: int, valores: dict, *, ahora: datetime, db_path=None) -> None:
    inicializar(db_path)
    with _conectar(db_path) as conexion:
        conexion.execute(
            "INSERT OR REPLACE INTO metricas_publicacion (meta_post_id, horas, capturada_en, "
            "alcance, me_gusta, comentarios, guardados, compartidos, interacciones) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (meta_post_id, horas, _timestamp_sql(ahora), valores.get("reach"),
             valores.get("likes"), valores.get("comments"), valores.get("saved"),
             valores.get("shares"), valores.get("total_interactions")),
        )


def capturar_pendientes(*, ahora: datetime | None = None, session=None, db_path=None) -> int:
    """Guarda las mediciones que tocan. Devuelve cuántas se guardaron."""
    ahora = ahora or datetime.now(timezone.utc)
    guardadas = 0
    for fila, horas in pendientes(ahora, db_path):
        try:
            valores = leer_insights(fila["meta_post_id"], session)
        except meta_graph.MetaError as error:
            logger.warning("Métricas de %s a %sh no disponibles: %s",
                           fila["meta_post_id"], horas, error.resumen())
            if error.token_invalido or error.code == 10:
                break  # sin permiso o sin token: no insistir con el resto
            continue
        guardar(fila["meta_post_id"], horas, valores, ahora=ahora, db_path=db_path)
        guardadas += 1
    return guardadas


def capturar_si_activas() -> None:
    """Gancho del ciclo del centinela: nunca lanza."""
    if not config.METRICAS_ACTIVAS:
        return
    try:
        n = capturar_pendientes()
        if n:
            logger.info("Métricas guardadas: %s", n)
        ahora = datetime.now(timezone.utc)
        anio, semana, _ = ahora.isocalendar()
        if not (config.DATA_DIR / "informes" / f"semana-{anio}-{semana:02d}.md").exists():
            logger.info("Informe semanal escrito en %s", escribir_informe(ahora=ahora))
    except Exception:
        logger.exception("Fallo al capturar métricas")


def _puntos(fila: dict) -> int:
    # Guardados y compartidos indican contenido útil; pesan más que un me gusta.
    return (fila.get("guardados") or 0) * 3 + (fila.get("compartidos") or 0) * 3 + \
        (fila.get("comentarios") or 0) * 2 + (fila.get("me_gusta") or 0)


def informe(*, dias: int = 7, ahora: datetime | None = None, db_path=None) -> str:
    """Informe en Markdown de las publicaciones de los últimos `dias` días."""
    ahora = ahora or datetime.now(timezone.utc)
    desde = _timestamp_sql(ahora - timedelta(days=dias))
    filas = _filas(
        "SELECT c.id, c.titulo, c.severidad, c.publicada_en, c.meta_post_id, m.horas, "
        "m.alcance, m.me_gusta, m.comentarios, m.guardados, m.compartidos, m.interacciones "
        "FROM cola_publicacion c LEFT JOIN metricas_publicacion m "
        "ON m.meta_post_id = c.meta_post_id AND m.horas = ("
        "  SELECT MAX(horas) FROM metricas_publicacion WHERE meta_post_id = c.meta_post_id) "
        "WHERE c.estado = 'publicada' AND c.publicada_en >= ? ORDER BY c.publicada_en",
        (desde,), db_path,
    )
    lineas = [f"# Informe CyberPulse: últimos {dias} días", "",
              f"Generado el {ahora:%Y-%m-%d %H:%M} UTC. Publicaciones: {len(filas)}.", ""]
    if not filas:
        lineas.append("No hubo publicaciones en el periodo.")
        return "\n".join(lineas) + "\n"
    medidas = [f for f in filas if f.get("horas")]
    if medidas:
        alcance = [f["alcance"] for f in medidas if f.get("alcance") is not None]
        if alcance:
            lineas.append(f"Alcance medio: {sum(alcance) // len(alcance)}.")
        mejor = max(medidas, key=_puntos)
        lineas += [f"Mejor publicación: «{mejor['titulo']}» ({_puntos(mejor)} puntos: "
                   "guardados y compartidos ×3, comentarios ×2, me gusta ×1).", ""]
    else:
        lineas += ["Sin métricas: activa `METRICAS_ACTIVAS` cuando el token tenga "
                   f"`{PERMISO}`.", ""]
    lineas += ["| Publicada | Título | Sev. | Horas | Alcance | Me gusta | Coment. | Guard. | Compart. |",
               "|---|---|---|---|---|---|---|---|---|"]
    for f in filas:
        celdas = [f["publicada_en"] or "", (f["titulo"] or "").replace("|", "/")[:70],
                  f.get("severidad") or ""] + [
            "" if f.get(c) is None else str(f[c])
            for c in ("horas", "alcance", "me_gusta", "comentarios", "guardados", "compartidos")]
        lineas.append("| " + " | ".join(celdas) + " |")
    return "\n".join(lineas) + "\n"


def escribir_informe(*, dias: int = 7, ahora: datetime | None = None, db_path=None,
                     carpeta: Path | None = None) -> Path:
    ahora = ahora or datetime.now(timezone.utc)
    carpeta = carpeta or config.DATA_DIR / "informes"
    carpeta.mkdir(parents=True, exist_ok=True)
    anio, semana, _ = ahora.isocalendar()
    ruta = carpeta / f"semana-{anio}-{semana:02d}.md"
    ruta.write_text(informe(dias=dias, ahora=ahora, db_path=db_path), encoding="utf-8")
    return ruta


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Métricas de publicaciones de CyberPulse")
    sub = parser.add_subparsers(dest="orden", required=True)
    sub.add_parser("capturar", help="Captura las mediciones de 24 h y 72 h pendientes")
    p_inf = sub.add_parser("informe", help="Escribe el informe de los últimos días")
    p_inf.add_argument("--dias", type=int, default=7)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.orden == "capturar":
        print(json.dumps({"guardadas": capturar_pendientes()}))
    else:
        print(escribir_informe(dias=args.dias))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
