# 架构设计

软件是怎么搭起来的。它为学习者做什么见 [product.md](product.md)，词典格式见 [dictionary.md](dictionary.md)。

两个界面共用一个核心：终端 CLI（macOS 上已可用）和桌面 App（`./talk --app`，用 `pywebview`，在 macOS 上已可用）。两者都正式支持 macOS 和 Windows；Windows 部分已写好，还没在 Windows 上验证，平台差别见第 8 节。标着"尚未实现"的模块是已定的设计。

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
                            ▼          共用：pet/texts.py（所有文案）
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
| `pet/cli/`、`pet/desktop/` | `sessions`、`core` 的值、`texts` | 其他各层、彼此 |
| `pet/app.py`、`pet/config.py` | 全部 | — |

## 3. 模块

### 核心（`pet/core/`）

| 模块 | 职责 |
|---|---|
| `model.py` | 各层之间传递的不可变值：`Item`、`Memory`、`Settings`、`Deck`、`Phrase`、统计行、文章的 `Article`、`Paragraph` 等。`sqlite3.Row` 和松散的 dict 不会传出存储层 |
| `ports.py` | 接口和语音格式（`SAMPLE_RATE`）：`Recognizer`、`ChatModel`、`StructuredModel`（合起来是 `Models`）、`Voice`、`Microphone`、`Scheduler`，以及学习者数据 `Records`（其中 `progress` 是三个接口的合集：`Queue` 给日程读要练什么，`Answers` 给练习写作答，`Memories` 给统计页看记忆和“太简单”，`test_layers` 检查各处只用自己那份），分九部分：`library`、`progress`、`settings`、`talk`、`stats`、`articles`、`calls`（模型调用记录）、`profile`（关于学习者的观察和决定、每次聊天的开场话题，都只追加）、`backups`（学习记录的备份），再加上记录用的 `clock`；模型的回答格式不对时抛出 `MalformedAnswer`，写到长度上限被截断时抛出 `Truncated`（都是 `ModelError` 的一种） |
| `rules.py` | 学习规则和共用的枚举（`StrEnum`，存进数据库或跨层传递的取值都在这里）：词条类型（`EntryKind`）、练习步骤（`Step`、`PATHS`；练习插件可以登记 `Step` 之外的新步骤，所以 `Item.step` 仍是字符串）、作答记录里步骤之外的名字（`Activity`）、对话类型（`TurnKind`）、自己的句子来源（`Origin`）、能力（`Skill`）、评分（`Grade`）、判定（`Judged`）、异议（`Objection`）、纠错投票（`Vote`）、设置值（聊天难度 `Level`、语速 `Speed`、纠错时机 `Timing`，`CHAT_LEVELS`）、记忆槽位（`Slot`）、事实状态（`FactStatus`）、记忆决定（`DecisionKind`）、错误类型（`ErrorKind`）、语言（`Language`：文章的语言、识别时听成哪种语言）、文章视图（`ArticleView`）、当天的下一步（`DayStep`） |
| `clock.py` | 时间：`Clock` 给出现在（带时区的 UTC）和本地时区，学习日（本地凌晨 4 点切分）和它的起止只在这里算；测试注入 `FixedClock`。时间在各层之间是 `datetime`，只在存储层和 UTC ISO 文本互转 |
| `profile.py` | 关于学习者的事：`merge(观察, 决定)` 得出当前事实和要确认的改动，`current()` 选出今天还用得上的 |
| `memory.py` | 基于 `Scheduler` 的评分规则：每项能力每个学习日只评一次，复习顺序 |
| `agenda.py` | `Agenda`（由它用到的六个接口构造）：从学习记录取材料交给 `coach` 的规则，自己不做取舍——到期的复习、新内容、今天练过多少、上次翻错的、快忘的、常犯的错。每次要用时重新读，因为前一步的作答会改变它 |
| `coach.py` | 规划规则（纯函数）：今天还差几个新内容、练习里要说哪些、下一步做什么、翻译选题、聊天目标、练习重点、开场话题 |
| `context.py` | 上下文预算：按字符估算 token，聊天什么时候把旧句子压成提要、提要没写好时发哪几句，文章一段该带哪些术语，学习者卡放几条 |
| `text.py` | 文本规范化和匹配，用于比对口头回答；粘贴文本的分段、标题和语言判断（`split_article`） |

### 存储（`pet/storage/`）

| 模块 | 实现 | 依靠 |
|---|---|---|
| `sql.py` | — | 两个建表语句和全部查询，都是具名常量；直接写在查询里的值（如 `'recall_zh'`）必须是应用确实会存的值，由 `test_specs` 检查 |
| `store.py` | `Records` | SQLite：打开 `user.db`（先按版本迁移，见下文），以只读方式挂上 `content.db`，把下面各部分装成 `Records`；一个连接加一把锁，聊天后台线程记录模型调用时不会插进别的事务 |
| `rows.py` | — | 行和值之间的转换：时间按 UTC ISO 文本存（`stamp`），读出时转回 `datetime`；文本读出时先变成可打印的 |
| `learning.py` | `Library`、`Progress`、`SettingsStore` | 词条、学习进度和作答记录、设置 |
| `logs.py` | `TalkLog`、`Statistics`、`CallLog`、`Profile` | 说过的话和纠错、统计、模型调用、关于学习者的观察和决定 |
| `articles.py` | `Articles` | 文章、段落译文和术语 |
| `backups.py` | `Backups` | 用 SQLite 自带的备份把整个 `user.db` 复制到备份文件夹（先写 `.part`，完整了才改名），列出能打开的完整备份，恢复时反向复制进正在用的连接，再按版本迁移；失败抛 `BackupError`，现有记录不变 |
| `fsrs.py` | `Scheduler` | `fsrs` 包；记忆状态以不透明的 `card` 存进 `skill` 表 |

