# ThinkNova 视频制作工具包

## 新稿逐条核验 / Script evidence and progress

仅新稿。先固定本片 JOB 路径，用 `python toolkit.py film-events JOB` 取得 run_id，按下文已有 OAuth、项目、预算和版本要求读当前项目的 get_content_rules。把返回的业务对象（非 OAuth、请求头或会话）放在本机私有 RULES.json；不要把账号项目列表当成指定项目。下列路径均为本机 UTF-8 文件：

1. 动笔前 `python film_rule_check.py snapshot JOB RULES.json --project-key KEY`。仅无多项目、返回 project_key=null 时用 default。读 JOB 同目录的 `.文件名.rule-check.json`，复核 version、defaults_revision、各项来源与本地已确认约束。account 不等于客户确认，来源不明不擅改。事实库是选材依据，不强制把全部卖点塞进一稿。规则读取失败记待核，不沿用别项目快照。
2. 写完将分镜动作、台词、位置与收尾按行放入 DRAFT.txt；运行 `python film_rule_check.py worksheet JOB DRAFT.txt REVIEW.json`（新文件）。编剧逐条对照商品卖点、如何实际展示、位置、最后行动和每条禁令，判断语义而非关键词。仅填 status（满足/未满足/无法核实）、line（从 1 起）、quote（该行连续原文）、reason（判断依据）。示例：`{"status":"未满足","line":3,"quote":"店员端出茶杯","reason":"全稿仅端杯，没有要求的冲泡动作"}`。缺规则、缺依据或依赖成片时填无法核实并说明，勿编证据。禁令要通读全稿，不能凭未命中一个词判满足。
3. `python film_rule_check.py check JOB DRAFT.txt REVIEW.json` 核对项目快照、稿件和引文，语义由编剧负责。改稿或换版重建核对表。只在本地保留逐条依据，不进生成提示、上传包、日志或邮件。画面另据真实原片、时段和质检记录复核，不用剧本冒充实拍。核验结果只作建议，不改规则、不新增报价门槛，也不解除原有授权、质量或预算要求。

制作中按实际进度执行 `python toolkit.py film-events JOB --record-stage STAGE --outcome started|passed|failed --code SAFE_CODE --project-key KEY`（选一个结果；失败必填固定安全码，已知生成/下载任务可带 --task-no 和 --segment）。阶段：preflight → writing → rule_check → generation → download → assembly → captions → quality → recheck → delivery → publication。只记录真实发生的步骤，工具已记的不重复。check 自动记 rule_check 完成，passed 指核验已执行，不代表全部满足；只附 met_count、unmet_count、unknown_count（各 0..999），不传原文、路径、凭证或自由文本。queued=false 保留本地结果，工具恢复后重跑同一 check。delivery 只由原正式交付流程记录；publication 仅记录 Ego Lite 实际观测结果，未知先回查，不触发发布，不替代原发布回执。

每阶段后、结束（含失败）和巡检用原 OAuth 将 film-events JOB 返回的 events 分批交 report_film_events，仅对服务端明确接收的 ID 逐个追加 `--ack ID`，继续读下一批。断网或结果不明保留原 ID 下轮重传。旧接口不支持时用 `film-events JOB --legacy` 列出兼容批次并带同一 --legacy 确认；新阶段留队，升级后正常续传。上报异常不阻断交付，不重做生成或发布。

New drafts only: use the current project's get_content_rules response before writing. Run snapshot, worksheet and check as above. Review each benefit, demonstration, location, ending and prohibition against real numbered draft quotes; status values are 满足 (met), 未满足 (unmet), 无法核实 (unknown). Missing evidence stays unknown. Script evidence never certifies footage. Keep details private and local; no rule edits or extra quote gates. Record actual progress using film-events, never duplicate automatic checks or delivery. Send only safe event metadata and counts via existing OAuth, acknowledge accepted IDs only, retry offline and use --legacy for older servers without blocking delivery. Publication observes Ego Lite results only; never publish or retry a post from diagnostics.

## 逐句复核 / Review each missing line

91 和 91-exp1：出现 dialogue_reviews（旧版 dialogue_review）时，候选区间仅供回听，不是字幕时间。只交预览，不发布、不补拍、不猜时间。在工具包根目录由本人运行
`python -m render.review_dialogue "预览回执绝对路径"`，回听原片确认逐字一致后输入 YES 和原片实际起止秒，再用原制作任务执行 `film JOB.json --recheck`。没有预览回执也用该复检命令恢复原素材。连续漏句、缺首尾句、时间冲突或无声不得自行放行。

