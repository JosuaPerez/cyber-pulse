"""Respaldo de texto: servicios simulados, sin red ni publicación."""

import pytest

from app import analizador, config
from app.alertas_v3 import validar_paquete_publicacion
from test_esquema_alerta import Cliente, FUENTE, NOTICIA, valido


@pytest.fixture(autouse=True)
def aislar(monkeypatch):
    monkeypatch.setattr(analizador, "obtener_texto_fuente", lambda n: FUENTE)
    monkeypatch.setattr(analizador.time, "sleep", lambda s: None)
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ("respaldo",))


def error_api(codigo):
    error = RuntimeError("cuerpo privado del proveedor")
    error.code = codigo
    return error


@pytest.mark.parametrize("codigo", [429, 500, 502, 503, 504, 404])
def test_respaldo_completa_con_mismas_validaciones(codigo):
    cliente = Cliente(error_api(codigo), valido())
    auditoria = []
    datos = analizador.analizar_noticia(cliente, NOTICIA, modelo="principal", auditoria=auditoria)
    validar_paquete_publicacion(datos)
    assert [llamada["model"] for llamada in cliente.llamadas] == ["principal", "respaldo"]
    assert datos["meta"]["modelo_ia"] == "respaldo"
    assert [registro["estado"] for registro in auditoria] == ["error_api", "validado"]
    assert cliente.llamadas[0]["config"] == cliente.llamadas[1]["config"]


def test_no_cambia_modelo_por_datos_inventados():
    cliente = Cliente(*[valido(nombre_vulnerabilidad="Inventado")] * 3)
    with pytest.raises(analizador.ErrorAnalisis):
        analizador.analizar_noticia(cliente, NOTICIA, modelo="principal")
    assert {llamada["model"] for llamada in cliente.llamadas} == {"principal"}


def test_respaldo_tampoco_puede_publicar_datos_inventados():
    cliente = Cliente(error_api(503), *[valido(nombre_vulnerabilidad="Inventado")] * 3)
    with pytest.raises(analizador.ErrorAnalisis):
        analizador.analizar_noticia(cliente, NOTICIA, modelo="principal")
    assert [llamada["model"] for llamada in cliente.llamadas] == ["principal", *["respaldo"] * 3]


def test_todos_saturados_aplaza_sin_bucle_infinito(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ("principal", "respaldo", "respaldo"))
    cliente = Cliente(*[error_api(503) for _ in range(4)])
    with pytest.raises(analizador.ServicioIATemporalmenteNoDisponible):
        analizador.analizar_noticia(cliente, NOTICIA, modelo="principal")
    assert [llamada["model"] for llamada in cliente.llamadas] == ["principal", *["respaldo"] * 3]


def test_modelo_inexistente_no_oculta_indisponibilidad_del_principal():
    cliente = Cliente(error_api(503), error_api(404))
    with pytest.raises(analizador.ServicioIATemporalmenteNoDisponible):
        analizador.analizar_noticia(cliente, NOTICIA, modelo="principal")


@pytest.mark.parametrize("codigo", [400, 401, 403])
def test_error_de_configuracion_no_se_oculta_con_respaldo(codigo):
    cliente = Cliente(*[error_api(codigo) for _ in range(3)])
    with pytest.raises(analizador.ErrorAnalisis):
        analizador.analizar_noticia(cliente, NOTICIA, modelo="principal")
    assert {llamada["model"] for llamada in cliente.llamadas} == {"principal"}


def test_respaldo_puede_descartar_sin_forzar_publicacion():
    cliente = Cliente(error_api(503), valido(es_relevante=False, motivo_descarte="No pertinente"))
    with pytest.raises(analizador.NoticiaDescartada):
        analizador.analizar_noticia(cliente, NOTICIA, modelo="principal")
    assert len(cliente.llamadas) == 2
