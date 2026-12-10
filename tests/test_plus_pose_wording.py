"""Outside-tool test for prompt wording entering the existing Plus pose checker."""
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from atelier.ai.plus_pipeline import expect_right_or_left,inspect

class PlusPoseWording(TestCase):
    def test_explicit_single_raised_hand(self):
        for text,side in [
            ("portrait of an adult woman in a navy blouse, raise her right hand with open bare palm, relaxed left hand visibly at her side, gray studio backdrop","right"),
            ("Lift your left hand with the palm facing forward, keep the right at your side.","left"),
            ("Left hand raised and her right hand relaxed at her side.","left"),
            ("an illustration of a person with their right palm raised", "right"),
            ("Hold her left hand up and leave her right hand down.","left"),
            ("人物画。右手を上げて手のひらを見せる。左手は下ろす。","right"),
            ("左手を上げる人物。右手は下ろしたまま。","left"),
            ("Raise her right hand and leave her left hand down.","right"),
            ("右手を開いて上げる","right"),("raised right palm","right")]:
            with self.subTest(text=text):self.assertEqual(expect_right_or_left(text),side)
    def test_no_single_side_must_not_activate_the_pose_rule(self):
        for text in ["right hand on her hip, left hand on the handle","raised both hands",
                     "raise her right hand and raise the left hand",
                     "do not raise her right hand","not her right hand raised",
                     "without a raised right palm","without raising her left hand",
                     "no raised right palm","raise her right hand, both hands raised",
                     "raise her right and left hands","raise her right hand and her left hand",
                     "raise her right hand or her left hand","right hand or left hand raised",
                     "right hand and left hand raised","右手か左手を上げる","右手と左手を上げる",
                     "両手を上げる","左手を上げない",
                     "左手を上げる必要はない","右手を上げて左手も上げる",
                     "右手を上げる。両手は上げない。","両手を上げる。右手を上げる。"]:
            with self.subTest(text=text):self.assertIsNone(expect_right_or_left(text))
    def test_natural_prompt_reaches_the_existing_wrong_side_check(self):
        landmarks={"right_elbow":(270,305),"right_wrist":(275,480),
                   "left_elbow":(90,290),"left_wrist":(95,132)}
        with patch("atelier.qc.request_check.check",return_value={}),patch("atelier.ai.two_stage.keypoints",return_value=landmarks) as pose,patch("atelier.qc.hand_check.check",return_value={}):
            review=inspect(Image.new("RGB",(384,576)),"portrait, raise her right hand with open bare palm, lower the left hand")
        self.assertEqual(pose.call_count,1)
        self.assertEqual([q.kind for q in review.defects],["pose"])
        self.assertTrue(review.unknown) # a pose failure does not masquerade as an available hand checker
