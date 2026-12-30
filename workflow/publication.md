每次巡检从项目工作目录运行 python .thinknova-run.py film-recover . --project-key KEY。先接今天，再查含今天近 7 天，只取原单、复剪、复检，不补发过期片。仅今天已有该项目制作授权和明确单片、日、周上限时，原命令附加 --execute --film-budget F --daily-budget D --weekly-budget W（用原上限，禁止推算授权）。仅服务端确认原单耗尽且退款并允许补段时可补一次。原请求不明先查，不换号。resume_preflight 用原 JOB 预检并沿用原请求；将本片已复核的 material_root 和 material_refs 存入 JOB 同目录 reviewed-materials.json，巡检自动走 film-resume --bind-materials。规格变化按报价可用组合重检，未定稿只修一次再换备用稿。use_existing_oauth 用现有连接 film-direct 绑定，回到同一巡检。保留客户暂停、审核、排期和 Ego Lite 发布边界。
Each patrol runs film-recover from the workspace. Restore existing work first. Only supply execution flags with existing explicit caps. Never pay for past work or publish expired slots. Resume preflight with the original ID, recheck supported specs, revise once before using an alternate draft.

## 定时与发布交接
- 每个平台有结果后用工作区入口运行 `python .thinknova-run.py publication-receipt record RECEIPT PLATFORM EVENT_JSON`。先落盘，再自动同步。已注入连接器时优先原生上报，失败或缺确认自动走当前项目 OAuth 直连。sync=synced 即结束，禁止再报。每次巡检运行 `python .thinknova-run.py publication-receipt pending .`，自动补传后仅返回未确认项。若返回 receipt_bindings，助理用已有项目 OAuth 逐项调用 bind_film_production，原样传 arguments，确认项目匹配、production_bound=true 且 max_credits=0 后重试 pending 一次。无需客户复制密钥或确认。断网时保留队列。只传元数据，失败不重发作品。
每小时巡检先接续当天创作。已有任务就取回原结果；无任务时，先修现有草稿。没有草稿就用一条已确认的公开事实和一个已确认的行动写一份备用稿，保存后运行本机脚本预检。有可用盲审时使用一次，修订 64 的表达建议只记录。只修失败的句子，必要时改成一个更简单的主题。未通过前停在本地，不重复报价；只有具体关键事实或行动确实缺失才询问客户。发布时段只控制上传，白天照常继续创作。
先核对客户AI助理支持原生定时和本机执行；不支持则只做手动制作，不宣称任务已登记。
Check that the customer AI supports native timers and local execution; otherwise keep manual production and never claim a task was scheduled.

- 客户 AI 助理用原生定时功能和已有 MCP 连接，按已确认预算报价与生成，再调用 `python .thinknova-run.py film job.json` 制作。沿用原项目、当天请求号及对话；无需试点或设备配对。
- 发布任务由客户 AI 助理另行创建，使用 Ego Lite 核对实际账号、成片版本、文案、披露与现有授权后操作。结果不明先核对已发作品；单个平台失败只影响该平台。
- 不调用已退休的 enable-youtube、tick、tick-produce、tick-publish、install 或平台发布脚本；旧入口只返回迁移说明，不生成、不上传、不安装。遇到旧制作命令、AUTOMATION_AUTHORIZATION_REQUIRED 或 AUTOMATION_PILOT_NOT_ALLOWED，自动更新原 AI 任务的执行方式，先查当天原任务，旧系统任务可用显式清理命令移除，仅限已知 ThinkNova 任务。
- 本包不持有客户平台 OAuth Token。凭据不写提示词或 memory。只记录任务号、文件位置、用户偏好、确认范围和客户 AI 提供的实际发布结果。

Run publication-receipt record RECEIPT PLATFORM EVENT_JSON via the workspace launcher after each platform result. The toolkit persists first, tries the injected native connector when available and falls back to project OAuth direct sync on failure or missing confirmation. Never resend synced receipts. Run publication-receipt pending . during patrol to flush outstanding revisions. For receipt_bindings use the existing project OAuth connection to call bind_film_production with each arguments object unchanged. Check production_bound=true, matching project and max_credits=0, then retry pending once. Keep offline receipts queued. Metadata only. Never re-upload a post or request credentials.

Hourly patrol resumes today's production before checking the publish window. Recover original tasks if they exist. Otherwise fix the draft, or save one simpler local fallback using a confirmed fact and action. Use standard generation by default. Keep the chosen workflow for existing tasks. Run local capacity preflight before quoting. Under revision 64, try the independent editorial review when available and record its remaining notes. Record the exact missing input or unresolved line if the fallback is blocked.
