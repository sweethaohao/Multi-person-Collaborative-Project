# 王喆楷｜A4 答案合成与引用校验个人报告

- 姓名：王喆楷
- GitHub 账号：`wzk-12138`
- 负责范围：A4 答案合成与引用校验 Agent、确定性 Skill 工具包、测试与展示示例
- 报告日期：2026-12-31

## 一、负责内容与设计

A4 接收 `Plan`、有效证据 `tuple[Evidence, ...]` 和调用方注入的 `model`，输出不可变的 `tuple[Claim, ...]`。每个 `Claim.text` 只包含一句结论，`Claim.refs` 只保存本次有效证据中的真实编号。

主要设计：

1. **选择式合成，避免模型改写。** 提示词把证据拆成 `S1`、`S2`……的完整原子句，模型只需返回 `{"selected":["S1",...]}`。程序按编号取回原始句子、生成结论并绑定真实引用，不要求模型抄写或改写原文。
2. **旧式候选保守核验。** 兼容 `claims` 文本候选：候选句必须与某条有效证据的完整原句一致；程序忽略模型自报引用并重新绑定实际出处。篡改数字、增加或删去否定、省略条件、无依据推断均整句丢弃。
3. **确定性 Skill。** 响应解析、句界切分、原句归属、引用去重、同版冲突检测和带引用展示均为可独立测试的纯规则逻辑，不依赖真实模型即可运行测试。
4. **同版冲突保留双方出处。** 在同一课程、学期、来源和版本的证据中识别权重、日期时间、考试形式及少量许可/否定对立；范围内即使模型只选一边，也保留全部对立方和真实引用，并提示「以老师课堂通知为准」。
5. **严格失败语义。** 无有效证据或非查询意图不调用模型；模型调用异常原样上抛；无效输出、空选择或全部结论被剔除时返回空元组 `()`。

### 答辩四类场景中的 A4 职责

| 场景 | A4 行为 | 可讲清的测试/边界 |
| --- | --- | --- |
| 混合问题「期末怎么算分，复习哪几页」 | 接收规则与课件两类有效证据；模型分别选择占比句与复习页码句时，输出两条 `Claim` 并绑定各自真实引用 | `test_supported_claim_is_rebound_to_real_evidence`、`test_multi_sentence_evidence_is_split_and_deduplicated`、`test_prompt_lists_stable_sentence_ids_for_model_selection`；真实小模型的漏选问题见第六节 |
| 个人成绩类问题 | `Plan.intent` 不是 `lookup` 时直接返回 `()`，不读取个人成绩证据、不调用模型 | `test_no_model_call_for_other_intent_empty_plan_or_empty_evidence` |
| 无资料/全部候选失效 | 无可用证据直接返回 `()`；有证据但模型未选中有效句、候选全被剔除且无范围内冲突时返回 `()`，不补写答案 | `test_no_valid_candidate_returns_empty_tuple`、`test_malformed_model_replies_yield_empty_tuple_without_exception`、`test_selector_ignores_unknown_ids_and_deduplicates_choices` |
| 同版口径冲突 | 同一课程/学期/来源/版本的权重、日期时间或考试形式矛盾，保留双方或全部原文及真实引用，提示「以老师课堂通知为准」 | `test_same_version_numeric_conflict_keeps_both_refs_even_if_model_picks_one`、`test_three_way_conflict_keeps_every_side`、`test_conflict_notice_strips_terminal_punctuation_inside_trailing_quote` |

## 二、实现文件与代码证据

