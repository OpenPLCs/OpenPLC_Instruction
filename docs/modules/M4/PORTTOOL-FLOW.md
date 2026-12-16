# 端口测试工装 —— 控制模型与逐端口测试规程

**总分两部分。** [A 部分](#a-总--上位机怎么控制板子)讲**上位机和板子之间的完整契约**：控制什么、怎么控制、如何响应、响应什么 —— 只看这一部分就够写上位机。[B 部分](#b-分--每个端口怎么测)讲**每一个端口具体怎么测**：怎么接、敲什么、看到什么算过、哪些坑会让判据静默失效。[C 部分](#c-附--镜像开关物理连接用法)是环境与前提。

代码在 `TestCase/porttool/`（固件侧）和 `$PORTTOOL` 的 `src/pt*` + `src/cmd/porttool`（上位机侧）。形态与分发方式见 [C.4](#c4-上位机怎么分发怎么起来)。

> 本文描述当前固件（版本见 `$PORTTOOL/Output/fixture/VERSION`）。取舍理由在 [DECISIONS.md 第 9–15 条](../../tables/DECISIONS.md)。
引脚事实以 [HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md) 为准，本文不重复推导，只引用结论。
端口测试只有工装这一套：`TestCase/` 里原来一次烧一个的旧端口测试已删（[决策 87](../../tables/DECISIONS.md)）。

> 图是 Mermaid，渲染成 SVG，可任意缩放。VSCode 装 Markdown Preview Mermaid Support，或直接在 GitHub 上看。

---
---

# A 总 —— 上位机怎么控制板子

## A.1 一张图：一条串口，两个平面

上位机和板子之间只有**一条 115200 8N1 的 RS232**（测 RS232 时临时切到选定波特率，见 [B.7](#b7-rs232--和上位机收发可选波特率会话-)）。这条线上跑两个方向、三种行。

```mermaid
flowchart TB
    subgraph PC["上位机 PC"]
        UI["浏览器 UI<br/>面板 + 日志窗格"]
        GO["Go 工装<br/>解析 ! 帧，做判定"]
        UI <-->|"本地 HTTP"| GO
    end

    subgraph BOARD["板子 · PORTTOOL_ENABLE=1"]
        LOOP["PortTool_Run 超循环<br/>收命令 + 跑 tick"]
        SESS["会话表<br/>din · dout · relay · ain · aout · temp · rs232<br/>rs485 · can · knx · eth · usb · sd · sdram"]
        RUN["pt.run 一次性动作<br/>跑完回命令循环"]
        LOOP --> SESS
        LOOP --> RUN
    end

    HW(("端口硬件<br/>端子 / 引脚"))

    GO -->|"控制面：pt.* 命令行<br/>PC → 板"| LOOP
    LOOP -->|"应答面：OK / ERR<br/>板 → PC，一问一答"| GO
    SESS -->|"数据面：! 采样帧<br/>板 → PC，周期推送"| GO
    LOOP -.->|"裸 printf 日志<br/>给人看"| GO

    SESS <--> HW
    RUN <--> HW

    style LOOP fill:#e8f0fe,stroke:#4285f4,stroke-width:2px
    style SESS fill:#e8f0fe,stroke:#4285f4
    style RUN fill:#fef7e0,stroke:#f9ab00
```

**判定和序列全在上位机** —— 固件只报原始采样，一个字都不判。改判据不用重烧固件。

## A.2 控制什么 —— 两类控制对象

板子上能被控制的东西有两类，**行为完全不同，上位机必须分开对待**：

| | ✅ **会话** | 🎯 **一次性动作** |
|---|---|---|
| 是什么 | 一个可启停的周期采样器，`porttool_port_t` 结构（`$BOOT/TestCase/porttool/porttool.h`） | 一个跑完就返回、把量到的数写成一行 `OK` 的函数 |
| 现有几个 | **14 个**：`din`、`dout`、`relay`、`ain`、`aout`、`temp`、`rs232`、`rs485`、`can`、`knx`、`eth`、`usb`、`sd`、`sdram`（`porttool.c` 的 `ports[]`） | **24 个**：见 [A.3](#a3-怎么控制--全部-12-条命令) 的 `pt.run` 表 |
| 怎么启动 | `pt.start <port> [k=v …]` | `pt.run <target>` |
| 能并存吗 | **能**，多个会话同时跑，主循环轮流 tick | 跑的时候独占 CPU，跑完就还回来 |
| 参数能热改吗 | **能**，`pt.set` 不重启会话 | **不收参数**，尺度编在固件里并写进应答 |
| 怎么退出 | `pt.stop <port>` 或 `pt.stop all` | 自己就结束了 |
| 输出什么 | `!<port> …` 结构化帧，机器可解析 | 散文若干行 + **一行 `OK <target> k=v …`** |
| 主机能判吗 | **能** | **能** —— 产线序列就是拿这一类搭的 |
| 副作用 | `stop` 负责恢复（继电器全释放） | 自己按需初始化用到的外设 |

⚠️ **`pt.caps` 里两类各占自己的行**（`kind=session` / `kind=run`），但**一块硬件只占一行** —— 见 [DECISIONS.md 第 17 条](../../tables/DECISIONS.md)。

**惰性初始化**：外设只有在 `pt.start` 到达时才配置（各个会话自己的 `*_inited` 标志），没启动过的端口保持复位状态。

## A.3 怎么控制 —— 全部 12 条命令

**一行一条，`\r` 或 `\n` 结尾，不回显。**PC 发来的一行上限 320 字节（`PORTTOOL_LINE_MAX`，为放下 AO → AI 的老化任务行，C.3.9），超长整行丢弃并回 `ERR line too long`；板子发出的每一行（应答、caps、帧）上限仍是 192 字节（`PORTTOOL_REPLY_MAX`） —— 不截断成另一条含义的命令。空行忽略。

派发在 `$BOOT/TestCase/porttool/porttool.c` 的 `dispatch()`。

| 命令 | 参数 | 干什么 | 前置条件 | 不满足会怎样 |
|---|---|---|---|---|
| `pt.caps` | 无 | 报固件版本 + 每个会话端口的通道数与当前参数 | 无 | — |
| `pt.id` | 无 | 报 MCU 96 位 UID + 工装版本 | 无 | — |
| `pt.cal` | 无 | **只读**，原样报出扇区 15 校准值区的前 56 字节（`calib_area_t`），PC 用 `calarea.Decode` 解；固件不判、不写 flash（[决策 102](../../tables/DECISIONS.md)） | 无 | — |
| `pt.calw` | `<112 位十六进制>`：56 字节的 `calib_area_t`，和 `pt.cal` 报的同一种写法 | 把校准值区写进扇区 15：整扇区读进 RAM → 前 8 KiB 换成这条记录加 `0xFF` → 擦扇区 15 → 只写不全是 `0xFF` 的 flash word → 整扇区读回比对。阻塞约 1–2 s（擦一个扇区），板子不复位（[决策 142](../../tables/DECISIONS.md)） | 记录的 magic、版本、路数、CRC 都对，UID 是这块板的 | `ERR calw refused: <原因>`，flash 一个字节都没动；擦写中出错回 `ERR calw failed: <哪一步>` |
| `pt.list` | 无 | 报哪些会话正在跑 | 无 | — |
| `pt.start` | `<port> [k=v …]` | 启动一个会话 | 端口名存在；**所有给出的参数都合法** | `ERR no such port` / `ERR <port> start refused: <原因>`，**会话不启动** |
| `pt.set` | `<port> k=v …` | 改一个**正在跑**的会话的参数 | 端口名存在 **且正在跑**；参数合法 | `ERR no such port` / `ERR <port> is not running` / `ERR <port> set refused: <原因>` |
| `pt.stop` | `<port>` 或 `all` | 停会话并恢复副作用 | 端口名存在（`all` 总是合法） | `ERR no such port` |
| `pt.echo` | `<port> <数>` | **把板子刚发的那个数原样送回去**，板子在此基础上累加。这是需求 R4 的回环 | 端口存在、**正在跑**、且 `loop=ctrl` | `ERR no such port` / `ERR <port> is not running` / `ERR <port> takes its echo on its own link, not on this one` |
| `pt.hold` | `<毫秒>`、`0` 或不带参数 | 看门狗：武装并续期到 `<毫秒>` 后；`0` 解除；不带参数报 `OK hold=<毫秒> left=<剩余>` 或 `OK hold=off`。到期板子停掉所有会话、点故障灯，并发一帧 `!hold t=… expired=1 span=…`（[PROD-CONFIG-ITEMS.md](PROD-CONFIG-ITEMS.md)「F · 安全联锁」） | 毫秒不超过 `PORTTOOL_HOLD_MAX_MS` | `ERR hold="<词>" is not a number of milliseconds` / `ERR hold=<n> is over the <上限> ms ceiling` |
| `pt.led` | `fault=0` 或 `fault=1` | 点亮 / 熄灭指示灯 LED3（PE2），应答 `OK led fault=<n>` | — | `ERR pt.led takes fault=0 or fault=1` |
| `pt.run` | `<target>`，**或不带参数** | 不带参数 = 列出全部一次性动作；带参数 = 跑一次、**回到命令循环**、用一行 `OK <target> k=v …` 报出量到的数 | 目标名存在 | `ERR no such run target "<name>" - run pt.run with no argument to list them` |

**`pt.run` 现有这些目标**（`TestCase/porttool/porttool_run.c` 的 `targets[]`）：

| 目标 | 报什么 | 注意 |
|---|---|---|
| `sdram.probe` | `base` `size` `ready` `databus` `addrbus` | 自己按需 `MX_FMC_Init()` —— 工装镜像跑在 Phase 1，那里 FMC 还没起来 |
| `sdram.sweep` | `ready` `patterns` `words_each` `mismatches` `first_bad` `bad_pattern` `write_ms` `verify_ms` | **整片 64 MiB 四种花样**，产线要的那个「压力测试零错误」。⚠️ 2026-09-08 实测 6.5 s，方案里的 `timeout_ms` 要留够 |
| `sdram.crc` | `ready` `offset` `bytes` `crc` | 只读，算一段窗口的 CRC32。固件留着，面板和随附方案都不调用（[决策 141](../../tables/DECISIONS.md)） |
| `sd.probe` | `detected` `ready` `blocks` `block_size` `mib` `v2x` `class` `fs` `err` | `detected=0` 是没插卡，`detected=1 ready=0` 是接口。`fs` 读引导扇区得出（不经 FatFs），MBR 和 GPT 分区都顺着第一个分区去读（[决策 169](../../tables/DECISIONS.md)）：`fat12` / `fat16` / `fat32` / `exfat`；`none` 是没有引导签名（没格式化或读不出）；`unknown` 是有签名但不是这几种 |
| `sd.integrity` | `mounted` `identical` `passes` `passed` `bytes_each` `bytes_total` `fresult`；一轮时多 `wrote` `read_back` 和两个 CRC，多轮时多 `elapsed_ms` `first_bad_pass` | 写一个文件读回比对，`bytes=` 每轮字节数、`passes=` 轮数（默认 1） |
| `sd.speed` | `mounted` `bytes` `write_ms` `read_ms` `write_bps` `read_bps` `fresult` | 写读各一遍计时，速度单位字节/秒；不核对内容 |
| `sd.put` / `sd.get` / `sd.ls` / `sd.rm` / `sd.eject` | `ok` `name` `size` `crc` `count` `error` | 卡上 `PORTTOOL` 文件夹的文件传递，数据走网口或 USB，见 B.11（决策 120） |
| `eth.link` | `found` `addr` `id` `link` `autoneg` `speed` `fd` `bsr` `scsr` `mdio_errors` | 只经 MDIO 读 PHY，不起 lwIP；`found=0`（没有 PHY，板子坏）和 `link=0`（多半没插线）分开报 |
| `rs485.pins` | `checked` `busy` `dir_low` `tx_low` `dir_high` `tx_high` `follows` | PD4（/RE、DE）和 PD5（TX）当普通 GPIO 拉低、拉高各读回一次，什么都不用接；RS485 会话在跑时只回 `checked=0 busy=1` |
| `reset.cause` | `cause` `rsr` `fault` `fpc` | 板子上次为什么起来：`POR` / `PIN` / `IWDG` / `WWDG` / `SOFT` / `BOR`，`rsr` 是 RCC->RSR 原值。`fault` 是这次上电以来最后一次故障停机的类型（`none` / `HardFault` / `MemManage` / `BusFault` / `UsageFault` / `Watchdog`），`fpc` 是它的 PC（看门狗是 0）；`fault=none` 时不带 `fpc`（决策 208） |
| `vref` | `src` `mv` `ok` | 模拟基准：`src=int`（片内 VREFBUF 2.5 V，开机默认）或 `src=ext`（VREFBUF 高阻，VREF+ 由外部接入），不带 `src` 只报当前。切换后重量一次 VREF+（`mv`），`ok` 同 `!ain` 的 `ok`。见 B.4「外部基准」（[决策 158](../../tables/DECISIONS.md)） |
| `lse` | `drv` `ready` `start_ms`，失败时多 `fallback` | 32.768 kHz 晶振的驱动档：不带 `drv` 只报当前；`drv=low\|mlow\|mhigh\|high` 先关 LSE、设档、再开，计起振用时（最长 5 s），起不来就回 `mlow` 重起并报 `fallback=mlow`。RTC 停走起振那几秒，日期时间不清零。**选的档复位后还在**（LSE 靠电池一直开着，开机改不动），测完切回 `mlow`（[决策 159](../../tables/DECISIONS.md)） |
| `lse.freq` | `ready` `hz` `ppm` `ms` | 32.768 kHz 晶振的频率：TIM16 的 TI1 接 LSE，每 8 个 LSE 周期捕获一次，累计约 1 s（`ms`）的定时器计数算出 `hz`（三位小数）和相对 32768 Hz 的 `ppm`（两位小数）。定时器时钟由 25 MHz 主晶振经 PLL 来，**主晶振的误差也算在里面**，所以只记录不判。LSE 没在跑时只回 `ready=0`（[决策 160](../../tables/DECISIONS.md)） |
| `rtc.read` | `init` `clk` `date` `time` | 自己按需 `MX_RTC_Init()`。**只读不写** —— 备份域 `DR3` 里住着 bootloader 的 VBAT 见证值。读取走统一的 `PortRtc_ReadConsistent()`（`TestCase/common/port_rtc.h`）：先读一次 `RTC_DR` 解开谁留下的影子锁，再等影子重新同步（RSF），然后先时间后日期（TODO #122）。影子寄存器为什么会卡：读 `RTC_TR` / `RTC_SSR` 会把影子锁到有人读 `RTC_DR` 为止，锁住期间影子停更，只读 TR / SSR 不读 DR 的读者（包括盯着 `RTC_TR` 的 SWD 探针）会把时间冻住，软件复位才解。不用 BYPSHAD：它在备份域里，第 6 步恢复出厂后还会留到客户的 app 里 |
| `led.blink` | `pin` `pulses` `half_ms` `observed=unknown` | PE2 闪六次。**没有回读，`observed` 永远是 unknown**，看没看见是人的判断 |
| `knx.edges` | `busy` `bus` `shots` `moved` `edges` `dropped` `first_us` `width_us` | 发 `shots` 个单脉冲（默认 3），逐个记 KNX_RX 的每个边沿；每个脉冲的边沿序列（`H@+3us L@+38us` 这种，相对 TX 起点）打成散文行，`OK` 行给汇总：`moved` 有反应的脉冲数，`first_us` / `width_us` 第一个边沿的平均时刻和前两个边沿的平均间隔。KNX 会话在跑时不跑、回 `busy=1`；总线没电回 `bus=dead`、不发。逐边沿时序（[决策 87](../../tables/DECISIONS.md)） |
| `knx.hist` | `busy` `bus` `tx` `rx` `miss` `w_min` `w_avg` `w_max` `d_min` `d_avg` `d_max` `w_hist` `d_hist` | 发 `bursts` 串、每串 200 个脉冲（默认 3 串，串间 1 s），报收发计数、KNX_RX 脉宽和 TX→RX 延迟的最小 / 平均 / 最大（µs；延迟只算板子自己发的脉冲之后的第一个下降沿，脉宽遇到丢了边沿（捕获溢出）的那个脉冲不算，工装 0.19.2 起）和两张 8 格直方图（逗号分隔的计数，格界在 `$BOOT/TestCase/KNX/knx_test.c` 的 `KNX_W_EDGES` / `KNX_D_EDGES`）。脉宽 / 延迟直方图（决策 87） |
| `knx.pullup` | `busy` `bus` `pu_tx` `pu_rx` `pu_miss` `pu_w_avg` `np_tx` `np_rx` `np_miss` `np_w_avg` | PA10 内部上拉开 / 关各发一串 200 个脉冲，`pu_` 是开、`np_` 是关；跑完上拉留在开。板上 /KNX_RX 没有上拉电阻（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「KNX 接口」）。上拉开关对比（决策 87） |
| `match` | `busy` `ms` `baud` `bps` `rs485` `rs485_ok` `rs485_bytes` `rs485_junk` `can` `can_ok` `can_frames` `can_junk` `can_lec` | 连接区认转换器用（[决策 146](../../tables/DECISIONS.md)，C.3.6「转换器自动识别」）：RS485 端子（`baud=`，默认 115200，只收）和 CAN 端子（`bps=`，默认 500000，正常模式，会应答）同时听 `ms=` 毫秒（默认 3000，200–10000），`rs485=` / `can=` 列出收到的暗号号码（逗号分隔、去重、最多 8 个，一个没有写 `-`）。暗号是 ASCII `OPLC-<n>`（n 1–5 位数字）：RS485 上一行一个，CAN 上一帧的数据就是它（任意标准 ID）。不是暗号的行 / 帧计进 `_junk`；`can_lec` 是听完时的 PSR.LEC 原值（同 `can` 帧的 `lec`）；`_ok=0` 是 USART2 / FDCAN 没起来。开听前先打一行散文 `MATCH_TEST: listening …`。RS485 或 CAN 会话在跑时不听、只回 `busy=1`。caps 里单独一行 `port=match` |

面板：三个 `knx.*` 目标是 KNX 卡片上的一次性用例，执行后结果区把 `OK` 行里的数按中文摆出来（`tx` `rx` `miss` 在这里是脉冲，不是帧）；`busy=1` 说先停会话，`bus=dead` 说总线没电。方案里没有这三步，所以只给读数、不给结论。

> ⚠️ **`pt.run` 的结果主机能判**（[DECISIONS.md 第 22 条](../../tables/DECISIONS.md)：判定一律在上位机）。
>
> ⚠️ **上位机等 `pt.run` 的应答最多 180 s，其余命令 3 s**（`$PORTTOOL/src/ptboard/board.go:27-34` 的 `RunTimeout`、`DefaultTimeout`）：2026-09-08 实测 `sdram.sweep` 6.5 s、`sd.integrity passes=64` 9.1 s，按 3 s 等会把好板判成超时。等待由目标自己的 `OK` 行结束，上限放宽不拖慢正常的板子，只让慢一点的卡不被误判。
>
> ⚠️ **`pt.run` 的应答里是量到的数，不是结论。** 没有任何目标打 PASS 或 FAIL。限值住在上位机的方案文件里，这才是「改一个限值不用重烧板子」成立的原因。
>
> ⚠️ **它执行的检查会先打自己的散文**（例如 `SDRAM_TEST: data bus OK …`），**然后**才是那一行 `OK`。上位机必须按「裸日志行不结束应答」来读 —— 这正是 `ptproto` 的四类行分流本来就做的事。⚠️ `pt.run` **不停掉正在跑的会话**，中间可能夹着 `!` 采样帧。
>
> ⚠️ **`pt.echo` 对 `loop=link` 的端口刻意拒绝**：那些端口从被测链路上取回复，在控制口上答会让计数在链路死掉时照样涨，就是假通过。取舍见 [DECISIONS.md 第 9 条](../../tables/DECISIONS.md)。


### 参数语法

`k=v`，空格分隔，值可以用双引号包住（引号内的 `=` 不会被当成下一个参数）。解析器在 porttool_cmd.c（`$BOOT/TestCase/porttool/porttool_cmd.c`）。三种值类型：

| 类型 | 写法 | 合法范围 | 例 |
|---|---|---|---|
| 通道掩码 | 逗号分隔的十进制 | `1..<channels>`，**不能为空集** | `ch=1,3,5` |
| 无符号整数 | 纯十进制数字 | 见各端口 | `period=200` |
| 枚举 | 裸字符串 | 见各端口 | `mode=cycle` |
| **逐路取值** | `<路>:<值>` 逗号分隔 | 路 `1..<channels>`，值见各端口，**同一路不能出现两次** | `duty=1:20,5:75` |

**逐路取值的参数同时接受单值写法**（`duty=100` = 所有选中路都设成 100），解析器是共用的 `PortCmd_GetPairs()`。

⚠️ **拒绝就是「什么都没变」**：参数先写进临时变量，整行都合法才提交，所以在第三个参数上被拒的命令前两个也没生效。

**没给的参数保持上次的值**，给了但写错**拒绝整条命令** —— 见 [A.6 铁律 1](#a6-两条铁律)。

## A.4 如何响应 —— 四类行，看第一个字符就能分

**串口上回来的每一行都属于且只属于以下四类之一。**上位机按第一个字符分流，不需要状态机。

| 行首 | 类别 | 何时出现 | 谁消费 |
|---|---|---|---|
| `OK ` | 成功应答 | 每条命令之后，**可能多行**（`pt.caps` / `pt.list` / `pt.run` 无参） | 上位机，配对到刚发的命令 |
| `ERR ` | 失败应答 | 命令被拒 | 上位机，**原文显示给人**，不要改写 |
| `!` | 采样帧 | 会话周期到点，**与命令无关地异步冒出来** | 上位机解析，进面板 |
| 其他 | 裸日志 | 开机 banner、检查自己打的散文 |

**多行应答在哪结束**（`$PORTTOOL/src/ptboard/board.go`）：`pt.caps` 收满表头 `lines=` 说的行数为止，行间停顿不算结束，最多等命令超时；不报行数的（`pt.list`、`pt.run` 无参）两行之间停 250 ms 算结束。`pt.caps` 表头（带 `porttool=` 和 `lines=` 的那行）之前的 `OK` 行丢掉：那是上一条命令迟到的应答（例如上一次连接开的 `pt.run match ms=3000` 3 s 后才回），协议没有请求 id，不丢就会被当成表头。

### 每条命令的确切应答

照 porttool.c（`$BOOT/TestCase/porttool/porttool.c`） 的 `printf` 抄的，格式串不要自己猜。

```text
pt.caps
  OK porttool=0.18.9 ports=… lines=… hold=1 led=1      <- hold= / led= 说明固件认 pt.hold、pt.led
  OK port=din board=upper kind=session blk=D term=D02-D09 channels=8 loop=ctrl params=ch,mode,period running=0
  OK vals=din ch=1,2,3,4,5,6,7,8 mode=level period=200
  OK limits=din ch:1..8 mode:level|quad period:50..
  OK port=relay board=lower kind=session blk=B term=B01-B12 channels=6 loop=ctrl params=ch,mode,on,close,open,count running=0
  OK vals=relay ch=1,2,3,4,5,6 mode=hold on=1:0,2:0,3:0,4:0,5:0,6:0 close=2000 open=2000 count=10
  OK terms=relay B01+B02,B03+B04,B05+B06,B07+B08,B09+B10,B11+B12
  OK port=can board=upper kind=session blk=C term=C07,C08 channels=1 loop=link params=baud,mode,period running=0
  OK port=sdram board=bridge kind=session blk=- term=U6 channels=1 loop=ctrl params=wait,period running=0 runs=sdram.probe,sdram.sweep,sdram.crc
  OK port=led board=bridge kind=run blk=- term=- channels=1 loop=none runs=led.blink
  …
    ^ 表头声明 lines=<n>，后面**恰好**跟 n 行。**行数不等于 1 + ports** ——
      一个端口可能占 2~5 行（port= 形状、vals= 当前取值、limits= 范围、terms= 端子标签、info= 只读事实），
      而以后还会有更多。**上位机读固定行数，不要靠「读到没有了」判断结束** ——
      这条链上没有结束标记，而正在跑的会话会把 ! 帧插到回复中间。

  为什么形状和取值分两行：**一个逐路参数就塞不进 192 字节的应答行**（dout 光 `duty=1:0,…,8:0`
  就占 31 个字符，合成一行 195 字节），被截断的 caps 行就是面板永远不会渲染的那个参数；T4-01 查行长。

pt.id
  OK uid=00340041XXXXXXXXXXXXXXXX porttool=0.18.9 rx_errors=0 rx_dropped=0
  OK uid=… porttool=0.19.3 rx_errors=0 rx_dropped=0 knx_tx=idle_high
                            <- 只有为 KNX 发送电路试验版编的工装（KNX_TX_IDLE_HIGH=1）多这一项；
                               原电路的工装不带它（HARDWARE-FACTS「KNX 接口」）
                               PortTool 由 ptproto.ParseID 读成 ID.KNXTx，面板顶栏显示（C.3.6「顶栏」）

pt.cal
  OK cal=4F43414C01000400…    <- 56 字节按 flash 里的顺序，每字节两位大写十六进制，共 112 位
  OK cal=FFFFFFFF…FF          <- 擦除后没烧过：照样原样报，PC 解出来是「没有校准值」，不是错误

pt.calw 4F43414C01000400…    <- 112 位十六进制，就是 pt.cal 报的那 56 字节；一行 120 字节，在 256 的命令行上限之内
  OK calw words=2 ms=1180    <- 写了几个 32 字节 flash word、擦写读回一共多少毫秒
  ERR calw refused: crc does not match
  ERR calw refused: uid is not this board's
  ERR calw failed: erase err=0x00000100   <- HAL_FLASH_GetError()

pt.list
  OK running=din          <- 每个在跑的一行
  OK running=relay
  OK running=none         <- 一个都没跑时的唯一一行

pt.start din ch=1,3,5 period=200
  OK started din
  ERR no such port "dinn"
  ERR din start refused: ch="1,9" must be channels 1..8 separated by commas
  ERR din start refused: period="abc" is not a number

pt.set din ch=2,4
  OK set din
  ERR din is not running

pt.stop din  /  pt.stop all
  OK stopped din
  OK stopped all

pt.start rs232 baud=19200        <- 控制口要换波特率的命令，应答末尾多一个 line=
  OK started rs232 line=19200    <- 这一行还是旧波特率；发完板子才切，PC 读到它再切
pt.stop rs232
  OK stopped rs232 line=115200   <- 这一行还是 19200；发完两边切回
  !line t=48213 baud=115200 reverted=1   <- 切换后 3 s 没收到任何字节，板子自己切回

pt.run match ms=3000
  MATCH_TEST: listening on RS485 at 115200 and CAN at 500000 for 3000 ms
  OK match busy=0 ms=3000 baud=115200 bps=500000 rs485=2 rs485_ok=1 rs485_bytes=72 rs485_junk=0 can=4 can_ok=1 can_frames=9 can_junk=0 can_lec=7
  OK match busy=1                <- RS485 或 CAN 会话在跑

pt.run
  OK run=sd.probe         detect pin, card identification, capacity and class
  …共 24 行，一个目标一行

（未知命令）
  ERR unknown command "pt.foo"
```

**`pt.cal` 只报原始字节，判读全在 PC**：一行 119 字节，在 192 字节的应答行上限之内；地址和长度取自 `$BOOT/IAPServer/calib_area.h`，字段布局见 [SECTOR-15.md](../M1/SECTOR-15.md)「校准值区的格式」。原样报是为了格式只归 `calib_area.h` 一处，固件里不多一份解析（[决策 102](../../tables/DECISIONS.md)）。PC 侧（`ptproto.ParseCal`）：magic 不对是「没有校准值」，照常返回、不算错误；CRC 或版本不对返回 `calarea.ErrCorrupt`，和应答格式不对分得开。

**`pt.calw` 只发 56 字节**：校准值区其余字节按格式就是 `0xFF`，所以一行装得下、不用分段；PC 侧 `ptproto.CalWriteCommand` 发之前查镜像是 8 KiB、56 字节以后全是 `0xFF`、记录解得开（[决策 142](../../tables/DECISIONS.md)）。固件照 `calib_area.h` 的结构体查 magic、版本、路数、CRC 和本机 UID，不对就拒，不碰 flash。**能擦写的只有扇区 15**：擦除的扇区号写死（bank 2 扇区 7），每次写 flash word 前查地址在 `CALIB_AREA_ADDR` 起的 128 KiB 以内，别的地址一律拒（`$BOOT/TestCase/porttool/porttool_calw.c`）。扇区 15 里校准值区以外的东西（根区、metadata）原样写回；擦完到写完之间掉电或出错，它们只剩 RAM 里那一份。

**`OK info=<port> k=v …`**：`pt.caps` 里只读的硬件事实，不是参数，`pt.set` 改不了，计入表头的 `lines=`。现在只有 `can` 有一行（[决策 87](../../tables/DECISIONS.md)）：`clk=` 内核时钟源（`HSE` / `PLL1Q` / `PLL2Q`，读 RCC 当时的选择）、`clk_hz=`、当前 `baud=` 对应的位时序 `presc=` `seg1=` `seg2=` `sjw=`、每位的 tq 数 `tq=`（1 + seg1 + seg2），以及按这些算出来的实际位速率 `bps=`（`clk_hz / (presc × tq)`；时钟不是 HSE 时 `clk_hz=0`、`bps=0`，位时序表只对 HSE 成立）。

面板：CAN 卡片会话那段的配置区底下一行只读文字（数据是 `/api/state` 每个端口的 `info`），实际位速率和当前波特率不等时标黄；时钟不是 HSE 时不摆那串 0，改说「位时序表只对外部晶振成立」。


## A.5 响应什么 —— 采样帧的字段

```text
!<port> t=<ms> <字段…>
```

`t` 是 `HAL_GetTick()`，板子开机以来的毫秒数，**会在 49.7 天回绕**。生成在 `$BOOT/TestCase/porttool/porttool.c` 的 `PortTool_Frame()`，整帧上限 192 字节。

### `!din`

```text
!din t=48213 seq=3 rx=2 miss=0 v=0x16 ch1=0 ch3=1 ch5=1
```

| 字段 | 含义 |
|---|---|
| `v` | **八位全量位域**，端子序 bit0 = DI1 … bit7 = DI8。**无论选了哪几路都是全的** |
| `ch<n>` | 只有 `ch=` 选中的那几路，值 0/1，和 `v` 对应位一致 |

`mode=quad`（八个脚当四个编码器，第 n 组是 DI(2n−1)、DI(2n)）时不报 `ch<n>`，改报：

```text
!din t=48213 seq=3 rx=2 miss=0 v=0x00 mode=quad g1=400 d1=1 g2=400 d2=1 g3=400 d3=1 g4=400 d4=1 err=0 moved=0xFF
```

| 字段 | 含义 |
|---|---|
| `g<n>` / `d<n>` | 第 n 组的带符号计数和最后一次的方向；会话开始清零 |
| `err` | 两相同时变的次数，四组合计：采样跟不上或缺一相时涨 |
| `moved` | 会话开始以来变过电平的脚，位域同 `v`。不报每个脚的跳变次数：八个计数放进一帧会超过 192 字节（决策 107） |

### `!relay`

```text
!relay t=48213 seq=3 rx=2 miss=0 mode=cycle ch1=1 n1=12 ch2=0 n2=12 done=0
```

| 字段 | 含义 |
|---|---|
| `mode` | `hold` 或 `cycle` |
| `ch<n>` | 选中的那几路，**每路这一刻命令的电平**（`on=1:1,2:0` 设，和 dout 的 `duty=` 共用 `ch:值` 解析器） |
| `n<n>` | 只在 `mode=cycle`：这一路已完成的开合次数（吸合一次再断开一次算一次），会话开始清零 |
| `done` | 只在 `mode=cycle`：选中的每一路都跑满 `count` 时为 1，之后不再翻转（决策 123） |

`mode=cycle` 下任何一路翻转就发一帧，会话开始时也发一帧；`mode=hold` 每秒一帧。

> ⚠️ **没有单独的 `level=` 字段**：六路各自独立，一个数只在它们恰好一致时才对，其余时候是静默的错（[DECISIONS.md 第 12 条](../../tables/DECISIONS.md)）。

> ⚠️ **`!relay` 报的是「驱动成什么」，不是「触点真的动了没有」** —— 继电器是 HF41F 干接点，板上没有回读。要证明触点动作必须在触点上接负载、看负载的反馈（[决策 130](../../tables/DECISIONS.md)），见 [B.2](#b2-relay--继电器输出会话-)。

### 每一帧都带的回环三个字段

```text
!<port> t=<ms> seq=<n> rx=<n> miss=<n> <该端口自己的字段…>
```

| 字段 | 含义 | 上位机拿它干什么 |
|---|---|---|
| `seq` | 本帧发出的数 | 显示计数 |
| `rx` | 板子最近一次**真正收回来**的数 | `seq - rx` 恒为 1 就是闭环正常 |
| `miss` | 连续没等到有效回复的拍数 | 一直涨 = 回程断了 |

**上位机每收到一帧就回一次 `pt.echo <port> <seq>`**（`loop=ctrl` 的端口），板子在收回来的数上加一继续。

⚠️ **三条容易读错的**：

1. **没回复时 `seq` 不动。**只有 `miss` 涨。一个还在往上爬的 `seq` 会让断掉的回环看起来是活的，所以宁可让它停住。
2. **过期回复算 miss，不算闭合。**收回来的数和当前 `seq` 不相等，说明它回答的是更早那一帧。
3. **第一帧的 `miss` 是 0。**那一拍上位机还没机会回复，判它 miss 会让每个健康的回环都从 1 起步。

⚠️ **`loop=ctrl` 的端口，这三个数不是该端口的判据。**它们只说明控制口和循环还活着。DI 的判据永远是 `v=` 位域，AOUT 的判据永远是端子上的电流。面板必须把它们和读数分区显示（[DECISIONS.md 第 9 条](../../tables/DECISIONS.md)）。

### `!dout`

```text
!dout t=51200 seq=3 rx=2 miss=0 mode=hold res=8 tick=256000 ch1=51 ch5=191
```

| 字段 | 含义 |
|---|---|
| `mode` | `hold`、`blink` 或 `quad`；选中的几路模式不同时逐路写，如 `mode=1:hold,3:blink`（决策 206） |
| `res` | 占空比的位数，八路共用（[DECISIONS.md 第 101 条](../../tables/DECISIONS.md)） |
| `tick` | 八路共用的中断率，Hz，= 最快那一路的 `freq` × 2^res。每路实际落到的频率在 `caps` 的 `freq=` 里。`caps` 的 `freq=` 八路都列、不只列勾选的：面板按这一行填每一路，缺一路就成了 `freq=0`，低于下限（`$BOOT/TestCase/porttool/porttool_dout.c:433-436`） |
| `ch<n>` | 选中那几路**此刻正在驱动的占空比**，原始计数 0..2^res−1。翻转的那几路在暗半周期里这里是 0，不是设定值 —— 帧要说的是引脚上现在是什么 |

`mode=quad`（给被测板 DI 送正交脉冲，决策 107）的帧不带 `res`、`tick`、`ch<n>`：

```text
!dout t=51200 seq=3 rx=2 miss=0 mode=quad cycles=100 sent=400 done=1
```

| 字段 | 含义 |
|---|---|
| `cycles` | 要送的圈数 |
| `sent` | 每组已送出的边沿数，一圈 4 个；四组同步，所以只报一个 |
| `done` | 1 = 送完了，八路都已拉低；送完的那一刻立刻发一帧，不等周期 |

### `!ain`

```text
!ain t=48213 seq=1 rx=0 miss=0 vdda=3287 ok=1 ch1=21850/2071 ch2=530/50
```

| 字段 | 含义 |
|---|---|
| `vdda` | 用 VREFINT 量出来的 **VREF+**，毫伏（字段名是历史叫法）。片内基准时就是 VREFBUF 的输出，约 2493 |
| `ok` | **1 = VREF+ 量到了且落在 2000–3600 mV**。`ok=0` 时这一帧所有读数都没有意义 |
| `ch<n>` | `原始码/引脚毫伏`。**是 MCU 引脚上的值，不是端子上的值** |

⚠️ **端子换算不在固件里算**，因为它取决于板子焊成了哪个档位 —— 那是一次性的焊接选择，固件读不回来。上位机做换算，并且要说清自己假设的是哪个档。

⚠️ **`ok=0` 时读数照样报。**藏起来的话就没有东西可诊断了 —— 而板上没有基准芯片，VREFBUF 没使能时 ADC 会返回 `0x8000` 这类**看起来完全像真数据**的值。所以判据是 `ok`，不是读数本身。

### `!aout`

```text
!aout t=48213 seq=1 rx=0 miss=0 ch1=500/488/4883 ch2=1500/1465/14648
```

| 字段 | 含义 |
|---|---|
| `ch<n>` | `请求值/量化后的值/预期微安`。三个都报：只报请求会藏掉几毫伏的量化误差，只报量化值会让面板看起来没理会输入 |

⚠️ **微安那个数是「应该是多少」，不是测量值** —— 板上没有任何通道能读回那个电流。**万用表串在回路里才是唯一的判据**，这个端口存在的意义就在这里。

⚠️ **它只在跳线 JP3/JP4 开路时成立。**闭合的话 VREF 经 40k2 灌进 XTR111 的求和节点，输出变成 4–20 mA live-zero（DAC 设 0 时已有约 4.85 mA）。那也是固件读不回来的焊接选择，所以这个数假设开路。

### `!temp`

```text
!temp t=48213 seq=1 rx=0 miss=0 vdda=3287 ok=1 ch1=738/238 ch2=751/251
```

| 字段 | 含义 |
|---|---|
| `ch<n>` | `毫伏/十分之一摄氏度`。用十分之一度而不是整度，是为了让缓慢漂移看得见，同时不让浮点数上串口 |

板上两个 LM50：ch1 在短路保护上，ch2 在高侧开关上。**它们不是端子**，接不了外部东西 —— 值得看的是 DO 驱动带载发热，所以它是独立会话而不是 dout 上的一个字段：正好在别的端口被大力驱动时最该看它。

## A.6 两条铁律

从现有代码那条「不许假通过」来的，上位机必须跟着守：

1. **参数给了但写错，拒绝启动，并把原因说清楚** —— 不静默沿用旧值。沿用了就是在读别的引脚，而面板上看不出来（`$BOOT/TestCase/porttool/porttool_din.c:76-77` 的注释就是这条）。上位机**必须原样显示 ERR 文本**，不要归纳成「启动失败」。
2. **`!` 帧永远带完整位域** —— 一条采样自己就说得清来自哪个脚，不依赖上位机记得当初选了什么。

## A.7 一次完整会话的时序

```mermaid
sequenceDiagram
    autonumber
    participant U as 操作者
    participant PC as 上位机 (Go)
    participant FW as 固件 (PortTool)
    participant HW as 端口硬件

    Note over FW: 上电，打 banner，进命令循环
    FW-->>PC: === port tool <版本> ===

    rect rgb(232, 240, 254)
    Note over PC,FW: ① 握手：先问能力，再渲染界面
    U->>PC: 打开页面
    PC->>FW: pt.caps
    FW-->>PC: OK porttool=<版本> ports=… lines=<n> hold=1 led=1
    FW-->>PC: OK port=din … channels=8 … running=0
    FW-->>PC: …（恰好 n 行）
    PC->>FW: pt.id
    FW-->>PC: OK uid=… porttool=<版本> rx_errors=0 rx_dropped=0
    Note over PC: 按 caps 渲染卡片<br/>固件没报的端口不显示
    end

    rect rgb(230, 244, 234)
    Note over PC,FW: ② 会话：启动 → 周期推送 → 热改参数
    U->>PC: 勾 DI1/DI3/DI5，周期 200ms，点启动
    PC->>FW: pt.start din ch=1,3,5 period=200
    alt 参数合法
        FW->>HW: PortDin_Init 配八路为高阻输入
        FW-->>PC: OK started din
        loop 每 period 一次，直到停止
            FW->>HW: PortDin_ReadBits
            HW-->>FW: 八位电平
            FW-->>PC: !din t=48213 seq=3 rx=2 miss=0 v=0x16 ch1=0 ch3=1 ch5=1
            PC->>PC: 更新面板：电平、保持时长、翻转次数
        end
    else 参数写错
        FW-->>PC: ERR din start refused: ch="1,9" must be channels 1..8 …
        Note over PC: 不启动，原因原样显示<br/>绝不静默沿用上次的通道集
    end

    U->>PC: 改成 DI2/DI4
    PC->>FW: pt.set din ch=2,4
    FW-->>PC: OK set din
    Note over FW: 会话不重启，下一帧就是新通道
    end

    Note over U,HW: —— 或者正常收尾 ——
    U->>PC: 结束
    PC->>FW: pt.stop all
    FW->>HW: 继电器全部释放
    FW-->>PC: OK stopped all
```

## A.8 固件主循环

```mermaid
stateDiagram-v2
    [*] --> Banner
    Banner --> Idle : 打印命令提示

    Idle --> Idle : 轮询所有 running 会话的 tick()
    Idle --> Parse : UART4 收到一整行

    Parse --> Reply : pt.caps · pt.id · pt.cal · pt.list
    Parse --> Reply : pt.calw · 擦写扇区 15，阻塞约 1–2 s
    Parse --> Reply : pt.hold · pt.led · pt.echo
    Parse --> Reply : pt.run · 跑完一个目标，会话不停
    Parse --> Start : pt.start
    Parse --> Set : pt.set
    Parse --> Stop : pt.stop
    Parse --> Reply : 其他 · ERR unknown command

    Start --> Refuse : 参数非法
    Start --> Running : 惰性初始化外设
    Refuse --> Idle : ERR start refused 带原因
    Running --> Idle : OK started

    Set --> Idle : OK set 或 ERR
    Stop --> Idle : 释放执行器 · OK stopped
    Reply --> Idle
```

**控制口 UART4 用中断收进 512 字节的环形缓冲，不轮询**（`$BOOT/TestCase/porttool/porttool.c` 的 `rx_ring`、`UART4_IRQHandler()`）：`printf` 逐字节阻塞发送，一帧就是上百次阻塞调用，轮询接收在这期间不看线，命令字节就丢了。2026-09-08 轮询时实测：会话开着发 8 条命令，一条应答整条丢、一条被改成 `ppt.id`，`rx_errors` 到 9；会话停着同样 8 条全对。缓冲满了丢最新的字节、不覆盖读了一半的行。

**采样周期下限 50 ms**（`PORTTOOL_PERIOD_MIN_MS`）：115200 ≈ 11.5 KB/s，而 `printf` 是阻塞的，周期太小会把主循环拖死。小于 50 的请求被**静默夹到 50**，不报错 —— 上位机想知道实际周期就读 `pt.caps` 回来的 `period=`。

## A.9 第 6 步的 demo 讲同一套协议

第 6 步板子上跑的不是工装固件，是 `FixtureDemo`（`$PORTTOOL/src/fixturedemo/FixtureDemo/`，用装好的板卡包编，不在客户的例程里，[决策 185](../../tables/DECISIONS.md)）。它只用板卡包 API，所以测到的是用户 app 走的路径（[决策 93](../../tables/DECISIONS.md)）。协议在它里面另有一份实现，是一条跨仓镜像（[ARCHITECTURE.md](../../repo/ARCHITECTURE.md)「跨仓镜像的代码」第 15 条），由 `T4-05` 对两边各跑一遍同一份测试兜住。

同一块板上第 2 步（工装固件）和第 6 步（demo）的读数是否一致，由 `T3-27` 比对，跑法见 [HOW-TO-RUN-TESTS.md](../../engineering/HOW-TO-RUN-TESTS.md)「T3-27」。

控制口仍是 RS232 端子 C05 / C06、115200 8N1：demo 走 `RS232`（USART3），工装固件走 UART4，两者在同一对引脚上（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「app 侧三条通道各走哪个外设」）。core 的系统日志不在这条线上，走 USB 口（`R3-22`）；demo 用 `OPENPLC_SYSTEM_LOG(OFF)` 把它关掉，USB 口只做 USB 测试，日志仍记在 SRAM4，用 `IAPTool log <ip>` 读（用户 2026-10-20）。

**怎么认出 demo**：`pt.caps` 表头和 `pt.id` 多一个 `demo=<例程版本>`，工装固件没有这个键。`porttool=` 是 demo 照着讲的协议版本，`T4-05` 要求它等于工装固件的 `PORTTOOL_VERSION`。

**跑哪些项**：完整测试（功能 / 老化 / 用户级）要跑的每一项 demo 都跑得了（[决策 127](../../tables/DECISIONS.md)）；`T4-05` 拿测试项目录里用户级的每一项、按判据方案的步骤对 demo 的主机版跑一遍，查判据要的字段都在（执行器自己算的速率 `down_kbps` / `up_kbps` / `write_mbps` / `read_mbps` 不算，它们在 `ptseq.RateFields` 里，板子只报原始计数或 `write_ms` / `verify_ms`，速率由 `ptseq` 事后算，[决策 255](../../tables/DECISIONS.md)）。用户级没有的项（编码器计数、复位原因、LED、RS485 引脚自检、SD 文件传递）demo 没有。KNX 的 `knx.ext`（和 PC 互发 TP 报文）现在也是用户级（[决策 257](../../tables/DECISIONS.md)），demo 用板卡包的 `OpenPLC_KNX` API 实现，见下表 `knx` 行。

| 命令 | demo |
|---|---|
| `pt.caps` `pt.id` `pt.cal` `pt.list` `pt.start` `pt.set` `pt.stop` `pt.echo` `pt.hold` `pt.led` `pt.run` | 有，应答和拒绝的原文与工装固件一致（拒收原因都在 95 个字符以内：工装固件的缓冲是 96 字节） |
| `pt.run` 的目标 | `eth.link`、`sd.probe`、`sd.integrity`、`sd.speed`、`sdram.probe`、`sdram.sweep`；别的回 `ERR no such run target` |

`pt.id` 没有 `rx_errors=` / `rx_dropped=`：`RS232` 不报接收错误。`pt.cal` 照工装固件回扇区 15 校准值区的原始字节。`pt.calw` demo 没有，回 `ERR unknown command`：烧校准值只在研发测试，第 6 步不烧（[决策 142](../../tables/DECISIONS.md)）。`pt.age`（0.18.10 加的老化任务，C.3.9）demo 也没有，同样回 `ERR unknown command`：老化跑的是工装固件，不是 demo。

| 端口 | demo 收的参数 | 和工装固件不同的地方 |
|---|---|---|
| `din` | `ch` `period` | 没有 `mode=quad`（编码器计数只在研发测试）；帧里照样带 `mode=level` |
| `dout` | `ch` `mode` `res` `duty` `freq` `period` | 没有 `mode=quad` / `cycles`（只有标准机送正交脉冲用，决策 107）。PWM 经板卡包的 `analogWrite`：`res`（1..16 位）和 `freq` 都是全八路共用一个值（板卡包的 `analogWriteResolution` / `analogWriteFrequency` 是全局设定），工装固件是每路各一个；`duty` 收 0..2^res−1 的原始计数（这样 `duty=128 mode=hold` 能跑，`dout.square` 用）。DO1/DO5 这样的一对共用一个定时器通道，给一路设 PWM 会把另一路关掉（见例程 `DO_PWM`）。帧里没有 `tick`（共享中断率），`freq` 只在 `pt.caps` 里 |
| `relay` | `ch` `mode` `on` `close` `open` `count` | 无 |
| `ain` | `ch` `period` | 原始码按 16 位读（和工装固件同一刻度，面板的换算照用），读完 ADC 回 12 位。多 `cal=`（校准值状态）和 `ai1_mv=` / `ai2_ua=`：经 `openplcReadAI1_mV` / `openplcReadAI2_mA` 套用扇区 15 校准值后的端子值，只记录 |
| `aout` | `ch` `mv` `period` | `mv=` 同义（DAC 引脚毫伏）：demo 把它折成标称电流、按板上校准值正算一遍交给 `openplcWriteAO_mA`，API 反算回同一个 DAC 值，所以端子上和工装固件一样，走的是用户 app 的路径。正算后超出 0–20 mA 的被 API 夹住（`mv=0` 遇到负的偏移时 DAC 不是 0）。多 `cal=` |
| `temp` | `ch` `period` | 无 |
| `rs232` | `baud` `period` | 无：切控制口波特率的做法同 B.7（决策 104），`rxlines=` 是 demo 收到的命令行数 |
| `rs485` | `baud` `period` | 帧里没有 `overrun`：板卡包的串口中断自己清掉溢出标志，sketch 数不到；判据「无溢出」带 `if_present`，只在帧里有这个字段时判，所以只判工装固件 |
| `can` | `baud` `mode` `period` | `mode` 只有 `normal`、`echo`；没有 `info=` 行 |
| `eth` | `mode` `port` `ip` `period` | `mode` 只有 `echo`、`mirror`（没有 `sink` / `source`，所以 `eth.xfer` 的上下行两步不跑，只跑回送，C.3.6「一项跑哪几步」）；`ip=` 同工装固件（`dhcp` 或固定地址，网关 .1）。`eth.link` 经板卡包 `OpenPLC_Net` 的 `ETH_PHY_IO_ReadReg` 读 PHY，网络此时已由 core 起好。`!eth` 帧带 `loop_hz`、`eth_wait_max_us`（[决策 254](../../tables/DECISIONS.md)：超循环每秒遍数、一遍最久离开以太网的时间）：demo 数自己的 `fx_poll` 遍数，毫秒分辨率，不是工装固件的微秒 |
| `usb` | `mode` `period` | `mode` 只有 `echo`、`mirror`、`info`（没有 `sink` / `source`，`usb.xfer` 的上下行两步不跑） |
| `sd` | `period` | `sd.probe` 经 `OpenPLC_SD` 的 `Sd2Card` 识别卡，没有 `err=`：板卡包不给 SDMMC 的错误码。`sd.integrity` / `sd.speed` 用 `SD.begin()` 挂卡、FatFs 读写；`SD.begin()` 不成功时 `fresult=-1`（板卡包不给挂载的 FRESULT） |
| `sdram` | — | 和工装固件一样是保持会话（`kind=session`，`wait`、`period`，帧字段和拒收原文相同），另带 `pt.run` 的 `sdram.probe`、`sdram.sweep`，都经 `OpenPLC_SDRAM`：板卡包自己配 SDRAM 刷新，保持会话测的就是它（[决策 184](../../tables/DECISIONS.md)）。`ready=` 是 `SDRAM.begin()` 的结果，它自带一遍读回，所以数据线、地址线坏时多半报 `ready=0`，不是 `ready=1 databus=0` |
| `knx` | `mode` `period` `ga` `src` `val` | 只有 `mode=frames`（和 PC 互发 TP 报文，`knx.ext`，[决策 257](../../tables/DECISIONS.md)）：经板卡包 `OpenPLC_KNX` 的 `KNX.onBusFrame` / `KNX.sendGroupWrite` 收发 GroupValueWrite，`pt.set knx tx=<ga>:<v>`（或 `:x<十六进制八位组>`）发一帧，收到的报文作 `!knx.rx … crc=raw raw=<点分十六进制>` 上报（板卡包已校验过校验字节，只有 raw 一种，没有工装固件的 `inv=`）。没有 `mode=loopback` / `listen`；`!knx` 帧也没有工装固件的位引擎统计（`bus` `vcc` `ok` `idle` `pulses` `dropped` `chars` `bad` `mismatch` `w_avg` `d_avg` `quiet_ms` `crc_raw` `crc_inv` `crc_bad` `acks` `ack_other` `partial`），只带 `rx_frames` `tx_frames`。KNX 是只记录的诊断口（[决策 9](../../tables/DECISIONS.md)），不算端口结论。工装固件 `mode=frames` 的 `!knx` 帧原来超过 `PORTTOOL_REPLY_MAX`（192），已拆成 `!knx` + `!knx.sum` 两行（TODO #137）；但 demo 这边的 `!knx` 只有 `rx_frames` `tx_frames`、没有工装的位引擎统计，逐字段仍对不上，所以 `T4-05` 还是不逐字段比对 knx 帧（`noFrameParity` 里留着 `knx`，2026-12-15 试过去掉会 `FAIL`），改由 `knx.ext` 项对两块板各跑一遍兜住 |

---
---

# B 分 —— 每个端口怎么测

图例：**✅ 会话**（`pt.start`，可并存可启停） · **🎯 一次性动作**（`pt.run`） · **⬜ 未实现**

**通用前置**（每一项都成立，下面不重复）：`PORTTOOL_ENABLE=1` 的镜像，ST-Link 烧进去，USB-RS232 适配器接端子 **C05(TxD) / C06(RxD) / C02(GND)**，115200 8N1。见 [C.2](#c2-物理连接一条串口两种行)。

## B.1 `din` —— 数字输入（会话 ✅）

Klemmblock D，Upper Deck。代码 porttool_din.c（`$BOOT/TestCase/porttool/porttool_din.c`） + port_din.c（`$BOOT/TestCase/common/port_din.c`）。

| | |
|---|---|
| **测什么** | 八路数字输入的**电平**、**保持时长**、**翻转次数**。前级是 LM339 比较器 + 分压，耐 24 V 现场电平 |
| **端子 / 引脚** | D02–D09 → `PC6 PB5 PB6 PB7 PH10 PH11 PI5 PI6`（bit0 = DI1 起算） |
| **怎么接** | 要么不接（验高阻输入本身），要么把 24 V 现场信号接上。也可以**从 DO 引一根 8 芯线过来**（DO 输出 24 V，DI 耐 24 V，一根线覆盖 16 个通道）。⚠️ 未接线时读 0 还是读 1 取决于有没有接 24 V，两种都不是故障，见 [HARDWARE-FACTS.md「Digital In 八路」](../../hardware/HARDWARE-FACTS.md) |
| **敲什么** | `pt.start din ch=1,3,5 period=200`<br/>参数：`ch=` 1..8 逗号分隔（默认全 8 路）、`mode=level|quad`（默认 level）、`period=` 毫秒（默认 200，下限 50）<br/>热改：`pt.set din ch=2,4`　停：`pt.stop din` |
| **看到什么算过** | `!din` 帧的 `v=` 位域跟着外部驱动变；DI\<n\> 拉高时对应 bit 为 1，拉低为 0，**和实际驱动逐位一致** |
| **坑** | ⚠️ MCU 侧有外部 10k 上拉，固件配 `GPIO_NOPULL`，**不开内部上拉**。<br/>⚠️ **「恒读 0」和「恒读 1」是两个不同故障**（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「Digital In 八路」）：恒 0 = 有 24 V 但那一路没接线；恒 1 = **整个 24 V / 模拟供电没上来**。上位机必须分开报，不能都说成「低电平」 |

**同一组引脚上的编码器计数**：`mode=quad` 把八个脚当四个编码器（第 n 组是 DI(2n−1)、DI(2n)），主循环里软件采样解码，不是定时器编码器模式（`porttool_din.c`）；帧字段见 A.5。测试时由标准机的 `dout mode=quad` 送脉冲（B.6、C.3.6「DI 编码器计数」）。

## B.2 `relay` —— 继电器输出（会话 ✅）

Klemmblock B，Lower Deck。代码 porttool_relay.c（`$BOOT/TestCase/porttool/porttool_relay.c`） + relay.c（`$BOOT/Core/Src/relay.c`）。

| | |
|---|---|
| **测什么** | 六路继电器的**吸合 / 释放**，以及**按次数开合**：每路自己的吸合时长、断开时长、总次数，板子计时、计数、跑满自己停（决策 123） |
| **端子 / 引脚** | B01–B12 → `PI8 PI10 PI11 PG7 PG3 PD3`（HF41F 干接点） |
| **怎么接** | 判「驱动到了」：量 MCU 引脚或 Lower Deck T2–T7 的栅极。<br/>判「触点真的动了」：某一路触点串电压源 + 限流电阻，探头量电阻两端（触点是干接点，直接量看不到任何变化）。<br/>工装完整测试：被测板 DOn → RYn 触点 → 标准机 DIn（n = 1–6，[决策 133](../../tables/DECISIONS.md)），DO 给电压源、标准机 DI 读负载反馈，见 C.3.6「DO、继电器一条链」。<br/>⚠️ **必须接 24 V**：线圈的 5 V 由 24 V 降下来，只靠 ST-Link 供电时哪一路都吸不动 |
| **敲什么** | 保持某个电平：`pt.start relay ch=1,2 mode=hold on=1`<br/>按次数开合：`pt.start relay ch=1,2 mode=cycle close=1:2000,2:1500 open=3000 count=1:50,2:120` |
| **参数** | `ch=` 1..6（默认全 6 路）、`mode=hold` 或 `cycle`（默认 hold）、`on=0` 或 `1`（hold 时的电平，默认 0）；`close=` 吸合保持、`open=` 断开保持，毫秒，下限 1000（手册没给最高动作频率，见 [HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「继电器 RY1–RY6」）；`count=` 总开合次数 1..1000000。这三个参数可一个值管全部选中的路，也可 `ch:值` 每路各给 |
| **caps** | `pt.caps` 的 `vals=relay`：选中各路这三项相同时各报一个值，不同时三项都不报（六路各不相同放不进 192 字节的应答行） |
| **看到什么算过** | `mode=cycle` 下每路从断开开始：断开保持 `open` → 吸合 → 吸合保持 `close` → 断开，`n<n>` 加 1；跑满 `count` 的那一路停在断开，全部跑满时帧里 `done=1`。串了负载的那一路，探头上电压跟着翻<br/>运行中 `pt.set`：改 `mode` 或 `ch` 时从断开、计数清零重新开始；只改 `close` / `open` / `count` 时当场生效、计数不清 |
| **坑** | ⚠️ **`!relay` 只报驱动意图，不报触点状态** —— 板上没有回读通道。<br/>⚠️ **`pt.start` 会先把六路全部释放再驱动选中的**（`relay_release_all()` 后 `relay_drive()`），所以重启会话 = 未选中的路必定回到释放态。<br/>⚠️ 判据是触点上负载反馈的实际开合次数，`n` 不算（[决策 130](../../tables/DECISIONS.md)）：研发里人数，工装测试里标准机 DI 数（[决策 133](../../tables/DECISIONS.md)） |

## B.7 `rs232` —— 和上位机收发，可选波特率（会话 ✅）

Klemmblock C。代码 porttool_rs232.c（`$BOOT/TestCase/porttool/porttool_rs232.c`）。

| | |
|---|---|
| **测什么** | 端子 C05/C06 这条通道**持续**双向通 —— 不是开机时通一次 |
| **端子 / 引脚** | C05 TXD / C06 RXD → `PC10 · PC11`，`PB10` = MAX3221 EN |
| **怎么接** | 就是工装自己那条线，GND 接 C02 / C11 / C12 |
| **敲什么** | `pt.start rs232 baud=19200 period=3000`。`baud=` 只收 9600 / 19200 / 38400 / 57600 / 115200 / 230400（默认 115200 = 不切）；230400 能不能用看 USB-232 转换器（收发器 MAX3221 约 250 kbps，转换器未选型）。决策 104 |
| **怎么切** | 板子先用旧波特率回 `OK started rs232 line=<新>`，发完再切；PC 读到 `line=` 跟着切。切过去以后，**板子收到第一个字节之前不发任何帧**（PC 还没跟上时发的帧只会是乱码）。`pt.stop rs232` / `pt.stop all` 回 `line=115200`，发完两边切回。⚠️ 切换期间**任何收到的字节都算 PC 还在**：PC 每 0.5 s 发一个空行（`ptboard` 自动做），板子 3 s 一个字节都没收到就自己切回 115200 并报 `!line … reverted=1` —— 不这样 PC 一死，板子就停在一个没人知道的波特率上 |
| **看到什么算过** | 在选定波特率下，`!rs232` 帧的 `seq − rx` 恒为 1、`miss` 保持 0。`rxlines=` 跟着涨说明接收方向一直在过真流量；帧里 `baud=` 报当时线上的波特率 |
| **坑** | ⚠️ **`loop=self`，不是 `loop=ctrl`。**回环确实走控制口，但对这个端口来说那正是重点：字节双向穿过端子、MAX3221 和 PC10/PC11。**别的端口那个计数器只说明控制口活着；这里它就是判据。** |

## B.8 `rs485` —— RS485 链路回环（会话 ✅）

Klemmblock C。代码 porttool_rs485.c（`$BOOT/TestCase/porttool/porttool_rs485.c`） + port_rs485.c（`$BOOT/TestCase/common/port_rs485.c`）。

**这是第一个真正的 `loop=link`** —— 回环走被测的那对差分线，所以这个计数器是**那对线的判据**，不像 `loop=ctrl` 只说明控制口活着。

| | |
|---|---|
| **测什么** | A/B 差分对双向通：板子发一个数，从**同一对线**上收回来，在此基础上累加 |
| **端子 / 引脚** | C10 / C11 (A/B) → `PD5 TX · PD6 RX · PD4 DIR`，USART2 |
| **怎么接** | **必须有对端。**USB-RS485 适配器 A 接 **A10**（J11-3）、B 接 **A11**（J11-2）。对端把收到的那行原样送回去 —— 上位机的链路应答器 |
| **敲什么** | `pt.start rs485 baud=115200 period=3000`。`baud=` 只收 9600 / 19200 / 38400 / 57600 / 115200 |
| **看到什么算过** | `!rs485` 的 `seq − rx` 恒为 1、`miss` 保持 0。`junk=` 保持 0（有数说明线上有东西但不是应答） |
| **坑** | ⚠️ **`pt.echo` 对这个端口是被拒绝的**（`ERR rs485 takes its echo on its own link, not on this one`）。在控制口上答它会让计数器在这对线已经死掉时照样往上涨 —— 那是这套工装绝不允许的假通过。<br/>⚠️ **半双工，而且是一条网络**：`PD4` 同时驱动 /RE 和 DE，发送时接收器是关的，**板子听不到自己**。没有对端就永远闭合不了 —— 那是接线不对，不是会话有问题。<br/>⚠️ **状态仍然从控制口上报。**上位机在一个地方读所有端口的状态；用 RS485 汇报 RS485 的健康，恰好在最需要的时候读不到。<br/>⚠️ 同一块硬件还有一个一次性动作 `pt.run rs485.pins`（PD4 / PD5 引脚自检，A.3），`pt.caps` 的会话行带 `runs=rs485.pins` |
| **坑 · 收窗口** | ⚠️ **发完在 tick 里限时 20 ms 收应答，`printf` 不能落在收窗口里**（`porttool_rs485.c:33`、`:192-204`）：115200 下一个字节 87 µs，USART2 不开 FIFO 只存一个字节，打一帧的 `printf` 要 10 ms 以上，应答的第二个字节就溢出了。2026-09-09 三种波特率 265 个周期只闭合一次，线是好的 |
| **坑 · 读寄存器** | ⚠️ **接收直接读寄存器，先清错误标志再取字节**（`port_rs485.c:91-118`）：`HAL_UART_Receive` 溢出后不清 ORE，之后每次都报错。2026-09-09 一次 stop / start 后 `rxbytes=0` 一直到复位，对端明明在回 |
| **坑 · 每次重配** | ⚠️ **每次 `pt.start` 都重新初始化 USART2，不只第一次**（`porttool_rs485.c:91-98`）：`pt.run rs485.pins` 把 PD4 / PD5 切成 GPIO 去读，不重配复用的话会话照报发出、计数永不闭合，看起来像接线坏了（2026-09-14）。重配只要几微秒 |

## B.4 模拟量 —— 三个会话 ✅

Klemmblock D，Upper Deck 与板载。三个会话：`ain`（porttool_ain.c（`$BOOT/TestCase/porttool/porttool_ain.c`））、`aout`（porttool_aout.c（`$BOOT/TestCase/porttool/porttool_aout.c`））、`temp`（porttool_temp.c（`$BOOT/TestCase/porttool/porttool_temp.c`）），共用层是 `TestCase/common/port_adc.c` / `port_dac.c` / `port_vref.c`。

**敲什么**：`pt.start ain period=500` · `pt.start aout ch=1,2 mv=1:500,2:1500` · `pt.start temp period=1000`。

⚠️ **三个都在启动时先过 VREFBUF 这道闸**：使能不了就**拒绝启动**，而不是启动后报一堆看起来像真数据的数。帧格式与各自的坑见 [A.5](#a5-响应什么--采样帧的字段)。

| 端口 | 端子 | 引脚 | 测什么 | 换算 |
|---|---|---|---|---|
| Analog IN 1 | D12 | `PC3_C · ADC3_INP1` | 原始码 + 引脚 mV，**电压档** | 端子 V = 引脚 mV × 4.0089 |
| Analog IN 2 | D13 | `PA6 · ADC1_INP3` | 原始码 + 引脚 mV，**电流档** | 端子 µA = 引脚 mV × 1000 / 124 |
| Analog OUT 1 | D14 | `PA4 · DAC1_OUT1` | 设定电流 | `Iout = Vin × 10 / 1024`；设 500 / 1500 mV 应读到 **4.883 / 14.648 mA** |
| Analog OUT 2 | D15 | `PA5 · DAC1_OUT2` | 同上 | 同上 |
| AOUT 故障反馈 | — | `PI4 / PE3` | XTR111 开路 / 过载报警 | — |
| 板载温度 ×2 | — | `PA0 · ADC1_CH16`（短路保护）<br/>`PA3 · ADC1_CH15`（高侧开关） | LM50 | `T = (mV − 500) / 10`，合理带 −25…+100 °C |

### 外部基准（[决策 158](../../tables/DECISIONS.md)）

`pt.run vref src=ext` 让 VREFBUF 进高阻，VREF+（Bridge `TP3`）交给外部接入，用来对比片内基准和外部基准下的噪声；接线由人做。切换顺序避开 VREFBUF 把 VREF+ 下拉的状态：去外部先置 `HIZ` 再清 `ENVR`，回内部一次写 `ENVR=1 HIZ=0`。

| 规矩 | 为什么 |
|---|---|
| **先选外部，再接线；切回内部前先断开外部基准** | VREFBUF 开着时外部电压会和它顶在一起 |
| 外部基准时 `PortVref_Enable()` 不碰 VREFBUF | 同上 |
| 切换后重量 VREF+，固件的 ADC 毫伏和 DAC 码值都按实测值换算；面板「换算后」不跟（C.3.6「AI 换算」） | 外部基准不一定正好 2.5 V |
| 外部电压要在 2.0 V 到 VDDA 之间 | DS12110 表 87；低于 2.0 V 时 `ok=0`，模拟会话拒绝启动 |
| 板子复位回到片内基准 | 选择不存 flash；面板重连后自己重发一次（C.3.6「AI / AO 卡片」） |
| AO 跟着换：DAC 满量程和 4–20 mA 偏置都挂在这条 VREF 网上，面板的 AO 换算仍按 2.5 V | 只改了 AI 换算，AO 的公式没跟实测值 |

**怎么接**：可调电压源接 Analog In 1（J3-4）或 In 2（J4-1），地接 Analog GND（J4-4 / J4-5）；电流表串在 Analog Out → 表 → Analog GND 的回路里。

### 模拟量启动前必须先过这道闸

```mermaid
flowchart TD
    A[pt.start ain 或 aout] --> V{VREFBUF 已使能?}
    V -->|否| VE["PortVref_Enable<br/>scale 0，等 VRR 再稳定 20ms"]
    V -->|是| D
    VE --> D{"VDDA 在 2000–3600 mV?"}
    D -->|否| REF["拒绝启动<br/>ERR VREF+ 崩了<br/>所有读数无意义"]
    D -->|是| J{"这一路 AI 登记的档位?"}
    J -->|"电压 / 电流"| OK["按档位换算、照常判"]
    J -->|"没登记过"| DEF["按默认档位<br/>AI1 / AO1 电压、AI2 / AO2 电流"]
    DEF --> OK

    style REF fill:#fce8e6,stroke:#d93025
    style DEF fill:#fef7e0,stroke:#f9ab00
    style OK fill:#e6f4ea,stroke:#34a853
```

> ⚠️ **四个会静默毁掉判据的坑**（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「模拟量」「模拟输出」「模拟输入前端」三节）：
> 1. **VREFBUF 不使能** → ADC 读出 `0x8000` / `0x4000` 这类**看起来像真数据**的值。板上没有基准芯片
> 2. **模拟跳线 JP1–JP9 出厂全开路** → `PC3_C` 和 `PA6` 彻底悬空，读到的只是悬空脚。**焊上去不可逆**。产线每块板都必须焊，没焊是坏板：读数项照常判（判不过），校准拟合的增益不在 0.5–1.5 就拒存。不从读数推跳线：悬空读数两次测得不一样（[决策 106](../../tables/DECISIONS.md)）
> 3. **`SYSCFG_PMCR.PC3SO` 复位默认闭合** → 数字单元加载该节点，读数差约 16%。模拟采样一律置开
> 4. **AOUT 的电流公式只在 JP3 / JP4 开路时成立** —— 那两个跳线把 VREF 经 40k2 灌进 XTR111 的 VIN 求和节点，闭合后变成 4–20 mA live-zero（DAC 设 0 时已有约 4.85 mA）

## B.6 `dout` —— 数字输出（会话 ✅）

Klemmblock A，Lower Deck。代码 porttool_dout.c（`$BOOT/TestCase/porttool/porttool_dout.c`） + port_dout.c（`$BOOT/TestCase/common/port_dout.c`）。

| | |
|---|---|
| **测什么** | 八路 24 V 输出的**开关**与**各自独立的 PWM 占空比** |
| **端子 / 引脚** | A03–A10 → `PB13 PB0 PH15 PE4 PA8 PA9 PI7 PE5`，前级 U3/U4 两颗 VNQ5160K-E 智能高侧开关，各管四路 |
| **怎么接** | 万用表或示波器量端子。一种省事的接法是一根八芯线把 A03–A10 接到 D02–D09（DO 出 24 V、DI 耐 24 V）。⚠️ **它是工位的夹具选择，不是面板里的用例**（[DECISIONS.md 43](../../tables/DECISIONS.md)）。<br/>工装完整测试：DO1–6 经被测板继电器 RY1–RY6 触点到标准机 DI1–6（[决策 133](../../tables/DECISIONS.md)，C.3.6「DO、继电器一条链」）；DO7、DO8 不经继电器，直接到标准机 DI7、DI8 |
| **敲什么** | 逐路占空比：`pt.start dout ch=1,5 duty=1:51,5:191 freq=1000`（8 位下 20 %、75 %）<br/>全部开：`pt.start dout duty=255`<br/>翻转给 DI 看：`pt.start dout ch=1,2,3,4,5,6,7,8 mode=blink duty=255 period=500`<br/>逐路模式：`pt.start dout ch=1,3 mode=1:hold,3:blink duty=255`（DO1 常开、DO3 翻转，决策 206） |
| **正交脉冲** | 标准机给被测板 DI 送（决策 107）：`pt.start dout mode=quad cycles=100 period=100` —— 八路两两一组（DO1/DO2 … DO7/DO8），四组同时、固定 100 Hz、偶数路先于奇数路 1/4 周期，送够 `cycles` 圈拉低停下；`ch` / `duty` / `freq` 不起作用。一次主循环最多走一个边沿，主循环慢了脉冲变慢，不丢边沿 |
| **参数** | `ch=` 1..8、`mode=hold|blink` 单值或逐路（`quad` 只能单值，决策 206）、`res=` 1..16 位（默认 8，八路共用）、`duty=` 单值或逐路（原始计数 0..2^res−1，满值常通）、`freq=` 1..256000/2^res Hz（默认 1000）、`period=` blink 半周期毫秒（[DECISIONS.md 第 101 条](../../tables/DECISIONS.md)） |
| **看到什么算过** | 端子电压随占空比变；`blink` 下 DI 会话的 `v=` 位域跟着 DO 翻转逐位对应 |
| **坑** | ⚠️ **软件 PWM，不是硬件定时器通道。**八路引脚确实都在定时器通道上，但**两两共用一个比较单元**（DO1/DO5 = TIM1_CH1 及其互补输出、DO2/DO6 = TIM1_CH2、DO3/DO7 = TIM8_CH3、DO4/DO8 = TIM15_CH1），硬件方案只能给 4 个独立占空比。理由见 [DECISIONS.md 第 10 条](../../tables/DECISIONS.md) |
| **坑 · 频率上限** | ⚠️ **中断跑在 TIM7 上**，频率 = 最快一路的 `freq` × 2^res，封顶 256 kHz，所以 `freq` 上限随位数变：8 位 1000 Hz、7 位 2000 Hz、16 位 3 Hz。超了板子拒收，报错里给出该位数下的上限。<br/>⚠️ **改 `res` 不换算 `duty`**：从 8 位改到 10 位，`duty=128` 就从 50 % 变成 12.5 %，要同时给新的 `duty` |
| **坑 · 高侧开关** | ⚠️ **VNQ5160K-E 的 PWM 上限没有数据手册可查**（智能高侧开关，内部有电荷泵和保护逻辑）：`freq` 刻意放开让工程师扫频量出来，**实测结果要补进 [HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)**。 |

## B.9 `eth` / `usb` —— 满速率回送（会话 ✅）

代码 porttool_eth.c / porttool_usb.c（`$BOOT/TestCase/porttool/`），PC 端 `$PORTTOOL/src/ptecho`。两个会话已有的 `echo` / `sink` / `source`（`usb` 另有 `info`）见各自文件头；本节只讲 `mode=mirror`（[决策 98](../../tables/DECISIONS.md)）。

| | |
|---|---|
| **板子做什么** | 收到的每个字节原样、按序送回，不解析。`seq` / `rx` / `miss` 不动（没有板子发的数） |
| **PC 做什么** | 对端（`ptecho`）带序号尽力发定长包，收回来的逐包核对，一次得出三个数：**速率**（送回的字节 / 时间）、**丢包**（发出未回的包）、**延时**（每包往返，最小 / 平均 / 最大）。第一个 `#` 之前收到的字节不核对：那是上一种模式（如 `source` 的 `0x00`）还在路上的残留 |
| **敲什么** | `pt.start eth mode=mirror` · `pt.start usb mode=mirror`；PC 端在同一时刻开始发（面板按命令里的 `mode=` 切，方案步骤按 `params.mode`） |
| **帧** | 沿用各自的帧；`usb` 多一个 `drop=`：板子环形缓冲满了丢掉的字节数（只在 `mirror` 下会涨） |
| **板子丢不丢** | `eth` 不丢：发送缓冲放不下时把收到的数据退给 lwIP，lwIP 稍后重投，TCP 自己限流。`usb` 的 OUT 端点收完立刻重新接收，送回跟不上时只能丢，所以记在 `drop=`；PC 端限制在途字节不超过板子缓冲，正常不会丢 |
| **在途多少** | 回送速率最多是「在途字节 ÷ 往返时间」。`eth` 让 60 KB 在路上，对着工装的 TCP 窗口（44 个包、64240 字节，工装 0.19.0 起）；原来 16 KB 时回送被卡在约 1.7 MB/s，板子其实能做到每个方向约 10 MB/s（[决策 254](../../tables/DECISIONS.md)）。等回送腾出位置靠收到数据时唤醒，不靠 sleep 轮询：Windows 上 1 ms 的 sleep 实际是 1～16 ms，单这一项就能把速率压住。`usb` 仍是 1 KB，见上一行 |
| **方案里怎么判** | 三个数在 PC 上算，不在帧里。`PtSession` 步骤 `mode=mirror` 且有 `peer` 时，执行器把它们并进被判的那一帧，字段名 `peer_*`，见 [PRODUCTION-FRAMEWORK.md](PRODUCTION-FRAMEWORK.md)「判据」 |
| **面板上** | 会话那段的结果区摆「电脑这一端量到的」八个数（`/api/state` 的 `links[<port>].flood`，跑着时每来一帧刷新一次）；会话停了留着最后一次的数，因为停的同时 PC 端就不发了。对端在会话起来之后才接上（`eth` 要等板子拿到 IP，`usb` 要等 CDC 枚举），所以**接上时跟随会话当时的模式**，不然 `mirror` 下 PC 端还在回送、一个包都不发 |

⚠️ **mirror 下 PC 端不能再回送**：板子已经在回送，两头都回会来回打转。

**`eth` 开会话先清口**：`pt.start eth` 监听之前，先 abort 板子上还绑在这个端口的旧连接（上一个会话没关完的、在 TIME_WAIT 的），关客户端连接时 `tcp_close` 失败也直接 abort。不然 lwIP 报 `port … is already bound`，要等那条连接自己超时（几分钟）或复位才好；2026-11-02 真板上连跑网口收发时偶尔出现。lwIP 没开 `SO_REUSE`，那是 bootloader 共用的配置，不为工装改。

**上下行分开测**（[决策 151](../../tables/DECISIONS.md) 第 1 条）：回送速率是两个方向挤在一条线上的结果，看不出哪个方向慢，所以另用两种模式各测一个方向。

| | 下载（电脑 → 板子） | 上传（板子 → 电脑） |
|---|---|---|
| 板子 | `mode=sink`：只收、数字节 | `mode=source`：尽力发、数交出去的字节 |
| PC 端（`ptecho`） | `Push`：一直写 4 KB 块，写不进去就等 | `SetDrain`：只读、只数，不回送 |
| 速率怎么算 | 执行器把每帧的 `rx_bytes`、`t` 交给 `ptrate.WindowKbit`：从计数开始走的那一刻起先丢掉一段预热（DHCP、PC 连上、TCP 慢启动都落在这段），再量接下来的一个窗口，得 `down_kbps`。预热和窗口写在方案步骤里（`warmup_s` / `measure_s`，默认预热 1 秒、量 6 秒，正是 T4-11 用的值），**T4-11（`ethload`）调的是同一个函数、同一段窗口**，所以两条路不会对同一条链算出不同的数。旧算法从计数一开始算、把慢启动也算进去：2026-12-15 同一块板几分钟内方案量 72.7 Mbit/s、T4-11 量 84～90，就是这个差（也见 2026-12-13 一次报成 0.52 MB/s、实际 4.7，[决策 254](../../tables/DECISIONS.md)） | 同上取 `tx_bytes`，`up_kbps` |
| 判 | 板子收到 ≥ 1 字节；速率只记录 | 板子发出 ≥ 1 字节；速率只记录 |

⚠️ **`source` 每轮主循环最多发 8 包**（64 字节一包，`porttool_usb.c:334-336`）：真板上 `CDC_Transmit_FS` 忙时自己会停，但一个一直收的端点会饿死别的会话和命令通道 —— 2026-09-08 模拟板就这样卡死过。按主循环的频率，一轮 512 字节已超过线路能送的量。

速率用板子帧里的字节数算，不用 PC 端写出去的字节数：PC 写进系统缓冲就算写完，比真正到板子的多。面板手动选 `sink` / `source` 时 PC 端同样按这两行做（`ptpanel/link.go`）。

**最长多久没处理网口**（`eth` 帧的 `loop_hz`、`eth_wait_max_us`，工装 0.19.0 起，[决策 254](../../tables/DECISIONS.md)）：所有会话、命令口和网口共用一个主循环。百兆满速时 32 个收包描述符只够装约 4 ms 的包，主循环离开网口超过这个时间，网口就丢包、TCP 下载塌下去。量的是上一次处理网口结束到下一次开始，处理网口本身不算：满速回送时一次处理就要 1～4 ms，但那段时间正在取包。2026-12-13 逐个会话和网口一起跑：多数 0.3 ms，CAN 0.5 ms，KNX 原来约 2 ms（位操作原地发送，一个字符 1.35 ms）；RS485 原来 20 ms（等回复的空转），改成中断收发后 0.3 ms。KNX 已改成定时器非阻塞发送（TODO #128，`KNX_Test_SessionSendChar` 入队即返回，位引擎在 TIM12 更新中断里走；编译开关 `KNX_TX_BLOCKING=1` 可恢复旧的阻塞发送），主循环一圈的 KNX 时间应降到几微秒（frames 模式的 TP1 仲裁 `knx_wait_bus_idle` 仍是有界阻塞，总线安静时立即返回）。⚠️ **待上板用 T4-11 复测（尤其 KNX frames + 网口同时满速）**。面板上显示；真板用例 T4-11 判 ≤ 4000 µs。

**电脑经 Wi-Fi 连板子时，刚做完上传 / 回送紧接着测下载会偏低**：约 8.6 MB/s，上一会话停后 8～11 秒才回到满速；不在板子上，ST-Link 复位板子后照样低（2026-12-14）。电脑网线直连板子时上传、回送之后紧接着下载都是 11.3 MB/s（百兆 TCP 的上限），不掉。方案里下载排在上传之前，单跑一轮不受影响。

⚠️ **模拟板的 `usb` 没有 PC 端可接**：模拟板的 USB 是假的 CDC，PC 上没有对应的串口，`usb mode=mirror` 在模拟板上只验板子那半（T4-01），三个数要真板子 —— 面板在模拟板上选了它时，卡片直接说「模拟板量不了、要真板子」。`eth` 在模拟板上走本机 TCP，PC 端那半照样跑。

## B.10 `can` —— 总线模式：CAN 分析窗口用（会话 ✅）

代码 porttool_can.c（`$BOOT/TestCase/porttool/porttool_can.c`） + port_can.c（`$BOOT/TestCase/common/port_can.c`）。`normal` / `listen` / `loopback` / `extloop` / `echo` 五种模式见文件头；本节只讲给分析窗口用的 `mode=bus`（[决策 111](../../tables/DECISIONS.md)）。

| | |
|---|---|
| **板子做什么** | 控制器开 NORMAL，**自己不发计数帧**：只发 `pt.set can tx=` 叫它发的那一帧，收到的每一帧（任何 ID）原样报出来 |
| **敲什么** | `pt.start can mode=bus baud=500000 period=500`；发一帧 `pt.set can tx=123:112233`（ID 和数据都是十六进制，数据 0–8 字节，只有 ID 写 `tx=123`）。`tx=` 只在 `mode=bus` 下收 |
| **事件帧** | 板子发出一帧：`!can.tx t=… id=0x123 dlc=3 data=112233 ok=1`（`ok=0` 是发送队列没收下）；收到一帧：`!can.rx t=… id=0x123 dlc=3 data=112233`。没有数据时 `data=-` |
| **周期帧** | 照常的 `!can`（`tx=` 是发出的帧数、`rx_frames=` 是收到的帧数、`tec` `rec` `lec`），多两个字段：`lost=` 收到了但没报出来的帧数（每次主循环最多报 8 帧，控制口 115200 跟不上满负荷的 CAN）、`bus=active｜warning｜passive｜off`（控制器的错误状态，FDCAN `PSR`） |
| **只收标准帧发送** | `tx=` 的 ID 只到 `0x7FF`（11 位）：`PortCan_Send` 只发标准帧。收的方向全局滤波器标准帧、扩展帧都收，但 `PortCan_Receive` 不报帧类型，扩展帧按收到的 ID 报 |
| **判不判** | 不判，只记录。端口结论照旧由 `can.peer` 等项给（决策 111） |

⚠️ **回环模式下发前清 `have`、发后最多等 20 ms 收回**（`porttool_can.c:378-391`，`CAN_RX_WAIT_MS`）：发送只是放进 TX FIFO，马上收必然收不到；不清 `have` 的话等待会拿到上一帧的回复，回环永远慢一帧。两种情况 2026-09-08 都在好的收发器上测到 `miss` 按 0、1 交替。

⚠️ **自动重发是关的**（和其余模式一样，`PortCan_Open(..., 0)`）：总线上没有别的节点应答时，这一帧只发一次、`lec=3`（应答错误），不会无限重发把总线占死。进了 `bus=off` 要停了重开会话才恢复。

## B.12 `knx` —— 整帧模式：KNX 分析窗口用（会话 ✅，`tx=` 未上板，`tx=…:x…` 决策 220）

代码 porttool_knx.c（`$BOOT/TestCase/porttool/porttool_knx.c`）+ knx_test.c（`$BOOT/TestCase/KNX/knx_test.c`）。`loopback` / `listen` / `frames` 三种模式见文件头；本节只讲分析窗口怎么用 `mode=frames`（[决策 151](../../tables/DECISIONS.md) 第 8 条）。

| | |
|---|---|
| **板子做什么** | `ga=none` 时不按周期发，只发 `pt.set knx tx=` 叫它发的那一条 GroupValueWrite（源地址是会话的 `src=`）；收到的每条报文和确认字节照常报出来 |
| **敲什么** | `pt.start knx mode=frames ga=none period=500`；发一条 `pt.set knx tx=1/2/3:1`（组地址 主/中/子，值 0–63，放进 APDU 的 6 位短值），或 `tx=1/2/3:x0CA1`（`x` 后 1–6 字节十六进制数据，跟在 APCI 后面，比如 DPT 9 温度 23.7；决策 220）；改源地址 `pt.set knx src=1.1.250`。`tx=` 只在 `mode=frames` 下收 |
| **事件帧** | 发出 `!knx.tx … dst=1/2/3 val=1 idle=1 raw=…`（数据式是 `val=x0CA1`）；收到 `!knx.rx … crc=raw｜inv｜bad … raw=… inv=…`，单字节是确认（`crc=ack｜nak｜busy｜bad`）。面板按 `raw=`（`crc=inv` 时按反相那份）自己解源地址、目的地址、类型和值。**噪声限行**（工装 0.19.3 起，[决策 261](../../tables/DECISIONS.md)）：校验不过的帧（`crc=bad`）和不是 ACK 的单字节每秒最多报 10 行，多出来的只计数（`crc_bad`、`ack_other`），`!knx.sum` 的 `hidden=` 是这次会话里没逐条报的个数；通过校验的报文和 ACK 照旧每条一行 |
| **周期帧** | 照常的 `!knx`：`bus` `vcc` `pulses` `dropped` `chars` `bad` `w_avg` `d_avg`（还有 `ok` `idle` `mismatch` `quiet_ms`）；frames 模式的帧层计数 `rx_frames` `tx_frames` `crc_raw` `crc_inv` `crc_bad` `acks` `ack_other` `partial` `hidden` 另起一行 `!knx.sum`（两组合在一行超过 `PORTTOOL_REPLY_MAX` 192 会被截断，TODO #137 拆开；面板在 `ptlib/knxwin.go` 把两行并进板子那栏） |
| **判不判** | 不判，只记录；KNX 端口结论照旧由 `knx.loop` 给 |

板子在同一对线上收得到自己发的那条：面板把它并进这条报文的那一行，「板子收到」写「读回自己的」（[决策 260](../../tables/DECISIONS.md)），不另起一行。

## B.11 SD 文件传递：经网口 / USB 写进卡、读回来（`pt.run sd.*` ✅）

代码 porttool_sdfile.c（`$BOOT/TestCase/porttool/`）+ `SD_File_*`（`$BOOT/TestCase/SD/sd_test.c`），PC 端 `$PORTTOOL/src/ptsdfile`（[决策 120](../../tables/DECISIONS.md)）。

| | |
|---|---|
| **数据走哪** | `eth` 或 `usb` 会话的 `mode=file`：会话不发计数，收到的字节交给 SD 写，读出的文件字节从这条线发回。控制口只走命令和结果。走 USB 时电脑这头用左边「板子 USB」选的口（选「自动」时按 USB 编号找，[决策 168](../../tables/DECISIONS.md)），在会话开始**之后**才去开：板子的 USB 口要等 `pt.start usb` 才出现，最多等 5 s |
| **写** | `pt.start eth mode=file`（或 `usb`）→ `pt.run sd.put name=<名> size=<字节>` 回 `OK sd.put ok=1 …`（打开 `0:/PORTTOOL/<名>` 等数据）→ PC 每次最多发 4096 字节，等板子在数据线上回 `A<已写总数>\n` 再发下一块 → 写满 `size` 后板子关文件、整份读回算 CRC32，报 `!sd.put name=… size=… wrote=… crc=0x… ok=1`。10 s 没收到数据报 `ok=0 error=timeout` |
| **读** | `pt.run sd.get name=<名>` 回 `ok=1 size=… crc=0x…`，随后板子从数据线发出整份文件，发完报 `!sd.get name=… sent=… ok=1` |
| **列 / 删 / 拔** | `sd.ls`：每个文件一行 `!sd.file name=… size=… date=YYYY-MM-DD time=HH:MM`，再回 `ok=1 count=N`；`sd.rm name=…`；`sd.eject`：停掉进行中的传递、卸下卷，之后可以拔卡（下一个 `sd.*` 自动重新挂） |
| **名字** | 只收 ASCII，1–64 个字符，不能有 `/\:*?"<>|`：FatFs 的代码页是 850（`$BOOT/TestCase/common/ffconf.h`），中文名会乱 |
| **判** | 上位机判：写入字节数等于文件大小，板子读回的 CRC32 等于电脑上算的 |

**文件的修改时间**：取板子 RTC 的日期时间（和连接区显示的板子时间同一个钟）；RTC 还没初始化时先初始化，和 `rtc.read` 一样；起不来才记 2000-01-01 00:00。不提供时 FatFs 记 0，列出来是无效的「1980-00-00」（2026-11-03 真板上看到）。

⚠️ **读写 SD 块时屏蔽 USB 中断**：工装读写 SD 卡是 CPU 轮询喂 SDMMC 的 FIFO，中途被 USB 中断打断就欠载 / 溢出（`hsd1.ErrorCode` 报 `0x10` 发送欠载，2026-11-03 真板实测：经 USB 传文件第一块就写失败，经网口正常）。所以每次 `HAL_SD_ReadBlocks` / `HAL_SD_WriteBlocks` 期间只关 `OTG_FS_IRQn`，完了马上恢复；这段时间主机发来的包由 USB 硬件回忙、主机重发，不丢数据；系统时钟中断不关，HAL 的超时照常（`$BOOT/TestCase/SD/sd_test.c`）。

⚠️ **模拟板只有网口这条路**：模拟板的 USB 是假的 CDC，电脑上没有对应的串口；网口走本机 TCP 照样跑全程。

## B.5 其余未实现的端口 ⬜

这些还没有任何入口，列在这里是为了说清**工装当前覆盖不到哪里**。怎么测的规程等实现时再写。

### Klemmblock A —— 数字输出（Lower Deck）

| 端口 | 端子 | 引脚 | 要测什么 |
|---|---|---|---|
| ~~Digital Out 1–8~~ | ~~A03–A10~~ | — | **已实现，移到 [B.6](#b6-dout--数字输出会话-)** |

前级是 **VNQ5160K 智能高侧开关**，输出 24 V。DI 耐 24 V，所以 **DO→DI 线束互接是可行的一种接法**，一根 8 芯线覆盖 16 个通道 —— 但那是工位自己决定的夹具（[DECISIONS.md 43](../../tables/DECISIONS.md)）。

### Bridge 板自带接口

| 端口 | 引脚 | 要测什么 |
|---|---|---|
| ~~USB-C（仅 Device）~~ | — | **已实现，`usb` 会话，见 [B.9](#b9-eth--usb--满速率回送会话-)** |
| ~~以太网~~ | — | **已实现，`eth` 会话和 `eth.link`，见 [B.9](#b9-eth--usb--满速率回送会话-)** |
| RTC 电池 | VBAT + 32.768 kHz | 日历和 LSE 已有入口（`rtc.read`、`lse`、`lse.freq`，A.3）；电池掉电后备份域是否保持还没有入口 |
| ~~状态 LED~~ | `PE2`（高亮低灭） | **已实现，`led.blink` 和 `pt.led`，见 [A.3](#a3-怎么控制--全部-12-条命令)** |

### Junction Link —— DIN 导轨扩展口（J4，20 pin）

| 端口 | 引脚 | 要测什么 |
|---|---|---|
| UART4 | `PH13 TX · PH14 RX` | TX↔RX 短接自环 |
| SPI2 | `PI1 SCK · PI3 MOSI · PC2_C MISO · PI0 NSS` | MOSI↔MISO 短接自环 |
| SPI6 | `PG13 SCK · PG14 MOSI · PB4 MISO` | 同上 |
| I2C2 | `PH4 SCL · PH5 SDA · PH6 SMBA` | 需要从设备（一颗 24C02 即可） |
| Debug Trigger | `PC7` | 逻辑分析仪触发点 |

> ⚠️ `PH13 / PH14` 也是 **UART4**，和 RS232 端子的控制台共用同一个外设 —— **同一个 UART 只有一个句柄槽，最后一次 `begin()` 赢**。扩展口上用 UART4 就会顶掉工装自己的控制通道。

---
---

# C 附 —— 镜像开关、物理连接、用法

## C.0 一条范围规矩：**工装镜像里没有 bootloader 这件事**

用户 2026-09-08 定。工装是一个独立的镜像，ST-Link 整片烧、自己有链接脚本（`FLASH` 拿满 2048K）。所以：

- **不许用「反正产线那一站会烧 bootloader」来论证任何测试怎么做**（例如把 USB 测试推到主机侧看 CDC 枚举）：那是把 bootloader 拉进了工装的世界。
- 工装要测某个外设，就**在工装镜像里把那个外设跑起来**。尺寸不再是理由（见 [DECISIONS.md 第 14 条](../../tables/DECISIONS.md) 的 2026-09-08 补充）。
- 反过来也成立：工装镜像里的东西不进 bootloader，`PORTTOOL_ENABLE` 就是那道墙。

## C.1 `PORTTOOL_ENABLE` 怎么把业务线整条绕开

这个宏决定这块板是业务模式还是硬件测试模式。**默认 0。**

```mermaid
flowchart TD
    RESET([上电 / 复位]) --> INIT["HAL_Init · SystemClock_Config<br/>MX_GPIO_Init<br/>工装镜像另加 Enable_RX_RS232 · MX_UART4_Init"]
    INIT --> SW{PORTTOOL_ENABLE}

    SW -->|"1 · 硬件测试模式"| PT["PortTool_Run<br/>永不返回"]
    SW -->|"0 · 业务模式（默认）"| BIZ["boot_window<br/>BOOT0 手势窗口"]

    BIZ --> DECIDE["server_decide"]
    DECIDE -->|IAP_NONE| JUMP["server_jump_to_app<br/>交权给 app"]
    DECIDE -->|CDC / ETH / ALL| IAP["IAP 服务器<br/>等待烧写"]

    PT --> LOOP["命令循环<br/>见 A.8"]

    style PT fill:#e8f0fe,stroke:#4285f4,stroke-width:2px
    style LOOP fill:#e8f0fe,stroke:#4285f4,stroke-width:2px
    style JUMP fill:#e6f4ea,stroke:#34a853
    style IAP fill:#e6f4ea,stroke:#34a853
```

**测试模式下 `PortTool_Run()` 永不返回**，所以 BOOT0 手势、启动决策、跳 app、IAP 服务器**一个都不执行**。

调用点在 main.c（`$BOOT/Core/Src/main.c`） 的 `USER CODE BEGIN SysInit` 块里，在 `MX_UART4_Init()`、`bor_level_report()` 之后（`Enable_RX_RS232()` 和 `MX_UART4_Init()` 也只在 `PORTTOOL_ENABLE=1` 时调）—— UART4 起来了，工装要的就只有这个，它既是命令通道也是日志。`main.c` 里的测试入口只剩这一个（旧端口测试的宏已删，[决策 87](../../tables/DECISIONS.md)）。

> ⚠️ **`PORTTOOL_ENABLE` 不在任何构建配置里，要在 CubeIDE 的工程属性里手工加**（2026-09-07 定，[DECISIONS.md 第 14 条](../../tables/DECISIONS.md)）。**忘了改回 0 就发出一个开不了机的 bootloader** —— 那块板永远到不了 IAP 服务器，USB 和以太网都升不了级。所以 `PORTTOOL_ENABLE=1` 时编译会打一条 `#warning` 把这件事写进构建日志。
不涉及烧写工具、不涉及授权 —— ST-Link 直接烧固件，开串口看结果。

`PORTTOOL_ENABLE=0` 时 `TestCase/porttool/` 的每个 `.c` 整个函数体都被宏关掉，**一个字节都不进镜像**。

## C.2 物理连接：一条串口，两种行

```mermaid
flowchart LR
    subgraph PC["上位机 PC"]
        UI["浏览器 UI"]
        GO["Go 工装"]
        UI <-->|"本地 HTTP"| GO
    end

    GO <-->|"USB-RS232 适配器<br/>115200 8N1"| ADP(("端子<br/>C05 TxD<br/>C06 RxD<br/>C02 GND"))
    ADP <--> MAX["MAX3221<br/>±12V 收发器"]
    MAX <--> UART["UART4<br/>PC10 / PC11"]
    UART <--> FW["PortTool_Run"]

    FW -.->|"!din t=… v=0x16"| UART
    FW -.->|"OK started din"| UART
    FW -.->|"MATCH_TEST: listening …"| UART
```

⚠️ **端子是真 ±12V，必须用 USB-RS232 适配器，接 TTL 适配器可能烧掉**（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「RS232 路径」）。
⚠️ **这条通道就是 RS232 端子本身的测试**：工装占用它正好让字节双向穿过端子和 MAX3221；测别的波特率时控制口一起切 —— 见 [B.7](#b7-rs232--和上位机收发可选波特率会话-)。
⚠️ `PB10` 拉低 = MAX3221 整片关断，printf 一个字节都出不来。`main.c` 在 `MX_UART4_Init()` 前已 `Enable_RX_RS232()`。

## C.3 三种用法，固件只有一套

```mermaid
flowchart LR
    FW["固件<br/>pt 命令 + 感叹号帧<br/>一套，不区分用法"]

    FW --- M["手动<br/>工程师敲命令或点 UI<br/>看面板、追波形"]
    FW --- P["产线<br/>上位机一键跑预设序列<br/>出 Pass/Fail 与报告"]
    FW --- A["自动化<br/>脚本调 Go 工装的 CLI<br/>机器可读结果"]

    style FW fill:#e8f0fe,stroke:#4285f4,stroke-width:2px
```

判定和序列都在上位机（[A.1](#a1-一张图一条串口两个平面)），所以产线和研发用同一份固件。

### C.3.1 面板怎么体现板子的异常（决策 77）

| 异常 | 面板怎么发现 | 面板做什么 |
|---|---|---|
| 固件拒绝一条命令 | 回的是 `ERR` 行 | 原文显示在日志窗（A.6 铁律 1） |
| 持续测试里判出不过 | 「开始」的排程（`ptlib`）判出不过 | 停掉所有端口、点故障灯、页面顶上写明哪个口为什么不过（`ptlib.Holder.Fault`）；研发测试只停这个端口页的测试，其他端口继续（[决策 205](../../tables/DECISIONS.md)） |
| 持续测试中板子复位 | 某个端口的毫秒计数往回跳（`ptproto.TickUnwrapper`），或者它的帧停了超过三个自身周期加 5 秒 | 同上，原因写「板子复位了」或「某口多少秒没数据」；研发测试里复位全停，某口没数据只停用到这个口的测试（决策 205） |
| 控制口断了（适配器拔了、板子掉电） | 串口读循环结束 | 状态栏变红写「控制口断了」，停掉持续测试 |
| 方案和固件对不上 | `CheckAgainstCaps` 报出问题 | 拒跑，列出哪一步、为什么（和 CLI 一样） |
| 模拟板进程退出了 | 连上时 `pt.caps` 没回答、或控制口断了，而模拟板进程已退出 | 提示写「模拟板退出了」和退出码，并给出模拟板程序的路径；不说固件、波特率、接线 |

单次测试的「不过」不点灯：结果就摆在卡片上，人就在跟前。

**毫秒计数往回跳，回绕还是复位**（`$PORTTOOL/src/ptproto/proto.go:153-176`，`TickUnwrapper`）：只有上一帧的计数在上半段（≥ 2³¹ ms，约 24.8 天）时往回跳才算回绕，其余一律算复位。持续测试就是为了抓复位，不能把复位吸收成回绕；代价是开机 24.8 天以后的复位会漏掉，产线一次只跑几小时。

### C.3.2 校准存档和扇区 15 镜像

研发测试里的校准卡拟合完一路，研发点「暂存」，PortTool 把结果按板子 UID 存到 PC 上；四路都齐了，再生成扇区 15 校准值区的镜像。研发在校准卡片上点「烧进板子」，PortTool 经控制口发 `pt.calw`，工装固件自己擦写扇区 15、读回比对（[决策 142](../../tables/DECISIONS.md)，取代决策 97 里经 ST-Link 烧；命令见 [A.3](#a3-怎么控制--全部-12-条命令)）。**工装固件只写扇区 15 的校准值区**，别的 flash 不写。

| 项 | 定案 |
|---|---|
| UID 从哪来 | 存档时现发一次 `pt.id`，取 `uid=` 那 24 位十六进制，就是芯片 UID 的 w0 w1 w2 |
| 模拟板 | 照样拟合、照样显示，**不存档**：读数是假的，存在一个 UID 底下就像是真板子的结果 |
| 目录 | exe 旁边的 `calibration/<UID>/`，和 `runlogs/` 同样的放法 |
| 档位登记 | `calibration/<UID>/ranges.json`，研发测试 AI / AO 卡片最上面的「档位与换算」里改（[决策 136](../../tables/DECISIONS.md)）。只管研发测试和标准机；工装完整测试测被测板不按它，按配置里三种测试共用的那份档位（C.3.6「配置里的 AI / AO / DI / DO」，[决策 139](../../tables/DECISIONS.md)）。标准机按它自己的 UID 单独登记，连接区「标准机」一行能看、能改（下面「连接区」） |
| ↳ 有哪些档 | AI1、AI2 各是电压档（0–10 V，单位 mV，满量程 10000）或电流档（0–20 mA，单位 mA，满量程 20），AO1、AO2 是电压档（0–10 V，单位 mV，满量程 10000）、0–20 mA 或 4–20 mA（满量程都按 20 mA，[决策 134](../../tables/DECISIONS.md)「量程目标」）。AO 电压档必须有板上校准值 k、b 才输出读数 / 输出项和手动输出，没有就记「没校准」并说明。没有「没焊」档：产线每块板都必须焊（[决策 106](../../tables/DECISIONS.md)） |
| ↳ 默认档位 | 被测板和标准机没登记过时都按默认档位 AI1、AO1 电压，AI2、AO2 电流（AO2 是 0–20 mA）显示并生效，登记改过就按登记（[决策 134](../../tables/DECISIONS.md)「默认档位」，取代决策 102 的产品默认）。所以 AO1 默认是电压档，没有板上校准值时照上面的规矩不输出 |
| ↳ 模拟板 | 也按它的 UID 登记：档位是焊接事实，不是读数。两块模拟板 UID 相同，所以模拟板当标准机时两边共用一份登记 |
| 档位与换算 | 每个档位带自己的跳线、标称公式和满量程，代码里只有一份：`$PORTTOOL/src/calstore/spec.go` 的档位表（`calstore.SpecsFor`），跳线和公式照 [HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「模拟输入前端」「模拟输出 AOUT1 / AOUT2」，那里改了这里跟着改（[决策 136](../../tables/DECISIONS.md)）。面板从 `/api/analog`、`/api/refboard` 拿这张表显示，执行器正算 AI 标称、反算 AO 的 DAC mV 都按所选档位的公式，换档就换公式 |
| ↳ 最终换算和下限 | AI 读数 = k × 标称 + b；AO 标称 = (目标 − b) / k，再按档位公式反算 DAC mV（板子量化成 0–4095 码值）。每档能设的最小值也从这张表算（`Range.Min`）：一般是档位下限，AO 4–20 mA 档是码值 0 时实际出的电流（约 4.86 mA），低于它按下面「填数超量程」拒收，不悄悄出最小值 |
| ↳ 显示 | 三处、内容一样：研发 AI / AO 卡最上面（可改档位）、标准机设置页「模拟量」点一行展开、工装测试配置卡每路一个档位下拉加一行摘要、点开看全（[决策 139](../../tables/DECISIONS.md)；都不改档位以外的东西）：档位、跳线（开 / 合）、标称公式（带元件值）、满量程、板上 k / b（`pt.cal` 读回；没烧标出来；本机存档里校准时的档位和现在不一致标出来，要重新校准（按档位比，0–20 mA 换 4–20 mA 也算不一致））、最终换算 |
| ↳ 收起和注意 | 研发卡和标准机设置页里，档位以下的内容默认收起，档位下拉（标准机页是通道名）右边一个小按钮展开 / 收起；没烧校准值、校准时档位不一致这两个标记收起时也显示在下拉旁边（[决策 137](../../tables/DECISIONS.md)）。两条注意照写：AO 电压档「现在的电路最高约 2.5 V，目标 0–10 V，电路调整后换公式」；AO 4–20 mA「码值 0 时约 4.86 mA，到不了 4 mA」 |
| 存档 | 拟合和存档分开：「开始」测完只拟合（`/api/analog/fit`），研发点「暂存」才写（`/api/cal/store`，服务端按同一批点重算）。增益不在 0.5–1.5 的拟合拒存，写「读数不跟着输入变，多半跳线没焊」：悬空脚的读数不跟着信号源走，拟合出的增益离 1 很远，好板只差几 %（决策 106）。`calibration.json`：每路一项，记档位、单位（跟档位走）、各点原始读数（`want` 是板子的标称值，`got` 是仪表读数）、增益、偏移、最大残差及所在点、均方残差、最大残差占档位满量程的百分比、测量时间，以及 PortTool 版本、方案名和 `limit_version` |
| 重测 | 写之前若已有 `calibration.json`，先改名成 `calibration.<YYYYMMDD-HHMMSS>.json` 留着，再写新的；新的那份带上没重测的那几路 |
| 镜像 | `calarea.bin`，8 KiB：前 56 字节是校准值区记录（格式归 `$BOOT/IAPServer/calib_area.h`，见 [SECTOR-15.md](../M1/SECTOR-15.md)「校准值区的格式」），其余 `0xFF`。四路都有就写，不看残差（[决策 99](../../tables/DECISIONS.md)） |
| 镜像作废 | 每次存档先把已有的 `calarea.bin` 改名成 `calarea.<YYYYMMDD-HHMMSS>.bin` 留着，再按新存档重写；四路不齐就不写，不留一份和存档对不上的镜像 |
| 点数 | 每路 3–6 点（决策 117，放宽决策 90 的 3–5；点表 6 行，空行不算），人可改数值和个数；不在这个范围不开始。校准卡默认 AI 5 点（满量程的 0 / 25 / 50 / 75 / 100 %），AO 3 点（0 / 10 / 20 mA，[决策 94](../../tables/DECISIONS.md)） |
| ↳ 测试点 | 读数 / 输出项的测试点默认取相邻两个校准默认点的中点，不到 3 个再补满量程的 90 %（AI 电压档 1250 / 3750 / 6250 / 8750 mV，AO 0–20 mA 5 / 15 / 18，4–20 mA 从这一档能输出的最小值约 4.86 mA 起算：校准 4.86 / 12.43 / 20，测试点 8.65 / 16.22 / 18）：和拟合点重合就只验到残差（[决策 107](../../tables/DECISIONS.md)）。测试点和拟合点重合时卡片上黄字提示，不拦；研发比这一路校准卡上的点，其他测试比校准默认点 |
| 烧进板子 | AO、AI 卡片上一直有「烧进板子」按钮：烧的是当前连着的板子（现发 `pt.id`）存档里的 `calarea.bin`，经控制口发 `pt.calw`（[决策 142](../../tables/DECISIONS.md)），不要 ST-Link 和 STM32CubeProgrammer；四路不齐、模拟板（不存档，所以没有镜像）时不烧，说明原因。固件读回比对；面板再现发 `pt.cal` 读回，和镜像里的 k、b 一致才算烧成，四路的 k、b 写在结果里。板子不复位。实现在 `$PORTTOOL/src/ptpanel/calburn.go` |
| 面板显示 | 校准卡片画出测得的点和拟合直线，写明最终的 k、b（`实测 = k × 标称 + b`）；最大残差和它占满量程的百分比照样显示，不判（决策 99）。点表里每点的「误差（占满量程）」按指标表的模拟量精度（`ANA_TOL_PCT`，从 PortTool 编进去的指标表注入页面）标 ✅ / ❌，AI、AO 一样，只当参考，不影响存档。「暂存」「烧进板子」两个按钮一直在，不能用时灰掉并写原因：还没拟合、模拟板、四路不齐 |
| 系数方向 | `实测 ≈ gain × 标称 + offset`，和校准值区同一个方向：AO 的标称是板子要出的值、实测是表读到的；AI 的标称是板子读到的值、实测是信号源给的 |
| AI 的走查 | AI1、AI2 各一张校准卡，单位按登记的档位，和 AO 卡同一套：每一点人用信号源给出标称值，面板取板子在那一点的若干帧求平均，填 `got` 的是信号源那个值 |
| AI 的标称怎么算 | **照 app 的算法从原始读数算**，不用帧里的毫伏：引脚 mV = raw × 2500 / 65535（固定 2.5 V 基准；工装是 16 位、app 是 12 位，比例相同），电压档 = 引脚 mV × 90.6 / 22.6（mV），电流档 = 引脚 mV / 124（mA），两路电路相同（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「每个通道两条路，结构相同」）。理由：app 套系数时用的是这个标称（`$CORE_REPO/libraries/OpenPLC_Ports/src/openplc_analog.c`）；帧里的毫伏是按实测基准换算的，拿它拟合，系数里会混进基准误差 |
| 读数 / 输出项 | 各类测试都有（[决策 97](../../tables/DECISIONS.md)），由服务端的「开始」排程跑（`$PORTTOOL/src/ptlib/analog.go`），研发和第 2 / 6 步走同一条路。每次测之前现发 `pt.cal` 读板上的 k、b（`ptproto.ParseCal`）。被测板的档位：研发按这块板的登记，功能 / 老化 / 用户级按配置里共用的那份（[决策 139](../../tables/DECISIONS.md)）。点数和点照卡片 / 配置（默认见上面「点数」一行，不和校准点重合） |
| ↳ 逐点 | AI 人用信号源给出标准值后填进问人框，面板取 8 帧原始读数求平均，标称按档位从原始读数算，`k × 标称 + b` 和人填的值比；AO 写给板子的标称是 `(目标 − b) / k`，再按这一路档位的公式反算成 DAC mV（上面「档位与换算」；电压档只在有校准值时），和人填的表读数比 |
| ↳ 判据和报告 | 每点偏差占档位满量程的百分比交给方案步骤 `ai1-read` / `ai2-read` / `ao1-out` / `ao2-out` 的判据，由 `ptcheck` 判 ±1 %（决策 30、44、90、99：限值住方案）。结果和报告里每路记这次用的档位、单位和 k、b（`ptreport.StepResult` 的 `analog`，对端是标准机时那一路也记） |
| ↳ 对端 | 研发按接法（C.3.8，[决策 191](../../tables/DECISIONS.md)）；功能 / 用户级在端口卡头的「测试方式」下拉里选回环线束、标准机或外部仪器（C.3.6「测试方式」，[决策 196](../../tables/DECISIONS.md)、[决策 197](../../tables/DECISIONS.md)），不问人；勾了要标准机的项而标准机「不用」，不让开始（[决策 135](../../tables/DECISIONS.md)）。标准机：标准值由标准机按它自己的 `pt.cal`、UID 和档位登记换算，自动填、不问人 |
| ↳ 标准机接线 | 按「标准机设置」里登记的（[决策 135](../../tables/DECISIONS.md)，下面「标准机设置页」）：AI 读数时接到这一路的标准机 AO 按 `(目标 − b) / k` 输出、标准值就是目标；AO 输出时接到这一路的标准机 AI 读，取 8 帧原始读数平均后按标准机的 k、b 换算成标准值 |
| ↳ 测不了 | 对接的两头（标准机 AO 和被测板 AI、标准机 AI 和被测板 AO）要同是电压档或同是电流档（[决策 134](../../tables/DECISIONS.md)），不一致记「档位不匹配，测不了」；登记里这一路没接标准机记「没接标准机，测不了」；这两种完整测试勾着不让开始（`Server.configWhy`）；连接区没接标准机记「先接上标准机」，标准机没校准记「标准机没校准」，都是 ERROR、不判。板上没写过、写坏了、或 UID 不是这块板的，都记「没校准」（ERROR），不判 |
| 板上有没有校准值 | `(*ptpanel.Server).CalibratedChannels` 现发 `pt.id`、`pt.cal`，返回板上带着这块板自己校准值的那几路；工装完整测试的门槛调它（决策 97）。校准值区四路一起写，所以要么四路都有、要么一路没有 |

### C.3.3 工装完整测试：逐板记录、续跑、停下

定案在 [决策 89](../../tables/DECISIONS.md)、[决策 96](../../tables/DECISIONS.md)；这里写实现。⚠️ 只经大屏（C.3.10）用；这里是每个工位面板跑一步的规矩。

| 项 | 做法 |
|---|---|
| 入口 | 面板里不再有入口（用户 2026-11-23 照示例页定）：大屏的工位循环经 `POST /api/full` 开每一步，按模板里的配置跑；某步没通过，后面的不跑（[决策 125](../../tables/DECISIONS.md)） |
| 校准门槛 | 开始前按勾选的第 2、6 步各自保存的配置算出要测哪几路 AI / AO（`ain` / `aout` 的项按通道，通道 0 算两路），和 `Server.CalibratedChannels` 比；缺了就不开始，列出缺哪几路，给「去研发测试」按钮跳到那个端口（决策 97：没有校准公式，读数比对没有意义）。实现在 `$PORTTOOL/src/ptpanel/full.go` 的 `calGate` |
| 第 2 步 | 按保存的功能配置跑（C.3.6「四种配置」） |
| 第 6 步能不能勾 | 交付包 `stage6/` 里 bootloader、IAPTool、demo 三个文件齐了才能勾，缺了灰掉并列出缺的路径；控制口是模拟板时也灰掉：模拟板没有 ST-Link 和 bootloader（C.3.5「第 6 步的输入」） |
| 记录 | 运行结束时（全过、某步没过、停下）写一份 `records/<UID>/<YYYYMMDD-HHMMSS>[-<SN>].json`，在 exe 旁边；时间是开始时间，从不覆盖。格式是 `ptreport` 的报告，每一步的 `items` 列出这一步里编了号的每一步（C.3.6「步号」），`attempts` 里每次尝试的 `extra.item` 写它属于哪一项（`T3-27` 靠它比对两步的读数）。SN 原样进报告的 `sn`；文件名里只留字母、数字和 `.` `_` `-`，其余换成 `_` |
| 每一步 | 报告里一条 `StepResult`：`type` 是步号 `2` / `5` / `6`，`id` 是步名 `functional` / `safety` / `user` |
| 进度 | `records/<UID>/progress.json`：`{"uid": …, "passed": [{"step": 2, "report": "<报告文件名>"}]}`。运行结束时把这次通过的步并进去；勾选的步全都通过了就删掉它 |
| 续跑 | 点「开始」时，勾选的步里第一个没通过的不是第一步，就问「从第 N 步继续」还是「从头」。继续：前面已通过的步在这次报告里记 `SKIPPED`，原因写它通过时的报告文件；从头：先删进度 |
| 停下 | 按「停止」、控制口断了、点「断开」都算停：正在跑的那一步记 `STOPPED`，后面的记 `SKIPPED`；某步没通过时后面的也记 `SKIPPED`。ST-Link 擦写不打断，写完再停 |
| 模拟板 | 照样跑，不写记录、不写进度：读数是假的（同 C.3.2）。校准门槛照样查：模拟板开机带校准值，`sim.cal 0` 擦掉后门槛拦下 |
| 单独跑某一步 | 不写（决策 89） |
| 进度 | `GET /api/full` 的 `picked`（这次勾了哪几步）、`status`（每步结论）、`current`、`pct`（每步 0–100）。`pct`：一步里挨个跑的项每跑完一项算一份，带时长的那段按已过时间 ÷ 时长算一份；安规、第 6 步的烧录和上传不算份；一步结束记 100 | 第 ② 层每块显示等着 / 在跑 / 结论 / 没勾跳过和进度条（决策 125） |
| 页面 | 研发面板里没有这一页：大屏的单板页（C.3.10）照 `GET /api/full` 画每一步的状态、逐项表和日志，配置在模板窗口。运行中要人回答的项走通用的问人框（C.3.6「问人」） |

**制作标准机**不再是单独的测试类型（[决策 128](../../tables/DECISIONS.md)）：研发测试里逐个端口校准、烧校准值、手动测，就是手动做一台标准机。

### C.3.4 安规卡片

安规是工装完整测试里的一步，不分端口：面板只留一张卡片让人填结果，软件不控制任何安规仪器。完整测试跑到第 5 步时出现，人测完填好点「提交」才往下走。

| 项 | 做法 |
|---|---|
| 题目 | 面板顶上「判据」选的那份方案的 `safety.questions`（[PRODUCTION-FRAMEWORK.md](PRODUCTION-FRAMEWORK.md)「安规问卷」）；没有题目时只有 SN 和结论 |
| 输入 | SN（扫码枪当键盘扫进输入框，可空）；每题「是 / 否」必选，备注可空；结论「合格 / 不合格」必选 |
| 进报告 | SN → 报告顶层 `sn`，也进文件名；第 N 题 → 这一步那次尝试的 `extra`：`qN` 是 `yes` / `no`，`qN.text` 是题目，`qN.note` 是备注（有才写）；结论 → `outcome` 的 `PASS` / `FAIL` |

### C.3.5 ST-Link 擦写

定案在 [决策 94](../../tables/DECISIONS.md)、[决策 97](../../tables/DECISIONS.md)。**写 flash 的操作走 `STM32_Programmer_CLI`，只读的操作走自己的 USB 代码**（`$PORTTOOL/src/stlinkusb`，[决策 218](../../tables/DECISIONS.md)）：

| 这些走自己的 USB 代码（`src/stlinkusb`，不经 CLI） | 为什么 |
|---|---|
| 列探针（序列号、固件版本）、读目标电压（板子上没上电）、上电时不复位地读芯片 UID 和 DP IDCODE | 毫秒级（CLI 要约 1 分钟，没上电的目标会让 CLI 一直重试）；只读、不依赖 ST 的 CLI。Windows 走 WinUSB 系统调用、Linux 走 usbfs ioctl，都不开 cgo；macOS 不支持，退回下面的 CLI。严格只读：除读所需的调试口寄存器写外，不写板子、不复位、不停核、不碰选项字节 |
| **控制口不回话时看板子**（`stlinkusb.ReadCore`，`src/stlinkusb/core.go`，[决策 262](../../tables/DECISIONS.md)）：进 SWD hotplug，读两次 DHCSR（`S_HALT` / `S_LOCKUP` / `S_SLEEP` / `S_RETIRE_ST`）、ICSR 的 VECTACTIVE、CFSR、HFSR，从 DWT_PCSR 采 4 次 PC（`DEMCR.TRCENA` 原来关着就临时打开、走之前写回原值），在故障处理里时再读固件记在 SRAM4 的最后一次故障（`boot_fault.h`，有故障时的 PC），然后退出调试 | 不复位、不停核，板子在跑就照样跑；探针被烧录或检测占着时不等，下次再看（`ErrBusy`），不挡人用 ST-Link |
| 闪板子的 LED3 认探针（`stlinkusb.Blink`）：进 SWD hotplug，存好 `RCC_AHB4ENR` + `GPIOE_MODER/OTYPER/ODR`，开 GPIOE 时钟、把 PE2 设成推挽输出、用 BSRR 以 4 Hz 拨 8 s，再原样写回（时钟位只在原来关的时候清回）并读回比对 | LED3（绿，HBEAT，PE2，高亮）是板上唯一软件能驱动的灯；闪板子自己的灯比闪 ST-Link 的 COM 灯更好认（COM 灯那套实测不闪）。覆盖固件自己对 LED3 的使用 8 s，完事原样恢复；空片和跑着的板都能闪。只在按「闪板子灯」时做（决策 218） |
| **自动设 BOR 档位**（`stlinkusb.ReadBOR` / `EnsureBOR`，`src/stlinkusb/bor.go`）：读 `OPTSR_CUR` 的 BOR_LEV，不是 3 档（2.7 V）就解锁选项字节、把 OPTSR_CUR 原样拷进 OPTSR_PRG、只把 BOR_LEV 设成 11、OPTSTART、轮 OPT_BUSY、查 OPTCHANGEERR、重新上锁、读回校验；RDP≠0xAA / 开了安全位 / 上次改动报过错就拒写 | 本板要 BOR 3 档（欠压复位，TODO-fixture 124），ST 出厂是 0 档；用户 2026-12-07 定「根据芯片自动设置，不用提醒」。只写选项字节 BOR_LEV 这一项，不擦 flash / 不复位 / 不停核（HAL 也是运行态做的）；H7 上 OPTSTART 不触发复位，改完读 OPTSR_CUR 就生效。失败才说话（连接区短词「BOR 没设上」）。上电板一出现就自动做（每块按 UID 一次），改动写进面板日志 |

Stm32_Programmer_CLI 这条用于**写 flash**：找法和交付包 `start.cmd` 一样（`$PORTTOOL/tools/delivery/start.cmd`）；Linux 上 ST 的安装器不进 PATH，另看 `~/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin` 和 `/usr/local/STMicroelectronics/STM32Cube/STM32CubeProgrammer/bin`（前者是 Zephyr 的 runner 认的默认位置，后者是以 root 安装时的位置；ST 文档没写死）；每次调用都是 `-c port=SWD mode=UR`。地址出自 [SECTOR-15.md](../M1/SECTOR-15.md)。

| 操作（写 flash，走 CLI） | 做法 |
|---|---|
| 烧校准值（校准卡片「烧进板子」） | 不走 ST-Link：工装固件 `pt.calw` 自己擦写（[决策 142](../../tables/DECISIONS.md)，C.3.2「烧进板子」） |
| 烧 bootloader（第 6 步开头） | 擦扇区 0–14 → 写 bootloader 镜像，`-v` 校验 → 复位一次备份域再复位板子 |
| 烧完复位备份域 | `-r32` 读出 `PWR_CR1`，再在**同一次**调用里 `-w32` 写回它或上 `DBP`、`RCC_BDCR` 写 `BDRST` 再写 0、`-rst`（[决策 157](../../tables/DECISIONS.md)）：LSE 靠电池跨复位一直在跑，驱动档只能在它停着时改，复位后 bootloader 下次开机才按中低档起振。必须同一次调用：`mode=UR` 每次连接都系统复位，`DBP` 会被清掉。代价是 RTC 时间和备份寄存器清零 |
| 恢复出厂（第 6 步结尾；没通过、停下也做） | 读出校准值区 8 KiB → 先存进 `calibration/<UID>/calarea.readback.<YYYYMMDD-HHMMSS>.bin` → 擦扇区 1–15 → 写回校准值区 → 读回比对 |
| 恢复出厂没做成 | 第 6 步的 `reason` 写 `board still carries the production root`，面板红字「这块板带着产线的根」（决策 96） |

**自动设 BOR（[决策 218](../../tables/DECISIONS.md)）**：上电的板子在登记探针后面一出现（选中 ST-Link、或连接区每秒轮询第一次看到），PortTool 经 ST-Link 读欠压复位档位，不是 3 档就自动设成 3（`src/ptpanel/stbor.go` 的 `ensureBORForProbe`，每块板按 UID 只做一次；手选 ST-Link 对先前失败的板重试一次）。不提醒，改动写进面板日志（「已自动把欠压复位档位从 0 档设到 3 档」）；设不上时 `GET /api/conn` 的 `stlink.bor.failed` 为真，连接区 ST-Link 行显短词「BOR 没设上」、原因进「?」。

**以 ST-Link 为起点的流程（[决策 218](../../tables/DECISIONS.md)）**：选中一个 ST-Link（接线登记的下拉，或连接区 ST-Link 行的「就用这个」）走 `POST /api/stlink/select {n:1, sn}`：登记这个探针→**自动设 BOR**→**检测**芯片（`stlinkusb.Detect`，只读整片和本包 `fixtureImage()` 的 `openplc_fixture_<版本>.hex` 主段逐字节比，纯函数 `ClassifyFixture` 分类：`unpowered`/`blank`/`shipped`/`other_version`/`other_firmware`）→若不是 `shipped` 或控制口没有一个用这个 UID 答 `pt.id`，**提示烧录**「烧录最新工装固件」（只经这个 ST-Link，`stlink.OpenSN(sn)` + `FlashFixture`）；若能用，**按 UID 找控制口**（逐个候选口问 `pt.id`，跳过占用的；模拟板 UID `00FACADE00FACADE00FACADE`），登记为控制口并连上，板子 USB / 网口 / RS485 / CAN 跟着切。这套流程在研发页左栏（接线）落成**四个一步接一步的步骤**（① ST-Link ② 固件 ③ 控制口（RS232）④ 其余端口，[决策 219](../../tables/DECISIONS.md)，C.3.6「左 · 接线」）：剩下的服务端都复用这里的代码，四步要的状态从 `GET /api/conn`、`GET /api/line`（1 号 tile）、`GET /api/stations` 里取，烧录成功后 tile 记住刚烧的版本（`lineTile.Flashed`）供第二步显示一次性成功提示。

**看门（不是同一块板）**：1 号工位同时有 ST-Link 和控制口、且 ST-Link 芯片 UID ≠ 控制口板子 `pt.id` 的 UID（`guardMismatch`）时，连接区 ST-Link 行显短词「不是同一块板」（`GET /api/conn` 的 `stlink.guard` 给页面 `{mismatch, st_uid, ctl_uid}`），「?」里给两个 UID；烧录（`line.go` 的 `flash` 动作）、恢复出厂 / 第 6 步（`full.go` 的 `userLevelStep`）这些经 ST-Link 的写操作一律拒做并说这个理由，直到纠正——**闪板子灯不拒**（那是人找板子的手段）。
| 写回只写非空格子 | 只写不全是 `0xFF` 的 32 字节 flash word，连续的并成一段，所有段放进**一个**只含这些段的 HEX 文件、一次 `-w` 写进去（CubeProgrammer 每次 `-w` 都先擦它要写的整个扇区，分几次写只有最后一段留得下，2026-11-03 真板实测）：空格子要保持擦除状态，bootloader 以后才能往根区和 metadata 里 append（格子大小见 SECTOR-15.md「布局」） |
| 擦扇区的写法 | `-e 1 2 … 15` 逐个列扇区号。扇区按 0–15 连续编号，第二个 bank 是 8–15：`-e 15` 擦的是 `0x081E0000`，第一个 bank 的扇区 7 不动；`-rst` 之后工装固件自己重新跑起来；`start.sh flash` 用 `-d` 烧工装，扇区 15 前后逐字节一致（2026-11-03 真板实测） |

**第 6 步的输入**（[决策 103](../../tables/DECISIONS.md)；实现在 `$PORTTOOL/src/ptstages/userlevel.go`）：

| 输入 | 做法 |
|---|---|
| bootloader 镜像 | exe 旁边的 `stage6/bootloader.hex`。放子文件夹：`start.cmd` 烧工装固件时认「文件夹里唯一的 `.hex`」 |
| IAPTool | exe 旁边的 `stage6/IAPTool.exe`（Linux / macOS 是 `IAPTool`） |
| demo | exe 旁边的 `stage6/FixtureDemo.ino.bin`（Arduino 编出来的文件名，不改名），源码是 `FixtureDemo`（[A.9](#a9-第-6-步的-demo-讲同一套协议)）；`LocateUserLevelFiles` 和另两个一起找。交付包从板卡包编出它放进来（C.4「交付包」） |
| 上传和认领 | `IAPTool cdc <demo.bin> <板子的 USB CDC 口>`：Arduino IDE 选中 USB 串口、不勾 Force flash 时的同一条命令（`$CORE_REPO/boards.txt` 的 `upload.tool.serial=cdctransfer`，`$CORE_REPO/platform.txt` 的 `tools.cdctransfer.upload.pattern`）。板子刚烧 bootloader、没有根，这次上传就认领（决策 72）。CDC 口由调用方找，烧完 bootloader 后最多等 10 s 让它出现 |
| 产线根 | 产线电脑上 IAPTool 的本机私钥，没有就由 IAPTool 生成（[M2-ownership.md](../M2-ownership.md)「私钥放在哪」）。PortTool 不读不写它；板子恢复出厂后不带这个根 |
| 缺了哪样 | 第 6 步不碰板子，记 `ERROR` 并写明缺哪个文件 |

### C.3.6 面板的五块布局和测试项目录

定案在 [决策 97](../../tables/DECISIONS.md)、[决策 102](../../tables/DECISIONS.md)、[决策 125](../../tables/DECISIONS.md)（界面改第 97 条）；这里写实现。

**布局**（[决策 128](../../tables/DECISIONS.md)；页面在 `$PORTTOOL/src/ptpanel/web/`，`index.html` 只放骨架，脚本按块拆成 `js/*.js`）：

| 块 | 放什么 | 实现 |
|---|---|---|
| 顶栏 | 左上「测试类型 研发测试 ▾」块（点了弹菜单换工装测试，回大屏，C.3.10），后面是上位机版本、连没连上、固件版本（「Bd 0.19.3」；板上是 KNX 发送电路的测试版——编译时加了 `KNX_TX_IDLE_HIGH=1`，给 U12 后面多加一级反相器、PB14 空闲为高的改版电路用，`pt.id` 回复末尾带 `knx_tx=idle_high`——版本号后面紧跟一个短词「TX反相测试版」和「?」说明，大屏的板子版本后面同样跟这个词；它和正式版同一个版本号，所以不因为它提示换固件，也不自动烧；状态经 `/api/state` 的 `knxTx`、`/api/conn` 的 `knx_tx`）、「使用说明」链接（[决策 175](../../tables/DECISIONS.md)）、判据方案、界面语言；样子照示例页；示例页没画的这几样照旧保留（用户 2026-11-23）。exe 旁边的 `port-specs.json` 比编进 exe 的初始值旧时（PortTool 升级后留下的旧文件），顶栏还用大白话提示并给「放回初始指标」按钮（走 `ptspec.Reset`，不自动替换文件，[决策 258](../../tables/DECISIONS.md)；状态经 `/api/state` 的 `specStale`） | 回环应答（`loop=ctrl` / `self` 端口的 `pt.echo`）一直开，没有开关：RS232 的不丢数判据和断开恢复要靠它（决策 175） |
| 左 · 接线 | 研发测试就是 1 号工位（C.3.10），样子照示例页（用户 2026-11-23）。标题「接线」下是**四个一步接一步的步骤**（[决策 219](../../tables/DECISIONS.md)，实现 `web/js/connzone.js`）：**第一步：ST-Link**——只列 1 号工位登记的那一个 ST-Link（没登记且电脑上恰好一个探针时给「就用这个」），选中后板上 LED3 闪 8 s、读电压、读芯片 UID、自动设 BOR（[决策 218](../../tables/DECISIONS.md)）；没上电短词「板子没上电」、停在这一步；底下一个小没插 ST-Link 时前两步自动跳过、直接在 RS232 上找工装固件，找不到就停在第三步「ST-Link 和 RS232 都不能用」（[决策 219](../../tables/DECISIONS.md)）。**第二步：固件**——经 ST-Link 把芯片和本包工装镜像逐字节比（`ClassifyFixture`）：本包这一版就显示版本、往下走；空片 / 旧版 / 别的版本 / 别的固件就一句短话 +「烧录最新工装固件」（只经这个 ST-Link，板上较新时按钮写「换成本包的 X」），烧录时显示「正在烧录工装固件…」，烧完**自动重新检测**并显示绿底成功提示「烧录完成，工装固件 X」（停留到下一步动作或约 10 s），再往下走；失败说原因、停在这一步。**第三步：控制口（RS232）**——按芯片 UID 找这块板的 RS232（候选串口逐个问 `pt.id`）、连上，一行：圆点、「控制口 RS232」、口名，**不写任何 ID**（板子 UID 在下面「连着电脑的板子」里，工装固件版本在顶栏、悬停也写，[决策 264](../../tables/DECISIONS.md)），下面一行板子时钟。控制口接不上时**只给一个短词**，具体原因藏在它旁边一个小「?」里（`web/js/gear.js` 的 `Qmark`，样式 `panel.css` 的 `.qmark`/`.qtip`，[决策 213](../../tables/DECISIONS.md)、`line.go` 的 `cantOpen` / `unidentified`；这个「?」组件后来推广到全面板的每一处小灰字说明，[决策 216](../../tables/DECISIONS.md)）：**占用**（口被别的程序开着，`ERROR_ACCESS_DENIED`/`EBUSY`）和**断开**（口没了等别的错）按系统错误码分、不靠错误文字，「?」里写口名 + 系统错误 + 该查什么，两者都**不是固件问题、不给「烧写」**；**没应答**、**非工装**同大屏（C.3.10）。**第四步：其余端口**——一句「只接要测的端口用到的。圆点绿 = 认出来了。」，按被测板（板子 USB、网口、RS485 转换器、CAN 转换器）/ 标准机 / 电脑上的设备（KNX USB 接口、专业设备（预留））分组，组名做小标题，每行圆点、名字、短值。**连着电脑的板子**——步骤之后单独一块、不受门限制（[决策 264](../../tables/DECISIONS.md)）：电脑这边看得到的每块真板子一行，圆点、**板子 UID**、从哪看到的（控制口的口名、「ST-Link …序列号后 8 位」、板子 USB 的口名，同一块板只占一行）；模拟板和标准机不列，一块都没有写「没有」。控制口和 ST-Link 上看到的直接用 `pt.id` / 芯片 UID；**只在 USB 上看到的**按 USB 序列号去 PortTool 记住的 UID 里找（下面「连接区」的「记住见过的板子」）：对上一个就写那个 UID；对上几个（两个 UID 算出同一个序列号）就都写出来，加短词「对不上是哪一块」；一个都对不上写「UID 未知（只在 USB 上看到）」，「?」里说 USB 序列号是 UID 相加截断算出来的、倒推不回去，把这块板在 RS232 或 ST-Link 上连一次就记住了。**门**：每一步要上一步做完才打开，没做完的变灰、写「先完成第 X 步」；但控制口已连上（模拟板，或没插 ST-Link 时自动在 RS232 上找到的）时前两步视作已满足、三四步照常显示。步与步之间的分割线深、粗，组与组、行与行的淡（[决策 162](../../tables/DECISIONS.md)、[决策 170](../../tables/DECISIONS.md)）。点连接区开 1 号工位的接线登记（C.3.10）改口。测试类型在顶栏 | 见下面「连接区」。右边缘可拖宽（200–640 px），拖定的宽度记在 `porttool_pagememo.json`（下面「页面记住什么」），下次打开还是它（决策 112、162） |
| 研发测试 | 中间端口列表（按板分组，单选，没有测试项的端口变灰；每行右边一格是这个端口的状态，上方「全部停止」，见「研发四张卡的会话」的「换端口」）；右边选中端口的测试项卡片：一般的卡每组自带「开始」（见下面「两组「开始」」），AI / AO / DI / DO 四张卡没有组上的「开始」，读和出由卡里的按钮起停（下面「AI / AO 卡片」「DI / DO 卡片」，[决策 137](../../tables/DECISIONS.md)）；按时长跑的项正在测什么、已用、轮次照旧写在各自卡片上 | 卡片来自 `/api/items` |
| ↳ 页头和日志 | 卡片上面只有一块页头：端口名、端子、测完的统计（「测完了：通过 n 项…」）、最近一次测试时间和存下的结果、日志（下面「离开端口页」）都在这一块（[决策 139](../../tables/DECISIONS.md) 第 1 条，取代决策 137 的单独一块）。这一块左右两半：左半是端口名和端子，右半从上到下是测完的统计、最近一次测试时间和结果标签、「上次的日志」；还没测过的端口右半只写「还没测过。」（2026-10-17 定）；最右整页日志，左边缘可拖宽（240–900 px，记在 `porttool_pagememo.json` 的 `ui` 一节，决策 190），沿用原来的日志窗：面板发给板子的命令原文（如 `pt.start ain …`）和板子的回复都写，不写采样帧（用户 2026-10-16 选 A：工程师要看得到面板替他发了什么） | |

改版前的逐端口卡片已删（决策 105）；方案页按决策 102 去掉，只留页头的判据选择。

**模板窗口的配置**（[决策 125](../../tables/DECISIONS.md)、[决策 128](../../tables/DECISIONS.md)、C.3.10「模板」）：研发面板里原来的「工装完整测试」页已删，跑由大屏的工位循环经 `/api/full` 驱动。模板窗口是 `index.html?embed=template`，第 ② 层五块、第 ③ 层是选中那一步的设置（`web/js/flows.js` 的 `tplStep`）：

| 层 | 放什么 | 为什么 |
|---|---|---|
| ③ | 「步 · 端口」标题和这个端口在这一步里的测试项卡片：勾选、测什么、对端、可调参数、人要填什么、判据（项目 / 预期，只列选中对端的那几条）、「在这项测试里怎么跑」一句（按下面「功能 / 老化 / 用户级有什么不同」）；测什么、判据、怎么跑默认收起在卡头最右的「说明」按钮里（[决策 195](../../tables/DECISIONS.md)），**没有「开始」、没有各组时长、没有测得的数值**；AI / AO / DI / DO / 继电器的卡同样写这几样。端口没勾时只写一句怎么勾上。选用户级时顶上写明真板子上跑的是 demo。| 决策 125：这一层只是配置，结果在大屏的单板页。每一项写全五样，人不用去研发测试里对照（用户 2026-10-14） |

第 ③ 层左边的端口列表：每个端口一行，勾（这一步测不测它）、名字、「已勾 / 共几项」。

**结果和日志**（[决策 128](../../tables/DECISIONS.md)；`GET /api/full` 的 `run`，实现在 `$PORTTOOL/src/ptpanel/journal.go`；大屏单板页的逐项表和日志照它画，C.3.10）：

| 块 | 放什么 | 为什么 |
|---|---|---|
| 结果 | 每一步一行：步号、位置、结论（通过 / 不过 / 超时 / 出错 / 停下 / 只记录 / 在跑）、最新数据（AI / AO 是最后一个点的目标、实测和偏差，报告的 `value` 同）、用时 | |
| 日志 | 每行：时间（到毫秒）、位置、级别（信息 / 通过 / 不过 / 超时 / 问人）、内容。开头几行写板子 UID、SN（安规测试里扫码，开始时还没有）、工装固件版本、记录放在哪；每个子测试开始一行分隔；带时长的段每一项每一轮一行（第几轮、结论、关键数，决策 151 第 2 条）；结尾一行写总数和报告路径。协议原文跟在它那一步下面（发给板子的命令和应答都记，采样帧每一步每 5 s 最多一行）。出错算「不过」级别，但内容写「出错」 | 超时与不过分开写，同 `ptreport` 的规矩：前者多半是接线，后者多半是板子 |

**步号**（[决策 128](../../tables/DECISIONS.md)）：

| 项 | 做法 |
|---|---|
| 编号 | 一次完整测试从 #1 起，按开始的先后编，跨子测试不重来 |
| 一步是什么 | 一项跑一遍（单次、或带时长时先挨个跑的那段），多路的项每一路一步（下面「多路的项」）；带时长时同时跑满时长的每一项各一步；安规问卷一步；一个子测试没通过、却没有哪一步没过（第 6 步烧录或上传失败、配置里一项都没有），补一步「整步」写原因。没跑到的项不编号，算进「没跑」 |
| 位置 | `#n 子测试 › 端口 › 测试项 › 通道`，缺的部分省掉；面板上按页面语言写，报告里写英文 |
| 共几步 | 开始时按勾的子测试和配置算（多路的项按要走的路数）；跑的过程中多出来的（第 6 步按 demo 的 `pt.caps` 重挑项）照实加上 |
| 报告 | `ptreport` 每一步（`StepResult`）的 `items`：`[{"no", "where", "item", "port", "channel", "outcome", "value", "started_at", "duration_ms", "analog", "fail_code"}]`，和面板上的同一个编号；`analog` 是 AI / AO 项每路这次用的档位、单位和 k、b（`[{"board", "channel", "range", "unit", "k", "b"}]`，[决策 136](../../tables/DECISIONS.md)）；多路的项每路一条（`channel` 是第几路）。研发的运行报告里多路的项另有 `channels`：`[{"ch", "name", "outcome", "reason", "fail_code"}]`。`fail_code` 见下面「失败码」 |
| 接口 | `GET /api/full?log=<seq>&run=<id>` 的 `run`（`run` 不是这一次的 id 时从头给）：`{"id", "header", "total", "started", "stages", "steps": [...], "log": [seq 大于给的那些行], "log_first"}` |

**失败码**（[决策 150](../../tables/DECISIONS.md)；拼法只在 `$PORTTOOL/src/ptreport/failcode.go`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 格式 | `<端口>.<测试项>[.<通道>].<原因>`：前两段就是测试项 id（`rs485.peer`），通道是报告里那一路的名字（`DI3`、`AO2`、`RY1`；编码器组 `DI1+DI2`）。没有测试项的用步骤 id 代替前两段：`porttool run` 跑方案时是方案步骤 id（`eth-link`），完整测试的子测试是步名（`functional`） | 不维护码表，码从判据和原因码拼出来，判据改了码跟着变 |
| 不过 | 原因是第一条没过的判据：`<字段>-<算子>`（`miss-count_zero`、`v-eq`；字段里的 `[n]` 写成 `_n`，如 `ch1_0-range`）。多路的项取点名这一路（`ch<n>`）的第一条，没有就取整项第一条没过的。没有判据可指（人答「否」、板子拒绝命令、人工比对不符）取原因码，再没有写 `fail` | 一个码指到一条判据，硬件工程师看码就知道是哪一行限值 |
| 出错 / 停下 / 超时 | 已有的原因码（`ptlib` 的 `Reason*`，如 `no_ref`、`not_calibrated`、`no_reading`、`stopped`）；没有原因码的写 `error` / `stopped` / `timeout` | 同一个原因码面板上已经译成大白话 |
| 通过 / 跳过 / 只记录 | 没有码，不写 `fail_code` | 只有没过的才要码 |
| 报告里 | `StepResult`、`ChannelResult`、`ItemRun` 各一个 `fail_code`；多路的项整项不带，码在每一路上（[决策 129](../../tables/DECISIONS.md)：多路没有整项）；完整测试的子测试带它第一条有码的步的码。报告顶上 `fail_codes` 按出现顺序汇总、不重复 | 产线工站记「结果和失败码」，一份报告一眼看全 |
| 例子 | `rs485.peer.miss-count_zero`（RS485 丢了回复）、`din.level.DI3.v-eq`（DI3 读到的不对）、`aout.load.AO2.no_reading`（AO2 没填读数）、`ain.read1.not_calibrated`（AI1 板上没校准值）、`eth.xfer.peer_lost-eq`（网口回送丢包）、`led.blink.operator_no`（人答指示灯没闪）、`sdram.sweep.timeout`、`eth-link.link-eq`（`porttool run` 的方案步骤） | |



**功能 / 用户级有什么不同**（[决策 97](../../tables/DECISIONS.md)、[决策 102](../../tables/DECISIONS.md)、[决策 123](../../tables/DECISIONS.md)、[决策 125](../../tables/DECISIONS.md)；AI / AO / DI / DO / 继电器的对端固定是标准机，[决策 129](../../tables/DECISIONS.md)）：

| | 功能测试（第 2 步） | 用户级功能测试（第 6 步） |
|---|---|---|
| 板子上跑什么 | 工装固件 | **FixtureDemo**：第 6 步先烧 bootloader、上传 demo，测完恢复出厂（C.3.5）。demo 只用板卡包 API，测的是用户 app 走的路径（A.9） |
| 有哪些项 | 目录里 `stages` 含 `func` 的项 | 和功能一样（[决策 127](../../tables/DECISIONS.md)），SDRAM 读写测试也跑（[决策 184](../../tables/DECISIONS.md)）。勾了哪些端口和项、测试方式、对端、参数、测试点都跟功能测试，不单独设（[决策 203](../../tables/DECISIONS.md)）。demo 每一项都要跑得了，demo 怎么做见 A.9 |
| 时长 | 只跑单次，没有时长下拉；存过别的时长的旧配置读成单次（[决策 139](../../tables/DECISIONS.md)） | 同功能，只跑单次：用户级是用板卡包复做功能测试（[决策 257](../../tables/DECISIONS.md)） |
| 单次怎么跑 | 勾的项按目录顺序各跑一遍，第一次不过就停 | 同功能 |
| 必测输入逐个跑 | RS232、RS485、CAN 按板子 `pt.caps` 报的每一档波特率各跑一遍，网口先 DHCP、再把板子刚拿到的地址设成固定地址跑一遍；每个值单独跑一次，第一个不过就停，原因写明哪一档。CAN 对标准机时标准机跟着换波特率（[决策 256](../../tables/DECISIONS.md)、[决策 257](../../tables/DECISIONS.md)，`$PORTTOOL/src/ptpanel/sweep.go`） | 同功能，按 demo 的 `pt.caps` |
| 选了时长怎么跑 | 功能没有时长（[决策 139](../../tables/DECISIONS.md)）；用户级：先挨个跑「只测一次」的项和 DO 带负载；其余项同时跑满时长、每一轮都判，第一次不过全停。继电器和 AO 带负载不先跑，和其余项一起开始：继电器按时长跑完总次数、按标准机 DI 数到的实际次数判（[决策 130](../../tables/DECISIONS.md)），AO 带负载开着电流到时长结束、不问人。DO 带负载和继电器在同一条链上（下面「DO、继电器一条链」），不能同时跑：DO 先跑一遍，是决策 102「同时满载」的例外 | 同 |
| 对端 | AI / AO / DI / DO 和继电器的标准机项对端是标准机；DI / AI / DO / AO / 继电器可在端口卡头「测试方式」下拉里改成回环线束或外部仪器（C.3.6「测试方式」，[决策 196](../../tables/DECISIONS.md)、[决策 197](../../tables/DECISIONS.md)；DO 带负载和继电器经一条链测，见下面「DO、继电器一条链」），跑的时候不问人；勾了要标准机的项而连接区没接标准机，或某项在工装测试里没有自动测法（「标准机设置」里这一路没接标准机、继电器没串在 DO 上、对接的档位不匹配，多路的项是勾着的路一路都测不了，下面「标准机设置页」；标准机「不用」时所有要标准机的项），完整测试里那一步灰着、写明哪一项，不让开始（[决策 129](../../tables/DECISIONS.md)） | 同 |
| 挑哪些项 | 按跑的那一刻板子的 `pt.caps`；勾了的项板子没报它的端口，这一步判不过并提示取消勾选（[决策 257](../../tables/DECISIONS.md)） | 按 demo 的 `pt.caps`：上传 demo 后现问一次，demo 没报的端口同样判不过并提示 |
| 通过 | 勾了的项都跑了且合格；勾了却没测成（缺接线、转换器、KNX 接口）判不过，大屏红字提示取消勾选再重新开始（[决策 257](../../tables/DECISIONS.md)，`$PORTTOOL/src/ptpanel/notrun.go`） | 同功能 |
| 要人的项 | DO 带负载压降（`dout.drop`，逐路量）、DO PWM（`dout.square`，看示波器）默认不勾；勾上时卡片红字「需要人工」，跑到时大屏工位方块上问人（[决策 257](../../tables/DECISIONS.md)） | 同功能 |
| 模拟板上 | 能跑 | 第 6 步灰掉：模拟板没有 ST-Link 和 bootloader（C.3.3）。配置页照样能改，列出的项来自模拟板，也就是工装固件 |

**每个端口每一项**（「对端」「人填什么」两列是研发测试接法选人工时的，其他接法见 C.3.8（[决策 191](../../tables/DECISIONS.md)）；功能 / 老化 / 用户级里 AI / AO / DI / DO 固定由标准机测，不问人，见上表「对端」和下面「哪几项要标准机」。判据出自页头选的判据方案，默认 `station6-poweron.json`）：

| 端口 · 项 | 测什么 | 对端 | 人填什么 | 判据 | 三种测试里 |
|---|---|---|---|---|---|
| ETH 链路检查 `eth.link` | 读 PHY 型号、连接、协商速率 | 电脑网口（网线接电脑） | 无 | `eth-link`：PHY ID `0x0007C131`、连上、自协商、100 Mbit/s、全双工、MDIO 无错 | 三种都有，只测一次 |
| ETH 数据收发 `eth.xfer` | 先测下载（电脑 → 板子，`mode=sink`）、再测上传（板子 → 电脑，`mode=source`），各显示一个速率；再满速率回送：电脑尽力发，板子原样送回，算回送速率、丢包、延时（[决策 151](../../tables/DECISIONS.md) 第 1 条，做法见 B.9「上下行分开测」） | 电脑（TCP） | 可改端口号、IP（默认 DHCP） | `eth-down`：板子收到 ≥ 1 字节；`eth-up`：板子发出 ≥ 1 字节；`eth-throughput`：连上、板子不丢、电脑发出 ≥ 1、丢 0、错 0。上下行和回送速率按最大速度跑、只记录，不设下限（决策 178） | 三种都有；选了时长一轮轮重跑 |
| USB 枚举信息 `usb.info` | 不传数据，读板子的 USB 枚举状态和枚举过几次。工装固件开机就开 USB，所以到这一项时电脑已经枚举完；等第一次 `pt.start usb` 才开的话，Windows 冷枚举赶不上这一项的 1 秒 | 电脑 USB（线接电脑） | 无 | `usb-enum`：枚举状态 `cfg` | 三种都有，只测一次；和数据收发同属一个互斥组，但只测一次的项不和可重复的项互斥（先后跑），配置默认两项都勾（[决策 128](../../tables/DECISIONS.md)） |
| USB 数据收发 `usb.xfer` | 同 ETH（下载、上传、回送三段），走 USB 虚拟串口 | 电脑 USB | 无 | `usb-down`：板子收到 ≥ 1 字节；`usb-up`：板子发出 ≥ 1 字节；`usb-link`：枚举 `cfg`、不丢、电脑发出 ≥ 1、丢 0、错 0；速率按最大速度跑、只记录，不设下限（决策 178） | 三种都有；选了时长一轮轮重跑 |
| SD 识别卡 `sd.probe` | 插卡检测、卡的识别信息、容量、文件系统 | 无 | 无 | `sd-card`：插着、就绪、文件系统不是 `none` | 三种都有，只测一次 |
| SD 读写 `sd.rw` | 写 1 MB 测试文件读回逐字节比对；写卡速率、读卡速率分开显示（`sd.speed` 的 `write_bps` / `read_bps`，板子报字节/秒，面板按 KB/s、MB/s 显示，决策 151 第 1 条、决策 253） | 无 | 无 | `sd-integrity`：挂上、一致、无错；`sd-speed`：挂上、无错，速度只记录 | 三种都有；选了时长一轮轮重跑 |
| SDRAM 总线检查 `sdram.probe` | 起内存控制器，查数据线、地址线断没断、短没短 | 无 | 无 | `sdram-buses`：64 MB、就绪、数据线和地址线都好 | 三种都有，只测一次 |
| SDRAM 全片扫描 `sdram.sweep` | 64 MB 四种图案各写一遍读回比对；显示写速率、读速率（MB/s，按 `patterns × words_each × 4` 字节除以 `write_ms` / `verify_ms` 算，执行器加在结果里，字段 `write_mbps` / `read_mbps`） | 无 | 无 | `sdram-stress`：就绪、4 种图案、0 处不符；速率只记录 | 三种都有；研发里只测一次、不随时长重跑（目录 `once_rd`，决策 151 第 3 条）；老化 / 用户级选了时长一轮轮重跑（功能只跑单次，[决策 139](../../tables/DECISIONS.md)） |
| SDRAM 长时间读写 `sdram.hold` | `sdram` 保持会话：随机地址写、放 `wait` 毫秒、读回核对，一轮接一轮；卡上显示轮数、查过的、失败的、第一个出错的地址 | 无 | 可改放多久（`wait`，≥ 1000 ms：不刷新的单元也能保持几十毫秒，更短的话刷新没开也会测过；固件拒收、不夹到下限，`$BOOT/TestCase/porttool/porttool_sdram.c:33-34`、`:76-83`）、帧间隔（`period`） | `sdram-refresh`：就绪、轮数 ≥ 1、失败 0。帧数不够跑完一轮时执行器按 `wait` / `period` 补足（`ptlib` 的 `holdFrames`） | 研发、功能（[决策 139](../../tables/DECISIONS.md)）、用户级；功能、用户级里单次跑一整轮（写、放 `wait`、读回）就判（用户级见[决策 184](../../tables/DECISIONS.md)）。研发 SDRAM 的「可重复」组只有它，选了时长时会话一直开着、每帧都判 |
| DI 逐路电平 `din.level` | 被测板读 DI1–8 每路的 0 / 1：逐路只给这一路 24 V，只有这一路读到高 | 人工 | 不填数：照提示逐路把 24 V 接到这一路；可只走几路（`ch`） | 每路按判据步 `digital-in` … `digital-in-8`（这一路 = 1，其余 = 0），连续 3 帧对上算过 | 三种都有；工装测试里由标准机 DO 逐路给（[决策 129](../../tables/DECISIONS.md)） |
| AI 读数 `ain.read1` / `read2` | 每个测试点：人把信号源调到这一点，板子读数按板上 k、b 换算后和它比 | 人工 | 每个点信号源给的值；测试点 3–6 个可改 | 每点偏差在指标表的模拟量精度以内（`ai1-read` / `ai2-read`） | 三种都有；工装测试里由「标准机设置」里接到这一路的标准机 AO 给（两头同档才测，[决策 134](../../tables/DECISIONS.md)）；没接的勾着不让开始（[决策 129](../../tables/DECISIONS.md)） |
| AO 输出 `aout.out1` / `out2` | 每个测试点：板子按板上 k、b 输出，人量 | 人工 | 每个点表上的读数；测试点可改 | 每点偏差在指标表的模拟量精度以内（`ao1-out` / `ao2-out`） | 三种都有；工装测试里由标准机 AI1 / AI2 读（两头同档才测，[决策 134](../../tables/DECISIONS.md)） |
| AO 带负载 `aout.load` | 两路接负载，按填的值输出，每路量一次 | 人工 | 每路一个输出值（AO1、AO2 各一格；单位跟这一路登记的档位：电流档 mA、电压档 mV；研发和老化配置里都必填，没有默认值，[决策 129](../../tables/DECISIONS.md)、[决策 134](../../tables/DECISIONS.md)）；对端人工时每路量到的读数 | 和 AO 输出同一判据：每路偏差在指标表的模拟量精度以内（`ao1-out` / `ao2-out`，标准值是设的电流） | 只在老化：选了时长时开着电流跑满时长，时长到了、输出还开着时量这一次 |
| RS232 `rs232.peer` | 电脑和板子互发、逐帧比对；就是控制口 | 电脑（控制口的转换器） | 波特率、帧间隔 | `rs232-loopback`：不丢、收到 ≥ 1 行 | 三种都有；用户级 demo 一样切控制口波特率（A.9） |
| RS485 `rs485.peer` | 电脑经 USB-485 和板子互发、逐帧比对 | 电脑（连接区绑 RS485 转换器；转换器跟着这一项设给板子的波特率打开，命令框里 `pt.start` / `pt.set` 改了 `baud=` 也跟着重开，2026-12-14 起） | 波特率、帧间隔 | `rs485`：不丢、无乱码、无溢出 | 三种都有；选了时长一轮轮重跑。用户级：demo 的帧没有 `overrun`，「无溢出」只在帧里有这个字段时判；判据写「板子报了才判」，没报时结果写「板子没报，不判」 |
| CAN 对发 `can.peer` | 经收发器和线与对端互发帧 | 电脑（CANable） | 波特率、帧间隔 | `can-pc`：收到 ≥ 4 帧、无乱码、无总线错误 | 三种都有；选了时长一轮轮重跑 |
| DO 带负载 `dout.load` | 逐路只开一路（24 V 带负载），人量压降 | 人工 | 每路的压降 = 供电电压 − DO 端子电压（表笔接电源正极和 DO 端子直接读出）；可只走几路 | 压降不超过卡上的可调参数「压降上限」`drop_max`，默认取指标表 `dout.drop.value`（没有实测依据，上板量良品后再定，[PORT-SPECS.md](../../tables/PORT-SPECS.md)），清空就只记录不判（[决策 128](../../tables/DECISIONS.md)、[决策 164](../../tables/DECISIONS.md)） | 三种都有；工装测试里经继电器由标准机 DI 读高 / 低，不判电压（下面「DO、继电器一条链」） |
| 继电器开合 `relay.cycle` | 每路按吸合 / 断开时长开合到总次数，触点上接负载 | 人工（看负载） | 每路勾选、总次数；单次时另填吸合 / 断开时长或规定时长；跑完每路填负载实际开合了几次 | 每路负载反馈的实际次数 = 设定次数（[决策 130](../../tables/DECISIONS.md)） | 三种都有；选了时长时按时长跑完总次数（决策 123）；工装测试里由标准机 DI 数（下面「DO、继电器一条链」） |
| 温度 `temp.read` | 读两路板载温度和基准电压 | 无 | 帧间隔 | `temperature`：基准 2400–2600 mV、两路 0–60 °C | 三种都有；选了时长时会话一直开着，每帧都判 |
| 断开恢复 `eth.recover` / `usb.recover` / `rs232.recover` / `rs485.recover` / `can.recover` / `knx.recover` | 收发着的时候人拔线、再插回，记恢复用时和断开期间丢的帧（下面「断开恢复」） | 同这个口的收发项（KNX 无） | 不填数：照提示拔线、插回 | `<口>-recover`：恢复用时 ≤ 10 s、断开期间不复位（暂定，正式值由硬件工程师改方案文件）；丢帧只记录。方案里没有这一步就只记录（[决策 150](../../tables/DECISIONS.md)、决策 44） | 只在研发，只测一次 |

模拟板上 ETH 数据收发照常跑：电脑连模拟板在 127.0.0.1 开的 TCP 桥，和 `porttool run` 一样。USB 数据收发记「不过」（电脑这头发出 / 没回来是空的），RS485、CAN 对发记「出错」：对端是电脑上的真 USB 口和转换器，模拟板不碰它们（下面「模拟板」）。

**测试项目录**（`$PORTTOOL/src/ptitems`，`/api/items` 把它按当前板子的 `pt.caps` 过滤后交给页面）：

| 字段 | 是什么 | 为什么 |
|---|---|---|
| `id` | `<端口>.<项>`，如 `eth.xfer`；AI / AO 每路一项（`ain.read1`、`ain.cal1`） | 配置和记录按它记，换语言不变 |
| `port` | `pt.caps` 的端口名 | 板子没报的端口，它的项整条不出现 |
| `targets` | 要跑的固件目标：会话（端口 + 固定参数，如 `mode=mirror`）或一次性目标（如 `sd.probe`），可以几个 | 一项就是「怎么让固件做这件事」，参数里人能改的另列在 `params` |
| `once` | 只测一次，不随时长重复 | 决策 89 |
| `once_rd` | 只在研发里当 `once`；老化 / 用户级照旧随时长重复（SDRAM 全片扫描；功能只跑单次，[决策 139](../../tables/DECISIONS.md)） | 决策 151 第 3 条：研发看一遍速率和错误就够，老化要的是一遍遍压 |
| `stages` | 出现在哪几类：研发总有，另有功能 / 老化 / 用户级 | 研发是测试库，其余是从库里选的配置（决策 97） |
| `peers` | 对端：无 / 上位机 / 标准机 / 人 / 外部仪器（`ext`），第一个是默认，见下一行。研发里 AI / AO / DI / DO / 继电器的对端由接法定（C.3.8） | 要人回答的项在选了时长时先挨个跑（决策 102）；研发的接法见 [决策 191](../../tables/DECISIONS.md) |
| 默认对端 | 研发：AI / AO / DI / DO / 继电器跟接法（C.3.8，默认人工），CAN 对发是上位机；页面 `defaultPeer`（`shell.js`）。功能 / 老化 / 用户级：AI / AO / DI / DO / 继电器固定标准机（[决策 129](../../tables/DECISIONS.md)）；CAN 对发在配置里没选过的，每次按跑的那一刻接没接标准机定（`ptitems.DefaultPeer`，页面 `cfgDefaultPeer`（`stagecfg.js`）照它） | 决策 112、[决策 191](../../tables/DECISIONS.md)；CAN 没接标准机时默认标准机只会记 ERROR（用户 2026-10-14） |
| `ref` | 对端选标准机时，标准机上同时跑的目标（如 DI 逐路读电平时标准机跑 `dout`） | 标准机是面板的第二条板子连接，目录写明它跑什么（决策 103） |
| `human` | 对端选人工时人给什么：一个数（`number`，按判据判）或是 / 否（`yes_no`） | 人工填数是方案里的一种步骤（决策 103） |
| `exclusive` | 互斥组：同一端口里同组、且同为「只测一次」或同为可重复的项一次只能选一个；只测一次的和可重复的先后跑，不互斥（`ptitems.Excludes`，页面 `excludes`） | 同一个会话不能同时是两种模式（决策 102）；先后跑不会同时开两个会话（[决策 128](../../tables/DECISIONS.md)） |
| `criteria` | 判据出自哪几步：判据方案里的步骤 id，空表示数值还没定 | 判据只住方案文件，判只走 `ptcheck`，目录不存第二份（决策 77） |
| `pending` | 固件还没改好、或限值还没定时的说明 | 卡片上写明，不假装能测 |
| `recover` | 断开恢复项（下面「断开恢复」） | 它不按判据步跑，按自己的拔插流程跑，判据步只取 `checks`；`criteria` 里的步判据方案里没有时，`/api/items` 和排程把它当只记录（`ptlib.ForPlan`） |

板子时间不是测试项：连上后在连接区显示（`rtc.read`）。`pt.caps` 里没有测试项的端口记在目录的 `NotItems`，测试查「`pt.caps` 的每个端口要么有项、要么在这里」。

**晶振页**（[决策 160](../../tables/DECISIONS.md)、[决策 162](../../tables/DECISIONS.md)）：`rtc` 端口在研发测试的端口列表里叫「时钟（晶振）」，只在研发，对端无：

| 项 | 发什么 | 卡片上显示 |
|---|---|---|
| `rtc.lsefreq` 频率偏差 | `pt.run lse.freq`；可调参数 `minutes`（「开始」按钮放在它旁边，不在卡头）：单次（0）、1、10、60、一直（−1），时长内一次接一次地量（每次约 1 s；两次开始之间至少隔 1 s，模拟板回得再快也不会连着刷） | 最近一次的频率、偏差（ppm）；按时长量时另有一张「项目 / 预期 / 结果」表：量了几次（预期是时长内的次数）、已用时间（预期是设的时长）、偏差最小 / 最大（预期在 ±`ppm_max` 以内）、偏差平均、**漂移 = 最大 − 最小**（预期不超过 `drift_max`，跑完才打 ✅ / ❌，跑的时候只显示数），限值清空的行预期写「不判」；表下一条 ppm 随时间的曲线，竖向范围至少 ±1 ppm，所有值相同时线画在中间，不留大块空白；一句「偏差是这颗晶振和主晶振的差，不代表时钟准不准；主晶振的固定误差在漂移里互相抵掉」。可调参数另有 `ppm_max`（默认留空，只记录）、`drift_max`（默认 5），清空就不判（[决策 164](../../tables/DECISIONS.md)）。结论：哪一次 `ready=0`（停振）、`error=capture_missed`（丢捕获）或偏差绝对值超过 `ppm_max` 就不过，停在那一次；按时长量完漂移超过 `drift_max` 不过（单次和「一直」不判漂移）；量到头没停振、没丢捕获、没超限值就记「过」，限值都空着也一样（停振和丢捕获总是判，决策 164）。定了时长的中途按停止记「停下」，「一直」按停止记「只记录」（[决策 162](../../tables/DECISIONS.md)） |
| `rtc.lsemargin` 晶振驱动档与起振余量（决策 165、166） | 可调参数 `drv`：全部（默认）/ `low` / `mlow` / `mhigh` / `high`；`count`：次数（默认 1，1–100；「全部」是轮数，选一个档是量频率的次数）。每次重启发 `pt.run lse drv=<档>`，起振了接着 `pt.run lse.freq`；「全部」每一轮依次 `low`、`mlow`、`mhigh`、`high`，选一个档就把板子设成这个档并重启一次（记起振用时），再 `pt.run lse.freq` 量 `count` 次，**跑完留在这个档**（`count` 是量频率的次数，不是重启次数）；「全部」跑完最后档位不是 `mlow` 就再切回一次 `mlow`（中途按停止也切回）。卡上一行「当前档位」（进页、连上和每次跑完读 `pt.run lse`）和「恢复出厂档位」按钮（`pt.run lse drv=mlow`，出厂档是 `mlow`；只看板子当前的档位：不是 `mlow` 就醒目、可点，是 `mlow`（或还没读到）就灰着，不看别的）。**开始按钮放在「档位」下拉框旁边，不在卡头**：档位选「全部」时按钮写「开始」，选别的档时写「设置」。说明文字分行分段，每段一件事 | 结果表上面先写本次设置：档位、次数、起振用时上限；表下一行写判定依据（「中低档起振用时 最大 X ms，上限 Y ms」）；中低档那一行的重启次数在「全部」时比轮数多 1，表下一句说明多的那一次是最后切回的；每个跑过的档一行：重启几次、起振几次（没起来或退回 `mlow` 的次数）、起振用时最小 / 最大 / 平均（ms）、频率偏差最小 / 最大 / 平均（ppm）。结论：所有 `mlow` 的重启（含最后切回的那一次）都起振、没退回、用时在 `start_ms_max` 以内算过，超了或没起来不过；其余档只记录。`start_ms_max` 默认 2000，取 DS12110 `tSU(LSE)` 的典型 2 s（手册没有最大值），清空就不判（[决策 164](../../tables/DECISIONS.md)）。要手动设一个档，选这个档、次数 1 |

**测试项怎么跑：研发测试各组的「开始」和工装完整测试的「配置完成，开始测试」**（[决策 97](../../tables/DECISIONS.md)、[决策 102](../../tables/DECISIONS.md)、[决策 103](../../tables/DECISIONS.md)；排程在 `$PORTTOOL/src/ptlib`，HTTP 在 `src/ptpanel/library.go`、`ask.go`，页面 `web/js/library.js`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 一项跑哪几步 | `criteria` 列的判据方案步骤原样拿来，卡片上改过的参数盖掉同名参数，交给执行器 `ptseq`；`criteria` 为空的项照 `targets` 发命令、只记读数不判。按对端挑步：前面那条 `on: "ref"` 陪跑步只在对端是标准机时带上；`UserReading` / `UserConfirm` 只在对端是人时跑；带 `peer` 的步只在对端是上位机时跑，这时有陪跑步的那条不跑。步骤的 `mode` 不在板子 `pt.caps` 的 `limits=` 里时这一步不跑（demo 没有 `sink` / `source`，A.9） | 判据只住方案文件、只由 `ptcheck` 判（决策 77）；一项的几种对端在方案里各有各的步 |
| 参数 | 只有目录 `params` 列的能改；开始前按板子 `pt.caps` 的取值范围查，不合就不开始并说出哪一项。范围是一串可选值的（波特率、`val`）在卡片上是下拉框，RS232 的 230400 旁写「看转换器」 | 和方案离线校验同一个出处 |
| 对端选「人」 | `yes_no`：跑完问是 / 否（`reset.cause` 先问，要人先按复位键）；`number`：会话开着时问一个数，判据里有 `UserReading` 就按它判，没有只记 | 决策 103 |
| 对端选「标准机」 | 功能 / 老化 / 用户级，和研发接法选标准机时（C.3.8，[决策 191](../../tables/DECISIONS.md)）；没有陪跑步、或没接标准机，记 ERROR，不拿被测板代跑 | 同执行器的规矩（PRODUCTION-FRAMEWORK.md「在标准机上跑」） |
| AI 读数 / AO 输出 | `ain.read*`、`aout.out*` 研发接法选人工时逐点问人，第 2 / 6 步和研发接法选标准机、互相连时由标准机（互相连是本板自己）自动给标准值，都按板上 k、b 换算后判，见 C.3.2「读数 / 输出项」 | 一条服务端路径，研发和第 2 / 6 步都走它 |
| 校准项 | `ain.cal*`、`aout.cal*` 只在研发测试里有，在 AI / AO 卡的「校准」块上由页面逐点做（下面「AI / AO 卡片」）；服务端收到校准项记 SKIPPED | 走查和拟合归 C.3.2（决策 97） |
| 单次 | 勾的项按目录顺序各跑一遍 | |
| 选了时长 | 先挨个跑「只测一次」和要人回答的项（只在研发；继电器开合除外，见下面「继电器开合」，决策 123）；再让其余项同时跑满时长：被测板上不带对端、端口上只有它一项的会话一直开着，等够那一步的 `frames` 帧后每帧都判；其余项（`pt.run`、带对端、陪跑、同一端口几项）在各自端口上一遍遍重跑。工装测试里 DO 带负载不进这一段，先挨个跑（「DO、继电器一条链」）。第一次不过就全停、点故障灯（研发测试只停这个端口页的测试，决策 205）；看门狗、复位 / 断帧检测、倒计时都用持续测试那一套（`hold.go`，C.3.1），看门狗由同时在跑的时长测试共用 | 时长内各端口同时满载 |
| 不过之后 | 研发测试单次跑：其余项照跑；功能 / 老化 / 用户级和时长段：停，没跑到的记 SKIPPED | 研发要看全貌；配置失败即停（决策 89） |
| 没勾的项 | 记 SKIPPED | 报告里看得出哪些没测 |
| 每项结论 | 通过 / 不过 / 超时 / 出错 / 只记录 / 跳过 / 停下 | `ptreport` 的结论加「只记录」 |
| 多路的项 | AO 带负载（AO1、AO2）、DO 带负载（DO1–8：人工逐路或工装链）、DI 逐路电平（DI1–8：人工逐路或标准机逐路）、继电器开合（勾了的 RY）、温度（温度1、温度2）、研发 AI / AO / DI / DO 卡的会话（AI1、AI2，AO1、AO2 两路都记，DI 逐路电平 DI1–8、编码器计数 4 组，DO 一张输出表按模式记带负载 / 翻转 / PWM DO1–8（决策 212），只记勾了的路，[决策 137](../../tables/DECISIONS.md)）每一路一个结果（通过 / 不过 / 停下 / 出错），没有整项的结果。AI / AO 读数 / 输出本来就是每路一项 | [决策 129](../../tables/DECISIONS.md)「多路」：用户 2026-10-15「多路的就没有整项，不要整项，就是每项有自己的状态」 |
| ↳ 每路怎么记 | `ptlib.Channels` 列出路，`State.Chans` / 报告 `StepResult.Channels` 各路一条，卡片上每路一个结论标签、原因写在那一路后面（多路的项不再写整项原因），结果表、「正在进行」、日志、步号每路一行。用到结论的地方都看各路：端口结论、子测试过没过（有一路不是通过就不过）、完整测试的记录。带时长时每一路记最后一轮的结果，第一次不过就停 | |
| ↳ 测不了的路 | 整项还没跑就被拒（没接标准机、档位不匹配等）时每一路记同一个原因；只有一部分路没接时按路分开（如 AO 带负载 AO1 接了照常测、AO2 没接记「没接标准机」）；DI 逐路电平、DO 带负载、继电器开合同一条规矩：有一路能测，完整测试就放行，没接的路各记「没接标准机」、档位不匹配的路记「出错：档位不匹配」（[决策 134](../../tables/DECISIONS.md)），被测板这一路的校准档位和配置档位不一致的路记「出错：校准档位不一致」、不去测，能测的照常测；一路都测不了才不让开始（`refCannot`） | |
| 卡片布局 | 卡头最右一个「说明」按钮：目标（一两句）、测试方法（能分步的写 1、2、3 编号步骤，[决策 174](../../tables/DECISIONS.md)）、判据说明、「在这项测试里怎么跑」默认收起，点开看（[决策 195](../../tables/DECISIONS.md)）。左边：对端、可调参数（没有可调参数就不画这一行，决策 117；每个参数自己一行，决策 195）；右边「测得的数值」是一张「项目 / 预期 / 结果」表：每条判据一行，只列选中对端的判据，同配置页（没跑时结果空着，跑完带 ✅ / ❌），板子回报的其余字段也各占一行、预期空着；网口、USB 的其余字段只留看状态的几项（地址、模式、连上没有、USB 状态），其余（收发字节数、板子瞬时速率、主循环频率、往返时间、PHY 寄存器原值、断开恢复的断开时长和断开期间丢的帧等）收进表下一个默认收起的「其他读数（排查用）」，点开才看，报告里照常全记（用户 2026-12-14：「主要的项显示，次要项可以折叠」；断开恢复的丢帧数也折叠，用户 2026-12-16）；表下是错误提示；不再单列判据框，也不再单列读数原文。工装完整测试的子测试里右边只有「判据」：「项目 / 预期」两列，没有结果和状态。**卡上一切小灰字说明（参数帮助、方块说明、列头注解、按钮静态说明）都不直接显示，收进它旁边一个小「?」，鼠标移上 / 聚焦 / 点一下才显示（`gear.js` 的 `Qmark` / `Help`，样式 `.qmark`/`.qtip`，[决策 216](../../tables/DECISIONS.md)，由决策 213 的「?」推广到全面板）；「说明」按钮仍只收展目标 / 测试方法这类成块的解释。错误、警告、实时读数 / 结果 / 状态、区段标签仍直接显示；空状态占位句统一换成短横 `—` 加一个「?」** | 决策 113、116：一个数只在一处看；决策 125：配置页不显示测得的数值；决策 216：小灰字一律收进「?」 |
| 两组「开始」 | 卡片分两组（决策 115）：上组——目录里 `once`、问人、看 60 秒的项，没有组头；下组「按时长跑」——其余项，组头有测试时长。面板上不写「只测一次」：组头、卡片徽章、配置页提示里都没有这几个字（[决策 151](../../tables/DECISIONS.md) 第 2 条）。研发 AI / AO / DI / DO 四张卡不分这两组、没有「开始」（[决策 137](../../tables/DECISIONS.md)）。跑法照「测试项怎么跑」 | 一次性的检查和要跑一段时间的项分开，点下去就知道要跑多久；只测一次的项一次跑一张，少一步勾选 |
| ↳ 研发和完整测试里 | 研发测试里上组不要勾选框，每张卡片名字右边一个「开始」，只跑这一张，跑的时候这张卡的按钮变「停止」、其余灰掉（决策 116）；下组照旧勾选、组头时长和「开始（N 项）」，只跑本组勾了的（`/api/lib/start` 只把本组的项标 `on`），按选的时长跑，跑的时候卡上怎么写见下面「时长测试看得懂」。工装完整测试的子测试里两组只是标题、都留勾选框，组头没有「开始」和时长（[决策 125](../../tables/DECISIONS.md)，时长在第 ② 层） | |
| 时长测试看得懂 | 研发「按时长跑」组跑起来时，每张在跑的卡右边最上面一块写：正在测什么（项目名 + 目录里「目标」那一句，决策 174）、已用 / 总时长（`m:ss` 或 `h:mm:ss`，「一直」只写已用）、第几轮、上一轮的结论和关键数（板子回报的字段，没过的判据先列，最多 4 个）。一轮：一遍遍重跑的项跑完一遍算一轮；一直开着的会话每 60 s 算一轮（写这一轮判了几帧），中途不过立刻记这一轮。不写累计不过几轮：时长段第一次不过就停。数据在 `ptlib.State.Round`（`/api/lib` 的 `states[id].round`，`total_s` 是总时长）。日志一轮一行（页面在轮数变了时写一行「面板」类的摘要）；时长测试进行中板子的采样帧和 OK 应答归「时长测试逐帧」那一类，默认不显示，勾上就回来，导出照样全有。继电器开合不算轮，卡上照旧写「已开合 k / N」 | 用户：「选择时长的测试，不知道测量时间和测试内容。（log快速的增加，但是对于人来说没什么可读性）」（[决策 151](../../tables/DECISIONS.md) 第 2 条） |
| 强制释放端口 | 研发测试右边「开始」那一排最后一个按钮，什么时候都能点（`POST /api/release`）：停掉正在跑的测试项和命令框开的会话，关掉面板开着的所有对端口，日志里一口一句说关了哪个；关完还打不开的口（被别的程序占着）也说出来 | 测试结束时对端本来就关，这个按钮管关不掉的时候（[决策 168](../../tables/DECISIONS.md)） |
| 页面怎么更新 | 面板全部用 Preact + htm 画，只用这一种写法（[决策 207](../../tables/DECISIONS.md)，库在 `web/js/vendor/`，挂载点 `web/js/pv.js`）：右边、左边端口列表、连接区、模板窗口、大屏都一样，刷新时只改变了的地方，输入框、下拉框、按钮、滚动、展开的说明都不被打断；配置页的卡在 ⑤ 和有测试在跑时自己画成只读 | 整块重画会拆掉正在输入的框和正在按的按钮：别的端口在跑时页面每 0.5 s 刷新，人输不进字（用户 2026-11-30）；只留一种写法，改的人不用懂两套（用户 2026-11-30） |
| AI / AO 卡片 | 研发测试里每个端口一张（[决策 117](../../tables/DECISIONS.md)，取代决策 114 的四张），做法见下面「AI / AO 卡片」 | 一路从设点、读数、误差到拟合、存档在一张卡上看完；点「开始」才读、按一下才出信号（决策 137）；校准和实测各自起停、不用勾，看按钮颜色就知道哪块在读、在出（决策 151） |
| DI / DO 卡片 | 研发测试里每个端口一张（[决策 119](../../tables/DECISIONS.md)），样子同 AI / AO 卡片，做法见下面「DI / DO 卡片」 | 四类端口一个样子，人学一次（2026-10-13 用户）；输入点「开始读取」才读、输出按一个按钮、通道用复选框（决策 137）；逐路电平一次看全八路，不用先勾（决策 151） |
| 页面记住什么 | 每种测试各记各的，切端口、切测试项、切测试类型、刷新页面、换语言、重开面板都不丢（2026-10-13 用户）：三种配置照旧记在 `porttool_stagecfg.json`；研发测试（勾选、可调参数、两组时长、AI / AO 的点和目标值和表上读数、DI / DO 的标准值、AI / AO / DI / DO 各表每路的勾选（`chk|<表>|<路>`）、DO 翻转计数填的次数和 PWM 行）和工装完整测试勾的步记在 exe 旁边的 `porttool_pagememo.json`，按测试类型分开存（`/api/memo`），一改就存；不分测试类型的界面状态（左栏宽度、研发日志栏宽度、上次的测试类型）记在同一个文件的 `ui` 一节。面板在本机记的界面状态只进这一个文件，不用浏览器存储（[决策 162](../../tables/DECISIONS.md)）；研发每个端口最近一次测试的时间、结果和日志也记在这里（下面「离开端口页」）。不记：安规的 SN 和答案（每块板不同） | 人切来切去时已选的不该没了 |
| 填数超量程 | 任何不合法的数（超出这一路档位的下限 / 满量程、不是数、格式不对；AI / AO 的点和目标值、表上读数，DI / DO 的标准值，PWM 的占空比 / 频率，可调参数，时长；研发和三种配置都算）：格子变红、下面用大白话写范围，**不记下、不发给板子**，红着的时候「开始」「输出」「记录该点」「输出该点」都拒绝；上次记下的好值留着（2026-10-13 用户：「非法数值提示，并无法记录」） | 用户截图里电压档收下了 200000 mV |
| ↳ 服务端再查 | `/api/memo` 只存合格的格子、拒绝的点名报回；`/api/stagecfg` 拒收超出这一路所有档位范围的测试点。页面按当前登记的档位查，服务端按这一路所有档位里最宽的范围查（服务端不为查一个数去问板子） | |
| ↳ 下限 | 这一档能设的最小值（C.3.2「档位与换算」）：AO 4–20 mA 档码值 0 时约 4.86 mA（从档位表算，不写死），比它低的目标值、测试点、AO 带负载的输出值同样标红，写「低于这一档能输出的最小值（约 4.86 mA）」；跑的时候服务端按这一路登记的档位再查一遍（读数 / 输出项的点、标准机 AO 要给的点、AO 带负载的输出值、手动输出），低于就拒收，记 ERROR、原因同一句（[决策 136](../../tables/DECISIONS.md)） | |
| 测试类型不编号 | 面板上测试类型只写名字：左边菜单不带序号，工装完整测试第 ② 层的三块写「功能测试」「安规测试」「用户级功能测试」，日志和续跑提示也写名字（[决策 122](../../tables/DECISIONS.md)）。文档、代码、`stage6/` 照旧用「第 N 步」 | 序号对看面板的人没有意义 |
| 配置里的 AI / AO / DI / DO | 功能 / 老化 / 用户级的配置页里，这四个端口也用研发那样的卡（[决策 121](../../tables/DECISIONS.md)，`web/js/cfgcard.js`），做法见下面「配置里的 AI / AO / DI / DO」 | 研发和配置一个样子，人学一次 |
| SD 文件传递 | 研发测试 SD 端口「只测一次」组的最上面一块，在读写测试之上（一次性的，[决策 120](../../tables/DECISIONS.md)）：卡头「走哪条线」网口 / USB；「写文件到 SD 卡」选电脑上的文件、填卡上的名字（只收 ASCII），点「写入」，表里两行判：写入字节数、读回 CRC32，旁边写速度。协议见 B.11 | SD 卡要能和电脑互传文件才看得出读写真的通（2026-10-13 用户） |
| ↳ 卡上的文件 | 列名字 / 大小 / 修改时间，每个文件「查看」（文字显示前 4 KB，其余十六进制）、「存到电脑」、「删除」，「安全拔卡」后可拔卡插电脑。连接区那条线若接着对端，传递时先断开它并在日志里说 | |
| 离开端口页 | 研发测试的每个端口页（不只 AI / AO / DI / DO，[决策 137](../../tables/DECISIONS.md)）。离开（换端口、换测试类型、关页面）时把这一页这一轮的结果（各项的结论和每路结果）、日志（这次在这一页时日志窗里的行，不含采样帧，最多 200 行）和最近一次测试时间存进 `porttool_pagememo.json`；这一次在这一页没测过东西，就不覆盖上次存的。DO、AO 输出和 DI、AI 读数换端口时不停（[决策 204](../../tables/DECISIONS.md)，下面「研发四张卡的会话」）；换测试类型、关页面时停，按勾了的路判并记下结果（关页面是尽力而为） | 用户 2026-10-16：「离开窗口，之前填过的值还在，但是测试要重来」「各个端口的页面上都记一下最近一次的测试时间」 |
| ↳ 存法和回来时 | 键 `snap|<板子 UID>|<端口>`：测试记录按板子分开，换板后这一页的结果、日志、时间是空的；填的值不分板、本来一改就存。回来时页头那一块（端口名下面，[决策 139](../../tables/DECISIONS.md) 第 1 条）写最近一次测试时间、存下的结果和日志（日志默认收起），填过的值照旧；读数和输出都不开，要人重新点 | |
| CAN 分析（高级窗口） | `can.bus` 只在研发测试，对端只有「电脑」（CANable），做法见下面「CAN 分析（高级窗口）」 | 决策 111：两边都看到，才说得清板子的 CAN 口好不好；决策 151 第 7 条：停发、关窗不用去找结束 |
| KNX 分析（高级窗口） | `knx.live` 只在研发测试，对端只有「电脑」（KNX USB 或网络上的 KNXnet/IP 接口，决策 221），做法见下面「KNX 分析（高级窗口）」；原来的「收发整帧」（`knx.frames`）并进来，连续发 60 秒在窗口里做（[决策 220](../../tables/DECISIONS.md)） | 决策 151 第 8 条：电脑经 KNX USB 接口接进同一条总线，两边都看到才说得清板子的 KNX 口好不好；决策 220：坏帧刷屏时也要看得到板子收到了什么 |
| DI 编码器计数 | `din.quad` 只在研发测试、对端只有人工：DI 卡片的「编码器计数」块（上面「DI / DO 卡片」；原名「正交计数」，[决策 151](../../tables/DECISIONS.md) 第 4 条改名，项 id 不变），「开始读取」后数，四组计数和漏数随帧显示，人填送了几步（A 或 B 变一次算 1 步，1 个完整脉冲 = 4 步），停止读取时按它判（[决策 128](../../tables/DECISIONS.md)、[决策 133](../../tables/DECISIONS.md)、[决策 137](../../tables/DECISIONS.md)） | 只能人数（C.3.8）；「编码器」比「正交」更像人嘴里的叫法（决策 151） |
| 继电器开合 | 一张卡 `relay.cycle`，每种测试类型都有，做法见下面「继电器开合」 | [决策 123](../../tables/DECISIONS.md)：板子计时、计数、跑满自己停，电脑断开也不会多开合 |
| DO 翻转计数 / DO 方波 | 两项分开，都只在研发测试接法选人工时（C.3.8）。都在 DO 卡的一张「输出」表里按每路选模式：翻转是某路选「翻转」，方波是某路选「PWM」（上面「DI / DO 卡片」，[决策 137](../../tables/DECISIONS.md)、[决策 206](../../tables/DECISIONS.md)、[决策 212](../../tables/DECISIONS.md)） | 板上没有 DO 回读，翻转次数只能由对端数；PWM 频率远高于 DI 采样周期，只能看示波器 |
| ↳ 怎么跑 | `dout.blink` 让勾了的路 `mode=blink duty=255` 翻判据步 `dout-blink` 的 `frames` 次（6）后自己停，人填每路数到几次，按判据步 `dout-blink-seen`（5–7）判；`dout.square` 按勾了的路的 `res` / `duty` / `freq` 出 PWM（`mode=hold`，决策 101），人看示波器每路选对不对 | |
| 指示灯 | `led.blink`：先 `pt.run led.blink`（PE2 闪 6 下，判据步 `indicator-drive` 判驱动），再在问人期间由面板每 0.5 s 发一次 `pt.led fault=1` / `fault=0` 让灯一直闪，人答完关灯；卡片和问题都点名主控板（最上面那块）角上的绿灯 **LED3**（旁标 HBEAT），并说明 BOOT0 键旁常亮的一绿一黄是电源灯（[HARDWARE-FACTS.md](../../hardware/HARDWARE-FACTS.md)「主控板上的三个 LED」） | 只闪 6 下，人看的时候灯已灭（2026-10-13 真板子）；只说「系统指示灯」，人分不清三个灯里哪个 |
| DO 带负载（研发） | 只在研发测试（[决策 129](../../tables/DECISIONS.md)）。DO 卡「输出」表里选「带负载」的路（[决策 137](../../tables/DECISIONS.md)、[决策 206](../../tables/DECISIONS.md)）：「输出」把勾了的路满占空比开着（`pt.set dout duty=n:255`，其余 0），人填每路「测量值」= 供电电压 − DO 端子电压（如 24.0 V、23.9 V 填 0.1），按卡上的可调参数「压降上限」`drop_max`（默认取指标表 `dout.drop.value`；清空就只记录不判，[决策 164](../../tables/DECISIONS.md)）用 `ptcheck` 标对错，输出开着时改它，已填的路当场重判；「停止输出」时关掉并按勾了且填了的路记结果，没填的路不判（[决策 151](../../tables/DECISIONS.md) 第 9 条）。卡上没有采样周期：输出一直开着，周期只管「板子输出」那列多久刷新，不影响判定（用户 2026-11-26） | 输出开着带负载时量；决策 108「输出值显示」 |
| ↳ 其余 | 服务端逐路走的 `dout.load`（`$PORTTOOL/src/ptlib/drop.go`）还在，面板不再用。工装测试里改走「DO、继电器一条链」 | |
| DI 逐路电平（研发） | 只在研发测试（[决策 129](../../tables/DECISIONS.md)）。DI 卡「逐路电平」块（[决策 137](../../tables/DECISIONS.md)）：点「开始读取」开会话，八路全读，人给各路加或不加 24 V、每路选标准值，板子读到的和它相等就对；停止读取时八路都记结果，没选标准值的路记「停下」，八路都没选也照样八路记「停下」（[决策 151](../../tables/DECISIONS.md) 第 4 条：没有勾选框） | 读数在一张表上随帧看，比逐路问人直接（决策 137） |
| ↳ 其余 | 服务端逐路问人的 `din.level`（`$PORTTOOL/src/ptlib/dinwalk.go`）还在，面板不再用 | |
| AO 带负载输出 | `aout.load` 的「输出值」每路一个（参数名 `out1`、`out2`，取代两路共用的 `ma`：两路档位可以不同；旧配置里的 `ma` 读进来时填进两格；单位跟这一路登记的档位：电流档 mA、电压档 mV；研发和配置里都必填，空着不让开始，决策 129、134；超出这一路档位的满量程也不让开始）是上位机的参数，不发给板子。实现在 `$PORTTOOL/src/ptlib/aoload.go` | [决策 106](../../tables/DECISIONS.md)；和 C.3.2「读数 / 输出项」同一条换算；判据同 AO 输出（[决策 128](../../tables/DECISIONS.md)，用户 2026-10-14） |
| ↳ 怎么跑和判 | 开始时现发 `pt.cal` 取两路 AO 的 k、b，按 `(目标 − b) / k` 算成 DAC mV（电流档再乘 102.4）发 `pt.start aout`；输出开着时每路量一次：对端人工（只在研发）时问人量 AOn 填读数，对端标准机时标准机 AI1 / AI2（电流档）读 AO1 / AO2、按它自己的 k、b 换算后自动填；偏差 =（读数 − 这一路设的值）÷ 满量程，按方案 `ao1-out` / `ao2-out` 判（指标表的模拟量精度），两路都过才过。选了时长时开着电流跑满时长，时长到了、输出关之前量这一次。板上没校准值就记「没校准」（ERROR） | |
| 没填和必填 | 研发测试里要人填的读数有一路没填，这一项记「停下」（有一路填了且不对，照样记「不过」；DO 带负载没填的路不判，[决策 151](../../tables/DECISIONS.md) 第 9 条）；功能 / 老化 / 用户级的目标值开始前必填（AO 带负载的输出值空着，研发「开始」拒绝、完整测试里那一步灰着不让选；测试点格子空着就显示默认点），实际值由端口自动输出、读入比对 | [决策 129](../../tables/DECISIONS.md) |
| DI / DO / AI / AO 一个规矩 | 研发测试按接法（C.3.8）：人工时人加信号或量了填，面板自动判过 / 不过；功能 / 老化 / 用户级（[决策 129](../../tables/DECISIONS.md)）里标准机给信号或读数自动填入并判。没有只记录的 DI / DO / AI / AO 项（DO 带负载的压降上限、关断时端子电压上限取指标表 `dout.drop.value`、`dout.low.max_v`，上板量良品后再定） | [决策 128](../../tables/DECISIONS.md)，用户 2026-10-14：「DO跟AO一样 DI AI也都是这样」；[决策 133](../../tables/DECISIONS.md) |
| 人代替标准机 | 研发测试接法选人工时，由人做标准机那一侧的事（[决策 108](../../tables/DECISIONS.md)、[决策 133](../../tables/DECISIONS.md)）：AI / AO / DI / DO 四张卡的读数和输出是一套会话（下面「研发四张卡的会话」），卡片随每帧刷新，人在表上填标准值，对错当场标出。离开这个端口页、「停止读取」或「停止输出」时只按勾了的路判（DI 逐路电平八路都判）：有一路不对算不过（编码器计数另要漏数为 0）；勾了没填的路记「停下」（用户 2026-10-15：「停止就停止呗」，[决策 129](../../tables/DECISIONS.md)；DO 带负载没填的路不判，[决策 151](../../tables/DECISIONS.md) 第 9 条）；每路都填了、全对上才算过；一路都没勾的表不记 | 演示前还没有第二块板当标准机 |
| 四张卡的会话只在研发里 | 工装完整测试里勾到 `ain.live` 这类会话项记 SKIPPED（原因「人工实时项只在研发测试和配置里跑」）；工装测试里 AI / AO / DI / DO 对端固定标准机，不问人（[决策 129](../../tables/DECISIONS.md)） | 完整测试是无人值守的门槛，一个等人的会话会卡住它 |
| 运行日志路径 | 持续运行期间，「开始」下面除了已测 / 还剩，再写运行日志文件的路径（`GET /api/lib` 的 `log`） | 决策 106：跑几小时的中途要能找到日志 |
| 发 / 收 / 丢计数 | `loop=ctrl` 端口的卡片上，这三个数旁边写明「只说明控制口活着，不是这个口的结论」 | [决策 9](../../tables/DECISIONS.md)：回环走控制口，这三个数和端口好坏无关 |
| 换判据方案 | 页头换方案后，服务端清掉所有卡片结果和端口结论，日志写一行；有测试在跑时拒换 | [决策 30](../../tables/DECISIONS.md)：旧结论是按旧限值判的，留着会被当成新方案的结果 |
| 端口结论 | 有一项（多路的项看每一路）不过就不过；全过才过；有没判的项就是「未判」。KNX 只记录的诊断（`knx.bus`）和判据方案里没有判据的断开恢复项不算进端口结论；有判据的断开恢复项同其他项 | 决策 103；[决策 150](../../tables/DECISIONS.md)「限值」 |
| 断开恢复 | `<口>.recover`，做法见下面「断开恢复」 | [决策 150](../../tables/DECISIONS.md) |
| 问人 | 通用接口：`GET /api/ask` 读当前问题，`POST /api/ask {"id", "yes" \| "value" \| "stop"}` 回答；一次只有一个问题，页面在卡片外的固定框里问；`kind` 是 `wait` 的问题不要人填，只有「停止」，由板子的读数结束（`din.level` 人工逐路走） | 卡片随结果重画，输入框放里面会被冲掉 |
| 接口 | `POST /api/lib/start {"stage", "duration": "once" \| "1"–"4" \| "forever", "items": [{"id", "on", "params", "peer"}]}`；`GET /api/lib` 读进度和结果（运行中页面每 0.5 s 读一次，读完重画）；`POST /api/lib/stop` 停。只有研发测试调它；工装完整测试走 `/api/full/start`（C.3.3） | 一个排程 |
| 工装完整测试 | 第 2 步经 `Server.RunItems`（`stagecfg.go` 的 `ItemRunner`）走同一套排程，结果同样上卡片 | 一份执行逻辑 |
| 模拟板 | 不开任何真串口、不找真 USB CDC：要这两种对端的项不过（电脑这头的数是空的）或出错（没绑转换器）。TCP 对端照开，连的是模拟板在 127.0.0.1 开的桥（用户 2026-11-23 定） | 模拟板自己演对端，开真口会碰到工位上别的东西；127.0.0.1 只连本机 |

**AI / AO 卡片**（研发测试；为什么见上表同名一行）：

| 部分 | 做法 |
|---|---|
| 卡头 | 项目名，没有「数据来源」（接法见 C.3.8），卡上没有统一的「开始读取」，校准块、实测块各一个「开始 / 停止」（[决策 151](../../tables/DECISIONS.md) 第 5、6 条，取代决策 137 在这张卡上的「开始读取」和勾选框） |
| 档位与换算 | 最上面每路一块（[决策 136](../../tables/DECISIONS.md)）：档位下拉就是档位登记，下面是跳线、标称公式、满量程、板上 k / b、最终换算和注意（C.3.2「档位与换算」），默认收起，下拉右边一个小按钮展开 / 收起，问题标记收起时也在下拉旁边；换档时正在读就按新档位重开读数会话 |
| 起停 | **AI 不自动读：校准块、实测块各一个「开始」，点了开读数会话（`ain.live`）、按钮变「停止」，再点就停（换端口不停，决策 204）；同一时间只开一块，开这一块先停另一块。AO 只在按按钮时输出。** |
| 按钮颜色 | 按作用上色（共用的类在 `web/panel.css`）：开始主色（橙）、停止红、「记录该点」「输出该点」蓝框，正在输出的点蓝底 |
| ① 校准 | 每路一块：6 行点表（点 / 读数（AI 是板子读到的值，AO 是人填的万用表读数）/ 误差 修正前 / 误差 修正后 / 按钮），一行就是一个点、没有勾选框；「修正前」是按标称公式、还没校准的偏差，「修正后」是拟合出 k、b 后这一点的残差（`got −（k·want + b）`），拟合前「修正后」空着（[决策 211](../../tables/DECISIONS.md)）；两栏都按占满量程的百分比，超过 ±1 % 标 ❌，只作参考、不影响拟合和保存，这句话写在校准块的说明里；表下一行汇总最大误差 修正前 → 修正后（「修正后」取 `/api/analog/fit` 的 `residual_pct_fs`，不另算）；「拟合」（最小二乘直线，给 k、b）、「暂存」「烧进板子」不变。有读数的行整行标绿、读数加粗 |
| ① 校准 · AI | 每行「记录该点」：要先点校准块的「开始」，校准块没在读时按钮灰掉并写原因；人把信号源调到这一点后点它，取会话里接着来的 8 帧原始读数求平均、按档位换成标称值，填进「板子读到的值」。拟合时取「点」当仪表值、读数当标称 |
| ① 校准 · AO | 每行「输出该点」：板子按标称输出这一点，每路同一时间一个点、AO1 和 AO2 可以同时输出（一个会话带两路，[决策 209](../../tables/DECISIONS.md)）；正在输出的那一行按钮变蓝底、字不变，再点一次就取消（这一路回 0，两路都取消了才停输出）；正在输出时改了这一行的点值，离开输入框后按新值再输出。人把表上的读数填进「万用表读数」。拟合时取帧里的标称输出当标称、人填的当仪表值 |
| 基准 | 卡头一个开关「片内 2.5 V / 外部」，发 `pt.run vref src=int\|ext`，旁边显示实测 VREF+（回复的 `mv`，读数时随 `!ain` 的 `vdda` 刷新），`ok=0` 标黄；切到外部前提示「选好再接线」，切回片内要先确认「外部基准已断开」。选择记在服务端，板子重连后、开任何模拟会话前重发（[决策 158](../../tables/DECISIONS.md)） |
| AI 换算 | 「换算后」仍按 2500 mV（同 C.3.2，板上 k、b 是在片内基准下拟合的）；选了外部时这一列标黄、写明不准。噪声统计的引脚毫伏按帧里实测的 VREF+（`vdda`，`ok=0` 时按 2500） |
| 噪声统计 | 实测块每路一行：最近 N 帧（默认 100，可改）的最小、最大、峰峰值、标准差，原始码和引脚毫伏各一份；「清零」按钮；切换基准时自动清零，免得两种基准的点混在一起 |
| ② 实测 | 每路一行，没有勾选框，两路都测；块头一个「开始 / 停止」。开始时现读板上 k、b（`pt.cal`）每路显示，没校准写「没校准，按标称」 |
| ② 实测 · AI | 通道 / 板上 k、b / 原始值 /「换算后」一列两行（标称公式的值在上、按板上 k、b 的值在下，[决策 211](../../tables/DECISIONS.md)，板子没校准值时下行写「没校准」不重复标称）/ AI 端子实际值（人用万用表量了填）/ 误差 / 对上没有，读数随帧刷新；端子实际值随时可改，改了误差和对错随即重算 |
| ② 实测 · AO | 研发里实测和带负载并成这一块：通道 / 板上 k、b / 目标值（单位跟这一路登记的档位）/ 板子输出（DAC mV → 标称公式的值 / 按 k、b 算出的端子值两行，[决策 211](../../tables/DECISIONS.md)，没校准值时写「没校准」不重复标称）/ 实际值（人填表读数）/ 误差 / 对上没有；「开始」要两路都填了目标值，开 AO 输出会话（`aout.manual`），按 `(目标 − b) / k` 给每路出各自的目标值（同「AO 带负载输出」的换算），输出中改目标值当场重出；实际值随时可改、误差随即重算；「停止」两路回 0 |
| 误差 | 换算后 − AI 端子实际值（AI）、实际值 − 板子输出（AO），占满量程的百分比按方案 `ai<n>-read` / `ao<n>-out` 的判据（指标表的模拟量精度）用 `ptcheck` 标对错；结果怎么记见下面「研发四张卡的会话」 |
| 研发以外 | 功能 / 老化 / 完整测试里不画这张卡，读数 / 输出项和 AO 带负载照旧（决策 107）；成员仍是目录里的单项（`ain.read1` … `aout.cal2`、`aout.load`），配置、校准存档和完整测试门槛不变 |

**DI / DO 卡片**（研发测试；为什么见上表同名一行）：

| 部分 | 做法 |
|---|---|
| 卡头 | 端口名，没有「数据来源」（接法见 C.3.8），没有「开始」（[决策 137](../../tables/DECISIONS.md)），表头和格子居中，端子范围照旧写在端口标题旁。每张表每路（组）一行带勾选框（DI「逐路电平」除外，[决策 151](../../tables/DECISIONS.md) 第 4 条），参数只对勾了的路生效，块里没有「通道」参数 |
| DI · 开始读取 | 卡最上面一个「开始读取」：点了开一个 `din mode=quad` 会话（`din.quad`：帧里 `v` 是八路电平，`g1`–`g4` 是四组计数），按钮变「停止读取」，再点就停（换端口不停，决策 204） |
| DI · 逐路电平 | 每路一行、没有勾选框，八路都读、都判：通道 / 板子读到（灯，随帧）/ 标准值（人选加的是高还是低）/ 对上没有；可调参数只有采样周期，是会话的 `period`（固件里八路共用），改了当场生效 |
| DI · 编码器计数 | 决策 151 第 4 条改名，原「正交计数」；表上一句提示：相邻两路 DI 组成一对 A / B 相，DI1+DI2 …，数步数和方向。每组一行：勾选 / 组 / 用的脚 / 板子数到 / 方向 / 送了几步（人填；A 或 B 变一次算 1 步，1 个完整脉冲 = 4 步）/ 对上没有，表下写漏数和「清零」（停了再开，计数从 0 起） |
| DO · 输出（一张表） | 带负载、翻转、PWM 合成一张「输出」表（[决策 212](../../tables/DECISIONS.md)，接决策 206），不再分两块。每路一行带勾选框；块头一个「输出 / 停止输出」只对勾了的路（没勾的路占空比 0；输出中改勾选、改模式当场重发，[决策 151](../../tables/DECISIONS.md) 第 9 条）。「输出」开 DO 输出会话（`dout.manual`，`dout mode=hold res=8 duty=0`）再按表改；「停止输出」停会话、八路全关 |
| DO · 每行的列 | 勾选 / 通道 / 模式（下拉：带负载 / 翻转 / PWM）/ 频率 / 占空比 / 板子输出 / 标准值或判据 / 结果。频率、占空比只 PWM 行能填（别的行写「—」）；「标准值或判据」跟着模式变：带负载填「供电 − 端子（V）」（如 24.0 V、23.9 V 填 0.1），翻转填数到几次，PWM 选示波器上对不对。共用参数在表上方：位数（八路共用，PWM 行按它判占空比和频率范围）、翻转周期、压降上限 |
| DO · 一次驱动 | 一个 `dout.manual` 会话：模式逐路 `mode=1:hold,3:blink`（带负载和 PWM 都是 hold，翻转是 blink）、占空比逐路（带负载 / 翻转满占空比 = 2^位数−1，PWM 各自的值，没勾的路 0）、频率逐路（只 PWM 行要）。带负载记进 `dout.load`（按压降上限）、翻转记进 `dout.blink`（翻 N 次后自己关，N 取 `dout-blink` 的 `frames` 6，按 `dout-blink-seen` 判）、PWM 记进 `dout.square`（人看示波器 yes/no）；服务端 `live.go` 的 `drop` / `blink` / `pwm` 三个 block 一个会话里同时判（`blockRefs`）。没填的路不判、不记结果（决策 151 第 9 条）。固件不改：`dout` 会话早就收逐路 `mode`、`duty`、`freq`，`res` / `period` 八路共用（`porttool_dout.c`） |
| DO · 值跟着改 | 人手驱动的值（PWM 行的占空比、频率、八路共用的位数）输出中改了、失焦就按新值热重发（`pt.set`），不停会话（[决策 210](../../tables/DECISIONS.md)）；占空比超 2^位数−1、频率超 256000 >> 位数照旧页面上标红、不送。判据参数（翻转次数、采样周期等）运行中锁住，停了才改 |
| 研发以外 | 功能 / 老化 / 用户级配置照旧用组卡 |

**配置里的 AI / AO / DI / DO**（功能 / 老化 / 用户级的配置页；为什么见上表同名一行）：

| 部分 | 做法 |
|---|---|
| 卡头 | 功能、用户级：「测试方式」下拉（回环线束 / 标准机 / 外部仪器），卡里只列选中方式的项（[决策 196](../../tables/DECISIONS.md)、[决策 197](../../tables/DECISIONS.md)，上表「测试方式」；不能选人工，[决策 129](../../tables/DECISIONS.md)）；老化写明测试方式是标准机。只有设置，没有「设置」「开始」——配置由工装完整测试来跑；照旧记在 `porttool_stagecfg.json`，项 id 不变 |
| AI / AO 每路一行 | 要测、通道、档位、摘要、测试点。测试点和拟合点重复时格子下提示、不拦（决策 107） |
| 档位 | 下拉；功能 / 老化 / 用户级共用一份，在哪一页改三种一起变，存在 `porttool_stagecfg.json` 的 `ranges`，没存过按决策 134 的默认档位；换档时这一路在三份配置里的测试点都回到新档位的默认；完整测试按这份档位测被测板（[决策 139](../../tables/DECISIONS.md)） |
| 摘要 | k、b、来源，点开看这一路完整的「档位与换算」；没烧校准值、校准时的档位和现在不一致、被测板和标准机这一路档位不匹配时标出来；后两种：单路的项完整测试不让开始，多路的项这一路记出错、其余照测（「多路的项 ↳ 测不了的路」）；标出的那句和拒绝原因是同一句（`Server.refCannot`，[决策 136](../../tables/DECISIONS.md)）。校准档位不一致也拦，因为照测会因校准值不对报不过 |
| 其余项 | DI / DO 各项、AO 带负载每项一行：要测、项目、可调参数。登记里没接标准机的项和标准机对接档位不匹配的项卡上写明，勾着时完整测试那一步不让开始。DO 带负载、继电器开合的行下写明经继电器由标准机 DI 读、失败时单独检查 DO 和继电器（「DO、继电器一条链」） |
| 卡下说明 | 只写测法和判据（[决策 139](../../tables/DECISIONS.md)）：AI 是标准机 AO 依次给每个测试点、被测板读、按板上 k、b 换算后比；AO 是被测板按板上 k、b 依次输出、标准机 AI 读回比；判据每点偏差在指标表的模拟量精度以内，满量程按这一路档位 |

**继电器开合**（`relay.cycle`；为什么见上表同名一行）：

| 部分 | 做法 |
|---|---|
| 在哪跑 | 每种测试类型都有；研发里随时改随时跑，功能 / 老化 / 用户级在配置页里填、由工装完整测试统一执行 |
| 每路一行 | 勾选、参数、运行中的「已开合 k / N」和当前吸合或断开（工装完整测试的子测试里没有这一列，决策 125）；每种测试类型里表头的勾选列都有一个全选框，勾了一部分时显示半选（[决策 151](../../tables/DECISIONS.md) 第 10 条） |
| 两种跑法 | 按间隔（填吸合保持、断开保持、总次数，算出用时）；按时长（填规定时长、总次数；每次开合用时 = 规定时长 ÷ 次数，吸合、断开各占一半，取整到毫秒）。只测一次时用按间隔 |
| 多路 | 并行（一个 `mode=cycle` 会话带全部选中的路）或串行（按编号一路一个会话，前一路 `done=1` 再开下一路） |
| 不让开始 | 参数框空着；吸合或断开不到 1000 ms。总次数超过 100 在框右边红字「仅提示：已超100，过多影响寿命」，不拦。工装完整测试里同样：配置里勾着这一项、却一个继电器都没选，或选中的继电器没填全（选了时长的按时长算出吸合 / 断开后再查），那一步开始前就灰着、写明原因（`ptlib.RelayNotReady`，下面「完整测试门槛」），不在跑到这一项时才报错 |
| 怎么判 | 照 [决策 130](../../tables/DECISIONS.md)：研发按接法（C.3.8）：人工时跑完每路问「负载实际开合了几次」、和设定次数比；互相连时开始前先提示确认 DI、DO 是好的；功能 / 老化 / 用户级由标准机 DI 数，不问人（下面「DO、继电器一条链」） |
| 选了时长 | 继电器不先跑，和其他项同时开始，固定按时长、规定时长取这项测试的时长（串行时各路平分），人只填总次数，不会超时长（决策 123）；跑之前由 `ptlib.RelayForDuration` 按当时的时长重算吸合 / 断开，改了子测试时长不用重填 |
| 停下和记录 | 别的项不过而全停时，继电器记「停下」、跑到的次数照记、不判；时长选「一直」时继电器跑满不结束整轮；报告每路记参数和实际跑到的次数，中途停下照实记 |

**CAN 分析（高级窗口）**（`can.bus`；为什么见上表同名一行）：

| 部分 | 做法 |
|---|---|
| 是什么 | 研发卡片会话那一套（`/api/lib/live`）：板子开 `can mode=bus`（B.10），PC 同时用 `slcan` 开 CANable，同一个波特率。只记录，不算进 CAN 端口结论；工装完整测试里跳过 |
| 窗口 | 卡片上没有「开始」，只有「打开高级窗口」（[决策 173](../../tables/DECISIONS.md)）：这一项没在跑、也没有别的测试在跑时，点它就开始这一项（只测一次、卡片上的参数）并弹出窗口；别的测试在跑时窗口照开，窗口里写「先结束正在跑的测试」（决策 171）。从上到下三块「① 总线上的两头」「② 发数据帧」「③ 收发记录」，最底下一行是「结束 CAN 分析」（决策 172） |
| 标题行 | 只有标题、「已开始，可以发送」和右上角的 ×：×（或按 Esc）只收起窗口，会话照跑；底部「结束 CAN 分析」停掉会话、释放 CANable，旁边写「关窗口不会停」（决策 151、172） |
| 出错 | 填错的那一格下面写红字，不发；别的失败（没在跑、别的测试在跑、开始失败、板子拒了）用当前语言的大白话红字写在标题下面一行，不只写在被窗口挡住的主页面消息栏；下一次操作成功就清掉（决策 171）。服务端照同样的规矩再查一遍，查出的格子错也写到那一格下面 |
| ① 总线上的两头 | 左「被测板」、右「电脑（CANable）」两个框，各写发了、收到多少帧和状态；被测板的错误状态是被动错误或已脱离总线、或者有最近一次错误时，框变红并写出最近一次错误（大白话）；被测板的发送 / 接收错误计数和漏报数不为 0 时才写；电脑那头转换器报过错时写次数。波特率下拉在两个框中间，改了立刻两边一起停了重开、表格和计数清零，没有单独的切换按钮 |
| ② 发数据帧 | 一张表单：先选「发送方向」（「被测板 → 电脑」或「电脑 → 被测板」），再填 ID（十六进制，0–7FF）、数据（十六进制，0–8 字节，空格可有可无），点「发送」。勾「连续发」才出现间隔和次数（1–10000，次数大于 1 时间隔最小 50 ms）；所选方向正在连续发时，「发送」按钮变成「停止」，点它停这个方向，会话不断；另一个方向照样能发（用户 2026-11-03） |
| 发完的结论 | 表单下面一行大字，跟着这一帧的比对走：等对方时写「等对方……」，对上写「对方收到了，内容一致」，没收到写「没收到这一帧」并在下面写被测板报的最近一次错误（大白话；上位机记住发送以来板子报过的错误，因为板子每读一次就清掉，只停留一帧）、电脑那头转换器报错的次数，再提醒查 CAN 线、H / L 是否接反、终端电阻；同 ID 不同数据写对方收到的是什么。连续发时跟最近一帧已有结论的走 |
| ③ 收发记录 | 按电脑收到的时间排两边发的和收的每一帧，列：时间、方向（「被测板 → 电脑」「电脑 → 被测板」是发出，「被测板收到」「电脑收到」是收到）、ID、数据、结果；最近 500 条，新的在上；列表固定高度、在列表里滚动、表头不动，窗口不会越来越长。上面有对上 / 没收到 / 内容不一致三个计数、「只看这个 ID」过滤和「清空」；没有暂停。每发一帧等对方 1 s：收到一样的标「对上了」，同 ID 不同数据标「内容不一致」并写出收到的，没收到标「没收到」 |

**KNX 分析（高级窗口）**（`knx.live`；为什么见上表同名一行；版面 [决策 220](../../tables/DECISIONS.md)）：

| 部分 | 做法 |
|---|---|
| 是什么 | 走研发卡片会话那一套（`/api/lib/live`）：板子开 `knx mode=frames ga=none`（B.12），电脑同时打开连接区（或窗口 ① 里）选的 KNX 接口：USB 或 KNXnet/IP 隧道（决策 221）。只记录，不算进 KNX 端口结论；工装完整测试里跳过 |
| 卡片 | 研发页 KNX 下这一项的卡片只有一行：勾选框、名字、「打开高级窗口」，别的都在窗口里（[决策 222](../../tables/DECISIONS.md)） |
| 窗口 | 点卡片上的「打开高级窗口」弹出并重新开始（决策 228）；窗口大小固定（默认约 1180 × 88% 屏高），右下角可拖着调，表里条数多少不改窗口大小；标题栏「开始 / 暂停」：暂停即结束会话（板子停 KNX、电脑断开接口），表格留着，再开始表格清空；**× 或 Esc 关窗口就结束会话**，页面刷新 / 关掉也结束（[决策 230](../../tables/DECISIONS.md)）；被拒、没在跑、开始失败的原因红字写在标题下面一行。从上到下三块 |
| ① 两头的状况 | 板子一格：没电（`bus=dead`，红）、接收线路异常（红，见下）、正常（绿），一句话；下面一行小字：完整报文 / 坏帧 / 确认的条数；`pulses` `dropped` `w_avg` `d_avg` `bad` 字符、校验原样过 / 反相才过 / 都不过、半截报文进「?」。**接收线路异常**：最近一个 `!knx` 周期里每秒脉冲 ≥ 1000，或坏帧多于完整报文且坏帧 ≥ 20 条，句子带每秒脉冲数。电脑一格：接口名和 EMI、收发数、确认成 / 不成进「?」；没接 / 没找到 / 打不开写原因（灰），板子那半照用 |
| ② 发报文 | 两行。第一行：谁发（板子 / 电脑；电脑没接时灰掉）、组地址（主/中/子）、值的类型：开关（开 1 / 关 0 / 轮流）、0–63、温度 °C（DPT 9 两字节，−273…670760）、值。第二行：发送模式——发一次或连续发（间隔 ms ≥ 100、共几秒，换算成次数，最多 10000；「轮流」只在连续发时能选），间隔和共几秒两格一直在、发一次时灰掉；源地址那格也一直在，电脑发时灰掉（空着用会话的 15.15.250，电脑发用接口自己的地址）；「发送」按钮，它左边一个「?」把两种发法、怎么停、哪些能边发边改说全（没有别的「?」跟着选项或发送出现，点哪个都不挪别的东西，[决策 259](../../tables/DECISIONS.md)）。正在连续发时这个按钮变成「停止连发」（按下当时就变，不等下一次刷新），按它只停这一边，会话不断（没有单独的「停止发包」）。连续发时各格照样能改，停手约 0.4 s 后送到正在跑的连发、从下一条起生效，不停不重来；只有「发一次」要先停（[决策 231](../../tables/DECISIONS.md)）。下面一句话：「板子以 15.15.250 的身份，往组地址 1/2/3 写『开』」，原始字节灰色跟后面。填错不发，红字说哪一格 |
| ③ 总线上的报文 | [决策 260](../../tables/DECISIONS.md)（取代决策 230 的合并规则和列）：**配对只在后台做一次**（`$PORTTOOL/src/ptlib/knxlog.go`），页面只画。总线上的每条报文一行，坏帧也各一行；发送方的重发并进同一行（「重发 N 次」），板子读回自己发的那条并进同一行（「读回自己的」），板子听到的确认字节按顺序挂在它前面那条报文上。列：时间（年月日 时:分:秒.毫秒）、源地址、目的地址、类型、值、板子（收到 / 发出）、上位机（KNX 接口）（收到 / 发出）、结论，两层表头，每行一行高。格子：✓ 收到 / 发出（同一行灰色小字写比发送方晚多少 ms）；✗ 只写在应该收到的那一格（板子发的看上位机收到，上位机发的看板子收到，其他设备发的两边都看）；「… 等待」是 2 s 内；「—」不适用；板子发的那行板子收到写灰色「读回自己的」或「✗ 没读回」；发出格里的小标签 ACK / NAK / BUSY、无应答、重发 N 次、接口确认，上位机 L_Data.con 为否写琥珀色「没有设备应答」。坏帧行：类型「坏帧」、值是原始字节、板子收到「✗ 坏帧 N 字节，校验错 / 被截断 / 太长」、上位机收到「— 接口不转发坏帧」。结论只一句、只从格子推出（如「✓ 板子发、上位机收到，内容一致」「✗ 板子发了但没上总线」「上位机没连 KNX 接口，无法判断上位机这边」）。筛选各带数量：全部、有问题的、板子发的、上位机发的、总线上其他设备、坏帧（数量照全部坏帧，表里留最近 100 条），接收线路有噪声时加「疑似噪声」（决策 247）。第二行：源地址、目的地址筛选（只写开头也行）、「合并一行」（源 + 目的地址相同的一行：最近时间、最新值、次数，板子收到 / 发出、上位机收到 / 发出各几次）、「暂停表格」（只停刷新）、「清空」。同一条线那句话在筛选右边的「?」里（决策 233，只看其他设备的报文、2 s 已过的）。报文最多留 500 条 |
| 电脑那格 | ① 电脑那格：一个下拉框列出找到的 KNX 接口（同连接区那一行），旁边「再查」；选了另一个就断开当前的、连新的，板子那头不动。电脑那头没连上时它跟着接口列表走：后来找到的接口（总线刚上电时还在启动的 KNX IP 接口、再查、重新检测、接线登记里选的）一出现就自动连上，「电脑发」随之能选；一个能用的都没有时每 30 s 再查一次；选中的接口连不上（KNX IP 接口回了搜索、隧道还没就绪，没有空闲隧道）或中途断开时，每 30 s 再连一次（[决策 259](../../tables/DECISIONS.md)）。状态一句话：已连上（名字，USB / KNXnet/IP，隧道个体地址）/ 没找到 / 要 Secure 不支持 / 接口拒绝（原因）/ 断开了 |
| 上位机收到的 | 「上位机 收到」一列：电脑经接口收到的报文，等于 ETS 组监视器在那个接口上看到的；它只是**接口所在那条线**上的，和板子端子那条线不是一条时两边对不上（决策 230）。接口在链路层工作，坏帧不往上送 |
| 值怎么显示 | 6 位值：开关量 0 / 1 写「开」「关」，其他写数；两字节数据写「0C A1 → 23.7」（按 DPT 9 解）；其他十六进制 |
| 比对 | 每条报文等另一边 2 s：目的地址和内容（TPDU）都一样、源地址一样（上位机发的源地址由接口填，不比）算同一条；过了 2 s 还没有就定成没收到，会话结束时还在等的一律定下来。上位机发的另记接口回的确认（L_Data.con）。确认为否只说明接口重发 3 次后总线上没有设备应答（ACK），不是没发出去：总线上没有设备用这个组地址时就是这样（板子从不应答），所以发出格写琥珀色「没有设备应答」，结论仍看板子收没收到（用户 2026-12-16：板子每条都收到了，页面写「接口说没发成」被当成电脑发不了） |

**断开恢复**（`<口>.recover`，[决策 150](../../tables/DECISIONS.md)；实现在 `$PORTTOOL/src/ptlib/recover.go`，会话和电脑这头的对端走执行器 `ptseq` 的 `Runner.Watch`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 在哪 | 只在研发测试，每个通信口一张卡、只测一次 | 决策 150：先人工拔插攒数据；完整测试里用标准机继电器自动断开，等限值定了再做 |
| 流程 | 「开始」→ 开这个口的会话（下表），电脑这头的对端照这个口的收发项接上 → 连续 2 帧收发正常后问人「拔掉……」（只有「停止」的问题，由板子的帧结束）→ 看到断了改问「插回……」→ 收发接上了就结束、停会话 | 人只动手、不点按钮，断没断、好没好全看板子报的帧 |
| 记什么 | `recover_ms` 恢复用时：从「线回来了」那一帧到「收发接上了」那一帧，按帧里板子的 `t` 算，精度一个帧周期（500 ms）；`down_ms` 断了多久：从「断了」那一帧到「线回来了」那一帧；`lost` 断开期间丢的帧：这期间帧里 `miss` 的最大值（板子连续没等到回复的拍数）；`reset` 期间板子复位过没有（`t` 往回跳，同 C.3.1 的 `TickUnwrapper`）；RS232 另记 `reset_cause` | 都是板子已经报的字段，不加协议 |
| 判据 | 判据方案里有这个口的 `<口>-recover` 步（`eth-recover`、`usb-recover`、`rs232-recover`、`rs485-recover`、`can-recover`、`knx-recover`）就判：做完后拿上面记的值按那一步的 `checks` 经 `ptcheck` 判，通过 / 不过，失败码同下面「失败码」（如 `eth.recover.recover_ms-range`）。没有这一步就只记录（`RECORDED`），卡上写「方案里没有判据：只记录」 | 决策 150「限值」、决策 44：判据只住方案文件 |
| ↳ 方案里怎么写 | `PtSession` 步，`port` 和 `params` 同这个口的会话（下表），`"enabled": false`（`porttool run` 跑方案时不跑它：拔插只有面板的流程会做），`checks` 写在上面记的字段上；判据的数出自端口指标表（`eth.recover.recover_ms` 等，决策 255）：**暂定** `recover_ms` ≤ 10000、`reset` = 0；`lost` 只记录不设限（它随断开时长变）。正式值由硬件工程师在指标表里签 | 用户 2026-10-17 给的暂定值（决策 150） |
| 结论 | 有判据时同其他测试项：通过 / 不过算进这个口的端口结论，停下算「未判」；只记录时不算进端口结论 | 同下面「端口结论」 |
| 没做完 | 开始后 60 s 收发一直没接上（对端没接）：停下，原因 `not_linked`；问「拔掉」后 60 s 没看到断：停下，原因 `no_break`；问「插回」后 60 s 没接上：停下，原因 `no_recovery`，这时现发 `pt.list`，这个口的会话已经不在就改记 `board_reset`，并读 `pt.run reset.cause` 写进说明；人按「停止」：停下 | 决策 129：没测完是停下，不是出错 |

| 口 | 会话 | 电脑这头（真板子） | 断了 | 线回来了 | 收发接上了 |
|---|---|---|---|---|---|
| ETH | `eth mode=echo period=500` | 电脑 TCP 回送，地址取帧里的 `ip=`（同 `eth.xfer`） | `link=0`（PHY 看不到网线），或 `miss` ≥ 2 | `link=1` | `link=1`、`conn=1`、`miss=0`、`seq − rx = 1` |
| USB | `usb mode=echo period=500` | 板子的 USB 虚拟串口回送（同 `usb.xfer`） | `state` 不是 `cfg`，或 `miss` ≥ 2 | `state=cfg` | `state=cfg`、`miss=0`、`seq − rx = 1` |
| RS232 | `rs232 period=500`，不切波特率 | 控制口本身，回 `pt.echo` | 这个口 2 s 以上没有帧，或控制口断了（转换器的 USB 拔了） | 又收到这个口的帧 | `miss=0`、`seq − rx = 1` |
| RS485 | `rs485 period=500` | 连接区绑的 RS485 转换器回送 | `miss` ≥ 2 | 回复又到了（`rx` 变了） | `miss=0`、`seq − rx = 1` |
| CAN | `can mode=normal period=500` | CANable 回送（同 `can.peer` 选电脑） | `miss` ≥ 2，或 `lec` 不是 0（没节点应答是 3） | 回复又到了（`rx` 变了） | `miss=0`、`seq − rx = 1`、`lec=0` |
| KNX | `knx mode=loopback period=500` | 无：板子在总线上自发自收 | `bus` 不是 `ok`（总线没电），或 `miss` ≥ 2 | `bus=ok` | `bus=ok`、`miss=0`、`seq − rx = 1` |

电脑这头的对端随线断了（USB 虚拟串口跟着线消失、TCP 被关）时，执行器每来一帧重开一次，找法同这一步开始时。

**RS232 是命令通道**：

| 拔的是什么 | 面板怎么办 | 为什么 |
|---|---|---|
| 板子和转换器之间的线 | 控制口还开着，只是收不到：这期间面板发的命令都超时、帧停了，插回后帧接着来 | |
| 转换器的 USB | 控制口断了（`ptboard.Lost`，状态栏照 C.3.1 变红）；面板每秒按同一个口名重开一次，开上了就换成新连接、状态栏恢复，接着看帧（`$PORTTOOL/src/ptpanel/reconnect.go`） | 决策 150：插回后重连同一个口 |
| 接上以后 | 现发 `pt.run reset.cause`，复位原因记进 `reset_cause`，和 `reset`（`t` 接不接得上）一起写在卡上和报告里 | 失联期间看不到板子，只能事后看它复位过没有 |

**模拟板上怎么测**：模拟板没有线可拔。面板问「拔掉」1 s 后自己发 `sim.cut <口> 3000`，模拟板把那个口断 3 s 再自己接回，人不用动手（ETH：`link=0`、不回送；USB：退出 `cfg`、不回送；RS232：stdout 不出、stdin 不收；RS485：对端不回；CAN：自回环不回，空收一次 tick 走 1 ms，免得固件等回复时卡死；KNX：`bus=dead`、不回）。`sim.` 命令只在 `sim_main.c`、不进固件（[决策 29](../../tables/DECISIONS.md)），所以不改协议。电脑这头的对端在模拟板上不开（TCP 除外），模拟板自己扮演（上面「模拟板」一行）。**只验面板流程**：问人、看出断了和接上、计时、记结果；测不到真拔线时的电气过程、真 PHY 和 USB 重新枚举的用时、真转换器和 TCP 对端重开、RS232 转换器拔掉后同名口重开（这条只有 Go 测试的替身覆盖）。

**哪几项要标准机**（功能 / 老化 / 用户级，和研发接法选标准机时，C.3.8。`$PORTTOOL/src/ptitems` 里 `peers` 含标准机的项）：

| 项 | 工装测试里标准机做什么 | 研发里人做什么 |
|---|---|---|
| `din.level` DI 逐路电平 | 接到被测板 DIn 的标准机 DO 逐路走（「标准机设置」登记，经继电器的先吸合） | DI 卡「逐路电平」：人给 DI 加信号、选标准值（决策 137） |
| `ain.read1` / `read2` AI 读数 | 接到这一路的标准机 AO 驱动，标准值自动填；两头同档才测（C.3.2） | AI 卡「实测」：人加信号、填目标值（决策 137） |
| `aout.out1` / `out2` AO 输出 | 接到这一路的标准机 AI 读，标准值自动填；两头同档才测（C.3.2） | AO 卡「实测」：按「输出」，人用表量、填实际值（决策 137） |
| `aout.load` AO 带负载（只在老化） | 接到 AO1、AO2 的标准机 AI 读；两头同档才测 | 研发里并进 AO 卡「实测」（决策 137） |
| `dout.load` DO 带负载 | 接到这一路的标准机 DI 读高 / 低，经继电器的先吸合（下面「DO、继电器一条链」） | 人工逐路量压降、填数 |
| `relay.cycle` 继电器开合 | 串着这个继电器的 DO 持续高，接到那一路的标准机 DI 数实际开合次数（同上） | 人看负载、填实际次数 |
| `can.peer` CAN 对发 | `mode=echo` 回送 | 选「电脑」（CANable，不是标准机） |

研发里另有几项只有人工：`din.quad`（DI 编码器计数）、`dout.blink`（DO 翻转计数）、`dout.square`（DO 方波，人看示波器），和四张卡的会话项 `ain.live`（AI 读数）、`aout.manual`（AO 输出）、`dout.manual`（DO 输出）。

工装测试的结果并排写出两侧的数（决策 108「测量值和标准值」）：AI 读数 / AO 输出逐点列目标、板子换算值、标准机的值和偏差（C.3.2）；DI 逐路电平按判据步写出期望和实测；DO、继电器按路写出该有的和标准机读到的。

**DO、继电器一条链**（[决策 133](../../tables/DECISIONS.md)；功能 / 老化 / 用户级，和研发接法选标准机时，实现 `$PORTTOOL/src/ptlib/chain.go`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 接法 | 被测板 DOn →（直连，或被测板某个继电器的触点）→ 标准机某一路 DI，按「标准机设置」里登记的（[决策 133](../../tables/DECISIONS.md)、[决策 135](../../tables/DECISIONS.md)）；默认一对一、DO1–6 经 RY1–6、DO7、DO8 直连。没接的 DO 和没串在任何 DO 上的继电器那一路记「没接标准机，测不了」，其余照常测；勾着的路一路都测不了才不让开始（上面「多路的项」） | 一条链用标准机 DI 同时覆盖 DO 和继电器；接法由人配，面板照登记跑 |
| 测 DO（`dout.load`） | 被测板继电器全吸合（`relay mode=hold on=1`），先武装看门狗；标准机开 `din`（50 ms）；勾了的 DO 逐路走（只吸合勾了的 DO 串着的继电器）：每拍只把一路设高（`dout mode=hold duty=n:255`）、其余设低，标准机只有登记里接这一路的 DI 高才对；最后全低再比一次。每拍等被测板一帧、标准机两帧后取标准机最新一帧，按 `ptcheck` 判相等，不判电压 | 用户 2026-10-15：「对应那边DO就是高就是高，低就是低，只要匹配就是正确的」，要逐路一一对应：逐路走查得出接反、相邻短路 |
| 测继电器（`relay.cycle`） | 串着勾了的继电器的那几路 DO 持续高；标准机开那几路接到的 `din`（50 ms）；继电器照设定开合（同上面「继电器开合」）；标准机这一路由高变低一次算一次，新电平连续两帧才算数（去抖）；跑满后再等去抖帧数 + 2 帧（默认 4 帧），每路数到的次数等于设定次数才算过。标准机两帧之间隔得比最短的吸合 / 断开保持的一半还长，记「出错」：中间可能漏了一次开合 | 判据是触点上的负载反馈（[决策 130](../../tables/DECISIONS.md)）；吸合 / 断开保持下限 1000 ms，两帧去抖不会吞掉真的开合 |
| 先后 | 先 DO 后继电器，不同时跑；带时长时 DO 也只先跑一遍，继电器再和其他项一起跑满时长 | 同一条链上同时跑，两项都读不出对错；是决策 102「同时满载」的例外 |
| 失败时 | 结果和日志写「这条链分不清是 DO 坏还是继电器坏：到研发测试里单独检查 DO、继电器」 | 决策 133「失败时」 |
| 回环线束 | 功能、用户级选了回环线束时同一条链接到本板 DI（DO1–6 经继电器 1–6 触点到 DI1–6，DO7、DO8 直连 DI7、DI8，决策 188 的线束），由本板 DI 读高低、数开合次数，判法同标准机。继电器卡写明：要 DI、DO 正常，不正常时继电器全算故障 | [决策 197](../../tables/DECISIONS.md) |

**研发四张卡的会话**（[决策 137](../../tables/DECISIONS.md)、[决策 151](../../tables/DECISIONS.md)；`$PORTTOOL/src/ptlib/live.go`，页面 `web/js/rdvisit.js`、`anacard.js`、`dio.js`；人在卡片上的操作走 `POST /api/lib/live`）：

AI、AO、DO 的会话开时写明全部通道（`ch=1,2` / `ch=1,…,8`）：会话沿用上一次给的 `ch=`（`$BOOT/TestCase/porttool/porttool_ain.c` 的 `ain_apply`），不写就只剩前一项测的那一路。

| 卡 | 会话项和板子上开什么 | 什么时候开 | 结果记在哪一项 |
|---|---|---|---|
| AI | `ain.live`：`ain`（两路，200 ms 一帧） | 校准块或实测块的「开始」开（同一时间只开一块），「停止」时停 | 实测表 → `ain.live`（AI1、AI2 两路都记）；只有实测块开着时停下才记，校准块的读数不记结果（决策 151 第 5 条） |
| AO | `aout.manual`：`aout mv=0`（两路） | 实测块「开始」开，「停止」时停，停时两路回 0；校准的「输出该点」不走这个会话 | 实测表 → `aout.manual`（AO1、AO2 两路都记，决策 151 第 6 条） |
| DI | `din.quad`：`din mode=quad`（`v` 是八路电平） | 「开始读取」开，「停止读取」时停 | 逐路电平 → `din.level`（DI1–8），编码器计数 → `din.quad`（四组） |
| DO | `dout.manual`：`dout mode=hold res=8 duty=0`（八路全关） | 「输出」开，「停止输出」时停（固件 `dout_stop` 八路全关） | 输出表里带负载的路 → `dout.load`，翻转的路 → `dout.blink`，PWM → `dout.square`（DO1–8） |

| 项 | 做法 | 为什么 |
|---|---|---|
| 换算 | AI 每路按登记的档位换成端子上的值，再套板上 k、b（和 C.3.2 读数项同一条换算）；板上没校准值时按标称值显示并写「没校准，按标称值」；读不到板子编号（查不到档位）时只显示引脚上的 mV 并写原因。AO 按这一路登记的档位填（电流档 mA、电压档 mV，范围和下限同「档位与换算」），按板上 k、b 算成 DAC mV 发 `pt.set aout mv=n:…`；没校准值按标称值并写明（电压档没有标称换算，没校准值就不输出、写明原因，[决策 134](../../tables/DECISIONS.md)） | 和读数 / 输出项同一条换算 |
| 标准值和对错 | 每张表每路一格人填的标准值，服务端和板子这一侧的值比：AI / AO 写差多少 % FS，按 `ai<n>-read` / `ao<n>-out` 的判据（指标表的模拟量精度）用 `ptcheck` 标对错；DI 电平、编码器计数相等就对；DO 压降（表上叫「测量值」）按卡上的压降上限 `drop_max`（默认取 `high-side-drop` 的上限，决策 164）、翻转次数（表上叫「实际次数」）按 `dout-blink-seen` 用 `ptcheck` 判（决策 151 第 9 条）；PWM 人选对不对 | [决策 108](../../tables/DECISIONS.md)「测量值和标准值」：任何模式都要看到测量值和对应的标准值，人工时手填 |
| 每路一行的列 | 输出（AO、DO）写**原始值**（发给板子的：AO 是 DAC mV，DO 是占空比计数）和**校准后**（AO 按板上 k、b 算出的端子值；DO 是开 / 关）；输入（AI、DI）写原始值（ADC 计数和引脚 mV）、换算后、读到的电平；都有标准值和偏差或对上没有 | [决策 108](../../tables/DECISIONS.md)「输出值显示」：原始值、校准后、标准值和偏差都要有，偏差自动算 |
| 换端口 | 换端口时什么都不停：每个端口页的测试（单次、时长、四种会话）各占一个位置，同时跑；要用的端口正被别的端口页的测试占着时不让开始，写明被哪个占着（[决策 205](../../tables/DECISIONS.md)）。端口列表每行右边一格：会话开着写「输出中」（DO、AO）或「读取中」（DI、AI），别的测试在跑写「测试中」（时长测试带剩余时间），否则写本轮结论，都没有就空着；测试项有几项在悬停提示里。列表上方「全部停止（n）」停掉所有端口上的测试，会话按勾了的路停掉并记下，什么都没在跑时灰。换测试类型、关页面、断开、「强制释放端口」照旧全停（[决策 204](../../tables/DECISIONS.md)） | 用户 2026-11-29：切端口时 DO 不该关，列表上要看得出开着 |
| 记结果 | 停会话时（「停止读取」、「停止输出」、AI / AO 块上的「停止」、「全部停止」、换测试类型、关页面）按每张表勾了的路判（AI、AO 实测没有勾选框，两路都判，决策 151 第 5、6 条）（上面「人代替标准机」），每路一个结果，记在上表那一项上，进 `GET /api/lib` 的结果和端口结论；那一项要和会话项在同一次 `/api/lib/start` 里、不标 `on`。没勾的路不记；DI 逐路电平没有勾选框，停止时总送八路（决策 151 第 4 条）；DO 带负载勾了没填的路不记（决策 151 第 9 条） | 研发的结果和其他项走同一处，端口结论照算 |
| 接口 | `POST /api/lib/live {"id", "op", …}`：`ref`（`block` 哪张表、`ch`、`value`；`block` 空是会话项自己的表）、`ao`（`ch`、`ma`）、`set`（`args`：DI 只有 `period`；DO 有 `mode` / `res` / `duty` / `freq` / `period`，按 `pt.caps` 的范围查后发 `pt.set`）、`limit`（`block` 只有 `drop`，`value` 是压降上限，空就只记录；已填的路当场重判）、`reset`（编码器计数清零）、`end`（`ticked`：每张表勾了的路） | 一个会话一条通道，页面不直接发会话命令 |

**AI / AO 卡片的内容**归 `web/js/analog.js`（档位、读数 / 输出、校准，做法见 [C.3.2](#c32-校准存档和扇区-15-镜像)）。通用卡片按项 id 查 `ITEM_BODIES[id]`，有就把这几块交给它：

| 调用 | 返回 | 放在卡片哪 |
|---|---|---|
| `params(it, view)` | 节点：「档位与换算」（研发测试里可改档位，其余类型只读摘要、点开看全）、点数和点 | 参数区 |
| `result(it, view)` | 节点：逐点表、回归图、k / b、「暂存」「烧进板子」 | 结果区 |
| `crit(it, view)` | 一句判据：读数 / 输出是「每点在指标表的模拟量精度以内」（说明文字里的 `{ana_tol}` 由服务端换成指标表的数），校准是「不判残差」 | 结果区顶上一句（目录里这几项没有方案步骤，没有「项目 / 预期 / 结果」表） |
| `run(it, view)` | `Promise<true / false / null>`：拟合出来、没走完、人点了停。只有校准项有 | 研发点「开始」时页面调 |

读数 / 输出项的结果区画的是服务端的逐点结果（`GET /api/lib` 里这一项的 `analog`：每点目标、换算后的值、人填的值、偏差、过不过，以及用的 k、b）。

**连接区**（`$PORTTOOL/src/ptpanel/conn.go`、`web/js/connzone.js`）：

第二步每一行只用左边的圆点表示连没连上：绿 = 连上 / 找到，灰 = 没有；不用红色，行下面不写说明句。灰的原因放在这一行和圆点的悬停提示里，灰的行旁边有「重试」（[决策 170](../../tables/DECISIONS.md)）。数据只显示短值、一行不换：选的口、板子 IP、ST-Link 写「已插上」、标准机写口名；完整的（端口号、模拟板说明、探针型号和序列号、标准机固件）放进这一行的悬停提示，放不下的截成省略号（决策 190）。测试占着对端时的收发计数另起一行。

| 行 | 绿 | 「重试」做什么 |
|---|---|---|
| 板子 USB | 被测板自己的 USB 口（按序列号，决策 163）在电脑上，或这一行选了口；模拟板总是绿 | 重读串口列表再画 |
| 网口 | 探到了板子地址 | `POST /api/conn {"ip": true}`，按下面「网口」一行再探一次（还在探时不重复） |
| RS232 | 控制口连上、板子在回话 | 自动找（`POST /st/1/api/match/control`，下面「转换器自动识别」）：本面板开着的控制口先断开，所有候选口从头问一遍，找到的那个登记、连上；有测试在跑时拒做（[决策 263](../../tables/DECISIONS.md)） |
| RS485、CAN | 自动识别认出来了，或这一行选了口 | `POST /api/match {"fresh": true}`，从头识别：本面板开着的转换器先放开，这次没认出来的旧选择清掉（[决策 263](../../tables/DECISIONS.md)） |
| 标准机 | 连上 | 没有另外的按钮：「连接」就是 |
| KNX 接口 | 选好了一个接口 | 重新找接口（`/api/knxusb {"rescan": true}`，USB 和网络上的一起） |
| ST-Link | 找到探针 | `POST /api/conn {"stlink": true}` |

| 行 | 做法 | 为什么 |
|---|---|---|
| 控制口 | 按 1 号工位接线登记里的控制口（C.3.10「接线登记」，`stations.json`）：那个口上工装固件回了 `pt.id` 就自动连上，板子拔走断开、插回再连；登记改成别的口或清掉时放开原来的口；没登记时连接区这一行写「没登记：点这里登记」。登记窗口「换」列出候选串口（蓝牙串口不列，认法同下面「不碰的口」；每项是口名和转换器的名字，像 RS232 转换器的后面标一句；不列模拟板：模拟板在 ST-Link 那一行选，见 C.3.10「接线登记」），另有「自动找」（下面「转换器自动识别」）。连上后每秒一次 `pt.run rtc.read` 显示板子时间；控制口上有命令在跑时这一秒跳过，不排队。端口名除了串口和 `sim`，还可以是 `tcp:主机:端口`：板子的命令口是一个 TCP 端口，即 Renode 里跑的真工装镜像（用例 T4-10，[HOW-TO-RUN-PORTTOOL-TESTS.md](../../engineering/HOW-TO-RUN-PORTTOOL-TESTS.md)「Renode 里的工装固件」）；设了环境变量 `PORTTOOL_TCP_BOARD=主机:端口` 时候选里多一项「Renode 里的工装固件」，连着它时不做转换器自动识别 | 研发测试和大屏同一套登记，人不用每次选口（用户 2026-11-23）。协议没有请求 id，命令只能一条条走；排在长命令后面的读时间会把人点的命令往后推。RS232 转换器那一句只是提示、不替人选（`web/js/gear.js` 的 `looksLikeRs232`）：只能按转换器的名字认，不同转换器的 VID/PID 可能相同 |
| 控制口不回话 | 开着但超过 5 s 没回 `rtc.read` / `pt.id` 时这一行写短词：板子还在往控制口发行（2 s 内收到过任何一行）写「忙，不回命令」，「?」说是正在跑的测试刷满了线路、停掉它就好（[决策 261](../../tables/DECISIONS.md)）；一行都没有写「没应答」（[决策 224](../../tables/DECISIONS.md)）。登记了 ST-Link 时，同时经它看一眼芯片（`hangcheck.go`，[决策 262](../../tables/DECISIONS.md)），后面再跟一个短词：「板子在跑（RS232 不通）」/「板子死机（HardFault，pc=0x…）」/「板子被调试器停住了」/「ST-Link 读不到板子」，原始读数（DHCSR、VECTACTIVE、CFSR、HFSR、PC 采样）在「?」里，结果也写进日志。不回话期间每 15 s 再看一次，板子一回话短词就消失；模拟板（没登记 ST-Link）不看 | 「没应答」分不清板子死了还是线路被占满：KNX 接收线噪声多时，旧工装每个坏帧一行，把 115200 的控制口塞满，命令几秒没人读（2026-12-16 现场，[决策 261](../../tables/DECISIONS.md)）；ST-Link 能在不碰板子的情况下说出它到底在不在跑 |
| 板子时间的日志 | 每秒那条 `OK rtc.read` 归进日志的「板子自述」一类：默认不显示，勾上就回来，导出照留 | 一秒一行会把日志刷掉；时间已显示在控制口下面 |
| `pt.caps` 的日志 | 面板发的 `pt.caps` 和它的应答（`OK porttool=` / `port=` / `vals=` / `limits=` / `terms=` / `run=` 行）也归「板子自述」：默认不显示，日志里照留、导出照留；人在命令框里敲 `pt.caps` 时自动勾上这一类（`web/js/core.js:87-93`、`:206-210`） | 面板每条命令之后都重读 `pt.caps`（`panel.go:662-669`），不藏会刷掉日志；人自己敲了就是要看 |
| 日志整块重绘 | 暂停后继续、清空、改筛选、自动勾上 `pt.caps` 时，最近 4000 行一次拼进一个 DocumentFragment 再挂上，不逐行追加（`web/js/core.js:128-135`） | 逐行追加每行都触发一次排版，4000 行会把页面卡住好几秒 |
| 日志流 | 页面离开时（`pagehide`）关掉自己的日志流（SSE `/api/events`，`web/js/conn.js`）；模板窗口不开日志流 | 浏览器对一个主机最多开 6 条连接，没关的日志流占着连接，研发页、大屏、模板窗口来回切几次后后面的请求全卡住（2026-11-23 实测） |
| 板子 USB | 板子 USB 的序列号由芯片 UID 算出（`%08X%04X`，前 8 位是 UID 第 0、2 字之和，后 4 位是第 1 字的高 16 位），面板按这块板的 UID 自动选它自己的口；手选到序列号属于别的板的口拒绝，说出它属于哪块板（UID 末 6 位）；标准机反过来也一样，选到被测板的 USB 口拒绝；没有序列号可比的口照常可选（[决策 163](../../tables/DECISIONS.md)） | 一台电脑接几块板时，同型号的口只有序列号能分开 |
| 记住见过的板子 | PortTool 在控制口上收到的每个 `pt.id` UID（研发、大屏各工位、自动找控制口时问的）和每个 ST-Link 读到的芯片 UID，都记进数据目录（exe 旁边）的 `porttool_boards.json`：`{"boards": {"<UID>": {"first": 第一次见的时间, "how": "control" 或 "stlink"}}}`，只在见到新 UID 时写；模拟板的 UID 不记。左栏「连着电脑的板子」拿它认只在 USB 上看到的板子：每个记住的 UID 照上一行的公式算 USB 序列号，和电脑上 `0483:5740` 口的序列号比（`src/ptpanel/boardmem.go`、`seenboards.go`，[决策 264](../../tables/DECISIONS.md)） | USB 序列号由 UID 算出、倒推不回去（96 位压成 48 位），只能拿见过的 UID 去对；两个 UID 算出同一个序列号时不猜，都列出来 |
| 板子 USB、RS485、CAN 转换器 | 只选不接（[决策 168](../../tables/DECISIONS.md)）：RS485、CAN 两行先由面板自动识别（下面「转换器自动识别」），认不出来才在 1 号工位的接线登记里选。登记里一选就走 `/api/link {port, com}` 记进 `porttool_ports.json`，选「没登记」走 `/api/unlink` 清掉，都不打开这个口；连接区的行只显示选的口，没有下拉。测试项开始时按选的口打开对端、这一项结束就关掉；命令框里手敲 `pt.start <口>` 时同样打开、`pt.stop` 时关掉，开着时这一行写收了几行、送回几行，出错时圆点灰、原文在悬停提示里（`GET /api/conn` 的 `links`） | 同一个串口不能开两次，只在测试期间占用就不会和测试互相挡（决策 168）；开着不通时原因要找得到（决策 106），放在悬停里满足它（决策 170） |
| 网口 | 连上控制口后面板自己探板子地址：发 `pt.start eth`（照板子当前参数，默认 DHCP），等 eth 帧里出现非 `0.0.0.0` 的 `ip`（最多 15 s），再 `pt.stop eth`；lwIP 停会话后照常跑，地址一直有效。这一行写地址（模拟板写「本机 127.0.0.1（模拟板）」），探不到时圆点灰、原因（没网线 / 没 DHCP 服务器要用固定地址）在悬停里，点「重试」再探；探的时候「开始」等它结束。之后任何 eth 帧里的地址也更新这一行，换控制口时清掉。地址有了，测试和命令框里的 `pt.start eth` 就照它连 TCP 对端；除了灰时的「重试」，这一行没有按钮（决策 168） | 板子只在 eth 会话起来后才有地址，不该要人先跑一遍网络测试才知道；用固件现有命令，不改固件（2026-10-13 用户） |
| RS232 | 不可选，悬停里写明 RS232 就是控制口；测 RS232 的卡片上选波特率，测时控制口一起切（B.7） | 决策 104 |
| 标准机 | 第二条板子连接，见下表；在接线登记里选口，可选模拟板，候选里另有「不用」：选了写 `/api/stagecfg` 的 `ref_unused`，登记里连上标准机时清掉。连上后连接区这一行有「设置标准机」，打开下面「标准机设置页」 | 决策 103；「不用」时要标准机的项勾着不让开始，CAN 对发换成上位机（[决策 135](../../tables/DECISIONS.md)） |
| ST-Link | 用自己的 USB 代码查探针（`src/stlinkusb`，毫秒级，不走 CLI；详 C.3.5、[决策 218](../../tables/DECISIONS.md)）。研发测试只对一块板子，所以**只列 1 号工位登记的那一个 ST-Link**（`stations.json` 的 `stlink`），而且它是**研发接线的第一步**（[决策 219](../../tables/DECISIONS.md)，不在「电脑上的设备」里）：序列号后 8 位、一个短词说板状态（板子没上电 / 板子 …uid8 / 控制口这块）、细节（完整 UID、电压）藏在「?」里；登记的没插写「没插」，没登记写「未登记」（恰好只有一个探针时给「就用这个」）。行里一个「闪灯」按钮：让这个 ST-Link 后面**板上的 LED3（PE2，绿）**闪 8 s（`POST /api/stlink/blink {sn, seconds}`），闪时按钮禁用并显示倒计时，好认出是哪个物理探针；选中 ST-Link 时也自动闪一次（决策 218） | 查探针毫秒级，跟着每秒轮询；两个同型号探针只看序列号分不出，靠板子 UID 和闪灯认 |
| KNX 接口 | 打开面板和点「再查」时列出电脑能用的 KNX 接口（[决策 221](../../tables/DECISIONS.md)）：KNX USB（`$PORTTOOL/src/knxusb`：厂商自定义用途页、64 字节报告的 HID 设备）和网络上的 KNXnet/IP 接口（`$PORTTOOL/src/knxip`：每块 IPv4 网卡发 SEARCH，收 3 s，再逐台 DESCRIPTION）；下拉框每项写名字、USB 或 IP 地址、KNX 个体地址，要 Secure 的标「Secure」。选一个即用，记进 `porttool_settings.json` 的 `knx_iface`，下次打开还是它；只找到一个时自动选它；没找到时圆点灰、点「再查」重新找。KNX 分析窗口开始时（或窗口里换接口时）才连：USB 照旧开 HID，IP 走隧道（CONNECT / TUNNELING / 60 s 心跳 / DISCONNECT），要 Secure 的不连、写原因 | 决策 151 第 8 条、决策 221 |
| 专业设备 | 不可选，写「预留」 | 接口没定（决策 89） |

**转换器自动识别**（[决策 146](../../tables/DECISIONS.md)；`$PORTTOOL/src/ptmatch`、`src/ptpanel/match.go`，固件 `$BOOT/TestCase/porttool/porttool_match.c`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 控制口「自动找」 | 接线登记里控制口「换」的菜单第一项，也是连接区控制口那一行灰时的「重试」：已经连着时先断开本面板自己的连接（期间 1 号工位不自己重连，`Server.ctlSearch`），连着的口和别的口一起重新问；有测试在跑时拒做（断开会停掉测试，`go.match.ctl.testing`）（[决策 263](../../tables/DECISIONS.md)）。对每个候选串口以 115200 发 `pt.caps`，1.5 s 内回 `OK porttool=` 的就是控制口，记进登记，随后自动连上。两个以上都回（另一块多半是标准机）或一个都没回时不连，写明试了哪些口、各自怎样。一个都没回时，结论一句短的（`go.match.ctl.none` / `none_busy`），把**打不开 / 占用**的口（`open_failed`，多半被别的程序占着）拎到最前（`{busy}`），逐口明细（`tried`）里占用写 `go.match.skip.in_use_err`、打不开写 `go.match.skip.open_failed`，占用和打不开按系统错误码分（`ptmatch.Tried.Kind`，[决策 213](../../tables/DECISIONS.md)，COM3 现场） | RS232 转换器只能按名字猜（上面「控制口」一行）；只有板子答得出自己是不是工装 |
| 不碰的口 | 蓝牙串口（名字里有 Bluetooth / 蓝牙 / 藍牙，或 Linux 的 `rfcomm`）、ST 的 USB 编号 `0483:*`（ST-Link 虚拟串口，`5740` 是板子自己的 USB）、CANable `16D0:117E`（它走 CAN 那条）；另外认转换器时不碰控制口和标准机的口，明细里写它们是什么（「板子的控制口」「标准机接在这个口上」），不写「占用」。本面板为 RS485 / CAN 开着的转换器先关掉、和别的口一起试；「占用」只留给别的程序开着、打不开的口（[决策 263](../../tables/DECISIONS.md)） | 这些口一看就不是要找的转换器；蓝牙口一打开要卡好几秒 |
| 自动认 RS485 / CAN | 控制口连上后自动跑一次；没认出来的那一行灰着，点它的「重试」再跑一次（[决策 170](../../tables/DECISIONS.md)）；接线登记里 RS485、CAN 的「换」菜单也有「自动找」，同「重试」。人按的「重试」「自动找」和「重新检测」是从头找：原来选的不管认没认出都不留，这次没认出来的那一行清空；打开页面时自己跑的那次不清（[决策 263](../../tables/DECISIONS.md)）。剩下的候选串口按顺序编号 1、2、3…，CANable 接着编；板子跑 `pt.run match ms=3000`（A.3），PC 在板子打出 `MATCH_TEST:` 那行后（最多等 1 s）每 300 ms 发一轮：串口以 115200 发 `OPLC-<n>
`、彼此错开 15 ms，CANable 以 500 kbit/s 发一帧 ID `0x5A5`、数据 `OPLC-<n>`。板子听完报两个端子各收到哪些号，面板按号对回口 | 转换器型号不可控，只有板子说得出哪个转换器接在哪个端子上（决策 146）；错开发是为了两个 RS485 转换器接在一对线上时不撞成乱码，那样能报出「两个都在」 |
| 认出来了 | RS485 端子只收到一个串口的号：RS485 一行自动选上这个口（同手选，记进 `porttool_ports.json`，方案和 `porttool run` 照用，不打开它）。CAN 端子收到 CANable 的号：CAN 一行同样自动选上这个 CANable、记进 `porttool_ports.json`，不打开它 | 测试按左边选的口开对端（决策 168）；CAN 一行选「自动」时才按 USB 编号找 CANable（C.3.7） |
| 没认出来 | 每个端子一句大白话：什么都没收到（查接线和转换器电源）；收到了东西但不是暗号（RS485 波特率不对或 A / B 接反，CAN 波特率不对或 H / L 接反）；收到两个口的号（两个转换器接在同一对线上）；收到别的端子那类转换器的号（如「COM12 的暗号出现在 CAN 端子上」：串口转换器接到了 CAN 端子）；电脑上没有 CANable；端子没起来（`_ok=0`）。这句不显示在行上，放在这一行的悬停提示里；没认出来的那一行灰着、退回手选（下拉） | 决策 146「兜底」；只用颜色表示连没连上（决策 170） |
| 手选时拔插 | 有一行没认出来时，面板每 2 s 看一次串口列表；识别之后新出现的口（拔下再插上也算）自动记成它那一类的行的口（同登记里选），**只进它那一类的行**：CANable（`16D0:117E`）只进 CAN 一行，别的串口只进 RS485 一行 | 拔插一下转换器，人就知道是哪个口；不分类时一个新插的 CANable 会同时被选进两行 |
| RS485 不收 CANable | RS485 一行的下拉不列 CANable；`/api/link` 把 CANable 的口绑到 `rs485` 时回错误「CANable 是 CAN 转换器，不能当 RS485 的对端」 | CANable 只会说 SLCAN，接在 RS485 上一定不通 |
| 前提 | RS485 或 CAN 会话在跑时板子回 `busy=1`，悬停里说先停掉再识别；固件里没有 `match` 目标（旧固件）时两行退回手选，悬停里写明。反过来，识别还没跑完（含连上后排在取地址后面等着的那次）时点「开始」或完整测试，先等识别跑完再开始 | 识别要占用这两个端子，还开着 CANable 和串口转换器；同时开测会报「串口被占」 |
| 模拟板 | 不碰这台电脑的任何串口：候选是假串口 `SIM-A`、`SIM-B` 和假 CANable `SIM-CAN`，发出的暗号经 `sim.tok` 进模拟板，模拟板按自己的假接线（默认 `SIM-A` 接 RS485、`SIM-B` 不接、`SIM-CAN` 接 CAN，`sim.wiring` 可改）送到端子上，板子那半跑真的 `match` 目标；认出来的口只显示、不绑定（模拟板自己扮演对端） | 面板流程能完整走，同时不往真串口发东西 |

接口：`POST /api/match {}` 重新识别、`{"fresh": true}` 从头识别（在后台跑，结果随 `GET /api/conn` 的 `match` 回来：`{"running", "at", "sim", "terms": {"rs485" / "can": {"ok", "com", "why"}}, "unseen", "skipped": [{"com", "why"}], "error"}`，`skipped` 是没试的口和原因，`unseen` 页面不显示）；`POST /api/match/control {}` 找控制口（连着就先断开），回 `{"found", "tried": [{"com", "why"}], "error"}`。

**标准机的接口**（执行器那头用 `Server.refBoard()` 拿到这条连接，传给 `ptseq.Runner.Ref`）：

| 请求 | 做什么 | 回什么 |
|---|---|---|
| `GET /api/ref` | 读状态 | `{"connected", "port", "firmware", "error"}` |
| `POST /api/ref {"port": "COM7"}`（`"sim"` = 模拟板） | 连上，读 `pt.caps` 确认是工装固件；不能和控制口同一个口 | 同上；失败时 `error` |
| `POST /api/ref {"port": ""}` | 断开 | 同上 |

连接区的总状态 `GET /api/conn`：`{"clock": {"text", "at", "error"}, "ctl_quiet_ms", "ctl_heard_ms", "hang": {"word": "checking｜run｜fault｜halted｜noread", "fault", "pc", "regs", "detail"}, "ref": {…}, "stlink": {"cli", "probes": [{"sn", "fw", "board", "volts", "powered", "target", "target_err"}], "error"}, "links": {"<端口>": {"com", "rxLines", "echoed", "error", …}}}`（`volts`/`powered`/`target` 由 `src/stlinkusb` 填，[决策 218](../../tables/DECISIONS.md)）；`POST /api/conn {"stlink": true}` 重新查 ST-Link，`POST /api/conn {"ip": true}` 重新探板子地址（网口一行的「重试」）。`POST /api/stlink/blink {sn, seconds}` 让这个探针后面板上的 LED3（PE2，绿）闪几秒（测试实例拒做，`stlinkusb.RefuseReal`）。`POST /api/stlink/select {n:1, sn}` 跑以 ST-Link 为起点的整套流程（登记 + 自动设 BOR + 检测 + 烧录提示 / 切换，决策 218），研发接线第一、二步按它的结果分步（决策 219）。

**标准机设置页**（[决策 135](../../tables/DECISIONS.md)；实现在 `$PORTTOOL/src/refboard`、`src/ptpanel/refboard.go`、`web/js/refboard.js`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 入口 | 连接区「标准机」一行的「设置标准机」，连着标准机时才能点；打开后盖在中间和右边上，「关闭」回去 | 决策 135 |
| 模拟量 | 标准机 AO1、AO2、AI1、AI2 每路一行：档位（标准机自己的档位登记）、接到被测板哪一路（AO 只能接 AI、AI 只能接 AO，或不接）；不显示被测板那一路的档位，表下一句提示：标准机这一路和被测板接上的那一路要同是电压档或同是电流档，由人接线时保证（[决策 140](../../tables/DECISIONS.md)）；点一行在下面展开这一路标准机的「档位与换算」（同研发卡上那一块，[决策 136](../../tables/DECISIONS.md)） | |
| ↳ 默认接法和状态 | 没登记时默认同号对接：标准机 AOn → 被测板 AIn，被测板 AOn → 标准机 AIn（[决策 134](../../tables/DECISIONS.md)「默认档位」），按默认档位两头同档，AI、AO 的读数 / 输出项都能测、默认勾着；标准机校准值 k、b（现发 `pt.cal` 读回）和本机存档里按哪档烧的、状态（不接 / 被测板这一路接了两次 / 没有校准值 / 校准值按别的档位烧的 / 对上了） | [决策 134](../../tables/DECISIONS.md)、[决策 140](../../tables/DECISIONS.md) |
| 数字量 | 被测板 DO1–8、DI1–8 每路一行：经过（直连 / RY1–RY6）、接到标准机哪一路（DO 接标准机 DI、DI 接标准机 DO，或不接）、标准机这一路当前（见下面「状态」）、状态（不接 / 接了两次 / 继电器串了两次 / 对上了）；表下写哪几个继电器没串在任何 DO 上、继电器开合测不了。默认一对一、DO1–6 经 RY1–6、DO7、DO8 和 DI 直连 | [决策 133](../../tables/DECISIONS.md) |
| 参数 | 标准机用得到的都可配，和接法一起存（`refboard.json` 的 `params`），默认是代码原来用的值；固件定死的只显示。逐项见下表 | 决策 135「参数」：用户 2026-10-15「这些都可配置，其他端口如果有必要，参数都要可配置」 |
| 其余端口 | 只显示：UID、工装固件版本、控制口，以及 RS232、网口、CAN、RS485 在标准机 `pt.caps` 里报的当前值；继电器、温度、SD / SDRAM / USB 只显示状态（标准机用不到） | 决策 135 |
| 状态 | 页面开着、而且没有测试在跑时，每秒刷新一次（`GET /api/refboard/status`）：控制口通不通、标准机 DI1–8 的电平（短开一次 `din`，一帧后停）、网口链路（`pt.run eth.link`）、CAN 总线错误（短开一次 `can mode=bus`，它不发自己的帧）、温度 1 / 2（短开一次 `temp`）；标准机 DO 不开输出，写「低（标准机没在输出）」。有测试在跑（研发「开始」、持续测试、工装完整测试）时不碰标准机，这几列写「测试中」 | 决策 135「状态」：连上后每秒刷新；不抢测试的会话 |
| 保存 | 中间一条：「保存」「恢复上次保存」。档位存进标准机 UID 的 `ranges.json`，接法存进同目录的 `refboard.json`，一起存；同一个被测板通道或同一个标准机通道接了两次、同一个继电器串了两次、AO 接到 AO 之类，拒存并写明哪一路 | 一个登记一个出处；档位和决策 102 的登记同一个文件 |
| 对工装测试的影响 | 页面最下一张表，每一项每一路：由标准机哪一路、能不能测、测不了的原因；页面上一改就按没存的设置重算（`POST /api/refboard/check`，服务端算，和完整测试门槛同一个函数 `refImpact`）；这张表不比被测板的档位，门槛照比（[决策 140](../../tables/DECISIONS.md)） | 人改接法当场看到后果 |
| 完整测试门槛 | `Server.configWhy` 对勾着、对端是标准机的项按已保存的登记查：单路的项（AI 读数、AO 输出、CAN 对发）测不了，或多路的项勾着的路一路都测不了（没接、继电器没串、档位不匹配），或 CAN 对发的波特率和登记的标准机 CAN 波特率不一致，这一步不让开始，写出原因；多路的项有一路能测就放行，测不了的路（没接、档位不匹配，[决策 134](../../tables/DECISIONS.md)）跑的时候各记原因。标准机那一路没校准不在门槛里查（门槛每次刷新都查，不去读标准机的扇区 15），跑的时候记「标准机没校准」。不论对端是什么，还查两样配置没填完的：AO 带负载、按设定值判的项没填目标值；继电器开合一个继电器都没选或选中的没填全（C.3.6「继电器开合」「不让开始」）。不具备测试条件就开始前拦住并写明原因，不让人白跑前面的项（用户 2026-12-02） | 决策 129、135 |
| CAN 波特率 | 影响表和门槛对 CAN 对发（对端标准机）多查一条：配置里这一项的波特率和登记的标准机 CAN 波特率不一致，记「测不了：两边波特率不一致」 | 决策 135 |
| 执行器 | AI / AO 对接、DO 逐路、DI 逐路（标准机 DO 拍子按登记换路，经继电器的先吸合）、继电器开合都按登记找标准机那一路和继电器（`ptlib.Engine.Wiring`） | 代码里不写死哪一路接哪一路 |
| 注意事项 | 页面最下照预览列出：标准机只在工装测试用；默认接法；模拟量接法由人登记；标准机校准值要先把它当被测板校准烧录；共地；测不了的项不让开始 | 决策 135 |

| 参数 | 默认 | 固件 | 面板怎么用 |
|---|---|---|---|
| RS232 控制口波特率 | 115200 | `rs232` 会话的 `baud`（9600–230400）只在会话开着时切整条控制口，停了回 115200 | 存下来；工装测试里标准机不开 rs232 会话，面板一直按 115200 和它讲协议，不下发 |
| 网口 IP | DHCP | `eth` 会话的 `ip`；固定地址沿用 DHCP 给过的掩码和网关，没拿到过 DHCP 时掩码 /24、网关 .1（只显示；工装 0.19.1 起，之前一律 /24，在比 /24 大的网里够不着电脑） | 存下来；工装测试里标准机不开网口，不下发 |
| CAN 波特率 | 500000 | `can` 会话开控制器时的 `baud`，开着不能改 | 标准机开 CAN 回送时用它，替掉方案步骤 `can-peer-ref` 里的值；要和被测板 CAN 对发那一项的波特率一样 |
| CAN 发送帧 ID | 0x123 | 固件写死 `CAN_SESSION_ID` 0x123，没有参数；回送用收到的 ID | 只显示，不可改 |
| RS485 波特率、帧间隔 | 115200、200 ms | `rs485` 会话的 `baud`、`period` | 存下来；工装测试里标准机不开 rs485，不下发 |
| DI 采样周期 | 50 ms | `din` 会话的 `period`，下限 50 | DO 带负载、继电器开合时标准机 `din` 会话用它 |
| DI 连续读几次才算 | 2 | 上位机自己的 | 继电器开合计数：新电平要连续读到这么多次才算 |
| DO 每路保持 | 100 ms（50 ms 两帧） | 上位机自己的 | 测 DO 逐路走时每一拍至少保持这么久、按标准机帧数取整（至少 2 帧）再取读数 |
| AI 采样周期 | 200 ms | `ain` 会话的 `period` | 标准机读被测板 AO 时的 `ain` 会话用它 |
| 每点平均几次读数 | 8 | 上位机自己的 | 标准机读被测板 AO 时每点取几次读数平均 |

| 请求 | 做什么 | 回什么 |
|---|---|---|
| `GET /api/refboard` | 读标准机的 UID、固件、档位（每路带档位表）、校准值、登记、其余端口当前值、影响表 | `{"uid", "port", "firmware", "saved", "ranges", "cal", "wiring", "ports", "problems", "impact"}`；没接标准机时 `error` |
| `GET /api/refboard/status` | 有测试在跑时不碰标准机；否则读一次标准机 DI 电平和温度 | `{"busy": true}`，或 `{"ctrl", "din": [8 个 0 / 1], "eth": {"link", "speed", "fd"}, "can": {"tec", "rec", "lec", "bus"}, "temp": ["温度1", "温度2"]}`；读不到时 `error` |
| `POST /api/refboard/check {"wiring", "ranges"}` | 不存，按这份设置算问题和影响表 | `{"problems", "impact"}` |
| `POST /api/refboard {"wiring", "ranges"}` | 校验后存 | 同 `GET`；拒存时 `error` 和 `problems` |

**三种配置：功能（2）、用户级（6）、老化（产线 ② 写进板子的老化项和时长，C.3.10）**（[决策 97](../../tables/DECISIONS.md)、[决策 102](../../tables/DECISIONS.md)、[决策 190](../../tables/DECISIONS.md)；实现在 `$PORTTOOL/src/ptpanel/stagecfg.go`、`web/js/stagecfg.js`）：

| 项 | 做法 | 为什么 |
|---|---|---|
| 一份配置 | 勾哪些端口、哪些项，每项的对端和参数，AI / AO 读数 / 输出项的测试点（`points`，3–6 个，单位跟档位），时长。用户级除了时长全跟功能（[决策 203](../../tables/DECISIONS.md)）。时长：功能只有单次，用户级「单次 / 10 分钟 / 30 分钟 / 1 小时」，老化手填数字、选单位（分钟 / 小时，[决策 193](../../tables/DECISIONS.md)）。AI / AO 的档位不在一份配置里：几种共用一份（`ranges`，[决策 139](../../tables/DECISIONS.md)） | 决策 97、[决策 125](../../tables/DECISIONS.md)、[决策 139](../../tables/DECISIONS.md)；时长在第 ② 层选。测试点不是固件参数，单列一格 |
| 记在哪 | exe 旁边的 `porttool_stagecfg.json`，和 `porttool_settings.json` 同样放法；只记和默认不同的地方 | 目录以后加了项，旧配置里照样有它的默认 |
| 默认 | 端口全勾；项全勾，互相排斥的项（见目录的 `exclusive`）只勾目录里排第一的；SDRAM 读写测试默认不勾（每块板都多花时间，要的人自己勾，[决策 139](../../tables/DECISIONS.md)）；SDRAM 窗口 CRC 已去掉，旧配置里记着它的读时丢掉（[决策 141](../../tables/DECISIONS.md)）；对端是目录的第一个；参数用板子的当前值；时长：功能和用户级单次、老化 4 小时；外部仪器的项默认不勾（C.3.8）。文件里记的时长不在这一类的选项里（改版前的「3 小时」「一直」等）时按默认读 | 同原型 |
| 点配置页 | 只改配置并当场存，不发任何命令 | 决策 125：只有「配置完成，开始测试」启动 |
| 互斥 | 页面上勾一个就取消和它互相排斥的另一个并写明；`POST /api/stagecfg` 收到两个互相排斥的都勾的拒存。只测一次的和可重复的不互斥 | 决策 102、[决策 128](../../tables/DECISIONS.md) |
| 带宽 | 选了时长时勾选端口的会话同时跑：帧量超过控制口的 80 % 就撤回这次改动并写明原因，算法见 `web/js/stagecfg.js` 的 `bandwidthOf`；勾了 RS232 且选了别的波特率时按那个波特率算（整条控制口一起切，B.7）。改功能时按用户级的时长一起查，用户级跟功能（[决策 203](../../tables/DECISIONS.md)） | 超了帧会丢、采样周期失准，且没有任何东西报错 |
| 参数 | 只能改目录 `params` 列出的；连着板子时按 `pt.caps` 的取值范围查，不合拒存 | 板子的范围是唯一出处（`ptproto.Limit`） |
| 标准机「不用」 | 同一文件的 `ref_unused`，连接区的「标准机」选「不用」时写它。对端是标准机的项能换成上位机的（CAN 对发）就换；功能 / 用户级里 DI / AI / DO / 继电器的测试方式默认外部仪器（下一行），AO 要标准机的项默认不勾；人手动勾着的要标准机的项不让开始，卡片上写明 | [决策 135](../../tables/DECISIONS.md)「标准机「不用」」、[决策 188](../../tables/DECISIONS.md)：标准机只是测试方式之一，不用它时整步不该灰掉 |
| 测试方式 | 功能的模板里（用户级跟功能，[决策 203](../../tables/DECISIONS.md)）DI、AI、DO、AO、继电器的端口卡头一个「测试方式」下拉：回环线束 / 标准机 / 外部仪器（回环线束同研发「互相连」，C.3.8；外部仪器的项是 `din.expect`、`ain.expect`、`dout.emit`，继电器开合对端 `ext`，C.3.8；AO 没有外部仪器）。只显示、只跑选中方式的项；另一种的勾选和参数留着，切回来还在。默认标准机，标准机「不用」时默认外部仪器。DI、DO、继电器一组，AI、AO 一组：组里任何一个选回环线束，其余跟着变成回环线束、不能选别的；DI 和 DO、AI 和 AO 是线束的两头，一头选回环线束时另一头没勾的跟着勾上；继电器选回环线束时 DI、DO 没勾的都跟着勾上（线束经继电器接 DI，靠 DO 驱动）；标准机和外部仪器在组里可以混选。回环线束和标准机能在同一次运行里一起跑，每一项各自定对端是本板还是标准机。选的方式存在 `porttool_stagecfg.json`，功能每个端口一份。单次时按设定值判的项采样 3 s、每帧都判 | [决策 188](../../tables/DECISIONS.md)、[189](../../tables/DECISIONS.md)、[196](../../tables/DECISIONS.md)、[197](../../tables/DECISIONS.md)：一个工位只接一种，并排勾选让人以为两种都要做；工装测试没有人工 |
| 第 2 步、第 6 步的测试部分 | 按保存的配置跑（`Server.configStep`）：单次 = 勾选的项挨个跑一遍；选了时长 = 「只测一次」的项先挨个跑，其余项再同时跑满时长（工装测试不问人，[决策 129](../../tables/DECISIONS.md)）；继电器和 AO 带负载归后一段（决策 123、C.3.6「AO 带负载输出」）。两步都是第一次不过就停 | 时长内各端口同时满载 |
| 不在选项里的时长 | `POST /api/stagecfg` 拒存（「一直」也在内） | 一直跑的步永远等不到通过，后面的步永远跑不到 |
| 第 6 步 | 测的部分用 `Server.configStep(ptitems.User)`，作为 `ptstages.Stage6.Test` 接进第 6 步（`full.go` 的 `userLevelStep`；CDC 口用 `ptecho.FindCDC`）。挑项前现发 `pt.caps`：这时板子上已是 demo，不能按开始前工装固件报的端口挑。IAPTool 返回后 demo 约 2 s 才起来，没应答就重发，10 s 内都没应答才判 ERROR | 同一个执行器 |

| 请求 | 做什么 | 回什么 |
|---|---|---|
| `GET /api/stagecfg` | 读三份配置 | `{"func": {…}, "aging": {…}, "user": {…}, "ref_unused": false, "ranges": {"AI1": "v", …}, "channels": {"AI1": {档位、单位、下限、满量程、档位表}}, "subst": {"<项 id>": {"peer", "note"}}}`；`subst` 只在 `ref_unused` 时有 |
| `POST /api/stagecfg {"stage": "aging", "cfg": {…}}` | 校验后存这一类 | 同上；不合时 `error`，什么都不存 |
| `POST /api/stagecfg {"ref_unused": true}` | 存标准机「不用」 | 同上 |
| `POST /api/stagecfg {"ranges": {"AI2": "v"}}` | 改共用档位（没写的通道不变）；改了档的通道，各份配置里它的测试点都删掉、回到新档位的默认 | 同上；档位不是这一路能焊的时 `error`，什么都不存 |

一类配置的形状：`{"duration": "once"|"10m"|"30m"|"1"|"2"|"4"|"8"`（数字是小时，按上面「一份配置」各类只收自己那几个）`, "ports_off": {"knx": true}, "items": {"<项 id>": {"on": false, "peer": "human", "params": {"period": "500"}, "points": [0, 10, 20]}}, "methods": {"din": "ext"}}`（`methods` 只在功能，见 C.3.6「测试方式」），都只记改过的；用户级只记 `duration`，其余读的时候照功能那份填（[决策 203](../../tables/DECISIONS.md)）；`points` 只有 AI / AO 读数 / 输出项能有。功能的 `duration` 只收 `once`。文件顶层另有 `ref_unused` 和 `ranges`（`{"AI1": "v", "AI2": "i", "AO1": "v", "AO2": "i20"}`，四种配置共用，[决策 139](../../tables/DECISIONS.md)）。

**执行器要的跑项接口**（`stagecfg.go` 的 `ItemRunner`，由研发测试库那条线实现，挂在 `Server.RunItems`；没挂上时第 2 步记 `ERROR`）：

| 参数 | 约定 |
|---|---|
| `picks []ItemPick` | 每项带换过以后的对端、配置的参数、换的原因（`Note`） |
| `timed=false` | 执行器一次只给一项，跑一遍，回它的结果 |
| `timed=true` | 这些项同时跑，直到 `ctx` 结束或第一次不过；因 `ctx` 结束而返回不算不过。时长由执行器控制：到点就取消 `ctx` |

### C.3.7 标准机和上位机 CAN 对端

定案在 [决策 103](../../tables/DECISIONS.md)；方案里怎么写见 [PRODUCTION-FRAMEWORK.md](PRODUCTION-FRAMEWORK.md)「在标准机上跑（`on`）」「上位机当对端（`peer`）」。

| 项 | 做法 |
|---|---|
| 两条板子连接 | 执行器 `ptseq.Runner` 的 `Board`（被测板）和 `Ref`（标准机）；`porttool run --ref` 接标准机 |
| 两块模拟板 | 两个模拟板进程，在 PC 这头按「标准机设置」的默认接法接线（不跟着登记变，登记改了以后模拟板上的结果不代表真接线）：标准机的 `!dout` 帧换成被测板的 `sim.din`（DO1–8 → DI1–8）；被测板的 DO1–6 和继电器 RY1–RY6 都通（`!dout` 该路占空比非 0、`!relay` 该路 `ch<n>=1`）时标准机 DIn 读 1，DO7、DO8 直接到标准机 DI7、DI8；停了 DO、停了继电器或断开，另一块读 0 |
| ↳ 模拟量、CAN 和怎么开 |AO→AI 按默认的同号对接（标准机 AO1 / AO2 → 被测板 AI1 / AI2，被测板 AO1 / AO2 → 标准机 AI1 / AI2）换成 `sim.ain`；模拟板的 AO 只按电流折算（124 Ω 上的电压），电压档的 AO 在模拟板上测不了，结果不代表真板子；CAN 不接（模拟板的 CAN 自己回环）。`porttool run --ref` 用 `simboard.OpenPair` 一起开；面板控制口是模拟板时连标准机选模拟板，`simboard.Link` 把两条接上 |
| 上位机 CAN | `$PORTTOOL/src/slcan`：CANable 2.0 的 SLCAN 驱动（开通道、收发标准 / 扩展帧、回送），照 `$TEST/tools/can_send.py` 的 `Analyser` 写。配置命令只有回 BEL 才算被拒，等不到回答当作接受：`normaldotcom/canable2` 固件命令成功时一个字节都不回，只有 `V` 回版本号（2026-11-02 实测） |
| CAN 分析窗口 | 真板子：`slcan.Find` 按 USB 编号找 CANable 开（和 `can.peer` 选电脑同一个找法）；连接区 CAN 那一行绑着它时口被占，卡片报「转换器打不开」。模拟板：`simboard` 在 PC 这头接一条假线 —— 窗口开着时发 `sim.canloop 0` 关掉模拟板 CAN 的自回环，板子的 `!can.tx` 当成分析器收到的帧，分析器发的帧变成 `sim.canrx <ID> <数据>` 送进模拟板，结束时发 `sim.canloop 1`。模拟板不管两边波特率是否一致 |
| 上位机 KNX | `$PORTTOOL/src/knxusb`：标准 KNX USB HID 接口（64 字节 HID 报告 + KNX USB Transfer Protocol 头）。打开时用 Bus Access Server Feature 服务问支持哪些 EMI，按 cEMI → EMI2 → EMI1 选一种并设成当前 EMI，再切到链路层模式（不切收不到 L_Data），再问总线连没连；协议细节对照 calimero、knxd 的源码核过（规范原文不公开）；发 L_Data.req，收 L_Data.ind / L_Data.con |
| ↳ HID 读写 | Windows 调系统的 `hid.dll` / `setupapi.dll`（不用 cgo），Linux 读写 `/dev/hidraw*`（默认只有 root 能开，没权限时原样说出来，要加 udev 规则）。macOS 经 purego 调 IOKit 的 IOHIDManager，写报告 2 s 超时同 Windows（不开 cgo，三平台照旧一次交叉编）；没有 Mac，没真跑过 |
| KNX 分析窗口 | 真板子：电脑那头是连接区选的接口；没选、没找到或打不开时窗口照开，电脑那半写原因，板子那半照用。模拟板：没有真的 KNX 总线，电脑那半不开、写「模拟板没有 KNX 总线」；模拟板的 KNX 桩把板子发的那条原样回给板子自己再回一个 ACK，所以板子那半的发、收、确认计数在模拟板上能看 |

### C.3.8 研发测试的接法

定案在 [决策 191](../../tables/DECISIONS.md)。研发老化不单列（[决策 190](../../tables/DECISIONS.md)）：原来研发老化的接标准机、接上位机，都是研发测试选了接法再选时长。

研发测试里 DI / DO 一个接法、AI / AO 一个接法，研发自己选；继电器开合跟 DI / DO 的接法。

| 接法 | DI / DO | AI / AO | 继电器开合 |
|---|---|---|---|
| 互相连 | 回环线束（[决策 188](../../tables/DECISIONS.md)：DO1–6 经继电器 1–6 接 DI1–6，DO7→DI7、DO8→DI8）；DO 逐路开，只有对应的 DI 为 1，关后全 0（同 C.3.9「DO / 继电器 → DI」） | AO1→AI1、AO2→AI2，两边同为电压档或同为电流档，不一致测不了；AO 按目标值输出，AI 读数按板上 k、b 换算后和目标比（同 C.3.9「AO → AI」） | 串着的 DO 持续高，继电器照设定开合，本板 DI 数到的次数等于设定次数 |
| 标准机 | 同工装测试：DI 由标准机 DO 逐路给，DO 由标准机 DI 读（C.3.6「DO、继电器一条链」） | 同工装测试（C.3.2「↳ 标准机接线」） | 同工装测试：标准机 DI 数 |
| 其他机器 | DI 按设定值判，DO 按设定值输出、只记录（下表） | AI 按设定值判，AO 带负载、只记录（下表） | 只记录板子报的次数 |
| 人工 | 人加信号、人量了填（C.3.6「人代替标准机」） | 同 | 跑完问负载实际开合了几次（C.3.6「继电器开合」） |

**接法是其他机器时**（对端「外部仪器」`ext`；前三项和继电器的外部仪器方式也在功能、用户级里，C.3.6「测试方式」）：

| 测试项 | 板子做什么 | 判什么 |
|---|---|---|
| DI 按设定值判 `din.expect` | 按 `ch` 读选中的 DI，每帧都判 | 每一路读到的电平等于设定值：`high` 里列的路该是高，其余选中的路该是低。信号由外部信号源给 |
| AI 按设定值判 `ain.expect` | 读 AI1、AI2，每帧按板上 k、b 和共用档位换算 | 设了目标值（`in1` / `in2`，单位跟档位）的那一路，读数和目标差在 `tol`（% 满量程，默认 1）以内；没设目标的那一路不判。一路都没设不让开始 |
| DO 按设定值输出 `dout.emit` | `ch` 选中的 DO 一直输出高，到时长结束 | 不判，只记录；由外部仪器看 |
| AO 带负载 `aout.load` | 两路按目标值（`out1` / `out2`）一直输出，到时长结束 | 不判、不在结束时量，只记录；目标值必填 |
| 继电器开合 `relay.cycle` | 按设定的次数在时长内开合完（同老化的算法） | 不判开合次数，只记录板子报的次数 |

只有输出项的那几路不算通过也不算不过；输入项第一次不符就停。

| 项 | 做法 |
|---|---|
| 继电器前的提示 | 只在接法是互相连时：开始继电器开合之前先提示「继电器靠 DO 和 DI 判：先确认 DI、DO 是好的」，人确认了才跑。标准机、其他机器、人工各按上表自己的判法，不提示（用户 2026-11-26） |
| 只有人工有的项 | DI 编码器计数、DO 翻转计数、DO 方波：只能人数、人看示波器 |
| 时长 | 研发测试原有的时长；原来研发老化的 1 / 2 / 4 / 8 小时不再单列 |
| 在哪选 | DI、DO、AI、AO、继电器的端口页头一个「接法」下拉，默认人工；页头下一行写这种接法怎么接线。DI / DO / 继电器是一个接法、AI / AO 是一个，在哪页改都一样。卡片按接法换：人工是原来的四张卡和继电器卡，其余接法是这种接法的项（目录里对端含它的项） |
| 怎么跑 | 互相连就是被测板给自己当标准机：按 `refboard.Default` 的接法走标准机那一套，DI 逐路电平和 DO 带负载都走「DO、继电器一条链」（C.3.6），读的 DI 在本板。对端值 `self` |
| 模拟板 | 互相连时 PortTool 在这次运行里把模拟板自己接成回环线束（`simboard.SelfLink`）；只放电流档的 AO，同 C.3.7 |
| 面板 | 测试类型只有研发测试、工装测试（顶栏左上，C.3.10）；没有研发老化测试菜单和第 4 / 7 步 |

### C.3.9 生产老化：板子自己跑

定案在 [决策 187](../../tables/DECISIONS.md)–[190](../../tables/DECISIONS.md)；实现在 `$BOOT/TestCase/porttool/porttool_age.c`（工装固件 0.18.10 起）和 `$PORTTOOL/src/ptpanel/agetask.go`。真板上由 T4-09 验过（2026-11-25，工装 0.18.13）：上电开始、断电接着算、跑满合格、不合格和它的闪码、LED3；没验过写进度时断电。

| 项 | 做法 |
|---|---|
| 场景 | 35–45 ℃ 老化房，只供电不接电脑；产线 ② 写任务，拔线进房，③ 插回读结果（C.3.10） |
| 任务 | bank2 扇区 6（`0x081C0000`）：32 字节头（魔数、秒数、正文长度、CRC），正文一项一行 `<闪码> <目标> <参数>|<字段>:<算子>:<值>[:<上限>];...`，算子 `eq` / `range` / `contains`，`字段[n]` 取 `/` 分开的第 n 段。工装镜像约 180 KB 碰不到这里；⑤ 烧 bootloader 时随 app 区擦掉 |
| 判据 | 板子只比数，限值由 PortTool 写进任务：取判据方案里同一项的 `checks`；RTC 取 R&D 卡片的 `ppm_max`；AO → AI 由 PortTool 按板上 k、b 算；线束、网口、USB 判自己的计数 |
| 命令 | `pt.age begin secs=` / `add <一行>` / `commit` 写任务；`read` 回 `state=<none\|run\|paused\|pass\|fail> secs= elapsed= rounds= fails= items= code=`；`fail i=<k>` 第 k 条失败记录；`clear` 擦掉；`run` 立刻开始（模拟板用） |
| 什么时候跑 | `commit` 只写不跑；上电见到没跑完的任务就跑。收到 `pt.` 命令（`pt.age read`、`fail` 除外）就暂停到下次上电：接着电脑时 RS232 上不是短接线，跑了会误判 |
| 计时和记录 | 只算通电在跑的时间；每 10 分钟追加一个进度字，断电最多丢 10 分钟；每项第一次不过记一条（闪码、目标、轮、秒、读数前 47 字符），之后只计数；跑满追加结束字 |
| 读扇区 6 | 屏蔽故障、置 `SCB->CCR` 的 BFHFNMIGN 再读，读完查 bank 2 的 DBECCERR：断电写坏的字跳过，不进总线故障 |
| RS232 短接时 | 老化中收到的非 `pt.` 行一律不回，否则板子自己的输出绕回来回不完 |
| LED3 | 老化中亮 1 s 灭 1 s；通过常亮；不过按第一个不过项的闪码快闪 N 下、停 2 s 反复。由 1 ms 时基中断（TIM6）每 50 ms 刷一次：SD、RTC 会整段占住主循环，只在主循环里刷会停在灭（工装 0.18.13 起） |

**所有项同时跑**（[决策 200](../../tables/DECISIONS.md)）：勾上的每一项是一个后台活，主循环每一圈轮一遍，每个活一次只做一小段（目标不超过约 20 ms，默认值，没实测），靠外设硬件自己维持的（CAN 重发、DO / AO 输出电平）不占主循环。每 10 s 算一轮：要判的项把这一轮攒下的结果交给判据，不过照「计时和记录」记。例外是 SD 和 RTC：一次要整段占住主循环（SD 写读校验、RTC 1 s 测量窗），所以每次上电的第一轮做一次、之后隔 10 分钟做一次，做完当场判，那几秒里靠主循环的口停一下。网口、USB 上电后要等自动协商、枚举：第一次连上 / 枚举之前不算掉线，一整轮都没连上才算不过。实现在 `$BOOT/TestCase/porttool/porttool_age.c`（调度）和 `porttool_agebg.c`（各后台活），工装固件 0.18.15。

**老化项**（模板 ② 勾选，存在 `aging` 配置；闪码见决策 189）：

| 项 | 闪码 | 接什么 | 一直怎么跑 | 每轮判据 |
|---|---|---|---|---|
| 温度 | 1 | — | 每轮读一次两路（`temp.read`） | 方案 `temperature`，上限换成模板 ② 填的温度上限（[决策 193](../../tables/DECISIONS.md)） |
| SD | 2 | 插卡 | 每 10 分钟 `sd.integrity` 一次，不一直写（卡会磨损） | 方案 `sd-integrity`；只在做过的那一轮判 |
| SDRAM | 3 | — | 整片 64 MiB、四种图样，分段写、分段读回比对，扫完一遍接着下一遍 | 每扫完一遍判：0 个不一致 |
| RTC | 4 | — | 每 10 分钟测一次 32.768 kHz（`lse.freq`） | `ready=1`；`ppm` 在 ±`ppm_max`，没填只要求测得出；只在测过的那一轮判 |
| DO / 继电器 → DI | 5 | 回环线束：DO1–6 经继电器 1–6 接 DI1–6、DO7→DI7、DO8→DI8 | DO7、DO8 每 100 ms 翻转一次，核 DI7、DI8 跟着变；DO1–6 每隔「继电器间隔」（模板参数，默认 10 s；继电器机械寿命有限）轮到下一路：合继电器、DO 开、30 ms 后核只有这一路 DI 为 1，DO 关、断继电器、30 ms 后核这一路回 0 | 这一轮所有核对都对 |
| AO → AI | 6 | 回环线束：AO1→AI1、AO2→AI2，两边同为电压档或同为电流档 | AO 一直输出，每 2 s 在重合量程的 25 %、75 % 两点之间换，换后 50 ms 读 AI | 这一轮所有读数的原始计数在指标表 `aout.aging.tol_pct` 的允差内（没实测）。板上没校准值时 ② 报原因 |
| RS232 | 7 | 端子 C05、C06 短接 | 每 200 ms 发一行 `~age<n>`，不等，收回时对号 | 这一轮发出的行全部收回 |
| 网口 | 10 | 交换机 | 每 100 ms 发一个广播帧（EtherType `0x88B5`），每 1 s 读 LAN8742 的链路状态（[决策 199](../../tables/DECISIONS.md)） | 这一轮链路一直在、发送没出错 |
| RS485 | 8 | A/B 间 120 Ω；板子之间不连 | 收发器一直开着发 | 不判，第 ⑤ 步判（[决策 201](../../tables/DECISIONS.md)） |
| CAN | 9 | CANH/CANL 间 120 Ω | 正常模式、开自动重发，发送缓冲里放一帧：没人应答，控制器一直重发 | 不判，第 ⑤ 步判（[决策 201](../../tables/DECISIONS.md)） |
| KNX | 11 | 带电源的 KNX 总线（老化房没有总线电源就不勾） | 每 200 ms 发一个字符 | 不判，第 ⑤ 步判（[决策 201](../../tables/DECISIONS.md)） |
| USB | 12 | 模板二选一：不接 / USB 陪跑（[决策 202](../../tables/DECISIONS.md)） | 陪跑：板子有空就往 USB 写，房外电脑的 PortTool 一直读、丢掉；不接：不跑 | 陪跑：这一轮一直处于已枚举、写出去的字节数在涨；不接：不判 |

任务行里不判的项判据写 `-`。模拟板没有线束和外设：DO→DI、RS232、网口、USB 在模拟板上每轮直接算过。

**USB 陪跑页**（[决策 202](../../tables/DECISIONS.md)）：老化房外那台电脑上的 PortTool，从顶栏「测试类型」菜单进「USB 陪跑」。

| 项 | 做法 |
|---|---|
| 读谁 | 每 2 s 枚举一次工装板的 USB 口（板子 USB 的 VID/PID），产线工位上登记着的板子跳过（按 C.3.10「板子的 USB 口」的序列号），其余全部打开、一直读、读到的丢掉；拔掉的关、新插的开 |
| 开关 | 页上「开始陪跑 / 停止陪跑」；跑在 PortTool 里，关掉浏览器不停，关掉 PortTool 才停；开着没停的话，下次打开 PortTool 接着跑（记在 exe 旁边的 `porttool_usbrun.json`） |
| 断开的板子 | 行留着、标「断开」、标红，已读数不清；插回（换了 COM 口也一样，按 USB 序列号认）接着用这一行；点「停止陪跑」清空表 |
| 实现 | `$PORTTOOL/src/ptpanel/usbrun.go`（读）、`web/usbrun.html`、`web/js/usbrun.js`（页面 `/usb.html`）、接口 `/api/usbrun` |
| 页面 | 一句说明「老化房里的板子经 USB 扩展坞接到这台电脑，选了 USB 陪跑的老化要开着这一页的陪跑」；一张表，一块板一行：USB 序列号、COM 口、状态（在读 / 断开）、已读多少（KB / MB）、最近一次收到是几秒前；超过 10 s 没收到标红（刚打开还没收到时从打开那一刻算） |
| 产线工位 | 照常跑，不受这一页影响 |
| 判 | 不在电脑这边判；板子自己按「已枚举、写出去的字节数在涨」每轮判（上表 USB 一行） |

### C.3.10 工装产线：一个方块一个工位

定案在 [决策 190](../../tables/DECISIONS.md)；实现在 `$PORTTOOL/src/ptpanel/stations.go`、`line.go`、`linehistory.go`、`web/line.html`、`web/js/line.js`。真板上由 T4-08、T4-09 验过一个工位一块板：烧固件、① ②、③ 的三个按钮和合格；两个工位同时跑还没上板。

**多工位**：每个工位一个面板实例（`ptpanel.Server`），工位 n 的面板在 `/st/<n>/`，接口加同样前缀——都在**同一个** PortTool 进程里。

**单例**（[决策 214](../../tables/DECISIONS.md)，`src/ptpanel/instance.go` 及 `instance_windows.go` / `instance_unix.go`、`panel.go` 的 `Serve`）：一台机器（按登录会话）同一时刻只许一个面板进程，不管 exe 放在哪。锁是操作系统级的——Windows 命名互斥量 `Local\OpenPLC-PortTool-Panel`，Linux/macOS 对用户配置目录下 `PortTool/panel.lock` 加 `flock`；进程一死锁就由系统释放，崩溃不卡住。拿到锁的面板把地址写进用户配置目录 `PortTool/panel.addr`；第二个启动时拿不到锁，就**不开面板、不碰任何串口、不改任何配置文件**，打印一句清楚的话、指出正在运行的那个地址、（除非 `--no-browser`）在那地址开浏览器，然后以非零码退出（`3`）。地址记录探不通（崩溃残留）就当没有，锁而不是这记录决定有没有面板活着，旧记录不挡启动。命令行子命令（`ports`/`validate`/`run`/`version`）不进单例。

**测试专用实例**（[决策 214](../../tables/DECISIONS.md)）：`--test-instance` 开一个站在真面板旁边的实例，**不进单例**（不被挡、不挡别人、不覆写 `panel.addr`），**拒开一切真硬件**——只开 sim 和 `tcp:主机:端口` 板，真串口报「测试实例不开真串口」（`serialx.RefuseReal`），不驱 ST-Link（`stlink.RefuseReal`），不连 KNX USB（`knxusb.RefuseReal`），串口枚举只读照常；必须给自己的数据目录（`--data-dir` 或 `PORTTOOL_DATA_DIR`），没给就拒启动；只绑 `127.0.0.1`；控制台打 TEST INSTANCE（时间、pid、地址、数据目录），浏览器标签和三个页面（研发 / 大屏 / USB）顶栏都打「测试实例」，`/api/state` 的 `testInstance` 给页面。可同时开多个。只在 `--help` 里以「给自动化测试用」列出，UI 里没有。T4-02 把它的 PortTool 用 `start.sh tool --out Output/build/t4-02` 编到单独目录，不覆写人正在跑的 `Output/bin/<os>/PortTool.exe`。

**开到局域网**（[决策 215](../../tables/DECISIONS.md)）：正常面板**绑所有网卡**（`0.0.0.0`，端口照旧先用 65432、被占了换空闲端口），局域网里别的电脑在浏览器输 `http://<这台机器的 IP>:65432/` 就能打开、和本机一样操作板子，**没有登录、没有访问码、没有开关**。Windows 防火墙第一次弹框，在专用网络上点允许。控制台和面板（研发页接线区页脚 `PanelAddr`）都列出本机地址 `http://127.0.0.1:<端口>/` 和每个已启用非回环网卡的 IPv4（地址清单由 `src/ptpanel/lanaddr.go` 的 `lanIPv4s` / `panelURLs` 枚举，经 `servePage` 注进页面 `PANEL_ADDRS`）。浏览器自动打开和 `panel.addr` 仍用 `127.0.0.1`；页面拼给自己的链接用 `location`（`apiURL`、SSE 都相对），不写死 `127.0.0.1`；模拟板 TCP 是客户端去连 Renode 的 `127.0.0.1`，仍回环。测试专用实例仍只绑 `127.0.0.1`。

| 项 | 做法 |
|---|---|
| 工位清单 | exe 旁边 `stations.json`：编号、控制口、ST-Link 序列号；第一次打开只有 1 号。`/api/stations` 列出、新增、删除（只删没连板子的，1 号不删），`/api/stations/set` 改控制口和 ST-Link |
| 各工位自己的 | 端口登记（1 号 `porttool_ports.json`，其余 `stations/<n>/porttool_ports.json`）、ST-Link（擦写都带 `sn=`）、SD 传输锁、适配器自动匹配、标准机（每个工位一台） |
| 板子的 USB 口 | 按 UID 算出的 USB 序列号挑：UID 第 0 字 + 第 2 字的 8 位十六进制，接第 1 字高 16 位（`$BOOT/USB_DEVICE/App/usbd_desc.c` 的 `Get_SerialNum`）；不知道 UID 时只认唯一一个 |
| 共用的 | 界面语言、页面记忆、测试配置、校准存档、`records/` |

**大屏**（`/`，`web/line.html`、`web/js/line.js`）：样子照示例页（用户 2026-11-20 定、11-23 重申），三栏：左「接线（按工位）」、中「产线大屏」、右「在高温柜里」「提交记录」。左栏右边缘可拖宽，记在页面记忆。

| 项 | 做法 |
|---|---|
| 顶栏 | 左上「测试类型 工装测试 ▾」块，点了弹菜单换研发测试或 USB 陪跑（C.3.9「USB 陪跑页」）；旁边「模板 名字 v版本 ▾」块，点了开模板窗口（下面「模板」）；右边「结果提交到：本地 records/（以后换服务器）」。研发测试页的顶栏同样以「测试类型」块开头（C.3.6） |
| 入口 | 打开时按页面记忆 `ui.type` 进上次的测试类型，没记过进工装测试；研发测试是 1 号工位的面板（`/st/1/`）。服务端照同一个 `ui.type`：研发测试时各工位循环停着，1 号工位只按登记自动连控制口、不跑步骤；换回工装测试时循环接着走 |
| 左栏 · 接线（按工位） | 标题下一句「绿点 = 认出。点工位改接线。」；每个工位一块：块头工位号和板子 UID 末 8 位；空工位写「空」；有板子时每根线一行：圆点（绿 = 认出）、名字、认出的口或「未认出」，悬停写设备全名。点一块开这个工位的接线登记 |
| 接线登记 | 窗口标题「工位 n 接线登记」，一张表按被测板 / 标准机 / 电脑上的设备分组，每行名字、登记的设备、「换」：被测板：控制口 RS232、板子 USB（按 UID 算出的序列号找，不登记）、网口（板子报的 IP，不登记）、RS485 转换器、CAN 转换器；标准机：标准机；电脑上的设备：ST-Link、安规仪（预留）、扫码枪（预留）。「换」列出电脑上这一类的候选，选了存进这个工位的登记（控制口、ST-Link 进 `stations.json`，其余进这个工位的 `porttool_ports.json`）；预留两行和不登记的两行没有「换」。ST-Link 的「换」下拉**列出所有插着的探针**（和连接区只列登记那一个不同），每项「序列号后 8 位 · 板子 …uid8 / 板子没上电」，每项带一个「闪灯」键（不选中、只让那个探针闪灯），选之前先认出是哪一个（[决策 218](../../tables/DECISIONS.md)）；所有探针之后、「没登记」之前是「模拟板」：选了这个工位就没有 ST-Link、控制口登记成模拟板，整个面板按模拟板走——控制口那行不再单独改，不自己去找真的 ST-Link 和 KNX 接口（KNX 那行写「模拟板」，没有总线），其余端口由模拟板自己扮演；再选一个真探针就回到 ST-Link 起点的流程（[决策 259](../../tables/DECISIONS.md)）。表下一句「转换器要有唯一序列号（FTDI、CP210x 有，部分 CH340 没有）」 |
| 中栏 | 标题「产线大屏」，一句「一块板一个方块，点进去看详情」，「已可出厂：N」（这次打开以来五步全过的块数）；方块网格；网格下「＋ 增加工位」「－ 删除工位」（弹出空工位让人选，没有空工位时说明先摘下板子，1 号不删）。第一次打开只有 1 号工位 |
| 方块 | 块头：工位号、UID 末 8 位、工装固件版本（比本包旧写「旧」、比本包新写「比本包新」、空片写「空片」、说不清芯片上是什么写「固件未知」（`line.fw.unknown`，不再一律写「无固件」，[决策 213](../../tables/DECISIONS.md)），这几种红字）、LED3 圆点（不合格时亮，板上 LED3 同时亮；可出厂时也亮）、「⋯」菜单（暂停 / 继续、重新开始、摘除板子、设置接线、删除这个工位（只空工位））。下面：步名（「准备：烧工装固件」「① 功能测试」…，可出厂写「✅ 可出厂」）、状态、不合格原因；接线时「还没认出：…」；在跑时「第 k/N 项：端口 测试项」、「这一步 用时 / 约 预计　总计 用时」和进度条；要人点的按钮（烧写 / 升级、继续 / 重新、接着跑 / 重新老化 / 取消老化）；最下一条链：准备、①–⑤，过了绿、没过红、在跑橙、要人动手的蓝。空工位只有虚线框、「工位 n：空」和「⋯」；控制口接不上时这里也只给短词（占用 / 打不开 / 没应答 / 不是工装固件 / 空片）加「?」，占用和打不开不是固件问题、不给烧写（[决策 213](../../tables/DECISIONS.md)） |
| 方块状态 | 等烧写工装固件、等接线（逐根认）、自动在跑、已进入老化模式（拔线拿去高温柜）、从高温柜拿回（马上验收）、老化没跑满没出错、老化已取消（这次不能出厂）、等条件（面板不让开始这一步，写它的原因，插回后缺线也在这里）、不合格已暂停、五步全过可以出厂；人点了暂停写「已暂停：点 ⋯ 继续」 |
| 预计时长 | 准备·烧固件和第 ①、③–⑤ 步按上次同一步在这台电脑上的用时；没跑过不写「约」 |
| 右栏 | 「在高温柜里」：每块板 UID 末 8 位、拔走多久，没有写「没有」；「提交记录（所有工位）」：时间、工位、板子、步骤、结果（合格 / 不合格），最近 40 份，点一行看逐项结果 |
| 单板页 | 点方块进一整页（不是弹窗）：顶上「← 回大屏」、「工位 n · UID 完整」、工装固件、「模板 名字 v版本」（这块板开始时用的）、LED3、暂停 / 继续、摘除板子；页签：准备：烧工装固件、准备：接端口线、① 功能测试、② 老化、③ 验收老化结果、④ 安规、⑤ 用户功能测试、出厂单，合格的标 ✓、不合格 ✗、在做 …。左边是选中那一步：标题、状态（合格已提交 / 不合格已暂停 / 等人动手 / 进行中 / 还没到）和用时、一句这一步怎么做、逐项表（端口、测试项、参数、判据、读数、结果：合格 / 不合格 / 在测 / 没跑 / 等着）；接端口线那一页画这个工位的连接区；老化那一页写大字状态（可以拔线拿去高温柜 / 在高温柜里：拔走多久 / 已拿回 / 还没到）、板子老化时跑的项和 LED3 闪法；⑤ 那一页上面四个子步骤（烧 bootloader、上传 demo、经用户程序测、恢复出厂）；出厂单是五步的结论、用时、提交时间，UID、SN、模板、工位。右边这块板的日志和这一步提交的表单（`records/` 里那份报告）。打开时停在当前那一步 |

**模板**：先配模板再测（决策 190），所有工位用同一个；配置在模板窗口（上面 C.3.6「模板窗口的配置」）。

| 项 | 做法 |
|---|---|
| 窗口 | 左边模板列表：名字、版本、正在用的标「正在用」，最下「＋ 新建模板」（从默认模板复制）；右边第 ① 层：模板名、版本、「保存」（版本加 1）、「用这个模板」；第 ② 层五块：① 功能测试（已选几项）、② 老化（时长几小时）、③ 验收老化结果、④ 安规、⑤ 用户功能测试（几项设置）；第 ③ 层是选中那一块的设置 |
| ① 功能测试 | 左边端口列表：勾、名字、「勾了几项 / 共几项」；右边这个端口的测试项卡：勾、名字、对端（标准机 / 上位机 / 其他仪器，只列这一项能用的；不用对端或固定上位机的写一句）、参数、判据、「怎么跑」一句。端口没勾时写一句怎么勾上 |
| ② 老化 | 时长（手填正整数、选分钟或小时，最长 1000 小时：板上老化计时是 32 位毫秒；[决策 193](../../tables/DECISIONS.md)）、老化项，按三组勾：不用接线（温度、SD、SDRAM、RTC）、要接回环线束（DO / 继电器 → DI、AO → AI、RS232、RS485 的 120 Ω）、要另接（CAN、网口、KNX、USB），每项写测什么（C.3.9），RS485、CAN、网口、KNX、USB 默认不勾（要线束以外的东西）；温度上限（℃）可填，默认 60，只用于老化，功能测试照旧用判据方案（[决策 193](../../tables/DECISIONS.md)）；DO / 继电器 → DI 一项带「继电器间隔」（秒，默认 10，1–3600）；USB 一项是下拉：不接 / USB 陪跑（[决策 202](../../tables/DECISIONS.md)）；RS485、CAN、KNX 写明「老化中只发不判，第 ⑤ 步判」（[决策 201](../../tables/DECISIONS.md)） |
| ⑤ 用户功能测试 | 时长下拉（单次 / 10 分钟 / 30 分钟 / 1 小时）；一句「勾选和接法跟 ① 功能测试一样，要改去 ①」；端口列表和测试项卡照 ① 的设置显示，不能改（[决策 203](../../tables/DECISIONS.md)）；bootloader 版本、demo 程序名灰着写「由交付包定」 |
| ③ ④ | 照示例页画各自的设置卡，现在都灰着、写原因：③ 允许不合格次数、最高温度、最少轮数写「还没做：有一次不过就不合格，跑满才合格」；④ 扫码、绝缘电阻、耐压写「还没定义」（用户 2026-11-23） |
| 存在哪 | exe 旁边 `templates/`：每个模板每个版本一份；正在用哪一个记在页面记忆。没有模板时建「默认模板 v1」 |
| 导出 / 导入 | 模板窗口能导出成一个文件、在另一台电脑上导入（[决策 194](../../tables/DECISIONS.md)）：文件里是这一版的配置、判据方案、共用的 AI / AO 档位（`ranges`），不带标准机登记和每块板的 `calibration/<UID>/ranges.json`；导入前提示会改掉这台电脑的档位和判据方案，导入后选用这个判据方案；同名同版本内容一样跳过，不一样另存「名字（导入）」 |
| 换模板 | 只影响之后接上的板子；正在测的板子按它开始时的模板版本跑完，版本记进 `line.json` 和每份报告 |

**流程**（`stations.go`、`line.go`、`linehistory.go`）：

| 项 | 做法 |
|---|---|
| 工位循环 | 每个工位一个后台循环，经工位自己的面板接口驱动它：空 → 准备·烧固件 → 准备·接线 → ① … ⑤ → 可出厂。`GET /api/line` 全部方块，`POST /api/line/act` 人点的按钮 |
| 认板子 | 每 2 s 在控制口问 `pt.id`（UID、工装固件版本）；不答时每 5 s 用本工位 ST-Link 只读看（`mode=HOTPLUG`，不复位）：扇区 0 头一个字是 `0xFFFFFFFF` 算空片。连着、没在跑步骤时（等拔线去高温柜、不合格、等条件、可出厂、老化没跑满、已取消）也每 2 s 问一次：连续两次不答或 UID 变了算摘下，方块清空、进度留在 `line.json`。RS232 在板子那头拔掉时转换器还插在电脑上，串口不断，只能这样看出板子走了 |
| 准备·烧固件 | 当前版本跳过；没有或版本旧时提示，人点了才烧：镜像取交付包的 `openplc_fixture_<版本>.hex` 或开发机的 `Output/fixture/`，命令同 `start.sh flash` 加 `sn=`；烧不进去时方块一直写着原因（如探针序列号不对），到再点烧写或板子摘下为止；烧好后 5 s 内不经 ST-Link 看，板子还在启动时方块不回到「需要烧写」 |
| 准备·接线 | 控制口连上后跑适配器自动匹配；功能配置勾了 RS485、CAN 时等它们认出来；认全后方块一律给「开始」，人点了才开始；有进度的板子从第一个没过的步接着（[决策 193](../../tables/DECISIONS.md)） |
| ① 功能 | 模板的 ①；面板不让开始时（如要标准机没接），方块停住写原因，修好点「继续」 |
| ② 老化 | 按模板的老化项写任务（C.3.9），方块显示「拔线拿去高温柜」，板子拔走后列进右栏「在高温柜里」 |
| ③ 验收 | 插回、接线认全后人点「开始」再读：有不过判不合格；跑满没错判合格并清掉任务；没跑满没错给「接着跑 / 重新老化 / 取消老化」（取消即这次不能出厂）；插回后 ③ 只要控制口，④ ⑤ 等各自要的线 |
| ④ 安规 | 没定义，记通过 |
| ⑤ 用户功能 | 原来的第 6 步（C.3.5）；模拟板没有 ST-Link，停在这里 |
| 记录 | 每一步一份 `records/<UID>/` 报告，即「提交」，不合格也提交；五步过了哪几步、各步报告的文件名记在 `line.json`（只记文件名：单板页按名字取报告）。插上有记录就接着做 |
| 不合格 | 点亮 LED3（`pt.led fault=1`），方块停下；「继续」重做这一步，「重新开始」同「⋯」菜单里那个（下面「重新开始」） |
| 暂停 / 摘下 | 暂停停下这一步，继续时重做；摘下停下并断开，进度留着 |
| 重新开始 | 「⋯」菜单，有板子时任何状态都能点：停下正在跑的步骤，`pt.age clear` 清掉板子上的老化任务，删掉 `line.json`，回到「接好了」等人点「开始」（[决策 193](../../tables/DECISIONS.md)） |

## C.4 上位机怎么分发、怎么起来

**一个 exe，两种模式。**2026-09-04 拍板，见 [DECISIONS.md 第 7、8 条](../../tables/DECISIONS.md)。

> **和 IAPTool 的关系**（[DECISIONS.md 第 76 条](../../tables/DECISIONS.md)）：两个工具各住一个仓库，彼此不调用、不读对方的文件；串口层两边各一份（`$TOOL/internal/serialx`、`$PORTTOOL/src/serialx`）、各管各的。唯一的例外是第 6 步：PortTool 按命令行调交付包里的那份 IAPTool 上传 demo（[决策 103](../../tables/DECISIONS.md)，见 C.3.5）。
>
> 这不和上面那句冲突 —— 「一个 exe 两种模式」说的是 **PortTool 自己**既是面板又是 CLI，不是说这两个工具要合成一个。受众不同：硬件工程师的工具里不该出现固件签名和 `takeown`。
>
> **面板上的文字默认中文、可选 English / Deutsch，三种都说大白话；固件 printf、`OK`/`ERR` 应答、两个 exe 的 stdout、日志和导出的文件仍然是英文**（[DECISIONS.md 第 11、82 条](../../tables/DECISIONS.md)）。

**交付包**（`$PORTTOOL/start.sh deliver` 打出 `Output/delivery/`，代码在 `$PORTTOOL/tools/ptbuild/`，`start.cmd`、`start.sh`、README 正文的模板在 `$PORTTOOL/tools/delivery/`）里有什么。Windows 和 Linux 的文件放在同一个文件夹，平台无关的文件只有一份（用户 2026-10-16 定）；macOS 暂不进包：

| 文件 | 从哪来 | 缺了怎样 |
|---|---|---|
| `openplc_fixture_<版本>.hex` | 工装镜像，`$PORTTOOL/Output/fixture/`（决策 86） | 不打包 |
| `PortTool.exe`、`start.cmd`、`README.*.html`、`plans/` | 本仓 | 不打包 |
| `PortTool`、`start.sh` | Linux 版：`$PORTTOOL` 的 `Output/bin/linux/PortTool`；`start.sh` 是 `start.cmd` 的 Linux 版（UTF-8、LF），一开头给 `PortTool`、`stage6/IAPTool`、`porttool_simboard` 补可执行位，所以说明里只写 `bash start.sh` | 不打包 |
| `porttool_simboard.exe` | 模拟板（C 外壳 `$PORTTOOL/src/simboard/c/`，打包时现编进 `Output/bin/windows/`）；放在 `PortTool.exe` 旁边，`simboard.Find` 先找 exe 旁边，所以交付包拷到哪都能选「sim」（决策 112） | 不打包 |
| `porttool_simboard` | Linux 模拟板：打包时用 zig cc 交叉现编进 `Output/bin/linux/`（同 `start.sh sim --os linux`），静态链接 | 不打包 |
| `stage6/bootloader.hex` | `$BOOT/Debug/OpenPLC_BootLoader.hex`；同目录的 `.elf` 带工装命令表（`pt.caps`）就拒打包 | 不打包 |
| `stage6/IAPTool.exe` | `$TOOL/Output/windows/IAPTool.exe`（`$TOOL` 的 `build.py` 编出、也是装进板卡包的那份） | 不打包 |
| `stage6/IAPTool` | Linux 版：`$TOOL/Output/linux/IAPTool` | 不打包 |
| `stage6/FixtureDemo.ino.bin` | 打包时用 `arduino-cli` 按装好的板卡包现编 `$PORTTOOL/src/fixturedemo/FixtureDemo/`（`$PORTTOOL` 的 `tools/local.json` 的 arduino-cli 和它的配置，FQBN 从 `$CORE_REPO/tests/_common.py` 读，同 `$CORE_REPO/tests/examples_build/build.py`） | 不打包 |

**版本号**（[决策 120](../../tables/DECISIONS.md)，改决策 110、112）：上位机（`$PORTTOOL/src/cmd/porttool/main.go` 的 `version`，面板顶上写「PC X」，连上板子后后面跟板上工装固件的「Bd Y」，三种语言一样；Y 和本包带的工装固件版本 Z 不同时跟一句「（本包带 Z，板上较新）」或「较旧」，相同时不写（用户 2026-12-01））和工装固件（`$BOOT/TestCase/porttool/porttool.c` 的 `PORTTOOL_VERSION`，`start.sh fixture` 记进 `Output/fixture/VERSION`、镜像按它命名）**前两位一致**，表示一套；第三位各自修小问题时各自升；两边能力有变时一起升次版本，给研发测试加命令、加项这类改进只升第三位。连上板子后前两位不一致，面板顶上提醒「PC X 和 Bd Y 不是一套」。打包时 `start.sh deliver` 查四件：要打进去的 Windows、Linux 两个 PortTool 里都有 `main.go` 当前的版本号（`deliver` 只打包不重编，拦下忘了先 `start.sh tool` 的旧 exe，2026-11-02 出过一次）；两边前两位一致；镜像 `.bin` 的 SHA-256 变了而固件版本号和 `$PORTTOOL/tools/shipped_fixture.json` 里记的一样，拒绝；上位机源码（`src/` 下除 `*_test.go`、`src/plans/`、`src/simboard/c/` 以外的文件，含 `web/`，加 `go.mod` / `go.sum`，按路径排序算 SHA-256）变了而上位机版本号一样，拒绝。后两条不过时，菜单里让人选「内部测试照打」或「不打」，命令行加 `--internal` 照打；内部测试的包不更新 `shipped_fixture.json`，正式发版仍要升版本号（用户 2026-10-20）。拦下时列出要改版本号的每一处（`文件:行`），固件那边含 `FixtureDemo` 的 `FX_PROTOCOL_VERSION`（板卡包 live 和 repo 两份），是在这几个位置里搜当前版本号得出的，不是写死的清单（用户 2026-10-20）。T4-01 的测试不写死版本号，从 `caps_golden.txt` 读；黄金文件由 `TestCase/test.sh t4-01` 按 `porttool.c` 重写，不用手改。比 `.bin` 不比固件源码：同一份源码两次编出来一样（2026-10-13 核过）；比 Go 源码不比 exe：Go 编出的 exe 默认带构建路径，不能逐字节复现。

**方案和固件版本**（[决策 258](../../tables/DECISIONS.md)）：`identity` 步核对的工装固件版本门是 PortTool 自己的，不在端口指标表里，也不写在方案里：方案只写 `"field": "porttool"` + `"expect": "shipped_fixture"`，`ptplan` 读时把它填成对 `$PORTTOOL/src/ptship` 里 `FixtureVersion`（编进 exe 的常量）的 `eq`。这样 PortTool 升级后用的是自己随包发的工装版本，不会被 exe 旁边留下的旧 `port-specs.json` 卡住（T4-10，2026-12-15）。`start.sh deliver` 打包时核对 `FixtureVersion` 等于要打进去的镜像 `VERSION`（`Output/fixture/VERSION`），不等就拒绝并报出要改 `src/ptship/ptship.go`；`go test` 用 `TestFixtureVersionMatchesTool` 盯住它和工具版本一致。版本不对的板子在 `porttool run` 第 1 步不过。

### C.4.0 使用说明（决策 175）

| 是什么 | 怎么做 |
|---|---|
| 在哪 | `$PORTTOOL/src/ptpanel/web/guide/`：`zh.html`、`en.html` 是手写的正文，`shots/<语言>/*.png` 是截图。随页面嵌进 exe，面板顶栏「使用说明」打开当前语言那份（德文打开英文） |
| 截图怎么来 | `go run ./TestCase/host/porttool_panel --port sim --guide`：对模拟板把面板走一遍，每一幕在页面上叠一层标注（框住要点的地方、标编号）再截图，中文、英文各截一套写进 `shots/`。面板改了重跑这一条就更新 |
| 编号对得上 | 每幕的标注表（选择器、编号）写在生成程序里；正文按同一个编号讲「第几步点哪里」 |
| 真板才有的画面 | ST-Link、标准机连上之类模拟板给不出的，用模拟板的样子代替，正文里写明 |

### C.4.1 面板的三种语言怎么做（决策 82）

| 是什么 | 为什么 |
|---|---|
| 面板上每一句话都在一张词典 `$PORTTOOL/src/ptpanel/web/strings.json` 里，随页面嵌进 exe；页面和 Go 都只写键 | 一处出处，「三种语言齐全」只查一张表 |
| Go 不回句子，回 `{"$t": 键, "args": …}`，页面按选的语言拼；写进文件的取词典英文列 | 屏幕跟语言走，文件照决策 11 保持英文 |
| 语言选择存在 exe 旁边的 `porttool_settings.json`（`{"lang": "zh"}`，取 `zh` / `en` / `de`），读不到按中文；换语言 = 刷新页面，会丢结果时先问 | 面板端口每次随机，浏览器存不住；只在页面里的结果刷新就没了 |
| 每条译文记着它译的那一版中文的哈希；`de_reviewed` 为 false 时菜单里的 Deutsch 标「（未审）」（决策 82，2026-10-13） | 中文改了而译文没跟，自检报错；审前也上线，审稿人还没定 |
| 数量比较三种语言一律写符号：`≥`、`≤`、`>`、`<`、`==`、`!=`（如「{f} ≥ {min}{unit}」「开合次数 == 设定次数」「≤ 64 个字符」），不写「不小于」「要等于」「最多」「at least」「höchstens」这类词；不是数量的「至少勾一项」照写文字 | 判据一眼看清边界含不含等号（用户 2026-11-29） |
| 自检 `strings` 一步：键三种语言都有、不空，哈希对得上，页面和 Go 里没有词典以外的中文（明确不译的列在 `strings.json` 的 `not_translated`），同一个键不写两遍 | JSON 读的时候同名键只留最后一份、不报错，下面留着的旧版本会盖掉正在改的那条 |
| 日志窗里的采样帧（如 `!temp … ch1=745/245`）原文照留，下面跟一行译文：字段名用卡片上的叫法，斜杠拼起来的数拆开带单位（温度是「毫伏/0.1 ℃」，AI 是「原始码/引脚毫伏」，AO 是「要求的 DAC 毫伏/实际的 DAC 毫伏/预计微安」），DI 的位图写出哪几路是高，认不出的字段原样写。过滤栏「帧的译文」默认勾上，导出的日志也带（英文） | 用户 2026-11-19：「要把这种结构标识清楚，不然根本不知道什么意思」。原文给查协议的人，译文给硬件工程师 |

```mermaid
flowchart TD
    EXE(["porttool.exe<br/>单文件，Go 交叉编译<br/>HTML/JS 用 embed 打在里面"])

    EXE -->|"双击 · 不带参数"| SRV["绑 127.0.0.1:65432（占用就换空闲端口）<br/>起本地 HTTP，自动拉起默认浏览器"]
    EXE -->|"命令行 · 带子命令"| CLI["机器可读输出<br/>产线序列 / 自动化脚本"]

    SRV --> PANEL["浏览器面板<br/>! 帧经 SSE 推到页面"]
    CLI --> OUT["stdout / 退出码"]

    SRV -.->|"同一份串口驱动、同一份判据"| CLI

    style EXE fill:#e8f0fe,stroke:#4285f4,stroke-width:2px
    style PANEL fill:#e6f4ea,stroke:#34a853
    style OUT fill:#e6f4ea,stroke:#34a853
```

**零安装是硬约束**：拷一个文件过去就能跑，目标机器上不装运行时、不装 Python、不解压 DLL、不要管理员权限。**浏览器不算安装** —— Win10/11 自带 Edge，它是唯一一个「已经在那儿、且不需要我们分发或保证」的 UI 运行时，选它就是为了这个。

**两种模式必须共用同一份判定代码** —— [C.3](#c3-三种用法固件只有一套) 那三种用法共用一份固件，上位机拆成两个程序会立刻出现两边判据不一致。

> ⚠️ **三件还没验证的，都得在一台干净机器上才试得出来**：
> 1. **USB-RS232 适配器的 COM 驱动** —— 它装在操作系统里，不在 exe 里，**这是唯一一个真的可能要装东西的地方**。选型要挑 Windows 自带或 Windows Update 能自动装上的芯片
> 2. **SmartScreen** —— 从网络下载的未签名 exe 首次运行会被拦。真要消掉需要 Authenticode 代码签名证书，**和 `$TOOL` 里那套固件签名是两回事**
> 3. **防火墙** —— 显式绑 `127.0.0.1` 而不是 `0.0.0.0`，理论上不会弹窗要管理员，没实测过
