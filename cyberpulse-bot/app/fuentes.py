"""Registro único de fuentes editoriales.

Los feeds RSS, los nombres visibles y la allowlist de descargas se derivan de
aquí para que no se desincronicen. Añadir una fuente nueva = una línea.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Fuente:
    nombre: str
    dominio: str
    feed: str | None = None
    # Hosts adicionales necesarios para descargar el feed (p. ej. un CDN de feeds).
    hosts_extra: tuple[str, ...] = ()
    # False: solo se usa para nombrar la fuente; no entra en la allowlist HTTP.
    descargable: bool = True
    # Afinidad con «ciberseguridad para tu día a día»: suma en el ranking de noticias.
    peso: int = 0


FUENTES: tuple[Fuente, ...] = (
    # Fuentes orientadas a usuarios (español primero).
    Fuente("INCIBE", "incibe.es", "https://www.incibe.es/ciudadania/avisos/feed", peso=4),
    Fuente("WeLiveSecurity", "welivesecurity.com", "https://www.welivesecurity.com/es/rss/feed/",
           peso=2),
    Fuente("Malwarebytes Labs", "malwarebytes.com", "https://www.malwarebytes.com/blog/feed/index.xml",
           peso=2),
    # Medios generalistas de ciberseguridad.
    Fuente("BleepingComputer", "bleepingcomputer.com", "https://www.bleepingcomputer.com/feed/",
           peso=1),
    Fuente("Krebs on Security", "krebsonsecurity.com", "https://krebsonsecurity.com/feed/", peso=1),
    Fuente("The Hacker News", "thehackernews.com",
           "https://feeds.feedburner.com/TheHackersNews", ("feeds.feedburner.com",)),
    Fuente("Dark Reading", "darkreading.com", "https://www.darkreading.com/rss.xml"),
    Fuente("SecurityWeek", "securityweek.com", "https://www.securityweek.com/feed/"),
    # Fuentes citables sin feed en el ciclo automático.
    Fuente("Sansec", "sansec.io"),
    Fuente("The Record", "therecord.media", descargable=False),
)

FEEDS_RSS: tuple[str, ...] = tuple(f.feed for f in FUENTES if f.feed)
PESO_POR_FEED: dict[str, int] = {f.feed: f.peso for f in FUENTES if f.feed}
NOMBRES_FUENTE: dict[str, str] = {f.dominio: f.nombre for f in FUENTES}
HOSTS_PERMITIDOS: frozenset[str] = frozenset(
    host for f in FUENTES if f.descargable for host in (f.dominio, *f.hosts_extra)
)
