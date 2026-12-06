# 转写稿后处理：标点恢复 · 口语词删减 · 数字规范 · 热词纠正

会员空间平台「个人 IP 内容助手」的转写后处理模块。输入是 ASR 分段（`raw_text` 保持不变），
输出写入草稿字段 `text`，逐条记录改动（`corrections`），并给出每段的「已自动修改」摘要。
结果一律是草稿，进入复核队列，**不提供直接对外发送的路径**。

- 纯 Python 3.11+，运行期零第三方依赖（PyYAML 仅在读 YAML 配置时用到）
- 127 条 pytest 全绿（`python -m pytest`），含 42 条虚构测试句、逐条断言
- 四类规则各有独立开关，关掉哪一类就只有那一类改动消失（有测试逐类验证）

## 快速开始

```bash
python -m pip install -r requirements-dev.txt
python -m pytest                      # 127 passed
python -m app.cli --demo              # 跑 data/sentences.json 里的 42 条虚构样本
```

`--demo` 的输出形如：

```
[~] S037 项目在2025 年3 月由示例科技有限公司交付。
    已自动修改：标点 1 处、口语词 1 处、数字 2 处、热词 1 处
...
42 段，改动 40 段，待复核 42 段（草稿，不会对外发送）
```

处理自己的分段：

```bash
python -m app.cli --input segments.json --output result.json
```

`segments.json`：

```json
[{"segment_id": "seg-0001", "raw_text": "嗯，项目在二零二五年三月交付", "start_ms": 0, "end_ms": 4200}]
```

## 四条规则的判定口径

| 规则 | 做什么 | 不做什么 |
| --- | --- | --- |
| 标点恢复 | ASCII `, . ? ! : ;` 在中文旁边转全角；合并重复标点；去掉被删词留下的悬空逗号；段末补「。」 | 不改动引号内文字；不猜分句位置；小数点（3.5）不转「。」 |
| 口语词 | 按词表删「嗯 / 呃 / 唉」；「啊 / 那个 / 这个 / 就是说」仅在两侧是停顿或段首段尾时删；「那个那个」这类口吃先坍缩成一份再判断 | 不删作定语的「那个方案」「这个功能」；不改任何时间戳（`start_ms`/`end_ms` 原样带出） |
| 数字规范 | 年份按位读（二零二五 → `2025 年`）；百分之三十 → `30%`；带单位数量（三十二位 → `32 位`）；金额只格式化：三万元 → `3 万元` | 不做任何换算：不把 `3 万元` 展开成 `30000`，不求和、不折算；需要量级运算的「三亿五千万」整段不动；无单位的「第一阶段」「一下」不动 |
| 热词纠正 | 项目级热词表 + 去声调拼音相似度（默认阈值 0.86），把同音误识改成热词（示例科级 → 示例科技、平抬 → 平台） | 已正确的热词不动；`protect` 里的同音词不动；含数字/标点/空格的候选段不动；每次改动都写 `corrections` |

数字金额的边界写死了三条（都有测试）：

1. `三万元` → `3 万元`，输出里不会出现 `30000`；
2. `一百万` → `100 万`（系数格式化，量级单位保留）；
3. `三亿五千万` 这类需要中间量级运算的表述整段保留原文，宁可不改也不猜。

## 配置（全部走环境变量）

部署约定：配置路径与开关只从环境变量读，仓库里不放凭据。

| 环境变量 | 作用 | 默认 |
| --- | --- | --- |
| `PP_CONFIG` | YAML 配置文件路径（模板见 `config/postprocess.example.yaml`） | 用代码内默认值 |
| `PP_RULE_PUNCTUATION` | 标点开关 `on/off` | `on` |
| `PP_RULE_FILLER` | 口语词开关 | `on` |
| `PP_RULE_NUMBER` | 数字开关 | `on` |
| `PP_RULE_HOTWORD` | 热词开关 | `on` |
| `PP_HOTWORD_THRESHOLD` | 拼音相似度阈值 | `0.86` |
| `PP_HOTWORD_WORDS` | 热词表（逗号分隔，覆盖文件） | 见 `config/hotwords.yaml` |
| `PP_HOTWORD_PROTECT` | 保留表（同音但不该改的词） | 空 |
| `PP_FILLER_WORDS` | 口语词表（逗号分隔，覆盖文件） | 见 `config/fillers.yaml` |
| `PP_FILLER_STRIP_PAUSE` | 删词时是否连带删停顿标点 | `on` |

`config/fillers.yaml` 是口语词表（每个词带 `mode`：`always` / `isolated` / `dedupe`），
`config/hotwords.yaml` 是项目热词表与保留表。换客户只改这两个文件，代码不动。

## 在代码里用

