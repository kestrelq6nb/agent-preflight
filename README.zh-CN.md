# agent-preflight

给编码 Agent 用的极简「先失败、再推理」输入预检工具。

大多数编码 Agent 的失败不是模型不够聪明：文件读不出来、UTF-8 被截断、JSON 少一个括号、Python 语法出错，这些内容会悄悄变成空上下文，Agent 只能继续猜。`preflight.py` 在调用模型之前直接报出具体错误并退出，把「静默猜测」变成「立刻可见的失败」。

## 快速开始

```bash
pip install .                          # 或 pipx install .；安装后可用 `agent-preflight` 命令
agent-preflight README.md tests/test_preflight.py
python preflight.py README.md tests/test_preflight.py
python preflight.py --max-bytes 200000 config.json
python preflight.py --dir src/ --json           # 递归校验目录下全部支持格式
python preflight.py --json README.md tests/test_preflight.py
python preflight.py --staged            # 只检查当前暂存区的 .py/.json/.jsonl/.toml/.yaml/.yml
python preflight.py --install-hook     # 安装 git pre-commit 钩子，校验暂存的 .py/.json/.jsonl/.toml/.yaml/.yml
python preflight.py --check-links --sarif preflight.sarif docs/*.md  # 输出 SARIF 2.1.0 供 GitHub 代码扫描上传
python preflight.py --check-links --markdown summary.md docs/*.md   # 输出 Markdown 摘要供 CI Job Summary 使用
python preflight.py --check-links AGENTS.md docs/*.md               # 同时校验相对链接与标题锚点
python preflight.py --check-links --dir . --exclude 'examples/bad.*' # 跳过故意构造的反例夹具
python preflight.py --check-markers --staged                        # 拦截 TODO/FIXME/XXX/HACK 未完标记
python preflight.py --check-imports CLAUDE.md AGENTS.md              # 校验 @路径 形式的本地上下文导入是否存在
python preflight.py --version                                      # 输出 preflight <VERSION>
python preflight.py --stdin --null --check-markers < raw_names.bin  # 由上游工具传入 NUL 分隔文件列表
python preflight.py --exclude 'tmp/*' README.md examples/good.json  # --exclude 对所有文件来源生效
```

选项说明：`--stdin` 从标准输入读取以换行分隔的文件路径，`--null` 配合 `--stdin` 使用 NUL（`\0`）分隔；`--exclude GLOB` 支持重复传入，对 `--dir`、`--staged`、`--stdin`、`--null` 与显式 `FILE` 参数统一生效；`--check-links`、`--check-markers` 与 `--check-imports` 均会跳过围栏代码块和行内代码段中的示例文本，避免误报。Composite Action 通过 `extra-args` 输入可透传任意附加参数（如 `--check-links --check-markers`）。

退出码：`0` 表示全部通过；`2` 表示存在失败项（默认在 stderr 打印逐条错误，加 `--json` 时 stdout 输出结构化结果）。`--sarif PATH` 只写 SARIF 2.1.0 报告，不改变退出码，CI 可同时拦断与上传注解。`--markdown PATH` 输出包含状态、检查文件数与错误数的 Markdown 摘要，可追加到 `$GITHUB_STEP_SUMMARY`。

## 检查项

| 条件 | 结果 |
|---|---|
| 文件不存在或不可读 | `error: cannot read <path>: ...`，退出 `2` |
| 非法 UTF-8 | `error: <path>: invalid UTF-8 at byte N`，退出 `2` |
| `.py` 语法错误 | `error: <path>: syntax error at line N: ...`，退出 `2` |
| `.json` 解析错误 | `error: <path>: invalid JSON at line N: ...`，退出 `2` |
| `.jsonl` 某行截断 | `error: <path>: invalid JSONL at line N: ...`，退出 `2` |
| `.toml` 解析错误 | `error: <path>: invalid TOML: ...`，退出 `2` |
| 超过 `--max-bytes` | `error: <path>: N bytes exceeds limit M`，退出 `2` |
| 本地链接或标题锚点失效（`--check-links`） | `error: <path>: broken local link at line N: <target>`，退出 `2` |
| HTML 本地资源失效（`--check-links`） | `error: <path>: broken local asset at line N: <target>`，退出 `2` |
| 未完标记（`--check-markers`） | `error: <path>: unfinished marker TODO at line N`，退出 `2` |
| 上下文导入文件不存在（`--check-imports`） | `error: <path>: missing context import at line N: @<target>`，退出 `2` |

## 输出示例

```console
$ python preflight.py examples/good.json examples/good.py
ok: 2 file(s) passed preflight
$ echo $?
0

$ python preflight.py examples/bad.json
error: examples/bad.json: invalid JSON at line 3: Illegal trailing comma before end of array
$ echo $?
2

$ python preflight.py --json examples/bad.json
{"ok": false, "checked": 1, "errors": ["error: examples/bad.json: invalid JSON at line 3: Illegal trailing comma before end of array"]}
```

## 示例

```bash
python preflight.py examples/good.json examples/good.py   # 退出 0
python preflight.py examples/bad.json                     # 退出 2，非法 JSON
python preflight.py --dir tests --json                    # 退出 0，checked=1
```

装了 `--install-hook` 之后，暂存的 `.py`、`.json`、`.jsonl`、`.toml`、`.yaml`、`.yml`、`.md`、`.mdc`、`.html`、`.htm` 会在提交前自动跑同一套检查（含 `--check-links`），损坏的输入不会进入 Agent 上下文或提交历史。

加 `--check-imports` 时，会检查 `.md` 与 `.mdc` 规则文件（如 `CLAUDE.md`、`AGENTS.md`、`.cursor/rules/*.mdc`）里的 `@路径` 上下文导入：以 `./`、`../`、`/`、`~/` 开头，以 `.md`/`.mdc`/`.txt`/`.rst` 结尾，或首段目录在本地确实存在的 `目录/文件` 才会被当作导入路径；因此 `@babel/core` 这类 npm 包名、`@用户名` 和邮箱地址不会误报。相对路径按当前文件所在目录解析，`~/` 解析到用户目录，开头的 `/` 默认解析到仓库根目录（最近的 `.git` 目录）。

## 浏览器演示

打开 `docs/demo.html`（也通过 GitHub Pages 发布）即可在浏览器中粘贴文件名与正文运行同样规则，实现见 `docs/preflight_web.js`。

面向 Claude Code、Codex CLI、Cursor 等工具的 pre-tool hook 接线方式与三类「静默失败」场景，见 [docs/fail-loud-patterns.md](docs/fail-loud-patterns.md)。

## 测试

```bash
python -m unittest discover -s tests -v
node --test tests/test_preflight_web.js
```

贡献清单见 [CONTRIBUTING.md](CONTRIBUTING.md)，英文说明见 [README.md](README.md)。
安全报告见 [SECURITY.md](SECURITY.md)，引用元数据见 [CITATION.cff](CITATION.cff)。

## 背景

- [openai/codex#70803](https://github.com/openai/codex/issues/70803)：PowerShell 写出的 UTF-16 `AGENTS.md`，到模型手里字母之间夹着 NUL，任务照跑不误。
- [google-gemini/gemini-cli#31067](https://github.com/google-gemini/gemini-cli/issues/31067)：存成 UTF-16 的 `GEMINI.md` 及其导入文件同样损坏。

两个 issue 报的都是本检查器要拦下的失效模式。带 BOM 的 UTF-16/UTF-32 会给出明确报错；v0.7.23 起，没有 BOM、解码成 UTF-8 但含 NUL 字节的文件也会被拒。

## 许可证

MIT
