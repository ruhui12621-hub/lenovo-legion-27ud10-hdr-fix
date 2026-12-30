# AEON 补丁与驱动移植参考

[AI 任务入口](../AGENTS.md) · [零 JDK 反编译器](../tools/aeon-decompiler/README.md) · [补丁引擎与驱动接口](../tools/aeon-patchkit/README.md)

## 先判断是否需要修改固件

分析固件行为时，先按[研究流程](firmware-analysis.md)查阅已有结论、失败对照和历史修订，再针对本次镜像实际运行反编译器，核对指令并模拟验证。仅分析时不生成补丁。研究隐藏菜单、工厂模式或 DDC/CI 阻止定时降亮时，先读[已测试方案](research-record.md#previously-tested-dimming-controls)、[HDRReset 复现记录](research-record.md#hdrreset-vcp-and-alternative-leads)和[逐条命令的 HDR 拦截机制与计时器清零结果](research-record.md#hdr-gating-by-vcp-command)。

用 `python research/verify_vcp_gates.py` 复核时，区分入口拒绝、写设置后跳过重载、重载中跳过颜色操作和未能重新启用 HDR。`0x36A03A` 返回 1 只说明当前调用所检查的操作被拒绝。要判断是否清零，还要追到 `0x37D2DE` 并核对 `0x48418E` 的前后值。

## 按改动选择工具

| 任务 | 需要验证的内容 |
| --- | --- |
| 同型号不同固件 | 确认加载地址、压缩边界与 CRC 字段。反编译定位功能，先看原始字节，再为该版本编写补丁清单。 |
| 同固件不同显卡或系统 | 沿用固件和差异扇区计划。适配 I²C 收发，核对目标设备、返回长度和读取一致性。 |
| 修改行为 | 对照前后伪 C 和解压后的实际字节。用对应版本的入口、RAM 布局和外设模型验证目标行为。 |
| 复现已发布的 V10 | 使用[发布复现步骤](reproduce.md)核对完整镜像哈希。其他构建不要求匹配 V10。 |

## 从陌生固件定位目标

压缩标记 `BE AD DE` 后的两个小端字段是主镜像长度和明文长度。主镜像起点、加载基址、CRC 存储位置需要另行确认。引擎支持该布局的原始 DEFLATE 和 6 字节尾部。其他格式需要调整解析器。

先导出不带符号预设的伪 C，再用下表的特征搜索。表中地址来自本仓库原厂样本。静态导出可能漏掉间接调用，函数名也可能来自人工标注。AEON R2 指令大端、数据小端。可检查面板写函数中是否仍有 I²C 发送和字节操作，排查字节序配置问题。

| 目标补丁项 | 跨版本稳定搜索锚点（字符串 / 常量 / 寄存器） | 27UD-10 参考地址 |
| --- | --- | --- |
| **压缩流布局** | Flash 中搜索 `BE AD DE` 魔数，其后 8 字节为 `(main_len, prefix_len)` | Flash `0x0411C7` |
| **40 分钟降亮函数** | 伪 C 中搜索 `0x960`（2400 秒）或字符串 `"[msAPI_SetRealBrightness]"` / `"OLEDAdjustBrightness"` / `"BrightnessReg"` | `0x3851FE`（调用点 `0x38190F`） |
| **面板亮度档位选择** | 搜索调用面板写寄存器 `0x001E` 且含模式 `0 / 1 / 2 / 4 / 5` 判断的函数 | `0x380CF6` |
| **HDR 色彩初始化分支** | 搜索同时调用工厂色域读取、静态色域拷贝、1D LUT 加载的超大函数（约 350+ 行） | `0x29532C` |
| **静态 1D LUT 拷贝** | 搜索 `0x140`（320 字节）循环拷贝 3 段连续缓冲并写入 `0xC23840` 链路的函数 | `0x2952B4`（表 `0x20B5F0`） |
| **严格线性参考表** | 搜索 320 字节重复步进模式 `00 00 10 10 10 00 10 10 10 10 00 10 ... 10 0c` | `0x203177` |
| **白点描述符** | 搜索 IEEE-754 单精度浮点 D65 附近值（`0.30~0.33`）成对出现且步长为 `0x26` 的色域表 | `0x25D138`（`Wx/Wy` 在 `+0x1E/+0x22`） |

## 从哪里开始仿真

复现自动切换时，从输入检测开始，记录分发调用的模式参数、实际取表地址和最后的写入值。单独测试加载函数只能说明选中它之后的行为。

例如 [V8 仿真](../src/v8/verify_gamma_v8.py) 从 `0x297497` 输入 HDR10 元数据，记录到 `0x37E825(win, 1)`。同一固件里的 `0x37EE40` 已处于模式 `0xC` 分支。这两条路径都能写 `0xC23840`，却使用不同的表。移植到其他固件时，应从调用方和参数重新确认分支。详见[单通道对照结果](v8-handoff.md#区分模式和写表路径)。

## 示例与验证范围

- [声明式 V10 示例](../tools/aeon-patchkit/examples/v10_patch_spec.json) 生成的运行时与 V10 相同。局部 DEFLATE 编码可以不同。在原厂样本上，两份 Flash 有 3 个压缩字节和 8 个 CRC 字节不同。请使用 `python research/verify_dual_audit.py --research --patched work/candidate.bin` 验证这个示例。该脚本依赖 27UD-10 的布局、代码地址和 V10 行为。
- [运行时模型](../research/runtime_fixtures.py) 和 [AEON 解释器](../research/vendor/aeon/) 适合验证定时器、面板指令、寄存器和 LUT。新版本要更新入口、RAM 地址和硬件桩。单独测试颜色路径时无需模拟 45 分钟计时器。
- [启动模型](../research/verify_boot.py) 可以执行原生解压。仅到达跳转地址不能证明全部输出正确，需对比完整解压内容。
- [原厂样本提取器](../research/extract_regions.py) 固定了样本 SHA-256。其他版本使用 Patchkit 的 `--runtime-out`。

## 传输层

[进入 ISP 与逐帧对照](isp.md#entry-and-read-transactions) · [显卡和接口支持范围](reproduce.md#firmware-and-gpu-compatibility) · [适配新驱动](isp.md#porting-a-driver) · [异常退出与日志](isp.md#exit-and-journal)

先区分 EDID 识别、DDC/CI 控制和 ISP 读 Flash。当前工具在同一路由验证 EDID 后自动发送 `MSTAR`，再通过芯片响应核实通信。历史记录中的 D6 待机实验不属于当前操作流程。命令结束符 `12` 与会话退出命令 `24` 用途不同。刷写可能未完成时，程序会保留现场并抑制复位。

更换显卡或系统时先核对[传输模拟测试](../src/README.md#testing-a-driver-change)。更换固件布局时另行验证扇区计划和校验范围。板级恢复仍未实机验证。
