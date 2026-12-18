# 普通门店剧情片：本地原片审查

仅 quality91.writing93(job) 命中时执行（字符串 92 + 93）。不改变报价、创作要求或其他路线。

1. 生成后保留原片。job 填 project_key，每段填 task_id 或 task_no、file、实际截取的 start 和 dur（秒，默认整段）。用同项目最近一条成片的本地路径填 previous_video93；只有查明是首条才填 first_film93: true。历史不明不要按首条处理。
2. 在工具包根目录运行纯本地入口（跳过工作区更新器）：
   `python -X utf8 -c "import toolkit; raise SystemExit(toolkit.main())" film-source-review job.json`
   输出 samples 目录及待填 source_review93。每段 10%、50%、90% 采样，截图仅供定位，不代替观看和听音。
3. 客户 AI 逐段看原片、听原声并跨段对照。逐项填写 checks 的 status 和 evidence（非空文本，写时点和观察依据）。product_use 核对产品真实使用动作及结果，非展示段注明用途，并确保全片有对应使用或有依据的替代；face_continuity 核对人物与参考图、跨段是否换脸；audio_video_sync 核对说话人、嘴形与声音；previous_similarity 对照上条开场、镜头和动作是否过度相似。通过填 pass，首条仅相似项填 first_film 并注明核对依据。失败填 fail，证据不足填 unknown。不得批量默认通过。
4. 将完整 source_review93 放回同一 job，保留原有字段。未通过时保留原片，停止拼片及发布，不自动补拍。通过后按原流程拼片、复核发布包。保留原 job、原片、上条、成片与回执路径。任务、项目、时段、帧或文件变化须重审；旧成片回执不能套用。

本地校验绑定与审查记录，不鉴定客户 AI 的判断真实性，不替代隐私核验、平台标记和发布授权。
