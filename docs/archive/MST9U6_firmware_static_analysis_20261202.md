# Lenovo Legion Pro 27UD-10 / MST9U6 固件静态分析记录

> **早期静态分析归档。** 本页保留当时的证据和假设。后续定位到的函数、实机刷写及离线复现方法见[研究交接](../research-record.md)。

分析日期：2026-12-02

## 样本与完整性

- 输入文件：`MstarFullRead_20261201_100021.bin`
- 大小：8,388,608 bytes (`0x800000`)
- SHA-256：`aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc`
- 主映像头位置：`0x10000`
- 主映像 ROM 起点：`0x40080`
- 主映像加载基址字段：`0x200000`
- 主映像结束偏移：`0x1A0C22`
- 主映像范围长度：`0x160BA2`
- 主映像 CRC32（MStar MSB-first 算法）：`E6DC3BC9`，与头字段一致
- 整包长度字段：`0x1D0C40`
- 整包 CRC32：`81670874`，与尾部记录一致

芯片字符串包含 `MST9U6`，并找到 `Pro 27UD-10` 等机型/配置文本。

## 解压出的独立数据段

在整个 BIN 绝对偏移 `0xCEAF8` 找到可完整结束的 raw DEFLATE 子流。它前面的 `0x43880..0xCEAF8` 区域包含型号/配置字符串（例如 `MSTAR_SECURE_STORE_FILE_MAGIC_ID`、`Pro 27UD-10`、`U27U2P` 等），不能把整段简单视作同一个连续 DEFLATE 输入。因此当前确认的是映像内一个完整压缩子段，不宣称已还原整个启动映像：

- 起始：`0xCEAF8`
- 结束（不含）：`0x1A0C1C`
- 压缩长度：`0xD2124` (860,452 bytes)
- 解压后长度：`0x1F59B0` (2,054,576 bytes)
- 结束状态：`eof=True`
- 未消费尾随数据：0 bytes
- 解压段 SHA-256：`2f52c1da58e28f601f7584fb134e05437e55cd688cddb645c30aad0bc74b8a69`
- 流后 6 bytes：`B0 59 1F 00 DB 6B`；前 4 bytes 小端值为 `0x1F59B0`，与实际解压长度吻合。最后两字节暂不标注为哪种校验值。

解压后文件：`Mstar_runtime_decompressed_0x1F59B0.bin`（本次仅提交分析报告，未将该二进制另行加入仓库）。

## 目标功能线索

解压段中出现以下与 OLED/计时有关的字符串：

| 解压段偏移 | 字符串 |
|---:|---|
| `0x1E3880` | `SetOSDOLED_LowPowerConsumptionMode` |
| `0x1EF71C` | `monitor_ap/CUSTOM/COMMON/APP/../../../EXTDEVICE/API_Oled.c` |
| `0x1EFCC8` | `monitor_ap/CUSTOM/COMMON/USERFUN/SystemFunc.c` |
| `0x1F0066` | `TimerOnOff_DDCCI==%d` |
| `0x1F029B` | `Check timer` |
| `0x1F3BD9` | `API_SAMOled_SetOledState = %x` |
| `0x1F3D32` | `ucOLEDTurnOnState Timer =%d %d` |
| `0x1F3D53` | `ucSAM_NowOLEDCtrlOffState Timer=%d` |
| `0x1F3E7E` | `Do OFF pre =%d Now=%d time=%d` |
| `0x1F49D7` | `./timer_cb/timer_cb.c` |

这些字符串证明固件包含 OLED 状态控制及 timer callback 模块相关代码/数据线索，但**不能单独证明**该 timer callback 就是 30 分钟亮度回落的来源，也不能从日志字符串推出计时周期。

## 架构与反汇编试验

已从公开 AEON R2 指令表对解压段偏移 `0x1588` 起的 256-byte 样本作小范围解码，得到 87 条指令（末尾有 1 个字节未覆盖）。样本呈现合理的函数序言、寄存器保存、条件分支和函数调用，例如 `b.addi`、`b.sw`、`b.mov`、`b.bleui`、`b.jal` 等，说明 AEON R2 反汇编路线适用。这里的虚拟加载地址尚未对 MST9U6 这份固件最终确认，因此只把解码结果视为指令集验证，不拿分支目标地址作结论。

但本次没有在运行环境中完成 Ghidra/Reko 的完整工程分析，也没有生成完整汇编或伪 C。现在的产物是**已验证解压段 + 初步字符串定位 + 小样本指令解码**，不是完整反编译。

## 对“30 分钟计时器”的当前结论

