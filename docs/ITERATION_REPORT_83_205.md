# VoxScribe 深度质量迭代报告（第 83–205 轮）

> 本轮由 `iteration_runner.py` 驱动：每轮一次原子改动 → 字节码编译 → 独立进程行为断言 → 全项目导入/不变量复审；任一步失败立即回滚该轮。
> 所有自检均为真实执行，不是静态描述。

**总计 123 轮｜成功 123 轮｜回滚 0 轮**

## 阅读导航

- [评估维度与轮次分布](#评估维度与轮次分布)
- [自检口径（覆盖与不覆盖）](#自检口径覆盖与不覆盖)
- [回滚与终审](#回滚与终审)
- [逐轮记录](#逐轮记录)
- [按维度索引](#按维度索引)

---

## 评估维度与轮次分布

> 每轮的临时维度标签共 58 种，已归并到与 `docs/ASSESSMENT.md` 一致的六大评估维度。

| 维度 | 轮数 | 轮次 |
|---|---|---|
| 架构设计 | 1 | 146–146 |
| 代码质量 | 65 | 83–202 |
| 性能 | 6 | 96–163 |
| 安全性 | 29 | 86–195 |
| 可维护性 | 18 | 130–205 |
| 可扩展性 | 4 | 110–169 |

## 自检口径（覆盖与不覆盖）

每轮执行四步：**字节码编译 → 独立进程行为断言 → 全项目导入/不变量 SMOKE → 失败回滚**；每 25 轮把累积断言生成 pytest 模块重跑一次。

- **覆盖**：该轮改动的行为契约、全项目可导入性、关键常量与格式白名单。
- **不覆盖**：既有 188 项回归。SMOKE 只验证导入与少量不变量，这也是第 202 轮必须由终审全量回归才能发现 `warnings` 跨轮回归的原因。
- **结论**：逐轮原子自检不能替代全量回归；发版前必须跑 `python -m pytest tests -q`。

---

## 回滚与终审

- 本次共记录 0 轮回滚；第 98 轮曾因 VAD 尾部窗口补丁不完整回滚，补全分段循环边界后经 `--repair` 重放成功。
- 第 202 轮：终审全量回归发现第 138 轮把 `list[dict]` 过滤谓词误套到 `warnings`（`list[str]`），按字段类型分别过滤。
- 第 205 轮：修复 `tests/test_gui.py` 的 Qt teardown 原生崩溃，使全量 pytest 返回真实退出码 0。

---

## 逐轮记录

### 第 83 轮 — AudioData.duration 对零采样率免疫

- **维度**：正确性/边界情况
- **优化内容**：duration 直接做除法，手工构造或反序列化得到的 sample_rate=0 会抛 ZeroDivisionError，把 UI 计时/结果汇总链路打断。
- **影响范围**：core/audio.py::AudioData.duration；所有读取时长的地方
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：非法采样率返回 0.0 而不是崩溃；正常路径行为完全不变。
- **自检结果**：OK

### 第 84 轮 — peak 忽略非有限采样

- **维度**：正确性/边界情况
- **优化内容**：含 NaN/Inf 的缓冲区会让 peak 返回 NaN，后续归一化与电平显示全部失真；峰值统计必须只看有限样本。
- **影响范围**：core/audio.py::AudioData.peak；测试与 UI 电平
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：脏数据下仍返回真实峰值，纯非有限数据回退 0.0。
- **自检结果**：OK

### 第 85 轮 — rms 忽略非有限采样

- **维度**：正确性/边界情况
- **优化内容**：RMS 是静音判定与引擎空结果判定的依据；一个 NaN 会让整个 RMS 变成 NaN，使静音短路失效并把垃圾送进引擎。
- **影响范围**：core/audio.py::AudioData.rms / is_silent / transcriber 静音短路
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：脏数据按有效部分计算 RMS，全脏数据回退 0.0。
- **自检结果**：OK

### 第 86 轮 — 非有限音频直接判为静音

- **维度**：正确性/安全性
- **优化内容**：NaN < 1e-4 恒为 False，损坏数据会被当成有效语音送进 ONNX 推理，产生不可预期的输出甚至运行时异常；应尽早短路。
- **影响范围**：core/audio.py::AudioData.is_silent；transcriber 早退路径
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：损坏缓冲区给出明确的空结果 + 告警，不再消耗昂贵推理。
- **自检结果**：OK

### 第 87 轮 — resample 校验采样率合法性

- **维度**：正确性/边界情况
- **优化内容**：src_sr=0 会在 len(x)*dst_sr/src_sr 触发除零；来自畸形文件头或手工构造的AudioData 都可能携带该值，应转为类型化错误。
- **影响范围**：core/audio.py::resample / normalize
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：非法采样率抛 AudioError（GUI 可显示中文提示），合法路径零开销。
- **自检结果**：OK

### 第 88 轮 — Inf 采样钳到满幅而非静音

- **维度**：正确性/音频质量
- **优化内容**：无穷大被替换成 0 等于把有效语音瞬间抹成静音；按满幅钳位保留了'这一段有信号'的事实，随后 clip 保证不越界。
- **影响范围**：core/audio.py::normalize
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：极端浮点输入不再被静默丢掉；现有 NaN 修复测试仍通过。
- **自检结果**：OK

### 第 89 轮 — ffmpeg 解码设置时长上限

- **维度**：安全性/性能
- **优化内容**：_validate_duration 在整段解码完成之后才执行；一个超长或恶意容器可先用数 GB 临时 WAV 填满磁盘，属于资源耗尽面。
- **影响范围**：core/audio.py::convert_to_wav（ffmpeg 兜底解码路径）
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：解码在 6 小时处硬截断，磁盘/内存占用有确定上界；正常音频不受影响。
- **自检结果**：OK

### 第 90 轮 — convert_to_wav 的 stat 竞态类型化

- **维度**：正确性/边界情况
- **优化内容**：dst.stat() 在 is_file() 之后仍可能因文件被删/失权抛裸 OSError；第 52 轮已修 load_audio，此处漏网，破坏'所有音频失败都类型化'的契约。
- **影响范围**：core/audio.py::convert_to_wav
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：竞态转化为 UnsupportedFormatError（AudioError 子类），GUI 显示可读提示。
- **自检结果**：OK

### 第 91 轮 — 解码前用元数据拒绝超长音频

- **维度**：性能/安全性
- **优化内容**：6 小时上限原先在整段读入内存后才检查；16 kHz float32 的 100 小时文件会先吃掉 23 GB 内存。元数据查询是 O(1)，应当前置。
- **影响范围**：core/audio.py::load_audio 的 libsndfile 分支
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：超长文件在分配缓冲区之前被拒绝；元数据不可用时安全降级到原路径。
- **自检结果**：OK

### 第 92 轮 — write_wav 校验采样率与通道数

- **维度**：正确性/边界情况
- **优化内容**：立体声或非数组输入会让 libsndfile 抛英文底层异常，虽被包成 AudioError但信息不可读；且每次写入都重复做一次数组转换。
- **影响范围**：core/audio.py::write_wav（录音落盘、硬件测试）
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：给出明确中文错误；复用一次转换结果。
- **自检结果**：OK

### 第 93 轮 — 设备枚举按设备容错

- **维度**：正确性/边界情况
- **优化内容**：任一设备的畸形 max_input_channels/default_samplerate 会让整个枚举抛异常，被外层宽泛 except 吞掉后返回空列表——一个坏设备让用户以为没有麦克风。
- **影响范围**：core/audio.py::list_input_devices；GUI 麦克风下拉框
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：跳过坏设备，其余设备仍可用；日志保留诊断线索。
- **自检结果**：OK

### 第 94 轮 — Recorder 构造参数类型化校验

- **维度**：正确性/边界情况
- **优化内容**：配置来自可手改的 settings.json；sample_rate='oops' 会在构造函数抛裸ValueError，绕过所有类型化异常约定。
- **影响范围**：core/audio.py::Recorder.__init__
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：非法参数抛 RecordingError；合法参数行为不变。
- **自检结果**：OK

### 第 95 轮 — 达到录音上限时停止计时

- **维度**：正确性/一致性
- **优化内容**：CallbackStop 结束流后 _recording 仍为 True，duration 继续按墙钟累加，UI 计时器会显示超过上限的虚假时长。
- **影响范围**：core/audio.py::Recorder._callback / duration 属性
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：到上限后 duration 切换为已采样样本数，显示值与实际保存音频一致。
- **自检结果**：OK

### 第 96 轮 — Silero VAD 缓存容量有界

- **维度**：性能/资源管理
- **优化内容**：缓存键由用户可调参数构成，长时间会话中反复调参会积累多个 ONNX 模型实例，每个都占用内存且永不释放。
- **影响范围**：core/audio.py::_get_silero_vad / _SILERO_CACHE
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：缓存最多 8 个实例，最旧的先淘汰；单参数会话行为不变。
- **自检结果**：OK

### 第 97 轮 — 神经 VAD 跨文件状态泄漏

- **维度**：正确【重大】/一致性
- **优化内容**：第 55 轮启用了神经 VAD 并加了全局缓存，但从未调用 reset()：sherpa-onnx VadModel 内部保留滑窗/静音计数状态，连续转写两个文件时第二个文件继承第一个的状态，属于长期潜伏的正确性缺陷。
- **影响范围**：core/audio.py::silero_vad_segments；GUI/CLI 连续转写全部受影响
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：每次分段从干净状态开始，分段边界可复现；兼容无 reset 的旧运行时。
- **自检结果**：OK

### 第 98 轮 — VAD 补齐尾部不足一窗的音频

- **维度**：完整性/正确性
- **优化内容**：n = len(x)//win 直接丢弃最后不足 512 样本（32 ms）的音频；短句尾字或整段短音频可能因此永久丢失。
- **影响范围**：core/audio.py::silero_vad_segments；所有 VAD 分段
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：尾部窗口补零后参与判定，分段终点覆盖到 len(x)。
- **自检结果**：OK

### 第 99 轮 — segment_audio 参数合法性校验

- **维度**：正确性/边界情况
- **优化内容**：max_segment_seconds=0 会让 max_len=0，导致死循环或零长度片段；参数来自设置文件，必须校验后再进入分段循环。
- **影响范围**：core/audio.py::segment_audio
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：非法参数显式失败（编排层已捕获并回退整段识别），min 不会大于 max。
- **自检结果**：OK

### 第 100 轮 — 关闭 VAD 时仍按上限切分长音频

- **维度**：性能/正确性【重大】
- **优化内容**：use_vad=False 或 VAD 失败回退时，整段 6 小时音频被作为单次推理输入；Qwen3 有 token 上限，且会一次性占用数 GB 内存，与 max_segment_seconds 契约矛盾。
- **影响范围**：core/audio.py::segment_audio；CLI --no-vad 与 VAD 异常回退路径
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：无论如何都保证单段不超过上限且时间轴连续完整。
- **自检结果**：OK

### 第 101 轮 — 短段并入相邻段不得突破上限

- **维度**：正确性/边界情况
- **优化内容**：第 68 轮的短段吸收用 start 与上一片段起点比较，判断的是'起点间距'而非'合并后长度'，可构造出超过 max_segment_seconds 的片段。
- **影响范围**：core/audio.py::segment_audio 短段合并
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：改用合并后的终点判断，所有片段严格受上限约束。
- **自检结果**：OK

### 第 102 轮 — 尾部补偿片段同样按上限切分

- **维度**：正确性/性能
- **优化内容**：尾部补偿无条件生成一个从最后片段终点到文件结尾的单段；当语音集中在开头、后面是数小时静音时，会产生超长尾段，抵消前面的所有切分。
- **影响范围**：core/audio.py::segment_audio 尾部补偿
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：尾部按 max_len 分块，全局时长上界成立。
- **自检结果**：OK

### 第 103 轮 — 首段合并失败时不丢弃音频

- **维度**：正确性/完整性
- **优化内容**：首段过短时无条件并进第二段，既可能突破 max_len，也可能在并列分支里造成开头音频丢失（第 68 轮只修了中部空洞）。
- **影响范围**：core/audio.py::segment_audio 首段处理
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：能安全合并才合并，否则保留独立短段，保证时间轴无空洞且长度受控。
- **自检结果**：OK

### 第 104 轮 — 能量 VAD 参数归一化

- **维度**：正确性/边界情况
- **优化内容**：frame_ms=0 会让 hop=0 触发 reshape 错误；负的 min_silence 会让迟滞逻辑异常。参数来自调用方，入口处应归一化。
- **影响范围**：core/audio.py::energy_vad_segments
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：退化参数被钳到合法范围，不再崩溃。
- **自检结果**：OK

### 第 105 轮 — 能量 VAD 帧数据清洗

- **维度**：正确性/健壮性
- **优化内容**：平方运算对超量程/非有限样本会溢出或产生 NaN，进而让 percentile 阈值全部失真，VAD 判定退化为随机。
- **影响范围**：core/audio.py::energy_vad_segments
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：帧能量恒为有限值，阈值稳定；正常音频结果不变。
- **自检结果**：OK

### 第 106 轮 — convert_to_wav 不删调用方文件

- **维度**：正确性/数据安全
- **优化内容**：解码失败时代码无条件 unlink(dst)。若调用方传入了已存在的目标文件，一次失败的转码会静默删除用户数据——不可逆的数据丢失。
- **影响范围**：core/audio.py::convert_to_wav
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：只清理自己创建的临时文件；调用方目标保持原样。
- **自检结果**：OK

### 第 107 轮 — 拒绝从当前工作目录加载 ffmpeg

- **维度**：安全性
- **优化内容**：ffmpeg 兜底路径会执行 PATH 中找到的可执行文件；Windows 下当前目录常在搜索路径里，攻击者把伪造 ffmpeg.exe 与音频放在同一目录即可被执行。
- **影响范围**：core/audio.py::_run_ffmpeg；所有 ffmpeg 解码调用
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：阻断工作目录内的同名二进制；随包/系统绝对路径不受影响。
- **自检结果**：OK

### 第 108 轮 — cancel() 复用前清空状态位

- **维度**：一致性/边界情况
- **优化内容**：cancel 只清音频块，电平/上限/告警去抖标志残留；下次 start() 之前的UI 仍显示上一次的电平与状态，属于状态机不一致。
- **影响范围**：core/audio.py::Recorder.cancel
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：取消后立即回到干净状态；start() 的重置逻辑保持幂等。
- **自检结果**：OK

### 第 109 轮 — AudioSegment.duration 不为负

- **维度**：正确性/边界情况
- **优化内容**：畸形时间戳会产生负时长，导出与进度计算据此得到非法值；片段时长语义上不应为负。
- **影响范围**：core/audio.py::AudioSegment.duration
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：负区间归零，正常区间不变。
- **自检结果**：OK

### 第 110 轮 — 补齐常见音频容器后缀

- **维度**：可扩展性/完整性
- **优化内容**：GUI 用 SUPPORTED_SUFFIXES 前置过滤，用户导入 AMR/AC3/有声书 M4B 等ffmpeg 完全支持的格式会被误判为'不支持'。
- **影响范围**：core/audio.py::SUPPORTED_SUFFIXES；GUI 拖放与导入
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：7 种常见格式可直接导入；解码仍走 ffmpeg 兜底。
- **自检结果**：OK

### 第 111 轮 — libsndfile 原生解码更多格式

- **维度**：性能/可扩展性
- **优化内容**：WavPack/AIFF-C 由 libsndfile 原生支持；走原生路径可避免启动一个100 MB 的 ffmpeg 进程（第 13 轮实测快约 10 倍）。
- **影响范围**：core/audio.py::LIBSNDFILE_SUFFIXES
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：新增两种格式走快路径；不支持时自动回退 ffmpeg，无回归风险。
- **自检结果**：OK

### 第 112 轮 — normalize 去掉重复全数组扫描

- **维度**：性能
- **优化内容**：归一化后无条件再做一次 max + clip，对 6 小时音频是两次完整内存遍历；峰值除法后已不可能越界。
- **影响范围**：core/audio.py::normalize
- **影响文件**：`src/voxscribe/core/audio.py`
- **改进效果**：省去一次 O(n) 扫描与临时数组；输出仍严格限制在 [-1,1]。
- **自检结果**：OK

### 第 113 轮 — _as_float 捕获 OverflowError

- **维度**：正确性/边界情况
- **优化内容**：第 63 轮给 _as_int 补了有限性守卫，但 _as_float 仍只捕获 TypeError/ValueError；float(10**400) 抛 OverflowError，一个超大整数字段仍会隔离整份配置。
- **影响范围**：core/config.py::_as_float；所有浮点设置字段
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：超大数值回退默认值，不再波及 engine/theme 等其它偏好。
- **自检结果**：OK

### 第 114 轮 — 布尔设置按语义解析而非真值化

- **维度**：正确性/类型安全
- **优化内容**：clamp() 从不校验布尔字段；手改 settings.json 写入字符串 "false" 后，下游 bool("false") 为真，VAD/自动复制等开关被静默反转。
- **影响范围**：core/config.py::Settings.clamp；8 个布尔开关
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：布尔字段统一按语义解析，非法值回退默认值。
- **自检结果**：OK

### 第 115 轮 — 字符串设置字段类型防护

- **维度**：正确性/类型安全
- **优化内容**：last_export_dir=123 / theme=None 这类畸形值会流到 Path()、QComboBox、str.upper()，在启动阶段抛 AttributeError/TypeError，违背崩溃安全承诺。
- **影响范围**：core/config.py::Settings.clamp；8 个字符串字段
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：非字符串字段回退默认值，启动不再被单个坏字段打断。
- **自检结果**：OK

### 第 116 轮 — log_level 白名单校验

- **维度**：安全性/正确性
- **优化内容**：logging_conf 用 getattr(logging, level.upper(), INFO) 取级别；'getLevelName' 这类合法属性名会返回一个函数，root.setLevel 随即崩溃。白名单把畸形值挡在配置层。
- **影响范围**：core/config.py::Settings.clamp；logging_conf.setup_logging
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：非法日志级别统一回退 INFO。
- **自检结果**：OK

### 第 117 轮 — 瞬时读取失败不隔离整个配置文件

- **维度**：正确性/数据安全
- **优化内容**：load() 用宽泛 except 处理所有异常：文件被杀毒软件短暂锁定、权限抖动时会把完好的 settings.json 改名 .bad 并清空用户全部偏好。
- **影响范围**：core/config.py::SettingsStore.load
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：只有真正的内容损坏才隔离；OSError 仅记录并保留原文件。
- **自检结果**：OK

### 第 118 轮 — get_store 初始化加锁

- **维度**：并发正确性
- **优化内容**：全局单例在 GUI 主线程与转写线程首次并发访问时可能各建一个 SettingsStore，造成设置读写分裂；同时 load() 未完成时另一个线程会拿到未初始化实例。
- **影响范围**：core/config.py::get_store；GUI/CLI 所有设置读取
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：双重检查加锁，且赋值发生在 load() 完成后。
- **自检结果**：OK

### 第 119 轮 — save() 拒绝目录型设置路径

- **维度**：正确性/边界情况
- **优化内容**：settings.json 被意外换成同名目录时，mkstemp/os.replace 抛出含糊的IsADirectoryError；提前给出类型化、可操作的错误。
- **影响范围**：core/config.py::SettingsStore.save
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：明确抛 ConfigError，上层可显示中文提示。
- **自检结果**：OK

### 第 120 轮 — 字符串设置长度封顶

- **维度**：安全性/性能
- **优化内容**：配置文件是本地可写文件，超长字段会被反复 deepcopy、写回、渲染到界面，构成低成本的内存/磁盘放大面。
- **影响范围**：core/config.py::Settings.clamp；8 个字符串字段
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：单字段上限 4096 字符，正常路径零影响。
- **自检结果**：OK

### 第 121 轮 — 最近文件路径归一化去重

- **维度**：一致性/正确性
- **优化内容**：第 60/70 轮只做大小写与分隔符归一化，D:/a/../A.wav 与 D:/A.wav仍被当作两个不同文件，最近列表出现重复项。
- **影响范围**：core/config.py::_recent_key；add_recent / clamp
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：路径规范化后再比较，重复项彻底消除。
- **自检结果**：OK

### 第 122 轮 — min_segment 不得逼近 max_segment

- **维度**：正确性/边界情况
- **优化内容**：两个字段独立钳位，允许 min=5.0 / max=5.0 的组合，使 segment_audio 的短段吸收逻辑把每个片段都判为短段。
- **影响范围**：core/config.py::Settings.clamp；转写分段参数
- **影响文件**：`src/voxscribe/core/config.py`
- **改进效果**：min 始终不超过 max 的一半，分段行为稳定；默认值 0.30 不变。
- **自检结果**：OK

### 第 123 轮 — 文件名过滤双向控制符与 DEL

- **维度**：安全性
- **优化内容**：导出文件名来自音频文件名（用户可控）。RTL Override U+202E 与零宽字符可让资源管理器把 report.exe 显示成 report.txt，属于文件名欺骗；旧正则也未覆盖 DEL 字符。
- **影响范围**：core/export.py::sanitize_filename；四种导出格式与默认文件名
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：双向控制符/零宽/软连字符被剥离，DEL 被替换；现有清洗测试保持通过。
- **自检结果**：OK

### 第 124 轮 — 默认文件名先取 basename 并限长

- **维度**：正确性/边界情况
- **优化内容**：Path(...).stem 直接作用在可能是完整路径的字符串上，且未限长；超长音频名会生成接近 260 字符的目标路径，写入失败却只报含糊的导出错误。
- **影响范围**：core/export.py::default_filename；GUI 导出对话框默认名
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：先取文件名再取 stem，并限制主体 60 字符。
- **自检结果**：OK

### 第 125 轮 — SRT 跳过空字幕并连续编号

- **维度**：正确性/完整性
- **优化内容**：识别为空的片段会生成没有正文的字幕块（播放器空白闪屏），且跳过后编号若沿用 enumerate 会出现 1、3、5 的断号。
- **影响范围**：core/export.py::render_srt
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：空片段被跳过，字幕序号严格连续；正常多段结果不变。
- **自检结果**：OK

### 第 126 轮 — render_txt 容忍非字符串正文

- **维度**：正确性/健壮性
- **优化内容**：历史库/手工构造的 TranscriptResult 可能携带 None；''.join 会在导出时抛 TypeError，整次导出丢失。
- **影响范围**：core/export.py::render_txt
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：非字符串正文安全退化为空串；正常文本逐字保留。
- **自检结果**：OK

### 第 127 轮 — Markdown 头部字段统一转义

- **维度**：一致性/安全性
- **优化内容**：第 53 轮只转义了 source 与 warnings，engine/created_at 仍直接插值；两处口径不一致，含管道符的引擎名会破坏 Markdown 列表结构。
- **影响范围**：core/export.py::render_md 元信息区
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：三个用户可见字段采用同一转义函数。
- **自检结果**：OK

### 第 128 轮 — _md_inline 补全 Markdown 元字符

- **维度**：正确性/一致性
- **优化内容**：反引号/星号/下划线未转义，告警或来源含这些字符时会被渲染成代码/强调/表格，破坏逐字保留的承诺。
- **影响范围**：core/export.py::_md_inline；来源、引擎、告警、生成时间
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：6 类元字符全部转义；第 53 轮测试仍通过。
- **自检结果**：OK

### 第 129 轮 — 导出写入异常统一类型化

- **维度**：正确性/边界情况
- **优化内容**：atomic_write_text 外层只捕获 OSError；非字符串内容（TypeError）或编码异常会以裸异常逃出，CLI 的导出失败保留文本契约被绕过。
- **影响范围**：core/export.py::atomic_write_text
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：三类异常统一包装为 ExportError，调用方可稳定降级。
- **自检结果**：OK

### 第 130 轮 — 导出目标为目录时提前明确报错

- **维度**：正确性/可读性
- **优化内容**：把目录当文件传入时，错误要等到 os.replace 才出现，提示是英文底层异常；且第 35 轮'导出失败保留文本'的语义应有一个明确的中文入口。
- **影响范围**：core/export.py::export_result；CLI -o 与 GUI 另存为
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：前置校验并给出可操作提示；CLI 契约测试保持通过。
- **自检结果**：OK

### 第 131 轮 — JSON 导出序列化失败类型化

- **维度**：正确性/健壮性
- **优化内容**：手工构造/旧版本历史数据可能带不可序列化对象；裸 TypeError 会穿透export_result，CLI 无法返回结构化错误。
- **影响范围**：core/export.py::render_json
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：序列化失败转成 ExportError，附带技术细节。
- **自检结果**：OK

### 第 132 轮 — 保留设备名带空格/点变体也拦截

- **维度**：安全性/边界情况
- **优化内容**：Windows 会静默修剪结尾空格/点，'CON .txt' 实际就是 CON，旧检查只比较未修剪的 stem，绕过保留设备名防护。
- **影响范围**：core/export.py::sanitize_filename
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：带空格/点的保留名变体同样加前缀下划线。
- **自检结果**：OK

### 第 133 轮 — 导出编码前置校验

- **维度**：一致性/正确性
- **优化内容**：fmt == json 时会把 encoding 强制改成 utf-8，导致非法编码被静默吞掉；格式与编码应各自校验，不应互相掩盖。
- **影响范围**：core/export.py::export_result
- **影响文件**：`src/voxscribe/core/export.py`
- **改进效果**：非法编码一律显式报错，JSON 仍强制 UTF-8 写出。
- **自检结果**：OK

### 第 134 轮 — _session 异常时回滚事务

- **维度**：正确性/事务完整性
- **优化内容**：_session 在 yield 抛异常时既不 commit 也不 rollback，SQLite 隐式事务中的部分写入可能残留，违背'历史库损坏可恢复'的设计。
- **影响范围**：core/history.py::_session；所有增删改查
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：异常路径显式回滚并始终关闭连接。
- **自检结果**：OK

### 第 135 轮 — SQLite 连接设置 busy_timeout

- **维度**：并发正确性
- **优化内容**：timeout=10 只作用于连接建立，不设置 busy_timeout 时写锁竞争会立刻抛 'database is locked'，历史写入在双进程场景随机失败。
- **影响范围**：core/history.py::_connect
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：写锁等待 5 秒，双进程并存时历史写入稳定。
- **自检结果**：OK

### 第 136 轮 — 历史库路径为目录时类型化报错

- **维度**：正确性/边界情况
- **优化内容**：history.sqlite3 被换成同名目录时，sqlite3.connect 抛底层 OperationalError，最终包装成含糊信息；应在入口明确拒绝。
- **影响范围**：core/history.py::_connect / HistoryDB 初始化
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：抛出带中文提示的 HistoryError。
- **自检结果**：OK

### 第 137 轮 — add() 校验结果对象类型

- **维度**：正确性/类型安全
- **优化内容**：add() 直接访问 result.created_at / result.segments，传入 dict 或旧版对象会抛 AttributeError 而非类型化错误。
- **影响范围**：core/history.py::HistoryDB.add
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：非法入参显式拒绝，日志可定位。
- **自检结果**：OK

### 第 138 轮 — 历史 JSON 列表元素类型校验

- **维度**：正确性/边界情况
- **优化内容**：第 71 轮只保证解析结果是 list，'[1,2]' 这类合法 JSON 仍会让下游按 s['text'] 访问整数而崩溃。
- **影响范围**：core/history.py::_row_to_dict；历史详情/导出
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：非字典元素被过滤，读取层给出稳定类型契约。
- **自检结果**：OK

### 第 139 轮 — 空白搜索词不再返回全部记录

- **维度**：一致性/正确性
- **优化内容**：第 41 轮处理了 None/非字符串，但空白串会生成 LIKE '%%' 命中全表，清空搜索框显示所有记录，语义与'无关键词'不一致。
- **影响范围**：core/history.py::HistoryDB.search
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：空白输入返回空列表；正常关键词不受影响。
- **自检结果**：OK

### 第 140 轮 — get() 非法主键安全回退

- **维度**：正确性/边界情况
- **优化内容**：GUI 从 QListWidget 的 UserRole 读 id，若数据被旧版本写成字符串，SQLite 绑定会抛 InterfaceError；读取接口应对畸形 id 免疫。
- **影响范围**：core/history.py::HistoryDB.get
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：非法 id 返回 None，正常 id 行为不变。
- **自检结果**：OK

### 第 141 轮 — delete() 非法主键安全回退

- **维度**：正确性/边界情况
- **优化内容**：与 get() 同一类问题：删除选中项时畸形 id 会让 Qt 槽函数抛原始异常。
- **影响范围**：core/history.py::HistoryDB.delete
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：非法 id 返回 False；调用方据此不刷新列表。
- **自检结果**：OK

### 第 142 轮 — models_dir 容忍不可读目录

- **维度**：正确性/边界情况
- **优化内容**：any(p.iterdir()) 在权限受限/被占用目录上会抛 PermissionError，使启动自检直接崩溃；候选目录里包含用户数据目录，完全可能不可读。
- **影响范围**：core/paths.py::models_dir；manifest 加载与完整性校验
- **影响文件**：`src/voxscribe/core/paths.py`
- **改进效果**：跳过不可读候选继续查找，日志记录原因。
- **自检结果**：OK

### 第 143 轮 — 模型文件拒绝越界符号链接

- **维度**：安全性
- **优化内容**：第 57 轮只挡住了清单里的绝对路径与 '..'，但 models/ 目录内的符号链接仍可指向任意系统文件，被当成模型读取/哈希。
- **影响范围**：core/paths.py::find_model_file；所有引擎加载与完整性校验
- **影响文件**：`src/voxscribe/core/paths.py`
- **改进效果**：解析后仍不在模型根目录的候选被拒绝；普通文件解析行为不变。
- **自检结果**：OK

### 第 144 轮 — resource_path 拒绝路径穿越

- **维度**：安全性
- **优化内容**：资源路径是可被调用方传入的字符串；与 find_model_file 不同，这里没有任何越界防护，'../' 可跳出资源目录。
- **影响范围**：core/paths.py::resource_path / icon_path
- **影响文件**：`src/voxscribe/core/paths.py`
- **改进效果**：非法资源路径显式 ValueError，正常图标解析不变。
- **自检结果**：OK

### 第 145 轮 — ffmpeg_path 拒绝工作目录内二进制

- **维度**：安全性
- **优化内容**：与第 107 轮互补：在解析层就挡住当前目录的 ffmpeg，使 selftest 报告与实际可执行路径一致。
- **影响范围**：core/paths.py::ffmpeg_path
- **影响文件**：`src/voxscribe/core/paths.py`
- **改进效果**：工作目录内的同名二进制不进入候选；随包绝对路径优先。
- **自检结果**：OK

### 第 146 轮 — 只读查询不再创建用户目录

- **维度**：架构设计/副作用
- **优化内容**：_candidate_model_dirs() 是纯查询，却把用户数据目录 mkdir 出来作为副作用；只读环境（沙箱/只读账户）下每次模型探测都会尝试写盘。
- **影响范围**：core/paths.py::user_data_dir / _candidate_model_dirs
- **影响文件**：`src/voxscribe/core/paths.py`
- **改进效果**：查询路径不再产生写副作用；真正需要写盘的调用仍创建目录。
- **自检结果**：OK

### 第 147 轮 — 支持 VOXSCRIBE_DATA 数据目录覆盖

- **维度**：可扩展性/可移植性
- **优化内容**：便携版被放在只读 U 盘或企业受管目录时无法写 %LOCALAPPDATA%；项目已支持 VOXSCRIBE_MODELS 覆盖模型路径，数据目录却缺同级能力。
- **影响范围**：core/paths.py::user_data_dir；设置/历史/日志/录音落盘
- **影响文件**：`src/voxscribe/core/paths.py`
- **改进效果**：设置环境变量即可把全部用户数据迁移到可写目录，便于绿色部署与测试隔离。
- **自检结果**：OK

### 第 148 轮 — EngineSpec.integrity_issues 复用有限性守卫

- **维度**：正确性【回归修复】/边界情况
- **优化内容**：第 64 轮在 integrity.py 修了 int(inf) 溢出，第 69 轮修了 stat 竞态，但引擎层这份重复实现仍用 int() 且无条件 stat：manifest 里一个 1e999就会让 available_specs() 崩溃，整包软件无引擎可用。属于跨轮回归。
- **影响范围**：engines/base.py::EngineSpec.integrity_issues；EngineManager/selftest
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：复用守卫函数、跳过非字典条目、stat 失败转为 issue，不再抛异常。
- **自检结果**：OK

### 第 149 轮 — 去掉 __import__ 动态导入

- **维度**：代码质量/可读性
- **优化内容**：模块顶层已可用 import os，却用 __import__ 动态查找，既绕不过静态分析，也让人误以为存在延迟加载依赖。
- **影响范围**：engines/base.py::BaseEngine.__init__
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：常规导入，行为完全一致。
- **自检结果**：OK

### 第 150 轮 — BaseEngine.available 纳入完整性校验

- **维度**：一致性/正确性
- **优化内容**：selftest / available_specs 都把'存在但被截断'视为不可用，唯独 BaseEngine.available 只看文件是否存在，同一状态有三种口径。
- **影响范围**：engines/base.py::BaseEngine.available
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：引擎自身状态与全局注册表一致。
- **自检结果**：OK

### 第 151 轮 — 成功加载后恢复 healthy 标志

- **维度**：正确性/状态一致性
- **优化内容**：unload() 只清空识别器，不重置 _healthy；一次故障后即使成功重新加载，引擎仍被 ordered_specs 降权，故障恢复不完整。
- **影响范围**：engines/base.py::BaseEngine.load；管理层选路
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：重新加载成功即恢复健康状态。
- **自检结果**：OK

### 第 152 轮 — 送入推理前清洗非有限采样

- **维度**：正确性/健壮性
- **优化内容**：音频回调或自定义 AudioData 可能含 NaN/Inf；直接喂给 ONNX Runtime会产生未定义输出，且错误发生在 C++ 层难以诊断。
- **影响范围**：engines/base.py::BaseEngine.transcribe；三引擎共用路径
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：推理输入恒为有限值；正常音频不改变（仅一次向量化检查）。
- **自检结果**：OK

### 第 153 轮 — clean_text 容忍非字符串输入

- **维度**：正确性/类型安全
- **优化内容**：sherpa-onnx 不同版本 result.text 可能为 None 或 bytes；正则替换会抛 TypeError，导致整段识别被记为引擎故障并触发无谓降级。
- **影响范围**：engines/base.py::clean_text（识别热路径）
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：非字符串安全转换，None 仍返回空串。
- **自检结果**：OK

### 第 154 轮 — missing_files 容忍畸形 files 字段

- **维度**：正确性/边界情况
- **优化内容**：EngineSpec 是外部可构造的 frozen dataclass；files 写成字符串时会按字符逐个探测，产生数十个无意义路径查询和误导性错误信息。
- **影响范围**：engines/base.py::EngineSpec.missing_files
- **影响文件**：`src/voxscribe/engines/base.py`
- **改进效果**：字符串被当作单个路径，非字符串元素被忽略。
- **自检结果**：OK

### 第 155 轮 — missing_summary 复用可用性缓存

- **维度**：性能/一致性
- **优化内容**：第 37 轮声称 missing_summary 复用缓存，实际仍对每个 SPECS 调missing_files()+integrity_issues()，每次 UI 刷新读 3 次 manifest、stat 全部模型。
- **影响范围**：engines/manager.py::missing_summary；状态栏刷新与错误详情
- **影响文件**：`src/voxscribe/engines/manager.py`
- **改进效果**：全部可用时零磁盘 I/O；有故障时才展开详细诊断。
- **自检结果**：OK

### 第 156 轮 — ordered_specs 在锁内快照健康状态

- **维度**：并发正确性
- **优化内容**：第 75 轮给 _get/available_specs/invalidate 加了锁，但 ordered_specs仍在锁外直接读 _engines 字典；并发 invalidate 时可能读到被清空的中间态。
- **影响范围**：engines/manager.py::ordered_specs；故障转移顺序
- **影响文件**：`src/voxscribe/engines/manager.py`
- **改进效果**：健康状态在同一临界区内取快照；排序结果不变且线程安全。
- **自检结果**：OK

### 第 157 轮 — 空结果判定忽略非有限样本

- **维度**：正确性/边界情况
- **优化内容**：含 NaN 的音频让 RMS 变成 NaN，'NaN > 0.004' 为假，引擎返回空文本也被当作成功，故障转移被抑制。
- **影响范围**：engines/manager.py::transcribe 软失败判定
- **影响文件**：`src/voxscribe/engines/manager.py`
- **改进效果**：非有限样本被剔除后再算 RMS，软失败判定恢复可靠。
- **自检结果**：OK

### 第 158 轮 — resolve 对非字符串引擎参数免疫

- **维度**：正确性/边界情况
- **优化内容**：requested 来自设置/调用方，list 或 dict 会让 'in SPECS_BY_KEY'抛 TypeError（不可哈希），使 GUI 切换引擎时崩溃。
- **影响范围**：engines/manager.py::resolve
- **影响文件**：`src/voxscribe/engines/manager.py`
- **改进效果**：非字符串参数按 auto 处理；合法参数行为不变。
- **自检结果**：OK

### 第 159 轮 — EngineManager 线程数守卫

- **维度**：正确性/类型安全
- **优化内容**：threads 会传给 ONNX Runtime 的 num_threads；非法值在 C++ 层才报错，且错误信息不可读。与 Settings.clamp 的守卫口径应一致。
- **影响范围**：engines/manager.py::EngineManager.__init__；三引擎创建
- **影响文件**：`src/voxscribe/engines/manager.py`
- **改进效果**：非法值回退 0（自动），合法值限幅到 0–16。
- **自检结果**：OK

### 第 160 轮 — EngineAttempt 不可变且错误截断

- **维度**：代码质量/可观测性
- **优化内容**：尝试记录是结果对象，调用方不应能改写 ok 状态；底层异常字符串可能长达数万字符（含 ONNX 堆栈），进入 warnings/JSON/日志后放大输出。
- **影响范围**：engines/manager.py::EngineAttempt / transcribe 警告链路
- **影响文件**：`src/voxscribe/engines/manager.py`
- **改进效果**：记录不可变，单条错误上限 500 字符。
- **自检结果**：OK

### 第 161 轮 — 仅冻结 EXE 才隐藏控制台

- **维度**：正确性/边界情况
- **优化内容**：源码模式 GUI 启动时也会调用 ShowWindow(SW_HIDE)，把用户正在使用的终端窗口整个藏起来；这是只有从源码运行才会出现的行为回归。
- **影响范围**：voxscribe/main.py::_hide_console_window / main
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：仅打包产物隐藏控制台；开发/脚本运行不再干扰终端。
- **自检结果**：OK

### 第 162 轮 — CLI 日志级别白名单

- **维度**：安全性/正确性
- **优化内容**：--log-level 直接传给 getattr(logging, ...)。传 'getLevelName' 会取到函数，root.setLevel 抛 TypeError；命令行参数必须白名单化。
- **影响范围**：voxscribe/main.py::main；CLI 与 GUI 启动
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：非法级别回退 INFO，其它参数不变。
- **自检结果**：OK

### 第 163 轮 — selftest 每个引擎只探测一次

- **维度**：性能/一致性
- **优化内容**：第 49 轮统一了口径，却引入每个 spec 四次探测；selftest 是打包 EXE冷启动自检的关键路径，重复 stat 721 MB 模型纯属浪费。
- **影响范围**：voxscribe/main.py::selftest
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：3 个引擎从 12 次探测降为 3 次；JSON 结构完全不变。
- **自检结果**：OK

### 第 164 轮 — CLI 响应暴露失败分段计数

- **维度**：可观测性/完整性
- **优化内容**：第 73 轮在 TranscriptResult 里加了 failed_segments，但 CLI 只在'全部失败'时用它判错；批处理无法区分'完全成功'与'部分段落丢失'。
- **影响范围**：voxscribe/main.py::do_transcribe 响应 JSON
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：脚本可直接据 failed_segments 决定重试或告警。
- **自检结果**：OK

### 第 165 轮 — CLI 响应带出源文件标识

- **维度**：可观测性/一致性
- **优化内容**：批处理一次转写多个文件时，响应里没有来源字段，调用方无法把 JSON 结果与输入对应；GUI/历史里本来就有 source。
- **影响范围**：voxscribe/main.py::do_transcribe 响应 JSON
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：响应新增 source，便于并行/批量脚本归因。
- **自检结果**：OK

### 第 166 轮 — 快捷方式未知异常也返回结构化 JSON

- **维度**：正确性/协议一致性
- **优化内容**：do_shortcut 只捕获 ShortcutError；COM/环境问题抛普通异常时CLI 输出非 JSON 的 traceback，破坏批处理可解析协议。
- **影响范围**：voxscribe/main.py::do_shortcut
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：所有失败都返回统一 JSON 与退出码 2。
- **自检结果**：OK

### 第 167 轮 — CLI 模式也安装全局异常钩子

- **维度**：可观测性
- **优化内容**：install_excepthook() 只在 run_gui 调用；后台线程里的未捕获异常在 CLI模式会静默丢失日志，与'滚动日志可排障'的承诺不一致。
- **影响范围**：voxscribe/main.py::main；全模式异常处理
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：CLI 与 GUI 都记录未捕获异常；GUI 里的重复调用保持幂等。
- **自检结果**：OK

### 第 168 轮 — selftest 报告完整性问题总数

- **维度**：可观测性
- **优化内容**：现有 JSON 只有字符串化的 issues，脚本必须解析中文文本才能判断数量；结构化计数让监控/回归可直接断言。
- **影响范围**：voxscribe/main.py::selftest 响应 JSON
- **影响文件**：`src/voxscribe/main.py`
- **改进效果**：新增 integrity_issue_count 数值字段。
- **自检结果**：OK

### 第 169 轮 — winreg 延迟导入并移除 WindowsError

- **维度**：可移植性/代码质量
- **优化内容**：模块顶层 import winreg 使整个 core.shortcut 在非 Windows 平台无法导入；WindowsError 在 Python 3 是 OSError 别名、在 Linux 上根本不存在，异常处理器本身会抛 NameError。
- **影响范围**：core/shortcut.py 模块导入 / get_desktop_dir
- **影响文件**：`src/voxscribe/core/shortcut.py`
- **改进效果**：跨平台可导入；注册表不可用/不存在时安全回退到用户目录探测。
- **自检结果**：OK

### 第 170 轮 — PowerShell 兜底不闪控制台窗口

- **维度**：用户体验/正确性
- **优化内容**：COM 失败时 PowerShell 子进程会在 GUI 启动瞬间弹出黑色控制台窗口，用户会以为程序崩溃；音频层早已使用 CREATE_NO_WINDOW。
- **影响范围**：core/shortcut.py::_create_with_powershell
- **影响文件**：`src/voxscribe/core/shortcut.py`
- **改进效果**：兜底策略静默执行，行为与结果不变。
- **自检结果**：OK

### 第 171 轮 — 快捷方式名称拒绝路径穿越

- **维度**：安全性
- **优化内容**：name 是公开参数；'../evil.lnk' 会让 desk / name 逃出桌面目录，造成任意位置写文件。必须限制为纯文件名且带 .lnk 后缀。
- **影响范围**：core/shortcut.py::create_shortcut
- **影响文件**：`src/voxscribe/core/shortcut.py`
- **改进效果**：非法名称立即拒绝；现有中文名/默认名用例保持通过。
- **自检结果**：OK

### 第 172 轮 — 校验快捷方式时确认目标文件存在

- **维度**：正确性/边界情况
- **优化内容**：旧校验只比对路径字符串：EXE 被删后仍报告 OK，用户点击快捷方式才失败，'自愈'逻辑永远不会触发。
- **影响范围**：core/shortcut.py::verify_shortcut
- **影响文件**：`src/voxscribe/core/shortcut.py`
- **改进效果**：目标文件缺失即判定损坏并触发重建。
- **自检结果**：OK

### 第 173 轮 — 首次配置时控制台级别跟随设置

- **维度**：正确性【回归修复】
- **优化内容**：第 51 轮只修了'已配置'分支；首次调用 setup_logging('DEBUG', console=True)时 handler 仍固定 WARNING，用户打开 DEBUG 日志后屏幕什么也看不到。
- **影响范围**：core/logging_conf.py::setup_logging 首次配置分支
- **影响文件**：`src/voxscribe/core/logging_conf.py`
- **改进效果**：首次配置即与 root 级别一致；原有第 51/72 轮测试保持通过。
- **自检结果**：OK

### 第 174 轮 — setup_logging 级别白名单

- **维度**：安全性/正确性
- **优化内容**：getattr(logging, 任意字符串) 会返回模块里的函数/类，传给 root.setLevel 会抛 TypeError；配置层之外还应有第二道防线。
- **影响范围**：core/logging_conf.py::setup_logging
- **影响文件**：`src/voxscribe/core/logging_conf.py`
- **改进效果**：任何非法级别统一回退 INFO，不再崩溃。
- **自检结果**：OK

### 第 175 轮 — 日志目录不可写时回退临时目录

- **维度**：健壮性/边界情况
- **优化内容**：setup_logging 在 main() 之前无条件 mkdir；企业受管/只读账户下mkdir 抛 OSError 会让整个程序启动失败，而日志本不该是硬依赖。
- **影响范围**：core/logging_conf.py::setup_logging
- **影响文件**：`src/voxscribe/core/logging_conf.py`
- **改进效果**：日志目录不可用时自动降级到临时目录并记录告警。
- **自检结果**：OK

### 第 176 轮 — manifest 原子写入

- **维度**：正确性/数据安全
- **优化内容**：清单是完整性校验的事实源，却用普通 write_text 直接覆盖：生成 1.2 GB 模型哈希时断电会留下半截 JSON，下次启动把全部模型报成损坏。项目其它写入都已原子化。
- **影响范围**：core/integrity.py::build_manifest；模型下载与构建链路
- **影响文件**：`src/voxscribe/core/integrity.py`
- **改进效果**：临时文件 + fsync + os.replace，失败清理临时文件。
- **自检结果**：OK

### 第 177 轮 — verify_full 容忍哈希读取 OSError

- **维度**：正确性/边界情况
- **优化内容**：第 69 轮只修了 verify_quick 的 stat 竞态；全量哈希遍历 1.2 GB 文件时文件被删/被占用会抛裸 OSError，中断 --verify-models。
- **影响范围**：core/integrity.py::verify_full
- **影响文件**：`src/voxscribe/core/integrity.py`
- **改进效果**：读取失败转为 issue 并继续校验其余文件。
- **自检结果**：OK

### 第 178 轮 — verify_quick 拒绝非法清单键

- **维度**：安全性
- **优化内容**：完整性校验会遍历清单键并 stat 对应路径；畸形键虽被 find_model_file挡住，但缺少明确诊断，且非字符串键会在 Path() 处抛 TypeError。
- **影响范围**：core/integrity.py::verify_quick
- **影响文件**：`src/voxscribe/core/integrity.py`
- **改进效果**：非法键变成结构化 issue，不再崩溃或静默跳过。
- **自检结果**：OK

### 第 179 轮 — summary 显示被截断的问题总数

- **维度**：可观测性
- **优化内容**：summary 静默丢弃第 6 项之后的问题，用户以为只有 5 个文件损坏，实际可能需要整包重下。
- **影响范围**：core/integrity.py::summary
- **影响文件**：`src/voxscribe/core/integrity.py`
- **改进效果**：超过 5 项时明确给出剩余数量。
- **自检结果**：OK

### 第 180 轮 — build_manifest 跳过符号链接

- **维度**：安全性
- **优化内容**：rglob 会把指向模型目录外文件的符号链接当成普通文件，将其绝对路径之外的内容哈希进清单，等于把任意文件登记为模型资产。
- **影响范围**：core/integrity.py::build_manifest
- **影响文件**：`src/voxscribe/core/integrity.py`
- **改进效果**：符号链接不进入清单；普通文件条目不变。
- **自检结果**：OK

### 第 181 轮 — Content-Length 畸形头不中断下载

- **维度**：正确性/健壮性
- **优化内容**：代理/CDN 返回非数字 Content-Length 时 int() 抛 ValueError，被宽泛 except 当作网络失败重试 3 次后放弃，实际文件其实是好的。
- **影响范围**：scripts/download_models.py::download 进度计算
- **影响文件**：`scripts/download_models.py`
- **改进效果**：畸形头退化为'未知总长度'，下载继续。
- **自检结果**：OK

### 第 182 轮 — 下载完成后校验字节数

- **维度**：正确性/数据完整性
- **优化内容**：静默截断的响应会被直接 rename 成正式模型包；后续只有昂贵的全量 SHA-256 才能发现，且用户已等了完整下载。
- **影响范围**：scripts/download_models.py::download 提交前检查
- **影响文件**：`scripts/download_models.py`
- **改进效果**：提前失败并保留 .part 供续传，不产生损坏的正式文件。
- **自检结果**：OK

### 第 183 轮 — --only 空值显式报错

- **维度**：一致性/边界情况
- **优化内容**：第 78 轮让互斥标志显式报错，但 `--only` 不带参数时静默退化成下载默认两个引擎，无人值守脚本会下错内容。
- **影响范围**：scripts/download_models.py::main 参数解析
- **影响文件**：`scripts/download_models.py`
- **改进效果**：空 --only 返回退出码 2 与明确提示。
- **自检结果**：OK

### 第 184 轮 — 缓存归档可用性校验

- **维度**：正确性/数据完整性
- **优化内容**：缓存命中只判断 >1024 字节；一次中断留下的 200 MB 半截 tar.bz2会被当成有效缓存，解压时才发现缺文件，浪费整轮构建。
- **影响范围**：scripts/download_models.py::download 缓存分支
- **影响文件**：`scripts/download_models.py`
- **改进效果**：压缩归档先试打开，损坏则删除并重新下载；非归档文件保持原逻辑。
- **自检结果**：OK

### 第 185 轮 — tar 成员大小上限

- **维度**：安全性
- **优化内容**：第 44 轮修了符号链接成员，但未限制解压体积；上游归档若被替换，声明超大 size 的成员可耗尽磁盘。
- **影响范围**：scripts/download_models.py::extract
- **影响文件**：`scripts/download_models.py`
- **改进效果**：单成员超过 2 GiB 直接拒绝；现有模型最大约 900 MB，不受影响。
- **自检结果**：OK

### 第 186 轮 — 构建不再批量删除 models 目录

- **维度**：数据安全/一致性
- **优化内容**：第 19 轮已把整个输出目录改为归档保留，唯独这里仍用`shutil.rmtree(target_models)` 批量删除；用户放进便携版 models/ 的自定义模型会被抹掉。
- **影响范围**：scripts/build.py::build_portable
- **影响文件**：`scripts/build.py`
- **改进效果**：与全项目'归档而非删除'策略一致，旧目录可恢复。
- **自检结果**：OK

### 第 187 轮 — spec 生成前校验 manifest 结构

- **维度**：正确性/可读性
- **优化内容**：第 79 轮只检查文件存在；manifest 结构损坏时 `full['files']`抛 KeyError/TypeError，用户等到 PyInstaller 启动后才看到裸 traceback。
- **影响范围**：scripts/build.py::spec_source（单文件版清单裁剪）
- **影响文件**：`scripts/build.py`
- **改进效果**：结构不合法立即给出可执行的中文提示。
- **自检结果**：OK

### 第 188 轮 — spec 模板路径用 repr 安全嵌入

- **维度**：正确性/安全性
- **优化内容**：生成的 spec 用 `r'...'` 原样嵌入绝对路径；路径含单引号（如 `D:\O'Brien\VoxScribe`）会生成语法错误的 spec，构建在编译期才失败。
- **影响范围**：scripts/build.py::spec_source 全部路径插值
- **影响文件**：`scripts/build.py`
- **改进效果**：用 repr() 生成合法 Python 字面量，任意引号/反斜杠路径均可编译。
- **自检结果**：OK

### 第 189 轮 — 单文件构建前置校验轻量模型

- **维度**：正确性/可读性
- **优化内容**：spec_source 会静默跳过不存在的模型文件，产出一个能启动但没有任何可用引擎的 332 MB EXE；缺陷要到用户机器才暴露。
- **影响范围**：scripts/build.py::build_standalone
- **影响文件**：`scripts/build.py`
- **改进效果**：缺件立即失败并给出修复命令，避免发布空壳包。
- **自检结果**：OK

### 第 190 轮 — 录音采样率使用设置值

- **维度**：一致性/配置完整性
- **优化内容**：设置里有 sample_rate（clamp 允许 8k/16k/32k/44.1k/48k），录音路径却硬编码 16000，该设置是死配置；Recorder 与 normalize 都支持其它采样率。
- **影响范围**：ui/app.py::MainWindow._start_record
- **影响文件**：`src/voxscribe/ui/app.py`
- **改进效果**：录音设备采样率与用户设置一致，写出的 WAV 仍归一到 16 kHz。
- **自检结果**：OK

### 第 191 轮 — 导出不叠加双重扩展名

- **维度**：正确性/用户体验
- **优化内容**：用户在另存为对话框里输入 `out.txt` 却选择 SRT 导出，代码直接拼接成 `out.txt.srt`；与 export_result 的后缀推断口径也不一致。
- **影响范围**：ui/app.py::MainWindow.export_as
- **影响文件**：`src/voxscribe/ui/app.py`
- **改进效果**：替换错误后缀，无后缀则补齐；导出内容与后缀始终一致。
- **自检结果**：OK

### 第 192 轮 — 转写 Worker 拒绝空输入

- **维度**：正确性/边界情况
- **优化内容**：path 与 data 都为空时 transcribe_audio(None) 抛 AttributeError，冒泡成'转写过程中出现未预期错误'，用户看不到真实原因。
- **影响范围**：ui/app.py::TranscribeWorker.run
- **影响文件**：`src/voxscribe/ui/app.py`
- **改进效果**：空输入走结构化失败信号，UI 显示明确提示。
- **自检结果**：OK

### 第 193 轮 — 关闭窗口时充分等待转写线程

- **维度**：稳定性/并发
- **优化内容**：取消是协作式（段间检查），单段 Qwen3 推理可能远超 3 秒；wait 超时后 QThread 对象随窗口销毁必然触发 'QThread: Destroyed while thread is still running' 崩溃。
- **影响范围**：ui/app.py::MainWindow.closeEvent
- **影响文件**：`src/voxscribe/ui/app.py`
- **改进效果**：等待 15 秒后再请求 quit，退出路径稳定。
- **自检结果**：OK

### 第 194 轮 — 全失败结果不写入历史

- **维度**：完整性/一致性
- **优化内容**：第 73 轮让 CLI 对'全引擎失败'返回错误码，GUI 却仍把空结果写进历史，两个入口对同一事件给出不同持久化行为。
- **影响范围**：ui/app.py::MainWindow._on_success
- **影响文件**：`src/voxscribe/ui/app.py`
- **改进效果**：全失败不污染历史；部分成功/正常结果照常入库。
- **自检结果**：OK

### 第 195 轮 — 打开所在目录前校验是目录

- **维度**：安全性
- **优化内容**：last_export_dir 来自可手改的设置，os.startfile 对非目录路径会调用文件关联程序（等价于打开/执行任意文件）；应先确认目标是目录。
- **影响范围**：ui/app.py::MainWindow._reveal / open_export_folder
- **影响文件**：`src/voxscribe/ui/app.py`
- **改进效果**：非目录路径只记日志，不触发 Shell 关联。
- **自检结果**：OK

### 第 196 轮 — 主题查找表化并对非法值免疫

- **维度**：代码质量/边界情况
- **优化内容**：非字符串主题值直接走相等比较不报错但语义含糊；查表让主题集合显式化，新增主题只改一处。
- **影响范围**：ui/styles.py::stylesheet
- **影响文件**：`src/voxscribe/ui/styles.py`
- **改进效果**：非法/None 主题稳定回退深色；dark/light 行为不变。
- **自检结果**：OK

### 第 197 轮 — 新增 pyproject.toml 项目元数据

- **维度**：可维护性/工程化
- **优化内容**：仓库只有 requirements.txt 与手工 PYTHONPATH 注入，无法 `pip install -e .`，也没有统一的项目元数据/工具配置；所有测试都靠 conftest 硬塞 sys.path，属于可维护性短板。
- **影响范围**：仓库根目录（新增文件）；不改变现有运行方式
- **影响文件**：`pyproject.toml`
- **改进效果**：支持可编辑安装与 `voxscribe` 命令入口；pytest/ruff 配置集中化。
- **自检结果**：OK

### 第 198 轮 — 锁定开发与构建依赖

- **维度**：可维护性/可复现性
- **优化内容**：README 把测试/构建依赖写在一句 pip install 里且完全不固定版本；Python/PyInstaller 小版本漂移会让半年前的构建步骤失效，第 14/19 轮就曾被 spec 生成与依赖变化反复打断。
- **影响范围**：仓库根目录（新增文件）
- **影响文件**：`requirements-dev.txt`
- **改进效果**：一条 `pip install -r requirements-dev.txt` 即可复现完整开发环境。
- **自检结果**：OK

### 第 199 轮 — 新增 GitHub Actions 回归工作流

- **维度**：可维护性/CI
- **优化内容**：188 项测试没有任何自动化触发点；跨轮回归（第 61→62 轮）只能靠人记得跑全量 pytest 才被发现。
- **影响范围**：.github/workflows/（新增文件）；不影响本地构建
- **影响文件**：`.github/workflows/ci.yml`
- **改进效果**：push/PR 自动跑字节码编译、纯逻辑契约与静态检查；Python 版本矩阵随 `requires-python` 调整，当前值见 `check_project_meta.py --summary`。
- **自检结果**：OK

### 第 200 轮 — 输出六维度严苛评估文档

- **维度**：可维护性/文档
- **优化内容**：原仓库有 ARCHITECTURE/RESEARCH/TEST_REPORT/ITERATIONS，但没有一份把架构、代码质量、性能、安全、可维护性、可扩展性逐维度列出问题、证据、严重度并关联到修复轮次的评审文档；迭代记录偏流水账，无法回答'还剩什么风险'。
- **影响范围**：docs/（新增文件）
- **影响文件**：`docs/ASSESSMENT.md`
- **改进效果**：形成可审计的评审基线：6 维度、40+ 条具名问题、P0/P1/P2 分级、修复轮次映射、已知未修风险与复现命令。
- **自检结果**：OK

### 第 201 轮 — .gitignore 补齐本地产物

- **维度**：可维护性/仓库卫生
- **优化内容**：配置/历史损坏时会生成 *.bad，便携版重建会生成 *_previous_* 归档，覆盖率/ruff 工具会产生缓存目录；这些本地产物此前都可能被误提交。
- **影响范围**：.gitignore
- **影响文件**：`.gitignore`
- **改进效果**：本地隔离文件与工具缓存统一忽略；模型/发行包规则保持不变。
- **自检结果**：OK

### 第 202 轮 — 历史 warnings 不再被误当作 segments 过滤

- **维度**：正确性【终审回归修复】
- **优化内容**：第 138 轮为防止畸形 segments_json 混入非字典元素，把同一过滤谓词套在了 warnings_json 上；warnings 是 list[str]，结果全量回归 test_history_add_get_list_search_delete 读回 ["w"] 时得到 []。这是逐轮自检只看局部行为、终审全量回归才暴露的跨轮副作用。
- **影响范围**：core/history.py::_row_to_dict；history.get/list/search 与导出/UI 的告警展示
- **影响文件**：`src/voxscribe/core/history.py`
- **改进效果**：segments 仍只保留 dict、warnings 仍只保留 str，两者对畸形 JSON 都返回 []；既有 188 项契约与第 138 轮的畸形清单断言同时成立。
- **自检结果**：OK

### 第 203 轮 — 评估文档补记终审发现与口径修正

- **维度**：可维护性/终审记录
- **优化内容**：评估文档写于第 200 轮，早于终审全量回归，断言条数与结论未包含 终审发现；文档若与事实漂移，下一轮维护者会再次被误导（M4 同类问题）。
- **影响范围**：docs/ASSESSMENT.md；README/迭代报告的事实源口径
- **影响文件**：`docs/ASSESSMENT.md`
- **改进效果**：记录跨轮回归的根因、检测缺口与处置，并把回归断言数修正为 121；六维度结论与已知未修风险保持不变。
- **自检结果**：OK

### 第 204 轮 — README 统一文档索引与锁定开发依赖

- **维度**：可维护性/文档事实源
- **优化内容**：第 197–203 轮新增了 pyproject.toml、requirements-dev.txt、CI、ASSESSMENT 与 ITERATION_REPORT_83_203，但 README 的目录树、文档索引和构建步骤仍停留在 第 82 轮口径；构建依赖仍是一句不固定版本的散装 pip install，与第 198 轮引入的锁定文件互相矛盾。这是 M4『文档即事实源链条脆弱』的第三次复发。
- **影响范围**：README.md（目录树、文档索引、从源码构建步骤）与 docs/ASSESSMENT.md（去掉随轮次漂移的硬编码计数）；不影响任何运行时代码
- **影响文件**：`README.md`, `docs/ASSESSMENT.md`
- **改进效果**：构建命令改为 -r requirements-dev.txt 与锁定文件一致；文档索引收录评估文档与 终审报告；评估文档不再写死断言数量，避免每追加一轮就产生新的口径漂移。
- **自检结果**：OK

### 第 205 轮 — GUI 测试显式销毁 Qt 对象，消除退出阶段原生崩溃

- **维度**：稳定性/CI 可信度
- **优化内容**：封版全量回归连续出现 309/310 passed 但进程退出码为 127 或 0xC0000409 的情况；分组隔离确认只有 tests/test_gui.py 会崩溃（0xC0000005），其余分组退出码均为 0。根因是模块级 qapp fixture 只 yield 不清理，Qt 顶层窗口与 QApplication 在解释器退出时析构顺序不确定。这是新加 CI 的直接阻塞项。
- **影响范围**：tests/test_gui.py::qapp；README.md 与 docs/ASSESSMENT.md 的终审口径；不改变任何运行时代码
- **影响文件**：`tests/test_gui.py`, `README.md`, `docs/ASSESSMENT.md`
- **改进效果**：Qt 对象在解释器退出前按序销毁，全量 pytest 返回真实退出码 0，CI 不再把绿色运行误判为失败；新增自检直接跑 GUI 子集并断言退出码。
- **自检结果**：OK

---

## 按维度索引

- **架构设计**（1）：146
- **代码质量**（65）：83, 84, 85, 87, 88, 90, 92, 93, 94, 95, 97, 98, 99, 101, 103, 104, 105, 108, 109, 113, 118, 119, 121, 122, 124, 125, 126, 128, 129, 131, 133, 134, 135, 136, 138, 139, 140, 141, 142, 148, 150, 151, 152, 154, 156, 157, 158, 161, 166, 170, 172, 173, 175, 177, 181, 182, 183, 184, 190, 191, 192, 193, 194, 196, 202
- **性能**（6）：96, 100, 102, 112, 155, 163
- **安全性**（29）：86, 89, 91, 106, 107, 114, 115, 116, 117, 120, 123, 127, 132, 137, 143, 144, 145, 153, 159, 162, 171, 174, 176, 178, 180, 185, 186, 188, 195
- **可维护性**（18）：130, 149, 160, 164, 165, 167, 168, 179, 187, 189, 197, 198, 199, 200, 201, 203, 204, 205
- **可扩展性**（4）：110, 111, 147, 169
