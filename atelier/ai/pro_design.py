"""Pro モード（精度優先）の工程の設計を 1 か所に置く表。

工程の名前・順番・画材・レイヤー・下敷き・清書から後に残すかは、この表だけが決める。描く側（atelier/ai/phases.py）、
レイヤーの計算（atelier/paint/pro_layers.py）は、工程と順番と画材をここから読む。前は同じ決まりを各所に書き写していて、
1 か所を直すたびに別の所が設計から外れた。表は凍結した dataclass のタプルなので、実行中に書き換えられない。

設計（利用者の決めた形。Issue #453、2026-12-18）:
- 順番は 構図ラフ（鉛筆）→ アタリ（色鉛筆）→ 描き込みラフ（鉛筆）→ 線画（ペン）→ 清書（G ペン）→ 下塗り → 細部 → 影 → 明暗 → ハイライト → 仕上げ
- 構図ラフは小さな鉛筆ラフで、主役・配置・大きな形・画面の重心だけを決める（細部は描き込まない）。
  前の単一の「ラフ画」は、アタリの前の構図ラフと、アタリの後の描き込みラフに分けた
- 描き込みラフはアタリを土台に、髪・顔・服・手など題材に要る形と細部を鉛筆だけで描き、明暗も鉛筆で示す
- 線画はペンで描く。清書は G ペンで、線画の線から必要な線だけを残して入り抜きのある線にする
- 下塗りは 1 色ずつ面ごとに固有色を置く。細部は下塗り済みの面をもとに細かく塗り分ける
- 工程ごとに別のレイヤーにし、下の工程は薄くする
- 構図ラフ・アタリ・描き込みラフは線画までの物で、清書から後には残さない
- 影の色は下塗りのあとの「影」のレイヤーにだけ描く。線画には、元絵の暗い面に影・明暗のペンの斜線（ハッチング）を描く
  （atelier/ai/ink_shadow.py。0.1.270 で外して消えたので戻した）。線を全部引き、検品と直しも済んだ最後に引く。アタリと清書には描かない。
  鉛筆の明暗（黒鉛の濃淡）は描き込みラフのレイヤーにだけ置き、主役の上にだけ入れる（余白には引かない。下流へ渡さない）
- 工程の数に上限は決めない（直しの工程は同じ工程の行をもう一度使う。表の行の数は上限ではない）

実行時に設計を守らせる見張りは atelier/paint/pro_guard.py。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DesignPhase:
    name: str                 # 工程の名前（利用者に見せる名前）
    order: int                # 描く順番（1 から）
    medium: str               # 画材（atelier/paint/tool_motion.TOOLS の名前。pencil・color_pencil・pen・gpen・brush）
    layer: str                # 描くレイヤーの名前。工程ごとに別のレイヤー
    underlay: tuple = ()      # この工程を描くときに、薄くして下に敷く前の工程（下敷き）
    keep_after_clean: bool = True   # 清書から後に残すか。ラフ画とアタリは線画までの物なので残さない
    holds: tuple = ()         # 同じレイヤーに一緒に描く物


PHASES: tuple[DesignPhase, ...] = (
    DesignPhase("構図ラフ", 1, "pencil", "構図ラフ", keep_after_clean=False),
    DesignPhase("アタリ", 2, "color_pencil", "アタリ", underlay=("構図ラフ",), keep_after_clean=False),
    DesignPhase("描き込みラフ", 3, "pencil", "描き込みラフ", underlay=("アタリ",), keep_after_clean=False),
    DesignPhase("線画", 4, "pen", "線画", underlay=("構図ラフ", "アタリ", "描き込みラフ")),
    # 清書から後は構図ラフ・アタリ・描き込みラフを残さないので、下敷きは線画だけ
    DesignPhase("清書", 5, "gpen", "清書", underlay=("線画",)),
    # 色の工程の下敷きは、私の推測で空にしている（清書の線は薄くせずに見せる）。
    # 下塗りのレイヤーの名前は前の「塗り」のまま（レイヤーの分け方 atelier/paint/pro_layers.py を変えない）
    DesignPhase("下塗り", 6, "brush", "塗り"),
    DesignPhase("細部", 7, "brush", "細部"),
    DesignPhase("影", 8, "brush", "影"),
    DesignPhase("明暗", 9, "brush", "明暗"),
    DesignPhase("ハイライト", 10, "brush", "ハイライト"),
    DesignPhase("仕上げ", 11, "brush", "仕上げ"),
)

NAMES: tuple[str, ...] = tuple(p.name for p in PHASES)
CLEAN = "清書"                                        # ここから後は構図ラフ・アタリ・描き込みラフを残さない
LINES: tuple[DesignPhase, ...] = tuple(p for p in PHASES if p.order <= 5)   # 線の工程（構図ラフ〜清書）
COLORS: tuple[DesignPhase, ...] = tuple(p for p in PHASES if p.order > 5)   # 色の工程（下塗り〜仕上げ）
SKETCHES: tuple[str, ...] = tuple(p.name for p in PHASES if not p.keep_after_clean)   # 清書から後に残さない工程

# 描く側（atelier/ai/phases.py）の工程の名前と、前の版の名前 → 設計の工程の名前。設計の名前と違う物だけ。
# 光源は光の向きを決めて測るだけで絵を描かない（phases.py の drawer に無い）。絵は下塗りのままなので「下塗り」に当てる。
# 「塗り」は下塗りのレイヤーの名前（窓の pro_layers がレイヤーの名前で引く）。「ラフ画」「サムネイル」「ディテール」は前の版の名前
ALIASES = {"ラフ画": "構図ラフ", "サムネイル": "構図ラフ", "塗り": "下塗り", "光源": "下塗り", "ディテール": "細部",
           "線の仕上げ": "清書"}
UNDRAWN = ("目的",)   # 描く側にあるが、絵を描かない工程（設計の表に載せない）

_BY_NAME = {p.name: p for p in PHASES}


def phase(name: str) -> DesignPhase | None:
    """工程の名前（描く側の名前も可）から設計の行。設計に無い工程（目的など）は None"""
    return _BY_NAME.get(ALIASES.get(name, name))


def layer_of(name: str) -> str | None:
    got = phase(name)
    return got.layer if got else None


def medium_of(name: str) -> str | None:
    got = phase(name)
    return got.medium if got else None


def order_problems(names) -> list[str]:
    """工程の名前の並び（描く側の名前も可。直しで同じ工程が続くのは可）が、設計の順番に反する所の一覧。空なら設計どおり。
    設計に無い工程の名前（UNDRAWN を除く）も反する所として挙げる"""
    problems, last = [], None
    for name in names:
        if name in UNDRAWN:
            continue
        got = phase(name)
        if got is None:
            problems.append(f"「{name}」は設計の表にありません")
            continue
        if last is not None and got.order < last.order:
            problems.append(f"「{name}」（{got.name}、{got.order} 番目）が「{last.name}」（{last.order} 番目）の後にあります")
        last = got if last is None or got.order >= last.order else last
    return problems
