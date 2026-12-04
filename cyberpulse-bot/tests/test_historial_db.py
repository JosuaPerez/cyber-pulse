import json
from datetime import datetime, timedelta, timezone

from app.historial_db import (
    actualizar_estado,
    extender_reserva,
    inicializar_db,
    marcar_tema_usado,
    marcar_revision_manual,
    posponer_por_servicio_ia,
    registrar_deteccion,
    registrar_fallo,
    registrar_publicacion_ambigua,
    reanudar_publicacion,
    reservar_publicacion,
    tema_ya_usado,
    ya_procesada,
)


def test_servicio_ia_aplaza_sin_agotar_intentos(tmp_path):
    import sqlite3
    ruta = tmp_path / "historial.sqlite3"
    ahora = datetime(2026, 11, 8, tzinfo=timezone.utc)
    registrar_deteccion("ia-503", "Noticia", ruta)
    for _ in range(5):
        assert posponer_por_servicio_ia("ia-503", ruta, ahora=ahora)
    with sqlite3.connect(ruta) as conexion:
        assert conexion.execute(
            "SELECT intentos, requiere_revision FROM publicaciones WHERE clave_historial='ia-503'"
        ).fetchone() == (0, 0)
    assert not reservar_publicacion("ia-503", ruta, ahora=ahora + timedelta(minutes=14))
    assert reservar_publicacion("ia-503", ruta, ahora=ahora + timedelta(minutes=16))


def test_servicio_ia_no_desbloquea_revision_ni_publicacion_ambigua(tmp_path):
    ruta = tmp_path / "historial.sqlite3"
    registrar_deteccion("manual", "Noticia", ruta)
    marcar_revision_manual("manual", ruta)
    assert not posponer_por_servicio_ia("manual", ruta)
    registrar_deteccion("ambigua", "Noticia", ruta)
    registrar_publicacion_ambigua("ambigua", "contenedor", "sin confirmación", ruta)
    assert not posponer_por_servicio_ia("ambigua", ruta)


def test_insercion_nueva(tmp_path):
    db_path = tmp_path / "historial.sqlite3"

    inicializar_db(db_path)
    registrar_deteccion("https://example.test/noticia", "Noticia de prueba", db_path)

    assert not ya_procesada("https://example.test/noticia", db_path)


