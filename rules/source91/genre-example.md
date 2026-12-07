# 最少积分类型片 · 设计 + 第一份稿（营销线 12-06 16:0x，交总指挥）

> 老板 12-06（经总指挥）：「让营销线去测试最少积分出到同等质量的类型片」「实际就是在同一个画面做出更多剧情啊，这样就不用一直6秒6秒的出片」。
> 只写稿和提示词，⛔ 出片、⛔ 花积分（营销线红线）；出片由总指挥建单，成片回营销线比。
> 价格（总指挥 12-06 现拉）：视频每秒 4 积分（6–15 秒整数），图 6 积分一张。

## 一、钱花在哪（先算账）
| 基线 | 镜头 | 积分 | 成片 | 生成的原片秒数 | 成片用掉的原片秒数 | 浪费 |
|---|---|---|---|---|---|---|
| 阿蔓美睫 | 13 镜 × 6 秒 | 396（图 84 + 视频 312） | 41 秒 | 78 秒 | 约 51 秒（41 × 1.25） | 约 27 秒 = 108 积分 |
| 刘海失守 | 18 镜 × 6 秒 | 546 | 49 秒 | 108+ 秒 | 约 61 秒 | 约 47 秒 = 188 积分 |

→ 两块钱可省：① **被剪掉的原片**（一镜 6 秒里真正有用的只有 3–4 秒）；② **首帧图**（一镜一张）。每秒单价不变，所以省钱 = 让生成的每一秒都留在成片里 + 少出首帧。

## 二、三个做法（同一个故事，见第三节）
| 做法 | 怎么做 | 预计积分 | 预计成片 | 为什么质量不掉 | 风险（要记录） |
|---|---|---|---|---|---|
| **A（老板定的方向，先测）** 一个地点一段长镜 | 3 个地点 × 15 秒，每段一个首帧，一段里写 4 个节拍（4 句台词 + 4 个动作 / 机位变化），像 01–05 三段式的写法 | 人物图 6 + 首帧 3 × 6 + 视频 3 × 60 = **204** | 原片 45 秒 → 1.25 倍后 **约 36 秒** | 一段 15 秒全是戏，几乎不剪；类型片开场、升级、反转都放在「同一地点里一步步变」，不靠换地方 | 一段 4 句会不会漏句 / 抢话；镜头会不会没按写的切（变成一镜到底）；荒诞升级在一个地点里够不够「越来越离谱」 |
| **B（对照：只把升级段拆短）** | 第 1、3 段同 A（15 秒长镜）；第 2 段（升级 + 荒诞）拆成 3 个 6 秒短镜、3 个不同地点 | 人物图 6 + 首帧 5 × 6 + 视频 2 × 60 + 3 × 24 = **228** | 约 33–36 秒 | 升级段换地点更有「越闹越大」的感觉，其余同 A | 比 A 多 24 积分换来的升级感值不值 |
| **C（下限：短长镜）** | 同 A 的 3 个地点，但每段 10 秒、3 个节拍（每段砍一句） | 人物图 6 + 首帧 3 × 6 + 视频 3 × 40 = **144** | 原片 30 秒 → **约 24 秒** | 结构不变，只是每段少一拍 | 低于 30 秒的口径下限；剧情可能太赶、升级只剩一级 |

- 先做 A；A 过了表再做 C 看下限；A 的升级不够再做 B。三条都用同一个故事、同一套人物图，只差分段。
- 判「同等质量」用总指挥给的表：类型片开场不出店 / 有升级和荒诞 / 反转揭晓店 / 台词全说出来 / 人物前后对得上 / 中间没有超过 1.2 秒的空白 / 看完知道是哪家店卖什么。另记三件：漏句、抢话、镜头没按写的切。

## 三、故事（第 7 条：餐饮 · 烘焙，7 条内没用过）

