# Quality 91 / 质量91

重拼已有原片：先核对原任务、文件摘要、版本和隐私凭据，在原工程副本使用新输出名。
只运行本地拼片，不重新报价、生成或发布。商品贴图错误按报错段检查文件、位置、时段和形状，
不要用删除片尾文字代替。已对齐台词的低置信度词保留时间窗并告警；缺词时间或时间逆序仍阻断。
核对预检返回的 local_toolkit_version 和 local_toolkit_revision，不用仓库版本代替客户机实测。

For local reassembly, verify task IDs, hashes, revisions and privacy receipts. Use a project copy
and a new output name. Do not requote, regenerate or publish. Fix product overlay placement,
timing, shape and file in the reported segment, not the closing text. Aligned low-confidence
words stay protected with a warning. Missing or disordered timestamps still block delivery.
Check local_toolkit_version and local_toolkit_revision from preflight on the actual device.

## Scope / 版本边界

New work selects the string `quality_policy_revision: "91"` only after the server advertises
`supported_quality_policy_revisions` containing 91 and its independent 91 descriptor, and the
quote/create schema supports the field. Do not mistake a revision-90 descriptor for 91.
Keep the same revision and draft on quote/create. Existing 90 jobs keep three lines/two shots;
older jobs and already-paid retrievals keep their original contracts. No silent paid downgrade.

新片先核服务端 `supported_quality_policy_revisions=[90,91]` 及91独立descriptor、报价建单schema；
同一新稿/报价/建单显式带字符串91。不能把90描述当91。90保留三句两镜，历史单不迁移，
既有付费任务可继续取件。能力不足写升级待就绪，不自动降级收费。

## Originals And Explicit Overrides / 原文与明确覆盖

Nine full originals are preserved without edits in [source91](source91/):
[writing](source91/writing-original.md), [eight checks](source91/review-original.txt),
[topics](source91/topic-original.txt), [knowledge](source91/knowledge-original.txt),
[publication attachment 3](source91/publication-original.md),
[genre](source91/genre-example.md), [D](source91/draft-d-example.md),
[C](source91/draft-c-example.md), [event](source91/event-example.md).
The examples are fictional context, not customer facts, permission, current prices or passing fixtures.

九份完整附件只引用，不重写。D/C/类型/活动示例均虚构，不能充客户资料、许可、实时报价或合格证明。
本次最新覆盖：每段15秒、至少四句有效不同对白、四个有效不同镜头，五句五镜允许，仍须实际说得完；
覆盖原八项中“三镜”及旧示例的三句/十秒方案。源时间连续覆盖0-15秒，逐句索引有序恰好覆盖。
`film_form='genre'` 恰三段，允许同场逐步升级；普通shop至少三个不同地点，通常三段，装不下可四段。
活动明确 `shop_profile.category='event_promo'` 或 `film_form='event_promo'`，不能为套模板伪造活动。
新91不机械因“拍/镜头/角度”字样拒稿，要按角色对白语义审；客户明确文字、品牌、隐私许可不删。

Latest overrides: every segment is 15 seconds with at least four effective distinct lines and four
distinct valid shots; five are allowed within actual capacity. Genre is exactly three segments and
may escalate in one place. Ordinary shop uses three distinct locations (three or four segments).
Event promotion has its own confirmed category/form and three mandatory checks, not the ordinary
shop progression. Source-time and ordered dialogue coverage remain strict. Never reject dialogue
mechanically for filming-related words; review their meaning. Preserve customer text and brands.

## Materials / 本机资料

按知识原文在客户项目本机整理 `店铺底卡.md`、`卖点卡.md`、`限制清单.md`，本工具不写服务器。
底卡只存已给的店名/地址/时间/联系方式/产品/活动/成交方式，不补空。
目标拆5-10张单事实卖点卡；每张含事实、谁会遇到、场合、可拍动作及结果、限制引用、来源。
纯价格不单独成卡，不把同一事实改写凑数，不把平台规则或AI推断写成店主禁令。
不足5张或原主数据不足三条不同已确认可公开事实时，报告具体缺口并保留实际资料，不虚构补齐。
一条片只选一个 `selected_card_id`，`selection_reason` 写为什么；其余事实只核真，不全塞进稿。
genre的同场例外不是事实真实性豁免。

Normalize only local knowledge, never shared server data. Keep existing grouped `confirmed_facts`
string arrays and cite exact group/index/text with source/confirmed/public in `fact_evidence`.
`knowledge_cards` is 5-10 objects: `id, fact, fact_reference:{group,index}, audience, situation,
visible_action, visible_result, limitations:[original restriction references], source`.
Insufficient genuine cards/facts require input, never padded invention. Pure price is not a card.
`restrictions` contains only `{original,speaker,date,source}` from owner statements; preserve exact text.
One film uses one card; the semantic review checks this rather than keyword matching.
Server topic cards are at **`get_content_rules.response.topic_cards`**, not invented nested defaults.
Use three candidates and one selected topic; expired cards are not current facts. Topic restrictions
are limitations, not an invitation to invent dates, school names, prices or registration.

