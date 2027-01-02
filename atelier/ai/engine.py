"""頼みの言葉を絵にする本体。日本語は言葉の模型で描く言葉に直し、絵の模型で 1 枚描く。

止める仕組みも検品も持たない。描いた絵の良し悪しは人が決める。
"""
from __future__ import annotations

import math
import os
import re
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
from atelier.files.paths import HUB  # noqa: E402
from atelier.ai import progress_watch  # noqa: E402
IMAGE_MODEL = os.environ.get("ATELIER_IMAGE_MODEL", "Laxhar/noobai-XL-Vpred-1.0")
# ラフ（線の下描き）の形に沿って描かせる部品。元の絵を描き直す img2img では、ラフの線がそのまま残って絵にならなかった
SKETCH_ADAPTER = "TencentARC/t2i-adapter-sketch-sdxl-1.0"
SKETCH_FILES = dict(allow_patterns=["*.json", "*.fp16.safetensors"])
# 模型の世代ごとのラフの部品（repo、取るファイル、variant）。古い世代（SD1.5）は別の部品が要る
SKETCH = {"sdxl": (SKETCH_ADAPTER, SKETCH_FILES, "fp16"),
          "sd15": ("TencentARC/t2iadapter_sketch_sd15v2", dict(allow_patterns=["*.json", "*.bin"]), None)}

# 参考画像の絵柄や雰囲気を借りる部品（IP-Adapter）。(repo, 部品の置き場, 重み, 絵を読む部品の置き場)。
# 絵を読む部品（ViT-H）は SDXL と SD1.5 で同じ物を使い、取るのは 1 回で済ませる
REFERENCE = {"sdxl": ("h94/IP-Adapter", "sdxl_models", "ip-adapter_sdxl_vit-h.safetensors", "models/image_encoder"),
             "sd15": ("h94/IP-Adapter", "models", "ip-adapter_sd15.safetensors", "models/image_encoder")}
REFERENCE_GB = {"sdxl": 3.2, "sd15": 2.6}