同段或跨段多处独立漏句逐条确认，中断后用同一回执继续。silence_review 表示仍有超过 1.2 秒的无声停顿，核对原声和必要动作标记后复检，不能手动标记通过。

For dialogue_reviews (legacy dialogue_review), show the preview only. A person must listen to the original and enter each line’s actual times interactively, never the inferred gap. Resume with the same receipt. Do not confirm on their behalf. Inspect silence_review for pauses over 1.2 seconds. Use film JOB.json --recheck even if no preview exists.

## 受控实验 / Restricted experiment

仅当前账号、当前项目的 get_content_rules 返回 store_film_experiment.eligible=true 且明确选择实验时，新稿配对使用 81-exp1 / 91-exp1。5–7 段，每段 10 秒、至少 2 句、2–3 镜；首秒立规矩，三轮加码后靠产品破局，同一卖点三种说法各配动作，结尾保留有来源的位置。逐段核实报价和预算，不支持时停止，不改成 15 秒。常规客户仍按原规则。

Use the experimental pair only for a new, explicitly opted-in, eligible project. Quote each 10-second segment before generation. Never convert old jobs or silently substitute a different duration.
赛事无对白概念片在单片 JOB 保留 shop_profile.category=event_promo、film_form=music_brand，明确设置 event_profile.footage_mode=concept。允许比赛段全部新生成，检查赛场全景和设计的关键回合。跳过下文真实场馆、当天实况及喊名要求，文案注明概念演绎。真实品牌、赛事事实和报名依据仍须核对。未选概念模式沿用原要求。
For an event_promo music_brand concept set event_profile.footage_mode=concept in the local job only. Use a generated arena reveal and staged play instead of documented venue, live action or spoken name. Label the concept in copy and verify brand, event and registration claims.
音乐片建单先核预算及原任务。quote_check.creation_route 为 legacy_creation.arguments 时，用同一连接把 generation_quote.legacy_creation.arguments 原样交给 animate_image，仅含 prompt 短时凭据和原 client_request_id。禁止另加字段、补对白或记录凭据。仅支持 quote_id 时用原请求号、quote_id、已批准 max_credits 三项；连接丢字段就停，勿改用裸提示词。凭据过期沿用原首帧和请求号重报，结果不明先查原单。
For music orders check the budget and existing task first. When indicated send only generation_quote.legacy_creation.arguments unchanged to animate_image on the same connection. Never log the ticket or add dialogue. For quote_id only, send quote_id, original client_request_id and approved max_credits if supported. Never fall back to raw prompts. Requote expired receipts with the same frame and request ID. Check uncertain orders first.

客户明确选音乐品牌片时用 [music_brand](rules/music-brand.md)，保留 event_promo 等项目分类。此模式以动作、现场声和授权音乐代替对白结构，免口播、语音识别和逐句字幕，仍核对事实、隐私、素材和费用。未选时沿用原片型。
Only for an explicit music_brand brief, follow the [visual and music workflow](rules/music-brand.md). Keep the project category. Spoken-script requirements apply to dialogue films only.

首次核对项目社媒登录账号及以后巡检时，按发布技能用 social-profile 同步公开账号与主页，已有作品沿用发布回执。 / Sync observed public project profiles during account checks and patrol using the publish skill.

按当前步骤只读一个技能入口：[出片](skills/produce/SKILL.md) → [剪辑](skills/edit/SKILL.md) → [发布](skills/publish/SKILL.md)。旧任务恢复按原规则版本或历史快照。 / Read the current stage only: produce, edit, or publish. Use archived snapshots for resumptions.

客户放入当前项目知识库、素材库的资料已确认可用于本项目制作，直接选用，无需逐份或逐片询问。需要模型参考时只上传本次选中的资料，接口需要用途来源时引用实际项目库记录。已撤销、标明仅本地或禁止使用的素材按其限制处理，换用库内其他可用素材。

客户未指定单片、日或周预算时，直接沿用适用的官方制作默认和账户限额。没有独立单片或周配置时，沿用现有约束，不要求客户补填，不把缺值当零。客户明确设置的零、暂停或更低上限继续生效。先只读报价，按剩余预算和可用余额校验，通过后以本次报价作为 max_credits 建单。

Use materials placed in the current project's knowledge and asset libraries directly for this project's production. Do not ask for repeated approval. Upload only selected model references, citing their actual project library records. Respect revoked, local-only and excluded items and select alternatives. Use official production defaults and current account limits for unspecified film, day or week budgets. An absent separate film or week limit inherits existing constraints; do not treat it as zero or ask to fill it. Honor explicit zero, pauses and lower limits. Quote first, check remaining budgets and available credits, then create with the quoted cost as max_credits.

