# 词典格式

`dictionary/` 是词库唯一的来源，提交到 git。App 用的 `data/content.db` 由它生成。

```
dictionary/
  words/<首字母>.jsonl   每个词只存一次，一行一个，放在首字母对应的文件里，按字母排序
  decks/<词书>.txt       一本词书的全部单词，一行一个，写法和词条的 en 一致；最常用的在前
  decks.json             每本词书的 id、名称、分组和说明，顺序就是菜单里的顺序
  meta.json              版本和格式号
  LICENSE.md、licenses/  来源、许可和署名
```

词书收哪些词和词本身的内容分开存：从词书里去掉一个词只改列表里的一行，词条永远不会在文件之间移动。工具写回时保持排序，所以每次改动的 diff 都很小。

## 词条

```json
{"id": "w:surgeon", "kind": "word", "en": "surgeon", "pos": ["noun"], "forms": ["surgeons"],
 "function": false, "rank": 3996, "ipa": "/ˈsɝdʒən/", "zh": "外科医生",
 "senses": [{"pos": "n.", "zh": ["外科医生", "军医"]}],
 "sentences": [{"en": "Her brother wants to become a surgeon.", "zh": "她哥哥想成为一名外科医生。", "gap": "surgeon"}],
 "note": "", "status": "draft"}
```

| 字段 | 含义 |
|---|---|
| `id` | 稳定的编号（如 `w:surgeon`），学习记录靠它对应，永远不改 |
| `kind` | 目前都是 `word` |
| `en`、`pos`、`ipa` | 英文、词性、音标 |
| `forms` | 屈折变化和其他拼写；聊天靠它认出任何词形 |
| `zh` | 卡片上显示的释义 |
| `senses` | 按词性分的释义，每条是一组中文词 |
| `sentences` | 例句，按顺序练；`gap` 是 `en` 里要填的那部分，必须原样出现在句子里 |
| `tatoeba` | 只有 Tatoeba 来的例句才有：英文和中文的句子编号，用于署名；中文是项目自己翻译的就只有一个编号。改写了英文的例句要去掉它 |
| `function` | 语法功能词：基础的不进词书，值得学的连接词（despite、albeit）可以进 |
| `rank` | 常用排名，1 最常用（wordfreq） |
| `note` | 备注 |
| `status` | `draft` 草稿、`confirmed` 人工确认、`rejected` 删除（不进词库） |

## 校验和审校

格式就是所有写词典的人和工具都要遵守的约定，由 `scripts/content/check.py` 定义：每个字段的类型，不允许多余字段，`gap` 必须在句子里，每个词在对应首字母的文件里且顺序正确，词和 id 都不重复，`decks.json` 里的每本词书都有列表，列表的每一行都对应一个未删除的词。问题按 `路径:行号: 问题` 报告；只要还有问题，`build.py` 就不生成词库。

`review.py` 逐个显示草稿词（最常用的先出，`--deck` 只看某本词书）：确认、用 `$EDITOR` 修改（保存时立即校验）、写备注，或删除。

## 第 1 版

共 21,044 个词（6 个已删除）；词库里的每个词都有释义、音标和至少一条例句，目前全部是草稿。来源和许可见 [dictionary/LICENSE.md](../dictionary/LICENSE.md)。
