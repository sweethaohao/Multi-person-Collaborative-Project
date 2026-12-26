# 主管式系统设计

公共类型见 [contracts.py](../assistant/contracts.py)。以下为公共接口约定，业务模块待独立实现。Agent 利用模型和上下文作选择，Skill 提供可重复测试的确定性操作。

## 模型接入

由 A0 提供统一模型适配器，A1–A4 通过注入的客户端调用模型，分别维护自己的提示词和输出校验。模型仅返回候选决策，课程、学期、读权限和可引用编号由程序限定。

- 默认本地 Ollama。模型名按本机安装情况配置，沿用上次 FDE 的 qwen3.5:9b 作为候选。
- 演示时显式选择 DeepSeek API，仅传合成或已脱敏的必要内容。密钥从运行环境读取，禁止提交或写入日志。缺少密钥时提示配置错误。
- 本地服务超时不自动转发云端。可用确定性规则时标明降级，否则返回服务不可用。测试和 CI 使用固定响应，演示记录实际提供方、模型名和降级状态。

## 模块注册

应用启动时加载 assistant/<模块>/agent.py 中的同步函数。每个模块提供 __init__.py。函数签名如下，model 是接收提示词并返回字符串的可调用对象，测试可传入固定函数。

```python
# understand
def run(question: str, *, model) -> Plan: ...
# policy 和 slides 各实现一个
def run(lookup: Lookup, *, model) -> tuple[Evidence, ...]: ...
# answer
def run(plan: Plan, evidence: tuple[Evidence, ...], *, model) -> tuple[Claim, ...]: ...
```

在启动服务的终端设置环境变量。MODEL_PROVIDER 默认为 ollama，OLLAMA_MODEL 默认为 qwen3.5:9b，本地服务地址为 127.0.0.1:11434。切换云端需设 MODEL_PROVIDER=deepseek 并提供 DEEPSEEK_MODEL 和 DEEPSEEK_API_KEY。不会自动读取 .env。模型调用失败抛出 ModelUnavailable。各模块负责设置自身工具超时，主管处理抛出的异常，不强制终止阻塞函数。

## 调用链

1. A0 在启动时注册 app.state.supervisor，接收 Query，返回包含 answer 和 references 的对象。入口先拦截个人信息，避免原始身份数据进入模型、日志或检索。A1 只读脱敏问题，调用 understand.agent.run(question: str, *, model) → Plan。
2. personal_grade 只回复「请登录教务系统查看」。outside 回复「该问题超出课程范围，请联系助教」。forbidden 拒绝代做决定、生成成绩或代发通知。均不检索。课程公开评分规则允许查询。
3. lookup 时由 A0 从请求绑定 course、term，按 Plan.sources 分发 Lookup。policy.agent.run 和 slides.agent.run 均接收 Lookup，返回 tuple[Evidence, ...]。前者只允许 syllabus、assignment、grading，后者只允许 slides。两路可独立执行。空元组表示未命中，超时和异常另行记录。
4. A0 对每路执行 select_current，汇合后交 answer.agent.run(plan, evidence, *, model) → tuple[Claim, ...]。每个 Claim 只含一句结论。A4 核实原文支持关系，A0 再检查 refs 非空且均属于本次有效证据，将编号附在句后并汇总去重的 references。无合格结论时不允许模型补全。

## 版本与引用

计划按 data/课程/学期/来源/版本/ 分库存放。每个课程学期有独立 manifest.json，例如 `{"syllabus":"v2","slides":"v1"}`。由主管从已登记的课程学期白名单读取清单，禁止跨库回退。先限定检索目录，再按课程、学期、来源和生效版本过滤结果。每个版本内定位符唯一且能映射到原文锚点。

合成示例「期末占 40% [CS101/2026-fall/syllabus/v2#sec3]」。课件用 p12 等定位符，展示层将编号关联到受信任的资料路径。旧版回归见 [test_versions.py](../tests/test_versions.py)。

- 无命中时回复「本学期课程资料中未查到相关内容，请向助教确认。」
- 仅课件未命中时提示「课件里没找到相关内容。」其他有依据的结论可保留。
- 有效口径冲突时列出双方出处并提示「以老师课堂通知为准」。
- 全部检索失败时提示「检索服务暂不可用，请稍后重试。」

## 委托与审计

派发前检查目标、上下文、权限、预期输出、完成标准、失败行为，缺项或空值均停止该次派发。每次调用按 request_id 串联 agent、脱敏输入摘要、输出摘要、决定、命中规则、命中数、版本、引用、是否追问、异常状态。日志写入本地 local/，不保存原问题、个人标识、模型内部思维过程或密钥。