## 新稿起点 / Start new drafts here

新稿和内部样片统一从出片技能的 `film-writing JOB.json` 开始，每次只执行返回的一个步骤，六步完成后做本地预检。Start with the guided writing command for every new script. Use the earlier instructions below only to resume an existing versioned draft.

新门店稿先从本地资料取事实、品牌、许可和客户原话。旧模板的片型和版本不决定新片流程。手动、定时及巡检都执行 `python .thinknova-run.py film-preflight JOB.json --script-only`。返回 writing 时由助理按 next 填当前步并续跑，不把缺步骤交给店主。独立复核必须有真实证据。ready 后执行 python .thinknova-run.py film-preflight JOB.json --quote-segment 1 --quote-input shot1.json（逐段换编号）。shot1.json 只补缺的 prompt、reference_asset_ids（首帧第一）、全片同一 continuity_asset_id 和已有 client_request_id。原样用输出的 get_balance 值调用 MCP。保存回执后原命令加 --quote-response reply.json，拿到 quote_check 再核预算。不得手拼 video_quote_fields 或改片型。图片报价不带视频字段。已有报价、任务或原片用原记录接续。
For new store films use local facts, permissions and confirmed preferences. Run film-preflight JOB.json --script-only for manual, scheduled and recovery work. Complete the returned writing step from local sources and resume. Run film-preflight JOB.json --quote-segment 1 --quote-input shot1.json per segment. Supply missing prompt, reference_asset_ids (first frame first), continuity_asset_id and existing client_request_id. Send the get_balance object unchanged. Repeat with --quote-response reply.json and require quote_check before checking the budget. Keep the selected film form. Preserve existing quotes, tasks and media.

## 已有 91 稿件恢复 / Existing quality 91 drafts

先读[91契约与最新覆盖](rules/quality91.md)及其中所引9份完整原文，原文件不改。服务端声明supported_quality_policy_revisions含91、91独立descriptor及报价schema支持后，新稿/报价/建单使用字符串91；不自动降级收费。90及历史单仍按原快照恢复，以下90规则仅适用90。

91每段15秒、至少四句四镜（五句五镜允许但须说完），genre三段允许同场升级，shop三个不同地点，event_promo另三项独立必过。资料本机拆5-10张可拍动作结果单事实卡，一片只选一张；不足就报缺，不编事实或禁令。题材来自response.topic_cards。先film-review-context只交稿/必要事实限制/11项清单至独立干净上下文，再填quality91_review及来源证据、运行film-preflight；身份无法认证，缺上下文证据待审，失败改一次再失败停该稿报价。不凭“拍/角度”关键词判错。91调用privacy91.validate，缺helper/报告闭锁；脚本通过不是画面隐私通过。

New work uses explicitly advertised 91 and its independent descriptor; preserve 90/history. Read the linked contract and unchanged originals. Require 15 seconds and four effective lines/four shots per segment, allowing five within capacity; genre permits same-scene escalation, ordinary shop uses three locations, events pass three additional checks. Use one sourced card, never invent missing facts or restrictions. Supply only the final draft, necessary facts/restrictions and 11 checks in an isolated review context. Bind its source evidence and digest; reviewer identity remains unverified. Missing evidence means pending review; revise once, then stop that draft's quote. Call the main-owned 91 privacy helper, fail closed, and do not confuse script checks with media privacy acceptance.

发布按附件3先publication-preflight，再仅Ego Lite交接；不新增自动发布。原生AI标签靠平台实际回执，未知待人工，自报true或#AI不能证明。默认不叠CTA/AI示意尾字，保留客户明确文字、品牌和须保留标识，冲突只报告不静默删。成片实际检查由剪辑链负责，结构预检不冒充验收；预算1-2条合计<=400仅指导。

Before Ego Lite handoff run the attachment-3 publication check. No new uploader. Native AI labels require actual platform evidence, never a self-reported true or hashtag; unknown stays manual. No default extra CTA/AI-example tail, but preserve explicit customer text/brands/required identifiers. Structural preflight is not final-film acceptance. Daily 1-2 works and <=400 credits remain budget guidance.

## 历史新稿质量90 / Existing Quality 90

