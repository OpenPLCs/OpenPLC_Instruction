# PortTool 的测试（`$PORTTOOL`）

PortTool 仓的测试都在 `$PORTTOOL/TestCase/` 下，入口是本仓自己的菜单 `TestCase/test.sh`（Windows 上在 Git Bash 里跑；带参数不出菜单）：

```
start.sh find-tools   # 第一次：探测本机工具，写 tools/local.json
TestCase/test.sh all        # go test（含面板词典检查）/ go vet / T4-01 / T4-05 / T4-02（接模拟板）；quick 跳过 T4-02
```

用例定义在 [M4 产线工装](../modules/M4-production-fixture.md)。

## 主机侧测试（`TestCase/host/`，不需要板子）

| 目录 | 怎么跑 | 覆盖什么 |
|---|---|---|
| `host/porttool_caps/` | `TestCase/test.sh t4-01`，即 `CGO_ENABLED=1 CC=<HOST_CC> go test -race -count=1 -v ./TestCase/host/porttool_caps/ -args -build`（`HOST_CC` 用 `go run ./tools/ptbuild get HOST_CC` 取）。不带 `-build` 时不编固件，只拿已提交的 `caps_golden.txt` 跑 Go 那半（`go test ./...` 就是这样） | **T4-01** 端口工装的协议契约，判据见 `$PORTTOOL:TestCase/host/porttool_caps/PORTTOOL-CAPS-TEST.md`（贴着代码放，没有搬过来） |
| `host/porttool_demo/` | `TestCase/test.sh t4-05`，即 `go test -count=1 -v ./TestCase/host/porttool_demo/ -args -build`，要 `HOST_CC` 和它旁边的 g++（或 `$CXX`）；板卡包取 `$CORE_REPO`，没设就取 `tools/local.json` 的 `CORE_REPO`。两边都编进 `Output/build/porttool_demo/`，不动 `Output/bin/`（开着的面板占着那里的模拟板）。不带 `-build` 时跳过 | **T4-05** 第 6 步的 demo（`$PORTTOOL/src/fixturedemo/FixtureDemo/`）和工装固件讲同一套协议：同一份 Go 测试对两边各跑一遍。demo 只编协议核心，板卡包 API 是桩；判据和测不到的东西见 [M4 产线工装](../modules/M4-production-fixture.md) 的 `T4-05` 行 |
| `host/porttool_panel/` | 在仓根 `go run ./TestCase/host/porttool_panel --port COMx`（**真板子**）或 `--port sim`（**模拟板，不用板子**，见下），要本机的 Chrome（`tools/local.json` 的 `CHROME`，「找本机工具」探测） | **T4-02** 面板在真浏览器里点一遍，判据见下面「T4-02 的判据」 |
| `host/porttool_plan/` | `go test ./TestCase/host/porttool_plan/` | **T4-04** 方案执行器与面板接口，覆盖什么见下面「T4-04 覆盖什么」 |
| `host/porttool_plan/` 的 `ref_test.go`、`src/slcan/`、`src/simboard/` | `go test ./TestCase/host/porttool_plan/ ./src/slcan/ ./src/simboard/` | **T4-04 的标准机和人工填数部分**（决策 103）：`on: "ref"` 一对步骤的先起标准机、后停、看门狗续期和解除、门和开关、没接标准机记 ERROR；`UserReading` 的数走 `ptcheck`、原样进报告、不是数或没人可问记 ERROR；随包方案的 DI 走位 8 拍、DO 标准机读、方波翻转次数、CAN `normal` 在**两块交叉接线的模拟板**上跑通；SLCAN 驱动对着假串口开通道、收发、回送加一。⚠️ 测不到：真 CANable 和真 CAN 总线（驱动只对假串口跑过）、真标准机（模拟板之间只接了 DO→DI，CAN 是模拟板自己回环）、真端子电压 |

### T4-02 的判据

T4-02 是 `go run` 的程序（chromedp 驱动 Chrome），不是 `go test`：它要 `--port`、要起 PortTool 和 Chrome、一跑几分钟，所以 `go test ./...` 只编译它不跑它。

**可以边开着自己的 PortTool 边跑**（[决策 214](../tables/DECISIONS.md) 测试专用实例）：T4-02 和 `$TEST/host/renode/fixture.py --serve --panel` 用 `--test-instance` 起一个**测试专用实例**，它站在工程师自己开着的 PortTool 旁边，**不进单例**（不被挡、也不挡别人）、**拒开一切真硬件**（只开 sim 和 `tcp:` 板，不驱 ST-Link、不连 KNX USB）、只绑 `127.0.0.1`、必须用自己的数据目录（`--data-dir` / `PORTTOOL_DATA_DIR`），所以不会碰到工位上的板子，也不改 `Output/bin` 里的 `stations.json`。T4-02 的 PortTool 用 `start.sh tool --out Output/build/t4-02` 编到单独目录，不覆写、不锁住工程师正在跑的 `Output/bin/<os>/PortTool.exe`。测试起的面板**不藏在后台**：控制台输出进一个日志文件（路径打出来），每开一个面板都打出开始（时间、pid、地址、日志路径）和结束。

`--only 组,组` 只跑那几组检查，页面语法和登记控制口两段每次都跑；不带就是全量。改了哪个端口或窗口就跑它那几组，全量由用户定（用户 2026-11-30：「难道每次完成后，都要全量t4-02跑一遍么」）。组名不带参数跑 `--only list` 列出。

