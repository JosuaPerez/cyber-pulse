from types import SimpleNamespace

import pytest
import requests

from app import bot_cyberpulse
from app.bot_cyberpulse import CyberPulseBot, ResultadoPublicacion


@pytest.fixture(autouse=True)
def carpeta_ejecucion_temporal(monkeypatch, tmp_path):
    # Ningún test debe crear carpetas de render en media/ real.
    monkeypatch.setattr(bot_cyberpulse, "preparar_carpeta_ejecucion", lambda clave: tmp_path)

def test_gemini_temporal_se_aplaza_sin_contar_fallo_editorial(monkeypatch):
    bot = SimpleNamespace(gemini_client=None)
    aplazadas = []
    def fallo(*args, **kwargs):
        raise bot_cyberpulse.ServicioIATemporalmenteNoDisponible("503")
    monkeypatch.setattr(bot_cyberpulse, "analizar_noticia", fallo)
    monkeypatch.setattr(bot_cyberpulse, "posponer_por_servicio_ia", lambda clave: aplazadas.append(clave) or True)
    monkeypatch.setattr(bot_cyberpulse, "registrar_fallo", lambda *a: pytest.fail("No es fallo editorial"))
    assert CyberPulseBot.analizar_noticia_con_ia(bot, {"title": "Noticia", "clave_historial": "clave"}) is None
    assert aplazadas == ["clave"]


def _datos_validos():
    from app.alertas_v3 import AnalisisAlerta, a_datos_publicacion
    from test_esquema_alerta import valido
    return a_datos_publicacion(AnalisisAlerta(**valido()), "Acme", "https://example.org/security")


def test_nueva_noticia_no_hereda_meta_post_id_anterior(monkeypatch):
    bot = SimpleNamespace(
        ultimo_meta_post_id="post-anterior",
        analizar_noticia_con_ia=lambda noticia: _datos_validos(),
    )
    noticia = {
        "title": "Noticia nueva",
        "clave_historial": "noticia-nueva",
    }
    estados = []
    fallos = []

    monkeypatch.setattr(bot_cyberpulse, "obtener_noticia_nueva", lambda: noticia)
    monkeypatch.setattr(
        bot_cyberpulse,
        "actualizar_estado",
        lambda clave, estado, **campos: estados.append((clave, estado, campos)),
    )
    monkeypatch.setattr(
        bot_cyberpulse,
        "registrar_fallo",
        lambda clave, error: fallos.append((clave, error)),
    )
    monkeypatch.setattr(
        bot_cyberpulse,
        "generar_imagenes_carrusel",
        lambda datos, **_: (_ for _ in ()).throw(RuntimeError("fallo de render")),
    )

    with pytest.raises(RuntimeError, match="fallo de render"):
        bot_cyberpulse.procesar_una_noticia(bot)

    assert bot.ultimo_meta_post_id is None
    assert fallos == [("noticia-nueva", "fallo de render")]
    assert all(estado != "publicada_meta" for _, estado, _ in estados)


class RespuestaMeta:
    def __init__(self, datos, status_code=200):
        self.datos = datos
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self.datos


class SesionMeta:
    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.posts = []
        self.headers = {}

    def post(self, url, data, timeout):
        self.posts.append({"url": url, "data": data, "timeout": timeout})
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


def _bot_meta(sesion):
    bot = object.__new__(CyberPulseBot)
    bot.access_token = "token-secreto"
    bot.ig_user_id = "ig-user"
    bot.meta_base_url = "https://graph.facebook.com/v-test"
    bot.session = sesion
    bot.ultimo_meta_post_id = None
    return bot


def test_cliente_meta_usa_authorization_header(monkeypatch):
    sesion = SesionMeta([])
    monkeypatch.setattr(bot_cyberpulse.config, "validar_config_publicacion", lambda: None)
    monkeypatch.setattr(bot_cyberpulse.config, "META_ACCESS_TOKEN", "token-secreto")
    monkeypatch.setattr(bot_cyberpulse.config, "IG_USER_ID", "ig-user")
    monkeypatch.setattr(bot_cyberpulse.requests, "Session", lambda: sesion)
    monkeypatch.setattr(
        bot_cyberpulse.genai,
        "Client",
        lambda api_key: SimpleNamespace(api_key=api_key),
    )

    CyberPulseBot()

    assert sesion.headers == {"Authorization": "Bearer token-secreto"}


