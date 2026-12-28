# Web 浏览器兼容性多轮问答系统

2026 年方向 01。CompatLens 用 MDN 中文说明与 BCD 记录回答桌面浏览器支持问题。[最终实验报告](reports/SX2624008-卜红伟-01-NLP.md)。参见[多轮开发集对照](reports/dialogue.md)。[单轮基线启动步骤](#单轮检索基线本地开发) · [开发集实测](reports/baseline.md)

无需模型即可打开 [三轮实测回放](reports/demo.html)。请先将 HTML 文件下载到本地，再用浏览器打开。点击任一轮回答可查看当时的浏览器版本和来源。实时提问见[多轮问答与开发集对照](#多轮问答与开发集对照)。

![CompatLens 浏览器兼容性问答与来源核查](reports/final-demo.png)

数据层仅用 Python 标准库，服务器实测 Python 3.13.9。长输入试验使用单独的已有推理环境。

| 统计口径 | 特性 × 桌面浏览器 | 特性 | 中文页 |
|---|---:|---:|---:|
| 交接包历史值 | 12,985 | 4,908 | 4,377 |
| 服务器复跑旧口径 | 12,985 | 4,908 | 4,377 |
| 按中文页面 slug 匹配 | 13,222 | 5,005 | 4,468 |
| 新增 | 237 | 97 | 91 |

共 13,222 道不同事实的中文题，Chrome 4,708 道、Firefox 4,223 道、Safari 4,291 道。开发集 10,739 题（3,593 页），测试集 2,483 题（875 页），重叠 0 页。十个开发集实例的中英文来源与版本已逐条复核。[十题与来源](reports/examples.md) · [完整统计](data/stats.json) · [校验报告](reports/validation.json)

## 本地复现

在本项目根目录运行。离线小样本随代码提供。下列前两条命令无需网络或原始归档。

```bash
python3 -m unittest discover -s tests -v
python3 scripts/build.py --sample

python3 scripts/snapshots.py --with-source
python3 scripts/build.py
python3 scripts/validate.py
```

下载器固定归档内容，已缓存文件也会复核 SHA-256。前两个包用于生成，第三个仅用于把样例与 Git 标签下的独立源文件核对。网络不可用时，从保存了原始包的机器拷贝以下文件，保持文件名，指定本地目录。缺件时下载器逐项报告文件、来源和预期路径。校验失败时须核对输入。[输入及输出 SHA-256 清单](data/manifest.json) · [Git 标签归档 SHA-256](reports/validation.json)

```text
browser-compat-data-8.1.11.tgz
translated-content-5aa44e5cb2dd8f50315c23eedb978693dc21b9e4.tar.gz
bcd-source-v8.1.11.tar.gz
```

```bash
python3 scripts/snapshots.py --offline --with-source --inputs /path/to/archives
python3 scripts/build.py --inputs /path/to/archives
python3 scripts/validate.py --inputs /path/to/archives
```

要检查确定性，可另选输出目录重建。固定输入与本机 Python/zlib 下，所有 JSON 与压缩文件均逐字节相同。小样本的输出另存于 `scratch/sample/`。需要重新提取样本时运行 `python3 scripts/sample.py`。

```bash
python3 scripts/build.py --output scratch/rebuild
diff -qr data scratch/rebuild
```

## 筛选、证据与划分

1. 从 npm 包的 `package/data.json` 遍历 `css、api、javascript、html`。只访问 `chrome、firefox、safari` 三个桌面键。对 BCD 的 `mdn_url` 取 `/docs/` 后的路径，URL 解码并转小写。旧口径直接匹配中文源文件目录。改进口径读取固定提交下 6,008 个 `files/zh-cn/web/**/index.md`，按 front matter 的 `slug` 找到实际目录，例如 `:has` 对应 `_colon_has`。保留正文 Markdown，去掉 front matter 和首尾空白。
2. 仅收单一支持对象，`version_added` 必须为明确数字段字符串，额外字段只允许 `impl_url`、`release_date`。数组、开关、部分实现、附注、曾移除、前缀等记录均退出最低版本出题。统计中的 `no_mdn_url` 与 `no_chinese_page` 单位为特性，其余分类单位为已匹配页面的特性与浏览器组合。数组统一归入 `multiple_statements`，详细条件保存在固定原始记录。
3. `false` 表示明确不支持，`true` 表示已支持但起始版本未知，`null` 或缺项表示证据未知；上界单列。例如桌面 Safari 的 `Node.baseURI` 是 `≤4`，只能说至迟在 4 已支持，确切起始版未知。测试还覆盖数字段比较和移动端同名记录。[中文说明](https://github.com/mdn/translated-content/blob/5aa44e5cb2dd8f50315c23eedb978693dc21b9e4/files/zh-cn/web/api/node/baseuri/index.md) · [原始支持记录](https://github.com/mdn/browser-compat-data/blob/v8.1.11/api/Node.json)
4. 每个特性 × 浏览器只出一道题，同时检查题面唯一。页键取源文件相对目录，用 SHA-256 十六进制前 8 位对 5 取模，余数 0 进测试，其余进开发。相同页下所有特性共享划分。检索输入白名单仅含原文与版本事实两份文件；后续建向量索引按清单读取。测试题与标准答案只保存在 QA 分区，演示样例取自开发集。
5. 每题随附固定提交中文页链接、固定标签的 BCD 源文件链接及 JSON Pointer。定位浏览器记录时，在源文件或 `package/data.json` 中按指针逐级取值。例：`/css/selectors/has/__compat/support/safari`。GitHub 文件链接和文件内指针分别保存。

## 数据文件与评分

| 路径 | 用途 |
|---|---|
| `data/qa/{dev,test}.jsonl.gz` | 每行含题面、中文标准答案、结构化 `gold`、特性、浏览器、版本、页键、双来源和指针 |
| `data/corpus/pages.jsonl.gz` | 4,468 篇带来源的中文 Markdown 正文 |
| `data/corpus/facts.jsonl.gz` | 13,222 条桌面版本事实和出处 |
| `data/manifest.json` | 快照、来源 URL、SHA-256、生成命令、检索输入白名单与输出校验和 |
| `data/stats.json`、`data/examples.json` | 按分类、浏览器、集合的统计，10 条带证据的完整题目 |
| `tests/sample.json` | 从两个固定包提取的离线 BCD 记录与中文首段，按相同流程出题 |

结构化评分接收 UTF-8 JSONL，每行用 `bcd_pointer` 标识题目，`status` 与 `version_added` 表示预测。引用为中文页 URL 和“BCD 文件 URL + # + JSON Pointer”两个证据标识。版本按整数段比较，准确率的分母是整套题，缺答计错；引用按全套题算 micro-F1。重复或集合外的题号会报错。此处是数据接口，基线模型成绩在 PR 2 实测。

```bash
python3 scripts/score.py data/qa/dev.jsonl.gz predictions.jsonl
```

## 首次长输入实验

本地 Qwen2.5-7B-Instruct，单张 RTX 3090，BF16，YaRN factor 4。将 `:has()` 中文说明、BCD 证据放在开头，接入 367 段真实中文 MDN 资料，末尾询问桌面 Safari 15.3 是否支持。Transformers 同进程推理，分块预填充共用同一 KV cache。记录每次 forward 的实际输入长度，并读取首次解码前的缓存长度。

| 输出上限 | 实收输入 | 输入截断 | 推理耗时 | 实际输出与核查 |
|---:|---:|---|---:|---|
| 96 | 35,817 tokens | 无 | 20.324 秒 | 96 tokens，版本正确，引用写到一半 |
| 256 | 35,817 tokens | 无 | 22.383 秒 | 180 tokens，自然结束；答 15.3 不支持、最低 15.4，两个出处均正确 |

耗时含预填充和解码，权重加载分别另耗 24.550 秒、5.305 秒。两次输入的 token ID 哈希一致。这两次只覆盖证据在开头的情形。[首轮原始回答](reports/long-input-first.json) · [复测原始回答](reports/long-input.json)

在支持 CUDA 的宿主机运行。脚本选用空闲显存至少 22,000 MiB 的空闲卡，只读取本地已有权重。此服务器的解释器和权重位置见运行记录。

```bash
MODEL_DIR=/path/to/Qwen2.5-7B-Instruct/snapshot
python scripts/long_input.py --model "$MODEL_DIR" --max-new-tokens 96 --report reports/long-input-first.json
python scripts/long_input.py --model "$MODEL_DIR" --max-new-tokens 256 --report reports/long-input.json
```

## 资料署名与交接

中文正文及小样本摘自 MDN Web Docs 中文贡献者，保留页面路径、固定修订与原文链接。正文适用 CC BY-SA 2.5，代码示例依上游许可。BCD 数据由 MDN browser-compat-data 贡献者提供，采用 CC0 1.0。[中文资料许可与代码示例条款](https://github.com/mdn/translated-content/blob/5aa44e5cb2dd8f50315c23eedb978693dc21b9e4/LICENSE.md) · [BCD 许可](https://github.com/mdn/browser-compat-data/blob/v8.1.11/LICENSE)

[服务器环境和运行记录](reports/run.md) · [本地 PR 标题和正文](PR1.md)

## 单轮检索基线（本地开发）

基线只编码当前问题。FAISS 在同一个索引中搜索中文正文分块与按特性汇总的 BCD 版本记录，按内积取前 5 项。Qwen2.5-7B-Instruct 根据这些资料生成中文回答，并选择资料编号。网页将编号解析成带固定版本的中文说明和 BCD 源文件，另附文件内 JSON Pointer。每条事实卡同时携带原文摘录及版本记录。索引只接受 manifest 声明的两份来源文件，构建前校验 SHA-256。

在 Python 3.11、已有兼容 CUDA 的 PyTorch 2.9.0 环境中运行以下命令。`ENCODER` 和 `MODEL` 指向本机 Transformers 快照目录，需含 tokenizer、配置与权重。中文 BGE 下载脚本固定 BAAI/bge-small-zh-v1.5 的 7999e1d 修订，校验权重 SHA-256 和分词文件的 Git blob ID；总下载约 96 MB，可复用本地副本。建索引和查询使用同一嵌入模型。每次开启新终端需恢复变量。

```bash
~/miniconda3/envs/oracle/bin/python -m venv --system-site-packages scratch/baseline/venv
PY=scratch/baseline/venv/bin/python
"$PY" -m pip install -r requirements-baseline.txt
MODEL="$HOME/.cache/huggingface/hub/models--Qwen--Qwen2.5-7B-Instruct/snapshots/a09a35458c702b33eeacc393d103063234e8bc28"
"$PY" scripts/fetch_encoder.py
ENCODER=inputs/bge-small-zh-v1.5/7999e1d3359715c523056ef9478215996d62a620
INDEX=scratch/baseline/mdn.npz
"$PY" scripts/vector_index.py --device cuda --encoder "$ENCODER" --index "$INDEX"
"$PY" scripts/eval_baseline.py --encoder "$ENCODER" --model "$MODEL" --index "$INDEX"
NO_PROXY=localhost,127.0.0.1 "$PY" scripts/app.py --encoder "$ENCODER" --model "$MODEL" --index "$INDEX"
```

浏览器打开 `http://127.0.0.1:7860`。在远程服务器上运行时，可用 SSH 本地端口转发。GPU 进程可通过 `CUDA_VISIBLE_DEVICES` 指定设备；未指定时脚本选择一张空闲卡。使用 CPU 时建库、评测和启动分别传 `--device cpu`。生成式评测固定使用每个领域 10 题的开发样本，同时计算整个开发集的检索召回。测试集继续冻结。运行基线回归用 `"$PY" -m unittest discover -s tests/baseline -v`。

将原实验的长输入证据移至中部或末尾，可对同一模型运行 `"$PY" scripts/long_input.py --model "$MODEL" --position middle` 或 `--position end`。每次日志保留实际输入长度、耗时及原始回答。

[开发集成绩、失败案例与长输入位置对照](reports/baseline.md) · [网页实测截图](reports/baseline-demo.png)

## 多轮问答与开发集对照

沿用上节的 `PY`、`ENCODER`、`MODEL` 和 `INDEX`。在项目根目录保留已校验的 BCD 归档，额外的浏览器条件在启动时从该归档读取。

```bash
python3 scripts/dialog_cases.py
"$PY" -m unittest discover -s tests/baseline -v
"$PY" scripts/eval_dialogue.py --encoder "$ENCODER" --model "$MODEL" --index "$INDEX" --batch-size 2
NO_PROXY=localhost,127.0.0.1 "$PY" scripts/chat.py --encoder "$ENCODER" --model "$MODEL" --index "$INDEX"
```

FastAPI 首页位于 `http://127.0.0.1:7860/`，原 Gradio 页面与客户端入口移至 `http://127.0.0.1:7860/gradio/`。两者共用同一套模型。依次输入“Safari 15.3 能直接用 CSS :has() 吗？”“最低要升到哪版？”“换成 Firefox 呢？”。点击任一轮的“查看依据”可回看对应原始记录。选择右侧任一浏览器可按该特性发起新查询，底部追问延续最近一轮。服务运行时可在另一个终端执行 `NO_PROXY=localhost,127.0.0.1 "$PY" scripts/check_chat.py`，验证两个独立客户端和清空操作。点击“新对话”清空当前会话的浏览器、特性与版本。支持的回答均可展开到中文原文与 BCD 文件内指针。遇到移动端、未知标识或无法确定的指代时，界面会提示补充信息。

[120 个开发评分点](evaluation/dev-dialogues.json) · [同题对照与局限](reports/dialogue.md) · [第二阶段 PR 草稿](PR2.md) · [第三阶段 PR 草稿](PR3.md)

## 冻结测试与最终报告

评测前已固定[对话处理逻辑](scripts/dialogue.py)与[测试抽样规则](scripts/final_cases.py)。先按“本地复现”准备固定快照，再按“单轮检索基线”准备模型、环境和索引。以下命令在项目根目录运行，沿用该节定义的变量。完整留出集运行检索评测；端到端推理使用实施计划中的 120 个评分点。

```bash
python3 scripts/final_cases.py
"$PY" scripts/test_recall.py --encoder "$ENCODER" --index "$INDEX"
"$PY" scripts/eval_dialogue.py --encoder "$ENCODER" --model "$MODEL" --index "$INDEX" \
  --batch-size 2 --suite evaluation/test-dialogues.json --output reports/final-test.json
"$PY" scripts/analyze_final.py
"$PY" scripts/plot_final.py
NO_PROXY=localhost,127.0.0.1 "$PY" scripts/chat.py --encoder "$ENCODER" --model "$MODEL" --index "$INDEX"
```

绘图使用 Matplotlib 3.10.3，可在同一环境通过 `"$PY" -m pip install matplotlib==3.10.3` 安装。Demo 默认在本机 7860 端口运行。另开终端恢复 `PY` 后执行 `NO_PROXY=localhost,127.0.0.1 "$PY" scripts/check_chat.py` 可重跑两个客户端的验证。远程使用可用 SSH 的 `-L 7860:127.0.0.1:7860` 参数做本地端口转发。

### 复核得分和演示

已有逐轮记录时，直接运行上面的 `analyze_final.py` 和 `plot_final.py` 即可复算并绘图，不需要加载模型。前者对照原评分逐轮复核，保留未调用模型时的澄清决定，再将有草稿的轮次替换成核对前的原始输出。[配对分析](reports/final-analysis.json)包含各领域召回数、核对前后发生变化的题号和各段对话的逐轮得分。

以下第一条命令需要本地服务运行，默认端口 7860，可加 `--port`。它向实时接口提出三个问题，检查两条来源和浏览器路径，再生成包含样式、脚本及实测内容的离线 HTML。第二条命令可独立运行，用仓库已有的图片和回放生成带目录的本地阅读版，保存在 `scratch/final/course-report.html`。阅读版需要 `markdown-it-py`（本地 4.0.0）。查看原始实验文件链接时请保持项目目录结构。

```bash
"$PY" scripts/export_demo.py
"$PY" scripts/preview_report.py
```

[最终实验报告](reports/SX2624008-卜红伟-01-NLP.md) · [测试题单](evaluation/test-dialogues.json) · [逐轮 A/B 输出](reports/final-test.json) · [全量检索排名](reports/test-recall.json) · [最终 PR 草稿](PR4.md)
