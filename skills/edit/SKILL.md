---
name: thinknova-edit
description: Assemble, subtitle, check, and recover a ThinkNova film from downloaded original shots with native dialogue.
---

# 剪辑 / Edit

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
