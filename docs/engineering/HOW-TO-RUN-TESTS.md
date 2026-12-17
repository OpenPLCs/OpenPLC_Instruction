# 测试怎么跑

**每条用例的判据、前置条件、怎么跑都在这里。** 需求和最近结果在 [STATUS.md](../tables/STATUS.md)。

**每条用例都是一段固定的测试代码，自己出结论**（[决策 192](../tables/DECISIONS.md)）：没有代码、或代码判不了的，在它的条目里写明为什么、怎么补。

测试按部件、契约、整机三层分在各仓（[决策 78](../tables/DECISIONS.md)）。每个仓有自己的自检入口，不靠别的仓：

| 仓 | 测什么 | 入口（在那个仓的根目录跑） |
|---|---|---|
| `$BOOT` | bootloader 的主机 C 测试（T1-16、T1-33、T1-36、T1-40、T2-22–T2-34 中归 bootloader 的）、T4-06（工装 DAC 缓冲）、T4-12（工装 KNX 位引擎和收帧层）、P16、P17 | `cd tests && cmake --preset local && cmake --build --preset local && ctest --preset local` |
| `$CORE_REPO` | P3、P4、P5、P15、P19、T2-21、T3-07、T3-08、T3-09、T3-10、T3-12、T3-22、T3-24、T3-25 | `python tests/selfcheck.py`（`--full` 加上约 45 分钟的 P5） |
| `$TOOL` | T1-15、T1-35、T1-19 / T1-20 | `python tests/selfcheck.py` |
| `$PORTTOOL` | T4-01、T4-02、T4-04、T4-05（T4-03 在 WSL 里另跑，见 [HOW-TO-RUN-PORTTOOL-TESTS.md](HOW-TO-RUN-PORTTOOL-TESTS.md)） | `TestCase/test.sh all`（`quick` 跳过浏览器那步） |
| `$TEST` | 契约（P1、P2、P11、P20、P21、P22）、bootloader 替身上的整机用例（T1-18 等，见下文「主机侧测试」）、Renode（T1-37、T1-27、T3-05、T3-11、T4-10）、`$PORTTOOL` 的 T4-01 和 T4-05（要在主机上编固件，`go test ./...` 跳过它们）、`$ETSPROD` 的 T3-23、`TestCase.exe`、上板脚本、T1-34 | `python tools/selfcheck.py`（`--quick` 跳过慢的；上板脚本不进自检） |
| `$ETSPROD` | T3-23（`$TEST` 的 selfcheck 也跑它） | `python -m unittest discover tests` |
| `$PROD` | 文档检查 P7、P8、P9、P13、P18 | `python tools/check_docs.py` |

**每个入口跑完都在自己仓的 `Output/selfcheck/<日期-时间>.json` 留一份结果**（五个仓同一个位置，不进 git，各留最近 30 份）：各步 PASS / FAIL / SKIP、每步覆盖的用例号、跑的时候读到的各仓提交号（工作区有改动的带 `+dirty`）。`$BOOT` 的 ctest 由 `tests/CMakeLists.txt` 写进构建目录的 `CTestCustom.cmake` 在跑前跑后自动写，不用另跑命令。P7 读这五处（见下文 P7）。

**下文的 `tools/...`、`host/...`、`onboard/...` 不加前缀时都在 `$TEST` 根目录跑。** 其他仓的命令写明仓名。

需要「传输进行中」的用例不会自己实现传输，而是**把 IAPTool 当子进程拉起来**跑真实烧写 —— 被测的始终是出货代码路径，不是测试代码里的仿制品。

## `$TEST` 的本机配置

⚠️ **机器相关的路径只允许出现在 `$TEST/config/machine.py`**（PortTool 的在 `$PORTTOOL` 的 `tools/local.json`，由 `start.sh find-tools` 生成）。它是 `tools/init_machine.py` 生成的，不要手写、也没有模板可抄；需要新的本机路径时，把它连同探测方式加进那个脚本的 `SETTINGS` 表。

**上板脚本按 UID 找板子，不记 IP**（用户 2026-10-13 定）：`config/machine.py` 记板子的 `BOARD_UID`，脚本经 `common.board_ip()` 广播 `openplc_discover`、取 UID 相符那条回复的 IP（最多等 20 秒）。理由：板子 IP 由 DHCP 给、会变。`BOARD_IP` 只作覆盖用，填了就不发现，留给广播过不去的网络；脚本的 `--ip` 优先于两者。

⚠️ **`init_machine.py` 有单元测试**：`python tools/test_init_machine.py`（**16 个用例**，三组）。

| 组 | 测什么 | 为什么只能这么测 |
|---|---|---|
| tables | `SETTINGS` / `WHAT_IT_IS` / `EXAMPLES` 三张表是否对得上 | 三张手写表，最常见的编辑错误是加了一行漏一列；不测的话报错发生在你不在场的那台机器上 |
| ports | `detect_rs232_ports()` 的 **macOS 分支** | 本项目没有 mac，所以文件系统是假的，只测排序与去重逻辑 |
| ask_for | 引号剥离、`~` 展开、安装根目录校验 | 提问按定义在自动化里跑不到（只在"stdin 是终端且环境无自动化标记"时发生），只能替换 `input()` |

退出码：0 全过，1 有失败，2 全过但 ask_for 那组因这台机器没有真 CubeIDE / Arduino IDE 而跳过 —— **不假装通过**。

```
python tools/init_machine.py      # 一次性：探测本机路径，生成 config/machine.py（Linux 上是 python3）
python tools/selfcheck.py         # 不需要板子的检查；--list 先看它跑哪几步
python tools/flash_bootloader.py  # 命令行编 bootloader、ST-Link 烧写、复位一次备份域（决策 157，RTC 和备份寄存器清零）、抓启动日志（CubeIDE 必须关闭）
python tools/serial_watch.py      # 只看板子 USB 口（系统日志和 Serial），不碰板子；--ports 改看 RS232
```

⚠️ **测试脚本一律用 Python**（2026-09-01 定）。缺什么会报 `SKIP` 并说清缺什么，**不会静默跳过**。

## 编译 `TestCase.exe`

```sh
# 在 $TEST 下
go build -o Output/windows/TestCase.exe .
```

`go.mod` 用 `replace IAPTool => ../OpenPLC_IAPTool` 引用 IAPTool 的公开包（`iapcert`、`iapproto`、`netiface`），所以 OpenPLC_IAPTool 要放在旁边。

## 运行

```sh
TestCase <case-id|all> --ip=<addr> [--port=56865] [--bin=<file.bin>] [--iaptool=<path>]
         [--key=<owner.pem>]
```

- `--ip` 必填。设备 IP 从 USB 口的 `[sys][NET]` 行读（见下面「测试从哪读板子的输出」），或用 `IAPTool ether` 的广播发现看。
- `--bin` T1-09 / T1-11 / T1-12 需要；`--key` T1-11 / T1-12 需要，是板子当前信任的那把私钥。
- `--iaptool` 默认找旁边仓的 `../OpenPLC_IAPTool/Output/<GOOS>/IAPTool`（Windows 上带 `.exe`）。
- 退出码：全过 0，有失败 1，参数错 2。

## 用例

### TCP 会话规则（`tcp_session.go`）

设备一次只服务一个客户端，且空闲客户端不能永久占住端口。

| ID | 验证什么 | 前置条件 | 判据 |
|---|---|---|---|
| **T1-07** | 空闲连接 60s 后被踢 | 设备停在 bootloader | 连上后保持沉默，在 ~60s（容差 +15s）内被对端关闭 |
| **T1-08** | 空闲连接 50s 内**不**被踢 | 设备停在 bootloader | 沉默 50s 后连接仍在，且 `ping` 仍答 `OK` |
| **T1-06** | 已有连接时第二个连接被拒 | 设备停在 bootloader | 第二个连接被拒（或虽接上但不被服务），**且第一个连接不受影响** |
| **T1-09** | 传输进行中的第二个连接不打断传输 | 设备停在 bootloader，需 `--bin` | IAPTool 报告传输完成且退出码 0，闯入的连接未被服务 |
| **T1-10** | 第一个连接正常关闭后能再连 | 设备停在 bootloader | 关闭后重连成功并被服务 |

### UDP 发现（`udp_discovery.go`）

每一次以太网升级都从一条发现回复开始，所以发现一旦不稳，现场看到的是"板子不见了"。

| ID | 验证什么 | 前置条件 | 判据 |
|---|---|---|---|
| **T1-01** | 四个关键词都应答 | 设备在线 | `openplc_server_where_r_y` / `DISCOVER` / `openplc_discover` / `ping` 全部有回复 |
| **T1-02** | 多轮间隔查询都应答 | 设备在线 | 6 轮全部有回复 |
| **T1-03** | 回复落在工具的超时之内 | 设备在线 | 20 轮全部在 2s（IAPTool 的 `CommandTimeout`）内返回 |
| **T1-04** | 长时间浸泡下发现依然可靠 | 设备在线，`--minutes=N`（默认 10） | 整段时间内零次无应答 |
| **T1-05** | 泛洪被封顶，且封顶不会把发现打死 | 设备在线 | 以约 500 次/秒猛打 3 秒，回复速率不超过 50/s 的上限；**且随后正常查询仍能应答** |

### 签名校验（`signature.go`）

| ID | 验证什么 | 前置条件 | 判据 |
|---|---|---|---|
| **T1-11** | 签名无效的镜像被拒绝 | 设备停在 bootloader，需 `--bin` 和 `--key`（板子信任的那把，用来签挑战） | 传完后设备回 `Signature Failed`（或 `No Signature`） |
| **T1-12** | 被**别的密钥**签过的镜像被拒绝 | 同 T1-11，另需 `--iaptool`（用它生成临时密钥并签名） | 同上。**外加**上传前 `getpubkey` 必须和临时密钥不同 |
| **T1-13** | **已装好的** app 被改坏 → 启动期拒绝 | 板上有能启动的 app、ST-Link、**一个已签名的恢复镜像** | `metadata present` + `App signature invalid or absent`，且**没有** `** APP Mod` |
| **T1-14** | 被拒绝的上传**不破坏已装好的 app** | 紧接 T1-11 之后复位 | 下次启动出现 `** APP Mod ...`，**不是** `no valid application`。用 `python tools/run_case.py --case T1-11 --then-reset` 跑 |

