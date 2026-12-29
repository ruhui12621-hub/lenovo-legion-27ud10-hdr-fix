# Gamma V2 共享回退表的高光肩化曲线

> 本目录所有操作均为**离线构建 + 模拟器验证**。唯一接触硬件的动作是
> **只读** ISP 读取当前固件前缀（已获授权），**没有执行任何擦除/写入/刷写**。

## 交付物

| 文件 | 说明 |
|---|---|
| `firmware-gamma-v2.bin` | 8 MiB 完整候选固件，SHA-256 `aef16da81e90cb3ef8dbd780ede460e835ea72bdc8ee1bf24679b8486a340617` |
| `new_table.bin` | 新 Gamma 压缩表（0x140 字节），7 张备用表统一用它 |
| `verification-report.json` | 综合模拟器测试报告 |
| `flash-plan.json` | 双升级路径 + 扇区/写入顺序/审计清单 |
| `live_prefix.bin` | 从你显示器实机读出的 1,908,736 字节前缀（只读） |
| `curve.py` / `reencode.py` / `build.py` / `verify_all.py` / `flash_plan.py` | 可复现的构建、重编码、验证脚本 |

## 曲线设计（参考 ITU-R BT.2390 高光滚降）

- 满量程目标 16383（0x3FFF）；**实际终点 16380（0x3FFC）**——这是该固件压缩表格式能表示的最大值（`base*64 + L*4`，差 3 LSB ≈ 0.018%）。
- 输入码 0–768：与原厂线性表完全一致（`输出 = 16 × 输入`），中低亮度零改动。
- 输入码 768–1023：三次 Hermite 肩部，起点斜率 16 与原线性段连续，终点斜率平滑收敛到 0，全程单调。
- 典型值：768→12288、896→14856、960→15940、1008→16352、1020→16380、1023→16380。
- 参考了 BT.2390 EETF 的 knee + Hermite 肩部约定；网络上没有可直接套用到该显示器 14-bit LUT 的公开数值表，因此按标准形状自建并用固件自身函数验证。

## 补丁内容（在 dual-v1.0.1 双补丁之上叠加）

1. **7 张备用 Gamma 表全部替换**为新曲线（Flash `0x431F7 / 0x43344 / 0x43484 / 0x435C4 / 0x43704 / 0x43844 / 0x43984`），覆盖默认描述符 0x2032B8、面板配置 3（0x203E04）、面板配置 4（0x203E1C），所有回退路径都得到同一条曲线。
2. **共享读取函数强制走备用表**。`0x2935B9` 的 `beq r3,r7,0x2935d2` 改为 `beq r3,r7,0x2935bd`（单字节 `0xCA→0x22`）。调用 `0x293576` 时，校验失败、记录缺失、数据有效三种模拟情况都会加载备用表。Gamma V2 的 HDR10 Auto 在色域记录有效时可以调用该函数。V6–V8 的 HDR10 Auto 绕过它，见[独立对照测试](../../research/verify_v6_gamma.py)。
3. **保留**原有双补丁：`0x38190F` 跳过 40 分钟降亮度、`0x380D3F` HDR Auto 使用亮 panel profile 0。
4. 压缩区改动用等长局部 DEFLATE 重编码（流长不变，仅 66 字节变化），两级 MStar CRC32 已重算。

## 兼容性

- 从**原厂初始固件**升级：`build_from_stock()`（先打双补丁再叠加 Gamma）。
- 从**你当前实机固件**升级：`build_from_current()`。
- 两条路径产出**完全相同**的镜像（已断言）。
- 实机 ISP 读取确认：前缀 SHA-256 = `7aafea57…1438`，精确等于 dual-v1.0.1 发布版；EDID、JEDEC（c22017）正常。

## 模拟器测试结果（全部 PASS）

