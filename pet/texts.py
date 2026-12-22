import re

NAMES = {"Taotao": "淘淘"}  # the cat's name, where it has a Chinese one


def in_chinese(text, name):
    """Chinese text that says the cat's name, or leaves {name} for it."""
    text = text.replace("{name}", name)
    if not (zh := NAMES.get(name)):
        return text
    return re.sub(rf" ?(?<![A-Za-z]){name}(?![A-Za-z]) ?", zh, text)


class Common:
    back = "返回"
    to_menu = "回到菜单"
    next = "继续"
    go_on = "继续"
    quit = "退出"
    no_model = "模型没有响应，再试一次。"
    loading = "正在加载模型……"
    tuning = "模型评测（{done}/{total}）"
    tuning_eta = "预计还需 {seconds} 秒"
    tuning_limit = "最多还需 {seconds} 秒"
    tuning_wait = "正在评测当前方案……"
    goodbye = "再见。"
    you_said = "你说：{text}"
    key_names = {"enter": "回车", "space": "空格", "back": "退格", "tab": "Tab", "esc": "Esc",
                 "down": "↓", "up": "↑"}
    move = "选择"
    ok = "确定"
    cancel = "取消"
    again = "再听"


class Input:
    switch_ime = "请切换到英文输入法再按键"
    listening = "正在听，说完按回车"
    faint = "录到的声音太轻或太短，请靠近麦克风再说一次。"
    not_heard = "录到了声音，但没识别出内容，请再说一次。"
    noisy = "（周围有点吵，可能听错）"
    longest = "一次最多录 {n} 秒，已停止录音，先按听到的来。"
    no_microphone = "录音没有启动。请检查：系统设置 → 隐私与安全性 → 麦克风。"


class Menu:
    title = "Taotao"
    microphone = "练口语时要听你说的英语；录音只在内存里，不存盘。"
    welcome = "欢迎"
    hello = "Hi, I'm {name}."
    first_run = "我是 {name}，陪你练英语。先选一本词书。"
    study = "学习"
    test = "巩固"
    translate = "翻译"
    deck_line = "{deck} · 已学 {learned}/{total} · {left}"
    days_left = "约 {days} 天学完"
    deck_finished = "已学完"
    chat = "聊天"
    articles = "文章"
    settings = "设置"
    stats = "统计"
    voice = "本次出声"
    spoken = "今天开口 {n} 句"
    start = "开始"
    switch = "切换"
    on, off = "开", "关"
    quit = "退出"
    quit_ask = "要退出吗？"
    new = "新词 {n}"
    review = "复习 {n}"
    tests = "待巩固 {n}"
    to_say = "待说 {n}"
    all_done = "今天的已学完"
    translated = "今天练了 {n} 句"
    chatted = "今天聊了 {n} 句"
    day_done = "今天的计划都完成了"
    next_step = "下一步：{step}"
    next_note = "（{note}）"
    joiner = "，"



class App:
    """Wording only the desktop app uses; the rest is shared with the terminal."""
    home = "今日"
    webview_missing = "桌面版需要 Microsoft Edge WebView2 Runtime，请安装后重新打开淘淘。"
    date = "{month}月{day}日"
    go_on = "继续{step}"
    left = {"study": "还剩 {n} 个", "test": "还剩 {n} 个", "translate": "还剩 {n} 句", "chat": "还剩 {n} 句"}
    deck_left = "已学 {learned} / {total} · {left}"
    play = "再听"
    read = "朗读"
    to_today = "回今日"
    talk = "按住说话"
    preparing = "正在准备麦克风…"
    recognizing = "正在识别…"
    thinking = "正在思考…"
    listening = "正在听"
    to_typing = "打字"
    to_voice = "说话"
    type_here = "打字"
    current = "当前"
    fold = "收起"
    nudge = "来学 {n} 个新词？"
    nudge_step = "该{step}了"
    greetings = {"morning": ("Morning! {name} here. Quick one?", "早！我是 {name}，来一题？"),
                 "quick": ("Quick one?", "来一题？"),
                 "evening": ("One before you go?", "走之前来一题？"),
                 "go_on": ("Got two minutes?", "有两分钟吗？接着学吧"),
                 "chat": ("How's your day going?", "今天过得怎么样？聊两句？"),
                 "more": ("Nice work today. A few more?", "今天不错，再学几个？")}
    quiz_right = "答对了"
    quiz_wrong = "是「{zh}」"
    quiz_again = "再来一题"
    quiz_go = "好"
    soon = "{n} 秒后自动开始"


