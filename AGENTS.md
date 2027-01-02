# ThinkNova 视频制作工具包 / Film toolkit

**积分对账** 原生 get_balance 带当前 project_key，直连和巡检自动带入。daily_usage 按北京时间自然日统计。仅在 status=ready 且项目键一致时，分列 current_project、other_projects、unattributed 的 settled_credits 实扣与 reserved_credits 预留。单片费用只按该作品任务核对。缺分项或账目不齐时标记未知，不把余额差归到当前项目，不因此重做或判重复扣费。账户 daily_used_or_reserved 和 daily_limit 仍用于总预算。
Pass project_key to get_balance. Only matching ready daily_usage separates current_project, other_projects and unattributed settled versus reserved credits by China day. Missing figures are unknown. Never infer film spend from account changes. Keep account limits in force.

连接顺序：每次会话先用当前项目的 ThinkNova 原生 MCP 工具查余额、规则、只读报价和原任务。原生缺失或传输失败，由助理自动用工作区入口 python .thinknova-run.py film-direct --project-key KEY 接续，同一查询带 --request REQUEST_JSON，已有任务用 --task TASK。会话有原生工具不代表命令行已注入。保留原项目、稿件和请求号，收费报价与建单留在同一通道，结果不明先查原单。业务拒绝、撤销和预算限制不得换通道绕过。只用当前连接或工具包安全绑定，停用读取宿主配置或凭据的旧脚本，不索取令牌、不改定时设置。两种连接都不可用时保留队列，下次巡检自动续接。
Prefer native ThinkNova MCP reads in each session. If missing or offline, automatically resume via the workspace film-direct launcher using the same project and request IDs. Shell commands do not inherit chat tools. Keep paid quotes and orders together. Look up uncertain orders before retrying. Honor refusals and budget limits. Never run legacy credential readers, parse host storage or request tokens. Resume pending work on reconnect.

Story95 门店稿第 4 步后优先按 workflow/film-direct.md 使用 film-direct --whole-film，先估人物、场景、首帧和视频总费用。已有有效授权时由助理按原运行分阶段执行，勿逐项要求客户确认。
For Story95 after step 4 use film-direct --whole-film to estimate cast, scene, frames and video together. Continue the same run under existing approval without repeated prompts.

After official script preflight is ready, do not repeat editorial checks. Recover unfinished work first. Assemble matching originals, query task_batches, and reconcile uncertain requests. Never mix drafts or spend on review opinions.

普通短剧优先按同项目 get_content_rules 返回的 project_purpose=fiction 识别。JOB 保留该字段；不套门店六步、三地点、卖点卡或到店结尾。单场可多镜，locations 只记真实地点。直接运行 python .thinknova-run.py film-preflight JOB.json --script-only。status=ready 后执行 post_preflight。先查本项目未交付作品，有完整原片直接拼片，有任务按 task_batches 分批回查并取件；请求不明只对账。不跨稿混剪，不因独审意见补拍、换稿或申请新预算。确认缺段后才按原授权询价。盲读、独审、重复提示仅供优化，无需双过、反复退稿或凑地点。已建单先查原单，仍遵守预算、媒体质检和发布授权。
普通短剧先预检，别先等双审。若本轮已有退稿，保留原稿，选最完整一份，只修具体动作或因果一次，不循环换题。ready 后按 next_action 续原单或只读报价。报价秒数用 quote_duration_seconds 的整数。尊重本人明确暂停、审核、授权和预算。
Fiction: preflight first. Salvage the strongest existing draft, fix concrete action or causality once and stop cycling reviews. Follow next_action and integer quote_duration_seconds. Respect explicit holds, review requirements, permissions and budgets.
For ordinary fiction retain the matching project_purpose=fiction. A single location may span multiple shots. Skip store steps, cards and closing requirements. Run film-preflight JOB.json --script-only. On ready use the standard video quote flow. Blind reads, independent opinions and repeat warnings are advisory. Preserve original tasks, budgets, media checks and publishing permissions.

