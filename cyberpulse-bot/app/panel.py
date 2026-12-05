"""Panel local de revisión de la cola: ver carruseles y captions, aprobar o rechazar.

Solo para localhost:
- Por defecto escucha en 127.0.0.1.
- Dentro de Docker escucha en 0.0.0.0, pero docker-compose publica el puerto
  únicamente en 127.0.0.1 del anfitrión.
- Rechaza cabeceras Host ajenas (protege contra DNS rebinding).
- Las acciones exigen un token CSRF aleatorio por proceso y un Origin local.

    python -m app.panel [--host 127.0.0.1] [--puerto 8765]
    docker compose exec bot-python python -m app.panel --host 0.0.0.0
"""

import argparse
import html
import logging
import mimetypes
import secrets

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app import cola, config

logger = logging.getLogger(__name__)

HOSTS_LOCALES = {"127.0.0.1", "localhost", "[::1]"}
MAX_CUERPO = 4096


class Respuesta:
    def __init__(self, estado: int, cuerpo: bytes = b"", tipo: str = "text/html; charset=utf-8",
                 cabeceras: dict | None = None):
        self.estado, self.cuerpo, self.tipo = estado, cuerpo, tipo
        self.cabeceras = cabeceras or {}


def host_local(host: str | None, puerto: int) -> bool:
    """True solo para «nombre_local:puerto» exacto, p. ej. 127.0.0.1:8765 o [::1]:8765."""
    if not host:
        return False
    if host.startswith("["):
        nombre, _, resto = host.partition("]")
        nombre, puerto_txt = nombre + "]", resto.removeprefix(":")
    else:
        nombre, _, puerto_txt = host.partition(":")
    return nombre.lower() in HOSTS_LOCALES and puerto_txt == str(puerto)


def origen_local(origin: str | None, puerto: int) -> bool:
    if not origin:
        return False
    partes = urlsplit(origin)
    return partes.scheme == "http" and host_local(partes.netloc, puerto)


def _hora_local(valor: str | None) -> str:
    instante = cola._leer_sql(valor)
    if not instante:
        return ""
    return instante.astimezone(config.ZONA_HORARIA_PUBLICACION).strftime("%Y-%m-%d %H:%M")


def _imagenes(item: dict) -> list[str]:
    try:
        rutas, _, _ = cola.cargar_paquete(item)
    except (OSError, ValueError, KeyError):
        return []
    return [r.name for r in rutas]


def _caption(item: dict) -> str:
    try:
        return (cola.ruta_paquete(item) / "caption.txt").read_text(encoding="utf-8")
    except OSError:
        return "(caption no disponible)"


ESTILO = """
body{font-family:system-ui,sans-serif;background:#080f20;color:#e6edf7;margin:0;padding:24px}
h1{color:#55dce5;font-size:22px}
.item{background:#0f1a33;border:1px solid #1e2d52;border-radius:10px;padding:16px;margin:0 0 20px}
.meta{color:#9fb0cf;font-size:13px}
.chip{display:inline-block;padding:2px 8px;border-radius:99px;background:#1e2d52;margin-right:6px}
.aviso{color:#ffcf5c}
.fila{display:flex;gap:8px;overflow-x:auto;margin:12px 0}
.fila img,.fila video{height:320px;border-radius:6px}
pre{white-space:pre-wrap;background:#0a1328;padding:10px;border-radius:6px}
button{background:#55dce5;color:#080f20;border:0;padding:8px 14px;border-radius:6px;font-weight:600;cursor:pointer}
button.rechazar{background:#3a2030;color:#ffb3c1}
input[type=text]{width:320px;padding:7px;border-radius:6px;border:1px solid #1e2d52;background:#0a1328;color:#e6edf7}
form{display:inline-block;margin-right:12px}
"""


