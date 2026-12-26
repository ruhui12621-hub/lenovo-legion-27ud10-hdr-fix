# Zero-JDK AEON R2 Full-Firmware Decompiler (`aeon_export.py`)

纯 Python + 纯 C++ 的 **零 JDK / 零 Java** AEON R2 全固件反编译导出工具：
- 直接通过 Ghidra 12.2 二进制 IPC 协议驱动原生 `decompile.exe`；
- 显式分离 **数据小端（`bigendian="false"`）+ 指令大端（`aeon.sla`）** 与 `aeon.cspec` 调用约定，输出伪 C 与原版 Java Ghidra 12.2 语义一致；
- 自动递归下降 + 指针表/序言扫描发现全固件 ~4,683 个函数，并自动扫描还原 3,600+ 条 ASCII 明文字符串；
- 6 进程并行 + 单函数超时看门狗自动重启，全固件导出约 70 秒（100% 成功率），单函数定向查询约 1~2 秒。

## 运行环境准备（不含二进制入库，按需本地放置）

1. 安装纯 C++ SLEIGH 解码库 `pypcode`：
   ```powershell
   py -3.12 -m pip install pypcode
   ```
2. 将 Ghidra 12.2 原生 `decompile.exe` 放入 `runtime/decompile.exe`（可从 Ghidra 发行包 `Ghidra/Features/Decompiler/os/win_x86_64/decompile.exe` 提取，无需 JDK）。
3. 将编译好的 AEON R2 处理器定义（`aeon.sla`、`aeon.ldefs`、`aeon.pspec`、`aeon.cspec`，来源 `shinyquagsire23/ghidra-aeon`，其中 `aeon.slaspec` 的 `i16_uimm4_2` / `i24_uimm4_2` 需修正为 `(4, 5)`）放入 `runtime/aeon/` 与 `pypcode` 的 `SPECFILES_DIR/AEON/data/languages/`。

## 使用方法

```powershell
# 全固件导出（带 27UD-10 符号预设）
py -3.12 tools/aeon-decompiler/aeon_export.py `
  --input aeon-loaded-at-0x200000.bin `
  --symbols tools/aeon-decompiler/presets/symbols_27ud10.json `
  --out out_27ud10 --workers 6

# 秒查指定函数（约 1~2 秒）
py -3.12 tools/aeon-decompiler/aeon_export.py `
  --input aeon-loaded-at-0x200000.bin `
  --symbols tools/aeon-decompiler/presets/symbols_27ud10.json `
  --out out_single --only HDR_InitPanelColorConfig,0x3851FE --no-deep-scan
```
