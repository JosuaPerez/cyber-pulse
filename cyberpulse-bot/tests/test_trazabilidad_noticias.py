"""Contrastes negativos y compatibilidad de trazabilidad, sin red ni IA."""
import pytest

from app.alertas_v3 import AnalisisAlerta, a_datos_publicacion, validar_paquete_publicacion
from app.trazabilidad_noticias import CAMPOS, errores_trazabilidad
from test_noticias_informativas import informativa

FUENTE = (
    "Acme bank reported unauthorized access to customer records. "
    "On Monday ZachXBT estimated the theft at $133 million. "
    "In its statement Wednesday, the bank declined to confirm the estimated loss figure. "
    "The bank disputed reports alleging access through Fortuneo."
)


def trazada():
    datos = informativa(a_quien_concierne="Según la fuente, concierne a clientes de Acme.")
    datos["afirmaciones"] = [dict(texto=datos[campo], atribucion="Según la fuente",
        cita_literal_de_la_fuente="Acme bank reported unauthorized access to customer records.",
        campo=campo, estado="confirmado") for campo in CAMPOS]
    datos["lo_que_no_podemos_concluir"] = "Según el banco, la vía por Fortuneo fue desmentida."
    datos["afirmaciones"][6].update(texto=datos["lo_que_no_podemos_concluir"], estado="disputado",
        cita_literal_de_la_fuente="The bank disputed reports alleging access through Fortuneo.")
    datos["cifra_reportada"] = dict(valor="~133 M USD", atribucion="Estimación de ZachXBT, no confirmada por el banco", confirmada=False)
    datos["afirmaciones"].append(dict(texto="ZachXBT estimó ~133 M USD; el banco no confirmó la cifra.",
        atribucion="Estimación de ZachXBT, no confirmada", campo="cifra_reportada", estado="estimacion",
        cita_literal_de_la_fuente="On Monday ZachXBT estimated the theft at $133 million."))
    return AnalisisAlerta(**datos).model_dump()


def test_cifra_atribuida_conserva_formato_moneda_y_cita_literal():
    assert errores_trazabilidad(trazada(), FUENTE, exigir=True) == []


@pytest.mark.parametrize("campo,valor,motivo", [
    ("hecho_documentado", "Según el banco, Nexora confirmó el incidente.", "Nexora"),
    ("hecho_documentado", "Según el banco, fakeVendor confirmó el incidente.", "fakeVendor"),
    ("hecho_documentado", "Según la fuente, hubo 999 víctimas.", "999"),
    ("detalle_analisis", "Según el banco, hubo riesgo de phishing.", "phishing"),
])
def test_bloquea_nombres_numeros_y_advertencias_sin_fuente(campo, valor, motivo):
    datos = trazada()
    datos[campo] = valor
    next(c for c in datos["afirmaciones"] if c["campo"] == campo)["texto"] = valor
    assert any(motivo in error for error in errores_trazabilidad(datos, FUENTE))


def test_cita_inventada_o_campo_sin_cobertura_requiere_revision():
    datos = trazada()
    datos["afirmaciones"][0]["cita_literal_de_la_fuente"] = "An invented source sentence."
    datos["afirmaciones"].pop(1)
    errores = errores_trazabilidad(datos, FUENTE)
    assert any("cita literal" in e for e in errores)
    assert any("resumen_hallazgo" in e for e in errores)


def test_no_omite_estimacion_ni_la_convierte_en_confirmada():
    datos = trazada()
    datos["cifra_reportada"]["confirmada"] = True
    assert any("no confirma la cifra" in e for e in errores_trazabilidad(datos, FUENTE))
    datos["cifra_reportada"] = None
    assert any("no omitas" in e for e in errores_trazabilidad(datos, FUENTE))


def test_incluye_desmentidas_con_atribucion():
    datos = trazada()
    datos["lo_que_no_podemos_concluir"] = "Según la fuente, se desconoce el monto final."
    for claim in datos["afirmaciones"]:
        if claim["campo"] == "lo_que_no_podemos_concluir":
            claim.update(texto=datos["lo_que_no_podemos_concluir"], estado="no_confirmado")
    assert any("vía disputada Fortuneo" in e for e in errores_trazabilidad(datos, FUENTE))


def test_campos_opcionales_anteriores_siguen_leyendose():
    analisis = AnalisisAlerta(**informativa())
    assert analisis.cifra_reportada is None and analisis.fecha_reporte is None
    assert analisis.afirmaciones == []
    datos = a_datos_publicacion(analisis, "Acme", "https://example.org/incident")
    assert "afirmaciones" not in datos["alerta"]
    validar_paquete_publicacion(datos)


def test_marca_revision_no_es_publicable():
    datos = a_datos_publicacion(AnalisisAlerta(**trazada()), "Acme", "https://example.org/incident")
    datos["meta"]["requiere_revision"] = True
    with pytest.raises(ValueError, match="Publicación detenida"):
        validar_paquete_publicacion(datos)


def test_cita_de_otro_hecho_no_respalda_control_ni_caracterizacion():
    datos = trazada()
    datos["hecho_documentado"] = "Según el banco, el ataque sofisticado está controlado."
    claim = next(c for c in datos["afirmaciones"] if c["campo"] == "hecho_documentado")
    claim["texto"] = datos["hecho_documentado"]
    errores = errores_trazabilidad(datos, FUENTE)
    assert any("no respalda sofisticad" in e for e in errores)
    assert any("no respalda controlad" in e for e in errores)


def test_vinculo_canonico_no_puede_ocultar_phishing_inventado():
    from app.trazabilidad_noticias import vincular_textos_publicos
    datos = trazada()
    datos["hecho_documentado"] = "Según el banco, existe riesgo de phishing."
    original = next(c for c in datos["afirmaciones"] if c["campo"] == "hecho_documentado")["cita_literal_de_la_fuente"]
    datos = vincular_textos_publicos(datos)
    claim = next(c for c in datos["afirmaciones"] if c["campo"] == "hecho_documentado")
    assert claim["texto"] == datos["hecho_documentado"]
    assert claim["cita_literal_de_la_fuente"] == original
    assert any("phishing" in e for e in errores_trazabilidad(datos, FUENTE))


def test_revision_editorial_se_bloquea_en_orquestacion(monkeypatch):
    from types import SimpleNamespace
    from app import bot_cyberpulse as bot
    eventos = []
    def fallo(*args, **kwargs):
        raise bot.RevisionEditorialRequerida(["cifra ausente"], {"meta": {"requiere_revision": True}})
    monkeypatch.setattr(bot, "analizar_noticia", fallo)
    monkeypatch.setattr(bot, "actualizar_estado", lambda *args, **kwargs: eventos.append((args, kwargs)))
    monkeypatch.setattr(bot, "marcar_revision_manual", lambda clave: eventos.append(clave))
    instancia = SimpleNamespace(gemini_client=None)
    assert bot.CyberPulseBot.analizar_noticia_con_ia(instancia, {"title": "Acme", "clave_historial": "clave"}) is None
    assert eventos[-1] == "clave"
    assert "cifra ausente" in eventos[0][1]["ultimo_error"]
