"""Utilidades para la Graph API de Meta: errores tipados y vigilancia del token.

Nunca se registra ni se devuelve el token. Las excepciones de `requests` pueden
incluir la URL completa, por eso aquí solo se registra su tipo.

Uso por línea de comandos (no publica nada):

    python -m app.meta_graph check-token

Códigos de salida: 0 válido, 1 aviso (caduca pronto o faltan permisos),
2 inválido o caducado, 3 no se pudo comprobar.
"""

import argparse
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone

import requests

from app import config

logger = logging.getLogger(__name__)

PERMISOS_PUBLICACION = frozenset({"instagram_basic", "instagram_content_publish"})
PERMISO_METRICAS = "instagram_manage_insights"
CODIGOS_TOKEN = {102, 190}
CODIGOS_LIMITE = {4, 17, 32, 613}


class MetaError(Exception):
    """Error devuelto por la Graph API, sin datos sensibles."""

    def __init__(self, mensaje, *, code=None, subcode=None, tipo=None,
                 fbtrace_id=None, http_status=None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.code = code
        self.subcode = subcode
        self.tipo = tipo
        self.fbtrace_id = fbtrace_id
        self.http_status = http_status

    @property
    def token_invalido(self) -> bool:
        return self.code in CODIGOS_TOKEN

    @property
    def limite_de_uso(self) -> bool:
        return self.code in CODIGOS_LIMITE

    def resumen(self) -> str:
        partes = [f"HTTP {self.http_status}" if self.http_status else None,
                  f"code={self.code}" if self.code is not None else None,
                  f"subcode={self.subcode}" if self.subcode is not None else None,
                  f"type={self.tipo}" if self.tipo else None,
                  f"fbtrace_id={self.fbtrace_id}" if self.fbtrace_id else None]
        detalle = ", ".join(p for p in partes if p)
        return f"{self.mensaje} ({detalle})" if detalle else self.mensaje


def leer_respuesta(response) -> dict:
    """Devuelve el JSON de una respuesta correcta o lanza MetaError con el detalle de Meta."""
    status = getattr(response, "status_code", None)
    try:
        datos = response.json()
    except ValueError:
        datos = None

    error = datos.get("error") if isinstance(datos, dict) else None
    if isinstance(error, dict):
        raise MetaError(
            str(error.get("message") or "Error de Meta sin mensaje"),
            code=error.get("code"),
            subcode=error.get("error_subcode"),
            tipo=error.get("type"),
            fbtrace_id=error.get("fbtrace_id"),
            http_status=status,
        )
    if status is not None and status >= 400:
        raise MetaError("Respuesta HTTP de error sin cuerpo JSON de Meta", http_status=status)
    if not isinstance(datos, dict):
        raise MetaError("Respuesta de Meta no es un objeto JSON", http_status=status)
    return datos


# ------------------------------------------------------------------ token ---
@dataclass
class EstadoToken:
    valido: bool
    expira_en: datetime | None = None
    dias_restantes: int | None = None
    permisos_faltantes: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def codigo_salida(self) -> int:
        if not self.valido:
            return 2
        return 1 if self.avisos else 0


def evaluar_token(datos: dict, *, ahora: datetime | None = None,
                  dias_aviso: int | None = None) -> EstadoToken:
    """Interpreta el `data` de /debug_token sin hacer llamadas de red."""
    ahora = ahora or datetime.now(timezone.utc)
    dias_aviso = config.META_TOKEN_AVISO_DIAS if dias_aviso is None else dias_aviso
    estado = EstadoToken(valido=bool(datos.get("is_valid")))
    if not estado.valido:
        estado.avisos.append("El token no es válido o fue revocado")
        return estado

    expira = datos.get("expires_at") or 0
    if expira:  # 0 significa que no caduca (p. ej. token de página permanente)
        estado.expira_en = datetime.fromtimestamp(int(expira), timezone.utc)
        estado.dias_restantes = (estado.expira_en - ahora).days
        if estado.expira_en <= ahora:
            estado.valido = False
            estado.avisos.append("El token ya caducó")
            return estado
        if estado.dias_restantes <= dias_aviso:
            estado.avisos.append(
                f"El token caduca en {estado.dias_restantes} días "
                f"({estado.expira_en:%Y-%m-%d}); renuévalo"
            )

    permisos = set(datos.get("scopes") or [])
    estado.permisos_faltantes = sorted(PERMISOS_PUBLICACION - permisos)
    if estado.permisos_faltantes:
        estado.avisos.append("Faltan permisos: " + ", ".join(estado.permisos_faltantes))
    if config.METRICAS_ACTIVAS and PERMISO_METRICAS not in permisos:
        estado.avisos.append(f"METRICAS_ACTIVAS=true pero falta el permiso {PERMISO_METRICAS}")
    return estado


def revisar_token(session=None, *, token=None, base_url=None) -> EstadoToken:
    """Consulta /debug_token del propio token. Lanza MetaError si Meta responde con error."""
    token = token if token is not None else config.META_ACCESS_TOKEN
    if not token:
        return EstadoToken(valido=False, avisos=["META_ACCESS_TOKEN no está configurado"])
    base_url = base_url or f"https://graph.facebook.com/{config.META_GRAPH_VERSION}"
    session = session or requests.Session()
    response = session.get(
        f"{base_url}/debug_token",
        params={"input_token": token},
        headers={"Authorization": f"Bearer {token}"},
        timeout=config.HTTP_TIMEOUT,
    )
    datos = leer_respuesta(response).get("data") or {}
    return evaluar_token(datos)


def registrar_estado_token(session=None) -> EstadoToken | None:
    """Comprueba el token y lo deja en el log. Nunca lanza: un fallo aquí no detiene el bot."""
    try:
        estado = revisar_token(session)
    except MetaError as exc:
        logger.critical("Meta rechazó la comprobación del token: %s", exc.resumen())
        return EstadoToken(valido=False, avisos=[exc.resumen()])
    except requests.RequestException as exc:
        logger.warning("No se pudo comprobar el token de Meta (%s)", type(exc).__name__)
        return None

    if not estado.valido:
        logger.critical("Token de Meta no utilizable: %s", "; ".join(estado.avisos))
    elif estado.avisos:
        logger.warning("Token de Meta: %s", "; ".join(estado.avisos))
    else:
        logger.info(
            "Token de Meta válido%s",
            f"; caduca el {estado.expira_en:%Y-%m-%d} ({estado.dias_restantes} días)"
            if estado.expira_en else "; sin caducidad",
        )
    return estado


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Utilidades de la Graph API de Meta (sin publicar)")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("check-token", help="Comprueba validez, caducidad y permisos del token")
    parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    estado = registrar_estado_token()
    return 3 if estado is None else estado.codigo_salida


if __name__ == "__main__":
    sys.exit(main())
