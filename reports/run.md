# PR 1 本地运行记录

2026-12-02 接手。工作区只见交接包的 HANDOFF、启动提示和两份 PDF；父目录和交接包执行 Git 状态检查均返回非仓库，未发现适用的 AGENTS.md。代码存入平级新目录 `/data1/hwbu/projects/web-compat-rag`，以本地分支 `pr1-data` 交接。仓库无远端配置。

## 资源实测

| 项目 | 结果 |
|---|---|
| 系统 | CentOS Linux 8，Linux 4.18.0-348.7.1.el8_5.x86_64 |
| CPU | 双路 Intel Xeon Silver 4214R @ 2.40 GHz，每路 12 核，每核 2 线程，进程可见 48 个逻辑 CPU |
| 内存与磁盘 | 251 GiB 内存，探测时 available 229 GiB；项目所在 /dev/sdc 总 16 TiB，首次 `df -h .` 可用约 35 GiB |
| 软件 | 数据 Python 3.13.9；Git 2.27.0。推理复用 `~/miniconda3/envs/oracle/bin/python`（3.11.3）、PyTorch 2.9.0+cu128、Transformers 4.57.1 |
| GPU | 宿主机 8 × NVIDIA GeForce RTX 3090，各 24,576 MiB，驱动 550.54.14；探测时卡 1、4、5 各空闲 24,251 MiB。沙箱内无设备节点，宿主机探测与实测成功 |
| 本地服务与权重 | 本机 127.0.0.1 的 Ollama 11434/api/tags、8000/v1/models 和 8080/v1/models 均拒绝连接。Ollama 客户端已安装。Qwen2.5-7B-Instruct 本地缓存具备四份权重分片、配置和 tokenizer，修订 a09a35458c702b33eeacc393d103063234e8bc28。直接加载模型完成实测 |
| 网络 | 沙箱首次对 npm、GitHub 连接失败。获准后固定归档下载成功，自带下载器从空缓存复跑也通过。本机输入目录为项目下 inputs/，缺失输入 0；没有安装依赖、下载模型或付费调用 |

## 执行与核查

接手时执行了 `pwd`、`ls -la`、`rg --files --hidden`、`git status --short --branch`、`cat HANDOFF.md` 和两份 `pdftotext -layout`。资源检查使用 `cat /etc/os-release`、`uname -srmo`、`python3 --version`、`lscpu`、`nproc`、`free -h`、`df -h .`、`nvidia-smi --query-gpu=index,name,driver_version,memory.total,memory.free,utilization.gpu --format=csv` 及对上述三个本地端点的 curl。Git 2.27 不支持 `git init -b`，随后用 `git init web-compat-rag` 及 `git -C web-compat-rag symbolic-ref HEAD refs/heads/pr1-data` 创建本地仓库。

首先用 curl 获取固定 npm 发布元数据、两个输入归档及同标签 BCD 源文件归档。在 Python 中复算 npm 包 SHA-512，与发布元数据的 integrity 完全一致。另以 SHA-256 锁定各归档。随后在项目目录执行了以下数据命令。

```bash
python3 scripts/snapshots.py --offline --with-source
python3 scripts/snapshots.py --with-source --inputs scratch/download-check
python3 scripts/sample.py
python3 scripts/build.py --sample
python3 -m unittest discover -s tests -v
python3 scripts/build.py
python3 scripts/validate.py
python3 scripts/build.py --output scratch/rebuild
diff -qr data scratch/rebuild
python3 scripts/score.py data/qa/dev.jsonl.gz scratch/example-predictions.jsonl
```

| 检查 | 观测结果 |
|---|---|
| 小样本 | 先用 5 页验证 14 道题，最终夹具加入真实上界记录，6 页共 16 题；一个数组和一个上界被排除 |
| 回归 | 7 个测试通过，覆盖路径、演示三轮的标准版本、数字段、未知起始版、真实上界、移动端隔离、附条件记录和评分 |
| 旧口径与改进 | 完整复现 12,985 / 4,908 / 4,377；旧组合全部保留，新增 237 组 / 97 项 / 91 页 |
| 产物 | 6 个生成物 SHA-256 通过；独立目录重建，含 manifest 共 7 个数据文件逐字节一致 |
| 题库 | 13,222 个唯一题面与唯一事实一一对应，全部指针回读固定 BCD；4,468 份检索正文与固定中文输入一致；开发/测试重叠 0 页 |
| 独立抽查 | 10/10 个开发集实例进一步打开 Git 标签归档中的实际源文件，沿 JSON Pointer 核对 version_added |
| 自动评分烟测 | 将 10 条样例的结构化 gold 与双引用作为预测，开发集 10,739 题中提交 10、答对 10。未提交题按缺答计入分母 |
| 缺件诊断 | `python3 scripts/snapshots.py --inputs scratch/missing --offline --with-source` 在空目录按预期返回 1，逐项列出两个生成输入和一个独立核查包 |
| 长输入 | 两次实际缓存长度均为 35,817，输入完整。首轮因 96 tokens 输出预算缺少完整引文；复测提高到 256，生成 180 tokens 后自然结束，两条引用与源记录一致 |

一次扩充小样本时发现 `css.properties.clip-rule` 在本次中文快照缺对应正文，提取脚本报错。最终选用具有固定中文页的真实上界记录 `api.Node.baseURI`（桌面 Safari 为 `≤4`），完整统计一直使用同一对固定快照。

实际模型路径是 `~/.cache/huggingface/hub/models--Qwen--Qwen2.5-7B-Instruct/snapshots/a09a35458c702b33eeacc393d103063234e8bc28`。首轮脚本默认 96 个输出 tokens，首轮日志后保存为 `long-input-first.json`；复测显式传入 `--max-new-tokens 256`。两轮分别测得 20.324 秒和 22.383 秒推理时间。原始 token 分块、耗时与回答均在本目录 JSON 中。

## 下一项工作

PR 2 以 manifest 的两份来源语料建索引，连接 BGE-small-zh-v1.5、FAISS 和单轮检索，用开发集测准确率与引用 F1。测试集按页冻结。长上下文后续在中部和末尾放置同一证据，复测并列出三个位置的差异。课程报名、目标仓库和远程发布等待项目负责人的指示。