### 本地模型（`pet/llm/`）

| 模块 | 实现 | 依靠 |
|---|---|---|
| `llama.py` | — | 启动、等待、停止 llama-server 进程；HTTP 请求和流式读取 |
| `models.py` | `Models` | 自己启动的 llama-server，或任何 OpenAI 兼容服务；两个通道（聊天、检查）；结构化回答按 schema 检查字段、类型、枚举和数组个数上限，不合格抛 `MalformedAnswer`，schema 之外的字段丢掉；回答写满长度上限时抛 `Truncated`（流式的先给完已有的部分）；启动不了 llama-server 时抛 `ModelError`；把录音打包成 wav 发给语音识别 |

### 语音（`pet/voice/`）

| 模块 | 职责 |
|---|---|
| `audio.py` | `Microphone`、`Voice`：ffmpeg 录音（只在内存里，找不到 ffmpeg 时抛 `MicrophoneError`）、朗读（`Speaker` 一次说一行、可打断；macOS 的 `SayVoice` 用 `say`，Windows 的 `SapiVoice` 用 SAPI；见第 8 节） |
| `ear.py` | 一次录音到文字：`listen(wait)` 先确认模型能用，开始录，`wait()` 返回时停止并识别；`wait()` 抛出异常就丢掉这段录音。总是返回一个 `Heard`（`core/ports.py`）：文字或出了什么问题（没有模型、没有麦克风、没听到、环境太吵），以及识别耗时和说完的时刻 |

### Agent（`pet/agent/`）

给模型的每一项任务：提示词、要求的输出格式和结果解析。只通过 `core` 的 `ChatModel` / `StructuredModel` 端口调用，不知道背后是内置模型还是外部服务；什么时候调用、结果怎么用由会话决定，模型不决定下一步。

所有任务都经过 `runtime.py` 的 `Runner`：会话拿到的是它，不是模型本身。它按任务（`rules.Task`，即 `model_call.task`）调用模型，回答格式不对时换一个温度再问一次（连不上则不重试），每次调用都记一条 `model_call`。每个任务是 agent 里一个同名函数，任务名只在 agent 里出现，会话调用函数，不传任务名；提示词常量按任务命名：`<TASK>_PROMPT`、`<TASK>_INPUT`、`<TASK>_SCHEMA`。完整的 agent 设计见 [agent.md](agent.md)。

| 模块 | 职责 |
|---|---|
| `runtime.py` | `Runner`：`ask(task, …)`、`chat(task, …)`，重试和记录；流式调用在读完、出错或被中途放弃时记录 |
| `judge.py` | 把回答和参考答案比对判分（说出来、翻译） |
| `correct.py` | 聊天的语法检查和解释（附错误类型） |
| `memory.py` | `extract`：从学习者的话里找出关于自己的事，原话对不上聊天记录的丢掉 |
| `chat.py` | 聊天对象的人设（含它是只小猫、叫什么名字，各等级的说话要求、学习者卡、练习重点、目标短语、前情提要），流式的 `open`、`reply`、`easier`，把流式回复切成句子 |
| `assist.py` | 聊天里的结构化小任务：`hint`、`translate_line`、`summarize`（前情提要） |
| `render.py` | `render` 文章一段的翻译：前一段原文和译文作为前一轮对话附上，这一段用到的术语写进系统提示，流式返回；`terms` 从译好的一段里提取术语，只留两边文本里都有的 |

### 会话（`pet/sessions/`）

每个功能的流程只写在这里：出什么题、怎么判、记什么、接下来是什么。界面调用会话的方法，拿回数据照着显示；会话不读按键、不画界面、不用文案，也不知道是哪个界面在用它。

