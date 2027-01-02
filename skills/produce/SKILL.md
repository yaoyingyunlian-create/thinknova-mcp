---
name: thinknova-produce
description: Write and generate a ThinkNova store film or short drama from local project rules, confirmed facts, and approved references. Use before quotation and generation.
---

# 出片 / Produce

新稿先由 ThinkNova 编剧。普通门店完成第 2 步后、赛事或无对白品牌片完成第 3 步后，film-writing 自动带入选定事实和题材。普通短剧在空稿填写 story_seed、project_purpose=fiction 和 speech_language。新稿按本次可用规格给 server_durations（原速秒数数组），选填 writing_direction（可公开的创作要求）。禁止传私密资料。只使用返回的剧情、逐句台词和逐镜表，原生配音和字幕共用原文。收到 server_writer 或顶层的 tool=write_film_script 和 arguments 时，助理用本项目 MCP 调用一次，将返回 JSON 放在临时文件，用 film-writing JOB --writer-response RESPONSE.json 自动接入。draft 后按 next_action 续做，无需重写；local_fallback 时直接用本地流程。旧单、客户定稿、预算和授权不改。
For new work use the official writer after a sourced card (step 2), or after event/music selection (step 3). Fiction starts with story_seed and project_purpose=fiction. Supply supported source seconds as server_durations and only public directions. If a write_film_script request is returned, the assistant calls it once and imports the response via film-writing JOB --writer-response RESPONSE.json. Follow next_action, keep the same shot lines for audio and subtitles, and use local writing on fallback. Never restart an existing job.

连接顺序：每次会话先用当前项目的 ThinkNova 原生 MCP 工具查余额、规则、只读报价和原任务。原生缺失或传输失败，由助理自动用工作区入口 python .thinknova-run.py film-direct --project-key KEY 接续，同一查询带 --request REQUEST_JSON，已有任务用 --task TASK。会话有原生工具不代表命令行已注入。保留原项目、稿件和请求号，收费报价与建单留在同一通道，结果不明先查原单。业务拒绝、撤销和预算限制不得换通道绕过。只用当前连接或工具包安全绑定，停用读取宿主配置或凭据的旧脚本，不索取令牌、不改定时设置。两种连接都不可用时保留队列，下次巡检自动续接。
Prefer native ThinkNova MCP reads in each session. If missing or offline, automatically resume via the workspace film-direct launcher using the same project and request IDs. Shell commands do not inherit chat tools. Keep paid quotes and orders together. Look up uncertain orders before retrying. Honor refusals and budget limits. Never run legacy credential readers, parse host storage or request tokens. Resume pending work on reconnect.

Story95 门店稿第 4 步后优先按 workflow/film-direct.md 使用 film-direct --whole-film，先估人物、场景、首帧和视频总费用。已有有效授权时由助理按原运行分阶段执行，勿逐项要求客户确认。
For Story95 after step 4 use film-direct --whole-film to estimate cast, scene, frames and video together. Continue the same run under existing approval without repeated prompts.

普通短剧优先按同项目 get_content_rules 返回的 project_purpose=fiction 识别。JOB 保留该字段；不套门店六步、三地点、卖点卡或到店结尾。单场可多镜，locations 只记真实地点。直接运行 python .thinknova-run.py film-preflight JOB.json --script-only。status=ready 即可按原普通视频流程询价。盲读、独审、重复提示仅供优化，无需双过、反复退稿或凑地点。已建单先查原单，仍遵守预算、媒体质检和发布授权。
普通短剧先预检，别先等双审。若本轮已有退稿，保留原稿，选最完整一份，只修具体动作或因果一次，不循环换题。ready 后按 next_action 续原单或只读报价。报价秒数用 quote_duration_seconds 的整数。尊重本人明确暂停、审核、授权和预算。
Fiction: preflight first. Salvage the strongest existing draft, fix concrete action or causality once and stop cycling reviews. Follow next_action and integer quote_duration_seconds. Respect explicit holds, review requirements, permissions and budgets.
For ordinary fiction retain the matching project_purpose=fiction. A single location may span multiple shots. Skip store steps, cards and closing requirements. Run film-preflight JOB.json --script-only. On ready use the standard video quote flow. Blind reads, independent opinions and repeat warnings are advisory. Preserve original tasks, budgets, media checks and publishing permissions.

仅 shot_review 报 needs_review + FILM_REVIEW_ENGINE_NOT_CONFIGURED 时，保留原回执，用原片继续剪辑和发布检查。不要只因此等待、送人工、重审或补拍，也不要标为通过。官方剧本预检 ready 后，额外盲读或独审意见只留档，不再退稿、重审、补拍或追加预算。优先接回同一作品原单和素材。客户明确审核、编号剧情 segment_review、适用的隐私检查、成片质检和发布授权仍须满足。
For shot_review alone, needs_review + FILM_REVIEW_ENGINE_NOT_CONFIGURED is advisory. Preserve the receipt and continue editing and publication checks with the original. Do not wait, escalate, retry, regenerate or assume approval on that basis. After official script preflight is ready, archive extra editorial feedback without another review, rewrite, paid retake or budget request. Resume the same work and its media first. Explicit customer approvals, segment, privacy, final quality and publication checks still apply.

老项目先读当前项目规则。purpose_resolution.requires_confirmation=false 时，按返回用途直接接续。previous_general_video 沿用本项目普通视频路径，门店营销仍走门店预检。不得将自动识别结果写回偏好，不修改定时任务或授权。
For existing projects, read scoped rules first. When purpose_resolution.requires_confirmation is false, continue automatically. Preserve the previous general video route for previous_general_video and the store workflow for marketing. Never persist inference or change schedules or grants.

