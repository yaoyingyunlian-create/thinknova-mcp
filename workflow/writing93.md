# 普通门店剧情片：写稿 93

## 新稿 96：先读 [详细规则](story96.md) 和 [片型与风格库](styles96.md)，再使用下列命令

普通新稿先按 [写稿入口](writing.md) 由客户 AI 调用 MCP `claim_film_idea(project_key, film_run_id)`，将 idea 对象或 null 存入 JOB.film_idea。同一轮不重领。
For new ordinary work, the client AI claims once per project/run and saves the returned idea or null. Never treat a failed request as empty inventory.

1. 先确认谁、在哪里、怎么用、使用前后变化。填服务、特色、痛点、期望行动；缺事实就问。新店 get_content_rules 返回 MCP_PROJECT_NOT_FOUND 时用返回的 rules_version 作 expected_version，merge 只传要改的规则，replace 仅用于确认整份替换。两者都不带 authorization_reference；素材授权单独 register_assets。冲突重读，不盲目覆盖。保存失败只留本地草稿并报告字段；没取得有效规则快照不报价。
2. 新稿按详细规则执行。选片型、风格、荒诞档；动笔前算预算，超 300 或店主上限需另行确认。把 `film-audience-context job.json` 的输出交给独立 AI 盲读；不把质量审稿清单或结论传给它。
3. 用真实授权素材，六层首帧写法见详细规则第 9 步。接镜用上一段品牌前末帧。
4. 先看第一段。新版普通稿请求后续段报价前，在 JOB 根级 first_segment_review 填 film_run_id、draft_sha256、segment（数字 1）、task_no、file、sha256、status（通过才写 pass）和 observation（实看片段中的人物、商品和对白）。摘要取实际文件与本次定稿，不修改定稿分镜。已有报价先回查，勿重复建单。店主催查用 get_task 或 get_tasks_status 查一次，真实限流照等。
5. 先用 get_film_history(project_key, film_run_id)，再按 source-review93.md 查重、逐段对照联系表与声音。排查多出人物、穿帮、动物消失、假字、使用画面及音画不同步。缺证只预览。仅明显变形、换脸或音画错位才建议授权重出问题段，同镜连错两次改写，不直接第三次。白字黑描边按真实开口对齐；尾卡用真实店名、服务、片区。让独立 AI 只看成片抽帧和转写复述、指出异常，再交店主。

New ordinary scripts: use real facts, causal escalation, a visible service reveal and an independent retelling. Bind the first clip review to this draft, run, task, file hash and observations before quoting further clips. Check project history and every source through the last frame before assembly. Unknown evidence is preview only. Keep the original receipt; never restart paid work to fix missing evidence.

仅对新建普通剧情稿生效：本机 JOB 同时有字符串 `writing_policy_revision="92"`、`writing_checks_revision="93"`，且为 genre。93 是本地检查版本，不替换服务端 92 或报价契约。已有稿、报价和任务按原快照续做；写实、活动、音乐、编号剧情和实验路线不用本流程。不得手改版本、步骤摘要、运行号或定稿凭据。

新普通剧情稿自动带 `writing_review_revision="96"`，保留 94 四项并填写 standards。旧稿按原版本续做。`film-review-audit job.json` 只在副本上产生新版检查及空白模板；需独立填写后用 `--review 文件` 复查。不能用复查替代定稿、确认或报价。

## 1. 固定工作区、项目和规则

新稿 standards 增补 creative_choice、reaction、ending_visual、two_twists、sharing、budget，按生成的模板填实证，不复制旧审稿结论。

不能听原声时运行 `film-source-review job.json --transcribe`，只用本机模型。生成的词级时间、置信度及候选画面是草稿，不是通过凭证。对原片逐句核实说话人、时间、嘴形和实际内容，补 speaker 和 mouth_checks，按最终文件计算摘要，再按 local_transcript 提交。不得用计划台词替换识别结果；证据不足仅预览，必要时人工核实。

