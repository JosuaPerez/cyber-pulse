"""Reels educativos: solicitudes a Claude Code, validación, cola en franjas propias y publicación."""
import json
import sqlite3

import pytest

from app import bot_cyberpulse, cola, config, historial_db, reels_programados
from app.reel_educativo import EJEMPLO_DOS_MINUTOS, PILOT
from app.subtitulos import ErrorSubtitulos, palabras_edge
from test_bot_cyberpulse import RespuestaMeta, SesionMeta, _bot_meta
from test_cola import BOGOTA, encolar, entorno, local  # noqa: F401  (fixture reutilizada)

GUION = json.loads(PILOT.read_text(encoding="utf-8"))
# Las solicitudes piden el formato dos_minutos; el ejemplo hace de respuesta válida.
NUEVO = {**json.loads(EJEMPLO_DOS_MINUTOS.read_text(encoding="utf-8")), "id": "password-reuse"}


def guion(**cambios):
    datos = json.loads(json.dumps(GUION))
    datos.update(cambios)
    return datos


@pytest.fixture
def reels(entorno, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "FRANJAS_REELS", ((1, 12, 0), (3, 12, 0)))
    monkeypatch.setattr(reels_programados, "TEMARIO_REELS",
                        [{"id": "password-reuse", "brief": "b"}, {"id": "tema-dos", "brief": "b"},
                         {"id": "tema-tres", "brief": "b"}])
    return reels_programados.rutas(tmp_path / "borradores-reels"), entorno


def render_falso(guion, carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / reels_programados.VIDEO).write_bytes(b"mp4")


# ------------------------------------------------------------- solicitudes ---
def test_pide_como_maximo_dos_guiones(reels):
    r, db = reels
    assert reels_programados.preparar_solicitud(r, db).stem == "password-reuse"
    assert reels_programados.preparar_solicitud(r, db).stem == "tema-dos"
    assert reels_programados.preparar_solicitud(r, db) is None
    solicitud = json.loads((r.solicitudes / "password-reuse.json").read_text(encoding="utf-8"))
    assert solicitud["tipo"] == "reel" and "properties" in solicitud["esquema"]
    assert "260 palabras" in solicitud["instrucciones"]
    assert solicitud["formato"] == "dos_minutos" and solicitud["ejemplo"]["formato"] == "dos_minutos"


# -------------------------------------------------------------- validación ---
def test_el_guion_piloto_es_valido():
    assert reels_programados.validar_guion(json.dumps(GUION), "password-reuse").id == "password-reuse"