class Tray:
    """The cat in the menu bar."""
    left = "今天还剩 {n} 个新词"
    done = "今天都做完了"
    show = "显示 {name}"
    hide = "隐藏 {name}"
    today = "继续今天"
    pause = "暂停 1 小时"
    paused = "结束暂停"
    minutes = "每 {n} 分钟"


class Settings:
    title = "设置"
    groups = {"study": "学习", "sound": "声音", "chat": "聊天", "look": "外观", "pet": "小猫",
              "data": "数据和模型"}
    deck = "词书"
    deck_current = "← 当前"
    per_day = "每日新词"
    per_day_value = "{n} 个"
    speed = "语速"
    correct = "聊天纠错"
    level_row = "难度"
    correct_row = "纠错"
    own = "自定"
    own_value = "自定 {n}"
    change = "修改"
    per_day_pick = "每日新词"
    per_day_option = "{n} 个"
    per_day_own = "自定义"
    per_day_ask = "每天几个新词（1-{most}）："
    per_day_range = "每天几个新词（1-{most}）"
    speeds = {"slow": "慢", "normal": "正常", "fast": "快", "auto": "自动"}
    chat_level = "聊天难度"
    chat_levels = {"beginner": "简单", "intermediate": "适中", "advanced": "自然"}
    timings = {"end": "聊完", "now": "当场", "off": "关"}
    llm = "对话模型"
    asr = "语音识别"
    acceleration = "推理加速"
    mode = "加速模式"
    automatic = "自动（推荐）"
    auto_running = "自动 · {backend}"
    current_device = "当前设备"
    device_memory = "{name}（{size} MiB）"
    last_scan = "上次检测"
    recommended = "测速推荐"
    text_plan = "文字评测"
    speech_plan = "仅识别评测"
    voice_plan = "语音交互评测"
    voice_allocation = "对话 {llm} / 识别 {asr}"
    scan = "重新检测"
    scan_detail = "评测文字、语音及同时运行的设备组合。自动模式采用实测结果，手动选择保持不变。"
    scanning = "正在检测可用设备…"
    measuring = "正在测试 {backend}…"
    scan_failed = "检测或切换失败，请稍后再试。"
    scan_busy = "检测需要重启模型。当前任务结束后，按钮会自动启用。"
    scan_wait = "等待模型就绪…"
    scan_ready = "检测完成"
    no_local = "仅适用于本地模型。指定设备的模型沿用配置文件。"
    remote_model = "外部服务"
    fixed_device = "指定 · {device}"
    inactive = "未启动"
    fallback = "所选后端不可用，已尝试其他可用设备。"
    builtin_llm = "内置 Qwen3.5 4B"
    builtin_asr = "内置 Qwen3-ASR 1.7B"
    voice = "出声练习"
    memory = "它记得的事"
    voice_ask = "平时练习时方便出声吗"
    voices = {False: "方便", True: "不方便"}
    voice_states = {False: "开", True: "关"}
    remind = "小猫考你"
    reminds = {30: "偶尔", 10: "常常", 0: "关"}
    remind_range = "隔几分钟考一题（1-{most}）"
    coat = "小猫"
    coats = {"black": "黑猫", "white": "白猫", "auto": "自动"}
    theme = "卡片"
    themes = {"auto": "跟随系统", "light": "浅色", "dark": "深色"}
    pet_size = "大小"
    pet_sizes = {"small": "小", "medium": "中", "large": "大"}
    pet_name = "名字"
    pet_name_rule = "英文名字，最多 {most} 个字母"
    liveliness = "活跃程度"
    lively = {"calm": "安静", "normal": "正常", "lively": "活泼"}
    shown = "显示小猫"
    login = "开机时出现"
    login_not_ready = "安装后可用"
    login_failed = "没有改成：{error}"
    dock = "在 Dock 显示"


