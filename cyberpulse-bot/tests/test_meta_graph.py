from datetime import datetime, timedelta, timezone

import pytest
import requests

from app import meta_graph
from app.meta_graph import MetaError, evaluar_token, leer_respuesta

AHORA = datetime(2026, 12, 3, tzinfo=timezone.utc)


class Resp:
    def __init__(self, datos, status_code=200, json_valido=True):
        self.datos, self.status_code, self.json_valido = datos, status_code, json_valido

    def json(self):
        if not self.json_valido:
            raise ValueError("no json")
        return self.datos


def test_leer_respuesta_devuelve_json_correcto():
    assert leer_respuesta(Resp({"id": "1"})) == {"id": "1"}


def test_leer_respuesta_tipa_el_error_de_meta():
    with pytest.raises(MetaError) as info:
        leer_respuesta(Resp({"error": {"message": "Rate", "code": 4, "type": "OAuthException"}}, 400))
    assert info.value.limite_de_uso and not info.value.token_invalido
    assert "code=4" in info.value.resumen()


@pytest.mark.parametrize("resp", [Resp(None, 502, json_valido=False), Resp([1, 2]), Resp({}, 500)])
def test_leer_respuesta_rechaza_respuestas_no_verificables(resp):
    with pytest.raises(MetaError):
        leer_respuesta(resp)


def _datos(dias, scopes=("instagram_basic", "instagram_content_publish"), valido=True):
    expira = int((AHORA + timedelta(days=dias)).timestamp()) if dias is not None else 0
    return {"is_valid": valido, "expires_at": expira, "scopes": list(scopes)}


def test_token_valido_lejos_de_caducar():
    estado = evaluar_token(_datos(60), ahora=AHORA, dias_aviso=30)
    assert estado.valido and not estado.avisos and estado.codigo_salida == 0
    assert estado.dias_restantes == 60


def test_token_avisa_antes_de_caducar():
    estado = evaluar_token(_datos(10), ahora=AHORA, dias_aviso=30)
    assert estado.valido and estado.codigo_salida == 1
    assert "10 días" in estado.avisos[0]


def test_token_caducado_o_revocado_es_invalido():
    assert evaluar_token(_datos(-1), ahora=AHORA).codigo_salida == 2
    assert evaluar_token(_datos(60, valido=False), ahora=AHORA).codigo_salida == 2


def test_token_sin_caducidad_y_sin_permiso_de_publicar():
    estado = evaluar_token(_datos(None, scopes=("instagram_basic",)), ahora=AHORA)
    assert estado.expira_en is None
    assert estado.permisos_faltantes == ["instagram_content_publish"]
    assert estado.codigo_salida == 1


def test_revisar_token_sin_token_no_llama_a_red():
    class SinRed:
        def get(self, *a, **k):
            pytest.fail("No debe llamar a Meta sin token")

    estado = meta_graph.revisar_token(SinRed(), token="")
    assert not estado.valido


def test_revisar_token_usa_debug_token_con_cabecera():
    llamadas = []

    class Sesion:
        def get(self, url, params, headers, timeout):
            llamadas.append((url, params, headers))
            return Resp({"data": _datos(90)})

    estado = meta_graph.revisar_token(Sesion(), token="tok", base_url="https://graph.test/v1")
    assert estado.valido
    url, _params, headers = llamadas[0]
    assert url == "https://graph.test/v1/debug_token"
    assert headers == {"Authorization": "Bearer tok"}


def test_error_de_red_no_filtra_la_url(monkeypatch, caplog):
    def falla(session=None):
        raise requests.ConnectionError("https://graph.test/debug_token?input_token=SECRETO")

    monkeypatch.setattr(meta_graph, "revisar_token", falla)
    with caplog.at_level("WARNING"):
        assert meta_graph.registrar_estado_token() is None
    assert "SECRETO" not in caplog.text


def test_cli_devuelve_codigo_segun_estado(monkeypatch):
    monkeypatch.setattr(meta_graph, "registrar_estado_token",
                        lambda: meta_graph.EstadoToken(valido=False))
    assert meta_graph.main(["check-token"]) == 2
    monkeypatch.setattr(meta_graph, "registrar_estado_token", lambda: None)
    assert meta_graph.main(["check-token"]) == 3
