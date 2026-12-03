# PR 标题

[PR 1] 固定 MDN 双快照，交付 13,222 道中文浏览器兼容性问答与长输入实测

## PR 正文

本次为 2026 方向 01「Web 浏览器兼容性多轮问答系统」建立数据基线。题目覆盖桌面 Chrome、Firefox、Safari，逐题提供中文说明、原始 BCD 文件和浏览器记录指针。

- 固定 BCD npm 8.1.11 与 MDN 中文提交 `5aa44e5cb2dd8f50315c23eedb978693dc21b9e4`，提供在线获取、离线校验、清洗、出题及结构化评分脚本。[清单与 SHA-256](data/manifest.json)
- 原口径复跑为 12,985 个组合、4,908 项特性、4,377 篇文档，与交接统计一致。按中文 slug 找到 `:has()` 等特殊路径后，共得到 13,222 道不同事实的题、5,005 项特性、4,468 篇中文文档，分别增加 237、97、91。[完整统计](data/stats.json)
- 按页分为开发集 10,739 题与测试集 2,483 题，页面交集为零。检索清单仅收中文原文与版本事实。7 项回归通过，13,222 条来源链全量回读，另有 10 条样例通过 Git 标签源文件交叉核查。[十题与出处](reports/examples.md) · [验证报告](reports/validation.json)
- 在一张 RTX 3090 上用已有 Qwen2.5-7B-Instruct 完成开头证据实验，模型实际接收 35,817 tokens，输入无截断。首轮 20.324 秒，96 个输出 tokens 用尽时引文未写完；复测 22.383 秒，回答确认 Safari 15.3 不支持 `:has()`、最低 15.4，并给出两条完整引用。[首轮原文](reports/long-input-first.json) · [复测原文](reports/long-input.json)

复现依次执行以下命令。已有离线归档时，可为第一条增加 `--offline`。数据处理仅使用 Python 标准库。

```bash
python3 scripts/snapshots.py --with-source
python3 -m unittest discover -s tests -v
python3 scripts/build.py --sample
python3 scripts/build.py
python3 scripts/validate.py
```

下一阶段接入单轮检索，在开发集上测量答案准确率和引用 F1，并补做证据位于中部与末尾的长输入实验。[复现步骤与数据格式](README.md)
