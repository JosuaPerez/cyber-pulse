from urllib.parse import urlsplit

from app import analizador, fuentes, http_seguro, lector_rss


def test_allowlist_es_la_historica_mas_las_fuentes_de_usuario():
    assert http_seguro.HOSTS_CYBERPULSE == frozenset({
        "feeds.feedburner.com", "thehackernews.com", "bleepingcomputer.com",
        "krebsonsecurity.com", "darkreading.com", "securityweek.com", "sansec.io",
        # Fuentes orientadas a usuarios añadidas con el ranking de noticias.
        "incibe.es", "welivesecurity.com", "malwarebytes.com",
    })


def test_cada_feed_es_descargable_y_tiene_nombre():
    for url in lector_rss.FUENTES_RSS:
        host = urlsplit(url).hostname.removeprefix("www.")
        assert host in http_seguro.HOSTS_CYBERPULSE, url
    for f in fuentes.FUENTES:
        if f.feed:
            assert analizador.nombre_fuente(f"https://www.{f.dominio}/x") == f.nombre


def test_nombres_que_antes_faltaban():
    assert analizador.nombre_fuente("https://www.darkreading.com/a") == "Dark Reading"
    assert analizador.nombre_fuente("https://www.securityweek.com/a") == "SecurityWeek"
    assert analizador.nombre_fuente("https://therecord.media/a") == "The Record"
