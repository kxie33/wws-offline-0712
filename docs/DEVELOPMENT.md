# 开发与验证

## 离线行动的本地资源

行动入口在港口的 F8 菜单中。`server/scenario_catalog.py` 记录新增行动的地图、编队和波次时间，`server/operation_scenarios.py` 负责护航、拦截、占领与胜负判断。战斗逻辑由离线端实现，不依赖官方服务器。当前未设置舰船等级门槛。

在已有离线版的开发环境中，使用 Python 3 从本机资源生成地图碰撞缓存和可选的简报图索引。下例使用环境变量指向两个客户端的根目录。

```powershell
python -B tools/operation_resources.py "$env:OFFLINE_CLIENT" dist/operations --official "$env:WOWS_CLIENT" --build 13699633
```

将输出的 `s07_Advance.json`、`s09_LePVE.json`、`s10_USS_CL.json` 与 `operation_art.json` 放在离线端的 `operations.py` 旁。省略 `--official` 和 `--build` 可只生成旧版地图缓存。新版简报图按本机索引读取，包版本或校验不匹配时使用旧版地图图像。索引含本机路径，生成文件不入库。

使用离线端的 Python 2.7 和本地数据运行 `tests/test_operation_scenarios.py`、`tests/test_port_web.py`、`tests/test_arena_asymmetric.py` 与 `tests/test_arena_matchmaking.py` 的 unittest 套件。测试使用独立存档，覆盖任务触发、失败条件、网页排队和普通匹配隔离。

### 等级、名称和行动语音

`server/operation_tiers.py` 定义四档 AI 阵容。III–VI 使用 `operation_coast.py` 中的 9 条短航线，VI–VII、VIII–IX、IX–XI 共用 15 项行动。玩家可跨级参加。运输船和维修船保留剧情配置，军团编队临时换船不影响存档。

以下命令使用 Python 3，在 `dist/localized` 生成本机补丁。将 `OFFLINE_CLIENT` 指向已装好舰船扩展的 `server/client`，`WOWS_CLIENT` 指向本机新版客户端，`VGMSTREAM_CLI` 指向本机解码器。语音和名称表可分开生成。

```powershell
$server = Split-Path -Parent $env:OFFLINE_CLIENT
python -B tools/dock_names.py "$server" "$env:WOWS_CLIENT" dist/localized --build 13699633 --languages all
python -B tools/operation_voices.py "$env:OFFLINE_CLIENT" "$env:VGMSTREAM_CLI" dist/localized/operation_voices --modern "$env:WOWS_CLIENT" --build 13699633
```

先退出离线端并备份现有文件，再按相对路径将生成的 `client` 和 `operation_voices` 合入离线端的 `server`。更换舰船扩展后，重新生成名称表。只处理简体中文可用 `--languages zh_cn`。语音命令可用 `--narration` 指向 `newport_voice.ps1` 生成的中文旁白目录，补齐纽波特开场和维修船沉没提示。生成的名称表、录音和解码器均不入库。

港口按 F8，在「行动播报」选择语言并保存。选择保存在 `saves/operation-voice.txt`。自动模式优先读取语音语言，国家或舰长语音没有固定语种时使用界面语言。无对应录音时保留文字。港口网页在离线服务启动时读取名称表，切换界面语言后需重启离线端。

## 可独立运行的部分

从仓库根目录执行。Rust 使用支持 Edition 2024 的稳定版与 Windows MSVC 工具链。以下命令中的 `python` 指 Python 3.10 或更新版本。

```powershell
python -B tools/check_public.py
python -B tests/test_public_math.py
cargo test --locked --manifest-path server/Cargo.toml
cargo build --locked --manifest-path server/Cargo.toml
powershell.exe -NoProfile -File tools/build_network.ps1
```

本地已缓存全部依赖时，Cargo 命令可加 `--offline`。测试默认使用 [合成账号定义](../server/fixtures/account.json)，只描述测试所需的最小结构，不替代游戏数据。编译网络辅助程序不需要启动游戏或更改系统网络设置。

有隔离的 Python 2.7.18 环境时，还可以执行以下命令。运行器包含 Python 3 可运行的数学用例，两者的用例数有重叠。

