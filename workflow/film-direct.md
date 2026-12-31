# 定时制作接续 / Scheduled production

连接顺序：每次会话先用当前项目的 ThinkNova 原生 MCP 工具查余额、规则、只读报价和原任务。原生缺失或传输失败，由助理自动用工作区入口 python .thinknova-run.py film-direct --project-key KEY 接续，同一查询带 --request REQUEST_JSON，已有任务用 --task TASK。会话有原生工具不代表命令行已注入。保留原项目、稿件和请求号，收费报价与建单留在同一通道，结果不明先查原单。业务拒绝、撤销和预算限制不得换通道绕过。只用当前连接或工具包安全绑定，停用读取宿主配置或凭据的旧脚本，不索取令牌、不改定时设置。两种连接都不可用时保留队列，下次巡检自动续接。
Prefer native ThinkNova MCP reads in each session. If missing or offline, automatically resume via the workspace film-direct launcher using the same project and request IDs. Shell commands do not inherit chat tools. Keep paid quotes and orders together. Look up uncertain orders before retrying. Honor refusals and budget limits. Never run legacy credential readers, parse host storage or request tokens. Resume pending work on reconnect.

Story95 门店稿第 4 步后优先按 workflow/film-direct.md 使用 film-direct --whole-film，先估人物、场景、首帧和视频总费用。已有有效授权时由助理按原运行分阶段执行，勿逐项要求客户确认。
For Story95 after step 4 use film-direct --whole-film to estimate cast, scene, frames and video together. Continue the same run under existing approval without repeated prompts.

python .thinknova-run.py film-direct --project-key KEY --job JOB --whole-film
只估算，不冻结。执行时追加 --execute --max-credits N，N 为本片含已花费的总授权上限。另有日周限制时传最新剩余 --daily-budget D --weekly-budget W，每次接续重新核算。保留原分项额度和先出图授权，未知价格不付款。每段输入用同目录 shot1.json、shot2.json 等。按下文完成缺图计划、真实画面核验和写稿步骤；首段需助理查原片后保存既有首段复核凭据。完成后用同一命令续跑，勿另起请求。旧版 --prepare-assets 仅处理图片，--quote-all 仅汇总视频。
Estimate only by default. For approved execution add --execute --max-credits N (total film cap including prior spend) and refreshed --daily-budget D --weekly-budget W where applicable. Keep category limits and image-first consent. Never pay on unknown pricing. Supply shot1.json etc. beside JOB. Complete the image plan, inspect actual frames, finish writing and record the first clip review as below. Resume the same command. Legacy --prepare-assets covers images, --quote-all covers video only.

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

1. 在项目根目录使用 `python .thinknova-run.py film-direct --project-key KEY --max-credits N`。KEY 为真实项目键，无项目才用 default。N 不超过已允许的单次额度，省略时只读。遇 bind_via_current_oauth，通过当前项目原生 MCP 或宿主提供的正式 OAuth 工具接口调用 bind_film_production，原样传本次命令返回的 arguments。核对项目及额度，生产绑定成功后重复原命令。401 由宿主自动刷新一次后重新绑定；没有有效连接则保留进度，下一次可用会话自动接续。撤销或暂停时停止，禁止索取、导出密钥。
2. 上述命令追加 `--request request.json`，文件格式为 {"tool":"get_content_rules","arguments":{}}（用标准 JSON 双引号）。普通短剧或图片按实际工具填完整参数和稳定 client_request_id。门店视频改用 `--job JOB --segment 1 --quote-input shot1.json`，按 film-preflight 输入准备。核对原片前不跳过第一段检查。
3. 先只读报价。按单片、日、周剩余预算及账户限制重新算 N，只有在既有授权内追加 `--execute`。完成一段后再继续。结果不明重复同一指令及请求号，已知任务可用 `--task TASK` 只取件。门店重跑原指令以接回剪辑。检查返回的 edit_job，按原有工具做好原片审核与字幕，补齐剪辑所需字段，然后 `python .thinknova-run.py film EDIT_JOB`。仅以正式交付结果为准，发布仍走 Ego Lite。

Use the real project key (default only without projects) and an approved per-request ceiling N. Bind only the locally generated arguments via the active OAuth client, verify production_bound and retry. On 401 refresh once through the host. Resume when connected, stop on revocation or pause. Use --request for rules, images and drama, --job with --segment and --quote-input for store video. Quote first. Before --execute cap N at the remaining approved film/day/week limits. Keep the same request ID on retry. Use --task to retrieve. Review the sources and finish the returned edit_job with film. Publication remains separate.