- 已找到 `timer_cb/timer_cb.c` 源文件路径字符串，以及 OLED turn-on/turn-off 状态相关 Timer 日志。
- 在解压段中，未找到简单直接的 32-bit 常量 `1800`、`180000` 或 `1800000`（以常见整数小端/大端编码搜索）。
- 这不是排除证据：周期可能由 RTOS tick、多个计数器、配置表、时间基数换算，或另一个协处理器/MCU 实现。
- 下一步必须做 AEON R2 全量反汇编、识别代码/数据段、建立这些字符串的交叉引用，重点追踪 `timer_cb` 模块和 OLED 状态机。

## 相关公开技术参考

- MStar 公共启动代码中，`DE AD BE` 格式分支使用 `MsDecompress`，其实现采用 raw DEFLATE（`inflateInit2(..., -MAX_WBITS)`）；这是通用 MStar 代码参考，不代表所有 MST9U6 变体完全一致：https://github.com/neuschaefer/mstar-mboot
- AEON R2 指令表及反汇编实现参考：https://github.com/niklas389/dough_es07d03_firmware/tree/main/tools/aeon
- AEON Ghidra 插件来源：https://github.com/eb4x/ghidra-plugin-aeon

## 2026-12-02 后续：MCS-51 / 8051 候选代码

已在 8 MiB 样本中提取四个候选 8051 区域，并交给 Reko 0.12.5：

| BIN 偏移 | 提取长度 | SHA-256（前 12 位） | 观察 |
|---:|---:|---|---|
| `0x00000` | `0x10000` | `e505e537a57f` | 与其余三段开头/内容差异很大 |
| `0x10080` | `0x0FF80` | `0a403aed78a8` | 复位向量为 `LJMP 0x13C8` |
| `0x20080` | `0x0FF80` | `0f84ce2b737e` | 复位向量为 `LJMP 0x13C8` |
| `0x30080` | `0x0FF80` | `ee45010ee23f` | 复位向量为 `LJMP 0x13C8` |

三段 `0x10080/0x20080/0x30080` 的前 64 KiB 字节相似度约 38%–48%，不是简单的相同固件副本。其向量表还包含候选入口 `0x1FD8`、`0x09EA`、`0x197B`、`0x1CBC`、`0x1A4F`。这些是按 8051 向量布局得到的入口候选，具体中断源/处理功能尚未确认。

Reko 已输出三段的 `.asm`、`.dis` 和伪 C 文件；部分 SSA/结构化分析报错，但原始反汇编仍然可用。**这些区域目前只能称为 BIN 内的 MCS-51/8051 候选固件段，不能据此断言它们分别属于三颗独立物理芯片。**

### 对 HDR 定时变暗问题的意义

- 8051 候选代码提供了主 AEON R2 之外的新追踪方向，但目前没有从这些代码中确认 30–40 分钟计时器、HDR 亮度下调或 OLED 面板保护动作。
- 之前找到的 `OLEDAdjustBrightness`、`BrightnessReg`、温度/EL sensing 和保护计数器线索，仍然是更直接的 OLED 亮度控制候选。
- 用户已明确确认：任何 OSD 操作都不会影响变暗。因此后续分析不再把 OSD 操作当作触发原因；应追自动计时/温度/面板保护状态及其最终亮度写入。
- 已追加一次定向 Reko 分析任务，显式以 8051 复位入口和上述向量入口作为反编译起点，输出待检查。任务完成前不把向量入口解释为已识别的 Timer ISR。

### 当前判断

BIN 内确实存在可继续追踪的多段 8051 候选代码，但尚无证据证明变暗根因一定在这些段中，也没有证据证明它一定由另一颗独立芯片造成。下一步优先检查向量入口及其调用链，再把找到的周期/状态变量追到 OLED 亮度寄存器或面板通信写入。


## 2026-12-03：独立复核主映像范围并建立可复现分析包

本次从原始备份文件 `MstarFullRead_20261201_100021.bin` 重新核对，而不是依赖先前的提取结果：

- 原始文件大小：8,388,608 bytes（8 MiB）。
- SHA-256：`aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc`。
- 位于 Flash 偏移 `0x10000` 的头字段：ROM 起点 `0x00040080`、运行/加载基址字段 `0x00200000`、运行结束地址字段 `0x00360BA2`、映像结束偏移 `0x001A0C22`。
- 候选主映像范围：`[0x40080, 0x1A0C22)`，长度 `0x160BA2`（1,444,770 bytes）。
- 按 MSB-first CRC32（poly `0x04C11DB7`、init 0、无 xorout）重新计算为 `E6DC3BC9`，与头部 CRC 字段完全一致。

这进一步支持主映像候选范围与提取字节正确；但 CRC 匹配不等于入口点已知，也不等于该区域就是单一 CPU 的完整可执行映像。

### 本次实际检查的尾部候选区

在 `[0x1A0C22, 0x1D0C40)` 找到以下字符串：

