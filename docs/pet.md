# 小猫的姿势和动作

小猫什么时候做什么。它在页面上的位置和用处见 [product.md](product.md)，代码在 [`cat.js`](../pet/desktop/web/cat.js)。

## 姿势图

每个姿势一张图，在 [`pet/desktop/web/cat/poses/`](../pet/desktop/web/cat/poses/) 中。每张是 192 × 192 的透明 PNG，站姿和趴姿共用一条地面基线。头下方保留连续的脖颈和胸口轮廓；前腿从肩下起笔，伸爪时爪尖留在鼻尖后方，抬爪时屈在胸下。这样缩到桌角大小，下颚和前腿之间也不会拼成张嘴的轮廓。走路两帧的眼睛和脚底对齐；退步时后腿接住重心，前爪贴球，拉完才离开球收回胸下。转身时脸经过接近正面的姿势，前脚在地面交替。

## 动作

表里的姿势名省略了 `cat-` 前缀和 `.png` 后缀。系统开启「减少动态效果」时没有自发小动作，直接切换状态姿势，今天做完后收起就睡着。

| 场景 | 姿势顺序 |
| --- | --- |
| 球 | 一直在小猫身边，单独使用 [`ball.png`](../pet/desktop/web/cat/props/ball.png)（画布 32 × 32）：平时在脸和前爪前面，留一点空隙，免得和下巴、前腿连成一张嘴。球只在被碰到时动：爪子碰到的那一刻才飞出去、弹两下，被推着走时和猫同速，其余时间停在原地 |
| 身体 | 高兴时蹦，扑球前扭屁股，拍球时前冲。走路用两张步态交替，身体轻轻颠动，转身用同一张图左右翻转 |
| 作息 | 收起后一轮一轮地过：玩两三样 → 静一会儿（张望、坐着看球或原地发呆）→ 睡一大觉 → 睡醒伸懒腰。每次启动后的前两次玩球依次是扑球后退着带回、把球抛到身后再追。玩法开始时才算轮到，轮完一遍才重复，两个动作之间隔 6–12 秒。平时每觉约 2–4 分钟；今天做完后每轮只玩一样，每觉约 5–8 分钟。每次收起后先把全套做一遍：五种玩法和三种安静的动作各一次，一个接一个，约 45 秒，再睡；今天做完了也一样（活跃程度选「安静」时不做）。做到一半被点开或出题打断的，下次补上 |
| 醒着的空当 | 停在 `alert`，轻轻呼吸（Mac 用 CSS 动画，Windows 降低刷新频率，隐藏后两端都暂停呼吸和玩耍计时），每 2.5–5 秒眨眼（`rest-blink`）、抖一下或拨一下球 |
| 追球 | 扑球（`thinking` 扭屁股 → `strike` 拍出去 → `recover`）→ 跑过去（`walk-a` 和 `walk-b` 交替）→ 把球抛过头顶（`half-lift`）→ 经过 `pivot` 转身带回来 → 再抛回前面，转身庆祝（`pivot` → `pleased`） |
| 带回来 | 球打远了都走过去带回原位。抛过头顶只属于追球；扑球和轻推用爪子搭住球往后退着拨（`strike` → `back-step` → `back-release`）。每下最多 9 px，猫后退与球滚动共用 240 ms，收爪时球停住 |
| 其他玩法 | 轻推一下：`strike` → `recover` → `thinking`，再拨回来；扑到球上：`thinking` → `strike`，球被挤跑 → `recover`，再拨回来 → `pleased`；颠球：`strike` 和 `alert` 交替，最后一下抛得最高，抬头看（`half-lift`）→ `pleased`；轻拍：`strike` 和 `alert` 三次 |
| 球边休息 | 张望：`half-lift` → `recover` → `alert`；原地发呆：`thinking` → `recover`；坐着看球：`wake-half-rise` → `seated` → `wake-half-rise` |
| 鼠标移上来 | 蹦一下，`half-lift` → `pleased` → `recover`；8 秒内只回应一次。玩球时等这轮结束，鼠标还在才回应。睡着时只睁一下眼（`peek` → `settle` → `sleeping`），不会被吵醒 |
| 睡觉 | 从犯困到伏低（`sleepy` → `wake-push-up`），接着收爪、蜷身、睡着（`tuck` → `settle` → `sleeping`）。睡到一半动一下（`settle`）再接着睡 |
| 自己睡醒 | 慢慢起来：`peek` → `wake-push-up` → `wake-half-rise` → `stretch` → `recover` |
| 被叫醒（说话或出题） | 很快起来：`peek` → `wake-push-up` → `wake-half-rise`，再接后面的姿势 |
| 收起时小猫出题 | 等你答时 `thinking`；答对 `strike` → `pleased` → `recover`；答错 `retry` |
| 学习条或面板打开 | `wake-half-rise` → `seated`：坐下来望着卡片（卡片总在它左边）；之后保持姿势。睡着时被点开，直接撑起来坐着看 |
| 录音 | `recover` → `half-lift` → `listening`，录音期间停在最后一张 |
