---
name: thinknova-edit
description: Assemble, subtitle, check, and recover a ThinkNova film from downloaded original shots with native dialogue.
---

# 剪辑 / Edit

仅 shot_review 报 needs_review + FILM_REVIEW_ENGINE_NOT_CONFIGURED 时，保留原回执，用原片继续剪辑和发布检查。不要只因此等待、送人工、重审或补拍，也不要标为通过。官方剧本预检 ready 后，额外盲读或独审意见只留档，不再退稿、重审、补拍或追加预算。优先接回同一作品原单和素材。客户明确审核、编号剧情 segment_review、适用的隐私检查、成片质检和发布授权仍须满足。
For shot_review alone, needs_review + FILM_REVIEW_ENGINE_NOT_CONFIGURED is advisory. Preserve the receipt and continue editing and publication checks with the original. Do not wait, escalate, retry, regenerate or assume approval on that basis. After official script preflight is ready, archive extra editorial feedback without another review, rewrite, paid retake or budget request. Resume the same work and its media first. Explicit customer approvals, segment, privacy, final quality and publication checks still apply.

明确选择 film_form=music_brand 时先读[音乐品牌片](../../rules/music-brand.md)。该模式不套用下文的对白、反转、口播和对白字幕要求。项目分类、隐私、原片和预算规则保留。
赛事无对白概念片在单片 JOB 保留 shop_profile.category=event_promo、film_form=music_brand，明确设置 event_profile.footage_mode=concept。允许比赛段全部新生成，检查赛场全景和设计的关键回合。跳过下文真实场馆、当天实况及喊名要求，文案注明概念演绎。真实品牌、赛事事实和报名依据仍须核对。未选概念模式沿用原要求。
For an event_promo music_brand concept set event_profile.footage_mode=concept in the local job only. Use a generated arena reveal and staged play instead of documented venue, live action or spoken name. Label the concept in copy and verify brand, event and registration claims.
For explicit music_brand, use the [music workflow](../../rules/music-brand.md) in place of dialogue, reversal and speech checks. Keep event facts, original sound, privacy and budget controls.

## 修订 91 / Revision 91

- 仅新 job 显式设置 `quality_policy_revision: "91"` 启用；使用原生 65 剧情或 81 分镜流程。90 和未设置版本的旧 job 保持原契约。源 15 秒原片仍须完整、可解码，不因剪后变短而放宽源片检查。
- 默认检测并音画同步裁剪低于 -35dB 的静音，不需要逐镜头 `trim_silence=true`。内部静音收至最终约 1 秒；首尾各收至约 0.45 秒，避免接缝叠加。以可靠 ASR 逐词时间和前后 0.2 秒保护对白；无法可靠识别时阻塞，不猜剪点。
- 必要动作填写源片秒数 `action_window: [start, end]`；多个显式保护区用 `protected_intervals: [[start, end], ...]`。分镜可用 `necessary_action: true` 或 `protect_silence: true` 保护该分镜区间；产品贴图原区间也保留。仅保护这些区间，不因一个动作或贴图豁免整个镜头。纯动作段保留既有动作窗口，但缺可靠对白识别仍须复检。
- 复用字幕和贴图的现有剪后时间映射，只应用一次 1.25 倍速。记录 `silence_edit` 中的原秒数、移除秒数、剪后源秒数和实片时长。91 不再为凑 30 秒保留静音；允许安全剪后不足 30 秒，禁止 freeze、loop、补声或底声掩盖静音。
- 剪后及交付文件重新检测全片首尾和接缝。动作/对白保护后仍有超过最终 1.2 秒的静音、检测工具失败或 ASR 不可靠，均阻塞交付而不是 warning。不得以删对白或必要动作换取通过。
- 有隐私约束时，合成前调用 `privacy91.validate(job, media=True, base=job目录)`；所有片段须有通过的 `clip.privacy_review` 并匹配原始 `clip.file` 的 SHA。来源未知、引擎未配置或源文件变更均不能假通过。本机只校源绑定，不离线证明回执真伪；发布前仍须认证 `get_result` 重读。

