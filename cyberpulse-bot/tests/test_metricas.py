from datetime import datetime, timedelta, timezone

import pytest

from app import cola, config, meta_graph, metricas
from app.historial_db import _conectar, _timestamp_sql

AHORA = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


@pytest.fixture
def db(tmp_path):
    ruta = tmp_path / "t.sqlite3"
    cola.inicializar(ruta)
    return ruta


def publicada(db, ident, post_id, hace_horas, titulo="Título"):
    with _conectar(db) as conexion:
        conexion.execute(
            "INSERT INTO cola_publicacion (id, clave_historial, titulo, paquete, severidad, estado, "
            "publicada_en, meta_post_id) VALUES (?, ?, ?, 'p', 'high', 'publicada', ?, ?)",
            (ident, f"c{ident}", titulo, _timestamp_sql(AHORA - timedelta(hours=hace_horas)), post_id),
        )


class Resp:
    def __init__(self, datos, status_code=200):
        self.datos, self.status_code = datos, status_code

    def json(self):
        return self.datos


class Sesion:
    def __init__(self, respuesta):
        self.respuesta, self.llamadas = respuesta, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.llamadas.append((url, params, headers))
        return self.respuesta


INSIGHTS = {"data": [
    {"name": "reach", "values": [{"value": 500}]},
    {"name": "saved", "values": [{"value": 12}]},
    {"name": "shares", "total_value": {"value": 4}},
    {"name": "likes", "values": [{"value": 30}]},
    {"name": "comments", "values": [{"value": 3}]},
]}


def test_pendientes_a_24_y_72_horas(db):
    publicada(db, 1, "p1", 80)
    publicada(db, 2, "p2", 30)
    publicada(db, 3, "p3", 2)
    assert {(f["meta_post_id"], h) for f, h in metricas.pendientes(AHORA, db)} == {
        ("p1", 24), ("p1", 72), ("p2", 24)}


def test_capturar_guarda_una_vez_y_no_repite(db):
    publicada(db, 1, "p1", 30)
    sesion = Sesion(Resp(INSIGHTS))
    assert metricas.capturar_pendientes(ahora=AHORA, session=sesion, db_path=db) == 1
    assert metricas.capturar_pendientes(ahora=AHORA, session=sesion, db_path=db) == 0
    url, params, headers = sesion.llamadas[0]
    assert url.endswith("/p1/insights") and "reach" in params["metric"]
    assert "access_token" not in params and headers["Authorization"].startswith("Bearer")


def test_sin_permiso_no_insiste_con_el_resto(db):
    publicada(db, 1, "p1", 30)
    publicada(db, 2, "p2", 30)
    sesion = Sesion(Resp({"error": {"message": "No permission", "code": 10}}, 400))
    assert metricas.capturar_pendientes(ahora=AHORA, session=sesion, db_path=db) == 0
    assert len(sesion.llamadas) == 1


def test_informe_resume_y_elige_la_mejor(db):
    publicada(db, 1, "p1", 30, "Estafa por SMS")
    publicada(db, 2, "p2", 30, "Parche de Chrome")
    metricas.guardar("p1", 24, {"reach": 100, "saved": 10}, ahora=AHORA, db_path=db)
    metricas.guardar("p2", 24, {"reach": 300, "likes": 5}, ahora=AHORA, db_path=db)
    texto = metricas.informe(ahora=AHORA, db_path=db)
    assert "Publicaciones: 2" in texto and "Alcance medio: 200" in texto
    assert "Mejor publicación: «Estafa por SMS»" in texto


def test_informe_sin_metricas_explica_el_permiso(db):
    publicada(db, 1, "p1", 30)
    assert "instagram_manage_insights" in metricas.informe(ahora=AHORA, db_path=db)


def test_escribir_informe_por_semana(db, tmp_path):
    ruta = metricas.escribir_informe(ahora=AHORA, db_path=db, carpeta=tmp_path / "inf")
    assert ruta.name == "semana-2026-50.md" and ruta.read_text(encoding="utf-8").startswith("# Informe")


def test_desactivado_no_hace_nada(monkeypatch):
    monkeypatch.setattr(config, "METRICAS_ACTIVAS", False)
    monkeypatch.setattr(metricas, "capturar_pendientes", lambda: pytest.fail("no debe llamarse"))
    metricas.capturar_si_activas()


def test_check_token_avisa_si_metricas_sin_permiso(monkeypatch):
    monkeypatch.setattr(config, "METRICAS_ACTIVAS", True)
    expira = int((datetime.now(timezone.utc) + timedelta(days=200)).timestamp())
    estado = meta_graph.evaluar_token({"is_valid": True, "expires_at": expira,
                                       "scopes": ["instagram_basic", "instagram_content_publish"]})
    assert any("instagram_manage_insights" in a for a in estado.avisos)