```
python tools/run_s3.py --bin <app.bin>       # 破坏 + 判定 + 自动恢复
```

### 所有权（`python tools/run_takeown.py`，需求 R2-02）

T2-01 / T2-03 的动作走出货工具（`IAPTool takeown` / `setowner`），判据向板子要（原始 TCP `getowner` / `getpubkey`）。`--bad-signature` 是例外：出货工具做不出坏签名，那条验的是板子的行为，所以在用例里手工拼记录。

| ID | 验证什么 | 前置条件 | 判据 |
|---|---|---|---|
| **T2-01** | 认领把没有根的板子绑到一把新密钥上 | 板子停在 bootloader、没有根（不用按键，决策 72） | 判据见模块文档的测试表 |
| **T2-02** | 已有根的板子拒绝第二次认领 | 停在 bootloader、已有根 | 回 `Refused`，`getpubkey` **一字节不变** |
| **T2-03** | 换 owner：现任签名才算数 | 板子已被一把**你持有私钥**的密钥认领 | 判据见模块文档的测试表 |
| **T2-04** | 无签名的高 generation 记录**夺不走**板子 | 同上 | 扫描器看得见那条记录，但 `getpubkey` 仍返回原主人 |
| **T2-05** | 恢复出厂回到没有根 | 板子已被认领，**有人在板子旁**按住 BOOT0 十秒 | 判据见模块文档的测试表 |

```
python tools/run_takeown.py --key b.pem --expect-refused  # 已有根时认领被拒，不需要人
python tools/run_takeown.py --key a.pem                # 无根板子认领，不需要人
python tools/run_setowner.py --current-key a.pem      # 换 owner，不需要人
python tools/run_setowner.py --current-key a.pem --bad-signature
python tools/inject_owner_record.py --key <hex> --also-unsigned 9   # 夺取攻击
```

### 认证与重放（`nonce_replay.go`）

| ID | 验证什么 | 前置条件 | 判据 |
|---|---|---|---|
| **T1-17** | nonce 不重复，**掉电前后也不重复** | 设备停在 bootloader；**要人工断电一次** | 断电前后两批 nonce 全部互不相同（nonce 来自 TRNG，决策 66） |

```
python tools/run_au1.py                 # 编排两个阶段，中间提示你拔电
python tools/run_au1.py --resume         # 阶段 1 已经跑过了，直接等断电
```

### 委托证书怎么在真板子上复现

判据见对应模块文档的测试表。

```
# 管理员：用板子当前信任的那把根，给"同事"的公钥发一张证书
IAPTool pubkey <同事>/keys/fw_signing_key.pem          # 128 hex
IAPTool cert <那 128 hex> --key=<owner.pem> > <同事>/keys/fw_signing_key.pem.cert

# 同事：什么参数都不用加
IAPTool ether app.bin <ip>
```

判据三条，缺一不可：

1. 工具打出 `Certificate was issued by this board's root (<根前16位>...)` —— 不是 `Signing key matches this board`，那是自签路径
2. 上传成功，开机日志出现 `Checksum and signature OK`
3. **复位后进 `** APP Mod`** —— 证明启动期拿存下来的那张证书重验也过了，不只是上传时过了

反向：把证书换成另一把根签的，工具必须**在传输开始前**就拒，且报的是"这张证书不是这块板的根签的"。

## 怎么让设备停在 bootloader

T1-07–T1-10 和 T1-11 都要求设备处于 bootloader 且以太网已起。三种办法：

1. **`python tools/enter_bootloader.py`** —— 全自动，不需要碰板子。**推荐**
2. **按住 BOOT0 复位** —— 日志出现 `** UPLOAD Mod ... (BOOT0 held)`
3. 让 app 收到认证过的 UDP reboot（`IAPTool ether` 的第一步就是这个），但它随后会真的上传

## 主机侧测试（不需要板子）

跑得快、随时能跑，**改完代码先过这一层再上板**。