保存店规只传已核实的字段。shop_profile 允许 name、industry、city、products、featured_service、name_pronunciation、voice_identity、location_assets、editorial、confirmed_facts、reference_boards、staff_casting、category、viewer_action、viewer_action_spec、customer_quotes、missing_information、background_sources、current_activity、marketing_message、sales_channel。

常规价示意：`{"shop_profile":{"products":["<商品名> <币种及核实单价>"]}}`。仅示意结构，不能提交占位符。限期价格用 shop_profile.current_activity.price 或 shop_profile.editorial.activity.price，活动对象含 name、items、start、end 及可选 price。不要编造 pricing 字段或上传聊天原文。

editorial 可整体省略；如提供，仅允许 business_type（retail/service/both）、audiences、scenes、pain_points、features（这四项各 3–50 个不同的真实字符串）、questions（3–50 个 id、text、count 对象，id 唯一，count 为非负整数）以及可选 activity。不足先补资料。按错误字段修正，不要为绕过校验清空已有资料。

在已安装工具包的客户工作区操作。下文以 `job.json` 和项目 `shoe_shop` 为例，文件均为 UTF-8。一个作品固定一个 JOB 路径，保留同目录隐藏状态文件；不要把别人的 JOB 或隐藏文件复制成新作品。各作品放在同一带 `.thinknova-toolkit.json` 的工作区下，否则只能共享同目录历史。

1. 新 JOB 填实际 project_key、film_form=genre、speech_language、shop_profile 和 writing_sources。不填假素材、旧分镜或旧报告。先运行 `python .thinknova-run.py film-events job.json` 取得 run_id。
2. 用本项目和 film_run_id 读取 get_content_rules，按 [原规则快照说明](writing.md) 保存业务结果及项目快照，确认版本 92 和摘要。保留授权、预算、隐私与客户原话。无项目的单账号规则快照用 default；本地历史键为 `__workspace_default__`，不同账号不得共用工作区。
3. 有获授权的旧稿先按下一节导入。执行 `python .thinknova-run.py film-writing job.json` 查看 completed、next 和版本。每步先填写 JOB，再运行对应命令；失败修正后重跑，不手填 writing_steps。

## 2. 导入获授权的历史（可选）

只导入本人有权使用、已确认归属本项目的真实旧稿。由操作者先核对授权；命令不验证授权人身份。仅提供脱敏授权依据和来源编号，不写密钥、联系方式或私有链接。保存为 history.json：

```json
{
  "project_key": "shoe_shop",
  "authorization": "店主授权记录 A17：允许用于本项目剧本去重",
  "rows": [
    {
      "project_key": "shoe_shop",
      "work_id": "archive-001",
      "source": "旧稿档案 001",
      "cells": {
        "role": "赶车的乘客",
        "trouble": "鞋底突然开胶",
        "place": "车站",
        "resolution": "师傅清理旧胶后重新粘合",
        "ending": "鞋修好了，车票却夹在鞋垫下面"
      }
    }
  ]
}
```

```powershell
python .thinknova-run.py film-writing job.json --import-history history.json
```

rows 按旧到新排列，一次导入一批更早的档案，整批插在已有历史之前。项目键必须逐条匹配，不导入当前运行号；同 ID 同内容重复执行 added=0，冲突或缺字段先核实，不改 ID 绕过。命令不建任务、不扣费、不代替授权。已定稿的历史快照不追溯修改。未定稿若历史发生变化，重新取得比对模板。

## 3. 六步写稿

依次运行 `python .thinknova-run.py film-writing job.json --complete N`，N 换为下列数字。每次查看 next 的实际字段要求。

