# 架构设计

软件是怎么搭起来的。它为学习者做什么见 [product.md](product.md)，给模型的任务见 [agent.md](agent.md)，词典格式见 [dictionary.md](dictionary.md)，打包、安装和发布见 [packaging.md](packaging.md)。

## 1. 原则

1. 端口与实现：核心层用接口声明需要什么，存储、本地模型、语音三层去实现，agent 层只通过接口使用模型，只有 `app.py` 负责组装。界面只拿到会话（`sessions/factory.py`），拿不到学习记录和模型。
2. 功能逻辑和界面分开：学习、巩固、翻译、聊天、文章的流程写在会话层，只收动作、只出视图数据；CLI 和 App 只负责显示和输入。同一个功能只写一次逻辑。
3. 依赖只朝一个方向，由测试保证（`tests/test_layers.py`、`tests/test_layout.py`）。
4. 每个模块只做一件事、只有一个归属：SQL、文案、终端输出、网页界面各在一处。
5. 通过注册扩展，不改调用方：加一种练习、一种模型后端或一本词书，用到它的功能都不用改。
6. 内容靠生成，记录要保留：`content.db` 是生成物；`user.db` 基本只追加，永不重建。
7. 每次外部调用（模型、麦克风、朗读）都可能失败，由调用方在当前页面降级。

## 2. 分层

```
                       pet/app.py（组装：构建存储、模型、语音和会话，启动 CLI 或 App）
                            │
              ┌─────────────┴─────────────┐
              ▼                           ▼
         pet/cli/  终端界面          pet/desktop/  桌面 App（pywebview 窗口 + 网页界面）
              │                           │
              └─────────────┬─────────────┘
                            ▼          共用：pet/texts.py（所有文案）、pet/wording.py（拼好的句子）
                     pet/sessions/  会话：每个功能的流程，收动作、出视图数据
                            │
                     pet/agent/     给模型的任务：提示词、输出格式、解析（判分、纠错、聊天、翻译）
                            │
                            ▼
                  pet/core（值、端口、规则）
                            ▲ 实现端口
              ┌─────────────┼─────────────┐
     pet/storage/       pet/llm/        pet/voice/
     SQLite、FSRS     本地模型运行     麦克风、朗读、录音转文字
```

| 层 | 可以导入 | 不能导入 |
|---|---|---|
| `pet/core/` | 标准库 | `pet` 里的其他任何模块 |
| `pet/storage/`、`pet/llm/`、`pet/voice/` | `core`、第三方包 | 其他各层、彼此 |
| `pet/agent/` | `core` | 其他各层、第三方包 |
| `pet/sessions/` | `core`、`agent` | 界面、存储、模型、语音 |
| `pet/cli/`、`pet/desktop/` | `sessions`、`core` 的值、`texts`、`wording` | 其他各层、彼此 |
| `pet/wording.py` | `sessions`、`core` 的值、`texts` | 界面、其他各层 |
| `pet/app.py`、`pet/config.py` | 全部 | — |

## 3. 模块

每个模块一句话：它负责什么，以及代码里看不出的原因。方法、参数和字段以代码为准。

### 核心（`pet/core/`）

| 模块 | 职责 |
|---|---|
| `model.py` | 各层之间传递的不可变值；`sqlite3.Row` 和松散的 dict 不会传出存储层 |
| `ports.py` | 各层要实现的接口和错误；模型的错误都是 `ModelError` 的一种。学习者的数据 `Records` 按用途拆成许多小接口，各处只拿自己那份 |
| `rules.py` | 学习规则，和存进数据库或跨层传递的枚举。练习插件可以登记新步骤，所以 `Item.step` 仍是字符串 |
| `clock.py` | 现在是几点、学习日从哪到哪（本地凌晨 4 点切分），只在这里算 |
| `profile.py` | 把关于学习者的观察和决定合并成当前事实、要确认的改动 |
| `memory.py` | 评分规则：每项能力每个学习日只评一次，复习顺序 |
| `agenda.py` | 从学习记录取出规划要的材料，自己不做取舍；每次要用时重新读，因为前一步的作答会改变它 |
| `coach.py` | 规划规则，都是纯函数，见 [agent.md](agent.md) 第 5 节 |
| `context.py` | 上下文预算：聊天何时压缩、文章带哪些术语、学习者卡放几条 |
| `text.py` | 比对口头回答用的文本规范化；粘贴文本的分段、标题和语言判断 |
| `process.py` | 启动外部程序（模型服务、录音、朗读）的共用参数 |

