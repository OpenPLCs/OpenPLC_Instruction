# 端口指标表

**每个端口判过不过的数只有一个出处**（[决策 255](DECISIONS.md)）：指标表 `port-specs.json`。PortTool 判的是 exe 同目录下的那份，改了不用重编；编进 exe 的是初始值，源头是 `$PORTTOOL/src/ptspec/port-specs.json`，文件不在时照它写出，`PortTool specs --reset` 恢复。方案、面板卡片参数的默认值、测试程序都只写指标的键，数、比较方式、单位从表里取。这份说明写每个键判什么、数从哪来、签没签字，**不抄数字** —— 数字以那份文件为准。

## 怎么读

| 列 | 意思 |
|---|---|
| 键 | `端口.项.字段`，方案的 check 里写 `"spec": "<键>"` |
| 类别 | **指标**：板子要达到的数，硬件工程师签字（决策 44）；**确认**：只确认命令生效（如 `mode=hold` 回显、DI 读到的正是刚加的那一路），不用签 |
| 适用 | 工装固件、用户级固件（板卡包编的 FixtureDemo）的实测都对它判；bootloader 不对指标，只查硬件配置和板卡包一致（决策 255） |
| 状态 | **起步值**：工程上先定的数，等硬件工程师签字；**已签** |

改一个数：现场改 exe 旁边的 `port-specs.json` 就生效（报告里标「edited」）；要定成正式标准，改仓库里的 `$PORTTOOL/src/ptspec/port-specs.json`，`version` 加一版，这里的依据跟着改，再发版。加一条：两边同时加。两边的键对不上、方案里写了数字、有指标没人用，检查都会报红（`$PORTTOOL` 的 `go test ./src/ptspec/`，跨仓的由 `$TEST` 的 P 系列查）。

## 固件

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `fw.id.uid` | 确认 | 工装、用户级 | 起步值 | 板子标识 | 只确认读到了板子 |
| `fw.stop.text` | 确认 | 工装、用户级 | 起步值 | 测完停掉所有会话 | 确认命令生效 |

> 工装固件版本门不在这张表里（[决策 258](DECISIONS.md)）：版本不是端口指标，而且用 exe 旁边的 `port-specs.json` 判版本，PortTool 升级后那份旧文件会把新工装判成不合格（T4-10，2026-12-15）。版本门改成 PortTool 自己掌握的「我随包发的工装版本」（编进 exe，`$PORTTOOL/src/ptship`）：方案的 identity 步写 `"expect": "shipped_fixture"`，ptplan 读时填成对这个版本的 `eq`。

## 复位原因

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `reset.cause.cause`<br>`reset.cause.cause_2` | 指标 | 工装 | 起步值 | 开机原因不是看门狗复位 | 看门狗复位说明板子到工位之前自己卡死过；上电、按键、软件、欠压复位都是正常到达工位的方式，不判 |

