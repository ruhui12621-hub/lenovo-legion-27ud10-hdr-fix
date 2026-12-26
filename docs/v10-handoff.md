# V10 技术交接

V10 在 V9 的基础上，仅将 HDR Auto 白点描述符 `0x25D138`（`0x25D156/0x25D15A`）改为标准 **D65 `(0.3127, 0.3290)`**。可选刷写器提供两项：菜单 `1` 为原版 Dual v1.0.1，菜单 `2` 为 V10。

## V10 固件变化

| 项目 | 实现 |
| --- | --- |
| HDR 定时降亮 | 继承 Dual v1.0.1，在 `0x38190F` 跳过 40 分钟定时降亮调用 |
| HDR Auto 面板亮度档位 | 继承 Dual v1.0.1，从档位 `1` 改用档位 `0`。TB400 保留档位 `1` |
| HDR Auto 色彩路径 | 初始化仍调用 `0x293211` 读取单机色域记录。`0x2956CE` 改调恒返回 1 的 `0x29D4BC`，使读取成功时也走 `0x2953DB`，采用静态色域和 1D LUT，跳过单机 RGB Gain。 |
| HDR10 1D LUT（严格线性） | 三张静态表（Flash `0x4B670–0x4BA2F`，含首尾）各存一份原厂 `0x203177` 的 320 字节副本。`0x2952B4` 仍从 `0x20B5F0 / 0x20B730 / 0x20B870` 取表。HDR10 Auto 仿真中，写表掩码为 1、选用 `0xC23840` 时，`0x3A959C` → `0x29D2B3` 写入的三通道 1,024 点均满足 `16 × x`。 |
| HDR Auto 白点描述符 | 设为标准 **D65 `(0.3127, 0.3290)`**（3×3 色域矩阵白场权重 `R: 1.000, G: 1.000, B: 1.000`，不减红也不减绿） |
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
- `verify_v10.py`：AEON 分别执行 HDR Auto 面板初始化与 LUT 写入，确认白点 D65 `(0.3127, 0.3290)`、单机 RGB Gain 关闭、`0xC23840` 3×1024 点全部严格满足 `16 × x`，启动加载校验通过。
- `verify_flash_select.py`：全部 48 组来源×目标×check/apply 模拟 Flash 刷写、`V9 → V10 → Dual → V10` 连续切换及未知来源拒写全部通过。
- 打包 EXE 自检（`--self-test`）及 `V9 → V10`、`V10 → Dual` 离线校验通过。

## HDR10 Auto replay

[主页路径索引](../README.md#function-chain-and-register)中的 HDR10 Auto 结果来自同一组输入下的连续执行。按[离线构建步骤](reproduce.md#reproduce-the-published-images-offline)运行 `py -3.12 src/v10/gen_flash_select.py` 后，在仓库根目录用 PowerShell 执行以下对照。它复用[检测夹具](../src/v8/verify_gamma_v8.py)，从 `0x297497` 运行到返回，核对 `0x37E825(0, 1)` 和写表结果。最后一次只在模拟器内存中恢复原厂红表。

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