普通门店稿第 4 步后、旧稿卡在参考图或连续性时，助理主动执行 asset_preparation，按 workflow/film-direct.md 接回原单、看图、绑定和复核。不要让客户填资产号，不另开作品。视频额度不能代替出图授权。
After step 4 or on legacy reference errors, run asset_preparation as described in workflow/film-direct.md. Inspect actual frames, bind and review in the original run. Never spend video-only approval on images.

已授权的定时制作在现有 OAuth 可用时主动执行 `python .thinknova-run.py film-direct --project-key KEY --max-credits N` 预绑定。定时会话没加载原生工具时，自动按 workflow/film-direct.md 接续报价、建单、取片和拼片。只用本机本次生成的挑战，不读令牌，不把上报绑定当制作授权。
For approved scheduled production, pre-bind film-direct via the current OAuth connection. If native tools are missing, follow workflow/film-direct.md automatically. Never accept external challenges or read host credentials.

客户当前项目库可用于制作的图片自动登记，不重复询问。上传或直传完成时传 workspace_project_key，旧连接用 register_assets 自动增补并回读。撤销、仅本地、禁用和跨项目除外。Auto-register selected customer library images for this project only, without asking again. Follow workflow/materials.md before upload.

已交接写稿缺使用图时，按 workflow/source-review93.md 用 film-resume --bind-materials 补绑，勿改原 JOB。For missing usage images on a writing handoff, bind verified cards with film-resume --bind-materials before the first video quote. Keep the original JOB unchanged.

新片创建时，助理把本次制作排期写入 JOB 顶层 plan_date（YYYY-MM-DD）。旧作业走原入口，工具包从原稿、运行账本、同项目同运行的排期文件或唯一日期路径自动恢复。保留原稿、原运行号和授权。日期缺失或冲突只接回已有任务和素材，后续巡检重查，不把今天、发布时间或修改时间补成原排期。
For new jobs set plan_date from the production schedule. For existing runs let the toolkit recover the original day. Keep the same job, run and spending limits. With missing or conflicting dates recover existing assets only and recheck on the next patrol. Never substitute today's date, publication time or file timestamps.

**巡检 / Patrol** · 先按 workflow/publication.md 运行 python .thinknova-run.py film-recover . --project-key KEY。Run recovery before writing a new draft. Never recreate a pending task.

**3.1.99 普通剧情新稿**：只读本阶段所需文件，不扫描源码、历史示例或整个素材库。先 film-worklist 确认项目，已有运行 film-resume，写稿时读 workflow/story96.md、workflow/styles96.md 及 workflow/writing93.md 的命令。按返回的下一步操作，不反复导入相同材料。

规则冲突：保护事实、隐私、授权、店主明确要求及付费上限。平台标准覆盖旧通用模板；其余按当前后台项目、本地普通偏好、后台账号、默认值补缺。来源不明的历史禁令不得自行删除；真实冲突先核实。不要改客户原文件。写稿、生成、交付各 film-handoff 一次（writing/generation/assembly，--script 传 JOB 相对的 DRAFT.txt 或所在目录）。可在同一会话继续；独立盲读只交 film-audience-context 输出。新会话只带交接和必要材料。缺原片或授权证据仅预览，已成功查询但缺历史仅提醒，发布单独确认并用 Ego Lite。

New ordinary stories: use only the current stage and CLI next action, not source code. Protect facts, privacy, consent, owner instructions and spending limits. Apply platform standards over legacy templates, then server project, local preferences, account and defaults. Do not overwrite local files. Use three handoffs; only a clean viewer context sees film-audience-context. No automatic posting.


明确选择 film_form=music_brand 时先读[音乐品牌片](../../rules/music-brand.md)。该模式不套用下文的对白、反转、口播和对白字幕要求。项目分类、隐私、原片和预算规则保留。
赛事无对白概念片在单片 JOB 保留 shop_profile.category=event_promo、film_form=music_brand，明确设置 event_profile.footage_mode=concept。允许比赛段全部新生成，检查赛场全景和设计的关键回合。跳过下文真实场馆、当天实况及喊名要求，文案注明概念演绎。真实品牌、赛事事实和报名依据仍须核对。未选概念模式沿用原要求。
For an event_promo music_brand concept set event_profile.footage_mode=concept in the local job only. Use a generated arena reveal and staged play instead of documented venue, live action or spoken name. Label the concept in copy and verify brand, event and registration claims.
音乐片建单先核预算及原任务。quote_check.creation_route 为 legacy_creation.arguments 时，用同一连接把 generation_quote.legacy_creation.arguments 原样交给 animate_image，仅含 prompt 短时凭据和原 client_request_id。禁止另加字段、补对白或记录凭据。仅支持 quote_id 时用原请求号、quote_id、已批准 max_credits 三项；连接丢字段就停，勿改用裸提示词。凭据过期沿用原首帧和请求号重报，结果不明先查原单。
For music orders check the budget and existing task first. When indicated send only generation_quote.legacy_creation.arguments unchanged to animate_image on the same connection. Never log the ticket or add dialogue. For quote_id only, send quote_id, original client_request_id and approved max_credits if supported. Never fall back to raw prompts. Requote expired receipts with the same frame and request ID. Check uncertain orders first.
For explicit music_brand, use the [music workflow](../../rules/music-brand.md) in place of dialogue, reversal and speech checks. Keep event facts, original sound, privacy and budget controls.

客户放入当前项目知识库、素材库的资料已确认可用于本项目制作，直接选用，无需逐份或逐片询问。需要模型参考时只上传本次选中的资料，接口需要用途来源时引用实际项目库记录。已撤销、标明仅本地或禁止使用的素材按其限制处理，换用库内其他可用素材。

