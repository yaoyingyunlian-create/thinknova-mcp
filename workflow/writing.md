## 新稿 / New drafts

普通门店选定事实卡后优先用 film-writing JOB --batch。赛事和无对白品牌片保留所选主题。普通短剧用 story_seed 启动 film-writing JOB。仅发送可公开的创作资料。若返回 tool=write_film_script，助理通过 MCP 执行并用 film-writing JOB --writer-response RESPONSE.json 接回。工具缺失或 local_fallback 时直接沿用本地写法。不要因编剧建议重审、重报价或重建单。

Use film-writing JOB --batch after selecting a store fact or event/music topic. For fiction start film-writing JOB with story_seed. Share only public creative facts. If prompted, call write_film_script once and import via --writer-response RESPONSE.json. Missing tool or local_fallback means continue locally. Never restart review or paid work for writing advice.

## 普通短剧 / Standard fiction

After official script preflight is ready, do not repeat editorial checks. Recover unfinished work first. Assemble matching originals, query task_batches, and reconcile uncertain requests. Never mix drafts or spend on review opinions.

普通短剧优先按同项目 get_content_rules 返回的 project_purpose=fiction 识别。JOB 保留该字段；不套门店六步、三地点、卖点卡或到店结尾。单场可多镜，locations 只记真实地点。直接运行 python .thinknova-run.py film-preflight JOB.json --script-only。status=ready 后执行 post_preflight。先查本项目未交付作品，有完整原片直接拼片，有任务按 task_batches 分批回查并取件；请求不明只对账。不跨稿混剪，不因独审意见补拍、换稿或申请新预算。确认缺段后才按原授权询价。盲读、独审、重复提示仅供优化，无需双过、反复退稿或凑地点。已建单先查原单，仍遵守预算、媒体质检和发布授权。
普通短剧先预检，别先等双审。若本轮已有退稿，保留原稿，选最完整一份，只修具体动作或因果一次，不循环换题。ready 后按 next_action 续原单或只读报价。报价秒数用 quote_duration_seconds 的整数。尊重本人明确暂停、审核、授权和预算。
Fiction: preflight first. Salvage the strongest existing draft, fix concrete action or causality once and stop cycling reviews. Follow next_action and integer quote_duration_seconds. Respect explicit holds, review requirements, permissions and budgets.
For ordinary fiction retain the matching project_purpose=fiction. A single location may span multiple shots. Skip store steps, cards and closing requirements. Run film-preflight JOB.json --script-only. On ready use the standard video quote flow. Blind reads, independent opinions and repeat warnings are advisory. Preserve original tasks, budgets, media checks and publishing permissions.

每段提供 duration_seconds 和 dialogue（speaker、text）。无台词段提供画面动作 storyboard[].action 或 prompt。需要观众视角时可用 film-audience-context，按镜头填 framing、action、dialogue_indexes；这个命令只提取内容。不要用门店专用的 --quote-segment；按 workflow/film-direct.md 用普通视频 --request 或原 MCP 工具。不得修改已报价或已归档的旧稿。
Supply duration_seconds and dialogue (speaker, text) per clip, or an action or prompt for a silent shot. Optional film-audience-context uses framing, action and dialogue_indexes and gives no verdict. Use standard video --request or MCP, not guided --quote-segment. Keep quoted or archived jobs unchanged.

## 门店新稿逐条核验 / Store script evidence and progress

3.1.99：先用 `film-worklist . --project-key KEY --intent continue` 选稿；明确另写用 `--intent new`，新建独立目录。普通剧情片按阶段查阅 [写稿检查](writing93.md) 和 [原片复核](source-review93.md)。本地检查 93 与新稿独立审稿 96 不替代服务端策略 92。MCP_RULES_UNAVAILABLE 或 MCP_RULES_STORAGE_UNAVAILABLE 时，保留支持编号，以 preflight/failed 和原错误码上报 support_reference，不带 task_no，联系支持，不虚构规则或继续报价。
For ordinary new stories follow writing93.md and source-review93.md. Keep server policy 92. On rule storage failure report only the support reference and preflight error code without a task number; stop before quoting.

