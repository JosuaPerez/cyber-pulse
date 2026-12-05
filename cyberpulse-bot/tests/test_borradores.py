import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from app import analizador, borradores, bot_cyberpulse
from test_esquema_alerta import FUENTE, valido

NOTICIA = {"title": "Acme security update", "link": "https://example.org/security",
           "summary": "", "clave_historial": "acme-1"}


@pytest.fixture
def cola(tmp_path, monkeypatch):
    """Cola en disco temporal y SQLite sustituido por registros en memoria."""
    eventos = []
    monkeypatch.setattr(analizador, "obtener_texto_fuente", lambda n: FUENTE)
    monkeypatch.setattr(borradores, "obtener_texto_fuente", lambda n: FUENTE)
    monkeypatch.setattr(borradores, "extender_reserva",
                        lambda clave, s: eventos.append(("reserva", clave)) or True)
    monkeypatch.setattr(borradores, "registrar_fallo",
                        lambda clave, error: eventos.append(("fallo", clave, error)) or False)
    monkeypatch.setattr(borradores, "actualizar_estado",
                        lambda clave, estado, **k: eventos.append(("estado", clave, estado)))
    monkeypatch.setattr(borradores, "marcar_revision_manual",
                        lambda clave: eventos.append(("revision", clave)))
    monkeypatch.setattr(borradores, "RESPUESTA_REPOSO_SEGUNDOS", 0)
    r = borradores.rutas(tmp_path / "borradores")
    object.__setattr__(r, "eventos", eventos)  # Rutas es inmutable; solo para el test
    return r


def _responder(r, ident, datos):
    (r.respuestas / f"{ident}.json").write_text(json.dumps(datos), encoding="utf-8")