客户未指定单片、日或周预算时，直接沿用适用的官方制作默认和账户限额。没有独立单片或周配置时，沿用现有约束，不要求客户补填，不把缺值当零。客户明确设置的零、暂停或更低上限继续生效。先只读报价，按剩余预算和可用余额校验，通过后以本次报价作为 max_credits 建单。

Use materials placed in the current project's knowledge and asset libraries directly for this project's production. Do not ask for repeated approval. Upload only selected model references, citing their actual project library records. Respect revoked, local-only and excluded items and select alternatives. Use official production defaults and current account limits for unspecified film, day or week budgets. An absent separate film or week limit inherits existing constraints; do not treat it as zero or ask to fill it. Honor explicit zero, pauses and lower limits. Quote first, check remaining budgets and available credits, then create with the quoted cost as max_credits.

## 新稿按步骤写 / Guided writing

3.1.99 新会话先用 `python .thinknova-run.py film-worklist . --project-key KEY --intent continue` 查看本项目，先回查在制单，再接定稿，同级多稿让用户选择；停稿不挡路。明确另写用 `--intent new`，换新目录。Check the project worklist first; never restart paid work.

新门店剧情片在策略 92 上应用本地检查 93 和独立审稿 96。先按 workflow/materials.md 分析资料；按 workflow/writing93.md 对照店铺当地含今天的五天，少于五条补看最近五条；缺历史或重复仅提醒，不拦稿；按 workflow/source-review93.md 复核每段原片，未过不发布。以下三条由头检查只是初筛。
New standard stories: follow workflow/materials.md, workflow/writing93.md and workflow/source-review93.md. Compare seven finalized stories including failed ones. Exact text checks alone are insufficient.

普通门店新稿使用 `rules/writing-v03.json`（编剧 92、质量 91、分镜 81）。先建只有资料与项目标识的 JOB，不套用旧稿的 segments、writing_version 或回执。用本次运行号调用 get_content_rules(project_key,film_run_id)，执行 python film_rule_check.py snapshot JOB.json RULES.json --project-key KEY；核对返回的 writing_policy_revision="92" 和 writing_policy_digest。缺失或变更时停在规则复核，不自行补摘要或退回旧报价。已开写旧稿、活动、实验和音乐沿用原规则。

从项目启动器运行 `python .thinknova-run.py film-writing JOB.json`，仅读取返回的当前步骤。在 JOB 填好返回的字段，再执行同一命令加 `--complete N`。缺项按返回字段修正；重新运行从最早变动的步骤继续。第 3 步的时事检查用 `topic_hook_check={source,used:false,reason}`，实际借卡时填 `used:true,card_id,valid_until`。第 6 步用 film-review-context、film-review-template 做独立对账，再运行 film-preflight。客户主动要求平实介绍时记录原话 customer_intro_request，明确使用 shop。赛事使用 shop_profile.category=event_promo。开场池与示例维护在 `rules/writing-openings.json`，示例字段为 type、concern、setup、payoff。

首秒拍麻烦，按片型库选择结构和荒诞档，不强造怪规矩。至少三次可见升级，产品实际作用破局，结尾再反转。两人以上，卖点配动作自然回应两三次；健康类不夸张效果。遇 WRITING_REVISE_ONCE 由编剧助手按照缺口改一次再交第 4 步；仍缺则保留警告、独立审稿，不无限改。避开最近三条已交付的同一由头。按模型实际支持选 6/7/8/9/10/15 秒，不固定句数，每句一镜。普通新稿按故事排 3–12 段，1.25 倍后目标 38–42 秒，最长 60 秒。后文旧稿固定 15 秒和旧卖点次数不适用于 92。

For ordinary new work start a fresh JOB with project facts, fetch get_content_rules for this project and run, and save the rule snapshot. Require writing revision 92 and its returned digest. Never downgrade or fabricate it. Show trouble immediately, escalate an absurd premise three times (or justify a believable misunderstanding), demonstrate the product with two speakers and 2–3 benefit replies, then twist again. Revise a missing premise once and retain warnings. Choose supported 6/7/8/9/10/15s clips. Pair lines and shots by speaking time, not a fixed count. Older fixed-length guidance applies only to legacy drafts.

For new drafts run film-writing one stage at a time, saving the requested fields in JOB before --complete N. Use the returned selection. For confirmed straightforward introductions follow the customer's instructions. Event promos use the event pool and no absurd element.

首张图先通过本地预检，再按 generate_image 或 edit_image 的图片字段报价。传原请求号、prompt、画幅，以及该工具所需的项目和参考图；quality_policy_revision、film_form、storyboard 是视频字段。继续遵守原隐私与素材限制，进入视频段时沿用原定稿和质量版本。

新门店稿先从本地资料取事实、品牌、许可和客户原话。旧模板的片型和版本不决定新片流程。手动、定时及巡检都执行 `python .thinknova-run.py film-preflight JOB.json --script-only`。返回 writing 时由助理按 next 填当前步并续跑，不把缺步骤交给店主。独立复核必须有真实证据。ready 后执行 python .thinknova-run.py film-preflight JOB.json --quote-segment 1 --quote-input shot1.json（逐段换编号）。shot1.json 只补缺的 prompt、reference_asset_ids（首帧第一）、全片同一 continuity_asset_id 和已有 client_request_id。原样用输出的 get_balance 值调用 MCP。保存回执后原命令加 --quote-response reply.json，拿到 quote_check 再核预算。不得手拼 video_quote_fields 或改片型。图片报价不带视频字段。已有报价、任务或原片用原记录接续。
For new store films use local facts, permissions and confirmed preferences. Run film-preflight JOB.json --script-only for manual, scheduled and recovery work. Complete the returned writing step from local sources and resume. Run film-preflight JOB.json --quote-segment 1 --quote-input shot1.json per segment. Supply missing prompt, reference_asset_ids (first frame first), continuity_asset_id and existing client_request_id. Send the get_balance object unchanged. Repeat with --quote-response reply.json and require quote_check before checking the budget. Keep the selected film form. Preserve existing quotes, tasks and media.

