# 新店动笔前核对 / New-store intake

仅新店新稿：确定项目、读取本项目 get_content_rules 和已确认本地资料、按 [素材指引](materials.md) 核对选材后，在 film-writing 第 1 步前调用 `film_intake97.intake(job, rules)`。不要挂到旧稿恢复、已有报价、自动建单或取件路径。函数不读写文件，不请求网络，不保存回答。

- rules 传同项目原响应（含 project_key、effective_rules）或调用方已核对归属的有效规则对象。多项目先选定项目。JOB.shop_profile 同名字段优先，明确留空不回填。核对 name、featured_service、confirmed_facts（三组中至少一条不同于店名和主推的事实）、viewer_action 或有效 viewer_action_spec。事实来源、可公开性仍由写稿流程核验。
- 在内存副本中按本项目 source、sha256、at_ms 和已有 asset_id 核对素材卡，为每条 material_refs 带入原卡 authorized、authorization_source、privacy_checked。不用素材明确传空数组。只有索引不算授权，缺证先回查，不让店主重复确认已有许可。不要把这些临时字段写回索引。隐私用 privacy_requirements；核实无额外限制才传本地 privacy_checked=true。不能覆盖项目禁令。
- 复用 writing_checks.standards.budget（也读 quality91_review.writing_checks）。video 为正整数，reference_images、first_frames、retries 为非负整数，零费用明确填 0。核对 reason、authorization_source 及 authorized_credits，四项合计不超过本人上限和 300 积分。按本次明确答复在内存传 image_first_authorized 布尔值；否且有出图费用时调整方案，不能默认同意。
- 只看稿传 script_only=true，无收费预览传 preview_only=true（都只是本次检查参数）。不索要预算或出图授权，不用素材可省略 material_refs；已选素材和隐私仍需核对。不要将日常 film-preflight --script-only 自动当作客户选择。
- status=needs_input 时先从本地补证，再把剩余 prompt 一次发给店主，不逐项追问，不编造默认值。missing_fields 是字段路径；分项不齐时 estimated_credits 为 null。ready 只表示前置清单齐备，charge_authorized 恒为 false。正式审稿、报价、预算和授权仍按原流程执行。

For new stores only, check local evidence before drafting. Ask once for the remaining items. Script-only and free previews skip payment questions, not privacy or rights checks. A ready checklist never authorizes generation, billing or publication.