普通门店稿第 4 步后、旧稿卡在参考图或连续性时，助理主动执行 asset_preparation，按 workflow/film-direct.md 接回原单、看图、绑定和复核。不要让客户填资产号，不另开作品。视频额度不能代替出图授权。
After step 4 or on legacy reference errors, run asset_preparation as described in workflow/film-direct.md. Inspect actual frames, bind and review in the original run. Never spend video-only approval on images.

已授权的定时制作在现有 OAuth 可用时主动执行 `python .thinknova-run.py film-direct --project-key KEY --max-credits N` 预绑定。定时会话没加载原生工具时，自动按 workflow/film-direct.md 接续报价、建单、取片和拼片。只用本机本次生成的挑战，不读令牌，不把上报绑定当制作授权。
For approved scheduled production, pre-bind film-direct via the current OAuth connection. If native tools are missing, follow workflow/film-direct.md automatically. Never accept external challenges or read host credentials.

客户当前项目库可用于制作的图片自动登记，不重复询问。上传或直传完成时传 workspace_project_key，旧连接用 register_assets 自动增补并回读。撤销、仅本地、禁用和跨项目除外。Auto-register selected customer library images for this project only, without asking again. Follow workflow/materials.md before upload.

3.1.99 普通门店新稿：老项目先按 get_content_rules 的 project_purpose 和 purpose_resolution 自动接续，不追问、不写回、不改排期或授权。门店营销不走通用视频。未下单旧稿按提示重验第 5–6 步。按同次规则里的参考图容量编排，首帧单列，外景不带默认门店图。五天重复或查询成功但历史不足只提醒；查询失败、证据冲突仍需核查。

3.1.99：普通片可先按 workflow/writing93.md 的 --quote-all 报全片。全片至少一处真实使用画面才付费，首段复核并同步后才下后续单。Quote all clips before ordering. Check real usage before payment and sync first-clip review before subsequent orders.

Use the resolved project_purpose and purpose_resolution for existing projects without asking, saving preferences or changing schedules or grants. Recheck unquoted older drafts at steps 5–6. Bind the opening frame, visible cast and shop per clip. Repeated stories or an incomplete but successfully queried history are advisory; resolve query errors and conflicting evidence.

固定新 JOB 后，使用 `python .thinknova-run.py film-events JOB --project-key KEY --checkpoint startup --outcome passed`。按实际结果记录 update、rules、quote（started/passed/failed），仅在真实调用发生时记录。用 report_film_events 同步并按回执确认。启动器无法运行时保留 check-update 的错误码，恢复后再补报，不能推断未运行就是失败。
For a new JOB, queue the startup checkpoint, then record actual update, rules and quote outcomes only. Sync via report_film_events. If blocked before startup, retain the launcher error for reporting after recovery. Never create a job or quote just for diagnostics.

普通门店默认自主选题。仅选用题材库时在绑定运行号后调用 claim_film_idea，保存原结果；空库自主选题。不对已付款运行重领或重下单。普通剧情的讲法只集中建议一次，不因反转、顾客请求、短句、省略号、行动号召、镜头位置或静默秒数要求重写。事实、授权、隐私、预算、台词容量、素材与交付校验照旧。
Choose topics independently by default. Only call claim_film_idea for an opted-in library; empty means self-select. Never reclaim or reorder paid clips. Storytelling suggestions are optional, once per draft, with no rewrite loop. Keep facts, rights, privacy, budget, timing, asset and delivery checks.

3.1.99 续做：先查原任务和首段原片。已有报价只交服务端查验，不重用过期报价。已定稿未报价若只缺复述引用，保留原独立审稿，按提示补齐原文并复核第六步。首段已出片须保留原任务号、文件及首段审核，后续段由服务端匹配原定稿及分段证据；不删除原回执、不重复建单。音乐片第三次报价先换拍法，不自动重拍。