| 目录 | 怎么跑 | 覆盖什么 |
|---|---|---|
| `$TOOL/tests/iapcert/` | 在 `$TOOL` 下 `go test ./tests/...` | **T1-15** 证书布局（叶公钥 64 B + 根签名 64 B）与根签名覆盖的字节范围（换个范围就验错东西）；委托证书；拒绝格式不对的叶公钥；挑战签名覆盖 `sha256(nonce\|\|msg)` 且顺序不可换 |
| `$TOOL` 根目录、`internal/`、`iapproto/`、`netiface/` | 在 `$TOOL` 下 `go test . ./internal/... ./iapproto/... ./netiface/...` | **T1-35** IAPTool 自己的单元测试：密钥查找顺序（`--key` → `local_config.json` → 用户配置目录 → exe 旁边）、串口层、`iapproto/` 的协议常量与绑物理网卡拨号、`netiface/` 的物理网卡判定、USB 上传结论判读、`-v` 开关。进 selfcheck |
| `$BOOT/tests/bootloader_unit/` | `$BOOT/tests` 下 `ctest --preset local -R T1-16`，需要 gcc/clang 和 CMake | 用 stub 在主机上编译**真实的** `sha256.c` / `iap_cert.c` / `fw_verify.c` / `iap_auth.c` 并跑断言。金标证书由出货工具生成，所以过了就等于 C 和 Go 对同一套线格式达成一致。细节见 `$BOOT/tests/bootloader_unit/HOST-C-TESTS.md`（贴着代码放） |
| `$CORE_REPO/tests/owner_revoke/` | `$CORE_REPO/tests` 下 `ctest --preset local`，需要 gcc/clang 和 CMake | **T2-21** 当前生效的根撤不掉自己（`R4`）。喂一块 RAM 里的假 owner 记录区（按 `owner_slot.h` 的字节布局手搓），在主机上编译并跑**真实的** `owner_root_ro.c`。判据见 [M2 归属与信任](../modules/M2-ownership.md) 的「测试怎么跑」节 |
| `$BOOT/tests/owner_capacity/` | `$BOOT/tests` 下 `ctest --preset local -R "T2-2|T2-3|T1-33"`，需要 gcc/clang 和 CMake | owner 区容量、压缩、`--wipe`、自撤、出厂无根、恢复出厂、连续 40 次换主（T2-22–T2-33、T1-33、T2-27）。判据见 [M2 归属与信任](../modules/M2-ownership.md) |
| `$BOOT/tests/sector15_reclaim/` | `$BOOT/tests` 下 `ctest --preset local -R T2-34`，需要 gcc/clang 和 CMake | **T2-34** 扇区 15 回收中途断电。在主机上编译**真实的** `bootloader_state.c` / `bkp_stash.c` / `owner_slot.c`，flash 和备份 SRAM 用 RAM 代替，在每次 flash 操作之前逐个断电。判据见 [M2 归属与信任](../modules/M2-ownership.md) |
| `host/fakeboard/` | `python host/fakeboard/run_cases.py` | **T1-18a–T1-18g** IAPTool 在传输开始前的密钥/证书匹配决策，六种情况：自签的两种 + 委托证书的三种 + 一把密钥都没有（`T1-18c` 老 bootloader 那种按决策 79 作废）。对着 bootloader 替身跑（`$TEST/host/bootstand`：真 bootloader 代码编成的 PC 程序，见 [BOOTLOADER-STAND-IN.md](BOOTLOADER-STAND-IN.md)），过了工具这一关的几例会真的上传、被替身验签。七种情况的判据见 `$TEST/host/fakeboard/KEY-MATCH.md`（贴着代码放） |
| `host/fakeboard/` | `python host/fakeboard/run_ide_upload.py [--keep]`，需要 arduino-cli | **T1-34** 从 `arduino-cli upload`（IDE 那条命令）烧 bootloader 替身（真 bootloader 代码 + 板卡包 app 一侧的重启握手）：未认领 / 已认领 / 密钥不对。判据和测不到什么见 [M1 固件升级](../modules/M1-firmware-upgrade.md) 的「测试怎么跑」节。⚠️ **几分钟，不进 selfcheck** |
| `host/fakeboard/` | `python host/fakeboard/run_lifecycle.py [--only ID] [--keep]`，selfcheck 的 `T1-22` `T1-38` `T2-05` `T2-19` 四步就是它 | **T1-22 T1-38 T2-05 T2-09 T2-19 T2-20 T2-36** 在 bootloader 替身上：掉电落在擦写窗口、比版本、恢复出厂（`--gesture factory`）及其后果、连续撤销和重复撤销。判的是真 bootloader 代码的决定；按键、真 flash 擦写窗口、CDC 那支仍要真板子 |
| `host/fakeboard/` | `python host/fakeboard/run_protocol.py [--only ID] [--keep]`，selfcheck 的 `T1-01` `T1-13` `T1-28` `T1-30` `T1-32` `T2-01` `T2-11` `T2-15` 八步就是它，每步跑一组 | **T1-01 T1-02 T1-05–T1-14 T1-23 T1-24 T1-26 T1-28 T1-30 T1-32 T2-01 T2-03 T2-11 T2-12 T2-14–T2-17 T2-25 T2-26** 在 bootloader 替身上：现成的 Go 用例（`TestCase`）和 IAPTool 驱动的归属、撤销用例。判的是真 IAP 代码的决定；真 lwIP / PHY 时序、真 flash 擦写仍要真板子 |
| `$TOOL/tests/crypto_ref/` | 在 `$TOOL` 下 `python tests/crypto_ref/run_checks.py [--rounds N]` | SHA-256 构造对 hashlib（309 向量）；IAPTool 真实签名交给一份独立的纯算术 P-256 验证器。对照方法见 `$TOOL/tests/crypto_ref/CROSS-CHECK.md`（贴着代码放） |
| `$CORE_REPO/tests/sd_lib/` | `$CORE_REPO/tests` 下 `ctest --preset local`，需要 gcc 和 CMake | **T3-12** `OpenPLC_SD` 的文件操作：真 FatFs 跑在两种内存盘上（MBR + FAT32、GPT + exFAT），格式化后写、追加、读回、删、建目录、列目录 |
| `$CORE_REPO/tests/knx_role/` | `$CORE_REPO/tests` 下 `ctest --preset local`，需要 gcc 和 CMake | **T3-22** KNX 换角色后的开机恢复：真 `knx/memory.cpp` `device_object.cpp` 读内存里的假数据区，别的角色或不带角色的头部一个字节都不恢复，同角色照常恢复 |
| `$CORE_REPO/tests/variant_check/` | `python tests/variant_check/build.py`，需要 arduino-cli（环境变量 `ARDUINO_CLI` / `ARDUINO_CLI_CONFIG`） | **P4** Arduino 变体头的编译期断言。目前两个：`m4_fmc_pins`（FMC 保留脚表 39 个自洽）、`uart_routing`（printf 控制台在 USART3/PC10，扩展口留着 UART4/PH13-14）。**编不过就是变体头坏了，不是 sketch 坏了** |
| `$CORE_REPO/tests/examples_build/` | `python tests/examples_build/build.py [--only LIB]`，需要 arduino-cli | **P5** 编译板卡包里**每一个 example**（只有自有库带例程，决策 181）。⚠️ **约 45 分钟，故意不进 selfcheck** —— 见下 |
| `host/renode/` | `python host/renode/run.py [--only NAME] [--boot BIN]`，需要 arduino-cli、Renode（`$RENODE`）和 CubeIDE（bootloader 从当前 `$BOOT` 源码现编；`--boot` 给一个现成的镜像就跳过编译） | **T3-05** `OpenPLC_Ports` 的每个例程在 Renode 里经真 bootloader 启动，判启动链、`setup()`、`loop()`、没跑飞。判据和测不到什么见 [M3 应用运行环境](../modules/M3-app-runtime.md) 的「测试怎么跑」节。⚠️ **约 25 分钟（每个例程先编译），进 selfcheck，`--quick` 跳过** |
| `host/renode/` | `python host/renode/boot_outputs.py`，需要 arduino-cli、Renode 和 CubeIDE（把 `$BOOT` 工作区拷进临时目录编，不碰 `$BOOT/Debug/`） | **T1-37** 开机输出置 0：真 bootloader 跳进 `SystemLED`，DO1–DO8、PA4、PA5、PB14 在五个时刻都是推挽输出，电平为低（PB14 为高，KNX 空闲）；BOR 档位不是 3 时开机日志警告、是 3 时不警告。判据和测不到什么见 [M1 固件升级](../modules/M1-firmware-upgrade.md) 的「测试怎么跑」节。⚠️ **约 11 分钟（编 bootloader 和例程占大头）**，进 selfcheck，`--quick` 跳过 |
| `host/renode/` | `python host/renode/boot_entry.py`，需要 arduino-cli、Renode 和 CubeIDE（同 T1-37） | **T1-27 / T1-25** 真 bootloader 怎么决定进上传模式：不按 BOOT0 跳进 app；按住 BOOT0 过开机窗口、10 s 前松开 → 上传模式、不恢复出厂；SRAM4 里放 CDC 请求 → CDC 上传模式且 `MX_LWIP_Init` 没跑，放以太网请求的对照里跑了。判据和测不到什么见 [M1 固件升级](../modules/M1-firmware-upgrade.md)。⚠️ **十几分钟**，进 selfcheck，`--quick` 跳过 |
| `host/renode/` | `python host/renode/behaviour.py [--only NAME] [--boot BIN]`，需要 arduino-cli、Renode 和 CubeIDE | **T3-11** 例程在 Renode 里的行为：按文件头给输入、看输出（`Serial` 另编到 UART4，`RS232` 在 USART3）。判据、和真板的差别、判不了的例程见 [M3 应用运行环境](../modules/M3-app-runtime.md) 的「测试怎么跑」节。⚠️ **约 1 小时**（2026-10-04 实测 58 分钟，含编 bootloader），进 selfcheck，`--quick` 跳过 |
| `host/renode/` | `python host/renode/fixture.py [--only 步骤,…] [--survey] [--serve [--panel]]`，需要 Renode 和 `$PORTTOOL` 里编好的工装镜像、PortTool（`start.sh fixture`、`start.sh tool`） | **T4-10** 真的工装镜像在 Renode 里由 PortTool 跑出货方案：判据、Renode 要补什么、测不到什么见 [HOW-TO-RUN-PORTTOOL-TESTS.md](HOW-TO-RUN-PORTTOOL-TESTS.md)「Renode 里的工装固件」。约 3 分钟，在 selfcheck 里 |
| `host/renode/` | `python host/renode/fault_stop.py [--only bootloader,fixture,sketch,watchdog]`，需要 arduino-cli、Renode、CubeIDE 和 `$PORTTOOL` 里编好的工装镜像 | **T1-41** 故障停机（决策 208）：bootloader、工装镜像、用户程序各出一次故障后输出全关、LED3 闪、不复位、留下记录；看门狗复位后不启动用户程序。判据和测不到什么见 [M1 固件升级](../modules/M1-firmware-upgrade.md) 的 `T1-41`。约 7 分钟，在 selfcheck 里 |

⚠️ **bootloader 替身的上传通道用 61865，不用产品端口 56865**（`$TEST/host/fakeboard/_common.py` 的 `TEST_PORT`）：本机的 56865/TCP 可能被别的程序占着。复制到临时目录的 IAPTool 也写上这个端口，所以两边对得上；板子和出货的 IAPTool 仍是 56865。起替身前 `resolve_port()` 先试绑这个端口的 UDP 和 TCP，绑不上（常见是落进 Windows 动态排除段）就依次换 `FALLBACK_PORTS` 里动态段（49152 起）以外的冷门端口，本次运行的替身和 IAPTool 都用选中的那个，并打一行说明；全绑不上才退出码 2（Windows 会把一段端口划成排除段，替身绑不上）。T1-34 的发现走的是板卡包写死的 56865/UDP，替身在那里也应答。替身每次跑都会先编一遍，要 `HOST_CC` 和 CMake。

### P5 · example 不能腐烂

**范围**：自有库（`OpenPLC_*`）的例程。上游库在板卡包里不带例程（决策 181）。

**什么时候跑**：改了 `OpenPLC_Arduino_PKG` 的任何库之后，以及发版前。**不在 `selfcheck` 里** —— selfcheck 是"改完代码就跑"的东西，往里加 45 分钟只会让人不跑它。

```
python tests/examples_build/build.py              # 在 $CORE_REPO 下；全部
python tests/examples_build/build.py --only SDRAM  # 只挑一个库
```

### 静态检查一览（`P` 系列）

**不碰任何代码执行，看的是源码和文档本身。** `P1`/`P2`/`P3` 对应发版检查单的
`CHK-B1` / `CHK-B2` / `CHK-B3`，以前是人工核对。

