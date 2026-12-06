"""Fondo sonoro de los reels: música generada por código y efectos en los cambios.

Todo se sintetiza aquí, sin pistas de terceros: no hay derechos que gestionar y el mismo
guion siempre suena igual. La mezcla final (voz más clara, música que se aparta cuando
hay voz y volumen normalizado para Instagram) la hace ffmpeg en `filtro_mezcla`.
"""

import wave
from pathlib import Path

import numpy as np

SR = 44100
BPM = 96
# Progresión oscura en La menor: Am – F – C – G, un acorde por compás.
ACORDES = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]
NIVEL_MUSICA = 0.16  # pico de la música antes de la mezcla; la voz manda
NIVEL_EFECTOS = {"corte": 0.22, "impacto": 0.30, "tecla": 0.06, "check": 0.09}


def _hz(nota: int) -> float:
    return 440.0 * 2 ** ((nota - 69) / 12)


def _ruido(n: int, semilla: int) -> np.ndarray:
    return np.random.default_rng(semilla).standard_normal(n)


def _paso_bajo(x: np.ndarray, alfa: np.ndarray | float) -> np.ndarray:
    """Filtro de un polo; alfa puede variar en el tiempo (0 = cerrado, 1 = abierto)."""
    alfa = np.broadcast_to(alfa, x.shape)
    y = np.empty_like(x)
    acumulado = 0.0
    for i, (muestra, a) in enumerate(zip(x, alfa)):
        acumulado += a * (muestra - acumulado)
        y[i] = acumulado
    return y


def musica(duracion: float, semilla: int = 7) -> np.ndarray:
    """Base discreta: pad, bajo, bombo suave y charles. Devuelve (n, 2) en [-1, 1]."""
    n = int(duracion * SR) + 1
    t = np.arange(n) / SR
    pulso = 60 / BPM
    compas = 4 * pulso
    pad = np.zeros(n)
    bajo = np.zeros(n)
    for inicio in np.arange(0, duracion + compas, compas):
        acorde = ACORDES[int(round(inicio / compas)) % len(ACORDES)]
        a, b = int(inicio * SR), min(n, int((inicio + compas) * SR))
        if a >= n:
            break
        local = t[a:b] - inicio
        # Entrada y salida suaves de cada acorde: sin clics entre compases.
        envolvente = np.minimum(1, local / 0.6) * np.minimum(1, (compas - local) / 0.4)
        for nota in acorde:
            f = _hz(nota)
            for desafinado in (-0.12, 0.12):
                pad[a:b] += np.sin(2 * np.pi * f * (1 + desafinado / 100) * local) * envolvente
        raiz = _hz(acorde[0] - 24)
        for golpe in range(4):
            g0 = golpe * pulso
            fase = local - g0
            activo = fase >= 0
            bajo[a:b] += np.where(activo, np.sin(2 * np.pi * raiz * fase) * np.exp(-fase * 3), 0)
    pad /= max(1e-9, np.abs(pad).max())
    bajo /= max(1e-9, np.abs(bajo).max())
    bombo = np.zeros(n)
    charles = np.zeros(n)
    golpe_bombo = _bombo()
    golpe_charles = _charles()
    for k, inicio in enumerate(np.arange(0, duracion, pulso / 2)):
        a = int(inicio * SR)
        if k % 4 == 0:  # tiempos 1 y 3
            _sumar(bombo, golpe_bombo, a)
        if k % 2 == 1:  # contratiempos
            _sumar(charles, golpe_charles, a)
    mezcla = 0.55 * pad + 0.35 * bajo + 0.45 * bombo + 0.12 * charles
    # Entrada y salida de la pista completa.
    mezcla *= np.minimum(1, t / 1.0) * np.minimum(1, (duracion - t).clip(0) / 1.5)
    mezcla /= max(1e-9, np.abs(mezcla).max())
    estereo = np.stack([mezcla, np.roll(mezcla, int(0.012 * SR))], axis=1)
    return estereo * NIVEL_MUSICA


def _sumar(destino: np.ndarray, sonido: np.ndarray, inicio: int) -> None:
    if inicio >= len(destino):
        return
    fin = min(len(destino), inicio + len(sonido))
    destino[inicio:fin] += sonido[: fin - inicio]


