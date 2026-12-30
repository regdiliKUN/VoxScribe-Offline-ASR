# -*- coding: utf-8 -*-
"""VoxScribe 语音合成 · 本地推理工作进程（模型从 SSD 加载，成品写入输出目录）"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_DESIGN = "一位语气温和、吐字清晰的中文女性课程讲师，语速从容，带有自然呼吸与轻微起伏，像真人录制的模型雕刻教学旁白，不夸张、不播音腔。"

_MODELS = {}
_CLONE_PROMPT = {}
_CFG = None


def emit(kind, **kw):
    print(json.dumps({"type": kind, **kw}, ensure_ascii=False), flush=True)


def log(msg):
    emit("log", msg=msg)


def load_model(mode):
    if mode in _MODELS:
        return _MODELS[mode]
    import torch
    from qwen_tts import Qwen3TTSModel

    name = _CFG["models"][mode]
    path = os.path.join(_CFG["model_root"], name)
    if not os.path.isdir(path):
        raise RuntimeError("模型目录不存在: %s" % path)
    if not torch.cuda.is_available():
        raise RuntimeError("未检测到 CUDA GPU，无法运行 Qwen3-TTS")
    log("正在加载本地语音合成模型: %s" % path)
    t0 = time.time()
    model = Qwen3TTSModel.from_pretrained(
        path, device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa"
    )
    _MODELS[mode] = model
    log("模型加载完成，用时 %.1f 秒" % (time.time() - t0))
    return model


def generate(mode, text, opts):
    model = load_model(mode)
    language = opts.get("language") or "Chinese"
    if mode == "custom":
        wavs, sr = model.generate_custom_voice(
            text=text,
            language=language,
            speaker=opts.get("speaker") or "Serena",
            instruct=opts.get("instruct") or "",
        )
    elif mode == "design":
        wavs, sr = model.generate_voice_design(
            text=text,
            language=language,
            instruct=opts.get("instruct") or DEFAULT_DESIGN,
        )
    elif mode == "clone":
        key = (opts.get("ref_audio") or "", opts.get("ref_text") or "")
        if key not in _CLONE_PROMPT:
            if not key[0]:
                raise RuntimeError("3 秒克隆模式需要先选择参考音频")
            log("正在提取参考音色特征...")
            _CLONE_PROMPT[key] = model.create_voice_clone_prompt(
                ref_audio=key[0], ref_text=key[1] or None, x_vector_only_mode=not bool(key[1])
            )
        wavs, sr = model.generate_voice_clone(
            text=text, language=language, voice_clone_prompt=_CLONE_PROMPT[key]
        )
    else:
        raise RuntimeError("未知模式: %s" % mode)
    return wavs[0], sr


def align_to_target(raw, final, target):
    import soundfile as sf
    actual = len(sf.read(raw)[0]) / sf.info(raw).samplerate
    if target <= 0 or abs(actual - target) < 0.05:
        os.replace(raw, final)
        return actual
    r = actual / target
    parts = []
    while r > 2.0:
        parts.append("atempo=2.0")
        r /= 2.0
    while r < 0.5:
        parts.append("atempo=0.5")
        r /= 0.5
    parts.append("atempo=%.6f" % r)
    parts.append("apad,atrim=duration=%.3f" % target)
    cmd = [_CFG["ffmpeg"], "-y", "-loglevel", "error", "-i", raw,
           "-af", ",".join(parts), "-ar", "24000", "-ac", "1", final]
    subprocess.check_call(cmd)
    os.remove(raw)
    return target


def main():
    global _CFG
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--action", choices=["check", "single", "batch"], required=True)
    ap.add_argument("--mode", default="custom")
    ap.add_argument("--text", default="")
    ap.add_argument("--speaker", default="Serena")
    ap.add_argument("--instruct", default="")
    ap.add_argument("--language", default="Chinese")
    ap.add_argument("--ref-audio", default="")
    ap.add_argument("--ref-text", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--storyboard", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=88)
    ap.add_argument("--align-durations", action="store_true")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        _CFG = json.load(f)

    opts = {
        "speaker": args.speaker,
        "instruct": args.instruct,
        "language": args.language,
        "ref_audio": args.ref_audio,
        "ref_text": args.ref_text,
    }

    if args.action == "check":
        import torch
        info = {"cuda": torch.cuda.is_available(), "models": {}}
        if torch.cuda.is_available():
            info["gpu"] = torch.cuda.get_device_name(0)
        for k, name in _CFG["models"].items():
            info["models"][k] = os.path.isdir(os.path.join(_CFG["model_root"], name))
        emit("check", **info)
        return

    import soundfile as sf
    os.makedirs(args.out_dir or os.path.dirname(args.out), exist_ok=True)

    if args.action == "single":
        if not args.text.strip():
            raise RuntimeError("请输入要合成的文字")
        wav, sr = generate(args.mode, args.text.strip(), opts)
        sf.write(args.out, wav, sr)
        emit("done", file=args.out, seconds=round(len(wav) / sr, 2))
        return

    # batch
    sb = json.load(open(args.storyboard or _CFG["storyboard"], encoding="utf-8"))
    durations = {}
    if args.align_durations and os.path.exists(_CFG["durations"]):
        durations = json.load(open(_CFG["durations"], encoding="utf-8"))
    out_dir = args.out_dir or _CFG["output_dir"]
    os.makedirs(out_dir, exist_ok=True)
    total = max(0, min(len(sb), args.end) - max(0, args.start - 1))
    done = 0
    results = []
    for idx in range(max(0, args.start - 1), min(len(sb), args.end)):
        shot = sb[idx]
        text = (shot.get("narration") or "").strip()
        if not text:
            continue
        final = os.path.join(out_dir, "%s.wav" % shot["id"])
        raw = os.path.join(out_dir, "_%s_raw.wav" % shot["id"])
        log("[%d/%d] %s %s" % (done + 1, total, shot["id"], shot.get("title", "")[:30]))
        wav, sr = generate(args.mode, text, opts)
        sf.write(raw, wav, sr)
        sec = align_to_target(raw, final, float(durations.get(shot["id"], 0))) if args.align_durations else os.replace(raw, final) or round(len(wav) / sr, 2)
        results.append({"id": shot["id"], "file": final, "seconds": round(sec, 3)})
        done += 1
        emit("progress", current=done, total=total, id=shot["id"], seconds=round(sec, 2))
    with open(os.path.join(out_dir, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    emit("done", file=out_dir, count=done, timeline=os.path.join(out_dir, "timeline.json"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        emit("error", msg=str(e), trace=traceback.format_exc()[-2000:])
        sys.exit(1)
