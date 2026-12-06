"""空の diffusers。描く部品の無い機械で、部品が置いてあるかの確かめ（importlib.util.find_spec）だけを通すために置く。

中身は足さない。diffusers の中身を使う所は、空のままなら AttributeError や ImportError で落ちて気づける。
使い方と訳は tests/model_parts.py。"""
