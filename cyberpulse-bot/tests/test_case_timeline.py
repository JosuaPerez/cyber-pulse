"""El caso narrado conserva palabras, orden y reloj visual."""

import pytest

from app.reels.case_timeline import make_timeline, output_time, visual_time


def test_long_voice_extends_window_and_all_following_content():
    cues = {"total":10,"narration":[{"a":1,"b":3},{"a":5,"b":8}]}
    timeline = make_timeline(cues, [4, 2])
    assert timeline["duration"] == pytest.approx(12.2)
    assert output_time(timeline, 3) - output_time(timeline, 1) == pytest.approx(4.2)
    assert output_time(timeline, 5) == pytest.approx(7.2)
    for value in [0,1,2,3,4,5,8,10]:
        assert visual_time(timeline, output_time(timeline, value)) == pytest.approx(value)


def test_overlapping_voice_windows_fail_closed():
    with pytest.raises(ValueError):
        make_timeline({"total":10,"narration":[{"a":1,"b":4},{"a":3,"b":7}]}, [2,2])


def test_missing_audio_durations_fail_closed():
    with pytest.raises(ValueError):
        make_timeline({"total":10,"narration":[{"a":1,"b":4}]}, [])


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), 0, -1])
def test_invalid_voice_duration_is_rejected(duration):
    with pytest.raises(ValueError):
        make_timeline({"total":10,"narration":[{"a":1,"b":4}]}, [duration])


def test_case_voice_uses_approved_provider_without_fallback(monkeypatch, tmp_path):
    from app.reels import case_audio

    received = {}

    async def fail(texts, folder, **kwargs):
        received.update(kwargs)
        raise RuntimeError("quota unavailable")

    monkeypatch.setattr(case_audio, "generar_escenas", fail)
    with pytest.raises(RuntimeError, match="quota unavailable"):
        case_audio.prepare_case_audio({"narration":[{"text":"Una prueba"}]},
                                      tmp_path, "Charon", None)
    assert received["provider"] == "gemini"
    assert received["voice"] == "Charon"
    assert not (tmp_path / "narration.wav").exists()


def test_quota_retry_is_bounded_and_preserves_provider(monkeypatch, tmp_path):
    from app.reels import case_audio

    calls, waits = [], []

    async def limited(texts, folder, **kwargs):
        calls.append(kwargs["provider"])
        raise case_audio.ErrorVoz("Gemini limitó la generación de voz (HTTP 429).")

    async def pause(delay):
        waits.append(delay)

    monkeypatch.setattr(case_audio, "generar_escenas", limited)
    monkeypatch.setattr(case_audio.asyncio, "sleep", pause)
    with pytest.raises(case_audio.ErrorVoz, match="HTTP 429"):
        case_audio.prepare_case_audio({"narration":[{"text":"Una prueba"}]},
                                      tmp_path, "Charon", None)
    assert calls == ["gemini"] * 4
    assert waits == [30,60,60]
    assert not (tmp_path / "narration.wav").exists()
