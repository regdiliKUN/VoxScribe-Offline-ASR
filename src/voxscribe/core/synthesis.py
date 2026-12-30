"""Local neural speech synthesis backend (Qwen3-TTS via a GPU worker process).

The heavy PyTorch / Qwen3-TTS runtime lives in the user's dedicated SSD folder
and is invoked as a subprocess, so VoxScribe itself stays light and its ASR
dependencies remain untouched.  All settings are persisted independently in
``synthesis.json`` under the VoxScribe user data directory.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .paths import app_dir, is_frozen, resource_path, user_data_dir

# Qwen3-TTS 1.7B CustomVoice built-ins (name, Chinese description)
SPEAKER_PRESETS: tuple[tuple[str, str], ...] = (
    ("Vivian", "明亮有个性的年轻女声 · 中文"),
    ("Serena", "温暖温柔的年轻女声 · 中文"),
    ("Uncle_Fu", "成熟低沉、圆润的男声 · 中文"),
    ("Dylan", "年轻男声 · 北京腔"),
    ("Eric", "活泼略带沙哑的男声 · 四川话"),
    ("Ryan", "节奏感强的男声 · 英语"),
    ("Aiden", "阳光清晰的男声 · 英语"),
    ("Ono_Anna", "俏皮轻快的女声 · 日语"),
    ("Sohee", "温暖细腻的女声 · 韩语"),
)
DEFAULT_SPEAKERS = tuple(s for s, _ in SPEAKER_PRESETS)

# VoiceDesign style presets: (label, instruction).  All generated locally, no
# third-party voice rights involved.
STYLE_PRESETS: tuple[tuple[str, str], ...] = (
    ("温柔女讲师", "一位语气温和、吐字清晰的中文女性课程讲师，语速从容，带有自然呼吸与轻微起伏，像真人录制的讲解旁白，不夸张、不播音腔。"),
    ("沉稳男讲师", "一位成熟稳重的中文男性讲师，声音低沉清晰、节奏平稳，适合技术教程与模型雕刻教学，自然口语化，不端着。"),
    ("亲和女主播", "一位亲切明快的年轻中文女主播，声音干净有活力，语气自然，适合视频解说与教程开场。"),
    ("磁性低音旁白", "一位声线低沉磁性的中文男性旁白，语速舒缓、气息沉稳，带一点纪录片质感但不过分朗诵。"),
    ("新闻播报", "一位专业中文新闻播音员，吐字标准、节奏利落、语气客观克制，字正腔圆但不生硬。"),
    ("轻声细语", "一位说话轻声细语的中文女性，语气柔和耐心，像在旁边一对一指导操作，语速偏慢。"),
    ("活泼少女", "一位活泼可爱的中文年轻女声，语调轻快、略有起伏，带一点俏皮感，适合二次元内容讲解。"),
    ("激昂演讲", "一位情绪饱满、有感染力的中文男性演讲者，重音清楚、语速略快，适合课程总结与动员。"),
    ("资深老匠人", "一位年长、经验老到的中文男性手艺人，语速慢、嗓音略带岁月感，讲步骤时笃定而耐心。"),
    ("儿童故事", "一位温柔亲切的中文女性讲故事声音，语速放慢、语调柔和，吐字清晰，适合轻松入门讲解。"),
    ("东北口语", "带一点东北口音的中文男声，语气爽朗接地气、自然口语化，不刻意夸张。"),
    ("粤语口音普通话", "带轻微粤语口音的中文女声，口吻自然亲切，语速从容，像真人教学口播。"),
)
DEFAULT_INSTRUCT = STYLE_PRESETS[0][1]
DEFAULT_DESIGN = STYLE_PRESETS[0][1]
PREVIEW_TEXT = "你好，这里是音色试听。我们慢慢来，把每一个步骤都讲清楚。"
VOICE_CARD_TEXT = "你好，欢迎使用本地语音合成。这一段是音色试听，听听语速和语气是否合适。"


def _first_existing(*paths: str) -> str:
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return ""


def _default_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    return _first_existing(
        r"C:\Users\xukunhang\AppData\Local\CodexTools\ffmpeg\bin\ffmpeg.exe",
    )


@dataclass
class SynthesisConfig:
    # Runtime and models (kept on SSD for fast loading; 24 GB VRAM recommended)
    runtime_python: str = r"F:\AITTS\runtime\Scripts\python.exe"
    model_root: str = r"F:\AITTS\models"
    models: dict[str, str] = field(default_factory=lambda: {
        "custom": "Qwen3-TTS-12Hz-1.7B-CustomVoice",
        "design": "Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "clone": "Qwen3-TTS-12Hz-1.7B-Base",
    })
    ffmpeg: str = field(default_factory=_default_ffmpeg)

    # Output and optional storyboard batch mode
    output_dir: str = ""
    storyboard: str = r"I:\workbuddyAI\2026-12-30-02-56-45\work\storyboard.json"
    durations: str = r"I:\workbuddyAI\2026-12-30-02-56-45\work\durations.json"

    # Voice preferences
    mode: str = "custom"               # custom | design | clone
    speaker: str = "Serena"
    instruct: str = DEFAULT_INSTRUCT
    language: str = "Chinese"
    ref_audio: str = ""
    ref_text: str = ""
    align_durations: bool = True
    start: int = 1
    end: int = 88

    @property
    def worker_script(self) -> Path:
        """Resolve the worker .py file (shipped as a PyInstaller data file)."""
        bundled = resource_path("tts_worker.py")
        if bundled.is_file():
            return bundled
        return Path(__file__).with_name("tts_worker.py")

    def effective_output_dir(self) -> str:
        if self.output_dir:
            return self.output_dir
        # Frozen portable build: keep generated audio beside the app on the
        # same (HDD) volume.  Source runs use the per-user data directory.
        if is_frozen():
            return str(app_dir() / "output")
        return str(user_data_dir() / "speech_output")

    def clamp(self) -> None:
        if self.mode not in ("custom", "design", "clone"):
            self.mode = "custom"
        self.start = max(1, int(self.start))
        self.end = max(self.start, min(200, int(self.end)))
        self.language = self.language or "Chinese"
        self.speaker = self.speaker or "Serena"


def config_file() -> Path:
    return user_data_dir() / "synthesis.json"


def load_config() -> SynthesisConfig:
    p = config_file()
    if not p.is_file():
        return SynthesisConfig()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return SynthesisConfig()
        base = SynthesisConfig()
        known = set(asdict(base).keys())
        for k, v in raw.items():
            if k in known and k != "models":
                setattr(base, k, v)
        if isinstance(raw.get("models"), dict) and raw["models"]:
            base.models.update({k: str(v) for k, v in raw["models"].items()
                                if k in ("custom", "design", "clone")})
        base.clamp()
        return base
    except Exception:
        return SynthesisConfig()


def save_config(cfg: SynthesisConfig) -> None:
    cfg.clamp()
    p = config_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="synthesis-", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(asdict(cfg), f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def prepare_worker() -> Path:
    """Copy the worker .py into the clean user data directory before running it.

    When a frozen bundle stores ``tts_worker.py`` inside ``_internal`` (next to
    ``python313.dll``), launching it with the external Python 3.12 TTS runtime
    fails with ``Module use of python313.dll conflicts with this version of
    Python``.  Running from ``%LOCALAPPDATA%\\VoxScribe`` avoids that DLL search
    path entirely.
    """
    src = None
    for cand in (app_dir() / "resources" / "tts_worker.py",
                 resource_path("tts_worker.py"),
                 Path(__file__).with_name("tts_worker.py")):
        if cand.is_file():
            src = cand
            break
    if src is None:
        raise SynthesisError("找不到语音合成工作进程 tts_worker.py")
    dst = user_data_dir() / "tts_worker.py"
    try:
        if not dst.is_file() or dst.read_bytes() != src.read_bytes():
            dst.write_bytes(src.read_bytes())
    except OSError as exc:
        raise SynthesisError(f"无法准备语音合成工作进程：{exc}") from exc
    return dst


class SynthesisError(RuntimeError):
    pass


class SynthesisRunner:
    """Streams JSON events from the worker process; cancellable from the GUI."""

    def __init__(self, cfg: SynthesisConfig):
        self.cfg = cfg
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._cancelled = False

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        self._cancelled = True
        with self._lock:
            p = self._proc
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    def _cmd(self, action: str, **kwargs: str) -> list[str]:
        cfg = self.cfg
        cfg_path = config_file()
        save_config(cfg)
        cmd = [cfg.runtime_python, str(prepare_worker()),
               "--config", str(cfg_path), "--action", action]
        mapping = {
            "mode": cfg.mode, "text": kwargs.get("text", ""),
            "speaker": cfg.speaker, "instruct": cfg.instruct,
            "language": cfg.language, "ref-audio": cfg.ref_audio,
            "ref-text": cfg.ref_text, "out": kwargs.get("out", ""),
            "storyboard": cfg.storyboard, "out-dir": cfg.effective_output_dir(),
            "start": str(cfg.start), "end": str(cfg.end),
        }
        for k, v in mapping.items():
            cmd += [f"--{k}", v]
        if kwargs.get("align_durations", cfg.align_durations):
            cmd.append("--align-durations")
        return cmd

    def run(self, action: str, on_event: Callable[[dict], None] | None = None,
            **kwargs: str) -> dict:
        self._cancelled = False
        cmd = self._cmd(action, **kwargs)
        if not os.path.isfile(self.cfg.runtime_python):
            raise SynthesisError(f"找不到本地语音运行时：{self.cfg.runtime_python}")
        prepare_worker()  # ensures the worker exists outside _internal
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=flags,
        )
        with self._lock:
            self._proc = proc
        assert proc.stdout is not None
        last: dict = {"type": "done"}
        error_text = ""
        for line in proc.stdout:
            if self._cancelled:
                break
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                error_text = (error_text + "\n" + line)[-2000:]
                continue
            if not isinstance(ev, dict):
                continue
            last = ev
            if ev.get("type") == "error":
                raise SynthesisError(str(ev.get("msg") or "合成失败") +
                                     ("\n" + str(ev.get("trace", ""))[-800:]
                                      if ev.get("trace") else ""))
            if on_event:
                on_event(ev)
        code = proc.wait()
        with self._lock:
            self._proc = None
        if self._cancelled:
            return {"type": "cancelled"}
        if code != 0:
            raise SynthesisError(error_text or f"语音合成进程退出码 {code}")
        return last

    def check(self, on_event: Callable[[dict], None] | None = None) -> dict:
        return self.run("check", on_event)


def play_wav(path: str) -> None:
    """Play a generated WAV asynchronously using the Windows built-in player."""
    if not os.path.isfile(path):
        raise SynthesisError("音频文件不存在")
    import winsound
    winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)


# ------------------------------------------------------------ custom voices
@dataclass
class CustomVoice:
    name: str
    ref_audio: str
    ref_text: str = ""


def voices_dir() -> Path:
    p = user_data_dir() / "voices"
    p.mkdir(parents=True, exist_ok=True)
    return p


def voices_registry() -> Path:
    return voices_dir() / "registry.json"


def load_custom_voices() -> list[CustomVoice]:
    p = voices_registry()
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        items = raw.get("voices", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return []
        out: list[CustomVoice] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            name = str(it.get("name", "")).strip()
            audio = str(it.get("ref_audio", "")).strip()
            if name and audio and os.path.isfile(audio):
                out.append(CustomVoice(name, audio, str(it.get("ref_text", "")).strip()))
        return out
    except Exception:
        return []


def save_custom_voices(items: list[CustomVoice]) -> None:
    p = voices_registry()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(
        {"voices": [asdict(v) for v in items]}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    os.replace(tmp, p)


def import_custom_voice(name: str, src_audio: str, ref_text: str = "") -> CustomVoice:
    """Register a user-supplied, authorised reference clip as a reusable voice."""
    import shutil
    name = name.strip()
    if not name:
        raise SynthesisError("请为音色起一个名字")
    if not os.path.isfile(src_audio):
        raise SynthesisError("参考音频不存在")
    ext = os.path.splitext(src_audio)[1].lower() or ".wav"
    safe = "".join(c for c in name if c.isalnum() or c in ("_", "-")) or "voice"
    dst = voices_dir() / f"{safe}{ext}"
    if os.path.abspath(dst) != os.path.abspath(src_audio):
        shutil.copy2(src_audio, dst)
    items = [v for v in load_custom_voices() if v.name != name]
    voice = CustomVoice(name, str(dst), ref_text.strip())
    items.append(voice)
    save_custom_voices(items)
    return voice


def delete_custom_voice(name: str) -> None:
    save_custom_voices([v for v in load_custom_voices() if v.name != name])
