# 定时制作接续 / Scheduled production

## 助理自动准备参考图 / Automatic reference preparation

普通门店稿第 4 步完成后，保留原 JOB、film_run_id 与项目，先执行 python .thinknova-run.py film-direct --project-key KEY --job JOB --prepare-assets。缺图只报价，已有任务优先取回。客户不用填 ID。
For ordinary store drafts after step 4, run the command above on the original job. Reuse paid assets before quoting missing images.

- 旧稿只有 location、storyboard、dialogue 时，按原运行直接续做。工具包按段优先用 first_frame_prompt、同一 image-plan.json 内 reference_prompts.frames（例如 {"1":"近景，店主拿起样张"}）、原 prompt，缺省时自动取地点和第一镜景别、动作。不要回填或替换原稿。零额度只读报价，人物及场景图可先报价；首帧须等实际参考资产到位。缺第一镜动作时助理从定稿提取画面补入本片计划，不更换请求号。
- Resume storyboard-only jobs in place. Opening images use first_frame_prompt, then the scoped reference_prompts.frames keyed by segment number, then prompt, otherwise location and the opening shot’s framing and action. Keep the original job intact. With a zero cap, quote only. Quote dependencies first and use actual assets for the frame. Resolve missing visuals from the approved script in the scoped plan, retaining the request ID.
- 复用本片 reference_boards.cast（角色名到资产号）、scene 和每段 first_frame_asset_id 或 first_frame_task_id。配角写入 appearing_cast。不要复用其他项目或本期禁用的人物。prepare_image_plan 时由助理根据本稿写入返回的 plan_file，保留 project_key、film_run_id。只为剧本虚构角色列 fictional_cast 名称数组，reference_prompts.cast 按名称描述外观。允许虚构布景才写 reference_prompts.fictional_scene=true 和 scene 描述。真实人物、场馆用已有项目图，plan_file.reference_boards 下的 cast 和 scene 须在本项目已授权清单。仅报价未建单的旧首帧保留 first_frame_request_id，核实后标 first_frame_quote_only=true。不编造授权。
- Use scoped cast and scene references and saved frame receipts. For prepare_image_plan, write the indicated plan file with the exact scope, fictional_cast names and reference_prompts.cast descriptions. Only fictional sets may use reference_prompts.fictional_scene=true and reference_prompts.scene.
- 已批准先出图、分项预算及单片/日/周剩余均满足时，助理追加 --execute --max-credits N。N 为本次素材批次总上限（含已记账图片），不得挪用视频预算。processing 用同命令接回。原巡检 film-recover --execute 同时传原三项预算及 --asset-run-id RUN --asset-budget N，只对指定当天作品补图。结果不明查原单，不换请求号。
- Only execute within approved image, film, daily and weekly limits. N includes the batch's prior image spend. Use the same run and command on retry. Patrol requires the exact asset run ID and allowance.
- inspect_frames 时由助理打开 frames[].file 或按原任务取图，用真实观察填写 observation_file。格式为段号字符串到记录的映射。复制该段 first_frame_asset_id 和 sha256，亲眼核实使用动作和隐私后写 in_use、privacy_checked、visual_observation；核实背景与场景图一致才填 scene 资产号和 evidence 画面细节。未见不能代填。三图上限用两人和场景做首帧，背景确认后视频带首帧和两位角色图。重复相同命令至 bound，按第 5、6 步复核后再报价。无需让店主手填或重装。
- Inspect each returned image. Key observation_file by segment number string, echo first_frame_asset_id and sha256, record actual in_use, privacy_checked and visual_observation. Only record scene and evidence when the scene is visible and verified. Repeat until bound and recheck steps 5–6 before the video quote. Never infer visual success from a task receipt.

## 原任务与取件 / Resume and retrieval

1. 在项目根目录使用 `python .thinknova-run.py film-direct --project-key KEY --max-credits N`。KEY 为真实项目键，无项目才用 default。N 不超过已允许的单次额度，省略时只读。遇 bind_via_current_oauth，通过当前账户的原生 MCP 或已连接的本地 OAuth 客户端调用 bind_film_production，原样传本次命令返回的 arguments。核对项目及额度，生产绑定成功后重复原命令。401 由宿主自动刷新一次后重新绑定；没有有效连接则保留进度，下一次可用会话自动接续。撤销或暂停时停止，禁止索取、导出密钥。
2. 上述命令追加 `--request request.json`，文件格式为 {"tool":"get_content_rules","arguments":{}}（用标准 JSON 双引号）。普通短剧或图片按实际工具填完整参数和稳定 client_request_id。门店视频改用 `--job JOB --segment 1 --quote-input shot1.json`，按 film-preflight 输入准备。核对原片前不跳过第一段检查。
3. 先只读报价。按单片、日、周剩余预算及账户限制重新算 N，只有在既有授权内追加 `--execute`。完成一段后再继续。结果不明重复同一指令及请求号，已知任务可用 `--task TASK` 只取件。门店重跑原指令以接回剪辑。检查返回的 edit_job，按原有工具做好原片审核与字幕，补齐剪辑所需字段，然后 `python .thinknova-run.py film EDIT_JOB`。仅以正式交付结果为准，发布仍走 Ego Lite。

Use the real project key (default only without projects) and an approved per-request ceiling N. Bind only the locally generated arguments via the active OAuth client, verify production_bound and retry. On 401 refresh once through the host. Resume when connected, stop on revocation or pause. Use --request for rules, images and drama, --job with --segment and --quote-input for store video. Quote first. Before --execute cap N at the remaining approved film/day/week limits. Keep the same request ID on retry. Use --task to retrieve. Review the sources and finish the returned edit_job with film. Publication remains separate.
