"""参考画像の部品（IP-Adapter）を、描く部品（_pipe）・直す部品（_inpaint）・描き重ねる部品（_img2img）・
画風の部品のどれから使っても、続けて描く・直す・描き重ねる・描き替えるが通るか。

偽の diffusers は、本物（0.43.0 の loaders/ip_adapter.py、auto_pipeline.py の from_pipe、unet_2d_condition.py）の作りを真似る。
- load_ip_adapter は、画像の読み手（image_encoder と feature_extractor）が付いていない pipeline にだけ読み手を読み、
  共有の UNet に寄せの部品を入れる。読み手が付いていればディスクから読み直さない
- unload_ip_adapter は、呼んだ pipeline の読み手と、共有の UNet の寄せの部品を外す
- from_pipe は、作った時点の部品（UNet と読み手）をそのまま写す。あとから読んだ読み手は写らない
- 読み手の無い pipeline に参考画像を渡すと AttributeError、UNet に寄せの部品が残ったまま参考画像なしで呼ぶと ValueError
"""
import contextlib
import itertools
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
PROMPT = "1girl, red scarf"


class Reader:
    """画像の読み手（CLIPVisionModelWithProjection）の代わり。読んだ回数を見るため、1 回読むごとに別の物を作る"""


class UNet:
    """描く・直す・描き重ねる部品が共有する UNet。寄せの部品が入っているかだけを持つ"""

    def __init__(self):
        self.encoder_hid_proj = None
        self.dtype = "bfloat16"
        self.config = types.SimpleNamespace(sample_size=128, encoder_hid_dim_type=None)


def check_call(pipe, ip_adapter_image):
    """本物の pipeline が参考画像の有無で落ちる所を、同じ例外で真似る"""
    on = pipe.unet.config.encoder_hid_dim_type == "ip_image_proj"
    if ip_adapter_image is not None:
        if pipe.image_encoder is None:
            # encode_image が next(self.image_encoder.parameters()) を呼ぶ
            raise AttributeError("'NoneType' object has no attribute 'parameters'")
        if not on:
            # prepare_ip_adapter_image_embeds が self.unet.encoder_hid_proj.image_projection_layers を見る
            raise AttributeError("'NoneType' object has no attribute 'image_projection_layers'")
    elif on:
        # UNet2DConditionModel.process_encoder_hidden_states（参考画像を渡したときだけ image_embeds が足される）
        raise ValueError("UNet2DConditionModel has the config param `encoder_hid_dim_type` set to 'ip_image_proj' "
                         "which requires the keyword argument `image_embeds` to be passed in `added_cond_kwargs`")


def give_ip_parts(cls, log, name):
    def load(self, *a, **k):
        if self.image_encoder is None:
            self.image_encoder = Reader()
            log.append(("reader-load", name))   # ディスクから読み手を読んだ
        if self.feature_extractor is None:
            self.feature_extractor = object()
        self.unet.encoder_hid_proj = "ip-proj"
        self.unet.config.encoder_hid_dim_type = "ip_image_proj"
        log.append(("ip-load", name, id(self)))

    def unload(self):
        self.image_encoder = None
        self.feature_extractor = None   # SDXL の部品には safety_checker が無いので、本物も外す
        self.unet.encoder_hid_proj = None
        self.unet.config.encoder_hid_dim_type = None
        log.append(("ip-unload", name, id(self)))
    cls.load_ip_adapter = load
    cls.unload_ip_adapter = unload
    cls.set_ip_adapter_scale = lambda self, s: None


def parts_of(p):
    return dict(unet=p.unet, vae=p.vae, scheduler=p.scheduler, image_encoder=p.image_encoder,
                feature_extractor=p.feature_extractor)


def derived(log, name, call):
    """from_pipe で作る部品の偽物。call は本物と同じ引数の名前を持つ __call__（参考画像を受けるかは名前で見られる）"""
    class Derived:
        def __init__(self, unet, vae=None, scheduler=None, image_encoder=None, feature_extractor=None, **kw):
            self.unet, self.vae, self.scheduler = unet, vae, scheduler
            self.image_encoder, self.feature_extractor = image_encoder, feature_extractor
            self.tokenizer = None

        @classmethod
        def from_pipe(cls, src, **kw):
            return cls(**parts_of(src), **kw)

        def _run(self, image, width, height, ip_adapter_image, callback_on_step_end):
            check_call(self, ip_adapter_image)
            log.append(("call", name, ip_adapter_image is not None))
            if callback_on_step_end:
                callback_on_step_end(self, 0, 0, {})
            return types.SimpleNamespace(images=[image.convert("RGB").resize((width or image.width, height or image.height))])
    Derived.__call__ = call
    Derived.__name__ = name
    give_ip_parts(Derived, log, name)
    return Derived


