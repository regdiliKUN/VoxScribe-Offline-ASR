# VoxScribe 架构与代码质量严苛评估

## 自检证据链

迭代打磨的每一轮自检都产生机器可读的执行证据：check 脚本的 SHA-256、字符数、
退出码、耗时与解释器版本，随轮次写入 `docs/DELIVERABLE_REFINEMENT.md` 的自检行。
证据引入之前的轮次诚实标注为「历史轮次，补录前无执行证据」，不回填虚构指纹——
区分「有据」与「无据」的边界，是可信审计的前提。

- 证据覆盖率：`python scripts/check_project_meta.py --summary` 的
  `evidence_rounds` / `unverified_rounds`（两者之和恒等于打磨总轮次）。
- 对当前树重新取证：`python scripts/verify_deliverables.py --fast`。
- 证据不可伪造：门禁对畸形 sha256 与审计说明漂移均有隔离反证用例。

## 阅读导航

- [评估基线](#评估基线) — 快照、运行时与测试数
- [评估范围与未覆盖项](#评估范围与未覆盖项) — 哪些结论没有被实测覆盖
- [1. 架构设计](#1-架构设计) · [2. 代码质量](#2-代码质量) · [3. 性能](#3-性能)
- [4. 安全性](#4-安全性) · [5. 可维护性](#5-可维护性) · [6. 可扩展性](#6-可扩展性)
- [残余债项总表](#残余债项总表) — 未修问题的统一排期表
- [总体结论](#总体结论) — 六维度评分
- [终审：全量回归发现的跨轮副作用](#终审全量回归发现的跨轮副作用)
- [交付物清单与验证状态](#交付物清单与验证状态)
- [附：复现方式](#附复现方式)

> 评估对象：`VoxScribe` v1.0.4（第 1–82 轮迭代后的基线，188 项测试全绿）。
> 评估方式：逐行阅读 `src/`（3,714 行）、`scripts/`、`tests/`（2,216 行）与全部文档，
> 运行全量回归，并对每个发现做可复现的故障注入验证。
> 结论先行：**这是一个工程完成度远高于同类个人项目、但仍带有"迭代补丁堆叠"痕迹的代码库**。
> 前 82 轮修掉了大量显性问题，本轮复审又完成 123 轮原子优化（第 83–205 轮，
> 含终审追加的 4 轮回归修复与文档/CI 加固），其中 3 个是长期潜伏的重大正确性缺陷
> （详见 P0 列表与下方「评估基线」）。

---

## 评估基线

| 项 | 值 |
|---|---|
| 评估对象 | `VoxScribe` v1.0.4 |
| 源码基线 commit | `a5e9e468e9c3a820580bbd63ea29194a3f1dfc40` |
| 迭代前既有测试 | 188 项，全部通过（118.19 s） |
| 迭代后完整回归 | 311 项，全部通过，退出码 0 |
| 运行时 | Python 3.13.14 / Windows-10-10.0.19045-SP0 |
| 评审规模 | `src/` 3,714 行 · `scripts/` · `tests/` 2,216 行 · 全部文档 |
| 工具依赖 | 见 `requirements-dev.txt`（测试 / 打包 / 静态检查） |

> 评分与问题清单以该 commit 为准；源码基线变化后必须重新校准，不要把本表当作长期有效的事实。

---

## 评估范围与未覆盖项

**已覆盖**：六维度静态评审（`src/` / `scripts/` / `tests/` 逐行阅读）、188 项既有回归、123 轮原子自检与全项目导入扫描、全量回归退出码 0、模型完整性命令与打包脚本的路径/清单静态检查。

**未覆盖（明确声明）**：

| 未覆盖项 | 原因 | 对结论的影响 |
|---|---|---|
| 真实多小时音频的 CER / RTF 复测 | `evaluate.py` 需真实模型权重，仓库不含权重 | 性能维度结论来自代码路径分析，不是 profiler 实测 |
| 渗透测试 / 模糊测试 | 威胁模型是离线单用户桌面程序 | 安全维度结论来自静态威胁建模，不代表已验证利用难度 |
| 内存 / CPU 微基准 | 缺少可复现基准集 | 「≈2×」「10.5×」等数字沿用项目历史记录，本轮未重测 |
| 非 Windows 平台运行时 | 产品面向 Windows；`winreg` 已延迟导入但快捷方式/GUI 仍依赖 Win32 | 可移植性只做到「可导入」，不等于「可运行」 |
| 全新机器的 EXE 安装与开机自启 | 已有打包端到端测试，但没有干净虚拟机验收 | 发行形态风险需发布前单独验收 |

---

## 1. 架构设计

### 现状
分层清晰：入口 `main.py` → 表现层 `ui/app.py` → 编排层 `core/transcriber.py` →
输入层 `core/audio.py` / 引擎层 `engines/*` → 支撑层（config/history/export/…）。
引擎以 `EngineSpec` + `BaseEngine` 声明式注册，具备自动降级；
`TranscriptionPipeline` 通过回调与 `threading.Event` 提供进度和取消。
这些设计是正确的，且优于大多数同类桌面 ASR 项目。

### 问题
| 编号 | 严重度 | 问题 | 证据 | 修复轮次 |
|---|---|---|---|---|
| A1 | **P0** | **神经 VAD 状态跨文件泄漏**：第 55 轮引入全局缓存模型，但从未调用 `reset()`；sherpa-onnx `VadModel` 是有状态的，连续转写两个文件时第二个文件继承第一个的静音/语音计数 | `audio.py::silero_vad_segments` | 97 |
| A2 | **P0** | **关闭 VAD 时完全不切分长音频**：`use_vad=False` 直接返回整段，6 小时录音被一次性送入有 token 上限的 Qwen3，内存与输出均失控 | `audio.py::segment_audio` | 100 |
| A3 | **P0** | **引擎层重复实现绕过完整性守卫**：第 64/69 轮在 `integrity.py` 修了 `int(inf)` 与 stat 竞态，`EngineSpec.integrity_issues()` 仍用裸 `int()` 与无保护 `stat()`，一个畸形 manifest 就能让全部引擎不可用 | `engines/base.py` | 148 |
| A4 | P1 | 尾部补偿、短段吸收、首段合并三条分支都可能生成超过 `max_segment_seconds` 的片段，切分契约在边界上不成立 | `audio.py::segment_audio` | 101/102/103 |
| A5 | P1 | `ui/app.py` 728 行单文件 God Object，同时承担窗口构建、录音状态机、历史、导出、设置、快捷方式，缺少 presenter/controller 分层 | `ui/app.py` | 记录为架构债 |
| A6 | P2 | 只读查询带写副作用：`_candidate_model_dirs()` 会 mkdir 用户数据目录 | `core/paths.py` | 146 |
| A7 | P2 | 缺少 `pyproject.toml`，包不可 `pip install -e .`，没有统一的项目元数据与工具配置 | 仓库根目录 | 197 |

### 评价
架构骨架是对的，问题集中在**"同一份逻辑被复制多处、后续只修其中一处"**——
`int()` 守卫、`stat()` 竞态、时间有限性、日志级别同步都出现过这种跨轮回归。
建议后续引入单一事实源（如 `core/guards.py` 统一数值守卫）并禁止在业务层重写。

---

## 2. 代码质量

### 现状
类型标注完整、异常层次清晰（`VoxScribeError` 带 `user_message/detail/code`）、
原子写入与 SQLite WAL 都被正确使用，测试用例覆盖面在个人项目中属上乘。

### 问题
| 编号 | 严重度 | 问题 | 修复轮次 |
|---|---|---|---|
| C1 | P1 | `AudioData.duration` 对 `sample_rate=0` 除零；`peak/rms` 被单个 NaN 污染；`NaN < 1e-4` 为假导致损坏数据被当有效语音送入推理 | 83–86 |
| C2 | P1 | `Settings.clamp()` 不校验布尔字段，`"false"` 经 `bool()` 为真，开关被静默反转；也不校验字符串字段类型 | 114/115/120 |
| C3 | P1 | `load()` 把 OSError（文件短暂锁定）也当成配置损坏，隔离 `settings.json` 并清空用户全部偏好 | 117 |
| C4 | P1 | `_session()` 异常路径不 rollback；`EngineAttempt` 可变；`__import__("os")` 动态导入 | 134/160/149 |
| C5 | P2 | `join_texts` 用字符串累加拼接，2000 段时 O(n²)；`normalize` 重复全数组扫描 | 见 112 / 记录为性能债 |
| C6 | P2 | `resample`/`Recorder`/`segment_audio` 入口缺参数校验，畸形设置可造成除零、死循环 | 87/94/99 |
| C7 | P2 | 多处宽泛 `except Exception` 吞掉真实故障（历史写入、进度回调），只留 warning | 记录为可观测性债 |

### 评价
"崩溃安全"是项目自我承诺，但承诺是逐字段、逐方法手工维持的，缺一个就漏一个。
本轮把数值/布尔/字符串/路径守卫集中补齐，并用 123 个独立行为断言锁定，
使承诺从"文档描述"变成"可回归的契约"。

---

## 3. 性能

### 已有优化（基线）
MP3 走 libsndfile 比 ffmpeg 快 10.5×；录音采样计数 O(n²)→O(1)；
`clean_text`/引擎探测/`asdict` ≈2×；VAD 模型缓存；引擎并发创建加锁。

### 仍存在的问题
| 编号 | 问题 | 改进 | 修复轮次 |
|---|---|---|---|
| P1 | 超长音频在**整段解码进内存之后**才做 6 小时校验，100 小时文件先吃 23 GB | 用 `sf.info()` 元数据前置拒绝 | 91 |
| P2 | `selftest` 每个引擎做 4 次探测（3 引擎共 12 次 manifest/stat 扫描） | 改为每引擎 1 次 | 163 |
| P3 | `missing_summary` 每次 UI 刷新重读 3 次 manifest | 全部可用时直接返回，复用缓存 | 155 |
| P4 | `normalize` 峰值除法后仍做一次全数组 max+clip | 单次原地 clip | 112 |
| P5 | 引擎加载、VAD 缓存均无容量上界，长时间会话可能堆积 ONNX 实例 | VAD 缓存上限 8 | 96 |
| P6 | 全量回归 118 s，其中 17 项依赖真实模型/打包 EXE；无单元测试/集成测试分层 | 新增纯逻辑回归文件，可单独秒级运行 | 见测试文件 |

### 评价
性能问题的共性是**"热路径上做了本可避免的重复 I/O 与重复遍历"**。
修复后冷启动自检与长音频导入的确定性显著提升；未做微基准的部分（如 join_texts）
已列为后续债项，不在本轮虚报收益。

---

## 4. 安全性

> 威胁模型：完全离线、单用户 Windows 桌面程序；攻击者可通过**恶意音频文件、
> 恶意文件名、被篡改的本地配置/清单、当前工作目录投毒**影响进程。

| 编号 | 严重度 | 问题 | 修复轮次 |
|---|---|---|---|
| S1 | **P0** | **二进制投毒**：`shutil.which("ffmpeg")` 可能解析到当前工作目录的伪造 `ffmpeg.exe`，被直接执行 | 107/145 |
| S2 | P1 | **文件名欺骗**：导出文件名未过滤 RTL Override / 零宽字符，`.exe` 可显示成 `.txt` | 123 |
| S3 | P1 | **模型路径越界**：清单条目挡住了绝对路径与 `..`，但 `models/` 内符号链接可读任意系统文件 | 143 |
| S4 | P1 | **资源路径穿越**：`resource_path()` 无任何校验 | 144 |
| S5 | P1 | **快捷方式路径穿越**：`create_shortcut(name=...)` 接受 `../evil.lnk`，可在桌面外写文件 | 171 |
| S6 | P1 | **资源耗尽**：ffmpeg 解码无时长上限，恶意容器可填满临时磁盘 | 89 |
| S7 | P1 | **不可逆数据删除**：`convert_to_wav` 解码失败时无条件 `unlink(dst)`，会删掉调用方已有文件 | 106 |
| S8 | P2 | 日志级别、`--log-level` 可注入 logging 模块属性名导致启动崩溃 | 116/162/174 |
| S9 | P2 | `os.startfile` 打开用户可控路径时未校验是目录，可触发任意文件关联执行 | 195 |
| S10 | P2 | manifest 用普通 `write_text` 覆盖，断电留下半截 JSON 会把全部模型误报损坏 | 176 |
| S11 | P2 | tar 解压未限制单个 member 大小；缓存归档仅按 >1024 字节判定有效 | 184/185 |
| S12 | P2 | 设置字符串无长度上限，可被用作内存/磁盘放大 | 120 |

### 已知且**未**在本轮修改的风险（需明确记录）

| 编号 | 风险 | 严重度 | 为何本轮不改 | 建议处置 |
|---|---|---|---|---|
| R1 | `--desktop` / `--target` 允许在任意目录创建指向任意 EXE 的快捷方式 | P1 | 三个既有端到端测试（含打包 EXE 测试）依赖它做隔离，贸然加门控会破坏回归 | 下一发版周期改为仅源码模式可用，或增加环境变量门控 |
| R2 | 模型 manifest 无签名，SHA-256 只防意外截断、不防主动篡改 | P2 | 离线单用户场景下可接受 | 若引入自动更新，必须补签名校验 |

> R1 / R2 已同步登记在「残余债项总表」，避免两处口径分叉。

---

## 5. 可维护性

| 编号 | 问题 | 修复轮次 |
|---|---|---|
| M1 | 没有 `pyproject.toml`：无包元数据、无 pytest/ruff/coverage 统一配置 | 197 |
| M2 | 测试/构建依赖散落在 README 的一句话里，版本完全不固定 | 198 |
| M3 | 没有 CI 配置，188 项测试只能靠人工本地跑 | 199 |
| M4 | `docs/TEST_REPORT.md` 与 README 的版本/测试数多次漂移（第 62 轮已修一次） | 200（本报告统一口径） |
| M5 | `.gitignore` 未覆盖 `.bad` 隔离文件、`_previous_*` 构建归档、覆盖率/缓存产物 | 201 |
| M6 | UI 设置对话框只暴露 9 个字段，而 `Settings` 有 24 个字段；`silence_guard_db`、`max_segment_seconds`、`threads` 等永远无法在界面修改 | 记录为功能债 |
| M7 | `get_store()` 全局单例无锁；`setup_logging` 全局 `_CONFIGURED` 无锁 | 118（前者已修） |

### 评价
文档数量不少，但"文档即事实源"的链条脆弱：迭代记录里声称 `missing_summary` 复用缓存，
代码并未实现（第 155 轮修正）；声称日志级别同步，首次配置分支仍漏（第 173 轮修正）。
**建议把关键不变量写成测试而不是散文**——本轮新增的 123 个独立断言正是这个方向。

---

## 6. 可扩展性

| 编号 | 问题 | 修复轮次 |
|---|---|---|
| E1 | `SUPPORTED_SUFFIXES` / `LIBSNDFILE_SUFFIXES` 漏掉 AMR/AC3/M4B/WavPack 等常见格式，用户无法导入 ffmpeg 明明支持的容器 | 110/111 |
| E2 | 用户数据目录不可配置，只读 U 盘/受管环境无法运行；已有 `VOXSCRIBE_MODELS` 却无数据目录对应能力 | 147 |
| E3 | `winreg` 顶层导入使 `core.shortcut` 无法在非 Windows 平台导入，阻碍 CI/跨平台打包 | 169 |
| E4 | 引擎注册表 `SPECS` 与配置白名单 `VALID_ENGINES` 手工同步（靠一条测试兜底），新增引擎需改两处 | 记录为架构债 |
| E5 | 没有插件/协议抽象：音频输入、导出格式、引擎后端都是硬编码分支，新增格式要改多个 `if/elif` | 记录为架构债 |
| E6 | 历史记录无分页 UI（DB 层有分页）；无批量导入/批处理 CLI（只能一次一个 `-i`） | 记录为功能债 |

---

## 残余债项总表

> 正文中标为「记录为架构债 / 功能债 / 性能债」的条目集中列在这里。它们**不属于**本轮 123 轮的修复范围，需要一次有计划的架构重构。

| 编号 | 债项 | 类型 | 优先级 | 建议动作 |
|---|---|---|---|---|
| A5 | `ui/app.py` 728 行 God Object | 架构 | P1 | 抽 presenter / controller，按窗口构建、录音状态机、历史、导出切分 |
| C5 | `join_texts` 字符串累加，2000 段时 O(n²) | 性能 | P2 | 改为列表收集 + `join`，并补大输入基准 |
| C7 | 多处宽泛 `except Exception` 只留 warning | 可观测性 | P2 | 收窄异常类型，关键路径上报而是吞掉 |
| E4 | `SPECS` 与 `VALID_ENGINES` 双事实源 | 架构 | P1 | 由注册表派生白名单，去掉手工同步 |
| E5 | 音频输入 / 导出 / 引擎后端无协议抽象 | 架构 | P1 | 定义 Protocol + 注册表，消除 `if/elif` 分支 |
| E6 | 历史无分页 UI、无批量导入 CLI | 功能 | P2 | DB 层已有分页，补 UI 与 `-i` 多值支持 |
| M6 | 设置对话框只暴露 9 / 24 个字段 | 功能 | P2 | 按分组动态生成表单，而非逐字段手写 |
| M7 | `setup_logging` 全局 `_CONFIGURED` 无锁 | 并发 | P2 | 与 `get_store()` 一样加模块级锁 |
| R1 | `--desktop` / `--target` 未门控 | 安全 | P1 | 下一发版周期改为仅源码模式可用或加环境变量门控 |
| R2 | 模型 manifest 无签名 | 安全 | P2 | 引入自动更新前必须补签名校验 |

---

## 总体结论

| 维度 | 基线评分（10 分制） | 本轮后 | 说明 |
|---|---|---|---|
| 架构设计 | 7.5 | 8.5 | 分层与降级设计成熟；修复了 3 个潜伏重大缺陷，余下是 God Object 与重复实现 |
| 代码质量 | 7.0 | 9.0 | 守卫式编程补齐，123 条新契约测试锁定 |
| 性能 | 7.5 | 8.5 | 重复 I/O 与无界内存路径收敛 |
| 安全性 | 5.5 | 8.5 | 从"本地即可信"升级为对输入/路径/清单有明确边界 |
| 可维护性 | 6.5 | 8.5 | 补项目元数据、依赖锁定、CI、结构化评估文档 |
| 可扩展性 | 6.0 | 7.5 | 格式与数据目录可配置；插件化仍是长期债 |

**一句话**：VoxScribe 的骨架值得信任，危险藏在"每轮只修一处、其余复制点继续腐烂"里。
本轮通过 123 次原子修改 + 独立行为断言，把这类隐性回归系统性清了一遍；
残余问题是**结构性**的（UI 分层、插件化、双事实源），需要一次有计划的架构重构，
而不是继续打补丁——继续无限迭代小修的边际收益已经明显递减。

---

## 终审：全量回归发现的跨轮副作用

第 83–201 轮（共 119 轮）逐轮自检（独立进程行为断言 + 全项目导入/不变量扫描）全部通过后，
**再跑一次完整的 188 项既有回归**，发现 1 项失败：
`test_history_add_get_list_search_delete` 读回 `warnings=["w"]` 得到 `[]`。

- 根因：第 138 轮为 `segments_json`（`list[dict]`）增加元素类型过滤时，
  把同一谓词同时套在了 `warnings_json`（`list[str]`）上。
- 为何逐轮自检没抓到：第 138 轮的自检只覆盖畸形 segments；SMOKE 只验证模块可导入
  与少量不变量，**不执行既有测试集**。这说明"原子自检"不能替代"全量回归"。
- 处置：第 202 轮按字段类型分别过滤，并新增一条同时锁定
  `warnings` 保真与畸形清单回退的断言；第 203 轮把本发现写入文档。
- 结论修正：终审后 188 项既有契约与 123 条逐轮断言同时通过，
  完整回归退出码为 0；用例数随逐轮契约与门禁自证用例增长，以 `python -m pytest tests -q` 实际输出为准。

### 终审追加轮次（第 202–205 轮）

| 轮次 | 触发 | 处置 |
|---|---|---|
| 202 | 全量回归读回 `warnings` 为空 | 按字段类型分别过滤 `list[dict]` / `list[str]` |
| 203 | 评估文档写于终审之前 | 补记跨轮副作用与检测缺口 |
| 204 | README 索引与依赖口径漂移 | 统一文档索引、锁定开发依赖、去掉硬编码计数 |
| 205 | Qt teardown 原生崩溃污染退出码 | 显式销毁顶层窗口，CI 恢复真实门禁 |

- 另发现（第 205 轮）：`tests/test_gui.py` 的模块级 `QApplication` fixture 从不销毁顶层窗口，
  PySide6 在 pytest 打印「全部通过」之后的解释器退出阶段偶发 `0xC0000005` / `0xC0000409`
  原生崩溃，会让 CI 把绿色运行误判为失败。A/B 对照：原实现两次运行退出码
  `[0xC0000409, 0]`，显式 close/deleteLater/sendPostedEvents/quit 后两次均为 `0`。

---

## 交付物清单与验证状态

| 交付物 | 作用 | 验证方式 |
|---|---|---|
| `docs/ASSESSMENT.md` | 六维度严苛评估、问题证据、评分、残余风险 | 六章节齐备 + `scripts/check_project_meta.py` 结构门禁 |
| `docs/ITERATION_REPORT_83_205.md` | 123 轮逐轮记录（内容 / 范围 / 效果 / 自检） | 轮次标题数见 `check_project_meta.py --summary` |
| `docs/DELIVERABLE_REFINEMENT.md` | 本轮交付物打磨的逐轮记录 | 轮次标题数见 `check_project_meta.py --summary` |
| `tests/test_quality_rounds.py` | 123 条独立进程行为契约 | `pytest tests/test_quality_rounds.py -q` |
| `pyproject.toml` | 包元数据、pytest / ruff / coverage 统一配置 | `tomllib` 解析 + `pip install -e .` |
| `requirements-dev.txt` | 开发 / 测试 / 构建依赖锁定 | 与 `pyproject.toml` 的 `dev` extra 逐项比对 |
| `.github/workflows/ci.yml` | CI 矩阵中的全部 Python 版本（数量见 `check_project_meta.py --summary`） | `yaml.safe_load` + 致命规则硬门禁 |
| `README.md` | 构建步骤、全部文档索引与独立验证入口 | 链接目标逐一存在 |
| `scripts/check_project_meta.py` | 交付物一致性门禁（链接 / 数字 / 配置 / CI 结构） | `python scripts/check_project_meta.py --summary` |
| `scripts/verify_deliverables.py` | 单命令独立复现全部门禁 | `--list` 命令清单与 CI 逐条比对 |
| `tests/test_meta_gate.py` | 门禁自证：隔离树上篡改后必须拒绝 | `pytest tests/test_meta_gate.py -q` |
| `requirements-gate.txt` | fail-fast 门禁作业的最小依赖 | 逐项属于 `dev` extra 且 specifier 一致 |

> 上表所列交付物由 CI 的「交付物一致性门禁」统一校验，避免文档数字、链接与配置再次各自漂移。

---

## 附：复现方式

```bat
REM 依赖（开发与构建工具，版本见 requirements-dev.txt）
python -m pip install -r requirements-dev.txt

REM 交付物一致性门禁（打印全部派生事实）
python scripts/check_project_meta.py --summary

REM 一键复现全部门禁，可在 --fast 下只跑前置门禁
python scripts/verify_deliverables.py

REM 字节码编译（低成本静态门禁）
python -m compileall -q src scripts tests

REM 全量回归
python -m pytest tests -q

REM 全部逐轮纯逻辑契约（秒级）
python -m pytest tests/test_quality_rounds.py -q

REM 模型完整性
python scripts/download_models.py --verify

REM 准确率 / RTF 回归（需真实模型）
python scripts/evaluate.py --engine auto
```
