<p align="center"><img src="mindferry.svg" alt="知舟" width="88"></p>

<h1 align="center">知舟 · MindFerry</h1>

<p align="center">让一个模型判断问题，把回答交给你指定的模型。</p>
<p align="center"><a href="https://github.com/YsxbTshe/MindFerry/releases/latest">下载 Windows x64 版</a> · <a href="#快速上手">使用说明</a> · <a href="LICENSE">MIT License</a></p>

![知舟的首次启动界面](docs/home.png)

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
| 论文科研 | 通义千问 | GPT | GPT |
| 代码开发 | DeepSeek | GPT | GPT |
| 其他问题 | 跟随默认 | 跟随默认 | Claude |

![按类型和难度设置回答模型](docs/routes.png)

- **调用顺序**为手动选择、优先关键词、模型分类或本地规则、分配表。手动指定和命中关键词会跳过分类。空格跟随默认回答模型。
- **调用次数**通常是一次分类和一次回答。即使两个角色使用相同模型，也会分别调用。使用本地规则可以省下分类调用。分类失败时改用规则估计并要求确认。回答失败不会自动换服务重试。
- **一次处理多个问题**时开启「分任务」，用单独一行的 `---` 分隔，最多 6 项，按顺序独立处理。不会自动拆解没有标记的复杂请求。单项失败时停止后续发送。
- **连续对话**仅携带同一模型的连续历史，可设为 0、1、2、4 轮。每轮最多带入问题前 3,000 字符和回答前 5,000 字符。关闭窗口后聊天清空。

## 接入方式

| 类型 | 用法 |
| --- | --- |
| 本机 Agent | [Codex CLI](https://developers.openai.com/codex/noninteractive/) 和 Claude Code。沿用本机客户端的身份验证，消耗对应额度。Codex 在临时目录中运行，使用只读沙箱并忽略用户级配置文件。Claude Code 关闭内置工具。 |
| 云端模型 | 预设豆包、OpenAI、Claude、Gemini、DeepSeek、通义千问、Kimi、智谱、MiniMax、腾讯混元、百度千帆、Grok、Mistral、硅基流动和 OpenRouter。模型与权限以服务商实际开放为准。 |
| 其他服务 | 新增连接，选择 OpenAI 兼容 Chat Completions、Responses 或 Anthropic Messages。填写基础地址，不要附加对话路径。可复制为新模型，另填密钥。同一厂商可用多个模型。 |
| 可选本地扩展 | 在「扩展包」启用 Ollama 和 LM Studio 预设。扩展仅包含配置，不下载模型或改动默认选择。首次访问默认 Ollama 地址会尝试启动已安装的服务。可读取已安装模型的 ID。 |

豆包请填写[火山方舟](https://docs.volcengine.com/docs/ark/chat-api?lang=en)的 API Key 和可用的模型 ID 或推理接入点 ID。网页登录和 API 密钥用途不同。若厂商不支持读取模型列表，直接填写 ID。部分模型需要非标准参数或专用协议，无法保证全部可用。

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

执行 `.\build.ps1` 生成 `dist\MindFerry.exe`。离线测试使用模拟响应，不会调用付费 API。应用基于 Python、pywebview、pythonnet、pywin32、markdown-it-py 和 pypdf，依赖各自适用其原许可证。

## 许可证

[MIT](LICENSE) · 欢迎在 [Issues](https://github.com/YsxbTshe/MindFerry/issues) 反馈兼容性问题。提交前请删除密钥、私人路径、文件内容及其他敏感信息。