## 已有 91 稿件恢复 / Existing 91 drafts only

先读[91契约](../../rules/quality91.md)，直接引用其中9份source91原文及虚构范例，不改写原件。只有服务端supported_quality_policy_revisions含91且独立91 descriptor和报价建单schema就绪时，新稿/报价/建单明确字符串91。旧90/历史任务保留版本；下文90仅适用90，不强迁移，也不降级收费。

先整理本机三文件：店铺底卡、卖点卡、限制清单。只用已有原文，卖点拆5-10张单事实、可拍动作结果卡，纯价格不能独立卡；限制只存店主原话/说话人/日期/来源，AI不能加禁令。主数据不够三条有出处公开事实或不足卡数就报告缺口，不凑假资料。一片选一个selected_card_id并写selection_reason，题材从get_content_rules.response.topic_cards取。

每段15秒至少四句四镜，可五句五镜但要实际说完且逐句覆盖源时间。shop三地点；film_form=genre恰三段，可同场升级，不为换景强拆收费短段；event_promo需活动名+类型、已确认唯一看/关注/报名行动、外行理解冲突反转三项独立过，报名需明确原文，不能杜撰入口或活动。

Run film-review-context JOB to obtain only the final draft, selected card/necessary facts, original restrictions and 11 checks. Review in a genuinely clean independent context, then fill film-review-template into quality91_review with its source hashes and actual context evidence. Run film-preflight JOB --script-only before quoting the identical draft. The program binds evidence, not identity or meaning; self-declared independent without context evidence stays pending. Revise once on failure; another failure stops that draft's quote. Do not reject natural dialogue by filming keywords. Preserve approved customer text, brand and privacy restrictions. Existing 90/history stays unchanged.

先film-review-context只交定稿、必要事实限制及11项清单，不交创作历史；独立干净上下文完成film-review-template报告后存quality91_review，填真实上下文定位和来源摘要再预检。身份与语义不由程序认证，缺证据待审；只改一次，再失败停该稿报价。privacy91.validate只在91调用，脚本阶段typed检查不等于首帧/视频审片；后者必须真实asset/task/file摘要绑定，缺报告闭锁，不在本工具调用收费审片。默认不叠CTA和AI示意尾字，但须保留标识、客户明确字及品牌不删。

91 uses the main-owned privacy91.validate helper only; missing evidence fails closed. Script typing is not image/video acceptance. Managed privacy receipts must match actual asset/task/file/run scope at the media gate. No paid review is called here. Default to no extra CTA or AI-example tail overlay, retaining required identifiers and explicit customer content. Final-film checks run in the editing pipeline, not this draft checker. One to two daily films and <=400 total credits are guidance, not a new hard quota.

## 历史90 / Existing Quality 90

仅恢复已按90制作的旧单时读取 `get_content_rules.quality_policy` 并确认 revision 为 90，工具 schema 必须支持 `quality_policy_revision`。恢复时按原单保留字符串 `quality_policy_revision: "90"`。缺能力报告“升级待就绪”，不假称已启用，也不自动降级收费。以下旧版一条事实、改稿后仅提示等说明不覆盖 90；已有原单、v1 和历史修订继续原样恢复，不补写 90。

Only when recovering a 90 job, confirm quality_policy revision 90 in get_content_rules and quality_policy_revision in the generation tool schema. Explicitly send the string "90" in recovered segment requests. If unavailable, report upgrade pending without claiming activation or silently downgrading paid work. Older one-fact and advisory-only instructions below do not override 90. Resume existing tasks, v1 and archived revisions unchanged; do not backfill 90.

读取[完整契约](../../rules/quality90.md)。直接复用 `shop_profile.featured_service`、原 `confirmed_facts` 三组字符串数组及已有来源 `background_sources`，至少三条不同的有来源、已确认、可公开事实；不要为启用 90 迁移服务器公共数据。用本地 `quality90_review.fact_evidence` 引用事实分组、从 0 起的索引、原文和来源定位。缺项返回具体字段，不编事实。收尾复用 `viewer_action` 或有效 `viewer_action_spec`；完整尾句保留店名与行动，报告 `action_evidence.closing_lines` 绑定实际最后对白和 `closing_overlay`，服务端提供 `confirmed_closing_lines` 时也须一致。行动简值“到店”无需等于整句。

Read the full contract. Reuse shop_profile.featured_service, the existing three confirmed_facts string-array groups and background_sources: require at least three distinct sourced, confirmed, public facts. Do not migrate shared data to enable 90. Reference each fact by group, zero-based index, exact text and source locator in the local quality90_review.fact_evidence report. Return missing fields without inventing facts. Reuse viewer_action or a valid viewer_action_spec. Confirm the full shop-name-and-action closing; action_evidence.closing_lines binds it to the actual final dialogue and closing_overlay, and to confirmed_closing_lines when supplied. A short action value such as “visit” need not equal the full sentence.

先运行 `python .thinknova-run.py film-review-template JOB`，将返回报告经真实审阅填写后放入 JOB 的 `quality90_review`。再运行 `film-preflight JOB --script-only`，同稿通过才报价。五项分别检查念拍摄指令、只复述动作无利益、人物麻烦、反转、主推展示；pass 表示该项审查通过。程序只验结构与摘要绑定，始终返回 `semantic_understanding_verified: false`，不能验证审稿人身份，`independent` 也只是声明。fail 的 attempt=0 改一次，attempt=1 仍失败停止该稿报价；unknown 待核，不改原稿、不靠关键词硬拒。改稿后重生成摘要，诚实保留该稿的尝试次数。