| 模块 | 提供 |
|---|---|
| `study.py` | `Studying`：`rounds()` 给出这一批的到期卡片和新卡片两轮，`finish()` 在两轮做完后给出 `Finished`（今天学了几个、能接着学几个、词书是否学完）并排好下一批 |
| `test.py` | `Testing`：`anything()`、`rounds()` 按顺序给出各学习步骤和到期复习的轮次（到了才计算，前一轮会推进内容）、`one(item)` 单独练一个 |
| `quiz.py` | `Quizzing`：收起时小猫出的题。`ask(silent)` 先找今天学过、停在「选意思」这一步的，再找到期的识别复习，刚问过的跳过一次；用「选意思」练习出选项，`answer(picked)` 按学习或复习轮次记下并返回正确选项；`greeting()` 按当地时间和今天还剩什么选招呼（`Greeting`） |
| `rounds.py` | `Round` / `Cards`：一轮里的排队，界面只通过它的方法接触练习（`test_layers` 检查）：`view()` 给出 `RoundView`（哪种练习、哪种轮次、进度），`next()` 给下一个内容（作答用时从这里算起），`present(item)` 给作答前要显示的东西，`judge()` 先判口述，`grade(item, given, objection)` 把学习者给的答案（和对判分的异议：听错了 / 我这样说也行）变成结果并标记听错，`record(item, outcome)` 记录作答和用时、决定是否重出、推进步骤；`confusions()` 给出混淆词，`heard()` 记录口头回答 |
| `exercises/` | 每种练习一个模块，`@register` 注册，只有逻辑；每轮用 `bind()` 拿到学习记录和模型。每种练习都有两个方法：`present(item)` 给出作答前要显示的东西，`grade(item, given, objection)` 给出结果（`Score`，或 `UNJUDGED` / `KNOWN` / `REPORTED`，合称 `Settled`）：`flash` 显示释义和例句（`Card`），按学习者的 `Rating` 评分；`choose` 给出选项并记下选错的混淆；`order` / `fill` 给出逐字母的输入状态（`Typing`：界面把按键翻译成 `type(letter)` 或 `hint()`，会话不认按键），`fill` 对常忘的句子先拼句子（`FillIn.rebuild`，拼不出就不再填空：`FillIn.goes_on()`）；`say` 多一个 `judge()` 判分（`Spoken`），再按异议定结果 |
| `translate.py` | `Translating`：本轮题目，`next()` 按顺序给下一题（用时从这里算起）和 `progress`，`judge(question, said)`、`heard()`、`record(question, verdict, said, objection)`（异议和听错标记在这里处理），统计做了几句、对了几句 |
| `conversation.py` | `Conversation`：模型看到的对话，一个不可变值（各行、前情提要和它盖住了前几行、说过的目标词）。说一句、回一句、写好提要、撤回一轮都返回新值：撤回就是回到这一轮之前的值，只保留没盖住撤回内容的提要；提要只落在它写的那几行上，这几行变了就丢弃 |
| `chat.py` | `Chatting`：聊天的流程，把下面三件事和 `Conversation` 串起来。`view()` 给界面一个 `ChatView`（目标词、练习重点、开场话题、用上几个、说了几轮、对方最后一句），界面不读会话内部；`open()` 开场、`turn(text, voice)` 一轮对话，都按显示顺序交出事件，每种一个类型（`Event` = `Chinese` | `Used` | `Reply` | `Sentence` | `Done` | `Failed` | `Better`），界面用 `match` 逐种显示（`test_specs` 检查一种不漏）；把旧句子压成前情提要、说出目标词后记一次口述、`hint()`、`undo()`；`review()`、`vote()`、`remembered()`、`confirm()` 交给下面的模块 |
| `last_line.py` | `LastLine`：对方最后一句的中文。初级当场给，中级起在学习者想的时候后台做好、答完再给；只给一次，撤回时作废 |
| `checking.py` | `Checker`：语法检查和纠错。学习者说话时在后台检查（`LearnerLine` 记着每一轮），按设置当场给出或在结束时给 `Review`：最多解释三条（`Correction`，带错误类型），`vote()` 记下评价，投“有用”时和词条一起写入 |
| `remembering.py` | `Remembering`：结束时在后台提取学习者说到的自己，`result()` 给出新记住的和要确认的改动（`Remembered`），`confirm(proposal, yes)` 记下回答 |
| `memory.py` | `Memories`：「它记得关于你的事」页面的事实 `facts()`、待确认 `waiting()`、`confirm()`、`forget()`、最近 30 天常犯的错 `mistakes()` |
| `desk.py` | `Desk`：练习、翻译和聊天读写的那几部分学习记录（`library`、`progress`、`talk`、`clock`） |
| `stats.py` | `Stats`：统计页数据 `summary()`、单个内容 `detail()`、遗忘曲线 `curve()`、技术数据 `tech()` |
| `settings.py` | `Setting`：设置页数据 `view()`、各项选项、保存、语速、按目标列词书；`ModelChoice`：配置里有哪些模型、当前用哪个、缺哪些文件、数据会不会发到别处（`Leaving`）、切换（`Switched`） |
| `backups.py` | `Keeping`：列出、制作备份，恢复（先备份现在的记录，再留住属于这台电脑的设置 `HERE`） |
| `today.py` | 主菜单 / 首页数据 `today()`、一步练完后接着做哪一步 `after()`（刚离开的那一步还有事要做时回菜单）、默认是否静音、是否第一次运行 |
| `background.py` | `Background`：后台模型任务的唯一入口，`submit()` 和 `close()`；`Inline` 是测试用的同步版本 |
| `factory.py` | `Sessions`：把学习记录拆开，每个会话只拿它用到的接口（`Desk`、`Agenda` 或单个接口），再加上模型；是界面拿到的唯一东西。整份 `Records` 只在这里和各个 `of()` 里拆开（`test_layers` 检查） |
| `views.py` | 各页面的数据结构：`MenuView`、`Ahead`（一步练完后的下一步）、`SettingsView`、`StatsView`、`SkillView` |
| `articles.py` | `Reading`：文章列表 `all()`、粘贴前预览 `preview()` 和粘贴 `paste()`、打开 `open()`、`translate()` 逐段翻译还没有译文的段落（以 `Rendered` 事件给出片段、译好、失败；每段译好就写回，失败即停，下次从这里接着翻；每段译好后在后台提取术语，供后面的段落用）、`retranslate()`、`next_view()`、`rename()`、`look_up()` 查词典（`WordView`）和 `add_word()` 加入学习、`delete()`、`close()` |

耗时的结果以生成器交给界面：聊天的一轮是事件流，回复逐句 `yield`，界面边收边显示、边朗读；模型失败也是一个事件，会话自己把这一轮撤出对话。中文翻译、语法检查、前情提要、提取学习者信息和文章术语都交给会话的 `Background`（`sessions/background.py`，一次只跑一件，给前台留出另一个模型槽位），界面在需要时取结果；测试里换成 `Inline`，提交即执行，不用等线程。界面只把按键翻译成动作（比如 `q` → `Objection.MISHEARD`），一轮要调用什么、出错后怎么收拾都由会话决定。

