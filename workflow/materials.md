# 本地素材核验 / Local evidence

**项目素材自动登记 / Automatic project registration**
客户放入当前项目库、允许云端制作的素材即有本项目制作许可。核对项目来源、隐私与用途后，直接填素材卡 authorized=true、authorization_source=项目库编号或文件摘要，不向客户再要许可。仅选本次用图。撤销、禁用、仅本地、来源不明、跨项目或肖像限制未满足时跳过并换图，不自动恢复许可。制作许可不包含公开原图或发布。
For eligible customer-provided library images, record the project library ID or digest as production permission without asking again. Skip restricted, revoked, local-only, ambiguous or unrelated assets. Check privacy separately. No publication rights are implied.

1. 先读 get_content_rules。上传时在 upload_reference 或 complete_reference_upload 传 workspace_project_key=当前服务端项目键。仅无项目账户用 default。核对 registration.status=ready 及项目键，沿用返回的 reference_asset_id。Upload with the verified project key; use default only for accounts with no projects.
2. 旧连接或已有图片先查有效清单。缺登记时自动调用 save_content_rules(operation=register_assets, project_key=同一键, expected_version=当前版本, authorization_reference=workspace_library:<素材编号或摘要>, rules={authorized_asset_ids:[原资产号]})，回读核对。仅追加，不整份回写。不重复上传、询问或创建项目。已可直接引用的无清单旧账户不新建白名单。Legacy clients automatically append missing IDs only, verify membership and preserve other preferences.
3. 版本冲突或结果未知先回读，撤销或项目不符不重试。登记成功后沿用人物板、脚本和原请求号重新只读报价。Re-read uncertain results before retrying. Never switch projects or reinstate a revoked grant.

每个项目单独一个资料目录。Use one library per project. Run from the installed toolkit:

```text
python toolkit.py film-index LIBRARY --preview --project-key KEY
python toolkit.py film-index LIBRARY --preview --project-key KEY --source demo.mp4 --at 3.5
python toolkit.py film-index LIBRARY --save-card CARD.json --project-key KEY
```

查看 frames 中的本地预览，逐张核对画面与授权，抽帧不等于自动识别或取得许可。仅将选中的 card 对象放入 CARD.json，保留来源、时间和摘要。依据实情填写 authorized、authorization_source、privacy_checked、in_use；不得凭文件名或默认值判断。商品 kind=product 的 facts 为 user、scene、steps、working_state、visible_change；服务 kind=service 为 venue、method、steps、visible_result。缺证据留空。仅有已授权的受管图才绑定 asset_id。

JOB.material_root 相对 JOB 所在目录；material_refs 每项复制底卡的 source、sha256、at_ms 及已绑定的 asset_id。不要上传私有目录、原文或未授权人脸。

Inspect frames locally. Save a single reviewed card, preserving source and hashes. Fill only verified facts, rights, privacy and actual usage. Reference its source, sha256, at_ms and bound asset_id in JOB.material_refs. Resolve permissions or remove the reference before quoting. Never share private paths, source text or unauthorized faces.

## 新门店剧情稿 / New store stories (92 + 93)

仅普通 genre 新稿（writing_policy_revision="92" 且 writing_checks_revision="93"）。先检索本项目原文和画面，由客户 AI 逐项核实。JOB.material_analysis 独立于图片，含 kind、facts 和同键 fact_sources。产品、服务栏目见上；缺项退回分析，不用占位词过关。

- 自有资料优先，每项出处如 `{"type":"own","source":"说明.md#section=2"}`，可复制索引 locator 或注明真实文件、页码、时间码。目录内的同行资料不是自有证据。
- 仅 steps 缺通用用法时可填 `{"type":"public_peer","source":"https://example.org/manual#usage","own_gap":"说明书未列握持顺序"}`，须实际核读公开页面。不得据此或据生成图推断本店功能、效果、疗效、授权；变化只写可核事实，不确定就退回。
- 缺图可继续写脚本，不强求店主提供。先找自有使用图，或在已有授权及预算内生成使用中首帧。无授权、超预算或任务未成，停止生成，不补写成功。下载实际受管图片到项目库并预览；视频抽帧须另存为实际上传的图片再核验。
- 客户 AI 亲看图片，核对对象、动作和工作状态后填 visual_observation、in_use、授权与隐私字段、asset_id、image_origin（own 或 ai_generated）；生成图另填 generation_task_no 和 budget_source。视觉卡 facts 可为 {}，不是事实来源。保存后将同一 asset_id 明写入 material_refs。整片报价不限使用图所在段。第一笔视频付费前至少一张已核实的使用图，自有图须实际被引用，生成图须为对应段首帧。其他段可如实填 in_use=false。仅连续性 ID 无效。工具只核本地记录及摘要，不替代视觉判断、服务端归属或预算核验。

For new ordinary genre drafts only (string revisions 92 and 93), fill JOB.material_analysis with kind, facts and matching fact_sources. Product: user, scene, steps, working_state, visible_change. Service: venue, method, steps, visible_result. Return incomplete entries for analysis. Prefer verified own sources with a locator per field. Only generic steps may cite a checked public_peer URL plus own_gap. Never infer functions, outcomes or rights from peers or AI images.

Missing images do not stop scripting. No owner photo is mandatory. Use an authorized own image or a generated first frame within existing permission and budget. The customer's AI must inspect the actual managed image and record visual_observation, in_use, rights, privacy, asset_id and image_origin (own or ai_generated; generated also requires generation_task_no and budget_source). Do not assume success. Repeat the ID in material_refs and the segment's effective references (generated: first only). Continuity alone is insufficient. Local checks do not verify remote ownership, budget or visual truth.
