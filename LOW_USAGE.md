# 低消耗制作 / Low-usage workflow · 3.1.88

**3.1.88 普通剧情新稿先读 workflow/writing93.md 和 workflow/source-review93.md。** 写稿、生成、交付三阶段各用 film-handoff 留任务号、已用积分与下一步（writing/generation/assembly），可在同一会话继续；新会话只读交接、必要资料和 film-resume 回执。先 film-worklist，优先回查在制单，只接匹配的定稿，不续 stopped。第 1 段先看片再报后续段；缺证只能预览，不能代签。发布另行确认，仅用客户机 Ego Lite。

New ordinary drama: read workflow/writing93.md and workflow/source-review93.md first. Save three stage handoffs; switching chats is optional. Resume the correct active run, never a stopped draft. Review clip one before requesting more. No delivery on missing evidence or automatic posting.

先执行 `python .thinknova-run.py film-worklist . --project-key tea --intent continue`（替换项目键）。另写一条用 `--intent new`，另建目录，不复用旧 JOB。只在已保存交接时运行 film-resume。缺目录先创建，首次申请运行号时 JOB 可以尚未写入，旧稿缺文件则先查原路径。

普通新稿使用同一个 film_run_id 读取项目规则并留存快照；素材只复核新增及变更文件。见 workflow/writing.md、workflow/materials.md。Reuse one run ID and review only new or changed local materials.

只建议分阶段使用推理强度；不修改全局设置、不自动开新会话。启动器完整校验与更新不跳过。下列命令从客户工作区执行，文件名和项目值替换为实际值。首次安装见 workflow/setup.md，计量与日常分开。
Reasoning levels are suggestions, not configuration. Keep the verified workspace launcher. Use actual local paths and project values. Track installation separately from daily films.

## 客户 AI 启动词 / Paste one stage at a time

1. 安装（低）：“只检查现有连接、工具包和本地环境，缺什么补什么。报告实际版本，禁止建单或修改排期。”
   Setup (low): “Verify the existing connection, toolkit and local runtime. Only repair missing prerequisites. Report the version. No orders or schedule changes.”
2. 资料（首次中，日常低）：“固定项目、JOB 和运行号，读当前规则和全部禁令、授权；增量索引指定资料目录，只取本片有关的事实及素材。标出缺项，不推断许可。”
   Research (medium first, low thereafter): “Bind the project, job and run. Check current rules, restrictions and permissions. Index only the selected library and retrieve relevant evidence. Flag gaps.”
3. 编剧（中，复杂剧情高）：“按 workflow/writing.md 完成逐镜稿、展示动作、台词与结尾。核验原文依据，输出确认稿路径；不得下单。”
   Writing (medium, high for complex scenes): “Use workflow/writing.md. Write shots, visible actions, dialogue and ending. Check evidence. Return the draft path only; do not order.”
4. 独立审稿（中）：“在干净上下文仅看稿、必要事实、限制和检查表；支持的稿件用 film-review-context。给逐句依据，不能冒充成片验收。确认未变的同版证据可复用。”
   Review (medium): “Use a clean context with just the draft, facts, restrictions and checklist. Use film-review-context where supported. Cite lines. Reuse unchanged evidence only. This is not footage approval.”
5. 执行与交付（低）：“先续接、查原任务。核实预算、授权、预检及报价后才按已确认参数执行。等待只批查状态。复用本地原片做剪辑字幕、静音处理、隐私及动作检查；失败先免费复检，需要人看就留预览。输出交接与实测记录，不自动发布。”
   Delivery (low): “Resume and look up existing tasks first. Require authorization, budget, preflight and matching quotes. Poll in batches. Reuse original media for local editing, captions, silence processing, privacy and action checks. Recheck for free before any replacement. Hold previews for required human review. Record results; no automatic posting.”

## 本地操作 / Local operations

~~~text
python .thinknova-run.py film-events job.json --compact
python .thinknova-run.py film-index library --query 红茶 --limit 4 --metrics-file daily.jsonl
python .thinknova-run.py film-writing job.json --metrics-file daily.jsonl
python .thinknova-run.py film-preflight job.json --script-only --compact --metrics-file daily.jsonl
python .thinknova-run.py film-handoff job.json --stage writing --script approved.txt --spent-credits 0
python .thinknova-run.py film-resume job.json --project-key tea --rules-version 7
python .thinknova-run.py film-handoff job.json --stage generation --script approved.txt --task-no task_123456789abc --spent-credits 60
python .thinknova-run.py film-handoff job.json --stage assembly --script approved.txt --asset shot1.mp4 --spent-credits 60
~~~

