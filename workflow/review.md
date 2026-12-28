## 短剧审稿 / Fiction scripts

普通 fiction 盲读、独审只给修改建议。无需两轮双过。以下门店独审要求不适用于普通短剧。成片真实音画问题仍按质检处理。
Blind and independent script reviews are optional advice for ordinary fiction. Store review requirements below do not apply. Actual media checks still apply.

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
