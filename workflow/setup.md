## 首次使用与更新
1. 用现有 MCP OAuth 连接调用 get_balance、get_toolkit、get_content_rules。会员、预算及素材许可按服务端实际结果判断。
2. 缺工具包自动准备；已有 .thinknova-run.py 时直接用该入口，开工无需单独更新。尚未接入的旧安装由助理首次运行 bootstrap.py update --workspace "<客户工作目录>" --json。首次成功后，在客户工作目录固定用 `python .thinknova-run.py <工具命令> …`。它在每次执行前自动更新并切换到已验证版本。原 AI 定时任务只需就地替换旧目录和虚拟环境命令，保留排期、对话、作品与请求号。
3. python bootstrap.py setup --json；之后使用工具包 .venv 的 Python。核心制作不依赖平台登录、Google OAuth、Playwright 或另装 Chromium。Ego Lite 是客户 AI 的外部浏览器，可独立准备。