class Panel:
    def __init__(self, puerto: int, db_path=None, token: str | None = None):
        self.puerto = puerto
        self.db_path = db_path
        self.token = token or secrets.token_urlsafe(24)

    # ------------------------------------------------------------- páginas ---
    def inicio(self, mensaje: str = "") -> Respuesta:
        items = cola.listar(db_path=self.db_path)
        e = html.escape
        partes = [f"<!doctype html><html lang='es'><head><meta charset='utf-8'><title>Cola CyberPulse</title>"
                  f"<style>{ESTILO}</style></head><body><h1>Cola de publicación</h1>"]
        if mensaje:
            partes.append(f"<p class='aviso'>{e(mensaje)}</p>")
        if not items:
            partes.append("<p>No hay elementos abiertos.</p>")
        for item in items:
            ident = int(item["id"])
            partes.append("<div class='item'>")
            partes.append(f"<h2>#{ident} · {e(item['titulo'])}</h2><p class='meta'>"
                          f"<span class='chip'>{e(item['estado'])}</span>"
                          f"<span class='chip'>{e('reel' if item.get('tipo') == 'reel' else item.get('severidad') or '')}</span>")
            if item.get("programada_para"):
                partes.append(f"programada para {e(_hora_local(item['programada_para']))}")
            partes.append("</p>")
            if item.get("aviso"):
                partes.append(f"<p class='aviso'>⚠ {e(item['aviso'])}</p>")
            if item.get("motivo"):
                partes.append(f"<p class='meta'>Motivo: {e(item['motivo'])}</p>")
            partes.append("<div class='fila'>")
            for nombre in _imagenes(item):
                if nombre.endswith(".mp4"):
                    partes.append(f"<video controls preload='metadata' src='/img/{ident}/{e(nombre)}'></video>")
                else:
                    partes.append(f"<img loading='lazy' alt='' src='/img/{ident}/{e(nombre)}'>")
            partes.append(f"</div><pre>{e(_caption(item))}</pre>")
            if item["estado"] == "pendiente_revision":
                partes.append(self._formulario(ident, "aprobar", "Aprobar"))
            if item["estado"] in ("pendiente_revision", "aprobada", "fallida"):
                partes.append(self._formulario(ident, "rechazar", "Rechazar", motivo=True))
            partes.append("</div>")
        partes.append("</body></html>")
        return Respuesta(200, "".join(partes).encode("utf-8"))

    def _formulario(self, ident: int, accion: str, texto: str, motivo: bool = False) -> str:
        campo = ("<input type='text' name='motivo' required maxlength='200' "
                 "placeholder='Motivo del rechazo'> ") if motivo else ""
        clase = " class='rechazar'" if accion == "rechazar" else ""
        return (f"<form method='post' action='/{accion}/{ident}'>"
                f"<input type='hidden' name='csrf' value='{html.escape(self.token)}'>"
                f"{campo}<button{clase}>{texto}</button></form>")

    def imagen(self, ident: str, nombre: str) -> Respuesta:
        if not ident.isdigit():
            return Respuesta(404)
        item = cola.obtener(int(ident), self.db_path)
        if not item or nombre not in _imagenes(item):
            return Respuesta(404)
        ruta: Path = cola.ruta_paquete(item) / nombre
        tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        return Respuesta(200, ruta.read_bytes(), tipo)

    # ------------------------------------------------------------- acciones ---
    def accion(self, ruta: str, cuerpo: str, origin: str | None) -> Respuesta:
        if not origen_local(origin, self.puerto):
            return Respuesta(403, b"Origen no permitido")
        campos = parse_qs(cuerpo, max_num_fields=5)
        if not secrets.compare_digest((campos.get("csrf") or [""])[0], self.token):
            return Respuesta(403, b"Token CSRF no valido")
        _, accion, ident = (ruta.split("/") + ["", ""])[:3]
        if not ident.isdigit():
            return Respuesta(404)
        ident = int(ident)
        if accion == "aprobar":
            instante = cola.aprobar(ident, db_path=self.db_path)
            mensaje = (f"#{ident} aprobada para {instante.astimezone(config.ZONA_HORARIA_PUBLICACION):%Y-%m-%d %H:%M}"
                       if instante else f"#{ident} no estaba pendiente de revisión")
        elif accion == "rechazar":
            motivo = (campos.get("motivo") or [""])[0].strip()[:200]
            if not motivo:
                return Respuesta(400, b"Falta el motivo")
            ok = cola.rechazar(ident, motivo, db_path=self.db_path)
            mensaje = f"#{ident} rechazada" if ok else f"#{ident} no se puede rechazar en su estado"
        else:
            return Respuesta(404)
        logger.info("Panel: %s", mensaje)
        return self.inicio(mensaje)


def crear_manejador(panel: Panel):
    class Manejador(BaseHTTPRequestHandler):
        def _enviar(self, r: Respuesta):
            self.send_response(r.estado)
            self.send_header("Content-Type", r.tipo)
            self.send_header("Content-Length", str(len(r.cuerpo)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; form-action 'self'")
            self.send_header("Cache-Control", "no-store")
            for clave, valor in r.cabeceras.items():
                self.send_header(clave, valor)
            self.end_headers()
            self.wfile.write(r.cuerpo)

        def _host_ok(self) -> bool:
            if host_local(self.headers.get("Host"), panel.puerto):
                return True
            self._enviar(Respuesta(421, b"Host no permitido"))
            return False

        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return
            ruta = urlsplit(self.path).path
            if ruta == "/":
                self._enviar(panel.inicio())
            elif ruta.startswith("/img/"):
                _, _, ident, nombre = (ruta.split("/", 3) + [""])[:4]
                self._enviar(panel.imagen(ident, nombre))
            else:
                self._enviar(Respuesta(404))

        def do_POST(self):  # noqa: N802
            if not self._host_ok():
                return
            largo = int(self.headers.get("Content-Length") or 0)
            if largo > MAX_CUERPO:
                self._enviar(Respuesta(413))
                return
            cuerpo = self.rfile.read(largo).decode("utf-8", "replace")
            self._enviar(panel.accion(urlsplit(self.path).path, cuerpo, self.headers.get("Origin")))

        def log_message(self, formato, *args):
            logger.debug("panel: " + formato, *args)

    return Manejador


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Panel local de revisión de la cola")
    parser.add_argument("--host", default="127.0.0.1",
                        help="0.0.0.0 solo dentro de Docker (el puerto se publica en 127.0.0.1)")
    parser.add_argument("--puerto", type=int, default=8765)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    panel = Panel(args.puerto)
    servidor = ThreadingHTTPServer((args.host, args.puerto), crear_manejador(panel))
    print(f"Panel en http://127.0.0.1:{args.puerto}/  (Ctrl+C para salir)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