普通新稿：get_content_rules 传项目 project_key 和 film_run_id（下方 run_id）；仅客户明确指定本次拍法时传 request_direction，不传隐私。核对 writing_policy_revision=92、writing_policy_digest 和 writing_policy 原文。无项目的单账号省略 project_key。先按第 1 步存快照，再进入 film-writing；缺摘要先核实服务版本，不自造摘要。见 workflow/materials.md。
New standard drafts: send the current project and film_run_id to get_content_rules, save its business result locally and run the snapshot command below before film-writing. Only send explicit one-off direction. Do not override privacy or reuse another run's digest.

仅新稿。先固定本片 JOB 路径，用 `python toolkit.py film-events JOB` 取得 run_id，按下文已有 OAuth、项目、预算和版本要求读当前项目的 get_content_rules。把返回的业务对象（非 OAuth、请求头或会话）放在本机私有 RULES.json；不要把账号项目列表当成指定项目。下列路径均为本机 UTF-8 文件：

1. 动笔前 `python film_rule_check.py snapshot JOB RULES.json --project-key KEY`。仅无多项目、返回 project_key=null 时用 default。读 JOB 同目录的 `.文件名.rule-check.json`，复核 version、defaults_revision、各项来源与本地已确认约束。account 不等于客户确认，来源不明不擅改。事实库是选材依据，不强制把全部卖点塞进一稿。规则读取失败记待核，不沿用别项目快照。
2. 写完将分镜动作、台词、位置与收尾按行放入 DRAFT.txt；运行 `python film_rule_check.py worksheet JOB DRAFT.txt REVIEW.json`（新文件）。编剧逐条对照商品卖点、如何实际展示、位置、最后行动和每条禁令，判断语义而非关键词。仅填 status（满足/未满足/无法核实）、line（从 1 起）、quote（该行连续原文）、reason（判断依据）。示例：`{"status":"未满足","line":3,"quote":"店员端出茶杯","reason":"全稿仅端杯，没有要求的冲泡动作"}`。缺规则、缺依据或依赖成片时填无法核实并说明，勿编证据。禁令要通读全稿，不能凭未命中一个词判满足。
3. `python film_rule_check.py check JOB DRAFT.txt REVIEW.json` 核对项目快照、稿件和引文，语义由编剧负责。改稿或换版重建核对表。只在本地保留逐条依据，不进生成提示、上传包、日志或邮件。画面另据真实原片、时段和质检记录复核，不用剧本冒充实拍。核验结果只作建议，不改规则、不新增报价门槛，也不解除原有授权、质量或预算要求。

## 新稿起点 / Start new drafts here

普通门店新稿固定项目和运行号，先核实规则与资料，自主选题。题材库可选：仅启用时调用 MCP `claim_film_idea(project_key, film_run_id)`，把 idea 原样保存到 JOB.film_idea。空库正常自选；请求状态不明同号核实，不重领。
Choose one topic independently by default. Claim only when using the optional library. Keep the original result, resolve uncertain requests within the same run, and never treat story ideas as confirmed facts.

新稿和内部样片从 `film-writing JOB.json` 开始。经工作区启动器执行 `film-step-context JOB.json` 查看下一步；可用 `--step 4` 单看指定步，不写 JOB、不补证。只读对应章节，不用重复加载全库。

按原流程 `film-writing JOB.json --complete 1` 后，可继续逐步执行，或填好第 2–5 步后运行一次 `film-writing JOB.json --batch`。按 issues 中的原因、步号及明细一起修正再跑。只保存连续通过的步骤，后续排查不算通过。第 4 步按 JOB 的 speech_language 和真实对白估时。核对选题、开场及分镜后，第 6 步仍须独立盲读和审稿，完成后再预检。旧稿按原快照续做。

Use film-step-context for the current rule only. After step 1, use --batch for steps 2–5 or keep --complete N. Fix grouped issues together. Never skip independent review or preflight. Resume existing work under its original snapshot.

