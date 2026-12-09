"""Small art-medium and still-life intent readers for Plus."""
import re

STYLE_TOKENS = {
    "watercolor": r"watercolou?r|水彩",
    "gouache": r"gouache|poster colou?r|ガッシュ|不透明水彩|ポスターカラー",
    "oil": r"oil painting|oil paint|oil portrait|oil on canvas|alla prima|油彩|油絵",
    "graphite": (r"(?:^|[,;])\s*(?:graphite|charcoal)\s*(?=[,;]|$)"
                 r"|\b(?:in|with|using)\s+(?:graphite|charcoal)(?:\s+(?:sticks?|pencils?))?\s*(?=[,;.!?]|$)"
                 r"|\b(?:graphite|charcoal)\s+(?:sketch|study|portrait|drawing|illustration|on paper)\b"
                 r"|pencil drawing|鉛筆画|木炭画|木炭デッサン|木炭で|デッサン"),
    "ink": r"ink drawing|line[- ]?art only|ペン画|線画のみ|線画だけ",
    "cel": r"cell?[- ]?shad(?:e|ed|ing)|anime illustration|anime coloring|アニメ塗り|セル画|セル塗り",
}

def _wants(text, terms):
    for m in re.finditer(terms, text,re.I):
        if not re.search(r"(?:\bno |\bnot |\bwithout )(?:any |a |the )?$",text[max(0,m.start()-22):m.start()],re.I):
            if not re.match(r"(?:は|を)?(?:なし|無し|使わない|不要)",text[m.end():]):
                return True
    return False


def style_for(prompt):
    return next((kind for kind in ("gouache","watercolor","oil","graphite","ink","cel")
                 if _wants(prompt, STYLE_TOKENS[kind])), "neutral")


def layout_for(prompt):
    """Route only clauses and objects that this scene can actually draw."""
    palette=style_for(prompt)
    if palette!="gouache":
        return None
    clauses=[part.strip() for part in prompt.split(",")]
    table=r"(?:a )?(?:pale )?(?:wooden|wood) (?:kitchen )?table"
    subjects={
        "teapot": r"(?:one|1) glossy (?:cobalt )?blue ceramic teapot and (?:one|1) green pear",
        "mug": r"(?:one|1) glossy (?:teal|turquoise) ceramic mug and (?:one|1) matte red apple",
    }
    context=rf"(?:gouache painting|{table}|off-white background|soft afternoon window light(?: from (?:the )?(?:left|right))?|clearly defined silhouette|no people)"
    for name,subject in subjects.items():
        expression=rf"(?:still life of )?{subject}(?: on {table})?"
        if (sum(bool(re.fullmatch(expression,p,re.I)) for p in clauses)==1
            and any(re.search(rf"(?:^| on ){table}$",p,re.I) for p in clauses)
            and all(re.fullmatch(rf"(?:{context}|{expression})",p,re.I) for p in clauses)):
            return name
    return None


def plan_for(prompt):
    import re
    style=style_for(prompt)
    if style not in ("oil","watercolor"):
        return None
    clauses=[x.strip() for x in prompt.split(",")]
    if style=="watercolor":
        clauses=[x for x in clauses if not late_line_requested(x,clause_only=True)]
    medium=r"oil painting|oil paint|oil on canvas|油彩|油絵|watercolou?r(?: painting)?|水彩(?:画)?"
    hit=[i for i,c in enumerate(clauses) if re.fullmatch(medium,c,re.I)]
    if len(hit)!=1:
        return None
    clauses[hit[0]]="gouache painting"
    scene=layout_for(", ".join(clauses))
    return (scene,style) if scene else None


def late_line_requested(text, *, clause_only=False):
    import re
    rule=r"selective ink after washes|必要な箇所にだけ後から線"
    test=re.fullmatch if clause_only else re.search
    return bool(test(rule,text,re.I))
