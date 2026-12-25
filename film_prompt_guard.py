"""Segment content checks, after schema validation. Keep in sync with McpFilmPromptGuard."""
import re
import unicodedata


_ROLES = re.compile(
    r"(?:一人|一个人|同一(?:个)?演员)(?:分?饰|扮演|扮|演|分)?(?:两|二|多|双|三|[2-9])(?:个角色|角)|"
    r"分饰(?:两|多|双|三)角|同一(?:个|位|名)?(?:人|演员|角色).{0,12}(?:同时扮演|分别扮演|又演|又扮|兼演|兼任|两个角色|双方台词|两人的台词|所有角色)|"
    r"(?:一人|一个人|同一人).{0,8}(?:说完|包办|念完|说出)(?:两人的?台词|双方的?台词|全部台词|所有台词)|串台词|"
    r"互串台词|一人分饰|一人兼任两角|自问自答|串台说话|(?:互换|交换|抢说|代说|混说)(?:双方)?台词|(?:店员|顾客|客人|师傅|老板)替(?:店员|顾客|客人|师傅|老板)(?:说|念|回答)|"
    r"(?:顾客|客人|店员|老板|师傅)(?:替|说出?|念出?|代替)(?:顾客|客人|店员|老板|师傅)的?台词|\b(?:one|same|single) (?:actor|person|speaker|performer).{0,24}\b(?:both|multiple|two|all) (?:roles|parts|characters|sides|lines|speakers)|"
    r"\b(?:swap|switch|mix up|exchange)(?:s|ping)? (?:their |the |speakers?['’] )?(?:lines|dialogue)|"
    r"\b(?:speaks?|says?|reads?) (?:the )?other (?:person|speaker|character)['’]s lines|"
    r"\b(?:customer|staff|clerk|seller) (?:says?|reads?|speaks?) (?:the )?(?:customer|staff|clerk|seller)['’]s lines?|"
    r"\bplays? both roles|seorang pelakon.{0,24}(?:dua|kedua-dua|beberapa) watak|"
    r"bertukar dialog|一人(?:で)?(?:二|2|複数)役|セリフを入れ替え|1인\s*(?:2|다)역|한 사람이 두 역할|"
    r"대사를 바꿔|một người.{0,16}(?:hai|nhiều) vai|đổi lời thoại|คนเดียว.{0,12}(?:สอง|หลาย)บท|"
    r"สลับบทพูด|(?:un solo|mismo|un) actor.{0,24}(?:ambos|dos|varios) (?:papeles|personajes)|"
    r"intercambi(?:ar|an) (?:los )?diálogos", re.I)