| 文件 | 本人负责内容 | 仓库证据 |
| --- | --- | --- |
| `assistant/answer/agent.py` | A4 入口 `run(plan, evidence, *, model)`；证据筛选、提示词调用与异常上抛 | https://github.com/sweethaohao/Multi-person-Collaborative-Project/blob/main/assistant/answer/agent.py |
| `assistant/answer/skills.py` | 提示词、选择式/旧式响应解析、逐句核验、真实引用重绑、同版冲突、引用展示 | https://github.com/sweethaohao/Multi-person-Collaborative-Project/blob/main/assistant/answer/skills.py |
| `assistant/answer/demo.py` | 三组合成展示：带引用回答、同版冲突、全部失效 | https://github.com/sweethaohao/Multi-person-Collaborative-Project/blob/main/assistant/answer/demo.py |
| `assistant/answer/README.md` | A4 接口、输出协议、复现步骤、失败样例、已知边界 | https://github.com/sweethaohao/Multi-person-Collaborative-Project/blob/main/assistant/answer/README.md |
| `tests/test_answer.py` | 67 项固定模型响应测试，覆盖核验、协议边界、冲突、展示与演示 | https://github.com/sweethaohao/Multi-person-Collaborative-Project/blob/main/tests/test_answer.py |

提交与合并证据：