### 界面

| 模块 | 职责 |
|---|---|
| `pet/texts.py` | 两个界面共用的所有文案，用具名 `{字段}` 填充；代码里唯一出现中文的地方 |
| `pet/cli/` | `console.py`（按平台读原始按键、切换按键模式），`ui.py`（唯一的终端输入输出，包括 ↑↓ 选择的列表 `pick` 和 ←→ 选择的按钮栏 `press`）、`view.py` 和 `screens.py`（排版）、`menu.py`（主菜单和设置）、`exercises.py`（每种练习的显示，按名字登记在 `VIEWS`，轮次标题在 `TITLES`）、`drill.py`、`translate.py`、`chat.py`、`articles.py`、`stats.py`（各功能的驱动：读按键 → 调会话 → 画出来）、`ear.py`（按键结束录音、显示录音问题）、`practice.py` 和 `answer.py`（练习界面共用的按键和朗读） |
| `pet/desktop/window.py` | 发给网页的消息都由 `_deliver` 线程按顺序送：网页要经过主线程才能回话，主线程自己等会永远等下去。macOS 上窗口失去焦点时网页不一定收到 `blur`，不在前台时打开的更没有焦点可失去，所以由窗口的系统通知和「点了别的 App」的监听发 `front`，告诉它收起或再打开。用 pywebview 打开一个没有边框、背景透明、总在最前的窗口（macOS 用自带的 WKWebView，Windows 用 WebView2，都不打包浏览器）：窗口大小由网页按当前显示的内容报上来（`fit`），以右下角（小猫所在）为准伸缩，所以小猫不动；靠近屏幕边时整体挪进来。拖动时记下右下角的位置，关窗后存进设置 `pet_at`。网页只暴露一个 `act(name, value)`；Python 用 `app.receive(消息)` 推回去，网页没加载好时先攒着，重新加载时重放当前页。伸缩、退出是窗口自己的事，不经过驱动。会话在一个驱动线程里跑，窗口的事件循环占着主线程，所以 SIGHUP / SIGTERM / Ctrl+C 经信号管道交给一个线程去关窗口 |
| `pet/desktop/macos.py` | 只在 macOS 用：系统要结束 App 时的收尾（`before_terminating`：⌘Q、Dock 的退出、注销会直接结束进程，不再回到 Python，所以在通知里等驱动线程、存位置、停模型服务）、菜单栏的猫（`MenuBar`，每次点开时按 `Tray` 给的行现做菜单）、菜单栏模板图和两个小动作 `WAG`、`CHEER`（读 `assets/menubar*.png`，由 `scripts/icon.py` 从姿势图生成）、App 图标（读 `assets/icon.icns`）、窗口放到所有桌面但不进全屏、是否进 Dock。都在主线程上，用 pywebview 自带的 PyObjC |
| `pet/desktop/tray.py` | `Tray`，只在 macOS 用：菜单栏菜单有哪几行、点了做什么，隐藏和叫回小猫、暂停、是否进 Dock、隐藏期间到点摇尾巴。方法都在主线程上跑，别的线程经 `on_main` 过来；`Desktop` 把发给网页的消息也给它看一份（`hear`）。隐藏、去哪一页、出题间隔和 Dock 交给 `Page.aside` 记进设置，暂停只在这里计时 |
| `pet/desktop/login.py` | `Login`：开机时出现。macOS 在 `~/Library/LaunchAgents` 放一个打开已安装 App 的 plist，Windows 把开始菜单的快捷方式复制进「启动」文件夹；系统里有没有这个文件就是唯一的记录，不另存设置。只对安装的 App 可用：从源码由系统启动时没有应用身份，拿不到麦克风权限 |
| `pet/desktop/fetching.py` | 第一次打开时下载模型的页面 |
| `pet/desktop/page.py` | `Page`：驱动线程和网页之间的队列。进来的是动作（`Action`），出去的是消息：`frame`（标题、返回、收起、小猫的右键菜单、外观和活跃程度、出题间隔；首次运行时没有返回）、`pet`（今天还剩多少、打开时说什么、是否做完）、`quiz`（收起时小猫旁的题目和答案，见 `views.quiz`）、`open`（展开，首次运行用）、`view`（整页视图）、`event`（流式事件，如录音开关）、`note`（提示）、`busy`。`wait(*动作)` 阻塞到其中之一，可以限时；去别的页（`go`）抛 `Leave`，关窗抛 `Closed`，返回在没人等它时回首页。`aside` 里登记的动作（小猫出题 `quiz`、作答 `quiz_pick`）不论哪页在等都当场处理，处理完接着等，所以收起时答题不会打断停在半路的那一页 |
| `pet/desktop/views.py` | 把会话给的数据和 `texts` 的文案拼成网页画的视图字典（`kind`、`title`、`progress`、`buttons` 加各页字段；按钮标 `minor` 的放在主按钮下面一行小字里）；网页里没有一个字的文案。通用的 `kind` 有 `pick`（分组的列表，可带上方的概要和下方的说明）、`ask`（输入一行）、`message`；各页专用的有 `home`、`settings`（在原处改的开关和并排选项，改动以 `change` 动作送回）、`card`、`detail`、`chat`、`paste`、`article`；所有练习和翻译都是一个 `exercise`，由要用的部分拼成（题目、选项、拼句子、填空、麦克风、输入框、反馈、答案） |
| `pet/desktop/menu.py`、`onward.py`、`drill.py`、`translate.py`、`chat.py`、`articles.py`、`settings.py`、`stats.py`、`ear.py` | 和 CLI 同名模块对应的驱动：`Sitting` 管首次运行、页面切换和模型失败，留着中途离开、没按结束的那段聊天（`Chat`）好接着聊，首页每 10 分钟重看一次，让宠物的数字跟上，`onward` 是每一步的结尾（3 秒后自动进入今天的下一步，可以回首页或再学几个），`Drill` 跑学习卡片和巩固的各种练习，`Translation` 跑翻译（方向在窗口开着时记住），`Chat` 自己留着对话记录、每轮画一次整页（回复逐句以事件推过去），`Reader` 显示整篇文章、边翻边能切换看法，`settings.py` 管设置和「它记得关于你的事」，`stats.py` 管统计、详情和太简单的词，`Ear` 把麦克风按钮变成 `Ear.listen` 的 `wait` |
| `pet/desktop/web/` | `cat.js` 是小猫和球的姿势、动作和作息，不知道页面，只通过 `now()` 得知周围的情况（是否收起、录音、出题、今天做完没有、活跃程度），对外只有 `mood`、`perform`、`showAll`；其余在 `index.html`、`app.css`、`app.js`：桌宠（使用 `cat/` 下的透明 PNG 球一直在旁边；收起时随机围着球玩或休息，展开时除录音外保持不动；收起时提示由它说出来，每隔 `remind_every` 分钟没动静就提醒一次）+ 旁边的学习条（卡片、练习和一步的结尾，一次一题，鼠标离开时变淡）或小面板（其余各页；顶栏的返回、标题和进度、收起，下面按 `kind` 画各页），按 [product.md](product.md) 第 4 节的布局；文字一律 `textContent`。按钮带 `key` 就有快捷键，空格同回车，Esc 返回上一级（同顶栏的返回，学习条里回首页），在首页时收起 |

