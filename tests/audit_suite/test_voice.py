import io
import json
import wave

import pytest

from enterprise.audit_suite.store import DomainError
from enterprise.audit_suite.voice import FORMATS, LocalVoice


def voice(tmp_path):
    for name in ["python", "tts", "ffmpeg"]:
        (tmp_path / name).touch()
    (tmp_path / "asr").mkdir()
    p = tmp_path / "voice.json"
    p.write_text(
        json.dumps(
            {
                "python": str(tmp_path / "python"),
                "tts_model": str(tmp_path / "tts"),
                "asr_model": str(tmp_path / "asr"),
                "ffmpeg": str(tmp_path / "ffmpeg"),
                "temporary": str(tmp_path / "tmp"),
            }
        )
    )
    p.chmod(0o600)
    return LocalVoice(p)


def test_audio_bounds_and_formats_before_execution(tmp_path):
    adapter = voice(tmp_path)
    for audio, mime in [(b"", "audio/wav"), (b"a", "text/html"), (b"a" * 12000001, "audio/wav")]:
        with pytest.raises(DomainError):
            adapter.transcribe(audio, mime)
    for text in ["", "a" * 1501, None]:
        with pytest.raises(DomainError):
            adapter.synthesize(text)


def test_runtime_failure_does_not_echo_audio_or_text(tmp_path):
    adapter = voice(tmp_path)
    with pytest.raises(DomainError, match="Local speech processing failed") as error:
        adapter.synthesize("private source text")
    assert "private source text" not in str(error.value)


def _sample_wav_bytes():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()


def test_synthesize_enforces_1500_char_guard_before_subprocess(tmp_path, monkeypatch):
    adapter = voice(tmp_path)
    calls = []
    wav_bytes = _sample_wav_bytes()

    def fake_run(argv, data=None, limit=8_000_000):
        calls.append(data)
        return wav_bytes

    monkeypatch.setattr(adapter, "_run", fake_run)
    for invalid in ("", "   \n\t  ", "a" * 1501, None):
        with pytest.raises(DomainError, match="1–1500"):
            adapter.synthesize(invalid)
    assert calls == []

    result = adapter.synthesize("x" * 1500)
    assert result["mime"] == "audio/wav"
    assert result["synthetic_voice"] is True
    assert len(calls) == 1


def test_transcribe_mime_formats_and_manual_confirmation_flags(tmp_path, monkeypatch):
    adapter = voice(tmp_path)
    wav_bytes = _sample_wav_bytes()
    seen_formats = []

    def fake_run(argv, data=None, limit=8_000_000):
        if data is not None:
            fmt_idx = argv.index("-f") + 1
            seen_formats.append(argv[fmt_idx])
            return wav_bytes
        return json.dumps(
            {"text": "Draft observation", "segments": [], "language": "en", "duration": 0.1}
        ).encode()

    monkeypatch.setattr(adapter, "_run", fake_run)

    for invalid_mime in ("text/html", "application/octet-stream", "audio/flac"):
        with pytest.raises(DomainError, match="Unsupported audio format"):
            adapter.transcribe(b"raw", invalid_mime)
    assert seen_formats == []

    for mime, expected_fmt in (
        ("audio/webm;codecs=opus", FORMATS["audio/webm"]),
        ("audio/ogg; codecs=opus", FORMATS["audio/ogg"]),
        ("audio/mp4", FORMATS["audio/mp4"]),
        ("audio/mpeg", FORMATS["audio/mpeg"]),
        ("audio/x-wav", FORMATS["audio/x-wav"]),
        ("audio/wav", FORMATS["audio/wav"]),
    ):
        result = adapter.transcribe(b"raw", mime)
        assert seen_formats[-1] == expected_fmt
        assert result["text"] == "Draft observation"
        assert result["requires_confirmation"] is True
        assert result["automatic_submission"] is False
    assert seen_formats == ["matroska", "ogg", "mov", "mp3", "wav", "wav"]