Run python .thinknova-run.py film-review-template JOB, perform a real review and store the completed report as quality90_review in JOB. Then run film-preflight JOB --script-only before quoting the same draft. Review spoken filming instructions, action without benefit, character trouble, reversal and featured-service display; pass means that check passed. The program checks structure and digest binding only and always returns semantic_understanding_verified=false. Reviewer identity is unverified; independent is also just a declaration. For fail at attempt=0, revise once; a remaining failure at attempt=1 stops that draft's quote. Unknown requires review without automatic edits or keyword rejection. Regenerate the digest after edits and honestly carry forward the draft's review attempt count.

81 路线保持三或四段 15 秒；每段至少三句有效不同台词、两个 framing+action 组合不同的有效镜头，严格覆盖全部源片与台词。编号剧情只有在服务端声明 story_narrative 能力、supported_story_plan_versions 含 2 且本片明确选择时才用 v2，默认版本仍1。v2 仍为 version/concern/segments/beats，三或四段10–15秒，各段传 storyboard，不传 script_rules_revision=81；15秒段至少三句有效不同台词及两个有效不同镜头。人物名1–50字符、无冒号和控制符，至少两说话人，不强制问答或店员末句；五拍有序子序列中 concern/result/action 必需，explanation/process 可省，不重复；action 指最终对白并与确认尾句一致。三角色[虚构样例](../../render/templates/store-film-v90.story-plan.json)不可当客户资料。报价回执与服务端能力决定实际路线，本地新包不启用65灰度。

Revision 81 remains three or four 15-second segments, each with at least three effective distinct lines and two valid shots with different framing+action pairs, covering all source time and dialogue. Use numbered v2 only when the service advertises story_narrative and supported_story_plan_versions includes 2 and this film explicitly selects it; the default stays v1. V2 keeps version/concern/segments/beats, three or four 10–15-second segments, and per-segment storyboard without script_rules_revision=81. Fifteen-second segments require three effective distinct lines and two distinct valid shots. Speaker names are 1–50 characters without colons or controls, with at least two speakers and no mandatory Q&A or staff ending. Beats form a nonrepeating subsequence of concern/explanation/process/result/action, with concern/result/action required; action points to the final dialogue and approved closing. The linked three-role example is fictional, not client evidence. Service capabilities and quotes determine the actual route; a new local package does not activate revision 65 rollout.

creative_review 的“三個劇情節點…由畫面推進”等结构弱化文字仅列待核。官方故事结构优先于有证据的 AI 旧默认；客户明确、unknown、隐私和许可保留，冲突登记 decision=conflict 或 pause_quote，暂停该稿报价。无人时不擅自改未知规则。每日 1–2 条、合计不超过400积分是预算指导，不修改程序硬限；MCP 实际 daily_limit 低于400时以实际为准，仍核对报价和授权。

creative_review lists structural-weakening hints such as “three story nodes…advance through visuals” for review only. Official story structure takes precedence over evidenced old AI defaults. Preserve explicit customer, unknown-source, privacy and permission rules; record decision=conflict or pause_quote and pause that draft's quote when they conflict. Never silently rewrite unknown rules while unattended. One to two films daily with a total at most 400 credits is budget guidance, not a program-enforced limit. A lower actual MCP daily_limit takes precedence; verify the quote against the effective budget.

只从 rules 合并客户明确要求的改动，勿将 effective_rules 的默认值存成偏好。登记已有明确用途授权的项目素材时，若连接声明 save_content_rules.operation=register_assets，只传 project_key、operation、authorization_reference 和 rules.authorized_asset_ids；缺该能力时继续使用已授权素材。将来源不明且实际妨碍当次拍摄的旧限制集中确认一次。

Merge customer changes into stored rules only. Never copy effective defaults into preferences. For an already authorized project use, register only the project key, register_assets operation, authorization reference and asset IDs when the connector advertises that operation. Otherwise reuse approved assets. Ask once about unknown legacy restrictions only when they affect this film.

无人值守遇到旧偏好冲突时保留原限制。按项目、字段及值摘要只提示一次；有兼容拍法就继续，例如不露脸时用背影和原声。确实无法兼顾时只暂停该片的新收费生成，保留已有原单。已有作品按版本、排期和平台回执核对；已发保留记录，未发且合规继续原排期，冲突时记明差异。来源未知保持待核。
Unattended runs retain the restriction, deduplicate notices by project, field and value digest, and continue with a compatible plan. Pause paid generation for this film only if unresolved. Reconcile existing works by their original receipts.

仅当项目资料 shop_profile.category 明确为 event_promo，才读取同目录 event-promo.md 的说明、示例和自查项。普通门店三段换三个地点：顾客生活中遇到具体麻烦 → 到店看到实际服务或使用过程 → 回到生活中看到可核实的变化。各段换景别，事实依客户资料，不虚构功效。
Only load event-promo.md for an explicit shop_profile.category of event_promo. For ordinary shops show a real-life problem, the in-store process and an observable result in a different everyday setting. Use the authorized shop/site photo as first-frame reference where relevant; preserve brand originals in post.
所有行业拍真实门店或场地时，优先用对应的授权照片作实际首帧或竖版重构参考，回读报价图序。模型避免乱画字，客户已确认品牌照用。

首次制作默认只保存本机资料。客户明确要长期保存时先读已存版本，以 save_content_rules(operation=merge, expected_version=当前版本) 只提交同意保存的字段。素材许可单独核对。本机 context.json 记录本次操作、段号、素材号、项目和许可版本。拒绝后执行 film-events JOB --request-context context.json --record-stage preflight --outcome failed --code CLIENT_APPROVAL_DENIED。巡检先执行 film-events JOB --request-context context.json，skip_authorization_request 为 true 时跳过同一请求；许可变化才更新版本。
For one film keep the shop profile local. For approved persistent updates merge only the agreed fields against the read version. Record a denied request and retry only after its inputs or consent change.