@pytest.mark.parametrize("cambios,mensaje", [
    ({"id": "otro"}, "id debe ser"),
    ({"caption": "¡Atención! Revisa tus contraseñas. ¿Lo harás?"}, "no empieces"),
    ({"sources": ["http://inseguro.example"]}, "https"),
])
def test_guion_invalido(cambios, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        reels_programados.validar_guion(json.dumps(guion(**cambios)), "password-reuse")


def test_guion_demasiado_largo():
    largo = guion()
    for escena in largo["scenes"]:
        escena["narration"] = " ".join(["sí"] * 60)  # 6 escenas x 60 palabras > 150
    with pytest.raises(ValueError, match="palabras"):
        reels_programados.validar_guion(json.dumps(largo), "password-reuse")


def test_notes_debe_acompanar_a_cards():
    datos = guion()
    datos["scenes"][0]["notes"] = ["solo una"]
    with pytest.raises(ValueError, match="notes"):
        reels_programados.validar_guion(json.dumps(datos), "password-reuse")


# --------------------------------------------------------------- respuestas ---
def test_respuesta_valida_se_renderiza_y_encola_con_revision(reels):
    r, db = reels
    reels_programados.preparar_solicitud(r, db)
    (r.respuestas / "password-reuse.json").write_text(json.dumps(NUEVO), encoding="utf-8")
    assert reels_programados.procesar_respuestas(r, render=render_falso, db_path=db) == 1
    item = cola.listar(db_path=db)[0]
    assert item["tipo"] == "reel" and item["estado"] == "pendiente_revision"
    assert item["clave_historial"] == "reel:password-reuse" and "revisión obligatoria" in item["aviso"]
    rutas, caption, datos = cola.cargar_paquete(item)
    assert [p.name for p in rutas] == [reels_programados.VIDEO]
    assert caption == NUEVO["caption"] and datos["id"] == "password-reuse"
    assert historial_db.tema_ya_usado("reel:password-reuse", db)
    assert not list(r.solicitudes.glob("*.json")) and not list(r.respuestas.glob("*.json"))


def test_respuesta_invalida_pide_correccion_y_se_abandona_al_tercer_intento(reels):
    r, db = reels
    reels_programados.preparar_solicitud(r, db)
    for intento in range(1, 4):
        (r.respuestas / "password-reuse.json").write_text(json.dumps(guion(id="mal")), encoding="utf-8")
        assert reels_programados.procesar_respuestas(r, render=render_falso, db_path=db) == 0
        if intento < 3:
            solicitud = json.loads((r.solicitudes / "password-reuse.json").read_text(encoding="utf-8"))
            assert solicitud["intentos"] == intento and "id debe ser" in solicitud["correccion"]
    assert not (r.solicitudes / "password-reuse.json").exists()
    assert historial_db.tema_ya_usado("reel:password-reuse", db)


def test_fallo_de_render_se_reintenta(reels):
    r, db = reels
    reels_programados.preparar_solicitud(r, db)
    (r.respuestas / "password-reuse.json").write_text(json.dumps(NUEVO), encoding="utf-8")

    def falla(guion, carpeta):
        raise RuntimeError("edge caído")

    assert reels_programados.procesar_respuestas(r, render=falla, db_path=db) == 0
    assert (r.respuestas / "password-reuse.json").exists()
    assert reels_programados.procesar_respuestas(r, render=render_falso, db_path=db) == 1


def test_ciclo_desactivado_no_hace_nada(monkeypatch):
    monkeypatch.setattr(config, "REELS_ACTIVOS", False)
    monkeypatch.setattr(reels_programados, "procesar_respuestas", lambda **k: pytest.fail("no"))
    reels_programados.ciclo()


# -------------------------------------------------------------------- cola ---
def test_reel_aprobado_sale_martes_o_jueves_a_mediodia(reels):
    r, db = reels
    reels_programados.preparar_solicitud(r, db)
    (r.respuestas / "password-reuse.json").write_text(json.dumps(NUEVO), encoding="utf-8")
    reels_programados.procesar_respuestas(r, render=render_falso, db_path=db)
    item = cola.listar(db_path=db)[0]
    # 2026-12-04 es viernes: la siguiente franja es el martes 8 a las 12:00 (-05:00).
    assert cola.aprobar(item["id"], ahora=local("2026-12-04 10:00"), db_path=db) == local("2026-12-08 12:00")


def test_dos_reels_no_comparten_franja():
    ocupada = [local("2026-12-08 12:00")]
    assert cola.siguiente_franja_reel(local("2026-12-04 10:00"), ocupada,
                                      franjas=((1, 12, 0), (3, 12, 0)), zona=BOGOTA) == local("2026-12-10 12:00")


def test_reel_no_consume_el_tope_diario_de_alertas(reels, monkeypatch):
    r, db = reels
    item = cola.encolar_reel("reel:x", "Reel", config.MEDIA_DIR / "r", db_path=db)
    with historial_db._conectar(db) as c:
        c.execute("UPDATE cola_publicacion SET estado='publicada', publicada_en=? WHERE id=?",
                  (historial_db._timestamp_sql(local("2026-12-08 12:00")), item["id"]))
    alerta = encolar(db, "alerta-1")
    cola.aprobar(alerta["id"], ahora=local("2026-12-08 10:00"), db_path=db)
    assert cola.obtener(alerta["id"], db)["programada_para"] == historial_db._timestamp_sql(local("2026-12-08 19:00"))
    llamadas = []
    cola.publicar_pendientes(lambda *a: llamadas.append(a) or ("publicada", "p1"), dry_run=False,
                             ahora=local("2026-12-08 19:00"), db_path=db)
    assert len(llamadas) == 1


def test_migracion_anade_tipo_a_una_cola_antigua(tmp_path):
    db = tmp_path / "vieja.sqlite3"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE cola_publicacion (id INTEGER PRIMARY KEY, clave_historial TEXT UNIQUE, "
                  "titulo TEXT, paquete TEXT, severidad TEXT, temas TEXT, aviso TEXT, estado TEXT, "
                  "programada_para TIMESTAMP, publicada_en TIMESTAMP, meta_post_id TEXT, motivo TEXT, "
                  "creado_en TIMESTAMP, actualizado_en TIMESTAMP)")
        c.execute("INSERT INTO cola_publicacion (clave_historial, titulo, paquete, estado) "
                  "VALUES ('k', 't', 'p', 'publicada')")
    cola.inicializar(db)
    cola.inicializar(db)  # idempotente
    assert cola.obtener(1, db)["tipo"] == "carrusel"


# --------------------------------------------------------------- subtítulos ---
def test_palabras_edge_se_desplazan_al_inicio_de_cada_escena():
    marcas = [[{"text": "Hola", "start": 0.1, "end": 0.4}],
              [{"text": "mundo", "start": 0.0, "end": 0.3}]]
    palabras = palabras_edge(marcas, [0.0, 2.0], 3.0)
    assert [(p.text, p.start, p.end) for p in palabras] == [("Hola", 0.1, 0.4), ("mundo", 2.0, 2.3)]


def test_palabras_edge_sin_marcas_falla():
    with pytest.raises(ErrorSubtitulos):
        palabras_edge([[]], [0.0], 3.0)


# -------------------------------------------------------------- publicación ---
def test_publicar_reel_usa_contenedor_reels_y_no_toca_publicaciones(monkeypatch):
    sesion = SesionMeta([RespuestaMeta({"id": "cont-1"}), RespuestaMeta({"id": "post-9"})])
    bot = _bot_meta(sesion)
    esperas = []
    monkeypatch.setattr(bot_cyberpulse, "subir_imagen_publica", lambda ruta: "https://cdn.test/reel.mp4")
    monkeypatch.setattr(bot, "esperar_contenedor_finalizado",
                        lambda cid, timeout=None: esperas.append((cid, timeout)) or True)
    monkeypatch.setattr(bot_cyberpulse, "actualizar_estado", lambda *a, **k: pytest.fail("no"))
    resultado = bot.publicar_reel_local("reel.mp4", "Caption del reel")
    assert resultado is bot_cyberpulse.ResultadoPublicacion.PUBLICADA
    assert bot.ultimo_meta_post_id == "post-9"
    datos = sesion.posts[0]["data"]
    assert datos["media_type"] == "REELS" and datos["video_url"] == "https://cdn.test/reel.mp4"
    assert datos["share_to_feed"] == "true" and datos["caption"] == "Caption del reel"
    assert esperas == [("cont-1", config.META_REEL_POLL_TIMEOUT)]
    assert sesion.posts[1]["url"].endswith("/media_publish")


def test_publicador_de_cola_despacha_reels(monkeypatch):
    llamadas = []
    bot = _bot_meta(SesionMeta([]))
    monkeypatch.setattr(bot, "publicar_reel_local",
                        lambda ruta, caption: llamadas.append((ruta, caption))
                        or bot_cyberpulse.ResultadoPublicacion.FALLIDA)
    publicar = bot_cyberpulse.publicador_para(bot)
    assert publicar({"tipo": "reel", "clave_historial": "reel:x"}, ["v.mp4"], "c", {}) == ("fallida", None)
    assert llamadas == [("v.mp4", "c")]


# ------------------------------------------------------ formato dos_minutos ---
def nuevo(**cambios):
    datos = json.loads(json.dumps(NUEVO))
    datos.update(cambios)
    return datos


def test_ejemplo_dos_minutos_es_valido_y_usa_su_plantilla():
    from app.reel_educativo import construir_preview
    g = reels_programados.validar_guion(json.dumps(NUEVO), "password-reuse", formato="dos_minutos")
    html = construir_preview(g, [4.0] * len(g.scenes))
    assert "EN 2 MINUTOS" in html and "__FUENTES__" not in html and "@font-face" in html
    # La exportación graba fotograma a fotograma y pide a la plantilla los efectos.
    assert "window.eventos=eventos" in html and "window.duracionTotal" in html


def test_ejemplo_dos_minutos_abre_con_gancho_corto():
    from app.reel_educativo import MAX_PALABRAS_GANCHO
    portada = NUEVO["scenes"][0]
    assert portada["tipo"] == "portada" and portada.get("bloque")
    assert len(portada["narration"].split()) <= MAX_PALABRAS_GANCHO


def test_solicitud_dos_minutos_rechaza_el_formato_clasico():
    with pytest.raises(ValueError, match="formato debe ser"):
        reels_programados.validar_guion(json.dumps(GUION), "password-reuse", formato="dos_minutos")


@pytest.mark.parametrize("mutar,mensaje", [
    (lambda d: d["scenes"].pop(), "cierre"),
    (lambda d: d["scenes"].__setitem__(6, {**d["scenes"][6], "tipo": "concepto"}), "defensa"),
    (lambda d: d["scenes"][3].pop("cambio"), "cambio"),
    (lambda d: d.pop("nivel"), "nivel"),
    (lambda d: d["scenes"][1]["bloque"]["lineas"].append("x" * 65), "64"),
    (lambda d: d["scenes"][0].__setitem__("narration", "palabra " * 23), "gancho"),
])
def test_estructura_dos_minutos(mutar, mensaje):
    datos = nuevo()
    mutar(datos)
    with pytest.raises(ValueError, match=mensaje):
        reels_programados.validar_guion(json.dumps(datos), "password-reuse")


def test_rechaza_ips_publicas_y_admite_laboratorio():
    datos = nuevo()
    datos["scenes"][1]["bloque"]["lineas"] = ["nmap -sV 10.10.10.5", "curl http://192.0.2.10/"]
    reels_programados.validar_guion(json.dumps(datos), "password-reuse")
    datos["scenes"][1]["bloque"]["lineas"] = ["nmap -sV 8.8.8.8"]
    with pytest.raises(ValueError, match="8.8.8.8"):
        reels_programados.validar_guion(json.dumps(datos), "password-reuse")


def test_solicitudes_antiguas_se_actualizan_sin_tocar_las_respondidas(reels):
    r, db = reels
    (r.solicitudes / "vieja.json").write_text(json.dumps({"id": "vieja", "intentos": 1}), encoding="utf-8")
    (r.solicitudes / "respondida.json").write_text(json.dumps({"id": "respondida"}), encoding="utf-8")
    (r.respuestas / "respondida.json").write_text("{}", encoding="utf-8")
    assert reels_programados.actualizar_solicitudes(r) == 1
    vieja = json.loads((r.solicitudes / "vieja.json").read_text(encoding="utf-8"))
    assert vieja["formato"] == "dos_minutos" and vieja["intentos"] == 1
    assert "formato" not in json.loads((r.solicitudes / "respondida.json").read_text(encoding="utf-8"))
    assert reels_programados.actualizar_solicitudes(r) == 0


def test_temario_variado_y_con_niveles():
    from app.temario import TEMARIO_REELS
    assert len(TEMARIO_REELS) >= 40
    assert {t["nivel"] for t in TEMARIO_REELS} == {"basico", "intermedio", "avanzado"}
    assert len({t["categoria"] for t in TEMARIO_REELS}) >= 6