界面从 `app.py` 拿到 `Sessions`、录音和朗读对象，不导入也不调用学习记录和模型（`tests/test_layers.py` 检查）。模型名、外发提示这些文字由界面自己根据会话给的数据写出来，比如内置模型的标签是空串，由界面显示成"内置 …"。App 的驱动和 CLI 一样是阻塞的：等动作、调会话、发视图。麦克风按钮按下发 `talk`，在驱动线程里调 `Ear.listen(wait)`，`wait` 等到 `stop`（按住超过 0.4 秒后松开，或再点一下，或回车）才返回。

### 组装和工具

| 模块 | 职责 |
|---|---|
| `pet/config.py` | 唯一读取环境变量和 `config.toml` 的地方 |
| `pet/app.py` | 构建存储、模型、语音、`ModelChoice` 和 `Sessions`，检查模型文件，把模型加载提示接到界面上，然后启动界面。`./talk` 启动 CLI；`./talk --app` 打开桌面窗口 |
| `scripts/content/check.py` | 词典格式，以校验器的形式 |
| `scripts/content/build.py` | 校验通过后，把词典生成 `content.db` |
| `scripts/content/review.py` | 确认、修改（立即校验）或删除草稿词 |
| `pet/installed.py` | `Installed`：打包后的 App 在哪、启动卸载脚本；从源码运行时没有（见第 8 节） |
| `packaging/`、`scripts/package.py` | 用 PyInstaller 打出独立 App |

## 4. 数据

```
dictionary/ ──校验──► 生成 ──► data/content.db   只读，随时可重建
                               data/user.db      学习者自己的，永不重建
```

软件打开 `user.db`，把 `content.db` 挂成 `content`。词条 id（`w:agree`、`s:<小写英文>`）永远不变，所以每次重建后学习记录都能对上。两个建表语句都在 `pet/storage/sql.py`。

### content.db

```sql
entry(id, kind, en, zh, ipa, note, forms, rank, reviewed)
    -- kind: word | sentence; forms: inflections and spellings, joined with |; rank: 1 is the most common
sense(entry_id, n, pos, zh)         -- a word's meanings
example(entry_id, n, en, zh, gap)   -- n = 0 is practised with; gap is the exact part of en to fill in
deck(id, title, rank, note, shelf)
deck_entry(deck_id, entry_id)
```

### user.db

`user.db` 用 `PRAGMA user_version` 记版本。改动已有的表，是在 `sql.MIGRATIONS` 末尾加一步，同时改 `USER_SCHEMA`，让它描述最后一步之后的样子；已有的步骤不再改动或调换。打开时：新库直接按 `USER_SCHEMA` 建表、记为最新版本；旧库先整个复制成 `user.db.v<旧版本>.bak`（事务只能撤销失败的步骤，撤销不了写错的步骤；备份永不自动删除，同一版本已有备份就不再覆盖），再从缺的那一步起逐步执行，失败就停在上一步；之后再建新加的表。每一步、建表都和写版本号在同一个事务里，所以不会留下“有表没版本”的库（那样下次会被当成旧库，把迁移再执行一遍）。`content.db` 用 `mode=ro` 挂上，应用的连接写不了它。读出的值还原成 `core/rules.py` 的枚举；软件已经不认识的值（改名或删掉的设置、记忆槽位、错误类型）当作没有：设置用默认值，那条记忆或纠错不读。版本比软件还新的库不打开、不改动（`NewerDatabase`）。

