# Quality 90 candidate contract / 90 候选契约

Scope: new drafts explicitly declaring the string `quality_policy_revision: "90"` only. Any other value, including null or numeric 90, is an error; absence alone preserves legacy behavior. Do not retrofit old jobs. This is a local candidate, not a deployment or paid sample acceptance.

范围：仅显式声明字符串 90 的新稿；null、数值90或其他值报错，只有字段不存在才旧兼容。不追溯旧单。本候选不代表已部署或收费样片通过。

## Availability / 能力

Before new paid work, check `get_content_rules.quality_policy.revision` is 90 and the generation tool schema exposes `quality_policy_revision`. Read the service's declared revision type; send the generation parameter as a string. Ordinary production uses supported/quoted 81. Numbered v2 also requires the advertised story_narrative capability and `supported_story_plan_versions` containing 2. Default story_plan_version remains 1. Send storyboard with v2+90, not script_rules_revision=81. Unavailable means upgrade pending, not silent paid fallback or activating a 65 rollout.

新收费制作前核对 quality_policy 90 和工具参数。普通线路用实际支持的81；编号v2另核story_narrative能力和supported版本，默认仍1。v2+90带storyboard而不带81修订参数。未就绪报告升级待就绪，不降级收费，不擅开65。

## Digest / 摘要

`draft_sha256(job)` projects only **present** keys from this fixed list:

```text
quality_policy_revision, script_rules_revision, story_narrative, story_plan,
segments, clips, speech_language, shop_profile, closing_overlay, reversals,
shop_name, confirmed_closing_lines
```

Recursively sort object keys; preserve array order, values and numeric types. Encode with Python `json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)`, UTF-8, then lowercase SHA-256 hex. No whitespace, trailing newline, Unicode normalization or slash escaping. Non-ASCII uses lowercase `\u` escapes; non-BMP uses surrogate pairs. Preserve float fractions (0.0 is not integer 0), including signed zero. The report itself and runtime fields outside this projection do not enter the digest. Cross-language implementations must match this byte encoding, not hash their default JSON serialization. JSON input is UTF-8 with optional BOM, which is not hashed. Recheck after changes to any projected input.

只取存在的上述字段；递归排序对象键，数组顺序和值不变。按实际Python编码转UTF-8再SHA256，禁NaN，无空白和末尾换行、不归一Unicode、不转义斜杠。非ASCII小写u转义，非BMP代理对，保留浮点类型与负零。报告自身不入摘要。跨语言必须匹配字节，不用默认JSON序列化直接代替。

Do not calculate the digest manually:

```powershell
python .thinknova-run.py film-review-template job.json
python .thinknova-run.py film-preflight job.json --script-only
```

The first command prints an intentionally incomplete report template to stdout without writing the job, performing semantic review, or calling a provider. Complete it after real review and place it at job.quality90_review. The second command blocks incomplete, stale or failed reports. Neither command quotes or creates paid tasks.

首命令只输出待填模板，不写稿、不审语义、不调供应商；真实核对后填入quality90_review。第二命令拒绝不完整、陈旧和失败报告，两者均不报价建单。

## Report / 报告

```json
{
  "version": 1,
  "draft_sha256": "USE_CLI_OUTPUT",
  "attempt": 0,
  "reviewer": "actual reviewer declaration",
  "provenance": "self_reported",
  "fact_evidence": [
    {"group":"visible_details","index":0,"text":"exact existing fact","source":"background_sources[0]#locator","confirmed":true,"public":true}
  ],
  "action_evidence": {
    "text": "exact existing viewer_action",
    "closing_lines": ["confirmed full shop name and action sentence"],
    "source": "existing confirmation locator",
    "confirmed": true
  },
  "checks": {
    "spoken_instructions": {"status":"unknown","evidence":["segment/line and reason"]},
    "action_without_benefit": {"status":"unknown","evidence":["segment/line and reason"]},
    "character_trouble": {"status":"unknown","evidence":["segment/line and reason"]},
    "reversal": {"status":"unknown","evidence":["segment/line and reason"]},
    "featured_service_display": {"status":"unknown","evidence":["shot/line and reason"]}
  }
}
```

This illustration is incomplete, not a passing report. Require at least three distinct effective facts, exactly referenced by zero-based group/index/text from the existing grouped string arrays: methods_and_reasons, visible_details, customer_situations. Product/shop names alone are not independent facts. `source` is a nonempty locator to existing background_sources or local confirmation evidence; the program does **not** resolve it or certify the truth, permission or provenance. No server fact migration or automatic write is required. Keep the existing profile snapshot intact. Missing fields are returned, never fabricated.