def test_solicitud_contiene_todo_lo_necesario_para_redactar(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    guardada = json.loads((cola.solicitudes / f"{s['id']}.json").read_text(encoding="utf-8"))
    assert guardada["clave_historial"] == "acme-1"
    assert "impacto_declarado" in guardada["contexto"]["esquema"]["required"]
    assert FUENTE in guardada["contexto"]["contenido"]
    assert guardada["instrucciones"] == analizador.construir_system_prompt()
    assert guardada["respuesta_en"] == f"respuestas/{s['id']}.json"
    assert ("reserva", "acme-1") in cola.eventos


def test_respuesta_valida_se_entrega_y_archiva(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    _responder(cola, s["id"], valido())

    resultado = borradores.siguiente_borrador_valido(cola)

    assert resultado.estado == "validado"
    assert resultado.datos["meta"]["modelo_ia"] == "claude-code"
    assert resultado.noticia["clave_historial"] == "acme-1"
    assert not list(cola.solicitudes.glob("*.json"))
    assert not list(cola.respuestas.glob("*.json"))
    assert len(list(cola.procesadas.iterdir())) == 1


def test_rechazo_deja_correccion_y_pide_otro_intento(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    _responder(cola, s["id"], valido(nombre_vulnerabilidad="InventedPulseX"))

    assert borradores.siguiente_borrador_valido(cola) is None

    guardada = json.loads((cola.solicitudes / f"{s['id']}.json").read_text(encoding="utf-8"))
    assert guardada["intento"] == 2
    assert "InventedPulseX" in guardada["correccion"]
    assert guardada["rechazos"][0]["intento"] == 1
    assert not (cola.respuestas / f"{s['id']}.json").exists()


def test_json_invalido_cuenta_como_rechazo(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    (cola.respuestas / f"{s['id']}.json").write_text("no es json", encoding="utf-8")
    assert borradores.siguiente_borrador_valido(cola) is None
    guardada = json.loads((cola.solicitudes / f"{s['id']}.json").read_text(encoding="utf-8"))
    assert guardada["intento"] == 2


def test_intentos_agotados_registran_fallo(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    for _ in range(s["max_intentos"]):
        _responder(cola, s["id"], valido(nombre_vulnerabilidad="InventedPulseX"))
        borradores.siguiente_borrador_valido(cola)
    assert any(e[0] == "fallo" and "Sin borrador válido" in e[2] for e in cola.eventos)
    assert not list(cola.solicitudes.glob("*.json"))


def test_noticia_descartada_se_marca(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    _responder(cola, s["id"], valido(es_relevante=False, motivo_descarte="Patrocinado"))
    assert borradores.siguiente_borrador_valido(cola) is None
    assert ("estado", "acme-1", "descartada") in cola.eventos


def test_solicitud_sin_respuesta_expira_con_fallo(cola):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    despues = datetime.fromisoformat(s["plazo_hasta"]) + timedelta(seconds=1)
    assert borradores.expirar_solicitudes(cola, ahora=despues) == [s["id"]]
    assert any(e[0] == "fallo" for e in cola.eventos)
    antes = datetime.now(timezone.utc)
    assert borradores.expirar_solicitudes(cola, ahora=antes) == []


def test_fuente_no_apta_no_crea_solicitud(cola, monkeypatch):
    monkeypatch.setattr(borradores, "obtener_texto_fuente",
                        lambda n: "This is a hypothetical scenario. " + FUENTE)
    assert borradores.crear_solicitud(dict(NOTICIA), cola) is None
    assert any(e[0] == "fallo" for e in cola.eventos)


def test_preparar_respeta_maximo_y_no_duplica(cola, monkeypatch):
    noticias = iter([dict(NOTICIA), dict(NOTICIA, clave_historial="acme-2"),
                     dict(NOTICIA, clave_historial="acme-3")])
    monkeypatch.setattr(borradores, "obtener_noticia_nueva", lambda: next(noticias, None))
    monkeypatch.setattr(borradores.config, "BORRADORES_MAX_PENDIENTES", 2)
    creadas = borradores.preparar_solicitudes(cola)
    assert [s["clave_historial"] for s in creadas] == ["acme-1", "acme-2"]
    assert borradores.preparar_solicitudes(cola) == []


def test_respuesta_recien_escrita_espera_al_siguiente_ciclo(cola, monkeypatch):
    monkeypatch.setattr(borradores, "RESPUESTA_REPOSO_SEGUNDOS", 30)
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    _responder(cola, s["id"], valido())

    assert borradores.siguiente_borrador_valido(cola) is None
    assert (cola.respuestas / f"{s['id']}.json").exists()
    assert borradores.respuesta_lista(cola, s["id"], ahora=time.time() + 31)


def test_solicitud_ilegible_no_bloquea_las_demas(cola):
    (cola.solicitudes / "roto.json").write_text("{a medias", encoding="utf-8")
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    _responder(cola, s["id"], valido())

    resultado = borradores.siguiente_borrador_valido(cola)

    assert resultado is not None and resultado.estado == "validado"
    assert (cola.solicitudes / "roto.json").exists()


def test_validar_cli_no_modifica_nada(cola, monkeypatch, capsys):
    s = borradores.crear_solicitud(dict(NOTICIA), cola)
    _responder(cola, s["id"], valido(nombre_vulnerabilidad="InventedPulseX"))
    monkeypatch.setattr(borradores, "rutas", lambda base=None: cola)
    assert borradores.main(["validar"]) == 1
    assert "RECHAZADO" in capsys.readouterr().out
    assert (cola.respuestas / f"{s['id']}.json").exists()
    guardada = json.loads((cola.solicitudes / f"{s['id']}.json").read_text(encoding="utf-8"))
    assert guardada["intento"] == 1


def test_bot_en_modo_claude_code_usa_la_cola(monkeypatch, tmp_path):
    publicadas = []
    datos = {"meta": {"editorial_version": 3}}
    monkeypatch.setattr(bot_cyberpulse.config, "IA_PROVEEDOR", "claude_code")
    monkeypatch.setattr(bot_cyberpulse, "siguiente_de_cola", lambda: (dict(NOTICIA), datos))
    monkeypatch.setattr(bot_cyberpulse, "obtener_noticia_nueva",
                        lambda: pytest.fail("No debe leer RSS directamente"))
    monkeypatch.setattr(bot_cyberpulse, "validar_paquete_publicacion",
                        lambda d: publicadas.append(d) or (_ for _ in ()).throw(RuntimeError("alto")))
    monkeypatch.setattr(bot_cyberpulse, "registrar_fallo", lambda *a: None)

    class Bot:
        ultimo_meta_post_id = None

        def analizar_noticia_con_ia(self, n):
            pytest.fail("No debe llamar a Gemini")

    with pytest.raises(RuntimeError, match="alto"):
        bot_cyberpulse.procesar_una_noticia(Bot())
    assert publicadas == [datos]


def test_desborde_reabre_la_solicitud_con_correccion_concreta(cola, monkeypatch):
    monkeypatch.setattr(borradores, "rutas", lambda base=None: cola)
    datos = {"alerta": {"hecho_documentado": "texto largo"}}
    s = borradores.reabrir_por_desborde(dict(NOTICIA), datos, 2, "card_te_afecta")
    guardada = json.loads((cola.solicitudes / f"{s['id']}.json").read_text(encoding="utf-8"))
    assert "diapositiva 2" in guardada["correccion"]
    assert "hecho_documentado" in guardada["correccion"]
    assert "texto largo" in guardada["correccion"]  # borrador anterior para editarlo
    assert guardada["rechazos"][0]["motivo"].startswith("El carrusel no cabe")
    assert any(e[0] == "fallo" for e in cola.eventos)
    assert ("reserva", "acme-1") in cola.eventos


def test_desborde_con_intentos_agotados_no_reabre(cola, monkeypatch):
    monkeypatch.setattr(borradores, "registrar_fallo", lambda clave, error: True)
    assert borradores.reabrir_por_desborde(dict(NOTICIA), {}, 1, "x", cola) is None
    assert not list(cola.solicitudes.glob("*.json"))


def test_bot_reabre_borrador_que_desborda_sin_registrar_otro_fallo(monkeypatch, tmp_path):
    from app.generador import DesbordeDiapositiva
    reabiertas = []
    monkeypatch.setattr(bot_cyberpulse.config, "IA_PROVEEDOR", "claude_code")
    monkeypatch.setattr(bot_cyberpulse, "siguiente_de_cola", lambda: (dict(NOTICIA), {"meta": {}}))
    monkeypatch.setattr(bot_cyberpulse, "validar_paquete_publicacion", lambda d: None)
    monkeypatch.setattr(bot_cyberpulse, "actualizar_estado", lambda *a, **k: None)
    monkeypatch.setattr(bot_cyberpulse, "preparar_carpeta_ejecucion", lambda clave: tmp_path)
    monkeypatch.setattr(bot_cyberpulse, "generar_imagenes_carrusel", lambda d, **k: (_ for _ in ()).throw(
        DesbordeDiapositiva("clara", 2, "card_te_afecta")))
    monkeypatch.setattr(bot_cyberpulse.borradores, "reabrir_por_desborde",
                        lambda n, d, i, t: reabiertas.append((n["clave_historial"], i, t)))
    monkeypatch.setattr(bot_cyberpulse, "registrar_fallo", lambda *a: pytest.fail("ya lo cuenta reabrir"))
    bot = type("B", (), {"ultimo_meta_post_id": None})()
    assert bot_cyberpulse.procesar_una_noticia(bot) is None
    assert reabiertas == [("acme-1", 2, "card_te_afecta")]


def test_bot_en_modo_claude_code_sin_borradores_no_hace_nada(monkeypatch):
    monkeypatch.setattr(bot_cyberpulse.config, "IA_PROVEEDOR", "claude_code")
    monkeypatch.setattr(bot_cyberpulse, "siguiente_de_cola", lambda: (None, None))
    bot = type("B", (), {"ultimo_meta_post_id": None})()
    assert bot_cyberpulse.procesar_una_noticia(bot) is None