| 编号 | 跑什么 | 查什么 | 在哪个自检里 |
|---|---|---|---|
| `P1` | `$TEST/tools/check_version_sync.py` | 固件版本号三处一致，工装固件版本号四处一致 | ✅ `$TEST` |
| `P2` | `$TEST/tools/check_mirror_sync.py` | 跨仓镜像（清单见 ARCHITECTURE.md「跨仓镜像的代码」） + RTC 备份寄存器占用 | ✅ `$TEST` |
| `P3` | `$CORE_REPO/tests/check_core_sync.py` | `$CORE_LIVE` 与 git 仓库一致 | ✅ `$CORE_REPO` |
| `P4` | `$CORE_REPO/tests/variant_check/build.py` | Arduino 变体头的编译期断言 | ✅ `$CORE_REPO` |
| `P5` | `$CORE_REPO/tests/examples_build/build.py` | 板卡包里每个 example 都编得过 | ⛔ 约 45 分钟，故意不进 |
| `P7` | `$PROD/tools/check_status_sync.py` | **三头对账**：需求表 ↔ 用例表 ↔ `selfcheck.py` 的 `CATALOG` | ✅ `$PROD` |
| `P8` | `$PROD/tools/check_doc_dupes.py` | 同一条主张没有写在两份文档里 | ✅ `$PROD` |
| `P9` | `$PROD/tools/check_doc_paths.py` | 文档里点名的每条路径都存在，链接的锚点和路径型链接文字也对得上 | ✅ `$PROD` |
| `P11` | `$TEST/tools/check_tool_sync.py` | 板卡包里的 `IAPTool` 不落后于仓库 | ✅ `$TEST` |
| `P13` | `$PROD/tools/check_no_stale_ids.py` | 改过名的编号没有残留引用 | ✅ `$PROD` |
| `P15` | `$CORE_REPO/tests/vector_alignment/build.py` | **app 的起始地址必须是 1024 的倍数**。正：当前 `build.flash_offset` 编得过；**反：传 `0x20200` 必须链接失败**，且错误里点名对齐。需要 arduino-cli | ✅ `$CORE_REPO` |
| `P16` | `$BOOT/tests/checks/check_icache_is_restored.py`（`ctest -R P16`） | **关掉 I-cache 之后，每条出口都要重新打开** —— `SCB_DisableICache()` 与 `SCB_EnableICache()` 之间不许有 `return`，且 `HAL_FLASH_Lock()` 要排在重开之前。跳转到 app 那一处显式豁免（跳走不回来） | ✅ `$BOOT` |
| `P17` | `$BOOT/tests/checks/check_cproject_ld.py`（`ctest -R P17`） | **`.cproject` 的链接脚本必须是 `${PLC_LD_SCRIPT}` 变量，不是写死的文件名** —— CubeMX 每次生成都会写死它，写死之后工装镜像编不出来。生成后的自动修在 `$BOOT/tools/restore_ld_script.bat`，这道检查兜它失效的情况。见 [../build/CUBEMX-RULES.md](../build/CUBEMX-RULES.md) | ✅ `$BOOT` |
| `P18` | `$PROD/tools/gen_id_map.py --check` | **`ID-MAP.md` 的现行编号表和各文档里真正定义的编号一致** —— 那张表由这个脚本扫出来写进去（决议 69），手改或者新增编号忘了重新生成，都会报红。修法：`python tools/gen_id_map.py --write` | ✅ `$PROD` |
| `P19` | `$CORE_REPO/tests/check_no_sector15_writes.py` | **core 里没有代码写扇区 15** —— 扫 `$CORE_REPO` 的 `cores/`、`libraries/`、`variants/`，见到 `0x081E0000`、`FLASH_SECTOR_7` 与 `FLASH_BANK_2` 同文件、或 `FLASH_SECTOR_TOTAL - 1` 就报红；`FLASH_EraseInitTypeDef` 变量没设 `VoltageRange` 也报红（残值会把扇区擦除变成整 bank 擦除）。扇区 15 只有 bootloader 能写，见 [BOOTLOADER-PROJECT-LAYOUT.md](../build/BOOTLOADER-PROJECT-LAYOUT.md)「Flash 分区」 | ✅ `$CORE_REPO` |
| `P20` | `$TEST/tools/check_golden_vectors.py` | `$BOOT` 提交的 `golden_vectors.h` 和出货 IAPTool 现在生成的同一结构 | ✅ `$TEST` |
| `P21` | `$TEST/tools/check_port_specs.py` | 端口指标表 `$PORTTOOL/src/ptspec/port-specs.json` 和说明 [PORT-SPECS.md](../tables/PORT-SPECS.md) 的键一一对应 | ✅ `$TEST` |
| `P22` | `$TEST/tools/check_repo_hygiene.py` | 每个仓提交的文件：没有控制字符、本机才对的值、临时文件引用、带 CR 的 shell 脚本、编辑器残留、断掉的相对链接 | ✅ `$TEST`，也在各仓的提交钩子里 |

⚠️ **这张表和 `$TOOL`、`$TEST` 两个 `selfcheck.py` 的 `CATALOG` 由 `P7` 对账。**
**新加一个步骤要同时动三处** —— `CATALOG`、这张表、以及模块文档里引用它的那条需求；
少一处 `P7` 就红。

### T2-06 · 已作废

决策 72 取消了公开根，这条告警和它的指纹常量一起删除，见 [M2 归属与信任](../modules/M2-ownership.md) 的用例表。

### P1 · 版本号三处一致

```
python tools/check_version_sync.py       # 在 $TEST 下
```

比对 bootloader（`Core/Inc/IAP_config.h` 的 `OPENPLC_FW_VERSION`）、Arduino core（`boards.txt` 的 `build.fw_version`）、`RELEASE-NOTES.md` 最新的版本标题——三处本来毫无关联，各改各的。对应发版检查单 **CHK-B1**。

工装固件的版本号同样比：`$BOOT/TestCase/porttool/porttool.c` 的 `PORTTOOL_VERSION`、第 6 步 demo 的 `$PORTTOOL/src/fixturedemo/FixtureDemo/fixture_proto.h` 的 `FX_PROTOCOL_VERSION`、PortTool 自己的版本（`$PORTTOOL/src/cmd/porttool/main.go`）和本包配的工装版本（`$PORTTOOL/src/ptship/ptship.go` 的 `FixtureVersion`）四处必须相同（决策 120、258）。`$PORTTOOL` 没 clone 时这一半报 SKIP。退出码：0 一致，1 有分叉，2 缺文件。

### P2 · 跨仓镜像没分叉

```
python tools/check_mirror_sync.py        # 在 $TEST 下
```

`$PROD/docs/repo/ARCHITECTURE.md` 列出的跨仓镜像代码，各仓库没有共享构建系统，一侧改了另一侧不会报错，只会在运行时表现成不相关的症状。比的不是整份文件（C++ 侧有 `extern "C"`，两边 API 也不一样），是**每一项一个语义锚点**——只要求锚点一致。**没被检查覆盖的锚点会在输出末尾点名列出**，全绿不代表全覆盖。硬件配置那一节（镜像第 24 条）逐项比 bootloader / 工装和板卡包的取值：不同的报红，除非检查脚本 `$TEST/tools/hwconfig_mirror.py` 的 `ALLOWED` 里写了理由（这些在输出末尾逐条连理由列出）；`ALLOWED` 里列着、两边却已经一样的也报红；SDRAM 另按数据手册在各自的时钟下核一遍。对应 **CHK-B2**。退出码：0 全部锚点一致，1 至少一处分叉，2 缺文件。

### P3 · core live 与 git 仓库一致

```
python tests/check_core_sync.py          # 在 $CORE_REPO 下
```

比对 Arduino IDE **真正加载**的那份（`$CORE_LIVE`）和板卡包的 git 版（`$CORE_REPO`）。改动在 `$CORE_LIVE` 里做，改过之后编译通过就同步进仓库。五类刻意排除在比对之外：IDE 自己的安装元数据、Go 构建产物（`tools/discovery/bin/`）、编辑器备份、`.vscode/`、只在仓库里不进安装包的 `.gitignore` / `.gitattributes` / `tests/`。**CRLF 与 LF 视为相同**：从网上装的包是 LF，仓库在 `core.autocrlf=true` 下检出是 CRLF，只差换行符不算差异。对应 **CHK-B3**。退出码：0 一致，1 有差异，2 仓库路径不对。

### P7 · 总表和用例名单不得漂

```
python tools/check_status_sync.py        # 在 $PROD 下；加 --list 只打印解析结果
```

需求表（`$PROD/docs/modules/` 下的模块文档和 `docs/engineering/README.md`）引用的用例，和用例表（同几份模块文档、`ACCEPTANCE-CHECKLIST.md`、本文件）定义的用例必须对得上。抓六类漏洞：需求拿某条用例当证据、但没有用例表定义它；用例表定义了某条用例、但没有需求在引用它；某条用例引用的需求号没有需求表定义；`$TOOL`、`$TEST` 两个 `selfcheck.py` 的 `CATALOG` 里有一步没有文档定义；模块测试表里「条件」写主机侧、状态 ✅ 的用例，没有任何例行入口在跑（`$TEST`、`$TOOL`、`$CORE_REPO` 的 selfcheck，`$PORTTOOL` 的 `TestCase/test.sh`，`$BOOT` 的 ctest，或它们调用的脚本；确实在别处跑的写进 `ROUTINE_ELSEWHERE` 并写明原因。T4-05 曾在只有手动菜单会跑它的情况下红了两天、表上仍是 ✅，2026-12-15）；第六类：标 ✅ 的主机侧用例，最近一次有记录的运行是失败（读五个例行入口各自写在 `Output/selfcheck/` 的结果文件，每个用例看跑过它的最新一份，SKIP 不算；同一份里有几步都跑了它（如 ctest 的 24 个 `T2-34.*`），有一步失败就算失败；报出那次的时间、文件和各仓提交号）。还没有任何记录的 ✅ 用例只点名、不报红（快速模式跳过的那些，跑一次完整的就有了）；结果比表旧也不报。退出码：0 一致，1 有漂移，2 缺文件。

### P8 · 一个事实只能写在一个文件里

```
python tools/check_doc_dupes.py          # 在 $PROD 下；加 --min 40 只看更长的断言；--code 连代码块也列
```

把每份文档切成句子，去掉 markdown 加粗之类的强调符号（这样加粗过的一份能跟没加粗的一份对上），任何长到能算"断言"的句子出现在两个以上文件里就判失败。**指针（"见 X"）不算**——指针短且泛化，这正是修复重复的手段本身。**代码块单独报告、不计入失败**：抓下来的日志、命令这类东西合理地要在多处原样出现（发布说明要给客户看到他会看到的确切字符串，验收记录要写板子实际打了什么）——它们引的是那份 `.c` 文件，不是互相抄。退出码：0 没有断言重复，1 至少一处，2 环境问题。

#### P8 扫哪些文件

| 扫 | |
|---|---|
| `$BOOT/RELEASE-NOTES.md` | |
| `$BOOT/docs/` 全部 | 递归 |
| `$PROD` 根的两份 | `README.md` `GLOSSARY.md` |
| `$PROD/docs/` 全部 | 递归 |

⚠️ **点名的路径找不到文件时直接失败**（退出码 2），不静默跳过 —— 静默跳过曾让它一份 `$PROD` 文档都没扫却报 PASS。

### P9 · 文档里提到的路径必须存在

```
python tools/check_doc_paths.py          # 在 $PROD 下；加 --list 打印它 resolve 出的每条路径
```

只检查三种能明确判断"相对谁"的写法：markdown 链接（相对当前文档）、`$BOOT`/`$TOOL`/`$CORE` 这类仓库变量路径、反引号包住的 `docs/`开头的路径（相对某个仓库根）。**故意不检查其余所有反引号路径**——一条不带仓库变量的裸路径意思是"相对这段话在讲哪个仓库"，检查脚本猜不出来。想让某条裸路径也被查到，就给它加上仓库变量前缀。路径里的行号（如 `fmc.c` 后面跟的行号范围）在检查前会被去掉——文件必须存在，行号只是提示，本来就会漂。另外两条（2026-09-24 起）：**链接带 `#锚点` 的，锚点必须是目标文件里某个标题按 GitHub 规则生成的锚点**；**链接文字本身写成一个路径的，文字里的文件名必须和链接目标一致**（防止目标改对了、文字还是旧路径）。链接文字是一句话的不查。

