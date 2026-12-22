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