1. 结构/CRC/补丁字节、7 张表、仅 1 字节指令差异。
2. **固件原生解压器**完整解压 2,054,576 字节并交接启动（native AEON inflater）。
3. **防降亮达标**：2701 模拟秒内，原厂 111 次降亮写入 → 双补丁基线 0 次 → 候选 0 次（HDR Photo / TB400 各测）。
4. **模式切换无异常**：panel profile、同模式 VCP 复位、电源偏好、空闲 HDR、温度等待全部通过。HDR Auto=亮(profile 0)，TB400=暗(profile 1)。
5. **强制备用表**：模拟"校准数据校验和有效"的场景，基线保留校准数据（返回 0），候选强制加载新表（返回 1）；校验失败和记录缺失场景同样生效。
6. **新 Gamma LUT**：3 通道 × 3 组面板配置，用固件真实解码器 + 装载函数生成 1024 点 LUT，验证单调、满量程、拐点、顶端斜率、反相路径。
7. **杜比视界分发**。`0x37D236` 与模式 `0xC` 的 `0x37EE5B` 都调用 `0x293655`。普通 HDR10 Auto 不经 `0x37EE40`。Gamma V2 在色域记录有效时可经 `0x295D89` 使用回退表，V6–V8 在相同条件下改用 `0x2952B4` 的静态表。详见[路径对照](../../docs/v8-handoff.md#区分模式和写表路径)。
8. **DV 打开正常**：DV 把饱和度设为全 50、更换 Gamma，**亮度配置逐字节继承不变**；候选与原基线一致，未被 Gamma 补丁干扰。
9. **Flash 故障模型**：4 个改动扇区逐一擦除→CRC 失效→完整回读恢复。

## 刷写前必须注意（尚未刷写）

- 候选相对你当前固件改动 4 个 4K 扇区：`0x10000`(主CRC)、`0x43000`(7张表)、`0xD0000`(压缩流分支)、`0x1D0000`(包CRC)。
- 现有刷写器的 `write_order` 只有 `(0x145000, 0x1D0000, 0x010000)`，**缺少 `0x43000` 和 `0xD0000`**。直接沿用原刷写器会导致新 Gamma 表没写进去。必须按 `flash-plan.json` 扩展 `write_order` 和 `audit_sectors`。
- 建议顺序：先数据扇区 `0x43000 → 0xD0000`，再 CRC 扇区 `0x10000 → 0x1D0000`。
- 这是从"备用表 + 校准读取"路径做的改动，模拟器覆盖充分，但**实机 DV 画面观感、面板个体差异、长期稳定性仍需真机确认**。请先在只读 preflight 下核对，再决定是否刷写；刷写本身不在本次执行范围内。

## 复现

```bash
python curve.py                 # 生成 new_table.bin
python build.py                 # 生成 firmware-gamma-v2.bin
python verify_all.py            # 综合模拟器测试 -> verification-report.json
python flash_plan.py            # 刷写计划 -> flash-plan.json
python verify_flash_plan.py     # 内存模拟 Flash 刷写会话 -> flash-plan-verification.json
python build_exe.py             # 重新打包 dist/Lenovo-27UD10-Gamma-V2.exe
```

## 最终 Windows EXE（已打包）

| 项目 | 值 |
|---|---|
| 路径 | `dist/Lenovo-27UD10-Gamma-V2.exe` |
| 大小 | 9,691,880 字节 |
| SHA-256 | `6c13f92f0d7b769f53e7555d2b2389a1bacdc03bdbf4c96c055b4b8a4d1ff148` |
| 打包方式 | PyInstaller 6.22.3，`--onefile --console --noupx`，Python 3.13.14 x64 |

原仓库发布版用的是 CPython 3.12.10；这里用的是本机 3.13.14，PyInstaller 版本与官方构建说明一致，只是 PE 构建元数据会不同，运行逻辑相同。EXE 内嵌：完整 8 MiB 候选固件、320 字节 `new_table.bin`、Python 与 PyInstaller 的完整许可证原文。

### 命令行

| 命令 | 行为 |
|---|---|
| `--version` | 打印版本 2.0.0 |
| `--self-test` | 纯离线校验内嵌固件：SHA-256、两级 MStar CRC、7 张表、3 处补丁字节、指纹与扇区常量 |
| `--verify-reference <8MiB镜像>` | 从原厂或 dual-v1.0.1 镜像离线构建，必须收敛到同一候选 |
| `--licenses` | 打印内嵌第三方许可证 |
| `--check` | 连接显示器做**只读**审计，不写入 |
| 无参数 | 先只读审计 → 手动输入 `APPLY` 后才擦写 |

日志写入 `%LOCALAPPDATA%\Lenovo27UD10HDRFix\logs\`。

### 刷写扇区（已在 EXE 中扩展）

- 从**原厂**：`0x145000 → 0x43000 → 0xD0000 → 0x10000 → 0x1D0000`（5 个）
- 从**dual-v1.0.1**：`0x43000 → 0xD0000 → 0x10000 → 0x1D0000`（4 个）
- 审计扇区 16 个，与 `flash-plan.json` 一致；数据扇区在前、CRC 扇区在后
- **旧版刷写器只有 3 个扇区，绝对不能用它刷这个固件**，否则 `0x43000` 的新表和 `0xD0000` 的分支补丁不会写入

### EXE 验证结果（全部离线，无硬件写入）

- `exe --self-test`：10/10 PASS
- `exe --verify-reference`：原厂、dual 两条路径都产出 `aef16da8…4617`
- `exe --licenses`：Python / PyInstaller 两份完整许可证正常输出
- `verify_flash_plan.py`：内存模拟 SPI Flash 驱动仓库真实 `run_session`，3 种基线 × `check`/`apply` 共 6 个场景全部 PASS；核对了擦除顺序、1,908,736 字节前缀完整回读、EDID 不变、只读模式零擦除、以及"已经是 gamma-v2"时直接判定 `already_repaired`

### 仍然要你确认的部分

EXE 已可做只读 preflight（`--check`），但**本次没有执行任何真实擦除/写入/刷写**。实机 DV 观感、面板个体差异、长期稳定性仍需你在只读核对后自行决定是否输入 `APPLY`。刷写会擦除 4~5 个扇区，中断或失败可能导致显示器变砖，工具不保存恢复镜像。
