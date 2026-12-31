# 首轮 GitHub Issue 草稿

每个二级标题对应一个 Issue。发布时填写实际编号与日期，分支名中的 <编号> 替换为 Issue 数字。接口见[系统设计](design.md)，测试命令见 [README](../README.md)。第一轮可用固定响应独立开发，联调时补充真实模型调用记录，删除密钥和个人信息。

## A0 主管编排、契约校验与审计

负责人 `sweethaohao` · PR 审查人 `wzk-12138` · 建议分支 `feat/<编号>-supervisor`

接入 FastAPI，统一管理模型配置和生效版本。模拟 A1–A4，验证调用顺序和异常处理。

负责 `assistant/supervisor/` 和 `tests/test_supervisor.py`。协调共享接口、清单及集成测试。

- [ ] 委托缺少权限时停止派发
- [ ] 课件超时仍保留大纲证据，审计可按请求追溯
- [ ] 模型不可达时明确降级，不自动切到云端
- [ ] 提交测试和复现步骤，PR 正文关联本 Issue

## A1 问题理解与范围判断

负责人 `18121152132` · PR 审查人 `sweethaohao` · 建议分支 `feat/<编号>-understand`

从脱敏问题生成 Plan。先准备口语问法和预期路由，再接入模型。

负责 `assistant/understand/` 和 `tests/test_understand.py`。

- [ ] 「期末占多少，复习哪几页」同时路由到规则和课件
- [ ] 「我的期末成绩是多少」返回 personal_grade，来源为空
- [ ] 区分课外问题与代发通知请求，两者均不触发检索
- [ ] 提交测试和复现步骤，PR 正文关联本 Issue

## A2 大纲、作业和公开评分规则检索

负责人 `Hunshow` · PR 审查人 `18121152132` · 建议分支 `feat/<编号>-policy`

接收 Lookup，返回 Evidence 元组。维护 syllabus、assignment、grading 三类合成资料及章节定位。

负责 `assistant/policy/` 和 `tests/test_policy.py`。

- [ ] 旧学期 60%、旧版 50%、生效版 40% 同时存在时仅返回 40%
- [ ] 同版冲突保留两条出处供 A4 提示
- [ ] 作业截止时间可定位，无命中返回空元组
- [ ] 提交测试和复现步骤，PR 正文关联本 Issue

## A3 课件检索与页码定位

负责人 `keeen11111` · PR 审查人 `Hunshow` · 建议分支 `feat/<编号>-slides`

接收 Lookup，返回 Evidence 元组。维护 slides 合成讲义，提供可点击的原文锚点。

负责 `assistant/slides/` 和 `tests/test_slides.py`。

- [ ] 命中第 12 页时可从引用打开对应原文
- [ ] 相同关键词出现在两学期时仅取指定学期
- [ ] 没有匹配段落时返回空元组，不补写答案
- [ ] 提交测试和复现步骤，PR 正文关联本 Issue

## A4 答案合成与引用校验

负责人 `wzk-12138` · PR 审查人 `keeen11111` · 建议分支 `feat/<编号>-answer`

从 Plan 和有效证据生成 Claim 元组，提供带引用的展示示例。可用手写 Evidence 先行开发。

负责 `assistant/answer/` 和 `tests/test_answer.py`。

- [ ] 逐句核对原文，剔除虚假编号及原文不支持的结论
- [ ] 所有结论失效时返回空元组，由主管输出未查到
- [ ] 同版冲突保留双方引用并提示以老师课堂通知为准
- [ ] 提交测试和复现步骤，PR 正文关联本 Issue