退出码：0 每条路径都能 resolve，1 至少一条断链，2 环境问题。

### P11 · 包里的 IAPTool 不能落后于仓库

```
python tools/check_tool_sync.py           # 在 $TEST 下；加 --list 连两份 usage 一起打
```

修法一条命令：在 `$TOOL` 下 `python tools/install_tool.py`（`build.py` 末尾会自动跑它，所以正常情况下不用手动敲）。

**IDE 的 Upload 按钮跑的不是我们构建的那份 IAPTool**，而是板卡包里的副本（`$A15/packages/OpenPLC_Alpha/tools/STM32Tools/<版本>/<平台>/IAPTool`，`keys/` 也在它旁边）。所以客户手上那个二进制可以比这里所有用例测的那个落后几周，而没有任何东西会说话。比的不是哈希（同一份源码两次构建逐字节都不同，一个哭喊的检查等于没有检查），是**两个二进制自己报出来的子命令集合**：仓库有、包里没有的动词就是缺陷 —— 菜单到不了那个功能。另比两项：包里各平台的 IAPTool（`win`、`linux`、`macosx/IAPTool-amd64`、`macosx/IAPTool-arm64`）是同一次构建（vcs.revision 相同）；`macosx/IAPTool` 和 `$TOOL/tools/macos-launcher.sh` 逐字节相同。退出码：0 全过，1 落后、不是同一次构建或启动脚本不一致，2 有一份二进制不存在。

### P20 · 黄金向量和出货的 IAPTool 对得上

```
python tools/check_golden_vectors.py      # 在 $TEST 下
```

用出货的 IAPTool 在临时目录重新生成一份黄金向量，和 `$BOOT/tests/bootloader_unit/golden_vectors.h` 比；不一样就失败，并打出去 `$BOOT` 更新的命令，**不写 `$BOOT`**。**只比结构**（12 个数组的长度和 5 个固定输入）：每次生成的密钥和签名都是随机的，没法逐字节比，所以证书长度变了抓得到、长度不变的格式变化抓不到。

### P21 · 端口指标表和它的说明对得上

```
python tools/check_port_specs.py          # 在 $TEST 下
```

判据的数只在 `$PORTTOOL/src/ptspec/port-specs.json`（编进 PortTool），每个键判什么、依据、签没签字写在 [PORT-SPECS.md](../tables/PORT-SPECS.md)（决策 255）。两个仓、没有共享构建，一边加了键另一边不会报错，所以这里比：表里每个键在说明的键列里正好出现一次，说明里没有表里没有的键。方案和 PortTool 自己的代码不写数字、每个键都有人用，由 `$PORTTOOL` 的 `go test ./src/ptspec/` 查。退出码：0 对得上，1 对不上，2 少文件。

### P22 · 每个仓提交的文件换台电脑照样成立

```
python tools/check_repo_hygiene.py                 # 在 $TEST 下；扫旁边每个 OpenPLC_* 仓
python tools/check_repo_hygiene.py --repo ../X     # 只扫这几个仓（各仓的提交钩子这样调）
```

只读 git 跟踪的文件（加上已经 `git add` 的）。六条，每条报出来的行以它的标签开头：

| 标签 | 判据 |
|---|---|
| `control-char` | 文本文件里除了 TAB、CR、LF 没有别的控制字符（`0x00`–`0x1F`、`0x7F`）。前 8000 字节里有 NUL 的算二进制，不查。要用就写转义（`"\u0001"`） |
| `machine-value` | 没有具体某个用户的家目录（`<盘符>:\Users\<名字>`、`/c/Users/<名字>`、`/home/<名字>`、`/Users/<名字>`，`you`、`<user>`、`%USERNAME%` 这类占位不算）、工作区的绝对位置、本机的登录名和机器名，也没有本机生成的配置里的任何一个值：`$TEST/config/machine.py` 的路径和 `BOARD_UID`、`$PORTTOOL/tools/local.json` 的路径、`$PORTTOOL/Output/bin/<平台>/stlink_swd.json` 记着的 ST-Link 序列号。例外：专门在标准安装位置里找工具的代码（`$TEST/tools/init_machine.py`、`$PORTTOOL/tools/ptbuild/local.go`、`$PORTTOOL/src/stlink/stlink.go`、`$PORTTOOL/tools/delivery/start.cmd`），以及测试数据（`*_test.go`、`test_*.py`、黄金文件）里抓下来的真序列号 |
| `scratch-cite` | `.md`、`.txt` 不引用临时目录里的东西：`TMP/` 或 `.scratch/` 后面再跟一层目录或一个文件名就算。只写「临时文件，不进 git」 |
| `line-ending` | `.sh` 和 `#!` 开头的文件在仓库里是 LF；`.gitattributes` 写了 `eol=lf` 的文件，工作区里那份也是 LF |
| `leftover` | 不跟踪 `*.bak`、`*.orig`、`*.rej`、`*.swp`、`*~`、`- Copy`、`(1).`、`.DS_Store`、`Thumbs.db`、`desktop.ini` |
| `dead-link` | `.md` 里的相对链接（代码块和反引号里的不算）指向的文件存在。指向已经停用的旧仓的链接是历史，不算 |

第三方代码（`$BOOT` 的 `Drivers/`、`Middlewares/`、vendored 的 FatFs 和 micro-ecc，板卡包的 `system/`、`CI/`、`cmake/` 和上游库，`OpenPLC_Arduino_Tool` 整个仓）不归我们改，`machine-value`、`scratch-cite`、`dead-link` 不查它们；控制字符、换行、残留照查。退出码：0 干净，1 至少一处违规（逐条列出 `标签 仓/文件:行`），2 不是 git 仓。

## 测试从哪读板子的输出（决策 147 落地后）

RS232 不再有系统日志以后：

| 谁 | 读哪 | 要点 |
|---|---|---|
| 上板脚本 | USB 口，只认 `[sys]` 开头的行 | 交权时口会断开重连，脚本按 VID / PID + 板子 UID 重新找口、重开；开机最早那段靠缓存在口打开时吐出。公共函数是 `$TEST/tools/common.py` 的 `open_board_log()` |
| 板子停在 bootloader 的上板脚本 | 经 ST-Link 读 SRAM4 缓存（`read_boot_log_swd()`），只看操作之后新写的记录 | bootloader 的 USB 口只跑 IAP 命令、不吐日志（决策 176）；已经用 ST-Link 复位、烧写的脚本也一律这么读 |
| Renode | 例程用「CDC (no generic 'Serial')」编，`Serial` 落 UART4（`Serial4`）；bootloader 的行和 core 的系统日志在跑完后用 `sysbus` 从 SRAM4 读出 | Renode 不模拟 USB |
| bootloader 替身 | 照旧读 PC 程序的标准输出 | 不受影响 |
| 判据 | 行的内容不变，只换通道：「RS232 上出现 X」改成「USB 口上出现 `[sys]…X`」 | 各用例表统一改一次 |
| RS232 端子 | 只有测 RS232 本身的用例（T3-03、`RS232_Echo` 的回显）和用 `RS232` 打印的板上 sketch 读，口配在 `RS232_PORT` | |

USB 坏了时人工改从网口读缓存（IAPTool 命令）；网口也不通时插 ST-Link 看 SWO。SWO 不进自动测试。

## 板上测试（`$TEST/onboard/`）

| 目录 | 是什么 | 怎么用 |
|---|---|---|
| `rs232/SerialPort/` | UART + USB-CDC 回显 sketch | 用 Arduino IDE/CLI 编译上传，往端子 C05/C06 发字符看回显 |
| `rs232/M5_SerialConflict/` | **T3-03**：`Serial4.begin()` 之后 `RS232` 还能不能收 | 判据见模块文档的测试表 |
| `sdram/SDRAM_Acceptance/` | **T3-02**：`OpenPLC_SDRAM` 封装的 19 条断言 + 清零速率测量 | `python tools/run_sdram.py` |
| `calibration/T3_21_Calibration/` | **T3-21**：校准值在真板子上生效（写已知系数 / 擦空两种） | 判据和跑法见模块文档的测试表 |
| `sdram/RAM_Speed/` | DTCM、AXI SRAM、SDRAM 三处的读写和 `memcpy` 速率，D-cache 关、开各一遍（决策 124；结果在 `OpenPLC_SDRAM` 的 README） | 见下面「RAM 速率实验」 |

### T3-02 · SDRAM 封装（需求 R3-03）

sketch 打 `RESULT <名字> PASS|FAIL` 和 `MEASURE <名字> <数>`，脚本按行判。**任何 FAIL、缺 `DONE`（说明跑一半挂了）、或一条 RESULT 都没有，都算失败。**


### RAM 速率实验

测量，不判对错。sketch 每项打一行 `ROW <cache> <region> <op> <bytes> <cycles> <MiB/s> <check>`（列名见 `COLS` 行），之前的 `INFO` 行是当时的 CPU 频率、cache 和 MPU 状态，最后 `DONE`；`check` 是读回校验，FAIL 说明那一行的数不可信。

```
# 在 $TEST 下；<build> 换成任意空目录
arduino-cli compile --warnings all --config-file <ARDUINO_CLI_CONFIG> --fqbn OpenPLC_Alpha:stm32:OPEN-PLC:pnum=PLC_H743,usb=CDCgen --build-path <build> onboard/sdram/RAM_Speed
python tools/upload_and_watch.py --bin <build>/RAM_Speed.ino.bin --key <板子信任的私钥> --ports <RS232 口> --tail-seconds 20
```