### 店铺卡（虚构测试店，只用于自家号样片）
- **麦边面包**（Mai Bian Bakery）｜卖现烤菠萝包。12-06 网上搜「麦边面包 / Maibian Bakery Singapore」没搜到同名（只是一次网页搜索）。
- 看得见的事实只有两条：① 每天下午三点出一炉菠萝包；② 出炉后先放凉五分钟再装袋，不然菠萝皮会软。
- 观众动作：私信发「出炉」。⛔ 价格、地址、营业时间、优惠。
- 店员：阿麦，女，约 40 岁，短发、白色厨师服、深棕围裙（无字无标志），戴隔热手套。声音：爽快、大嗓门。

### 人物
- **阿乐**（固定主角，沿用人物图 asset_f087e314cefd）：上班族，白衬衫、蓝领带松着、圆框眼镜。
- **主管**：男，约 50 岁，地中海发型、灰色西装马甲、红色领带、黑框眼镜。声音：一本正经、低沉。
- **阿麦**：见店铺卡。
- 同事若干（背景，不说话）。

### 一句话故事
下午两点五十九，整间办公室像起跑线一样蹲好、盯着钟，主管说三点整谁都不许动——钟一到，全体冲出写字楼，一路狂奔像马拉松；终点是一家面包店，阿麦刚端出一炉菠萝包，却说「先放凉五分钟」——一群人原地坐下盯着面包等，最后阿乐咬下第一口，脆得整条街都听见。

### 分镜（做法 A：3 段 × 15 秒，每段 4 拍；原片秒数）
**第 1 段 · 办公室（类型片开场：比赛 / 起跑，⛔ 店、⛔ 面包）**
| 拍 | 时间 | 景别 | 动作 | 台词 |
|---|---|---|---|---|
| 1 | 0–4 | 中景 | 整间办公室安静，所有人在工位旁做起跑蹲姿，盯着墙上的钟（2:59）；阿乐在中间 | 主管：「三点整之前，谁都不许动。」 |
| 2 | 4–8 | 近景 | 阿乐低头看主管的脚：主管已经换上跑鞋、鞋带系成死结 | 阿乐：「主管，你连跑鞋都换好了。」 |
| 3 | 8–11 | 特写 | 钟的秒针走到 12 | 主管（压低声）：「……预备。」 |
| 4 | 11–15 | 全景 | 三点整，全体像百米起跑一样冲出门，文件飞起，阿乐被挤在最后 | 阿乐：「等等我！」 |

**第 2 段 · 写字楼下的马路（升级 + 荒诞）**
| 拍 | 时间 | 景别 | 动作 | 台词 |
|---|---|---|---|---|
| 1 | 0–4 | 全景 | 一群白领在人行道上狂奔，像马拉松；路边阿姨举着一次性水杯递给他们 | 阿姨：「加油！还有两百米！」 |
| 2 | 4–8 | 中景 | 阿乐追上主管并排跑 | 阿乐：「主管，三点不是要开会吗？」 |
| 3 | 8–11 | 近景 | 主管一边跑一边推眼镜，一本正经 | 主管：「会在三点零五分，开完就散。」 |
| 4 | 11–15 | 中景 | 路口一位交警吹哨、像赛事裁判一样挥旗放行；主管一个鱼跃冲过终点线（地上一条白色彩带） | 交警：「第一名！」 |

**第 3 段 · 麦边面包柜台（反转揭晓，店第一次出现）**
| 拍 | 时间 | 景别 | 动作 | 台词 |
|---|---|---|---|---|
| 1 | 0–4 | 中景 | 阿麦戴隔热手套从烤箱端出一整盘金黄的菠萝包，一群人气喘吁吁挤在柜台前 | 阿麦：「三点这一炉，刚出来。」 |
| 2 | 4–8 | 近景 | 主管伸手要拿，阿麦把烤盘往回一收 | 阿麦：「先放凉五分钟，不然皮会软。」 |
| 3 | 8–12 | 中景 | 全体在店门口地上排排坐，像开会一样一言不发盯着烤盘；主管看表 | 主管：「好，这就是三点零五分的会。」 |
| 4 | 12–15 | 特写 | 阿乐咬下第一口，咔嚓一声，菠萝皮碎屑掉下来，全体同事同时回头 | 阿乐：「……明天两点五十八集合。」 |
- 片尾卡：麦边面包 · 私信发「出炉」（后期叠字）。
- 反转：① 第 2 段拍 3「会在三点零五分」——比赛的终点原来是买面包；② 第 3 段拍 3「这就是三点零五分的会」——开会 = 等面包放凉；③ 结尾「明天两点五十八集合」。
- 标题（中，11 字）：**三点整，整间办公室起跑了……**｜英：**At 3pm sharp, the whole office started running…**
- 文案（中）：主管说三点整之前谁都不许动。不看到最后你猜不到他们在抢什么，猜中的评论区见👇｜英：The boss said nobody moves before 3pm. You won't guess what they were racing for until the very end, drop your guess below 👇
- 话题：中 #上班族 #反转 #面包 #AI ／ 英 #officelife #plottwist #bakery #AIvideo

