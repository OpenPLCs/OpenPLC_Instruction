# M4 · 产线工装

**外面的人能让这块板做什么**：硬件工程师烧一个固件、双击一个 exe，
就能**逐路测板上每个端口** —— 数字输入输出、继电器、模拟量、温度、RS232、RS485 ——
不用写一行代码，也不用记任何协议。

**这个模块管到哪为止**：从烧进工装固件，到面板上每个端口给出一个结论。
**逐板出厂要检查哪几项**不在这里，那是工程约束层的出厂检查单（`CHK-C1`–`CHK-C7`）。

---

## 1 · 一次工装会话是什么形状

```mermaid
flowchart LR
    A[ST-Link 烧工装镜像<br/>PORTTOOL_ENABLE=1] --> B[双击 exe<br/>打开面板]
    B --> C[pt.caps<br/>问固件有哪些端口]
    C --> D[按 caps 渲染卡片<br/>固件没报的端口不显示]
    D --> E[勾端口、设参数<br/>点开始测试]
    E --> F{参数合法?}
    F -->|否| G[ERR 原样显示<br/>绝不静默沿用旧值]
    F -->|是| H[周期推送采样帧<br/>每帧自带完整位域]
    H --> I[面板给出每个端口的结论]
    I --> J[pt.stop all<br/>继电器全部释放]

    style G fill:#ffcccc
    style J fill:#ccffcc
```

> **完整的协议时序图（十二条命令、四类应答行、热改参数）在 `docs/modules/M4/PORTTOOL-FLOW.md`「A.7 一次完整会话的时序」**，这里不抄。

**两条铁律**（参数写错就拒绝、`!` 帧带完整位域）见 [PORTTOOL-FLOW.md「A.6 两条铁律」](M4/PORTTOOL-FLOW.md#a6-两条铁律)。

## 2 · 功能表

| # | 阶段 | 要做到什么 | 谁证明 | 状态 |
|---|---|---|---|---|
| **R4-01** | — | 硬件工程师能烧一个固件、双击一个 exe，就逐路测板上每个端口 | `T4-01` `T4-02` `T4-04` `T4-05` `T4-06` `T4-07` `T4-08` `T4-09` `T4-10` `T4-11` `T4-12` | 🟡 还差 DO 高侧 PWM 上限（等示波器）、干净电脑插 USB-RS232 |
| **R4-02** | — | 工装（`PortTool`）在 Windows、Linux、macOS 上都能运行，三个平台的可执行文件一条命令一次生成（用户 2026-09-30 定） | `T4-03`（Linux）；macOS 还没有用例 | ❌ |
| **R4-03** | — | 串口列表每个口显示它是什么芯片 / 设备；对端串口由用户选、记在本机，方案文件不写口名（[DECISIONS.md](../tables/DECISIONS.md) 第 73 条） | `T4-03`（单元测试 `$PORTTOOL/src/serialx/sysfs_test.go`、`$PORTTOOL/TestCase/host/porttool_plan/plan_test.go` 的 `TestSerialPeer*`) | ✅ |
| **R4-04** | — | 每个端口判过不过的数只写在端口指标表一处，方案、卡片参数的默认值、测试程序都引用它，表和说明 [PORT-SPECS.md](../tables/PORT-SPECS.md) 对得上（[DECISIONS.md](../tables/DECISIONS.md) 第 255 条） | `P21`（单元测试 `$PORTTOOL/src/ptspec/ptspec_test.go`） | ✅ |

**共 4 条。**

`R4-01` 是这张表里唯一一条**还在做**的需求。已完成：
14 个会话（`din` `dout` `relay` `ain` `aout` `temp` `rs232` `rs485` `can` `knx` `eth` `usb` `sd` `sdram`）、
24 个一次性目标（`pt.run`）、`pt.echo` 回环、逐路参数、浏览器面板、回环应答、多 COM 对端绑定；
CAN / KNX / SD 的硬件层已改成调一次就返回的函数（[决策 87](../tables/DECISIONS.md)）。

## 3 · 测试怎么跑

**编号按「先协议后界面」排** —— 协议契约不成立的话，面板测什么都没意义。

