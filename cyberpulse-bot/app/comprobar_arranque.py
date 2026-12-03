"""Comprueba configuración, almacenamiento, Chromium y plantillas sin publicar."""

import logging
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from app import config

logger = logging.getLogger(__name__)


def comprobar_arranque():
    try:
        config.validar_config_publicacion()
        logger.info("Modo configurado: %s", "revisión DRY_RUN" if config.DRY_RUN else "publicación real")
        for carpeta in (config.DATA_DIR, config.MEDIA_DIR, config.IMAGENES_DIR,
                        config.HISTORIAL_DB.parent):
            with tempfile.TemporaryFile(dir=carpeta) as archivo:
                archivo.write(b"cyberpulse-check")
        with sync_playwright() as playwright:
            if not Path(playwright.chromium.executable_path).is_file():
                raise RuntimeError("Falta Chromium de Playwright")
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page()
                response = page.goto(config.TEMPLATES_BASE_URL, timeout=30_000)
                if response is None or response.status != 200:
                    raise RuntimeError("Las plantillas no responden con HTTP 200")
                page.locator("#root").wait_for(state="visible", timeout=15_000)
            finally:
                browser.close()
        logger.info("Comprobación local completada. Credenciales externas pendientes de verificar.")
    except Exception:
        logger.exception("Comprobación de arranque fallida")
        raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    comprobar_arranque()
