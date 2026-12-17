# 本地素材核验 / Local evidence

每个项目单独一个资料目录。Use one library per project. Run from the installed toolkit:

```text
python toolkit.py film-index LIBRARY --preview --project-key KEY
python toolkit.py film-index LIBRARY --preview --project-key KEY --source demo.mp4 --at 3.5
python toolkit.py film-index LIBRARY --save-card CARD.json --project-key KEY
```

查看 frames 中的本地预览，逐张核对画面与授权，抽帧不等于自动识别或取得许可。仅将选中的 card 对象放入 CARD.json，保留来源、时间和摘要。依据实情填写 authorized、authorization_source、privacy_checked、in_use；不得凭文件名或默认值判断。商品 kind=product 的 facts 为 user、scene、steps、working_state、visible_change；服务 kind=service 为 venue、method、steps、visible_result。缺证据留空。仅有已授权的受管图才绑定 asset_id。

JOB.material_root 相对 JOB 所在目录；material_refs 每项复制底卡的 source、sha256、at_ms 及已绑定的 asset_id。逐段核对真实参考图。degraded 时回查资料、请店主补使用过程图，仅写可证实事实；blocked 时移除不合规引用或补齐真实授权再报价。不要上传私有目录、原文或未授权人脸。

Inspect frames locally. Save a single reviewed card, preserving source and hashes. Fill only verified facts, rights, privacy and actual usage. Reference its source, sha256, at_ms and bound asset_id in JOB.material_refs. Missing evidence: request usage images and omit unsupported claims. Blocked: resolve permissions or remove the reference before quoting.
