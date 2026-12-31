# ThinkNova 3.1.99 | 运营测试专用 / Internal trial only

第三轮：仅在副本测试长路径和原任务定位。自动复审须配套隔离服务；引擎缺失不是通过。不要用回执权限替换制作授权。取片链接失效只刷新原资产一次。
Trial 3: test long paths and recovery on a copy only. Automatic privacy review requires the matching isolated service. A missing engine is not approval. Keep production and receipt credentials separate. Refresh a denied download once for the same asset only.

不是正式更新。用独立目录解压，不覆盖客户机；复制测试项目和素材库，确认副本路径不指回生产目录。
Do not install over a live workspace. Use a separate copy of the project and its media library.
Only use trial99.py below. Do not run bootstrap, update, direct generation or publishing.

1. 使用原有 Python 3.12 和 FFmpeg。运行 `python trial99.py verify`，核对交付的 ZIP SHA-256。
2. 运行 `python trial99.py film-preflight "JOB.json" --script-only --quote-all --quote-input "shots.json"`。
   shots.json 沿用原五段输入，键为 "1" 到 "5"。居家铺垫如实填写 in_use=false；第三段只有核实实际使用后才能标 true。
3. needs_quote 只是生成只读请求，不是服务端报价。仅在隔离测试服务按段调用 get_balance。
   将真实报价按段保存后，在第 2 步命令末尾加 `--quote-response "replies.json"`。缺价不能报总价。
4. 从项目副本根目录运行，分别验证保留预览、移走副本预览及切换 FFmpeg 后重建。原件摘要和登记凭证不变，新编码的 JPEG 单独按摘要缓存。多份授权必须全部可核验，至少一份匹配登记记录及选择器。
5. 请只回传版本、运行号、段号、错误码和是否新增花费。不要发送授权原文、密钥或私有素材。

Verify the package and run preflight on a copy. Leave offsite setup shots marked false.
Report needs_quote separately from verified prices. Only the isolated test server may price these requests.
Never claim an image shows actual use without inspecting it. Preserve original receipts and paid clips.
Preflight can rebuild a matching preview and write local diagnostics. It does not send reports or create orders.
Run from the copied workspace root with cached previews, missing previews and a different FFmpeg build.
Each listed authorization must resolve inside the workspace. At least one must match the original approval and selector.
Keep the original receipt when rebuilding an encoder-specific JPEG cache.

跨天恢复仅限隔离联调。业务日含当天七天内，视频需 --run-id，图片另需 --asset-run-id 和 --asset-budget；
单片、日、周限额及原授权必须有效。旧服务端不开放跨天补图。不得为测试开启真实付费。
Cross-day recovery is for isolated integration tests only. No paid generation is authorized by this package.
旧单阻塞时保留原因，下轮先复查。仅可按独立授权、预算和未使用的排期继续当天新片。
Preserve blocked runs for the next patrol. A different film needs its own approval, budget and unused slot.
