import pytest

from app import analizador
from app.alertas_v3 import errores_apertura, primera_frase


@pytest.mark.parametrize("caption", [
    "¡Atención! 🚨 Chrome corrige un fallo. ¿Ya actualizaste?",
    "Atención: nueva estafa por SMS. ¿La has recibido?",
    "🚨 Nueva estafa por SMS. ¿La has recibido?",
    "ALERTA: WhatsApp corrige un fallo. ¿Actualizaste?",
])
def test_aperturas_genericas_prohibidas(caption):
    assert any("no empieces" in e for e in errores_apertura(caption, []))


def test_gancho_concreto_pasa():
    assert errores_apertura("Si usas WhatsApp en iPhone, revisa esto hoy. ¿Ya actualizaste?", []) == []


def test_primera_frase_repetida_se_rechaza_ignorando_mayusculas_y_signos():
    recientes = ["Si usas WhatsApp, revisa esto hoy."]
    errores = errores_apertura("si usas whatsapp revisa esto hoy! Otra cosa. ¿Y tú?", recientes)
    assert any("repite" in e for e in errores)


def test_primera_frase():
    assert primera_frase("Uno. Dos. ¿Tres?") == "Uno."
    assert primera_frase("¿Pregunta directa? Sigue.") == "¿Pregunta directa?"


def test_validar_respuesta_usa_los_ganchos_de_la_cola(monkeypatch):
    from test_esquema_alerta import valido
    import json
    from test_borradores import NOTICIA, FUENTE
    monkeypatch.setattr(analizador, "obtener_texto_fuente", lambda n: FUENTE)
    ctx = analizador.preparar_contexto(dict(NOTICIA), FUENTE)
    datos = valido()
    monkeypatch.setattr(analizador, "_aperturas_recientes", lambda: [primera_frase(datos["caption"])])
    with pytest.raises(analizador.BorradorRechazado, match="repite una publicación reciente"):
        analizador.validar_respuesta(json.dumps(datos), dict(NOTICIA), ctx)