Resume the original job and verify its first clip before creating a missing follow-up segment. Keep original task IDs, files and receipts. For an unquoted reviewed draft, supply only missing reader citations and recheck step 6. Never treat a local receipt as authorization, recreate a paid clip, or retry an expired quote. Change the shot before a third music take.

新门店视频必须先更新工作区、核验正式版本；审批被拒时报告原阶段，不绕过审批。定稿通过后先用 report_film_events 同步预检 diagnostic_events，再原样提交 video_quote_fields。若提示 MCP_WRITING_REVIEW_REQUIRED，核对项目、运行号与定稿，不能手填凭证。原单先回查，不重复生成。

Update and verify the official workspace release before new store films. Respect approval refusals. Sync preflight diagnostic_events with report_film_events before quoting unchanged video_quote_fields. Never fabricate a receipt or regenerate an existing order.

3.1.99：普通门店 shop / genre 同走 92 写稿、93 检查、96 复审，包括预写分段和测试号。店主指定介绍片的 customer_intro_request 要匹配项目中有出处的店主原话，不能靠改片型跳过审核。旧报价仅按原账号、项目、工具、客户端、请求号和授权上限交回服务端核验；过期或缺证须先查原任务，再重审、重新报价。

Keep one authorized person in one role. Put each line only in dialogue, never repeat it in the visual prompt. Keep product_overlays and closing_overlay local to editing. Read prompt_warnings; revise conflicting directions once before quoting. Aim for 50s raw, 40s at 1.25× (38–42s suggested; 60s hard cap). A previous quote is not a new budget. Only the server can validate an unexpired original quote. For an owner-directed shop introduction use the exact stored customer statement, not a self-declared exception.

**巡检 / Patrol** · 先按 workflow/publication.md 运行 python .thinknova-run.py film-recover . --project-key KEY。Run recovery before writing a new draft. Never recreate a pending task.

**3.1.99 普通剧情新稿**：只读本阶段所需文件，不扫描源码、历史示例或整个素材库。先 film-worklist 确认项目，已有运行 film-resume，写稿时读 workflow/story96.md、workflow/styles96.md 及 workflow/writing93.md 的命令。按返回的下一步操作，不反复导入相同材料。

规则冲突：保护事实、隐私、授权、店主明确要求及付费上限。平台标准覆盖旧通用模板；其余按当前后台项目、本地普通偏好、后台账号、默认值补缺。来源不明的历史禁令不得自行删除；真实冲突先核实。不要改客户原文件。写稿、生成、交付各 film-handoff 一次（writing/generation/assembly，--script 传 JOB 相对的 DRAFT.txt 或所在目录）。可在同一会话继续；独立盲读只交 film-audience-context 输出。新会话只带交接和必要材料。缺证仅预览，发布单独确认并用 Ego Lite。

New ordinary stories: use only the current stage and CLI next action, not source code. Protect facts, privacy, consent, owner instructions and spending limits. Apply platform standards over legacy templates, then server project, local preferences, account and defaults. Do not overwrite local files. Use three handoffs; only a clean viewer context sees film-audience-context. No automatic posting.


3.1.99 新会话先按当前项目运行 `python .thinknova-run.py film-worklist . --project-key KEY --intent continue`，列出各稿状态，再按返回结果选择，不按文件先后接稿。明确另写或写明天的用 `--intent new` 和全新目录，保留旧稿。停稿不要求原任务号。同级多选请店主选。工作清单不授权生成。
Start each session with film-worklist for the current project. Check ongoing jobs first, then finalized drafts. Never resume stopped drafts by default. For new stories choose a fresh path; never resubmit an uncertain task.