`upload_and_watch.py` 经网口上传并把板子的输出原样打出来，它自带的判据是给 SDRAM 暂存用的，这里只看打出来的 `ROW` 行。结果表写进 `OpenPLC_SDRAM` 的 `README.md` 和 `README.zh-CN.md`，同时写明当时的 cache / MPU 状态（`INFO` 行）。

| 测的 | 怎么测 |
|---|---|
| 区域 | DTCM `0x20000000`（链接脚本不往这放东西，整块 128 KiB 可用）、AXI SRAM（`.bss` 里 256 KiB 数组）、SDRAM（`SDRAM.allocUninitialized()` 256 KiB） |
| 操作 | 32 位顺序写、32 位顺序读（求和并校验）、`memcpy`（前半拷到后半，`bytes` 是拷的字节数）；都用 DWT 周期计数，5 次取最快 |
| cache | 关一遍、开一遍，跑完恢复开机状态；开 cache 期间屏蔽网口中断，结果在 cache 恢复后再打 |
| 读结果要知道 | `memcpy` 是工具链的 newlib-nano 版（`--specs=nano.specs`），反汇编看是逐字节拷。板卡包构建 D-cache 关（`boards.txt` 的 `-DD_CACHE_DISABLED`，`cores/arduino/main.cpp` 的 `premain()`），I-cache 开；bootloader 跳转前关掉 MPU（`$BOOT` `IAPServer/IAP_server.c` 的 `server_jump_to_app()`），2026-12-17 起 app 在 `premain()` 里按 bootloader 的三个区重设（[决策 267](../tables/DECISIONS.md)），三个区都不盖 `0xC0000000`，所以 SDRAM 仍落在 ARMv7-M 默认内存映射的 Device 区，开 D-cache 也不缓存它 —— 以 `INFO mpu_ctrl` 的实测为准（2026-10-14 那次的数是 app 不开 MPU、480 MHz 时量的） |

### T3-03 · 用户的 `RS232` 不被别的 UART 抢（需求 R3-05）

| 判据 | 前置条件 |
|---|---|
| sketch 调过 `Serial4.begin()` 之后，往端子发 5 个字节，`RS232` **全部回显** | 板子在线、RS232 适配器接在端子上（`RS232_PORT`）、`$ARDUINO_CLI` 已配 |

## 板级端口和部件：必要用例和现在怎么测

每个端口、板上部件该测什么（出处是硬件事实或需求），以及三套代码各自怎么测。判据只在各测试项和用例里，这里只写编号；为什么这么分见 [TEST-DESIGN.md](TEST-DESIGN.md)「三套代码，同一批用例」。