_POST = re.compile(
    r"(?:[叠疊]加|[叠疊]上|浮[现現]|淡入|[渐漸][显顯]|打出)\s*[:：]?\s*(?:[一二两兩三四五六七八九十几幾多0-9]{1,3}\s*[张張幅个個行排段句款]\s*)?(?:(?:[门門]店|店[铺鋪]|[产產]品|商品|品牌|店面|店[内內]|店[头頭]|[实實]拍|招牌)(?:的)?\s*)?(?:照片|相片|[图圖](?:片|像|案)?|字(?:幕|[样樣])?|文字|文案|[标標][语語])|"
    r"(?:左上角|右上角|左下角|右下角|画面底部|畫面底部|屏幕中央|螢幕中央|片尾卡)\s*[:：]?\s*(?:[“「『‘\x22']|[a-z][a-z0-9&.-]*\s+[a-z]|店名|字卡|文字|logo|水印|二维码|二維碼)|"
    r"(?:叠|疊)(?:上|入|出)?\s*[:：]?\s*(?:[“「『‘\x22']|[a-z][a-z0-9&.-]*\s+[a-z]|字样|字樣|品牌名|标语|標語)|"
    r"(?:片尾卡|結尾卡|结尾卡)(?:制作|製作|加字|加上|加入|添加|转场|轉場|上屏|放上|剪入|黑底|白底)|(?:后期|後期)(?:操作|加字|叠图|疊圖|插入|製作|制作)(?:片尾卡)?|"
    r"(?:淡入|渐显|漸顯|叠加|疊加|叠上|疊上|浮现|浮現|打出)\s*[:：]?\s*(?:[“「『‘\x22']|[a-z][a-z0-9&.-]*\s+[a-z]|文字|文案|店名|品牌|标题|標題|字样|字樣|图|圖|片尾卡)|"
    r"(?:叠加|疊加|叠|疊)(?:一张|一張|上|入|个|個)?(?:图|圖|照片|图片|圖片|片尾卡)|(?:文字|文案|字样|字樣|店名|品牌名|标语|標語|标题|標題|图片|圖片|图层|圖層|片尾卡|结束卡|結束卡|字幕|logo|字卡|[a-z]+\s+[a-z]+)\s*(?:缓缓|緩緩|逐渐|逐漸|慢慢)?(?:淡入|淡出|渐显|漸顯|浮现|浮現|叠加|疊加)|"
    r"(?:片尾卡|結尾卡|结尾卡)(?:停留|定格|保持|展示|显示|顯示|出现|出現|后期|後期|插入|叠|疊)|(?:切到|切至|制作|製作|放上|显示|顯示|保留|做|插入|加上|添加)(?:一张|一張)?(?:片尾卡|结尾卡|結尾卡)|"
    r"(?:画面|畫面|屏幕|螢幕|左上角|右上角|左下角|右下角|片尾|结尾|結尾)(?:上|中|中央|底部|顶部)?(?:浮现|浮現|出现|出現|显示|顯示|打出|弹出|彈出|放上|加上|贴上|貼上|叠|疊)\s*(?:[“「『‘\x22']|[a-z]|图片|圖片|照片|图标|圖標|字样|字樣|店名|品牌|文字|地址|电话|電話|二维码|二維碼)|"
    r"\b(?:fade[ -]in|overlay|superimpose)\s+(?:[“\x22']|[a-z]+\s+[a-z]+\b|(?:images?|graphics?|photos?|end[ -]card)\b)|"
    r"\b(?:text|title|logo|caption|image|end[ -]card|brand name|shop name) (?:slowly )?fades? in\b|"
    r"\b(?:image|graphic|photo) overlay\b|\b(?:cut to|hold|show|insert|add|display) (?:an? |the )?(?:closing|end)[ -]card\b|"
    r"(?:teks|logo|imej|kad penutup) (?:muncul perlahan|pudar masuk|fade in)|"
    r"(?:tindih(?:kan)?|lapiskan|paparkan|tambah(?:kan)?) (?:imej|gambar|kad penutup|kad akhir)|"
    r"(?:文字|テキスト|ロゴ|画像|エンドカード)(?:を|が)?(?:フェードイン|重ね|表示|挿入|追加)|(?:画像|写真)を重ね|"
    r"(?:텍스트|글자|로고|이미지|엔드\s*카드)(?:가|를|을|이)?\s*(?:페이드\s*인|겹치|겹쳐|오버레이|추가|삽입|표시)|"
    r"(?:chữ|văn bản|logo|hình ảnh) (?:hiện dần|mờ dần|dần hiện)|(?:chèn|phủ|chồng|thêm) (?:ảnh|hình ảnh|thẻ kết thúc)|"
    r"(?:ข้อความ|โลโก้|รูปภาพ)(?:ค่อยๆ|ค่อย ๆ|เฟด)(?:ปรากฏ|ขึ้น|เข้า)|(?:ซ้อน|แทรก|เพิ่ม|ใส่)(?:ภาพ|รูปภาพ|การ์ดปิดท้าย|การ์ดท้าย)|"
    r"(?:texto|logo|imagen) (?:aparece gradualmente|se desvanece|aparece poco a poco)|"
    r"(?:superponer|superpone|añadir|insertar|mostrar) (?:una |la )?(?:imagen|foto|tarjeta final)|"
    r"(?:后期|片尾)(?:叠上|叠加|加上|添加|插入)|后期(?:配音|剪辑|加速|调色|转场|字幕|叠字|合成|配乐)|(?:叠加|打上|浮现|叠上|叠)(?:文字|店名|地址|电话|价格|文案|二维码)|"
    r"(?:屏幕|画面)(?:上)?(?:出现|显示)(?:字幕|文字|字卡)|(?:后期|剪辑时|画面上|屏幕上|片尾|右下角|左上角)(?:再|需|要|请|统一)?(?:加上?|添加|叠加?|贴上?|放上?|插入|打上?|配上?|合成|剪入|淡入|显示|出现)(?:.{0,12}(?:字幕|文字|字卡|贴纸|标志|水印|logo|音乐|配音|音效|地址|电话|二维码|店名|文案|片尾|转场))|"
    r"(?:后期|剪辑)(?:制作)?(?:指令|要求|说明|处理)[:：]|(?:叠加|叠|加上?|添加|打上|插入|烧录|配上)(?:中英双语|双语|动态|片尾|背景)?(?:字幕|字卡|水印|logo|片尾卡|背景音乐|转场特效|特效字幕|BGM)|"
    r"(?:字幕|字卡|水印|logo)(?:叠加|淡入|浮现|居中显示)|\b(?:add|insert|overlay|superimpose|burn in|fade in|display) (?:a |an |the )?(?:(?:on-screen|animated|brand|closing|opening|Chinese|English|shop|promotional|white|large|bold|title|price|store) )?(?:subtitles?|captions?|text|logo|watermark|end card|background music|voiceover|transition)\b|"
    r"\b(?:text|logo|subtitle|caption) overlay\b|\b(?:add|insert|overlay|edit).{0,25}\bin post(?:-production)?\b|"
    r"(?:tambah(?:kan)?|letakkan) (?:sari kata|teks|logo)|(?:字幕|テロップ|ロゴ)を(?:追加|挿入|入れ|重ね)|"
    r"(?:자막|로고)(?:을|를)?\s*(?:추가|삽입|넣)|(?:thêm|chèn) (?:phụ đề|chữ|logo)|(?:เพิ่ม|ใส่)(?:คําบรรยาย|ซับไตเติล|ข้อความ|โลโก้)|"
    r"(?:añad[ei]r?|agregar?|superpon(?:er|e)) (?:los |el |un )?(?:subtítulos|texto|logo)", re.I)