1. **取料**：填店名 name、featured_service、confirmed_facts、已确认观众行动、来源 writing_sources 和 material_analysis。按 [素材指引](materials.md) 选择 product 或 service，逐项填 facts 与 fact_sources。无依据不编效果；改素材会使第 1 步和审稿摘要失效。
2. **提卡**：knowledge_cards 每张卡填 id、fact、fact_reference（group 和从 0 起的 index）、source、audience、situation、pain、visible_action、visible_result 和 limitations。fact 与确认事实一致。读取自动选择的 selected_card_id。
3. **选题**：有点子按 cast、trouble、scene 定角色、麻烦、场所，按 escalation、resolution、twist 写一稿，不抽题、不填候选。仅 null 写三个 writing_candidates（grid、audience、scene、pain、opening_image、reason），topic_hook_check 填 source、used；不用时填 reason，使用时填 card_id、valid_until。
4. **定故事**：writing_story 填 synopsis、mode、至少三项不同 escalations、product_resolution、final_twist。absurd 填 absurd_element；misunderstanding 填 misunderstanding 和 alternative_reason。仅用事实卡核实的实际业务破局，不把点子当授权。
   Write one story using the claimed cast, trouble, scene, escalation, resolution and twist. Only null requires three candidates and a topical check. Verify the service against the selected fact card.
5. **逐镜写稿**：96 新稿 3–12 段，旧稿按快照，按真实模型能力选 6/7/8/9/10/15 秒。每段 location、duration_seconds、dialogue、storyboard；一句一镜，dialogue_indexes 从 1 起。镜头写时间、景别、动作、声音，reversals 按全片镜号列四处变化。至少两人，顾客开口，清晰标注角色；真实使用镜头写入卖点卡 visible_action 原文。按每秒 4.5 个字母或数字（含汉字）、换句另留 0.25 秒预算，不按固定句数或 16 字截断，短于 8 个汉字逐句说明理由。末段说真实店名和具体行动。保留第 5 步输出的 story_history。
6. **独立核对后定稿**：完成下节两份不同用途的审查，写回 JOB，再运行 `python .thinknova-run.py film-writing job.json --complete 6`。定稿即入历史，不等交付。最后运行 `python .thinknova-run.py film-preflight job.json --script-only`；只有 ready 才沿原授权、报价、预算和幂等流程继续。不能用本地通过替代平台报价或成片审核。

## 4. 两份报告分开做

**质量审稿**：先填 review_context_sources，再运行以下命令。只向独立审稿上下文提供第一条输出，不附历史、创作对话、先前判断或完整 JOB。第二条输出是模板，不是通过证明。

```powershell
python .thinknova-run.py film-review-context job.json
python .thinknova-run.py film-review-template job.json
```

按模板填 quality91_review 的 reviewer、independent_context 隔离证据、fact_evidence、action_evidence、checks 和 attempt。逐项给真实证据，无法核实不标 pass。closing_lines 是末段连续收尾原文。新增 writing_checks 示例仅示意一行，实际 lines 必须覆盖每段每句：

```json
{
  "draft_sha256": "保留94模板中的实际草稿摘要",
  "customer_speaker": "顾客",
  "customer_segment": 1,
  "customer_line": 1,
  "customer_is_buyer": true,
  "customer_location": "店内柜台",
  "customer_request": "师傅，能帮我修鞋吗？",
  "customer_interaction": "顾客将旧鞋递给柜台后的师傅",
  "customer_reason": "鞋主在柜台递鞋给师傅并请求修鞋，是来消费而不是在家自用。",
  "usage_segment": 1,
  "usage_shot": 2,
  "usage_action": "师傅按住鞋边，开胶处对齐",
  "usage_object": "鞋边",
  "usage_result": "开胶处对齐",
  "usage_reason": "按压鞋边使开胶的两侧重新合拢。",
  "closing_destination": "榆木修鞋店",
  "closing_action": "带旧鞋来",
  "closing_reason": "观众知道要带旧鞋到榆木修鞋店。",
  "lines": [[{"text":"师傅，能帮我修鞋吗？", "complete":true, "reason":"鞋主向师傅提出具体修鞋请求，问句完整。", "short_reason":"当面递鞋时直接发问"}]]
}
```

