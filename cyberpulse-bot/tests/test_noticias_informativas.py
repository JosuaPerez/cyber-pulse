"""Incidentes informativos sin inventar remedios ni eludir alertas accionables."""
import json

import pytest
from pydantic import ValidationError

from app import analizador
from app.alertas_v3 import AnalisisAlerta, a_datos_publicacion, errores_contra_fuente, validar_paquete_publicacion
from app.generador import construir_alerta_clara
from test_esquema_alerta import Cliente, valido

HECHO = "Acme reported unauthorized access to its customer database."
ALCANCE = "The company said customer names and email addresses were exposed."
FUENTE = HECHO + " " + ALCANCE


def informativa(**cambios):
    datos = valido(
        tipo_noticia="incidente", enfoque="informativo", severidad="medium",
        cves=[], nombre_vulnerabilidad="", boletin_proveedor="", evidencia_identidad=[],
        estado_explotacion="desconocido", evidencia_explotacion="",
        portada_titulo="Acme reporta una filtración de datos",
        resumen_hallazgo="La empresa informó de acceso no autorizado a su base de clientes.",
        nota_vigencia="El resumen refleja lo comunicado por la empresa en su informe.",
        hecho_documentado="Acme comunicó un incidente en su base de datos de clientes.",
        a_quien_concierne="Concierne a clientes de Acme; el informe no identifica tu cuenta individual.",
        detalle_analisis="La empresa indicó que quedaron expuestos nombres y direcciones de correo.",
        lo_que_no_podemos_concluir="El informe no permite confirmar si tu cuenta está incluida.",
        caption="Acme comunicó un incidente de datos de clientes. ¿Qué información falta para conocer su alcance?",
        evidencias=[HECHO, ALCANCE], acciones=[],
    )
    datos.update(cambios)
    return datos


def test_incidente_sin_mitigacion_genera_seguimiento_no_checklist():
    a = AnalisisAlerta(**informativa())
    assert errores_contra_fuente(a, FUENTE) == []
    paquete = a_datos_publicacion(a, "Acme", "https://example.org/incident")
    validar_paquete_publicacion(paquete)
    slides = construir_alerta_clara(paquete)
    assert len(slides) == 4
    assert slides[-1]["title"] == "Cómo seguir este caso"
    assert "actualizaciones de la fuente" in json.loads(slides[-1]["summary"])[0]
    assert "Sigue las actualizaciones" in paquete["hilo_x"][-1]


def test_fuente_con_cve_no_se_elude_con_informativo():
    assert any("Fuente con CVE" in e for e in errores_contra_fuente(
        AnalisisAlerta(**informativa()), FUENTE + " CVE-2026-12345"))


@pytest.mark.parametrize("tipo", ["riesgo_operativo", "regulacion"])
def test_campanas_estudios_y_leyes_admiten_aviso_informativo(tipo):
    a = AnalisisAlerta(**informativa(tipo_noticia=tipo))
    assert errores_contra_fuente(a, FUENTE) == []


def test_regulacion_siempre_es_informativa():
    with pytest.raises(ValidationError, match="regulacion"):
        AnalisisAlerta(**valido(tipo_noticia="regulacion"))


def test_cve_historico_lejos_de_la_entradilla_no_bloquea_informativo():
    relleno = " Background paragraph about the campaign." * 20
    assert errores_contra_fuente(AnalisisAlerta(**informativa()),
                                 FUENTE + relleno + " It once abused CVE-2017-11882.") == []


@pytest.mark.parametrize("cambios", [
    {"tipo_noticia": "vulnerabilidad"},
    {"cves": ["CVE-2026-12345"]}, {"evidencias": [HECHO]},
    {"acciones": valido()["acciones"]}, {"enfoque": "accionable"},
    {"estado_explotacion": "sin_evidencia", "evidencia_explotacion": HECHO},
])
def test_informativo_no_relaja_controles(cambios):
    with pytest.raises(ValidationError):
        AnalisisAlerta(**informativa(**cambios))


def test_citas_inventadas_siguen_bloqueadas():
    a = AnalisisAlerta(**informativa(evidencias=[HECHO, "A fabricated confirmation of the incident."]))
    assert any("evidencias:" in error for error in errores_contra_fuente(a, FUENTE))


@pytest.mark.parametrize("texto,rechazado", [
    ("El incidente expuso datos de todos los clientes de Acme.", True),
    ("La empresa investiga una posible exposición de datos de clientes.", False),
])
def test_posible_exposicion_no_se_convierte_en_filtracion_confirmada(texto, rechazado):
    a = AnalisisAlerta(**informativa(resumen_hallazgo=texto))
    errores = errores_contra_fuente(a, FUENTE + " Customer records may have been exposed.")
    assert any("resumen_hallazgo: la fuente describe posible" in e for e in errores) is rechazado


def test_modo_en_metadatos_no_puede_alterarse():
    datos = a_datos_publicacion(AnalisisAlerta(**informativa()), "Acme", "https://example.org/incident")
    datos["meta"]["enfoque"] = "accionable"
    with pytest.raises(ValueError, match="metadatos"):
        validar_paquete_publicacion(datos)


def test_gemini_acepta_incidente_informativo_con_fuente(monkeypatch):
    monkeypatch.setattr(analizador, "obtener_texto_fuente", lambda n: FUENTE)
    from app.trazabilidad_noticias import CAMPOS
    respuesta = informativa(a_quien_concierne="Según la fuente, concierne a clientes de Acme.")
    respuesta['impacto_declarado'] = ''
    respuesta["afirmaciones"] = [dict(texto=respuesta[c], atribucion="Según la fuente",
        cita_literal_de_la_fuente=HECHO, campo=c, estado="confirmado") for c in CAMPOS]
    datos = analizador.analizar_noticia(Cliente(respuesta), {"title": "Acme", "link": "https://example.org/incident"})
    assert datos["meta"]["enfoque"] == "informativo"
    validar_paquete_publicacion(datos)
