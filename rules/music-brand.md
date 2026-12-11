# 音乐驱动品牌片 / Music-led brand films

仅当客户或本片明确选择时在稿件顶层写 `film_form=music_brand`。保留 `shop_profile.category=event_promo` 和真实活动资料。先核对 get_content_rules 的 quality_policies.91.music_brand.enabled。未支持时先做本地脚本或原片剪辑，不把对白片失败的任务换片型重报。

1. 依次完成取料、提卡、选题、定节奏、逐镜、独立核对。每步跑 `python .thinknova-run.py film-preflight JOB.json --script-only`。选有商用依据的本地音乐，填写 music 相对路径、music_license.source、commercial_use=true 和文件 sha256。不得把未知来源填成已授权。填写 writing_story.synopsis、beat_plan、brand_plan。无需荒诞设定和口播。
2. STREAK 示例。清晨电梯里系鞋带，推门接球完成动作匹配，球落地切到真实场馆全景，观众起身接最后一次得分。按资料选真实品牌球衣、地板、场边牌等自然露出，远近交替。不同作品换开场和参与者。用有依据的场馆图和品牌素材，禁止编造场馆或让模型猜标志。无实物时可使用经位置核对的 product_overlays 或 event_promo.logo_file 短时叠加，避开人脸和动作，不固定挂角标。
3. 选 Hip-Hop、Rap 或 Trap 等适配节奏的授权音乐，优先无人声版本。原片保留运球、鞋底、欢呼等现场声，不生成配乐、对白或品牌旁白，不用 TTS。每段 15 秒，共 3–4 段。每段 location、duration_seconds 和至少四个不同镜头。每镜填 start_seconds、end_seconds、framing、action、sound 和 dialogue_indexes=[]，连续覆盖 0–15 秒。成片第 2 秒的落点对应原片第 2.5 秒。每段单独从零计时。
4. 真实活动复核场地和当天高潮，唯一行动写在发布文案，action_evidence.closing_lines=[]。仅在明确招募时引导报名。首次报价前再执行一次不带 --script-only 的 film-preflight，检查本地音乐可解码和音量。审核使用当前 film-review-template 与独立上下文。报价用 video_quote_fields 及原首帧、授权参考、请求号和视觉提示，限 animate_image。核对 81/91、film_form、稿件摘要和 audio_mode=natural_sound_local_music。音乐留在本机。
5. 用定稿 segments 生成 clips，逐段补 file 和 task_id，去掉 segments。保留 music、music_license、film_form、81/91 版本，写 featured_service 和 out。用 `python .thinknova-run.py film JOB.json`。画面与原声统一 1.25 倍，之后按原速混入音乐，music_db 默认 -6，范围 -24 至 0。回看实际动作落点、现场声和商标，检查无意外对白。节拍按分镜规划，工具不自动识别节拍或验证商标。交付前按客户要求核实画面。

## English

Opt in with film_form=music_brand only. Keep the project category, event facts and permissions. Confirm quality_policies.91.music_brand.enabled for new video orders. Follow the six guided steps. Record writing_story.synopsis, beat_plan and brand_plan. Use verified venue imagery and genuine brand assets on court, boards or clothing. Vary daily openings, build through a challenge to a wide arena reveal and a real event-day climax. Never use a persistent corner watermark.

Choose local commercially cleared music (music path, music_license.source, commercial_use=true and sha256). Prefer instrumental Hip-Hop, Rap or Trap. Use 3–4 segments of 15 seconds with location, duration_seconds and at least four distinct contiguous shots each. Specify framing, action, sound, start_seconds, end_seconds and empty dialogue_indexes. Keep action sounds only. No narration, TTS or generated score. Use the current review template with closing_lines=[] and put the verified action in platform copy.

Run film-preflight without --script-only to check the track before quoting. Use video_quote_fields with animate_image only. Check 81/91, music_brand, draft digest and natural_sound_local_music. Convert segments to clips with file and task_id, retain music and license fields, set featured_service and out, then run film. Picture and location sound play at 1.25× before the normal-speed track is mixed. Plan source cuts at final beat times × 1.25. Review sync, sound, brand and venue visually and by ear. No automatic beat or identity detection.