_CAMERA = re.compile(
    r"(?<!背面)(?<!正面)(?<!屏幕)(?:直视|直視|看向|看著|看着?|望向|面向|面对|对着?|正对|盯着|朝着?)(?:攝影機|鏡頭|攝像頭|摄像机|镜头|摄像头)[^。！？;；\n]{0,10}(?:[说說](?!明[书書])|講|開口|介紹|問|讲|开口|口播|念|介绍|喊|道[：:]|发言|解释|回答|问)|"
    r"\b(?:address(?:es|ing)? the camera|direct.to.camera (?:speech|dialogue|monologue))|"
    r"\b(?:speak|talk|address|say|deliver)(?:s|ing)? (?:.{0,18} )?(?:to|into|at) (?:the )?camera\b|"
    r"\b(?:look|stare|face)(?:s|ing)? (?:directly )?(?:at |into )?(?:the )?camera.{0,18}\b(?:say|speak|talk)\w*|"
    r"(?:bercakap|berbicara) (?:terus )?(?:ke arah|kepada|ke) kamera|カメラ(?:目線で|に向かって|を見て)(?:話|語|言)|"
    r"카메라를?\s*(?:보고|향해)\s*말|nói (?:thẳng |trực tiếp )?(?:vào|với) (?:máy quay|ống kính)|"
    r"พูด(?:ตรง)?(?:กับ|ใส่|หน้า|มอง)?กล้อง|habl(?:a|ar|ando) (?:directamente )?a (?:la )?cámara", re.I)