| 列 | 是什么 |
|---|---|
| 工装固件 | PortTool 研发 / 功能 / 老化测试的测试项（[PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.6）；没标的是三种测试都有 |
| `FixtureDemo` | 工装完整测试第 6 步（用户级），板卡包编的；和工装固件逐项比对是 `T3-27` |
| 例程 | IDE 里的示例，上板由 `T3-06`（`$TEST/tools/run_examples.py`）测 |
| 其他用例 | 主机测试（板卡包的库在电脑上编、跑，`$CORE_REPO/tests`）和专用的上板用例 |

格子里的写法：测试项、例程名或用例编号 = 在测；**由 demo 覆盖** = 例程走的是同一段板卡包代码，demo 测过就不重测；**无此功能** = 这套代码不做这件事；— = 这一项由同一行别的列测；人工 = 要人看或量。只记录不判的数（速率）不列。

### 通信

| 端口 | 必要用例 | 出处 | 工装固件 | `FixtureDemo` | 例程 | 其他用例 |
|---|---|---|---|---|---|---|
| USB | 枚举成板子的串口，能打开 | `R3-25` | `usb.info` | `usb.info` | 经 USB 上传即验证 | — |
| | 双向大流量收发：不丢、不错，程序读得慢时电脑等 | `R3-23` | `usb.xfer` | `usb.xfer` | 由 demo 覆盖；`USB_Serial` 只测它自己的按行回显 | — |
| | 给运行中的程序经 USB 上传 | [决策 176](../tables/DECISIONS.md) | 无此功能（ST-Link 烧） | 第 6 步经 USB 上传 demo | 每个例程都经 USB 上传 | — |
| | 系统日志走这个口，sketch 里能关 | `R3-22`、`R3-23` | 无此功能 | 写了关：开着口没有 `[sys]` 行，手工 | — | `T3-26`（专用 sketch） |
| 以太网 | PHY 连上，100 Mbit/s 全双工 | 硬件 | `eth.link` | `eth.link` | 由 demo 覆盖 | — |
| | 拿到 DHCP 地址，能被电脑发现 | `R1-03` | 无此功能 | — | `Ethernet_IP` | — |
| | 双向大流量收发，不丢 | 硬件 | `eth.xfer` | `eth.xfer` | 由 demo 覆盖 | — |
| | 经网口给运行中的程序上传 | `R1-03` | 无此功能 | — | `run_examples.py --upload ether` | — |
| RS232 | `RS232.begin()` 之前端子不开，之后能收发 | `R3-23`、`R1-43` | 无此功能 | — | `RS232_Echo` | 手工（`R1-43`） |
| | 连续收发不丢 | 硬件 | `rs232.peer`（它也是控制口） | `rs232.peer` | `RS232_Echo` | — |
| RS485 | 连续收发不丢、不乱 | 硬件 | `rs485.peer` | `rs485.peer` | `RS485_Echo` | — |
| | PD4 / PD5 引脚回读 | 硬件 | `rs485.pins`（研发） | 无此功能 | — | 原来 `TestCase/RS485` 的独立测试已删（[决策 87](../tables/DECISIONS.md)） |
| CAN | 和对端双向收发，没有总线错误 | 硬件 | `can.peer` | `can.peer` | `CAN_Counter` | — |
| KNX | 总线上拉、收发帧（数据链路层） | `R3-12`、`R3-15` | `knx.*`（研发） | 无此功能 | `KNX_BusMonitor`（`T3-13`） | `T3-09` |
| | ETS 下载后和其他 KNX 设备联动 | `R3-16` | 无此功能 | 无此功能 | `KNX_Switch`、`KNX_Inputs`、`KNX_Analog`、`KNX_Temperature`：`T3-14`–`T3-18`、`T3-20` | — |
| | IP 路由器：TP 总线和网口的 KNXnet/IP 之间转发 | `R3-17` | 无此功能 | 无此功能 | `KNX_IPRouter`：`T3-19`，**还没上板跑过** | — |

### 存储

| 部件 | 必要用例 | 出处 | 工装固件 | `FixtureDemo` | 例程 | 其他用例 |
|---|---|---|---|---|---|---|
| SD 卡 | 插卡被认出，卡就绪 | 硬件 | `sd.probe` | `sd.probe` | 由 demo 覆盖 | — |
| | 认出 FAT32 / exFAT，MBR / GPT 分区 | `R3-14`、[决策 169](../tables/DECISIONS.md) | `sd.probe` | `sd.probe` | 由 demo 覆盖 | `T3-12`（两种内存盘：MBR + FAT32、GPT + exFAT） |
| | 写文件读回一致 | `R3-14` | `sd.rw` | `sd.rw` | `SD_ReadWrite` | `T3-12` |
| | `SD` / `File` 接口：追加、`seek`、删除、目录 | `R3-14` | 无此功能（直接用 FatFs） | 无此功能（同左） | — | `T3-12`（和硬件无关） |
| | 经串口收一个文件写进卡 | `R3-13` | 无此功能 | 无此功能 | `SD_FileReceive` | `T3-10` |
| SDRAM | 数据线、地址线不断不短 | 硬件 | `sdram.probe` | `sdram.probe` | 由 demo 覆盖 | — |
| | 全片读写不出错 | 硬件、`R3-03` | `sdram.sweep` | `sdram.sweep` | `SDRAM_Basic`、`SDRAM_DataLogger` | `T3-02`（封装） |
| | 长时间放着数据不丢（刷新） | 硬件、[决策 184](../tables/DECISIONS.md) | `sdram.hold`（研发、功能） | `sdram.hold`（板卡包自己配刷新） | 由 demo 覆盖 | — |

### I/O（自动测都要标准机）

| 部件 | 必要用例 | 出处 | 工装固件 | `FixtureDemo` | 例程 | 其他用例 |
|---|---|---|---|---|---|---|
| DI | 逐路给 24 V，只有这一路读到 1 | 硬件 | `din.level` | `din.level` | `DI_Inputs`，人工 | — |
| | 编码器计数 | 硬件 | `din.quad`（研发） | 无此功能 | — | — |
| DO | 逐路带载，压降不超上限 | 硬件 | `dout.load`；上限 `drop_max` 默认 1 V **还没用良品实测定** | `dout.load` | `DO_Outputs`，人工 | — |
| | PWM 占空比、频率 | 硬件 | `dout.square`（研发，人工） | 无此功能：PWM 只在工装和例程里测，不和工装比对（2026-11-14 定） | `DO_PWM`，人工 | — |
| 继电器 | 逐路吸合、断开到设定次数 | 硬件 | `relay.cycle` | `relay.cycle` | `Relays`，人工 | — |
| AI | 各测试点读数误差在指标表的模拟量精度以内（[PORT-SPECS.md](../tables/PORT-SPECS.md)） | 硬件、`R3-10` | `ain.read1` / `read2` | `ain.read1` / `read2` | `AI_Inputs`，人工 | `T3-07`；`T3-21`（校准值在真板上生效） |
| AO | 各测试点输出误差在指标表的模拟量精度以内 | 硬件、`R3-10` | `aout.out1` / `out2`；带负载 `aout.load`（研发、老化） | `aout.out1` / `out2` | `AO_Outputs`，人工 | `T3-07`、`T3-25` |

### 板上其他

| 部件 | 必要用例 | 出处 | 工装固件 | `FixtureDemo` | 例程 | 其他用例 |
|---|---|---|---|---|---|---|
| 温度 | 两路 0–60 °C，基准 2.4–2.6 V | 硬件 | `temp.read` | `temp.read`；和工装之间的容差 **还没定** | `BoardTemperature` | — |
| LED | 系统灯能闪；选端口时 LED3 快闪 | 硬件、`R3-25`、`R1-44` | `led.blink`（研发，人工） | 无此功能 | `SystemLED`，人工 | LED3 手工 |
| RTC 晶振 | 频率偏差、起振余量 | 硬件 | `rtc.lsefreq`、`rtc.lsemargin`（研发） | 无此功能 | — | — |
| 复位原因 | 读得出这次是怎么复位的 | `R3-11` | `reset.cause`（研发） | 无此功能 | — | `T3-08` |

**还缺的**：标准机那几项（DI、DO、继电器、AI、AO）工装和 demo 都有测试项，还没在板子上比过（`T3-27`）；DO 压降上限、温度容差待实测；`AI_Inputs` 刚加进 `run_examples.py`，还没上板跑；`T3-19` KNX IP 路由器没上板跑过；`T3-13`、`T3-18` 要在 USB 输入下重跑（2026-10-15 人工走时输入还走 RS232）。

## T3-27 · 板卡包下的端口和工装固件下一致，怎么跑

需求 `R3-26`。各端口哪些项在这里比、哪些由别的用例测，见上面「板级端口和部件：必要用例和现在怎么测」。同一块板、同一套接线，PortTool 的工装完整测试先在工装固件上跑第 2 步（功能测试），再在用板卡包编的 `FixtureDemo` 上跑第 6 步（用户级功能测试），两步测同样的项（[决策 127](../tables/DECISIONS.md)）；比对脚本读这一份记录，逐项比两步的结论和读数。理由：两步在同一次运行里，接线、校准值、标准机都是同一套，差出来的只能是两套固件。

**前提**：板子扇区 15 有 AI1、AI2、AO1、AO2 的校准值（完整测试开始前的校准门槛要它）；标准机接好、在「标准机设置」里登记过、自己也校准过；交付包 `stage6/` 里 bootloader、IAPTool、demo 三个文件齐；ST-Link 和板子的 USB 口接着（第 6 步烧 bootloader、上传 demo 要用）。

| # | 做什么 |
|---|---|
| 1 | 交付包里双击 `start.cmd`（Linux 上 `bash start.sh`），选「烧固件进板子」，把工装固件烧进去 |
| 2 | 打开面板：第一步连控制口；第二步连被测板的 USB、网口、RS485 / CAN 转换器、标准机、ST-Link |
| 3 | 第三步选「工装完整测试」。功能测试和用户级功能测试两份配置勾同样的端口、同样的项、同样的参数和 AI / AO 测试点（两份的默认本来一样，没改过就不用动）；用户级功能测试的时间选「单次」。SDRAM 长时间读写两份都默认不勾，要比它就两份都勾上 |
| 4 | 第 ② 层只勾「功能测试」和「用户级功能测试」，点「配置完成，开始测试」。问「从第 N 步继续」还是「从头」时选「从头」：两步要在同一份记录里 |
| 5 | 等它跑完：第 2 步测完，第 6 步烧 bootloader、上传 demo、测、恢复出厂。记录写在 PortTool 旁边的 `records/<UID>/<开始时间>.json`，右侧「结果」页写着路径 |
| 6 | 在 `$TEST` 根目录跑 `python tools/compare_fixture_and_demo_readings.py <那份记录>` |
| 7 | 板子这时只剩 bootloader 和校准值；还要用工装固件就回到第 1 步 |

第 2 步没过时第 6 步不跑，记录里没有可比的，脚本退出码 2：修好再从第 1 步来。两步分在两次运行里时，传两份记录：`python tools/compare_fixture_and_demo_readings.py <有第 2 步的记录> <有第 6 步的记录>`，两份的板子 UID 必须相同。

**比什么**（两步都跑了的项才比；只在一步里的项列出来，不算不一致）：

| 比什么 | 记录里的字段 | 容差 |
|---|---|---|
| 每一项、每一路的结论 | `items[].outcome`（按 `item` 和 `channel` 对上） | 必须相同：这些项的判据是过 / 不过，同一块板两套固件该给同一个结论 |
| AI1、AI2 每个测试点 | 这一点的读数偏差 `dev_pct_fs`（% FS），第 6 步减第 2 步 | 指标表，`ain` |
| AO1、AO2 每个测试点 | 同上，标准机读到的 | 指标表，`aout` |
| 温度两路 | `ch1[1]`、`ch2[1]`（0.1 °C） | 指标表，`temp` |
| 温度通道的基准 | `vdda`（mV） | 指标表，`temp` 的 `vdda` |

容差的数在端口指标表 `$PORTTOOL/src/ptspec/port-specs.json`（[决策 255](../tables/DECISIONS.md)），是各端口名下 `same_as_fixture` 的四个键，判什么、数从哪来见 [PORT-SPECS.md](../tables/PORT-SPECS.md)，脚本里不写数；这几个键只有这个脚本用，适用写「用户级」，P21 查它们都在表里

AI 的原始码（`raw`）和 AO 的标准机原始码（`ref_raw`）照样打出来、不判：偏差就是从它们算的。网口、USB、SD、SDRAM 的速率不比，只比结论：两套固件的协议栈和驱动不同，速率本来不一样（[PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) A.9）。

**测试点怎么对上**：记录里每个测试点是一次 `attempts[]`，带 `set`（目标值）和 `item`（属于哪一项）；脚本按 `item` 认它是哪一路，再按 `set` 对上两步的同一点。

容差默认从 `$PORTTOOL` 仓里的指标表取；现场改过 PortTool 旁边那份就加 `--specs <PortTool 目录>/port-specs.json`。临时放宽某一项用 `--ai-tol`、`--ao-tol`（% FS）、`--temp-tol`（°C）、`--vdda-tol`（mV），按 ± 该值判。退出码：0 都一致，1 有不一致，2 输入不对（读不了、没有第 2 或第 6 步、两份不是同一块板、没有可比的、指标表里缺 `T3-27` 的键）。脚本自己的单元测试：`python tools/test_compare_fixture_and_demo_readings.py`（手写的最小记录，格式照 `$PORTTOOL/src/ptreport/ptreport.go`；没用真记录：模拟板不写记录、第 6 步在模拟板上不能勾，见 [PORTTOOL-FLOW.md](../modules/M4/PORTTOOL-FLOW.md) C.3.3）。

**测不到什么**：demo 没有的项（编码器计数、KNX、复位原因等，A.9）；两步都只跑一次，读数的离散只靠容差兜着。

## T1-21 / T1-22 · 掉电中断，怎么跑

```bash
python3 tools/run_s4.py --case a --bin <app.bin> --pad-to 1835008 --retry 3
python3 tools/run_s4.py --case b --bin <app.bin> --pad-to 1835008 --retry 3
```

⚠️ **`--pad-to` 两条都要，而且要补到 app 区上限 1835008。** 不补零时窗口只有几秒，人抓不住；补满之后传输窗口约 34 秒、擦写窗口约 20 秒。

| | |
|---|---|
| **判据 T1-21** | 传输窗口内断电 → 重新上电后**旧 app 照常启动**（日志出现 `APP Mod`，且**没有** `App signature invalid or absent`）|
| **判据 T1-22** | 擦写窗口内断电 → 上电报 `App signature invalid or absent`，**且重传一次能恢复** |
| **窗口锚点** | `Staging in SDRAM` 之后 / `Erasing application region` 之前 = T1-21；`Erasing application region` 之后 = T1-22。字符串对齐 `OpenPLC_BootLoader/IAPServer/IAP_server.c` |

## T1-27 · 按住 BOOT0 强制进上传模式，怎么跑

```bash
python3 tools/run_boot0_upload_mode.py
```

脚本只读日志并判定，**一次复位都不发**；板子停在 bootloader，日志经 ST-Link 读 SRAM4 缓存，所以要接 ST-Link。整个手势由人做：

1. 按一下复位键并松开
2. **一看到系统指示灯快闪就按住 BOOT0**
3. 灯停了再按约两秒，然后松开

| | |
|---|---|
| **判据** | 日志同时出现 `** UPLOAD Mod ... (BOOT0 held)` 和 `** Reset cause: PIN` |
| **为什么复位不能由 ST-Link 驱动** | BOOT0 是**启动模式引脚**。按住它的时候复位，芯片去启动 ST 自带的 DFU，我们的 bootloader 根本不执行 —— 开机日志没有新记录，USB 上出现 `DFU in FS Mode`，要等下一次「BOOT0 为低」的复位才退出 |
| **为什么用指示灯当信号** | `Core/Src/main.c` 的 `boot_window()` 让系统指示灯快闪 2 秒，**灯闪的那 2 秒就是窗口本身**；开机不动任何继电器（决策 71）。PC 这边看不见它。⚠️ **期间根本不看 BOOT0**，只在 2 秒那一刻读一次 |
| ⛔ **破坏性** | 长按超过 10 秒会**武装恢复出厂，松手就执行**。而这条用例需要长按，两者分不开。**在已认领的板子上跑会抹掉 owner 密钥** |

## T1-28 · metadata 区满了能回收，怎么跑

```bash
python3 tools/run_journal_reclaim.py --bin <app.bin>
python3 tools/run_journal_reclaim.py --inspect     # 只读，报告当前槽数
```

| | |
|---|---|
| **判据** | 灌满后板子报 `** Metadata area full - the next successful update reclaims sector 15. **`；一次上传后日志出现 `Reclaiming sector 15 (<n> metadata slots, root area compacted)`；**且板子照常启动 app**。⚠️ **校准值区那 8 KiB 必须原样还在** —— reclaim 擦的是整个扇区 |
| **为什么不能靠反复上传灌满** | 一次上传只占 7 槽，3583 槽要 511 次上传、大半天 |
| **为什么必须整片读回来再整片写回去** | 扇区里存着当前 app 的 metadata（签名和证书**伪造不了**）**以及校准值**，而 `STM32_Programmer_CLI` 写之前会擦整个扇区 |
| **留的空槽必须少于 7** | 回收只发生在写 metadata 的那一刻，而一条 metadata 占 7 槽 |

## 五条用户路径 · 从出厂态跑一整轮

**这一节是整轮的剧本**，按[决策 72](../tables/DECISIONS.md)（出厂无根、第一次上传自动认领）写。
单条用例各自能跑，但客户是沿着一条路径走下来的，**顺序本身就是被测对象**：
② 的恢复出厂只有在 ① 真的认领过之后才有意义，⑤ 的证书由 ④ 换上的那把根签发。

| | 路径 |
|---|---|
| ① | 出厂板经 USB 第一次上传，自动认领 |
| ② | 恢复出厂回到没有根，下一次经网口上传再自动认领 |
| ③ | 已认领的板子经网口继续上传，并升级 |
| ④ | `setowner` 换根：旧根被拒，新根能传 |
| ⑤ | 根持有者给同事签叶证书，同事用自己的私钥上传 |

> ⚠️ **整轮只要人到板子跟前 1 次**：路径 ② 复位后按住 BOOT0 超过 10 秒。放在 ② 是为了把唯一的动手步骤提到最前面，之后全部无人值守。
> 回到出厂态走 ST-Link，不用人按；路径 ① 要一根接到板子 USB 口的线。

⚠️ 决策 72 之后，路径 ①② 的用例 `T2-35` `T2-36` 2026-10-08 上板通过（见 [M2](../modules/M2-ownership.md) 用例表）；这份剧本整轮连跑有没有做过，没有记录。

### 怎么跑

```bash
python3 tools/run_five_paths.py --elf <boot.elf> --cdc <COM口>   # 整轮
python3 tools/run_five_paths.py --dry-run                         # 只打印计划，什么都不碰
python3 tools/run_five_paths.py --from 3 --owner-key <owner.pem>  # 从路径 ③ 续跑
python3 tools/run_five_paths.py --only 1 2                        # 只跑这几条
```

⚠️ **破坏性**：整片擦除（校准值先读出再写回）、前后认领两次。
⚠️ 用 `--elf` 指定 bootloader；脚本见到工装镜像（`PORTTOOL_ENABLE=1`）会拒绝烧。工装从决策 86 起不再编进 `$BOOT/Debug/`，但旧的构建可能还留在那里。
⚠️ **上板前先用当前 core 重编 `Output/probe-images/` 里的两个探针镜像** —— 旧镜像里的 `owner_root_ro.c` 读的是旧地址。

自动认领时脚本把 IAPTool 的用户配置目录挪进 `--keydir`，生成的私钥落在那里，**本机真正的私钥不会被读到或覆盖**。

**某一步没过就停**，不往下跑：后面每一步都建立在前一步留下的状态上。

### 步骤与判据

| 步 | 做什么 | 判据 | 用例 | 要人吗 |
|---|---|---|---|---|
| 0 | 造出厂态 | 见下「出厂态怎么造、怎么证明」 | — | — |
| **①** | 经 USB 上传 v1，本机没有私钥 | IAPTool 打出 `This board has no root yet` 和 `Claimed.`，私钥生成在它打印的路径下且文件存在；v1 起来 | `T2-35` | — |
| **②-a** | 复位后按住 BOOT0 超过 10 秒 | 板子打 `FACTORY RESET DONE` | `T2-05` | ✋ **唯一一次** |
| ②-b | 普通复位 | ① 装的 app 不再启动（`App signature invalid or absent`，没有 `APP Mod`），`getpubkey` 回 `none` | `T2-09` | — |
| ②-c | 经网口上传 v1，换一个空的配置目录 | 同 ①，经以太网；认领的私钥和 ① 那把不同 | `T2-36` | — |
| ③-a | 拿另一把密钥 `takeown` | `Refused`，`getpubkey` 一字节不变 | `T2-02` | — |
| ③-b | 用 owner 私钥经网口上传 v2 | 版本串 v1 → v2 | — | — |
| ④-a | 坏签名 `setowner` | 被拒，什么都没变 | `T2-03` 负向 | — |
| ④-b | 正确签名 `setowner` 换到新根 | `OK`，generation +1 | `T2-03` 正向 | — |
| ④-c | 用旧根签的镜像上传 | 被拒，app 区一字节未动 | `T2-10` | — |
| ④-d | 用新根签的镜像上传 | 装上并启动 | — | — |
| **⑤** | 新根给同事签叶证书，同事用自己的私钥上传 | 上传成功并启动 | `T2-11` | — |

**三条贯穿全表的原则**：反向用例必须配正向对照；判据不能只看「某行日志没出现」；结果问板子要，不问工具要。

⚠️ **按叶点名作废不在这一轮**，归 `T2-15`–`T2-20`；④ 测的是「换根让旧根失效」。

### 出厂态怎么造、怎么证明

```bash
python3 tools/reset_board_to_factory_state.py --elf <boot.elf>  # 擦除 + 烧 bootloader + 写回校准值 + 复位备份域（决策 157）+ 验证
python3 tools/reset_board_to_factory_state.py --check-only      # 只验证，绝不写
```

**判据要两类证据，缺一不判 PASS** —— 一类读 flash，一类读开机日志（出厂板子停在 bootloader，日志经 SWD 读 SRAM4 缓存），互相印证：

| 类别 | 判据 |
|---|---|
| 读 flash | 根区 `0x081E2000` 起 8 KiB 全 `0xFF` |
| 读 flash | app 区 `0x08020000` 起 256 字节全 `0xFF`；metadata 区 `0x081E4000` 起 256 字节全 `0xFF` |
| 读 flash | 校准值区和擦除前逐字节相同；`0x081FFFE0` 有 bootloader 第一次启动写的布局标记 |
| 启动日志 | `Owner slot: empty - no root` |
| 启动日志 | `Bootloader state: 0/… metadata slots used, metadata absent` |

⚠️ **「擦完先单独验一次」不能省** —— 烧在一次失败的擦除上面的 bootloader 照样能启动、照样打出所有正确的行。
⚠️ **日志一个字都没抓到时报 INCONCLUSIVE，不报 PASS。**

### 升级要怎么观察

「升级」要看见的是「装上去的东西真的换了」，所以要两个可区分的镜像：`Output/probe-images/iap_probe_v1.bin` 和 `iap_probe_v2.bin`，
启动时打不同的版本串，判据是日志里那个串从 v1 变成 v2。

### 这一轮测不到什么

| 测不到 | 为什么 |
|---|---|
| 两块板的 MAC 是否真的不同 | 归 `R1-14`，2026-09-28 两块板实测过 |
| 掉电中断 | 归 `T1-21`/`T1-22`；扇区 15 回收中途断电归 `T2-34`（主机）和上板断电那一项 |
| 精确作废单张叶证书 | 归 `T2-15`–`T2-20` |

## R1-31 · 备份域失效能被发现：已实地验证，没有脚本

**没有专门的脚本，也不打算写** —— 2026-09-19 正负两个方向都在真板子上触发过。判据在 `$BOOT/IAPServer/iap_auth.c` 的 `iap_auth_report_backup_domain()`。

| 方向 | 怎么出现的 | bootloader 打的 |
|---|---|---|
| 域丢了 | witness 写进去之后被 app 清掉（当时两边 RTC 时钟源不一致） | `** Backup domain was lost ... **` + `The RTC has restarted from a fixed time.` |
| 域还在 | 时钟源统一之后 | `Backup domain retained` |

⚠️ **这两行 2026-09-24 起不再提重放保护**（决议 66：nonce 改由 TRNG 出，不再住备份域）。
丢了域影响的是 RTC 走时，**不影响上传能不能通过认证**。

⚠️ **要再现得自己制造一次备份域丢失。** core 自带 `resetBackupDomain()`
（`$CORE_REPO/cores/arduino/stm32/backup.h`）能清整个域，不必拆电池。

## 断电上电后板子起不来：上电监视（没有用例编号）

工装镜像曾在断电再上电后卡死在 HardFault（BOR 停在出厂的 0 档，改成 3 档后没再复现，见 [BOOT-SEQUENCE.md](../modules/M1/BOOT-SEQUENCE.md)「开机检查欠压复位」）。要数「断电上电 N 次都起来了没有」时用 `python $TEST/tools/run_power_cycle_watch.py [--uid <BOARD_UID>]`：人反复断开、接通板子的 24 V，Ctrl+C 结束。

| 看什么 | 怎么判 |
|---|---|
| 上电、断电 | ST-Link 量到的目标电压：> 2 V 算上电，< 1 V 算断电（这是唯一说「电」而不是说软件的信号） |
| 起来了 | 上电后 6 s（`--up-s`）内板子的 USB 口按 VID/PID 和 `BOARD_UID` 推出的序列号出现 |
| 没起来 | 不停核地经 SWD 读 DHCSR（第 19 位 S_LOCKUP）、CFSR、HFSR、BFAR，打出 SRAM4 开机日志最后几行，AXI SRAM 0x24000000 起 8 KiB 存进临时文件，再经 NRST 复位，等下一次上电 |

前提：板子接 ST-Link，PortTool 关掉（它轮询同一个探针）；板上镜像要开机就起 USB（工装固件 ≥ 0.18.11 是这样）。**每次上电都起来才算过**。

## 未覆盖

还没有用例的需求和每条的状态在 [STATUS.md](../tables/STATUS.md)。
