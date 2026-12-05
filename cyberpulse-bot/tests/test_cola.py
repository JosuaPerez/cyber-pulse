import json
from datetime import datetime, timedelta, timezone

import pytest

from app import cola, config, historial_db

BOGOTA = timezone(timedelta(hours=-5))


def local(texto):
    """'2026-12-04 18:00' en hora de publicación (-05:00) -> datetime UTC."""
    return datetime.strptime(texto, "%Y-%m-%d %H:%M").replace(tzinfo=BOGOTA).astimezone(timezone.utc)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")
    monkeypatch.setattr(config, "MODO_PUBLICACION", "revision")
    monkeypatch.setattr(config, "FRANJAS_PUBLICACION", ((19, 0),))
    monkeypatch.setattr(config, "ZONA_HORARIA_PUBLICACION", BOGOTA)
    monkeypatch.setattr(config, "TOPE_DIARIO_PUBLICACIONES", 1)
    monkeypatch.setattr(config, "VENTANA_TEMA_REPETIDO_DIAS", 7)
    monkeypatch.setattr(config, "RETRASO_MAXIMO_FRANJA_MINUTOS", 120)
    db = tmp_path / "test.sqlite3"
    historial_db.inicializar_db(db)
    return db


def paquete(clave, *, imagenes=4, caption="Caption revisado"):
    carpeta = config.MEDIA_DIR / "revision-alertas" / clave
    carpeta.mkdir(parents=True)
    nombres = [f"slide_{i}.png" for i in range(1, imagenes + 1)]
    for n in nombres:
        (carpeta / n).write_bytes(b"png")
    (carpeta / "caption.txt").write_text(caption, encoding="utf-8")
    (carpeta / "analisis.json").write_text(json.dumps({"hilo_x": []}), encoding="utf-8")
    (carpeta / "manifest.json").write_text(json.dumps({"imagenes": nombres}), encoding="utf-8")
    return carpeta


def datos(org="", cves=(), vuln=""):
    return {"meta": {"severidad": "high", "cves": list(cves)},
            "alerta": {"organizacion": org, "nombre_vulnerabilidad": vuln}}


def encolar(db, clave, titulo="Noticia", d=None, ahora=None):
    historial_db.registrar_deteccion(clave, titulo, db)
    return cola.encolar(clave, titulo, d or datos(), paquete(clave),
                        ahora=ahora or local("2026-12-04 10:00"), db_path=db)


# ---------------------------------------------------------------- franjas ---
def test_franja_de_hoy_si_aun_no_paso():
    assert cola.siguiente_franja(local("2026-12-04 18:00"), [], franjas=((19, 0),),
                                 zona=BOGOTA, tope=1) == local("2026-12-04 19:00")


def test_franja_de_manana_si_ya_paso_o_el_dia_esta_lleno():
    assert cola.siguiente_franja(local("2026-12-04 19:30"), [], franjas=((19, 0),),
                                 zona=BOGOTA, tope=1) == local("2026-12-05 19:00")
    ocupada = [local("2026-12-04 19:00")]
    assert cola.siguiente_franja(local("2026-12-04 08:00"), ocupada, franjas=((19, 0),),
                                 zona=BOGOTA, tope=1) == local("2026-12-05 19:00")


def test_varias_franjas_respetan_el_tope():
    franjas = ((12, 0), (19, 0))
    ocupadas = [local("2026-12-04 12:00")]
    assert cola.siguiente_franja(local("2026-12-04 08:00"), ocupadas, franjas=franjas,
                                 zona=BOGOTA, tope=2) == local("2026-12-04 19:00")
    assert cola.siguiente_franja(local("2026-12-04 08:00"), ocupadas, franjas=franjas,
                                 zona=BOGOTA, tope=1) == local("2026-12-05 12:00")


# ------------------------------------------------------------ revisión ---
def test_modo_revision_espera_aprobacion_y_reparte_un_post_por_dia(entorno):
    a = encolar(entorno, "a")
    b = encolar(entorno, "b")
    assert a["estado"] == b["estado"] == "pendiente_revision"
    assert a["paquete"] == "revision-alertas/a"

    ahora = local("2026-12-04 10:00")
    assert cola.aprobar(a["id"], ahora=ahora, db_path=entorno) == local("2026-12-04 19:00")
    assert cola.aprobar(b["id"], ahora=ahora, db_path=entorno) == local("2026-12-05 19:00")
    assert cola.aprobar(a["id"], ahora=ahora, db_path=entorno) is None  # ya aprobada


def test_modo_auto_programa_salvo_tema_repetido(entorno, monkeypatch):
    monkeypatch.setattr(config, "MODO_PUBLICACION", "auto")
    primera = encolar(entorno, "a", "ShinyHunters leak", datos(org="Ticketmaster"))
    assert primera["estado"] == "aprobada"
    assert primera["programada_para"] == "2026-12-05 00:00:00"  # 19:00 -05:00

    repetida = encolar(entorno, "b", "New ShinyHunters extortion wave", datos(org="Otra"))
    assert repetida["estado"] == "pendiente_revision"
    assert "Tema repetido" in repetida["aviso"] and "#1" in repetida["aviso"]


