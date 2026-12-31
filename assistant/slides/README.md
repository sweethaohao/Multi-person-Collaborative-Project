# A3 课件检索与页码定位

负责人 `keeen11111`，审查人 Hunshow。接口见 `docs/design.md`：

```python
from assistant.slides.agent import run
evidence = run(lookup, model=model)  # tuple[Evidence, ...]
```

- `agent.py`：确定性检索后由模型在候选段落中做相关性选择；模型只能
  返回候选定位符，伪造编号被丢弃；模型不可用或输出不可解析时降级为
  确定性结果。
- `skills.py`：段落检索、页码锚点生成与定位符解析
  （`search_pages` / `resolve_locator` / `anchor_href`）。

## 数据约定

```
data/<课程>/<学期>/manifest.json            {"slides": "v1"}
data/<课程>/<学期>/slides/<版本>/*.md        合成讲义
```

讲义用 `<a id="p12"></a>` 标记页码，引用编号形如
`CS101/2026-fall/slides/v1#p12`；`anchor_href` 把它解析成
`CS101/2026-fall/slides/v1/lecture-search.md#p12`，渲染后点击即可
跳到对应页核对原文。

检索只进入 Lookup 指定的课程与学期目录，只读 manifest 登记的生效
版本：旧学期、旧版本不回退，查不到返回空元组。仓库内附 CS101
2026-fall 生效版 v1，以及同词的 2025-fall 与 v0 旧版，用于验证过滤。

## 验证

```bash
python -m unittest tests.test_slides -v
python -m unittest discover -s tests -v
```
