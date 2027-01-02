# 零 JDK 的 AEON R2 反编译器

`aeon_export.py` 用 pypcode 解析 AEON 指令，通过 Ghidra 12.2 的原生 `decompile.exe` 导出伪 C。运行时不启动 Java。输入是**解压并拼接后的运行时镜像**，不能直接传 8 MiB Flash 文件。

分析固件行为前先[查阅已有研究](../../docs/firmware-analysis.md#establish-what-is-already-known)。27UD-10 原厂样本可直接使用[带哈希、导出状态和调用点检查的命令](../../docs/firmware-analysis.md#run-the-decompiler)。下方示例介绍参数用法。引用旧伪 C 时注明来源，只有实际执行导出并检查结果后才能说本次已反编译。

## 运行环境

仓库提供脚本、协议 ID、已修复的 AEON SLEIGH 源码（[`sleigh/`](sleigh/)）和 27UD-10 符号预设。已有本地运行包时，把环境变量指向包含 `decompile.exe` 的目录即可，无需复制文件进仓库。

```powershell
$env:AEON_RUNTIME = 'C:\path\to\runtime'
```

未设置时默认使用本目录下的 `runtime/`。Windows x64、Python 3.12 上实测的依赖如下。

- `decompile.exe` 来自 Ghidra 12.2 的 `Ghidra/Features/Decompiler/os/win_x86_64/`。
- `pylibs/pypcode` 或当前 Python 环境中的 pypcode 4.1.0。可用 `py -3.12 -m pip install pypcode==4.1.0`。
- 使用 pypcode 附带的 `bin/sleigh.exe`，也可将 `sleigh` 编译器加入 `PATH`。导出器和语义测试都从仓库的 [SLEIGH 源码](sleigh/) 编译，每个进程在临时目录编译一次。处理器和调用约定也取自该目录。无需手动安装 `aeon.sla`。缺少依赖时测试返回非零状态。

`python tools/aeon-patchkit/test_sleigh_vs_emu.py` 对比 P-code 与仓库模拟器，覆盖同寄存器寻址、半字读写、负偏移和六种立即数分支。原厂 `0x38EE7E` 的 `bg.lhz r7,-0x5240(r7)` 应从 `0x0048ADC0` 读半字。指令大端，数据小端。

## 仓库根目录运行

```powershell
$dec = "tools/aeon-decompiler"
python tools/aeon-patchkit/mstar_patch_engine.py -i research/reference/original-8m.bin --runtime-out work/before.bin
python "$dec/aeon_export.py" -i work/before.bin -o work/full --symbols "$dec/presets/symbols_27ud10.json" --workers 6 --strict
python "$dec/aeon_export.py" -i work/before.bin -o work/single --symbols "$dec/presets/symbols_27ud10.json" --only HDR_InitPanelColorConfig,0x3851FE --no-deep-scan --strict
```

陌生版本先去掉 `--symbols`，根据实际布局指定 `--base` 和 `--ram`。已知地址可直接用 `--only 0x地址`。新构建使用 [Patchkit](../aeon-patchkit/README.md) 的 `--runtime-out` 输出修改后的镜像，再对照相同入口。

`functions_index.txt` 列出目标和导出状态，`all_functions.c` 包含伪 C。使用预设时还有 `named_functions.c`。

扫描先从复位入口沿控制流解码，再处理预设和手动地址。可以指定函数内部的合法指令起点。若预设入口与已解码指令重叠，默认警告并跳过。显式请求该入口或使用 `--strict` 会报错并返回非零状态。`--strict` 也会报告导出失败。边界检查只覆盖已经解码的代码，无法证明孤立地址一定是函数入口。

微星 MAG 273QP QD-OLED X24 请分别使用 [FW.033](presets/symbols_msi_273qp_x24_033.json) 和 [FW.120](presets/symbols_msi_273qp_x24_120.json) 的预设。两版的菜单、查找表和浮点函数地址偏移各不相同。参见[完整导出与回放命令](../../docs/mst9u6-comparison.md#reproduce-offline)和 [Boost 计算模型](../../research/msi_boost_model.py)。

## 调用约定与函数原型

通用 [SLEIGH 语义](sleigh/aeon_ORBIS32.sinc) 将算术进借位 `CY`、有符号溢出 `OV` 和比较标志 `F` 分开。普通加减和立即数加法产生标志，`bn.addc`、`bn.subb` 和 `bg.addic` 先读旧的 `CY` 再生成新值，`bn.clz` 计算 32 位前导零个数。[调用约定](sleigh/aeon.cspec) 使用 r3 至 r8 传参，调用可以改写这六个寄存器。64 位返回值的低字在 r3，高字在 r4。上述规则即使不加载预设也生效。

知道某个函数的类型时，可以在 `--symbols` 的 JSON 中加上 `prototypes`。以下片段适用于 27UD-10 原厂运行时。

```json
{
  "functions": {
    "0x3E9EE8": "SoftI32_ToF64",
    "0x3E9CA5": "SoftF64_Div"
  },
  "prototypes": {
    "0x3E9EE8": {"return": "double", "params": ["int"]},
    "0x3E9CA5": {"return": "double", "params": ["double", "double"]}
  }
}
```

- 每个原型都要有对应的 `functions` 入口。导出器会把带类型的寄存器存储信息交给原生 Ghidra，影响函数本身及其调用者。只有名字的条目继续由反编译器推断类型。单独用 `--only` 导出调用者时也可使用被调函数原型。
- 支持 `int`、`uint`、`float`、`void*`、`double`、`longlong`、`ulonglong`。三个 64 位类型各占两个相邻寄存器，按参数顺序连续分配，低字在前。空数组表示无参数，`void` 只用于返回值。超过六个寄存器字、变参、按值传结构体或依赖栈参数的函数请只提供名字。
- [27UD-10 预设](presets/symbols_27ud10.json) 提供 27 个软件浮点辅助函数以及亮度设置和字节复制函数的原型。名称按离线行为标注，`CmpNaNPos` 和 `CmpNaNNeg` 区分任一操作数为 NaN 时返回 +1 或 −1 的比较例程。地址后缀用于区分行为相同的入口。未确认原厂符号名或工具链版本。预设不会自动校验固件版本，其他机型或构建须重新定位并验证。
- 以 [HDR10 的 MaxLum 路径](../../docs/hdr-auto-fix.md) 为例，`0x3A7407` 调用整数转双精度函数，`0x3A740E` 和 `0x3A7412` 顺序保存 r3、r4。输入 420 时模拟得到 `0x00000000` 和 `0x407A4000`，合为 420.0。`0x3A7428` 的除法调用现在能显示为 `SoftF64_Div(dVar1,10000.0)`，结果 0.042。复制描述符的两处调用也能显示沿用的目标指针。调用原型依然需要用指令和回放交叉验证。

```powershell
python tools/aeon-decompiler/test_discovery.py
python tools/aeon-patchkit/test_sleigh_vs_emu.py
python tools/aeon-decompiler/test_prototypes.py
python "$dec/aeon_export.py" -i work/before.bin -o work/typed --symbols "$dec/presets/symbols_27ud10.json" --only HDR_SetPanelMaxLuminance,HDR_CopyStaticGamutDescriptor,SoftF64_Div,0x3AA72C --strict
```

[原型测试](test_prototypes.py) 需要原厂参考镜像和原生运行时。它用 [ToneCPU](../../research/verify_hdr10_maxlum.py) 在内存中解释辅助函数，另行检查原生导出的类型和实参。222 组新增的算术与前导零用例用 Python 整数运算对照 P-code。验证范围不含芯片实测和所有可能的调用约定。

## 如何理解结果

`xrefs.json` 中的 `scope` 标明发现、请求和成功导出的数量。

- `call_sites` 按目标地址列出发现阶段遍历到的直接 CALL 指令位置。`--only` 仍会做函数发现，显式地址也会用作起点。该索引不收录间接调用或跳转。
- `jump_tables` 按间接跳转地址列出目标，保留顺序和重复项。支持同一条指令或相邻两条指令完成的无符号上界检查，也能跟踪提前移位的索引副本。表项可为 1、2、4 字节，按实际加载、扩展、移位和加法还原绝对或相对目标。缺少上界或无法追踪索引时跳过。
- `function_refs` 按入口列出拼出地址的指令和数据区对齐的指针槽。地址相同也可能只是常量巧合。深度扫描会结合栈帧识别入口，包括复位后连续向量槽中具有相同开头的异常处理代码。对于没有栈帧的短回调，扫描器还会检查前一条返回指令、数据指针和短函数体。连续三个以上的代码指针可能来自跳转表，不能单凭它们新增这类入口。`--no-deep-scan` 关闭向量扩展、指针和返回后间隙扫描。
- `callback_stores[槽位][目标]` 列出可能写入该函数地址的指令。分析器跟踪栈上的保存和重载，按调用约定保留寄存器。遇到可计算的条件或跳转表时只跟随对应分支。每个地址构造点最多跟踪 96 条指令，同一位置只访问一次。无栈帧的短函数和跳板也可通过回调注册及使用记录被发现。
- `indexed_callback_stores` 按数组读取表达式列出可能对应的写入。读写步长和偏移相同仍无法确定运行时下标相同。
- `indirect_calls` 按 `jalr` 地址列出可能的读取槽位和候选目标。来源包括寄存器常量、有界表、镜像中的指针和匹配的槽位写入。如果两个数组都为空，请查下方的读取表达式。候选不反映写入顺序，也不能穷举循环或不同路径的寄存器状态。实际命中请看模拟器的 `observed_calls`。
- `indirect_sources` 给出符号化读取路径，最多代入四层直接调用的实参。例如 `0x0036B81B: load32(r4 + 0xc)` 中的 `r4` 取自该入口。`load32` 表示按小端读取一个 32 位字。`i0`、`i1` 是待确定的下标，步长不能说明数组长度。合流时可能漏掉其他来源，代入的实参也可能被运行时条件排除。
- `observed_calls` 仅在使用 `--trace` 时出现，按调用指令汇总实测目标，保留不同输入下出现的多个地址。原始报告中保留每组输入和调用顺序。导入轨迹会将实测目标加入扫描起点。评估自动发现时请单独运行一次无轨迹导出。
- `callers`、`callees`、`data_refs` 和 `string_refs` 来自成功导出的伪 C，受 `--only` 限制。数据索引识别预设符号名、运行时和 RAM 范围内的候选地址。数值常量仍可能误报，优化掉的引用也可能漏掉。
- 原厂预设下，`data_refs["0x0048ADC0"]` 包含对 `_g_HDRInputActive` 的引用。`call_sites["0x00389D58"]` 有 `0x2956CE`、`0x37EA60` 两处。伪 C 中有三个调用者，因为 `0x37ED5D` 通过 `bg.j 0x37E825` 跳入另一个入口，两个入口共享 `0x37EA60`。修改调用点前请核对反汇编。

以 27UD-10 为例，分析 HDR 自动检测可用 `--only HDR_ProcessInputDetection,HDR_DetectAndDispatchMode,HDR_ApplyModeAndColor,HDR_LoadStaticPreset1DLUT`。`DV_ModeC_LoadGammaEntry`（`0x37EE40`）只标记模式 `0xC` 内的加载代码块，单独导出会漏掉上游模式判断。请对照 [V8 的两条执行路径](../../docs/v8-handoff.md#区分模式和写表路径)。

检查 HDR 白点时，从 `HDR_GamutMappingConfig`（`0x3AB62C`）开始。旧预设中的 `0x3ABB40` 位于 `0x3ABB3E` 的四字节 `b.jal 0x3E7C10` 内，下一条指令从 `0x3ABB42` 开始。用 `0x3ABDBC` 的调用参数区分面板描述符和映射目标，详见[五模式对照](../../docs/v10-handoff.md#hdr10-mode-evidence)。

## 无符号验证

`py -3.12 tools/aeon-decompiler/test_discovery.py` 使用合成指令验证不同加载地址、跳转表、索引改写、回调注册、异常向量和指令边界。只需要 P-code 运行环境。

用上文生成的原厂运行时镜像验证自动发现时，省略 `--symbols` 和 `--only`。对 [V10](../../docs/reproduce.md#reproduce-the-published-images-offline) 重复同样的提取和导出步骤，使用单独的输出目录。

```powershell
py -3.12 tools/aeon-decompiler/aeon_export.py -i work/before.bin -o work/blind --strict
$refs = Get-Content -Raw work/blind/xrefs.json | ConvertFrom-Json
$refs.jump_tables.'0x003AC4A8'
$refs.call_sites.'0x003AB62C'
$refs.function_refs.'0x00397165'
$refs.callback_stores.'0x00551D04'
$refs.indirect_calls.'0x003E637C'
$refs.indirect_sources.'0x0036B837'
py -3.12 research/verify_callback_discovery.py work/before.bin work/blind/xrefs.json
```

两份 27UD-10 样本各导出 5,981 个入口，恢复 197 张表、3,455 项。`0x3AC4A8` 有 15 项，`0x3AB62C` 有 8 处直接调用，包括 `0x3AC5BE`。原厂和 V10 分别发现 36,804 和 36,803 处直接调用。入口数和导出成功率不能证明完整覆盖。

按当前最具体的证据对两份样本各自的 500 处 `jalr` 分类，同一调用点只计一次。

| 证据 | 调用点 | 接下来如何核对 |
| --- | ---: | --- |
| 有静态候选目标 | 232 | 核对注册条件、写入顺序和仿真命中 |
| 仅定位到具体槽位，尚无候选目标 | 21 | 在调用前读取该槽位，查明初始化来源 |
| 仍依赖参数、结构体字段或下标 | 247 | 从 `indirect_sources` 追踪实参和内存，再仿真具体输入 |

5 处旧版固定槽位被修正为动态下标。例如 `0x3E1E63` 经过 `ff1` 运算选择槽位，`0x55223C` 是数组基址。其 P-code 内部有循环，顺序执行一次会错误地把下标固定为零。

[27UD-10 回归脚本](../../research/verify_callback_discovery.py) 独立检查调用指令、8 个注册槽位和两个指定的数组写入。它还分别用两个原始描述符调用 `0x36C8AF`，确认 `0x36B837` 在这两组输入下分别调用 `0x376B8B` 和 `0x376BA2`。更换固件后应重新定位这些测试输入。

### 用仿真核对回调

以下地址只适用于这两份样本。将原厂和 V10 的运行时文件分别放在 `work/before.bin` 和 `work/after.bin`。在同一份仿真内存中先注册再调度，运行到回调入口即停止。

```powershell
py -3.12 tools/aeon-patchkit/diff_emu.py --format runtime --base work/before.bin --candidate work/after.bin --setup-entry 0x39714B --entry 0x3E629D --sweep r3=0 --watch-mem 0x551D04:4 --stop-at 0x397165 --trace-indirect --expect-diff none --json-out work/timer.json
```

两份样本均在 `0x39714F` 构造地址 `0x397165`，由 `0x3E645F` 写入槽位 `0x551D04`。报告中的 `observed_calls` 均记录 `0x003E637C → 0x00397165`。这里只验证该初始状态下的调度，未运行回调主体。

### 批量验证动态目标

先按上文生成 `work/blind/xrefs.json`。以下测试从 27UD-10 的描述符循环 `0x36E35F` 开始，为每个选择值重新初始化仿真内存，在 `0x36E3B7` 停止。输入范围来自 `0x36F38D` 的上界比较，固件自行读取记录数量并计算描述符地址。

```powershell
py -3.12 research/verify_callback_discovery.py work/before.bin work/blind/xrefs.json --sweep work/descriptors.json
py -3.12 tools/aeon-decompiler/aeon_export.py -i work/before.bin -o work/traced --strict --trace work/descriptors.json
$traced = Get-Content -Raw work/traced/xrefs.json | ConvertFrom-Json
$traced.observed_calls.'0x0036B837'
```

两份样本各完成 122 组输入、308 次描述符调用。58 处间接调用共出现 2,912 对不同的调用点和目标，涉及 367 个目标地址。这些地址在各自的无符号、无轨迹导出中均有对应伪 C。以上 58 处与 232 处静态候选没有重叠，另外 210 处仍需要其他输入或运行时状态。单独执行循环不能证明实际设备会遍历全部选择值。

`--trace` 也可读取当前版 `diff_emu.py --trace-indirect --json-out` 的结果，传入多个报告时重复该参数。只采纳运行时 SHA-256 和加载基址匹配、无执行错误的记录。每份报告至少要有一条匹配的完整记录。不同版本请分别生成轨迹。旧报告缺少镜像标识时需要重新运行仿真。