## Independent Review / 独立上下文审稿

```text
python .thinknova-run.py film-review-context job.json
python .thinknova-run.py film-review-template job.json
python .thinknova-run.py film-preflight job.json --script-only
```

首命令输出白名单上下文：定稿、选中卡及必要事实、原文限制、11项清单；不带创作过程、往期作品、
改稿意见或生成历史。实际在独立干净上下文审，报告写 `quality91_review`，不自填模板为已审。
沿用90的version=1/attempt/fact_evidence/action_evidence/checks结构，另加91版本及independent_context。
审核身份不能由本机认证；`reviewer_identity_verified=false`、`semantic_understanding_verified=false`、
`independent_context_verified=false` 始终保留，只能确认上下文证据结构和摘要绑定。
只有provenance=independent而无上下文证据不够，返回待审，不称实际独立agent已确认。

`review_context_sources` 为必要来源 `{source,sha256}` 列表，sha256为原件字节摘要。
`independent_context` 必须含CLI上下文摘要、同一sources、`isolated:true`、
`input_scope:'draft_facts_restrictions_checklist_only'` 及非空 `evidence`（真实独立审阅输入/输出定位）。
程序不联网查证或认证这些声明。报告摘要变化即失效，不能用旧审核通过新稿。

Eleven independently evidenced pass/fail/unknown checks:

1. `single_selling_card`: exactly one selected selling-point card.
2. `specific_opening_trouble`: the first line addresses another person's specific trouble.
3. `segment_density`: four effective lines/four shots per 15-second segment, capacity intact.
4. `opponent_and_two_reversals`: an opposing character and two situation-changing reversals.
5. `selling_point_once_in_reply`: the one selling point is spoken once as a reply.
6. `spoken_instructions`: dialogue does not read filming instructions, judged semantically.
7. `action_without_benefit`: dialogue is not just narration of visible actions.
8. `confirmed_closing`: the exact approved shop/organizer name and one action at the end.
9. `factual_integrity`: facts and limitations match their actual sources without invention.
10. `layperson_understanding`: an outsider understands who sells/does what and the conflict/result.
11. `story_progression`: meaningful escalation/reversal; genre opens as a genre story and reveals
the shop/product, while ordinary shop progresses problem/process/observable result.

前八项对应原八项，后三项独立核真、外行理解、故事推进，不能用同一个总勾替代。
每项需非空具体镜头/台词证据。fail+attempt=0只改一次；attempt=1仍fail停止该稿报价；unknown/缺独立
上下文证据待审。不运行无限改稿或收费审片。attempt是声明，不冒充防篡改次数账本。
Review failure permits one local revision only; a second failure stops quoting that draft.
Unknown or absent context evidence requires review. No automatic paid visual review or retry loop.

活动另外三项 **各自全过**：`event_name_and_type` 活动名和类型；`confirmed_single_action` 唯一看/关注/报名行动；
`layperson_conflict_reversal` 外行理解并有冲突反转。`event_profile` 必填name/type/source/confirmed，
action仅watch/follow/register，action_text/action_source/action_confirmed与确认行动证据一致。
报名额外要求registration_source指向资料明确原文，不能默认编报名入口、档期或奖项。
Events require three separate passes, with sourced confirmed event identity and exactly one approved
watch/follow/register action. Registration needs explicit existing registration source material.

确认尾句 `action_evidence.closing_lines` 原样绑定实际最后一句或两句对白，保留店名和唯一行动。
默认不新增CTA叠层或“AI示意”尾字；`closing_overlay` 可缺省或[]，客户明确要求叠字时原样保留并绑定。
`required_identifiers` 中必须保留标识不能被发布规则静默删掉，有冲突暂停确认，不改客户原文。
Approved final one/two dialogue lines retain name/action. No default extra CTA/AI-example tail overlay;
preserve explicitly required identifiers and text, escalating conflicts instead of deleting them.

## Digest And Privacy / 摘要与隐私

91摘要沿用90的Python JSON字节算法（ensure_ascii=True/sort_keys/compact/allow_nan=False），
投影包含quality90.DIGEST_FIELDS以及quality91.EXTRA_FIELDS。另含film_form、资料卡/选择、原文限制及来源、
活动、隐私、角色/造型、参考素材、题材选择/卡和constraints。报告自身不入摘要。
这与服务端隐私requirements_sha256的ensure_ascii=False算法不同，不能混用。

Call main-owned **`privacy91.validate(job)`** for 91 only. None means no applicable restriction;
dict must have status ready, otherwise fail closed. Missing helper or result blocks, never bypasses.
Script stage validates typed `job.privacy_requirements={version:1,rules:[{role,appearance,
restriction,original,source_reference}]}` only; 1-8 rules, restriction no_front_face/no_identifiable_face.
Unknown roles require review; do not expand owner restrictions. Main-owned after_download/delivery gate
binds managed first_frame/video receipts to actual file SHA, task, asset, run, project, stage and expiry.
First-frame receipt goes to quote `privacy_receipt_id`; video receipt belongs in `clip.privacy_review`.
Missing engine/flag returns needs_review; sampled_review is not every-frame verification.