class Backups:
    title = "备份学习记录"
    make = "现在备份"
    how = "换电脑时，把 {folder} 整个拷过去就能恢复。"
    earlier = "恢复到"
    row = "{at:%Y-%m-%d %H:%M}"
    learned = "学过 {n} 个"
    made = "已备份。"
    ask = "恢复到 {at:%Y-%m-%d %H:%M} 的记录？现在的会先备份。"
    restore = "恢复"
    restored = "已恢复。"
    failed = "没有成功，现在的记录没有变：{error}"


class About:
    title = "关于"
    version = "版本 {version}"
    update = "检查更新"
    github = "GitHub"
    version_help = "显示版本"


class Uninstall:
    title = "卸载"
    ask = "删掉程序和模型。"
    forget = "同时删除学习记录和备份"
    forgotten = "删了不能恢复。"
    kept = "学习记录会先备份到 {folder}。"
    failed = "没有卸载：{error}"
    from_source = "这是从源码运行的，没有安装。"
    confirm = "输入 y 卸载："
    done = "已卸载。"
    help = "卸载，学习记录和备份一起删"
    keep_help = "卸载时留一份学习记录的备份"


class Fetching:
    title = "下载模型"
    ask = "第一次使用要先下载模型（{size} GB）。"
    start = "开始下载"
    going = "{have} / {total} GB"
    failed = "下载中断了，已下载的会保留。"
    again = "接着下载"


class Articles:
    title = "文章"
    none = "粘贴一篇中文或英文文章，逐段翻译，对照着读。"
    open = "打开"
    paste = "粘贴新文章"
    paste_how = "中文或英文都行，用空行分段。"
    title_only = "首段仅作标题，不翻译（{n} 字符以内）"
    pasted = "《{title}》 · {lang} · {n} 段 · {size}"
    langs = {"en": "英文", "zh": "中文"}
    sizes = {"en": "{n} 词", "zh": "{n} 字"}
    save = "保存"
    cancel = "取消"
    nothing = "没有读到文字。"
    partly = "已译 {done}/{total}"
    machine = "{direction} · 机器翻译 · {view}"
    directions = {"en": "英→中", "zh": "中→英"}
    views = {"both": "对照", "en": "英文", "zh": "中文"}
    translating = "正在翻译 …"
    untranslated = "（还没翻译）"
    failed = "这一段没有翻译成功。"
    next_page = "下一页"
    prev_page = "上一页"
    view = "换看法"
    read = "朗读本页"
    go_on = "接着翻"
    retranslate = "重译"
    rename = "改标题"
    delete = "删除"
    rename_ask = "新标题："
    delete_ask = "删除《{title}》？原文和译文都会删掉。"
    deleted = "已删除。"
    look_up = "查词"
    look_up_ask = "查文章里的哪个词："
    not_found = "词典里没有「{word}」。"
    add_word = "加入学习"
    studied = {"addable": "", "waiting": "已加入", "studying": "已经在学"}
    close = "关闭"


class Drill:
    one = "单独练习"
    try_again = "一会儿再来一次"
    meaning = "{en} = {zh}"
    mix_up = "别和 {en}（{zh}）混了"
    test = "巩固"
    nothing_to_test = "现在没有要巩固的。先学几个吧。"
    tested = "这一轮巩固完了。"


class Translate:
    title = "翻译"
    direction = "翻译方向"
    directions = {"en": "中译英", "zh": "英译中"}
    switch = "换成{direction}"
    judging = "正在判分…"
    speak_en = "说英文"
    speak_zh = "说中文"
    type = "打字"
    typing = "你的翻译："
    right = "对了"
    meaning_right = "意思对"
    better = "更好：{text}"
    wrong = "意思不对"
    reference = "参考：{text}"
    unjudged = "模型没有响应，没有判分。"
    nothing = "还没有可以翻译的句子。先学几个吧。"
    result = "翻译了 {done} 句，意思对 {right} 句。"


class Done:
    title = "学完了"
    learned = "今天学了 {n} 个新的。"
    deck_done = "这本词书的新词都学过了，可以在设置里换一本。"
    more = "再学 {n} 个"