```sql
setting(key, value)              -- deck, chat_level, new_per_day, speed, correct, silent, llm_model, asr_model, remind_every, pet_name, pet_hidden, in_dock, pet_at, coat, theme, pet_size, liveliness
wanted(entry_id, at)   -- 学习者从文章里加入学习的词，新词里最先出
my_entry(id, kind, en, zh, gap, note, origin, created_at)   -- origin: mine | chat
progress(entry_id, step, first_seen, last_seen)             -- step: the next exercise, done, or known (too easy)
skill(entry_id, skill, card, due, lapses)    -- FSRS state; skill: recall_zh | recall_en | say
review(id, at, entry_id, exercise, skill, grade, mistakes, hints, ms, answer, elapsed_days, outcome)
    -- append only; skill can always be rebuilt from it; answer: what the learner said or wrote
    -- outcome: answered | unjudged | known | reported; only answered rows have meaningful grade/mistakes/hints
confusion(entry_id, other_id, n, last_at)
report(entry_id, at)
turn(...), correction(...)       -- chat turns and correction votes, for tuning
article(id, title, lang, created_at, read_at, view)   -- lang: zh | en, the language pasted; view: both | en | zh
paragraph(article_id, n, source, target, model)       -- target NULL: not translated yet; model: who translated it
article_term(article_id, term, translation, n)        -- n: the paragraph it was found in; first translation wins
model_call(id, at, task, model, outcome, attempts, ms, first_ms, sent, received)
    -- one row per model call; no text, sent/received are characters
correction_tag(correction_id, kind)                   -- kind: rules.ERROR_KINDS
observation(id, at, turn_id, slot, value, status, date, quote)   -- append only; status: now | ended
chat_topic(id, at, slot, value)                       -- append only: what each chat opened with; '': nothing known
memory_decision(id, at, kind, observation_id, slot, value)       -- append only; kind: yes | no | forget
```

文章的原文永远保留，重译只覆盖 `target`，并清掉来自旧译文的 `article_term`。软件只在聊天纠错时新建 `my_entry`（`origin = 'chat'`）；已有的 `origin = 'mine'` 条目照常学习和复习。

`Progress.log` 在一个事务里写下一次作答带来的全部改动：追加 `review`，评了分就更新 `skill`，推进了步骤就改 `progress`，报错就加 `report`。所以随时可以从作答记录重建记忆状态，也不会出现“步骤变了、作答却没记下”的半截状态。读 `review` 的查询按 `outcome` 判断一行能不能当作答结果用（翻错再出、一次答对率），不再从 `mistakes` 和 `answer` 去猜。「说」和「翻译」里学习者推翻了模型判的错（「我这样说也行」或「听错了」），`review.objection` 记下是哪一种（第 1 步迁移加的列）；这一次照常算对，只是多一个记号，技术数据页据此显示判分被推翻的比例。纠错投票也一样：`TalkLog.log_correction` 在同一个事务里记下投票、错误类型，以及投“有用”时留下的 `my_entry`（`OwnEntry`），不会出现投了票却没加进复习的情况。

标成太简单的词 `step = 'known'`：不进待巩固、到期复习、记忆分布、最容易忘和聊天的近期词，不计入当天学了几个；词书进度把它算作已学。找回就是删掉它的 `progress` 行，它重新成为没见过的词；`skill` 和 `review` 留着，再学时接着用。

## 5. 模型

- `Models` 有三种能力：`transcribe`（语音识别）、`chat`（流式文本）、`ask`（按 JSON schema 返回一个结果）。功能按固定步骤调用它们，不由模型决定下一步做什么。
- 内置对话模型跑在 llama-server 上，两个通道各 8,192 token，分别用于聊天和检查，判分不用排在回复后面。
- `config.toml` 可以列出其他后端：模型文件、OpenAI 兼容服务或云端服务（语音识别还可以用 `/audio/transcriptions`）。由 `app.py` 构建选中的那个，其他模块都不知道用的是哪个。
- 生命周期：`ServerModels` 和软件同生同灭。`app.py` 在打开界面前调用 `start()`，在后台线程里为每个本地模型文件启动 llama-server；调用来得比加载完更早时等待，并提示一次"正在加载"。离开 `with models` 时停掉所有服务，包括还在加载的；关闭 App 窗口、CLI 里退出、Ctrl+C、关终端窗口（SIGHUP）和 SIGTERM 都会走到这里（Windows 见第 8 节）。切换模型时旧服务立即停止、新服务在后台启动。配置成 url 的模型不启动任何进程。
- 每次调用都可能抛出 `ModelError`，由调用方降级。
- 每个任务在 `tests/evals/<任务>.jsonl` 里有带答案的样例，`tests/eval.py` 用真实模型跑并对照各任务的门槛；改了提示词或换了默认模型就重跑。

## 6. 扩展点

| 要加 | 做法 | 不用改 |
|---|---|---|
| 一种练习 | `sessions/exercises/` 加逻辑模块（`present` / `grade`）并 `@register`，名字加进 `core/rules.PATHS`（或设 `reviews = True`）；`cli/exercises.py` 的 `VIEWS` 和 `TITLES` 各加一项，网页加一个组件 | `study.py`、`test.py`、`rounds.py`、其他练习 |
| 一个功能页 | 一个会话，加 CLI 驱动和网页页面各一个 | 其他会话 |
| 一种模型后端 | `config.toml` 里加一节，或写一个满足 `Models` 的类 | 会话和界面 |
| 一本词书 | `dictionary/decks/` 里加列表，`decks.json` 里加一行 | 代码 |
| 一项设置 | `core/model.Settings` 加一个字段；几选一的再在 `sessions/settings.CHOICES` 登记可选值；用到它的界面加一行，`texts.py` 加名字 | 存储、`SettingsView`、其他会话 |
| 一种存储 | 写一组满足 `Records` 各部分的类 | 会话和界面 |
| 一个界面 | 一个只依赖 `sessions` 的新目录，在 `app.py` 里接上 | 会话及以下各层 |

