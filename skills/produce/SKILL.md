---
name: thinknova-produce
description: Write and generate a ThinkNova store film or short drama from local project rules, confirmed facts, and approved references. Use before quotation and generation.
---

# 出片 / Produce

1. 读当前项目本地规则、知识和素材，再用服务端偏好补缺。只问本条片必要而且现有资料答不了的问题。真实商品、场地和人物使用已授权参考。只给模型上传本次需要的素材；本地可用原片直接剪。
2. 门店片从一个顾虑写起。用动作或对话开场，随后解释、演过程或展示产品、给出可见结果，最后说店名及一个已确认的行动。产品近景可无对白。同一顾虑可用不同人物、场景与演法。开场不插静态图或叠店名。逐句记录说话人、台词和对应画面，换人前后要接得上。可读[福记鸡饭测试范例](fook-kee-example.md)，实际规格以项目生效版本和报价为准。
3. 门店片保留模型原生对白。镜头提示词写清人物、景别、动作及动作结果，避免在不同字段重复写不一致的台词。按可用时长写短句，为接话和反应留空间。首帧和人物板分开标识，检查实际 9:16 首帧及应用顺序。热疗同场镜头可显式传 `same_scene_expected: true` 和实际采用的地标参考图 `same_scene_reference_asset_id`。明确换场可传 `same_scene_expected: false`。
4. 复用 MCP 的 `editorial_advice`。主推项没展示，或台词在念资料来源、拍摄指令时，只改相关句一次，剩余表达问题记为提示。来源未知或未验证的禁项确实挡住已确认的展示目标时，准备一份 JSON，包含 `project_key`、`rules_version`、`original_prohibition`、`customer_confirmation` 及 `conflicts_with_confirmed_goal: true`。在工作区运行 `python .thinknova-run.py editorial-confirmation request.json`。只有返回 `ask_customer: true` 时向客户确认该禁项是否有意设置。记录保留原文，继续用可拍的角度。规则取自本地时，`rules_version` 可用该本地规则文件的稳定内容摘要。
5. 只读报价使用定稿和目标规格，建单沿用原参数、预算上限、请求号和返回的指纹。取件时保留任务号、实测规格及原样审查摘要，交给[剪辑](../edit/SKILL.md)。断网回查原请求，已有任务沿用原计划。只有服务端明确提供且作品选择编号剧情时，才走该模式。

## English

Read confirmed local facts, rules and references first. Build one concern into a visible explanation, process, outcome, and single next action. Pair each approved line with a visible shot. Use the current project's rules and quoted specifications. For a verified semantic conflict with an unverified customer restriction, record the exact text with the editorial-confirmation command, ask once when it returns ask_customer, and continue with a permissible angle. Retain native speech and reuse original request IDs and artifacts.