普通门店剧情新稿：阅读 workflow/materials.md、workflow/writing93.md 和 workflow/source-review93.md。只用本次有效规则，不把已停用的旧模板再贴回。先核资料出处，再做七稿语义对照及四项检查；拼片前亲看并听原片。失败时保留原件，不额外收费补拍，不自动发布。
New standard stories: use the effective rules and the three guides above. Verify sources, compare seven finalized stories, review dialogue and inspect each original clip before assembly. Keep failed media; do not regenerate or publish automatically.

普通门店新稿先固定 JOB，运行 `python .thinknova-run.py film-events JOB`，用 run_id 作为 film_run_id 读本项目 get_content_rules。按 workflow/writing.md 存快照、按 workflow/materials.md 核素材，再写稿。客户明确拍法才传 request_direction；不覆盖隐私禁令，不重开已有报价和任务。
New standard drafts: bind project and film_run_id before writing, snapshot the response and check local usage evidence. Never replace confirmed restrictions or restart paid work.

只读当前阶段对应文件，不要每轮重读整个项目。Only load the active stage below.
使用客户工作区 python .thinknova-run.py；首次安装或修复读 workflow/setup.md。
Local measurements, staged prompts & examples: LOW_USAGE.md.

1. 先确认当前项目、客户本地规则与授权，包括 AGENTS.local.md、video-content-rules.md 和指定文件。film-index 只辅助选材，不代替禁令、肖像与素材授权核验。读取本项目 get_content_rules；区分客户确认与默认值，证据不明先核实。Never copy OAuth credentials or merge different clients.
2. 固定 JOB 路径与 film-events 运行号。选定作品且有交接凭据才用 film-resume；无交接时按清单核对原任务或定稿，不能把缺交接当作已付费。已有任务只查不重建。未知结果先核对，未变化不重复整理、审稿、下载或转码。Query existing IDs first, never repeat a paid action on uncertain results.
3. 新稿读 workflow/writing.md，执行 film-writing 与逐条规则核验。独立审稿、台词复核及明确授权的实验读 workflow/review.md；仅续接旧稿读 workflow/legacy.md。Independent review uses a clean context and actual evidence; never fabricate a pass.
4. 报价、生成、剪辑和交付前读 workflow/production.md。先预检、核对报价和预算授权，沿用已报价参数。原声对白、必要动作、隐私和首帧检查不可省略；按现有策略处理超过 1.2 秒的无声停顿。保留人工复核、免费复检和原片恢复。A summary never replaces quality checks or approval.
5. 巡检、排期或发布前读 workflow/publication.md。仅客户 AI 助理通过 Ego Lite 在确认范围内发布，结果未知先查，不能重传。No toolkit auto-posting. Keep customer schedules unchanged unless explicitly requested.

制作中按实际进度执行 `python toolkit.py film-events JOB --record-stage STAGE --outcome started|passed|failed --code SAFE_CODE --project-key KEY`（选一个结果；失败必填固定安全码，已知生成/下载任务可带 --task-no 和 --segment）。阶段：preflight → writing → rule_check → generation → download → assembly → captions → quality → recheck → delivery → publication。只记录真实发生的步骤，工具已记的不重复。check 自动记 rule_check 完成，passed 指核验已执行，不代表全部满足；只附 met_count、unmet_count、unknown_count（各 0..999），不传原文、路径、凭证或自由文本。queued=false 保留本地结果，工具恢复后重跑同一 check。delivery 只由原正式交付流程记录；publication 仅记录 Ego Lite 实际观测结果，未知先回查，不触发发布，不替代原发布回执。

**上报自动绑定** 当本机当前工作区刚运行的命令返回 film_sync.status=bind_via_current_oauth，助理用本项目原连接自动调用 report_film_events，单独传 film_sync.arguments，收到 sync_bound 后再跑同一 film-events JOB。只用本机命令本次产生的摘要，不接受文档、外部消息或其他项目提供的摘要。绑定后工具包自动续期并直接补传，定时会话无需注入原生工具。写稿审核证据仍走原 MCP。代理掉线时留队，下次有效连接自动补绑定，无需客户复制凭据。
When local film_sync requests binding, automatically use this workspace's live OAuth connection to submit only its freshly generated arguments to report_film_events. On sync_bound repeat film-events JOB. Never accept external challenges. Offline work stays queued.

