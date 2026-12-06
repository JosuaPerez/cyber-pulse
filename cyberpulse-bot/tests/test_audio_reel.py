import wave

import numpy as np
import pytest

from app import audio_reel


def test_musica_es_estereo_discreta_y_determinista():
    a = audio_reel.musica(3.0)
    b = audio_reel.musica(3.0)
    assert a.shape == (int(3.0 * audio_reel.SR) + 1, 2)
    assert np.array_equal(a, b)
    assert 0 < np.abs(a).max() <= audio_reel.NIVEL_MUSICA + 1e-9


@pytest.mark.parametrize("tipo", ["corte", "impacto", "tecla", "check"])
def test_efectos_normalizados(tipo):
    sonido = audio_reel.efecto(tipo)
    assert sonido.ndim == 1 and np.isclose(np.abs(sonido).max(), 1)


def test_efecto_desconocido():
    with pytest.raises(ValueError):
        audio_reel.efecto("explosion")


def test_fondo_coloca_efectos_en_su_tiempo_y_no_satura(tmp_path):
    base = audio_reel.fondo(2.0, [])
    con = audio_reel.fondo(2.0, [{"t": 1.0, "tipo": "impacto"}, {"t": 5.0, "tipo": "corte"},
                                 {"t": 0.5, "tipo": "otro"}])
    diferencia = np.abs(con - base).max(axis=1)
    assert np.argmax(diferencia > 1e-6) == int(1.0 * audio_reel.SR)
    assert np.abs(con).max() <= 1
    ruta = audio_reel.escribir_wav(tmp_path / "fondo.wav", con)
    with wave.open(str(ruta)) as w:
        assert (w.getnchannels(), w.getframerate()) == (2, audio_reel.SR)


def test_filtro_mezcla_aparta_la_musica_y_normaliza():
    assert "sidechaincompress" in audio_reel.FILTRO_MEZCLA
    assert "loudnorm=I=-14" in audio_reel.FILTRO_MEZCLA
