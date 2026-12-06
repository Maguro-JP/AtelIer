"""意図の語が場所を書いた語に掛かるときだけ場所の様子として構図を足さず、ほかの語に掛かるときは前（567327d）と同じく足すことを見る。

場所かどうかを語の後ろの助詞（で・の中・へ・に立…）だけで決めると、人や物や出来事に付いた意図（迫力のある騎士で剣を構えている、
迫力のあるドラゴンに立ち向かう少年、迫力のある爆発の中で、a knight on a powerful horse）まで場所と読み、前は足していた構図を
落とした（前に伝わっていた意図が伝わらない改悪）。逆に、場所の語を「の」でつないだ形（静かな図書館の少女）や場所の語だけの頼み
（静かな図書館）は助詞が無いので場所と読めず、場所の様子から構図を足したままだった。場所かどうかは語そのもので決める。
"""
import unittest

from atelier.ai import composition

# 場所ではない名詞（頼みの表 atelier/words/japanese_terms.py の 2 字以上の名詞のうち、場所と表情を除いた物）。
# 意図がこれに掛かるときは、後ろに「で」「に立ち向かう」「へ」「の中で」が付いても、前と同じく構図を足す。
# ステージ（舞台か出し物か決まらない）、宇宙、星空も場所の語の一覧に置かず、前と同じく足す
NOT_PLACE = (
    "女性", "少女", "男性", "少年", "老人", "騎士", "女騎士", "メイド", "猫耳", "狐耳", "エルフ", "ビキニ", "水着", "競泳水着",
    "スクール水着", "ワンピース水着", "制服", "セーラー服", "ドレス", "着物", "浴衣", "パーカー", "スカート", "ジーンズ", "ジャケット",
    "コート", "マフラー", "セーター", "シャツ", "ブラウス", "ブーツ", "リボン", "ネクタイ", "手袋", "スーツ", "白衣", "エプロン",
    "ショートパンツ", "ミニスカート", "ロングスカート", "マント", "ピアス", "ネックレス", "サングラス", "眼鏡", "メガネ", "帽子", "長髪",
    "ロングヘア", "ショートヘア", "ポニーテール", "ツインテール", "ボブ", "ピース", "カップ", "スマホ", "バッグ", "料理", "ウインク",
    "正面", "背中", "全身", "上半身", "夕日", "魔女", "天使", "悪魔", "吸血鬼", "忍者", "巫女", "アイドル", "看護師", "警察官", "海賊",
    "魔法少女", "メカ", "ロボット", "尻尾", "雨傘", "ヘッドホン", "ギター", "カメラ", "星空", "宇宙", "紅茶", "コーヒー", "ケーキ",
    "パン", "アイス", "ピアノ", "バイオリン", "金魚", "電車", "自転車", "ベッド", "椅子", "放課後", "ベンチ", "ステージ", "紅葉",
    "向日葵", "薔薇", "バラ", "真剣", "ジャンプ", "子猫", "ドラゴン", "妖精", "人魚", "獣耳", "王女", "王子", "王様", "女王",
    "シスター", "探偵", "学生", "先生", "医者", "兵士", "冒険者", "カチューシャ", "ヘアピン", "サンダル", "ニーソ", "タイツ",
    "ワンピース", "ローブ", "フード", "和服", "ゴスロリ", "チャイナドレス", "体操服", "パジャマ", "赤髪", "茶髪", "金髪", "黒髪",
    "オッドアイ", "八重歯", "大剣", "衣装", "怪獣")
NOT_PLACE_TAIL = ("で", "で剣を構えている", "に立ち向かう少年", "へ挑む少年", "の中で")

# 場所の語（同じ表の場所の語）。意図がこれに掛かるときは、「で」「の」「に立つ」が後ろに付いても、語だけでも構図を足さない
PLACE = ("砂浜", "浜辺", "海辺", "ビーチ", "プール", "教室", "部屋", "図書館", "カフェ", "公園", "神社", "屋上", "室内", "屋外", "砂漠",
         "草原", "水中", "窓際", "屋根", "川辺", "病院", "廊下", "階段", "台所", "ホーム", "商店街", "工場", "学校", "遊園地", "水族館",
         "教会", "廃墟", "森", "城", "海", "街")
