"""Conserva cada borrador junto a las imágenes que le corresponden."""

import json
import logging
import shutil
from datetime import datetime, timezone

from app import config

logger = logging.getLogger(__name__)


def guardar_revision(datos, rutas, clave):
    carpeta = config.MEDIA_DIR / "revision-alertas" / datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )
    try:
        carpeta.mkdir(parents=True, exist_ok=False)
        nombres = []
        for indice, ruta in enumerate(rutas, 1):
            nombre = f"slide_{indice}.png"
            shutil.copyfile(ruta, carpeta / nombre)
            nombres.append(nombre)
        (carpeta / "analisis.json").write_text(
            json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (carpeta / "caption.txt").write_text(datos.get("caption", ""), encoding="utf-8")
        # Este manifiesto se escribe al final y señala un paquete completo.
        (carpeta / "manifest.json").write_text(json.dumps({
            "clave_historial": clave,
            "estado": "pendiente_revision_humana",
            "imagenes": nombres,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("Borrador conservado para revisión: %s", carpeta)
        return carpeta
    except Exception:
        logger.exception("No se pudo conservar el borrador completo en %s", carpeta)
        raise
