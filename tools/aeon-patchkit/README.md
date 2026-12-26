# Generic AEON R2 / MStar Patchkit (`tools/aeon-patchkit`)

3 个完全通用、不绑定特定固件地址或显卡驱动的衔接工具，用来把“静态反编译 → 补丁编码 → 等长压缩打包 → 跨平台 ISP 传输”全链路自动化：

## 1. `aeon_asm.py` — AEON R2 迷你指令编码器 + 回环反汇编校验器
支持常见补丁指令（`bt.nop`、`ret` / `bt.jr`、`bt.movi`、`bt.addi`、`bn.bf` / `bn.bnf`、`bn.j` / `bn.jal`、`bg.j` / `bg.jal`），编码后自动调用仓库内置 `aeondis.py` 反向解码并校验长度与目标地址，彻底杜绝手算变长指令位域出错。

```powershell
# 运行内置自检
py -3.12 tools/aeon-patchkit/aeon_asm.py --self-test

# 编码并回环校验指定地址的跳转指令
py -3.12 tools/aeon-patchkit/aeon_asm.py --pc 0x2956CE --asm "bg.jal 0x29D4BC"
```

## 2. `mstar_patch_engine.py` — 通用 MStar 声明式固件补丁引擎
自动扫描 `BE AD DE` 压缩头识别明文区与 DEFLATE 压缩区边界，读取 JSON 声明式补丁清单（支持 `asm`、`raw_hex`、`float32_le`、`copy_from` 及 `expect_hex` 前置保护），自动完成：
- 明文区原位改写；
- 压缩区等比特长度局部 DEFLATE 重写（最小化改动扇区，不整段重压缩）；
- 双 MStar CRC32 重算与全量重解压逐字节一致性校验。

```powershell
# 示例：用声明式 JSON 直接从原厂 8 MiB 镜像构建完整 V10 等价固件并过双交叉验证
py -3.12 tools/aeon-patchkit/mstar_patch_engine.py `
  --input research/reference/original-8m.bin `
  --spec tools/aeon-patchkit/examples/v10_patch_spec.json `
  --out build/v10-declarative.bin

py -3.12 research/verify_dual_audit.py --patched build/v10-declarative.bin --research
```

## 3. `isp_transport.py` — 可插拔 MStar ISP（I²C `0x49`）传输层抽象
将 MStar ISP SPI 协议与具体显卡/系统驱动解耦：
- 提供抽象基类 `IspTransport`（只需实现 `open()`、`close()`、`xfer(tx, rx_len)`）；
- 内置通用 `MstarIspClient` 与只读双次回读校验门禁 `verify_readonly_transport()`；
- 内置开箱即用的 `LinuxI2cIspTransport`（Linux `/dev/i2c-N` `I2C_RDWR` 驱动），方便移植到 Linux、NVIDIA NVAPI 或 Intel IGCL。
