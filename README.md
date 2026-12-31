# ThinkNova 视频制作工具包

### 3.1.99 首次配置 / First run

新店先看 [前置核对](workflow/intake97.md)。原稿先运行 `film-diagnose JOB`，不删除回执。未报价稿用同项目同运行号刷新规则，重排后重新独立审查；已有任务沿原任务号取件，不重复建单。

New stores: run `film-intake JOB --rules RULES`. Resume with `film-diagnose JOB`. Refresh only unquoted drafts within the original project and run. Preserve existing quotes, paid clips and receipts.

普通门店新稿先用 film-events JOB --project-key KEY --checkpoint startup --outcome passed 取得并同步运行号，读取 get_content_rules 后默认自主选题。题材库可选。已有片段不重领、不重下单。仅用 Ego Lite 发布。

Sync startup and project rules. Choose topics independently by default; claiming an idea is optional. Resume existing paid clips without reordering. Publish with Ego Lite only.

没有出片先用 `python toolkit.py film-diagnose "JOB.json"` 只读检查。未同步事件不等于完整历史；交付标记和非空文件不代表成片通过。无记录先查客户机最近执行时间、更新与登录，再对照后台。不要把缺记录当作重下单许可。
Run the command above in the toolkit directory with the original JOB path. It does not update, acknowledge events or order clips. Pending events are partial; confirm delivery separately. Check the schedule, update and login if no local evidence exists.

从客户工作区执行 `python .thinknova-run.py verify` 和 `python .thinknova-run.py doctor --json`。入口按安装配置检查更新，客户禁止改动时先取得授权。无需阅读源码。缺语音组件或本地模型缓存时先恢复依赖，不要重下视频订单。

在客户允许的 ThinkNova 连接里逐项核对：`get_toolkit` 读取工具包信息，不等于授权安装；`report_film_events` 发送本项目脱敏制作诊断，不上传影音或对白。被审批拒绝时说明工具名、目的地及用途，请账户持有人检查连接和审批设置；不循环请求、不绕过拒绝、不关闭全局保护。保留本地事件，仅对服务端已接受的 ID 确认。收费和发布始终单独授权。

Use the approved ThinkNova connection. Inspect tool and destination before approving. Toolkit discovery is not permission to install. Event reports carry production diagnostics, not media or scripts. If denied, preserve the job and ask the account holder to review permissions. Never bypass the decision.

Windows 首次安装可从客户工作目录运行工具包的 `install.cmd`。它在当前 PowerShell 进程调用同一安装和本机检查。Windows users can launch install.cmd from the customer workspace to run the installer and local checks.