按段排；布局和各块的定义见 [PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.6，AI / AO 见 C.3.2。

| 段 | 判据 |
|---|---|
| ① | 页面语法、页面异常和控制台 error 直接判失败 |
| ② | 连接前后：控制口是下拉、模拟板排最后，连上才放开页面（测试类型也是）、断开再关上，记下的控制口 |
| ③ | 布局（决策 128）：测试类型在左栏最下、只有研发测试和工装完整测试，没有制作标准机；研发测试是端口 / 卡片 / 日志，端口页头左半端口名和端子、右半其余（还没测过的端口右半只写「还没测过。」），工装完整测试是中间 + 右侧「正在进行」；菜单和端口列表不发 `pt.start`（AI / DI 页也是，点「开始读取」才读，决策 137），同组互斥，功能测试只剩产线 CAN 项。工装完整测试三层：唯一的启动按钮「配置完成，开始测试」；三块子测试各带时间（功能单次，用户级单次 / 10 / 30 分钟 / 1 小时，安规没有）；卡片只有勾选、参数和「项目 / 预期」，没有开始、组时长和结果 |
| ④ | 配置：改了的配置重开面板还在，配置页不发 `pt.start`；第 ③ 层每个端口每一项写明在这项测试里怎么跑、出现在哪几类；DI 对端人工写明完整测试跳过；CAN 没接标准机时默认上位机、只列上位机的判据；DO 人工只列压降判据；用户级写明真板子跑 demo、没有 SDRAM 和 RS232 |
| ⑤ | 测试项「开始」：勾选的项出结论、没勾的记没测，问题框答了给结论；带时长时「开始」下写日志路径 |
| ⑥ | 每个端口用不要人、不要对端的项各开始一次，端口结论必须是通过 |
| ⑦ | 卡片上不剩协议词；控制口回环的发 / 收 / 丢计数旁写明不是该口结论 |
| ⑧ | 连接区：板子时间在走，顶栏是「使用说明」链接、没有自动回环的勾（决策 175），RS485 绑上 / 断开（真板子；模拟板上 RS485 已由识别认出，不手绑），对端出错时圆点灰、原因在悬停里；转换器自动识别（决策 146、170）：连上后自动认出 RS485 是 `SIM-A`、CAN 是 `SIM-CAN`（圆点绿），`sim.wiring` 接错后再识别，两行变灰、悬停里各写出哪个口的暗号出现在哪、退回手选，拔掉 RS485 的线后点 RS485 的「重试」，悬停写「什么都没收到」 |
| ⑨ | 各端口专项：CAN 卡片能选对端，CAN 分析窗口（决策 111、172）卡片上没有「开始」（决策 173）、点「打开高级窗口」就开始并弹出（决策 171），勾「连续发」前不出现间隔和次数，间隔 1 ms、次数 5 在间隔那一格下面报错不发，两个发送方向各发一帧都对上、表单下面写对方收到了，两个方向连续发时所选方向的「发送」变「停止」、两个方向各点一次「停止」两边都停，记录在固定高度的列表里滚动，「结束 CAN 分析」记只记录；RS232 选 19200 跑过；KNX 端口结论不看只记录的诊断，`frames` 卡片开着时列出报文、停止记停下；DI 正交两块模拟板数满 400；研发 AI / AO / DI / DO 卡（决策 137）：没有「开始」，AI / DI 进页不发 `pt.start`、点「开始读取」才读、再点停止并按勾了的路记结果，DO 勾了路按「输出」才出，离开再回来填过的值、结果和最近一次测试时间还在；六个通信口的断开恢复卡（决策 150）各开始一次：问人拔掉、自己断开（`sim.cut`）、问人插回、恢复后卡上列出方案的恢复用时判据，按随包方案判出通过，记恢复用时、丢帧 |
| ⑩ | AI / AO：档位只有电压 / 电流且按 UID 记住；校准走查出回归和 k、b、残差不判；校准点表的误差按指标表的模拟量精度标过 / 不过（AO 也是）、不拦拟合；验证点默认落在拟合点之间、重合时提示不拦；读数逐点列原始值 / 换算值 / 标准值 / 偏差 |
| ⑪ | 完整测试：没勾就按不下开始，第 5 步安规要选结论；运行中第 ② 层显示在跑 / 没勾跳过，跑完通过和满进度条；第 6 步在模拟板上灰掉；「正在进行」框整个运行中高度不变，端口列表亮灯，结果、日志、存下的报告步号一致，点结果一行定位到端口和卡片、日志只看这一步，日志两个勾选过滤，跑完结果和日志留着、按钮回到「配置完成，开始测试」；USB 枚举和收发默认都勾（只测一次的不和可重复的互斥），AO 带负载列出每路判据（指标表的模拟量精度） |
| ⑫ | 换判据方案清掉已有结论 |
| ⑬ | **模拟世界**（`--only world`，[决策 229](../tables/DECISIONS.md)，`checks_world.go`）：自己起一个带 `PORTTOOL_SIM_WORLD` 的测试实例，改世界文件当人在桌上动手，全自动。W1 启动连上；W2 刷新页面重查连上；W3 断电 → 断开模式「板子没上电」、服务器不占控制口；W4 上电自己接回；W5 拔 ST-Link → 断开模式「未连接」，插回接回；W6 断电时刷新仍是断开模式、不连旧板，上电接回；W7 换板（UID 变）读到新板并连上；W8 第二个 ST-Link 插上 / 拔掉进出列表、不打扰选中的那个；W9 0.18.9「建议升级」第 3 步照开；W10 0.17.0「必须升级」第 3 步灰；W11 会丢数据的 ST-Link 烧录 → 顶栏「烧录失败」；W12 烧录成功自己连上；W13 空片：不连、顶栏给烧录，烧完连上。KNX：WK1 断电时端口页进不去；WK2 上电再开窗口重新开始、总线有电；WK3 板子发包进「我发的」、窗口不锁页面；WK4 KNX 总线断电 → 板子那端变红、板子不断，复电变绿；WK5 噪声 → 坏帧计数；WK6 窗口开着时断电 → 会话结束、窗口跟着变；WK7 上电后窗口「开始」重新跑、表格清空、能再发；WK8 运行中再点「打开高级窗口」重新开始、表格清空。CAN：WC1–WC4 同样的开 / 断电 / 上电 / 再开 |

**真板子（`--port COMx`）上换掉的判据**：模拟板的读数是存根定的，真板子上的不是，所以下面几项改判结构和自洽；判不了的打 `SKIP` 并写明原因，不算失败。

| 段 | 模拟板 | 真板子 |
|---|---|---|
| ⑧ 网口一行 | `127.0.0.1`，写明是模拟板 | 板子自己的 IPv4 地址（不是 `127.0.0.1`），不提模拟板 |
| ⑨ 晶振页 | 存根的固定值：−12.33 ppm，起振用时 900 − 150 × 档位号 ms | 偏差在卡片的偏差上限内，频率和偏差对得上（偏差 = (频率 / 32768 − 1) × 10⁶，相差不超过 0.05 ppm），每档都起振了、起振用时不超过上限；「当前档位」等板子回读（最多 5 s）再判 |
| ⑩ AI / AO | `sim.ain` 给读数，`sim.cal 0` 擦校准值 | 要 `sim.ain` / `sim.cal` 的项跳过：真板子的读数要人接信号源，校准值区不能为了测试擦掉。板上没有校准值时，要校准值的项（AI 逐点读、4–20 mA 下限、AO 带负载）也跳过，k、b 一栏判「没校准，按标称」；拟合后「暂存」可以点 |
| ⑪ 完整测试 | 第 2 步对第二块模拟板跑；`sim.cal 0` 拦住第 2 步；结果写明模拟板不留记录 | 没接标准机时，第 2、6 步点不了，并写明要标准机；结果写「全部通过」，不提模拟板 |

⚠️ **模拟板测不到**：真转换器收发暗号、真接线和端子上真收到暗号、控制口「自动找」和手选时的拔插识别（这三样不碰本机真串口，只有 `src/ptmatch`、`src/ptpanel/match_test.go` 的假串口覆盖，要上板看）、真拔线（断开恢复卡在模拟板上由 `sim.cut` 断开，只验面板流程，RS232 转换器拔掉后同名口重开只有 Go 测试的替身覆盖）、真 USB CDC、真转换器接上后链路通不通、真 ST-Link 烧录和第 6 步、真 CANable 和 CAN 波特率（模拟板的 CAN 分析窗口走面板这头的假线）、真的模拟量和 24 V 信号、100 Hz 下漏不漏数（这些由 Go 测试的替身或上板覆盖）；外观好不好看只能人看。

⚠️ **转换器对端（`$PORTTOOL/src/ptpanel/link.go`）在 T4-02 里不跑回送**：模拟板自己扮演每个对端，RS485 一行在模拟板上由识别认出 `SIM-A`、不手绑，收发、回送和 `sink` / `source` 切换一行都不经过。它只靠 `link_test.go` 的单元测试，真转换器上的行为要上板看。

⚠️ **一台机器上同时只能跑一份**：第二份启动时直接退出并说明，因为两份共用日志文件和 exe 旁的配置文件。

### T4-04 覆盖什么

| 部分 | 覆盖什么 |
|---|---|
| 判据算子 | 缺字段一律判失败 |
| 执行器 | 超时与判据失败分得开、重试保留被它替掉的那次失败、失败后的门闸看最后一个真跑过的步骤 |
| 随包方案 | `plans/bench-smoke.json` 和 `plans/station6-poweron.json` 都能拿假板子跑通；方案里的 `pt.run` 目标对着 caps 的 `runs=` 离线校验（打错名字、写一个固件没报过的目标，两种都要报） |
| 面板的方案接口 | 只剩列表和判据选择（决策 102）：**方案名出不了 plans 目录**，`/api/items` 只给板子报了的端口、判据按所选方案解出 |
| 工装完整测试（`full_test.go`） | 一次一份记录、文件名带 SN、安规答案进 `extra`、没通过的步下次问「从第 N 步继续」、停下记 `STOPPED` 后面记 `SKIPPED`、模拟板不写记录、带着产线的根要标红；`safety.questions` 的校验；「烧进板子」写的是这块板自己的镜像、根区不动 |
| 测试项「开始」（`items_test.go`，[PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.6「测试项怎么跑」） | 勾 3 项出 3 条结论、没勾的记 SKIPPED、卡片改的参数发到板子、同组互斥和不许改的参数拒跑、人答「否」判不过、选了时长时只测一次的项只跑一次而其余项重跑、会话同时开着、第一次不过就全停并点灯、KNX 只记录的诊断不算端口结论、`/api/lib/start` 和 `/api/ask` 走一遍（看门狗是替身，时长只用几百毫秒，测不到真板子上几小时的长跑） |
| 失败码和断开恢复（`recover_test.go`、`src/ptreport/failcode_test.go`、`src/ptlib/recover_test.go`，C.3.6「失败码」「断开恢复」） | 失败码拼法（判据「字段-算子」、原因码、通道、通过和只记录没有码）、报告顶上汇总；六个断开恢复项在模拟板上由 `sim.cut` 断开、问人拔掉再问插回、按随包严 / 宽两份方案的暂定判据判出通过，判据收紧时不过（失败码 `eth.recover.recover_ms-range`），删掉方案里这一步时回到只记录、不算进端口结论；各口的断开 / 线回来 / 接上判法；RS232 转换器拔掉后控制口按同名重开（假板子关掉再换一块）、在新连接上读复位原因。测不到真线、真转换器和真 USB 重新枚举 |
| 转换器自动识别（`src/ptmatch`、`src/ptpanel/match_test.go`，[PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.6「转换器自动识别」） | 哪些口不碰（蓝牙、ST 的 USB 编号、CANable）；`OK match` 的解析；每个端子的结论（认出、没收到、收到不是暗号、两个口、别的端子那类的号、没有 CANable、旧固件、会话在跑）；「自动找」只认回了 `OK porttool=` 的口、两个都回时不选；识别时假串口真收到了各自的暗号、RS485 认出后绑上并记进 `porttool_ports.json`。全是假串口，测不到真转换器和真接线 |

| 大屏「需要烧写」和接不上板子的状态（`src/ptpanel/line_test.go`、`match_test.go`、`instance_test.go`，[PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.10，[决策 213](../tables/DECISIONS.md)、[214](../tables/DECISIONS.md)） | 烧写失败的原因不被下一次认板盖掉；没失败过时照常换成新的原因；没选控制口（无）/ 占用 / 断开 / 没应答 / 非工装各给自己的短词和详情键（占用 vs 断开按错误码分）；自动找把占用的口拎到结论顶上；单例：第二个启动拿不到锁并报出地址、崩溃留下的旧地址记录不挡启动；测试专用实例：拒开真串口、只绑 127.0.0.1、没有数据目录不启动、不碰 `panel.addr`（`testinstance_test.go`），LAN 监听不是只绑回环而测试实例是、地址清单从网卡枚举得出。T4-02 浏览器里另查短词 + 「?」悬停、顶栏「测试实例」标记（`checkStateWordsAndQmark`、`checkTestInstanceMark`） |

⚠️ **ST-Link 是替身**（`src/stlink/stlinktest`，内存里的 2 MiB flash）：证明发了哪些擦写、写回不碰空格子，证明不了 CubeProgrammer 和真芯片的行为。

## 真板稳定性（T4-07，`TestCase/board/soak/`）

```
go run ./TestCase/board/soak --port COM12 [--stlink <序列号>] [--minutes 30] [--every 60] [--elf Output/fixture/OpenPLC_BootLoader.elf]
```

控制口要空着（面板关掉），板子上是工装固件。退出码：0 过，1 不过，2 跑不起来（口被占、找不到工具）。

| 段 | 判据 |
|---|---|
| SWD | 8 MHz、`mode=HOTPLUG` 读 DBGMCU_IDCODE 10 次，全对才往下；有错打提示「重插 ST-Link 排线」，判不过。只读不复位 |
| 在不在 | 每 `--every` 秒发一次 `pt.id`，3 秒内回 `OK uid=` 算在；到 `--minutes` 都在、控制口上没有 `Fault` 行才算过。`pt.id` 会让板上没跑完的老化暂停（C.3.9），所以不和老化一起跑 |
| 取证 | 不回或出现 `Fault` 行时：1 MHz 读 ICSR、CFSR、HFSR、MMFAR、BFAR 并译出当前异常；把故障报告里的 `PC`、`LR` 经 `arm-none-eabi-addr2line` 对着 `--elf` 译成函数和行号。板子报的 `porttool=` 和 elf 旁 `VERSION` 不同时照译，但标「版本不一致，位置不可信」 |

它只看接口上的数据：串口回的行和 SWD 读出的寄存器。接线、上电由人做。

取证那段的解析（哪些行算故障报告、取哪几个地址）由同目录的 `soak_test.go` 拿 2026-11-25 真板打出的报告测，随 `go test ./...` 跑。

## 真板走大屏（T4-08，`TestCase/board/line/`）

```
go run ./TestCase/board/line --port COM12 [--stlink <序列号>] [--old <旧工装镜像.hex>] [--swd-khz <kHz>]
```

面板要先关（它占着控制口和 ST-Link），板子上电、接着控制口和 ST-Link。SWD 时钟默认查这个 ST-Link 自己的记录：`Output/bin/<本机平台>/` 那个 PortTool 的 `stlink_swd.json`，面板第二步的下拉框就是改它（[决策 252](../tables/DECISIONS.md)）；测试用的 PortTool 拿的是这份记录的副本。`--swd-khz`（1000、4000、8000）只管这一次，写进副本、不改原记录。⚠️ 它会擦掉板子的 flash，只在工装板上跑。退出码：0 过，1 不过，2 跑不起来。

它在 `Output/build/t4-08/` 摆一个独立的 PortTool：拷 `Output/bin/<平台>/` 的 exe 和 `plans/`，`Output/fixture/` 的镜像按交付包的名字放在旁边，自己写 `stations.json`（1 号工位）、页面记忆（工装测试）和模板。模板只开不用接线的端口（温度、SD、SDRAM、RTC），老化时长 1 小时。不动 `Output/bin/` 里人用的那份配置和记录。

| 段 | 判据 |
|---|---|
| 摆板子 | 不带 `--old` 时经 ST-Link 擦扇区 0（空片）；带 `--old` 时烧那份镜像（旧固件） |
| 需要烧写 | 60 秒内 1 号方块到「需要烧写」：空片时固件写「空片」，旧固件时写那个版本 |
| 烧写 | 按「烧写」后 3 分钟内认出板子，方块上的工装固件版本等于 `Output/fixture/VERSION`；中途回到「需要烧写」就把方块上的原因打出来，判不过 |
| 等开始 | 认出板子后 1 分钟内方块到「接好了」，5 秒后仍停在那里、没开始 ①（决策 193）；然后按「开始」 |
| ① ② | 15 分钟内到「拔线拿去高温柜」，①、② 都记通过；中途「不合格」或「等条件」时打出原因，判不过 |
| 记录 | `records/<UID>/line.json` 记 ①、② 通过，每步记的是文件名；文件在、结论是通过，`/api/line/record` 能按这个名字取到 |
| 老化任务 | `pt.age read` 回 `state=paused`、`secs=3600`、`fails=0`，项数等于 ② 的报告写的项数 |
| 收尾 | 发 `pt.age clear`，板子下次上电不开始老化；工装固件留在板上 |

它只看接口上的数据：方块的状态（`/api/line`）、报告文件和板子的回答。要人做的（接线、上电、关面板）在跑不起来时打 `>>> ACTION:` 提示。

## 真板老化（T4-09，`TestCase/board/aging/`）

```
go run ./TestCase/board/aging --port COM12 [--stlink <序列号>] [--swd-khz <kHz>]
```

`--swd-khz` 同 T4-08。

`--only cancel` 只跑 ① ② 和最后「取消老化」那段（从「拔线拿去高温柜」直接摘除，不按「重新开始」），几分钟、不用人动手。

`--only fail` 走不合格：① ② 之后经控制口直接改写任务为 60 秒、只一项温度、判据不可能过（`ch1[1]` 在 1000–2000，即 100–200 ℃），关掉测试用的 PortTool（没人占着控制口，就没有命令会打断老化；开着的页面每几秒经 `/api/conn` 读一次板子时间，暂停工位挡不住），人断电上电，RS232 一直插着。判据：跑完 `done=1`、`passed=0`、`fails` ≥ 1、`first_code=1`；LED3 取 10 秒，亮的占 1–25 %（闪码 1：2.4 s 里亮 0.2 s）；接着重新打开 PortTool，认回板子，③ 判不合格（原因「老化不过」），方块 LED3 亮。最后清掉任务、灭灯。约 5 分钟、人动手 1 次（拔插 RS232 由完整那一轮验）。

`--only short` 走合格的短老化：模板老化时长改成 `3m`，① ② 照常写任务（`secs=180`），之后同 `--only fail` 关掉测试用的 PortTool、人断电上电、RS232 一直插着。判据：跑完 `done=1`、`passed=1`、`fails=0`；LED3 取 8 秒全亮；重新打开 PortTool 认回板子，③ ④ 过、停在 ⑤ 等条件，③ 的报告通过、板上任务清掉。约 6 分钟、人动手 1 次。断电接着算要等 10 分钟一次的进度记录，只由完整那一轮验。

前提同 T4-08（面板关掉、板上接着控制口和 ST-Link），用同一种独立 PortTool 和模板（老化 1 小时）。板子不是当前工装固件时先按「烧写」。`Output/fixture/` 的 elf 要和板上版本一致：老化变量的地址从它取。约 1.5 小时；要人动手时打 `>>> ACTION:`、Windows 上同时念出来，人做完由代码经 ST-Link 或方块状态看出来，不用按回车；每一步最多等人 30 分钟。退出码同 T4-08。

老化中 RS232 拔着，所以经 ST-Link（`mode=HOTPLUG`，不停核）读 `porttool_age.c` 的 `running`、`done`、`passed`、`elapsed_ms`、`rounds`、`fails`、`n_items`、`task_secs`，LED3 读 PE2 的输出寄存器。

| 段 | 谁动手 | 判据 |
|---|---|---|
| ① ② | 代码按「开始」 | 到「拔线拿去高温柜」，板上任务 `secs=3600` |
| 重新老化、接着跑 | 代码按「摘除板子」「开始」 | 每次摘除后 30 秒内认回、停在「接好了」，按「开始」后 ③ 到「老化没跑满」；「重新老化」后任务还在、已跑 0 秒；「接着跑」后回到「拔线拿去高温柜」 |
| 上电开始 | 人：板子那头拔 RS232，断电再上电 | 方块清空或转「需要烧写」（看出板子走了；台子上 ST-Link 一直接着，空着时面板会经它看）；重启后 `running=1`、项数和时长等于 ② 写的；LED3 取 8 秒，亮灭都有、亮的占 30–70 % |
| 断电接着算 | 人：跑过 10.5 分钟后断电再上电 | 重新跑起来时已跑时间 ≥ 600 秒，且比断电前少不超过 600 秒 |
| 跑着插回 | 人：插回 RS232；代码按「开始」 | 到「老化没跑满」，中途没有「连不上」；`running=0`。按「接着跑」回到「拔线拿去高温柜」 |
| 跑满 | 人：拔 RS232，断电再上电 | 重新跑起来时已跑时间 ≥ 600 秒；到 `done=1` 时 `passed=1`、`fails=0`、已跑 ≥ 3600 秒；LED3 取 8 秒全亮 |
| ③ | 人：插回 RS232；代码按「开始」 | ③ 合格、`records/` 里 ③ 的报告通过；④ 默认过；⑤ 停在「等条件」（沙盒里没有 ⑤ 的文件，不会烧 bootloader） |
| 取消老化 | 代码按「重新开始」「开始」「摘除板子」 | 「重新开始」后回到「接好了」，按「开始」重跑 ① ② 后摘除、认回到「老化没跑满」，按「取消老化」到「老化已取消」，`pt.age read` 回 `state=none` |

写进度时断电不在这里：要另编一个频繁写进度的测试固件，碰上的概率小、碰上了重烧重老化可救回，暂不做。

## Renode 里的工装固件（T4-10，`$TEST/host/renode/fixture.py`）

**它是什么**：烧进板子的那份镜像（`$PORTTOOL/Output/fixture/OpenPLC_BootLoader.bin`）原样装进 Renode 的 STM32H743，命令口（UART4）接到本机一个 TCP 端口；PortTool 用端口名 `tcp:127.0.0.1:<端口>` 连它（`src/simboard` 的 `OpenPort`），之后和连串口是同一条路。用例里 Renode 同时跑**两块板**：被测板和标准机，同一份镜像，标准机的 DO1–DO8 接被测板的 DI1–DI8、CAN 接 CAN（[PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.7 接线表的第 1、6 行），PortTool 用 `--ref` 连标准机。反方向也接上了：被测板的 DO n 经自己的继电器 RY n 触点到标准机的 DI n（n=1..6）、DO7/DO8 直接到标准机 DI7/DI8（C.3.6「DO、继电器一条链」、C.3.7 接线表第 2–5 行，PortTool 的默认登记）。Renode 的 GPIOConnector 只能一对一，这条链要「DO 高且继电器吸合才通」，由 `host/renode/gpio_and_gate.cs` 这个小 AND 模型做（像 `udp_frame_bridge.cs` 那样 `include` 进 Renode），把被测板的 DO 和继电器两条线与到标准机的一条 DI 上。这样面板里 `dout.load`、`relay.cycle` 对标准机的项就测得了。网口也接上了：被测板的以太网经 Renode 的 switch + `udp_frame_bridge.cs` 接到本机的 `host/renode/nettcp.py`（和 T3-11 同一条帧桥），它答 ARP、当 DHCP 服务器发环回段地址 `127.0.0.50`（这样本机免管理员就能 bind、PortTool 能拨），再用一段用户态 TCP（单连接、按序、窗口、超时重传）把 PortTool 对 `127.0.0.50:5000` 的连接转给板子的 lwIP 服务器，所以 `eth-down`/`eth-up`/`eth-throughput` 也跑得了（PortTool 就是对端，和真台子一样；不是用第二块 Renode 板子当对端）。

| | 模拟板（`sim`） | Renode 里的工装固件（`tcp:`） |
|---|---|---|
| 跑的是什么 | 固件源码编成的 PC 程序，外设全是 stub | 要烧进板子的 ARM 镜像：真的启动代码、HAL、外设寄存器读写 |
| 抓得住 | 协议、面板流程 | 上一栏之外，还有编成镜像后才有的毛病：启动、时钟和节拍、外设初始化顺序、寄存器用法 |
| 读数 | stub 编的 | Renode 的外设模型给的；ADC 输入电压、SD 卡内容由脚本设定 |
| 速度 | 即时 | 和真实时间差不多；SDRAM 全片读写约 1 分钟 |

```bash
# 在 $PORTTOOL：先有镜像和 PortTool
start.sh fixture && start.sh tool
# 在 $TEST
python host/renode/fixture.py              # T4-10：PortTool 跑出货方案里 Renode 跑得了的步骤，约 3 分钟
python host/renode/fixture.py --only temperature,analog-in   # 只跑几步（调试用，不算用例）
python host/renode/fixture.py --survey     # 每条命令各发一次：应答没有、多久、回了什么
python host/renode/fixture.py --serve --panel   # Renode 一直开着，并起一个面板；接线登记的控制口菜单里选「Renode 里的工装固件」
```

`--survey` 和 `--serve` 只起被测板一块。不带 `--panel` 的 `--serve` 只打印端口名：`porttool run <方案> --port tcp:127.0.0.1:<端口>`；自己起面板时设环境变量 `PORTTOOL_TCP_BOARD=127.0.0.1:<端口>`，控制口菜单才列出它（没有东西能发现这种板子）。

**判据**：出货方案 `$PORTTOOL/src/plans/station6-poweron.json` 里下表「跑」的 42 步由 PortTool 的 `run --port tcp:… --ref tcp:…` 执行，每步用方案自己的判据，全过才过，只去掉速率下限（`*.rate_min`、`*.write_min`、`*.read_min`）和 `eth.wait_max_us`：模拟的 CPU 和桥接网络没有真实速度（`fixture.py` 的 `is_timing`，2026-12-15）；`fixture.py` 不另存判据，方案里改了限值这里跟着变（`RENODE_STEPS` 只列步骤 id 和个别更长的超时）。方案跑完后 `fixture.py` 再直接驱动两块板（不经 PortTool 的判据）证一遍 DO 经继电器到标准机 DI 的那条链：继电器吸合、八路 DO 都给高时标准机 DI1–8 全读 1；继电器断开、DO 仍给高时 DI1–6 读 0、DI7/DI8 仍读 1；再逐路只给一路 DO + 它的继电器，只有对应那路 DI 读 1——证明与门的门控和没有接错线，全对才过。镜像版本和 `$BOOT` 源码的 `PORTTOOL_VERSION` 不一致时不跑，提示先 `start.sh fixture`。

| 方案里的步骤 | Renode 里 | 说明 |
|---|---|---|
| `identity` `reset-cause` `rtc` `indicator-drive` | 跑 | 复位原因、RTC 走 LSE、LED3 的 6 个脉冲（只证明固件驱动了 PE2） |
| `sdram-buses` `sdram-stress` `sdram-refresh` | 跑 | SDRAM 是一块映射内存：证明 FMC 初始化、总线走查和全片读写的代码走得通，测不到真实时序和刷新 |
| `sd-detect` `sd-card` `sd-integrity` `sd-speed` | 跑 | 脚本给一张 64 MiB 的空 FAT16 卡；证明 SDMMC 初始化、FatFs 挂载和读写，测不到真卡的速度和卡座 |
| `eth-link` | 跑 | 脚本补一个 LAN8742A（芯片模型里没有 PHY），链路恒为 100M 全双工 |
| `eth-down` `eth-up` `eth-throughput` | 跑 | 板子网卡经 Renode 的 switch + `udp_frame_bridge.cs`（和 T3-11 同一条路，一帧一个本机 UDP 包，不用 TAP、不用管理员）接到本机的 `host/renode/nettcp.py`：它答 ARP、当 DHCP 服务器把板子地址发成环回段 `127.0.0.50`（127/8 在 Windows/Linux 都免管理员能 bind、能拨），再用一段用户态 TCP 把 PortTool 对 `127.0.0.50:5000` 的环回连接原样转给板子的 lwIP 监听口。`eth-down`（sink）、`eth-up`（source）、`eth-throughput`（mirror 泛洪、判零丢）都过。只测得到协议正确，测不到真实吞吐：仿真板比真板慢约 7 倍，满速泛洪会把 ETH 中断占满、让最低优先级的 TIM6 节拍饿死（`HAL_GetTick` 停、`!eth` 帧发不出），所以 `nettcp.py` 把转给板子的速率限到约 24 KB/s（速率只记录不判，决策 178），零丢不受影响 |
| `high-side-out` `dout-blink` `relays` | 跑 | 只看固件报的输出状态；端子电压、继电器触点没有模型 |
| `temperature` `analog-in` `analog-out` | 跑 | 脚本设 ADC 引脚电压（LM50 两路 0.8 V = 30 °C，AI1、AI2 各 1 V），固件读到的就是它；DAC 只看固件报的设定值 |
| `rs232-loopback` `rs485-pins` | 跑 | 控制口回环走的就是这条 TCP；RS485 只查方向脚 |
| `sd-stress` | 不跑 | 同 `sd-integrity`，64 遍，仿真里太久 |
| `usb-enum` `usb-down` `usb-up` `usb-link` | 不跑 | 没有 USB 主机，状态停在 `default` |
| `digital-in-ref-1`…`-8`、`digital-in`…`digital-in-8` | 跑 | Renode 里的标准机逐路开 DO n，被测板读 DI n：这一路是 1、其余是 0。走的是 PortTool 对标准机的整套做法（先起标准机、判完再停） |
| `can-peer-ref`、`can-peer` | 跑 | 标准机在 CAN 上回送，被测板数回来的帧；两块板的 FDCAN1 接在 Renode 的一条 CAN 总线上 |
| `can-pc`、`rs485` | 不跑 | 要电脑上的转换器 |
| `can` | 不跑 | 方案里本来就关着；`pt.start can mode=loopback` 在 Renode 里收发正常（`--survey`） |
| `knx` | 不跑 | 没有 KNX 总线和收发器的模型，`bus=dead` |
| `indicator-seen`、`high-side-drop`、`dout-blink-seen`、`ai*-read`、`ao*-out`、各 `*-recover` | 不跑 | 要人看、人量、人拔线 |
| `sdram.crc`（不在方案里） | 不跑 | 64 MiB 软件 CRC 在仿真里几分钟不回，期间固件不应答别的命令 |

**Renode 要补的东西**（芯片模型不知道板子怎么接、也不知道固件把时钟配成了什么；都在 `fixture.py` 的 `resc_lines` 和 `fixture_board.repl` 里，各带理由）：

| 补什么 | 不补会怎样 |
|---|---|
| `cpu PerformanceInMips 10` | 默认 100 MIPS 时这台电脑跑固件比真实时间慢约 7 倍，PortTool 的超时全按真实时间算，一条慢命令之后的命令连着超时 |
| TIM6 预分频按 64/200 折算（写寄存器前的钩子，`$TEST/host/renode/run.py` 的 `TIM6_SCALE_HOOK`，bootloader 的 Renode 用例 T1-27、T1-37、T3-05、T3-11、T1-41 共用同一个，不是各抄一份） | HAL 节拍是 TIM6；固件按 PLL 配出的 200 MHz 定时器时钟设预分频，Renode 的时钟树停在 64 MHz HSI，节拍只有 0.32 kHz，`HAL_Delay` 全部慢三倍。套上折算后开机窗口就是真实的 ~2 s 而不是三倍长，几个 bootloader 用例的 `RUN_SECONDS` / `BOOT_S` 随之缩短、用时变短 |
| VREFBUF 读成「已使能、已就绪」 | 就绪位永远不置，AI / AO / 温度拒绝开始 |
| ADC3 的 VREFINT（通道 19）改走通道 18，并给 1.212 V 和出厂校准字 | ADC 模型只有通道 0–18，采通道 19 时 Renode 直接崩溃退出；改走后固件算出 vdda = 2500 mV |
| LAN8742A PHY | `eth.link` 在 MDIO 上找不到 PHY |
| `udp_frame_bridge.cs` + `emulation CreateSwitch` 把被测板网卡接到本机 `nettcp.py`（答 ARP / DHCP、发 `127.0.0.50`、用户态 TCP 转发，转发限速约 24 KB/s） | `eth-down` / `eth-up` / `eth-throughput` 没有 DHCP 和 TCP 对端，板子拿不到地址、PortTool 拨不到板子；满速泛洪会饿死 TIM6、`!eth` 帧发不出 |
| SD 卡镜像；`SDIO1_CD`（PE6）保持低 = 已插卡 | 没有卡时 `sd.probe` 仍会去初始化，按循环次数算的 SDMMC 超时在仿真里走不完，固件长时间不应答 |
| 独立的芯片 UID（`005200454E4F444500000001`） | 用真板子的 UID 时，面板会按 UID 找到那块真板子的 USB 口和记录 |
| `gpio_and_gate.cs`：被测板 DO n 与继电器 RY n 两条线与到标准机 DI n（n=1..6），DO7/DO8 走普通 GPIOConnector 直连 | GPIOConnector 只能一对一，没有这条链就只有标准机→被测板 DI 一个方向，面板的 `dout.load`、`relay.cycle` 对标准机测不了 |

**面板连着它时**：自动识别 RS485 / CAN 转换器不做（两行写「板子经网络端口连着…」，`go.match.remote_board`），电脑上的转换器一个都不打开、板子也不收 `pt.run match`：它们没有接到这块「板子」上。不用对端的项照常跑、照常判（2026-12-04 在面板上点过：SDRAM、SD、网口链路、温度、RS485 引脚、RS232 回环都过）；接上标准机（面板的 `/api/ref` 连第二块 Renode 板）后，`din.level`、`dout.load`、`relay.cycle` 对标准机的项也都过（逐路 DI/DO/继电器结果全 PASS，继电器的 `seen` 计数等于 `count`）；上表「不跑」的项开始后判不过或记出错（USB 没枚举、没选 RS485 转换器、没有回环线束），理由同上表。

⚠️ **Renode 过不等于真板子过。**测不到：端子上的电压和电流、真的继电器触点（抖动、吸合释放时序——链里的继电器是理想开关）、真卡真线、时序余量、供电、AO / AI 和标准机对接（没有 DAC 模型）、任何要电脑转换器的项。它在模拟板和真板之间：证明「这份镜像」启动得起来、命令走得通、外设寄存器用得对。

## 真板网口满速（T4-11，`TestCase/board/ethload/`）

```
go run ./TestCase/board/ethload --port COM3 [--secs 6] [--min 9] [--max-wait-us 4000]
```

板子上是工装固件 0.19.0 以上（网口帧带 `eth_wait_max_us`），网线接到电脑所在、有 DHCP 的网络，控制口空着（面板关掉）。约 1.5 分钟。退出码：0 过，1 不过，2 跑不起来（口被占、板子不回、拿不到地址、连不上）。

先单独测网口，再把不要对端、不要人动手的 12 个会话（DI、DO 闪烁、继电器、AI、AO、温度、RS485、CAN 回环、KNX 回环、USB、SD、SDRAM）全开着再测一遍。每遍下载（`sink`）、上传（`source`）、回送（`mirror`）各一次会话，预热 1 秒后量 `--secs` 秒。下载、上传的速率由 `ptrate.WindowKbit` 算，**和随包方案的 `eth-down` / `eth-up`（`ptseq`）是同一个函数、同一段“预热 + 窗口”**（方案里写 `warmup_s` / `measure_s`，默认 1 / 6 秒），所以同一块板两边算出的速率一致（见 PORTTOOL-FLOW B.9、[决策 254](../tables/DECISIONS.md)）。PC 端是面板用的同一份 `ptecho`：下载一直写、上传只收、回送按 `FloodTCP`（60 KB 在路上）。下载前等 12 秒，避开「刚做完回送紧接着测下载会偏低」（PORTTOOL-FLOW B.9）。开机后第一次连接可能要等几秒才接受（2026-12-13 实测 5～8 秒），连接会一直重试到 20 秒。

| 判 | 判据（两遍都要过） |
|---|---|
| 速率 | 下载、上传、回送（每个方向）都 ≥ `--min` MB/s（1 MB = 1048576 字节；百兆的 TCP 有效数据上限约 11.3）。下载、上传用板子帧里的字节数算，回送用 PC 收回的字节数算 |
| 回送 | 丢 0、错 0 |
| 网口没人管的最长时间 | 量到的帧里 `eth_wait_max_us` 的最大值 > 0 且 ≤ `--max-wait-us`：32 个收包描述符满速时只装约 4 ms（[决策 254](../tables/DECISIONS.md)）。0 说明固件太旧、不报这个数 |

2026-12-13 板子 …3938（0.19.0，模拟 CubeMX 重新生成的拷贝）：单独 下载 9.7 / 上传 10.4 / 回送 10.2，全开 9.7 / 10.4 / 10.1 MB/s，丢 0 错 0，网口最长 2.0 ms 没人管，全过。速率在办公室交换机上测，一次和一次之间差 ±1 MB/s。

⚠️ 测不到：RS485、CAN 等对端的收发是否正确（这里只看它们占不占主循环，没接对端）；KNX `frames` 整帧发送（TODO-fixture 128）；直连网线和别的交换机。

## 模拟板：手上没板子时怎么联调

**它是什么**：`TestCase/porttool/` 那些 `.c` 原样编成的 PC 程序，只换掉外设 stub 和最外层 main。命令解析、`pt.caps`、会话逻辑、帧格式、版本号全是固件那份源码，所以固件改了它编不过 —— **不会漂移**。设计理由见 `$PROD/docs/tables/DECISIONS.md` 第 29 条。

```bash
start.sh sim                                        # 编本机的，产出 Output/bin/windows/porttool_simboard.exe
start.sh sim --os linux                             # 用 zig 交叉编，产出 Output/bin/linux/porttool_simboard（另有 darwin、darwin-arm64）
porttool                                                  # 面板的端口列表里选 "sim"
porttool run --port sim --yes src/plans/station6-poweron.json
go run ./TestCase/host/porttool_panel --port sim          # T4-02，不用板子
```

**T4-03 是同一个程序跑 Linux 版**：`--wsl Debian` 让面板在 WSL 里起（用 `Output/bin/linux/PortTool`），浏览器仍是 Windows 上的 Chrome。先 `usbipd attach --wsl` 把串口挂进去，`--port` 写 WSL 里的名字，如 `/dev/ttyUSB1`。

**面板怎么找到它**：`PORTTOOL_SIM` 指定的；没指定就先看 `PortTool.exe` 旁边，再从 exe 所在目录和工作目录往上找 `Output/bin/<本机平台>/`（`src/simboard.Find`）。C 外壳在 `$PORTTOOL/src/simboard/c/`，源文件清单 `sources.txt` 和 T4-01 共用一份。交付包里它就在 exe 旁边（决策 112）。

**模拟板静态链接，不依赖任何 DLL**：动态链接时会加载到 PATH 上 `stlink_server` 目录里那份 32 位 `libwinpthread-1.dll`，以 `0xC000007B` 退出（面板上表现为连上 sim 却没有端口列表，2026-09-29）。

**造故障看面板怎么显示**（手敲进它的 stdin，或在面板底部的命令框里）：

| 命令 | 干什么 |
|---|---|
| `sim.help` | 列全部 |
| `sim.din 0x00` | 数字输入全低，看 din 判失败 |
| `sim.vdda 1800` | 基准坏掉，落在方案的 2400–2600 之外 |
| `sim.ain <ch> <mv>` / `sim.temp <ch> <mv>` | 单路模拟量读数 |
| `sim.link 0` | 拔网线（PHY 的 BSR 和 netif 一起变） |
| `sim.cut <口> <ms>` | 把 `eth` / `usb` / `rs232` / `rs485` / `can` / `knx` 断开这么多毫秒再自己接回，断开恢复卡片在模拟板上自己发它（PORTTOOL-FLOW C.3.6「断开恢复」）；`rs232` 断开期间 stdout 不出、stdin 不收 |
| `sim.walk 1` | 数字输入自己轮转，看面板动起来 |
| `sim.cal 0` / `sim.cal 1` | 校准值区擦掉 / 按本机 UID 写回（增益 1、偏移 0，开机默认是写了的），看「没烧校准值」怎么显示 |

⚠️ **`sim.` 开头的命令真板上一条都没有**，由 `sim_main.c` 自己拦下，不进固件的 `dispatch()`。

⚠️ **它证明不了任何硬件行为。** 读数全是 stub 造的一块理想板子，每根对端线都当接好的；UART 中断收发、`rx_errors`、真 ADC、真 PHY 都不在里面。**它验的是 PC 侧的线路和方案文件。**
