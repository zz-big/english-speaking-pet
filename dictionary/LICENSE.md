# 词典的来源与许可

代码采用 MIT 许可（见仓库根目录的 `LICENSE`）。词典里项目自己写的释义、例句和整理工作也采用 MIT，
但只限项目享有权利的部分；来自下列来源的内容保留各自的许可和署名。转发词典或用它生成的词库时，
请保留本文件和 `licenses/` 目录；CC BY-SA 来源的改编部分仍按 CC BY-SA 4.0 发布。

## 词书

| 词书 | 依据 | 许可与署名 |
|---|---|---|
| 小学、中考 | 教育部《义务教育英语课程标准（2022 年版）》附录词汇，参考 [kebiao-english](https://github.com/vickysy/kebiao-english) 和 [imfiiish/wordlists](https://github.com/imfiiish/wordlists) 的转录 | 课标归教育部；两个转录项目各自为 MIT（[kebiao](licenses/kebiao.txt)、[wordlists](licenses/wordlists.txt)） |
| 高考 | 教育部《普通高中英语课程标准（2017 年版 2025 年修订）》附录词汇，转录同上 | 同上 |
| 四级、六级 | 《全国大学英语四、六级考试大纲（2016 年修订版）》词汇，转录同上 | 大纲归考试主办方；转录为 MIT |
| 考研、雅思、托福、GRE | 官方样题、开放分级与学术词表、词频，加上 [ECDICT](https://github.com/skywind3000/ECDICT) 的历史考试标注；按项目自己的标准逐词筛选 | ECDICT 为 [MIT](licenses/ecdict.txt) |
| 日常核心词、口语高频、学术、托业、商务 | Browne、Culligan、Phillips 的 [NGSL 系列](https://www.newgeneralservicelist.com/)（NGSL、NGSL-Spoken、NAWL、TSL、BSL） | CC BY-SA 4.0 |
| A1–B2 | 投野由纪夫与东京外国语大学投野研究室，[CEFR-J Wordlist 1.6](https://www.cefr-j.org/download.html) | 注明出处即可自由使用和改编 |
| C1–C2 | Octanove Labs，[Octanove Vocabulary Profile C1/C2 1.0](https://github.com/openlanguageprofiles/olp-en-cefrj) | CC BY-SA 4.0 |
| 全部词汇 | 词典里所有可学的词 | — |

每本词书独立选词，可以互相重叠；更高阶的词书去掉了过于简单的词。

## 单词内容

| 字段 | 来源 | 许可与署名 |
|---|---|---|
| `zh`、`senses` | 项目自己写的释义；或从 [ECDICT](https://github.com/skywind3000/ECDICT) 选取、调整的释义；并用 [Open Dictionary v2.0](https://github.com/ahpxex/open-dictionary)、中文维基词典（经 [Kaikki](https://kaikki.org/)）、[CC-CEDICT](https://cc-cedict.org/) 和 [Chinese Open WordNet](licenses/chinese-open-wordnet.txt) 核对 | ECDICT 为 MIT；Open Dictionary（[说明](licenses/open-dictionary-data.md)）、维基词典、CC-CEDICT 为 CC BY-SA 4.0 |
| `forms`、`pos` | ECDICT，并用 [Open English WordNet](licenses/open-english-wordnet.md) 和 [Princeton WordNet 3.0](licenses/princeton-wordnet-3.0.txt) 核对 | MIT；CC BY 4.0 与 WordNet 许可 |
| `ipa` | [ipa-dict](https://github.com/open-dict-data/ipa-dict) 美音，并用 [CMUdict](licenses/cmudict.txt)、[WikiPron](https://github.com/CUNY-CL/wikipron)（Lee 等，2020）、Open Dictionary 核对或补充 | [MIT](licenses/ipa-dict.txt)；BSD；CC BY-SA 4.0 |
| `rank` | Robyn Speer 的 [wordfreq](https://github.com/rspeer/wordfreq) 英语词频 | CC BY-SA 4.0，上游署名见 [wordfreq-NOTICE](licenses/wordfreq-NOTICE.md) |
| `sentences` | 项目自己写的例句；[Open Dictionary v2.0](https://github.com/ahpxex/open-dictionary) 的例句（来自英文维基词典）；[Tatoeba](https://tatoeba.org/) 的英中句对；少量 Princeton WordNet 3.0 的例句 | 自写为 MIT；Open Dictionary 为 CC BY-SA 4.0；Tatoeba 为 [CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/)；WordNet 为 WordNet 许可 |

Tatoeba 的例句带有 `tatoeba` 字段：`[英文句子编号, 中文句子编号]`，只有一个编号的表示中文是项目自己翻译的。
原句和作者见 `https://tatoeba.org/en/sentences/show/<编号>`。

## 说明

- 词典不包含考试原题、阅读文章、教材练习或商业词典的释义和例句。
- ECDICT 自述其释义来源混杂，它的 MIT 许可不能保证每条上游内容都有授权；项目只采用简短的词义对应，并逐条做了修订。
- 单个英文单词、简短的中文对译和读音属于语言事实，项目不主张对它们的专有权利。
- AI 参与编写的内容仍是草稿，等待人工确认（`scripts/content/review.py`）。
