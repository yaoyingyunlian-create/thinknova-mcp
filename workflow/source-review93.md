# 普通门店剧情片：本地原片复核

仅 quality91.writing93(job) 命中时执行。取证不等于放行，不改变报价、生成或其他路线。

## 取证

3.1.97：在客户工作目录运行 `python .thinknova-run.py film-source-review job.json --transcribe`。读取 contact_sheet_paths 的每一张图；精简输出需从 details 回读完整报告，读取受限则用普通输出。若旧目录不可读，使用原 JOB 和原片重新取证，不修改权限、不重建任务。新目录只继承工作区权限，不要把私有素材放入公共目录。

退出 0 且 review_required 表示取证成功，不表示通过。按 review_steps 核对人物、商品、嘴形及逐句转写，按下文补证，将完整 source_review93 放回原 JOB，再执行 `python .thinknova-run.py film job.json --recheck`。blocked 时根据 stage、error 和 next_action 修复；只有转写失败才用 asr_reason。权限错误先检查工作区读写及看图工具授权，不放宽整个磁盘权限。

Use the original JOB and clips. Read every contact_sheet_paths image, verify the transcript, speakers and mouth frames, complete the checks and recheck the same JOB. Exit 0 with review_required means evidence is ready, not delivery approval. If access fails, check workspace permissions and sample again in a new private working folder. Do not regenerate paid clips.

保留原片，job 填 project_key、film_run_id，每段填 task_id 或 task_no、file、实际截取 start 和 dur（秒，默认整段）。在工具包根目录运行本地入口：

`python -X utf8 -c "import toolkit; raise SystemExit(toolkit.main())" film-source-review job.json`

成功只表示取证完成：preview_only=true，allow_delivery=false，allow_publish=false，next_action=review_contact_sheets。历史不明也可取证。samples 目录内 contact-*.jpg 联系表按段顺序从左到右、从上到下排列，每页 5×4，对照 source_review93.clips[].frames 的文件名和原片秒数。每 0.5 秒取时间点起第一张有效帧，另保留截取范围内最后有效帧，不重复同一帧。联系表用于跨段对照人物，不替代看原片。

## 上条对照

### 跨会话续做 / Resume across sessions

在客户工作目录运行 `python .thinknova-run.py film-resume job.json`。同一份 JOB 仅更新顶层 film_history 或 source_review93 后，不要重存交接。恢复只核对原单；仍须按下文验证历史归属、原片、对白和嘴形。恢复成功不代表通过审查，不授权下单。

已交接写稿、尚无视频报价或任务时，如果出现 no_in_use_image，保留原 JOB。在独立 reviewed.json 中只放 material_root（相对 JOB 目录或绝对路径）和 material_refs（数组，每项从同项目已核验使用图卡复制 source、sha256、at_ms、asset_id）。执行 `python .thinknova-run.py film-resume job.json --run-id RUN_ID --bind-materials reviewed.json`。命令备份交接记录并只补绑一次。确认 bound_material_count，按原流程用实际首帧逐段预检。禁止改写原 JOB 或重建已付费图片。

For no_in_use_image on a writing handoff before video quotes/orders, use the command above. Keep the JOB intact. Supply only material_root (relative to the JOB directory or absolute) and material_refs (copy source, sha256, at_ms and asset_id from each verified project usage card). Check bound_material_count and repeat segment preflight with the actual first frame. Binding backs up the handoff and never replaces existing bindings or orders media.

旧交接首次核验通过后会保存 .bak 并升级。若 LEGACY_JOB_UNVERIFIED，使用 `python .thinknova-run.py film-resume job.json --original-job "原始备份路径"`，必须提供交接时逐字节一致的 JOB 备份，不是当前文件。无备份且不能验证时，保留原单请支持核实。JOB_CHANGED 时检查 changed_fields，找回原数据。不要删除凭据、换阶段重存、重新报价或生成。