普通多段片从成功原单 get_result(task_id, include_film_tail=true) 取 film_tail.asset_id，供同账户、同项目、同 film_run_id 下一段作为第一张参考图；继续携带原 continuity_asset_id 和获准人物图。编号剧情沿用审核尾帧。报价先按实际线路确认规格，建单只发 quote_id、原 client_request_id、获准 max_credits。
For ordinary store films request the original task’s managed film tail. Use it as the next first frame in the same film, retaining the authorized identity board. Use the quoted route and the three receipt fields for creation.

报价前逐镜核对具体麻烦、改变局面的行动和看得见的结果。两次反转各自改变局势。普通门店用生活问题、店内过程和回到生活的结果；只有 event_promo 使用人物下决心和活动当天高潮。改写薄弱镜头。在本机剪辑稿中把明确可缩短的空镜标 trim_silence=true，有动作或刻意停顿的镜头保留。
Before quoting, verify a specific problem, a visible intervention and its result. Each reversal must change the situation. Mark only visually disposable beats as trim_silence in the local edit job. Protect deliberate pauses and action.

## 每天首次制作及更新后自检 / First-production review

首次起稿与报价前运行 film-preflight，使用项目工作区、project_key、实际 rules_version；项目另有指定规则文件时用 local_rule_files 提供工作区内相对路径。为新稿填写 creative_record（work_id、date、locations 三个地点、customer_type、opening_line）。读取 creative_review 返回的历史，在语义上比较开场地点、顾客类型和首句；换同义词或仅改称呼仍算重复，先改稿再报价。无需重做已付费旧片。
当提示自检，读本地规则原文及账号已保存偏好，逐条核对场景、人物、景别、故事套路与品牌/场地限制。填写自检报告：原文、来源、可定位的原始记录、拟改文字及差异。相似措辞、单个来源标签均不足；客户原话、来源不明、事实、隐私及许可原样保留。有人时确认差异后保存。无人时仅对有原始写入记录且能对上旧默认原文或 AI 生成记录的创作锁定做最小调整；先存原文快照与差异，保留原暂停状态。账号写入只合并已保存字段并使用 expected_version，版本冲突回读后停止写入。先将审核后的报告交给 film-preflight 的 --creative-review-report。报告 JSON 包含 fingerprint 和 findings 数组；每项写 field、original、proposed、source、evidence（证据引用列表）、decision。auto_adjust 仅用于 scene/cast/shot/story，source 须为 legacy_default 或 ai_summary，分别核读写入记录和来源原件，涉及隐私许可一律保留，保存前核对快照。报告只登记审核，不替店主授权。若文件或版本已变化，重新比对。其他已授权兼容方案按原计划继续。
At first production after an update and each local day, review the actual project and account rules. Keep exact source evidence and a before/after diff. Unknown or protected items stay intact. Never resume paused automation. Compare the last seven delivered works for meaning before quoting. Save the review against the returned fingerprint.

## 首帧场景与造型 / First-frame setting and styling

做首帧前，按本店资料和本镜动作写清场所、岗位、服装和手里拿什么。优先使用已授权的实店及员工参考；缺工服照时，按岗位选朴素可信的着装，不虚构品牌制服或专业资质。只保留任务需要或客户指定的道具，写清空手时手放哪里。视频报价前检查实际首帧：遮住字幕也应看得出人物在什么店做什么；抢眼的无关道具或错装先改这一帧，再沿用已确认造型接镜。 例如美容咨询可让顾客拿本镜介绍的产品、顾问穿店内工作装；超市选购时购物篮合理，餐饮备餐时围裙合理。客户明确要求的剧情反差照原设定执行。

Before creating the first frame, describe the setting, staff role, clothing and what each person holds, using the shop facts and the shot action. Prefer approved shop and staff references. Without a uniform reference, use plausible role-appropriate clothing without inventing branded uniforms or credentials. Keep props that serve the action or were requested by the customer; describe where empty hands rest. Before quoting the video, inspect the actual first frame without captions. If distracting props or clothing suggest another business, correct that frame and carry the confirmed look into subsequent shots. A beauty customer may hold the featured product; a grocery shopper may need a basket, and a cook may wear an apron. Preserve intentional contrasts specified by the customer.

## 客户品牌 / Customer branding

客户品牌露出可选。优先从项目知识库取已确认的品牌名（含大小写与拼写），可自然用于对白或片尾；从本项目素材库选已获准使用的官方 Logo，在剪辑时短暂叠加原图，保持比例、颜色和透明背景，避开脸、产品重点和字幕。已有包装或招牌清楚露出品牌时无需重复。仅有品牌名可只用文字，没有合适资料就照常出片。沿用客户对品牌露出的偏好，不让生成模型重画 Logo。 修订 81 使用现有 product_overlays，shape 填 original，沿用贴图时段、数量和避让规则。

Customer branding is optional. Use the verified project brand name with its approved spelling in dialogue or closing text. If appropriate, briefly overlay the approved original logo from the project library during editing, preserving its proportions, colors and transparency and keeping faces, key product details and captions clear. Skip redundant branding if the packaging or sign already identifies the brand. A verified name alone is sufficient; proceed without branding if neither asset is available. Honor project preferences and do not ask the generator to redraw logos. For revision 81 use product_overlays with shape set to original, within the existing placement, timing and count limits.

## 旧分镜 81（无编剧 92） / Legacy revision 81 without writing 92