def total_ram_gb() -> float:
    """機械のメモリの合計（GB）。分からなければ 0"""
    try:
        if os.name == "nt":
            import ctypes

            class Mem(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = Mem()
            m.dwLength = ctypes.sizeof(Mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 1e9
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except Exception:
        return 0.0


def free_ram_gb() -> float:
    """今すぐ使えるメモリ（GB）。分からなければ 0（0 のときは足りるものとして扱う）"""
    assumed = os.environ.get("ATELIER_ASSUME_FREE_RAM_GB")   # 試験の一式で、並べて流す機械の空きに結果を左右させないため
    if assumed:
        try:
            return float(assumed)
        except ValueError:
            pass
    try:
        if os.name == "nt":
            import ctypes

            class Mem(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = Mem()
            m.dwLength = ctypes.sizeof(Mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullAvailPhys / 1e9
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024 / 1e9
    except Exception:
        pass
    try:   # /proc/meminfo の無い OS（macOS）。測れないと、予算も描いている間の見張りも働かない
        import psutil
        return psutil.virtual_memory().available / 1e9
    except Exception:
        return 0.0


def is_oom(e: BaseException) -> bool:
    """メモリ不足の例外か（torch の OutOfMemoryError、CUDA の out of memory、CPU の確保の失敗、MemoryError）"""
    if isinstance(e, MemoryError):
        return True
    low = f"{type(e).__name__} {e}".lower()
    return any(k in low for k in ("outofmemory", "out of memory", "not enough memory", "defaultcpuallocator",
                                  "cublas_status_alloc_failed", "cudnn_status_alloc_failed"))


def release_memory():
    """捨てた模型のメモリを返す（gc と、CUDA の溜めを空ける）。torch を読んでいなければ torch も読まない"""
    import gc
    import sys
    gc.collect()
    torch = sys.modules.get("torch")
    try:
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:   # noqa: BLE001  返せなくても描く邪魔はしない
        pass
    # 降ろした模型の分を OS に返す。Actions の測りで、模型を降ろしたあとも RAM が 11GB から戻らず、
    # 次の模型を読む予算が足りなくなった（glibc は解放した山を手元に持ったままにする）
    try:
        if sys.platform.startswith("linux"):
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:   # noqa: BLE001
        pass


BIG_NOTE = ("メモリの見積もりを大きく超える模型なので、層ごとに出し入れする退避の形（GPU は使う層だけ、"
            "入らない重みはディスク）で読みます。かなり遅くなります（1 枚に数十分かかることがあります）")
DISK_NOTE = "まだメモリが足りないので、重みをディスクへ退避し、層ごとに読み込んで描きます。とても遅くなります"
LOW_MEMORY_NOTE = "メモリが足りないので、メモリを使わない設定（部品の出し入れ、注意の分割、小さめの大きさ）に切り替えて描きます"


MEMORY_WAIT_S = 120.0   # 空きが増えないまま待つ秒（増えたら数え直す）。増えなくなってから過ぎたら一時停止にして途中を残す


class MemoryPaused(MemoryError):
    """メモリが足りず、空くのを待っても空かなかった。止めて捨てずに一時停止にする印（MemoryError の仲間なので前の受け手も受ける）"""


def memory_retry(painter, run, say=None):
    """run() を動かし、メモリ不足で落ちたら、読んだ模型を降ろしてメモリを返し、少ないメモリの設定で 1 回だけやり直す。
    描いている途中にアプリが落ちる報告があり、原因の候補の 1 つがメモリ不足だった（確かめていない）。メモリを使い切ったまま描き続けると、
    Windows では torch の中で落ち、例外として捕まえられないことがある。例外で返ってきた分は、ここで捕まえて軽い設定に替える。
    それでも足りなければ模型を降ろして空くのを待ち、空かなければ MemoryPaused（一時停止。途中は呼び手が残す）で返す"""
    try:
        return run()
    except Exception as e:   # MemoryError も Exception の仲間
        if not is_oom(e):
            raise
    # except を抜けてから降ろす（例外が抱える途中の値、大きなテンソルを先に手放す）
    (say or (lambda m: None))(LOW_MEMORY_NOTE)
    if hasattr(painter, "unload"):
        painter.unload()
    release_memory()
    try:
        painter.low_memory = True
    except AttributeError:
        pass
    try:
        return run()
    except Exception as e:
        if not is_oom(e):
            raise
    # 2 回目も足りなければ断らず、重みをディスクへ退避して層ごとに読む形で、もう一度描く
    (say or (lambda m: None))(DISK_NOTE)
    if hasattr(painter, "unload"):
        painter.unload()
    release_memory()
    offload0 = getattr(painter, "offload", None)
    try:
        painter.offload = "disk"
    except AttributeError:
        pass
    try:
        return _disk_rest(painter, run, say)
    finally:
        # ディスクへの退避はこの 1 回の頼みだけにする。前は一度足りなくなると、そのあと読み直すたびに（模型を替える・
        # 降ろしたあと）ずっとディスクから層ごとに読む、とても遅い形のままになった。次に読むときは予算から決め直す
        if offload0 is not None and getattr(painter, "offload", None) == "disk":
            try:
                painter.offload = offload0
            except AttributeError:
                pass


def _disk_rest(painter, run, say=None):
    """memory_retry の続き。ディスクへ退避した形で描き、それでも足りなければ空くのを待って描く"""
    try:
        return run()
    except Exception as e:
        if not is_oom(e):
            raise
    # それでも足りなければ、模型を降ろしてメモリが空くのを待ち、空いたらもう一度描く。空かなければ一時停止にする
    # （前はここで諦めて捨てた。工程に分けて描く・一括生成は MemoryPaused を受けて途中を残し、「再開」で続ける）
    if hasattr(painter, "unload"):
        painter.unload()
    release_memory()
    from atelier.files import pause_keep as pausekeep
    (say or (lambda m: None))("メモリが空くのを待っています（模型を降ろしました）")
    if pausekeep.wait_memory(float(getattr(painter, "need_gb", 0) or 4.0), wait_s=MEMORY_WAIT_S,
                             stopped=lambda: STOP.is_set() or getattr(painter, "stop", False) is True):
        try:
            return run()
        except Exception as e:
            if not is_oom(e):
                raise
    raise MemoryPaused("メモリが足りず、模型を降ろして待っても空きませんでした。一時停止して途中を保存しました。"
                       "ほかのアプリを閉じてから「再開」を押すと続きから描きます")


def low_memory_size(size, family: str = "sdxl"):
    """少ないメモリの設定で描く大きさ。画素の数をおよそ半分にし、64 の倍数にそろえる"""
    w, h = size
    k = 0.7
    return max(512, int(w * k) // 64 * 64), max(512, int(h * k) // 64 * 64)


_BF16_FAST: bool | None = None


_BF16_PROBE = """
import time, torch
took = {}
with torch.no_grad():
    for dt in (torch.float32, torch.bfloat16):
        a, w = torch.randn(512, 1024, dtype=dt), torch.nn.Linear(1024, 1024, dtype=dt)
        w(a)
        t = time.perf_counter()
        for _ in range(4):
            w(a)
        took[dt] = time.perf_counter() - t
print("fast" if took[torch.bfloat16] < took[torch.float32] else "slow")
"""


def bf16_fast() -> bool:
    """この CPU で bfloat16 の計算が float32 より速いか（1 回だけ測って覚える。約 0.2 秒）。
    bf16 の命令（AVX512_BF16、AMX）がある CPU では bf16 が数倍速く、無い CPU では命令をまねるので 4〜8 倍遅い。
    同じ Actions の構図の段が、機械によって 6 分と 70 分以上に分かれた原因がこれだった。
    測るのは別の処理で行う。CPU によっては bf16 の計算そのものが使えない命令（0xc000001d）で落ち、
    アプリごと消えて描けなかった。別の処理が落ちたら「遅い」とみなし、bf16 を使わない"""
    global _BF16_FAST
    if _BF16_FAST is None:
        import subprocess
        import sys
        try:
            r = subprocess.run([sys.executable, "-E", "-s", "-c", "import sys; sys.path[:0] = " + repr(sys.path) + "\n" + _BF16_PROBE],
                               capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _BF16_FAST = r.returncode == 0 and r.stdout.strip().endswith("fast")
        except (OSError, subprocess.SubprocessError):
            _BF16_FAST = False
    return _BF16_FAST


def cpu_dtype(gb_half: float):
    """CPU で模型を読む型。gb_half は 16 ビットで読んだときの大きさ（GB）。
    bf16 が速い CPU は bf16。遅い CPU は、メモリに入れば float32（2 倍の大きさと、描く途中の分）、入らなければ bf16（遅いが動く）"""
    import torch
    if bf16_fast():
        return torch.bfloat16
    if total_ram_gb() >= gb_half * 2 * 1.3:
        return torch.float32
    return torch.bfloat16   # 読むのは bf16。入るなら読んだあとに本体だけ float32 に替える（cpu_upcast）


DENOISER_SHARE = 0.75   # 模型の重みのうち、歩ごとに回す本体（UNet、transformer）の割合（SDXL は 5.1GB / 6.9GB）


def cpu_upcast_fits(gb_half: float) -> bool:
    """bf16 の命令の無い CPU で、本体と VAE だけを float32 にして RAM に入るか。
    Actions の 16GB の機械で、命令の無い CPU に当たった回だけ SDXL の 1 歩が 9 秒から約 36 分になった（同じコミットの 2 つの機械で確かめた）。
    bf16 の畳み込みを命令なしでまねると数百倍遅い。全部を float32 にすると 16GB に入らないので、歩ごとに回す所だけを float32 にする"""
    return total_ram_gb() >= gb_half * (DENOISER_SHARE * 2 + (1 - DENOISER_SHARE)) * 1.2


def _to_dtype(x, dtype):
    import torch
    if isinstance(x, torch.Tensor):
        return x.to(dtype) if x.is_floating_point() and x.dtype != dtype else x
    if isinstance(x, dict):
        return {k: _to_dtype(v, dtype) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(_to_dtype(v, dtype) for v in x)
    return x


def cpu_upcast(pipe, say=None) -> bool:
    """bf16 で読んだ模型を、bf16 の遅い CPU では本体（unet、transformer）と VAE だけ float32 に替える。
    文字の部品は 1 回しか回らないので bf16 のまま（RAM を節約）。本体に入る bf16 の値は、入口で float32 にそろえる。
    替えたら True。.to は重みを 1 つずつ替えるので、模型の 2 倍の山にはならない"""
    import torch
    if torch.cuda.is_available() or bf16_fast():
        return False
    changed = False
    for name in ("unet", "transformer", "vae"):
        part = getattr(pipe, name, None)
        first = next(iter(part.parameters()), None) if isinstance(part, torch.nn.Module) else None
        if first is None or first.dtype != torch.bfloat16:
            continue
        part.to(torch.float32)
        part.register_forward_pre_hook(lambda m, a, kw: (_to_dtype(a, torch.float32), _to_dtype(kw, torch.float32)),
                                       with_kwargs=True)
        changed = True
        if name == "vae":
            # VAE の encode/decode は forward を通らず encoder/decoder を直接呼ぶので、
            # VAE 本体の入口だけでは bf16 の絵がそのまま入って型が合わず落ちる
            # （Actions のアタリで RuntimeError: Input type (BFloat16) and bias type (float)）。
            # 入口の部品にも同じ仕掛けを付ける。
            for sub in ("encoder", "decoder"):
                entry = getattr(part, sub, None)
                if isinstance(entry, torch.nn.Module):
                    entry.register_forward_pre_hook(
                        lambda m, a, kw: (_to_dtype(a, torch.float32), _to_dtype(kw, torch.float32)),
                        with_kwargs=True)
    if changed and say:
        say("この CPU は bf16 の計算が遅いので、描く本体を float32 にして描きます（文字の部品は bf16 のまま）")
    return changed


def gpu_dtype(family: str):
    """GPU で模型を読む型。新しい世代（DiT）は bfloat16（札の例は全部 bf16。float16 では値があふれ、黒い絵や砂嵐になる）。
    bf16 を持たない古い GPU（RTX 20 系より前）では float16 にする（崩れることがある。確かめていない）。SD 系は float16"""
    import torch
    from atelier.models.catalog import family as fam
    if fam(family).bf16 and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return torch.float16


def placement(free_gb: float, need_gb: float, min_gb: float) -> str:
    """GPU への置き方。全部が入れば cuda、使う部品だけ載せて入れば model（enable_model_cpu_offload）、
    それも入らなければ sequential（enable_sequential_cpu_offload。層ごとに出し入れするので遅いが、VRAM は数 GB で済む）"""
    if free_gb >= need_gb:
        return "cuda"
    if free_gb >= min_gb:
        return "model"
    return "sequential"


def dtype_note(dtype) -> str:
    """進みの欄に出す一言。遅くなる理由を利用者が分かるように"""
    import torch
    if dtype == torch.bfloat16 and not bf16_fast():
        return "この CPU は bf16 の計算が遅く、メモリも float32 には足りないので、時間がかかります"
    return ""


def native_size(size, family: str, trained_area: int | None = None):
    """世代ごとに学んだ大きさへ、同じ縦横比のまま合わせる。
    trained_area は模型そのものが学んだ画素の数（trained_area_of）。SDXL で世代の数の半分より小さい模型だけ、その数に合わせる。
    試験用の小さな SDXL（学んだのは 256×256）を約 100 万画素で描かせていて、全部の解像度に注意のある UNet の計算が
    画素の数の 2 乗で増え、1 歩に 1,400 秒かかっていた。普通の SDXL（1024×1024）は今までどおり世代の数で描く。
    SD1.5 は 512 前後で学んでいるので約 0.6 倍で描く（1216 のままだと人が 2 人に割れた）。
    新しい世代（DiT）は 1024×1024 前後の画素の数で学んでいるので、その数にそろえ、縦横を 16 の倍数にする"""
    from atelier.models.catalog import family as fam
    w, h = size
    if family == "sd15":
        return (max(256, round(w * 0.625 / 64) * 64), max(256, round(h * 0.625 / 64) * 64))
    f = fam(family)
    if family == "sdxl":
        # SDXL は約 100 万画素（832×1216、1024×1024 など）で学んでいる（Animagine 4.0・NoobAI の札の推奨の大きさ）。
        # キャンバスの大きさのまま渡していたため、小さいキャンバスでは崩れ、大きいキャンバスでは人が 2 人に割れた。
        # 画素の数が学んだ数から 15% より離れていれば、縦横比のまま学んだ数に合わせる。倍数にもそろえる（8 の倍数でないと落ちた）
        m = f.multiple
        area = f.size[0] * f.size[1]
        if trained_area and trained_area * 2 < area:
            area = trained_area
        k = (area / (w * h)) ** 0.5
        if 1 / 1.15 <= k * k <= 1.15:
            k = 1.0
        return (max(256, round(w * k / m) * m), max(256, round(h * k / m) * m))
    k = (f.size[0] * f.size[1] / (w * h)) ** 0.5
    m = f.multiple
    return (max(256, round(w * k / m) * m), max(256, round(h * k / m) * m))


REFINE_TAG = "atelier_refine"   # 完成した描き重ねの出力を、拡散途中のプレビューと区別する
PROPOSAL_FINISH = 0.45   # 小さい案を採用して仕上げるときの描き重ねの強さ
PRO_QUALITY_STEPS = 40   # 通常の拡散模型を Pro で使うときの、品質を優先したステップ数の下限


def trained_area_of(model: str, pipe=None) -> int | None:
    """模型が学んだ画素の数（UNet の sample_size × 8）。読んだ模型からか、置き場の unet/config.json から。分からなければ None"""
    try:
        unet = getattr(pipe, "unet", None) if pipe is not None else None
        if unet is not None:
            side = int(unet.config.sample_size) * int(getattr(pipe, "vae_scale_factor", 8))
            return side * side
        import json
        cfg = Path(model) / "unet" / "config.json"
        if not cfg.is_file():
            from huggingface_hub import try_to_load_from_cache
            got = try_to_load_from_cache(model, "unet/config.json", cache_dir=str(HUB))
            if not isinstance(got, str):
                return None
            cfg = Path(got)
        side = int(json.loads(cfg.read_text(encoding="utf-8"))["sample_size"]) * 8
        return side * side
    except Exception:   # noqa: BLE001  分からなければ世代の数で描く
        return None


QUANT_SHARE = 0.45   # 本体（transformer）を 4 ビットに縮めたときの、模型全体の大きさの目安（言葉の部品はそのまま）


def quant_config(info, dtype):
    """GPU のメモリに入らない大きい模型（FLUX、Qwen-Image、Z-Image、Chroma など 16〜60GB）の本体を 4 ビット（NF4）に縮めて読む設定。
    bitsandbytes が無い、GPU に全部入る、diffusers が対応していないときは None（縮めずに、分けて GPU に載せる）"""
    try:
        import torch
        if not torch.cuda.is_available():
            return None
        free = torch.cuda.mem_get_info()[0] / 1e9
        if free >= info.gb * 1.2:
            return None
        __import__('importlib').import_module("bitsandbytes")
        from diffusers import PipelineQuantizationConfig
    except Exception:
        return None
    return PipelineQuantizationConfig(quant_backend="bitsandbytes_4bit",
                                      quant_kwargs={"load_in_4bit": True, "bnb_4bit_quant_type": "nf4", "bnb_4bit_compute_dtype": dtype},
                                      components_to_quantize=["transformer"])


def explain(e: BaseException) -> str:
    """描けなかった理由を、利用者が次に何をすればよいか分かる日本語にする。英語の例外や空の文のまま出すと、何も起きなかったように見えた"""
    name, text = type(e).__name__, str(e)
    low = text.lower()
    if any("\u3040" <= c <= "\u9fff" for c in text) and not ("OutOfMemory" in name):
        return text   # もう日本語で理由を書いた例外（Unsupported など）
    if "OutOfMemory" in name or "out of memory" in low:
        return "GPU のメモリが足りませんでした。小さい模型（SDXL 系）に替えるか、描く大きさを小さくしてください"
    if isinstance(e, MemoryError) or "not enough memory" in low or "defaultcpuallocator" in low:
        return "メモリが足りませんでした。ほかのアプリを閉じるか、小さい模型（SDXL 系）に替えてください"
    if "Gated" in name or "gated" in low or "401" in text:
        return "この模型は Hugging Face で利用の同意が要ります。模型のページで同意し、トークンを設定してから取り直してください"
    if "EntryNotFound" in name or "no file named" in low or "does not appear to have a file" in low or isinstance(e, FileNotFoundError):
        return "模型のファイルが足りません。「模型の管理」で取り直してください（" + (text.splitlines()[0][:120] if text else name) + "）"
    if isinstance(e, (ConnectionError, TimeoutError)) or "connection" in low:
        return "ネットにつながらず、模型の部品を取れませんでした。つながってからもう一度描いてください"
    return f"{text.splitlines()[0][:200] if text else '理由の文が無い例外'}（{name}）"


class Unsupported(Exception):
    """選んだ模型の世代では、まだ使えない機能（ラフから、参考画像、範囲の直し）"""


QUALITY = "masterpiece, best quality"   # タグで頼む世代の、札に指定の無い模型に足す質のタグ


def quality_tags(info, f) -> str:
    """頼みの後ろに足す質のタグ。模型の札に指定があればそれ（Animagine 4.0 は high score, great score）。
    頭の決まり文句（prefix）に質のタグが入っている模型と、文で頼む世代には足さない"""
    return ""   # 頼んでいない言葉を足さない（質のタグも足さない）


def clip_skip_arg(info, family_name: str) -> int | None:
    """札の CLIP skip（A1111 の数え方）を diffusers の clip_skip に直す。
    SD1.5 の diffusers は既定で最後の層を使うので、札の 2 は clip_skip=1。SDXL の diffusers は既定で最後から 2 つ目を使うので、
    札の 2 は既定のまま（足すと 3 つ目になり、頼みの効きが変わる）"""
    n = getattr(info, "clip_skip", 0) or 0
    if family_name == "sd15" and n >= 2:
        return n - 1
    return None


def fit_tokens(tokenizer, prefix: str, body: str, suffix: str, limit: int = 75) -> str:
    """CLIP（SD 系）は頼みの 75 語片より後ろを捨てる。頭の決まり文句と質のタグで頼みの後ろが切れ、頼んだ物が描かれなかった。
    収まらないときは、質のタグ、頭の決まり文句の順に外して、頼みそのものを残す"""
    def n(text):
        try:
            return len(tokenizer(text, add_special_tokens=False)["input_ids"])
        except Exception:
            return 0
    tail = f", {suffix}" if suffix else ""
    for text in (f"{prefix}{body}{tail}", f"{prefix}{body}", body):
        if n(text) <= limit:
            return text
    return body


def prompt_args(info, f, prompt: str, avoid: str, steps: int, guidance: float, seed: int, pipe) -> dict:
    """世代と模型の札に合う頼みの形を作る。SD 系はタグに札の質のタグと描かない物を足し、CLIP の長さに収める。
    新しい世代は札の例どおり、描かない物を受けない模型には渡さず、頼みの効きは模型ごとの名前（guidance_scale か true_cfg_scale）で渡す"""
    import inspect
    import torch
    prompt = english_only(prompt)
    suffix = quality_tags(info, f)
    tokenizer = getattr(pipe, "tokenizer", None)
    if f.tags and tokenizer is not None and getattr(pipe, "text_encoder", None) is not None and info.family in ("sdxl", "sd15"):
        text = fit_tokens(tokenizer, "", prompt, suffix)
    else:
        text = prompt   # 頭の決まり文句も質のタグも足さず、頼みのまま渡す
    args = {"prompt": text, "num_inference_steps": steps, f.cfg_key: guidance,
            # 種は CPU の乱数で作る。部品を GPU に出し入れする置き方（offload）では pipe.device が meta や cpu になり、
            # その device の乱数を作ると落ちた。CPU の乱数なら、どの置き方でも同じ種で同じ絵になる
            "generator": torch.Generator("cpu").manual_seed(seed), **f.extra, **dict(getattr(info, "call", ()) or ())}
    if f.negative:
        # 余分な腕・脚・頭・体、顔の外の目、物理的にあり得ない形と、頼んでいない黄色い目は、どの頼みでも打ち消す（atelier/person/sanity.py）
        # 打ち消しはユーザーが書いた禁止ワードだけ。崩れ・体・質の打ち消しを勝手に足さない。
        # 空でも渡す（Qwen-Image などは打ち消しが渡らないと頼みの効き true_cfg_scale を使わない）
        args["negative_prompt"] = negative_for(info, avoid)
    if getattr(info, "rescale", 0.0):
        args["guidance_rescale"] = info.rescale
    skip = clip_skip_arg(info, info.family)
    if skip:
        args["clip_skip"] = skip
    accepted = inspect.signature(pipe.__call__).parameters
    return {k: v for k, v in args.items() if k in accepted}   # 部品が受けない引数は渡さない（版の違いで落ちないように）


def woman(prompt: str) -> bool:
    """頼みに女性が描かれるか。タグ（1girl）でも文（a woman in ...）でも見る。文で頼む模型では 1girl が無く、基準の体の禁止が付かなかった"""
    import re
    return bool(re.search(r"\b(1girl|\d?girls?|woman|women|female|lady)\b", prompt.lower()))


def negative_for(info, avoid: str = "") -> str:
    """描かない物。模型の札に推奨があればそれを使う（模型ごとに学んだ質の言葉が違う）"""
    return english_only(avoid or "")   # ユーザーが書いた禁止ワードだけ。模型の推奨の打ち消しも足さない


def use_vpred(pipe, info) -> bool:
    """v-prediction の模型は、置いてある scheduler の設定が epsilon のまま（NoobAI V-Pred 1.0 の札）なので、
    読んだ後に Euler を v_prediction と zero terminal SNR に替える。替えないと色の抜けた崩れた絵になる"""
    if not getattr(info, "vpred", False) or getattr(pipe, "scheduler", None) is None:
        return False
    from diffusers import EulerDiscreteScheduler
    pipe.scheduler = EulerDiscreteScheduler.from_config(pipe.scheduler.config, prediction_type="v_prediction",
                                                        rescale_betas_zero_snr=True)
    return True


def use_scheduler(pipe, info) -> bool:
    """札の例が描き方（scheduler）を替える模型は、読んだ後に同じ物に替える。
    DreamShaper XL Lightning は札の例が DPMSolverMultistep で、置いてある Euler のまま 4〜6 工程で描くと崩れた"""
    name = getattr(info, "scheduler", "")
    if not name or getattr(pipe, "scheduler", None) is None:
        return False
    import diffusers
    cls = {"dpm": "DPMSolverMultistepScheduler", "euler_a": "EulerAncestralDiscreteScheduler"}.get(name)
    if cls is None or not hasattr(diffusers, cls):
        return False
    pipe.scheduler = getattr(diffusers, cls).from_config(pipe.scheduler.config)
    return True


ASK_SENTENCE = ("Translate the drawing request (Japanese or any other language) into one English sentence that describes the image for a text-to-image model. "
                "Reply with the sentence only. Translate every detail, add nothing that is not in the request.")
ASK_WORD = ("Translate one word or short phrase from a drawing request (Japanese or any other language) into English tags for an anime "
            "illustration model. Reply with one to three short comma-separated tags only. If it does not change what is drawn, reply none.")
ASK = ("Translate the drawing request (Japanese or any other language) into English tags for an anime illustration model. "
       "Reply with one line of short comma-separated tags only (e.g. red bikini, long hair, beach, waving). "
       "Bind each color to its object. Translate every detail, add nothing that is not in the request. "
       "For things the request says to leave out, write no <thing>.")
# 訳した英語の文をタグにする。日本語から直にタグを作らせると、小さい模型は語を飛ばし（夕暮れの教室 → classroom）、
# 語順の長い文で色と物の組を取り違えた。先に文全体を英語の文に訳し、その文からタグを作る
ASK_EN_TAGS = ("Turn the English image description into tags for an anime illustration model (Danbooru style). "
               "Reply with one line of short comma-separated tags only (e.g. red bikini, long hair, beach, waving). "
               "Keep every detail and every place, bind each color to its object, add nothing that is not in the description. "
               "For things the description says to leave out, write no <thing>.")


def _foreign(ch: str) -> bool:
    """絵の模型（CLIP、T5）が読めない字か。日本語に加え、ハングル・キリル・アラビア・タイなど、ラテン文字の外の字も含める。
    前は日本語の字だけを見ていたので、ほかの言語の頼みは訳さずにそのまま絵の模型へ渡っていた"""
    return "぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" or (ch.isalpha() and ord(ch) > 0x24F)


def has_japanese(text: str) -> bool:
    """訳してから絵の模型に渡す字を含むか（名前は前のまま。日本語のほか、ラテン文字の外の字も含む）"""
    return any(_foreign(ch) for ch in text)


def english_only(text: str) -> str:
    """絵の模型に渡す言葉から日本語を除く。区切り（, 、）ごとに見て、日本語の字だけを落とし、残った英語は残す。

    絵の模型（SD 系の CLIP、T5）は日本語を読めず、読めない字は別の物を描く元になった。
    言葉の模型も表も直せなかった頼み、直せなかった禁止ワード、日本語の名前の作風が、どの経路からでもそのまま渡らないよう、
    模型に渡す直前（prompt_args、negative_for、直すときの頼み）でここを通す。
    """
    if not has_japanese(text):
        return text
    out = []
    for part in re.split(r"[,、，]", text):
        part = "".join(" " if (_foreign(ch) or ch in "。・「」（）") else ch for ch in part)
        part = re.sub(r"\s+", " ", part).strip()
        if part and part not in out:
            out.append(part)
    return ", ".join(out)


def physical_cores() -> int:
    """物理コアの数。llama.cpp は論理コア（ハイパースレッド）まで使うと、かえって遅くなる"""
    try:
        import psutil
        n = psutil.cpu_count(logical=False)
        if n:
            return n
    except Exception:
        pass
    try:   # Linux: (物理 ID, コア ID) の組を数える
        ids, phys = set(), "0"
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("physical id"):
                phys = line.split(":")[1].strip()
            elif line.startswith("core id"):
                ids.add((phys, line.split(":")[1].strip()))
        if ids:
            return len(ids)
    except Exception:
        pass
    return max(1, (os.cpu_count() or 2) // 2)


def decode_threads(cores: int) -> int:
    """言葉の模型が 1 語ずつ出すときの糸の数。4 コア以上なら半分、それより少なければ全部"""
    return max(1, cores // 2 if cores >= 4 else cores)


# 読んだ言葉の模型（道 → Llama）。設定を替えて Words を作り直しても、同じ模型は読み直さない（1 回の読み込みに 100 秒以上かかった）。
# 持つのは 1 つだけにし、別の模型に替えたら前の物は捨ててメモリを空ける
_LOADED: dict[str, object] = {}
CTX = 4096   # 言葉の模型に一度に渡せるトークンの数（指示・頼み・答えの合計）。2048 ではチャットに今の絵の様子と会話を渡すと溢れた


def words_loaded(words) -> bool:
    """言葉の模型がもう読んであるか。読んでいなければ、問う前に「言葉の模型を読んでいます」と知らせる（読むのに数十秒〜数分かかる）"""
    return str(getattr(words, "path", "")) in _LOADED


# 生成の進みが止まったときだけ止める。生成は llama_cpp の同期呼び出しで、模型が固まると呼び出し側
# （思考の模型を使う描く流れ全体）が永久に止まる。生成だけを別の糸で走らせ、進みが止まった間が
# GEN_STALL_SECONDS 続いたら、呼び出し側は諦めて TimeoutError にする。生成全体の長さでは切らない。
# 遅い機械では進んでいる生成も全体で何分もかかり、全体の秒で切ると思考の模型の判断・頼みの訳・
# チャットの返事が途中で失われた（回数・工程の数・秒では切らない決まり、docs/knowledge/limits.md）。
# 糸の中で固まったネイティブの呼び出し自体は殺せないため、固まった模型は _LOADED から外して次回は
# 読み直させる（中の状態が生成の途中かもしれない物に触り直さない）。見捨てた糸はデーモンなので、
# アプリの終了は妨げない。進んでいる生成は見捨てないので、模型が 2 つ載るのは固まったときだけになる
GEN_STALL_SECONDS = 180.0   # 進みが無いまま待つ長さ。前の見切りの下限と同じにし、今まで通っていた生成は切らない（私の推測）
GEN_WATCH_STEP = 1.0        # 進みを見る間隔（秒）


def _model_progress(llm):
    """模型の中の進み。llama_cpp の Llama は、頼みを読む所（prefill）では n_batch ごとに、作る所では 1 トークンごとに
    n_tokens を変える（0.3.16 と 0.3.38 の Llama.eval で確かめた）。値が変われば進んでいる。持たない物は None で、
    その場合は呼び出しが返るか断片が届くことだけを進みとして見る"""
    return getattr(llm, "n_tokens", None)


def _run_watching(fn, progress, stall: float):
    """fn を別の糸で走らせ、progress() の値も回のほかの進み（progress_watch.beat）も stall 秒の間変わらなければ TimeoutError。
    進んでいる間は何秒かかっても待つ。終わったときの例外はそのまま上げる"""
    import threading
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as e:   # noqa: BLE001  模型側の例外は呼び出し側の扱いに任せる
            box["error"] = e

    from atelier.ai import progress_watch
    t = threading.Thread(target=run, daemon=True)
    # 模型の中の進みに加えて、回のほかの進み（拡散の 1 歩、工程、途中の絵、道具の筆）も見る。
    # 前は言葉の模型のトークンだけを見ていて、絵の模型が描き進んでいる間でも秒で切れることがあった
    own = [progress()]
    watch = progress_watch.StallClock(stall, progress)
    t.start()
    while True:
        t.join(max(0.0, min(GEN_WATCH_STEP, watch.left())))
        if not t.is_alive():
            break
        now = progress()
        if now != own[0]:
            own[0] = now
            progress_watch.beat()   # 言葉の模型の 1 トークンも、回の進み（ほかの見張りも数え直す）
        if watch.stalled():
            raise TimeoutError(f"言葉の模型の生成が {stall:g} 秒の間進みませんでした")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _llm_for(path: Path):
    key = str(path)
    if key not in _LOADED:
        _LOADED.clear()
        from llama_cpp import Llama
        # n_ctx は 2048。512 にしたら、訳す頼み（200 トークン前後）は通ったが、チャットで操作を選ばせる問い（操作の一覧で
        # 約 1,300 トークン）と会話（assistant.py、2048 前後を見込む）が「exceed context window of 512」で毎回落ち、
        # 言葉の決まりに黙って回っていた
        # 1 語ずつ出す所（decode）は、物理コアの半分の糸にする。全部の糸を使うと、ほかの処理が CPU を使っている間に
        # 糸どうしの待ち合わせで止まり、Qwen3.5 2B で 7 語に 24〜50 秒かかった（4 コアの機械、2 糸なら 0.9 秒）。
        # 大きい模型ほど 1 語の計算が重く、この遅れが大きく出た。頼みを読む所（prefill）はまとめて計算するので全部の糸を使う
        cores = physical_cores()
        _LOADED[key] = Llama(model_path=key, n_ctx=CTX, n_batch=512, n_threads=decode_threads(cores), n_threads_batch=cores,
                             verbose=False)
    return _LOADED[key]


def _clean_tags(out: str) -> tuple[list[str], list[str], list[str]]:
    """言葉の模型が返したタグを、(描く物, 打ち消した物, 英語にならなかった言葉) に分ける"""
    import re
    keep, neg, ja = [], [], []
    for t in re.split(r"[,、\n]", out):
        t = t.strip().strip(".。\"'").strip()
        if not t:
            continue
        if has_japanese(t):   # 訳しそこねた日本語をそのまま絵の模型に渡さない（読めずに別の物を描いた）
            ja.append(t)
            continue
        m = re.match(r"(?i)^(?:no|without|not)\s+(.+)$", t)
        if m:   # SD 系は「no hat」の hat を描く。打ち消しは描かない物へ回す
            neg.append(m.group(1))
            continue
        if t.lower() not in [k.lower() for k in keep]:
            keep.append(t)
    return keep, neg, ja


def _already(tag: str, have: list[str]) -> bool:
    """言葉の模型が足したタグが、頼みから読んだ語と同じ所（人数、髪、目）を別の形で決めているか。同じ語もここで外す"""
    import re
    def place(t: str) -> str:
        t = t.lower()
        return "count" if re.fullmatch(r"(?:\d+\+?|multiple )(?:girl|boy|other)s?", t) else t.split()[-1] if t.endswith((" hair", " eyes")) else t
    return place(tag) in {place(t) for t in have}


class Words:
    """日本語の頼みを描く言葉に直す。言葉の模型が無ければ、頼みをそのまま渡す"""

    def __init__(self, path: Path | None = None):
        if path is None:
            from atelier.models.catalog import WORDS
            from atelier.files.paths import find_gguf
            path = next((p for p in (find_gguf(m.file) for m in WORDS) if p), None) or find_gguf("model.gguf") or Path("")
        self.path = path
        self.negative: list[str] = []   # 直前の頼みで打ち消した物（帽子なし → hat）。描かない物に足す
        self.untranslated: list[str] = []   # 直前の頼みで、英語にならなかった言葉
        self.english = ""   # 直前の頼みを言葉の模型が訳した英語の文（タグにする前。言葉の模型が無いときは空）
        self.tokens = 0   # 直前の 1 回で模型が出したトークンの数（速さを測るため）

    @property
    def _llm(self):
        return _LOADED.get(str(self.path))

    def ready(self) -> bool:
        try:
            return self.path.is_file()   # 「使わない」を選ぶと空の名前になる
        except OSError:
            # 言葉の模型は任意。読めなければ既存の辞書へ回し、描画は取りやめない。
            return False

    def readable(self) -> bool:
        """ファイルの頭が GGUF の印か。空のファイルや取り損ねたファイルを、起動のときの確かめ（check）で「使える」と
        言わないために見る。前は、ファイルがあるだけで使えると出し、描くときに読めずに辞書の訳へ回っていた"""
        try:
            with open(self.path, "rb") as f:
                return f.read(4) == b"GGUF"
        except OSError:
            return False

    def ask(self, system: str, text: str, max_tokens: int = 64, one_line: bool = True) -> str:
        """1 回の問い。one_line なら 1 行目で止める（使うのは 1 行目だけなので、残りを作らせない）"""
        return self.chat([{"role": "system", "content": system}, {"role": "user", "content": text}], max_tokens, one_line)

    def _generate(self, llm, call):
        """1 回の生成を、進みを見張りながら走らせる。進みが止まったら、固まった模型を捨てて TimeoutError にする"""
        try:
            return _run_watching(call, lambda: _model_progress(llm), GEN_STALL_SECONDS)
        except TimeoutError:
            _LOADED.pop(str(self.path), None)   # 固まった模型は読み直してから使う（生成の途中の状態に触り直さない）
            raise

    def chat(self, messages: list[dict], max_tokens: int = 200, one_line: bool = False) -> str:
        """会話の問い。履歴は利用者と模型の発言に分けて渡す（1 つの文にまとめると、小さい模型は前の発言を今の頼みと取り違えた）"""
        import re
        llm = _llm_for(self.path)
        sampling = dict(temperature=0.2, max_tokens=max_tokens,
                        # 小さい模型は同じ言葉を繰り返し始めると止まらない（Qwen3.5 2B で 5 件中 2 件）。繰り返しを抑えると 0 件になった
                        repeat_penalty=1.3, presence_penalty=0.5)
        template = (getattr(llm, "metadata", None) or {}).get("tokenizer.chat_template", "")
        stop = ["<|im_end|>", "<|endoftext|>"] + (["\n"] if one_line else [])
        if "<|im_start|>" in template:
            # Qwen の形を自分で組む。考える模型（Qwen3.5）は、何もしないと <think> の中で数百トークン考えてから答え、
            # max_tokens を使い切ると答えが空になった。考える欄を空で閉じてから答えさせる。
            # 指示の部分は毎回同じなので、llama.cpp が前回の KV を使い回し、読み直すのは頼みの分だけになる
            prompt = ("".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages) + "<|im_start|>assistant\n"
                      + ("<think>\n\n</think>\n\n" if "think" in template else ""))
            out = self._generate(llm, lambda: llm.create_completion(prompt, stop=stop, **sampling))
            reply = out["choices"][0]["text"]
        else:
            out = self._generate(llm, lambda: llm.create_chat_completion(messages=messages, stop=stop, **sampling))
            reply = out["choices"][0]["message"]["content"] or ""
        self.tokens = (out.get("usage") or {}).get("completion_tokens", 0)
        reply = re.sub(r"<think>.*?(</think>|$)", "", reply, flags=re.S)   # 閉じていない考えも捨てる
        return reply.strip()

    def stream(self, messages: list[dict], max_tokens: int = 300):
        """会話の問いを、出来た所から少しずつ返す（チャットの返事を流しながら出す）。chat と同じ形で組む。
        流れも進みを見張る: 生成を始める呼び出し（create_*）も、断片を 1 つ取るたびの待ちも、別の糸で待ち、
        断片が届かず模型の中も進まない間が GEN_STALL_SECONDS 続いたら TimeoutError にして、固まった模型は
        捨てる（chat の _generate と同じ扱い）。断片が届くたびに数え直すので、届き続けている流れは全体で
        何秒かかっても切らない。開始の呼び出しが見張りの外にあると、そこで止まったときに読み手
        （チャットの裏の糸）が止められっぱなしになった"""
        llm = _llm_for(self.path)
        sampling = dict(temperature=0.3, max_tokens=max_tokens, repeat_penalty=1.3, presence_penalty=0.5, stream=True)
        template = (getattr(llm, "metadata", None) or {}).get("tokenizer.chat_template", "")
        stop = ["<|im_end|>", "<|endoftext|>"]
        moved = lambda: _model_progress(llm)   # noqa: E731
        if "<|im_start|>" in template:
            prompt = ("".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages) + "<|im_start|>assistant\n"
                      + ("<think>\n\n</think>\n\n" if "think" in template else ""))
            create = lambda: llm.create_completion(prompt, stop=stop, **sampling)   # noqa: E731
            pick = lambda part: part["choices"][0].get("text") or ""   # noqa: E731
        else:
            create = lambda: llm.create_chat_completion(messages=messages, stop=stop, **sampling)   # noqa: E731
            pick = lambda part: (part["choices"][0].get("delta") or {}).get("content") or ""   # noqa: E731
        try:
            parts = _run_watching(create, moved, GEN_STALL_SECONDS)
        except TimeoutError:
            _LOADED.pop(str(self.path), None)   # 固まった模型は読み直してから使う（_generate と同じ）
            raise
        it = iter(parts)
        end = object()

        def pull():
            try:
                return next(it)
            except StopIteration:
                return end

        n = 0
        while True:
            try:
                part = _run_watching(pull, moved, GEN_STALL_SECONDS)   # 届いた断片ごとに、進みの見張りを数え直す
            except TimeoutError:
                _LOADED.pop(str(self.path), None)
                raise
            if part is end:
                break
            n += 1
            yield pick(part)
        self.tokens = n

    def to_prompt(self, text: str, tags: bool = True) -> str:
        """日本語の頼みを、絵の模型が分かる英語にする。tags なら SD 系のタグ、そうでなければ文（FLUX などは文で頼む）。
        打ち消した物は self.negative に、英語にならなかった言葉は self.untranslated に残す"""
        self.negative, self.untranslated = [], []
        if not has_japanese(text):
            return text
        from atelier.words.japanese_terms import keep_listed, leftover, negatives, tags_from
        picked = tags_from(text)
        self.negative = negatives(text)
        if not self.ready():
            # 言葉の模型が無いときは表で拾った語だけで描く。日本語のまま渡すと、SDXL の模型は読めず全く違う絵になった
            self.untranslated = leftover(text)
            if not picked:
                return english_only(text)   # 拾えなければ英語の所だけ。日本語のまま渡すと読めずに別の物を描いた
            return ", ".join(picked) if tags else sentence(picked)
        # 固有名詞（キャラクター・作品・建物の名前）は、読みのある名前を英語の正式な名前に置き換えてから訳させる。
        # 日本語のまま訳させると、小さい模型は名前を一般の語（tower、girl）や音の当て字に変えていた（atelier/words/proper_names.py）
        from atelier.words.proper_names import english_name, names_in
        names = names_in(text)
        asked = text
        for ja, en in sorted(names, key=lambda x: -len(x[0])):
            asked = asked.replace(ja, f" {english_name(en)} ")
        if not tags:
            try:
                out = self.ask(ASK_SENTENCE, asked, max_tokens=96)
            except Exception:
                out = ""   # 模型が落ちても描く流れは止めない。表で拾った語の文にする
            if has_japanese(out):
                self.untranslated = [out]
                out = ""
            # 一覧の語の訳は、模型の訳に無ければ足す（類語で訳されると判定に当たらなかった）
            out = keep_listed(out, picked) if out else (sentence(picked) if picked else english_only(text))
            return keep_names(out, names)
        # 表と名前の辞書で読めた語は、そのまま渡す。読めなかった語だけを、1 語ずつ言葉の模型に訳させて足す。
        # 頼み全体を訳させたタグは、頼みに無い物（髪の色、場所、服）が混ざり、頼みの語や名前の見た目と食い違った
        # （初音ミク → blonde hair、ワンピースのナミ → dress）ので、1 語でも訳せない語が残ったときだけ使う。
        # 訳せた語は利用者の辞書に覚え、次からは表と同じに引く。訳せなかった語は読めなかった語として画面に出す
        self.english = ""
        keep, neg, ja, lost = list(picked), [], [], []
        for word in leftover(text):
            got = self._word(word)
            if got is None:
                lost.append(word)
            elif got:
                keep += [t for t in got.split(", ") if t and t.lower() not in (k.lower() for k in keep)]
        if lost or not keep:
            more, neg, ja = self._whole(asked)
            keep = [t for t in keep] + [t for t in more if not _already(t, keep)]
        self.untranslated = list(dict.fromkeys(ja + lost))
        for n in neg:
            if n not in self.negative:
                self.negative.append(n)
        bad = {n.lower() for n in self.negative}
        keep = [t for t in keep if t.lower() not in bad]   # 打ち消した物を、模型が描く言葉に入れていても外す
        return keep_names(", ".join(keep), names)

    def _whole(self, asked: str) -> tuple[list[str], list[str], list[str]]:
        """頼み全体を英語の文に訳し、その文をタグにする。文に訳せなければ（日本語が残れば）直にタグにする"""
        try:
            sent = self.ask(ASK_SENTENCE, asked, max_tokens=96).strip()
        except Exception:
            sent = ""
        self.english = "" if has_japanese(sent) else sent
        try:
            return _clean_tags(self.ask(ASK_EN_TAGS, self.english) if self.english else self.ask(ASK, asked))
        except Exception:
            return [], [], []   # タグ化で落ちても、表で拾った語だけで描く


    def fix_prompt(self, note: str) -> tuple[list[str], list[str]]:
        """赤ペンの指示を (描く言葉のタグ, 訳せなかった語) にする。言葉の模型があれば模型で訳し、直しの表で拾った語の抜けを足す。
        無ければ直しの表（jaterms.fix_tags）で読む。描く頼みの表だけでは「目を大きく」が空、「指を5本」が book になった"""
        from atelier.words.japanese_terms import fix_tags
        if not note:
            return [], []
        picked, lost = fix_tags(note) if has_japanese(note) else ([t.strip() for t in note.split(",") if t.strip()], [])
        if has_japanese(note) and self.ready():
            tags = [t.strip() for t in self.to_prompt(note).split(",") if t.strip()]
            seen = {p.lower() for p in picked}
            # 直しの表で拾えた語（部位と変化の組）を前に置き、模型の訳の残りを後ろに足す。どちらも読めなかった語だけを未訳にする
            return picked + [t for t in tags if t.lower() not in seen], [w for w in self.untranslated if w in lost]
        return picked, lost

    def _word(self, word: str, remember: bool = True) -> str | None:
        """1 語を言葉の模型で訳し、辞書に覚える。描く物を変えない語は ""、訳せなかったら None。
        remember を外すと辞書に覚えない（禁止ワードの区切りのような句を覚えると、辞書が表より先に引かれ、頼みの訳が変わるため）"""
        try:
            out = self.ask(ASK_WORD, word, max_tokens=24)
        except Exception:
            return None
        out = out.strip().strip(".")
        if not out or has_japanese(out):
            return None
        tags = "" if out.lower() in ("none", "no", "n/a") else ", ".join(t.strip() for t in out.split(",") if t.strip())[:80]
        if not remember:
            return tags
        try:
            from atelier.words import dictionary as worddict
            worddict.set_term(word, tags, source="llm")
        except Exception:
            pass
        return tags


def keep_names(prompt: str, names: list[tuple[str, str]]) -> str:
    """固有名詞の名前（読みの先頭）が模型に渡す言葉に無ければ足す。言葉の模型が名前を言い換えても、名前は必ず渡す"""
    from atelier.words.proper_names import english_name
    extra = [english_name(en) for _ja, en in names if english_name(en) and english_name(en).lower() not in prompt.lower()]
    extra = list(dict.fromkeys(extra))
    return ", ".join([p for p in [prompt] + extra if p])


def avoid_english(words, avoid: str) -> tuple[str, list[str]]:
    """禁止ワード（描かない物）を絵の模型が読める英語にする。返すのは (禁止ワード, 模型に伝わらない語)。
    区切りごとに表で引き、表で読み切れない区切りは、頼みの語と同じく言葉の模型に訳させる（Words._word）。
    区切りを 1 語ずつに分けて訳すと「ウサギのぬいぐるみ」が rabbit だけになり、描かない物が変わるので、利用者が書いた区切りのまま訳す。
    訳した句は利用者の辞書に覚えない。辞書は頼みの訳でも表より先に引かれるので、「眼鏡の男」を覚えると、
    頼みの「眼鏡の男の子」が man with glasses（大人の男）になり、「子」が伝わらなくなった。
    訳せない語は知らせる（絵の模型に渡る直前の english_only が落とすので、知らせないと黙って消えたことが分からなかった）。
    表で一部を読めた区切りは、表の語と、読めなかった語（日本語の字だけのまとまり）を残す。模型には english_only を通って表の語だけが届く
    （区切りを書いたまま足すと、english_only が「文字入りのTシャツ」から頼んでいない T を残した）。読めなかった語を捨てて表の語だけにすると、
    次の回（同じ頼みの 2 枚目、描いたあとの赤ペン・加工）には禁止ワードから消えていて、知らせも last_lost も空になった。
    表で何も読めない区切りは、前の AI の欄と同じく書いたまま渡す（english_only が日本語を落とし、利用者が書いた英字だけが残る）"""
    import re
    from atelier.words.japanese_terms import avoid_tags
    ready = bool(getattr(words, "ready", lambda: False)()) and hasattr(words, "_word")
    out, lost = [], []
    for entry in (x.strip() for x in re.split(r"[,、，\n]", avoid or "")):
        if not entry:
            continue
        got = [entry]
        if has_japanese(entry):
            got, rest = avoid_tags(entry)
            rest = rest or ([] if got else [entry])   # 表の外の字（ハングルなど）は表が拾わないので、区切りごと読めなかった語にする
            if rest:
                said = words._word(entry, remember=False) if ready else None
                if said:
                    got = [t.strip() for t in said.split(",") if t.strip()] + got
                elif said is None:
                    lost += rest if got else [entry]
                    got = got + rest if got else [entry]   # 読めなかった語は禁止ワードに残し、回ごとに知らせる（上の説明）
        out += [t for t in got if t not in out]
    return ", ".join(out), list(dict.fromkeys(lost))


JOIN_TURNS = 3        # 赤ペンの 1 回の直しで、つながるまで囲みを広げて描き直す回数（私の推測）
JOIN_STRENGTH = 0.5   # 残った切れのまわりを描き足す強さ（私の推測）


def fix_strength(strength: float, tags: list[str]) -> float:
    """直しの強さ。色や形を変える指示は 0.95 より下げない（本物の模型で 0.75 では髪の色も目の開き方も変わらなかった）。
    崩れを直す指示と、その他は利用者の強さのまま"""
    from atelier.words.japanese_terms import fix_kind
    return max(strength, 0.95) if fix_kind(tags) in ("color", "shape") else strength


def drawn_as_asked(crop, tags: list[str], k: int) -> str:
    """直した囲みの中を読み、指示の物が描けたかを 1 行で返す（1 回だけ。直し続けない）。読めなければそう書く"""
    want = [t for t in tags if not t.startswith(("detailed ", "correct ", "symmetrical ", "best quality"))]
    if not want:
        return f"確かめました（{k} か所目・崩れを直す指示なので、物の検品はしません）"
    from atelier.qc import request_check as requestcheck
    res = requestcheck.check(crop, ", ".join(want))
    if not res.get("readable"):
        return f"指示どおりかは確かめられませんでした（{k} か所目・{res.get('reason', '')}）"
    miss = res.get("missing") or []
    if miss:
        return f"指示どおりになっていない所があります（{k} か所目・読めなかった物: {', '.join(miss)}）。強さを上げるか、囲みを広げて直せます"
    return f"囲みの中に指示の物が読めました（{k} か所目: {', '.join(want)}）"


def sentence(picked: list[str]) -> str:
    """表で拾ったタグを、文で頼む模型（FLUX など）向けの 1 文にする。1girl や solo のようなタグの決まり文句は文の模型に通じないので言葉に替える"""
    words = {"1girl": "a woman", "1boy": "a man", "2girls": "two women", "solo": ""}
    out = []
    for t in picked:
        t = words.get(t.strip().lower(), t.strip())
        if t and t not in out:
            out.append(t)
    return ", ".join(out)   # 頼みの訳だけを渡す。「An anime illustration of」のような頼んでいない前置きを足さない


# 途中の絵（latents）をそのまま色に直す係数。VAE で戻すより何百倍も速く、描いている様子を見せるのに足りる
LATENT_RGB = {
    4: ([[0.3651, 0.4232, 0.4341], [-0.2533, -0.0042, 0.1068], [0.1076, 0.1111, -0.0362], [-0.3165, -0.2492, -0.2188]],
        [0.1084, -0.0175, -0.0011]),
}
SD15_RGB = ([[0.3512, 0.2297, 0.3227], [0.3250, 0.4974, 0.2350], [-0.2829, 0.1762, 0.2721], [-0.2120, -0.2616, -0.7177]],
            [0.0, 0.0, 0.0])


def latent_preview(latents, sdxl: bool = True):
    """途中の latents（1×4×h×w）から、描いている途中の絵（PIL、1/8 の大きさ）を作る"""
    import torch
    from PIL import Image
    factors, bias = LATENT_RGB[4] if sdxl else SD15_RGB
    lat = latents[0].float()
    rgb = torch.einsum("chw,cr->hwr", lat, torch.tensor(factors)) + torch.tensor(bias)
    arr = ((rgb.clamp(-1, 1) + 1) * 127.5).byte().cpu().numpy()
    return Image.fromarray(arr, "RGB")


def check(painter=None, words=None) -> dict:
    """AI が使えるかを確かめる（描く前と起動のたびに呼ぶ）。描く部品・絵の模型・言葉の模型のそろい具合と、使えない理由を返す"""
    # 部品は読まずに、置いてあるかだけを見る。画面の糸で呼ばれるので、diffusers と torch を読むと（この機械で 4.6 秒、
    # CUDA 版の Windows ではもっと）模型の管理を閉じたあとや描く前に、アプリが固まって見えた。読めない部品は描くときに知らせる
    import importlib.util
    import sys
    out = {"torch": False, "image": False, "words": False, "reason": ""}
    try:
        missing = [n for n in ("diffusers", "torch") if n not in sys.modules and importlib.util.find_spec(n) is None]
    except (ImportError, ValueError) as e:
        missing = [str(e)]
    if missing:
        out["reason"] = f"描く部品が読めません（{', '.join(missing)} がありません）"
        return out
    out["torch"] = True
    painter = painter or Painter()
    words = words or Words()
    out["image"] = painter.ready()
    try:
        out["words"] = (("llama_cpp" in sys.modules or importlib.util.find_spec("llama_cpp") is not None) and words.ready()
                        and getattr(words, "readable", lambda: True)())
    except (ImportError, ValueError):
        out["words"] = False
    if not out["image"]:
        out["reason"] = f"絵の模型（{painter.model}）が手元にありません。「ファイル」の「模型を取る」から取ってください"
    return out


def sketch_lines(base, size):
    """キャンバスの絵から、ラフの線だけを黒地に白い線で取り出す（部品はこの形で受け取る）。

    紙の色との差で線を拾うので、色の付いた線や薄い鉛筆も線になる。縦横の比は変えず、余りは黒（線なし）で埋める。
    引き伸ばして渡すと、ラフの体の比率が崩れて描かれた。
    """
    import numpy as np
    from PIL import Image
    arr = np.asarray(base.convert("RGB"), dtype=np.float32)
    paper = np.median(arr.reshape(-1, 3), axis=0)              # いちばん多い色を紙とみなす
    diff = np.abs(arr - paper).max(axis=2)
    lines = np.clip((diff - 16) * 4, 0, 255).astype(np.uint8)  # 紙のむらは消し、線ははっきりさせる
    img = Image.fromarray(lines, "L")
    w, h = size
    k = min(w / img.width, h / img.height)
    img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
    out = Image.new("L", (w, h), 0)
    out.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
    return out.convert("RGB")


def seams(before, after, mask, limit: float = 28.0, grow: int = 12):
    """直した所の縁で、元の絵に無かった段差（線や色の継ぎ目）が出た所を返す（白が段差、無ければ None）。

    縁の内側と外側の両方に幅を取り、明るさの勾配が元の絵より limit 以上強くなった画素を段差とみなす。
    元の絵にもともとある線（髪の線など）は、元の絵の勾配を引くので数えない。
    """
    import numpy as np
    from PIL import Image
    from atelier.ai.morphology import grow_image, shrink_image
    m = np.asarray(mask.convert("L")) > 127
    if not m.any():
        return None
    outer = np.asarray(grow_image(mask.convert("L"), 9)) > 127
    inner = np.asarray(shrink_image(mask.convert("L"), 9)) > 127
    band = outer & ~inner

    def grad(img):
        g = np.asarray(img.convert("L"), dtype=np.float32)
        gx, gy = np.zeros_like(g), np.zeros_like(g)
        gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
        gy[1:-1, :] = g[2:, :] - g[:-2, :]
        return np.hypot(gx, gy) / 2
    step = (grad(after) - grad(before)) > limit
    hit = band & step
    if hit.sum() < 12:   # 数画素の点は段差として数えない
        return None
    out = grow_image(Image.fromarray((hit * 255).astype(np.uint8), "L"), 2 * (grow // 2) + 1)
    return out


def erase(image, mask, rounds: int = 60):
    """mask（白）の所を消しゴムで消す。周りの色を内へ少しずつ広げて埋め、元の線や形を残さない。
    消すのは mask の中だけで、外の画素は変えない"""
    from PIL import Image, ImageChops, ImageFilter
    img = image.convert("RGB")
    keep = mask.convert("L").point(lambda v: 0 if v > 127 else 255)
    from PIL import ImageStat
    from atelier.ai.morphology import grow_image
    ring = ImageChops.subtract(grow_image(mask.convert("L"), 9), mask.convert("L"))
    mean = tuple(int(v) for v in ImageStat.Stat(img, ring).mean) if ring.getbbox() else (128, 128, 128)
    fill = Image.composite(img, Image.new("RGB", img.size, mean), keep)   # 中の元の線は使わず、周りの色から始める
    for i in range(rounds):
        fill = Image.composite(img, fill.filter(ImageFilter.GaussianBlur(4 if i < rounds // 2 else 2)), keep)
    return Image.composite(fill, img, mask.convert("L").point(lambda v: 255 if v > 127 else 0))


def flaws(before, after, mask) -> list[str]:
    """直した絵に、目で見て崩れと分かる跡が残っていないかを数字で見る。見つけた崩れの並びを返す（無ければ空）。

    実際に出た崩れから作った検査（docs/knowledge/decisions.md の 2026-10-24）。直した所（mask）の 1 か所ずつ、縁と中だけを見る。
    - 縁の段差: 縁のすぐ内側の色が元の絵から大きく変わり、直した所の輪郭が見える（消した跡が丸く残った）
    - 平らな塗り: 中の塗りのきめが、直す前より大きく減った（元々平らな所は、周りと比べて平らでも数えない）
    - 線が切れた: 外から縁へ入っていた線（髪の毛など）が、縁の内側で途切れた
    - 元の形が薄く残る: 元の絵の線が、消えきらずに薄く残った（目を閉じたのに元の目の輪郭が透ける）
    """
    import numpy as np
    from PIL import Image, ImageFilter
    from atelier.ai.morphology import grow_image, shrink_image
    try:
        from scipy import ndimage
        labels, n = ndimage.label(np.asarray(mask.convert("L")) > 127)
    except ImportError:
        labels, n = (np.asarray(mask.convert("L")) > 127).astype(int), 1

    def grad(g):
        gx, gy = np.zeros_like(g), np.zeros_like(g)
        gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
        gy[1:-1, :] = g[2:, :] - g[:-2, :]
        return np.hypot(gx, gy) / 2

    def detail(g):
        lap = np.zeros_like(g)
        lap[1:-1, 1:-1] = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
        return np.abs(lap)

    lb, la = (np.asarray(i.convert("L"), dtype=np.float32) for i in (before, after))
    cb, ca = (np.asarray(i.convert("RGB").filter(ImageFilter.GaussianBlur(3)), dtype=np.float32) for i in (before, after))
    gb, ga, da, db = grad(lb), grad(la), detail(la), detail(lb)
    found = []
    for k in range(1, n + 1):
        part = Image.fromarray(((labels == k) * 255).astype(np.uint8), "L")
        full = labels == k
        inner = np.asarray(shrink_image(part, 9)) > 127
        core = np.asarray(shrink_image(part, 15)) > 127
        outer = (np.asarray(grow_image(part, 15)) > 127) & ~full
        band = full & ~inner
        if not core.any() or not band.any() or not outer.any():
            continue
        where = f"{k} か所目"
        if np.abs(ca - cb)[band].mean() > 6:
            found.append(f"{where}: 縁の段差（直した所の輪郭が見える）")
        ring = da[outer].mean()
        # 平らな塗りは「直しで中のきめが消えた」こと。元々平らな所（平らな面を横切る細い帯の中など）は
        # 直す前からきめが無いので、周りと比べて平らなだけでは数えない。直す前の中のきめと比べて、
        # 大きく減ったときだけ崩れにする（前は直したあとだけを見ていたため、変えていない絵でも
        # 「平らな塗り」になり、細い赤ペンの直しが毎回戻されていた）
        if ring > 1.0 and da[core].mean() < ring * 0.45 and da[core].mean() < db[core].mean() * 0.45:
            found.append(f"{where}: 平らな塗り（中の塗りのきめが消えた）")
        crossing = (gb > 18)[band].mean()
        if crossing > 0.04 and (ga > 18)[band].mean() < crossing * 0.5:
            found.append(f"{where}: 線が切れた（縁に入っていた線が中で途切れた）")
        strong = inner & (gb > 25)
        if strong.sum() > 30:
            r = ga[strong] / gb[strong]
            if ((r > 0.2) & (r < 0.7)).mean() > 0.3:
                found.append(f"{where}: 元の形が薄く残る（元の線が消えきらずに透ける）")
    return found


# 直しの強さの梯子。Pro モードの囲みの直し（phases.MEND）とそろえる。
# 前は AI モードだけ 0.55 から 0.95 まで上げていて、0.85 以上では囲みの中がほぼ作り直しになり、
# 検品の数が減っても形は壊れた絵が採られていた（指が消えた手を「直った」ことにした）
FIX_STRENGTHS = (0.45, 0.5, 0.55, 0.6, 0.65, 0.7)


def region_mask(size, regions):
    """検品の枠（(x0, y0, x1, y1), 種類）から、直しの囲み（L のマスク）を作る。

    枠に沿った楕円にする（半軸は枠の幅・高さの 0.55 倍ずつ）。前は中心から長い辺の 0.6 倍の円で、
    縦長の枠（足 60x140）では枠の 2.6 倍の面積になり、枠の外の服や背景まで描き直していた。
    楕円なら面積は枠の 0.95 倍ほどで、はみ出しは枠の 1 割に収まる"""
    from PIL import Image, ImageDraw
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for (x0, y0, x1, y1), _kind in regions:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) * 0.55, (y1 - y0) * 0.55
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=255)
    return mask


def extra_people_mask(image):
    """人の塊のうち、一番大きい塊（頼まれた本人）を除いた塊の枠のマスク（L の絵）。
    Pro モードの phases.extra_people_mask と同じ考え方を、AI モードの直しでも使うためにここにも持つ。

    塊が 1 つだけ（消す相手がいない）、人の範囲が絵の半分を超える（背景まで人と読んでいて分けられない）、
    余分の塊が塵ほど小さいときは None を返し、消さない。頼まれた人を消す直しにはしない"""
    import numpy as np
    from PIL import Image, ImageDraw
    from atelier.ai import phase_tools as pt
    seg = pt.parts(image)
    m = (seg > 0) if seg is not None else np.asarray(pt.subject_mask(image), bool)   # 白い物も主役の一部
    if not m.any() or m.mean() > 0.5:
        return None
    try:
        from scipy import ndimage
    except ImportError:
        return None
    lab, n = ndimage.label(m)
    if n < 2:
        return None
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    big = int(np.argmax(sizes)) + 1
    small = max(50, int(m.size * 0.002))   # 塵は人として数えない
    mask = Image.new("L", image.size, 0)
    d = ImageDraw.Draw(mask)
    boxes = 0
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if k != big and sl is not None and sizes[k - 1] >= small:
            d.rectangle([sl[1].start, sl[0].start, sl[1].stop - 1, sl[0].stop - 1], fill=255)
            boxes += 1
    return mask if boxes else None


class Stopped(Exception):
    """利用者が「止める」を押した"""


class StopAndKeep(Stopped):
    """途中を残して止める（描き手の stop_and_keep が True の間）。時間の上限のある所（Actions の台）が、上限の前で止めて続きを後で描くための物。
    Stopped と同じく、描く途中のどの受け口にも飲まれない。phases.draw が途中を残し、pause_keep.Paused に替えて返す"""


# 止める旗は 1 つだけにする。前は Painter ごとの旗で、描く処理の頭で旗を戻していたため、
# 模型の読み込み中・言葉の模型の答え待ちに押した「止める」が消え、最後まで描いてキャンバスに置いた。
# おまかせで Painter を作り直したときと、直しの模型（別の Studio）でも、同じ旗を見る
import threading  # noqa: E402



class _StopFlag(threading.Event):
    """止める旗。立てた回数（count）を数え、次の 1 回分が始まる前に押された「止める」を見分けられるようにする。
    前は次の頼みを作った時点で旗を戻していたので、止めたあと後片付け中の前の回まで旗が消えて最後まで描き続け、
    次の回はその前の回が終わるまで「後片付けを待っています」のまま動かなかった"""

    def __init__(self):
        super().__init__()
        self.count = 0

    def set(self):
        self.count += 1
        super().set()


STOP = _StopFlag()
# 裏の 1 回分は同時に 1 つだけ。止めたあと後片付け中の前の回と、次の回が模型を取り合わない
WORK = threading.Lock()


def check_stop():
    """止める旗が立っていれば Stopped を出す。工程の区切り（状態の知らせ）ごとに呼ぶ"""
    if STOP.is_set():
        raise Stopped("止めました")


def kill_thread(ident: int | None) -> bool:
    """その糸に Stopped を投げ込む。旗を見ない重い処理（模型の読み込み、言葉の模型の答え待ち、検品）でも、
    次に Python の行へ戻った所で止まる。torch の計算や読み込みは短い C の呼び出しの繰り返しなので、1 秒もかからず届く"""
    if not ident:
        return False
    import ctypes
    n = ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(ident), ctypes.py_object(Stopped))
    if n > 1:   # 投げ込み先を間違えたときは取り消す
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(ident), None)
        return False
    return n == 1


DANGER_NOTE = ("描いている途中にメモリが危ないところまで来たので、落ちる前に止めました。作業は自動保存しています。"
               "途中の絵は出力の置き場に残しました。ほかのアプリを閉じるか、描く大きさを小さくしてください")


class Painter:
    """絵の模型で描く。模型は最初の 1 枚のときに 1 回だけ読む。キャンバスの絵を元に描き直すこともできる"""

    # 止める旗は全体で 1 つ（STOP）。立てるのは利用者の「止める」、戻すのは裏の 1 回分を始めるときだけ
    stop = property(lambda self: STOP.is_set(), lambda self, on: STOP.set() if on else None)

    exact_size = False   # 呼び出し側が指定した大きさで描く場合だけ立てる

    def __init__(self, model: str = IMAGE_MODEL, steps: int = 24, size: tuple[int, int] = (832, 1216), guidance: float = 5.0):
        self.model, self.steps, self.size, self.guidance = model, steps, size, guidance
        self._pipe = None
        self._sketch = None
        self._inpaint = None
        self._ref = False   # 参考画像の部品を読んでいるか
        # 参考画像の部品を読んだ pipeline（_pipe か _inpaint）。画像の読み手（image_encoder）は読んだ pipeline にだけ付き、
        # from_pipe で作ったもう一方には写らない。印だけを見て読み直さずに渡すと、読み手の無い側で落ちた
        self._ref_pipe = None
        # 直すときに絵全体を広げる倍率（hires_inpaint）。画素の数は 2.25 倍になるので、1 回の直しの時間もおよそそれだけ延びる
        self.upscale = 1.5
        self.avoid = ""     # 利用者の好みから読み取った、避ける言葉（描かない物に足す）
        self.lora, self.lora_scale = "", 0.8   # 自分の作風の LoRA（模型の置き場の lora の .safetensors）。空なら重ねない
        self._lora_state: dict = {}
        self.lora_note = None
        self.low_memory = False   # メモリが足りないと分かったら True（部品の出し入れ、注意の分割、小さめの大きさで描く）
        self.on_note = None       # 利用者に知らせる一言を渡す先（Studio が進みの知らせにつなぐ）
        self.plan = None          # 描く前のメモリの予算の計画（atelier/ai/memory_budget.py）
        self.placed = None        # 読んだ模型の置き場（cuda / model / sequential / cpu）。読む前は None
        self.partial_dir = None   # メモリが危なくて止めたときに途中の絵を残す所
        # 予算に収まらない模型の退避の段（""、"sequential"、"disk"）。断らずに退避で動かす（_check_budget、memory_retry）
        self.offload = ""

    def _note(self, msg: str):
        if self.on_note is not None:
            try:
                self.on_note(msg)
            except Exception:   # noqa: BLE001  知らせられなくても描く
                pass

    def _weights(self):
        """(重みの GB, 世代, 1 つのファイルか, CPU で 32 ビットか)。予算の見積もりに使う"""
        from atelier.models.catalog import heavy, image_model, is_local
        info = image_model(self.model)
        gb = info.gb or heavy(info)[0]
        if getattr(self, "quantized", False):
            gb *= QUANT_SHARE
        single = bool(info.file) or (is_local(self.model) and Path(self.model).is_file())
        dt = getattr(self, "dtype", None)
        fp32 = dt is not None and "float32" in str(dt)
        return gb, info.family, single, fp32

    def plan_for(self, size=None, b=None, allow_shrink: bool = True):
        """描く前のメモリの予算から、置き方・大きさ・軽くする設定を決める（atelier/ai/memory_budget.py）。
        読んだあとは置き方を替えず、重みは空きから引かれているので数えない"""
        from atelier.ai import memory_budget as mb
        from atelier.models.catalog import family as fam
        gb, family, single, fp32 = self._weights()
        cuda = mb.has_cuda()
        b = b or mb.budget()
        want = native_size(size or self.size, family, trained_area_of(self.model, self._pipe))
        loaded_as = getattr(self, "placed", None) if self._pipe is not None else None
        return mb.choose(gb, want, family, b, cuda, loaded_as=loaded_as, single_file=single, fp32=fp32,
                         light=self.low_memory, step=getattr(fam(family), "multiple", 64),
                         allow_shrink=allow_shrink, quantized=getattr(self, "quantized", False),
                         floor_area=trained_area_of(self.model, self._pipe))

    def memory_guard(self, size=None):
        """読む前に、RAM と VRAM の予算に収まる置き方と大きさを決める。前は空いている RAM だけを見て、GPU に収まる模型でも
        部品の出し入れに替え、かえって RAM を多く使った。今は置き方ごとに RAM と VRAM を別に見積もる。
        軽くした設定を選んだときは利用者に知らせる。どれも収まらなければ plan.ok が False（描く前に止める）"""
        try:
            plan = self.plan_for(size)
        except Exception as e:   # noqa: BLE001  重さが分からない模型は測らない
            self.plan = None
            from atelier.app import debug_log
            debug_log.log("メモリ", f"見積もりができませんでした（{type(e).__name__}: {e}）", mem=True)
            self._note("使うメモリの見積もりができなかったので、標準の設定で描きます。危なくなったら途中で止めて途中の絵を残します")
            return None
        self.plan = plan
        if not plan.ok:
            from atelier.ai import memory_budget as mb
            self.low_memory = True
            self._note(f"空いているメモリ（{mb.budget().free_ram:.1f}GB）では、" + plan.reason)
            return plan
        if plan.light or plan.placement in ("model", "sequential"):
            from atelier.ai import memory_budget as mb
            free = mb.budget().free_ram
            self._note(f"空いているメモリ（{free:.1f}GB）に合わせて、{mb.PLACEMENT_NAME[plan.placement]}"
                       + ("・注意を分ける" if plan.slicing else "") + ("・VAE を分ける" if plan.tiling else "")
                       + ("" if plan.preview else "・途中の絵を出さない")
                       + (f"・{plan.size[0]}×{plan.size[1]} で描いて頼んだ大きさに戻す" if tuple(plan.size) != tuple(plan.want) else "")
                       + " 設定で描きます")
        return plan

    OVER_OK = 1.5   # 予算（空きの 8 割）のこの倍（空きの 1.2 倍）までは、一番軽い設定で描いてみる

    def _check_budget(self, plan, b=None):
        """一番軽い形でも予算を少し超えるだけなら止めずに描く。0.5.15 で見積もりが予算を超えたら描く前に止めるようにしたら、
        空き 8.3GB の予算に 8.6GB の見積もりのような、それまで描けていた模型と大きさも「描けませんでした」になった。
        見積もりは多めに出て、本当に危ないときは描いている途中の見張り（membudget.Watch）が止めて途中の絵を残す。
        大きく超える物（12GB の GPU に 60GB 近い模型）は、読むと落ちるので今までどおり読む前に止める"""
        if plan is None or plan.ok:
            return
        from atelier.app import debug_log as debuglog
        if debuglog.lifted("budget"):   # デバッグモードで外したとき。描いている途中の見張り（membudget.Watch）は残る
            debuglog.log("メモリ", "予算を超える見積もりですが、デバッグモードで止めを外しているので描きます: " + plan.reason, mem=True)
            self.low_memory = True
            return
        from atelier.ai import memory_budget as mb
        b = b or mb.budget()   # 見積もりに使った予算で比べる（測り直すと、見積もりと違う空きで判定していた）
        k = mb.over_ok()   # 設定の「メモリの使い方」で変わる（自動は OVER_OK と同じ 1.5）
        over_ram = plan.ram_peak() > b.ram * k
        over_vram = b.vram > 0 and plan.vram_peak() > b.vram * k
        if (over_ram or over_vram) and mb.mode() == "控えめに動かす":
            raise mb.OverBudget(plan.reason + "。" + plan.lighter)   # 利用者が設定で控えめを選んだときだけ止める
        if over_ram or over_vram:
            # 大きく超えても断らない。層ごとに GPU へ出し入れし（VRAM は数 GB）、入らない重みはディスクへ退避して読む
            self.low_memory = True
            self.offload = self.offload or "sequential"
            self._note(BIG_NOTE)
            return
        self.low_memory = True
        self._note(f"見積もりではメモリが少し足りませんが、一番軽い設定（{plan.size[0]}×{plan.size[1]}）で描きます。"
                   "危なくなったら途中で止めて途中の絵を残します")

    def ready(self) -> bool:
        """模型が手元にそろっているか（取りに行かずに確かめる）"""
        from atelier.models.catalog import is_local
        if is_local(self.model):
            return True
        try:
            from huggingface_hub import snapshot_download
            from atelier.models.catalog import image_model
            info = image_model(self.model)
            snapshot_download(info.hub, cache_dir=str(HUB), local_files_only=True, **info.files)
            if info.file:   # 1 つのファイルの模型は、借りる部品の設定もそろって初めて読める（無いと描く時にネットへ取りに行った）
                from atelier.models.catalog import SINGLE_BASE, single_base_files
                if info.family in SINGLE_BASE:
                    snapshot_download(SINGLE_BASE[info.family], cache_dir=str(HUB), local_files_only=True,
                                      **single_base_files(info.family))
            return True
        except Exception:
            return False

    @property
    def family(self) -> str:
        from atelier.models.catalog import image_model
        return image_model(self.model).family

    def sketch_ready(self, family: str | None = None) -> bool:
        from atelier.models.catalog import family as fam
        if fam(family or self.family).edit:
            return True   # 絵を頼みと一緒に渡す世代は、別の部品が要らない
        try:
            from huggingface_hub import snapshot_download
            repo, files, _ = SKETCH[family or self.family]
            snapshot_download(repo, cache_dir=str(HUB), local_files_only=True, **files)
            return True
        except Exception:
            return False

    def reference_ready(self, family: str | None = None) -> bool:
        """参考画像の部品が手元にあるか（取りに行かずに確かめる）"""
        from atelier.models.catalog import family as fam
        if fam(family or self.family).edit:
            return True
        try:
            from huggingface_hub import snapshot_download
            repo, sub, weight, enc = REFERENCE[family or self.family]
            snapshot_download(repo, cache_dir=str(HUB), local_files_only=True,
                              allow_patterns=[f"{sub}/{weight}", f"{enc}/*"])
            return True
        except Exception:
            return False

    def _use_reference(self, pipe, reference, scale: float, args: dict):
        """参考画像を描く言葉と一緒に渡す。無ければ読んだ部品を外す（外さないと参考画像なしで描けない）"""
        import inspect
        if reference is None:
            if self._ref:
                self._unload_reference(pipe)
            return
        if "ip_adapter_image" not in inspect.signature(pipe.__call__).parameters:
            return   # この描き方（ラフから）は参考画像を受け取れない
        if self._ref and self._ref_holder(pipe) is not pipe:
            # 読んだのは別の pipeline。読んだ方から外してから今の pipeline に読み直す。
            # UNet は両方で共有しているので、外さずに読むと寄せが二重に付く。画像の読み手は捨てずに今の pipeline に渡す
            # （load_ip_adapter は読み手が付いていればディスクから読み直さない。渡さないと、行き来するたびに読み手の重みを読み直す）
            self._drop_reference(pipe, keep=pipe)
        if not self._ref:
            if self.family not in REFERENCE or not hasattr(pipe, "load_ip_adapter"):
                self._note("この模型には参考画像の部品（IP-Adapter）がありません。参考画像なしで描きます")
                return
            repo, sub, weight, enc = REFERENCE[self.family]
            try:
                pipe.load_ip_adapter(repo, subfolder=sub, weight_name=weight, image_encoder_folder=enc, cache_dir=str(HUB))
            except Exception as e:   # 取れない・読めない（通信なし、置き場に無い）。描くのは止めない
                self._note(f"参考画像の部品（IP-Adapter）を読めませんでした（{type(e).__name__}）。参考画像なしで描きます")
                return
            self._ref = True
            self._ref_pipe = pipe
        pipe.set_ip_adapter_scale(scale)
        args["ip_adapter_image"] = reference.convert("RGB")

    def clear_extras(self, pipe, reference=None):
        """描くたびに、前の 1 枚の付け足しを外す。今の頼みで参考画像を渡すときだけ参考画像の部品を残す。
        読んだ模型は使い回すので、前の回に読んだ参考画像の部品（IP-Adapter）が UNet に残ると、
        参考画像を外した次の頼み（とくにラフからの描き方。ここは参考画像を見ない）にも前の絵の寄せが残った。
        LoRA は利用者の設定に合わせて ownstyle.apply が毎回付け外しする。ラフの部品（T2I-Adapter）は別の部品で、読んだ模型には付けない"""
        if reference is None and self._ref:
            self._drop_reference(pipe)
        if hasattr(pipe, "_interrupt"):
            pipe._interrupt = False   # 前の回を止めた旗を部品に残さない（残ると次の回が 1 工程目で抜けうる）

    def _ref_holder(self, pipe):
        """参考画像の部品を読んだ pipeline。覚えていなければ渡された pipeline"""
        held = getattr(self, "_ref_pipe", None)
        return pipe if held is None else held

    def _unload_reference(self, pipe, keep=None):
        """参考画像の部品を、読んだ pipeline から外す。共有の UNet の寄せと、その pipeline の画像の読み手が両方外れる。
        from_pipe で作ったほかの部品（直す・描き重ねる）は、作った時点の画像の読み手を写して持つ。読んだ pipeline から
        外しただけでは写しがメモリに残り、次に読むと読み手が 2 つになったので、同じ読み手の写しも外す。
        keep の pipeline（今から読み直す部品）にだけは読み手を渡したまま残す"""
        holder = self._ref_holder(pipe)
        parts = {name: getattr(holder, name, None) for name in ("image_encoder", "feature_extractor")}
        holder.unload_ip_adapter()
        for other in (self._pipe, self._inpaint, getattr(self, "_img2img", None)):
            if other is None or other is holder:
                continue
            for name, part in parts.items():
                if part is None or getattr(holder, name, None) is not None:
                    continue   # 読んだ pipeline でも外れなかった部品（safety_checker の使う feature_extractor）は残す
                if other is keep and hasattr(other, name):
                    setattr(other, name, part)
                elif getattr(other, name, None) is part:
                    setattr(other, name, None)
        self._ref = False
        self._ref_pipe = None

    def _drop_reference(self, pipe, keep=None):
        """_unload_reference の、外せない版でも描くのを続ける形"""
        try:
            self._unload_reference(pipe, keep)
        except Exception:   # noqa: BLE001  外せない版でも描くのは続ける
            self._ref = False
            self._ref_pipe = None

    def loaded(self) -> bool:
        return any(x is not None for x in (self._pipe, self._sketch, self._inpaint))

    def unload(self):
        """読んだ模型をメモリから降ろす。次に描くときに読み直す"""
        self._pipe = self._sketch = self._inpaint = None
        self._img2img = self._img2img_of = None   # 描き重ねの部品も一緒に手放す
        self._ref = False
        self._ref_pipe = None
        self._lora_state = {}
        self.placed = None
        from atelier.ai.memory_budget import released
        released(("painter", id(self)))
        release_memory()

    def load(self, size=None):
        if self._pipe is None:
            plan = self.memory_guard(size)
            if self.offload == "sequential":
                self.offload = ""   # 予算から決め直す（前の大きな模型の退避を、次の小さな模型に持ち越さない）
            self._check_budget(plan)   # 収まらないなら、読む前に止める（読んでから足りないと分かると、もう山の途中）
            from atelier.ai.memory_budget import exclusive
            exclusive(("painter", id(self)), self.unload)   # 模型はいつも 1 つだけ。ほかの模型を降ろしてから読む
            self._pipe = self._read()
            try:
                if plan is not None and tuple(plan.want) != self._native_want(size):
                    self.memory_guard(size)   # 置き場に設定が無く、読んでから学んだ大きさが分かったときは、その大きさで決め直す
                self._cpu_dtype_fix()
                from atelier.models.catalog import image_model
                use_vpred(self._pipe, image_model(self.model)) or use_scheduler(self._pipe, image_model(self.model))
                self._place(self._pipe)
            except BaseException:
                # 読んだあとの置き方の途中で落ちた（止めた・GPU へ載せられなかった）模型を持ったままにしない。
                # 持ったままだと、次の頼みが置き方の決まっていない模型をそのまま使い回し、毎回同じ所で落ちて描けなかった
                self.unload()
                raise
        return self._pipe

    def _native_want(self, size=None):
        from atelier.models.catalog import image_model
        return tuple(native_size(size or self.size, image_model(self.model).family, trained_area_of(self.model, self._pipe)))

    def _read(self):
        """模型を読む。形（1 つのファイル、Hugging Face の部品のフォルダー、手で置いたフォルダー）と世代で、部品と引数を決める"""
        import torch
        import diffusers
        from atelier.models.catalog import SINGLE_BASE, NEW, family as fam, image_model, is_local
        info = image_model(self.model)
        fam_name = info.family
        if fam_name == "unknown":
            raise Unsupported("手で置いた模型の形を見分けられませんでした。SDXL・SD1.5・FLUX.1・SD3.5 の .safetensors か、"
                              "model_index.json のある diffusers のフォルダーを置いてください")
        f = fam(fam_name)
        gpu = torch.cuda.is_available()
        # GPU では世代に合う型（SD 系は float16、新しい世代は bf16）。CPU では、bf16 の速さとメモリの量で決める（cpu_dtype）
        dtype = gpu_dtype(fam_name) if gpu else cpu_dtype(info.gb or 7)
        self.dtype = dtype
        self.quantized = False
        extra = {"safety_checker": None, "requires_safety_checker": False} if fam_name == "sd15" else {}
        cls = getattr(diffusers, f.pipeline, None)
        if cls is None:
            raise Unsupported(f"{f.name} の模型を読む部品（diffusers の {f.pipeline}）がありません。"
                              "絵を描く部品（diffusers）が古いので、入れ直してください")
        local = is_local(self.model)
        if (local and Path(self.model).is_file()) or info.file:
            # 1 つのファイル（.safetensors）。見分けた世代の部品で読み、部品の設定は元の模型から借りる（SINGLE_BASE）。
            # cache_dir を渡さないと、借りた設定が利用者の家の既定の置き場に別に入り、模型の置き場（HUB）にそろわなかった
            if not hasattr(cls, "from_single_file"):
                raise Unsupported(f"{f.name} の模型は 1 つのファイルの形では読めません。部品のフォルダー（diffusers の形）の模型を使ってください")
            if local:
                path = self.model
            else:
                from huggingface_hub import hf_hub_download
                path = hf_hub_download(info.hub, info.file, cache_dir=str(HUB))
            kw = dict(torch_dtype=dtype, cache_dir=str(HUB), **extra)
            if fam_name in SINGLE_BASE:
                kw["config"] = SINGLE_BASE[fam_name]
            try:
                return cls.from_single_file(path, **kw)
            except (OSError, ValueError) as e:
                if not local or fam_name not in SINGLE_BASE or self._has_base(fam_name):
                    raise
                # 手で置いた模型は、借りる部品を先に取っていない。前は通信の失敗の英語の文だけが出て、何が足りないか分からなかった
                raise Unsupported(f"この模型を読むための部品（{SINGLE_BASE[fam_name]}）が手元に無く、取りに行けませんでした。"
                                  "ネットにつないで、もう一度描いてください。1 度取れば、次からはつながなくても描けます") from e
        # 部品のフォルダー。読む間のメモリの山を下げる（low_cpu_mem_usage）。大きい模型は GPU に入らなければ本体を 4 ビットに縮めて読む
        kw = dict(torch_dtype=dtype, low_cpu_mem_usage=True, **extra)
        if not local:
            kw["cache_dir"] = str(HUB)
        plan = getattr(self, "plan", None)
        self._direct = bool(gpu and plan is not None and plan.placement == "cuda")
        if self._direct:
            kw["device_map"] = "cuda"   # 全部を GPU に載せるときは GPU へ直に読む（RAM に模型全体を並べない）
        if fam_name in ("sdxl", "sd15"):
            if info.variant and not local:
                kw["variant"] = info.variant
            cls = diffusers.AutoPipelineForText2Image
        elif fam_name in NEW and gpu:
            q = quant_config(info, dtype)
            if q is not None:
                kw["quantization_config"] = q
                self.quantized = True
        return cls.from_pretrained(self.model, **kw)

    @staticmethod
    def _has_base(family_name: str) -> bool:
        """1 つのファイルの模型が借りる部品が、手元にそろっているか"""
        from huggingface_hub import snapshot_download
        from atelier.models.catalog import SINGLE_BASE, single_base_files
        try:
            snapshot_download(SINGLE_BASE[family_name], cache_dir=str(HUB), local_files_only=True, **single_base_files(family_name))
            return True
        except Exception:
            return False

    def _cpu_dtype_fix(self):
        """CPU で bf16 で読んだときに、bf16 の遅い CPU なら本体だけ float32 に替える（cpu_upcast）。替えられなければ遅い形だと知らせる"""
        if "bfloat16" not in str(getattr(self, "dtype", "")):
            return
        from atelier.models.catalog import image_model
        try:
            if cpu_upcast_fits(image_model(self.model).gb or 7) and cpu_upcast(self._pipe, self._note):
                # 本体が float32 になったので、予算の見積もりも float32 で計算する。
                # 直さないと _weights() が bf16 の重みで見積もり、直しの 1.5 倍が「収まる」と判定されて
                # 分割なしで描き、16GB の機械で OOM キラーに殺された（Actions 45593722018、exit 137）。
                import torch
                self.dtype = torch.float32
                return
            note = dtype_note(self.dtype)
        except Exception:   # noqa: BLE001  替えられなくても bf16 のまま描く
            return
        if note:
            self._note(note)   # 遅い形で描くときは、進みの欄に必ず出す

    def _place(self, pipe):
        """GPU のメモリに合わせて置き方を決める（diffusers の公式の方法）。
        模型が GPU のメモリに収まれば全部を載せ、収まらなければ、部品を使う間だけ載せる（enable_model_cpu_offload）。
        どちらでも、最後に絵にする所（VAE）は分けて作り、メモリの山を下げる"""
        import torch
        plan = getattr(self, "plan", None)
        self.placed = "cpu"
        if torch.cuda.is_available():
            # 置き方は描く前の予算の計画（memory_guard）で決めてある。計画が無い（重さの分からない模型）ときだけ前の決め方を使う
            if plan is not None and plan.ok:
                self.placed = plan.placement if plan.placement != "cpu" else "sequential"
            else:
                from atelier.models.catalog import heavy, image_model
                free, _total = torch.cuda.mem_get_info()
                info = image_model(self.model)
                need = info.gb * (QUANT_SHARE if getattr(self, "quantized", False) else 1.0)
                self.placed = placement(free / 1e9, need * 1.2, heavy(info)[0] * 0.9)
            if getattr(self, "offload", ""):
                self.placed = "sequential"   # 予算を超える模型は、層ごとに出し入れする（_check_budget、memory_retry）
            if self.placed == "sequential" and getattr(self, "quantized", False):
                self.placed = "model"   # 4 ビットに縮めた部品は層ごとの出し入れができない（bitsandbytes）。部品ごとに出し入れする
            if self.placed == "cuda":
                if not getattr(self, "_direct", False):
                    pipe.to("cuda")
            elif self.placed == "model":
                pipe.enable_model_cpu_offload()
            elif getattr(self, "offload", "") != "disk":   # ディスクへの退避は _disk_offload が層ごとに GPU へ載せる
                pipe.enable_sequential_cpu_offload()
        if getattr(self, "offload", "") == "disk":
            self._disk_offload(pipe)
        self.lighten(pipe, plan)
        if getattr(self, "channels_last", False):
            # 畳み込みの多い部品（UNet と VAE）のメモリの並びを替える。計算の中身は同じで、CPU では畳み込みが速くなることがある。
            # 速くなるかは Actions の測り（atelier/bench/performance_bench.py）で決める
            for name in ("unet", "vae"):
                part = getattr(pipe, name, None)
                if part is not None and hasattr(part, "to"):
                    try:
                        part.to(memory_format=torch.channels_last)
                    except Exception:   # noqa: BLE001  並びを替えられない部品はそのまま
                        pass

    def _disk_offload(self, pipe):
        """重みをディスクへ退避し、使う層だけを読み込む（diffusers の group offload、offload_to_disk_path）。
        RAM に模型全体が入らない PC でも動かすため。使えない版の diffusers や部品はそのまま（層ごとの出し入れだけ）"""
        import torch
        on = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        root = HUB.parent / "offload" / str(id(self))
        for name in ("transformer", "unet", "text_encoder", "text_encoder_2", "text_encoder_3"):
            part = getattr(pipe, name, None)
            if part is None or not hasattr(part, "enable_group_offload"):
                continue
            try:
                (root / name).mkdir(parents=True, exist_ok=True)
                part.enable_group_offload(onload_device=on, offload_device=torch.device("cpu"), offload_type="leaf_level",
                                          offload_to_disk_path=str(root / name))
                self.placed = "disk"
            except Exception:   # noqa: BLE001  退避できない部品は層ごとの出し入れのまま
                pass
        if on.type == "cuda":   # 退避しない小さい部品（VAE など）は GPU に置く（置き場がそろわないと計算できない）
            for name in ("vae", "image_encoder"):
                part = getattr(pipe, name, None)
                if part is not None and hasattr(part, "to"):
                    try:
                        part.to(on)
                    except Exception:   # noqa: BLE001
                        pass

    def lighten(self, pipe, plan=None, slicing=None, tiling=None):
        """計画に合わせて、VAE の分割（区画と 1 枚ずつ）を入れる。品質はほぼ変わらず、山だけが下がる。要らないときは入れない（分けると遅くなる）。

        注意の分割は、計画が頼んでも入れず、メモリが本当に足りなかったあと（low_memory）だけ入れる。今の torch の注意の計算
        （scaled_dot_product_attention）は初めから山が低く、分割を足すとひどく遅くなると diffusers の文書が書いている
        （enable_attention_slicing の注意書き）。前は計画が頼むたびに入れて外さず、1.5 倍の描き込みの 1 歩が 50 秒かかった（B-900）"""
        slicing = self.low_memory if slicing is None else slicing
        tiling = (plan.tiling if plan is not None else True) if tiling is None else tiling
        vae = getattr(pipe, "vae", None)
        for name in ("enable_tiling", "enable_slicing") if tiling else ():
            if vae is not None and hasattr(vae, name):
                try:
                    getattr(vae, name)()
                except Exception:
                    pass   # 分けられない VAE もある（その時はそのまま）
        if slicing and hasattr(pipe, "enable_attention_slicing"):
            try:
                pipe.enable_attention_slicing()   # 注意の計算を分けて、描く途中のメモリの山を下げる
                self._sliced = True
            except Exception:   # noqa: BLE001  分けられない描き方もある
                pass
        elif not slicing and getattr(self, "_sliced", False) and hasattr(pipe, "disable_attention_slicing"):
            # 本体（UNet）は描く・直すで共有しているので、1 度分けると、そのあとの描画も直しも遅いままになる
            pipe.disable_attention_slicing()
            self._sliced = False

    def paint(self, prompt: str, seed: int, on_step=None, base=None, strength: float = 1.0, size=None, on_preview=None,
              reference=None, ref_scale: float = 0.6):
        """メモリが足りずに落ちたら、少ないメモリの設定で 1 回だけ描き直す（memory_retry）"""
        return memory_retry(self, lambda: self._paint(prompt, seed, on_step, base, strength, size, on_preview, reference, ref_scale),
                            self._note)

    def _paint(self, prompt: str, seed: int, on_step=None, base=None, strength: float = 1.0, size=None, on_preview=None,
               reference=None, ref_scale: float = 0.6):
        """base（PIL のラフ）を渡すと、その線の形に沿って描く。strength が大きいほどラフに沿う。
        reference（PIL）を渡すと、その絵の絵柄や雰囲気を借りる。ref_scale が大きいほど寄せる"""
        was_loaded = self._pipe is not None
        from atelier.ai import memory_budget as mb
        self.stages = st = mb.Stages()
        try:
            with st.stage("読み込み" if not was_loaded else "読み込み（読んだ模型を使い回す）"):
                pipe = self.load(size)
            return self._paint_measured(pipe, was_loaded, prompt, seed, on_step, base, strength, size, on_preview,
                                        reference, ref_scale)
        finally:
            st.close()

    def _paint_measured(self, pipe, was_loaded, prompt, seed, on_step, base, strength, size, on_preview, reference, ref_scale):
        # 読んだあとも 1 枚ごとに予算を見直す（ほかのアプリが空きを使ったかもしれない）。置き方は替えず、大きさと軽さを決める。
        # 本体を 4 ビットに縮めたかは読んでから分かるので、縮めた模型は読んだ直後にも見直す
        again = was_loaded or getattr(self, "quantized", False)
        plan = self.memory_guard(size) if (again and self.placed is not None) else getattr(self, "plan", None)
        self._check_budget(plan)
        if plan is not None:
            self.lighten(pipe, plan)
            if not plan.preview:
                on_preview = None   # 途中の絵をやめる
        from atelier.ai import memory_budget as mb
        release_memory()   # 描き始める前に、前の描画や降ろした模型の分を返してから空きを測る
        watch = mb.Watch(mb.budget(), release=release_memory) if plan is not None else None
        self._watch = watch   # 復号の前にも見る（_ease_decode）
        self._danger = False
        self._last_latents = None
        self.clear_extras(pipe, reference if base is None else None)
        # LoRA は模型の世代が合う物だけを重ねる（atelier/ai/lora.py）。きっかけの言葉は描く言葉に足さない（頼みに言葉を足さない決まり）。
        # 足す言葉は、LoRA の欄のツールチップに出す
        from atelier.ai import lora as loralib
        from atelier.models.catalog import image_model as _im
        self.lora_note = loralib.apply(pipe, self.lora, self.lora_scale, self._lora_state, _im(self.model).family)
        if self.lora_note:
            self._note(self.lora_note)
        steps = self.steps
        total = steps
        lightened = []

        def step(p, i, _t, kw):
            progress_watch.beat()   # 拡散の 1 歩は進み。止まった見張りはここから数え直す
            if self.stop:
                p._interrupt = True
            if on_step:
                on_step(i + 1, total)
            lat = kw.get("latents")
            level = watch.level if watch is not None else "ok"
            if level == "danger":   # 危ないところまで来た。VAE の復号（次の山）に進まず、ここで抜けて途中の絵を残す
                self._danger = True
                self._last_latents = lat
                raise mb.MemoryDanger(DANGER_NOTE)
            if level == "near" and not lightened:   # 予算に近づいた。次の段階（残りの工程と VAE の復号）の前に軽い設定へ落とす
                lightened.append(1)
                self.lighten(p, None, slicing=True, tiling=True)
                self._note("メモリが予算に近づいたので、注意と VAE を分け、途中の絵を止めて描き続けます")
            if level != "ok":
                return kw
            if on_preview is not None and getattr(lat, "ndim", 0) == 4 and lat.shape[1] == 4:   # SD 系の形だけ（DiT の詰めた形は色に直せない）
                try:
                    on_preview(latent_preview(kw["latents"], sdxl=hasattr(p, "text_encoder_2")))
                except Exception:
                    pass   # 途中の絵が作れなくても描くのは続ける
            return kw

        from atelier.models.catalog import family as fam, image_model
        info = image_model(self.model)
        f = fam(info.family)
        asked = tuple(size or self.size)
        size = native_size(asked, info.family, trained_area_of(self.model, pipe))
        # SDXL は学んだ大きさで描いて、頼んだ大きさ（キャンバス）に戻す。新しい世代は今までどおり学んだ大きさのまま返す
        want = asked if info.family == "sdxl" else size
        exact = getattr(self, "exact_size", False) and base is None
        if exact:
            # 呼び出し側が解像度を明示した回は、学んだ大きさに丸めず指定の画素数で返す
            size = want = asked
        elif plan is not None and base is None and not f.edit:
            size = tuple(plan.size)   # 予算に収まる大きさで描いて、頼んだ大きさに戻す（キャンバスの大きさは変えない）
        elif self.low_memory and base is None:
            size = low_memory_size(size, info.family)
        args = prompt_args(info, f, prompt, self.avoid, steps, self.guidance, seed, pipe)
        from atelier.files import sent
        sent.record("描く", args.get("prompt"), args.get("negative_prompt"), prompt_2=args.get("prompt_2"))
        import inspect
        if "callback_on_step_end" in inspect.signature(pipe.__call__).parameters:
            args["callback_on_step_end"] = step
        if base is not None and not f.sketch:
            raise Unsupported(f"{f.name} の模型は、ラフから描く部品がまだありません。「新規」で描くか、SDXL の模型に替えてください")
        if reference is not None and not f.reference:
            raise Unsupported(f"{f.name} の模型は、参考画像をまだ使えません。参考画像を外すか、SDXL の模型に替えてください")
        if watch is not None:
            watch.__enter__()
        try:
            return self._timed_body(pipe, info, f, prompt, args, size, want, base, strength, reference, ref_scale, step, steps)
        except mb.MemoryDanger as e:
            saved = self._save_partial(want, info)
            if saved is None:
                raise
            raise mb.MemoryDanger(f"{e}（途中の絵: {saved}）") from e
        finally:
            if watch is not None:
                watch.__exit__(None, None, None)
            release_memory()   # 描き終えたら、途中の値（latents、復号の山）の分を返す。返さないと次の 1 枚まで RSS が高いまま残った

    def _ease_decode(self, vae):
        """復号の前に空きを見て、少なければ分けて復号する。拡散の見張りは 1 歩ごとにしか見ないので、最後の歩のあとの
        復号の山でメモリが尽きると、torch の中で落ちて途中の絵も残らなかった。描き終えた絵を捨てずに、山だけを低くする"""
        watch = getattr(self, "_watch", None)
        if watch is None or watch.level == "ok":
            return
        for name in ("enable_slicing", "enable_tiling"):
            ease = getattr(vae, name, None)
            if callable(ease):
                ease()
        import gc
        gc.collect()
        self._note("メモリの空きが少ないので、絵への変換を分けて行います")

    def _timed_body(self, pipe, info, f, prompt, args, size, want, base, strength, reference, ref_scale, step, steps):
        """描く本体と VAE の復号を分けて測る。復号の秒と山は、vae.decode を包んで測る（絵は変えない）"""
        import time
        st = self.stages
        vae = getattr(pipe, "vae", None)
        took = []
        orig = getattr(vae, "decode", None) if vae is not None else None
        if callable(orig):
            def decode(*a, **k):
                self._ease_decode(vae)
                with st.stage("VAE の復号"):
                    t = time.perf_counter()
                    try:
                        return orig(*a, **k)
                    finally:
                        took.append(time.perf_counter() - t)
            vae.decode = decode
        t0 = time.perf_counter()
        peak0 = mb_rss()
        try:
            out = self._paint_body(pipe, info, f, prompt, args, size, want, base, strength, reference, ref_scale, step, steps)
        finally:
            if callable(orig):
                try:
                    del vae.decode   # 包みを外す（インスタンスの属性だけを消し、元の関数に戻す）
                except AttributeError:
                    vae.decode = orig
        body = time.perf_counter() - t0 - sum(took)
        st.rows.insert(len(st.rows) - len(took), ("描く本体（" + f"{size[0]}×{size[1]}、{steps} 工程）", round(body, 2),
                                                  round(max(peak0, st._peak), 2), 0.0))
        return out

    def _save_partial(self, want, info):
        """危ないところで止めたときの途中の絵（latents を色に直しただけ。VAE は通さない）を出力の置き場に残す"""
        lat = getattr(self, "_last_latents", None)
        where = getattr(self, "partial_dir", None)
        if lat is None or where is None or getattr(lat, "ndim", 0) != 4 or lat.shape[1] != 4:
            return None
        try:
            from PIL import Image
            img = latent_preview(lat, sdxl=info.family != "sd15").resize(tuple(want), Image.LANCZOS)
            Path(where).mkdir(parents=True, exist_ok=True)
            path, n = Path(where) / "memory-stop-partial.png", 1
            while path.exists():   # 前の回の途中の絵を上書きしない
                n += 1
                path = Path(where) / f"memory-stop-partial-{n}.png"
            img.save(path)
            return path
        except Exception:   # noqa: BLE001  残せなくても止めるのは止める
            return None

    def _paint_body(self, pipe, info, f, prompt, args, size, want, base, strength, reference, ref_scale, step, steps):
        if f.edit and (base is not None or reference is not None):
            # 絵を頼みと一緒に渡す世代（FLUX.2 klein）。ラフと参考画像は絵だけを渡し、言葉は頼みの訳だけにする
            w, h = size
            pics = [p.convert("RGB").resize((w, h)) for p in (base, reference) if p is not None]
            # 渡す言葉は頼みの訳だけにする（下描きや参考画像の扱いを英語の文で足すと、頼んでいない言葉が模型に渡った）
            args["prompt"] = args.get("prompt", prompt)
            out = pipe(image=pics if len(pics) > 1 else pics[0], width=w, height=h, **args).images[0]
            if self.stop:
                raise Stopped("止めました")
            return out
        if base is not None:
            if self._sketch is None:
                from diffusers import StableDiffusionAdapterPipeline, StableDiffusionXLAdapterPipeline, T2IAdapter
                repo, _files, variant = SKETCH[info.family]
                adapter = T2IAdapter.from_pretrained(repo, variant=variant, torch_dtype=pipe.unet.dtype, cache_dir=str(HUB))
                keep = ("vae", "text_encoder", "text_encoder_2", "tokenizer", "tokenizer_2", "unet", "scheduler")
                parts = {k: v for k, v in pipe.components.items() if k in keep}
                # 読んだ模型の部品をそのまま渡す（模型を 2 度読まない）
                if info.family == "sd15":
                    self._sketch = StableDiffusionAdapterPipeline(**parts, adapter=adapter.to(pipe.device), safety_checker=None,
                                                                  feature_extractor=None, requires_safety_checker=False)
                else:
                    self._sketch = StableDiffusionXLAdapterPipeline(**parts, adapter=adapter.to(pipe.device))
            w, h = size
            sketch = sketch_lines(base, (w, h))
            pass   # ラフの線を描かせない打ち消しも、頼んでいないので足さない
            args.pop("callback_on_step_end", None)

            def old_step(i, t, latents):   # この描き方は古い形の途中報告だけを受ける。止めるときは例外で抜ける
                if self.stop:
                    raise Stopped("止めました")
                step(self._sketch, i, t, {"latents": latents})
            out = self._sketch(image=sketch, width=w, height=h, adapter_conditioning_scale=strength,
                               adapter_conditioning_factor=1.0, callback=old_step, callback_steps=1, **args).images[0]
        else:
            w, h = size
            self._use_reference(pipe, reference, ref_scale, args)
            out = pipe(width=w, height=h, **args).images[0]
        if self.stop:
            raise Stopped("止めました")
        if out.size != tuple(want) and (base is None or info.family == "sdxl") and not f.edit:
            from PIL import Image
            out = out.resize(tuple(want), Image.LANCZOS)
        return out

    def redraw(self, prompt: str, seed: int, image, mask, strength: float = 0.45, on_step=None, reference=None,
               ref_scale: float = 0.6, clean: bool = False, max_scale=None, sharp: bool = False):
        return memory_retry(self, lambda: self._redraw(prompt, seed, image, mask, strength, on_step, reference, ref_scale, clean, max_scale, sharp),
                            self._note)

    def _redraw(self, prompt: str, seed: int, image, mask, strength: float = 0.45, on_step=None, reference=None,
                ref_scale: float = 0.6, clean: bool = False, max_scale=None, sharp: bool = False):
        """image（PIL）の mask（PIL の L、白が直す所）の中だけを、元の絵を土台に少しだけ直して返す（微調整）。

        絵全体を upscale 倍（既定 1.5 倍）に広げて描かせ、元の大きさに戻して直す所だけを重ねる（hires_inpaint）。直す所の外の画素は 1 つも変えない。
        直す所を切り出して別に描いて貼る形も、絵全体を描き直す形もとらない（どちらも元の絵が崩れた）。
        max_scale は広げる倍率の上限。Pro の工程の直しは 1.0（標準の画質）を渡し、広げて描くのは仕上げの前の 1 度だけにする
        （phases.py の _Replayed.draft_scale と polish）。範囲の直しの赤ペンと AI モードは渡さず、広げて描く。
        sharp は、広げるときに線を保つ拡大（atelier/ai/upscale.py）を使う。
        strength が小さいほど元の絵に近いまま直す。足りなければ同じ所をもう一度直す。
        clean でも囲みを丸ごと消さず、強さも上げない（redraw_base の訳を見る）。
        """
        import torch
        from atelier.models.catalog import family as fam, image_model
        info = image_model(self.model)
        if not fam(info.family).inpaint:
            raise Unsupported(f"{fam(info.family).name} の模型は、範囲の直しがまだできません。直すときは SDXL の模型に替えてください")
        pipe = self.load()
        if self._inpaint is None:
            from diffusers import AutoPipelineForInpainting
            self._inpaint = AutoPipelineForInpainting.from_pipe(pipe)   # 読んだ模型の部品をそのまま使う
        image = redraw_base(image, mask, clean)
        # 工程の数 × 強さが 1 に届かないと、diffusers は「the number of pipelinesteps is 0」で止まる。
        # 工程の少ない模型（2 工程）や設定で工程を減らしたとき、顔を整える（0.3）・低い強さで仕上げる（0.25）が毎回落ちたので、
        # 直す工程が少なくとも 1 つ残る数まで増やす
        steps = max(self.steps, math.ceil(1 / strength)) if strength > 0 else self.steps
        # 描くときと同じ札の頼み方（質のタグ、CLIP の長さ、CLIP skip）で直す。直しだけ別の頼み方にすると、絵柄がずれた
        args = dict(prompt=fit_tokens(getattr(pipe, "tokenizer", None), "", english_only(prompt), ""),
                    negative_prompt=negative_for(info, self.avoid),
                    num_inference_steps=steps, guidance_scale=self.guidance, strength=strength,
                    generator=torch.Generator("cpu").manual_seed(seed))
        if info.rescale:
            args["guidance_rescale"] = info.rescale
        from atelier.files import sent
        sent.record("直す", args.get("prompt"), args.get("negative_prompt"))
        if clip_skip_arg(info, info.family):
            args["clip_skip"] = clip_skip_arg(info, info.family)
        total = max(1, int(steps * strength))

        def step(p, i, _t, kw):
            progress_watch.beat()   # 拡散の 1 歩は進み
            if self.stop:
                p._interrupt = True
            if on_step:
                on_step(min(i + 1, total), total)
            return kw
        args["callback_on_step_end"] = step

        def run(base, mask_in):
            out = self._inpaint(image=base, mask_image=mask_in, width=base.width, height=base.height, **args).images[0]
            if self.stop:
                raise Stopped("止めました")
            return out
        # 広げる倍率は、学んだ大きさに合わせた大きさを土台にする。キャンバスの大きさから 1.5 倍にすると、小さく学んだ模型では
        # 1 歩が約 540 秒かかった。普通の SDXL では学んだ大きさ ≒ キャンバスなので、今までどおり 1.5 倍になる
        nw, nh = native_size(image.size, info.family, trained_area_of(self.model, pipe))
        fit = ((nw * nh) / (image.size[0] * image.size[1])) ** 0.5
        # 予算は、実際に描く大きさで見る。画素を増やした絵を直すとき、絵の大きさのまま見積もると、描けるのに止めた
        scale = self.redraw_scale((nw, nh) if fit < 1.0 else image.size, most=max_scale) * min(1.0, fit)
        if max_scale is not None:
            # 広げる倍率の上限の指定（呼ぶ側が指定したときだけ）
            scale = min(scale, max_scale)
        self.lighten(self._inpaint, getattr(self, "redraw_plan", None))   # 参考画像の部品より先。分割の出し入れは、本体の注意の部品を置き換える
        self._use_reference(self._inpaint, reference, ref_scale, args)
        return hires_inpaint(image, mask, run, scale, self._widen if sharp else None)

    def _widen(self, image, size):
        """線を保ったまま size に広げる。拡大の部品を取れないとき（通信が無い）は None を返し、普通の引き伸ばしに任せる"""
        from PIL import Image
        from atelier.ai import upscale
        try:
            return upscale.upscale(image, 2).resize(size, Image.LANCZOS)
        except Exception as e:   # noqa: BLE001  拡大の部品が無くても、描き込みは続けられる
            self._note(f"線を保つ拡大を使えなかったので、普通の引き伸ばしで描き込みます（{type(e).__name__}）")
            return None

    def refine(self, prompt: str, seed: int, image, strength: float = 0.5, on_step=None, on_preview=None):
        """絵全体を土台にして描き重ねる（絵から絵）。線に沿う部品（T2I-Adapter）や範囲の直し（inpaint）の無い世代
        （FLUX.1、SD3、Qwen-Image など）でも、工程に分けて描けるようにする。渡す言葉は頼みの訳だけ"""
        return memory_retry(self, lambda: self._refine(prompt, seed, image, strength, on_step, on_preview), self._note)

    def _refine(self, prompt, seed, image, strength, on_step, on_preview):
        import torch
        from atelier.models.catalog import family as fam, image_model
        info = image_model(self.model)
        f = fam(info.family)
        pipe = self.load()
        # 描き重ねは参考画像を渡さない。UNet は描く・直す部品と共有しているので、前の回の参考画像の部品（IP-Adapter）を
        # 残したまま呼ぶと、diffusers の UNet は image_embeds が無いと言って止まる。描き重ねる部品を組む前に外す
        # （外してから組めば、from_pipe が画像の読み手の写しを作らない）
        self.clear_extras(pipe)
        if getattr(self, "_img2img", None) is None or getattr(self, "_img2img_of", None) is not pipe:
            from diffusers import AutoPipelineForImage2Image
            self._img2img = AutoPipelineForImage2Image.from_pipe(pipe)   # 読んだ模型の部品をそのまま使う（読み直さない）
            self._img2img_of = pipe
        steps = max(self.steps, math.ceil(1 / strength)) if strength > 0 else self.steps
        args = dict(prompt=english_only(prompt), num_inference_steps=steps, strength=strength,
                    generator=torch.Generator("cpu").manual_seed(seed))
        if f.negative:
            args["negative_prompt"] = negative_for(info, self.avoid)
            args["guidance_scale"] = self.guidance
        from atelier.files import sent
        sent.record("描き重ねる", args.get("prompt"), args.get("negative_prompt"))
        total = max(1, int(steps * strength))

        def step(p, i, _t, kw):
            progress_watch.beat()   # 拡散の 1 歩は進み
            if self.stop:
                p._interrupt = True
            if on_step:
                on_step(min(i + 1, total), total)
            return kw
        args["callback_on_step_end"] = step
        from PIL import Image
        src = image.convert("RGB")
        # 模型の学んだ大きさで描き、元の大きさに戻す。キャンバスの大きさのまま渡すと、小さく学んだ模型（256×256）では
        # 1 歩が工程 2 の数十倍（約 150 秒）かかった。普通の SDXL では元の大きさのまま（native_size が変えない）
        tw, th = native_size(src.size, info.family, trained_area_of(self.model, pipe))
        base = src.resize((tw, th), Image.LANCZOS) if (tw, th) != src.size else src
        out = self._img2img(image=base, width=tw, height=th, **args).images[0]
        if out.size != src.size:
            out = out.resize(src.size, Image.LANCZOS)
        if self.stop:
            raise Stopped("止めました")
        if on_preview is not None:
            out.info[REFINE_TAG] = True   # 完成した現状の絵だと分かるよう印を付ける（窓がポップアップに先に出さないため）
            on_preview(out)
        return out

    def _redraw_fit(self, size, b=None, most=None):
        """直すときに絵全体を広げる倍率を大きい順（1.5 → 1.25 → 1.0）に見積もり、予算に収まる初めの（倍率, 計画）を返す。
        most は広げる倍率の上限。広げない直しを、広げるときの重い計画で描かない（B-900）。
        どれも収まらなければ（None, 1.0 倍の計画）。見積もるだけで、計画も知らせも変えない"""
        from atelier.ai import memory_budget as mb
        gb, family, single, fp32 = self._weights()
        b = b or mb.budget()
        cuda = mb.has_cuda()
        loaded_as = getattr(self, "placed", None) if self._pipe is not None else None
        plan = None
        top = self.upscale if most is None else max(1.0, min(self.upscale, most))
        for k in sorted({top, min(top, 1.25), 1.0}, reverse=True):
            sw, sh = int(round(size[0] * k)), int(round(size[1] * k))
            sz = (sw + (-sw % 8), sh + (-sh % 8))
            plan = mb.choose(gb, sz, family, b, cuda, loaded_as=loaded_as, single_file=single, fp32=fp32,
                             light=self.low_memory, allow_shrink=False, quantized=getattr(self, "quantized", False))
            if plan.ok:
                return k, plan
        return None, plan

    def redraw_scale(self, size, b=None, most=None):
        """直すときに絵全体を広げる倍率を、予算に収まる所まで下げる（1.5 → 1.25 → 1.0）。
        直す所を切り出して貼り戻す形は元の絵が崩れたのでとらない。絵全体を渡したまま、広げる量で山を抑える。
        1.0 でも収まらなければ、描く前に止める"""
        from atelier.ai import memory_budget as mb
        b = b or mb.budget()
        k, plan = self._redraw_fit(size, b, most)
        self.redraw_plan = plan
        if k is None:
            self._check_budget(plan, b)
            return 1.0
        if k < (self.upscale if most is None else max(1.0, min(self.upscale, most))):
            self._note(f"メモリの予算に合わせて、直すときに広げる倍率を {self.upscale} から {k} に下げます")
        return k

    def redraw_enlarges(self, size, b=None) -> bool:
        """直すときに、絵を広げて描けるか。メモリの予算で 1.0 倍まで下がる機械では、同じ大きさのまま描くことになる。
        仕上げの前の高画質の描き込みが、始める前に聞く（同じ大きさで描き込むと、絵は細かくならず、目や取っ手の形だけが変わった。
        帳簿 B-888）。見積もるだけで、計画も知らせも変えない"""
        k, _plan = self._redraw_fit(size, b)
        return k is not None and k > 1


def mb_rss() -> float:
    from atelier.ai.memory_budget import rss_gb
    return rss_gb()


def redraw_base(image, mask, clean: bool = False):
    """囲みの描き直しに渡す土台。clean（消してから描く）でも、囲みを丸ごと消さずに元の絵をそのまま土台にし、
    呼んだ側の低い強さ（0.45〜0.6）で少しずつ直す。
    直しは鉛筆と消しゴムと同じで、間違えた線だけを消してそこだけを描き直す。囲みの中を周りの色で丸ごと埋める
    （面で消す）と、囲みの中の物が別の物に変わり、元の絵が崩れる（decisions.md の 2026-10-24 と 2026-11-28）。丸ごと消すと低い強さでは模型が消した跡を動かせず、頭の囲みが肌色の四角や
    白い塊のまま返り、強さを 0.9 に上げると描けるが髪の色が変わり囲みの縁が見えた（run 46166441393。消さずに
    0.45 で描き直した絵だけが、元の髪・目・マフラーのまま顔を描き直した）"""
    del mask, clean   # 囲みと消す指定は受けるが、土台は変えない（呼ぶ側の形を変えない）
    return image


def hires_inpaint(image, mask, run, scale: float = 1.5, widen=None):
    """絵全体を scale 倍に広げて run(広げた絵, 広げた mask) で直す所を描かせ、元の大きさに戻して、mask の中の画素だけを元の絵に重ねる。

    元の大きさのままでは、全身の絵の手（150 画素ほど）を模型が細かく描けず、直した指もつぶれた。
    切り出して描いて貼る形は、周りとの釣り合いが崩れたのでとらない（絵全体を広げ、周りを見ながら描かせる）。
    mask の外の画素は、広げて戻した画素ではなく元の画素をそのまま使うので、1 画素も変わらない（試験で確かめる）。
    widen（絵, 大きさ）は広げ方の指定。None を返したら普通に引き伸ばす。"""
    from PIL import Image, ImageChops, ImageFilter
    src = image.convert("RGB")
    w, h = src.size
    sw, sh = int(round(w * scale)), int(round(h * scale))
    # 模型は 8 の倍数の大きさしか受けないので、右と下の端を写して足す
    sharp = widen(src, (sw, sh)) if widen is not None and scale != 1 else None
    big = sharp
    if big is None:
        big = src.resize((sw, sh), Image.LANCZOS) if scale != 1 else src
    base = Image.new("RGB", (sw + (-sw % 8), sh + (-sh % 8)))
    base.paste(big.resize(base.size, Image.NEAREST))
    base.paste(big, (0, 0))
    mask_in = Image.new("L", base.size, 0)
    mask_in.paste(mask.resize((sw, sh), Image.NEAREST) if scale != 1 else mask, (0, 0))
    out = large = run(base, mask_in).crop((0, 0, sw, sh))
    if scale != 1:
        out = out.resize((w, h), Image.LANCZOS)
    # 直す所の外は元の画素のまま残す。境目は直す所の内側でだけなじませる（外へはにじませない）
    from atelier.ai.morphology import shrink_image
    inner = ImageChops.multiply(shrink_image(mask, 9).filter(ImageFilter.GaussianBlur(3)), mask)
    pasted = Image.composite(out, src, inner)
    pasted.unpasted = out   # 重ねる前の絵。縁を外の線とつなぐ直し（atelier/ai/edge_joins.py）が使う
    # 実際に広げた倍率と、線を保つ拡大を使えたか。倍率はメモリの予算で黙って下がり、拡大の部品が無ければ普通の引き伸ばしになる。
    # どちらも絵の細かさを変えるのに、描いたあとからは分からなかった（高画質の描き込みが記録に残す。帳簿 B-888）
    pasted.scale, pasted.widened = float(scale), sharp is not None
    pasted.large = large if scale > 1 else None   # 縮める前の絵。描き終えた絵の画素を増やすときに使う（atelier/ai/finer_picture.py）
    return pasted


# 背景を頼まれなかったときに足す場面。頼みに背景の言葉が無いと、模型はいつも同じ無地か同じ浜辺を描き、
# 絵がワンパターンで魅力が無かった。種で 1 つ選ぶので、同じ種なら同じ背景で描き直せる。
# (タグの模型に渡す言葉, 文で頼む模型に渡す言葉)
BACKGROUNDS = [
    ("outdoors, park, cherry blossoms, falling petals, blue sky", "in a park under blooming cherry trees with falling petals and a blue sky"),
    ("indoors, cafe, window, sunlight, plants", "inside a sunlit cafe with large windows and potted plants"),
    ("outdoors, city street, evening, street lights, bokeh", "on a city street in the evening with glowing street lights and soft bokeh"),
    ("outdoors, forest, sunbeam, light rays, grass", "in a forest with sunbeams falling through the leaves onto the grass"),
    ("outdoors, rooftop, sunset, orange sky, clouds", "on a rooftop at sunset under an orange sky with clouds"),
    ("indoors, library, bookshelf, warm lighting", "in a library between tall bookshelves with warm lighting"),
    ("outdoors, flower field, wind, blue sky, clouds", "in a flower field on a windy day under a blue sky with clouds"),
    ("indoors, classroom, window, afternoon, curtains", "in a classroom in the afternoon with sunlight through the curtains"),
    ("outdoors, night, starry sky, city lights, scenery", "at night under a starry sky with distant city lights"),
    ("outdoors, shrine, torii, autumn leaves", "at a shrine with a torii gate surrounded by autumn leaves"),
    ("outdoors, seaside, harbor, boats, summer", "at a seaside harbor with boats on a bright summer day"),
    ("indoors, greenhouse, plants, glass roof, soft light", "inside a greenhouse full of plants under a glass roof with soft light"),
]
# これらの言葉が頼みにあれば、背景は頼まれたものとして足さない（「白い背景」の simple background も含む）
BACKGROUND_WORDS = ("background", "outdoors", "indoors", "scenery", "landscape", "sky", "room", "street", "city", "forest", "beach",
                    "sea", "ocean", "park", "garden", "field", "classroom", "cafe", "library", "shrine", "temple", "castle", "mountain",
                    "river", "lake", "night", "sunset", "stage", "interior", "school", "office", "bedroom", "kitchen", "station",
                    "underwater", "space", "desert", "snow", "rain", "cherry blossoms", "bokeh", "背景")


def background_words(prompt: str) -> str:
    """頼みの言葉から背景・場所の言葉だけを残す。余分な人を消した所の描き直しに使う。
    人の言葉を渡すと、消した所に人を描き戻してしまう。背景の言葉が無ければ "background, scenery" """
    import re
    kept = []
    for tag in prompt.split(","):
        tag = tag.strip()
        if tag and any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", tag.lower()) for w in BACKGROUND_WORDS):
            kept.append(tag)
    return ", ".join(kept) or "background, scenery"


def vary_background(prompt: str, seed: int, tags: bool = True, text: str = "") -> str:
    """頼みに書かれていない所（背景・ポーズ・髪・構図・光）を足さず、頼みをそのまま返す。
    前は種で選んで足していたため、頼んでいない場所・座り方・髪の色・下からの構図が入り、頼んだ通りに描かれなかった"""
    return prompt


def emphasize(prompt: str, missing: list[str]) -> str:
    """頼んだのに描かれなかったタグを、描く言葉の前に出す。模型は前の言葉ほど強く効かせるので、
    後ろに埋もれた頼み（持ち物、服の色）は種を変えても描かれないままだった。人数のタグ（1girl, solo）は先頭に残す"""
    # 頼みの並びは変えず、そのまま返す。前に出すと模型の効き方が変わり、頼みを勝手に変えることになる
    # （頼みを足さない・変えない・消さない決まり。流用元の 0.5.24 で外した並べ替え）。下の並べ替えは使わない
    return prompt
    items = [t.strip() for t in prompt.split(",") if t.strip()]
    want = {m.strip().lower() for m in missing}
    lead = [t for t in items if t.lower() in ("1girl", "1boy", "1other", "solo")]
    moved = [t for t in items if t.lower() in want and t not in lead]
    if not moved:
        return prompt
    rest = [t for t in items if t not in lead and t not in moved]
    return ", ".join(lead + moved + rest)


def tell_lost(studio, lost, say, where: str = "") -> None:
    """模型に伝わらない言葉を知らせ、この回の studio.last_lost に足す。窓は last_lost を絵ごとの「模型に伝わらなかった言葉」として出す。
    どの描く流れ（速い・Pro・精度・2 段）も、禁止ワードの訳もここを通す。前は速い流れと Pro だけが知らせ、ほかの流れでは
    頼みの語が黙って落ち、前の回の last_lost が今の絵の物として出ていた（回の初めに _reset_draw_record が空に戻す）"""
    # 2 段は構図の文とタグの両方で伝わらない語をつないで渡す。言葉の模型が無いと両方が同じ語になるので、知らせに同じ語を重ねない
    lost = list(dict.fromkeys(w for w in (lost or []) if w))
    if lost:   # 模型に伝わらない言葉を隠さない（伝わらないまま描くと、頼みと違う絵になる）
        say(f"{where}模型に伝わらない言葉があります: " + "、".join(lost) + "（英語で書くか、言葉の模型を入れると伝わります）")
    studio.last_lost = list(dict.fromkeys(list(getattr(studio, "last_lost", None) or []) + lost))


class Studio:
    """チャットの 1 回分: 頼み → 描く言葉 → 絵 → 保存"""

    def __init__(self, words: Words | None = None, painter: Painter | None = None, out: Path | None = None):
        self.words = words or Words()
        self.painter = painter or Painter()
        if out is None:
            from atelier.files.paths import default_output_dir
            out = Path(os.environ.get("ATELIER_OUTPUT") or default_output_dir())
        self.out = out
        self.image_auto = False   # おまかせ: 頼みごとに、手元の絵の模型から合う物を選ぶ
        self.words_auto = False   # おまかせ: 頼みごとに、手元の言葉の模型から合う物を選ぶ
        # 描き方。"auto" は、構図の模型・SDXL の模型・2 段の部品がそろっていれば 2 段で描く。"one" は 1 つの模型、"two" は必ず 2 段。
        # "phases" は 1 つの模型で、構図・体型と姿勢・線画・塗り・仕上げの工程に分けて描く（atelier/ai/phases.py）
        self.way = "auto"
        # 開いたキャラクター（拡張が studio_hooks で渡す。CharacterDesigner の character_designer/chara_file.py の for_studio の形）。描く言葉の前に、利用者が書いたその人物の設定の言葉を置き、
        # 禁止ワード・参考画像・LoRA もその人物の物を使う。None なら何もしない
        self.character: dict | None = None
        self.plan = None   # 直前の担当編集者の記録（atelier/ai/director.py）
        self.use_favorites = False   # 役目ごとのお気に入りの模型で描く（atelier/models/favorites.py）

    def _with_character(self, prompt: str) -> str:
        ch = self.character
        if not ch or not ch.get("words"):
            return prompt
        have = {t.strip().lower() for t in prompt.split(",")}
        add = [t.strip() for t in ch["words"].split(",") if t.strip() and t.strip().lower() not in have]
        return ", ".join(add + [prompt]) if add else prompt

    def image_mode(self) -> str:
        """絵の模型の選び方。"auto"（おまかせ）、favmodels.FAV（お気に入り）、"single"（選んだ模型 1 つ）"""
        from atelier.models.favorites import FAV
        return "auto" if self.image_auto else FAV if self.use_favorites else "single"

    proposal = False   # 案を並べて選ぶ回か。窓の描くワーカーが 1 回の間だけ立てる（案は描くだけで、検品と直しをしない）

    def draw(self, text: str, seed: int, on_status=None, base=None, strength: float = 1.0, size=None,
             on_preview=None, style: str = "", reference=None, ref_scale: float = 0.6, meta: dict | None = None,
             resume: bool = False, on_base=None) -> tuple[str, Path]:
        ch = self.character
        if reference is None and ch and ch.get("reference") is not None:
            from atelier.models.catalog import family as fam, image_model
            if fam(image_model(getattr(self.painter, "model", "")).family).reference:
                reference = ch["reference"]
        with self._character_settings():
            return self._draw(text, seed, on_status, base, strength, size, on_preview, style, reference, ref_scale, meta, resume=resume, on_base=on_base)

    @contextmanager
    def _character_settings(self):
        """Use the active character's settings for the current draw only."""
        ch = self.character
        if not ch:
            yield
            return
        p = self.painter
        avoid0, lora0 = getattr(p, "avoid", None), getattr(p, "lora", None)
        if ch.get("negative") and avoid0 is not None:
            p.avoid = ", ".join(x for x in (avoid0, ch["negative"]) if x)
        if ch.get("lora") and lora0 is not None and not lora0:
            p.lora = ch["lora"]
        try:
            yield
        finally:
            if avoid0 is not None:
                p.avoid = avoid0
            if lora0 is not None:
                p.lora = lora0
            q = self.painter
            if q is not p and avoid0 is not None and hasattr(q, "avoid"):
                # An automatically selected painter may have inherited the negative prompt.
                q.avoid = avoid0

    def _reset_draw_record(self):
        self.last_phases = None   # 工程に分けて描いた回だけ、工程ごとの絵と検品を持つ（アプリが隠したレイヤーに置く）
        self.last_asked = None   # 聞いて止まった回の印も、回ごとに戻す（AI モードの絵を途中の絵と取り違えない）
        # 検品を通ったか（None は検品していない回: 案・落ちた回）と残った崩れ。どの描き方でも回ごとに戻して書き直す。
        # 窓はこれを見て、通らなかった絵に「描けました」と出さない（前は Pro モードの回だけが書いていたので、
        # AI モード・おまかせ・2 段で通らなかった絵にも「描けました」と出ていた）
        self.last_passed = None
        self.last_left = []
        self.last_plan = None   # Pro モードの工程の並び（atelier/ai/phase_plan.py）
        self.last_phase_keep = None   # 工程に分けて描いている回の工程の絵の置き場（止めたときに窓が読む）
        self._hand_memo = []   # 前の回（止めた・落ちた回）の検品の覚えを持ち越さない
        self.last_lost = []   # 模型に伝わらなかった言葉も回ごとに戻す（前の回の言葉を今の絵の物として窓に出さない）
        self.last_research = []   # 描く前に調べた固有名詞の資料（窓がライブラリーの資料に入れる）

    def research_names(self, text: str, say) -> list[dict]:
        """頼みの固有名詞を描く前に調べ、読み（英語の正式な名前と見た目の説明）を辞書に覚える（atelier/words/proper_names.py）。
        調べた所と使った資料は進みの表示に 1 行ずつ出す。模型に渡す言葉は出さない。調べ物で落ちても描く流れは止めない"""
        from atelier.words import proper_names
        try:
            self.last_research = proper_names.resolve(text, self.words, say)
        except Exception as e:   # 調べ物は補い。落ちても描く
            say(f"固有名詞を調べられませんでした（{e}）。調べずに描きます")
            self.last_research = []
        return self.last_research

    def research_reference(self, reference, base):
        """調べた資料の絵を参考画像に使えるなら返す。参考画像を受け取れる模型と描き方（工程に分けない流れ）のときだけ。
        利用者が付けた参考画像・ラフがあればそちらを使う"""
        if reference is not None or base is not None or self.way in ("phases", "plus"):
            return None
        from atelier.models.catalog import family as fam, image_model
        try:
            if not fam(image_model(getattr(self.painter, "model", "")).family).reference:
                return None
        except Exception:
            return None
        for rec in self.last_research:
            if rec.get("image"):
                try:
                    from PIL import Image
                    with Image.open(rec["image"]) as im:
                        return im.convert("RGB")
                except OSError:
                    continue
        return None

    def avoid_in_english(self, say):
        """禁止ワード（painter.avoid。AI の欄・人物・好みから入る）の日本語を、描く前に英語にする（avoid_english）。
        訳せない語は「模型に伝わらない言葉」として知らせ、この回の last_lost に足す。描く流れが分かれる前に 1 回だけ行い、
        どの流れ（模型を替える流れも、禁止ワードを引き継ぐ）にも訳した禁止ワードが渡るようにする。
        描く以外の経路（赤ペン・ちびキャラ・案の仕上げ・加工・綺麗にする・広げる・ロゴ）も painter.avoid を読むので、
        どれも描く前にここを通す（通さないと、AI の欄が書いたまま渡した語が english_only で黙って落ちた）。
        訳せなかった語は日本語のまま painter.avoid に残るので、次に通ったとき（同じ頼みの 2 枚目、描いたあとの赤ペン・加工）も知らせる"""
        avoid = getattr(self.painter, "avoid", None)
        if not isinstance(avoid, str) or not has_japanese(avoid):
            return
        self.painter.avoid, lost = avoid_english(self.words, avoid)
        tell_lost(self, lost, say, where="禁止ワードに、")

    def _draw(self, text: str, seed: int, on_status=None, base=None, strength: float = 1.0, size=None,
              on_preview=None, style: str = "", reference=None, ref_scale: float = 0.6, meta: dict | None = None,
              resume: bool = False, on_base=None) -> tuple[str, Path]:
        say = on_status or (lambda msg: None)
        self._reset_draw_record()
        if hasattr(self.painter, "on_note"):
            self.painter.on_note = say   # メモリが足りないときの切り替えを、進みの知らせで利用者に伝える
            self.painter.partial_dir = self.out   # メモリが危なくて止めたときの途中の絵の置き場
        if self.words_auto:
            from atelier.ai.choose import choose_words
            path = choose_words(text)
            if path is not None and path != getattr(self.words, "path", None):
                self.words = Words(path)
        self.avoid_in_english(say)   # 言葉の模型を選んだあとに訳す（選んだ模型で訳すため）
        self.research_names(text, say)   # 固有名詞は描く前に調べ、読みを辞書に覚える（どの描き方の訳も辞書を先に引く）
        if self.way == "plus":
            if resume or base is not None or reference is not None:
                raise ValueError("Plusモードでは、現在は新規描画だけに対応しています")
            return self._draw_plus(text, seed, style, size, say, on_preview, meta)
        from atelier.models.catalog import family as fam, image_model
        from atelier.models import favorites as favmodels
        mode = self.image_mode()
        # 精度の流れ: おまかせ・お気に入り・プリセット・細かい頼みは、段取りで選んだ模型で描く（atelier/ai/omakase.py）。
        # 速い流れ: 模型を 1 つ選んで短く頼んだときは、その模型で 1 回描くだけ。ラフ・参考画像は、その機能のある模型 1 つで描く下の道を通る
        precise = favmodels.precise(mode, text, (meta or {}).get("preset", ""))
        draft = bool(getattr(self, "proposal", False))
        # 案を並べる回（Select モード）は、工程を分ける流れ・2 段の流れを通さず、選んだ模型で 1 回だけ標準画質で描く。
        # 工程を分けると、選ばれない案まで構図・仕上げ・検品・直しを回し、案の数だけ待つことになった
        if precise and base is None and reference is None and self.way == "auto" and not draft:
            from atelier.ai import omakase
            if mode == "single":
                m = image_model(getattr(self.painter, "model", ""))
                say(f"細かい頼み・プリセットなので、{m.name} で描きます")
                return omakase.draw(self, text, seed, say, size=size, meta=meta, style=style, mode="single", single=m)
            return omakase.draw(self, text, seed, say, size=size, meta=meta, style=style, mode=mode)
        fast = mode == "single" and not precise
        if mode == favmodels.FAV and not self.image_auto:
            # お気に入りでラフ・参考画像から描くときは、その機能のある世代のお気に入り（仕上げ → 構図の順）を使う
            from atelier.ai.choose import installed_images
            say("お気に入りの絵の模型を選んでいます")   # 手元の模型を数える間も、進みの欄が「確認中」のまま止まって見えないように
            have = [m for m in installed_images()
                    if (base is None or fam(m.family).sketch) and (reference is None or fam(m.family).reference)]
            m = favmodels.resolve("finish", have) or favmodels.resolve("compose", have)
            if m is not None and m.repo != self.painter.model:
                self._swap_painter(m, say)
            if m is not None:
                self.chosen = (m.name, "お気に入り")
        if self.image_auto:
            # 模型を先に選ぶ。頼みの形（タグか文か）は選んだ模型の世代で決まるので、直したあとに替えると食い違った。
            # ラフや参考画像を使うときは、その機能のある世代の模型だけから選ぶ
            from atelier.ai.choose import choose_image, installed_images
            say("頼みに合う絵の模型を選んでいます")
            have = [m for m in installed_images()
                    if (base is None or fam(m.family).sketch) and (reference is None or fam(m.family).reference)]
            m, why = choose_image(text, text, self.words, have=have, seed=seed, say=say)
            if m is not None:
                if m.repo != self.painter.model:
                    avoid = getattr(self.painter, "avoid", "")
                    if hasattr(self.painter, "unload"):
                        self.painter.unload()   # 2 つの模型を同時にメモリに置かない（前の模型を確かに降ろしてから次を読む）
                    self.painter = Painter(m.repo, m.steps, guidance=m.guidance)   # 前の模型は捨ててメモリを空ける
                    self.painter.avoid = avoid   # AI の欄の禁止ワードを引き継ぐ（替えた模型で禁止ワードが消えていた）
                    self.painter.on_note, self.painter.partial_dir = say, self.out
                self.chosen = (m.name, why)   # 画面の「絵の模型: おまかせ（…）」に出す
                say(f"絵の模型: {m.name}（{why}）")
            else:
                say("おまかせで選べる絵の模型が手元にありません。今の模型で描きます")
        found_ref = self.research_reference(reference, base)
        if found_ref is not None:
            reference, ref_scale = found_ref, min(ref_scale, 0.4)   # 調べた絵は形の手がかり。強く効かせると絵柄まで写る（私の推測の強さ）
            say("調べた資料の絵を参考画像として渡します")
        if self.way == "phases":
            # 参考画像・ラフは手本として土台（画面に出さない内側の絵）に渡し、工程に分けて描く。前は参考画像・ラフがあると
            # 工程を飛ばして 1 回で描き、Pro モードなのに工程も筆も出ずに完成の絵だけが出た（#400）
            guide = {}
            if base is not None:
                guide.update(guide_base=base, guide_strength=strength)
            if reference is not None:
                guide.update(reference=reference, ref_scale=ref_scale)
            return self._draw_phases(text, seed, style, size, say, on_preview, meta, resume=resume, on_base=on_base, **guide)
        # 模型を 1 つ選んだ速い流れは、選んだ模型だけで描く（前は 2 段の部品があると構図を別の模型で描き、選んだ模型が上書きされた）。
        # 「構図と仕上げを分けて描く」を選んだときだけ 2 段にする
        two = None if draft or (fast and self.way != "two") else self._two_stage_models(base, reference, say)
        if two is not None:
            return self._draw_two(text, seed, two, style, size, say, meta)
        # 担当編集者: 工程の記録と知らせだけ（atelier/ai/director.py）。検品の結果で描き直しには繋げない
        from atelier.ai import director
        plan = director.Plan(text, say)
        self.plan = plan
        plan.enter("読み解く")
        say("頼みを描く言葉に直しています")
        as_tags = fam(image_model(getattr(self.painter, "model", "")).family).tags
        prompt = self._with_character(self.words.to_prompt(text, tags=as_tags))
        # 頼んだ物の検品は頼みの言葉だけで見る（足した背景は頼みではないので、描かれなくても描き直しの理由にしない）
        asked_prompt = prompt
        # 学んだ描かれにくさでは頼みのタグを並べ替えない（atelier/words/learning.py の adjust は頼みをそのまま返す）。
        # 前の頼みの記録で次の頼みの並びが変わると、頼みを勝手に変えることになる。
        # 頼みの効き（guidance）は学びで変えない。利用者が決めた効きをそのまま模型に渡す。前の頼みの
        # 通らなかった記録で次の頼みの効きが上がると、前の頼みの結果が次の頼みに漏れる（tests.test_pull の契約。
        # 1 回目の記録が残っただけで 5.0 → 5.11 に変わり、回帰試験が落ち続けていた）
        from atelier.words import learning as wordlearn
        # 描く間だけ描き手に入れる禁止ワードと効きの強さは、途中で止めても落ちても必ず元に戻す。
        # 前は戻すのが最後の 1 か所だけで、止めた・メモリで落ちた回の禁止ワード（打ち消し・頼んでいない物）と強さが描き手に残り、
        # 次の頼みから毎回、頼んでいない言葉が模型に渡っていた（draw_anyway の段の描き直しでも積み重なった）
        painter0 = self.painter
        avoid_start = getattr(painter0, "avoid", None)
        guidance_start = getattr(painter0, "guidance", None)
        try:
            explored, guidance0 = True, getattr(self.painter, "guidance", None)
            try:
                prompt, moved, explored = wordlearn.adjust(prompt, getattr(self.painter, "model", ""))
                # 効き（guidance）は変えない（上のコメント。学びで上げると前の頼みの結果が次の頼みに漏れる）
            except Exception as e:   # 記録が読めなくても描く
                say(f"学んだ記録を読めませんでした（{e}）。学びを使わずに描きます")
            if base is None and reference is None:   # ラフや参考画像の絵は、その絵の背景を活かす
                prompt = vary_background(prompt, seed, tags=as_tags, text=text)
            # 頼みに意図の言葉（迫力、静か など）が書かれていたときだけ、合う構図の言葉を足す（atelier/ai/composition.py）
            from atelier.ai import composition
            prompt, note = composition.add(text, prompt, tags=as_tags)
            if note:
                say(note)
            tell_lost(self, getattr(self.words, "untranslated", []), say)
            negative = list(getattr(self.words, "negative", []) or [])
            if negative:
                say("描かない物: " + ", ".join(negative))
            if style:   # AI の欄で選んだ作風。頼みの言葉の後ろに足す（頼みの方を先に効かせる）
                prompt = f"{prompt}, {style}"
            say("絵の模型を読んでいます（初めの 1 回だけ時間がかかります）")
            extra = dict(reference=reference, ref_scale=ref_scale) if reference is not None else {}
            # 描いた絵を検品して、崩れが見つかったらその絵をその場で直す。回数では切らず、崩れが軽くならない回が
            # Stall の patience 回続いたら止める（atelier/ai/stall.py。直しを繋げても必ず終わる）。
            # 前は種を変えて最初から描き直していたが、構図が変わって検品を通らないことが多かった。
            # 通らなかったときは、崩れの一番少ない絵を渡す（どの回の崩れも .json の redraws に残す）
            best, redraws = None, []
            # 頼んでいない物が描かれたら、次の回はそれを描かない物に足す（描き終えたら元に戻す）
            avoid0, unasked, missing_all = getattr(self.painter, "avoid", ""), [], []
            if negative and hasattr(self.painter, "avoid"):   # 「帽子なし」の帽子は、描かない物に入れて描かせない
                self.painter.avoid = ", ".join([a for a in [avoid0] + negative if a])
            k = -1
            while True:   # AI モードは一発（利用者の決まり、2026-12-03）。1 回描いて検品を 1 回したら、必ず下の break で抜ける
                k += 1
                if unasked:
                    self.painter.avoid = ", ".join([a for a in [avoid0] + negative + unasked if a])
                s_k = seed + 1000 * k
                if k == 0:
                    # 描くのは 1 回だけ。2 回目からは描き直すのではなく、検品した絵をその場で直す（下の検品のあと）
                    plan.enter("描く")
                    plan.sent("描く", prompt, getattr(self.painter, "avoid", "") or "")
                    image = self.painter.paint(prompt, s_k, on_step=lambda i, n: say(f"描いています（{i}/{n}）"),
                                               base=base, strength=strength, size=size, on_preview=on_preview, **extra)
                    plan.done("描く", f"種 {s_k}")
                if getattr(self, "proposal", False):
                    # 案を並べて選ぶ回（Select モード）。選ばれない案まで 1 枚ずつ検品して直すと、案の数だけ待つことになる。
                    # 案は描くだけにし、直しは採用したあとに利用者が赤ペンで頼む（選ぶ → 赤ペン → また選ぶ、がこの描き方の流れ）
                    asked = odd = {"readable": False}
                    left, self.hand_rounds = [], []
                    redraws.append({"seed": s_k, "bad": []})
                    best = (image, [], s_k)
                    break
                plan.enter("検品")
                # サボり（色だけ・ぼかしだけ・ノイズだけの絵）は知らせて記録するだけ。描き直しの理由には入れない
                lazy = director.slack(image)
                if lazy["bad"]:
                    say("担当編集者: " + "、".join(lazy["bad"]) + "（記録だけ。直すときは赤ペンか描き直しで）")
                plan.done("検品", "、".join(lazy["bad"]) or "サボりは見つかりませんでした")
                # 検品は最低限の確認として 1 回だけ。崩れが見つかっても、ここでは直さない（精密な直しは
                # Pro モードの工程と、利用者が赤ペンで頼む直しの仕事）。直しと検品をここで繰り返すと、
                # 崩れが消えない頼みで何度も繰り返し、一発の速さが無くなり、完走もしなかった
                from atelier.qc import request_check as requestcheck
                from atelier.person import sanity

                def check_image(img):
                    """頼んだ物と崩れを検品して、残った崩れを返す。(asked, odd, left)"""
                    asked = requestcheck.check(img, asked_prompt)
                    left = []
                    if asked["readable"]:
                        say(requestcheck.summary(asked))
                        left += [f"描かれていない: {m}" for m in asked["missing"]]
                        missing_all.extend(m for m in asked["missing"] if m not in missing_all)
                        extras = requestcheck.counted_extras(asked)   # 頼んでいない物は全部数える（判断できなかった物も突き合わせのまま）
                        left += [f"頼んでいない: {e}" for e in extras]
                        unasked.extend(e for e in extras if e not in unasked)
                        # 棚卸しで見つけた、見張り表に無い頼んでいない物も、頼んでいない物と同じく数えて描かない物に足す
                        inv = requestcheck.counted_inventory(asked)
                        left += [f"頼んでいない: {e}" for e in inv]
                        unasked.extend(e for e in inv if e not in unasked)
                        # 物の重複は頼んでいない物とは別に数える。タグの形の物だけを描かない物に足す
                        dups = requestcheck.counted_duplicates(asked)
                        left += [f"物の重複: {e}" for e in dups]
                        unasked.extend(e for e in asked.get("duplicates_avoid", []) if e not in unasked)
                        # 架空の物（タガーが知らない頼んだ物で、検出器が探して見つからなかった物）は描かれていない物として数える
                        fict = requestcheck.counted_fictional(asked)
                        left += [f"架空の物が描かれていない: {e}" for e in fict]
                        missing_all.extend(m for m in fict if m not in missing_all)
                        # 頼んでいない 2 人目と、基準の体から外れた体は、描かない物に足す
                        left += [f"人数が違う: {p}" for p in asked.get("people", [])]
                        left += list(asked.get("body", []))
                        unasked.extend(w for w in ("multiple girls", "2girls", "multiple views")
                                       if asked.get("people") and w not in unasked)
                        unasked.extend(b.split("（")[1].rsplit(" ", 1)[0] for b in asked.get("body", []) if "（" in b
                                       and b.split("（")[1].rsplit(" ", 1)[0] not in unasked)
                    # 余分な腕・脚・頭・体、顔の外の目、頼んでいない目の色。手・足・顔の枠の外の崩れ（atelier/person/sanity.py）
                    odd = sanity.check(img, asked_prompt, tags=asked.get("read") if asked["readable"] else None)
                    say(sanity.summary(odd))
                    left += odd["bad"]
                    unasked.extend(w for w in odd["avoid"] if w not in unasked)
                    return asked, odd, left

                left, self.hand_rounds = [], []
                asked, odd, left = check_image(image)
                # ここで直さない。検品で見つけた崩れは、残った崩れとして記録して渡す（直しは Pro モードと赤ペンの仕事）
                redraws.append({"seed": s_k, "bad": left})
                if best is None or len(left) < len(best[1]):
                    best = (image, left, s_k)
                break   # 一発で終わる。崩れが残っていても、検品と直しを繰り返さない
            if hasattr(self.painter, "avoid"):
                self.painter.avoid = avoid0
            if guidance0 is not None:
                self.painter.guidance = guidance0
            image, left, seed = best
            # 検品できなかった絵（部品が無い、止めてある）は、崩れが無いのではなく見ていないだけなので、通ったことにしない。
            # hand_rounds は直しの記録であって、検品が走った条件ではない。前は hand_rounds を条件にしていたので、
            # 直しが呼ばれない描く流れでは checked が常に偽になり、通った絵も「検品できなかった」になっていた
            checked = asked["readable"] and odd["readable"]
            if left:   # 通らなかった絵を、出来た絵として渡さない。残った崩れを先に見せる
                say("検品を通らなかったので、この絵で終わります（途中）。残った崩れ: " + "、".join(left[:5]))
            elif getattr(self, "proposal", False):
                say("案なので、検品と直しはしていません（採用したあと、赤ペンで直せます）")
            elif not checked:
                say("検品できなかったので、通ったかは分かりません（途中）")
            result = f"残った崩れ {len(left)} 件" if left else "保存しました"
            # 記録だけ先に付け、知らせるのは PNG を書けてから。前は書く前に「保存しました」を出し、書けなくても取り消さなかった（#511）
            plan.finish(result, passed=checked and not left, announce=False)
            if not getattr(self, "proposal", False):   # 案は描くだけで検品しない決まりなので、通った・通らないを書かない
                self.last_passed, self.last_left = bool(checked and not left), list(left)
            try:
                path = self._save(image, seed, dict(meta or {}, text=text, prompt=prompt, seed=seed, style=style,
                                                    model=self.painter.model, hand_rounds=getattr(self, "hand_rounds", []),
                                                    redraws=redraws, passed=checked and not left, director=plan.record()),
                                  unfinished=bool(left))   # 崩れの確かな絵は未完成の印を付ける。検品できなかっただけの絵とは分ける（#510）
            except Exception as e:
                plan.announce(f"保存できませんでした（{e}）")
                raise
            plan.announce(result)
            self._learn(path, text, asked_prompt, left, missing_all, checked and not left, explored, style=style,
                        size=getattr(image, "size", None))
            if not getattr(self, "proposal", False):
                self._inspect(path, say, image=image)
            return prompt, path
        finally:
            if avoid_start is not None and hasattr(painter0, "avoid"):
                painter0.avoid = avoid_start
            if guidance_start is not None and hasattr(painter0, "guidance"):
                painter0.guidance = guidance_start

    def _learn(self, path, text, asked_prompt, left, missing, passed, explored, style="", size=None):
        """描いた 1 枚を学びの記録と単語辞書に足す（atelier/words/learning.py、atelier/words/dictionary.py）。失敗しても描いた絵は渡す"""
        try:
            from atelier.words import japanese_terms as jaterms
            from atelier.words import dictionary as worddict
            from atelier.words import learning as wordlearn
            wordlearn.record(path, asked_prompt, getattr(self.painter, "model", ""), len(left), missing, passed, explored,
                             style=style, size=size)
            words = {}
            for row in jaterms.align(text) if has_japanese(text) else []:
                for t in row["tags"]:
                    words.setdefault(t, row["word"])
            worddict.record([t.strip() for t in asked_prompt.split(",")], passed, words)
        except Exception:
            pass

    def finish_proposal(self, path, prompt: str, size, on_status=None, on_step=None) -> tuple[Path, str]:
        """採用した案（小さく描いた絵）を、頼まれた大きさに仕上げて保存する。返すのは (仕上げた絵の置き場, 知らせ)。
        案を頼まれた大きさへ引き伸ばし、案を描いたときと同じ言葉・同じ種で描き重ねて細部を描き足す（言葉は足さない・変えない）。
        描き重ねの無い描き手と、描き重ねが落ちたときは、引き伸ばした案をそのまま渡して理由を知らせに書く（絵を渡さずに終えない）。
        同じ種で頼まれた大きさに描き直す形はとらない（大きさが変わると構図が変わり、選んだ案と違う絵になる）"""
        from PIL import Image
        from atelier.ai import finishers
        say = on_status or (lambda msg: None)
        path = Path(path)
        meta = finishers.embedded(path)
        with Image.open(path) as im:
            small = im.convert("RGB")
        size = tuple(int(v) for v in size)
        if small.size == size:
            return path, ""   # もう頼まれた大きさで描いてある（ラフから描いた案など）
        try:
            seed = int(meta.get("seed") or 0)
        except (TypeError, ValueError):
            seed = 0
        model = meta.get("model") or ""
        if model and isinstance(self.painter, Painter) and model != self.painter.model:
            from atelier.models.catalog import image_model
            self._swap_painter(image_model(model), say)   # おまかせで案ごとに模型が替わっても、その案を描いた模型で仕上げる
        if hasattr(self.painter, "on_note"):
            self.painter.on_note = say
        self.avoid_in_english(say)   # 仕上げの描き重ねも禁止ワードを読むので、訳してから渡す（模型を替えたあとに訳す）
        say("案を頼まれた大きさに広げています")
        out = small.resize(size, Image.LANCZOS)
        note = ""
        refine = getattr(self.painter, "refine", None)
        if refine is None:
            note = "この模型は描き重ねができないので、案を引き伸ばして置きました"
        else:
            say("細部を描き足しています")
            try:
                got = refine(prompt, seed, out, strength=PROPOSAL_FINISH, on_step=on_step)
                check_stop()
                out = got if got.size == size else got.resize(size, Image.LANCZOS)
            except Stopped:
                raise
            except Exception as e:   # noqa: BLE001  仕上げが落ちても、選んだ案は渡す
                if STOP.is_set() or getattr(self.painter, "stop", False) is True:
                    raise Stopped("止めました") from e
                note = f"細部の描き足しができなかったので、案を引き伸ばして置きました（{explain(e)}）"
        keep = {k: v for k, v in meta.items() if k != "proposal"}
        new = self._save(out, seed, dict(keep, size=list(size), finished_from=str(path), finish_note=note), tag="-finish")
        return new, note

    def _swap_painter(self, m, say=lambda msg: None):
        """絵の模型を替える。前の模型は降ろしてから読み、禁止ワードは引き継ぐ"""
        avoid = getattr(self.painter, "avoid", "")
        if hasattr(self.painter, "unload"):
            self.painter.unload()
        self.painter = Painter(m.repo, m.steps, guidance=m.guidance)
        self.painter.avoid = avoid
        self.painter.on_note, self.painter.partial_dir = say, self.out

    def _two_parts_ready(self, say=lambda m: None) -> bool:
        """2 段の部品があるか。取ってよいと言われていれば取る"""
        from atelier.ai import two_stage as twostage
        if getattr(self, "fetch_two_parts", False) and not twostage.parts_ready():
            try:
                twostage.fetch_parts(say=say)
            except Exception as e:
                say(f"2 段で描く部品を取れませんでした（{e}）。1 つの模型で描きます")
            self.fetch_two_parts = False
        return twostage.parts_ready()

    def _two_stage_models(self, base, reference, say=lambda m: None):
        """2 段で描くなら (構図の模型, 仕上げの模型)、1 つの模型で描くなら None。
        ラフ・参考画像は 2 段の描き方にまだ渡せないので、その時は 1 つの模型で描く"""
        if self.way == "one" or base is not None or reference is not None:
            return None
        from atelier.ai import two_stage as twostage
        from atelier.ai.choose import installed_images
        have = installed_images()
        two = None
        if getattr(self, "use_favorites", False) and not getattr(self, "image_auto", False):
            # お気に入りで描くときは、構図と仕上げのお気に入りで 2 段にする。前は「構図と仕上げを分けて描く」を選ぶと
            # お気に入りを見ずに点の一番高い構図の模型と今の模型で描き、選んだ模型と違う模型で描いた
            from atelier.models import favorites as favmodels
            two = favmodels.two_stage(have)
        two = two or twostage.pick(have, getattr(self.painter, "model", ""))
        if two is not None and getattr(self, "fetch_two_parts", False) and not twostage.parts_ready():
            try:
                twostage.fetch_parts(say=say)
            except Exception as e:
                say(f"2 段で描く部品を取れませんでした（{e}）。1 つの模型で描きます")
            self.fetch_two_parts = False
        if two is None or not twostage.parts_ready():
            if self.way == "two":
                raise ValueError("2 段で描くには、文で頼める模型（FLUX.2 klein など）と SDXL の模型、2 段の部品が要ります。"
                                 "模型の窓で取ってください")
            return None
        return two

    def draw_anyway(self, text: str, seed: int, on_status=None, size=None, **kw) -> tuple[str, Path]:
        """描けるまで、軽い設定・小さい大きさ・別の模型・別の種と段を下げて描く。どの段でも描けなかったときだけ、
        段ごとの理由と次の手を例外にする。前は 1 回落ちただけで「描けませんでした」で止まり、0.5.15 でメモリの見積もりで
        描く前に止めるようにしてからは、それまで描けていた模型と大きさも止まった"""
        if self.way == "plus":
            return self.draw(text, seed, on_status=on_status, size=size, **kw)
        say = on_status or (lambda msg: None)
        tried, why, mem = [], [], []
        size0 = size or getattr(self.painter, "size", None)
        size0 = tuple(size0) if isinstance(size0, (tuple, list)) else (832, 1216)

        def attempt(label, **over):
            args = dict(kw, size=over.pop("size", size))
            return self.draw(text, over.pop("seed", seed), on_status=on_status, **args)

        def fail(label, e):
            if isinstance(e, Stopped) or STOP.is_set() or getattr(self.painter, "stop", False) is True:
                raise e
            if type(e).__name__ == "Paused":
                raise e   # 一時停止して途中を残した。別の模型・別の種に替えると、残した途中から続けられなくなる
            if isinstance(e, ValueError) and "描きません" in str(e):
                raise e   # 描かない頼みは段を下げても描かない
            why.append(f"{label}: {explain(e)}")
            tried.append(label)
            from atelier.files import pause_keep as pausekeep
            mem.append(pausekeep.is_pause(e))

        try:
            return attempt("そのまま")
        except Exception as e:   # noqa: BLE001  段を下げて描き直す
            fail("そのまま", e)
            first = e
        heavy = is_oom(first) or type(first).__name__ in ("OverBudget", "MemoryDanger")
        steps = []
        if heavy or not isinstance(first, Unsupported):
            steps.append(("軽い設定・小さい大きさ", dict(size=low_memory_size(size0)), True))
        steps.append(("別の模型", {}, False))
        steps.append(("別の種", dict(seed=seed + 7919), False))
        for label, over, light in steps:
            if label == "別の模型":
                m = self._fallback_model(kw)
                if m is None:
                    continue
                say(f"{why[-1]}。{m.name} に替えて描きます")
                avoid = getattr(self.painter, "avoid", "")
                if hasattr(self.painter, "unload"):
                    self.painter.unload()
                self.painter = Painter(m.repo, m.steps, guidance=m.guidance)
                self.painter.avoid = avoid
                self.chosen = (m.name, "前の模型で描けなかったので替えた")
                over = dict(size=low_memory_size(size0)) if heavy else {}
            else:
                say(f"{why[-1]}。{label}で描きます")   # 大きさや種が頼んだ物から変わるので、訳と一緒に出す
            if light:
                try:
                    self.painter.low_memory = True
                except AttributeError:
                    pass
            try:
                return attempt(label, **over)
            except Exception as e:   # noqa: BLE001
                fail(label, e)
        if mem and all(mem):   # どの段もメモリ・時間の打ち切りだった。止めて捨てずに一時停止にする（「再開」で同じ頼み・種から描く）
            raise MemoryPaused("メモリが足りず、試した順に: " + " / ".join(why) + "。一時停止しました。ほかのアプリを閉じてから「再開」を押すと続きから描きます")
        raise RuntimeError("試した順に: " + " / ".join(why) + "。次の手: ほかのアプリを閉じてメモリを空ける、"
                           "AI のメニューで軽い模型（SDXL 系）を取る、描く大きさを小さくする")

    def _fallback_model(self, kw):
        """今の模型の代わりに描ける、手元の模型（点の高い順、軽い物を先に）。ラフ・参考画像はその機能のある世代だけ"""
        try:
            from atelier.ai.choose import installed_images
            from atelier.models.catalog import family as fam
            from atelier.models import ratings
            cur = getattr(self.painter, "model", "")
            have = [m for m in installed_images() if m.repo != cur and not ratings.is_blocked(m.repo)
                    and (kw.get("base") is None or fam(m.family).sketch)
                    and (kw.get("reference") is None or fam(m.family).reference)]
        except Exception:   # noqa: BLE001  一覧が読めなければ模型は替えない
            return None
        have.sort(key=lambda m: (getattr(m, "ram", 16) or 16, -float(getattr(m, "score", 0) or 0)))
        return have[0] if have else None

    last_phases: list | None = None
    phase_confirm = None   # 工程ごとに確かめるときにアプリが入れる。(i, 名前, 絵, 記録) を受けて "go"・"redo"・("words", 足す言葉) を返す

    _job_phase_confirmation = threading.local()

    def phase_confirmation_for_job(self, callback):
        from contextlib import contextmanager

        @contextmanager
        def scope():
            local = self._job_phase_confirmation
            missing = object()
            prior = getattr(local, "owner", missing)
            local.owner = self, callback
            try:
                yield
            finally:
                if prior is missing:
                    del local.owner
                else:
                    local.owner = prior
        return scope()

    def _phase_confirm(self, as_tags):
        """利用者が足した言葉は、頼みと同じく訳してから模型に渡す（日本語の頼みをそのまま絵の模型に渡さない）"""
        owner, callback = getattr(self._job_phase_confirmation, "owner", (None, None))
        ask = callback if owner is self else self.phase_confirm
        if ask is None:
            return None

        def confirm(i, name, image, row):
            ans = ask(i, name, image, row)
            if isinstance(ans, (tuple, list)) and len(ans) > 1 and ans[0] == "words":
                return ("words", self.words.to_prompt(str(ans[1]), tags=as_tags))
            return ans
        return confirm

    phase_answer = None   # Pro モードが止めて聞いた工程に、窓の 4 つのボタンで選んだ答え（再開の 1 回だけ使う）

    def _phase_answer(self, as_tags):
        """窓で選んだ答えを取り出す（使ったら消す）。足した言葉は頼みと同じく訳してから模型に渡す"""
        ans, self.phase_answer = self.phase_answer, None
        if isinstance(ans, (tuple, list)) and len(ans) > 1 and ans[0] == "words":
            return ("words", self.words.to_prompt(str(ans[1]), tags=as_tags))
        return ans

    def resume_phases(self, key: str, on_status=None, on_preview=None, on_base=None, keep_record: bool = False) -> tuple[str, Path]:
        """選んだ途中保存を、保存した模型と工程から再開する。今のモードやおまかせの選び直しは通さない。
        keep_record なら、描き終えても記録を消さない（呼び手が絵を受け取ってから消す）"""
        from atelier.files import pause_keep
        from atelier.models.catalog import image_model
        from atelier.models.first_setup import has_image

        self._reset_draw_record()
        rec = pause_keep.info(key)
        if rec is None or rec.get("kind") != "phases":
            raise pause_keep.Paused("Pro モードの途中保存が読めないため、再開できません", key)
        job = rec.get("job") or {}
        text, seed = job.get("text", ""), (job.get("seeds") or [0])[0]
        say = on_status or (lambda _msg: None)
        self.avoid_in_english(say)   # 再開も描く回なので、禁止ワードを訳してから渡す（模型を替えるときは訳した物を引き継ぐ）
        prev = self.painter
        model = job.get("model")
        if model:
            info = image_model(model)
            same_model = model == getattr(prev, "model", "")
            ready = prev.ready() if same_model else has_image(info)
            if not ready:
                raise pause_keep.Paused(f"途中保存に使った絵の模型「{info.name}」が手元にありません。途中保存を残しました", key)
            if not same_model:
                self._swap_painter(info, say)
        try:
            if hasattr(self.painter, "on_note"):
                self.painter.on_note, self.painter.partial_dir = say, self.out
            with self._character_settings():
                return self._draw_phases(text, seed, job.get("style", ""), tuple(job["size"]) if job.get("size") else None,
                                         say, on_preview, job.get("meta"), resume=True, on_base=on_base, pause_key=key,
                                         **({"keep_record": True} if keep_record else {}))
        finally:
            painter = self.painter
            if painter is not prev:
                self.painter = prev
                painter.unload()

    def _draw_plus(self, text, seed, style, size, say, on_preview, meta):
        """Generate once, trace through transparency, and report review without editing."""
        import time
        from atelier.ai import phases, plus_pipeline
        from atelier.models.catalog import family as fam, image_model

        if hasattr(self.painter,"on_note"):
            self.painter.on_note, self.painter.partial_dir=say,self.out
        as_tags=fam(image_model(getattr(self.painter,"model","")).family).tags
        prompt=self._with_character(self.words.to_prompt(text,tags=as_tags))
        tell_lost(self,getattr(self.words,"untranslated",[]),say)
        avoid0=getattr(self.painter,"avoid",None)
        negative=getattr(self.words,"negative",[]) or []
        if avoid0 is not None and negative:
            self.painter.avoid=", ".join([a for a in [avoid0]+list(negative) if a])
        keep=self.out/".stages"/f"{time.time_ns()}-{seed}-plus"
        self.last_phase_keep=keep
        say("Plusモード: 構図ラフから仕上げまで、工程を追って描きます。加工・修正は行いません")

        def on_stage(im,row):
            numbers=row["numbers"]
            layer=numbers.get("display_layer")
            # Review images are saved as evidence, but should not flash the
            # complete guide before the user sees the line/pigment process.
            # Plus は Pro と同じ工程の順に、ラフ画とアタリ（下描き）から窓のレイヤーへ描く（plus_pipeline.sketch_progress）
            if on_preview is None or layer is None:
                return
            im.info[phases.PHASE_TAG]={"phase":row["phase"],"layer":layer,"tool":numbers.get("tool"),
                "strokes":row.get("drawing_strokes",[]),"draw_on_layer":False,"plus_trace":True,
                "keep_ink":numbers.get("keep_ink",True),"trace_replay":True,"plus_follow_ink":numbers.get("follow_ink",False),
                "plus_local_repair":bool(numbers.get("repair_bounds"))}
            on_preview(im)

        def stop():
            if STOP.is_set() or getattr(self.painter,"stop",False) is True:
                raise Stopped("止めました")
        try:
            got=plus_pipeline.run(self.painter,f"{prompt}, {style}" if style else prompt,seed,size,keep,
                                  say=say,on_stage=on_stage,stop=stop,inspection_prompt=text,
                                  be_inspected=lambda im, requested, stop=lambda: None:
                                      plus_pipeline.inspect(im,requested,tags=prompt,stop=stop))
        except plus_pipeline.PlusReplayIncomplete as error:
            # The rendered work was not completed. Keep a separate partial
            # for recovery, never report the untouched guide as completed art.
            if error.partial is not None:
                partial = keep / "plus-visible-partial.png"
                temp = partial.with_suffix(".part")
                try:
                    error.partial.save(temp, format="PNG")
                    temp.replace(partial)
                except OSError as save_error:
                    temp.unlink(missing_ok=True)
                    error.args = (f"{error}。表示途中のPNGは保存できませんでした（{save_error}）",)
                else:
                    error.args = (f"{error}。表示途中のPNG: {partial}",)
            raise
        finally:
            if avoid0 is not None:
                self.painter.avoid=avoid0
        self.last_phases=got["phases"]
        self.last_left=list(got["left"])
        self.last_passed=False # Never claim structural or artistic review merely from local checks.
        path=self._save(got["image"],seed,dict(meta or {},text=text,prompt=prompt,seed=seed,style=style,
                        model=getattr(self.painter,"model",""),way="plus",drawing_route="plus",
                        stages=str(keep),phases=got["phases"],passed=False,interim=False,
                        plus_review=got.get("review")))
        return prompt,path

    def _draw_phases(self, text, seed, style, size, say, on_preview, meta, resume=False, on_base=None, pause_key=None,
                     guide_base=None, guide_strength: float = 1.0, reference=None, ref_scale: float = 0.6, keep_record: bool = False):
        """人の描き方の工程（Issue #453 の 11 の工程と、見せない目的・光源）に分けて描く（atelier/ai/phases.py）。工程の中は計画（atelier/ai/phase_plan.py）の表に、
        描く・確かめる（項目ごと）・直す（崩れごと）・確かめ直す（直した項目だけ）・聞くの工程として並ぶ。
        渡す言葉は頼みの訳を書かれた順のまま使い、意図の構図と作風だけを足す（学んだ記録で並べ替えない）。phase_confirm（アプリが入れる）があれば工程ごとに確かめる"""
        import time
        from atelier.ai import phases
        from atelier.models.catalog import family as fam, image_model
        shown_phases = [name for name in phases.NAMES if name not in phases.HIDDEN]   # 利用者の決めた工程の表（Issue #453）の順
        say("工程に分けて描きます（" + " → ".join(shown_phases) + "）")
        if guide_base is not None or reference is not None:
            say("、".join(n for n, g in (("ラフ", guide_base), ("参考画像", reference)) if g is not None)
                + "を手本にして、工程に分けて描きます")
        say("頼みを描く言葉に直しています")
        as_tags = fam(image_model(getattr(self.painter, "model", "")).family).tags
        prompt = self._with_character(self.words.to_prompt(text, tags=as_tags))
        # 頼みの訳は書かれた順のまま渡し、学んだ記録（atelier/words/learning.py の adjust）で並べ替えない。
        # 並べ替えると、土台の一発の絵から利用者の書いた順と違う言葉で描く。adjust は種を固定しない乱数で
        # 並べ替えを飛ばす回も混ぜるので、同じ頼みと同じ種でも回ごとに渡る言葉が変わり、描き直しも
        # 途中保存からの再開（resume）も同じ言葉にならなかった。効き（guidance）も学びで変えない
        guidance0 = getattr(self.painter, "guidance", None)
        from atelier.ai import composition
        prompt, note = composition.add(text, prompt, tags=as_tags)
        if note:
            say(note)
        tell_lost(self, getattr(self.words, "untranslated", []), say)
        negative = list(getattr(self.words, "negative", []) or [])
        avoid0 = getattr(self.painter, "avoid", "")
        if negative and hasattr(self.painter, "avoid"):
            say("描かない物: " + ", ".join(negative))
            self.painter.avoid = ", ".join([a for a in [avoid0] + negative if a])
        if style:
            prompt = f"{prompt}, {style}"
        keep = self.out / ".stages" / f"{time.strftime('%Y%m%d-%H%M%S')}-{seed}-phases"
        from atelier.files import pause_keep as pausekeep
        model = getattr(self.painter, "model", "")
        job = {"text": text, "seeds": [seed], "style": style, "size": list(size) if size else None, "meta": meta or {}, "model": model}
        # 新しい回は、同じ頼みで一時停止した前の回の途中を上書き・消去しない鍵にする。再開は残した記録の鍵のまま
        checkpoint_key = pause_key or (pausekeep.key if resume else pausekeep.fresh_key)("phases", text, seed, style, tuple(size) if size else None, model)
        if resume:
            known=(pausekeep.info(checkpoint_key) or {}).get("job") or {}
            if known.get("work_dir"):
                existing=Path(known["work_dir"])
                if existing.parent.resolve() == keep.parent.resolve() and existing.is_dir():
                    keep=existing
        job["work_dir"]=str(keep)
        self.last_phase_keep = keep   # 止めたとき、窓が keep/progress.json から止めた所までの絵と崩れを出す
        steps0 = getattr(self.painter, "steps", None)
        try:
            if isinstance(steps0, int):
                # 少ないステップで学習した模型は、設定のステップ数を保つ。
                if image_model(model).steps > 8:
                    self.painter.steps = max(steps0, PRO_QUALITY_STEPS)
                say(f"Pro の本描画を {self.painter.steps} ステップで行います")
            got = phases.draw(self.painter, prompt, seed, size, keep, say=say, on_preview=on_preview,
                              on_step=lambda i, n: say(f"描いています（{i}/{n}）"), confirm=self._phase_confirm(as_tags),
                              ask=getattr(self, "phase_ask", None), answer=self._phase_answer(as_tags),
                              pause_key=checkpoint_key, pause_job=job, **({"keep_record": True} if keep_record else {}),
                              resume=resume, on_base=on_base, prefer_quality=True, original_request=text,
                              guide_base=guide_base, guide_strength=guide_strength, reference=reference, ref_scale=ref_scale)   # ラフ画（鉛筆）とアタリ（色鉛筆）から描く（設計の工程の順。線画から始めない）
        finally:
            if isinstance(steps0, int):
                self.painter.steps = steps0
            if hasattr(self.painter, "avoid"):
                self.painter.avoid = avoid0
            if guidance0 is not None:
                self.painter.guidance = guidance0
        self.last_phases = got["phases"]
        self.last_plan = got.get("plan")   # 工程の並び（済んだ工程・残り・聞いて止まった工程）。窓と記録が同じ表を読む
        left, checked = got["left"], got["checked"]
        # 検品に通った結果のほか、直し方を聞くため途中で戻ることもある。
        self.last_passed = bool(checked and not left and got.get("complete"))
        self.last_left = list(left)
        self.last_asked = got.get("asked")   # 窓が「どこで止めたか・直し方」を出す
        if self.last_asked and (got["image"] is None or getattr(self, "phase_ask", None) is not None):
            phase = self.last_asked.get("phase") or "描画"
            say(f"「{phase}」で作業を保留しました。絵は未完成です。"
                + (" 残っている問題: " + "、".join(left[:4]) if left else ""))
        elif self.last_passed:
            say("全部の工程が検品を通りました")   # 累計の工程の数は進み具合の欄の 1 行にだけ出す（同じ数を文で重ねない）
        elif not self.last_asked:
            say("検品を通過していないため、途中の絵として保存します。"
                + (" 残っている問題: " + "、".join(left[:4]) if left else ""))
        if not self.last_passed:
            # Keep one replaceable work preview, not an exported artwork.
            self.last_check = None
            if got["image"] is None:
                raise pausekeep.Paused("未完成のため一時停止しました。描けた絵はありません",
                                       checkpoint_key if pausekeep.info(checkpoint_key) else None)
            keep.mkdir(parents=True,exist_ok=True)
            path = keep / "review-preview.png"
            temporary = keep / "review-preview.part"
            got["image"].save(temporary,format="PNG")
            temporary.replace(path)
            import json
            try:
                exported = self._save_unfinished_pro_png(path, seed, dict(
                    meta or {}, text=text, prompt=prompt, style=style, model=getattr(self.painter, "model", ""),
                    stages=str(keep), phases=got["phases"]))
            except OSError as e:
                report = {"error": str(e)}
            else:   # 保存先からの道（日付のフォルダー/名前）。窓が会話に出し、ライブラリーに足す
                report = {"name": Path(exported).relative_to(self.out).as_posix()}
            # This is tied to the emitted preview, not mutable Studio state
            # that another image in the batch will replace.
            marker = keep / "review-preview.export"
            try:
                report_tmp = marker.with_suffix(".export.part")
                report_tmp.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
                report_tmp.replace(marker)
            except OSError:
                pass
            return prompt, path
        path = self._save(got["image"], seed, dict(meta or {}, text=text, prompt=prompt, seed=seed, style=style,
                                                   model=getattr(self.painter, "model", ""), way="phases", stages=str(keep),
                                                   phases=got["phases"], passed=True, interim=False))
        self._inspect(path, say)
        return prompt, path

    def _save_unfinished_pro_png(self, snapshot, seed, meta=None):
        """未完成の絵を、完成の絵と同じ保存先（日付のフォルダー）に未完成の印を付けて 1 枚だけ書く。
        前は保存先の下に未完成だけのフォルダーを作って分けたため、置き場が散らばり、一覧も 2 つに割れた"""
        import time
        from PIL import Image
        from atelier.files import storage
        with Image.open(snapshot) as im:
            im.load()
            image = im.copy()
        meta = dict(meta or {}, way="phases", seed=seed, passed=False, interim=False)
        return storage.save_png(image, storage.day_folder(self.out), f"{time.strftime('%Y%m%d-%H%M%S')}-{seed}",
                                meta, unfinished=True)

    def _draw_two(self, text, seed, two, style, size, say, meta):
        """構図（文で頼める模型）と仕上げ（SDXL のアニメの模型）を分けて描く（atelier/ai/two_stage.py）"""
        import time
        from atelier.ai import two_stage as twostage
        comp, render = two
        say(f"2 段で描きます（構図: {comp.name}、仕上げ: {render.name}）")
        say("頼みを描く言葉に直しています")
        sentence = self.words.to_prompt(text, tags=False)
        lost = list(getattr(self.words, "untranslated", []) or [])   # 構図の模型（文）に伝わらない語。次の to_prompt が消すので先に取る
        tags = self.words.to_prompt(text, tags=True)
        tell_lost(self, lost + list(getattr(self.words, "untranslated", []) or []), say)   # 仕上げの模型（タグ）に伝わらない語も合わせる
        # 仕上げ（SDXL）に、1 つの模型で描くときと同じ打ち消しを渡す（禁止ワードと「帽子なし」の hat）。前は空で、禁止した物が描かれた
        negative = list(getattr(self.words, "negative", []) or [])
        if negative:
            say("描かない物: " + ", ".join(negative))
        avoid = english_only(", ".join(dict.fromkeys(t.strip() for a in [getattr(self.painter, "avoid", "")] + negative
                                                     for t in str(a or "").split(",") if t.strip())))
        from atelier.ai import composition  # 意図の言葉が書かれていたときだけ構図を足す
        sentence, _ = composition.add(text, sentence, tags=False)
        tags, note = composition.add(text, tags, tags=True)
        if note:
            say(note)
        if style:
            tags = f"{tags}, {style}"
        sentence, tags = english_only(sentence), english_only(tags)   # 2 段の模型は prompt_args を通らないので、ここで日本語を除く
        # 1 つの模型で読んだ物は捨てて、段の処理にメモリを渡す。前は _pipe だけを捨てていたので、同じ部品を握っている
        # 直しの部品（_inpaint）・ラフの部品（_sketch）・描き重ねの部品（_img2img）が模型を丸ごとメモリに残し、
        # 段の模型と 2 つ分のメモリを使って足りなくなった
        if hasattr(self.painter, "unload"):
            self.painter.unload()
        else:
            self.painter._pipe = None
            release_memory()
        sentence0, tags0 = sentence, tags
        # 構図も仕上げも 1 回で終えない。仕上げの検品（result-*.json）を通らなければ、種を変えて構図から描き直す。
        # 通らなかったときは崩れの一番少ない回の絵を渡し、どの回の崩れも .json の redraws に残す
        variant = twostage.VARIANTS[0]
        best, redraws, missing_all = None, [], []
        from atelier.ai.stall import Stall
        watch = Stall(self.STALL)
        k = -1
        while True:   # 回数では切らない。崩れが減らない描き直しが続いたら止める（atelier/ai/stall.py）
            k += 1
            s_k = seed + 1000 * k
            if k:
                say(f"検品を通らなかったので、種を変えて構図から描き直しています（{k + 1} 回目）")
            sentence, tags = vary_background(sentence0, s_k, tags=False), emphasize(vary_background(tags0, s_k), missing_all)
            keep = self.out / ".stages" / f"{time.strftime('%Y%m%d-%H%M%S')}-{s_k}"
            try:
                path = twostage.run_stages(sentence, tags, s_k, comp.repo, render.repo, tuple(size or (832, 1216)), keep,
                                           variant, say=say, stopped=lambda: self.painter.stop, negative=avoid)
            except (Stopped, InterruptedError):
                raise   # 利用者が止めたのを「段が落ちた」として扱わない
            except Exception as e:   # noqa: BLE001  描き直しの段で落ちても、先に描けた崩れの一番少ない絵は渡す
                # 前は受けずに抜けていたので、描けた絵が .stages に残るだけで捨てられ、draw_anyway が小さい大きさ・
                # 別の種で 2 段を最初から描き直すか、全部落ちて「試した順に…」で描けなかったことになっていた
                if best is None or STOP.is_set() or getattr(self.painter, "stop", False) is True:
                    raise   # 描けた絵がまだ無いとき・止めたときは、今までどおり上げる（draw_anyway が段を下げて描き直すか止める）
                say(f"{k + 1} 回目の描き直しで段が落ちました（{explain(e)}）。崩れの一番少ない回の絵を使います")
                break
            result = twostage.read_result(keep, variant["name"])
            left = list(result.get("bad", [])) + [f"描かれていない: {m}" for m in result.get("missing", [])]
            # 仕上げの検品が passed を偽にした頼んでいない物・棚卸しの物・物の重複・架空の物も、残った崩れに数える
            # （1 つの模型で描く道の check_image と同じ書き方）。数えないと崩れ 0 件の回になり、描き直しが止まった
            left += [f"頼んでいない: {e}" for e in list(result.get("extra", [])) + list(result.get("inventory", []))]
            left += [f"物の重複: {e}" for e in result.get("duplicates", [])]
            left += [f"架空の物が描かれていない: {e}" for e in result.get("fictional", [])]
            missing_all += [m for m in result.get("missing", []) if m not in missing_all]
            redraws.append({"seed": s_k, "bad": left, "stages": str(keep)})
            if best is None or len(left) < len(best[1]):
                best = (path, left, s_k, keep, tags, sentence, result)
            if result.get("passed") or getattr(self.painter, "stop", False) or not result.get("checked", True):
                break
            if not watch.step(len(left)):
                say(f"{watch.patience} 回続けて描き直しても崩れが減らなかったので、描き直しを止めます")
                break
        path, left, seed, keep, tags, sentence, result = best
        if left:
            say(f"検品を通る絵が {len(redraws)} 回描いても出ませんでした（途中）。残った崩れ: " + "、".join(left[:5]))
        self.last_passed, self.last_left = bool(result.get("passed")), list(left)   # 窓が通らなかった絵に「描けました」と出さない
        from PIL import Image
        image = Image.open(path)
        saved = self._save(image, seed, dict(meta or {}, text=text, prompt=tags, sentence=sentence, seed=seed, style=style,
                                             model=render.repo, compose_model=comp.repo, way="two", stages=str(keep),
                                             redraws=redraws, passed=bool(result.get("passed"))))
        self._inspect(saved, say)
        return tags, saved

    last_check: dict | None = None
    # 質が先で、速さは後。時間がかかっても、崩れが消えるまで直して描き直す（3 回ずつでは崩れの残った絵を渡していた）。
    # 回数の上限は置かない。検品が読み違え続けて止まらなくなるのは、進みが止まったら止める見張りで防ぐ
    STALL = 3          # 続けて崩れが減らなかった回がこれだけ続いたら、手を替え尽くしたとして止める（atelier/ai/stall.py）

    HAND_MEMO = 4   # 手の検品の結果を覚えておく絵の数（描き終えたあとの検品で、渡す絵を測り直さないため）

    def _hand_check(self, image, prompt: str = ""):
        """手・足・顔の検品（hand_check.check）。測った絵と結果を覚え、描き終えたあとの検品（_inspect）が
        同じ絵を測り直さないようにする（前は渡す絵をもう一度測っていた。検品は 1 回に数秒かかる）"""
        from atelier.person import hand_check as handcheck
        memo = getattr(self, "_hand_memo", None)
        if memo is None:
            memo = self._hand_memo = []
        res = handcheck.check(image, asked=prompt)
        memo.append((image, prompt, res))
        del memo[:-self.HAND_MEMO]
        return res

    def _inspect(self, path: Path, say, image=None):
        """描いた絵の手と指を検品し、結果をアプリのデータの置き場の記録に残す（atelier/person/hand_check.py。保存先には書かない）。
        image（保存した絵そのもの）を描く流れの中でもう測ってあれば、その結果を使い、同じ絵を 2 度測らない"""
        known = next((res for img, _a, res in (getattr(self, "_hand_memo", None) or []) if image is not None and img is image), None)
        self._hand_memo = []   # 覚えた絵は、この 1 枚を渡したら手放す（次の頼みに古い絵をメモリに残さない）
        if known is not None:
            self.last_check = known
            from atelier.ai import finishers
            finishers.write_record(path, "check.json", known)
            return
        say("検品しています（手と指）")
        try:
            from atelier.person import hand_check as handcheck
            res = handcheck.check(path)
        except Exception as e:   # 検品で落ちても、描いた絵は渡す
            res = {"readable": False, "bad": [], "hands": [], "reason": f"検品で止まりました（{e}）"}
        self.last_check = res
        from atelier.ai import finishers
        finishers.write_record(path, "check.json", res)

    def _save(self, image, seed: int, meta: dict, where: Path | None = None, tag: str = "", unfinished: bool = False) -> Path:
        """絵を残し、頼み・描く言葉・種・作風・模型を PNG の文字の欄に埋める。履歴から同じ設定で描き直すため。
        保存先には絵だけを 1 枚置く（書き方は atelier/files/storage.py の 1 か所。崩れの残った絵は未完成の印が付く）"""
        import time
        from atelier.files import storage
        day = Path(where) if where is not None else storage.day_folder(self.out)   # 日付ごとのフォルダに分ける。前に保存した絵は動かさない
        # 種を固定して描き直しても前の絵を消さない。tag は同じ種の別の絵（案を仕上げた絵）を、元の絵と同じ秒でも別の名前にする
        return storage.save_png(image, day, f"{time.strftime('%Y%m%d-%H%M%S')}-{seed}{tag}", meta, unfinished=unfinished)

    def _fix_once(self, before, mask, prompt, seed, strength, k, count, say, reference, ref_scale):
        """1 回直して、縁に出た継ぎ目だけを元に戻し、残る所を細く描き直す"""
        from PIL import Image
        result = self.painter.redraw(prompt, seed, before, mask, strength=strength,
                                     on_step=lambda i, n: say(f"描いています（{i}/{n}・{k}/{count} か所目）"),
                                     reference=reference, ref_scale=ref_scale)
        for t in range(1, 3):
            seam = seams(before, result, mask)
            if seam is None:
                break
            if t == 1:
                say(f"継ぎ目を消しています（{k} か所目）")
                result = Image.composite(before, result, seam)   # 間違えた線だけを元の絵に戻す（消しゴム）
                continue
            result = self.painter.redraw(prompt, seed + 100, result, seam, strength=0.3,
                                         on_step=lambda i, n: say(f"描いています（{i}/{n}・{k}/{count} か所目の継ぎ目）"))
        return result

    def _fix_joined(self, before, mask, prompt, seed, strength, k, count, say, reference, ref_scale, recolor, target=None, circle=None):
        """1 か所を直し、囲みの外の続きとつないだ物を返す（edge_joins.settle の辞書）。left が 0 でなければ、絵に入れない。
        target は囲み circle から選んだ対象（mend_target.Target）。渡すと、描けた形に合わせて直す所を決め、対象でない所は変えない。
        前は囲みの外を 1 画素も変えず、縁に出た段を元の絵に戻していたので、線が正しい所へ動いた直しは、どれも縁で切れた"""
        from PIL import Image
        from atelier.ai import edge_joins, mend_joins, seam_fix
        if min(before.size) < mend_joins.SIDE_LEAST:   # 線 1 本が数画素の小さい絵では線を追えないので、縁の段を戻して色だけを合わせる
            flat = self._fix_once(before, mask, prompt, seed, strength, k, count, say, reference, ref_scale)
            image, tried = seam_fix.settle(before, Image.composite(flat.convert("RGB"), before, mask), mask, say=lambda t: say(f"{t}（{k} か所目）"))
            return {"image": image, "area": mask, "seam": mask, "outside": 0, "left": None,
                    "numbers": dict(**(tried[-1] if tried else {}), tries=len(tried))}

        def draw(image, where, turn):
            what = "か所目" if turn % 2 == 0 else "か所目のつなぎ目"
            extra = dict(reference=reference, ref_scale=ref_scale) if turn % 2 == 0 else {}
            return self.painter.redraw(prompt, seed + 100 * turn, image, where, strength=strength if turn % 2 == 0 else JOIN_STRENGTH,
                                       on_step=lambda i, n: say(f"描いています（{i}/{n}・{k}/{count} {what}）"), **extra)
        extra = {}
        # 広い面の一部（surface）と形を選べなかった囲み（ring）には、物の輪郭が無い。描けた絵を物の形に切り抜くと、切り抜いた縁が段になり、
        # 自分で作った段を「つながらない」と数えて、何枚も描いたあと直しを捨てた
        plain = target is not None and target.plain
        if target is not None and not plain:
            from atelier.ai import mend_target
            add = target.how == "add"
            extra = dict(room=mask if add else mend_target.room(mask, circle),
                         fit=lambda drawn, may: mend_target.fit(before, drawn, mask, may, add))
        got = edge_joins.settle(before, mask, draw, recolor, turns=1 if plain else JOIN_TURNS, say=lambda t: say(f"{t}（{k} か所目）"), **extra)
        return {**got, "numbers": dict(**seam_fix.measure(before, got["image"], got["area"]), left=got["left"], outside=got["outside"])}

    def source_words(self, source: str | None, image, say=None) -> str:
        """元の絵の言葉。その絵を描いたときの頼みの訳（記録の prompt）だけを使う。
        記録の無い絵からタグを読んで足すと、頼んでいない言葉（monochrome、transparent background など）が模型に渡ったので読まない"""
        if source:
            return source
        if say is not None:
            say("元の絵の記録が無いので、指示の言葉だけで直します")
        return ""

    def fix_words(self, note: str, source: str, style: str = "", say=None, lost_into: list | None = None,
                  picked: list[str] | None = None) -> str:
        """直す所 1 か所の描く言葉 = 指示の訳（前）＋ 元の絵の言葉（指示とぶつかる語を外す）＋ 画風。
        指示の訳だけで描かせると、訳が空のときは指示に関係なく同じ直しになり、訳せても周りと合わない物が出た。
        lost_into に並びを渡すと、訳せなかった語をそこへ足す（直しが済んだあとに窓が知らせに残す）。
        picked は、修正依頼の一覧のように指示の訳が用意されているときに渡す（訳さずにそのまま使い、元の絵の言葉と合わせる）"""
        from atelier.words.japanese_terms import fix_merge
        say = say or (lambda msg: None)
        if picked is not None:
            lost = []
        else:
            fp = getattr(self.words, "fix_prompt", None)   # 直しの表を持たない言葉の係（試験の偽物など）は描く頼みの訳を使う
            picked, lost = fp(note) if fp else ([t.strip() for t in self.words.to_prompt(note).split(",") if t.strip()] if note else [], [])
            self.last_fix_tags = picked   # 直したあとに、囲みの中に指示の物が描けたかを見る
        if lost:   # 黙って描かない。描くのは止めない
            say("赤ペンの指示のうち、訳せなかった語: " + "、".join(lost)
                + ("" if getattr(self.words, "ready", lambda: False)() else "（言葉の模型を入れると、この語も絵の模型に伝わります）"))
            if lost_into is not None:   # 進みの欄の 1 行は次の知らせですぐ上書きされたので、窓にも渡して残す
                lost_into.extend(w for w in lost if w not in lost_into)
        tags, dropped = fix_merge(picked, source or "")
        prompt = ", ".join(t for t in (", ".join(tags), style) if t)
        say(f"渡した言葉: {prompt or '（なし）'}" + (f"（指示とぶつかるので外した元の語: {', '.join(dropped)}）" if dropped else ""))
        return prompt

    def fix(self, image, regions: list[tuple], seed: int, on_status=None, style: str = "", strength: float = 0.75,
            reference=None, ref_scale: float = 0.6, check: bool = True, source: str | None = None):
        """赤ペン先生と範囲の描き直し。check を外すと崩れの検査をしない（ちびキャラのように絵全体を描き替える加工）。regions は (mask, 指示の文) の並び。直す所ごとに指示を描く言葉に直し、
        絵全体を順に描き直す。返すのは (描く言葉の並び, 描き直した絵全体の置き場)。直す所だけを貼り合わせない"""
        say = on_status or (lambda msg: None)
        if hasattr(self.painter, "on_note"):
            self.painter.on_note = say
        self.avoid_in_english(say)   # 赤ペン・直す・ちびキャラも禁止ワードを読むので、描き直す前に訳す
        from atelier.ai import seam_fix as seamfix
        prompts = []
        self.last_flaws = []   # 直したあとに見つけた崩れ（空なら見つからなかった。出来たかどうかは利用者が決める）
        self.last_seam = []    # 境目の数字（色の差、線のずれ、SSIM）。直した所ごと
        self.last_whole = {}   # 全体の確かめの数字（1 回だけ測って知らせる）
        lost_all = []   # 指示のうち訳せなかった語。直し終えたときに last_fix_lost に入れ、窓が知らせに残す
        result = image.convert("RGB")
        from PIL import Image as _Image, ImageChops as _Chops
        touched = _Image.new("L", image.size, 0)
        for k, (mask, note) in enumerate(regions, 1):
            selection = mask.convert("L").resize(image.size)
            accepted = selection.point(lambda v: 255 if v > 127 else 0) if check else selection
            if not check:
                touched = _Chops.lighter(touched, accepted)
            say(f"頼みを描く言葉に直しています（{k}/{len(regions)} か所目）")
            if k == 1 and check:
                source = self.source_words(source, image, say)
            target = None
            if check and getattr(mask, "ring", False):   # 赤ペンの囲みは目印。直す所は、囲みの中から選んだ対象の形
                from atelier.ai import mend_target
                say(f"囲みの中から直す物を選んでいます（{k}/{len(regions)} か所目）")
                target = mend_target.choose(result, accepted, note)
                if target is None:
                    said = f"{k} か所目: 囲みの中から直す物を選べなかったので、直していません。直す物に合わせて囲み直してください"
                    say(said)
                    self.last_flaws.append(said)
                    prompts.append("")
                    continue
                say(f"{target.told}（{k} か所目）")
            elif check and getattr(mask, "ring", None) is False:   # 画面で選び終えた対象
                from atelier.ai import mend_target
                target = mend_target.Target(accepted, "picked")
            circle = selection
            if target is not None:
                accepted = target.mask
            box = accepted.getbbox()
            if box:
                say(f"直す所: {k} か所目（左 {box[0]}・上 {box[1]}・右 {box[2]}・下 {box[3]}）／指示: {note or '（なし）'}")
            from atelier.ai.fix_requests import lookup as _fixreq
            req = _fixreq(note)   # 修正依頼の一覧から選んだ指示は、用意した言葉と強さで直す（日本語を模型にそのまま渡さない）
            if req and req.get("prompt"):
                self.last_fix_tags = []   # 前の囲みの語で「描けたか」を見ない
                # 修正依頼でも、渡す言葉は依頼の言葉（指示の訳）と元の絵の言葉。依頼の言葉だけだと、囲みの中が元の絵と関係なく描かれた
                prompt = self.fix_words(note, source, style, say, picked=[t.strip() for t in req["prompt"].split(",") if t.strip()]) \
                    if check else ", ".join(t for t in (req["prompt"], style) if t)
            else:
                prompt = self.fix_words(note, source, style, say, lost_into=lost_all) if check else ", ".join(
                    t for t in (self.words.to_prompt(note) if note else "", style) if t)   # 絵全体を描き替える加工（ちびキャラ）は今のまま
            say("絵の模型を読んでいます（初めの 1 回だけ時間がかかります）")
            before = result
            # 直したら確かめ、崩れが残れば種を替えて直し直す（CLAUDE.md の「ユーザーの決めたこと」: 崩れた所を全部直しきる。
            # 模型とのやり取りは 1 回で終えない）。止めるのは、崩れが消えたとき、崩れが減らなくなったとき（進みが止まった）、
            # 利用者が止めたときだけ。前の「直しは 1 回で終え、直すかどうかは利用者が決める」は流用元から写した AI の決めで、
            # 利用者の発言は残っていない（2026-12-15 に戻した）。
            # 赤ペンの直しは利用者の指示なので、崩れを理由に直しを捨てて直す前の絵に戻さない
            # （戻すと指示が AI の判定で無効になり、中身が元の絵と同じ直しが「直した」ように見えた）
            if req and req.get("strength"):
                power = float(req["strength"])
            else:
                power = fix_strength(strength, getattr(self, "last_fix_tags", [])) if check else strength
                if power != strength:
                    say(f"色や形を変える指示なので、強さ {power} で直します（低いと元の色と形が残った）")
            if not check:   # 絵全体を描き替える加工（ちびキャラ）
                result = self._fix_once(before, mask, prompt, seed + k, power, k, len(regions), say, reference, ref_scale)
                prompts.append(prompt)
                continue

            def attempt(turn):
                # 種は囲みごとの種（seed + k）と重ならないよう 1000 ずつ離す（私の推測）
                got = self._fix_joined(before, accepted, prompt, seed + k + 1000 * turn, power, k, len(regions), say, reference, ref_scale,
                                       recolor=power != strength, target=target, circle=circle)
                bad = [f.replace("1 か所目", f"{k} か所目", 1) for f in flaws(before, got["image"], got["seam"])]
                if got["left"] and target is not None and target.plain:
                    # 面の一部の色を変える直しでは、縁に色の境が出来るのが頼みどおりのことがある。捨てると、頼んだ直しが何も入らない
                    bad.append(f"{k} か所目: 直した所の縁に、まわりとの差が {got['left']} か所残っています")
                    got = {**got, "left": 0}
                return got, bad

            def weight(got, bad):   # 外の線とつながらない直しは、ほかの崩れがいくつ少なくても採らない
                return got["left"] or 0, len(bad)
            got, best_flaws = attempt(0)
            again_no = 0
            while (got["left"] or best_flaws) and not getattr(self.painter, "stop", False):
                again_no += 1
                say(f"崩れが残ったので、種を替えて直し直しています（{k} か所目・崩れ {len(best_flaws) + (got['left'] or 0)} 件）")
                new, bad = attempt(again_no)
                if weight(new, bad) >= weight(got, best_flaws):
                    break   # 崩れが減らない（進みが止まった）。前の直しのほうを残す
                got, best_flaws = new, bad
            self.last_seam.append(dict(region=k, **got["numbers"]))
            if got["left"]:
                best_flaws = [f"{k} か所目: 直した所と外の線が {got['left']} か所つながらないので、絵に入れていません。囲みを広げると直せることがあります"]
            else:
                result = got["image"]
                touched = _Chops.lighter(touched, got["area"])
                if box:
                    say(drawn_as_asked(result.crop(box), getattr(self, "last_fix_tags", []), k))
                if got["outside"]:
                    say(f"囲みの外の線の続きも {got['outside']} 画素合わせました（{k} か所目）")
            say(f"確かめました（{k} か所目・崩れ {len(best_flaws)} 件）")
            prompts.append(prompt)
            self.last_flaws += best_flaws
        if check:   # 最後に絵の全体を 1 回だけ測って知らせる（直し直しには繋げない）
            self.last_whole = seamfix.whole_check(image, result, touched)
            say(self.last_whole["note"])
        if self.last_flaws:
            say("崩れが見つかりました: " + " / ".join(self.last_flaws))
        # 重ねるレイヤーは直した所だけを見せる（外は元と同じ画素なので、下のレイヤーに描き足しても隠さない）
        layer = result.convert("RGBA")
        layer.putalpha(touched.point(lambda v: 255 if v > 0 else 0))
        path = self._save(layer, seed, dict(text=" / ".join(n for _m, n in regions), prompt=" / ".join(prompts), seed=seed,
                                            style=style, model=self.painter.model, mode="直す", flaws=self.last_flaws,
                                            source=source or ""))
        # 返す直前に入れ替える。案を並べる回は種ごとに直しを続けるので、初めに空にすると、
        # 窓が前の種の結果を受け取る間に空の並びを読むことがある
        self.last_fix_lost = lost_all
        return prompts, path
