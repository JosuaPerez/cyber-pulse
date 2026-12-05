import os
from datetime import timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(
        f"La variable {name} debe ser booleana (true/false), no {value!r}."
    )


def _get_positive_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default

    try:
        parsed = int(value)
    except ValueError as exc:
        raise RuntimeError(f"La variable {name} debe ser un entero positivo.") from exc

    if parsed <= 0:
        raise RuntimeError(f"La variable {name} debe ser un entero positivo.")
    return parsed


TEMPLATES_BASE_URL = os.getenv("TEMPLATES_BASE_URL", "http://localhost:5173").rstrip("/")
META_GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v23.0")
META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN")
IG_USER_ID = os.getenv("IG_USER_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
GEMINI_FALLBACK_MODELS = tuple(dict.fromkeys(
    modelo.strip().removeprefix("models/")
    for modelo in os.getenv("GEMINI_FALLBACK_MODELS", "").split(",") if modelo.strip()
))
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME")
R2_PUBLIC_BASE_URL = os.getenv("R2_PUBLIC_BASE_URL", "").rstrip("/")
_R2_ACCOUNT_ID_HOST = (R2_ACCOUNT_ID or "").removeprefix("https://").removeprefix("http://")
_R2_ACCOUNT_ID_HOST = _R2_ACCOUNT_ID_HOST.split(".r2.", 1)[0]
R2_ENDPOINT_URL = f"https://{_R2_ACCOUNT_ID_HOST}.r2.cloudflarestorage.com"

DRY_RUN = _get_bool("DRY_RUN", True)
PUBLICAR_EN_X = _get_bool("PUBLICAR_EN_X", False)


def _get_alert_variant() -> str:
    value = os.getenv("ALERTAS_VARIANTE", "clasica").strip().lower()
    if value not in {"clasica", "clara", "editorial", "nocturna"}:
        raise RuntimeError(
            "ALERTAS_VARIANTE debe ser clasica, clara (opción A), editorial o nocturna "
            "(clara con la identidad azul noche y cian)."
        )
    return value


ALERTAS_VARIANTE = _get_alert_variant()


def _get_ia_proveedor() -> str:
    value = os.getenv("IA_PROVEEDOR", "gemini").strip().lower()
    if value not in {"gemini", "claude_code"}:
        raise RuntimeError("IA_PROVEEDOR debe ser gemini o claude_code.")
    return value


# gemini: el bot llama a la API de Gemini.
# claude_code: el bot deja solicitudes en data/borradores y Claude Code escribe
# las respuestas (incluido en la suscripción); el bot valida, renderiza y publica.
IA_PROVEEDOR = _get_ia_proveedor()

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media"))
IMAGENES_DIR = MEDIA_DIR / "imagenes"
HISTORIAL_DB = Path(os.getenv("HISTORIAL_DB", str(DATA_DIR / "cyberpulse.sqlite3")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
IMAGENES_DIR.mkdir(parents=True, exist_ok=True)
HISTORIAL_DB.parent.mkdir(parents=True, exist_ok=True)

HTTP_TIMEOUT = _get_positive_int("HTTP_TIMEOUT", 15)
RSS_MAX_BYTES = _get_positive_int("RSS_MAX_BYTES", 2_000_000)
ARTICULO_MAX_BYTES = _get_positive_int("ARTICULO_MAX_BYTES", 5_000_000)
HTTP_MAX_REDIRECCIONES = _get_positive_int("HTTP_MAX_REDIRECCIONES", 3)
META_POLL_INTERVAL = _get_positive_int("META_POLL_INTERVAL", 3)
META_POLL_TIMEOUT = _get_positive_int("META_POLL_TIMEOUT", 90)
META_TOKEN_AVISO_DIAS = _get_positive_int("META_TOKEN_AVISO_DIAS", 30)
# Requiere el permiso instagram_manage_insights en el token (ver docs/metricas.md).
METRICAS_ACTIVAS = _get_bool("METRICAS_ACTIVAS", False)
EJECUCIONES_CONSERVADAS = _get_positive_int("EJECUCIONES_CONSERVADAS", 20)
BORRADORES_DIR = Path(os.getenv("BORRADORES_DIR", str(DATA_DIR / "borradores")))
# Solicitudes abiertas a la vez (cada una es una noticia reservada).
BORRADORES_MAX_PENDIENTES = _get_positive_int("BORRADORES_MAX_PENDIENTES", 3)
# Tiempo que una noticia espera su borrador antes de liberarse con un fallo.
BORRADORES_PLAZO_SEGUNDOS = _get_positive_int("BORRADORES_PLAZO_SEGUNDOS", 2 * 24 * 3600)
def _get_modo_publicacion() -> str:
    value = os.getenv("MODO_PUBLICACION", "revision").strip().lower()
    if value not in {"revision", "auto"}:
        raise RuntimeError("MODO_PUBLICACION debe ser revision o auto.")
    return value


def _get_franjas() -> tuple[tuple[int, int], ...]:
    """FRANJAS_PUBLICACION="12:00,19:00" -> ((12, 0), (19, 0)), ordenadas y sin repetir."""
    texto = os.getenv("FRANJAS_PUBLICACION", "19:00")
    franjas = set()
    for parte in texto.split(","):
        parte = parte.strip()
        if not parte:
            continue
        try:
            hora, minuto = (int(x) for x in parte.split(":"))
        except ValueError as exc:
            raise RuntimeError(f"Franja inválida en FRANJAS_PUBLICACION: {parte!r} (usa HH:MM)") from exc
        if not (0 <= hora < 24 and 0 <= minuto < 60):
            raise RuntimeError(f"Franja fuera de rango en FRANJAS_PUBLICACION: {parte!r}")
        franjas.add((hora, minuto))
    if not franjas:
        raise RuntimeError("FRANJAS_PUBLICACION necesita al menos una franja HH:MM.")
    return tuple(sorted(franjas))


_DIAS_SEMANA = {"lun": 0, "mar": 1, "mie": 2, "mié": 2, "jue": 3, "vie": 4, "sab": 5, "sáb": 5, "dom": 6}


def _get_franjas_reels() -> tuple[tuple[int, int, int], ...]:
    """FRANJAS_REELS="mar 12:00,jue 12:00" -> ((1, 12, 0), (3, 12, 0)): (día ISO-1, hora, minuto)."""
    texto = os.getenv("FRANJAS_REELS", "mar 12:00,jue 12:00")
    franjas = set()
    for parte in texto.split(","):
        parte = parte.strip().lower()
        if not parte:
            continue
        try:
            dia, hora_txt = parte.split()
            hora, minuto = (int(x) for x in hora_txt.split(":"))
            franjas.add((_DIAS_SEMANA[dia[:3]], hora, minuto))
        except (ValueError, KeyError) as exc:
            raise RuntimeError(f"Franja inválida en FRANJAS_REELS: {parte!r} (usa «mar 12:00»)") from exc
        if not (0 <= hora < 24 and 0 <= minuto < 60):
            raise RuntimeError(f"Franja fuera de rango en FRANJAS_REELS: {parte!r}")
    if not franjas:
        raise RuntimeError("FRANJAS_REELS necesita al menos una franja «día HH:MM».")
    return tuple(sorted(franjas))


def _get_zona_horaria() -> timezone:
    """Desfase fijo ±HH:MM (sin base de datos de zonas horarias, que falta en Windows)."""
    texto = os.getenv("ZONA_HORARIA_PUBLICACION", "-05:00").strip()
    try:
        signo = -1 if texto.startswith("-") else 1
        horas, minutos = (int(x) for x in texto.lstrip("+-").split(":"))
        desfase = timedelta(hours=horas, minutes=minutos)
        if desfase > timedelta(hours=14):
            raise ValueError
    except ValueError as exc:
        raise RuntimeError("ZONA_HORARIA_PUBLICACION debe tener el formato ±HH:MM, p. ej. -05:00.") from exc
    return timezone(signo * desfase)


# revision: todo espera `python -m app.cola aprobar <id>`.
# auto: lo validado se programa solo, salvo temas repetidos (esos esperan revisión).
MODO_PUBLICACION = _get_modo_publicacion()
FRANJAS_PUBLICACION = _get_franjas()
ZONA_HORARIA_PUBLICACION = _get_zona_horaria()
TOPE_DIARIO_PUBLICACIONES = _get_positive_int("TOPE_DIARIO_PUBLICACIONES", 1)
# Una alerta que comparte CVE, organización o nombre con otra de estos días pide revisión.
VENTANA_TEMA_REPETIDO_DIAS = _get_positive_int("VENTANA_TEMA_REPETIDO_DIAS", 7)
# Si el bot estuvo parado y la franja pasó hace más de esto, se reprograma en vez de publicar a deshora.
RETRASO_MAXIMO_FRANJA_MINUTOS = _get_positive_int("RETRASO_MAXIMO_FRANJA_MINUTOS", 120)
# Reels educativos: el bot pide guiones a Claude Code, renderiza con edge-tts y los
# encola (siempre con revisión) en sus propias franjas semanales.
REELS_ACTIVOS = _get_bool("REELS_ACTIVOS", True)
FRANJAS_REELS = _get_franjas_reels()
# Meta tarda más en procesar un vídeo que una imagen.
META_REEL_POLL_TIMEOUT = _get_positive_int("META_REEL_POLL_TIMEOUT", 600)

def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise RuntimeError(f"La variable {name} debe ser un entero.") from exc


# Puntuación mínima del ranking (app/ranking.py) para elegir una noticia. Por debajo
# se espera al siguiente ciclo en lugar de redactar algo poco útil para el público.
RANKING_PUNTUACION_MINIMA = _get_int("RANKING_PUNTUACION_MINIMA", 1)

INTERVALO_CICLO_SEGUNDOS = _get_positive_int("INTERVALO_CICLO_SEGUNDOS", 900)
MAX_INTENTOS_PUBLICACION = _get_positive_int("MAX_INTENTOS_PUBLICACION", 3)
REINTENTO_BASE_SEGUNDOS = _get_positive_int("REINTENTO_BASE_SEGUNDOS", 300)
RESERVA_PUBLICACION_SEGUNDOS = _get_positive_int(
    "RESERVA_PUBLICACION_SEGUNDOS", 1800
)


def validar_config_publicacion() -> None:
    """Valida las credenciales necesarias para el modo de ejecucion seleccionado."""
    if IA_PROVEEDOR == "gemini" and not GEMINI_API_KEY:
        raise RuntimeError("Falta la variable obligatoria GEMINI_API_KEY.")

    if not DRY_RUN:
        missing = [
            name
            for name, value in {
                "META_ACCESS_TOKEN": META_ACCESS_TOKEN,
                "IG_USER_ID": IG_USER_ID,
                "R2_ACCOUNT_ID": R2_ACCOUNT_ID,
                "R2_ACCESS_KEY_ID": R2_ACCESS_KEY_ID,
                "R2_SECRET_ACCESS_KEY": R2_SECRET_ACCESS_KEY,
                "R2_BUCKET_NAME": R2_BUCKET_NAME,
                "R2_PUBLIC_BASE_URL": R2_PUBLIC_BASE_URL,
            }.items()
            if not value
        ]
        if missing:
            variables = ", ".join(missing)
            raise RuntimeError(
                f"Faltan credenciales de publicacion con DRY_RUN=false: {variables}."
            )