- 资料目录仅放该客户授权检索的资料，不放凭据、会话或其他客户内容。隐藏索引 .film-index.sqlite3 含本地正文，禁止上传。文本按 UTF-8 解析，按相对路径、大小及修改时间增量刷新；同大小且保留原修改时间的替换需更新文件时间。分类是辅助，缺失、不可读、未标记禁令或授权需人工对照。
- Index only a single approved library, never secrets/sessions. Keep the hidden SQLite text cache private. Refresh file timestamps after same-size replacements. Classification is advisory: verify permissions, restrictions and unreadable files manually.
- 按 workflow/writing.md 更新规则快照后，从工具包根目录执行 python film_rule_check.py status JOB DRAFT.txt，使用实际绝对路径。reusable 仅代表已有同版逐条记录，仍检查未满足、无法核实、本地资料变化及独立审稿证据。
- After snapshot refresh, use the status check above with absolute paths. Reuse is script-only. Review open items and invalidate stale local evidence.
- JOB 要有 project_key，先运行 film-events 取得 run_id，规则版本取本项目快照。稿与素材相对 JOB 所在目录，可重复 --task-no 和 --asset。每次进度变化更新交接；积分只填已核实累计实扣，不填报价或冻结额。未知先查账。摘要不符停止核实，不创建新单。
- Bind the current project and run, use job-relative paths and repeat task/asset flags as needed. Refresh the checkpoint after progress. Use only verified cumulative spend. A mismatch or uncertain submission requires reconciliation, not a new order.
- 原 OAuth 使用 get_tasks_status({"task_nos":["task_123456789abc"]})，每次 1–10 个本人任务。按 poll_after_seconds 等待，0 停止；排队通常 45 秒，生成 60 秒，恢复按服务端时间。成功才按需 get_result；失败或单项疑问用 get_task，旧服务回退单查。连接异常退避，连续三次暂停核查。不得复制授权到客户机脚本。
- Use existing OAuth, 1–10 own IDs per query. Honor server delays, stop at zero. Fetch results only when needed. Back off and pause after three unresolved errors. Only already-authorized controlled devices wait locally. No token export.
- --compact 仅用于状态浏览；详细 JSON 见返回的本地 details，按私有资料保管。缺少详情时保留原输出。审稿、禁令核验、报价、上报及回执读取完整数据。复检使用 film JOB --recheck，已通过的旧成片用 film JOB --existing。授权发布由客户 AI 通过 Ego Lite 完成。
- Use summaries for status only. Treat local details as private. Read full evidence, quotes, event batches and receipts. Recheck originals or package existing checked footage. Publishing remains with the customer's assistant via Ego Lite.

## 计量 / Measurement

~~~text
python .thinknova-run.py film-cost-report --log daily.jsonl --quota-5h-before 88 --quota-week-before 60
python .thinknova-run.py film-cost-report --log daily.jsonl --stage 等待 --polls 3 --calls 3 --retries 0
python .thinknova-run.py film-cost-report --log daily.jsonl --stage 生成 --actual-credits 60
python .thinknova-run.py film-cost-report --log daily.jsonl --quota-5h-after 79 --quota-week-after 58
~~~

示例数字不是实测。每片独立日志；--metrics-file 记录本地命令调用、耗时与 UTF-8 标准输出，不含启动器更新及外部程序。人工补录是追加，勿重复；仅有真实读数时填 --codex-requests、--codex-tokens。安装/资料/编剧/审稿/生成/等待/拼片/质检对应 setup/research/writing/review/generation/wait/edit/QC。受控设备另查运行目录 film-wait.jsonl，勿重复计数。
Examples only. Use separate logs per film and setup. Local invocation counts are not AI requests. Manual entries append; never duplicate automated records. Enter verified readings only. Report remaining percentages; invalidate runs spanning resets or other account activity. Never infer tokens or Plus use from bytes or ThinkNova credits.