### 存储（`pet/storage/`）

| 模块 | 职责 |
|---|---|
| `sql.py` | 建表语句、迁移和全部查询，都是具名常量；直接写在查询里的值由 `test_specs` 检查是应用确实会存的值 |
| `store.py` | 打开两个数据库，把下面各部分装成 `Records`。一个连接加一把锁，后台线程记录模型调用时不会插进别的事务 |
| `rows.py` | 行和值之间的转换：时间存成 UTC ISO 文本，读出的文本先变成可打印的 |
| `learning.py`、`logs.py`、`articles.py` | 词条、进度和设置；说过的话、统计、模型调用和关于学习者的观察；文章 |
| `backups.py` | 整个 `user.db` 的备份和恢复，见第 4 节 |
| `fsrs.py` | 用 `fsrs` 包安排复习；记忆状态对其他模块不透明 |

### 本地模型和语音（`pet/llm/`、`pet/voice/`）

| 模块 | 职责 |
|---|---|
| `llm/llama.py` | llama-server 进程的启动、等待和停止，HTTP 请求和流式读取 |
| `llm/models.py` | 模型端口的实现，后面是自己启动的 llama-server 或任何 OpenAI 兼容服务；结构化回答不合 schema、回答写满长度上限，各抛一种错误 |
| `llm/hardware.py`、`llm/tuning.py` | 前者检测本机设备、校验和保存缓存，后者测速，协调续测和重试，比较不同工作负载下的设备组合 |
| `llm/download.py` | 内置模型的清单（路径、来源、大小、校验值，只写在这里）和下载 |
| `voice/audio.py`、`voice/dshow.py` | 每次录音单独启动 ffmpeg，停止时读完尾部数据并退出，录音只在内存里。Windows 上找麦克风在 `dshow.py` |
| `voice/speaker.py`、`voice/say.py`、`voice/sapi.py`、`voice/waveout.py` | 朗读，可打断，单词卡评分时立即停止上一词。每个系统一种，见第 8 节 |
| `voice/ear.py` | 一次录音到文字。总是返回结果：文字，或出了什么问题（没有模型、没有麦克风、没听到、环境太吵） |

### Agent（`pet/agent/`）

给模型的每一项任务一个函数，含提示词、输出格式和结果解析，见 [agent.md](agent.md)。什么时候调用、结果怎么用由会话决定。所有任务都经过 `runtime.py`，由它重试和记录。提示词常量按任务命名：`<TASK>_PROMPT`、`<TASK>_INPUT`、`<TASK>_SCHEMA`。

### 会话（`pet/sessions/`）

每个功能的流程只写在这里：出什么题、怎么判、记什么、接下来是什么。会话不读按键、不画界面、不用文案，也不知道是哪个界面在用它。