[![ThinkNova MCP connector](https://glama.ai/mcp/connectors/top.thinknova.api/think-nova/badges/score.svg)](https://glama.ai/mcp/connectors/top.thinknova.api/think-nova)

日常入口 / Daily skills：[出片 / Produce](skills/produce/SKILL.md)、[剪辑 / Edit](skills/edit/SKILL.md)、[发布 / Publish](skills/publish/SKILL.md)。[历史快照 / Archived skills](rules/legacy-skills/README.md)用于按原版本恢复。

新门店片按修订 64 制作。主推项、一条已核实的可公开事实和收尾动作由客户确认后写进项目规则。新脚本逐段 4–6 句，盲审通过再报价，字幕使用逐句原文。服务器日计划携带与台词摘要绑定的盲审结果；本机自带计划可用 Codex 独立盲审和限一次改稿。已有任务按原规则续跑。

For new revision 64 store films, confirm the product or service, one verifiable public fact, and the viewer’s next action before quoting. Use 4–6 spoken lines per segment and an independent dialogue review. Subtitles use the exact script text and spoken timestamps. Existing tasks resume under their original rules.

工具包交付成片与待审包。自动发布推荐使用 **客户 AI 助理的原生定时任务 + Ego Lite**；工具包不再发布、登录社交账号或注册电脑系统任务。

## 安装与制作

从官方 GitHub 或 Gitee main 获取工具包，运行 `python bootstrap.py setup --json`。后续由客户工作区的 `python .thinknova-run.py` 在执行前自动更新；保留客户规则、记忆、素材、登录态和作品。安装不再下载发布用 Playwright Chromium 或 Google OAuth SDK。

核心依赖为 Python 3.10+、FFmpeg/FFprobe、libass 和中文字体；字幕识别使用本机 Whisper。Ego Lite 由客户 AI 助理独立使用，不影响核心制作。

完成工作区更新后，在客户工作目录运行：

```text
python .thinknova-run.py film-preflight
python .thinknova-run.py film job.json
python .thinknova-run.py doctor --json
```

新收费任务前用 `film-preflight` 检查 FFmpeg 渲染、字幕和本地转写运行时。单段已确认存在原生对白缺陷时，自动流程暂停后续新建单，已有素材保留。

Run `film-preflight` before new paid jobs to check rendering, subtitles and the local speech runtime. Confirmed dialogue defects stop new requests while preserving existing media.

只使用 ThinkNova 生成视频的原生对白。门店片禁止本地合成、静音或替换音轨；裁边界空白，添加字幕和片尾叠字。语速与自然停顿提示，不单独否决整片。损坏、黑屏、整片无声、严重错配和错误规格仍拦截。缺字幕时先复用已知台词，未知时保留预览并说明缺项。新默认策略 `native_dialogue_v1`，原58号灰度配置仍兼容。

`publish/dispatch.py --dry` 只准备本地文案与文件清单；其 `--execute` 及旧平台上传、登录脚本均已退休。实际发布由客户 AI 助理在 Ego Lite 完成，不使用本包发布器。

`toolkit.py doctor --json` 检查本机制作。旧 `automation.py doctor --json` 的 `automation_ready` 仅表示设备受控执行状态。普通发布在 Ego Lite 中核实成片、目标账号和现有授权，无需因设备未配对暂停。

普通门店片和短剧在每个镜头的 `dialogue` 中填写 `speaker`、`text`，可附目标 `start_seconds`、`end_seconds`。报价和建单保持同稿并带回报价指纹。时间窗是生成引导。成片报告的 `source_dialogue_timing` 使用未裁剪的源片时间轴，列出实际顺序、缺句和受剪点影响的对白。保留视频原声。需要保护专名或关键事实时填写 `dialogue_critical_terms`。只在确认片头可裁时，为镜头填写 `trim_opening_dialogue: true` 和需要保留的源片 `action_window`。

For standard store films and short dramas, use each clip's structured `dialogue` with speaker, approved text and optional target start/end seconds. Send the same lines and quote fingerprint when creating the clip. The result's `source_dialogue_timing` reports original-media timing, line order and cut risks. Keep the original audio, and use `dialogue_critical_terms` to flag ASR differences in names or key facts. Opening trims require an explicit `trim_opening_dialogue` and a protected source `action_window`.

## 自动更新与旧安装恢复

已有工作区入口时直接开工，由入口自动更新。旧安装尚未接入时，由客户助理首次运行 `python bootstrap.py update --workspace "<客户工作目录>" --json`。命令在原目录尝试安全更新；遇到源码冲突或完整性错误时自动准备官方干净副本。在客户工作目录执行不带 `--workspace` 的 `bootstrap.py update` 也会走同一条恢复流程。更新返回阶段用于定位克隆、完整性、依赖或运行环境问题。升级成功会在客户工作区安装固定入口 `.thinknova-run.py`。把既有定时任务里的工具包路径就地替换成 `python .thinknova-run.py film job.json` 等对应命令（工作目录使用客户工作区），保留现有时间、对话和请求号。以后入口自动检查并调用生效版本。新版直接执行制作、预检、诊断或发布交接命令时也先跟随工作区生效版本。用 .thinknova-run.py check-update 核对生效路径、版本和版本来源。已发布的旧脚本仍需助理首次接入，之后无需单独更新。两个官方源都不可达时，继续使用已验证的本机版本，版本状态显示未知。已知有新版但无法启用时会报告阻塞。旧 bootstrap 执行更新后如未返回 launcher，用实际生效目录的新版 bootstrap 再运行一次同一条更新命令。

遇到 `AUTOMATION_AUTHORIZATION_REQUIRED`、`AUTOMATION_PILOT_NOT_ALLOWED` 或旧制作入口时，就地更新原 AI 定时任务，用现有 MCP OAuth 连接报价、生成、取件，再调用 `python .thinknova-run.py film job.json`。普通制作无需配对。保留时间、对话和原请求号，先查当天已有任务。若当前助手的连接提示缺 `link_id`，先在受影响的助手中重连 ThinkNova，再验证只读查询。

修订 65 新版使用三段剧情示例 `render/templates/store-film-v65.story-plan.json`。仅在项目返回 `story_plan_version=1` 时，先提交整片计划再按段报价，同一计划贯穿建单和拼片。下载原片后，将同一份 `story_plan` 写入拼片任务，使用 `film_profile=store_v2`、`film_type=explainer`、`film_schema_version=3`，并把各段的原任务号、审查摘要、`planned_seconds` 和逐句稿复制到对应的 `clips`。片长按最终 1.25 倍估算。拼片从原声时间戳裁开场和接缝，无对白的过程镜头默认保留，若本机已核对有效动作起止可填 `action_window`（相对该段裁剪前的秒数）。交付报告记录实际规则、播放速度和接话空档。

## 成片诊断与自动复检

制作和巡检使用同一份 job.json。工具包记录失败原因，自动尝试字幕修复或原预览复检。可恢复的下载故障由 AI 助理回查原任务并取回原产物。

术语 ASR 未匹配或未检查只记提示。机器质检通过且满足现有发布授权的作品可继续发布交接。首片审核、客户要求的逐条审核及已确认的严重对白错误仍受原有检查约束。

每段取件后检查原生音轨，并按原任务号和素材摘要保留已确认的逐句时间戳。字幕缺项时仅复查对应音频区间；转写不可用时保留原声预览，并返回镜头和未对齐的句子序号。补拍只处理有缺陷证据的镜头，并沿用已批准的预算。

After download, the toolkit checks the original audio and saves line timings against the original task and source hash. It retries the affected audio window for missing timings and retains a playable preview with the original audio if recognition is unavailable. Retakes require evidence for the affected clip and an approved budget.

助理在开工前运行 `python .thinknova-run.py film-events job.json` 获取运行号，运行 `python .thinknova-run.py film-preflight job.json` 记录预检故障，报价和建单使用同一 `film_run_id`（服务器支持时）。制作结束时，即使失败，助理也运行 `python .thinknova-run.py film-events job.json`，使用 MCP 的 report_film_events 提交 events，随后只对服务端返回的 acknowledged ID 使用 `python .thinknova-run.py film-events job.json --ack EVENT_ID`（多个 ID 重复传入 --ack）。断网时留在本地，下次巡检继续递送。日志仅包含结构化诊断字段。

Use the same job path and film run ID for preflight, quotes, creation, and incident reporting. Relay pending events after every attempt and acknowledge only IDs returned by MCP. The toolkit records delivery only after the final file matches its quality receipt.

## 成片交付与发布确认

机器质检通过后，delivery_status=delivered 表示可交付成片。语音和画面复核列在 review_requirements，平台文案或授权待补列在 publication_status。先交付成片，再按需处理发布。若旧待审预览误用通用片型，`film job.json --recheck` 校验预览摘要后，从本机原镜头按门店片型重新检查，缺镜头时返回序号，沿用原任务取件。

When rechecking an old store-film preview created under the generic film profile, the toolkit validates the preview hash and reuses the original local clips under the store profile. Missing sources are reported by clip number.

只改文案或封面可再次运行 film，复用同一成片。旧安装已有成片和匹配的 .film.json 凭据时，用 python .thinknova-run.py film job.json --existing 生成当前交付包，不重新渲染或生成。

## 客户 AI 定时任务

由客户 AI 助理的原生定时任务复用现有 MCP OAuth 连接。按客户已确认的预算报价、生成与取件，再用工具包制作成片。无需申请试点、再次绑定设备或输入配对码。

旧系统任务的 tick / tick-produce / tick-publish 入口不再执行。将已有 AI 助理任务的制作入口改为 MCP 报价、生成、取件及工具包拼片，发布继续走 Ego Lite。旧系统任务不会被悄悄删除；需要时显式清理已知 ThinkNova 任务，客户作品和登录态保留。

发布前按客户现有确认范围核对作品、账号、标题、正文、标签、平台与时间；首次样片待审核。单个平台登录失败仅阻塞该平台，未知结果先核验，避免重复发布。

### 发布任务原地升级

制作、巡检和发布使用同一个客户工作目录。更新原定时任务的内容，沿用原时间和对话。在发布日之前把每个平台已确认的计划写入 publication-plan.json，并运行 `python .thinknova-run.py publication-handoff WORKSPACE publication-plan.json`。把返回的 reports 逐条通过 report_film_publication 上报。更新计划时，对已移除的目标先用原计划资料上报 confirmed=false。

每个计划记录 project_key、local_date 和 targets。每个目标记录 target_account、confirmed、UTC 格式的 due_at、window_ends_at，并按已经确认的发布授权填写 approval。首次或逐版审核使用 scope=version 和实际 film_sha256、copy_sha256。已授权日常发布使用 scope=standing，包含 first_film_reviewed=true、requires_per_version_review=false、content_review_pending=false。成片后填入 review-package.json 返回的 run_id，再同步一次排期。

实际到点后使用 Ego Lite 核对当前平台账号，运行 `python .thinknova-run.py publication-handoff WORKSPACE publication-plan.json --package REVIEW_PACKAGE --platform PLATFORM --observed-account ACCOUNT`。只有 ready_to_publish 才上传当前成片。submitted_unverified 时先核对平台作品，已发布则用 browser_receipt.py record 记录真实链接和时间。确认未发且仍在窗口内时，才以 --verified-absent 获取一次重试。failure_reason 使用稳定错误码，例如 LOGIN_REQUIRED。每个平台有结果后用工作区入口运行 `python .thinknova-run.py publication-receipt record RECEIPT PLATFORM EVENT_JSON`。先落盘，再自动同步。已注入连接器时优先原生上报，失败或缺确认自动走当前项目 OAuth 直连。sync=synced 即结束，禁止再报。每次巡检运行 `python .thinknova-run.py publication-receipt pending .`，自动补传后仅返回未确认项。若返回 receipt_bindings，助理用已有项目 OAuth 逐项调用 bind_film_production，原样传 arguments，确认项目匹配、production_bound=true 且 max_credits=0 后重试 pending 一次。无需客户复制密钥或确认。断网时保留队列。只传元数据，失败不重发作品。

### 已授权补拍

paid_retake 默认关闭。启用后，只对原质检报告定位到的严重故障准备用一次补拍。决策文件记录 authorized、remaining_approved_credits、segment_index、reason_code、tool 和已核对的 arguments。运行 `python .thinknova-run.py film-replacement job.json replacement-decision.json` 获取只读报价请求，调用 get_balance 后用 --quoted-credits 传回报价金额。收到 ready_to_submit 后，由 AI 助理使用返回的稳定 client_request_id 和 max_credits 提交，断网续跑复用同一请求号。取得结果后把实际 charged_credits 记录到原制作任务，并用 film-events JOB --record-stage generation --outcome passed --code FILM_PAID_RETAKE --task-no TASK_ID 上报。后台只统计该补拍请求号对应的实际结算积分。用新片重新质检。工作目录保留已用过的补拍授权和请求。

缺少 `publication-plan.json` 时，`publication-handoff` 返回 `PUBLICATION_PLAN_MISSING`。只用已有确认的项目、平台账号、授权和时段补齐计划。成片哈希及机器质检通过后可继续使用原片，仍按现有审核要求处理。

## English
If `publication-plan.json` is missing, handoff returns `PUBLICATION_PLAN_MISSING`. Prepare the plan from confirmed targets, authorization, and time windows. Reuse the existing machine-checked video and follow its current review requirements.
`toolkit.py doctor --json` checks local production. The legacy `automation.py doctor --json` reports controlled device readiness. For ordinary publishing, check the film, account, and current authorization in Ego Lite. Device pairing is unnecessary for this path.
For projects advertising `story_plan_version=1`, see `render/templates/store-film-v65.story-plan.json`. Quote each scene against the same whole-film draft. Assembly trims verified dead time using original audio and preserves silent visual actions. An optional `action_window` protects the verified action interval within a silent clip. The delivery report includes the actual revision, playback rate, and measured cadence.

This is a video-production toolkit. After the first workspace update, run `python .thinknova-run.py film job.json` from the customer workspace. It updates before dispatch and follows the active installation. Current direct production commands also follow the workspace pointer. The assistant migrates established schedules that still point at pre-routing copies once, keeping their existing timing and conversations. The check-update command reports the actual active path, version and source. Running a plain `bootstrap.py update` from the customer workspace also uses automatic recovery and keeps the source folder and customer state. Install with bootstrap.py setup --json, use the existing MCP OAuth connection for generation and the workspace film command for assembly, and deliver a review package. Store films must retain the original ThinkNova audio. Do not use local TTS, macOS say, muting, or replacement audio. Minor pace and pause deviations warn. Bad media, wholly silent films and severe dialogue mismatch still block.

Before quoting, check that the dialogue fits the requested duration. If FILM_DIALOGUE_OVER_CAPACITY identifies a segment, shorten its dialogue and update its captions together. The edit_timeline report records source in/out points and the remaining dialogue gap at each join.

Scheduling and publishing use the customer's AI assistant's native timers and Ego Lite. The toolkit installs no OS tasks and no longer supplies active upload/login implementations. Old commands return migration guidance. Reuse MCP OAuth for quotes, generation and downloads, then use the toolkit to assemble the video. Keep the confirmed budget and existing idempotency keys. No pilot or device pairing is needed. No platform OAuth or browser login is required for creation. Preserve customer memory, assets, platform sessions and work during upgrades.

修订 65（以 MCP 返回的生效修订为准）：主推项、一条已核实的可公开事实、一个行动指引，缺一就只问缺项，保存确认后的项目规则再报价。多段固定同一获授权人物板，用 edit_image 备竖屏首帧再 animate_image。4–8 句覆盖生效时长的 80%–93.33%，对白只用原生音轨，字幕源自逐句稿。店员可对镜头说咨询动作。段内与段间长空档先从原素材剪，保留可靠对白和动作。已有任务复用原任务号。

Revision 65 applies when active on MCP. Ask only for missing facts before quoting: featured item, one verifiable public fact, and one viewer action. Use a shared approved continuity board, portrait first frames, and native dialogue only. Write 4–8 lines filling 80%–93.33% of the effective duration. Trim verified unwanted gaps and re-time exact-script captions. Resume existing tasks as recorded.