class Exercises:
    study = "学习"
    study_review = "复习"
    show_meaning = "翻面"
    knew = "认识"
    unsure = "模糊"
    forgot = "忘了"
    report = "内容有错"
    too_easy = "太简单"
    too_easy_note = "跳过，以后不再出现"
    choose = "选意思"
    pick = "选这个"
    order = "拼句子"
    order_how = "按顺序选词"
    first_letter = "首字母"
    hint = "提示"
    fill = "填空"
    fill_review = "复习：写出英文"
    letters = "字母"
    type_it = "直接打"
    hint_one = "提示"
    say = "复习：说出来"
    say_learn = "说出来"
    speak = "说英文"
    show_answer = "看答案"
    unjudged = "模型没有响应，没有判分。"
    right = "对了"
    also_right = "也可以。参考说法：{answer}"
    not_heard = "没听到：{words}"
    misheard = "听错了"
    mine_ok = "这样也对"
    word_joiner = ", "


class Chat:
    title = "聊天"
    topic = "这次聊：{slot} {value}{date}"
    practise = "这次多练：{kind}"
    talk = "说话"
    type = "打字"
    hint = "提示"
    translate = "中文"
    again = "再听"
    undo = "听错了"
    end = "结束"
    typing = "打字：  "
    you = "你：    {text}"
    pet = "{name}："
    stop = "要结束聊天吗？"
    stop_yes = "结束"
    stop_no = "继续聊"
    could_say = "可以说：{zh}"
    opening = "开头：  {words} ..."
    better = "更好的说法：{text}"
    nothing_to_undo = "还没有可以撤回的话。"
    undone = "已撤回“{text}”，再说一次吧。它问的是："
    targets = "这次试着用上："
    target = "· {en}"
    target_used = "✓ 用上了：{en}"


class Memory:
    title = "它记得关于你的事"
    row = "记得 {n} 件"
    slots = {"job": "工作", "city": "住在", "family": "家人", "hobby": "喜欢", "goal": "目标", "event": "事件"}
    kinds = {"tense": "时态", "agreement": "主谓一致", "plural": "单复数", "article": "冠词", "verb_form": "动词形式",
             "preposition": "介词", "word_choice": "用词", "word_order": "语序", "other": "其他"}
    fact = "{slot}：{value}{date}"
    on = "（{date}）"
    since = "第一次提到 {since}，共 {times} 次"
    none = "还没有。聊天时说到自己的事，它会记下来。"
    how = "只记你自己说过的话，录音不保存。"
    waiting = "等你确认"
    mistakes = "最近 30 天常犯的错：{list}"
    mistake = "{kind} {n} 次"
    forget = "忘掉"
    confirm = "确认改动"
    forget_ask = "忘掉「{value}」？以后再提到也不会记。"
    learned = "我记住了：{list}"
    joiner = "；"
    list_joiner = "，"
    replace_ask = "{slot}现在是「{new}」，不再是「{old}」了吗？"
    end_ask = "「{old}」已经不是这样了吗？"
    yes = "是"
    no = "不是"
    skip = "以后再说"


class Summary:
    title = "总结"
    working = "正在看你说过的话…"
    count = "你说了 {n} 次。"
    no_errors = "没发现明显的语法错误。"
    heard = "我听到：{text}"
    typed = "你写的：{text}"
    better = "建议：  {text}"
    reason = "原因：  {text}"
    zh = "中文：  {text}"
    no_reason = "（解释没有生成）"
    add = "加入复习"
    misheard = "听错了"
    fine = "不用改"
    added = "已加入复习。"
    exists = "这句已经在复习里了。"
    more = "另外还有 {n} 处。"
    targets = "目标短语用上了 {used}/{total} 个。"