| 模块 | 职责 |
|---|---|
| `study.py`、`test.py` | 学习和巩固：按顺序给出一轮轮的练习。巩固的轮次到了才计算，因为前一轮会推进内容 |
| `rounds.py` | 一轮里的排队、判分、记录和重出；界面只通过它接触练习 |
| `exercises/` | 每种练习一个模块，注册即可用，只有逻辑 |
| `pacing.py` | 练习的节奏：答完停多久、例句最多等多久，各界面共用 |
| `quiz.py` | 收起时小猫出的题和招呼 |
| `translate.py` | 一轮翻译的选题、判分和统计 |
| `judging.py` | 说出来和翻译共用的判分，以及「听错了」的标记 |
| `chat.py` | 聊天的流程，串起下面四件事，按显示顺序交出事件；`test_specs` 检查界面一种不漏 |
| `conversation.py` | 模型看到的对话，不可变：撤回就是回到这一轮之前的值 |
| `last_line.py` | 对方最后一句的中文：初级当场给，中级起在学习者想的时候后台做好 |
| `checking.py` | 聊天的纠错：在后台检查，按设置当场或在结束时给出，并记下评价 |
| `remembering.py` | 聊天结束时在后台提取学习者说到的自己。每句聊天写进库时就记为还没提取（`unremembered`），做完才划掉，所以没结束就关掉或模型出错的，下次聊天开场后接着做 |
| `about_learner.py` | 它记得的关于学习者的事，聊天、提取和设置页都从这里取；每次从观察和决定重建 |
| `articles.py` | 文章的增删改、逐段翻译和查词；正在读的一篇的状态，各界面共用 |
| `stats.py`、`settings.py`、`backups.py`、`today.py` | 统计、设置和模型选择、备份和恢复、首页和「下一步做什么」 |
| `background.py` | 后台模型任务的唯一入口，一次只跑一件，给前台留出另一个模型槽位；测试里换成当场执行的 |
| `factory.py`、`desk.py` | 拆开学习记录，每个会话只拿它用到的接口；`Sessions` 是界面拿到的唯一东西 |
| `views.py` | 交给各页面的数据 |

- 耗时的结果以生成器交给界面：回复逐句 `yield`，边收边显示、边朗读。模型失败也是一个事件，会话自己把这一轮撤出对话。
- 中文翻译、语法检查、前情提要、提取和术语都交给后台，界面在需要时取结果。
- 界面只把按键翻译成动作（如 `q` → `Objection.MISHEARD`），一轮要调用什么、出错后怎么收拾都由会话决定。

### 界面

两个界面的驱动是同一个样子：等动作、调会话、画出来，按功能一个模块。它们拿不到学习记录和模型。

| 模块 | 职责 |
|---|---|
| `texts.py` | 两个界面共用的所有文案；代码里唯一出现中文的地方 |
| `wording.py` | 两个界面写法相同的句子，由会话的数据和文案拼成，不带样式 |
| `cli/console.py`、`cli/ui.py` | 按平台读原始按键；唯一的终端输入输出 |
| `cli/screens.py`、`cli/view.py` | 终端的排版 |
| `desktop/window.py` | 没有边框、背景透明、总在最前的窗口。以右下角为准伸缩，所以小猫不动。会话在驱动线程里跑，窗口的事件循环占着主线程；发给网页的消息另有一个线程按顺序送，因为网页要经过主线程才能回话 |
| `desktop/shell.py`、`desktop/macos_shell.py` | 窗口之外各系统不同的事（隐藏、Dock、避开任务栏、缩放、拖动）的接口，和 macOS 的实现；Windows 的在 `windows.py` |
| `desktop/page.py` | 驱动线程和网页之间的队列：进来的是动作，出去的是消息。小猫出题这类动作不论哪页在等都当场处理，不打断那一页 |
| `desktop/views.py` | 把数据和文案拼成网页要画的视图；网页里没有一个字的文案 |
| `desktop/web/` | `app.js` 按视图的种类画各页、管快捷键，文字一律用 `textContent`；`cat.js` 是小猫和球（见 [pet.md](pet.md)），不知道页面 |
| `desktop/windows.py` | 只在 Windows 用：系统托盘图标和菜单、检查 WebView2、把浏览器原生标题区裁到可见窗口外、透明背景、跟上系统缩放和文字大小、一步完成移动和伸缩（窗口变大变小时不抢前台程序的焦点，小猫提问不会打断全屏的游戏）、拖动窗口（网页只报告开始，由窗口自己跟着鼠标直到松开） |
| `desktop/macos.py`、`desktop/tray.py` | 只在 macOS 用：Dock、桌面、菜单栏的猫和它的菜单。⌘Q 和注销会直接结束进程、不再回到 Python，所以收尾在系统要结束 App 时做 |
| `desktop/login.py` | 开机时出现。系统里有没有启动项就是唯一的记录，不另存设置。只对安装的 App 可用：从源码由系统启动时没有应用身份，拿不到麦克风权限 |
| `desktop/fetching.py` | 第一次打开时下载模型的页面 |

