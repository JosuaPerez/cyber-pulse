"""Voz por frase y mezcla de efectos locales, con tiempos compartidos."""

import asyncio
import logging
import subprocess

from app.voz_educativa import DEFAULT_MODEL, DEFAULT_STYLE, ErrorVoz, generar_escenas

from .case_timeline import make_timeline, output_time
from .render import ffmpeg_exe

LOGGER = logging.getLogger(__name__)


def prepare_case_audio(cues, output, voice, effects_path, *, provider="gemini",
                       model=DEFAULT_MODEL, style=DEFAULT_STYLE):
    from moviepy import AudioFileClip

    try:
        async def request():
            for attempt in range(4):
                try:
                    return await asyncio.wait_for(generar_escenas(
                        [s["text"] for s in cues["narration"]], output / "voice-cache",
                        provider=provider, voice=voice, model=model, style=style,
                    ), timeout=600)
                except ErrorVoz as error:
                    if "HTTP 429" not in str(error) or attempt == 3:
                        raise
                    delay = min(30 * (attempt + 1), 60)
                    LOGGER.warning("Cuota temporal de voz: espera %ds; se reutiliza la caché", delay)
                    await asyncio.sleep(delay)

        paths = asyncio.run(request())
        durations = []
        for path in paths:
            with AudioFileClip(str(path)) as clip:
                durations.append(clip.duration)
        timeline = make_timeline(cues, durations)
        # Per-phrase delays preserve words and silence; no time compression.
        args = [ffmpeg_exe(), "-y", "-v", "error"]
        for path in paths:
            args += ["-i", str(path)]
        filters, names = [], []
        for i, line in enumerate(cues["narration"]):
            delay = round((output_time(timeline, line["a"]) + .05) * 1000)
            filters.append(f"[{i}:a]adelay={delay}:all=1[v{i}]")
            names.append(f"[v{i}]")
        filters.append("".join(names) + f"amix=inputs={len(names)}:normalize=0,"
                       f"apad,atrim=duration={timeline['duration']}[voice]")
        if effects_path:
            args += ["-i", str(effects_path)]
            # Stretch only the effects bed by intervals. Voice remains unmodified.
            pieces = len(timeline["source"]) - 1
            filters.append(f"[{len(paths)}:a]asplit={pieces}" +
                           "".join(f"[e{i}]" for i in range(pieces)))
            for i in range(pieces):
                a, b = timeline["source"][i:i+2]
                x, y = timeline["target"][i:i+2]
                rate = (b-a)/(y-x)
                tempos = []
                while rate < .5:
                    tempos.append("atempo=0.5")
                    rate /= .5
                tempos.append(f"atempo={rate:.8f}")
                filters.append(f"[e{i}]atrim=start={a}:end={b},asetpts=PTS-STARTPTS,"
                               + ",".join(tempos) + f",apad,atrim=duration={y-x}[p{i}]")
            filters.append("".join(f"[p{i}]" for i in range(pieces)) +
                           f"concat=n={pieces}:v=0:a=1,volume=0.20[fx]")
            filters.append("[voice][fx]amix=inputs=2:normalize=0:duration=first,"
                           "alimiter=limit=0.89:level=false[mix]")
        else:
            filters.append("[voice]alimiter=limit=0.89:level=false[mix]")
        target = output / "narration.wav"
        subprocess.run(args + ["-filter_complex", ";".join(filters), "-map", "[mix]",
                               "-ar", "48000", "-c:a", "pcm_s16le", str(target)],
                       check=True, capture_output=True, timeout=180)
        LOGGER.info("Voz y efectos preparados: %.2fs, %d frases", timeline["duration"], len(paths))
        return timeline, target
    except Exception:
        LOGGER.exception("Falló la narración del caso real; no se exportará una voz vacía")
        raise
