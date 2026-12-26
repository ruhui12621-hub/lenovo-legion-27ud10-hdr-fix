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
- `aeon/aeon.pspec`、`aeon/aeon.cspec` 与编译后的 `aeon.sla`：请直接基于本目录已修正的 [`sleigh/`](sleigh/) 源码编译（`sleigh.exe sleigh/aeon.slaspec aeon.sla`），并放入 `pypcode` 的 `SPECFILES_DIR/AEON/data/languages/`。本目录 `sleigh/` 已修复上游 [ghidra-aeon](https://github.com/shinyquagsire23/ghidra-aeon) 两处关键缺陷：
  1. `aeon.slaspec` 中 `i16_uimm4_2` / `i24_uimm4_2` 位域修正为 `(4, 5)`；
  2. **P0 语义修复**：`aeon_ORBIS32.sinc` 中 `bn.lh` / `bn.lbz` / `bg.lhs` / `bg.lhz` / `bg.lbz` 改为 `zext/sext(*:N ...)`，修复 `rD == rA`（目标寄存器等于基址寄存器）时提前清零高位导致 `0x48ADC0`（`g_HDRInputActive`）被误解析为 `0xFFFFADC0` 的严重缺陷。指令大端，数据小端。

## 仓库根目录运行

```powershell
$dec = "tools/aeon-decompiler"
python tools/aeon-patchkit/mstar_patch_engine.py -i research/reference/original-8m.bin --runtime-out work/before.bin
python "$dec/aeon_export.py" -i work/before.bin -o work/full --symbols "$dec/presets/symbols_27ud10.json" --workers 6
python "$dec/aeon_export.py" -i work/before.bin -o work/single --symbols "$dec/presets/symbols_27ud10.json" --only HDR_InitPanelColorConfig,0x3851FE --no-deep-scan
```

陌生版本先去掉 `--symbols`，根据实际布局指定 `--base` 和 `--ram`。已知地址可直接用 `--only 0x地址`。新构建使用 [Patchkit](../aeon-patchkit/README.md) 的 `--runtime-out` 输出修改后的镜像，再对照相同入口。

`functions_index.txt` 列出成功和失败的目标，`all_functions.c` 包含伪 C，`xrefs.json` 记录全固件调用关系（`callers` / `callees`）、数据地址引用与字符串引用。使用预设时还有 `named_functions.c`。加 `--strict` 可在存在失败时返回非零状态。

## 如何理解结果

以 27UD-10 为例，分析 HDR 自动检测可用 `--only HDR_ProcessInputDetection,HDR_DetectAndDispatchMode,HDR_ApplyModeAndColor,HDR_LoadStaticPreset1DLUT`。`DV_ModeC_LoadGammaEntry`（`0x37EE40`）只标记模式 `0xC` 内的加载代码块，单独导出会漏掉上游模式判断。请对照 [V8 的两条执行路径](../../docs/v8-handoff.md#区分模式和写表路径)。

预设中的 53 个代码地址也是递归分析的起点，包含函数内部的代码块。在本项目的原厂样本上，无预设发现 4,668 个入口，使用预设发现 4,683 个。无预设时漏掉了已知的 `0x397165` 计时器入口。所有已发现函数均可导出，不代表覆盖全部代码或解析了间接调用。核对行为时结合反汇编和 [AEON 模拟器](../../research/README.md)。