### 组装和工具

| 模块 | 职责 |
|---|---|
| `pet/config.py` | 唯一读取环境变量和 `config.toml` 的地方 |
| `pet/app.py` | 构建存储、模型、语音和会话，检查模型文件，启动界面 |
| `pet/installed.py` | 装好的 App 在哪、启动卸载脚本；从源码运行时没有 |
| `scripts/content/` | 词典的校验、生成和审校，见 [dictionary.md](dictionary.md) |
| `packaging/` | 打包、安装和卸载，见 [packaging.md](packaging.md) |
| `scripts/icon.py` | 从姿势图画出 App 和菜单栏的图标，结果提交在 `assets/` |

## 4. 数据

```
dictionary/ ──校验──► 生成 ──► data/content.db   只读，随时可重建
                               data/user.db      学习者自己的，永不重建
```

软件打开 `user.db`，把 `content.db` 以只读方式挂上。词条 id（`w:agree`、`s:<小写英文>`、`m:<编号>`）永远不变，所以每次重建后学习记录都能对上。表结构见 `pet/storage/sql.py`。

**只追加的表**：`review`（每次作答）、`observation` 和 `memory_decision`（关于学习者的观察和决定）、`chat_topic`（每次聊天从什么话题开场）。当前状态都能从它们重建，`skill` 只是 `review` 算出来的缓存。

**一次作答一个事务**：作答记录、记忆状态、步骤和报错一起写下，不会出现"步骤变了、作答却没记下"的半截状态。纠错投票、错误类型和投"有用"时加入的句子也是这样。

**作答的含义**：
- 只有 `review.outcome` 是 `answered` 的行，评分、错误数和提示数才有意义；查询按它判断，不从别的列去猜。
- 学习者推翻判错（「这样也对」或「听错了」）时照常算对，`review.objection` 记下是哪一种。
- 标成太简单的词 `step = 'known'`：不进任何练习、记忆统计和聊天目标，不计入当天学了几个，词书进度算作已学。找回就是删掉它的 `progress` 行，`skill` 和 `review` 留着，再学时接着用。

**文章**：原文永远保留，重译只覆盖译文，并清掉来自旧译文的术语。

**模型调用**：`model_call` 每次调用一行，不存原文，只记字符数和耗时。

**旧值**：读出的值还原成枚举；软件已经不认识的（改名或删掉的设置、记忆槽位、错误类型）当作没有。

### 迁移

`user.db` 用 `PRAGMA user_version` 记版本。改动已有的表，是在 `sql.MIGRATIONS` 末尾加一步，同时改 `USER_SCHEMA`，让它描述最后一步之后的样子；已有的步骤不再改动或调换。

- 新库直接按 `USER_SCHEMA` 建表，记为最新版本。
- 旧库先整个复制成 `user.db.v<旧版本>.bak`，再从缺的那一步起逐步执行，失败就停在上一步。复制是因为事务只能撤销失败的步骤，撤销不了写错的步骤；它永不自动删除，也不被覆盖。
- 建表和每一步都和写版本号在同一个事务里，否则会留下"有表没版本"的库，下次被当成旧库再迁移一遍。
- 版本比软件还新的库不打开、不改动。

### 备份

用 SQLite 自带的备份复制整个 `user.db`，先写 `.part`，完整了才改名。恢复时先在内存里的副本上按版本迁移，成功了才复制进正在用的连接，失败时现有记录不变；桌面端先结束没聊完的聊天，免得它的后台任务写进恢复后的记录。属于这台电脑的设置在 `sessions/backups.py` 的 `HERE`，恢复时留住。

