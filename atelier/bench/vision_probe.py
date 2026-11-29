"""思考の模型に絵を読ませられるかの確かめ。言葉の模型（Qwen3.5、Gemma）の GGUF と、絵を読む部品（mmproj）を取り、
llama.cpp の絵の受け口で、崩れた手と崩れていない手の切り出しを見せて、何がおかしいかを答えさせる。
答えと、読むのにかかった秒をログ（VISION の行）に出す。精度優先の直しで、崩れの囲みの絵を思考の模型に渡す前の確かめ"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ASK = ("This is a crop of a hand from an anime illustration. Is the hand drawn correctly? "
       "If something is wrong, say exactly what (for example: six fingers, fused fingers, missing thumb, extra joint), "
       "and how an artist would fix it, in one short sentence each. Answer in JSON: "
       '{"wrong": true|false, "what": "...", "fix": "..."}')

CROPS = [("x01", (468, 454, 579, 565), "broken"), ("x14", (388, 421, 505, 538), "broken"),
         ("s7", (500, 153, 651, 305), "ok"), ("x18", (500, 153, 651, 305), "broken")]


def main(out: Path):
    from huggingface_hub import hf_hub_download, list_repo_files
    from PIL import Image
    import llama_cpp
    from llama_cpp import Llama
    from llama_cpp import llama_chat_format as fmt
    out.mkdir(parents=True, exist_ok=True)
    print("llama_cpp", llama_cpp.__version__, flush=True)
    lib = Path(__file__).resolve().parents[2] / "library" / "handqc"
    results = []
    for repo in os.environ.get("PROBE_REPOS", "unsloth/Qwen3.5-2B-GGUF,unsloth/gemma-3-4b-it-GGUF").split(","):
        files = list_repo_files(repo)
        gguf = next((f for f in files if f.endswith("Q4_K_M.gguf")), None)
        mm = next((f for f in files if "mmproj" in f.lower() and "F16" in f), None) or next((f for f in files if "mmproj" in f.lower()), None)
        print("VISION files", repo, gguf, mm, flush=True)
        if not gguf or not mm:
            results.append({"repo": repo, "error": "GGUF か mmproj がありません"})
            continue
        try:
            mp = hf_hub_download(repo, gguf)
            pp = hf_hub_download(repo, mm)
            handlers = [h for h in ("Qwen25VLChatHandler", "Gemma3ChatHandler", "MTMDChatHandler", "Llava15ChatHandler") if hasattr(fmt, h)]
            print("VISION handlers", handlers, flush=True)
            for h in handlers:
                try:
                    llm = Llama(model_path=mp, chat_handler=getattr(fmt, h)(clip_model_path=pp, verbose=False), n_ctx=4096, verbose=False)
                except Exception as e:   # noqa: BLE001  この受け口では読めない。次を試す
                    print("VISION load-fail", repo, h, type(e).__name__, str(e)[:200], flush=True)
                    continue
                for name, box, judge in CROPS:
                    f = next((p for p in (lib / f"{name}.png", lib / f"{name}.jpg") if p.exists()), None)
                    crop = Image.open(f).convert("RGB").crop(box).resize((336, 336))
                    p = out / f"{name}.png"
                    crop.save(p)
                    import base64
                    uri = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
                    t = time.perf_counter()
                    try:
                        r = llm.create_chat_completion(messages=[{"role": "user", "content": [
                            {"type": "image_url", "image_url": {"url": uri}}, {"type": "text", "text": ASK}]}], max_tokens=160, temperature=0.2)
                        ans = r["choices"][0]["message"]["content"]
                    except Exception as e:   # noqa: BLE001
                        ans = f"例外 {type(e).__name__}: {str(e)[:200]}"
                    row = {"repo": repo, "handler": h, "crop": name, "judge": judge, "seconds": round(time.perf_counter() - t, 1), "answer": ans}
                    results.append(row)
                    print("VISION " + json.dumps(row, ensure_ascii=False), flush=True)
                break
        except Exception as e:   # noqa: BLE001
            results.append({"repo": repo, "error": f"{type(e).__name__}: {e}"})
            print("VISION error", repo, type(e).__name__, str(e)[:300], flush=True)
    (out / "vision.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "vision-out"))
