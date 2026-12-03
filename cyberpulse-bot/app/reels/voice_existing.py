"""Añade la voz central de CyberPulse a un montaje existente, sin publicarlo."""

import argparse
import json
import logging
import subprocess
from pathlib import Path

from .case_audio import prepare_case_audio
from .render import ffmpeg_exe

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--cues", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--effects", type=Path)
    args = parser.parse_args()
    try:
        from dotenv import load_dotenv
        from moviepy.video.io.ffmpeg_reader import ffmpeg_parse_infos

        load_dotenv(ROOT / ".env")
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        cues = json.loads(args.cues.read_text(encoding="utf-8"))
        profile = json.loads((ROOT / "content/reels/voice-profile.json").read_text(encoding="utf-8"))
        source_info = ffmpeg_parse_infos(str(args.video))
        if abs(source_info["duration"] - cues["total"]) > .1:
            raise ValueError("La duración del guion no coincide con el montaje")
        timeline, audio = prepare_case_audio(
            cues, output, profile["voice"], args.effects,
            provider=profile["provider"], model=profile["model"], style=profile["style"],
        )
        args_ff = [ffmpeg_exe(), "-y", "-v", "error", "-i", str(args.video), "-i", str(audio)]
        if timeline["source"] == timeline["target"]:
            # No re-encoding when narration fits: preserve the supplied video exactly.
            args_ff += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
        else:
            LOGGER.info("Ampliando las escenas necesarias para conservar palabras completas")
            count = len(timeline["source"]) - 1
            filters = [f"[0:v]split={count}" + "".join(f"[s{i}]" for i in range(count))]
            for i in range(count):
                a, b = timeline["source"][i:i+2]
                x, y = timeline["target"][i:i+2]
                filters.append(f"[s{i}]trim=start={a}:end={b},"
                               f"setpts={(y-x)/(b-a):.9f}*(PTS-STARTPTS)[p{i}]")
            filters.append("".join(f"[p{i}]" for i in range(count)) +
                           f"concat=n={count}:v=1:a=0,fps=30,format=yuv420p[v]")
            args_ff += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "1:a:0",
                        "-c:v", "libx264", "-preset", "fast", "-crf", "17"]
        partial = output / "voice.partial.mp4"
        args_ff += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    "-t", str(timeline["duration"]), str(partial)]
        subprocess.run(args_ff, check=True, capture_output=True, timeout=600)
        subprocess.run([ffmpeg_exe(), "-v", "error", "-xerror", "-i", str(partial),
                        "-f", "null", "-"], check=True, capture_output=True, timeout=180)
        info = ffmpeg_parse_infos(str(partial))
        if (info["video_size"] != source_info["video_size"] or not info["audio_found"]
                or abs(info["duration"] - timeline["duration"]) > .15):
            raise ValueError("El video narrado no pasó la verificación")
        final = output / "cyberpulse-llamada-banco-v2-charon.mp4"
        partial.replace(final)
        (output / "verification.json").write_text(json.dumps({
            "timeline": timeline, "voice": profile, "full_decode": True,
            "size": info["video_size"], "duration": info["duration"],
            "audio": info["audio_found"], "codec": info["video_codec_name"],
            "status": "pending_editorial_review",
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        LOGGER.info("Video narrado exportado: %s (%.2f segundos)", final, info["duration"])
    except Exception:
        LOGGER.exception("No se pudo completar la locución; no se publicará contenido")
        raise SystemExit(1) from None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