### 做法 C（每段 10 秒、3 拍）怎么砍
- 第 1 段砍拍 2（主管跑鞋）；第 2 段砍拍 1（递水阿姨）；第 3 段砍拍 3（排排坐开会），结尾句改由阿乐咬完说。其余台词不改。

### 做法 B（第 2 段拆 3 个 6 秒短镜）
- B2a 人行道狂奔 + 阿姨递水（「加油！还有两百米！」）；B2b 过天桥并排跑（阿乐 / 主管对话两句压成一句：主管「会在三点零五分。」）；B2c 路口交警挥旗、主管鱼跃过线（「第一名！」）。

## 四、自查
| 项 | 结果 |
|---|---|
| 类型片开场、⛔ 店 / 产品 | ✅ 前两段是「比赛 / 马拉松」，第 30 秒才出现面包店 |
| 升级 + 荒诞 | ✅ 办公室起跑 → 全街马拉松、路人递水 → 交警当裁判、鱼跃过终点线 |
| 反转揭晓店 + 产品用上 | ✅ 出炉、放凉、咬下去咔嚓 |
| 至少两人对话 | ✅ 阿乐、主管、阿麦、阿姨、交警 |
| 卖点只用卡上事实 | ✅ 三点一炉、放凉五分钟不然皮会软 |
| ⛔ 价格 / 地址 / 营业时间 / 优惠 | ✅ 无 |
| 每段句数 | A：4 / 4 / 4 句，每句 ≤14 字，每段 15 秒说得完 |
| 第 1 秒开口 | ✅ 主管第一句 |

## 五、提示词草稿（做法 A；一段一首帧，人物图：主管 + 阿麦，阿乐沿用）
**人物图**：Plain light-grey background, no text, face close-up + front full body. (1) The Manager: man about 50, balding on top, grey suit vest, red tie, black-rimmed glasses. (2) A-Mai: woman about 40, short hair, white chef jacket, dark-brown apron with no text or logo, heat-proof gloves.

**V1（办公室）**：Setting: open-plan Singapore office, wall clock showing 2:59. Characters: A-Le (round glasses, white shirt, loose blue tie), the Manager (deadly serious), coworkers in background.
Shot 1 | 0–4s | medium | everyone crouches beside their desks in a sprint-start stance, staring at the clock, silent | Manager: 「三点整之前，谁都不许动。」
Shot 2 | 4–8s | close-up | A-Le glances down: the Manager is already wearing running shoes, laces double-knotted | A-Le: 「主管，你连跑鞋都换好了。」
Shot 3 | 8–11s | extreme close-up | the clock's second hand ticks to 12 | Manager (whisper): 「……预备。」
Shot 4 | 11–15s | wide | at 3:00 everyone bursts out of the door like a 100m start, papers flying, A-Le squeezed at the back | A-Le: 「等等我！」
Cut between shots as written; one line per shot, each spoken fully, no overlapping. Natural Singapore Mandarin accent. No subtitles, no on-screen text. Sound: ticking clock, silence, then a stampede; no music.