新门店稿先从本地资料取事实、品牌、许可和客户原话。旧模板的片型和版本不决定新片流程。手动、定时及巡检都执行 `python .thinknova-run.py film-preflight JOB.json --script-only`。返回 writing 时由助理按 next 填当前步并续跑，不把缺步骤交给店主。独立复核必须有真实证据。ready 后执行 python .thinknova-run.py film-preflight JOB.json --quote-segment 1 --quote-input shot1.json（逐段换编号）。shot1.json 只补缺的 prompt、reference_asset_ids（首帧第一）、全片同一 continuity_asset_id 和已有 client_request_id。原样用输出的 get_balance 值调用 MCP。保存回执后原命令加 --quote-response reply.json，拿到 quote_check 再核预算。不得手拼 video_quote_fields 或改片型。图片报价不带视频字段。已有报价、任务或原片用原记录接续。
For new store films use local facts, permissions and confirmed preferences. Run film-preflight JOB.json --script-only for manual, scheduled and recovery work. Complete the returned writing step from local sources and resume. Run film-preflight JOB.json --quote-segment 1 --quote-input shot1.json per segment. Supply missing prompt, reference_asset_ids (first frame first), continuity_asset_id and existing client_request_id. Send the get_balance object unchanged. Repeat with --quote-response reply.json and require quote_check before checking the budget. Keep the selected film form. Preserve existing quotes, tasks and media.


每天先回看当前项目最近一条的顾客、开场画面和主讲卖点。新片换顾客和具体情境，店员按本条剧情选角，授权商品可复用。项目通过 shop_profile.staff_casting 选择 fixed 且有授权参考图时，复用固定店员；同一个真实地点可换区域、时段或正在做的事。旧双人参考只可提取固定店员。给每条新顾客单独备图，同一条片各镜共用。只有重试原任务才继续沿用旧镜头和请求号。

Protect confirmed facts, permissions, privacy and owner instructions from all sources, including `AGENTS.local.md` and `video-content-rules.md`. Apply platform standards over old templates. For ordinary preferences use server project, local project, account, defaults in that order. Respect `creation_rule_precedence`; only declare applied prompt preferences in `local_visual_rule_fields`, identically in quote and create. Do not auto-edit customer files.

For revision 64, run `film-preflight job.json --script-only` with segment durations and dialogue. Use its segment capacity range and review issues to revise the draft locally. A capacity pass covers only timing. Revision 64 treats independent editorial feedback or unavailability as advisory after the hard checks pass. Keep the original script for existing tasks, and reuse the prior diagnosis while an unchanged draft is blocked.

For a new work, read the project’s latest customer, opening and selling point. Choose a visibly distinct fictional customer and a different situation. Use story-appropriate staff and keep approved products. Reuse a staff reference across films when the project selects fixed casting, and reuse today’s cast within the same film. Keep model-generated dialogue, add captions and check media without automatic speech retiming. Pace and natural pauses warn; unusable media and severe mismatch still block. Run python .thinknova-run.py film-preflight before new paid work. Keep fetching and rechecking existing work if the preflight fails. Preserve previews and resume checks. Proceed with one verified fact and an approved viewer action. Use clearly illustrative scenes when real product photos are missing; omit unverified SKUs, packaging, efficacy and stock. On MCP_PROJECT_NOT_FOUND, list the account projects, resolve only a verified match, and continue retrieving existing tasks by ID. Use local project preferences first and server defaults for missing values, with approved facts, references and budgets; quote before charging and reuse stable request IDs on retries. After the first successful workspace update, use `python .thinknova-run.py <toolkit-command> …` in the customer workspace. It updates before running and uses the active installation. Migrate hard-coded paths in existing assistant schedules once and keep the current times, conversations and request IDs. The current release also routes direct production commands through the updater. Copies predating automatic routing still need the one-time workspace migration.
仅库存明确为空时按 81 号规则选三个九宫格候选并核对时事卡。两条路径均用可核事实卡、逐镜表和原生对白，普通剧情 96 按故事选择 3–12 段。已有任务按原快照续做。
Only an empty inventory uses three revision-81 candidates and topical checks. Both paths require sourced facts, a timed storyboard and native dialogue. Resume existing films under their stored revision.