## 5. 模型

- `Models` 有三种能力：`transcribe`（语音识别）、`chat`（流式文本）、`ask`（按 JSON schema 返回一个结果）。功能按固定步骤调用它们，不由模型决定下一步做什么。
- 内置对话模型跑在 llama-server 上，两个通道各 8,192 token，分别用于聊天和检查，判分不用排在回复后面。
- `config.toml` 可以列出其他后端：模型文件、OpenAI 兼容服务或云端服务（语音识别还可以用 `/audio/transcriptions`）。由 `app.py` 构建选中的那个，其他模块都不知道用的是哪个。
- 生命周期：终端启动时在后台加载本地模型。桌面端按页面预热，聊天和翻译用对话模型，使用语音输入时再预热识别模型，聊天开场只等对话模型。其他任务按请求加载。每个模型分别计时，使用中的页面空闲 5 分钟、离开相关功能 30 秒、收起或隐藏小猫 2 秒后释放。正在执行的请求结束后才计时。空闲卸载后等到新请求或重新进入页面才加载。提示词缓存有上限，连续使用时内存不会一直涨：对话模型 512 MB，留住反复用到的提示词；识别模型不缓存，录音不会重复。使用 URL 的模型不启动进程。
- 请求早于模型加载完成时会提示正在加载；窗口里写在标题栏，加载完就消失，不盖住内容。切换模型会停止旧服务，不再换设备重试；服务自己退出的，下次用到时重新启动。退出程序时停止所有服务，包括还在加载的。关闭窗口、退出终端版、Ctrl+C、SIGHUP 和 SIGTERM 都会清理，Windows 的进程清理见第 8 节。
- 本地模型首次启动时，`llm/hardware.py` 枚举 CPU 和所有可用 GPU 后端，`llm/tuning.py` 评测时分别测文字、单独识别及两个模型驻留时的设备组合。用固定文字和合成语音预热后多次测量，按各项耗时中位数之和选取成功的组合；在时间上限内优先覆盖不同场景，只有一种可选设备时直接使用。设备、CPU、内存、模型文件（含投影）变化时旧测速结果失效，NVIDIA 驱动可查时也核对版本。推理程序核对版本以及可执行文件和动态库的 SHA-256，重新打包导致的文件时间变化不会使缓存失效。是否自动评测由 `app.py` 决定，只有 Windows 桌面版开启；Mac 和终端版不自动评测，按已有结果或默认顺序选设备，进度也就不会插进终端正在用的页面。自动评测逐项保存成功结果，中断后复用同一硬件和模型下的已测组合。模式、各场景推荐和测试结果原子保存到 `hardware.json`；并行启动只评测一次。手动指定不被覆盖，可在设置中重新检测。评测结束释放测试进程；实际使用时按页面和驻留模型选择方案，变更设备等待正在执行的请求结束。
- 显存：llama-server 启动时按空闲显存决定把模型的多少放进显卡，其余留给 CPU。Windows 上两个模型依次加载，先对话、后语音识别，否则两边会把同一份空闲显存都算成自己的。自动分配不合适时，在 `config.toml` 里用 `device` 指定。

## 6. 扩展点

| 要加 | 做法 | 不用改 |
|---|---|---|
| 一种练习 | `sessions/exercises/` 加逻辑模块（`present` / `grade`）并 `@register`，名字加进 `core/rules.PATHS`（或设 `reviews = True`）；`cli/exercises.py` 的 `VIEWS` 和 `wording.EXERCISE_TITLES` 各加一项，网页加一个组件 | `study.py`、`test.py`、`rounds.py`、其他练习 |
| 一个功能页 | 一个会话，加 CLI 驱动和网页页面各一个 | 其他会话 |
| 一种模型后端 | `config.toml` 里加一节，或写一个满足 `Models` 的类 | 会话和界面 |
| 一本词书 | `dictionary/decks/` 里加列表，`decks.json` 里加一行 | 代码 |
| 一项设置 | `core/model.Settings` 加一个字段；几选一的再在 `sessions/settings.CHOICES` 登记可选值；用到它的界面加一行，`texts.py` 加名字 | 存储、`SettingsView`、其他会话 |
| 一种存储 | 写一组满足 `Records` 各部分的类 | 会话和界面 |
| 一个界面 | 一个只依赖 `sessions` 的新目录，在 `app.py` 里接上 | 会话及以下各层 |