def test_item_de_carrusel_no_envia_token_en_payload():
    sesion = SesionMeta([RespuestaMeta({"id": "item-1"})])
    bot = _bot_meta(sesion)

    assert bot.crear_item_carrusel("https://cdn.test/slide.png") == "item-1"
    assert "access_token" not in sesion.posts[0]["data"]


def test_carrusel_exige_exactamente_cinco_imagenes(monkeypatch):
    bot = _bot_meta(SesionMeta([]))
    subidas = []
    monkeypatch.setattr(
        bot_cyberpulse,
        "subir_imagen_publica",
        lambda ruta: subidas.append(ruta),
    )

    resultado = bot.publicar_carrusel_local(
        ["slide-1.png", "slide-2.png"],
        "Caption",
        clave_historial="noticia-1",
    )

    assert resultado is ResultadoPublicacion.FALLIDA
    assert subidas == []


def test_timeout_de_media_publish_se_marca_como_ambiguo(monkeypatch):
    sesion = SesionMeta(
        [
            RespuestaMeta({"id": "creation-1"}),
            requests.ReadTimeout("respuesta perdida"),
        ]
    )
    bot = _bot_meta(sesion)
    ambiguas = []
    estados = []

    monkeypatch.setattr(bot_cyberpulse.time, "sleep", lambda segundos: None)
    monkeypatch.setattr(
        bot_cyberpulse,
        "subir_imagen_publica",
        lambda ruta: f"https://cdn.test/{ruta}",
    )
    monkeypatch.setattr(
        bot,
        "crear_item_carrusel",
        lambda url: f"item-{len(url)}-{url[-5:]}",
    )
    monkeypatch.setattr(bot, "esperar_contenedor_finalizado", lambda creation_id: True)
    monkeypatch.setattr(
        bot_cyberpulse,
        "actualizar_estado",
        lambda clave, estado, **campos: estados.append((clave, estado, campos)),
    )
    monkeypatch.setattr(
        bot_cyberpulse,
        "registrar_publicacion_ambigua",
        lambda clave, creation_id, error: ambiguas.append(
            (clave, creation_id, error)
        ),
    )

    resultado = bot.publicar_carrusel_local(
        [f"slide-{indice}.png" for indice in range(1, 6)],
        "Caption",
        clave_historial="noticia-ambigua",
    )

    assert resultado is ResultadoPublicacion.AMBIGUA
    assert estados == [
        (
            "noticia-ambigua",
            "renderizada",
            {
                "meta_creation_id": "creation-1",
                "meta_publicacion_pendiente": 1,
            },
        )
    ]
    assert ambiguas[0][:2] == ("noticia-ambigua", "creation-1")
    assert all("access_token" not in llamada["data"] for llamada in sesion.posts)


@pytest.mark.parametrize("cantidad", [4, 5])
def test_publicacion_confirmada_persiste_meta_post_id(monkeypatch, cantidad):
    sesion = SesionMeta(
        [
            RespuestaMeta({"id": "creation-ok"}),
            RespuestaMeta({"id": "post-ok"}),
        ]
    )
    bot = _bot_meta(sesion)
    estados = []

    monkeypatch.setattr(bot_cyberpulse.time, "sleep", lambda segundos: None)
    monkeypatch.setattr(
        bot_cyberpulse,
        "subir_imagen_publica",
        lambda ruta: f"https://cdn.test/{ruta}",
    )
    monkeypatch.setattr(
        bot,
        "crear_item_carrusel",
        lambda url: f"item-{url[-5:]}",
    )
    monkeypatch.setattr(bot, "esperar_contenedor_finalizado", lambda creation_id: True)
    monkeypatch.setattr(
        bot_cyberpulse,
        "actualizar_estado",
        lambda clave, estado, **campos: estados.append((clave, estado, campos)),
    )

    resultado = bot.publicar_carrusel_local(
        [f"slide-{indice}.png" for indice in range(1, cantidad + 1)],
        "Caption",
        clave_historial="noticia-ok",
        cantidad_esperada=cantidad,
    )

    assert resultado is ResultadoPublicacion.PUBLICADA
    assert bot.ultimo_meta_post_id == "post-ok"
    assert estados[-1] == (
        "noticia-ok",
        "publicada_meta",
        {"meta_post_id": "post-ok"},
    )
    assert all("access_token" not in llamada["data"] for llamada in sesion.posts)