class Stats:
    title = "学习统计"
    plain = "学过的 {n} 个里，{strong} 个记牢了，{fading} 个快忘了。"
    plain_steady = "学过的 {n} 个里，{strong} 个记牢了，没有快忘的。"
    plain_none = "还没开始学。学几个再来看。"
    today = "今天"
    plan = "复习 {due}   新学 {new}   约 {minutes} 分钟"
    all_done = "今天的都做完了"
    streak = "连续 {n} 天"
    deck = "词书"
    deck_progress = "{deck}  已学 {learned} / {total}"
    days_left = "按每天 {per_day} 个，约 {days} 天学完"
    deck_finished = "这本词书学完了"
    memory = "记忆"
    strong = "牢固 {n}"
    learning = "在学 {n}"
    fading = "快忘 {n}"
    weak = "难点 {n}"
    week = "最近 7 天"
    rate = "记住率 {rate:.0%}（目标 {target:.0%}）"
    counts = "隔天复习 {graded} 次，记住 {recalled} 次"
    spent = "共 {minutes} 分钟"
    too_few = "（满 {n} 次再算记住率）"
    forgotten = "最容易忘"
    misses = "忘 {n} 次"
    mixed = "常和 {en} 混"
    legend = "牢固：21 天后仍有九成把握。快忘：该复习了。难点：忘过 {n} 次以上。"
    details = "看详情"
    too_easy = "太简单的词 {n} 个"
    open = "打开"
    too_easy_title = "太简单的词"
    too_easy_how = "找回的词会重新当新词学。"
    bring_back = "找回"


class Detail:
    title = "详情"
    skills = {"recall_zh": "英→中 认出意思", "recall_en": "中→英 写出英文", "say": "说出来"}
    confused = "容易和 {en}（{zh}）混，{n} 次"
    skill = "{name}   忘过 {lapses} 次   下次 {due:%m-%d %H:%M}"
    chance = "{days}天 {chance:.0%}"
    legend = "曲线：如果从现在起不复习，几天后还记得的把握。✓ 对  ~ 勉强  ✗ 忘了"
    practise = "现在练一下"


class Tech:
    title = "技术数据"
    voice = "语音（{name}）：{n} 次，你标记听错 {wrong} 次（{rate:.0%}）"
    voices = {"chat": "聊天", "drill": "练习里说", "translate": "翻译里说"}
    latency = "说完到开口：中位数 {median:.1f} 秒，最慢 {slowest:.1f} 秒（未计系统语音启动的约 0.5 秒）"
    votes = "纠错 {n} 条：有用 {useful:.0%}，听错 {misheard:.0%}，不用改 {unneeded:.0%}"
    overruled = "判分（{name}）：{n} 次，你推翻 {overruled} 次（{rate:.0%}，其中听错 {misheard} 次）"
    exercise = "{name}：{n} 次，平均 {seconds:.1f} 秒"
    clean = "，一次做对 {rate:.0%}"
    call = "模型 {task}：{n} 次，未成功 {failed} 次，中位数 {seconds:.1f} 秒"
    names = {"flash": "看", "choose": "选", "order": "拼", "fill": "填", "say": "说", "translate": "翻译",
             "chat": "聊天里用上"}


class Review:
    title = "审核"
    joiner = "；"
    note = "提示：{text}"
    accept = "通过"
    edit = "编辑"
    write_note = "写提示"
    reject = "不要这个词"
    skip = "跳过"
    left = "还有 {n} 条待审"
    not_saved = "没有保存：{error}"
    ask_note = "提示（回车留空）："
    done = "已审 {reviewed} / {total}"


class Errors:
    typed_only = "Linux 上只有终端版，请运行 ./taotao"
    no_library = "缺少词库 data/content.db，请先运行：./setup"
    newer_db = "data/user.db 是新版本写的，这个版本不能打开。请更新软件；学习记录没有改动。"
    no_models = "缺少模型文件：\n{files}\n自己配置的模型请检查 config.toml；去掉配置再打开，会下载内置模型。"
    bad_config = "config.toml 有问题：{problem}\n写法见 config.example.toml。"
    leaves_computer = "注意：{what}会发送到 {host}，不在本机处理。"
    sent_voice = "你的语音"
    sent_text = "对话、答案、粘贴的文章，以及它记得的关于你的事"
    mute = "不朗读，只显示文字"
    tech = "只显示技术数据：识别和延迟、纠错投票、各题用时"
    app = "打开桌面窗口，不在终端里练"