**V2（马路）**：Setting: pavement below an office tower, afternoon. Characters: A-Le, the Manager, a crowd of office workers running, an auntie at the roadside, a traffic policeman.
Shot 1 | 0–4s | wide | office workers sprint along the pavement like a marathon; an auntie holds out paper cups of water | Auntie: 「加油！还有两百米！」
Shot 2 | 4–8s | medium tracking | A-Le catches up and runs beside the Manager | A-Le: 「主管，三点不是要开会吗？」
Shot 3 | 8–11s | close-up tracking | the Manager pushes up his glasses mid-run, serious | Manager: 「会在三点零五分，开完就散。」
Shot 4 | 11–15s | medium | at the crossing a traffic policeman blows a whistle and waves a flag like a race marshal; the Manager dives across a white ribbon on the ground | Policeman: 「第一名！」
Cut between shots as written; one line per shot, no overlapping. Natural Singapore Mandarin accent. No subtitles, no on-screen text. Sound: running footsteps, whistle, cheering; no music.

**V3（面包店）**：Setting: small bakery counter, warm light, oven behind, no signage, no logos. Characters: A-Mai, A-Le, the Manager, panting coworkers.
Shot 1 | 0–4s | medium | A-Mai pulls a full tray of golden pineapple buns out of the oven with heat-proof gloves; the panting crowd presses against the counter | A-Mai: 「三点这一炉，刚出来。」
Shot 2 | 4–8s | close-up | the Manager reaches for a bun, A-Mai pulls the tray back | A-Mai: 「先放凉五分钟，不然皮会软。」
Shot 3 | 8–12s | medium | everyone sits in a row on the floor outside the shop in silence, staring at the tray like a meeting; the Manager checks his watch | Manager: 「好，这就是三点零五分的会。」
Shot 4 | 12–15s | extreme close-up | A-Le bites the first bun, a loud crunch, crumbs of crust fall, all coworkers turn their heads at once | A-Le: 「……明天两点五十八集合。」
Cut between shots as written; one line per shot, no overlapping. Natural Singapore Mandarin accent. No subtitles, no on-screen text. Sound: oven door, tray clatter, silence, a loud crunch; no music.

## 六、做法 A 出片结果（总指挥 12-06 16:3x）
- 成片：成片/麦边面包_三点整起跑_做法A_1206.mp4（桌面一份），33.5 秒，3 段各 15 秒，12 个镜头都是模型在一段里自己切的。
- 实花 204 积分：人物图 6 + 首帧 3 张 18 + 视频 3 段 180。第 2、3 段第一次建单遇平台上游余额用完（GENERATION_FAILED / PROVIDER_BALANCE_EXHAUSTED，已退款），约 20 分钟后重提成功。任务号在 mkA/_tasks.txt。
- 原片利用率：45 秒原片用了约 39 秒（87%）；阿蔓美睫是 78 秒用 51 秒（65%）。
- 逐项：12 句台词全部说出、没有漏句和抢话；每段 4 个镜头都按写的切了，第 3 段里「柜台 → 全员坐地上 → 咬面包特写」的换景也切出来了；阿乐、主管、阿麦前后对得上；成片中间没有超过 1.2 秒的空白（原片每段有一处约 1.8 秒的停顿，剪掉了）；类型片开场不出店，面包店第 21 秒出现。
- 不足：① 办公室挂钟显示的是两点整左右，不是 2:59；② 第 2 段稿里的「交警」我改成了穿反光背心的路口指挥员（第一次失败后怕是警察形象的原因，没验证）；③ 第 2 段结尾画面里有一块乱码路牌，指挥员手里的旗是红底带图案；④ 第 2 段升级的劲比 13 镜版本弱（只有跑步和冲线两个画面）；⑤ 没有配乐。

