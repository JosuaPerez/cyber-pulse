"""Render aislado del piloto educativo sobre inyección SQL."""

import base64
import json
import logging
from pathlib import Path

from .case_audio import prepare_case_audio
from .case_real import render_case

ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "content/reels/sqli-001"
LOGGER = logging.getLogger(__name__)


def main():
    from dotenv import load_dotenv

    try:
        output = ROOT / "media/reels/sqli-001"
        output.mkdir(parents=True, exist_ok=True)
        cues = json.loads((CONTENT / "case.json").read_text(encoding="utf-8"))
        template = (CONTENT / "template.html").read_text(encoding="utf-8")
        font = ROOT / "content/reels/target-2013/fonts/space-grotesk-latin-700-normal.woff2"
        html = output / "preview.html"
        html.write_text(
            template.replace("__FONT__", base64.b64encode(font.read_bytes()).decode())
            .replace("__CUES__", json.dumps(cues, ensure_ascii=False).replace("<", "\\u003c")),
            encoding="utf-8",
        )
        (output / "caption.txt").write_text(cues["caption"] + "\n", encoding="utf-8")
        load_dotenv(ROOT / ".env")
        profile = json.loads((ROOT / "content/reels/voice-profile.json").read_text(encoding="utf-8"))
        timeline, audio = prepare_case_audio(
            cues, output, profile["voice"], None,
            provider=profile["provider"], model=profile["model"], style=profile["style"],
        )
        if not 30 <= timeline["duration"] <= 40:
            raise ValueError("La locución excede el rango del piloto; revisa el guion.")
        render_case(html, timeline, audio, output).replace(output / "cyberpulse-sqli-001.mp4")
    except Exception:
        LOGGER.exception("No se pudo producir el piloto educativo de inyección SQL")
        raise SystemExit(1) from None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