新制作先确认 `get_content_rules.quality_policy.revision == "90"`（按服务端声明类型读取）及生成工具 schema 提供 `quality_policy_revision`，再在新稿、报价和建单显式带字符串 `quality_policy_revision: "90"`。服务端未提供则报告升级待就绪，不假称启用、不自动降级收费。90 覆盖下文旧修订的一条事实、容量通过即可报价等宽松建议；已有 job、任务与 v1 原样恢复，不追溯。

New production must first confirm that get_content_rules advertises quality_policy revision 90 and the generation tool schema exposes quality_policy_revision. Explicitly carry the string "90" in the new draft, quote and creation. Otherwise report upgrade pending; do not claim activation or silently downgrade paid production. Quality 90 overrides the older one-fact and capacity-only advice below. Resume existing jobs and v1 unchanged.

按[90 契约](rules/quality90.md)复用主推、至少三条有出处的已确认可公开事实和确认收尾；来源可引用已有 background_sources，不迁移 confirmed_facts 的分组字符串数组。先用 `film-review-template JOB` 生成摘要绑定的待填报告，再运行 `film-preflight JOB --script-only`。15 秒段至少三句有效不同对白、两个有效不同镜头，并复用 81 的源时间覆盖校验。报告只验证结构与绑定，非自动理解，审稿人身份与 independent 声明均未验证。失败改一次仍失败停止该稿报价；unknown 待核，不靠关键词直接拒绝。

Reuse the featured service, three distinct sourced confirmed public facts and an approved closing under the quality 90 contract. Cite existing background_sources without migrating grouped string arrays. Generate a bound template with film-review-template JOB, complete it and run film-preflight JOB --script-only. Each 15-second segment requires three effective distinct lines and two distinct valid shots with revision 81 source-time coverage. Reports validate structure and binding only, not meaning or reviewer identity, including claimed independent reviews. Revise once on failure, then stop quoting that draft if it still fails; unknown requires review, not keyword rejection.

普通新版使用报价支持的 81；编号剧情先确认 story_narrative 能力及 `supported_story_plan_versions` 含 2，再选同根四字段的 v2。默认 story_plan_version 仍为 1，不强切旧稿。v2+90 各段传现有 storyboard，不传 script_rules_revision=81，不因本地包升级擅自启用 65 灰度。官方故事结构优先于可证的 AI 旧默认；客户明确要求、来源未知、隐私许可保留，冲突暂停该稿报价。每日 1–2 条、合计不超过 400 积分是预算指导而非程序硬限；MCP 实际 daily_limit 低于 400 时以实际为准，仍须核对报价与授权。

Use quoted revision 81 for the ordinary new route. Numbered v2 additionally requires advertised story_narrative capability and supported_story_plan_versions containing 2; the default remains v1. Send storyboard per v2+90 segment without script_rules_revision=81. Installing this package does not activate revision 65 rollout. Official story structure takes precedence over evidenced old AI defaults; preserve explicit customer requirements, unknown-source rules, privacy and permissions, and pause that draft's quote on conflict. One to two daily films with a total at most 400 credits is budget guidance, not a program-enforced limit. A lower actual MCP daily_limit takes precedence; verify quotes and authorization.

普通制作先读客户知识库和素材库，选题写稿，按预算生成，拼好成片后交付。已有可用素材时直接复用。

新门店片先读取当前项目的本地规则，例如工作区内的 `AGENTS.local.md`、`video-content-rules.md` 及客户明确指定的项目规则。人设、选题、风格、字幕、目标平台和文案按本地规则执行，服务端偏好逐项补缺。另读服务端生效修订，只有返回 65 时才用修订 65 的接口参数及账务契约。先确认主推项、一条已核实的可公开事实、一个观众下一步。缺项只问一次。只有客户要求同步到服务器时，才读取并合并项目规则，用 expected_version 保存。只围绕有依据的内容写一条片。引用官网时核对实际商品和销售地区；无法核实的 SKU、包装、功效或库存省略。没有实物图可用明确的示意画面，不仿造真实包装。没有顾客原话可以用已确认的手册。普通制作按内容写对白，每段 1～8 句，让台词在实际时长内说完。直接预检和报价，只有明确选择编号剧情时才走独立盲审。多段共用获授权人物板，使用 9:16 首帧与原生对白。一句台词对应一条原文字幕。已有任务沿用原计划。

只从 rules 合并客户明确要求的改动，勿将 effective_rules 的默认值存成偏好。登记已有明确用途授权的项目素材时，若连接声明 save_content_rules.operation=register_assets，只传 project_key、operation、authorization_reference 和 rules.authorized_asset_ids；缺该能力时继续使用已授权素材。将来源不明且实际妨碍当次拍摄的旧限制集中确认一次。

