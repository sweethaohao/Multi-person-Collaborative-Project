# 校园课程智能助手

学生问「期末占多少，复习哪几页？」时，系统按课程和学期查找考核口径和课件，逐条给出可核对的出处。只使用合成教学资料开发和演示。

[项目立项书](docs/项目立项书.md) · FastAPI、A0、双模型适配器与示例版本清单已接入。四个业务模块和资料待各分支提供。/health 的 agents 列出已加载模块。缺少 A1 时普通提问返回 503，可用「我的成绩是多少」验证入口拦截。

## 新成员从这里开始

1. 阅读[五人任务与验收](docs/tasks.md)，在 GitHub Issues 确认负责人和审查人。
2. 按[协作流程](CONTRIBUTING.md)创建分支，对照[接口和引用约定](docs/design.md)实现自己的模块。
3. 提交测试和 PR，邀请下一位同学审查。任务进度以 Issue 和 PR 为准。

| 角色 | 暂定负责人 | 负责范围 | PR 审查人 |
| --- | --- | --- | --- |
| A0 组长 | [sweethaohao](https://github.com/sweethaohao) | 主管编排、契约校验与审计 | wzk-12138 |
| A1 | [18121152132](https://github.com/18121152132) | 问题理解与范围判断 | sweethaohao |
| A2 | [Hunshow](https://github.com/Hunshow) | 大纲、作业和公开评分规则检索 | 18121152132 |
| A3 | [keeen11111](https://github.com/keeen11111) | 课件检索与页码定位 | Hunshow |
| A4 | [wzk-12138](https://github.com/wzk-12138) | 答案合成与引用校验 | keeen11111 |

参见[首轮 Issue 草稿](docs/issues.md)。本地开发默认使用 Ollama，演示可显式切换到 DeepSeek API。启动框架和运行测试均无需密钥。

## 本地启动

使用 Python 3.12，在项目根目录运行 PowerShell。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m uvicorn assistant.api:app --reload
```

打开 [健康检查](http://127.0.0.1:8000/health) 查看服务和主管状态。在 [Swagger UI](http://127.0.0.1:8000/docs) 展开 POST /ask，点击 Try it out，输入以下示例。

```json
{"course":"CS101","term":"2026-fall","question":"期末怎么算分？","follow_up":false}
```

macOS 和 Linux 环境将上述解释器路径换成 `.venv/bin/python`。

