# 91 local example / 91 本地示例

These snippets are deliberately incomplete and fictional, not a ready/passing report.
Use the full D/C/genre/event originals in ../../rules/source91/ for creative reference, applying
the latest quality91 overrides. Never copy their facts, identities or historical prices to a customer.

示例仅说明字段，未通过审核。完整虚构稿D/C/类型/活动原文见rules/source91；以quality91最新覆盖为准，
不能把虚构店、价格、效果或原稿勾选当作客户事实/许可/91合格证明。

```json
{
  "quality_policy_revision": "91",
  "script_rules_revision": "81",
  "film_form": "genre",
  "selected_card_id": "shoe-repair-1",
  "selection_reason": "Use one sourced card with a visible repair result",
  "knowledge_cards": [{
    "id": "shoe-repair-1",
    "fact": "Exact existing confirmed fact, not invented sample copy",
    "fact_reference": {"group": "methods_and_reasons", "index": 0},
    "audience": "Owner of a worn shoe",
    "situation": "The shoe edge has opened",
    "visible_action": "The craftsperson aligns the loose edge",
    "visible_result": "The same edge is visibly aligned",
    "limitations": [],
    "source": "customer-original.txt#line"
  }],
  "review_context_sources": [{"source": "customer-original.txt", "sha256": "REPLACE_WITH_REAL_SOURCE_BYTES_SHA256"}],
  "restrictions": [],
  "closing_overlay": [],
  "privacy_requirements": {
    "version": 1,
    "rules": [{
      "role": "顾客",
      "appearance": "灰色上衣背影",
      "restriction": "no_identifiable_face",
      "original": "不拍顾客的脸",
      "source_reference": "actual-owner-confirmation#line"
    }]
  }
}
```

Requires actual existing shop_profile grouped facts, 5-10 genuine cards and three complete 15s
segments; each needs location, four/five effective dialogue lines and a continuous four/five-shot
storyboard with ordered dialogue_indexes. Do not pad facts to make this sample pass.
For genre, those three segment locations may be identical, but escalation/reversal must actually work.
Generate quality91_review with the CLI after completing the real draft. A placeholder source hash,
reviewer or self-written pass list is not proof of independent review.

实际稿还需shop_profile、5-10张真实可拍卡、三段完整15秒逐镜台词及反转，不补假资料凑示例。
genre可同场，需真实审升级反转。完成真实稿后用CLI生成审核模板，真实独立上下文审核再填证据；
占位摘要、审稿人或自己勾pass不能作独立审阅证明。脚本隐私typed通过不代表画面通过。