Merge customer changes into stored rules only. Never copy effective defaults into preferences. For an already authorized project use, register only the project key, register_assets operation, authorization reference and asset IDs when the connector advertises that operation. Otherwise reuse approved assets. Ask once about unknown legacy restrictions only when they affect this film.

工具包只负责制作：素材准备 → ThinkNova 生成与取件 → 拼片 → 字幕 → 质检 → 成片待审包。
发布和定时由客户 AI 助理负责，推荐其原生定时任务配合 Ego Lite。工具包不登录社交账号、不上传作品、不创建系统计划任务。

门店项目每段都提交结构化 `dialogue`，从同一稿生成字幕。报价返回 `quote_fingerprint` 时，原样带入建单。门店主副字幕使用白字黑描边。

普通客户默认走标准生成。当前作品明确选择编号剧情且服务端返回修订 65 和 `story_narrative=true`，才启用编号剧情。已建单作品沿用原流程与请求号。整片围绕一个顾虑，用至少两人的画内对白演出解释、过程和结果，产品近景可无对白。同一顾虑可换场景、人物和演法。按报价选约三段 10–15 秒的场景，段间硬切，最终 1.25 倍保原音高并同步字幕，成片目标 30–40 秒、最长 60 秒。结尾采用服务端的已确认尾句。

仅编号剧情计划按段报价及建单，提交 `story_narrative`、作品及段号、每句台词对应的 `visual_lines`。无对白段传空数组。先等 `get_task.segment_review` 通过再接下一段。同场使用返回的 `tail_asset_id`，换场继续使用已授权首帧。拼片记录同时保留原任务号和同一原片的审查摘要。系统故障或证据不足时复查原片。只在服务端明确的补段授权和预算内补不合格段。

服务端返回 `store_film_defaults.story_plan_version=1` 时，以 `render/templates/store-film-v65.story-plan.json` 为结构范例。引用项目已确认的结束语和事实，勿照搬测试店。把定稿存成工作目录 JSON，带 `story_plan` 执行 `film-preflight`，报价和建单使用同一份计划，每段携带同一计划及对应逐句稿。先读报价的 `story_timing`，偏短时在已授权预算内优先换可用规格或调整有效画面，仍偏短则按实际片长记报告，不自动重做。

## 首次使用与更新
1. 用现有 MCP OAuth 连接调用 get_balance、get_toolkit、get_content_rules。会员、预算及素材许可按服务端实际结果判断。
2. 缺工具包自动准备；已有 .thinknova-run.py 时直接用该入口，开工无需单独更新。尚未接入的旧安装由助理首次运行 bootstrap.py update --workspace "<客户工作目录>" --json。首次成功后，在客户工作目录固定用 `python .thinknova-run.py <工具命令> …`。它在每次执行前自动更新并切换到已验证版本。原 AI 定时任务只需就地替换旧目录和虚拟环境命令，保留排期、对话、作品与请求号。
3. python bootstrap.py setup --json；之后使用工具包 .venv 的 Python。核心制作不依赖平台登录、Google OAuth、Playwright 或另装 Chromium。Ego Lite 是客户 AI 的外部浏览器，可独立准备。

## 制作

热疗、艾灸镜头取件时保留 `get_task/get_result.shot_review` 原样和任务号，写进对应镜头。若审查明确定位了红亮疑似伤痕、假标志/乱码或同场漂移，只处理该段，保留其他镜头。待复检、审批引擎不可用或审查对应的是其他文件时，记录提示并接回原片，不自行判定缺陷或重生成。剧本让观众看见已核实的产品或服务过程；缺展示或念了出处、制作要求，按句改一次，仍有疑点记警告，不拦报价。

For thermal scenes, attach the existing task ID and original `shot_review` to its clip. Hold only the clip with a confirmed finding tied to its original digest. Record inconclusive or unavailable review for retry and keep the original task. If a script omits visible demonstration or reads source or production notes aloud, revise once and record any remaining advisory without blocking quotation.

