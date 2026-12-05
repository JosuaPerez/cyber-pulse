import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import pytest

from app import cola, panel
from test_cola import encolar, entorno  # noqa: F401  (fixture reutilizada)

ORIGEN = "http://127.0.0.1:8765"


@pytest.fixture
def p(entorno):  # noqa: F811
    return panel.Panel(8765, db_path=entorno, token="tok")


@pytest.mark.parametrize("host,ok", [
    ("127.0.0.1:8765", True), ("localhost:8765", True), ("[::1]:8765", True),
    ("LOCALHOST:8765", True), ("127.0.0.1", False), ("127.0.0.1:9999", False),
    ("evil.com:8765", False), ("127.0.0.1.evil.com:8765", False), (None, False),
])
def test_host_local(host, ok):
    assert panel.host_local(host, 8765) is ok


def test_inicio_muestra_caption_imagenes_y_escapa_html(p, entorno):  # noqa: F811
    encolar(entorno, "k1", titulo="<script>x</script>")
    cuerpo = p.inicio().cuerpo.decode()
    assert "&lt;script&gt;" in cuerpo and "<script>x" not in cuerpo
    assert "/img/1/slide_1.png" in cuerpo and "Caption revisado" in cuerpo
    assert "name='csrf' value='tok'" in cuerpo


def test_aprobar_exige_origen_y_csrf(p, entorno):  # noqa: F811
    encolar(entorno, "k1")
    assert p.accion("/aprobar/1", "csrf=tok", "http://evil.com").estado == 403
    assert p.accion("/aprobar/1", "csrf=otro", ORIGEN).estado == 403
    assert p.accion("/aprobar/1", "csrf=tok", None).estado == 403
    assert cola.obtener(1, entorno)["estado"] == "pendiente_revision"
    r = p.accion("/aprobar/1", "csrf=tok", ORIGEN)
    assert r.estado == 200 and "aprobada para" in r.cuerpo.decode()
    assert cola.obtener(1, entorno)["estado"] == "aprobada"


def test_rechazar_requiere_motivo(p, entorno):  # noqa: F811
    encolar(entorno, "k1")
    assert p.accion("/rechazar/1", "csrf=tok", ORIGEN).estado == 400
    assert p.accion("/rechazar/1", "csrf=tok&motivo=Muy+t%C3%A9cnica", ORIGEN).estado == 200
    item = cola.obtener(1, entorno)
    assert item["estado"] == "rechazada" and item["motivo"] == "Muy técnica"


def test_imagen_solo_las_del_manifiesto(p, entorno):  # noqa: F811
    carpeta = cola.ruta_paquete(encolar(entorno, "k1"))
    (carpeta / "secreto.txt").write_text("x")
    assert p.imagen("1", "slide_1.png").estado == 200
    assert p.imagen("1", "slide_1.png").tipo == "image/png"
    for ident, nombre in [("1", "secreto.txt"), ("1", "../../test.sqlite3"),
                          ("1", "caption.txt"), ("x", "slide_1.png"), ("9", "slide_1.png")]:
        assert p.imagen(ident, nombre).estado == 404


def test_servidor_rechaza_host_ajeno(p, entorno):  # noqa: F811
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), panel.crear_manejador(p))
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        con = HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=5)
        con.request("GET", "/", headers={"Host": "evil.com:8765"})
        assert con.getresponse().status == 421
        con = HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=5)
        con.request("GET", "/", headers={"Host": "127.0.0.1:8765"})
        r = con.getresponse()
        assert r.status == 200 and r.getheader("X-Frame-Options") == "DENY"
    finally:
        servidor.shutdown()
        servidor.server_close()
