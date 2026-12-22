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
    r"(?:后期|片尾)(?:叠上|叠加|加上|添加|插入)|后期(?:配音|剪辑|加速|调色|转场|字幕|叠字|合成|配乐)|(?:叠加|打上|浮现|叠上|叠)(?:文字|店名|地址|电话|价格|文案|二维码)|"
    r"(?:屏幕|画面)(?:上)?(?:出现|显示)(?:字幕|文字|字卡)|(?:后期|剪辑时|画面上|屏幕上|片尾|右下角|左上角)(?:再|需|要|请|统一)?(?:加上?|添加|叠加?|贴上?|放上?|插入|打上?|配上?|合成|剪入|淡入|显示|出现)(?:.{0,12}(?:字幕|文字|字卡|贴纸|标志|水印|logo|音乐|配音|音效|地址|电话|二维码|店名|文案|片尾|转场))|"
    r"(?:后期|剪辑)(?:制作)?(?:指令|要求|说明|处理)[:：]|(?:叠加|叠|加上?|添加|打上|插入|烧录|配上)(?:中英双语|双语|动态|片尾|背景)?(?:字幕|字卡|水印|logo|片尾卡|背景音乐|转场特效|特效字幕|BGM)|"
    r"(?:字幕|字卡|水印|logo)(?:叠加|淡入|浮现|居中显示)|\b(?:add|insert|overlay|superimpose|burn in|fade in|display) (?:a |an |the )?(?:(?:on-screen|animated|brand|closing|opening|Chinese|English|shop|promotional|white|large|bold|title|price|store) )?(?:subtitles?|captions?|text|logo|watermark|end card|background music|voiceover|transition)\b|"
    r"\b(?:text|logo|subtitle|caption) overlay\b|\b(?:add|insert|overlay|edit).{0,25}\bin post(?:-production)?\b|"
    r"(?:tambah(?:kan)?|letakkan) (?:sari kata|teks|logo)|(?:字幕|テロップ|ロゴ)を(?:追加|挿入|入れ|重ね)|"
    r"(?:자막|로고)(?:을|를)?\s*(?:추가|삽입|넣)|(?:thêm|chèn) (?:phụ đề|chữ|logo)|(?:เพิ่ม|ใส่)(?:คําบรรยาย|ซับไตเติล|ข้อความ|โลโก้)|"
    r"(?:añad[ei]r?|agregar?|superpon(?:er|e)) (?:los |el |un )?(?:subtítulos|texto|logo)", re.I)

_CAMERA = re.compile(
    r"(?<!背面)(?<!正面)(?<!屏幕)(?:直视|看向|看着?|望向|面向|面对|对着?|正对|盯着|朝着?)(?:摄像机|镜头|摄像头)[^。！？;；\n]{0,10}(?:说(?!明书)|讲|开口|口播|念|介绍|喊|道[：:]|发言|解释|回答|问)|"
    r"\b(?:address(?:es|ing)? the camera|direct.to.camera (?:speech|dialogue|monologue))|"
    r"\b(?:speak|talk|address|say|deliver)(?:s|ing)? (?:.{0,18} )?(?:to|into|at) (?:the )?camera\b|"
    r"\b(?:look|stare|face)(?:s|ing)? (?:directly )?(?:at |into )?(?:the )?camera.{0,18}\b(?:say|speak|talk)\w*|"
    r"(?:bercakap|berbicara) (?:terus )?(?:ke arah|kepada|ke) kamera|カメラ(?:目線で|に向かって|を見て)(?:話|語|言)|"
    r"카메라를?\s*(?:보고|향해)\s*말|nói (?:thẳng |trực tiếp )?(?:vào|với) (?:máy quay|ống kính)|"
    r"พูด(?:ตรง)?(?:กับ|ใส่|หน้า|มอง)?กล้อง|habl(?:a|ar|ando) (?:directamente )?a (?:la )?cámara", re.I)

_NEGATIVE = re.compile(
    r"(?:禁止|避免|不得|不能|不要|无需|不许|切勿|不|别|勿|无|严禁|不可|\bno|never|avoid|without|do not|don['’]t|jangan|không|ห้าม|\bsin)\s*$", re.I)


def _normal(text):
    return unicodedata.normalize('NFKC', text).lower().strip()


def _positive(pattern, text):
    return any(not _NEGATIVE.search(text[:m.start()].rstrip()) for m in pattern.finditer(text))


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
    warning = f'Segment {number}: direct-to-camera speech; prefer dialogue between characters.'
    warnings = []
    speakers = {_normal(line['speaker']) for line in lines} if ordinary else set()
    for i, line in enumerate(lines, 1):
        if _quoted(prompt, _normal(line['text'])):
            raise ValueError(f'Segment {number}: keep dialogue[{i - 1}] out of prompt.')
        speaker = _normal(line['speaker'])
        if ordinary and (re.search(r'[/+&、]|\band\b|(?:顾客|客人|店员|师傅|老板)[和与兼]', speaker)
                         or _positive(_ROLES, speaker)
                         or any(re.search(r'(?:^|[\s。！？!?，,;；])' + re.escape(other) + r'\s*:',
                                          _normal(line['text'])) for other in speakers - {speaker} if other)):
            raise ValueError(f'Segment {number}: assign one speaker per dialogue line.')

    for shot in shots:
        if ordinary and shot.get('speaker'):
            for index in shot.get('dialogue_indexes', []):
                if 1 <= index <= len(lines) and _normal(shot['speaker']) != _normal(lines[index - 1]['speaker']):
                    raise ValueError(f'Segment {number}: storyboard speaker conflicts with dialogue.')
    for text in [prompt, *(_normal(s.get(k) or '') for s in shots for k in ('action', 'sound', 'framing'))]:
        if _positive(_POST, text):
            raise ValueError(f'Segment {number}: remove post-production instructions.')
        if ordinary and _positive(_ROLES, text):
            raise ValueError(f'Segment {number}: keep roles and lines separate.')
        if ordinary and not warnings and _positive(_CAMERA, text):
            warnings.append(warning)
    return warnings