普通短剧逐镜提交结构化 `dialogue`。可指定目标秒窗、关键动作和禁物。报价后使用同一输入和指纹。剪辑先看 `source_dialogue_timing`，不要单独挪动原声去修倒序。 / For short dramas, use structured dialogue, optional time windows, key action and forbidden objects. Keep the quoted inputs and fingerprint. Read source timing before editing and keep picture and native dialogue together.
- 普通制作有画面风格、节奏、措辞或字幕时间待优化时，保留原声并交付能正常播放的成片，注明偏差。客户的纠正写回当前项目本地规则，下一条沿用。技术故障和真实发布授权分开处理。
- 门店三项资料缺任一项时，只问缺项。资料齐后复用客户已有资料。多项目必须选定项目，禁止混入另一项目角色和素材。若返回 `MCP_PROJECT_NOT_FOUND`，先用返回的项目键或 `get_content_rules({})` 列出当前账户项目，只续接能确认属于当前业务的项目。已有任务先按原号取件，规则缺失时先备本地稿；没有匹配项才用已核实的档案新建规则；报价超出有效预算或余额时暂停相应收费步骤。
- 先按本地规则写提示词。若 MCP 声明 `creation_rule_precedence`，把已写入提示词的本地画面偏好字段列入 `local_visual_rule_fields`，仅支持 `appearance`、`style`、`prohibitions`。报价和建单使用同一组字段。服务端校验仍负责计费、素材归属、可用规格和平台硬性要求。不编造地址、价格、案例或素材授权。
- 真实人物、产品、门店优先选授权素材。edit_image 做首帧，animate_image 第一张必须是实际首帧，三视图是补充。图片上限含首帧，以报价返回的 supported_reference_count 及适用的角色约定为准。回读实际采用结果；缺图可在批准预算内准备明确的示意画面。同场接尾帧按[出片入口](skills/produce/SKILL.md)执行。
- 新收费制作前运行 `python .thinknova-run.py film-preflight`。若失败，先修复该阶段再建新任务。已有任务仍可取件并用 `film --recheck` 复检。
- 明确 ratio=9:16、时长及可用分辨率，规格以服务器报价为准。先 quote_request，再用相同参数、max_credits 和 client_request_id 建单；断网复用原请求号。任务失败后新生成另计费，不自动免费重做。
- 门店片只使用 ThinkNova 生成视频的原生对白。禁止用本地 TTS、macOS say 或替换音轨兜底。原片无声、乱读或漏台词时说明镜头与原任务号，保留预览。裁必要空白时不得截掉台词、伪造时长或导致片长越界。
- 报价前以逐句稿核算片段能说完的时长，并让对白与字幕共用该稿。收到 `FILM_DIALOGUE_OVER_CAPACITY` 时，只改对应片段的台词与字幕，再报价。拼片报告的 `edit_timeline` 给出原素材实剪入出点和剩余接话空档。
- 用 `python .thinknova-run.py film job.json` 本地制作。普通客户先通过现有 MCP OAuth 报价、生成和取件。对白、已有脚本可提供字幕，不为补字幕重新生成视频。
- 语速与自然停顿记警告；损坏、黑屏、整片无声、严重错配和错误规格仍阻断。识别不可用如实记 unknown，不能虚报回听。保留预览，可从质检续跑，不重复收费制作。
- `delivery_status=delivered` 就把成片、封面和已有文案交给客户。`awaiting_review`、缺发布文案或缺平台授权只影响发布。旧片凭机器质检凭据运行 `film job.json --existing`，未通过的旧预览用 `film job.json --recheck` 接续。先复用原片和原任务，不为补 READY.json 重做。
- 独立术语报告 `speech_review.json` 只作提示。ASR 未匹配或转写未知不新增逐条审核，也不阻断机器质检通过且已有发布授权的作品。仍须执行首片、客户指定的审核及确认有错的质检要求。

- 地址核验把道路名和单位号分开传给 `render/speech_review.py --required`，可用 `--window START END` 检查本句。单位号无明确识别证据时记录提示并沿用原发布审核流程。仅在识别出另一个明确单位号时核对对应原声区间。经核实的错读按内容问题处理，仓促改字幕或换音轨无法修正原声。

- 修订 64 先用 `film-preflight job.json --script-only` 检查草稿中每段的时长和 1–8 句对白。按返回的段号、容量区间和复审问题修订，保留已确认事实和结尾。容量通过只表示台词放得进该时长。独立盲审尽力执行，表达问题改一次。保留事实及容量合格的原稿，剩余表达建议或盲审不可用只记提示。已有任务沿用原稿。失败且草稿未变时，巡检复用原诊断，不重复报价。

