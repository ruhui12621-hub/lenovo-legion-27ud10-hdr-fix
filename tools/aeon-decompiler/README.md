# 零 JDK 的 AEON R2 反编译器

`aeon_export.py` 用 pypcode 解析 AEON 指令，通过 Ghidra 12.2 的原生 `decompile.exe` 导出伪 C。运行时不启动 Java。输入是**解压并拼接后的运行时镜像**，不能直接传 8 MiB Flash 文件。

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
python "$dec/aeon_export.py" -i work/before.bin -o work/full --symbols "$dec/presets/symbols_27ud10.json" --workers 6
python "$dec/aeon_export.py" -i work/before.bin -o work/single --symbols "$dec/presets/symbols_27ud10.json" --only HDR_InitPanelColorConfig,0x3851FE --no-deep-scan
```

陌生版本先去掉 `--symbols`，根据实际布局指定 `--base` 和 `--ram`。已知地址可直接用 `--only 0x地址`。新构建使用 [Patchkit](../aeon-patchkit/README.md) 的 `--runtime-out` 输出修改后的镜像，再对照相同入口。

`functions_index.txt` 列出目标和导出状态，`all_functions.c` 包含伪 C。使用预设时还有 `named_functions.c`。`--strict` 在请求的函数有导出失败时返回非零状态。

`xrefs.json` 中的 `scope` 标明发现、请求和成功导出的数量。

- `call_sites` 按目标地址列出发现阶段遍历到的直接 CALL 指令位置。`--only` 仍会做函数发现，显式地址也会用作起点。该索引不收录间接调用或跳转。
- `callers`、`callees`、`data_refs` 和 `string_refs` 来自成功导出的伪 C，受 `--only` 限制。数据索引识别预设符号名、运行时和 RAM 范围内的候选地址。数值常量仍可能误报，优化掉的引用也可能漏掉。
- 原厂预设下，`data_refs["0x0048ADC0"]` 包含对 `_g_HDRInputActive` 的引用。`call_sites["0x00389D58"]` 有 `0x2956CE`、`0x37EA60` 两处。伪 C 中有三个调用者，因为 `0x37ED5D` 通过 `bg.j 0x37E825` 跳入另一个入口，两个入口共享 `0x37EA60`。修改调用点前请核对反汇编。

## 如何理解结果

以 27UD-10 为例，分析 HDR 自动检测可用 `--only HDR_ProcessInputDetection,HDR_DetectAndDispatchMode,HDR_ApplyModeAndColor,HDR_LoadStaticPreset1DLUT`。`DV_ModeC_LoadGammaEntry`（`0x37EE40`）只标记模式 `0xC` 内的加载代码块，单独导出会漏掉上游模式判断。请对照 [V8 的两条执行路径](../../docs/v8-handoff.md#区分模式和写表路径)。

检查 HDR 白点时，从 `HDR_GamutMappingConfig`（`0x3AB62C`）开始。旧预设中的 `0x3ABB40` 位于 `0x3ABB3E` 的四字节 `b.jal 0x3E7C10` 内，下一条指令从 `0x3ABB42` 开始。用 `0x3ABDBC` 的调用参数区分面板描述符和映射目标，详见[五模式对照](../../docs/v10-handoff.md#hdr10-mode-evidence)。

预设中的 53 个代码地址也是递归分析的起点，包含函数内部的代码块。在本项目的原厂样本上，无预设发现 4,668 个入口，使用预设发现 4,727 个。无预设时漏掉了已知的 `0x397165` 计时器入口。所有已发现函数均可导出，不代表覆盖全部代码或解析了间接调用。核对行为时结合反汇编和 [AEON 模拟器](../../research/README.md)。