def inpaint_call(self, prompt=None, negative_prompt=None, image=None, mask_image=None, width=None, height=None,
                 num_inference_steps=None, guidance_scale=None, strength=None, generator=None, callback_on_step_end=None,
                 ip_adapter_image=None, guidance_rescale=None, clip_skip=None):
    return self._run(image, width, height, ip_adapter_image, callback_on_step_end)


def img2img_call(self, prompt=None, negative_prompt=None, image=None, width=None, height=None, num_inference_steps=None,
                 guidance_scale=None, strength=None, generator=None, callback_on_step_end=None, ip_adapter_image=None,
                 guidance_rescale=None, clip_skip=None):
    return self._run(image, width, height, ip_adapter_image, callback_on_step_end)


def controlnet_call(self, prompt=None, negative_prompt=None, image=None, control_image=None, strength=None,
                    num_inference_steps=None, guidance_scale=None, controlnet_conditioning_scale=None,
                    control_guidance_end=None, width=None, height=None, generator=None, callback_on_step_end=None,
                    ip_adapter_image=None):
    return self._run(image, width, height, ip_adapter_image, callback_on_step_end)


def fake_module(log):
    mod = fake_diffusers(log)
    pipe_cls = mod.StableDiffusionXLPipeline
    init, run = pipe_cls.__init__, pipe_cls._run

    def setup(self, *a, **k):
        init(self, *a, **k)
        self.unet = UNet()
        self.image_encoder = self.feature_extractor = None

    def checked(self, args):
        check_call(self, args.get("ip_adapter_image"))
        return run(self, args)
    pipe_cls.__init__ = setup
    pipe_cls._run = checked
    pipe_cls.components = property(parts_of)
    give_ip_parts(pipe_cls, log, "pipe")
    mod.AutoPipelineForInpainting = derived(log, "inpaint", inpaint_call)
    mod.AutoPipelineForImage2Image = derived(log, "img2img", img2img_call)
    mod.StableDiffusionXLControlNetImg2ImgPipeline = derived(log, "style", controlnet_call)
    mod.StableDiffusionXLControlNetUnionImg2ImgPipeline = mod.StableDiffusionXLControlNetImg2ImgPipeline
    mod.ControlNetUnionModel = type("ControlNetUnionModel", (), {})
    return mod


def readers(painter):
    """メモリに残っている画像の読み手の数（同じ物を指す写しは 1 つと数える）"""
    from atelier.ai import restyle
    held = [painter._pipe, painter._inpaint, getattr(painter, "_img2img", None), restyle._CACHE.get("pipe")]
    return len({id(p.image_encoder) for p in held if p is not None and getattr(p, "image_encoder", None) is not None})


