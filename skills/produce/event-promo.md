## 赛事 / 活动（event_promo）
赛事无对白概念片在单片 JOB 保留 shop_profile.category=event_promo、film_form=music_brand，明确设置 event_profile.footage_mode=concept。允许比赛段全部新生成，检查赛场全景和设计的关键回合。跳过下文真实场馆、当天实况及喊名要求，文案注明概念演绎。真实品牌、赛事事实和报名依据仍须核对。未选概念模式沿用原要求。
For an event_promo music_brand concept set event_profile.footage_mode=concept in the local job only. Use a generated arena reveal and staged play instead of documented venue, live action or spoken name. Label the concept in copy and verify brand, event and registration claims.

用客户已确认的赛事资料写三段三个地点。示例：组屋楼下，队友招手，他却赶着上班；回到家，家人递上球衣，他决定出门；到客户资料确认的比赛当天现场，队友聚拢、看台起立，他直视镜头喊出赛事名，以「现场见」或「关注」收尾。只在已确认招募时说报名。实拍比赛用授权素材，生成画面优先拍场边和人物反应。
比赛没有固定场馆也可宣传；仅使用客户资料确认的当日地点和授权参考。若需重构画幅，以 edit_image 引用该图，核对地标，再将新首帧放在 animate_image 首位并回读报价图序。避免模型伪造文字与标志；当天场地按已核实资料呈现，品牌以原图叠加。复看三处：场外地域线索、人物为何下决心、现场高潮和原声喊名。
修订 81 的 film job 可填 event_promo 对象。logo_file 取项目准用原图；opening_review 和 closing_review 分别对应开场、末段的 placement_review（源文件 source_sha256、原片 start_seconds、end_seconds、occupied_regions）。剪辑复用贴图避让与倍速时间轴，检查 product_overlays 内 applied 或 skipped 及原因。有主办方署名时将确认名称写进 closing_overlay，末段保留运动画面。
For event promos use three locations: local life and obstacle, personal decision, then the verified event-day location and crowd climax. Speak the verified event name and one CTA. When available, use the authorized event-day site image as the first frame or source for its verified portrait edit. Composite the original logo and review both placements.