Revision 91 applies only to new jobs explicitly declaring `quality_policy_revision: "91"`, using native 65 story or 81 storyboard editing. Revision 90 and legacy jobs are unchanged; complete 15-second source integrity checks remain mandatory. Acoustic edits below -35dB are automatic, without per-shot opt-in. Reliable word-level ASR protects dialogue with 0.2-second margins. Source-time `action_window`, `protected_intervals`, storyboard `necessary_action` / `protect_silence`, and product-overlay spans protect only their actual intervals, not the entire clip. Reuse caption/overlay remapping and apply 1.25x once. Record original, removed, edited-source and actual final seconds in `silence_edit`. Safe edits may finish below 30 seconds: never freeze, loop, replace audio or mask silence with ambience. Re-detect the edited timeline and final file, including head, tail and joins. Missing reliable ASR, failed detection or any remaining silence over 1.2 final seconds blocks delivery, even when necessary action prevents further cuts.

With privacy constraints, validate every raw clip before normalization using `privacy91.validate(job, media=True, base=actual_job_directory)`. Every clip must have a passing managed `privacy_review` bound to its source SHA; unknown origin or an unconfigured engine cannot pass. Local validation checks source binding only, not receipt authenticity. Publication still requires an authenticated `get_result` reread.

- 修订 81 请从原镜头用官方 film 入口导出；外部剪辑可提供入出点。40 秒成片约需 50 秒剪后时间轴；40 秒原时间轴加速后约 32 秒。复用成片时核对摘要及凭据中的 source_edit_seconds、duration_seconds、final_playback_rate。缺证据时用原素材重剪，勿给已加速成片再次加速。
- Export revision 81 from the original clips using the official film command. For a 40 s master allow about 50 s of edited material. Rebuild from originals when playback evidence is missing.
- 81 号 job 使用三或四段，每段填写 `planned_seconds: 15`、源片 `storyboard` 和逐句 `dialogue`。设 `script_rules_revision: "81"`，全片记录 `reversals`、末段使用 `closing_overlay`。可用 `ambience` 指向已授权环境底声。渲染会对原声、时间轴和字幕统一应用 1.25 倍速。
- `clips[].product_overlays` 可省略。每项填 `kind`（`detail` 或 `closing`）、`file`、`shape`（`circle` 或 `rounded`）、`corner`、`width`、源片 `start_seconds` 和 `end_seconds`，以及可选的 `text`。抽查该区间原画后填 `placement_review`，记录 `source_sha256`、同一源片起止时间及输出坐标的 `occupied_regions`（每项为 `[left,top,right,bottom]`）。工具根据已核实的区域移位或缩小，未复核时省略并写入报告。
- For revision 81, use the source-time storyboard, original audio and an in-scene closing overlay. Optional product overlays require source-bound placement notes with face and action regions. The renderer repositions, shrinks or skips overlays and applies the final 1.25× speed once.

- 在客户工作区执行 `python .thinknova-run.py film job.json`。沿用同一计划、原任务号和文件。视频使用模型原声。原片无声、乱读或缺词时按镜头记录证据，禁止本地配音或换音轨。
- 普通门店片和短剧从 `source_dialogue_timing` 看源片的实测对白、说话顺序、置信度和剪点风险。`source_start/source_end` 始终是源片秒数，`film_start/film_end` 是输出字幕位置。倒序时保留实测顺序及画面和原声，按实际位置放定稿字幕。重复句、转写不可用或证据不足时保留原剪点，记录疑点。只在确定画面和对白均安全时裁空白。
- 门店主副字幕白字黑描边，按安全宽度拆屏，双语共享逐句时间。热疗审查只有同一任务、原片摘要及明确时间段的已确认缺陷才由对应镜头处理。缺引擎或同场证据不足时复检。保留其他镜头，不重复收费。
- 通过后交付成片、封面、已有平台文案和检查报告。发生技术质检失败时保留本机预览及诊断，用 `film job.json --recheck` 接回该预览。对已有通过凭据的旧片可用 `film job.json --existing` 补交付包。需要补生成时只报价涉及的问题段，使用已批准范围。
- 需要平台发布时，把当前成片及文案交给[发布](../publish/SKILL.md)。

## English

Run the workspace film command. Review the uncut source timing before making cuts, keep original sound attached to picture, and map approved captions to observed speech. The final caption times are separate from source times. Retain playable previews for fault recovery and resume from the original sources and review record.