def test_registrar_deteccion_es_idempotente(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    clave = "https://example.test/repetida"

    registrar_deteccion(clave, "Primera version", db_path)
    registrar_deteccion(clave, "Segunda version", db_path)

    import sqlite3

    with sqlite3.connect(db_path) as conexion:
        filas = conexion.execute(
            "SELECT titulo, estado FROM publicaciones WHERE clave_historial = ?",
            (clave,),
        ).fetchall()

    assert filas == [("Primera version", "detectada")]


def test_estados_terminales_y_fallida_reintentable(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    clave = "noticia-1"

    registrar_deteccion(clave, "Noticia", db_path)
    actualizar_estado(clave, "publicada_meta", db_path)
    assert ya_procesada(clave, db_path)

    otra_clave = "noticia-2"
    registrar_deteccion(otra_clave, "Otra noticia", db_path)
    actualizar_estado(otra_clave, "descartada", db_path)
    assert ya_procesada(otra_clave, db_path)

    reintentable = "noticia-3"
    registrar_deteccion(reintentable, "Reintentable", db_path)
    actualizar_estado(
        reintentable,
        "fallida",
        db_path,
        ultimo_error="Error temporal",
        incrementar_intentos=True,
    )
    assert not ya_procesada(reintentable, db_path)


def test_actualizar_estado_incrementa_intentos_y_serializa_cves(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    clave = "noticia-4"

    registrar_deteccion(clave, "Noticia", db_path)
    actualizar_estado(
        clave,
        "analizada",
        db_path,
        cves=["CVE-2026-12345"],
        severidad="high",
    )
    actualizar_estado(
        clave,
        "fallida",
        db_path,
        ultimo_error="Fallo de render",
        incrementar_intentos=True,
    )
    actualizar_estado(
        clave,
        "fallida",
        db_path,
        ultimo_error="Fallo de red",
        incrementar_intentos=True,
    )

    import sqlite3

    with sqlite3.connect(db_path) as conexion:
        fila = conexion.execute(
            "SELECT cves, severidad, estado, intentos, ultimo_error "
            "FROM publicaciones WHERE clave_historial = ?",
            (clave,),
        ).fetchone()

    assert json.loads(fila[0]) == ["CVE-2026-12345"]
    assert fila[1:] == ("high", "fallida", 2, "Fallo de red")


def test_tracking_de_temas_educativos_es_persistente_e_idempotente(tmp_path):
    db_path = tmp_path / "historial.sqlite3"

    assert not tema_ya_usado("tema-1", db_path)
    marcar_tema_usado("tema-1", db_path)
    marcar_tema_usado("tema-1", db_path)

    assert tema_ya_usado("tema-1", db_path)
    assert not tema_ya_usado("tema-2", db_path)

    import sqlite3

    with sqlite3.connect(db_path) as conexion:
        filas = conexion.execute(
            "SELECT tema_id FROM temas_educativos_usados"
        ).fetchall()

    assert filas == [("tema-1",)]


def test_inicializacion_migra_base_existente_sin_perder_datos(tmp_path):
    import sqlite3

    db_path = tmp_path / "historial.sqlite3"
    with sqlite3.connect(db_path) as conexion:
        conexion.execute(
            """
            CREATE TABLE publicaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clave_historial TEXT NOT NULL UNIQUE,
                titulo TEXT NOT NULL,
                cves TEXT NOT NULL DEFAULT '[]',
                severidad TEXT,
                estado TEXT NOT NULL,
                intentos INTEGER NOT NULL DEFAULT 0,
                ultimo_error TEXT,
                meta_post_id TEXT,
                creado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conexion.execute(
            "INSERT INTO publicaciones (clave_historial, titulo, estado) "
            "VALUES ('legacy-1', 'Noticia existente', 'detectada')"
        )

    inicializar_db(db_path)

    with sqlite3.connect(db_path) as conexion:
        columnas = {
            fila[1] for fila in conexion.execute("PRAGMA table_info(publicaciones)")
        }
        fila = conexion.execute(
            "SELECT titulo, estado FROM publicaciones WHERE clave_historial = 'legacy-1'"
        ).fetchone()

    assert {"proximo_reintento_en", "reserva_hasta", "requiere_revision"} <= columnas
    assert fila == ("Noticia existente", "detectada")


def test_reserva_atomica_impide_procesamiento_duplicado(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    ahora = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    registrar_deteccion("noticia-reservada", "Noticia", db_path)

    assert reservar_publicacion(
        "noticia-reservada", db_path, ahora=ahora, reserva_segundos=60
    )
    assert not reservar_publicacion(
        "noticia-reservada", db_path, ahora=ahora, reserva_segundos=60
    )
    assert reservar_publicacion(
        "noticia-reservada",
        db_path,
        ahora=ahora + timedelta(seconds=61),
        reserva_segundos=60,
    )


def test_extender_reserva_mantiene_la_noticia_fuera_del_selector(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    ahora = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    registrar_deteccion("esperando-borrador", "Noticia", db_path)
    assert reservar_publicacion("esperando-borrador", db_path, ahora=ahora, reserva_segundos=60)

    assert extender_reserva("esperando-borrador", 3600, db_path, ahora=ahora)
    assert not reservar_publicacion(
        "esperando-borrador", db_path, ahora=ahora + timedelta(seconds=61), reserva_segundos=60
    )
    assert reservar_publicacion(
        "esperando-borrador", db_path, ahora=ahora + timedelta(seconds=3601), reserva_segundos=60
    )

    marcar_revision_manual("esperando-borrador", db_path)
    assert not extender_reserva("esperando-borrador", 3600, db_path, ahora=ahora)


def test_fallo_aplica_backoff_y_termina_en_revision_manual(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    ahora = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
    clave = "noticia-reintentable"
    registrar_deteccion(clave, "Noticia", db_path)
    reservar_publicacion(clave, db_path, ahora=ahora, reserva_segundos=60)

    requiere_revision = registrar_fallo(
        clave,
        "Gemini no respondio",
        db_path,
        max_intentos=2,
        espera_base_segundos=60,
        ahora=ahora,
    )

    assert not requiere_revision
    assert not reservar_publicacion(
        clave,
        db_path,
        max_intentos=2,
        ahora=ahora + timedelta(seconds=59),
    )
    assert reservar_publicacion(
        clave,
        db_path,
        max_intentos=2,
        ahora=ahora + timedelta(seconds=61),
    )

    requiere_revision = registrar_fallo(
        clave,
        "Segundo fallo",
        db_path,
        max_intentos=2,
        espera_base_segundos=60,
        ahora=ahora + timedelta(seconds=61),
    )

    assert requiere_revision
    assert ya_procesada(clave, db_path)
    assert not reservar_publicacion(
        clave,
        db_path,
        max_intentos=2,
        ahora=ahora + timedelta(days=1),
    )


def test_revision_manual_es_terminal_para_el_selector(tmp_path):
    db_path = tmp_path / "historial.sqlite3"
    clave = "post-pendiente"
    registrar_deteccion(clave, "Post pendiente", db_path)
    marcar_revision_manual(clave, db_path)

    assert ya_procesada(clave, db_path)
    assert not reservar_publicacion(clave, db_path)

    reanudar_publicacion(clave, db_path)

    assert not ya_procesada(clave, db_path)
    assert reservar_publicacion(clave, db_path)


def test_publicacion_ambigua_bloquea_reintento_y_conserva_creation_id(tmp_path):
    import sqlite3

    db_path = tmp_path / "historial.sqlite3"
    clave = "publicacion-ambigua"
    registrar_deteccion(clave, "Noticia", db_path)

    registrar_publicacion_ambigua(
        clave,
        "creation-123",
        "Timeout esperando respuesta",
        db_path,
    )

    assert ya_procesada(clave, db_path)
    assert not reservar_publicacion(clave, db_path)

    with sqlite3.connect(db_path) as conexion:
        fila = conexion.execute(
            "SELECT meta_creation_id, meta_publicacion_pendiente, "
            "requiere_revision, ultimo_error FROM publicaciones "
            "WHERE clave_historial = ?",
            (clave,),
        ).fetchone()

    assert fila == (
        "creation-123",
        1,
        1,
        "Timeout esperando respuesta",
    )

    actualizar_estado(clave, "publicada_meta", db_path, meta_post_id="post-456")

    with sqlite3.connect(db_path) as conexion:
        reconciliada = conexion.execute(
            "SELECT estado, meta_post_id, meta_publicacion_pendiente, "
            "requiere_revision FROM publicaciones WHERE clave_historial = ?",
            (clave,),
        ).fetchone()

    assert reconciliada == ("publicada_meta", "post-456", 0, 0)
