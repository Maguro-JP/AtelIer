"""参考画像の部品（IP-Adapter）を、描く部品（_pipe）と直す部品（_inpaint）のどちらで読んでも、
参考画像付きの描く・直すが続けて通るか。

diffusers の load_ip_adapter は、画像の読み手（image_encoder と feature_extractor）を呼んだ pipeline にだけ登録する。
直す部品は from_pipe で作った時点の部品の写しなので、あとからもう一方で読んだ画像の読み手を持たない。
読んだかどうかの印だけを見て読み直さないと、読み手の無い側で ip_adapter_image を渡して落ちる。
偽の diffusers の pipeline はこの作りを真似て、読み手の無いまま参考画像を受けると本物と同じ AttributeError を出す。
"""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai import engine  # noqa: E402
from tests.test_drawbugs import fake_diffusers, fake_torch  # noqa: E402

REPO = "cagliostrolab/animagine-xl-4.0"   # SDXL（参考画像の部品と範囲の直しがある世代）


def no_encoder():
    # 本物は encode_image が next(self.image_encoder.parameters()) を呼ぶ。読み手が None だとこの例外になる
    raise AttributeError("'NoneType' object has no attribute 'parameters'")


def ip_parts(cls, log, name):
    """load_ip_adapter・unload_ip_adapter を、呼んだ pipeline にだけ読み手を付け外しする形にする"""
    def load(self, *a, **k):
        self.image_encoder = object()
        log.append(("ip-load", name, id(self)))

    def unload(self):
        self.image_encoder = None
        log.append(("ip-unload", name, id(self)))
    cls.load_ip_adapter = load
    cls.unload_ip_adapter = unload
    cls.set_ip_adapter_scale = lambda self, s: None
    cls.image_encoder = None


def fake_inpaint(log):
    """AutoPipelineForInpainting の偽物。from_pipe は作った時点の画像の読み手だけを写す（あとから読んだ物は写らない）"""
    class Inpaint:
        def __init__(self, src):
            self.image_encoder = getattr(src, "image_encoder", None)
            self.tokenizer = None
            self.vae = None

        def __call__(self, prompt=None, negative_prompt=None, image=None, mask_image=None, width=None, height=None,
                     num_inference_steps=None, guidance_scale=None, strength=None, generator=None,
                     callback_on_step_end=None, ip_adapter_image=None, guidance_rescale=None, clip_skip=None):
            if ip_adapter_image is not None and self.image_encoder is None:
                no_encoder()
            log.append(("call", "inpaint", ip_adapter_image is not None))
            if callback_on_step_end:
                callback_on_step_end(self, 0, 0, {})
            return types.SimpleNamespace(images=[image.copy()])
    ip_parts(Inpaint, log, "inpaint")
    return types.SimpleNamespace(from_pipe=lambda p: Inpaint(p))


class ReferenceOnBothPipelinesTest(unittest.TestCase):
    """参考画像付きの直しと描くを、どちらの順に続けても落ちず、毎回参考画像が模型に届く"""

    def run_steps(self, steps):
        log = []
        mod = fake_diffusers(log)
        pipe_cls = mod.StableDiffusionXLPipeline
        ip_parts(pipe_cls, log, "pipe")
        run = pipe_cls._run

        def checked(self, args):
            if args.get("ip_adapter_image") is not None and self.image_encoder is None:
                no_encoder()
            return run(self, args)
        pipe_cls._run = checked
        mod.AutoPipelineForInpainting = fake_inpaint(log)
        ref = Image.new("RGB", (64, 64), "red")
        canvas = Image.new("RGB", (256, 256), "white")
        mask = Image.new("L", (256, 256), 0)
        mask.paste(255, (96, 96, 160, 160))
        with mock.patch.dict(sys.modules, {"diffusers": mod, "torch": fake_torch()}), \
                mock.patch.object(engine, "free_ram_gb", return_value=0.0), \
                mock.patch.object(engine, "cpu_dtype", return_value="bfloat16"):
            painter = engine.Painter(REPO, steps=4, guidance=5.0)
            for kind, with_ref in steps:
                r = ref if with_ref else None
                if kind == "fix":
                    painter.redraw("1girl, red scarf", 7, canvas, mask, reference=r)
                else:
                    painter.paint("1girl, red scarf", 7, size=(832, 1216), reference=r)
        return log, painter

    def sent_reference(self, log):
        """模型を呼んだ順に、参考画像を渡したか"""
        out = []
        for x in log:
            if x[0] != "call":
                continue
            out.append(x[2] if x[1] == "inpaint" else "ip_adapter_image" in x[2])
        return out

    def test_fix_then_paint_with_reference(self):
        """参考画像付きで赤ペンの直しをしてから、同じ参考画像で描く"""
        log, painter = self.run_steps([("fix", True), ("paint", True)])
        self.assertEqual(self.sent_reference(log), [True, True])
        self.assertIsNotNone(painter._pipe.image_encoder)   # 描く部品にも画像の読み手を読んでから渡した

    def test_paint_then_fix_with_reference(self):
        """参考画像なしで直す部品を作り、参考画像で描いてから、参考画像付きで直す（逆の順）"""
        log, painter = self.run_steps([("fix", False), ("paint", True), ("fix", True)])
        self.assertEqual(self.sent_reference(log), [False, True, True])
        self.assertIsNotNone(painter._inpaint.image_encoder)

    def test_back_and_forth_keeps_one_reader(self):
        """直す・描くを行き来しても、画像の読み手を持つ pipeline は 1 つだけ（読んだ方から外してから読み直す）"""
        log, painter = self.run_steps([("fix", True), ("paint", True), ("fix", True), ("paint", True)])
        self.assertEqual(self.sent_reference(log), [True, True, True, True])
        held = [p for p in (painter._pipe, painter._inpaint) if p.image_encoder is not None]
        self.assertEqual(len(held), 1)

    def test_drop_reference_from_the_pipeline_that_holds_it(self):
        """参考画像付きで直したあと、参考画像なしで描くと、読んだ直す部品から外す（UNet に寄せを残さない）"""
        log, painter = self.run_steps([("fix", True), ("paint", False)])
        self.assertEqual(self.sent_reference(log), [True, False])
        self.assertIsNone(painter._inpaint.image_encoder)
        self.assertIn(("ip-unload", "inpaint", id(painter._inpaint)), log)
        self.assertFalse(painter._ref)


if __name__ == "__main__":
    unittest.main()