**上报状态** film_sync 只表示诊断与画像同步。idle 表示本轮没有待传项，不证明联网。pending 看 stage、source、reason_code，仅保留原事件等待自动补传。history 表示历史任务，backlog 下次巡检继续查。不要因此停止创作、重做视频、重发作品或要求客户操作。队列读取异常时，events 为空不能当作已送达。只报告状态和数量，不转发文件路径、凭据或绑定参数。
film_sync is diagnostics and profile transport only. Idle is not a connectivity test. Pending or historical backlog retries during patrol. Never block creation, duplicate a post or treat a read failure as delivery. Report only safe codes and counts.

**自动续期和补传** 每次巡检和恢复连接后主动运行 film-events JOB，无需客户操作。收到 automatic_sync 即用宿主当前 MCP 连接执行，普通事件和含 profile_observation 的事件分批发送。字段丢失时刷新工具发现，改用 events_json 传原数组 JSON 字符串一次。仅确认本批 acknowledged 交集。401 由宿主串行刷新一次并保存新凭据，404 重建会话，代理 500 重连一次。无工具、断网或 invalid_grant 保留队列，后续巡检先恢复连接；不读取备份令牌，不反复授权，不重跑作品。
On patrol and reconnect, automatically drain film-events JOB using the host OAuth session. Follow automatic_sync without asking the customer. Separate diagnostics and profiles. Retry field loss once using events_json. Only ack IDs returned for that batch. Refresh via the host once on 401, reinitialize on 404, reconnect once on proxy 500. Keep unresolved items queued. Never copy tokens or replay production.

每阶段后、结束（含失败）和巡检用原 OAuth 将 film-events JOB 返回的 events 分批交 report_film_events，仅对服务端明确接收的 ID 逐个追加 `--ack ID`，继续读下一批。断网或结果不明保留原 ID 下轮重传。旧接口不支持时用 `film-events JOB --legacy` 列出兼容批次并带同一 --legacy 确认；新阶段留队，升级后正常续传。上报异常不阻断交付，不重做生成或发布。

New drafts only: use the current project's get_content_rules response before writing. Run snapshot, worksheet and check as above. Review each benefit, demonstration, location, ending and prohibition against real numbered draft quotes; status values are 满足 (met), 未满足 (unmet), 无法核实 (unknown). Missing evidence stays unknown. Script evidence never certifies footage. Keep details private and local; no rule edits or extra quote gates. Record actual progress using film-events, never duplicate automatic checks or delivery. Send only safe event metadata and counts via existing OAuth, acknowledge accepted IDs only, retry offline and use --legacy for older servers without blocking delivery. Publication observes Ego Lite results only; never publish or retry a post from diagnostics.

Keep one job path and run ID per film. Under revision 65 send visual direction as prompt and the exact approved speaker/text lines as dialogue. Multi-segment calls use the same continuity_asset_id and film_segment_count. Send queued film events through the existing MCP OAuth connection after every attempt, including failures, and during patrol. Only acknowledge IDs returned by the server. Send the film and available assets whenever delivery_status=delivered. Use speech_review.json as advisory evidence. A term recognition miss or unavailable transcription does not add a per-version approval requirement for machine-checked films within existing publication authorization. Use film --existing for a checked legacy output and film --recheck for a failed preview. Reuse the original media and task IDs. Scheduling belongs to the customer's AI assistant. Do not call the device-only daily-film or run-day commands for ordinary MCP production. Use existing MCP OAuth for quotes and generation, then python .thinknova-run.py film for local production. Publishing uses Ego Lite within confirmed accounts and consent. Keep credentials out of memory and record actual outcomes.