## 7. 检查

| 检查 | 覆盖 |
|---|---|
| `tests/`（单元测试，不需要模型和麦克风） | 每层一个文件：`test_core`、`test_storage`、`test_models`、`test_voice`，`test_practice` 经终端学习和聊天，`test_terminal` 是终端的输入输出，`test_dictionary` 是词典校验；`test_sessions` 不经界面直接驱动会话。共用的小词库和模拟学习者在 `support.py` |
| `tests/test_layers.py` | 第 2 节的导入规则，逐层检查 |
| `tests/test_layout.py` | 文案、排版、输出各在自己的模块里；`texts.py` 之外的代码、脚本和配置样例不出现中文 |
| `tests/test_screens.py` | CLI 的每个界面和 `tests/snapshots/` 比对 |
| `ruff` | 代码风格和常见错误 |
| `tests/e2e.py` | 用真实模型完整跑一遍 |
| `tests/test_desktop.py` | App 的驱动由脚本扮演学习者，发给网页的每条消息和 `tests/snapshots/desktop-*.txt` 比对；网页本身用浏览器手动检查各页 |

## 8. 平台

macOS 和 Windows 都正式支持，功能和数据一致。Linux 只有终端版，而且只打字（见下文）。CLI 的 Windows 部分已经写好，但还没在 Windows 上验证；桌面 App 已在 macOS 上打开过，还没在 Windows 上试。平台差别只出现在下表这几处；`core`、`storage`、`agent`、`sessions`、网页界面和词典不知道自己跑在哪个系统上。按平台选实现或默认值的只有 `app.py`、`config.py` 和 `cli/console.py`。

| 差别 | macOS | Windows | 在哪 |
|---|---|---|---|
| 终端按键 | `termios` 进入 cbreak，`select` 等待超时 | ctypes 调 `SetConsoleMode`：关掉行输入和回显，打开 VT 输入，于是方向键和括号粘贴读到的序列和 macOS 相同，解析共用；用 `ReadConsoleW` 读（按字节读会受代码页影响，丢掉中文），超时靠 `msvcrt.kbhit` 轮询；旧的控制台宿主要打开 VT 输出才认颜色。需要 Windows Terminal（Windows 11 自带） | `cli/console.py`（只读原始按键），解析和显示仍在 `cli/ui.py` |
| 录音 | ffmpeg `-f avfoundation -i :default` | ffmpeg `-f dshow -i audio=<设备名>`：dshow 没有"默认设备"，第一次录音时用 ffmpeg 列出的第一个音频输入（新旧两种列表格式都认）；要换就设 `PET_MIC`，设置页里选麦克风尚未实现 | `voice/audio.py`、`config.py` |
| 朗读 | `say` | PowerShell 调系统自带的 `System.Speech`（SAPI），选第一个英语语音，一行一个进程，停止就结束进程。PowerShell 启动加载约要 1 秒，所以说一行时就先起好下一行的进程等着；语速按 SAPI 的对数刻度换算，0 对应每分钟 165 词 | `voice/audio.py`：`Speaker` 下的 `SayVoice`、`SapiVoice` |
| 子进程 | `start_new_session`：终端里的 Ctrl+C 不会打断 llama-server、ffmpeg 和朗读 | `CREATE_NEW_PROCESS_GROUP`，作用相同；`CREATE_NO_WINDOW` 不弹出控制台窗口 | `llm/llama.py`、`voice/audio.py` 的 `DETACHED` |
| 退出 | SIGHUP、SIGTERM 转成正常退出，走 `with models` 的清理。被强制结束时来不及清理，所以 llama-server 的输入接一根只有软件握着的管道，软件一没，管道关闭，它就跟着结束（`llm/llama.py` 的 `WITH_US`） | 没有 SIGHUP，关掉控制台时来不及清理：软件启动时把自己放进一个"最后一个句柄关闭就结束全部进程"的 Job Object，之后启动的子进程都在里面，软件不管怎么退出它们都跟着结束 | `app.py` |
| 文本编码 | 默认 UTF-8 | 默认是系统代码页（中文系统为 GBK），所以 `talk.cmd` 用 `-X utf8` 启动 Python，安装脚本设 `PYTHONUTF8=1`；在 Windows 上跑测试也要设它 | `talk.cmd`、`scripts/windows/setup.ps1` |
| 从源码运行 | `setup`、`talk`（sh），brew 装 uv、llama.cpp、ffmpeg | `.\setup.cmd`（调用 `scripts/windows/setup.ps1`，带 BOM，Windows PowerShell 5.1 才读得对中文）、`.\talk.cmd`；缺工具时列出 winget 命令，没有英文语音时提示去系统设置添加。`.cmd` 和 `.ps1` 在 git 里固定为 CRLF | 仓库根目录 |
| 模型加速 | llama.cpp 用 Metal | winget 的 llama.cpp 是 Vulkan 版，N 卡、A 卡和核显都能用；只有 CPU 时的速度、以及评测和耗时都要在 Windows 上单独跑，结果分平台记在 [agent.md](agent.md) | — |
| 词典审校的编辑器 | 没设 `EDITOR` 时用 `vi` | 用记事本 | `scripts/content/review.py` |
| 桌面窗口 | pywebview → WKWebView | pywebview → WebView2（Windows 11 自带） | `desktop/window.py` |
| 麦克风权限 | 系统设置里允许 Taotao（从源码运行时是终端）使用麦克风。App 只有临时签名，更新后系统会再问一次 | 设置 → 隐私和安全性 → 麦克风里允许桌面应用使用 | 安装说明 |