## SDRAM

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `sdram.probe.size`<br>`sdram.probe.ready`<br>`sdram.probe.databus`<br>`sdram.probe.addrbus` | 指标 | 工装、用户级 | 起步值 | SDRAM 容量、数据线、地址线 | 板上 SDRAM 64 MiB（[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「SDRAM 占掉的 39 个脚」）；数据线、地址线逐根走查，坏一根就报 |
| `sdram.sweep.ready`<br>`sdram.sweep.patterns`<br>`sdram.sweep.mismatches`<br>`sdram.sweep.write_min`<br>`sdram.sweep.read_min` | 指标 | 工装、用户级 | 起步值 | 全片四种图样读写 | 存储器测试的常规要求：全片 0 错。写、读速率下限取 2026-12-14 实测（板子 …3938：写 195.1、读含比较 58.5 MB/s，1 MB = 10⁶ 字节，决策 253）的约 75%，用来抓 FMC 时钟或时序配错 |
| `sdram.hold.ready`<br>`sdram.hold.cycles`<br>`sdram.hold.failed` | 指标 | 工装、用户级 | 起步值 | 不访问时数据保持（自动刷新在工作） | 写入后静置再读回，至少跑完一轮、0 错；不刷新的单元几十毫秒就丢，静置 1 秒已能说明刷新在工作 |
| `sdram.aging.ready`<br>`sdram.aging.mismatches` | 指标 | 工装 | 起步值 | 老化：SDRAM 后台读写 | 老化中一直后台读写，0 错 |

## SD 卡

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `sd.detect.detected` | 指标 | 工装、用户级 | 起步值 | 插卡检测脚 | 卡座 CD 脚低 = 已插入（[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「microSD 卡座」） |
| `sd.probe.detected`<br>`sd.probe.ready`<br>`sd.probe.fs` | 指标 | 工装、用户级 | 起步值 | 卡能识别、有文件系统 | 识别卡并挂上文件系统 |
| `sd.integrity.mounted`<br>`sd.integrity.identical`<br>`sd.integrity.fresult`<br>`sd.integrity.passes`<br>`sd.integrity.passed` | 指标 | 工装、用户级 | 起步值 | 写 1 MB 读回逐字节一致 | 存储器读写的常规要求：0 错 |
| `sd.stress.mounted`<br>`sd.stress.passes`<br>`sd.stress.passed`<br>`sd.stress.first_bad_pass` | 指标 | 工装、用户级 | 起步值 | 64 遍小块读写 | 64 遍全对，第一次出错的遍数为 0 |
| `sd.speed.mounted`<br>`sd.speed.fresult`<br>`sd.speed.write_min`<br>`sd.speed.read_min` | 指标 | 工装、用户级 | 起步值 | SD 卡读写速率 | 本板 SD 只接 1 位总线（[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「microSD 卡座」），50 MHz 时理论上限约 6.25 MB/s。2026-12-14 实测（工装配的测试卡）写 2.9、读 5.2 MB/s（1 MB = 1048576 字节）；下限取读 3 MB/s、写 1.5 MB/s，约实测一半。⚠️ 写速率很依赖卡，这两条只对工装配的测试卡成立，换卡要重测 |

## 网口

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `eth.link.found`<br>`eth.link.id`<br>`eth.link.link`<br>`eth.link.autoneg`<br>`eth.link.speed`<br>`eth.link.fd`<br>`eth.link.mdio_errors` | 指标 | 工装、用户级 | 起步值 | 网口 PHY 和链路 | PHY 是 LAN8742A（ID 0x0007C131）；接百兆交换机或电脑时应协商出 100 Mbit/s 全双工；MDIO 读写 0 错 |
| `eth.down.rx_bytes`<br>`eth.down.rate_min` | 指标 | 工装、用户级 | 起步值 | 网口下载（电脑 → 板子） | 百兆以太网 TCP 有效数据上限约 94.9 Mbit/s（1460 / 1538）；下限取其约 80%：75000 kbit/s（约 8.9 MB/s）。实测 88.5 Mbit/s（2026-12-14），决策 254 实测约 11.0 MB/s。收到字节数 ≥ 1 只确认真的传了 |
| `eth.wait_max_us` | 指标 | 工装、用户级 | 起步值 | 主循环最长多久没处理网口 | 满速时 32 个收包描述符只扛约 4 ms（决策 254），超过就丢包、速率塌 |
| `eth.up.tx_bytes`<br>`eth.up.rate_min` | 指标 | 工装、用户级 | 起步值 | 网口上传（板子 → 电脑） | 同下载：下限 75000 kbit/s，约上限的 80%。实测 83.2 Mbit/s（2026-12-14），决策 254 实测约 10.1 MB/s |
| `eth.mirror.link`<br>`eth.mirror.conn`<br>`eth.mirror.drop`<br>`eth.mirror.peer_sent`<br>`eth.mirror.peer_lost`<br>`eth.mirror.peer_bad`<br>`eth.mirror.rate_min` | 指标 | 工装、用户级 | 起步值 | 网口双向同时（板子原样送回） | 链路、连接在，板子没丢帧，电脑这边 0 丢、0 坏。每方向速率下限 60000 kbit/s：电脑双向收发自己有开销，实测每方向 79.4 Mbit/s（2026-12-14），留约 25% |
| `eth.recover.recover_ms`<br>`eth.recover.reset` | 指标 | 工装 | 起步值 | 网线拔掉再插回 | 10 秒内自己恢复、板子不复位（决策 150） |
| `eth.aging.ok` | 指标 | 工装 | 起步值 | 老化：网口后台收发 | 板子自己判收发对得上（ok=1） |

## USB

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `usb.enum.state` | 指标 | 工装、用户级 | 起步值 | USB 枚举 | 电脑认出板子、配置完成 |
| `usb.down.rx_bytes`<br>`usb.down.rate_min` | 指标 | 工装、用户级 | 起步值 | USB 下载（电脑 → 板子） | USB 全速 12 Mbit/s，批量传输有效上限约 9.7 Mbit/s（每帧 19 包 × 64 字节），CDC 常规只能到上限的 40–60%。实测 5.8 Mbit/s（2026-12-14），下限 4000 kbit/s，约实测 70% |
| `usb.up.tx_bytes`<br>`usb.up.rate_min` | 指标 | 工装、用户级 | 起步值 | USB 上传（板子 → 电脑） | 同下载。实测 4.6 Mbit/s（2026-12-14），下限 3500 kbit/s，约实测 75% |
| `usb.mirror.state`<br>`usb.mirror.enum`<br>`usb.mirror.drop`<br>`usb.mirror.peer_sent`<br>`usb.mirror.peer_lost`<br>`usb.mirror.peer_bad`<br>`usb.mirror.rate_min` | 指标 | 工装、用户级 | 起步值 | USB 双向同时 | 枚举在、没有重新枚举、板子没丢，电脑这边 0 丢、0 坏。每方向实测 3.9 Mbit/s（2026-12-14），下限 3000 kbit/s，约实测 75% |
| `usb.recover.recover_ms`<br>`usb.recover.reset` | 指标 | 工装 | 起步值 | USB 线拔掉再插回 | 10 秒内自己恢复、板子不复位（决策 150） |
| `usb.aging.ok` | 指标 | 工装 | 起步值 | 老化：USB 后台收发（「USB 陪跑」时） | 板子自己判收发对得上（ok=1） |

## RTC 和 32.768 kHz 晶振

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `rtc.read.clk`<br>`rtc.read.text` | 确认 | 工装、用户级 | 起步值 | RTC 时钟源和读数 | 确认 RTC 走 LSE、读得出时间（[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「RTC 走 LSE」）。走时精度不判：市面 ±60 s/月（西门子 S7-1200，约 ±23 ppm），本板 2026-11-03 实测 +44 ppm，超出（多半是晶振负载电容配小了），要改硬件 |
| `rtc.lsefreq.drift_max_ppm` | 指标 | 工装 | 起步值 | 32.768 kHz 晶振频率的漂移 | 连量几分钟，频率变化不超过这个数；实测 10 分钟漂 0.45 ppm（[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「时钟源」）。绝对偏差含 HSE 自己的误差，不判（决策 164） |
| `rtc.lsemargin.start_ms_max` | 指标 | 工装 | 起步值 | 32.768 kHz 晶振起振时间 | 比固件的 5 秒超时低一档；实测各驱动档都是 130 ms 左右（[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「时钟源」） |
| `rtc.aging.ready` | 指标 | 工装 | 起步值 | 老化：32.768 kHz 晶振在跑 | 老化中能量出频率就算在跑；偏差上限取研发卡片上的 ppm 上限，不设就只记录 |

## 指示灯

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `led.blink.pin`<br>`led.blink.pulses` | 指标 / 确认 | 工装 | 起步值 | 心跳灯 LED3 | 确认驱动的是 PE2；人数到命令要求的 6 次 |
| `led.blink_any.pin`<br>`led.blink_any.pulses` | 指标 / 确认 | 工装 | 起步值 | 心跳灯 LED3（冒烟测试） | 冒烟测试只确认驱动了、闪过 |

## 数字输出 DO

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `dout.hold.mode`<br>`dout.hold.ch1`<br>`dout.hold.ch8` | 确认 | 工装、用户级 | 起步值 | DO 全开 | 确认命令生效 |
| `dout.drop.value` | 指标 | 工装、用户级 | 起步值 | DO 带载压降（供电电压 − 端子电压） | 市面：三菱 FX5U 晶体管输出导通电压 ≤ 1.0 V（Y0–Y3）/ ≤ 1.5 V（其余）；西门子 S7-1200 1214C 导通电阻 ≤ 0.6 Ω，0.5 A 时约 0.3 V；IEC 61131-2 允许到 3 V。取 1 V，和 FX5U 高速输出一档 |
| `dout.blink.mode` | 确认 | 工装 | 起步值 | DO 翻转 | 确认命令生效 |
| `dout.blink_seen.value` | 指标 | 工装 | 起步值 | 人数 DO 翻转次数 | 命令翻 6 次，人数 5–7 次都算过（数漏或数多一次） |
| `dout.low.max_v` | 指标 | 工装 | 起步值 | DO 关断时端子电压 | 市面：西门子 S7-1200 1214C 带 10 kΩ 负载时 ≤ 0.1 V、漏电 ≤ 10 µA；三菱 FX5U 漏电 ≤ 0.1 mA。我们的测法没规定负载（万用表空载量到的是漏电在高阻上的电压），先取 ≤ 1 V；定下负载后收紧到 0.1 V |
| `dout.aging.ok` | 指标 | 工装 | 起步值 | 老化：DO → 继电器 → DI 一路走完 | 板子自己在老化中判：每路 DO 经继电器回到 DI，读到的对得上就记 ok=1（PORTTOOL-FLOW C.3.9） |

## 数字输入 DI

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `din.ref1.ch1`<br>`din.ref2.ch2`<br>`din.ref3.ch3`<br>`din.ref4.ch4`<br>`din.ref5.ch5`<br>`din.ref6.ch6`<br>`din.ref7.ch7`<br>`din.ref8.ch8` | 确认 | 工装、用户级 | 起步值 | 标准机给第 N 路 DI 加 24 V | 确认标准机那一路开了 |
| `din.level1.v`<br>`din.level2.v`<br>`din.level3.v`<br>`din.level4.v`<br>`din.level5.v`<br>`din.level6.v`<br>`din.level7.v`<br>`din.level8.v` | 确认 | 工装、用户级 | 起步值 | DI 第 N 路读到 24 V | 读到的只有加了电的那一路。⚠️ IEC 61131-2 1 型的输入门限（ON ≥ 15 V、OFF ≤ 5 V）工装现在测不了，只测通断 |

## 继电器

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `relay.hold.mode`<br>`relay.hold.ch1`<br>`relay.hold.ch6` | 确认 | 工装、用户级 | 起步值 | 继电器全吸合 | 确认命令生效 |

## 板载温度

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `temp.read.ok`<br>`temp.read.vdda`<br>`temp.read.ch1_1`<br>`temp.read.ch2_1` | 指标 | 工装、用户级 | 起步值 | 板载温度和模拟参考电压 | VDDA 是片内 VREFBUF 2.5 V，允差 ±100 mV。两路 LM50 在产线室温应读 0–60 °C（LM50 精度 ±3 °C，[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「两路板载温度是 LM50 线性传感器」） |
| `temp.same_as_fixture.diff_c` | 指标 | 用户级 | 起步值 | `T3-27`：同一块板上用户级（demo）读的两路温度减工装固件读的 | 两步之间隔几分钟，板子会升温，取 ±2 °C；没实测过，上板后按实测改 |
| `temp.same_as_fixture.vdda_diff_mv` | 指标 | 用户级 | 起步值 | `T3-27`：温度通道基准 `vdda`，用户级减工装 | 同一颗 VREFBUF，两边只差读法，取 ±10 mV；没实测过 |

## 模拟输入 AI

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `ain.raw.ok`<br>`ain.raw.ch1_0`<br>`ain.raw.ch2_0` | 指标 | 工装、用户级 | 起步值 | AI 原始值在量程里 | 起步值，沿用 2026-10-17 方案；下限 700 的依据没有记录过 |
| `ain.read1.value` | 指标 | 工装、用户级 | 起步值 | AI1 校准后读数和标准值的偏差 | 对标三菱 FX5U 板载模拟量：25 ± 5 °C 时 ±0.5 % FS、0～55 °C 时 ±1.0 %（FX5U 硬件手册 JY997D53401 3.7 节）；西门子 S7-1200 CPU 1214C 板载 AI 是 10 位、3.0 % / 3.5 % FS，低一档。本板 16 位、每块板校准、产线在室温下测，取 ±0.5 % FS |
| `ain.read2.value` | 指标 | 工装、用户级 | 起步值 | AI2 校准后读数和标准值的偏差 | 同 AI1 |
| `ain.expect.tol_pct` | 指标 | 工装、用户级 | 起步值 | AI 对外部信号源的偏差（研发「其他机器」） | 同 AI1（±0.5 % FS），卡片上可调（决策 164） |
| `ain.same_as_fixture.diff_pct` | 指标 | 用户级 | 起步值 | `T3-27`：AI1、AI2 同一测试点，用户级的偏差 `dev_pct_fs` 减工装的 | 同一块板、同一套接线和校准值，两套固件只差读法；先取模拟量精度 ±0.5 % FS，没实测过，上板后按实测改（决策 164） |

## 模拟输出 AO

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `aout.set.ch1_0`<br>`aout.set.ch2_0` | 确认 | 工装、用户级 | 起步值 | AO 设定值 | 确认命令生效 |
| `aout.out1.value` | 指标 | 工装、用户级 | 起步值 | AO1 实际输出和设定值的偏差 | 对标三菱 FX5U 板载 AO：25 ± 5 °C 时 ±0.5 % FS（FX5U 硬件手册 3.7 节），取 ±0.5 % FS |
| `aout.out2.value` | 指标 | 工装、用户级 | 起步值 | AO2 实际输出和设定值的偏差 | 同 AO1 |
| `aout.aging.tol_pct` | 指标 | 工装 | 起步值 | 老化：AO 环回 AI 的允差 | AO 设 25 %、75 % 两点，AI 读回在这个允差里算过（PORTTOOL-FLOW C.3.9）。老化在高温下跑，对标三菱 FX5U 0～55 °C 每路 ±1.0 %，AO、AI 两路串起来 2 % |
| `aout.same_as_fixture.diff_pct` | 指标 | 用户级 | 起步值 | `T3-27`：AO1、AO2 同一测试点，标准机读到的偏差，用户级减工装 | 同 `ain.same_as_fixture.diff_pct` |

## RS232

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `rs232.loop.miss`<br>`rs232.loop.rxlines` | 指标 | 工装、用户级 | 起步值 | RS232 收发 | 115200 波特 0 丢（收发器 MAX3221 约 250 kbps 以内）；收到行数 ≥ 1 只确认真的收到了 |
| `rs232.recover.recover_ms`<br>`rs232.recover.reset` | 指标 | 工装 | 起步值 | RS232 线拔掉再插回 | 10 秒内自己恢复、板子不复位（决策 150） |
| `rs232.aging.ok` | 指标 | 工装 | 起步值 | 老化：RS232 后台收发 | 板子自己判收发对得上（ok=1） |

## RS485

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `rs485.pins.checked`<br>`rs485.pins.busy`<br>`rs485.pins.follows` | 指标 | 工装 | 起步值 | RS485 方向脚 | DE 跟着发送走、总线不被占 |
| `rs485.peer.miss`<br>`rs485.peer.junk`<br>`rs485.peer.overrun` | 指标 | 工装、用户级 | 起步值 | RS485 和电脑对发 | 115200 波特（三菱 FX5U 板载 RS485 最高 115.2 kbps）下 0 丢、0 乱码、0 溢出 |
| `rs485.recover.recover_ms`<br>`rs485.recover.reset` | 指标 | 工装 | 起步值 | RS485 线拔掉再插回 | 10 秒内自己恢复、板子不复位（决策 150） |

## CAN

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `can.ext.miss`<br>`can.ext.rx_frames`<br>`can.ext.junk`<br>`can.ext.lec` | 指标 | 工装 | 起步值 | CAN 外部回环 | 收发器 ISO1044 支持到 1 Mbit/s；0 丢、0 乱码、协议错误码 LEC = 0，至少收到 4 帧 |
| `can.ref_echo.mode`<br>`can.ref_echo.junk` | 确认 | 工装、用户级 | 起步值 | 标准机 CAN 进入回送 | 确认命令生效 |
| `can.peer.rx_frames`<br>`can.peer.junk`<br>`can.peer.lec` | 指标 | 工装、用户级 | 起步值 | CAN 和标准机对发 | 同外部回环 |
| `can.pc.rx_frames`<br>`can.pc.junk`<br>`can.pc.lec` | 指标 | 工装、用户级 | 起步值 | CAN 和电脑（CANable）对发 | 同外部回环 |
| `can.recover.recover_ms`<br>`can.recover.reset` | 指标 | 工装 | 起步值 | CAN 线拔掉再插回 | 10 秒内自己恢复、板子不复位（决策 150） |

## KNX

| 键 | 类别 | 适用 | 状态 | 判什么 | 依据 |
|---|---|---|---|---|---|
| `knx.loop.bus`<br>`knx.loop.vcc`<br>`knx.loop.chars`<br>`knx.loop.bad` | 指标 | 工装 | 起步值 | KNX 回环 | 总线供电正常（STKNX 的 VCC_OK），TP1 9600 bit/s 上收到字符、0 个坏字符 |
| `knx.ext.lost_to_pc`<br>`knx.ext.lost_to_board` | 指标 | 工装、用户级 | 起步值 | KNX 和电脑对发 | 板子往总线写 5 条、电脑的 KNX 接口写 5 条，两边各收到 5 条、不丢（决策 246、257） |
| `knx.recover.recover_ms`<br>`knx.recover.reset` | 指标 | 工装 | 起步值 | KNX 线拔掉再插回 | 10 秒内自己恢复、板子不复位（决策 150） |

## 工装现在测不了的常规指标

下面这些是这类硬件常见的规格，工装现在没有办法测，**不在表里**；要测时先定怎么测，再加进表：

- DI 输入门限（IEC 61131-2 1 型、西门子 S7-1200：ON ≥ 15 V @2.5 mA、OFF ≤ 5 V @1 mA；三菱 FX5U：ON ≥ 3.0 mA、OFF ≤ 1.5 mA）：要可调电压源
- 继电器动作 / 释放时间（手册 ≤ 8 ms / ≤ 4 ms，[HARDWARE-FACTS.md](../hardware/HARDWARE-FACTS.md)「继电器 RY1–RY6」）：要示波器或高速采样
- 3.3 V、5 V 等电源轨电压，待机和最大电流：要外部仪表