| # | 对应需求 | 测什么 | 判据 | 跑法 | 条件 | 状态 |
|---|---|---|---|---|---|---|
| `T4-01` | `R4-01` | 端口工装的**协议契约** | C harness 拿真实固件源码跑，产出能力表并逐项比对 ¹ | `$PORTTOOL` 里 `TestCase/test.sh t4-01`（`go test -race ./TestCase/host/porttool_caps/ -args -build`，要 gcc/clang） | 主机侧 | ✅ |
| `T4-02` | `R4-01` | 面板在**真浏览器**里点一遍 | 按段 ①–⑫，见 ² | `go run ./TestCase/host/porttool_panel --port sim`（模拟板）或 `--port COMx`（真板子），要 Chrome | 主机侧 ³ / 真板子 | ✅ |
| `T4-03` | `R4-02` `R4-03` | **Linux 版**面板在真浏览器里点一遍，接真板子 | 同 `T4-02`，加一条：带 VID 的串口行都写着它是什么（Linux 上是厂商 / 产品名和驱动名）⁴ | 串口先用 `usbipd` 挂进 WSL，再 `go run ./TestCase/host/porttool_panel --wsl Debian --port /dev/ttyUSBx` | 真板子 + WSL | ✅ |
| `T4-04` | `R4-01` | **方案执行器与面板接口** | 六个通用字段的语义（`execute_condition` 的门、重试、前后延时、超时）、四种步骤类型、报告每次尝试都留、面板拒跑不合固件的方案（决策 77）；工装完整测试的记录、续跑、停下和安规卡片，校准值经 `pt.calw` 烧录（决策 142） | `$PORTTOOL` 里 `go test ./TestCase/host/porttool_plan/`，本仓 selfcheck 的 GO-TEST 一步包含它 | 主机侧（假板子），测不到真板子上的时序和 flash 的真实擦写 | ✅ |
| `T4-05` | `R4-01` | 第 6 步的 **demo 和工装固件讲同一套协议**（决策 93） | 同一份 Go 测试对工装固件的模拟板和 demo 的主机版各跑一遍，用 `src/ptproto` 解析：`pt.id`、`pt.caps` 表头与 demo 标记、demo 每个端口的形状和固件一致、拒绝原文一致、回环计数、帧字段和 `pt.run` 应答字段（差别只许是 [PORTTOOL-FLOW.md](M4/PORTTOOL-FLOW.md)「A.9」列的那些）、`pt.cal` 长度、RS232 切波特率的应答和切过去后的帧、ETH 满速率回送原样送回；另把测试项目录里用户级的每一项（目标和默认判据方案的判据步骤）在两边各跑一遍，判据要的字段缺了就不过（[决策 127](../tables/DECISIONS.md)；RS485 的 `overrun` 带 `if_present`，demo 不报时不判） | `$PORTTOOL` 里 `TestCase/test.sh t4-05`（`go test ./TestCase/host/porttool_demo/ -args -build`，要 gcc / g++） | 主机侧：demo 的协议核心原样编译，板卡包 API 换成桩，所以测不到板卡包 API 本身（那部分只由 `P5` 编译）、USB 的满速率回送，以及真的 PHY、SD 卡、SDRAM、校准值区、串口切波特率 | ✅ ⁵ |
| `T4-06` | `R4-01` | 工装 AO 设 0 关 DAC 缓冲（决策 152） | 真的 `port_dac.c` 对假 DAC 依次写 非 0 → 0 → 非 0 → 0：0 时缓冲关、非 0 时开；切换时先关通道再改缓冲；非 0 到非 0 不断通道 | `$BOOT/tests`：`ctest --preset local -R T4-06` | 主机侧；测不到真芯片的输出电平，那由上板看 | ✅ |
| `T4-07` | `R4-01` | **真板稳定性**：工装固件放着不死，死了自己取证（[决策 192](../tables/DECISIONS.md)） | 先查 SWD：8 MHz 读 10 次全对，不对就提示重插 ST-Link 排线并判不过；再按间隔发 `pt.id` 到时长，每次都回、控制口上没有故障报告才算过；不回或出现故障报告时经 SWD 读 ICSR、CFSR、HFSR、MMFAR、BFAR，用同版本的 elf 把报告里的 PC、LR 对成函数和行号，一起打出来，判不过 | `$PORTTOOL` 里 `go run ./TestCase/board/soak --port COMx`，见 [HOW-TO-RUN-PORTTOOL-TESTS.md](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「T4-07」 | 真板子 | ✅ |
| `T4-08` | `R4-01` | **真板走大屏**：从没有工装固件到写好老化任务（C.3.10，[决策 192](../tables/DECISIONS.md)） | 自带模板（只开不用接线的端口），在 `Output/build/t4-08/` 起一个独立的 PortTool。板子先摆成空片（擦扇区 0）或旧固件（`--old`），方块要报「需要烧写」且版本对；按「烧写」后要认出当前版本、自动跑完 ①、② 停在「拔线拿去高温柜」；`records/` 里 ①、② 各一份通过的报告，`line.json` 记的是文件名、单板页能按它取到；板上 `pt.age read` 的时长、项数和 ② 写的一致、没有失败；最后清掉老化任务 | `$PORTTOOL` 里 `go run ./TestCase/board/line --port COMx [--old 旧镜像.hex]`，见 [HOW-TO-RUN-PORTTOOL-TESTS.md](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「T4-08」 | 真板子（会擦掉板上 flash）；测不到 ③–⑤、要线的端口和真的进高温柜 | ✅ |
| `T4-09` | `R4-01` | **真板老化**：板子自己老化，断电接着算，插回走 ③（C.3.9、C.3.10，[决策 192](../tables/DECISIONS.md)） | 同 T4-08 的独立 PortTool 跑到 ②；先用「摘除板子」走「重新老化」「接着跑」；人拔 RS232、断电上电后经 ST-Link 读老化变量和 LED3：在跑、亮 1 s 灭 1 s；跑过 10 分钟再断电，已跑时间不少于 10 分钟；跑着插回 RS232，方块到「老化没跑满」再按「接着跑」；跑满 1 小时 0 次失败、LED3 常亮；插回后 ③ 合格；最后重跑 ① ② 再按「取消老化」，板上没有任务 | `$PORTTOOL` 里 `go run ./TestCase/board/aging --port COMx`，见 [HOW-TO-RUN-PORTTOOL-TESTS.md](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「T4-09」 | 真板子，约 1.5 小时、人动手 5 次；LED3 只读到脚的输出电平，灯亮不亮仍由人看；`--only fail` 只验闪码 1；测不到写进度时断电 || ✅ |
| `T4-10` | `R4-01` | **真的工装镜像在 Renode 里，PortTool 跑出货方案** | 烧进板子的那份 `Output/fixture/OpenPLC_BootLoader.bin` 装进 Renode，起被测板和标准机两块（标准机 DO→被测板 DI、被测板 DO 经继电器→标准机 DI、CAN↔CAN），命令口经 TCP；`porttool run --port tcp:… --ref tcp:…` 跑 `station6-poweron.json` 里 Renode 跑得了的 39 步（身份、复位原因、SDRAM 三步、SD 四步、网口链路、RTC、指示灯、DO 两步、继电器、温度、AI、AO、RS232 回环、RS485 引脚、标准机逐路给 DI 的八对、标准机 CAN 回送一对、收尾），判据是方案自己的，全过才过；被测板 DO 经继电器到标准机 DI 的链由 `host/renode/gpio_and_gate.cs`（DO 与继电器的 AND）模出，面板的 `dout.load`、`relay.cycle` 对标准机在两块板上都过，`fixture.py` 还直接驱两块板验一遍这条链；镜像版本和源码不一致不跑 | `$TEST` 里 `python host/renode/fixture.py`（也在 `tools/selfcheck.py` 里），要 Renode、`$PORTTOOL` 已编好的镜像和 PortTool；见 [HOW-TO-RUN-PORTTOOL-TESTS.md](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「Renode 里的工装固件」 | 主机侧，约 3 分钟。读数来自 Renode 的外设模型和脚本设的输入，测不到端子电压、真的继电器触点（抖动和时序）、真卡真线、USB、网口收发、KNX、AO / AI 和标准机对接、任何要电脑转换器的项；Renode 过不等于真板子过 | ✅ |
| `T4-11` | `R4-01` | **真板网口满速，其他会话同时开着也不掉** | 板上工装固件 ≥ 0.19.0，网线接到有 DHCP 的网络；先单独测、再开着另外 12 个不要对端的会话测，每遍下载、上传、回送各一次：三个速率都 ≥ 9 MB/s，回送丢 0、错 0，帧里「最长多久没处理网口」`eth_wait_max_us` ≤ 4000 µs（[决策 254](../tables/DECISIONS.md)） | `$PORTTOOL` 里 `go run ./TestCase/board/ethload --port COMx`；见 [HOW-TO-RUN-PORTTOOL-TESTS.md](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「真板网口满速」 | 真板，约 1.5 分钟。测不到对端端口收发对不对（只看它们占不占主循环）、KNX 整帧发送、直连网线和别的交换机 | ✅ 2026-12-13 |
| `T4-12` | `R4-01` | 工装 **KNX 发送位引擎和收帧层**（`$BOOT/TestCase/KNX/knx_test.c`） | 真的 `knx_test.c` 对 1 µs 一步的 TIM12 PWM / TIM1 捕获模型：一帧报文发出去只有它的逻辑 0 脉冲，个个 35 µs、从位边界起，中断晚到 40 µs 也一样（CCR1 预装载，中断只排下一个位周期）；长度对不上的坏帧在总线静下来处结束，后面的 ACK 和下一帧各自完整出来；正常帧、ACK、背靠背的帧照常；自己发的报文经干净的回环收回来校验通过；`knx.edges` 每个单脉冲只有一对边沿；`knx.hist` 在干净回环上中断晚到 25 µs 也 0 丢、脉宽全 35 µs、延迟全是回环自己的（发送中断优先级高于捕获中断）；别人的脉冲不算进 TX→RX 延迟；`KNX_TX`（PB14）空闲为高、脉冲为低（TIM12 CH1 的 `CC1P` 置位），从开机安全输出经停脚、配定时器到交给定时器，每一步都在空闲电平、不悬空，整次运行里有源段个个 35 µs。另按阻塞发送（`KNX_TX_BLOCKING=1`）编一遍，叫 `T4-12.blocking` | `$BOOT/tests`：`ctest --preset local -R T4-12` | 主机侧；测不到 STKNX 和光耦的真实波形（板子听自己发送时收线上实际是什么样），那由上板 `knx.edges` 和 KNX 高级窗口看 | ✅ |

**共 12 条。**

¹ 判据贴着代码放在 `$PORTTOOL:TestCase/host/porttool_caps/PORTTOOL-CAPS-TEST.md`，**没有搬进文档仓**。

² 判据在 [HOW-TO-RUN-PORTTOOL-TESTS.md](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「T4-02 的判据」，这里不抄。

³ ⚠️ `--port sim` 过不等于真板子过，模拟板测不到什么见 [HOW-TO-RUN-PORTTOOL-TESTS.md「T4-02 的判据」](../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md#t4-02-的判据)。

⁴ 面板跑在 WSL 里，浏览器是 Windows 上的 Chrome。**测不到**：桌面 Linux 上双击打开、`xdg-open` 开浏览器、udev 和串口权限。

⁵ 2026-12-13 到 12-15 是红的，状态一直标着 ✅，没人发现：决策 254 改了工装的网口帧却没改 demo，决策 255 加了执行器自己算的速率判据，T4-05 却向板子要这些字段；它要先编 demo，`go test ./...` 跳过它，也不在 selfcheck 里。12-15 修好（demo 补字段、T4-05 认执行器算的字段），并把 T4-01、T4-05 加进 `$TEST/tools/selfcheck.py`（非 `--quick`）。

## 4 · 为什么这里没有「证据日期」和「最近结果」

状态一列的规矩见 [M1 §5](M1-firmware-upgrade.md)。

## 5 · 这个模块的边界

**测不了什么**：

- **两条没在真环境验过**：USB-RS232 驱动（要干净机器插真适配器）、DO 高侧开关的 PWM 上限（见 [PORTTOOL-FLOW.md B.6「坑 · 高侧开关」](M4/PORTTOOL-FLOW.md#b6-dout--数字输出会话-)）

**和其他模块的关系**：

| 关系 | 去哪看 |
|---|---|
| 工装镜像怎么烧进去、为什么它不受 128K 限制 | [M1 固件升级](M1-firmware-upgrade.md) |
| 这些端口给 app 用的时候是什么样 | [M3 应用运行环境](M3-app-runtime.md) |
| 逐板出厂要检查哪七项 | 工程约束层的出厂检查单 `CHK-C1`–`CHK-C7` |

> 引用别的模块只写指针，不抄内容，规矩见 [M1 §6](M1-firmware-upgrade.md)。

## 7 · 这个模块的细节文档

在 `M4/` 子目录里，这里只是指针。

| 文档 | 讲什么 |
|---|---|
| [PORTTOOL-FLOW.md](M4/PORTTOOL-FLOW.md) | 工装的控制模型与逐端口测试规程，**含完整的协议时序图** |
| [PRODUCTION-FRAMEWORK.md](M4/PRODUCTION-FRAMEWORK.md) | 产线测试框架：方案文件的结构与步骤序列 |
| [PROD-CONFIG-ITEMS.md](M4/PROD-CONFIG-ITEMS.md) | 产测配置项总表 |
