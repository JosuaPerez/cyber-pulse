"""Lote educativo de llamada bancaria: reel, carrusel e historias, sin publicar."""

import argparse
import base64
import json
import logging
from pathlib import Path

from .case_audio import prepare_case_audio
from .case_real import render_case

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "content/reels/bank-call"


def prepare_html(output, cues):
    try:
        html = (CONTENT / "template.html").read_text(encoding="utf-8")
        for name in ("space-grotesk-latin-400-normal", "space-grotesk-latin-700-normal",
                     "oswald-latin-700-normal"):
            font = ROOT / "content/reels/target-2013/fonts" / f"{name}.woff2"
            html = html.replace(f"__{name}__", base64.b64encode(font.read_bytes()).decode())
        html = html.replace("__DATA__", json.dumps(cues, ensure_ascii=False).replace("<", "\\u003c"))
        target = output / "preview.html"
        target.write_text(html, encoding="utf-8")
        return target
    except Exception:
        LOGGER.exception("No se pudo preparar la plantilla de llamada bancaria")
        raise


def render_stills(html, output):
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 1080, "height": 1350})
                page.goto(html.as_uri())
                page.wait_for_function("window.READY===true")
                for i in range(4):
                    page.evaluate("i=>poster('carousel',i)", i)
                    page.screenshot(path=str(output / f"carrusel-{i+1}.png"))
                page.set_viewport_size({"width": 1080, "height": 1920})
                for i in range(2):
                    page.evaluate("i=>poster('story',i)", i)
                    page.screenshot(path=str(output / f"historia-{i+1}.png"))
                page.reload()
                page.wait_for_function("window.READY===true")
                for i, time in enumerate((3.9, 7, 12, 18, 25), 1):
                    page.evaluate("t=>render(t)", time)
                    page.screenshot(path=str(output / f"reel-escena-{i}.png"))
                    bounds = page.locator("main").bounding_box()
                    if bounds["y"] < 269 or bounds["y"] + bounds["height"] > 1440:
                        raise ValueError(f"Escena {i}: texto fuera del área segura")
            finally:
                browser.close()
        LOGGER.info("Cuatro slides y dos historias preparadas para revisión")
    except Exception:
        LOGGER.exception("Falló la exportación de las piezas estáticas")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stills-only", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "media/reels/bank-call-charon")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        cues = json.loads((CONTENT / "case.json").read_text(encoding="utf-8"))
        html = prepare_html(output, cues)
        render_stills(html, output)
        for name in ("caption-reel.txt", "caption-carrusel.txt", "fuentes.md"):
            (output / name).write_text((CONTENT / name).read_text(encoding="utf-8"), encoding="utf-8")
        if args.stills_only:
            return
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        profile = json.loads((ROOT / "content/reels/voice-profile.json").read_text(encoding="utf-8"))
        timeline, audio = prepare_case_audio(cues, output, profile["voice"], None,
                                            provider=profile["provider"], model=profile["model"],
                                            style=profile["style"])
        for name, data in (("timing.json", timeline), ("voice-profile.json", profile)):
            (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if not args.prepare_only:
            target = render_case(html, timeline, audio, output)
            target.rename(output / "cyberpulse-llamada-banco-charon.mp4")
            LOGGER.info("Reel exportado, %.2f s; pendiente de revisión editorial", timeline["duration"])
    except Exception:
        LOGGER.exception("Preparación interrumpida; no se publicará contenido")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