class ReferenceOnBothPipelinesTest(unittest.TestCase):
    """参考画像付きの直しと描くを、どちらの順に続けても落ちず、毎回参考画像が模型に届く"""

    @contextlib.contextmanager
    def rig(self):
        """偽の diffusers と torch に替えた中で、steps を新しい描き手で流す play を渡す。
        多くの順を流す試験は 1 度だけ替えて中で流す（替え直すたびに、中で読んだ部品が外されて読み直しになり、遅い）"""
        from atelier.ai import restyle
        ref = Image.new("RGB", (64, 64), "red")
        canvas = Image.new("RGB", (256, 256), "white")
        mask = Image.new("L", (256, 256), 0)
        mask.paste(255, (96, 96, 160, 160))

        def play(steps, after_each=None):
            """steps は (やること, 参考画像を付けるか) の並び。やることは paint・fix・refine・style"""
            log = []
            sys.modules["diffusers"] = fake_module(log)
            restyle._CACHE.clear()
            restyle._CACHE["controlnet"] = object()   # 線を保つ部品は取りに行かない
            painter = engine.Painter(REPO, steps=4, guidance=5.0)
            for kind, with_ref in steps:
                r = ref if with_ref else None
                if kind == "fix":
                    painter.redraw(PROMPT, 7, canvas, mask, reference=r)
                elif kind == "paint":
                    painter.paint(PROMPT, 7, size=(832, 1216), reference=r)
                elif kind == "refine":
                    painter.refine(PROMPT, 7, canvas, strength=0.5)
                else:
                    restyle.restyle(painter, canvas, restyle.STYLES[0][0], seed=7)
                if after_each is not None:
                    after_each(painter, kind, with_ref, log)
            return log, painter
        try:
            with mock.patch.dict(sys.modules, {"torch": fake_torch()}), \
                    mock.patch.object(engine, "free_ram_gb", return_value=0.0), \
                    mock.patch.object(engine, "cpu_dtype", return_value="bfloat16"), \
                    mock.patch.object(restyle, "check", lambda *a, **k: dict(drift=0.0, line_kept=1.0, why="")), \
                    mock.patch.object(restyle, "WORK_SIDE", 48):
                yield play
        finally:
            restyle._CACHE.clear()

    def run_steps(self, steps, after_each=None):
        with self.rig() as play:
            return play(steps, after_each)

    def sent_reference(self, log):
        """模型を呼んだ順に、参考画像を渡したか"""
        out = []
        for x in log:
            if x[0] != "call":
                continue
            out.append(x[2] if isinstance(x[2], bool) else "ip_adapter_image" in x[2])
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
        """直す・描くを行き来しても、画像の読み手は 1 つだけ（読んだ方から外してから読み直す）"""
        log, painter = self.run_steps([("fix", True), ("paint", True), ("fix", True), ("paint", True)])
        self.assertEqual(self.sent_reference(log), [True, True, True, True])
        self.assertEqual(readers(painter), 1)

    def test_drop_reference_from_the_pipeline_that_holds_it(self):
        """参考画像付きで直したあと、参考画像なしで描くと、読んだ直す部品から外す（UNet に寄せを残さない）"""
        log, painter = self.run_steps([("fix", True), ("paint", False)])
        self.assertEqual(self.sent_reference(log), [True, False])
        self.assertIsNone(painter._inpaint.image_encoder)
        self.assertIn(("ip-unload", "inpaint", id(painter._inpaint)), log)
        self.assertFalse(painter._ref)

    def test_every_order_keeps_one_reader_and_does_not_fail(self):
        """描く・直す（それぞれ参考画像あり・なし）と描き重ねるを、長さ 3 までのどの順に続けても、
        落ちず、頼んだときだけ参考画像が模型に届き、画像の読み手はメモリに 1 つまで、参考画像を使わない間は 0 になる。
        描き重ねる（精度優先の工程）は参考画像を渡さないので、前の回の寄せの部品を UNet に残したまま呼ぶと本物は ValueError で止まる"""
        ops = [("paint", True), ("paint", False), ("fix", True), ("fix", False), ("refine", False)]
        bad = []

        def check(painter, kind, with_ref, log):
            calls = [x for x in log if x[0] == "call"]
            got = calls[-1][2] if isinstance(calls[-1][2], bool) else "ip_adapter_image" in calls[-1][2]
            on = painter._pipe.unet.config.encoder_hid_dim_type == "ip_image_proj"
            n = readers(painter)
            if got != with_ref:
                raise AssertionError(f"{kind}: 参考画像を{'渡していない' if with_ref else '渡した'}")
            if n > 1:
                raise AssertionError(f"{kind}: 画像の読み手がメモリに {n} つ")
            if painter._ref != on or (n == 1) != painter._ref:
                raise AssertionError(f"{kind}: 印 _ref={painter._ref}、UNet の寄せ={on}、読み手={n}")
        with self.rig() as play:
            for length in (1, 2, 3):
                for steps in itertools.product(ops, repeat=length):
                    try:
                        play(list(steps), check)
                    except Exception as e:   # noqa: BLE001  落ちた順を全部集めて 1 度に出す
                        bad.append(f"{' → '.join(k + ('+' if r else '-') for k, r in steps)}: {type(e).__name__}: {e}")
        self.assertEqual(bad, [], f"{len(bad)} 通りが崩れた:\n" + "\n".join(bad[:20]))

    def test_switching_pipelines_reads_the_reader_once(self):
        """参考画像を付けたまま描く・直すを行き来する間は、画像の読み手をディスクから読み直さない（読み手は今の部品に渡す）"""
        log, painter = self.run_steps([("paint", True), ("fix", True), ("paint", True), ("fix", True)])
        self.assertEqual(self.sent_reference(log), [True, True, True, True])
        self.assertEqual(sum(1 for x in log if x[0] == "reader-load"), 1)
        self.assertEqual(readers(painter), 1)

    def test_style_after_reference(self):
        """参考画像付きで描く・直したあとに画風を描き替える。画風の部品も UNet を共有するので、寄せの部品を外してから描き替える。
        外したあとで画風の部品を組むので、画風の部品に画像の読み手の写しが残らない"""
        for first in ("paint", "fix"):
            with self.subTest(first=first):
                seen = []
                log, painter = self.run_steps([(first, True), ("style", False), (first, True), ("style", False)],
                                              lambda p, kind, _r, _log: seen.append((kind, readers(p), p._ref)))
                self.assertEqual(self.sent_reference(log), [True, False, True, False])
                # 画風の部品（restyle._CACHE）も数える。描き替えたあとは読み手も印も残らない
                self.assertEqual(seen, [(first, 1, True), ("style", 0, False), (first, 1, True), ("style", 0, False)])


if __name__ == "__main__":
    unittest.main()
