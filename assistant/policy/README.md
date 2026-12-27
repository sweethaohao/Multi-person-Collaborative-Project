# A2：大纲、作业与公开评分规则检索

对应 GitHub Issue #3。输入公共契约中的 `Lookup`，返回 `tuple[Evidence, ...]`：

```python
from assistant.contracts import Lookup
from assistant.policy.agent import run

model = lambda prompt: ""  # 实际运行时由 A0 注入；A2 的确定性检索不会调用它
items = run(
    Lookup("CS101", "2026-fall", ("期末", "占多少"), ("syllabus",)),
    model=model,
)
```

入口保留 `model` 依赖注入参数，但本模块的原文选择和引用坚持使用确定性规则，
不把模型输出当作证据，也不让模型补写未命中的内容。

## 数据与章节锚点

`data/<课程>/<学期>/<来源>/<生效版本>/<定位符>.md` 中，每个 Markdown 文件是一个
章节，文件名（不含扩展名）是定位符，文件正文（去掉首尾空白）是可核对的原文摘录。
例如 `CS101/2026-fall/syllabus/v2#sec3` 对应
`data/CS101/2026-fall/syllabus/v2/sec3.md`。

本次新增的 A2 合成资料：

- `syllabus/v2`：当前课程大纲口径，期末考试占总评成绩的 40%。
- `syllabus/v1` 与 `2025-fall/syllabus/v1`：50% 和 60% 的旧版回归样本。
- `assignment/v1`：三次作业的截止时间和提交方式（合成日期）。
- `grading/v1`：迟交扣分、课堂参与评分、公开评分复核规则。

生效版本清单由 A0 组长维护。A2 只读取
`data/<课程>/<学期>/manifest.json` 中自己获准的三个来源，不创建或修改清单；
缺少清单或版本名不安全时不返回资料，也不回退到旧版。当前 A2 分支依赖的联调清单为
`syllabus=v2`、`assignment=v1`、`grading=v1`。在组长的清单进入 `main` 前，
独立测试使用临时仓库验证清单过滤，并用显式生效版本验证本次新增的实际合成资料。

## 行为与边界

- 只打开 `lookup.course`、`lookup.term` 与请求来源的生效版本目录；`slides` 和未请求
  的来源不会读取，不跨学期、跨版本或跨来源回退。
- 每个来源按匹配度从高到低返回全部命中的章节，不因得分略低而丢弃另一条证据。
  因此同版相互矛盾的规则只要均被关键词命中就会同时返回，由 A4 提示冲突，本模块不会自行选边。
- 关键词匹配是本地确定性规则，支持常见口语疑问词和“权重/截止/迟交”等同义表达。
  关键词为空、只有疑问词或没有原文命中时返回空元组，不补写答案。
- 忽略空文件、非 `.md` 文件和无法按 UTF-8 解码的文件；原文与引用编号不会被拼接或改写。

## 测试与复现

在仓库根目录使用项目虚拟环境：

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p "test_policy.py" -v
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -v
```

重点复现与失败样例：

- 旧学期 60%、同学期旧稿 50%、生效版 40% 并存：当前学期查询只得到 `v2#sec3` 的 40%。
- 生效版中再加入一条 50% 的冲突通知：即使措辞不同导致得分略低，两条证据也都返回并各有独立引用编号。
- “作业一什么时候截止”：`assignment/v1#assign1-deadline` 排在首位。由于检索保留全部命中，
  其他作业中只匹配到通用“截止”的章节会排在后面作为候选，由 A4 结合问题筛选。
- “火星/气象”、只给疑问词、只给 `slides`、缺失或非法清单：返回 `()`，不回退旧资料。