def test_aviso_informativo_siempre_espera_revision(entorno, monkeypatch):
    monkeypatch.setattr(config, "MODO_PUBLICACION", "auto")
    d = datos(org="Acme")
    d["meta"]["enfoque"] = "informativo"
    item = encolar(entorno, "a", d=d)
    assert item["estado"] == "pendiente_revision"
    assert "Aviso informativo" in item["aviso"]


def test_aperturas_recientes_lee_la_primera_frase_de_cada_paquete(entorno):
    encolar(entorno, "a")
    (config.MEDIA_DIR / "revision-alertas" / "a" / "caption.txt").write_text(
        "Si usas Chrome, revisa esto hoy. Más texto. ¿Ya actualizaste?", encoding="utf-8")
    encolar(entorno, "b")
    assert cola.aperturas_recientes(db_path=entorno) == ["Caption revisado", "Si usas Chrome, revisa esto hoy."]


def test_temas_detecta_cve_organizacion_y_nombres_propios():
    temas = cola.temas_de(datos(org="Crédit Mutuel Arkéa", cves=["cve-2026-1234"]),
                          "ShinyHunters Hit Ledger Users Via CISA Advisory and LockBit")
    assert "cve:CVE-2026-1234" in temas
    assert "org:credit mutuel arkea" in temas
    assert {"ent:shinyhunters", "ent:lockbit"} <= set(temas)
    assert "ent:cisa" not in temas and "ent:hit" not in temas


def test_tema_fuera_de_la_ventana_no_cuenta(entorno):
    encolar(entorno, "a", d=datos(cves=["CVE-2026-1"]), ahora=local("2026-11-01 10:00"))
    with historial_db._conectar(entorno) as c:
        c.execute("UPDATE cola_publicacion SET creado_en = '2026-11-01 15:00:00'")
    nueva = encolar(entorno, "b", d=datos(cves=["CVE-2026-1"]), ahora=local("2026-12-04 10:00"))
    assert nueva["aviso"] is None


def test_rechazar_descarta_la_noticia(entorno):
    item = encolar(entorno, "a")
    assert cola.rechazar(item["id"], "Demasiado técnica", db_path=entorno)
    assert cola.obtener(item["id"], entorno)["estado"] == "rechazada"
    assert historial_db.ya_procesada("a", entorno)
    with historial_db._conectar(entorno) as c:
        estado = c.execute("SELECT estado FROM publicaciones WHERE clave_historial='a'").fetchone()[0]
    assert estado == "descartada"


def test_reencolar_solo_reemplaza_rechazadas_o_fallidas(entorno):
    item = encolar(entorno, "a")
    cola.aprobar(item["id"], ahora=local("2026-12-04 10:00"), db_path=entorno)
    otra = cola.encolar("a", "Noticia", datos(), config.MEDIA_DIR / "revision-alertas" / "a",
                        db_path=entorno)
    assert otra["estado"] == "aprobada"
    cola.rechazar(item["id"], "no", db_path=entorno)
    otra = cola.encolar("a", "Noticia", datos(), config.MEDIA_DIR / "revision-alertas" / "a",
                        db_path=entorno)
    assert otra["estado"] == "pendiente_revision" and otra["motivo"] is None


# ---------------------------------------------------------- publicación ---
def _aprobada(db, clave="a"):
    item = encolar(db, clave)
    cola.aprobar(item["id"], ahora=local("2026-12-04 10:00"), db_path=db)
    return cola.obtener(item["id"], db)


def test_no_publica_antes_de_la_franja_ni_con_dry_run(entorno):
    _aprobada(entorno)
    llamadas = []
    publicar = lambda *a: llamadas.append(a) or ("publicada", "p")  # noqa: E731
    assert cola.publicar_pendientes(publicar, dry_run=False, ahora=local("2026-12-04 18:59"),
                                    db_path=entorno) is None
    assert cola.publicar_pendientes(publicar, dry_run=True, ahora=local("2026-12-04 19:01"),
                                    db_path=entorno) is None
    assert llamadas == []


def test_publica_el_paquete_revisado_en_su_franja(entorno):
    item = _aprobada(entorno)
    recibido = {}

    def publicar(it, rutas, caption, d):
        recibido.update(clave=it["clave_historial"], rutas=[r.name for r in rutas], caption=caption)
        assert cola.obtener(it["id"], entorno)["estado"] == "publicando"
        return "publicada", "post-1"

    assert cola.publicar_pendientes(publicar, dry_run=False, ahora=local("2026-12-04 19:05"),
                                    db_path=entorno) == "publicada"
    assert recibido == {"clave": "a", "caption": "Caption revisado",
                        "rutas": ["slide_1.png", "slide_2.png", "slide_3.png", "slide_4.png"]}
    final = cola.obtener(item["id"], entorno)
    assert final["estado"] == "publicada" and final["meta_post_id"] == "post-1"