usage_segment、usage_shot 从 1 起，usage_action 与镜头动作完全相同；closing_action 引用店名以外的真实行动原文。检查 customer_speaks、actual_usage_on_screen、complete_sentences、closing_destination_action。报错中的 segments[0].dialogue[1] 表示第 1 段第 2 句。修稿后重新生成模板；质量失败按原规则最多改一次，再失败停稿。

94 审稿人按原语言一次审完全稿，逐项写出全部问题、段句或镜号和理由，不在首错停下：

- 核对独立上下文、报告和 writing_checks 的 draft_sha256。改稿后重新审，不复制旧结论。每句保留 text 原文，reason 解释人物意图、指代或承接关系，不能只填“完整”。“它一进门，地上又全是。”没说全是什么，complete 应为 false。中文短句另填 short_reason。
- customer_segment、customer_line 从 1 起。引用该段地点、本人整句和对应镜头动作；店内柜台即可，不必把店名写进地点。按消费请求和店方互动判断 customer_is_buyer；实名也可。仅在家给狗擦脚即使写着“顾客”也填 false，不能杜撰交易。
- 使用镜头含卖点卡 visible_action 和 visible_result，引用其中对象和结果并解释因果。收尾从 closing_lines 引用真实店名和具体行动，说明去哪里做什么。
- 明确不合格写 checks 对应项 fail 和定位证据，查看 writing_fixes 及 missing_fields。已绑定的明确拒稿返回 FILM_QUALITY_REVIEW_FAILED，计入一次改稿；仅缺证或摘要失配返回 FILM_QUALITY_REVIEW_REQUIRED，不消耗改稿次数。

**故事去重**：单独使用第 5 步 story_history.context 与 report_template，不与上面的质量审稿混用。无模板时不填 story_review；unverified 表示没有可比历史或存在缺五格的旧档，不等于确认原创。对近五个自然日（不足按模板回看最近记录）的同项目历史逐篇逐格判断语义，不按字面替换词判不同。保留 context_sha256，填写独立 reviewer 和真实 isolated 状态，每个 work_id 的五个字段均填布尔 same 及具体 reason，例如：

```json
{"same": true, "reason": "虽然从赶火车改成赶大巴，两稿角色都是赶车的乘客"}
```

将完整报告存到 JOB.story_review。同篇三格或更多同义或历史不足只提醒，不免除独立审稿和事实、授权、预算检查。不同作品不得复用报告。历史变化、摘要失配时重新运行 film-writing 读取模板；不能虚填结论。历史和报告只留本机，不放进报价、生成提示或对外消息。工具核对绑定和结构，不认证审稿人或代替语义判断。
For 3.1.96 compare the five-day project history separately from blind review. Similarity and insufficient history only warn. Preserve evidence, authorization and budget checks.

## 5. 按真实进度更新

保留原 JOB 中的 project_key、film_run_id 和 story_receipt。以下示例须替换实际任务号与项目，只记录已经发生且尚未自动记录的事件，不要为测试执行。事件仅记账，不调用生成或发布。

```powershell
python .thinknova-run.py film-events job.json --record-stage generation --outcome started --code FILM_GENERATING --task-no task_123456789abc --segment 1 --project-key shoe_shop
python .thinknova-run.py film-events job.json --record-stage publication --outcome passed --code FILM_PUBLISHED --project-key shoe_shop
```

- finalized → generating：真实任务号已取得，generation started 或 passed；只有报价不算生成。
- assembly_failed：拼片失败由本地恢复流程记录，保留定稿和失败依据。质量、字幕问题不冒充拼片失败。
- delivered：仅正式交付事件 FILM_DELIVERED 且有成片摘要；预览和机器通过不算交付。
- published：交付后，只有 Ego Lite 实际回查确认已公开发布才记录 FILM_PUBLISHED。排期、草稿、待审核和结果不明都不算；先回查，不重复上传。保留原发布回执并遵守发布授权。

历史在工作区 .thinknova/creative-review 下按项目隔离。状态只前进，晚到失败不会覆盖交付或发布；失败记录保留。遇 STORY_STATUS_SYNC_FAILED，先核实本地历史文件与原事件，不重建任务、不重新发布。