此示例不满足三事实，不是通过报告。事实原结构保持三个分组string[]；用group/index/text精确引用，产品名店名不算独立事实。来源为已有记录定位，程序不自动读取或核真、不证明许可，无需迁移或写服务器。缺项返回字段，不编造。

Action evidence must reference the existing viewer_action text, or use `spec` equal to a valid existing viewer_action_spec (visit with location, or message with dm/pm/whatsapp and keyword). The complete confirmed `closing_lines` must equal closing_overlay and the actual final dialogue, and match job.confirmed_closing_lines when supplied. Include the existing shop name. The action need not be the entire closing sentence. The source confirmation asserts that this complete closing expresses the approved action; the program does not infer that meaning. In v2 the action beat must reference that final line. Template source/confirmed fields are intentionally empty/false until reviewed; add spec when using the structured action.

行动凭证引用已有文本或原样有效spec；完整尾句绑定closing_overlay、实际末句及存在时的confirmed_closing_lines，包含原店名，不要求行动简值等于整句。确认凭证声明完整尾句表达既定行动，程序不理解其语义。v2 action拍指向最终句。

Every check needs status pass/fail/unknown and a nonempty evidence string list. Pass means the review passed, not that the named defect exists. Attempt must be integer 0 or 1; fail at 0 requests one revision, fail at 1 stops that draft's quote, unknown requires review. Carry the attempt honestly across edited drafts; this is a caller declaration, not an identity-verified or tamper-proof retry ledger. Provenance accepts self_reported/independent as **unverified declarations**. The program always reports `semantic_understanding_verified: false` and validates only structure and digest binding; it does not run a semantic model or authenticate reviewers. Keywords alone never hard-reject a draft.

五项均需status和非空证据列表，pass表示审查通过。attempt为整数0或1，失败改一次再失败停该稿报价；unknown待核。尝试次数由调用者诚实声明，不是防篡改账本。provenance两值都未验证身份，始终semantic_understanding_verified=false，仅验结构和摘要，不调用语义模型，不因关键词硬拒。

## Story And Shots / 故事与镜头

V1 remains unchanged. V2 retains exactly version/concern/segments/beats: 3 or 4 segments, integer duration 10–15 seconds, speaker length 1–50 without ASCII/full-width colons or control characters, at least two speakers, no required Q&A or staff last line. The nonrepeating beats are an ordered subsequence of concern/explanation/process/result/action; concern/result/action are required. Action references the final dialogue and matches the closing. See the fictional three-role store-film-v90.story-plan.json, which is not evidence of real service efficacy or client approval.

V1完全兼容。V2同根四字段，三或四段10–15秒，人物名1–50字符、禁冒号控制符，至少两说话人，无强制QA或staff末句。五拍为有序不重复子序列，三必需拍及最终action与尾句绑定。三角色样例纯虚构，不是客户许可或服务效果凭证。

The outer quality90 gate validates storyboard with the existing revision 81 source-time/line-coverage validator, parameterized for v2 durations; 81 still requires 15 seconds. Fifteen-second segments require at least three nonempty nonduplicate effective lines and two valid distinct (framing,action) pairs. Effective identity uses NFKC+casefold with only Unicode alphanumeric characters retained. This is lexical structure checking, not proof of worthwhile dialogue or genuinely distinct images. Shots must cover the source duration contiguously and every dialogue index exactly once in order. No new keys are added to the story plan root. API structural checks and toolkit profile/report checks are distinct; neither claims server semantic understanding.

外层90复用81源时间与逐句覆盖校验，v2可变时长，81仍15秒。15秒至少三句有效不同对白、两组不同有效framing+action；有效性仅做NFKC/casefold后字母数字比较，不证明台词质量或画面实质不同。镜头连续覆盖源时间，逐句索引有序恰好覆盖。API结构门槛与工具包档案/报告门槛分开，均不声称服务器自动理解语义。

Official story requirements supersede evidenced old AI defaults, not explicit customer requirements, unknown rules, privacy or permissions. Structural-weakening hints remain unverified candidates. Record a conflict/pause_quote creative finding to pause that draft, without rewriting rules. One to two daily works with a total at most 400 credits is budget guidance, not a new program-enforced quota or pricing policy. A lower actual MCP daily_limit takes precedence. Client files, customer-device behavior and paid samples remain unverified without real evidence.

官方故事只优先于可证AI旧默认，客户明确、未知规则、隐私许可保留；弱化结构提示只是待核候选。冲突登记后暂停该稿，不改原规则。每日1–2条合计不超过400积分是预算指导，不加程序硬限；MCP实际daily_limit较低时以实际为准。无真实文件、客户机和收费样例则仍未验证。