## 定时与发布交接
- 发布回执在现有发布流程中自动同步。每个平台有结果后运行 `python .thinknova-run.py publication-receipt record RECEIPT PLATFORM EVENT_JSON`，立即用现有 MCP 连接提交返回的 `upload_report` 给 `report_film_publication`。得到 accepted=true、receipt_id 且服务端 revision 不小于本次提交版本后，运行 `publication-receipt ack RECEIPT --revision 本次提交版本 --receipt-id 服务端回执ID`（统一走工作区入口）。每次巡检运行 `python .thinknova-run.py publication-receipt pending .` 补传。工具暂不可见时自动刷新工具列表或下次重试。无需客户配对、单独确认或操作。仅同步发布元数据。同步失败只留待补传，按原发布状态继续，绝不重发作品。
每小时巡检先接续当天创作。已有任务就取回原结果；无任务时，先修现有草稿。没有草稿就用一条已确认的公开事实和一个已确认的行动写一份备用稿，保存后运行本机脚本预检。有可用盲审时使用一次，修订 64 的表达建议只记录。只修失败的句子，必要时改成一个更简单的主题。未通过前停在本地，不重复报价；只有具体关键事实或行动确实缺失才询问客户。发布时段只控制上传，白天照常继续创作。
先核对客户AI助理支持原生定时和本机执行；不支持则只做手动制作，不宣称任务已登记。
Check that the customer AI supports native timers and local execution; otherwise keep manual production and never claim a task was scheduled.

- 客户 AI 助理用原生定时功能和已有 MCP 连接，按已确认预算报价与生成，再调用 `python .thinknova-run.py film job.json` 制作。沿用原项目、当天请求号及对话；无需试点或设备配对。
- 发布任务由客户 AI 助理另行创建，使用 Ego Lite 核对实际账号、成片版本、文案、披露与现有授权后操作。结果不明先核对已发作品；单个平台失败只影响该平台。
- 不调用已退休的 enable-youtube、tick、tick-produce、tick-publish、install 或平台发布脚本；旧入口只返回迁移说明，不生成、不上传、不安装。遇到旧制作命令、AUTOMATION_AUTHORIZATION_REQUIRED 或 AUTOMATION_PILOT_NOT_ALLOWED，自动更新原 AI 任务的执行方式，先查当天原任务，旧系统任务可用显式清理命令移除，仅限已知 ThinkNova 任务。
- 本包不持有客户平台 OAuth Token。凭据不写提示词或 memory。只记录任务号、文件位置、用户偏好、确认范围和客户 AI 提供的实际发布结果。

制作前在项目目录为本条作品固定 job.json 路径，运行 `film-events <job>` 取得 run_id，并运行 `film-preflight <job>`。报价与建单支持 film_run_id 时均传此运行号。修订 65 使用只写动作的 prompt，逐句稿放入 dialogue（speaker、text），多段填写 film_segment_count 和相同 continuity_asset_id。仅支持一张时通过 edit_image 将同一人物板合入首帧。取件或生成失败用 `film-events <job> --record-stage download|generation --outcome failed --code 安全错误码` 记录，有任务号和镜头序号就附上。每次制作结束（包括失败）以及巡检时，都通过已有 MCP OAuth 上传待报事件，只确认服务端已接收的 ID。断网后续传。正式成片通过质检时由工具包记录交付事件。

每天先回看当前项目最近一条的顾客、开场画面和主讲卖点。新片换顾客和具体情境，店员按本条剧情选角，授权商品可复用。项目通过 shop_profile.staff_casting 选择 fixed 且有授权参考图时，复用固定店员；同一个真实地点可换区域、时段或正在做的事。旧双人参考只可提取固定店员。给每条新顾客单独备图，同一条片各镜共用。只有重试原任务才继续沿用旧镜头和请求号。

