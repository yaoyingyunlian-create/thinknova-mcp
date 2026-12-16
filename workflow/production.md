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


制作前在项目目录为本条作品固定 job.json 路径，运行 `film-events <job>` 取得 run_id，并运行 `film-preflight <job>`。报价与建单支持 film_run_id 时均传此运行号。修订 65 使用只写动作的 prompt，逐句稿放入 dialogue（speaker、text），多段填写 film_segment_count 和相同 continuity_asset_id。仅支持一张时通过 edit_image 将同一人物板合入首帧。取件或生成失败用 `film-events <job> --record-stage download|generation --outcome failed --code 安全错误码` 记录，有任务号和镜头序号就附上。每次制作结束（包括失败）以及巡检时，都通过已有 MCP OAuth 上传待报事件，只确认服务端已接收的 ID。断网后续传。正式成片通过质检时由工具包记录交付事件。

For ordinary production, deliver a playable film with original audio and report style, pacing, copy or uncertain subtitle timing as feedback. Save customer corrections to the local project rules for the next film. Standard dialogue uses one to eight lines per scene and fits the actual duration.

Check address names and unit numbers separately with `render/speech_review.py --required`. Use `--window START END` to audit the relevant source audio. Record inconclusive transcription as advisory and continue the approved handoff. If another explicit unit is transcribed, check only that source interval.
For an explicitly chosen numbered story, when the service advertises `story_plan_version=1`, use `render/templates/store-film-v65.story-plan.json` as the contract example. Save your own confirmed story with `story_plan`, pass it through `film-preflight`, and carry the same plan in each quote and create request. Use the quoted `story_timing` to revise pacing or supported durations within the approved budget before creating tasks. Short runtime is advisory when no better available cut fits the approved plan.
Use the new story workflow only when revision 65 and `story_narrative=true` are effective. Submit approved `dialogue` and its corresponding `visual_lines`. Use empty arrays for a visual-only scene. Carry the quote fingerprint unchanged into generation. Wait for `get_task.segment_review` before using a scene. Reuse its approved tail frame for the next scene at the same place. Keep original task IDs and review digests with the original files. The final playback is 1.25x with original pitch and synchronized outline captions. Aim for 30–40 seconds and cap at 60 seconds. Use the confirmed final line from the server.