## 七、营销线审片 + 结论（12-06 16:2x；自己重看：每秒 2 帧联系表 + 成片转写 + 静音检测）
| 同等质量表 | 阿蔓美睫（13 镜 / 396） | 做法 A（3 段 / 204） |
|---|---|---|
| 类型片开场不出店 | ✅ 店第 27 秒出现 | ✅ 店第 21 秒出现 |
| 升级和荒诞 | ✅ 五级：伞翻 → 码头 → 锁定窗 → 闺蜜也刮风 → 全岛预警、全街跟节拍撑伞、风车 | ⚠️ 两级：办公室起跑 → 街上跑、递水、冲线。荒诞只有「白领跑成马拉松」一件，越跑越离谱的劲不够 |
| 反转揭晓店 | ✅ | ✅「会在三点零五分」→「这就是三点零五分的会」 |
| 台词全说出 | ✅ 17 句 | ✅ 12 句，转写逐句对上（「放凉」转写成「放两」，听感正常） |
| 人物前后对得上 | ✅ | ✅ 阿乐、主管、阿麦三段一致 |
| 中间无 >1.2 秒空白 | ✅ | ✅（只有片尾卡 2.3 秒无声，在片尾） |
| 看完知道哪家店卖什么 | ✅ | ✅ 出炉菠萝包 + 片尾卡「麦边面包」 |
| 另记：漏句 / 抢话 / 没按写的切 | — | 0 / 0 / 0，每段 4 拍都切出来了 |
| 另记：开头 3 秒 | 第 1 秒伞就翻 | ⚠️ 0–3 秒画面几乎不动（全员蹲着），钩子比阿蔓弱 |

**结论**：A 用一半积分（204 vs 396，−48%）保住了 7 项里的 6 项；差的是「升级」，外加开头 3 秒偏静。升级弱主要是稿的问题——我第 2 段只写了两级、一个荒诞点——不全是「一个地点一段」的错。

**下一步建议（只重出第 2 段，第 1、3 段沿用 A 的原片）**：
1. **先做 A′（约 66 积分 = 首帧 6 + 15 秒 60）**：还是一个地点一段 15 秒，但把 4 拍写成一路升级（见下）。如果过了，就证明「长段 + 写满升级」= 约 204 积分一条保住全部 7 项。
2. **A′ 还弱再做 B 的第 2 段（约 90 积分 = 首帧 3 × 6 + 3 × 24）**：拆 3 个短镜、3 个地点，对比「换地方」能不能补升级。
3. **C（每段 10 秒，144）先不试**：A 的弱项正好是「拍数不够」，每段再砍一拍只会更弱，而且成片会掉到 24 秒左右、低于 30 秒口径。
4. 开头静的问题：以后第 1 拍写成「已经在动」（例：全员蹲着，汗滴下来、笔滚落、钟秒针在跳），这次不为它重出。

### A′ 第 2 段（写字楼下的马路，一路升级；原片 0–15 秒）
| 拍 | 时间 | 景别 | 动作 | 台词 |
|---|---|---|---|---|
| 1 | 0–4 | 全景 | 白领在人行道上狂奔，路边越来越多人加入：送外卖的、系着围裙的小贩阿姨、背书包的学生；一位阿姨递一次性水杯 | 阿姨：「加油！还有两百米！」 |
| 2 | 4–8 | 中景，倒退跟拍 | 一组新闻摄制组倒着跑在人群前面拍，女记者举着麦克风边跑边播 | 记者：「现场直播，全城都在跑！」 |
| 3 | 8–11 | 近景跟拍 | 阿乐追上主管并排跑 | 阿乐：「主管，不是要开会吗？」主管：「三点零五分。」 |
| 4 | 11–15 | 全景 | 路口一位穿反光背心的指挥员挥黑白格子旗；两侧礼花炮「砰」地喷出彩带；主管鱼跃冲过地上的白色终点线 | 指挥员：「第一名！」 |
- 和 A 比改了三处：人群越跑越多（升级一）、电视直播（升级二、荒诞）、礼花炮终点（升级三）；「交警」照总指挥的改法用反光背心指挥员；画面 ⛔ 路牌和可读文字。
- 第 3 拍主管的台词从「会在三点零五分，开完就散」缩成「三点零五分」，让一拍装得下两句；第 3 段「这就是三点零五分的会」照样接得上。

