# 战舰世界 0.7.12 离线版项目交接

## 快速接手

本机已部署 Combat-v123，已按官服 15.11 校准非 ARP 主炮 AP 和 HE，高级商店和兵工厂已分开售舰。欧洲和荷兰有独立科技树页，泛美有巡洋舰、驱逐舰和战列舰三条分线。v122 基线为 `1ce3ecf`，v121 基线为 `cfa7533`，v120 基线为 `735e343`，v119 基线为 `6b7a518`，v118 基线为 `e67525e`，v117 基线为 `45f4404`，v116 基线为 `2a6d449`，v115 基线为 `e790af3`，v114 基线为 `82b1c6d`，v113 基线为 `8678189`，v110 的功能基线为 `dev` 的 `c20c0af`。后续提交可能已经改变现场。这里的提交号用于查历史，不要据此回退分支或安装目录。

1. 先按 [AGENTS.md](../AGENTS.md) 检查仓库、远端、分支和工作区。日常开发走 `dev → origin/dev`。未获明确指示不更新 `main`。遇到已有改动先报告并保留。
2. **写代码在 `G:\WoWsOfflineDev\wws-offline-0712`，玩家运行的是 `G:\WWS-Offline-0712`。** 提交和部署是两件事。安装版有独有逻辑和数据，整目录覆盖会丢补丁。仅有 Git 仓库无法重建这台机器的游戏环境。
3. 用户以实际游玩验证为主。先区分讨论、只读排查、制作补丁、实装。对局中可以看日志和在独立目录制作补丁。需要替换运行文件时等正常退出，不强关游戏。除非明确要求，不改玩家资产、账号、存档或官方客户端。
4. 项目保留旧版 RTS 航母操作和 0.7.12 客户端。用户暂不做潜艇和新版航母玩法。行动以港口 F8 网页为主，新科技树的补充入口是 F9。原生剧情按钮已反复尝试，暂缓继续投入。
5. 用户已确认 v116 西班牙和其他国家的科技树都能显示，v117 西班牙 I 级朱庇特可以检视，v118 从朱庇特配件页进入 II 级正常。西班牙后续各级仍待逐舰实测。高级商店有四个单独入口。军团切页、山本五十六与哈尔西天赋和传奇升级品仍待玩家复核。额外战斗收益按用户选择默认暂停。
6. 按需读 [部署和回退](#部署和回退)、[功能索引](#功能索引)、[历史故障](#历史故障与排查顺序)、[科技树与后续工作](#科技树与后续工作)。旧聊天里的数值和方案可能已被多次调整，定值前复查当前运行数据。

## 本机目录与版本差异

| 位置 | 用途和边界 |
|---|---|
| `G:\WoWsOfflineDev\wws-offline-0712` | Git 源码、工具、测试、少量客户端覆盖文件和文档。`dist` 是本机暂存与归档，默认忽略 |
| `G:\WWS-Offline-0712` | 安装器生成的可玩目录。快捷方式执行 `C:\Windows\System32\wscript.exe "G:\WWS-Offline-0712\Start-0712.vbs"`。排错可用这里的 `Start-0712.cmd` 或 `.ps1` |
| `G:\WoWsOfflineDev` | 玩家放置原作者说明、群友补丁和压缩包的地方。先比对清单、版本和同名文件，保留玩家自己的改动 |
| `G:\Games\World_of_Warships` | 新版官方客户端，本次核对版本 15.11.0.13699633，仅作本地资料参考。`bin\13699633\idx` 配合 `res_packages`，勿混用旧的 `13533378` 索引。15.08 侧载包是另一套输入 |

在仓库根目录打开 PowerShell。下文使用这些变量，重复使用前先核对实际构建号。

```powershell
$home0712 = 'G:\WWS-Offline-0712'
$server = Join-Path $home0712 'server'
$build = Join-Path $server 'client\bin\1219756'
$mod = Join-Path $build 'res_mods\0.7.12.0'
$py2 = Join-Path $home0712 'tools\python2-2.7.18\tools\python.exe'
```

### 源码与运行文件对照

按 `git ls-files` 中 `server` 根目录的 79 个 Python 文件和 `port.css`、`port.js`，逐个对比安装版同名文件。共 81 个，其中 57 个字节相同，3 个仅换行或 BOM 有别，17 个有内容差异，4 个仅在仓库。此统计不含子目录、资源、数据库和二进制文件。

| 文件 | 安装版情况与维护注意事项 |
|---|---|
| `arena_dispersion.py`、`port_store.py`、`port_tiny.py` | 仅换行或 BOM 差异。核对补丁时可以归一化比较，计算部署哈希时保留原字节 |
| `BattleDefinitions.py`、`arena_afterbattle.py`、`arena_codec.py`、`arena_skills.py`、`arena_terrain.py`、`arena_weather.py`、`native_bootstrap.py`、`port_campaigns.py`、`port_items.py`、`port_ships.py`、`ship_extensions.py` | 这 11 个文件的内容差异限于 Python 2 的 `__file__` 路径解码，Windows 用 `mbcs`，其他平台用 UTF-8。合并时保留兼容处理 |
| `arena_duel.py` | 本机有额外的导航、提前量、命中勋带和辅助开关，部分默认关闭。旧 `_commander_kill` 仍有定义，v110 已断开旧调用。勿再接回每 3 杀触发的旧逻辑，以免与 `arena_talents.py` 重复 |
| `arena_air.py` | 本机有手动投弹椭圆第 2 项乘 0.5 的代码。当前 `_bomb_ellipse` 取第 1 项再调用 `arena_balance.dive_axes`，不能光看常数判定生效或再叠一层 |
| `arena_effects.py` | 本机有额外的炮弹、命中和炸弹勋带处理。`FORCE_AP_BOMB_CITADEL` 为关闭状态 |
| `arena_armor.py` | 本机 `DEPLETED_SECTION_HIT_FRACTION = 0.10` 处理耗尽分区上的有效穿入。判定被装甲挡住时不能由此发放伤害 |
| `arena_navigation.py` | 本机预测转向的一处倍率为 30，仓库为 15。涉及集体转向、瞄准抖动时两边都要看 |
| `arena_ballistics.py` | 仓库多一处面向 Python 3 的 `xrange` 兼容处理 |
| `build_native_methods.py`、`build_port_ships.py`、`native_schema.py`、`ship_migration_scope.py` | 仅在仓库的构建或检查工具，安装目录未找到同名文件 |
| `arena_shell_info.py`、`fps_limit_patch.py`、`service_level_patch.py`、`signal_flags_patch.py` | 安装目录额外的 4 个脚本，不计入上述 81 个。保留并检查它们的调用点 |

启动链也有差异。两边 `Start-0712.cmd` 一致。安装版 `Start-0712.ps1` 缺少仓库的 `-SetLocalLogin` 和自动刷新 RTS 脚本的步骤，两处等待均为 60 秒，仓库为 12 秒和 10 秒。安装版 `tools` 没有完整的仓库工具集。不要直接用仓库启动脚本替换现用版本。

### 数据、客户端和存档

- 安装版 `server\client` 包含 `bin`、`res_packages` 和 `steam_api.dll`。原版构建号为 `0.7.12.1219756`，覆盖目录名为 `0.7.12.0`。这两个数字不同是正常现象。
- 本次仓库的 `server\data` 仅见忽略的 `arp-roster.json`，没有完整客户端、存档、状态或嵌入式 Python 2。安装版 `$server\data` 含 `ships.json`、`items.json`、`ship-extensions.json`、`arena_battle.json`、`arena_air.json`、`arena_main_slots.json`、`arena_visual_slots.json`、`arena_sections.json`、`arena_terrain.json`、`arena_skills.json`、`native-schema.json`、`native-research.json`、`modern-tech-tree.json`、`imported_torpedoes.json` 等。行动还有 `$server\newport.json`、其他场景文件、`operation_art.json` 和 `operation_voices`。
- 客户端覆盖集中在 `$mod`，常查 `scripts.zip`、`content\offline_ships.json`、`content\native-research.json`、`gui\lobby\shipstree.xml` 和 `shipstree_NA.xml`、`gui\lobby\moduletree`、`gui\modernization_icons`、`texts\<语言>\LC_MESSAGES\global.mo`。仓库的 `client_mods\0.7.12.0` 只跟踪三份独立模块树 XML，本次与安装版一致。
- **`$server\saves\qa-0712.sqlite3` 是玩家实际存档。** `WWS0712_UI_TEST=1` 对应 `qa-0712-ui-test.sqlite3`。测试前核实所用进程的环境及数据库路径。`saves\f8-mode.txt` 和 `saves\operation-voice.txt` 保存模式或语音选择。登录信息、密钥、会话、数据库、日志、备份和游戏资源均留在本机。
- 参考 [开发说明](DEVELOPMENT.md) 时注意，安装目录本次未见 `server\schema-source` 或 `server\state\superships\package\xi-command.json`。重新生成前应核对输入是否存在，勿用空表覆盖运行数据。

## 部署和回退

### 先定位实际执行链

安装版 `Start-0712.ps1` 启动 Rust 服务 `server\target\debug\wws-local-server.exe`、嵌入式 Python 2.7.18 的 `port_worker.py` 和受保护的旧版客户端。`server\network\Start-GuardedGame.ps1`、本机网络保护与登录配置要保留。`port_tiny.py`、`port_web.py` 提供本地网页。仓库内现成的可执行文件也要先核对版本。

| 要验证的东西 | 优先看哪里 |
|---|---|
| 进程是否就绪、是否刚重启 | `$server\state\game-start.log`、`ready.json`、`worker-ready.json`，同时看修改时间和进程，避免读到上次残留 |
| 开局、编队、异常和结算 | `$server\state\port-worker.log`、`port-worker.err`、`server.out`、`server.err` |
| 客户端脚本、模型和界面 | `$build\profile\python.log`、`python_1.log`、`python_2.log`、`debug.log`，另查 `$build\Logs\monitor*.log`、`crashes`、`Reports` 和 `preferences.xml` |

先记本局时间、模式、舰船 ID、波次、剩余时间和最后操作。对齐两端日志，只摘取必要且脱敏的片段。若在实时排查，先保留当前会话的证据，避免重启后日志轮换。

```powershell
Get-Content -LiteralPath "$server\state\port-worker.err" -Tail 60
Get-Content -LiteralPath "$build\profile\python.log" -Tail 80
Get-FileHash -Algorithm SHA256 -LiteralPath '.\server\arena_duel.py', "$server\arena_duel.py"
```

### 从开发到实装

1. **定基线。** 核对 Git 和现场文件，记录部署前哈希、编码、版本和依赖。从 `git show <基线提交>:server/<文件>` 取旧源码，分别对照现有安装文件与本次 Git 修改。对差异文件只移入本次需要的改动，无法判定的重叠部分保留现场并报告。
2. **独立制作。** 在新的本地 `dist\Combat-v<新编号>` 等目录准备待部署文件、清单和隔离测试。运行模块需兼容 Python 2.7，含中文的源文件保留编码声明。开发工具多用 Python 3。检查解释器和模块的 `__file__`，避免测试无意导入缺少数据的仓库副本。
3. **按改动验证。** 基础检查可用 `python -B tests/test_public_math.py`、`python -B tools/check_public.py`、`git diff --check`。战斗改动再用本机 Python 2 和匹配的运行数据执行相关测试，覆盖正常战斗和行动。涉及存档用隔离库。检查客户端 ZIP、表、图标及本地化对应关系。公共数学测试不能替代实战。
4. **按清单部署。** 用户要求实装时，确认客户端和本套服务已退出。复核每个目标仍为预期旧哈希，先保存原件，标记新增文件，再按清单替换和复验。`scripts.zip` 与 `state\native-rts-controls-installed.json` 同步更新。新旧哈希不符就停在对应文件，查清其他补丁的来源。
5. **失败恢复。** 逐项对照清单核实当前文件仍为这次写入的版本，保留现场后按相反顺序恢复相应备份。新增文件单独处理，避免覆盖后续补丁。只回退本次变更，不动玩家存档。重新核验相关文件和启动日志。
6. **交付。** 按根目录 Git 规则只提交相关源码、测试或文档，使用英文提交信息并推送 `origin/dev`。分别报告提交号、部署情况、自动化结果和仍需玩家验证的场景。不要将 `dist`、游戏内容或私人运行文件加入提交。

### v110 实例与检查边界

- 仅在本机保留的 `dist\Combat-v110\install-manifest.json` 记录 30 个目标。6 个服务端脚本中 `arena_talents.py` 为新增，另有 `scripts.zip`、对应状态 JSON 和 22 份 `global.mo`。29 份原件在各目标旁的 `.before-combat-v110.bak`。`audit`、`run`、`live` 和测试日志供回查。以清单确定实际部署范围，暂存目录可能含额外文件。
- 在本机仍处于这一版本时可运行 `python -B dist/Combat-v110/install.py check`，只检查该批文件和备份。后续补丁重写同一路径会使旧检查失效。这个脚本绑定特定路径与哈希，无参数会生成清单，`install` 也不能当作通用更新命令。
- `tools/native_balance.py` 用嵌入式 Python 2 处理现有客户端脚本包，依次传入源 ZIP、新目标 ZIP、当前状态清单路径，输出还包括目标路径加 `.json` 的新清单。`tools/unique_upgrades.py` 用 Python 3 读取 `$mod`，把升级品资源和文本写到独立输出目录。先核对当前版本的参数和输入，不要将原文件用作输出。
- 仓库检查有一项已知限制，`tools/check_public.py` 的路径规则未覆盖 `client_mods/0.7.12.0/gui/lobby/moduletree/` 内的 `PJSB700.xml`、`PJSB701.xml`、`PJSC718.xml`。在交接前已有这 3 项报告，文件受 Git 跟踪且对应港口修复。保留它们，新增报告单独调查。

下面的 PowerShell 命令已在本机从仓库根目录跑通 16 项天赋和升级品测试，沿用前面的路径变量。它使用 v110 留存的测试副本与实际安装的服务端，适合复查这次部署。开发新功能时另建对应的测试目录，避免跑到旧用例。输出的 `port_arena.py` 应来自安装目录。

```powershell
@'
import os, sys, unittest
sys.path.insert(0, sys.argv.pop(1))
import ship_extensions, arena_air, native_bootstrap, port_arena
sys.path[:0] = ['dist/Combat-v110/live/tests', 'dist/Combat-v110/live/tools']
print(os.path.abspath(port_arena.__file__))
unittest.main(module=None)
'@ | & $py2 -B -E -s - "$server" test_arena_talents test_unique_upgrades
```

## 功能索引

以下脚本默认位于 `server/`。括号里的提交可用于查看具体改动。历史入口另见 [README](../README.md)、[15.08 侧载说明](SIDELOAD-1508.md) 和 [传奇舰长与升级品](LEGENDARY-v110.md)。

| 领域 | 已有实现与定位 |
|---|---|
| 港口和模式 | `port_worker.py`、`port_web.py`、`port_arena.py`、`arena_objectives.py`。联合作战、随机战、不对称一 6 对 9 低两级、二 6 对 12 低三级、超级挑战 4 对 20。随机战 III–V 级压到上下一级。区分正常结束、提前回港和行动目标结算 |
| 行动 | `operation_center.py`、`operation_tiers.py`、`scenario_catalog.py`、`operations.py`、`operation_scenarios.py`、`newport.py`。F8 分 III–VI、VI–VII、VIII–IX、IX–XI 四档，近岸 9 项，其他各 15 项。档位影响抽舰和脚本，允许跨档选择。旧的无前缀标识归 VIII–IX |
| 目标、增援和播报 | `operation_coast.py`、`operation_support.py`、`operation_voice.py`。本地脚本控制触发和路线。纽波特防线、猛禽维修护送、杀人鲸西北撤离各有条件。杀人鲸保留基地驱逐舰烟幕，不给玩家维修船。部分机场用固定航母群代替，运输船可由禁用武装的舰船扮演。播报检查语言选择和本地资源，缺失时看文字提示 |
| 军团、AI 与对话 | `port_clan.py`、`port_division.py`、`division_board.py`、`ocean_tactics.py`、`arena_radio.py`、`arena_dialogue.py`。煤炭招募含稀有 ARP，最多编入 11 名队友。优先原舰，跨级临时换同舰种，保护任务舰。普通随机抽取友军排除 ARP。远海歼灭试验单舰性格。快捷指令响应、军团出战记忆和沉没后闲聊均在本地处理，行动禁用沉没敌舰闲聊 |
| 经济、战役和挑战 | `battle_economy.py`、`reward_board.py`、`port_boxes.py`、`port_tasks.py`、`port_campaigns.py`、`epoch_campaign.py`。F8 内置收益面板保留推荐值，额外发放默认暂停。别同时开启旧外置 BattleRewards。检查信号旗、会员、行动首通、组队和箱子各自结算，避免重复发放。已接旧版四战役和五个时代相关内容 |
| 武器与防护 | `arena_fire.py`、`arena_ballistics.py`、`arena_armor.py`、`arena_effects.py`、`arena_torpedoes.py`、`arena_terrain.py`。移植鱼雷只恢复能核对发射架和弹药的舰。北上双弹种，深水雷按用户约定排除驱逐舰和潜艇，允许命中巡洋舰。AI 开火前增加弹道地形检查 |
| 舰长和升级品 | `arena_talents.py`、`arena_skills.py`、`arena_balance.py`、`arena_fitting.py`、`arena_superships.py`。v110 山本首杀与五杀，哈尔西多目标伤害与双杀，按玩家实际表现跨波统计。原有 20 件、补充 14 件和 XI 级 4 件。普通大和与 ARP 专用强化需分别核对 |
| 舰船数据与研发 | `ship_extensions.py`、`port_ships.py`、`port_tech_tree.py`、`port_catalog.py`、`port_arsenal.py`。先查舰船 ID，再查舰体、模块 ID、前置研发、售价及商店类别。区分原生研发、F9、兵工厂和高级商店 |

### 战斗队聊指挥（v111，v112 调整对白）

在战斗中的**队伍聊天**发送完整短句。输入 `指令帮助` 可查看示例。公开聊天和分队频道不会下达战术指令。服务端沿用原有聊天通道和快捷指令，部署前要一起核对 `port_arena.py`、`arena_radio.py`、`arena_commands.py` 和 `arena_dialogue.py`。v110 安装版本身不含下表的新指令。

| 队聊示例 | 队友如何响应 |
|---|---|
| 集火驱逐、集火巡洋、集火战列、集火航母 | 按舰种筛选已发现且有队友能攻击的目标，优先离玩家近的舰。需要指定某一艘时仍可用原生标记 |
| 集火最近、集火残血 | 分别按距玩家的距离、剩余耐久比例选择目标。队友会报告舰种和距离 |
| 掩护我 | 优先攻击玩家周围 12 公里内的可见威胁 |
| 给我拉烟 | 只有烟幕能覆盖玩家、消耗品可用且无优先任务的队友才会释放，按实际次数和冷却结算 |
| 集火谁、取消集火 | 查询或解除当前集火，包括原生快捷指令分配的目标。解除后队友自行选靶 |
| 报个状态、这局战绩怎么样 | 一名存活队友报告自己的耐久、本局伤害和击沉数。问“上局战绩”仍使用出战军团成员的历史记录 |

快捷指令和文字指挥共用 4 秒间隔。取消集火可以打断排队中的集火，不会打断拉烟。每次最多两艘友舰优先用主炮攻击 18 秒，优先选出战军团成员。失去视野、射程不足或任务接管都会影响执行。换目标失败会保留原指令，不改变航线和鱼雷目标。查询和日常对话有独立的 6–10 秒间隔，行动播报优先。回归用例见 `tests/test_arena_radio.py`。

### ARP 与航母的保留项

以 `arena_balance.py`、`sekiryu.py`、`arena_air.py` 和安装版实际装备为准。下表记录基础值和差异，面板、舰长、升级品和消耗品可改变实战结果。

| 舰组 | 识别和回归重点 |
|---|---|
| VIII 金刚级 | 金刚、比叡、雾岛、榛名，基础 85,000 HP。保留各自专属升级品、金刚日蚀和榛名维修领域。特殊 AP 内部弹道已从比叡移给金刚，金刚 65,000 金币，其他三艘 50,000（`6bb7387`） |
| VIII 妙高级 | 基础 62,000 HP。妙高为 AP 连发和装甲强化，足柄偏雷击，羽黑偏 HE，那智偏炮雷。开炮暴露 12 秒。检查升级品槽位、鱼雷射界和装填时区分四个舰船 ID |
| IX 高雄级 | `PJSC708` 高雄和 `PJSC718` 摩耶，基础 72,000 HP。高雄偏炮雷与隐蔽，开炮暴露 8 秒，仅适用于高雄。摩耶偏主副炮和防空。前述三组均延长过纳米修复，勿再给下列三艘叠加 |
| 大和与武藏 | `PJSB700`、`PJSB701`，基础 146,220 HP。保留完全纳米修复、高速 AP 和专属引信。武藏有 AP 与 HE 两类副炮。合并侧载包遇同 ID 的大和时保留本项目版本 |
| XI 赤龙 | `PJSA711`，黄色发光涂装、独立舰载机、千早群像和伊欧娜技能、纳米工场和克莱因力场。区分甲板停机位、机库容量和可出动编队数。近距离手动投雷、改向和带弹取消 F 返航均有专项修复 |

## 历史故障与排查顺序

| 现象 | 先查什么、哪些方案踩过坑 |
|---|---|
| 港口进不去或卡在登录后 | 先分清服务未就绪、港口初始化、装备预览和战斗加载。曾因移植价格查错键、升级品注册槽位不对、移植模块和客户端树不匹配而卡住。查 `dcf37b0`、`7974533`、`a8f3760`。加载慢还需排查大量对象构建与回收，不能仅靠延长等待 |
| 从高雄切到大和后，炮塔、船体、引擎和雷达仍显示高雄 | 独立的 `PJSB700`、`PJSB701`、`PJSC718` 模块树已补齐（`d5fe013`）。验证时来回切舰并分别打开四栏。树、武器说明和战斗参数分属不同层，尤其 HE/AP 分装填、弹速、技能和升级品文本要逐项核实 |
| 赤龙港口转圈、进战斗才显示，或飞机异常 | 查本机涂装使用的模型路径、网格段和特效挂点（`eb6eb90`、`bf9e79b`）。使用纳米工场时应在载具激活后向 Avatar 发送机库更新（`030fb6a`） |
| 模型仍在移动，倒计时、血条和操作一起冻结 | 服务端可能还在跑。先看同一时刻客户端首个异常，再对照火炮挂点、炮管编号、副炮索引、防空目标数组和舰载机节点。曾见里加需 4 个防空目标位只收到 3 个。单次越界也可能未导致冻结，不能推断为所有舰船共用的副炮数量上限（`78cc2ea`、`264d877`） |
| 远海歼灭第三波以后无名无血条，能打中，按 X 无法锁定 | 复用旧身份、仅在刷新时新建身份曾失败，甚至丢失玩家视角。保留 `bfa397a` 的做法，开局预登记所有增援拥有者，分波启用各自舰体，独立记录战绩。当前 `annihilation` 共 9 波 × 8 艘敌舰，含己方共登记 81 个身份。开局日志的 `players 33` 仅含初始编组。登记数和同屏数分开看，不能把历史 24 或 96 当作引擎硬上限。顶部隐藏和 Tab 计分板也要分别验 |
| 普通战斗偶见船体可见、开炮后才恢复锁定 | 先查 `arena_vision.py` 的发现、开炮暴露、隐蔽切换和实体更新时序。和固定从某一波开始整批失锁分开复现。远海用 `tests/test_arena_asymmetric.py` 的 `test_open_sea_registers_unique_reinforcements` 回归 |
| 编队转向时走走停停、瞄准抖动 | 已将离线战斗模拟频率从约 63 Hz 降到 21 Hz，客户端按原生 7 Hz 时钟同步，舰队位置重采样（`bc244c5`、`595cda8`）。玩家复测有改善，最初卡顿的唯一原因未定。重点复测友舰相距 3–5 km 同时转向、波次刷新和密集开火 |
| AP 显示击穿却只打约一成，或核心区很少 | 分开看入射角、跳弹、穿透的装甲层、实际进入的分区、引信起爆点、过穿和分区耗尽。`8fb5f08` 已要求保底伤害必须穿入有效舰体。邓肯等个案仅凭勋带不足以认定误判。穿透炮塔也不等于命中核心区 |
| 岛上空气墙、AI 对山开火 | `3ffd381` 增加预判和行动地形加载。若仍复现，记录地图、坐标、炮种、仰角与碰撞点，分别查船体水线碰撞、炮弹高程和 AI 选靶。不要全图缩小碰撞体。舰体弹孔已获玩家确认，避免重复放大 |
| 原生剧情按钮点亮却无响应、网页选完进不了战斗 | 优先 F8 选择并确认，必要时关网页后从随机战入口开始。检查本地服务、保存的模式、船只条件和排队回包。旧版原生覆盖按钮曾遮掉整个页面。战斗修改器的弹窗也曾触发崩溃，优先用既有快捷键和聊天反馈，注意中文编码 |

## 科技树与后续工作

### 当前覆盖范围

以下统计针对本机快照。先分清服务端能识别舰船、港口能显示、能沿前置研发、能购买和能正常进战斗这几层。

- [侧载记录](SIDELOAD-1508.md) 的 1,043 个 ID 含 410 条原始、629 条扩展和 4 条运行时记录，含变体和活动舰。34 艘新增航母沿用旧版 RTS，16 艘另有 F9 研发入口。侧载文档记录合并当时的获取方式，之后部分船又接入了原生研发。
- 安装版两份原生科技树 XML 一致，368 个节点，按研发关系从 9 个 I 级起点可达 333 个。剩余有特殊和独立获取节点。新增的 150 个原生节点含 2 个起点和 148 条接入关系，仍需区分单舰体展示和完整多模块升级。23 艘常规 XI 级中 21 艘接入原生，鹰和达拉纳走 F9。
- 用本机 15.11 常规研发清单，排除抢先体验、潜艇和航母后比较 377 艘水面舰。美、日、英、苏、德、法、意、泛亚、英联邦合计 309 艘已对应。其余 68 艘可在本地解析舰船数据，但缺少完整的独立国别研发路线。该统计不代表每艘都已进战斗实测。

| 待处理 | 数量 | 当前兼容映射 |
|---|---:|---|
| 泛美 | 21 | 10 艘巡洋舰沿用泛美，8 艘驱逐舰和 3 艘战列舰归美国 |
| 欧洲 | 24 | 16 艘驱逐舰借波兰，7 艘战列舰和 1 艘巡洋舰借德国 |
| 荷兰 | 13 | 借德国 |
| 西班牙 | 10 | 借意大利 |

上表为 v110 历史数据。泛美巡洋舰见 v112 和 v113，欧洲、荷兰及西班牙见 v114 至 v120。泛美驱逐舰和战列舰 11 艘在 v121 接入。不同版本的短代码会冲突，需特别核实卡斯蒂利亚与威尼斯。

### 四条科技树的内存验证

以 v110 和 15.11.0.13699633 的本机数据为准。上述 68 个数字 ID 均匹配舰名主体、等级和舰种。67 艘在本机归类为 `special`，达拉纳已有 F9 路径。本机均为单舰体，参考表中有 50 艘含多套舰体。卡斯蒂利亚的本机短码 `PISC110` 在新版指向威尼斯，两者数字 ID 分别为 `4179539376`、`4179539696`。

1. 只给 `tools/native_research.py` 的 `routes` 增加四个国别名，现有 150 个节点之外仅能增加泛美 I–X 级 10 艘巡洋舰。服务端原生研发还要求前置舰与后继舰同国籍。
2. 在内存副本中按参考表统一这 68 艘的国籍，为四个国别构造空白布局。`routes` 和 `add_branches` 可生成 4 个起点和 64 条连线。用安装版 Python 2 服务端及临时内存账户逐舰研发、购买、构建战斗配置，68 艘均成功，经验和银币扣款总额与生成方案一致。
3. 试验没有改动安装数据，也未验证原生国别页、舰长兼容、旧存档、实战和多舰体升级。若走 F9，可保留原国籍映射，单独处理研发资格和前置关系。当前 F9 会拒绝直接研发 `special` 舰，扩大显示范围后仍需处理购买和重复获取。

### v112 泛美巡洋舰试验

历史清单为 `dist/Combat-v112/install-manifest.json`，当时有 23 个目标和 13 份备份。v113 已更新其中部分文件，现用 v113 清单核验。旧备份后缀为 `.before-combat-v112.bak`。新增的 10 份模块树没有原件，回退前先验证哈希。隔离测试目录中的 `ships.json` 和 `arp-roster.json` 不在部署清单内。

这次只接入 `PVSC101` 至 `PVSC110`。这 10 艘本来就是泛美国籍，沿用原有数字 ID、舰长和单舰体配置。两份区域科技树各增加一个泛美页和九条连线，另加十份模块树。服务端与客户端的 `native-research.json` 同步由 150 条变为 160 条，沿用 v110 的 `scripts.zip`。以上 v110 统计保留作历史基线。

- **查看入口**　先看港口原生科技树有没有泛美页。即使原生页签没有出现，也可以进入「高级商店 → 泛美科技树」或「F9 → 泛美」。商店分支页面使用 `/tech-tree?line=pan-america`，三个入口共用研发进度。旧版中文首舰显示名为赫丘利，参考表译作大力神。
- **购舰**　I 级可免费研发和入港，需空位。后续研发先用前置舰经验，不足部分使用全局经验。银币购舰与原商店金币礼包共用持有状态，金币礼包保留原永久涂装。转为常规研发后出售按银币定价结算。无需修改已有存档。
- **生成与检查**　用 Python 3 执行 `python -B tools/pan_america_tree.py <原安装版server目录> <全新输出目录>`，输入应为尚未接入该分支的安装版。工具仅生成两份清单和十二份 XML，保留原有路线，发现重叠即停。部署时还需合入服务端变更，保留本机路径兼容逻辑。不要用旧版全量生成器覆盖新增分支。
- **实战待验**　查看原生国别页签、模块连线、已有舰长、切舰及进战斗表现。若原生布局导致界面异常，先核对两个区域 XML 与备份，只退回这两个布局可保留网页入口和共享研发数据。不要清理存档。

### v113 舰图、配件与军团

- **安装核验**　v113 当时校验 286 个目标、147 份 `.before-combat-v113.bak` 备份。139 张新增灰色图没有原件。未更换 `scripts.zip`，保留了本机三处路径解码兼容逻辑。v114 已更新部分清单，现用 v114 核验。若要回退，先检查当前存档是否已装新配件，不能只换回单侧清单。不要删除或重置玩家存档。
- **生成**　`python -B tools/native_surface_modules.py <v112安装版server目录> <15.11官服根目录> <全新输出目录>`。工具按舰船数字 ID 和本地别名匹配，输出 139 张 `gui/ship_previews_ds`、108 份模块 XML、22 份语言文件和 5 份 JSON。服务端与客户端的 `native-research.json` 应一致。更新 `offline_ships.json` 时要同步两份服务端目录数据中的摘要，否则会影响扩展舰或鱼雷。生成资源只留本机。
- **研发**　160 艘接入舰中，108 艘增加了 104 个升级舰体和 107 个火控，105 条后继连线改用升级配件作为前置。沿用旧模型、装甲、武器挂点和防空，B 舰体使用官服血量和转舵时间，火控应用射程系数。保留 RTS，未移植现代飞行中队、混合战舰舰载机升级和其他分线的新鱼雷或主炮选项。金币购入的泛美舰保留原涂装，新配件独立研发。F9、商店泛美线和原生港口共用进度。
- **核验重点**　先看未研发的泛美、日系、美系舰图。以泛美 V 级阿根廷为例，舰体 A → B 需 5100 经验和 45 万银币，耐久 22200 → 23900。火控需 3400 经验和 30 万银币，射程增加 10%。研发 B 舰体后可研发 VI 级。日系 `PJSB208/209` 等原装编号在港口收发和战斗配置时转换，存档沿用服务端编号。参见 `tests/test_native_surface_modules.py` 与 `tests/test_arena_fitting.py`。
- **军团**　`a872117` 将招募中心、出战编队、成员管理与基地放到同一页，通过单选控件和 CSS 切换。提交表单携带所在页签和独立令牌，保留原 GET 链接。本地浏览器已测连续切换，仍需在游戏内浏览器确认。未启动游戏实测本版原生 UI。

### v114 欧洲、荷兰和西班牙

用户实测 v113 原生科技树正常。v114 在 0.7.12 现有页签中增设分支，保留舰船 ID、存档、国旗和舰长国籍。没有新增独立国籍枚举。F9 和高级商店按现代国别显示，共用原生研发和购舰记录。46 个原金币礼包仍然可用，升级配件另行研发。

| 新分支 | 原生入口 | 舰长与前置 |
|---|---|---|
| 欧洲 24 艘 | 波兰页，从狮鹫起步 | 狮鹫与战列舰用德国舰长，驱逐舰用波兰舰长。克拉斯·霍恩从主炮引出同级战列舰，B 舰体和火控各接一条驱逐舰线。哈兰可研发 XI 级达拉纳 |
| 荷兰 13 艘 | 德国页右侧，从范·金斯伯根起步 | 德国舰长。VII 级团结从 B 舰体和火控分别引出两条巡洋舰线 |
| 西班牙 10 艘 | 意大利页右侧，从朱庇特起步 | 意大利舰长。X 级卡斯蒂利亚的本地编号是 PISC110，按数字 ID 区分威尼斯 |

- **安装**　v114 当时校验 131 个目标和 39 份 `.before-combat-v114.bak` 备份。新增 46 张未研发舰图、46 份模块 XML。达拉纳沿用原图并更新模块 XML。回退前先核实已研发、已安装配件与备份的兼容性，不覆盖玩家存档。
- **生成**　`python -B tools/regional_research.py <v113安装版server目录> <15.11官服根目录> <全新输出目录>`。输出两份地区布局、47 份模块树、46 张图、22 份语言文件及 6 份 JSON。对比安装版再合入服务端源码，保留三处本机路径解码。原生 XML 各 425 个节点，清单由 160 增至 207 条，新增 3 个起点、44 条连线。原版脚本与已安装客户端资源只留本机。
- **配件**　新增 35 个 B 舰体、37 个火控、5 个鱼雷升级和 1 个主炮升级，另补 5 艘欧洲战列舰的原装鱼雷。罗慕路斯的两套主炮使用实际三个挂点，劳东两处双联水下管借用相邻的隐藏模型，保留实际管数。仍沿用旧版作战机制和原有舰体模型，没有新增荷兰空袭或西班牙特殊射击玩法。
- **验证**　检查 `tests/test_native_surface_modules.py`、`test_port_web.py` 和 `test_xi_port.py`。游戏内优先核对波兰页中狮鹫到 II 级与 IV 级转战列舰两处跨国籍连接，再看荷兰分叉、意大利页双线和达拉纳。原生页签布局、跨国籍跳转和实战表现待玩家复核，遇到显示问题可先走高级商店独立入口。

### v115 西班牙独立国籍试验与 v116 切页修复

- **范围**　两份原生科技树各 12 个国家、425 艘舰。西班牙从意大利页移出，保留 I 至 X 级巡洋舰的原 ID、图标、9 条升舰连线和 15 项可研发配件。服务端两份配套清单中的 10 艘船增加 `nation=Spain`。高级商店可按西班牙筛选，F9 继续可用。客户端底层国籍枚举和舰长池未改，舰长和升级品仍按意大利适配，港口部分位置可能显示意大利。
- **现场**　v115 的 176 项回归未覆盖实际客户端渲染。玩家看到西班牙在日本上方，但所有国家无法切换，舰船区空白。此次客户端日志没有明确的按钮异常，`lines_45` 和 `grid_86` 贴图警告在此前正常版本中已存在。
- **生成**　`python -B tools/spanish_nation.py <v114安装版server目录> <15.11官服根目录> <全新输出目录>`。v116 只生成科技树、研发清单、国旗和翻译，另需合入服务端源码，保留本机路径解码。原生控制器负责枚举国家和显示舰船。已移除 v115 共用界面的备用按钮、事件和列表覆盖。未更改 `scripts.zip`。
- **安装核验**　从 v115 升级时已用本机 `python -B dist/Combat-v115/install.py native-dock` 单独恢复 `gui/unbound/dock.xml`。使用 `python -B dist/Combat-v115/install.py check` 校验原界面、v115 归档、其余 36 个目标及 32 份备份。两份树和其他 28 份数据文件均与 v115 一致。运行 `python -B tests/test_spanish_nation.py` 复核生成范围。
- **回退**　退出游戏和本地服务后运行本机 `dist/Combat-v115/Restore-v114.cmd` 或 `python -B dist/Combat-v115/install.py rollback`，再用 `python -B dist/Combat-v114/install.py check` 核验。只恢复本次部署的文件，保留存档。脚本和客户端资源均留本机。

### v117 灰色卡片检视

- **现场**　v116 已恢复切页和列表。玩家回忆先点了西班牙 I 级朱庇特，客户端首次异常出现在 `inputMapping.onAction`，提示 `'NoneType' object has no attribute 'listGuns'`，后续声音和选国回调也反复报错。排查时优先看本次登录后的第一条异常。
- **改动**　13 艘研发舰的鱼雷条目没有发射器，所有舰体也都没有鱼雷组件。只从这些船的客户端 `ShipUpgradeInfo` 和模块树 XML 移除空行，保留原物品编号和存档，沿用已有的客户端配件映射。未改真实发射器、舰体、主炮、升舰连线及国籍。没有科技树页面的其他舰船未处理。
- **生成和验证**　`python -B tools/repair_preview_modules.py <v116安装版server目录> <全新输出目录>`。配套发布 `offline_ships.json`、`ship-extensions.json`、`imported_torpedoes.json` 和 13 份模块树。在 v117 上用 `python -B dist/Combat-v117/install.py check` 核验 16 个目标及备份。安装版通过 177 项回归，包括 13 艘船的配件与战斗配置。玩家已确认朱庇特可以检视。
- **回退**　先退出客户端和本地服务，运行本机 `dist/Combat-v117/Restore-v116.cmd` 恢复 v116。若需继续回到 v114，再执行上节回退。

### v118 西班牙配件查价

- **现场**　玩家确认 v117 朱庇特正常，从其配件页点击后继舰时界面卡住。首条异常为 `inputMapping.onAction` 触发 `unsupported operand type(s) for +: 'int' and 'NoneType'`。后继舰与科技树卡片都调用 `selectShipUpgrade`。日志未指出缺失的字段。
- **范围**　参照 `dcf37b0`，用按数字编号存价的测试表和项目原有 `RESEARCH_PRICES` 查询，v117 的 II 级原装配件按名称取价返回空值。v118 在西班牙 II 至 X 级 58 个原装与可研发配件上补 `offlineResearchID`，保持现有物品编号、经验、银币、升舰关系和 I 级配置不变。安装版通过 178 项回归，包含 `tests/test_xi_port.py` 的配件查价测试。
- **生成**　`python -B tools/spanish_module_prices.py <v117安装版server目录> <全新输出目录>`。只配套更新 `offline_ships.json`、`ship-extensions.json`、`imported_torpedoes.json`。本机 `dist/Combat-v118/Install-v118.cmd` 安装，`python -B dist/Combat-v118/install.py check` 校验。回退先退出游戏和本地服务，运行 `dist/Combat-v118/Restore-v117.cmd`，再核对 v117 清单。
- **复测**　玩家已确认从朱庇特进入 II 级门德斯·努涅斯正常，新会话连续加载舰船时未再看到上述异常。后续可核对科技树直接检视、火控升级需要的 200 经验和 2 万银币及 III 级连接。若再次卡住，先看新会话首条异常，后续连锁报错不能单独定位根因。

### v119 移植配件列标题

- 玩家截图中加泰罗尼亚号五列标题均为 `IDS_NULL`。原版纽约号和大和号的配件名以国别加 `UA/UH/UE/US/UT` 等类别开头。对照模板为 184 份移植研发页的 846 个原装组件分配未占用的分类索引，保留物品数字编号和价格。同步更新前置关系、升舰来源和 22 份语言文件。四艘意大利巡洋舰补回原有发射器的显示列。没有改共用界面绑定。
- 从 v118 生成时运行 `python -B tools/module_headers.py <server目录> <全新输出目录>`。本机 `dist/Combat-v119/install.py check` 核验 211 个目标和备份，安装版 179 项回归通过。实测先核对加泰罗尼亚号五列、原装与升级火控和进入下一艘舰的操作。若需回退至 v118，退出游戏和本地服务后运行 `dist/Combat-v119/Restore-v118.cmd`。

### v120 欧洲与荷兰独立页

- 本机 15.11 官服的 `res/gui/lobby/shipstree_ASIA.xml` 和 `shipstree_NA.xml` 提供国别、坐标、列标题及分支连线。欧洲页收纳原波兰页 24 艘研发舰及闪电号，荷兰 13 艘巡洋舰从德国页独立。保留 425 个节点，13 国。欧洲 7 艘抢先体验巡洋舰没有对应的本地舰船数据，未加空卡片。沿用旧版港口、舰长及升级品规则，国家筛选与研发页使用新国别。未改 `dock.xml`。
- 使用 `python -B tools/regional_pages.py <v119安装版server目录> <15.11官服根目录> <全新输出目录>`，配套合入服务端源码并保留本机路径解码。用 `python -B dist/Combat-v120/install.py check` 核验 39 个目标和 31 份备份。退出游戏和服务后用 `dist/Combat-v120/Restore-v119.cmd` 回退。实际验证欧洲入口、狮鹫至 II 级、IV 级分线和荷兰 VII 级分线。

### v121 泛美驱逐舰和战列舰

- 泛美 III 级巡洋舰从升级火控分出 III 至 X 级驱逐舰，VII 级巡洋舰从主炮分出 VIII 至 X 级战列舰。共 21 艘、20 条升舰连线，坐标取自 15.11 的 ASIA 和 NA 布局。11 艘新接入舰沿用旧版美国舰长、已有舰体和战斗机制。补灰色舰图、8 个升级舰体和 8 个升级火控。高级商店和 F9 共用研发记录，原金币礼包保留。
- 从 v120 运行 `python -B tools/pan_america_branches.py <server目录> <15.11官服根目录> <全新输出目录>`，配套合入 `port_ships.py` 和 `port_tech_tree.py`，保留安装版路径解码。两份原生树各有 436 个节点。研发清单 218 条、305 个可升级配件。原生界面需要核实两处跨舰种连接与新舰检视。
- 在本机运行 `python -B dist/Combat-v121/install.py check` 核验 55 个目标和 33 份备份。v119、v120 部分目标已被后续补丁修改，回退时先退出游戏和本地服务，依次用 `dist/Combat-v121/Restore-v120.cmd`、`dist/Combat-v120/Restore-v119.cmd`、`dist/Combat-v119/Restore-v118.cmd` 恢复到目标版本。不要跳过中间版本。

### v122 高级商店和兵工厂

- 对照 [官服兵工厂舰船页](https://armory.worldofwarships.eu/en/category/ships/) 和 [研发局舰船表](https://wiki.worldofwarships.com/Ship%3AResearch_Bureau)，只迁移本机已经在售的对应版本。官服有多种价格时优先用资源兑换。保留本地让·巴尔、阿拉斯加和 ARP 礼包。活动、联动、黑色版与普通舰按完整内部名称区分。未转换旧版研发舰或试验舰。
- 69 艘转入兵工厂，另有 6 艘撤下重复金币入口。兵工厂共 86 艘，煤炭 45、钢铁 20、全局经验 21。高级商店 478 艘中 402 艘金币调价，67 艘研发舰保留旧直购价格。对照表在本机 `dist/Combat-v122/ship-prices.csv`。兑换编号写入存档，不能重排或复用。旧兑换记录、已拥有舰船、船位和专属舰长逻辑不变。
- `server/ship_market.py` 定义资源价格和固定编号。IX 级以高雄 125,000 煤炭、摩耶 12,500 钢铁为准，X 级为 180,000 煤炭或 18,000 钢铁。赤龙单独按摩耶三倍收 37,500 钢铁。离线版用全局经验替代研发点，IX 级 500,000、X 级 750,000。弗林特和布莱克改用煤炭。礼包以外的涂装、补给等维持旧价。
- `server/arena_balance.py` 的 `premium_gold` 决定普通金币舰售价。VIII 级战列舰和航母 50,000、巡洋舰 35,000、驱逐舰 30,000。金刚保留 65,000，妙高级原先已调到 35,000。出售折银继续按原始数据计算。客户端价格规则与服务端共用，改价时需同步重建。
- 从 v121 使用 Python 3 运行 `tools/market_layout.py <server目录> <输出目录>`，撤下闪电、鞍山、十月革命三个原生购买入口，每份树剩 433 艘。用 Python 2 运行 `tools/native_balance.py <安装版scripts.zip> <新输出zip> <安装版state/native-rts-controls-installed.json>`，连同输出的同名 JSON 一起部署。v122 对比旧包仅改变 GameParams 模块。同步服务端脚本和 port.js，保留安装版的路径解码。
- `python -B dist/Combat-v122/install.py check` 核验 12 个目标及 11 份备份。安装版 234 项回归通过，另已逐舰验证资源兑换和战斗配置。原生标价、树页和实机操作待验证。v121 校验会因文件重叠而失败。回退要先退出游戏和本地服务，运行 `dist/Combat-v122/Restore-v121.cmd`，不回退存档或已发生的交易。

### v123 主炮 AP 与 HE

- 基线为 `1ce3ecf`。按用户要求排除 ARP，读取本机官服 15.11.0.13699633 的 GameParams，以官服主炮实际挂载为准。旧版移植舰的战斗主炮曾沿用模板弹药，例如斯摩棱斯克使用了 305 毫米炮弹。按舰船、船体、主炮模块绑定参数，保留离线客户端能识别的弹药编号和弹位顺序。玩家、AI、行动使用同一套战斗配置。未改官服、存档、客户端脚本、港口显示、副炮、鱼雷、航弹或舰长技能。
- 在仓库用 Python 3 执行 `python -B tools/build_main_battery.py <离线server目录> <官服目录> 13699633 <独立输出目录>`，检查 `matching.json` 后将 `main-battery.json` 随对应脚本部署至离线服 data 目录。仅脚本入库，两个客户端及生成数据留在本机。无此数据文件时继续使用旧配置，主炮编号与生成时不符则报错。更换舰船包或官服版本后重新生成并复核。
- 839 艘可匹配，1,031 套配置中 952 套全部对应，79 套保留一个旧弹位或 SAP 占位。共 953 个 AP、949 个 HE 弹位。584 艘至少有一项参数或弹种配置发生变化。保留旧版征服者 457 毫米和 Z-23 150 毫米共三套配置，以及四套仅有 SAP 的配置。未引入 SAP 机制。现代 HE 采用 [0.9.2 起的等厚可穿规则](https://wiki.worldofwarships.com/Ship%3AUpdate_0.9.2)，原有 HE 规则继续用于 ARP、副炮等未覆盖的弹药。基础点火率按弹种区分，仍使用本地积累式点火。
- 本地 `dist/Combat-v123/ship-ammo.csv` 记录逐舰参数，`ap-10km.csv` 比较 612 艘同名同编号、官服 AP 唯一且能打到 10 km 的舰船。使用相同本地公式，补丁前 255 艘相对官服参数参考值偏差超过 10%，补丁后全部一致。穿深为等高、无技能、法向穿深模拟，不能代表实服实测。AP 穿后速度、引信行程、多层装甲和入水判定未改。旧版原生面板仍可能显示旧值。
- 已在副本和安装版跑通 318 项回归，另跑装甲组 21 项通过 19 项，NativeArmorFeedback 的炸弹反馈和勋带两项与补丁前相同。逐套装配已核验，未启动客户端实战。用 `python -B dist/Combat-v123/install.py check` 核验 6 个目标和 4 份备份。需回退时退出游戏和本地服务，运行 `dist/Combat-v123/Restore-v122.cmd`。

### 下次验证建议

1. v110 本机归档 `dist/Combat-v110/deployed.log` 记录当时 252 项测试通过。这是历史测试结果。实战建议用山本跨波拿首杀和五杀，用哈尔西对六舰各打够 20% 并在 10 秒内双杀。核对队聊、有限消耗品、冷却、恢复、隐蔽和本局重复触发条件。详见 [v110 数值表](LEGENDARY-v110.md)。
2. 用普通大和检查第六槽精度升级品和第三槽叠加，再切 ARP 大和验证专用项。参考 `tests/test_arena_talents.py`、`tests/test_unique_upgrades.py`、`tests/test_arena_balance.py`。另 11 位新舰长目前只完成候选评估，未加入招募名单。
3. 多波次与移植舰优先检查锁定、挂点和战绩统计。夜间照明、精细地图实体、新版独有机制和替代式任务目标仍有差距。齐格飞 E 已退出常规使用（`9ac1ce5`），保留的实验代码不代表完整可用。
4. 后续若更换安装路径、部署方式或研发映射，更新这份快照的基线和相关段落即可。新会话无需读完历史聊天，也不要据旧测试任务再次给玩家发船、发资源或清理账号。
