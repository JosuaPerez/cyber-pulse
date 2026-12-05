import calendar
import logging

import feedparser

from app import config
from app.fuentes import FEEDS_RSS, PESO_POR_FEED
from app.historial_db import registrar_deteccion, reservar_publicacion, ya_procesada
from app.http_seguro import DescargaFallida, DescargaRechazada, descargar_bytes
from app.ranking import Candidata, ordenar

FUENTES_RSS = list(FEEDS_RSS)
HEADERS_RSS = {
    "User-Agent": "Mozilla/5.0 (compatible; CyberPulseBot/1.0)",
    "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.1",
}
ENTRADAS_POR_FEED = 5


def _publicada_ts(entrada) -> float | None:
    fecha = entrada.get("published_parsed") or entrada.get("updated_parsed")
    return calendar.timegm(fecha) if fecha else None


def recoger_candidatas() -> list[Candidata]:
    """Entradas recientes de todos los feeds que aún no se han procesado."""
    candidatas = []
    for url in FUENTES_RSS:
        logging.info("Escaneando fuente RSS: %s", url)
        try:
            respuesta = descargar_bytes(
                url,
                timeout=config.HTTP_TIMEOUT,
                headers=HEADERS_RSS,
                max_bytes=config.RSS_MAX_BYTES,
                max_redirecciones=config.HTTP_MAX_REDIRECCIONES,
            )
            feed = feedparser.parse(respuesta.contenido)
        except (DescargaFallida, DescargaRechazada) as exc:
            logging.warning("No se pudo descargar el feed %s: %s", url, exc)
            continue

        if not feed.entries:
            logging.warning("Feed RSS %s: %s", "invalido y sin entradas" if feed.bozo
                            else "sin entradas", url)
            continue

        for entrada in feed.entries[:ENTRADAS_POR_FEED]:
            titulo = entrada.get("title", "").strip()
            clave_historial = str(entrada.get("id") or entrada.get("link") or titulo).strip()
            if not titulo or not clave_historial:
                logging.warning("Entrada RSS sin titulo o identificador en %s", url)
                continue
            clave_legacy_migrada = titulo if titulo != clave_historial else None
            if clave_legacy_migrada and ya_procesada(clave_legacy_migrada):
                continue
            if ya_procesada(clave_historial):
                continue
            candidatas.append(Candidata(
                titulo=titulo, clave_historial=clave_historial,
                link=entrada.get("link", ""), resumen=entrada.get("summary", ""),
                feed=url, peso_fuente=PESO_POR_FEED.get(url, 0),
                publicada_ts=_publicada_ts(entrada),
            ))
    return candidatas


def obtener_noticia_nueva():
    """Devuelve la mejor noticia elegible según el ranking, ya reservada en SQLite."""
    ranking = ordenar(recoger_candidatas())
    for posicion, c in enumerate(ranking[:3], 1):
        logging.info("Ranking %d: %+d %s [%s]", posicion, c.puntuacion, c.titulo,
                     "; ".join(c.motivos) or "sin señales")
    for c in ranking:
        if c.puntuacion < config.RANKING_PUNTUACION_MINIMA:
            logging.info("Sin candidatas con puntuación >= %d (mejor restante: %+d %s)",
                         config.RANKING_PUNTUACION_MINIMA, c.puntuacion, c.titulo)
            break
        registrar_deteccion(c.clave_historial, c.titulo)
        if reservar_publicacion(c.clave_historial):
            logging.info("Noticia inédita encontrada (%+d): %s", c.puntuacion, c.titulo)
            return c.como_noticia()
    return None
