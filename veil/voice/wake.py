"""Wake-word detection, fuzzy phonetic matching, voice enrollment, and command extraction for Veil."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..config import default_config_dir

# Common Whisper phonetic approximations (avoiding everyday English words like "well"/"will"/"bill" that cause false wakes).
_PHONETIC_ALIASES: dict[str, tuple[str, ...]] = {
    "veil": ("veil", "whale", "vail", "vale", "veal", "weil", "wail", "veils", "veil's"),
    "jarvis": ("jarvis", "jarvus", "jervis", "garvis", "charvis", "jar vis", "jarvis's"),
    "friday": ("friday", "fri day", "freeday", "frida", "fridays", "friday's"),
}

_GREETING_WORDS = ("hey", "hi", "ok", "okay", "yo", "hello", "please")
_GREETING_PREFIX = r"(?:(?:so|well|um|uh|actually)[\s,]+)?(?:hey|hi|ok|okay|yo|hello|please)?[\s,]*"
_FILLER_AFTER = r"^[\s,.:;!?-]+"


@dataclass(frozen=True)
class WakeMatch:
    matched: bool
    wake_only: bool
    command: str


def normalize_wake_word(name: str, *, default: str = "veil") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", "", (name or "").strip()).lower()
    return re.sub(r"\s+", " ", cleaned).strip() or default


def _candidate_forms(wake_word: str, extra_aliases: list[str] | tuple[str, ...] | None = None) -> list[str]:
    base = normalize_wake_word(wake_word)
    forms = [base]
    for alias in _PHONETIC_ALIASES.get(base, ()):
        if alias not in forms:
            forms.append(alias)
    for alias in (extra_aliases or ()):
        # Never turn an empty/punctuation-only alias into "veil".
        norm = normalize_wake_word(alias, default="")
        if norm and norm not in forms:
            forms.append(norm)
    return forms


def _edit_distance_at_most_one(a: str, b: str) -> bool:
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1 or min(la, lb) < 4:
        return False
    if la == lb:
        return sum(ca != cb for ca, cb in zip(a, b)) <= 1
    if la > lb:
        a, b = b, a
    i = j = diffs = 0
    while i < len(a) and j < len(b):
        if a[i] != b[j]:
            diffs += 1
            if diffs > 1:
                return False
            j += 1
        else:
            i += 1
            j += 1
    return True


def match_wake_word(
    transcript: str,
    wake_word: str = "Veil",
    enabled: bool = True,
    extra_aliases: list[str] | tuple[str, ...] | None = None,
) -> WakeMatch:
    """Check if transcript addresses the configured agent name / wake word and strip it.

    Returns ``WakeMatch(matched=True, wake_only=..., command=...)``.
    When ``enabled`` is False, all non-empty transcripts match as direct commands.
    """
    raw = (transcript or "").strip()
    if not raw:
        return WakeMatch(matched=False, wake_only=False, command="")
    if not enabled:
        return WakeMatch(matched=True, wake_only=False, command=raw)

    target = normalize_wake_word(wake_word)
    forms = _candidate_forms(target, extra_aliases=extra_aliases)
    escaped = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))

    # 1. Match at start of utterance (optionally preceded by hey/hi/ok/okay)
    m_start = re.match(
        rf"^\s*{_GREETING_PREFIX}\b({escaped})(?:['’]s)?\b(.*)$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_start:
        rest = re.sub(_FILLER_AFTER, "", m_start.group(2) or "").strip()
        return WakeMatch(matched=True, wake_only=(len(rest) == 0), command=rest)

    # 2. Fuzzy 1-edit match on the leading 1-2 words (for custom agent names Whisper slightly mangles)
    tokens = list(re.finditer(r"[A-Za-z0-9']+", raw))
    if tokens and " " not in target:
        first_idx = 0
        first_low = tokens[0].group(0).lower()
        if first_low in {"so", "well", "um", "uh", "actually"} and len(tokens) > 1:
            first_idx = 1
            first_low = tokens[first_idx].group(0).lower()
        if first_low in _GREETING_WORDS and len(tokens) > first_idx + 1:
            first_idx += 1
        cand_tok = tokens[first_idx]
        cand_word = cand_tok.group(0).lower().removesuffix("'s")
        if _edit_distance_at_most_one(cand_word, target):
            rest = re.sub(_FILLER_AFTER, "", raw[cand_tok.end() :]).strip()
            return WakeMatch(matched=True, wake_only=(len(rest) == 0), command=rest)

    # 3. Also recognize trailing "... , Jarvis"
    m_end = re.match(
        rf"^(.+?)[\s,]+\b({escaped})(?:['’]s)?\b[.!?]*\s*$",
        raw,
        flags=re.IGNORECASE,
    )
    if m_end:
        cmd = (m_end.group(1) or "").strip().rstrip(",")
        return WakeMatch(matched=True, wake_only=(len(cmd) == 0), command=cmd)

    return WakeMatch(matched=False, wake_only=False, command="")


def extract_voice_fingerprint(wav_bytes: bytes, max_duration_sec: float = 2.6) -> np.ndarray | None:
    """Compute a compact 24-band log-spectral voiceprint from a short wake-word WAV."""
    from .stt import wav_bytes_to_float32

    try:
        pcm = wav_bytes_to_float32(wav_bytes, target_rate=16000)
    except Exception:
        return None
    if pcm.size < 1600 or pcm.size > int(16000 * max_duration_sec):
        return None

    win = 400  # 25ms @ 16kHz
    hop = 160  # 10ms hop
    if pcm.size < win:
        return None
    hann = np.hanning(win).astype(np.float32)
    frames: list[np.ndarray] = []
    energies: list[float] = []
    for start in range(0, pcm.size - win + 1, hop):
        seg = pcm[start : start + win]
        rms = float(np.sqrt(np.mean(seg * seg)))
        energies.append(rms)
        frames.append(seg * hann)
    if not frames:
        return None
    max_e = max(energies)
    if max_e < 0.005:
        return None
    gate = max_e * 0.25
    active = [f for f, e in zip(frames, energies) if e >= gate]
    if not active:
        active = frames

    specs = np.abs(np.fft.rfft(np.stack(active, axis=0), n=512))[:, 2:194]  # ~60Hz..6kHz
    # Pool 192 bins into 24 spectral bands (8 bins each)
    bands = np.log1p(specs.reshape(specs.shape[0], 24, 8).mean(axis=2)).mean(axis=0).astype(np.float32)
    bands -= float(np.mean(bands))
    norm = float(np.linalg.norm(bands))
    if norm < 1e-6:
        return None
    return bands / norm


class WakeEnrollmentStore:
    """Persistent user-trained wake-word acoustic & phonetic enrollment."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (default_config_dir() / "wake_enrollment.json")
        self._data: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            self._data = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = raw
        except Exception:
            self._data = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def enroll_samples(
        self,
        wake_word: str,
        wav_samples: list[bytes],
        transcripts: list[str] | None = None,
    ) -> dict[str, object]:
        key = normalize_wake_word(wake_word)
        vecs = [v for w in wav_samples if (v := extract_voice_fingerprint(w)) is not None]
        aliases: list[str] = []
        for t in (transcripts or []):
            cleaned = re.sub(rf"^\s*{_GREETING_PREFIX}", "", (t or "").strip(), flags=re.IGNORECASE)
            norm = normalize_wake_word(cleaned)
            if norm and len(norm.split()) <= 3 and norm not in aliases and norm != key:
                aliases.append(norm)
        if vecs:
            centroid = np.mean(np.stack(vecs, axis=0), axis=0)
            cnorm = float(np.linalg.norm(centroid))
            if cnorm > 1e-6:
                centroid = centroid / cnorm
            self._data[key] = {
                "wake_word": wake_word.strip() or "Veil",
                "samples": len(vecs),
                "centroid": [round(float(x), 6) for x in centroid.tolist()],
                "aliases": aliases,
            }
            self._save()
        return {"wake_word": key, "samples": len(vecs), "aliases": aliases}

    def matches_audio(self, wake_word: str, wav_bytes: bytes, threshold: float = 0.82) -> bool:
        entry = self._data.get(normalize_wake_word(wake_word))
        if not entry or not entry.get("centroid"):
            return False
        centroid = np.asarray(entry["centroid"], dtype=np.float32)
        for cand_wav in (wav_bytes,):
            vec = extract_voice_fingerprint(cand_wav)
            if vec is not None and centroid.shape == vec.shape and float(np.dot(vec, centroid)) >= float(threshold):
                return True
        # Also check the leading ~1.2s prefix in case a full command followed the wake word
        try:
            import io, wave
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                sr = wf.getframerate()
                nch = wf.getnchannels()
                sw = wf.getsampwidth()
                prefix_frames = wf.readframes(int(sr * 1.25))
            if prefix_frames and len(prefix_frames) < len(wav_bytes) - 64:
                pbuf = io.BytesIO()
                with wave.open(pbuf, "wb") as pwf:
                    pwf.setnchannels(nch)
                    pwf.setsampwidth(sw)
                    pwf.setframerate(sr)
                    pwf.writeframes(prefix_frames)
                pvec = extract_voice_fingerprint(pbuf.getvalue())
                if pvec is not None and centroid.shape == pvec.shape and float(np.dot(pvec, centroid)) >= float(threshold):
                    return True
        except Exception:
            pass
        return False

    def status(self, wake_word: str) -> dict[str, object]:
        entry = self._data.get(normalize_wake_word(wake_word)) or {}
        return {
            "wake_word": normalize_wake_word(wake_word),
            "samples": int(entry.get("samples") or 0),
            "aliases": list(entry.get("aliases") or []),
            "trained": bool(entry.get("centroid")),
        }

    def clear(self, wake_word: str = "") -> None:
        if wake_word:
            self._data.pop(normalize_wake_word(wake_word), None)
        else:
            self._data.clear()
        self._save()