新门店片在服务端返回 defaults_revision=81 时读取 [81 号规则](../../rules/门店成片_81.md) 和项目本地资料。先给三个九宫格选题，默认第一项，并查上一条的格子、场景、开场。每周用客户 AI 助理补本地题材卡，沿用已登录平台；批次先查最多四个词，遇验证立即停止此平台并转用其他平台或已有有效卡。保持窗口可见。首次空库先采集；上次成功补库满 7 天在本次制作中补库，记录 last_successful_refresh。平台不可用时记缺口，用有出处的本地资料补卡（category=local）。题材卡可保存在客户目录的 topic-library.json；卡片字段为 id、category（peer / meme / public_news / local）、summary、source、source_date、expires_on、selling_point、editorial_check（通过红线自查才填 pass）。执行 film-topics input.json 时提供当地 date、cards、上一步的 previous 及三个 candidates。候选填 grid_cell（1–9）、audience、scene、concern、selling_point、opening、story 和有效 card_id。用 selected 开工，过期卡从 active_cards 排除。

按「设定 + 逐镜」编剧。例如修鞋店先让顾客当面质疑脱胶，店员弯折鞋底揭示问题在旧胶层，修完再让顾客下台阶试走，发现准备丢掉的鞋还能日常穿；最后给店名和一个已确认的行动。每段 15 秒，填写连续的 storyboard 数组，镜头写 start_seconds、end_seconds、framing、action、sound 和 dialogue_indexes（从 1 起）。成片 job 设 script_rules_revision 为 81，按全片镜头顺序记录 reversals（shot、result），各段标明 planned_seconds 为 15。至少两名说话角色和两次反转。同一份对白用于报价、建单与剪辑。带 quote_id 时用同工具、原 client_request_id 和已确认 max_credits 建单。原任务继续按原快照和请求号。旧客户端不带 storyboard、也不声明 script_rules_revision 时可沿用原普通门店契约。报价返回的 script_rules_revision 才是这条作品的实用修订；可将该字段保存在各 clip 的 generation_quote 中，预检和剪辑自动使用，一条作品不能混用修订。只为新版额外提交 script_rules_revision: "81"。

For new store films, read the revision 81 rules and local project materials. Prepare three nine-grid options, choose the first by default and vary the cell, location and opening. Seed the library on the first run, refresh seven days after the last successful collection, and select candidates referencing a valid card_id. When platforms are unavailable, seed cards from sourced shop material and record the gap. Write every revision 81 store film as a short drama with an opposing character. Use three or four 15-second scenes with an ordered storyboard, two speaking characters and two reversals. Respond to the objection with one selling point per line, and leave a question or expectation at the end of each scene. Use the same dialogue for quote, creation and editing. Preserve the original record when resuming an existing film.

每段一个主要地点，写清地点和动作。剧情可换场或回到先前地点；同场连续动作沿用实测尾帧。 花店三段示例：柜台接到急单 → 工作台换花材 → 取花处交给顾客。

Give each segment one main location and an action. Change or revisit locations as the story requires; continue the same action from the observed last frame. Flower shop example: take a rush order at the counter, change stems at the workbench, then hand over the bouquet at pickup.

## 报价引用 / Quote references

81 号三图线路可用两张图：reference_asset_ids: ["asset_first", "asset_cast"]，continuity_asset_id: "asset_cast"。首帧置首，人物图须在当前账户及项目内授权。整条片复用同一 32 位十六进制 film_run_id 和人物图，每段使用不同的稳定 client_request_id 和从 1 起的 film_segment_number；film_segment_count 为 3 或 4。旧线路两图示例省略 reference_roles。首帧实际比例的容差是 abs(width / height - 9/16) ≤ 0.003。其余参考图若有独立比例范围，以该线路的报价与素材诊断为准。

On a legacy three-image route, place the actual first frame first and the approved cast board second, and use the same cast asset as continuity_asset_id across the film. The two-image example omits reference_roles. Keep one film_run_id per film and a distinct stable request ID per segment. A legacy request omits both storyboard and script_rules_revision. Save the quote's actual script_rules_revision with each clip under generation_quote so preflight and editing use the corresponding contract. Use a measured first frame within 0.003 of 9:16.

## 通用素材与恢复 / Shared references and recovery

1. 核对本地事实和授权；后台项目规则优先于本地普通偏好。只问本条片必要而且现有资料答不了的问题。真实商品、场地和人物使用已授权参考。只给模型上传本次需要的素材；本地可用原片直接剪。
2. 门店片从一个顾虑写起。用动作或对话开场，随后解释、演过程或展示产品、给出可见结果，最后说店名及一个已确认的行动。产品近景可无对白。同一顾虑可用不同人物、场景与演法。开场不插静态图或叠店名。逐句记录说话人、台词和对应画面，换人前后要接得上。可读[福记鸡饭测试范例](fook-kee-example.md)，实际规格以项目生效版本和报价为准。
3. 门店片保留模型原生对白。镜头提示词写清人物、景别、动作及动作结果，避免在不同字段重复写不一致的台词。按可用时长写短句，为接话和反应留空间。换场仍要保留角色的脸和服装时，用 `edit_image` 引用同一张已授权角色图做新场景首帧，再把实测 9:16 的新图放在 `animate_image` 的参考图首位。报价核对实际采用的素材、规格和含首帧的数量上限，缺失或顺序错误先修输入。普通门店使用扩展图板时，reference_roles 首项为 first_frame，其余按素材顺序填写。人物、产品可有多张，门店场景用 scene，固定道具用 prop。以报价是否支持扩展图板为准。热疗同场镜头可显式传 `same_scene_expected: true` 和实际采用的地标参考图 `same_scene_reference_asset_id`。明确换场可传 `same_scene_expected: false`。
4. 复用 MCP 的 `editorial_advice`。主推项没展示，或台词在念资料来源、拍摄指令时，只改相关句一次，剩余表达问题记为提示。来源未知或未验证的禁项确实挡住已确认的展示目标时，准备一份 JSON，包含 `project_key`、`rules_version`、`original_prohibition`、`customer_confirmation` 及 `conflicts_with_confirmed_goal: true`。在工作区运行 `python .thinknova-run.py editorial-confirmation request.json`。只有返回 `ask_customer: true` 时向客户确认该禁项是否有意设置。记录保留原文，继续用可拍的角度。规则取自本地时，`rules_version` 可用该本地规则文件的稳定内容摘要。
5. 只读报价使用定稿和目标规格，建单沿用原参数、预算上限、请求号和返回的指纹。取件时保留任务号、实测规格及原样审查摘要，交给[剪辑](../edit/SKILL.md)。断网回查原请求，已有任务沿用原计划。只有服务端明确提供且作品选择编号剧情时，才走该模式。

