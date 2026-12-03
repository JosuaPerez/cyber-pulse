"""Reel narrado de Target: conserva la plantilla suministrada y retima su reloj."""

import argparse
import base64
import json
import logging
import re
import subprocess
from pathlib import Path

from .case_audio import prepare_case_audio
from .case_timeline import output_time, visual_time
from .render import ffmpeg_exe

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "content/reels/target-2013"


def build_html(cues, output):
    try:
        text = (CONTENT / "template.html").read_text(encoding="utf-8")
        def embed(match):
            name = Path(match[1]).name
            data = (CONTENT / "fonts" / name).read_bytes()
            return "url(data:font/woff2;base64," + base64.b64encode(data).decode() + ")"
        text = re.sub(r"url\((node_modules/[^)]+)\)", embed, text)
        text = text.replace("__CUES__", json.dumps(cues, ensure_ascii=False).replace("<", "\\u003c"))
        path = output / "preview.html"
        path.write_text(text, encoding="utf-8")
        return path
    except Exception:
        LOGGER.exception("No se pudo preparar la plantilla del caso real")
        raise


def render_case(html, timeline, audio, output):
    from playwright.sync_api import sync_playwright

    process = None
    try:
        duration = timeline["duration"]
        frames = round(duration * 30)
        target = output / "cyberpulse-caso-real-01-voz.mp4"
        partial = output / "render.partial.mp4"
        args = [ffmpeg_exe(), "-y", "-v", "error", "-f", "image2pipe", "-vcodec", "mjpeg",
                "-framerate", "30", "-i", "pipe:0", "-i", str(audio),
                "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "fast",
                "-b:v", "5M", "-minrate", "5M", "-maxrate", "5M", "-bufsize", "10M",
                "-x264-params", "nal-hrd=cbr:filler=1", "-vf",
                "scale=in_range=full:out_range=tv,format=yuv420p", "-color_range", "tv",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                "-t", str(frames/30), str(partial)]
        with (output / "ffmpeg.log").open("wb") as errors, sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport={"width":1080,"height":1920}, device_scale_factor=1)
                page.goto(html.as_uri())
                page.wait_for_function("window.READY===true")
                page.evaluate("render(3.9)")
                page.screenshot(path=str(output / "portada_1080x1920.png"))
                process = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=errors)
                for i in range(frames):
                    t = visual_time(timeline, i/30)
                    page.evaluate("t=>render(t)", t)
                    process.stdin.write(page.screenshot(type="jpeg", quality=97))
                    if i % 300 == 0:
                        LOGGER.info("Render: %d/%d fotogramas", i, frames)
                process.stdin.close()
                if process.wait(timeout=180):
                    raise RuntimeError("Falló FFmpeg; consulta ffmpeg.log")
            finally:
                browser.close()
        # Full decode catches incomplete exports before promoting the file.
        subprocess.run([ffmpeg_exe(), "-v", "error", "-xerror", "-i", str(partial),
                        "-f", "null", "-"], check=True, capture_output=True, timeout=180)
        from moviepy.video.io.ffmpeg_reader import ffmpeg_parse_infos
        info = ffmpeg_parse_infos(str(partial))
        if (info["video_size"] != [1080,1920] or not info["audio_found"]
                or info["video_codec_name"] != "h264"
                or info["video_fps"] != 30 or info["video_bitrate"] < 4000
                or abs(info["duration"]-duration) > .15):
            raise ValueError("Exportación fuera del contrato del caso real")
        metadata = partial.read_bytes()
        if metadata.find(b"moov") > metadata.find(b"mdat"):
            raise ValueError("El archivo no tiene faststart")
        partial.replace(target)
        (output / "verification.json").write_text(json.dumps({
            "width":1080,"height":1920,"fps":30,"duration":info["duration"],
            "codec":"h264","audio":True,"faststart":True,"full_decode":True,
            "video_bitrate_kbps":info["video_bitrate"],
            "status":"pending_editorial_review",
        }, indent=2), encoding="utf-8")
        return target
    except Exception:
        LOGGER.exception("No se pudo exportar el caso real narrado")
        raise
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "media/reels/target-2013-charon")
    parser.add_argument("--effects-video", type=Path, help="MP4 local original: solo reutiliza sus efectos")
    parser.add_argument("--voice", help="Modificación explícita de la voz del perfil")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        profile = json.loads((ROOT / "content/reels/voice-profile.json").read_text(encoding="utf-8"))
        if args.voice:
            profile["voice"] = args.voice
        if profile["provider"] != "gemini" or not profile["voice"]:
            raise ValueError("El perfil aprobado requiere Gemini y una voz explícita")
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        LOGGER.info("Perfil de narración: %s / %s / %s", profile["provider"],
                    profile["voice"], profile["model"])
        cues = json.loads((CONTENT / "case.json").read_text(encoding="utf-8"))
        (output / "caption.txt").write_text(
            (CONTENT / "caption.txt").read_text(encoding="utf-8"), encoding="utf-8")
        effects = None
        if args.effects_video:
            effects = output / "original-effects.wav"
            subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i",
                            str(args.effects_video.resolve()), "-vn", "-ar", "48000",
                            "-c:a", "pcm_s16le", str(effects)], check=True,
                           capture_output=True, timeout=60)
        timeline, audio = prepare_case_audio(cues, output, profile["voice"], effects,
                                            provider=profile["provider"], model=profile["model"],
                                            style=profile["style"])
        (output / "voice-profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2),
                                                   encoding="utf-8")
        (output / "timing.json").write_text(json.dumps(timeline, indent=2), encoding="utf-8")
        # Export captions from the exact same timeline as the narration.
        def stamp(t):
            ms = round(t*1000)
            return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
        subs = [f"{i}\n{stamp(output_time(timeline,s['a']))} --> "
                f"{stamp(output_time(timeline,s['b']))}\n{s['text']}\n"
                for i,s in enumerate(cues["narration"],1)]
        (output / "narration.srt").write_text("\n".join(subs), encoding="utf-8")
        html = build_html(cues, output)
        if not args.prepare_only:
            LOGGER.info("Video listo para revisar: %s", render_case(html, timeline, audio, output))
    except Exception:
        LOGGER.exception("La preparación del caso real terminó con error")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