- 功能提交：`46f711dcb98486f968136aa293cbc0d754a22242`，作者 `wzk-12138`，提交信息 `feat(answer): 实现可核验的答案合成与引用校验`。
- 原 PR：[PR #7](https://github.com/sweethaohao/Multi-person-Collaborative-Project/pull/7)，已合并进主线。
- 本次教师反馈补充：增加个人实测报告与 README 实测结果，形成后续迭代提交。

## 三、测试覆盖

A4 的 67 项测试按类别分布如下：

| 测试类 | 数量 | 覆盖重点 |
| --- | ---: | --- |
| `AnswerVerificationTests` | 4 | 支持原句保留、虚假编号重绑、篡改数字丢弃、全部失效返回空 |
| `ProtocolAndBoundaryTests` | 22 | 选择式/旧式协议、异常上抛、无关 JSON 与畸形草稿、范围与元数据校验、句界与缩写、展示输入安全 |
| `ConflictTests` | 38 | 权重同版冲突、模型只选一边仍保留双方、引用去重、中文数字与同义词、日期时间、考试模式、主题与精确维度匹配、引号与括号边界、误报负例 |
| `PresentationTests` | 2 | 句后引用、原文回列、空结果显示 |
| `DemoTests` | 1 | 离线示例子进程真实运行，核对三个场景输出 |
| **合计** | **67** | |

## 四、测试运行结果

运行日期：2026-12-31。项目最新主线基于 `cdc31ae094b73c32796781733e976dc243451398`，本机 Windows，测试使用合成资料，无需密钥。

### 1. 全量测试

```powershell
python -B -X utf8 -m unittest discover -s tests -q
```

实测结果：

```text
Ran 145 tests in 0.720s

OK
```

**通过 145 项，失败 0 项，错误 0 项，跳过 0 项。** 包含 A4 67 项以及主线其他已有测试 78 项。部分既有测试会创建临时目录，因此运行环境需允许写入系统临时目录。

### 2. A4 在项目目标 Python 版本上复跑

使用 Python 3.12.14：

```powershell
python -B -X utf8 -m unittest discover -s tests -p test_answer.py -q
```

实测结果：

```text
Ran 67 tests in 0.199s

OK
```

**通过 67 项，失败 0 项，错误 0 项，跳过 0 项。**

### 3. 离线展示示例

```powershell
python -B -X utf8 -m assistant.answer.demo
```

实测退出码 `0`，输出 24 行，三个场景全部正常：

1. 混合问题返回期末占比 40% 与复习第 12 页，句后带真实引用并回列原文。
2. 同版权重 40%/50% 冲突同时列出双方原文和引用，并提示「以老师课堂通知为准」。
3. 全部结论失效时 `run(...) = ()`，展示层给出未查到提示，不补写结论。

### 4. 远端持续集成

原功能 PR 的 GitHub Actions `push` 与 `pull_request` 两条 Python tests 工作流均成功。本次报告补充提交后以新 PR 的 CI 结果为准。

## 五、模型不可用时的降级方式

A4 不自行切换模型服务，也不把服务故障伪装成“资料未命中”：

| 情形 | A4 行为 | 上层/用户可见结果 |
| --- | --- | --- |
| 非 `lookup` 意图、来源为空或无可用证据 | 直接返回 `()`，不调用模型 | 按无结果处理，不消耗模型调用 |
| 模型调用抛异常、连接失败、超时或缺少密钥 | 异常原样上抛，不捕获吞掉、不自动重试其他服务 | 上层统一返回服务暂不可用；可稍后重试或使用不依赖模型的原文检索 |
| 模型正常返回但为空、非 JSON、字段错误或编号全部无效 | 忽略无效候选；无有效结论且无范围内冲突时返回 `()` | 上层提示未查到，不编造答案 |
| 模型响应部分有效、部分无效 | 逐句保留有效原句，丢弃无效候选 | 只展示通过核验的结论及真实引用 |
| 模型只选中同版冲突的一边 | 范围内确定性检测补全对立方及全部引用 | 展示双方出处与「以老师课堂通知为准」 |

因此，服务不可用与“检索/合成未命中”在 A4 边界上明确区分：前者通过异常交给上层降级为服务不可用，后者返回空元组。

## 六、真实模型验证记录

为补充真实模型效果证据，2026-12-31 在本机 Ollama 0.40.25 上使用已安装的 `qwen3.5:0.8b`、`qwen3.5:0.8b-opt`，通过 A4 公开入口注入真实模型回答，对 3 个合成场景各运行 2 次，共 12 次实际推理。未配置 DeepSeek 密钥与模型名，未执行云端推理；默认候选 `qwen3.5:9b` 本机未安装。

| 场景 | 实际结果 |
| --- | --- |
| 输出格式 | 12/12 次严格返回合法的 `{"selected":[字符串编号...]}`；单次约 0.61–6.38 秒 |
| 同版权重冲突 | 4/4 次正确输出双方引用与「以老师课堂通知为准」；模型有的只选一边，确定性冲突规则补全另一方 |
| 混合问题（期望选中占比句与复习页码句） | 0/4 次完全正确：`qwen3.5:0.8b` 两次只选占比句；`qwen3.5:0.8b-opt` 一次只选占比句，一次把无关作业句也选中 |
| 无关资料（关键词为「比重」，证据仅为作业次数） | 4/4 次模型错误选择了无关句 `S1`，A4 只能保证该句有原文依据，无法把已选中的无关句判成不相关 |

结论：选择式协议格式稳定，同版冲突的确定性补全有效；但 0.8B 小模型的选句准确率不足，不适合单独用于正式演示。生产演示应使用更强的真实模型并重复评估，不能把“输出有原文依据”等同于“内容一定回答了问题”。

## 七、复现步骤与失败样例

在仓库根目录运行：

```powershell
python -B -X utf8 -m unittest discover -s tests -p test_answer.py -v
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 -m assistant.answer.demo
```

完整协议、失败样例表和已知边界见 `assistant/answer/README.md`。典型失败样例：

- 模型把原文 `40%` 改成 `60%` 并引用真实编号：整句丢弃；只有此类结论时返回 `()`。
- 模型给出原文没有的推断、删改否定或省略限定条件：整句丢弃，不用常识补全。
- 同版两条权重相差 `40%/50%`：保留双方原句和引用，提示以老师课堂通知为准。
- 前置无关 JSON、带尾逗号的草稿或畸形候选行：跳过噪声或畸形容器，不把草稿内部片段冒充答案。
- 模型抛出异常：异常上抛，不伪装成“未查到”。

## 八、当前不足与后续改进

1. 冲突规则是高精度有限规则，不是通用语义推理；地点、场次、跨来源口径和未列入措辞可能漏报。
2. 真实模型验证只覆盖本机两个小参数候选；正式演示需用更强模型或配置云端模型复测混合问题与无关资料场景。
3. 后续可继续优化模型选择提示与少样本示例，但不得放宽原文核验和真实引用绑定。
