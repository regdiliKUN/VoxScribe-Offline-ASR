[简体中文](README.md) | [English](README.en.md) | **日本語**

# VoxScribe · Windows オフライン音声文字起こし

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/Windows-10%2F11%20x64-0078D6)
![Offline](https://img.shields.io/badge/100%25-offline-brightgreen)

**録音 / 音声の読み込み → ローカルで認識 → 表示、コピー、TXT / SRT / JSON / Markdown で書き出し。**
Python のインストール不要、ネット接続不要、アカウント不要。音声とテキストがあなたの PC の外に出ることはありません。

> **注意：** 画面は現在 **中国語** です。同梱のエンジンは中国語向けに調整されていますが英語にも対応します（SenseVoice と Qwen3-ASR は多言語対応）。日本語の精度は保証していません。

---

## ダウンロード

| 版 | ダウンロード | 説明 |
|---|---|---|
| **単一ファイル EXE（入門におすすめ）** | [VoxScribe-Standalone.exe](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/download/v1.0.1/VoxScribe-Standalone.exe) | 本当に単一の EXE で、ダブルクリックですぐ使える。SenseVoice + Paraformer の 2 エンジン、VAD、ffmpeg を内蔵 |
| **完全ポータブル版（精度重視におすすめ）** | [VoxScribe-Portable-win64.zip](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/download/v1.0.1/VoxScribe-Portable-win64.zip) | 解凍して `VoxScribe.exe` をダブルクリック。さらに **Qwen3-ASR 0.6B 最高精度エンジン**を含む |
| チェックサム | [SHA256SUMS.txt](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/download/v1.0.1/SHA256SUMS.txt) | 2 つのリリースパッケージの SHA-256。ダウンロード後に完全性を確認できる |
| 全バージョン | [Releases ページ](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/latest) | 過去のバージョン、ソースのアーカイブ |

> どちらも**インストール不要のポータブルソフト**です：Python も、VC++ ランタイムのインストールも、管理者権限も不要です。
> 単一ファイル版は初回起動時に内蔵モデルを展開するため（約 10〜30 秒）、その後は普通に起動します。
> ポータブル版のほうが起動が速く、モデルは同じフォルダの `models/` にあるので削除しないでください。

---

## 使い方

1. 上のどちらかの版をダウンロードします。単一ファイル版は `VoxScribe-Standalone.exe` をそのままダブルクリック。
   ポータブル版は任意のフォルダ（特殊な記号を含まないパスを推奨）に解凍してから `VoxScribe.exe` をダブルクリックします。
2. **初回実行時にデスクトップへ `VoxScribe` のショートカットを自動作成します**。
   ショートカットを右クリック →「ファイルの場所を開く」で EXE のあるフォルダに直接移動します
   （ショートカットのターゲットはランチャーではなく EXE 本体です）。
3. 音声を用意します（どちらか）：
   - 「● 开始录音」（録音開始）をクリック。「麦克风」（マイク）のドロップダウンで入力デバイスを選び、レベルメーターを見ながら話して「■ 停止录音」（録音停止）をクリック。
     録音は自動で保存され、すぐに文字起こしが始まります。
   - 「导入音频文件…」（音声ファイルを読み込む…）をクリックするか、ファイルをウィンドウに直接ドラッグ。対応形式：
     WAV / MP3 / FLAC / OGG / Opus / M4A / AAC / WMA / AIFF / MP4 / MKV / MOV / AVI / WebM など。
4. 右上で認識エンジンを選び、「开始转写」（文字起こし開始）をクリック。長い音声は無音で自動分割して区間ごとに認識し、いつでも「取消」（キャンセル）できます。
5. 結果欄は編集可能で、「显示时间戳」（タイムスタンプを表示）にチェックしたり「复制全文」（全文コピー）したりできます。
   「导出 ▾」（書き出し）で TXT / SRT / JSON / Markdown を選び、書き出し後は保存先フォルダもワンクリックで開けます。
6. 「历史」（履歴）で過去の文字起こしを表示 / 削除、「设置」（設定）でエンジン、言語、テーマ、文字コード、VAD、自動コピーなどを切り替えます。

### コマンドライン（上級 / 一括処理）

どちらの版も画面なしのモードを内蔵しており、一括の文字起こしや自動化に使えます：

```bat
VoxScribe.exe --version
VoxScribe.exe --cli --selftest
VoxScribe.exe --cli --verify-models
VoxScribe.exe --cli -i "D:\録音\会議.mp3" --engine auto -o "D:\出力\会議.txt"
VoxScribe.exe --cli -i "D:\録音\会議.mp3" --engine qwen3 --timestamps -o "D:\出力\会議.srt"
VoxScribe.exe --cli --create-shortcut
```

`--selftest` は JSON（バージョン、パッケージ版かどうか、モデルの可用性、完全性、ffmpeg、デスクトップのパス、ログのパス）を出力します。
出力の文字コードは既定で BOM 付き UTF-8（Excel / メモ帳に優しい）で、設定で UTF-8 または GB18030 に変えられます。

---

## 認識エンジンと選定の根拠

モデルは「思いつき」で選んでいません。まずネットで調査し、自作の**正解付き中国語 / 英語の評価セット 39 本**
（強いノイズ、8 kHz の電話帯域、16 kbps の MP3、残響、1.3 倍速、重なった話し声、無音、44.1 kHz ステレオを含む）
で 9 つの候補エンジンを統一して CER / RTF で比較しました。詳しいデータは [`docs/RESEARCH.md`](docs/RESEARCH.md)（中国語）を参照。

| エンジン | パラメータ数 / 容量 | 実測の結果 | 向いている用途 |
|---|---|---|---|
| **Qwen3-ASR 0.6B int8**（既定、完全版） | 0.6B / 約 840 MB | 39 本で CER **0.0000**。強いノイズ / 無音でも幻聴ゼロ。句読点付き | 最高の正確さ、方言や中英混在 |
| **SenseVoice-Small int8** | 234M / 約 229 MB | 39 本で CER 0.0085。約 47 倍速。多言語 + 句読点 + ITN | バランスの第一候補。単一ファイル版の既定 |
| **Paraformer-small int8** | 220M / 約 79 MB | 39 本で CER 0.0012。約 125 倍速 | 低スペックの PC、非常に長い音声の一括処理 |

**Whisper を既定にしない理由**：公開ベンチマークでは Whisper-large-v3 の WenetSpeech 会議セットでの CER は約
18.87% で、中国語専用モデルなら 5% 以内に抑えられます。また調査では、SenseVoice/FunASR の CPU 上での速度が
Whisper の GPU 上での速度より速いことも分かりました。Whisper のエコシステムは中国語の既定ではなく、多言語の受け皿として向いています。

**自動フォールバック**：どのエンジンでも、モデルの欠落、ファイルの破損、実行時のエラーがあれば、次に使えるエンジンへ自動で切り替え、
結果欄に通知を表示します。破損したモデルは `models/manifest.json` のサイズ / SHA-256 検証で事前に見つけます。

---

## プロジェクト構成

```
VoxScribe/
├── src/voxscribe/
│   ├── main.py                  # GUI / CLI の 2 つの入口
│   ├── core/
│   │   ├── audio.py             # 読み込み、リサンプリング、録音、VAD による区切り
│   │   ├── transcriber.py       # 区間ごとの文字起こし、進捗、キャンセル、耐障害性
│   │   ├── export.py            # TXT/SRT/JSON/MD のアトミックな書き出し
│   │   ├── config.py            # クラッシュに強い設定
│   │   ├── history.py           # SQLite によるローカル履歴
│   │   ├── shortcut.py          # デスクトップの .lnk 作成 + 読み戻し検証
│   │   └── integrity.py         # モデルのサイズ / SHA-256 検証
│   ├── engines/{base,sherpa_engines,manager}.py
│   └── ui/{app,styles}.py       # PySide6 の画面
├── scripts/
│   ├── download_models.py       # 公式リリースからモデルパッケージを再構築（レジューム対応）
│   └── build.py                 # PyInstaller による単一ファイル / ポータブル版のビルド
├── tests/                       # 自動テスト（詳しくは docs/TEST_REPORT.md）
├── docs/{RESEARCH,ARCHITECTURE,ITERATIONS,ITERATION_REPORT_23_42,ITERATION_REPORT_43_62,ITERATION_REPORT_63_82,TEST_REPORT}.md
├── models/                      # manifest.json + 説明をコミット。重みはスクリプトでダウンロード
├── README.md / LICENSE / NOTICE.md / requirements.txt
```

---

## ソースからのビルド

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install pyinstaller pillow pytest imageio-ffmpeg

:: モデルのダウンロード（--all は Qwen3 を含め約 1.2 GB、--light は約 310 MB のみ）
.venv\Scripts\python.exe scripts\download_models.py --all
.venv\Scripts\python.exe scripts\download_models.py --verify

:: テスト
.venv\Scripts\python.exe -m pytest tests -q

:: パッケージ化
.venv\Scripts\python.exe scripts\build.py --mode all
```

成果物は `dist/standalone/`、`dist/portable/`、`dist/VoxScribe-Portable-win64.zip` にあります。

---

## よくある質問

| 現象 | 対処 |
|---|---|
| 初回起動が遅い | 単一ファイル版は内蔵モデルの展開が必要です。ポータブル版なら数秒で起動します |
| 「認識モデルが見つかりません」と出る | ポータブル版は `models/` が EXE と同じ階層にあるか確認し、完全なパッケージをダウンロードし直してください |
| モデルファイルが不完全と出る | ダウンロードが途中で切れています。`--cli --verify-models` でファイルを特定してダウンロードし直してください |
| 録音ボタンでエラーになる | Windows の「設定 → プライバシー → マイク」の権限と、デバイスを他のプログラムが占有していないかを確認してください |
| M4A / MP4 の読み込みに失敗する | ffmpeg が必要です（単一ファイル版は EXE に内蔵、ポータブル版は `_internal\ffmpeg.exe`。どちらも同梱済み）。WAV/MP3/FLAC は libsndfile でネイティブにデコードするので ffmpeg は不要です |
| デスクトップにショートカットがない | 「工具 → 创建/修复桌面快捷方式」（ツール → デスクトップショートカットの作成 / 修復）、またはコマンドラインで `--cli --create-shortcut` |
| 認識結果が空 | まずレベルメーターが動いているか確認してください。非常に静かな / 遠くからの録音は Qwen3 エンジンに変えてみてください |

ログの場所：`%LOCALAPPDATA%\VoxScribe\voxscribe.log`（設定 / 履歴も同じフォルダにあります）。

---

## ライセンスと謝辞

本プロジェクトのコードは AGPL-3.0 ライセンスです。サードパーティのコンポーネントとモデルのライセンスは [`NOTICE.md`](NOTICE.md) を参照してください。
k2-fsa/sherpa-onnx、FunAudioLLM/SenseVoice、modelscope/FunASR、
QwenLM/Qwen3-ASR、Silero VAD、Qt、FFmpeg などのオープンソースコミュニティに感謝します。

**改良の記録**：[`docs/ITERATIONS.md`](docs/ITERATIONS.md) ·
**品質改良レポート（第 23–42 回）**：[`docs/ITERATION_REPORT_23_42.md`](docs/ITERATION_REPORT_23_42.md) ·
**深掘り改良レポート（第 43–62 回）**：[`docs/ITERATION_REPORT_43_62.md`](docs/ITERATION_REPORT_43_62.md) ·
**第 3 弾改良レポート（第 63–82 回）**：[`docs/ITERATION_REPORT_63_82.md`](docs/ITERATION_REPORT_63_82.md) ·
**テストレポート**：[`docs/TEST_REPORT.md`](docs/TEST_REPORT.md) ·
**技術調査**：[`docs/RESEARCH.md`](docs/RESEARCH.md)（いずれも中国語）