@pytest.mark.parametrize("resultado,estado", [("fallida", "fallida"), ("ambigua", "ambigua")])
def test_resultados_no_confirmados_no_se_reintentan_solos(entorno, resultado, estado):
    item = _aprobada(entorno)
    cola.publicar_pendientes(lambda *a: (resultado, None), dry_run=False,
                             ahora=local("2026-12-04 19:05"), db_path=entorno)
    assert cola.obtener(item["id"], entorno)["estado"] == estado
    assert cola.publicar_pendientes(lambda *a: pytest.fail("no debe reintentar"), dry_run=False,
                                    ahora=local("2026-12-04 19:20"), db_path=entorno) is None


def test_excepcion_al_publicar_queda_ambigua(entorno):
    item = _aprobada(entorno)

    def explota(*a):
        raise RuntimeError("red")

    assert cola.publicar_pendientes(explota, dry_run=False, ahora=local("2026-12-04 19:05"),
                                    db_path=entorno) == "ambigua"
    assert cola.obtener(item["id"], entorno)["estado"] == "ambigua"
    assert cola.confirmar(item["id"], "post-7", db_path=entorno)
    assert cola.obtener(item["id"], entorno)["estado"] == "publicada"


def test_paquete_incompleto_falla_sin_llamar_a_meta(entorno):
    item = _aprobada(entorno)
    (config.MEDIA_DIR / "revision-alertas" / "a" / "slide_2.png").unlink()
    assert cola.publicar_pendientes(lambda *a: pytest.fail("no debe publicar"), dry_run=False,
                                    ahora=local("2026-12-04 19:05"), db_path=entorno) == "fallida"
    assert "slide_2.png" in cola.obtener(item["id"], entorno)["motivo"]


def test_franja_perdida_se_reprograma_en_vez_de_publicar_a_deshora(entorno):
    item = _aprobada(entorno)
    assert cola.publicar_pendientes(lambda *a: pytest.fail("no a las 3 a. m."), dry_run=False,
                                    ahora=local("2026-12-05 03:00"), db_path=entorno) is None
    assert cola.obtener(item["id"], entorno)["programada_para"] == "2026-12-06 00:00:00"


def test_tope_diario_aplaza_aunque_la_franja_este_libre(entorno):
    primero = _aprobada(entorno, "a")
    cola.publicar_pendientes(lambda *a: ("publicada", "p1"), dry_run=False,
                             ahora=local("2026-12-04 19:01"), db_path=entorno)
    segundo = _aprobada(entorno, "b")
    # Forzamos la colisión: alguien reprogramó a mano el segundo para hoy.
    cola.reprogramar(segundo["id"], cuando=local("2026-12-04 19:30"),
                     ahora=local("2026-12-04 19:02"), db_path=entorno)
    assert cola.publicar_pendientes(lambda *a: pytest.fail("tope"), dry_run=False,
                                    ahora=local("2026-12-04 19:31"), db_path=entorno) is None
    assert cola.obtener(segundo["id"], entorno)["programada_para"] == "2026-12-06 00:00:00"
    assert cola.obtener(primero["id"], entorno)["estado"] == "publicada"


def test_publicar_item_solo_desde_aprobada(entorno):
    item = encolar(entorno, "a")
    assert cola.publicar_item(item, lambda *a: pytest.fail("pendiente"),
                              ahora=local("2026-12-04 19:00"), db_path=entorno) == "omitida"


# ------------------------------------------------------------------ CLI ---
def test_cli_listar_aprobar_y_publicar_ahora_respeta_dry_run(entorno, monkeypatch, capsys):
    item = encolar(entorno, "a", "Ataque a Acme")
    for nombre in ("obtener", "listar", "aprobar"):
        original = getattr(cola, nombre)
        monkeypatch.setattr(cola, nombre, lambda *a, _o=original, **k: _o(*a, db_path=entorno, **k))
    monkeypatch.setattr(config, "DRY_RUN", True)

    assert cola.main(["listar"]) == 0
    assert "Ataque a Acme" in capsys.readouterr().out
    assert cola.main(["aprobar", str(item["id"])]) == 0
    assert "DRY_RUN=true" in capsys.readouterr().out
    assert cola.main(["publicar-ahora", str(item["id"])]) == 1
    assert cola.main(["ver", "999"]) == 1


# --------------------------------------------------------------- config ---
def test_config_franjas_y_zona(monkeypatch):
    monkeypatch.setenv("FRANJAS_PUBLICACION", "19:00, 12:30,19:00")
    assert config._get_franjas() == ((12, 30), (19, 0))
    monkeypatch.setenv("FRANJAS_PUBLICACION", "25:00")
    with pytest.raises(RuntimeError):
        config._get_franjas()
    monkeypatch.setenv("ZONA_HORARIA_PUBLICACION", "+01:00")
    assert config._get_zona_horaria() == timezone(timedelta(hours=1))
    monkeypatch.setenv("ZONA_HORARIA_PUBLICACION", "Bogota")
    with pytest.raises(RuntimeError):
        config._get_zona_horaria()
    monkeypatch.setenv("MODO_PUBLICACION", "inmediato")
    with pytest.raises(RuntimeError):
        config._get_modo_publicacion()
