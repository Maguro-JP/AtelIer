"""Pro モード（精度優先）の工程の設計を 1 か所に置く表。

工程の名前・順番・画材・レイヤー・下敷き・清書から後に残すかは、この表だけが決める。描く側（atelier/ai/phases.py）、
レイヤーの計算（atelier/paint/pro_layers.py）は、工程と順番と画材をここから読む。前は同じ決まりを各所に書き写していて、
1 か所を直すたびに別の所が設計から外れた。表は凍結した dataclass のタプルなので、実行中に書き換えられない。

設計（利用者の決めた形）:
- 順番は ラフ画（鉛筆）→ アタリ（色鉛筆）→ 線画（ペン）→ 清書（G ペン）→ 塗り → 影 → 明暗 → ハイライト → 仕上げ
- ラフ画は鉛筆で描いた鉛筆画。線画はペンで描く。清書は G ペンで、線画の線から必要な線だけを残して入り抜きのある線にする
- 工程ごとに別のレイヤーにし、下の工程は薄くする
- アタリとラフ画は線画までの物で、清書から後には残さない
- 影の色は塗りのあとの「影」のレイヤーにだけ描く。線画には、元絵の暗い面に影・明暗のペンの斜線（ハッチング）を描く
  （atelier/ai/ink_shadow.py。0.1.270 で外して消えたので戻した）。アタリと清書には描かない。
  ラフ画は鉛筆の絵なので、主役の上にだけ黒鉛の濃淡（斜線とぼかし）で明暗を入れる（余白には引かない。ラフ画のレイヤーにだけ置き、下流へ渡さない）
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
    DesignPhase("ラフ画", 1, "pencil", "ラフ画", keep_after_clean=False),
    DesignPhase("アタリ", 2, "color_pencil", "アタリ", underlay=("ラフ画",), keep_after_clean=False),
    DesignPhase("線画", 3, "pen", "線画", underlay=("ラフ画", "アタリ")),
    # 清書から後はラフ画とアタリを残さないので、下敷きは線画だけ
    DesignPhase("清書", 4, "gpen", "清書", underlay=("線画",)),
    # 色の工程の下敷きは、私の推測で空にしている（清書の線は薄くせずに見せる）
    DesignPhase("塗り", 5, "brush", "塗り"),
    DesignPhase("影", 6, "brush", "影"),
    DesignPhase("明暗", 7, "brush", "明暗"),
    DesignPhase("ハイライト", 8, "brush", "ハイライト"),
    DesignPhase("仕上げ", 9, "brush", "仕上げ"),
)

NAMES: tuple[str, ...] = tuple(p.name for p in PHASES)
LINES: tuple[DesignPhase, ...] = PHASES[:4]          # 線の工程（ラフ画・アタリ・線画・清書）
COLORS: tuple[DesignPhase, ...] = PHASES[4:]         # 色の工程（塗り〜仕上げ）
CLEAN = "清書"                                        # ここから後はラフ画とアタリを残さない
SKETCHES: tuple[str, ...] = tuple(p.name for p in PHASES if not p.keep_after_clean)   # 清書から後に残さない工程

# 描く側（atelier/ai/phases.py）の工程の名前 → 設計の工程の名前。描く側の名前のうち設計の名前と違う物だけ。
# 光源は光の向きを決めて測るだけで絵を描かない（phases.py の drawer に無い）。絵は下塗りのままなので「塗り」に当てる。
# 前は明暗に当てていて、描く側の並び（光源 → 影）が設計の順番（影 → 明暗）に反した。ディテールを仕上げに当てたのは私の推測
ALIASES = {"サムネイル": "ラフ画", "下塗り": "塗り", "光源": "塗り", "ディテール": "仕上げ", "線の仕上げ": "清書"}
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
