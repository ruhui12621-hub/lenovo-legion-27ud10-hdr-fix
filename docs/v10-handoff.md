# V10 技术交接

本文记录 V10 固件和当时的 Windows 发布包。当前 [V11 选择器](../README.md#firmware-options)沿用两份原始固件。核对可执行文件时请使用[对应版本的哈希](../README.md#integrity-and-verification)。

V10 在 V9 的基础上，将 HDR Auto 和 TB400 共用的面板白点描述符 `0x25D138`（`0x25D156/0x25D15A`）改为标准 **D65 `(0.3127, 0.3290)`**。可选刷写器提供两项：菜单 `1` 为原版 Dual v1.0.1，菜单 `2` 为 V10。

## V10 固件变化

| 项目 | 实现 |
| --- | --- |
| HDR 定时降亮 | 继承 Dual v1.0.1，在 `0x38190F` 跳过 40 分钟定时降亮调用 |
| HDR Auto 面板亮度档位 | 继承 Dual v1.0.1，从档位 `1` 改用档位 `0`。TB400 保留档位 `1` |
| HDR Auto 色彩路径 | 初始化仍调用 `0x293211` 读取单机色域记录。`0x2956CE` 改调恒返回 1 的 `0x29D4BC`，使读取成功时也走 `0x2953DB`，采用静态色域和 1D LUT，跳过单机 RGB Gain 的 RAM 加载（`0x48DF08 = 0`；普通 HDR10 下 `0x5787B9 == 0` 本身已门控 `0x3A8B04 → 0x3AD384`，单机 RGB Gain 不会下发硬件）。 |
| HDR10 1D LUT（严格线性） | 三张静态表（Flash `0x4B670–0x4BA2F`，含首尾）各存一份原厂 `0x203177` 的 320 字节副本。`0x2952B4` 仍从 `0x20B5F0 / 0x20B730 / 0x20B870` 取表。HDR10 Auto 仿真中，写表掩码为 1、选用 `0xC23840` 时，`0x3A959C` → `0x29D2B3` 写入的三通道 1,024 点均满足 `16 × x`。 |
| HDR Auto 和 TB400 面板白点描述符 | 设为 **D65 `(0.3127, 0.3290)`**。参见[面板参数与映射目标的区别](#hdr10-mode-evidence)。 |
| 杜比视界与回退路径 | 保持原厂字节：`0x2935B9` 校验分支、`0x203E04` / `0x203E1C` 回退指针以及扇区 `0x43000`、`0xD0000` 均为原厂 |

## 兼容范围与扇区数

支持从原厂、仅降亮版、Dual v1.0.1、Gamma V2、V3–V9 及 V10 直接刷写到 Dual v1.0.1 或 V10：

- **V9 → V10**：仅写 **3 个扇区**（`0x10000`、`0x9D000`、`0x1D0000`）
- **V8 → V10**：写 5 个扇区
- **Dual v1.0.1 ↔ V10**：双向各写 5 个扇区
- **原厂 → V10**：写 6 个扇区

## 交付与验证

| 内容 | SHA-256 |
| --- | --- |
| Dual v1.0.1 固件 | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` |
| V10 固件 | `3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92` |
| V10 Windows EXE (`Lenovo-27UD10-HDR-Select-V10.exe`) | `3812eb79edaf02f1d23838e121de53c77607bcc15ce950701c5924cb73aaa18d` |

已完成验证：
- `verify_v10.py`：AEON 分别执行 HDR Auto 面板初始化与 LUT 写入，确认白点 D65 `(0.3127, 0.3290)`、单机 RGB Gain RAM 标志关闭（`0x48DF08 = 0`）、`0xC23840` 3×1024 点全部严格满足 `16 × x`，启动加载校验通过。
- `verify_flash_select.py`：全部 48 组来源×目标×check/apply 模拟 Flash 刷写、`V9 → V10 → Dual → V10` 连续切换及未知来源拒写全部通过。
- 打包 EXE 自检（`--self-test`）及 `V9 → V10`、`V10 → Dual` 离线校验通过。

## HDR10 Auto replay

[运行时路径索引](technical.md#function-chain-and-register)中的 HDR10 Auto 结果来自同一组输入下的连续执行。按[离线构建步骤](reproduce.md#reproduce-the-published-images-offline)运行 `py -3.12 src/v10/gen_flash_select.py` 后，在仓库根目录用 PowerShell 执行以下对照。它复用[检测夹具](../src/v8/verify_gamma_v8.py)，从 `0x297497` 运行到返回，核对 `0x37E825(0, 1)` 和写表结果。最后一次只在模拟器内存中恢复原厂红表。

```powershell
@'
from pathlib import Path
import sys
sys.path.insert(0, "src/v8")
from verify_gamma_v8 import gamma, hdr10_auto

images = {v: Path(f"src/v10/firmware-v{v}.bin").read_bytes() for v in (8, 9, 10)}
lut = {v: hdr10_auto(image) for v, image in images.items()}
linear = [16 * x for x in range(1024)]
for v, rgb in lut.items():
    errors = [sum(a != b for a, b in zip(rgb[c], linear)) for c in range(3)]
    print(f"V{v} RGB mismatches: {errors}")
    assert errors == ([1023, 1023, 1016] if v == 8 else [0, 0, 0])
assert lut[9] == lut[10] == {c: linear for c in range(3)}
start = 0x20B5F0 - 0x200000
red = gamma.runtime(gamma.STOCK)[start:start + 320]
assert hdr10_auto(images[10], red) == {0: lut[8][0], 1: linear, 2: linear}
print("PASS red-only control")
'@ | py -3.12 -
```

**适用范围。** 测试使用合成 HDR10 元数据、有效色域记录、cfg3、窗口 0 和写入掩码 1。`0x203177` 是构建时的复制来源。运行时读的是三个静态槽。`0x37EE40` 属于模式 `0xC`，从那里开始的测试不能验证普通 HDR10 Auto 的选表。

`0x29CE18` 在 `0x486190` 为 1 或 3 时对写入值取反。V10 复位清零循环从 `0x20019B` 开始，在 `0x2001B9` 退出，覆盖这个字。人为设为 1 或 3 时测得 `16383 − 16 × x`，尚无证据表明普通 HDR10 Auto 会自行进入该状态。写入掩码为 0 时没有新的 14 位表项写入。仿真能验证固件提交的数值，面板实际 EOTF 仍需仪器测量。

## HDR10 mode evidence

这组结果限于上面的 HDR10 检测调用，从 `0x297497` 执行到返回。画面模式取 0 至 4，分别为自动、照片、电影、游戏和 TB400。窗口 0，写入掩码 1，反相关闭。仿真使用合成元数据和单机记录。按键切换、保存设置的恢复、后续回调和光学输出不在测试范围内。

### MaxLum 与 Hard Clip

**原厂和 V10 的五种 HDR 预设共用两份静态描述符，静态 MaxLum 均为 420 nit。** 固件按画面模式一次选择一份。原厂自动和 TB400 还可能从有效的单机校准记录取值，因此不能从这两个字段推断每台显示器的实际亮度。

| 画面预设 | 描述符起址（运行时） | MaxLum（运行时） | MaxLum（Flash 偏移） |
| --- | --- | --- | --- |
| 自动、TB400 | `0x25D138` | `0x25D13C` | `0x09D1BC` |
| 照片、电影、游戏 | `0x25D15E` | `0x25D162` | `0x09D1E2` |

静态路径由 `0x37BE5E` 选择描述符。起址加 4 的两个字节是 `A4 01`，按小端读取为 420。两个字段都在 `0x09D000` 扇区。V10 的 D65 改动涉及同一扇区内的白点坐标，保留了这两个 MaxLum 字段。

**单机校准会改变取值来源。** V10 在 `0x2956CE` 强制选择静态路径，改变了原厂自动和 TB400 读取有效校准记录后的取值方式。对照实验将这两种模式的静态字段设为 1000，模拟校准记录给出 600。原厂两种模式都采用 600，V10 都采用 1000。

选定的最大亮度有两个用途。在本次有元数据的 HDR10 路径中，`0x3AA72C` 将处理后的内容峰值与 `0x26D280` 的参考值比较。不高于参考值时选硬裁切曲线，高于参考值时选高光压缩曲线。两条曲线都从 `0x578706` 取得输出目标。**同一参数控制曲线选择和终点，未发现两道独立的 420 nit 限制。** 缓冲区偏移 `0x334` 也存放最后一个控制点的输出值。两次写入 420 不能证明发生了两次裁切。

- 在 V10 自动模式下固定母版峰值为 4000、目标为 420。MaxCLL 为 400 时，`0x3A7ED8` 生成的曲线从 420 开始变平。MaxCLL 为 1000 时，`0x3A812F` 压缩高光，输入 655 和 1000 分别映到 343 和 377，仍有层次。
- 保持母版峰值不变，只在模拟内存中把自动和 TB400 共用的字段改为 1000。MaxCLL 为 1000 时，平台从 1000 开始。MaxCLL 为 1001 时，转入高光压缩。裁切函数的指令没有改动。

以上数值来自固件曲线控制点。MaxCLL 是内容元数据中声明的最高亮度，曲线选择与逐像素映射要分开看。保留 HDR10 标识且母版峰值和 MaxCLL 同时为零时，原来记录为 `other` 的分支实际由 `0x3AAA99` 调用 `0x3A9ED1` 生成 [Knee Ratio 曲线](mst9u6-comparison.md#knee-ratio-with-two-zero-fields)。V10 Auto 默认目标 420，拐点为 (315, 315)。与微星 X24 分别对齐到 420、1010 的两组[离线对照](../research/msi_boost/knee.csv)均有 12 对控制点完全一致，1010 只在模拟内存中测试。面板亮度档位、1D LUT 和实际峰值还要分别核实。仅凭这些结果不能认定已实现 Peak 1000 或 Boost。参见[参数传递与分离实验](hdr-auto-fix.md#hdr10-maxlum-and-hard-clip)和 [65 组离线复核](../research/verify_hdr10_maxlum.py)。

### 两个白点参数

- `0x29532C` 先请求单机记录。原厂在 `0x2956CE` 调用 `0x389D58` 判断模式。V10 在该处调用恒返回 1 的 `0x29D4BC`，进入 `0x2953DB`。记录读取失败也进入这里。原厂自动模式的 `(0.3150, 0.3350)` 是静态回退值。使用有效的合成记录时，原厂自动和 TB400 读到的是样本给出的 `(0.3250, 0.3450)`。
- `0x37BE5E` 检查 `settings[0x9D]`。`(uint8_t)(mode - 1) < 3` 时，`0x37BE8A` 从 `0x25D15E` 复制 38 字节。其余模式在 `0x37BEA5` 从 `0x25D138` 复制。V10 两份描述符的白点分别为 `(0.3265, 0.3310)` 和 D65。
- 从 `0x3AB62C` 反编译可见，固件分别打印 `Panel Native Gamut` 和 `Gamut mapping Target`。在 `0x3ABDA1` 和 `0x3ABDB2`，两份 33 字节描述符分别来自 `0x26D290` 和 `0x48DFA1`。`0x3ABDBC` 调用 `0x3A8C11` 时，`r4` 指向面板参数，`r5` 指向映射目标。各自的 xy 是偏移 `+0x19`、`+0x1D` 的小端浮点数。
- 五种模式在本次测试中的映射目标均为 D65。游戏的面板参数为 `(0.3265, 0.3310)`。对照实验在进入 `0x3AB62C` 时人为把仿真 RAM 的 `0x578797` 和 `0x578798` 置 1，`0x3ABB60` 转到 `0x3AC2DA`，游戏的映射目标才随之变为面板参数。该对照仅验证分支作用，未证明实际菜单或普通 HDR10 会触发它。

### 3×3 矩阵、静态 1D LUT 与 RGB Gain 门控

- **为什么 V4 仅修改静态白点无效果、V5 改 `0x2956CE` 才去黄**：实机存在有效单机色域记录时，原厂与 V4 在 `0x2956D6` 绕过 `0x37BE5E`/`0x25D138`，直接把单机 EEPROM 中的全部 8 项色度坐标（含三基色 `Rx..By` 与白点 `Wx, Wy`）写入 `0x26D290`。V5 改走 `0x2953DB` 后，V4 写入的 `(0.3265, 0.3310)` 才真正进入 `0x3A8C11` 计算 3×3 矩阵（`M_panel_XYZ2RGB × inv(M_target_XYZ2RGB)`，目标为 D65）。Q10 矩阵白场行和分别为：游戏静态 `(0.3265, 0.3310)`（V5/V6 Auto 同此）`R=0.8584, G=0.9766, B=0.9980`（`R/B = 0.8601`，减红 14.0%）；静态回退 `(0.3150, 0.3350)`（V9）`0.9629 / 0.9502 / 0.9980`；D65 `(0.3127, 0.3290)`（V10）`0.9990 / 1.0000 / 0.9980`（不减红）。
- **非白点差异（面板 1D LUT `0xC23840`）**：V5–V8 改走 `0x2953DB → 0x2952B4` 后，把校准路径的 1D LUT（原厂为单机 EEPROM 表，V4 为三通道相等的 `new_table.bin`）替换为三张原厂静态表 `0x20B5F0 / 0x20B730 / 0x20B870`。这三张表并非 `R=G=B`，在 `x=512` 解码为 `7436 / 7524 / 7756`（`R/B = 0.9587`，减红 4.1%；`G/B = 0.9701`，减绿 3.0%），在 `x=1023` 为 `15727 / 15963 / 16304`（`R/B = 0.9646`，`G/B = 0.9791`）。HDR 自动不执行 `0x37EB89` 二次覆写，因此 V5–V8 在 3×3 矩阵之外额外保留了这组去黄 1D LUT；原厂 HDR 游戏则在第二轮用 `R=G=B` 的 `0x26A410/AC10/B410` 将其覆写。V9/V10 将三张静态表改为线性 `16 × x`。
- **单机 RGB Gain 并非普通 HDR10 偏黄成因**：校准路径 `0x295D9D → 0x2931E4`、`0x295DA3 → 0x3A8851` 仅写入 RAM（`0x48DF08 = 1`、`0x48DF09..0B`）。全固件仅在 `0x3AB62C` 内有两处调用 `0x3A8B04`（`0x3AC222` HDR10、`0x3AC240` DV `0xC`），均受 `0x5787B9 != 0` 门控（`0x3AB8D2/0x3AB8D6`）。`0x37D24A` 在 `0x37D3FE`（`b.sb 0x1bb(r1), r0`）显式将 `0x5787B9` 清零，且无任何 `0x3A7E7C` 调用者将其置 1，因此在普通 HDR10 下 `0x3A8B04 → 0x3AD384 → 0x29D69A` 不会执行。详见[英文根因记录](hdr-auto-fix.md#root-cause-of-the-hdr-auto-yellow-cast)与[色彩路径复核脚本](../research/verify_hdr10_color_path.py)。

### 两轮 LUT 写入

| 检查点 | 反编译与执行结果 |
| --- | --- |
| 初始化 | `0x3A959C → 0x29D2B3 → 0x29CE18 → 0x347B47`。V10 五种模式的第一轮各写 3,072 个 `16 × x`。 |
| 预设判断 | `0x37EA60` 仍调用原厂 `0x389D58`。仅模式 1–3 在 `0x37EB89` 调用 `0x38EDD1`。这处调用与 `0x2956CE` 相互独立。 |
| 重新装表 | `0x38EE18` 使用 `0x26C154 + 12 × mode` 的三指针组，进入 `0x38706C → 0x341819 → 0x29D276`。`0x29D288` 调用 `0x29D246` 清空原区域，随后 `0x29D295` 调用 `0x29D037`。 |
| 第二轮 | 非反相路径在 `0x29D0CF` 调用 `0x347B81`。两轮目标都是 `0xC23840 + 0x800 × channel + 2 × x`，掩码都是 `0x3FFF`。只统计 `0x347B47` 会漏掉第二轮。 |
| 检测返回 | 照片、电影和游戏分别与原厂固定表逐点相同。自动和 TB400 在这次调用内没有第二轮写入。TB400 的保存槽 2 位于另一组指针表 `0x26C118 + 12 × 2`，不能用槽内数据替代本次返回值。 |

### 离线复核

在仓库根目录运行 [五模式对照](../research/verify_hdr10_presets.py)。脚本在内存中构建并核对 V10，比较每轮地址、写入顺序、每个表项和返回时的模拟内存（高位映射 `0x80C23840`），另测记录读取失败和强制白点分支。无需连接显示器。

```powershell
py -3.12 research/verify_hdr10_presets.py
py -3.12 research/verify_hdr10_color_path.py
```

如需核对伪 C，按[反编译器说明](../tools/aeon-decompiler/README.md)配置运行包，并按[离线构建步骤](reproduce.md#reproduce-the-published-images-offline)生成 V10。下面用数值地址导出，避免预设名称影响判断。对原厂镜像重复时将输入换为 `research/reference/original-8m.bin`，另选输出路径。

```powershell
$dir = Join-Path $env:TEMP ("hdr10-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $dir | Out-Null
py -3.12 tools/aeon-patchkit/mstar_patch_engine.py -i src/v10/firmware-v10.bin --runtime-out "$dir/v10.bin"
$only = "0x29532C,0x37BE5E,0x3AB62C,0x3A8C11,0x37E825,0x389D58,0x38EDD1,0x38706C,0x341819,0x29D276,0x29D037,0x347B81,0x3A959C,0x29D2B3,0x29CE18,0x347B47,0x29D246,0x29D4BC"
py -3.12 tools/aeon-decompiler/aeon_export.py -i "$dir/v10.bin" -o "$dir/out" --only $only --no-deep-scan --strict
```

旧符号 `0x3ABB40` 落在 `0x3ABB3E` 的调用指令中间，不能用它作为色域映射入口。以 `all_functions.c` 定位分支，用 `xrefs.json` 的 `call_sites` 和指令复核。尤其注意 `0x29D037`，伪 C 可能省略非反相路径的实参。反汇编中 `0x29D0DE–0x29D0EE` 从表中读取小端值到 `r4`，`0x29D0CB` 设置 `r5 = 0x3FFF`，`0x29D0CF` 发起调用。
