"""Ranking determinista de noticias candidatas.

Objetivo editorial: «ciberseguridad para tu día a día». Gana lo que afecta a
personas corrientes (apps, móviles, estafas, cuentas), lo explotado activamente
y lo reciente; pierde la inteligencia de amenazas muy técnica y los productos
de empresa. Las reglas son simples y auditables: cada candidata registra por
qué obtuvo su puntuación.
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field

# Términos de consumo: ES + EN. Suman CONSUMO cada uno (con tope).
TERMINOS_CONSUMO = (
    "whatsapp", "instagram", "facebook", "tiktok", "telegram", "signal", "gmail",
    "outlook", "chrome", "firefox", "safari", "edge", "navegador", "browser",
    "android", "iphone", "ipad", "ios", "macos", "windows", "smartphone", "movil",
    "mobile", "app", "apps", "extension", "router", "wifi", "smart tv", "alexa",
    "amazon", "paypal", "netflix", "spotify", "steam", "banco", "bank", "banking",
    "tarjeta", "card", "bizum", "sms", "smishing", "phishing", "vishing", "estafa",
    # Raíces de más de 6 letras coinciden también como prefijo (suplanta -> suplantan).
    "estafas", "scam", "scams", "fraude", "fraud", "suplanta", "impersonat",
    "contrasena", "password",
    "passwords", "passkey", "cuenta", "cuentas", "account", "accounts", "2fa",
    "verificacion en dos pasos", "datos personales", "personal data", "privacidad",
    "privacy", "actualiza", "actualizar", "update now", "parche", "patch",
    "dgt", "correos", "hacienda", "seguridad social",
)
# Señales de urgencia real.
TERMINOS_EXPLOTACION = (
    "zero-day", "0-day", "zero day", "dia cero", "actively exploited",
    "exploited in the wild", "explotada activamente", "explotacion activa",
    "under active attack", "emergency update", "actualizacion de emergencia",
)
# Inteligencia de amenazas y entornos industriales: poco accionable para el público.
TERMINOS_TECNICOS = (
    # "campaña" no: en español casi siempre es una campaña de estafas, útil para el público.
    "apt", "threat actor", "threat actors", "espionage", "espionaje", "campaign",
    "c2", "command-and-control", "loader", "backdoor", "implant",
    "toolkit", "nation-state", "state-sponsored", "ics", "ot", "scada", "plc",
    "kubernetes", "container", "ci/cd", "supply chain attack", "linux kernel",
    "hypervisor", "active directory", "ldap", "sharepoint server",
)
# Productos de empresa frecuentes en avisos técnicos.
PRODUCTOS_EMPRESA = (
    "fortinet", "fortigate", "cisco", "ivanti", "citrix", "netscaler", "sap", "oracle",
    "vmware", "veeam", "joomla", "drupal", "synology", "qnap", "mitel", "fortra",
    "goanywhere", "moveit", "palo alto", "sonicwall", "juniper", "f5", "jenkins",
    "gitlab", "atlassian", "confluence", "jira", "splunk", "solarwinds", "zimbra",
    "exchange server", "weblogic", "spring", "apache",
)

CONSUMO, CONSUMO_TOPE = 2, 6
EXPLOTACION = 3
TECNICO, TECNICO_TOPE = -2, -6
EMPRESA, EMPRESA_TOPE = -1, -3
CVE_EN_TITULO = 1
FRESCA_24H, FRESCA_72H, ANTIGUA_7D = 2, 1, -4
SIMILITUD_DUPLICADO = 0.6
_CVE = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.IGNORECASE)


@dataclass
class Candidata:
    titulo: str
    clave_historial: str
    link: str = ""
    resumen: str = ""
    feed: str = ""
    peso_fuente: int = 0
    publicada_ts: float | None = None
    puntuacion: int = 0
    motivos: list[str] = field(default_factory=list)

    def como_noticia(self) -> dict:
        return {"title": self.titulo, "summary": self.resumen, "link": self.link,
                "clave_historial": self.clave_historial}


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return " " + " ".join(re.sub(r"[^a-z0-9/+-]+", " ", texto).split()) + " "


def _coincidencias(texto: str, terminos) -> list[str]:
    """Términos cortos como palabra completa; los de más de 6 letras también como raíz.
    Si un término contiene a otro que también coincide (password/passwords), cuenta una vez."""
    hallados = [t for t in terminos if f" {t} " in texto or (len(t) > 6 and f" {t}" in texto)]
    return [t for t in hallados if not any(t != o and o in t for o in hallados)]


def puntuar(c: Candidata, *, ahora: float | None = None) -> Candidata:
    """Calcula la puntuación y deja los motivos para el log."""
    ahora = time.time() if ahora is None else ahora
    titulo = normalizar(c.titulo)
    texto = normalizar(f"{c.titulo} {c.resumen[:600]}")
    puntos, motivos = c.peso_fuente, [f"fuente {c.peso_fuente:+d}"] if c.peso_fuente else []

    consumo = _coincidencias(texto, TERMINOS_CONSUMO)
    if consumo:
        suma = min(CONSUMO * len(consumo), CONSUMO_TOPE)
        puntos += suma
        motivos.append(f"consumo {suma:+d} ({', '.join(consumo[:3])})")
    if _coincidencias(texto, TERMINOS_EXPLOTACION):
        puntos += EXPLOTACION
        motivos.append(f"explotación {EXPLOTACION:+d}")
    tecnico = _coincidencias(titulo, TERMINOS_TECNICOS)
    if tecnico:
        resta = max(TECNICO * len(tecnico), TECNICO_TOPE)
        puntos += resta
        motivos.append(f"técnico {resta:+d} ({', '.join(tecnico[:3])})")
    empresa = _coincidencias(titulo, PRODUCTOS_EMPRESA)
    if empresa:
        resta = max(EMPRESA * len(empresa), EMPRESA_TOPE)
        puntos += resta
        motivos.append(f"empresa {resta:+d} ({', '.join(empresa[:3])})")
    if _CVE.search(c.titulo):
        puntos += CVE_EN_TITULO
        motivos.append(f"CVE {CVE_EN_TITULO:+d}")
    if c.publicada_ts is not None:
        horas = (ahora - c.publicada_ts) / 3600
        if horas <= 24:
            puntos += FRESCA_24H
            motivos.append(f"<24 h {FRESCA_24H:+d}")
        elif horas <= 72:
            puntos += FRESCA_72H
            motivos.append(f"<72 h {FRESCA_72H:+d}")
        elif horas > 24 * 7:
            puntos += ANTIGUA_7D
            motivos.append(f">7 días {ANTIGUA_7D:+d}")
    c.puntuacion, c.motivos = puntos, motivos
    return c


def _tokens(titulo: str) -> set[str]:
    return {t for t in normalizar(titulo).split() if len(t) > 3}


def similitud(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def ordenar(candidatas: list[Candidata], *, ahora: float | None = None) -> list[Candidata]:
    """Puntúa, ordena (estable: a igualdad, el orden de los feeds) y quita duplicados
    entre medios: de una misma historia queda solo la mejor puntuada."""
    puntuadas = sorted((puntuar(c, ahora=ahora) for c in candidatas),
                       key=lambda c: c.puntuacion, reverse=True)
    elegidas: list[Candidata] = []
    for c in puntuadas:
        if any(similitud(c.titulo, e.titulo) >= SIMILITUD_DUPLICADO for e in elegidas):
            continue
        elegidas.append(c)
    return elegidas