## 7. 检查

命令见 [AGENTS.md](../AGENTS.md)，模型任务的评测见 [agent.md](agent.md) 第 7 节。

| 检查 | 覆盖 |
|---|---|
| 每层的单元测试 | 不需要模型和麦克风；共用的小词库和模拟学习者在 `tests/support.py` |
| `test_sessions` | 不经界面直接驱动会话 |
| `test_layers`、`test_layout` | 第 2 节的导入规则；文案、排版、输出各在自己的模块里，`texts.py` 之外的代码不出现中文 |
| `test_specs` | 枚举的取值和各项规则的表格 |
| `test_screens`、`test_desktop` | 终端的每个界面、发给网页的每条消息，和 `tests/snapshots/` 比对。样子用浏览器手动检查 |
| `test_page` | 网页自己做的事（收起、录音按钮、没发出的字），在 macOS 上用看不见的真实网页窗口跑，检查写在 `tests/page_checks.py` |
| `tests/e2e.py` | 用真实模型完整跑一遍 |
| CI | 在三个系统上跑单元测试和 `ruff`，再打出独立 App，走一遍安装、更新、卸载（不带模型） |

## 8. 平台

macOS 和 Windows 的功能和数据一致，Linux 只有终端版。Windows 上由 CI 跑单元测试、打包和安装卸载；安装、窗口、麦克风启动与释放、连续朗读和打断在真机上试过。平台差别只出现在下表这几处；`core`、`storage`、`agent`、`sessions`、网页界面和词典不知道自己跑在哪个系统上。判断系统的地方只有 `app.py`、`installed.py`、`core/process.py`、`cli/console.py`、`desktop/shell.py` 和 `desktop/login.py`（`tests/test_layers.py` 固定了这份名单）：在那里选好整个实现，其他代码拿到什么用什么。`voice/` 和 `llm/` 的选择由 `app.py` 做好传进去。

