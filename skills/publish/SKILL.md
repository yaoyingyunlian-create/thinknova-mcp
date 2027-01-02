---
name: thinknova-publish
description: Prepare platform-specific copy and hand off an existing ThinkNova film to the customer's assistant and Ego Lite, including confirmed publication receipts.
---

# 发布 / Publish

仅 shot_review 报 needs_review + FILM_REVIEW_ENGINE_NOT_CONFIGURED 时，保留原回执，用原片继续剪辑和发布检查。不要只因此等待、送人工、重审或补拍，也不要标为通过。官方剧本预检 ready 后，额外盲读或独审意见只留档，不再退稿、重审、补拍或追加预算。优先接回同一作品原单和素材。客户明确审核、编号剧情 segment_review、适用的隐私检查、成片质检和发布授权仍须满足。
For shot_review alone, needs_review + FILM_REVIEW_ENGINE_NOT_CONFIGURED is advisory. Preserve the receipt and continue editing and publication checks with the original. Do not wait, escalate, retry, regenerate or assume approval on that basis. After official script preflight is ready, archive extra editorial feedback without another review, rewrite, paid retake or budget request. Resume the same work and its media first. Explicit customer approvals, segment, privacy, final quality and publication checks still apply.

老客户更新后，在已有巡检任务的第一次运行中逐一核对项目已配置的平台，即使当天没有待发作品也补录；单平台未登录只跳过该平台，不新建定时任务。
On the first existing patrol after upgrade, check each configured platform even without a scheduled post. Skip signed-out platforms independently.

使用 Ego Lite 核对本项目发布账号时（首次登录、切换账号、发布或巡检），从账号菜单进入当前账号自己的公开主页，读取账号名和公开主页地址。核对登录身份与本项目目标一致后，即使尚无作品也直接执行 `toolkit.py social-profile record PROJECT PLATFORM ACCOUNT PUBLIC_PROFILE_URL`。记录时自动上报。每次巡检先执行 `python .thinknova-run.py social-profile sync`，无需影片。旧连接器自动走 receipt 兼容格式，未确认项通过已有 OAuth 绑定的同步通道补传。若 film_sync.status=bind_via_current_oauth，助理通过现有连接调用返回的 tool 和 arguments，sync_bound=true 后再运行 sync 一次。不要手动转发、清队列、重新采集或改时间。联机失败保留原记录。仅记录本项目发布账号；计划中的账号、登录页或他人主页不能作为登录证据。主页同步故障只留待补传，作品链接继续走独立发布回执。只发送公开账号和主页，不发送 Cookie、凭据、截图或视频。

When Ego Lite verifies this project's signed-in publishing identity, open its public profile and queue the observed account name and canonical profile URL with social-profile record, even before the first post. Record sends automatically. Run social-profile sync before every patrol, even without a film. The toolkit uses receipt compatibility and the OAuth-bound reporting channel. For bind_via_current_oauth call film_sync.tool with its arguments and repeat sync once after sync_bound=true. Never forward envelopes or clear the queue manually. Keep post receipts separate.


## 91 本地检查 / Local Quality 91 Check

91先读[附件3原文](../../rules/source91/publication-original.md)和[91最新覆盖](../../rules/quality91.md)，按五个平台分别写title/body/topics。中文标题6-15字、英文6-12词，不剧透或讲卖点，悬念收尾；正文最多两句、具体细节+点名人群的具体问题，不索要互动；产品事实逐句有原文出处。通常3-4话题（人群/情绪、形式、品类、AI），Facebook分平台1-3，Instagram最多5。地点只用已确认真实片区，不编活动/价格/联系方式/功效，不加导流与免责句。客户明确必须保留的文字品牌若冲突只列差异，不能自动删。

用quality91.publication_sha256绑定各平台文案、成片asset/task摘要及须保留标识，在platforms[platform].quality91_publication_review填独立逐项证据和事实原句来源；运行`publication-preflight PACKAGE --platform PLATFORM`。publication-handoff对显式91包会先运行同一检查。通过仅ready_for_handoff，不等于发布或AI标签验证。客户助理仅用Ego Lite核账号、重复、平台原生AI开关及实际平台回执，未知标待人工；自报native_ai_label=true或#AI不算证明。沿用publication-receipt，不新增自动发布或收费审片。

For 91, read unchanged attachment 3 and the explicit latest overrides. Prepare separate per-platform title/body/topics from verified originals; bind the local evidence report to the actual copy and asset/task hashes. Run publication-preflight before publication-handoff. Pass means ready_for_handoff only. Use Ego Lite to verify the account, duplicates, native AI toggle and actual platform receipt. Unknown remains pending manual; true/hashtags are not platform proof. Preserve explicit customer text/brands and report conflicts without deletion. No new uploader or paid review.

有适用隐私限制时，发布前通过当前OAuth认证get_result回读原任务privacy_review.status，核对asset/task/run/project及摘要；本机报告只做离线绑定，不能以自填true或抽帧声称已认证/每帧保证。缺认证回读待人工，不新增付费调用。

When privacy restrictions apply, use the current authenticated OAuth get_result to re-read source-task privacy_review.status and scope. Offline binding is not authenticated receipt verification or an every-frame guarantee. Missing authenticated evidence remains pending manual; no paid review is called here.

- 按各目标平台已生效的规则写独立标题、正文、关键词或标签，核对作品版本、目标账号、已确认时段及已有审核要求。开头直接说观众会关心的事，正文用已核实的事实。小红书可先选题，再写标题、配图和正文，使用该平台适用的行动指引。
- 每个平台有结果后用工作区入口运行 `python .thinknova-run.py publication-receipt record RECEIPT PLATFORM EVENT_JSON`。先落盘，再自动同步。已注入连接器时优先原生上报，失败或缺确认自动走当前项目 OAuth 直连。sync=synced 即结束，禁止再报。每次巡检运行 `python .thinknova-run.py publication-receipt pending .`，自动补传后仅返回未确认项。若返回 receipt_bindings，助理用已有项目 OAuth 逐项调用 bind_film_production，原样传 arguments，确认项目匹配、production_bound=true 且 max_credits=0 后重试 pending 一次。无需客户复制密钥或确认。断网时保留队列。只传元数据，失败不重发作品。

Run publication-receipt record RECEIPT PLATFORM EVENT_JSON via the workspace launcher after each platform result. The toolkit persists first, tries the injected native connector when available and falls back to project OAuth direct sync on failure or missing confirmation. Never resend synced receipts. Run publication-receipt pending . during patrol to flush outstanding revisions. For receipt_bindings use the existing project OAuth connection to call bind_film_production with each arguments object unchanged. Check production_bound=true, matching project and max_credits=0, then retry pending once. Keep offline receipts queued. Metadata only. Never re-upload a post or request credentials.

- 发布由客户 AI 助理用 Ego Lite 核对账号并执行。工具包提供交接和回执入口，使用 README 中的 `publication-handoff` 与 `publication-receipt`。单个平台掉登录只影响该平台。提交不明先核对平台作品，确认未发且仍在已授权时段内才允许重试。
- 逐平台记录作品链接或作品 ID 和时间。只经现有 MCP OAuth 补传回执元数据，无需设备配对。排期复用客户 AI 助理的原生任务。

## English

Write per-platform copy from verified facts. Confirm the current film, account and approved window, then publish in the customer's existing Ego Lite workflow. Check for an existing post before any retry. Record verifiable platform results and sync receipt metadata over the existing MCP connection.
