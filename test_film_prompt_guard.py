import unittest

from film_prompt_guard import validate_segment


CASES = [
    ["同一演员分饰两角","后期叠加店名","店员直视镜头说话","您想试一下吗？"],
    ["One actor plays both roles","Add subtitles in post","He speaks directly to the camera","Will you try this?"],
    ["Seorang pelakon membawa dua watak","Tambah sari kata","Bercakap terus ke kamera","Mahu cuba ini?"],
    ["一人二役","字幕を追加","カメラ目線で話す","試してみませんか？"],
    ["1인 2역","자막을 추가","카메라를 보고 말한다","한번 해 보시겠어요?"],
    ["Một người đóng hai vai","Chèn phụ đề","Nói thẳng vào máy quay","Bạn muốn thử không?"],
    ["คนเดียวเล่นสองบท","เพิ่มคำบรรยาย","พูดกับกล้อง","ลองดูไหม"],
    ["Un actor interpreta dos papeles","Añadir subtítulos","Habla directamente a cámara","¿Quiere probarlo?"],
]


EFFECTS = [
    ["淡入 LA REINE","右下角叠图","文字淡入","切到片尾卡","不要淡入 LA REINE，禁止叠图。"],
    ["Fade in LA REINE","Overlay an image","Text fades in","Cut to end card","Do not fade in LA REINE. No image overlay."],
    ["Logo muncul perlahan","Tindihkan gambar","Teks pudar masuk","Paparkan kad penutup","Jangan tambah sari kata"],
    ["ロゴをフェードイン","画像を重ねる","文字がフェードイン","エンドカードを表示","字幕を追加しない"],
    ["로고 페이드인","이미지 오버레이","텍스트 페이드 인","엔드 카드 삽입","자막을 추가하지 마세요"],
    ["Logo hiện dần","Chèn ảnh","Văn bản hiện dần","Thêm thẻ kết thúc","Không thêm phụ đề"],
    ["โลโก้เฟดเข้า","ซ้อนภาพ","ข้อความค่อยๆปรากฏ","ใส่การ์ดปิดท้าย","ห้ามเพิ่มคำบรรยาย"],
    ["Logo aparece gradualmente","Superponer una imagen","Texto aparece poco a poco","Insertar tarjeta final","No añadir subtítulos"],
]