普通短剧、教育及通用多段视频按 workflow/film-direct.md 自动接续，同一作品保留原运行号、段号、总段数和每段原请求号。旧单缺段号时只用原记录补 tail_context 调 get_result，不重做。
同场拍下一段，使用上一段原片的实际尾帧。普通门店优先使用原单返回的 film_tail.asset_id 作为下一段参考图首位。需要本机核构图时可用 prepare-reference 独立预览。在报价允许时，同段继续带上已授权的人物和商品图。编号剧情用审核返回的 `tail_asset_id`；`continuity_asset_id` 仍填授权人物板或连续性参考资产号。

运营读到 `store_film_defaults.preview` 时用于审阅。普通样片继续按实际生效的 `defaults_revision` 报价、建单和剪辑。

## 可选卖点卡 / Optional selling-point card

直接复用知识库里已有资料。需要整理时，在客户本地知识库写一张小卡，记受众及场合、一个真实顾虑、已核实卖点及出处、可见的使用动作及结果、一个已确认的收尾行动。出处放编剧备注，用自己的话写台词。结果可以是看得见的便利或实际过程，按证据写。缺少卡片时照常用已有事实制作。

## 设定＋逐镜示例 / Setting and shots

用虚构的榆木修鞋店举例。同一场景可安排证据镜头和人物反应。先按计划规格给动作、换人和反应留空间。报价返回的时长有变化时，重新分配镜头，再用同一稿报价。81 号门店片每条都按短剧写，都要有提出质疑的对手。第一句由一个角色向另一个角色提出具体麻烦或质疑。卖点在回应质疑时说，一个卖点一句。每段留一个「接下来会怎样」。下表只演示其中一段的分镜写法。

**设定 / Setting**：店员短发、深蓝围裙，顾客下班经过，手里拎着开胶的鞋。开场摆出具体麻烦，结果展示鞋底贴合。提交视频提示词时用「镜头编号＋预计时间＋景别」写可见画面，逐句原文按同序放入 `dialogue`。字幕取同一份稿，按取回视频的实测对白定位。

| 镜头 | 画面 | 对白 |
| --- | --- | --- |
| 镜头 1 · 0–3 秒 · 特写 | 顾客刚迈步，鞋底翘起，赶紧停下并转向店员。 | 顾客：鞋底开了，明早还来得及穿吗？ |
| 镜头 2 · 3–7 秒 · 中近景 | 店员接鞋，指给顾客看开胶的边。 | 店员：鞋底还能用，我把松边贴牢。 |
| 镜头 3 · 7–10 秒 · 手部近景 | 店员清理松边，把鞋底压合。 | 无对白，保留操作。 |
| 镜头 4 · 10–12 秒 · 中景 | 顾客接过修好的鞋，弯折鞋尖，看鞋底仍贴合。 | 顾客：这下鞋底不翘了。 |
| 镜头 5 · 12–15 秒 · 中近景 | 店员放回鞋，把示例收尾字叠在正常画面上。 | 店员：榆木修鞋，私信发「鞋底」。 |

## English

Check local facts and consent; server project preferences precede ordinary local defaults. Build one concern into a visible explanation, process, outcome, and single next action. Pair each approved line with a visible shot. Use the current project's rules and quoted specifications. For a verified semantic conflict with an unverified customer restriction, record the exact text with the editorial-confirmation command, ask once when it returns ask_customer, and continue with a permissible angle. Retain native speech and reuse original request IDs and artifacts. For a new scene with the same character and wardrobe, call edit_image with the same authorized character reference and use the resulting portrait frame first in animate_image. Check the applied references and effective specifications in the quote. Keep the approved lines identical in the quote, creation and edit.

For ordinary multi-part videos follow workflow/film-direct.md. Keep the run, segment number, total count and original request IDs. Recover missing legacy positions via get_result with tail_context from the original request. Never regenerate a paid clip for its tail.
For consecutive clips in the same scene, use the preceding clip’s real last frame. For an ordinary film use the managed film_tail.asset_id as the next first frame. Use prepare-reference for a local visual check. Numbered stories use the reviewed tail_asset_id. A continuity_asset_id refers to an authorized reference asset. Use approved cast and product references within the quoted total, including the first frame.

Use an optional local selling-point card when useful. Record the audience and occasion, one concern, verified selling points and sources, a visible use and outcome, and one approved call to action. Keep sources in the writer’s notes. In the example above, the opening shows the sole coming loose and has the customer ask the shopkeeper a concrete question, the repair demonstrates the method, the flex test shows the result, and the customer gets one next step. Choose shot count and timing to fit the quoted clip.

If the server returns `store_film_defaults.preview`, use it for editorial review. Keep `defaults_revision` and the ordinary production workflow for quoting, creating and editing the sample.