@pytest.mark.parametrize("esperadas,recibidas", [(5, 4), (4, 3), (4, 5)])
def test_plan_de_imagenes_incompleto_no_sube_archivos(monkeypatch, esperadas, recibidas):
    bot = _bot_meta(SesionMeta([]))
    uploads = []
    monkeypatch.setattr(bot_cyberpulse, "subir_imagen_publica", lambda p: uploads.append(p))
    result = bot.publicar_carrusel_local([f"{i}.png" for i in range(recibidas)], "Texto",
                                       clave_historial="test", cantidad_esperada=esperadas)
    assert result is ResultadoPublicacion.FALLIDA
    assert uploads == []


def test_no_admite_una_cantidad_arbitraria_para_publicar():
    bot = _bot_meta(SesionMeta([]))
    with pytest.raises(ValueError, match="cantidad esperada"):
        bot.publicar_carrusel_local([], "Texto", clave_historial="test", cantidad_esperada=2)


@pytest.mark.parametrize("cantidad", [3, 4, 5])
def test_noticia_nueva_se_encola_completa_y_no_se_publica_en_el_ciclo(monkeypatch, cantidad):
    publicaciones, fallos, encoladas, revisiones = [], [], [], []
    noticia = {"title": "Noticia", "clave_historial": "nueva"}
    bot = SimpleNamespace(
        ultimo_meta_post_id=None,
        analizar_noticia_con_ia=lambda n: _datos_validos(),
        publicar_carrusel_local=lambda *a, **k: publicaciones.append(a),
    )
    monkeypatch.setattr(bot_cyberpulse, "obtener_noticia_nueva", lambda: noticia)
    monkeypatch.setattr(bot_cyberpulse, "actualizar_estado", lambda *args, **kwargs: None)
    monkeypatch.setattr(bot_cyberpulse, "registrar_fallo", lambda *args: fallos.append(args))
    monkeypatch.setattr(bot_cyberpulse, "generar_imagenes_carrusel", lambda d, **_: [f"{i}.png" for i in range(cantidad)])
    monkeypatch.setattr(bot_cyberpulse, "guardar_revision", lambda d, rutas, clave: ("paquete", list(rutas)))
    monkeypatch.setattr(bot_cyberpulse.cola, "encolar", lambda clave, titulo, datos, paquete: (
        encoladas.append((clave, paquete)) or {"id": 1, "estado": "pendiente_revision"}))
    monkeypatch.setattr(bot_cyberpulse, "marcar_revision_manual", revisiones.append)
    monkeypatch.setattr(bot_cyberpulse.config, "DRY_RUN", False)
    if cantidad == 4:
        bot_cyberpulse.procesar_una_noticia(bot)
        assert encoladas == [("nueva", ("paquete", [f"{i}.png" for i in range(4)]))]
        assert revisiones == ["nueva"]
        assert not fallos
    else:
        with pytest.raises(RuntimeError, match="Carrusel incompleto"):
            bot_cyberpulse.procesar_una_noticia(bot)
        assert not encoladas
    assert not publicaciones


def test_publicador_para_traduce_el_resultado_y_registra_el_post(monkeypatch):
    estados = []
    bot = SimpleNamespace(ultimo_meta_post_id=None)

    def publicar_carrusel_local(rutas, caption, *, clave_historial, cantidad_esperada):
        assert cantidad_esperada == len(rutas) == 4
        bot.ultimo_meta_post_id = "post-9"
        return ResultadoPublicacion.PUBLICADA

    bot.publicar_carrusel_local = publicar_carrusel_local
    monkeypatch.setattr(bot_cyberpulse, "actualizar_estado",
                        lambda clave, estado, **c: estados.append((clave, estado, c)))
    monkeypatch.setattr(bot_cyberpulse.config, "PUBLICAR_EN_X", False)
    publicar = bot_cyberpulse.publicador_para(bot)
    resultado = publicar({"clave_historial": "k"}, ["a", "b", "c", "d"], "texto", {})
    assert resultado == ("publicada", "post-9")
    assert estados == [("k", "publicada_meta", {"meta_post_id": "post-9"})]


def test_flujo_legacy_bloqueado_antes_de_renderizar_o_subir(monkeypatch):
    renders = []
    bot = SimpleNamespace(ultimo_meta_post_id=None, analizar_noticia_con_ia=lambda n: {"meta": {"editorial_version": 2}})
    monkeypatch.setattr(bot_cyberpulse, "obtener_noticia_nueva", lambda: {"title": "Vieja", "clave_historial": "vieja"})
    monkeypatch.setattr(bot_cyberpulse, "registrar_fallo", lambda *args: None)
    monkeypatch.setattr(bot_cyberpulse, "generar_imagenes_carrusel", lambda d, **_: renders.append(d))
    with pytest.raises(ValueError, match="análisis nuevo"):
        bot_cyberpulse.procesar_una_noticia(bot)
    assert not renders