class FilmPromptGuardTests(unittest.TestCase):
    def setUp(self):
        self.args = dict(film_segment_number=2, prompt='', dialogue=[
            dict(speaker='顾客', text='好。'), dict(speaker='和子', text='OK!')],
            storyboard=[dict(action='叠好', dialogue_indexes=[1, 2])])

    def test_languages(self):
        for roles, post, camera, line in CASES:
            with self.subTest(line=line):
                self.args['dialogue'][0]['text'] = line
                with self.assertRaises(ValueError):
                    validate_segment(dict(self.args, prompt=roles))
                self.assertEqual(validate_segment(dict(self.args, prompt=roles), False), [])
                for ordinary in (True, False):
                    for prompt in (post, '“' + line.upper() + '”'):
                        with self.assertRaises(ValueError):
                            validate_segment(dict(self.args, prompt=prompt), ordinary)
                warnings = validate_segment(dict(self.args, prompt=camera))
                self.assertEqual(len(warnings), 1)
                self.assertIn('2', warnings[0])
                self.assertEqual(validate_segment(dict(self.args, prompt=camera), False), [])

    def test_effects_and_diagnostics(self):
        for *effects, negative in EFFECTS:
            self.assertEqual(validate_segment(dict(self.args, prompt=negative)), [], negative)
            for text in effects:
                with self.subTest(text=text):
                    self.args['storyboard'] = [{}, dict(action=text)]
                    for ordinary in (True, False):
                        with self.assertRaisesRegex(ValueError, r'Segment 2, shot 2 .*storyboard\[1\]\.action.*先改一次'):
                            validate_segment(self.args, ordinary)
                    self.args['storyboard'] = []
        for text in ["画面右上角浮现“LA REINE”","片尾卡停留2秒","不要叠图，然后文字淡入","叠一张图片","手機背面朝鏡頭，文字淡入","画面叠加 LA REINE","片尾卡后期处理","右下角：LA REINE","结尾叠 LA REINE","后期制作片尾卡","叠加一张照片"]:
            with self.assertRaisesRegex(ValueError, 'Segment 2 .*prompt.*先改一次', msg=text):
                validate_segment(dict(self.args, prompt=text))

    def test_post_graphics_not_physical_actions(self):
        for text in ('结尾画面叠加一张门店照片', '叠加门店照片', '叠加两张产品图', '浮现一行字：欢迎光临',
                     '疊加２張產品圖', '浮現一行字：歡迎光臨'):
            for ordinary in (True, False):
                with self.assertRaisesRegex(ValueError, 'post-production', msg=text):
                    validate_segment(dict(self.args, prompt=text), ordinary)
                with self.assertRaisesRegex(ValueError, 'storyboard', msg=text):
                    validate_segment(dict(self.args, storyboard=[dict(action=text)]), ordinary)
        for text in ('照片放上柜子', '把门店照片放上柜子', '椅子叠上', '雾气淡入', '不要叠加两张产品图'):
            self.assertEqual(validate_segment(dict(self.args, prompt=text)), [], text)

    def test_repeated_dialogue(self):
        for _, _, _, line in CASES:
            self.args['dialogue'][0]['text'] = line
            self.args['storyboard'] = [dict(sound='“' + line + '”')]
            with self.assertRaisesRegex(ValueError, r'shot 1 .*storyboard\[0\]\.sound.*先改一次.*dialogue\[0\]'):
                validate_segment(self.args)

    def test_traditional_camera(self):
        self.args['storyboard'] = [dict(framing='看鏡頭說明服務')]
        warnings = validate_segment(self.args)
        self.assertEqual(len(warnings), 1)
        self.assertIn('shot 1 (storyboard[0].framing)', warnings[0])
        self.assertEqual(validate_segment(self.args, False), [])
        for prompt in ['手機背面朝鏡頭，顧客說話。', '不要看鏡頭說話', '请勿在右下角放手机。', '不要后期叠图', '不要在右下角叠图', '先把衣服叠好。']:
            self.assertEqual(validate_segment(dict(self.args, storyboard=[], prompt=prompt)), [])

    def test_boundaries(self):
        for prompt in [
            "店员把毛巾叠好，手机背面朝镜头，顾客说话。",
            "手机背面朝镜头。",
            "顾客和店员交谈，分别回答问题。",
            "不要一人分饰两角，禁止串台词，不要添加字幕。",
            "No text overlay. Do not add subtitles. Never speak to camera.",
            "The back of the phone faces the camera.",
            "店员拿起说明书。",
            "顾客问能否试穿，店员点头。",
        ]:
            self.assertEqual(validate_segment(dict(self.args, prompt=prompt)), [], prompt)
        for prompt in ["一人多角","一人饰两角","店员说顾客的台词","互换台词","Swap their lines","The customer reads the clerk’s line."]:
            with self.assertRaises(ValueError, msg=prompt):
                validate_segment(dict(self.args, prompt=prompt))
        self.args['dialogue'][0]['text'] = '我能试一下吗？'
        with self.assertRaises(ValueError):
            validate_segment(dict(self.args, prompt='她问：“我能 试一下吗!”'))

    def test_speaker_labels(self):
        self.args['dialogue'][0]['text'] = '好！明天10:30见。'
        self.assertEqual(validate_segment(self.args), [])
        self.args['dialogue'][0]['text'] = '好！和子：明天见。'
        with self.assertRaises(ValueError):
            validate_segment(self.args)
        self.assertEqual(validate_segment(self.args, False), [])

    def test_storyboard(self):
        shot = self.args['storyboard'][0]
        shot.update(action='看着镜头说话', sound='直视镜头说话')
        self.assertEqual(len(validate_segment(self.args)), 1)
        shot.update(speaker='和子')
        with self.assertRaises(ValueError):
            validate_segment(self.args)
        shot.update(dialogue_indexes=[2], action='顾客点头', sound='环境声')
        self.assertEqual(validate_segment(self.args), [])
        shot.update(action='后期配音')
        with self.assertRaises(ValueError):
            validate_segment(self.args, False)


if __name__ == '__main__':
    unittest.main()