Linux 的终端版只打字：不录音、不朗读，也不加载语音识别模型，也不下载语音模型；从源码运行时只要 uv 和 llama-server。`app.py` 按 `sys.platform` 选：`Speaker(mute=True)`、不建 `Ear`、`ServerModels(kinds=("llm",))`、`Sessions(hears=False)`；`--app` 直接提示用终端版。`Sessions.hears` 为假时 `silent()` 总为真，所以要出声的练习不出现、翻译按回车打字；CLI 再按它去掉主菜单的「本次出声」、设置里的出声和语音模型两行、首次运行问能否出声那一步，以及各处的「再听 / 朗读」键；没有 `ear` 的聊天按回车打字，没有「听错了」，总结写「你写的」。

独立 App：`scripts/package.py` 用 PyInstaller（只在打包时用，`package` 依赖组）把 Python、界面、`content.db`、llama.cpp 官方发布的 `llama-server`（版本和 SHA-256 写在脚本里）和打包机上的 ffmpeg 收进一个目录，用户的电脑上不用另装任何工具。macOS 得到 `Taotao.app`，里面有两个程序：`Taotao` 开窗口，`talk` 是终端命令；Windows 是 `taotao\` 下的 `Taotao.exe`、`talk.exe`；Linux 只有 `talk`，不带 ffmpeg。每个系统要在自己上面打包。macOS 只有 Apple 芯片版，能用的最低系统版本由打包机上的 ffmpeg 决定；Linux 要 glibc 2.38 以上（Ubuntu 24.04、Debian 13）。入口 `packaging/start.py` 把带的工具放到 PATH 最前，窗口程序的输出写进 `logs/app.log`。

程序和数据分开（`config.py` 的 `CODE`、`HOME`）：更新只换程序，从源码运行时两者都是源码目录。

| | 程序 | 学习记录、模型、日志、`config.toml` |
|---|---|---|
| macOS | `~/Applications/Taotao.app`（放在 `/Applications` 也行） | `~/Library/Application Support/Taotao` |
| Windows | `%LOCALAPPDATA%\Programs\Taotao` | `%LOCALAPPDATA%\Taotao` |
| Linux | `~/.local/share/taotao/app` | `~/.local/share/taotao` |

模型：不在包里，第一次打开时由 App 或终端版下载（`llm/download.py`，实现 `ModelFiles`），只下当前设置要用的内置模型。先从 Hugging Face 下载，连不上就改从 ModelScope 下载相同的文件，中断后接着下；每个文件的 SHA-256 写在代码里，不符就不留。下完再启动 llama-server。

安装：`scripts/install.sh`（macOS、Linux）和 `scripts/windows/install.ps1` 下载这个系统的包，校验、试运行后换掉旧的程序，在 `~/.local/bin` 放 `talk`，Windows 再建开始菜单项。App 正开着时不动；不覆盖不是自己的 `talk`。早先的安装把程序源码和数据放在一起，安装脚本认出后只留下数据。在源码目录里运行同一个脚本，就先打包再安装。`install.ps1` 只用 ASCII，因为 Windows PowerShell 读下载来的脚本时用别的编码。推一个和 `pyproject.toml` 版本相同的标签（如 `v0.1.0`），`.github/workflows/release.yml` 就在各系统上检查、打包，再生成 Release 草稿，由人看过后发布。

更新：版本号和仓库地址只写在 `pyproject.toml`（`version`、`[project.urls] Repository`），App 和安装脚本都从这里取。「关于」里的检查更新在浏览器里打开最新的 Release，那里有更新内容和安装命令；退出 App 再运行一次就更新了。

图标由 `scripts/icon.py` 从姿势图 `cat-alert.png` 加上球生成 `assets/icon.png`、`.ico`、`.icns` 和 `menubar.png`（`.icns` 要在 macOS 上用 `iconutil`），生成结果提交进仓库。

卸载：在 App 的设置里，或运行 `talk --uninstall`。`Installed.remove` 起一个独立的进程跑包里的 `scripts/uninstall.sh` 或 `uninstall.ps1`，自己退出，脚本等它结束再删。

| 安装或使用时留下的 | 卸载时 |
|---|---|
| 程序，`models/`、`logs/` | 删 |
| `user.db`、`config.toml` 和 `~/Taotao` 里的备份 | 默认一起删；取消勾选（终端是 `--keep-records`）就先备份到 `~/Taotao` 再删，备份失败就什么都不删 |
| `talk`、开始菜单项、开机启动项 | 删，只删指向这份安装的 |
| 麦克风权限（macOS）、加进 PATH 的 `~/.local/bin`（Windows，目录空了才移出） | 撤掉 |

检查：`.github/workflows/ci.yml` 在 macOS、Windows、Linux 上跑单元测试（包括快照）和 `ruff`，再打出独立 App，走一遍安装、更新、卸载（`tests/try_install.sh`、`tests/try_install.ps1`，不带模型）；`tests/test_voice.Windows` 在 macOS 上测 Windows 代码里不依赖系统的部分（麦克风列表、语速换算、按键文字、朗读进程）。录音、朗读、按键、退出清理和桌面窗口只能在真机上手动检查，再跑一遍 `tests/e2e.py`。