# ------------------------------------------------- Fase 1: robustez de Meta ---
class SesionEstados:
    """Devuelve estados de contenedor en orden para GET."""

    def __init__(self, estados):
        self.estados = list(estados)
        self.headers = {}

    def get(self, url, params, timeout):
        return RespuestaMeta({"status_code": self.estados.pop(0)})


def test_error_de_meta_conserva_codigo_y_avisa_token(caplog):
    bot = _bot_meta(SesionMeta([]))
    respuesta = RespuestaMeta(
        {"error": {"message": "Error validating access token", "code": 190,
                   "error_subcode": 463, "type": "OAuthException", "fbtrace_id": "abc"}},
        status_code=400,
    )
    with caplog.at_level("ERROR"):
        assert bot._respuesta_json(respuesta, "crear item") is None
    registro = caplog.records[-1]
    assert registro.levelname == "CRITICAL"
    assert "code=190" in registro.getMessage() and "subcode=463" in registro.getMessage()
    assert "token-secreto" not in caplog.text


def test_carrusel_falla_si_un_hijo_no_termina(monkeypatch):
    sesion = SesionMeta([])
    bot = _bot_meta(sesion)
    esperados = []
    monkeypatch.setattr(bot_cyberpulse, "subir_imagen_publica", lambda ruta: f"https://cdn.test/{ruta}")
    monkeypatch.setattr(bot, "crear_item_carrusel", lambda url: f"item-{url[-5]}")
    monkeypatch.setattr(
        bot, "esperar_contenedor_finalizado",
        lambda cid: esperados.append(cid) or cid != "item-2",
    )
    monkeypatch.setattr(bot_cyberpulse, "actualizar_estado",
                        lambda *a, **k: pytest.fail("No debe tocar el estado"))

    resultado = bot.publicar_carrusel_local(
        [f"slide-{i}.png" for i in range(1, 5)], "Caption",
        clave_historial="noticia", cantidad_esperada=4,
    )

    assert resultado is ResultadoPublicacion.FALLIDA
    assert esperados == ["item-1", "item-2"]
    assert sesion.posts == []  # nunca se ensambló el carrusel


@pytest.mark.parametrize("final,esperado", [("FINISHED", True), ("EXPIRED", False), ("ERROR", False)])
def test_sondeo_con_backoff_y_estados_terminales(monkeypatch, final, esperado):
    esperas = []
    monkeypatch.setattr(bot_cyberpulse.time, "sleep", esperas.append)
    monkeypatch.setattr(bot_cyberpulse.config, "META_POLL_INTERVAL", 2)
    monkeypatch.setattr(bot_cyberpulse.config, "META_POLL_TIMEOUT", 3600)
    bot = _bot_meta(SesionEstados(["IN_PROGRESS"] * 4 + [final]))

    assert bot.esperar_contenedor_finalizado("c-1") is esperado
    assert esperas == [2, 4, 8, 8]


def test_centinela_termina_el_ciclo_y_sale_con_sigterm(monkeypatch):
    ciclos = []
    monkeypatch.setattr(bot_cyberpulse, "inicializar_db", lambda: None)
    monkeypatch.setattr(bot_cyberpulse, "CyberPulseBot",
                        lambda: SimpleNamespace(access_token=None, session=None))
    monkeypatch.setattr(bot_cyberpulse, "detener", bot_cyberpulse.threading.Event())

    def ciclo(bot):
        ciclos.append(1)
        bot_cyberpulse._solicitar_parada(bot_cyberpulse.signal.SIGTERM, None)

    monkeypatch.setattr(bot_cyberpulse, "procesar_una_noticia", ciclo)
    monkeypatch.setattr(bot_cyberpulse.config, "INTERVALO_CICLO_SEGUNDOS", 3600)

    bot_cyberpulse.ejecutar_modo_centinela()  # no debe quedarse esperando 1 h

    assert ciclos == [1]


def test_token_no_se_comprueba_en_dry_run(monkeypatch):
    monkeypatch.setattr(bot_cyberpulse.config, "DRY_RUN", True)
    monkeypatch.setattr(bot_cyberpulse, "registrar_estado_token",
                        lambda s: pytest.fail("DRY_RUN no consulta Meta"))
    assert bot_cyberpulse.comprobar_token(SimpleNamespace(access_token="t", session=None)) is None
