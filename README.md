<p align="center"><img src="mindferry.svg" alt="知舟" width="88"></p>

<h1 align="center">知舟 · MindFerry</h1>

<p align="center">让一个模型判断问题，把回答交给你指定的模型。</p>
<p align="center"><a href="https://github.com/YsxbTshe/MindFerry/releases/latest">下载 Windows x64 版</a> · <a href="#快速上手">使用说明</a> · <a href="LICENSE">MIT License</a></p>

![知舟的首次启动界面](docs/home.png)

### 主分支更新

- 新增 **Muse 网页**，可沿用 Microsoft Edge 中已有的登录。支持自动收发、绑定原旁聊，以及只在本次新开旁聊。下方的 [Muse 设置](#muse-设置) 介绍了具体操作。
- 机器学习、学科问题可以单独按难度分配。跨领域提问按目的区分，例如解释反向传播、为论文设计消融实验和实现训练代码可分别交给三个模型。
- 新增可选的豆包 CLI、Muse Code 连接，兼容已绑定的 DeepSeek Harness 桌面配置。客户端、模型、账号和分流表需自行准备。

这些功能在当前源码中提供。若下载页仍为 v0.1.1，请参考[从源码运行](#从源码运行)。下面的旧版截图用于说明基本流程。

### v0.1.1 更新

- 修复点「×」关闭确认框后无法继续发送的问题。取消不会调用回答模型。失败时保留当前问题和后续未发任务。
- 切换模型、编辑模型地址、ID 或密钥后停止传入旧连接的对话。确认窗口改选模型时按最终选择生成 Skill 提示。
- 关闭窗口时一并释放知舟启动的 Ollama 和推理子进程。用户自行启动的服务不受影响。
- 调整本地分类提示，Ollama 分类使用结构化输出。默认仍保留回答前确认。

下图是同一会话中的两轮实测。千问负责判断问题类型，日常问题交给本地模型，编程问题通过 Codex CLI 发送给 GPT。这组分配只用于测试，首次运行仍由使用者选择模型。

![知舟使用本地千问判断，按任务类型将问题交给本地模型和 GPT](docs/dispatch.png)

## 快速上手

1. 从 [Releases](https://github.com/YsxbTshe/MindFerry/releases) 下载 MindFerry.exe，双击启动。适用于 Windows x64，需 Microsoft Edge WebView2 运行时。便携版未做商业代码签名。
2. 如果电脑上已经装好并登录 Codex CLI 或 Claude Code，可在右上角直接指定它回答。使用云端 API 时，点击「模型管理」，填入该服务的 API Key 和模型 ID。绿点表示检测到客户端或所需参数已填写。
3. 回到首页，分别选择分类方式和默认回答模型。点击「保存并开始」。新安装时没有预选模型。
4. 进入「分流设置」为每种类型和难度分配回答模型。默认在回答前让你确认一次。熟悉效果后，可以关闭确认让它直接发送。
5. 左下角有内置「使用指南」，各设置窗口顶部可以展开「使用提示」。

## 一个节省高价模型额度的例子

用便宜的模型分类，把豆包设为默认回答模型，再按自己的需要改几格。以下仅为示例。

| 问题类型 | 简单 | 中等 | 困难 |
| --- | --- | --- | --- |
| 日常生活 | 豆包 | 豆包 | 跟随默认 |
| 机器学习 | Muse 网页 | Muse 网页 | Muse 网页 |
| 学科问题 | DeepSeek | DeepSeek | DeepSeek |
| 论文科研 | 通义千问 | GPT | GPT |
| 代码开发 | DeepSeek | GPT | GPT |
| 其他问题 | 跟随默认 | 跟随默认 | Claude |

![按类型和难度设置回答模型](docs/routes.png)

- **调用顺序**为手动选择、优先关键词、模型分类或本地规则、分配表。手动指定和命中关键词会跳过分类。空格跟随默认回答模型。
- **调用次数**通常是一次分类和一次回答。即使两个角色使用相同模型，也会分别调用。使用本地规则可以省下分类调用。分类失败时改用规则估计并要求确认。回答失败不会自动换服务重试。命令行工具可能自行发起多次请求，实际消耗以服务端为准。
- **一次处理多个问题**时开启「分任务」，用单独一行的 `---` 分隔，最多 6 项，按顺序独立处理。不会自动拆解没有标记的复杂请求。单项失败时停止后续发送。
- **连续对话**仅携带同一模型的连续历史，可设为 0、1、2、4 轮。改动模型连接配置会重置该连接的上下文。每轮最多带入问题前 3,000 字符和回答前 5,000 字符。关闭窗口后本地聊天清空。Muse 网页使用网页旁聊自身的历史记录。

## Muse 设置

1. 在 Edge 的常用个人资料里打开 [Muse](https://muse.ai/)，确认可以正常对话。在知舟「模型管理」点「新增模型」，选择「Muse 网页 · Edge 登录」，填写名称并保存。
2. 选择「旁聊设置」。要续聊，请在 Edge 打开已有旁聊，将地址栏中的完整链接粘贴到知舟，填写名称，选择「继续原旁聊」并保存。用「打开已绑定旁聊」验证目标。主聊天和新建页都不能用作续聊链接。
3. **自动收发**需要主动开启。在「Muse 收发设置」中勾选「自动发送问题并取回回答」并点「保存模型」。在知舟里提问后，请让打开的 Edge 标签页保持在前台。续聊时，知舟会先等待历史消息加载稳定。网页回答完成后，知舟会尝试回到前台。如果 Windows 仍显示 Edge，稍等几秒再切回知舟查看。仅支持文本，单次上限为 24,000 字符，含选定技能和附件文字。若网页有草稿或页面已切换，先核对原旁聊，再决定是否重试。
4. **手动发送**会把本次提问及选定内容复制到系统剪贴板，覆盖旧内容。请在 Edge 核对目标后粘贴、发送并查看回答。
5. 可从右上角指定模型，或在「分流设置」中分配给 Muse。输入框旁可临时选择新旁聊或原旁聊，下一次交给 Muse 并成功处理后恢复默认。临时新建不会替换绑定。想长期换一条旁聊时，请在「旁聊设置」更新链接。

网页连接通过 Windows 辅助功能核对网页地址、输入框和当前回复，不导出浏览器登录凭据。网页结构、语言和登录状态变化可能影响收发。若提示已发送但没有取回，请先在网页确认结果，避免重复提问。绑定链接加密保存在本机，网页记录由 Muse 按账号设置保留。

## 接入方式

| 类型 | 用法 |
| --- | --- |
| 本机 Agent | [Codex CLI](https://developers.openai.com/codex/noninteractive/) 和 Claude Code。沿用本机客户端的身份验证，消耗对应额度。Codex 在临时目录中运行，使用只读沙箱并忽略用户级配置文件。Claude Code 关闭内置工具。未显式配置代理环境变量时，Codex 子进程可沿用 Windows 已启用的回环代理，不更改系统设置。 |
| 云端模型 | 预设豆包、OpenAI、Claude、Gemini、DeepSeek、通义千问、Kimi、智谱、MiniMax、腾讯混元、百度千帆、Grok、Mistral、硅基流动和 OpenRouter。模型与权限以服务商实际开放为准。 |
| 其他服务 | 新增连接，选择 OpenAI 兼容 Chat Completions、Responses 或 Anthropic Messages。填写基础地址，不要附加对话路径。可复制为新模型，另填密钥。同一厂商可用多个模型。 |
| 可选本地扩展 | 在「扩展包」启用 Ollama 和 LM Studio 预设。扩展仅包含配置，不下载模型或改动默认选择。首次访问默认 Ollama 地址会尝试启动已安装的服务。可读取已安装模型的 ID。托管的 Ollama 默认最多同时加载一个模型，已设置的 OLLAMA_MAX_LOADED_MODELS 优先。 |

豆包 API 连接请填写[火山方舟](https://docs.volcengine.com/docs/ark/chat-api?lang=en)的 API Key 和可用的模型 ID 或推理接入点 ID。网页登录和 API 密钥用途不同。若厂商不支持读取模型列表，直接填写 ID。部分模型需要非标准参数或专用协议，无法保证全部可用。

可选的本机客户端连接从 `%LOCALAPPDATA%\Programs\MindFerry\clients` 查找 `doubao\doubao.exe` 和 `muse.exe`。请从官方渠道安装并使用各自的官方登录。Muse Code 的授权独立于网页。DeepSeek Harness 仅支持已有桌面绑定，模型配置改变后需重新核对。公共源码不含绑定信息。

## Skill、附件与数据边界

- 打开技能库后扫描当前用户的 `.codex/skills`、`.agents/skills` 和 `.claude/skills`。支持搜索、预览、多选和手动添加 Markdown 文件。手动添加的技能只在本次运行中可用。选择只对当前对话生效，点技能标签即可移除。
- 回答模型收到选中的 SKILL.md 正文。Codex 同时收到 [`$技能名` 调用提示](https://developers.openai.com/codex/skills/)。需要独立脚本、浏览器、外部工具、写入权限或配套资源的技能可能无法完整运行。仅选用可信的技能。
- 附件支持文本、代码、DOCX、带文字层的 PDF。单次一个，最多 20 MB、80 页 PDF 和 60,000 字符。只提取文字。分任务模式不携带附件。
- 分类模型收到问题前 1,600 字符、文件名、选定技能名称和上轮类别。回答模型收到当前问题、所选技能正文和附件文字。确认窗口出现在分类完成之后。敏感内容请先核对两者的去向。
- 密钥和设置通过 [Windows DPAPI](https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 保存在 `%LOCALAPPDATA%\MindFerry\settings.bin`。同一 Windows 用户身份下的程序可能有权解密。请勿分享配置文件或提交真实密钥。第三方服务和 CLI 有独立的数据处理规则。
- 当前版本侧重文本问答。没有集成浏览器 Cookie 提取、云端同步、自动改写项目或跨模型共享完整会话。

## 从源码运行

在 Windows x64 的 PowerShell 中使用 Python 3.13，先克隆并进入本仓库。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest -v
python app.py
```

执行 `.\build.ps1` 生成 `dist\MindFerry.exe`。测试覆盖分配表、隔离和取消、临时文档读取、模型配置、协议格式、网络错误和托管进程生命周期。接口测试在本机回环地址返回模拟响应，不会调用付费 API。应用基于 Python、pywebview、pythonnet、pywin32、markdown-it-py 和 pypdf，依赖各自适用其原许可证。

## 许可证

[MIT](LICENSE) · 欢迎在 [Issues](https://github.com/YsxbTshe/MindFerry/issues) 反馈兼容性问题。提交前请删除密钥、私人路径、文件内容及其他敏感信息。
