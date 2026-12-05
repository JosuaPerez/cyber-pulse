import time
from types import SimpleNamespace

from app import lector_rss, ranking
from app.ranking import Candidata

AHORA = 1_800_000_000.0


def c(titulo, *, peso=0, horas=None, resumen=""):
    ts = None if horas is None else AHORA - horas * 3600
    return Candidata(titulo=titulo, clave_historial=titulo, resumen=resumen,
                     peso_fuente=peso, publicada_ts=ts)


def test_consumo_y_explotacion_ganan_a_inteligencia_de_amenazas():
    estafa = ranking.puntuar(c("Correos y SMS suplantan a la DGT para robar tus datos", peso=4,
                               horas=5), ahora=AHORA)
    apt = ranking.puntuar(c("APT group uses new backdoor in espionage campaign against ICS",
                            horas=5), ahora=AHORA)
    chrome = ranking.puntuar(c("Google fixes Chrome zero-day actively exploited in attacks",
                               peso=1, horas=5), ahora=AHORA)
    assert estafa.puntuacion > chrome.puntuacion > 0 > apt.puntuacion
    assert any("consumo" in m for m in estafa.motivos)
    assert any("explotación" in m for m in chrome.motivos)
    assert any("técnico" in m for m in apt.motivos)


def test_productos_de_empresa_restan_y_cve_suma():
    empresa = ranking.puntuar(c("Multiple vulnerabilities in Fortinet and Cisco products"),
                              ahora=AHORA)
    cve = ranking.puntuar(c("Windows update fixes CVE-2026-12345"), ahora=AHORA)
    assert empresa.puntuacion < 0 < cve.puntuacion


def test_frescura():
    def p(h):
        return ranking.puntuar(c("Noticia neutra", horas=h), ahora=AHORA).puntuacion
    assert p(2) > p(48) > p(100) > p(24 * 10)


def test_terminos_cortos_exigen_palabra_completa():
    # "ot" y "apt" no deben dispararse dentro de otras palabras.
    neutra = ranking.puntuar(c("Hotel booking adaptive rotation"), ahora=AHORA)
    assert not any("técnico" in m for m in neutra.motivos)


def test_ordenar_quita_la_misma_historia_de_otro_medio():
    lista = ranking.ordenar([
        c("Hackers exploit WhatsApp flaw to hijack accounts", peso=0, horas=3),
        c("WhatsApp flaw exploited by hackers to hijack accounts", peso=2, horas=3),
        c("Otra noticia distinta sobre contraseñas", horas=3),
    ], ahora=AHORA)
    titulos = [x.titulo for x in lista]
    assert titulos[0] == "WhatsApp flaw exploited by hackers to hijack accounts"
    assert "Hackers exploit WhatsApp flaw to hijack accounts" not in titulos
    assert len(lista) == 2


def test_selector_elige_la_mejor_y_respeta_el_minimo(monkeypatch):
    entradas = {
        "https://a.test": [{"id": "apt", "title": "APT espionage campaign targets ICS",
                            "link": "https://a.test/1", "published_parsed": time.gmtime()}],
        "https://b.test": [{"id": "wa", "title": "Estafa por WhatsApp roba cuentas",
                            "link": "https://b.test/1", "published_parsed": time.gmtime()}],
    }
    actual = {}
    registradas = []

    def descargar(url, **k):
        actual["url"] = url
        return SimpleNamespace(contenido=b"")

    monkeypatch.setattr(lector_rss, "FUENTES_RSS", list(entradas))
    monkeypatch.setattr(lector_rss, "descargar_bytes", descargar)
    monkeypatch.setattr(lector_rss.feedparser, "parse",
                        lambda _: SimpleNamespace(bozo=False, entries=entradas[actual["url"]]))
    monkeypatch.setattr(lector_rss, "ya_procesada", lambda clave: False)
    monkeypatch.setattr(lector_rss, "registrar_deteccion", lambda k, t: registradas.append(k))
    monkeypatch.setattr(lector_rss, "reservar_publicacion", lambda k: True)
    monkeypatch.setattr(lector_rss.config, "RANKING_PUNTUACION_MINIMA", 1)

    assert lector_rss.obtener_noticia_nueva()["clave_historial"] == "wa"
    assert registradas == ["wa"]

    monkeypatch.setattr(lector_rss.config, "RANKING_PUNTUACION_MINIMA", 50)
    registradas.clear()
    assert lector_rss.obtener_noticia_nueva() is None
    assert registradas == []  # nada por debajo del mínimo entra en el historial
