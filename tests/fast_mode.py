"""窓の経路で描かせる試験を、設定の「高速モード」（tool_motion.FAST、人の手の 16 倍）で流す共通の準備。

筆の動き（上げて移る・跳ばない・上げている間に描かない）、レイヤー、出来た絵を見る試験は、描く様子の速さに左右されないので、
試験の始めに use() を呼んで高速モードで流す（描く様子を待つ時間を縮める）。速さそのものを測る試験（test_plus_pace、
test_tool_paper_speed_cap、test_pro_brush_human_speed）は呼ばず、setUp で高速モードを外して表の倍率で流す。
試験はファイルごとに別の処理で流す（scripts/run_tests.py）ので、ほかの試験には移らない。
環境変数 ATELIER_FAST=0 を付けて流すと、use() を呼んだ試験も表の倍率で流す（高速モードで見落としていないかを比べるため）。
"""
import os


def use():
    if os.environ.get("ATELIER_FAST") == "0":
        return
    # 窓が設定を当てるとき（settings.apply_debug）も高速モードが残るよう、環境変数でも入れる
    os.environ["ATELIER_FAST"] = "1"
    from atelier.paint import tool_motion
    tool_motion.FAST = True