```python
from app.config import PostprocessConfig
from app.models import Segment
from app.pipeline import Postprocessor
from app.queue import ReviewQueue

processor = Postprocessor(config=PostprocessConfig.from_env())
result = processor.process_segment(
    Segment("seg-0001", "嗯，项目在二零二五年三月由示例科级有限公司交付", start_ms=0, end_ms=4200)
)
print(result.text)                     # 项目在2025 年3 月由示例科技有限公司交付。
print(result.raw_text)                 # 与输入逐字一致
print(result.summary.label)            # 已自动修改：标点 1 处、口语词 1 处、数字 2 处、热词 1 处
print(result.corrections[0].as_dict()) # {segment_id, before, after, rule, start, end}

queue = ReviewQueue("var/review-queue.jsonl")
item = queue.submit(result)            # status=draft
queue.export(item.item_id)             # 抛 DraftNotApproved：草稿不能直接对外发送
queue.approve(item.item_id, "reviewer-01")   # 复核通过后才允许导出
```

关掉某一类规则：

```python
config = PostprocessConfig.from_env().with_rule("number", False)   # 数字不动，其余照旧
processor = Postprocessor(config=config)
```

## 模块结构

```
app/
  models.py           Segment / Correction / ChangeSummary / SegmentResult（raw_text 冻结）
  config.py           四类规则配置、环境变量与 YAML 装载、开关
  pinyin.py           去声调拼音、音节相似度、加权编辑距离
  rules/punctuation.py 全角化、去重、句末补齐
  rules/fillers.py    词表删减（always/isolated/dedupe）、连带删停顿
  rules/numbers.py    年份、百分比、带单位数量、金额只格式化
  rules/hotwords.py   同音热词纠正 + 保留表 + 阈值
  pipeline.py         规则编排；处理完再比对 raw_text（变了就抛错）
  queue.py            复核队列；草稿无法导出
  cli.py              命令行入口
data/
  sentences.json      42 条虚构测试句（raw_text / expected_text / categories）
  pinyin_lexicon.tsv  26,703 个汉字的去声调拼音表（离线、可复现）
config/               后处理总配置、口语词表、热词表示例
tests/                127 条 pytest
```

`app/data/pinyin_lexicon.tsv` 是一次性从 pypinyin 导出的派生数据（脚本见
`scripts/build_pinyin_lexicon.py`），随包一起交付，所以运行期不需要装 pypinyin，也不会
把待处理文本发到任何外部服务；要扩表就重跑那个脚本。

## 验收对照

| 验收原文 | 实现 | 用例 |
| --- | --- | --- |
| 1. 30 条虚构测试句覆盖 4 类规则，期望输出全部通过（pytest） | `data/sentences.json` 42 条，四类各 ≥6 条，逐条比对 `expected_text` | `tests/test_sentences.py::test_fictional_sentence_matches_expected_output`（42 个参数化用例）、`test_corpus_has_at_least_thirty_sentences`、`test_every_rule_class_is_covered_by_at_least_six_sentences` |
| 2. 处理前后 raw_text 完全一致（断言） | `Segment` 冻结 + 结果里回填原文 + SHA-256 摘要比对；流水线跑完再核一次 | `tests/test_pipeline.py::test_raw_text_is_never_modified`、`test_multiple_changes_still_leave_raw_text_intact`、`test_segment_is_frozen_so_a_rule_cannot_rewrite_raw_text` |
| 3. 热词表含「示例科技」时，同音误识「示例科级」被纠正并写入 corrections | 拼音相似度 1.0 触发替换，写入 `segment_id/before/after/rule` | `tests/test_hotwords.py::test_homophone_misrecognition_is_corrected_and_recorded`、`test_company_suffix_variant_is_corrected_as_a_whole` |
| 4. 关闭某类规则的开关后，该类修改不再发生（有测试） | 四个独立开关，逐类关掉后断言该类改动消失、其余照常 | `tests/test_config_switches.py::test_turning_a_rule_off_suppresses_only_its_own_edits`（4 个参数化用例）、`test_all_rules_off_returns_the_raw_text_for_every_sample`、`tests/test_punctuation.py::test_disabling_punctuation_keeps_raw_text_as_is` 等四类各一条 |

范围里的其余要求也都有落点：`corrections`（含 span）、每段改动摘要（`summary.label`）、
删词不改时间戳（`test_timestamps_are_untouched_by_deletion`）、草稿不得直接外发
（`tests/test_queue.py`）、金额不换算（`test_money_is_formatted_but_never_converted`）。

## 证据

`evidence/tests.txt`：`python -m pytest` 的完整输出与末行（127 passed）。
`evidence/demo.txt`：`python -m app.cli --demo` 的真实输出，含每段摘要。
`evidence/corrections-sample.json`：验收 3 那条分段的完整 `as_dict()`，可直接看到
`before/after/rule` 与 `raw_digest`。

## 已知边界

- 拼音相似度只用于「同音/近音」纠错，不判断语义；真实项目里建议把易混词放进 `protect`，
  或把阈值调到 0.9 以上，并保持结果先进复核队列。
- 标点恢复是规则式（全角化 / 去重 / 句末补齐），不做语义分句；需要更强的断句能力时，
  在 `rules/punctuation.py` 的 `normalize` 前接一个本地标点模型即可，接口不变。
- 数字规则只覆盖年份、百分比、带单位数量；不带单位的数字（编号、章节）一律不动。
- 「三亿五千万」这类表述整段保留，等待人工校对，不做量级运算。