After updating only top-level film_history or source_review93, resume the same JOB without re-saving the handoff. A verified legacy checkpoint is backed up and upgraded once. If verification fails, use --original-job with the exact original JOB backup; otherwise stop and preserve all evidence. Never overwrite a mismatch. Resume does not approve review, authorize spending or trigger a new submission.

job.film_history 原样使用服务端结果，project_key 和 film_run_id 必须匹配当前项目与本轮。不得拿 first_film93 自报。

- has_history：previous.run_id 必须是另一轮，previous.film_sha256 必须匹配本地 previous_video93 指向的上一条成片。实际对照两片开场、镜头、动作。
- first_film：不得同时提供上条。服务端返回 current_video_only 且绑定本轮时，工具包自动填写 previous_similarity，保留其证据，不等店主确认；其他检查仍须实看。Only the previous-film check is prefilled for a matching server-confirmed first film. Conflicting records still block delivery.
- 先查 get_film_history。查询成功且 decision=unavailable 时保留工具生成的 previous_similarity 提醒，不得改成首条或通过；无需补历史。unknown、conflict、查询失败和绑定异常必须核实后重新取证。
- history.decision 为 unknown 或 conflict 时不得放行。补齐或纠正历史后重新取证，不能手改 decision。

## 逐段复核

只填写 source_review93.clips[].checks。每项写 status 和 evidence（原片时点与观察依据）。通过填 pass，仅确认首条时 previous_similarity 填 first_film。失败填 fail，证据不足填 unknown 并转人工。禁止批量默认通过。

- product_use：核对产品使用动作、结果；非展示段注明用途，全片须有真实使用或有依据的替代。
- face_continuity：比对参考图与各段联系表，回看原片确认人物一致。
- previous_similarity：记录上条对照结论或首条依据。
- audio_video_sync：实际听音并对照说话人、对白、嘴形和时间，method 填 listened；转人工实际复核后填 human_review。音轨存在不算听过。

无听音能力时在上述命令末尾加 `--transcribe`，仅用本机 faster-whisper 和已有 small 模型缓存，不调用远程转写。transcript_drafts 是草稿；补核实际说话人、词级时间、置信度和每句话至少两张嘴形画面后再计算文件摘要。组件或缓存缺失先看 health.py，证据不足仅预览。method 填 local_transcript，附 transcript_file（相对 job 的本地 JSON 路径）、transcript_sha256（文件 SHA-256）和逐句 mouth_checks。转写文件字段：

```json
{"engine":"本机实际引擎名","source_sha256":"原片摘要","segment":1,"lines":[{"speaker":"A","text":"实际转写内容","start":0.1,"end":1.4}]}
```

按原片秒数记录非重叠说话区间，逐句 speaker/text 须与所选段 dialogue 一致。mouth_checks 与 lines 一一对应，每项填 status: pass、evidence（谁在说、嘴形变化与声音时段的对应依据）、frames（该时段内至少两个不同抽帧文件名）。禁止照抄脚本充当转写。短句缺帧、遮挡、疑似错人或无法判断时转人工。校验只检查证据绑定，不鉴定观察真实性。

## 放行边界

把完整 source_review93 放回原 job，保留原片、上条、本地证据和回执。verify 重算任务、段序、时段、原片、抽帧、联系表与历史绑定；换片须重审。缺证按 segment 和 check 定位。旧版回执仅对原成片、匹配摘要和原审查记录走 verify_delivery，不得用于新拼片。未通过不交付、不发布、不自动补拍。所有画面、声音、转写和核实依据仅留本机，记录脱敏摘要，不上传、不写入公开文案。通过仍须另做隐私核验、平台标记和发布授权。

Preview only: review contact sheets across clips and check the original audio and video. A verified unavailable history is advisory; keep the original warning. An unresolved or conflicting query permits sampling only. Use a verified previous film or explicit owner confirmation with evidence when history is unknown. Local transcription alone is insufficient: compare dialogue, speaking intervals and mouth frames, or request human review. Keep evidence private. Existing receipts apply only to their original deliveries.