- `Timer_SECU_R2: %d`
- `interrupt.c`
- `mhal_default_isr vector: %ld regs: %p`
- `SPR_PICMR3 = 0x%x`、`SPR_PICMR = 0x%x`、`SPR_SR = 0x%x`
- `r2 %d_ticks=%d`
- `SPR_SR2 = 0x%x`、`SPR_PICMR2 = 0x%x`
- `MST9U6_SECU: %s @%s(%s)`
- `Not enough buffer to attach timerCB!!!!!`、`Not enough buffer to set period!!!!!`

这些是 SECU_R2 / 中断 / timer callback 相关实现的强线索，但仍然没有把字符串引用定位到具体函数，也没有证明其回调周期是 30 分钟或其动作会改变 OLED/HDR 亮度。

### 仓库内可复现提取

当时的提取脚本先校验原始固件 SHA-256、头字段和主映像 CRC，再从原始 BIN 提取以下内容：

1. `MST9U6_main_candidate_load_0x00200000.bin`
2. `MST9U6_flash_head_0x00000000_0x00040000.bin`
3. `MST9U6_tail_candidate_0x001A0C22_0x001D0C40.bin`
4. `README_analysis.txt`

本仓库的[本地提取工具](../../research/extract_regions.py)可以从原始 8 MiB 备份重新生成这些固件区域，并额外生成 AEON 运行镜像，具体命令见[研究交接](../research-record.md#reproduce-the-offline-results)。

### 后续反汇编优先级

1. 确定尾部 SECU_R2 区域的真实 load mapping 和代码起点，不将字符串偏移直接当作运行地址。
2. 使用已验证适用于 AEON R2 的变长指令解码器，从可验证的入口/向量开始反汇编，识别 timer callback 注册、period 参数及 tick 换算。
3. 对主 AEON R2、8051 候选段和 SECU_R2 候选段分别建立代码/数据边界；不能因为同一 BIN 中有多个候选段就推断为多颗独立物理芯片。
4. 只有追踪到 OLED 亮度寄存器、面板通信写入或实际保护状态变化，才能把某个计时器与 HDR 亮度回落建立因果联系。

**截至本记录：没有完成固件模拟，没有完成全量伪 C 反编译，也没有确认 30–40 分钟亮度下降的根因。**


## 2026-12-03 后续：尾部候选区出现两个 64 KiB 的 MCS-51/8051 固件窗口

对提取文件 `MST9U6_tail_candidate_0x001A0C22_0x001D0C40.bin` 进行字节级检查后，发现尾部并非单一连续代码区：

- 前 64 KiB 窗口：Flash `[0x1A0C22, 0x1B0C22)`，包含 `Timer_SECU_R2`、中断/PIC、寄存器转储及 timer callback 日志字符串。
- 其后两个连续 64 KiB 窗口：Flash `[0x1B0C22, 0x1C0C22)` 和 `[0x1C0C22, 0x1D0C22)`。
- 两个窗口在相对偏移 `+0x0E..+0x0FF` 的字节完全相同；`+0x80..+0x0FFF` 也完全相同。自 `+0x1000` 起内容出现明显分歧。
- 在两个窗口的 `+0x0E` 附近均可见类似 8051 `LJMP addr16` 的向量/跳转序列；例如 `02 0F 5E`、`02 2B 59`。按窗口起点作为程序存储器基址时，目标地址落在该 64 KiB 窗口内部。窗口内 `+0x0F5E` 及之后出现大量符合 MCS-51 指令形态的字节序列。

### 当前解释边界

这为尾部存在两个 64 KiB MCS-51/8051 固件映像槽提供了较强证据，并且两个槽共享向量/前段代码、后段实现不同。它们可能是不同版本、不同配置、不同子系统或双映像槽；**目前不能判断它们分别对应两颗物理芯片，也不能判断哪个槽在本机实际运行。**

更重要的是，前一个 64 KiB 区域中的 `Timer_SECU_R2` 字符串与后两个 8051 候选映像是不同的结构区域。不能把 SECU_R2 的 timer callback 字符串直接归因于这两个 8051 程序。下一步要分别识别第一段的 AEON R2 代码边界，以及两个 MCS-51 映像的复位/中断向量和调用链。


### 同家族固件的外部交叉参照

独立社区研究项目对 MSI MAG 273QP QD-OLED X24 的两条 MST9U6 固件分支记录了相同的构建标记：`MST9U6`、`MST9U6_SECU`、`src/MST9U/interrupt.c` 和 `MSTAR`。这与本样本中出现的 MST9U6/SECU/interrupt 字符串相互印证，说明它们是 MST9U6 固件构建/安全子系统相关标识，而非偶然文本。该外部研究没有提供本 Lenovo 固件的相同映像映射，因此不能据此移植其地址或函数结论。

参考：SergeyZh, *MSI OLED scaler research*, MStar / MediaTek 小节： https://github.com/SergeyZh/mpg-341cqpx-qd-oled-re/blob/main/docs/msi-oled-scaler-research.md
