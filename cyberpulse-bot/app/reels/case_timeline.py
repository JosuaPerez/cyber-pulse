"""Mapeo reversible: amplía ventanas de locución sin cortar voz ni animaciones."""

import logging
import math

import numpy as np

LOGGER = logging.getLogger(__name__)


def make_timeline(cues, durations):
    try:
        lines = cues["narration"]
        if len(lines) != len(durations):
            raise ValueError("Cada frase debe tener una duración de voz")
        source, target = [0.0], [0.0]
        previous = 0.0
        for line, duration in zip(lines, durations, strict=True):
            a, b = line["a"], line["b"]
            if (not 0 <= previous <= a < b <= cues["total"]
                    or not math.isfinite(duration) or duration <= 0):
                raise ValueError("Ventana de voz inválida o solapada")
            if a > source[-1]:
                target.append(target[-1] + a - source[-1])
                source.append(a)
            span = max(b - a, duration + .2)
            if span > b - a:
                LOGGER.info("Ampliando frase %.1f–%.1f: %.2fs → %.2fs", a, b, b-a, span)
            target.append(target[-1] + span)
            source.append(b)
            previous = b
        if source[-1] < cues["total"]:
            target.append(target[-1] + cues["total"] - source[-1])
            source.append(cues["total"])
        return {"source": source, "target": target, "duration": target[-1]}
    except Exception:
        LOGGER.exception("No se pudo construir la sincronización del caso real")
        raise


def output_time(timeline, source_time):
    return float(np.interp(source_time, timeline["source"], timeline["target"]))


def visual_time(timeline, time):
    return float(np.interp(time, timeline["target"], timeline["source"]))