只在91调用主线程helper，不修改它；脚本预检通过不等于隐私画面验收。媒体门槛由主线程接入。
本工具不调用收费隐私或画面审查，不把抽帧说成逐帧保证。

## Publication And Final Film / 发布与成片补充

按附件3为五平台分别写标题/body/topics，运行 `publication-preflight PACKAGE --platform PLATFORM`。
PACKAGE显式quality_policy_revision=91，platforms[platform]保存title/body/topics及quality91_publication_review。
发布摘要由quality91.publication_sha256产生，排除报告和回执自身，绑定文案、平台、成片路径、原asset/task摘要
及必须保留标识。报告checks见PUBLICATION_CHECKS，每项带具体证据；产品事实逐条fact_evidence:{text,original,source}。
本地检查长度、句数、话题、疑似导流等结构，再由语义证据确认悬念、不剧透、具体人群提问和事实原文。
冲突只报告，不删除客户文字/品牌。附件明确是本地编辑规则，不把经验性150字符等说成平台硬限制。
Facebook按分平台1-3话题，其他3-4，Instagram不超过5；中文/海外语言和四角色话题由语义清单核对。

Only Ego Lite handoff is enabled, not an uploader. A copy pass returns ready_for_handoff, never published.
Native AI label remains pending_manual/unverified even if the package says true; a hashtag is not the label.
At actual publication inspect the native toggle and platform receipt in Ego Lite, record post ID/URL/time
and actual evidence via the existing publication-receipt flow. Unknown means manual follow-up, not success.
No new auto-publisher, customer-machine action or paid sample is authorized by a local preflight.

发布前还须通过当前OAuth认证的get_result回读各原任务privacy_review.status及实际绑定，不能凭本机
quality91_publication_review或自填privacy_review.status=true证明服务端已审。离线只核绑定，抽帧不保证每帧。
The customer assistant must re-read each task's privacy_review via authenticated get_result before
publication. Local evidence checks are not receipt authentication or every-frame guarantees.

成片补充由另一写集负责：真实成片画面/台词/切镜、人物一致性、原片及成片时长、空白/字幕/BGM等
依实际产物检查，不把本脚本结构通过当成成片验收。不重拍已有付费单、不删客户必须保留标识。
每日1-2条合计<=400仅预算指导，实际报价/授权和更低MCP限额优先，不新增程序收费限额。

## Integration Boundary / 联调边界

`quality91.generation_arguments(job,segment,args)` is wired into automation's new 91 video quote
path. It carries `quality_policy_revision`, `film_form`, optional existing film_run_id/project_key,
privacy_requirements and the segment's existing privacy_receipt_id. Missing first-frame receipt
blocks before quoting; the toolkit never calls a paid reviewer to manufacture one. The real
quoted_generation_args transport preserves these fields into its existing creation arguments.
Existing paid-task recovery skips the new first-frame quote prerequisite. The 91 download path
re-reads get_result and copies its privacy_review/asset_id into the source clip, never inventing pass.

自动新91视频报价已调用上述参数构造器，真实quote函数出站字段及返回create参数有隔离测试。
但不是完整自动execute_store_plan验收：首帧受管审查/receipt取得仍由宿主当前OAuth流程负责，
film_run_id/project_key必须来自同一真实工作上下文，不能靠本机默认补成通过。取片报告保留后由
主线程/渲染侧privacy91媒体gate核task/run/project/reqsha/expiry/实际file，复制报告不等于已核真。

`toolkit.main(oauth_get_result=CALLABLE)` passes the host's **live authenticated OAuth get_result**
callback to publication_privacy_recheck before reserving the Ego Lite handoff. Callback signature:
`get_result({"task_id":"task_original"}) -> actual tool structuredContent`.
The gate always calls it again for every constrained source task and validates managed status,
receipt ID, task/asset/run/project/requirements/file digest and expiry. No saved boolean/report
substitutes for this read. No callback, changed source, failed or unavailable response means blocked.

CLI本身不持有客户OAuth连接；现有automation Client是设备令牌，不能冒充OAuth。带隐私约束的
91 publication-handoff在未注入实时回调时明确闭锁并列待查任务。宿主回调实际接线与真实OAuth
回读尚未验证，不宣称“文档提示即可端到端强制”。本轮没有导出或新存令牌，没有客户机/生产/收费实测。
Native AI labels remain pending_manual even after a privacy reread; these are independent gates.

Local verification: Python 3.12, seven combined suites (quality91/quality90/creative_review/revision64/
automation/publication_handoff/privacy91), 75 tests passed. Default Python 3.8 cannot parse the existing
publication test Z timestamps; the 3.12 extended storyboard suite lacks Pillow. No dependency added,
no manifest/build changes, no commit/push/deployment. Media acceptance belongs to the separate writer.