_NEGATIVE = re.compile(
    r"(?:無需|不許|嚴禁|請勿|別|無|不需要|不要做|禁止使用|禁止|避免|不得|不能|不要|无需|不许|切勿|不|别|勿|无|严禁|不可|\bno|never|avoid|without|do not|don['’]t|tidak|jangan|không|ไม่ต้อง|ไม่|ห้าม|\bsin)\s*(?:在|再|做|出现|出現|后期|後期|使用|进行|進行|任何|加上|添加|加入|让|讓|用|用到|any|an?|the|using|use|include|adding|render|show|có|được)?(?:在?(?:左上角|右上角|左下角|右下角|画面中|画面上|屏幕上|片尾|结尾))?\s*$", re.I)

_SUFFIX = re.compile(
    r"^\s*(?:しない|しません|せず|ないで|禁止|하지\s*(?:않|마)|지\s*(?:않|마)|하지말|不要)", re.I)


def _normal(text):
    return unicodedata.normalize('NFKC', text).lower().strip()


def _positive(pattern, text):
    return any(not _NEGATIVE.search(text[:m.start()]) and not _SUFFIX.match(text[m.end():])
               for m in pattern.finditer(text))


def _quoted(prompt, line):
    # Short replies like "好" or "OK" must stand alone, not match inside an action.
    words = re.findall(r'[^\W_]|[\u0300-\u036f\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]', line)
    if not words:
        return False
    body = r'[\W_]*'.join(words)
    if len(words) <= 3 or not re.search(r'[\u3400-\u9fff\u3040-\u30ff\u0e00-\u0e7f]', line):
        body = r'(?<![^\W_])' + body + r'(?![^\W_])'
    return bool(re.search(body, prompt))


def validate_segment(args, ordinary=True):
    number = args.get('film_segment_number', '?')
    prompt = _normal(args.get('prompt') or '')
    lines = args.get('dialogue') or []
    shots = args.get('storyboard') or []
    warnings = []

    def location(field):
        match = re.match(r'storyboard\[(\d+)\]', field)
        shot = f', shot {int(match[1]) + 1}' if match else ''
        return f'Segment {number}{shot} ({field}): revise once before quoting. 先改一次。'

    speakers = {_normal(line['speaker']) for line in lines} if ordinary else set()
    texts = {'prompt': prompt}
    for i, shot in enumerate(shots):
        for key in ('action', 'sound', 'framing'):
            texts[f'storyboard[{i}].{key}'] = _normal(shot.get(key) or '')

    for i, line in enumerate(lines):
        dialogue = _normal(line['text'])
        for field, text in texts.items():
            if text and _quoted(text, dialogue):
                raise ValueError(f'{location(field)} Keep dialogue[{i}] out of {field}.')
        speaker = _normal(line['speaker'])
        if ordinary and (re.search(r'[/+&、]|\band\b|(?:顾客|客人|店员|师傅|老板)[和与兼]', speaker)
                         or _positive(_ROLES, speaker)):
            raise ValueError(location(f'dialogue[{i}].speaker') + ' Assign one speaker per dialogue line.')
        if ordinary and any(re.search(r'(?:^|[\s。！？!?，,;；])' + re.escape(other) + r'\s*:', dialogue)
                            for other in speakers - {speaker} if other):
            raise ValueError(location(f'dialogue[{i}].text') + ' Keep roles and lines separate.')

    for i, shot in enumerate(shots):
        if ordinary and shot.get('speaker'):
            for index in shot.get('dialogue_indexes', []):
                if 1 <= index <= len(lines) and _normal(shot['speaker']) != _normal(lines[index - 1]['speaker']):
                    raise ValueError(location(f'storyboard[{i}].speaker') + ' Storyboard speaker conflicts with dialogue.')
    for field, text in texts.items():
        if _positive(_POST, text):
            raise ValueError(location(field) + ' Remove post-production instructions.')
        if ordinary and _positive(_ROLES, text):
            raise ValueError(location(field) + ' Keep roles and lines separate.')
        if ordinary and not warnings and _positive(_CAMERA, text):
            warnings.append(location(field) + ' Direct-to-camera speech; prefer dialogue between characters.')
    return warnings