def _bombo() -> np.ndarray:
    t = np.arange(int(0.35 * SR)) / SR
    frecuencia = 45 + 75 * np.exp(-t * 30)
    fase = 2 * np.pi * np.cumsum(frecuencia) / SR
    return np.sin(fase) * np.exp(-t * 9)


def _charles() -> np.ndarray:
    n = int(0.05 * SR)
    ruido = np.diff(_ruido(n + 1, 3))  # la derivada se queda con los agudos
    return ruido / np.abs(ruido).max() * np.exp(-np.arange(n) / SR * 90)


def efecto(tipo: str) -> np.ndarray:
    """Efecto mono normalizado: corte (barrido), impacto, tecla o check."""
    if tipo == "corte":
        n = int(0.42 * SR)
        x = np.linspace(0, 1, n)
        # Ruido cuyo filtro se abre y se cierra: el «whoosh» del cambio de escena.
        alfa = 0.02 + 0.5 * np.sin(np.pi * x) ** 2
        sonido = _paso_bajo(_ruido(n, 11), alfa) * np.sin(np.pi * x) ** 1.5
    elif tipo == "impacto":
        t = np.arange(int(0.6 * SR)) / SR
        frecuencia = 38 + 90 * np.exp(-t * 18)
        cuerpo = np.sin(2 * np.pi * np.cumsum(frecuencia) / SR) * np.exp(-t * 5)
        chasquido = _paso_bajo(_ruido(len(t), 5), 0.4) * np.exp(-t * 60)
        sonido = cuerpo + 0.5 * chasquido
    elif tipo == "tecla":
        t = np.arange(int(0.03 * SR)) / SR
        sonido = _paso_bajo(_ruido(len(t), 9), 0.6) * np.exp(-t * 180)
    elif tipo == "check":
        t = np.arange(int(0.18 * SR)) / SR
        sonido = (np.sin(2 * np.pi * 1320 * t) + 0.5 * np.sin(2 * np.pi * 1980 * t)) * np.exp(-t * 28)
    else:
        raise ValueError(f"Efecto desconocido: {tipo}")
    return sonido / max(1e-9, np.abs(sonido).max())


def fondo(duracion: float, eventos: list[dict]) -> np.ndarray:
    """Música más efectos colocados en los tiempos que da la plantilla."""
    pista = musica(duracion)
    cache: dict[str, np.ndarray] = {}
    for evento in eventos:
        tipo = evento["tipo"]
        if tipo not in NIVEL_EFECTOS:
            continue
        sonido = cache.setdefault(tipo, efecto(tipo)) * NIVEL_EFECTOS[tipo]
        inicio = int(max(0.0, evento["t"]) * SR)
        for canal in range(2):
            _sumar(pista[:, canal], sonido, inicio)
    return np.clip(pista, -1, 1)


def escribir_wav(ruta: Path, muestras: np.ndarray) -> Path:
    datos = (np.clip(muestras, -1, 1) * 32767).astype("<i2")
    with wave.open(str(ruta), "wb") as salida:
        salida.setnchannels(datos.shape[1] if datos.ndim == 2 else 1)
        salida.setsampwidth(2)
        salida.setframerate(SR)
        salida.writeframes(datos.tobytes())
    return ruta


# Voz: sin graves de fondo, compresión suave y algo de presencia. Música: se aparta cuando
# hay voz (sidechain). Final: -14 LUFS, el volumen de referencia de Instagram.
FILTRO_MEZCLA = (
    "[1:a]aresample=44100,aformat=channel_layouts=stereo,highpass=f=80,"
    "acompressor=threshold=-20dB:ratio=3:attack=5:release=120,"
    "equalizer=f=3200:t=q:w=1.2:g=2[voz];"
    "[voz]asplit=2[v][guia];"
    "[2:a][guia]sidechaincompress=threshold=0.03:ratio=10:attack=15:release=350[fondo];"
    "[v][fondo]amix=inputs=2:normalize=0:duration=first,"
    "loudnorm=I=-14:TP=-1.5:LRA=11[audio]"
)