**A′ V2 提示词**：Setting: wide pavement below office towers, afternoon, no readable signs or text anywhere. Characters: A-Le (round glasses, white shirt, loose blue tie), the Manager (balding, grey suit vest, red tie, black-rimmed glasses, neon running shoes), a growing crowd of runners.
Shot 1 | 0–4s | wide | office workers sprint along the pavement and more people keep joining — a food-delivery rider on foot, a hawker auntie in an apron, a schoolboy with a backpack; an auntie at the roadside holds out paper cups of water | Auntie: 「加油！还有两百米！」
Shot 2 | 4–8s | medium, camera tracking backwards | a TV news crew runs backwards in front of the crowd, a female reporter with a microphone reports while running | Reporter: 「现场直播，全城都在跑！」
Shot 3 | 8–11s | close-up tracking | A-Le catches up and runs beside the Manager; the Manager pushes up his glasses, deadly serious | A-Le: 「主管，不是要开会吗？」 Manager: 「三点零五分。」
Shot 4 | 11–15s | wide | at the crossing a marshal in a reflective vest waves a black-and-white chequered flag, confetti cannons on both sides burst streamers, the Manager dives across a white finish line painted on the road | Marshal: 「第一名！」
Cut between shots as written; every line spoken fully, no overlapping. Natural Singapore Mandarin accent. No subtitles, no on-screen text, no signboards. Sound: stampede of footsteps, crowd cheering, reporter's voice, confetti cannon pop; no music.

## 八、A′（只重出第 2 段）出片结果（总指挥 12-06 16:4x）
- 成片：成片/麦边面包_三点整起跑_做法A2_1206.mp4（桌面一份），34.3 秒；第 1、3 段沿用 A 的原片，第 2 段换成 A′。
- 第 2 段实花 60 积分（task_39b770473519）：沿用原来的马路首帧，没有新出图。一条完整的片按这个做法仍是约 204 积分；这次试验累计 264（多出的 60 是被换掉的旧第 2 段）。
- 第 2 段逐项：5 句全部说出（一拍里阿乐和主管两句也都说了）、没抢话；4 个镜头都按写的切了：人群越跑越多（外卖员、围裙阿姨、学生）→ 女记者举麦克风倒着跑直播 → 阿乐和主管并排 → 指挥员挥黑白格子旗、两侧礼花、冲线。
- 不足：记者的麦克风上有一小块蓝色牌子（像台标，看不清字）；路口有一块蓝色交通标志；主管冲线时人比较小。

## 九、营销线复审 A′ + 最后结论（12-06 16:3x；每秒 2 帧看第 2 段 + 全片转写 + 静音检测）
- 第 2 段：拍 1 人群越跑越多（外卖员、围裙阿姨、递水阿姨）→ 拍 2 女记者倒着跑直播「现场直播，全城都在跑！」→ 拍 3 阿乐 / 主管并排两句 → 拍 4 格子旗、两侧礼花喷彩带、主管冲线举双手。5 句全说出（「全城」转写成「全程」，听感正常），4 拍都按写的切；人群、记者、指挥员没变形到要重出。
- 全片 12 句全说出；中间没有超过 1.2 秒的空白（只有片尾卡 2.3 秒）；34.3 秒。
- **「升级和荒诞」这一项：✅ 过**。三级升级 + 两个荒诞点（全城直播、马路礼花冲线），够得上「一路越闹越大」。比阿蔓美睫的「全岛预警」还小一号，但已不是「只有跑步」。
- **最后结论：约 204 积分一条（3 段 × 15 秒 + 3 张首帧 + 1 张人物图）能保住同等质量，7 项全过**；比 13 镜做法省约一半（396 → 204）。前提是稿要把每段 4 拍写满，尤其升级段要写成三级。
- **B 不用做**：A′ 已经补上了升级，换地点拆短镜多花约 24 积分、多出首帧，没必要。C 维持不试。
- 留一个写法要求（这次不重出）：第 1 拍要「已经在动」，A 的开头 0–3 秒全员蹲着几乎不动，钩子偏弱。
- 本次实验实花：A 204 + A′ 第 2 段 60 = 264；以后同类片按 204 一条算。