PLACE_TAIL = ("", "で", "の少女", "に立つ少女", "で本を読む少女", "の中で眠る少女")

# 出来事・天気・気配の語と、絵の語を後ろに持つ合成語。表の外の語でも場所ではないので、前と同じく足す
COMPOUND = {"迫力のある戦闘シーンで": "from below", "躍動感のあるダンスシーンで": "diagonal composition",
            "迫力のあるアクションシーンで": "from below", "静かな雪景色の中で": "horizontal composition",
            "迫力のあるパンチで": "from below", "迫力のあるキックで": "from below", "迫力のあるカーチェイスで": "from below",
            "緊張感のある追跡で": "dutch angle", "緊張感のある対峙で": "dutch angle", "迫力のある剣戟で": "from below",
            "躍動感のあるスポーツで": "diagonal composition", "迫力のある爆発の中で": "from below",
            "迫力のある嵐の中で": "from below", "不穏な気配の中で": "dutch angle",
            "静かな雨の中で佇む少女": "horizontal composition", "迫力のあるドラゴンに立ち向かう少年": "from below",
            "躍動感のある衣装で踊る少女": "diagonal composition"}

# 場所の後ろに「の」で絵の語が続く形と、「に」の後ろが絵を作る語の形は、絵の様子を書いた頼みとして前と同じく足す。
# 場所の字で終わる名前（中村さん）は人なので場所とみない
PICTURE = {"静かな図書館の風景": "horizontal composition", "穏やかな海辺の雰囲気": "horizontal composition",
           "雄大な山の絵": "wide shot", "静かにまとめて": "horizontal composition", "穏やかに整えて": "horizontal composition",
           "静かに演出して": "horizontal composition", "静かに雪景色を描いて": "horizontal composition",
           "穏やかな中村さん": "horizontal composition"}

# 英語も同じ。前置詞の後ろでも、形容詞が掛かる名詞（名詞の並びの最後の語）が場所の語でなければ前と同じく足す
EN_KEEP = {"a knight on a powerful horse": "from below", "a girl on a majestic dragon": "wide shot",
           "a dancer in a dynamic costume": "diagonal composition", "a girl in quiet rain": "horizontal composition",
           "a knight in a powerful storm": "from below", "a dancer in a dynamic routine": "diagonal composition",
           "a quiet library scene": "horizontal composition", "a girl quiet at home": "horizontal composition",
           "a dynamic street dancer": "diagonal composition"}
EN_PLACE = ("a girl reading in a quiet library", "a quiet library", "a girl in a quiet coffee shop",
            "a peaceful seaside town", "a girl walking on a quiet street", "a quiet little library",
            "a girl in a quiet library reading books")


class TestCompositionPlaceWords(unittest.TestCase):
    def _added(self, text, want):
        out, note = composition.add(text, "1girl", tags=True)
        self.assertIn(want, out, text)
        self.assertIn("を足しました: ", note, text)

    def test_intent_on_person_or_thing_is_added(self):
        for word in NOT_PLACE:
            for tail in NOT_PLACE_TAIL:
                self._added("迫力のある" + word + tail, "from below")

    def test_intent_on_place_is_not_added(self):
        for word in PLACE:
            for tail in PLACE_TAIL:
                for intent in ("静かな", "迫力のある"):
                    text = intent + word + tail
                    self.assertEqual(composition.add(text, "1girl", tags=True), ("1girl", ""), text)

    def test_event_weather_and_picture_compounds_are_added(self):
        for text, want in {**COMPOUND, **PICTURE}.items():
            self._added(text, want)

    def test_english(self):
        for text, want in EN_KEEP.items():
            self._added(text, want)
        for text in EN_PLACE:
            self.assertEqual(composition.add(text, "1girl", tags=True), ("1girl", ""), text)


if __name__ == "__main__":
    unittest.main()