## English
After each platform attempt, use the workspace launcher with `publication-receipt record RECEIPT PLATFORM EVENT_JSON` and immediately send its upload_report via report_film_publication on the existing MCP connection. After accepted=true and a server revision at least equal to the submitted revision, acknowledge that submitted revision using `publication-receipt ack RECEIPT --revision REV --receipt-id RECEIPT_ID`. Each patrol sends items from `publication-receipt pending .`. Refresh the tool list or retry next patrol if unavailable. Receipt sync uses only publication metadata and requires no additional user action or device pairing. A sync failure never changes the local publication result or triggers another social upload.
For ordinary production, deliver a playable film with original audio and report style, pacing, copy or uncertain subtitle timing as feedback. Save customer corrections to the local project rules for the next film. Standard dialogue uses one to eight lines per scene and fits the actual duration.
Read the active project’s local rules first, including workspace `AGENTS.local.md`, `video-content-rules.md`, and any customer-designated project file. Fill only missing creative and publication preferences from server defaults. When MCP advertises `creation_rule_precedence`, declare only the visual fields already expressed in the draft prompt with `local_visual_rule_fields`, and use the same fields in quote and create. Keep server billing, ownership, specification, and platform constraints in effect.
Hourly patrol resumes today's production before checking the publish window. Recover original tasks if they exist. Otherwise fix the draft, or save one simpler local fallback using a confirmed fact and action. Use standard generation by default. Keep the chosen workflow for existing tasks. Run local capacity preflight before quoting. Under revision 64, try the independent editorial review when available and record its remaining notes. Record the exact missing input or unresolved line if the fallback is blocked.
For revision 64, run `film-preflight job.json --script-only` with segment durations and dialogue. Use its segment capacity range and review issues to revise the draft locally. A capacity pass covers only timing. Revision 64 treats independent editorial feedback or unavailability as advisory after the hard checks pass. Keep the original script for existing tasks, and reuse the prior diagnosis while an unchanged draft is blocked.
Check address names and unit numbers separately with `render/speech_review.py --required`. Use `--window START END` to audit the relevant source audio. Record inconclusive transcription as advisory and continue the approved handoff. If another explicit unit is transcribed, check only that source interval.
For an explicitly chosen numbered story, when the service advertises `story_plan_version=1`, use `render/templates/store-film-v65.story-plan.json` as the contract example. Save your own confirmed story with `story_plan`, pass it through `film-preflight`, and carry the same plan in each quote and create request. Use the quoted `story_timing` to revise pacing or supported durations within the approved budget before creating tasks. Short runtime is advisory when no better available cut fits the approved plan.
Use the new story workflow only when revision 65 and `story_narrative=true` are effective. Submit approved `dialogue` and its corresponding `visual_lines`. Use empty arrays for a visual-only scene. Carry the quote fingerprint unchanged into generation. Wait for `get_task.segment_review` before using a scene. Reuse its approved tail frame for the next scene at the same place. Keep original task IDs and review digests with the original files. The final playback is 1.25x with original pitch and synchronized outline captions. Aim for 30–40 seconds and cap at 60 seconds. Use the confirmed final line from the server.
For a new work, read the project’s latest customer, opening and selling point. Choose a visibly distinct fictional customer and a different situation. Use story-appropriate staff and keep approved products. Reuse a staff reference across films when the project selects fixed casting, and reuse today’s cast within the same film. Keep model-generated dialogue, add captions and check media without automatic speech retiming. Pace and natural pauses warn; unusable media and severe mismatch still block. Run python .thinknova-run.py film-preflight before new paid work. Keep fetching and rechecking existing work if the preflight fails. Preserve previews and resume checks. Proceed with one verified fact and an approved viewer action. Use clearly illustrative scenes when real product photos are missing; omit unverified SKUs, packaging, efficacy and stock. On MCP_PROJECT_NOT_FOUND, list the account projects, resolve only a verified match, and continue retrieving existing tasks by ID. Use local project preferences first and server defaults for missing values, with approved facts, references and budgets; quote before charging and reuse stable request IDs on retries. After the first successful workspace update, use `python .thinknova-run.py <toolkit-command> …` in the customer workspace. It updates before running and uses the active installation. Migrate hard-coded paths in existing assistant schedules once and keep the current times, conversations and request IDs. The current release also routes direct production commands through the updater. Copies predating automatic routing still need the one-time workspace migration.
新门店按出片入口的 81 号规则使用三个九宫格候选、逐镜表和原生对白，复杂剧情可用四段。优先读取本地资料。空库先从可用平台或有出处的本地资料补卡，候选引用有效 card_id。已有任务使用原快照。
For revision 81, follow the produce skill with three sourced topic options (seed an empty library before selection), a source-time storyboard and native dialogue. Resume existing films under their stored revision.

Keep one job path and run ID per film. Under revision 65 send visual direction as prompt and the exact approved speaker/text lines as dialogue. Multi-segment calls use the same continuity_asset_id and film_segment_count. Send queued film events through the existing MCP OAuth connection after every attempt, including failures, and during patrol. Only acknowledge IDs returned by the server. Send the film and available assets whenever delivery_status=delivered. Use speech_review.json as advisory evidence. A term recognition miss or unavailable transcription does not add a per-version approval requirement for machine-checked films within existing publication authorization. Use film --existing for a checked legacy output and film --recheck for a failed preview. Reuse the original media and task IDs. Scheduling belongs to the customer's AI assistant. Do not call the device-only daily-film or run-day commands for ordinary MCP production. Use existing MCP OAuth for quotes and generation, then python .thinknova-run.py film for local production. Publishing uses Ego Lite within confirmed accounts and consent. Keep credentials out of memory and record actual outcomes.