```powershell
python2 -B -E -s tools/test_public.py
```

## 本地集成环境

纽波特防御行动需要本地地形文件 `server/newport.json`。在新克隆的仓库中，从同一补丁版本的离线安装目录复制 `server/newport.json` 到对应位置。该文件属于游戏衍生数据，保持本地使用。请勿上传存档或整个安装目录。

完整回归依赖同一版的原始客户端、离线端生成物和已合并的超战数据。目前没有从原版客户端一步生成全部输入的脚本。只有源码和原版客户端时，请先运行上面的独立测试。不要从他人处索取存档、密钥或整份运行目录。

| 本机相对位置 | 作用 |
| --- | --- |
| `server/client/` | 独立的 1219756 测试客户端，含原始资源、配套本地覆盖层、GUI 索引、中文文本和语音 |
| `server/schema-source/scripts/` | 生成本地实体定义所需的 XML。准备完成并创建 `server/data/` 后，用 Python 3 执行 `server/native_schema.py` |
| `server/data/` | 本地导出的实体定义、舰船、装备、战斗、地图、技能、装甲等目录。超战测试需要合并版战斗表、科技树、舰船扩展和装甲 |
| `server/state/native-rts-controls-installed.json` | 与独立客户端中本地覆盖层匹配的模块及校验信息 |
| `server/state/superships/package/xi-command.json` | 超战界面与特效模块在导入时读取的生成文件 |
| `tools/python2-2.7.18/tools/python.exe` | 启动脚本预期的 Python 2.7.18 运行环境 |
| `inputs/research/rts-0712-params.full.json` | 部分导出工具使用的本地参数输入，未随源码分发 |

只在与日常游戏隔离的副本内测试。不要把客户端目录指向原版安装或日常存档。新增数据文件请保持在已忽略的目录内。请保留生成器的校验，客户端和服务端使用同一批生成物。

```powershell
cargo test --locked --manifest-path server/Cargo.toml --features installed-schema
python2 -B -E -s -m unittest discover -s tests
```

若提示缺少 `native-schema.json`、`xi-command.json` 或 `offline_ships.json`，说明本地集成环境缺少对应输入。先检查文件来源和版本，避免用空文件跳过校验。自动化通过只说明所跑的用例通过。测试实机另需配好的回环客户端和本机独立配置，启动入口为 `Start-0712.ps1 -ArenaTest`。该参数分开测试存档，但部分偏好和脚本仍由同一安装共享。

## 构建与发布工具

- `tools/arena_*_export.py`、`server/build_*.py` 等负责生成不同目录，按各文件的解释器和输入要求运行。修改导出数据时请同时修改对应生成器。
- `tools/ship_asset_builder.py` 等超战转换工具预期 `inputs/client/` 下独立准备的资源以及 `inputs/research/` 下的参数和配套工具。转换会用到 NumPy、Node.js 和匹配的 meshoptimizer 解码器。
- 客户端核验和安装器构建从环境变量 `WWS0712_STOCK` 读取原版客户端位置。安装器工具另需 Python 3.11+、Pillow、NumPy、旧版安装基准、独立的运行时、已生成的覆盖层和完整的本地构建资源。旧版基准放在 `inputs/`，发布输出为 `dist/`。
- 这些本地输入和输出均不应提交 Git。运行安装器测试前请检查其中的目标路径并使用专用测试目录，不要在个人安装目录内试跑。


## GitHub Actions

当前提供本地检查和配置示例。下面的示例不会自动执行，适合在自己的 Fork 中审阅后使用。需要在 Windows 上提前验证时，运行 `python -B tools/run_checks.py`。已有 Rust 依赖缓存时可加 `--offline`，任一步失败都会返回非零退出码。Python 2 的额外用例仍需单独运行。

```yaml
name: Source tests
on: [push, pull_request]
permissions:
  contents: read
jobs:
  source:
    runs-on: windows-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - name: Check tracked files
        run: python -B tools/check_public.py
      - name: Synthetic gunnery tests
        run: python -B tests/test_public_math.py
      - name: Compile network helpers
        run: ./tools/build_network.ps1
      - name: Rust tests with synthetic data
        run: cargo test --locked --manifest-path server/Cargo.toml
```
