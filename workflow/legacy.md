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
