"""Speech synthesis tab: local Qwen3-TTS voice preview and batch dubbing."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSplitter, QVBoxLayout, QWidget,
)

from ..core import synthesis as syn


class SynthesisWorker(QThread):
    log = Signal(str)
    progress = Signal(dict)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, cfg: syn.SynthesisConfig, action: str, **kwargs: str):
        super().__init__()
        self.runner = syn.SynthesisRunner(cfg)
        self.action = action
        self.kwargs = kwargs

    def cancel(self) -> None:
        self.runner.cancel()

    def _event(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "log":
            self.log.emit(str(ev.get("msg", "")))
        elif kind == "progress":
            self.progress.emit(ev)
        elif kind == "check":
            self.done.emit(ev)

    def run(self) -> None:
        try:
            res = self.runner.run(self.action, self._event, **self.kwargs)
            self.done.emit(res)
        except Exception as exc:
            if not self.runner.cancelled:
                self.failed.emit(str(exc))
            else:
                self.done.emit({"type": "cancelled"})


def _reveal(path: str) -> None:
    if os.path.exists(path):
        if os.path.isdir(path):
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])


class TTSTab(QWidget):
    """Local neural TTS panel integrated into the main VoxScribe window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = syn.load_config()
        self.worker: SynthesisWorker | None = None
        self.last_wav = ""
        self._preview_mode = False
        self._custom_voices: list[syn.CustomVoice] = []
        self._build_ui()
        self._reload_custom_voices()
        self._on_mode_changed()

    def _card(self) -> tuple[QWidget, QVBoxLayout]:
        f = QWidget()
        f.setObjectName("Card")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(10)
        return f, v

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(2, 8, 2, 2)
        outer.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("语音合成")
        title.setObjectName("Title")
        top.addWidget(title)
        sub = QLabel("Qwen3-TTS 1.7B 本地推理 · 9 内置音色 + 12 风格预设 + 自定义音色 · 不联网")
        sub.setObjectName("Subtitle")
        top.addWidget(sub)
        top.addStretch(1)
        self.check_btn = QPushButton("环境自检")
        self.check_btn.clicked.connect(self.check_env)
        top.addWidget(self.check_btn)
        outer.addLayout(top)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_left())
        splitter.addWidget(self._build_right())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([430, 680])
        outer.addWidget(splitter, 1)

    def _build_left(self) -> QWidget:
        card, v = self._card()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(card)
        scroll.setMinimumWidth(380)
        v.addWidget(QLabel("① 音色与参数"))

        v.addWidget(QLabel("合成方式"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("预设真人音色（9 位）", "custom")
        self.mode_combo.addItem("风格预设（12 种，描述造声）", "design")
        self.mode_combo.addItem("自定义音色（参考音频克隆）", "clone")
        idx = self.mode_combo.findData(self.cfg.mode)
        self.mode_combo.setCurrentIndex(max(0, idx))
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        v.addWidget(self.mode_combo)

        # ---- built-in speaker presets + audition ----
        self.custom_box = QWidget()
        cb = QVBoxLayout(self.custom_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(6)
        cb.addWidget(QLabel("预设音色（内置真人音色）"))
        row = QHBoxLayout()
        self.speaker_combo = QComboBox()
        for name, desc in syn.SPEAKER_PRESETS:
            self.speaker_combo.addItem(f"{name} · {desc}", name)
        i = self.speaker_combo.findData(self.cfg.speaker)
        self.speaker_combo.setCurrentIndex(max(0, i))
        row.addWidget(self.speaker_combo, 1)
        b = QPushButton("▶ 试听")
        b.clicked.connect(self.preview_voice)
        row.addWidget(b)
        cb.addLayout(row)
        cb.addWidget(QLabel("语气指令（可留空）"))
        self.instruct_edit = QLineEdit(self.cfg.instruct)
        cb.addWidget(self.instruct_edit)
        v.addWidget(self.custom_box)

        # ---- VoiceDesign style presets + audition ----
        self.design_box = QWidget()
        db = QVBoxLayout(self.design_box)
        db.setContentsMargins(0, 0, 0, 0)
        db.setSpacing(6)
        db.addWidget(QLabel("风格音色预设（点「▶ 试听」先听效果）"))
        row2 = QHBoxLayout()
        self.style_combo = QComboBox()
        for label, _ in syn.STYLE_PRESETS:
            self.style_combo.addItem(label, label)
        row2.addWidget(self.style_combo, 1)
        b2 = QPushButton("▶ 试听")
        b2.clicked.connect(self.preview_voice)
        row2.addWidget(b2)
        db.addLayout(row2)
        self.style_combo.currentIndexChanged.connect(self._on_style_changed)
        db.addWidget(QLabel("声音描述（可继续微调）"))
        self.design_edit = QLineEdit(
            dict(syn.STYLE_PRESETS).get(self.style_combo.currentData(), syn.DEFAULT_DESIGN))
        db.addWidget(self.design_edit)
        v.addWidget(self.design_box)

        # ---- custom cloned voice library + audition ----
        self.clone_box = QWidget()
        kb = QVBoxLayout(self.clone_box)
        kb.setContentsMargins(0, 0, 0, 0)
        kb.setSpacing(6)
        kb.addWidget(QLabel("我的音色库（本人授权参考音频）"))
        row3 = QHBoxLayout()
        self.custom_voice_combo = QComboBox()
        row3.addWidget(self.custom_voice_combo, 1)
        b3 = QPushButton("▶ 试听")
        b3.clicked.connect(self.preview_voice)
        row3.addWidget(b3)
        kb.addLayout(row3)
        row4 = QHBoxLayout()
        imp = QPushButton("＋ 导入音色…")
        imp.clicked.connect(self.import_voice)
        row4.addWidget(imp)
        dele = QPushButton("删除选中")
        dele.setObjectName("Danger")
        dele.clicked.connect(self.delete_voice)
        row4.addWidget(dele)
        row4.addStretch(1)
        kb.addLayout(row4)
        kb.addWidget(QLabel("参考音频（3–10 秒干净干声）"))
        r1 = QHBoxLayout()
        self.ref_audio = QLineEdit(self.cfg.ref_audio)
        r1.addWidget(self.ref_audio)
        b_ref = QPushButton("选择…")
        b_ref.clicked.connect(self.pick_ref_audio)
        r1.addWidget(b_ref)
        kb.addLayout(r1)
        kb.addWidget(QLabel("参考音频逐字稿（可留空）"))
        self.ref_text = QLineEdit(self.cfg.ref_text)
        kb.addWidget(self.ref_text)
        v.addWidget(self.clone_box)

        v.addWidget(QLabel("输出目录"))
        out_row = QHBoxLayout()
        self.out_edit = QLineEdit(self.cfg.effective_output_dir())
        out_row.addWidget(self.out_edit)
        b_out = QPushButton("选择…")
        b_out.clicked.connect(self.pick_output_dir)
        out_row.addWidget(b_out)
        v.addLayout(out_row)

        v.addWidget(QLabel("批量分镜脚本（可选，用于按镜重配）"))
        sb_row = QHBoxLayout()
        self.sb_edit = QLineEdit(self.cfg.storyboard)
        sb_row.addWidget(self.sb_edit)
        b_sb = QPushButton("选择…")
        b_sb.clicked.connect(self.pick_storyboard)
        sb_row.addWidget(b_sb)
        v.addLayout(sb_row)

        self.align_check = QCheckBox("按原视频每镜时长对齐（atempo）")
        self.align_check.setChecked(self.cfg.align_durations)
        v.addWidget(self.align_check)

        hint = QLabel("模型与运行时位于本地 SSD；「▶ 试听」会生成一句示例并立即播放。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        v.addWidget(hint)
        v.addStretch(1)
        return scroll

    def _build_right(self) -> QWidget:
        card, v = self._card()
        v.addWidget(QLabel("② 文本与合成"))
        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText(
            "输入要配音的文字，点「合成单句」试听；或点「按分镜批量合成」生成整片配音。")
        v.addWidget(self.text_edit, 2)

        row = QHBoxLayout()
        self.single_btn = QPushButton("合成单句")
        self.single_btn.setObjectName("Primary")
        self.single_btn.clicked.connect(self.synthesize_single)
        row.addWidget(self.single_btn)

        self.batch_btn = QPushButton("按分镜批量合成")
        self.batch_btn.clicked.connect(self.synthesize_batch)
        row.addWidget(self.batch_btn)

        self.play_btn = QPushButton("试听上次结果")
        self.play_btn.clicked.connect(self.play_last)
        row.addWidget(self.play_btn)

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        row.addWidget(self.cancel_btn)
        row.addStretch(1)
        v.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        v.addWidget(self.progress)

        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMaximumHeight(170)
        self.log_edit.setPlaceholderText("运行日志、试听与进度会显示在这里。")
        v.addWidget(self.log_edit, 1)

        foot = QHBoxLayout()
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("Hint")
        foot.addWidget(self.status_label)
        foot.addStretch(1)
        b_open = QPushButton("打开输出目录")
        b_open.clicked.connect(self.open_output_dir)
        foot.addWidget(b_open)
        v.addLayout(foot)
        return card

    # -------------------------------------------------------------- helpers
    def _reload_custom_voices(self, keep: str = "") -> None:
        self._custom_voices = syn.load_custom_voices()
        self.custom_voice_combo.blockSignals(True)
        self.custom_voice_combo.clear()
        if not self._custom_voices:
            self.custom_voice_combo.addItem("（尚未导入，点下方导入）", "")
        for v in self._custom_voices:
            self.custom_voice_combo.addItem(v.name, v.name)
        if keep:
            idx = self.custom_voice_combo.findData(keep)
            if idx >= 0:
                self.custom_voice_combo.setCurrentIndex(idx)
        self.custom_voice_combo.blockSignals(False)

    def _collect(self) -> None:
        c = self.cfg
        c.mode = self.mode_combo.currentData() or "custom"
        c.speaker = self.speaker_combo.currentData() or "Serena"
        c.instruct = (self.instruct_edit.text().strip() if c.mode == "custom"
                      else self.design_edit.text().strip() or syn.DEFAULT_DESIGN)
        if c.mode == "clone" and self.custom_voice_combo.currentData():
            v = next((x for x in self._custom_voices
                      if x.name == self.custom_voice_combo.currentData()), None)
            if v:
                c.ref_audio = v.ref_audio
                c.ref_text = v.ref_text
                self.ref_audio.setText(v.ref_audio)
                self.ref_text.setText(v.ref_text)
        else:
            c.ref_audio = self.ref_audio.text().strip()
            c.ref_text = self.ref_text.text().strip()
        c.output_dir = self.out_edit.text().strip()
        c.storyboard = self.sb_edit.text().strip()
        c.align_durations = self.align_check.isChecked()
        syn.save_config(c)

    def _on_mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        self.custom_box.setVisible(mode == "custom")
        self.design_box.setVisible(mode == "design")
        self.clone_box.setVisible(mode == "clone")

    def _on_style_changed(self) -> None:
        label = self.style_combo.currentData()
        self.design_edit.setText(dict(syn.STYLE_PRESETS).get(label, syn.DEFAULT_DESIGN))

    def pick_ref_audio(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择参考音频", "", "音频 (*.wav *.mp3 *.flac *.m4a)")
        if p:
            self.ref_audio.setText(p)

    def pick_output_dir(self) -> None:
        p = QFileDialog.getExistingDirectory(self, "选择输出目录", self.out_edit.text())
        if p:
            self.out_edit.setText(p)

    def pick_storyboard(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择分镜脚本", self.sb_edit.text(), "JSON (*.json)")
        if p:
            self.sb_edit.setText(p)

    def open_output_dir(self) -> None:
        _reveal(self.cfg.effective_output_dir())

    def play_last(self) -> None:
        if self.last_wav:
            try:
                syn.play_wav(self.last_wav)
            except Exception as exc:
                self._append(f"播放失败：{exc}")

    def _append(self, msg: str) -> None:
        if msg:
            self.log_edit.appendPlainText(msg)

    def _set_busy(self, busy: bool) -> None:
        for b in (self.single_btn, self.batch_btn, self.check_btn):
            b.setEnabled(not busy)
        for b in self.findChildren(QPushButton):
            if b.text() == "▶ 试听":
                b.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.progress.setVisible(busy)
        if busy:
            self.progress.setValue(0)

    def _start(self, worker: SynthesisWorker, preview: bool = False) -> None:
        self.worker = worker
        self._preview_mode = preview
        worker.log.connect(self._append)
        worker.log.connect(self.status_label.setText)
        worker.done.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        self._set_busy(True)
        worker.start()

    def _on_done(self, res: dict) -> None:
        was_preview = self._preview_mode
        self._preview_mode = False
        self._set_busy(False)
        kind = res.get("type")
        if kind == "cancelled":
            self.status_label.setText("已取消")
            self._append("已取消")
            return
        if kind == "check":
            ok = bool(res.get("cuda"))
            models = res.get("models", {})
            line = (f"环境自检：CUDA={'可用' if ok else '不可用'}"
                    + (f"（{res.get('gpu')}）" if res.get("gpu") else "")
                    + " · 模型：" + ", ".join(f"{k}={'就绪' if v else '缺失'}"
                                           for k, v in models.items()))
            self.status_label.setText(line)
            self._append(line)
            return
        path = str(res.get("file") or "")
        if path and os.path.isfile(path):
            self.last_wav = path
            label = "试听完成，正在播放" if was_preview else "完成"
            self.status_label.setText(f"{label}：{path}")
            self._append(f"{label}：{path}")
            if was_preview:
                try:
                    syn.play_wav(path)
                except Exception as exc:
                    self._append(f"播放失败：{exc}")
        else:
            self.status_label.setText(f"完成：{res.get('count', 0)} 段")
            self._append(f"完成：{res.get('count', 0)} 段，时间线：{res.get('timeline', '')}")

    def _on_failed(self, msg: str) -> None:
        self._preview_mode = False
        self._set_busy(False)
        self.status_label.setText("合成失败")
        self._append("错误：" + msg)

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancel()

    def check_env(self) -> None:
        self._collect()
        self._start(SynthesisWorker(self.cfg, "check"))

    # -------------------------------------------------------------- audition
    def _voice_key(self) -> str:
        mode = self.mode_combo.currentData()
        if mode == "custom":
            return "custom_" + (self.speaker_combo.currentData() or "Serena")
        if mode == "design":
            return "design_" + (self.style_combo.currentData() or "style")
        return "clone_" + (self.custom_voice_combo.currentData() or "ref")

    def preview_voice(self) -> None:
        """Generate a short audition clip for the currently selected voice."""
        self._collect()
        key = self._voice_key()
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", key).strip("_") or "voice"
        cached = os.path.join(self.cfg.effective_output_dir(), "preview", f"{slug}.wav")
        if os.path.isfile(cached) and os.path.getsize(cached) > 4096:
            self.last_wav = cached
            self.status_label.setText(f"播放缓存试听：{cached}")
            try:
                syn.play_wav(cached)
            except Exception as exc:
                self._append(f"播放失败：{exc}")
            return
        self._append(f"正在生成试听片段（{key}）…")
        self._start(SynthesisWorker(self.cfg, "single", text=syn.PREVIEW_TEXT, out=cached),
                    preview=True)

    # ----------------------------------------------------- custom voice lib
    def import_voice(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self, "选择本人授权的参考音频（3–10 秒干声）", "",
            "音频 (*.wav *.mp3 *.flac *.m4a)")
        if not p:
            return
        default = Path(p).stem
        name, ok = QInputDialog.getText(self, "导入音色", "给这个音色起个名字：", text=default)
        if not ok or not name.strip():
            return
        ref_text, ok2 = QInputDialog.getText(
            self, "参考音频逐字稿", "输入这段音频的逐字稿（可留空，留空则只用声纹）：")
        if not ok2:
            return
        try:
            voice = syn.import_custom_voice(name, p, ref_text)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self._reload_custom_voices(keep=voice.name)
        idx = self.custom_voice_combo.findData(voice.name)
        if idx >= 0:
            self.custom_voice_combo.setCurrentIndex(idx)
        self.status_label.setText(f"已导入音色：{voice.name}，可点「▶ 试听」")
        self._append(f"已导入音色：{voice.name}（{voice.ref_audio}）")

    def delete_voice(self) -> None:
        name = self.custom_voice_combo.currentData()
        if not name:
            return
        syn.delete_custom_voice(name)
        self._reload_custom_voices()
        self.status_label.setText(f"已删除音色：{name}")

    # --------------------------------------------------------------- actions
    def synthesize_single(self) -> None:
        text = self.text_edit.toPlainText().strip()
        if not text:
            self.status_label.setText("请先输入要合成的文字")
            return
        self._collect()
        out = os.path.join(self.cfg.effective_output_dir(), "preview.wav")
        self._start(SynthesisWorker(self.cfg, "single", text=text, out=out))

    def synthesize_batch(self) -> None:
        self._collect()
        if not os.path.isfile(self.cfg.storyboard):
            self.status_label.setText("分镜脚本不存在，请先选择 JSON 文件")
            return
        self._start(SynthesisWorker(
            self.cfg, "batch", out_dir=self.cfg.effective_output_dir(),
            align_durations=self.cfg.align_durations,
        ))