| 差别 | macOS | Windows | 在哪 |
|---|---|---|---|
| 终端按键 | `termios` 进入 cbreak，`select` 等待超时 | ctypes 调 `SetConsoleMode`：关掉行输入和回显，打开 VT 输入，于是方向键和括号粘贴读到的序列和 macOS 相同，解析共用；用 `ReadConsoleW` 读（按字节读会受代码页影响，丢掉中文），超时靠 `msvcrt.kbhit` 轮询；旧的控制台宿主要打开 VT 输出才认颜色。需要 Windows Terminal（Windows 11 自带） | `cli/console.py`（只读原始按键），解析和显示仍在 `cli/ui.py` |
| 录音 | ffmpeg `-f avfoundation -i :default` | ffmpeg `-f dshow -i audio=<设备名>`：dshow 没有"默认设备"，第一次录音时用 ffmpeg 列出的第一个音频输入（新旧两种列表格式都认），它打不开了就重新找一次；要换就设 `PET_MIC`。设备自己的缓冲常有半秒，所以指定一个小的，开始录音更快 | 录音共用 `voice/audio.py`，找麦克风在 `voice/dshow.py`，`app.py` 选 |
| 朗读 | `say` | 进入语音输入页或首次朗读时启动 PowerShell，复用系统的 `System.Speech` 英语语音。播放当前句时提前合成后续句，裁短首尾静音后交给 waveOut 顺序播放。打断时清空播放队列，丢弃旧轮次的合成结果。空闲约 30 秒后退出，收起或隐藏小猫时直接释放 | `voice/say.py`；`voice/sapi.py`、`voice/waveout.py` |
| 子进程 | `start_new_session`：终端里的 Ctrl+C 不会打断 llama-server、ffmpeg 和朗读 | `CREATE_NEW_PROCESS_GROUP`，作用相同；`CREATE_NO_WINDOW` 不弹出控制台窗口 | `core/process.py` 的 `DETACHED` |
| 退出 | SIGHUP、SIGTERM 转成正常退出，走 `with models` 的清理。被强制结束时来不及清理，所以 llama-server 的输入接一根只有软件握着的管道，软件一没，管道关闭，它就跟着结束（`core/process.py` 的 `ending_with_us`） | 没有 SIGHUP，关掉控制台时来不及清理：软件启动时把自己放进一个"最后一个句柄关闭就结束全部进程"的 Job Object，之后启动的子进程都在里面，软件不管怎么退出它们都跟着结束 | `app.py` |
| 文本编码 | 默认 UTF-8 | 默认是系统代码页（中文系统为 GBK），所以 `taotao.cmd` 用 `-X utf8` 启动 Python，打包的程序在 `taotao.spec` 里打开同一个选项，安装脚本设 `PYTHONUTF8=1`；在 Windows 上跑测试也要设它 | `taotao.cmd`、`scripts/setup.ps1` |
| 从源码运行 | `setup`、`taotao`（sh），brew 装 uv、llama.cpp、ffmpeg | `.\setup.cmd`（调用 `scripts/setup.ps1`，带 BOM，Windows PowerShell 5.1 才读得对中文）、`.\taotao.cmd`；缺工具时列出 winget 命令，没有英文语音时提示去系统设置添加。`.cmd` 和 `.ps1` 在 git 里固定为 CRLF | 仓库根目录 |
| 模型加速 | llama.cpp 用 Metal；内存共用，两个模型可以同时加载 | Vulkan 版，N 卡、A 卡和核显都能用，有 CUDA 版时也用；llama-server 按启动时的空闲显存分配，所以一次只加载一个 | `app.py` 决定后传给 `llm/models.py`、`llm/hardware.py` |
| 词典审校的编辑器 | 没设 `EDITOR` 时用 `vi` | 用记事本 | `scripts/content/review.py` |
| 桌面窗口 | pywebview → WKWebView | pywebview → WebView2（Windows 11 自带），缺了就提示安装。收起卡片时请求低内存模式，展开时恢复正常；旧运行时不支持时照常显示。不重建窗口或页面 | `desktop/window.py` 只管共用的部分；系统的差别（缩放、拖动、避开任务栏、收起小猫）都在 `desktop/shell.py` 的 `Shell` 接口后面，由 `desktop/macos_shell.py`、`desktop/windows.py` 实现 |
| 麦克风权限 | 系统设置里允许 Taotao（从源码运行时是终端）使用麦克风。App 没有 Apple 签名，打包时让系统按名字（`local.taotao`）认它，更新后不用再问 | 设置 → 隐私和安全性 → 麦克风里允许桌面应用使用 | 安装说明 |

Linux 的终端版只打字：不录音、不朗读，也不加载语音识别模型，也不下载语音模型；从源码运行时只要 uv 和 llama-server。`app.py` 按 `sys.platform` 选：`Speaker(mute=True)`、不建 `Ear`、只交给 `ServerModels` 聊天模型、`Sessions(hears=False)`；`--app` 直接提示用终端版。`Sessions.hears` 为假时 `silent()` 总为真，所以要出声的练习不出现、翻译按回车打字；CLI 再按它去掉主菜单的「本次出声」、设置里的出声和语音模型两行、首次运行问能否出声那一步，以及各处的「再听 / 朗读」键；没有 `ear` 的聊天按回车打字，没有「听错了」，总结写「你写的」。

`test_voice.Windows` 在 macOS 上测 Windows 代码里不依赖系统的部分。录音、朗读、按键、退出清理和桌面窗口只能在真机上手动检查，再跑一遍 `tests/e2e.py`。
