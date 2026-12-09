# Pro: finishing passes by medium

Early sketch and guide are decisions about pose, proportion and depth. Do not use them as a substitute for the drawing or as a long replay before cleanup and color. The finishing stage starts with the accepted color/line layers. Its operations may add, preserve or omit marks. The final QC decision remains separate.

## Evidence and implementation interpretations

| Profile | Proposed execution | Intentionally omitted | Primary evidence |
|---|---|---|---|
| Cel / line-led illustration | large shadow planes → selected hard edges → integrate selected line color → small focal lights | Dry brush, sweeping whole-canvas edge blur | [森倉円: 色の調整・仕上げ](https://tips.clip-studio.com/ja-jp/articles/818), [TNSK: 着彩](https://tips.clip-studio.com/ja-jp/articles/1600). Existing line work remains on its own layer. |
| Transparent watercolor | reserve paper → light glaze → let chosen boundaries soften → optional dry marks | Uniform opaque retouch or blanket white highlight | [The Met: Watercolor](https://www.metmuseum.org/ja/perspectives/materials-and-techniques-drawing-watercolor). Overlap and preservation policies approximate observed wet/dry practice digitally, not fluid simulation. |
| Gouache / opaque watercolor | group large values → edge decisions → opaque focal edges → dry marks → selective opaque light | Preserving every white area as if it were watercolor | [James Gurney, Painting Across Edges](https://gurneyjourney.blogspot.com/2018/02/painting-across-edges.html). This is one useful workflow, not a necessary order for every opaque painter. |
| Oil, layered vs. direct | mass/edges → glaze **if requested** → localized dry/oil surface mark → focused light | Mandatory glazing for alla prima, uniform speculars | [NGA: Lucretia technical examination](https://www.nga.gov/research/publications/dutch-paintings-seventeenth-century/rembrandt-van-rijn-lucretia-1664), [NGA: Technical Glossary](https://www.nga.gov/research/publications/technical-glossary), [Gurney: brushstrokes](https://gurneyjourney.blogspot.com/2016/07/ten-tips-for-better-brushstrokes.html). |
| Graphite | reserve highlights → directional hatching when supported → consider lifting → review | Colored glazes and default colored highlights; unsupported lifting is recorded and skipped | [The Met: Graphite](https://www.metmuseum.org/it/perspectives/materials-and-techniques-drawing-graphite). |
| Ink only | preserve paper; add hatching only where the selected plan and visual support allow; review | Color passes | [Design Studio Press: Framed Ink](https://designstudiopress.com/products/framed-ink) emphasizes storytelling by value, composition and light. |

[Color and Light](https://publishing.andrewsmcmeel.com/book/color-and-light/) provides a broader framework for light, material, and atmospheric influence. [Successful Drawing](https://titanbooks.com/5916-creative-illustration/) gives the construction/proportion and planes framework; these are not a reason to delay work replaying a long drawing of guide marks. This is a selected source set, not a claim to have read every book.

## Scope and implementation

- These are separate Pro plan steps between the colored detail stage and final inspection, when the selected medium is oil, watercolor, gouache or cel. Unspecified styles, graphite/ink-only runs, Plus, Select and AI keep their existing plan.
- A finished step records the tool and actual strokes or why no marks were warranted. Untouched paper in eligible areas is preserved in watercolor. An earlier stage's paint method is not changed by this finish recipe.
- Replanning the drawing retains the applicable style operations. An interrupted operation resumes at the same plan step. Final QC is still a separate gate. This is not a physical paint simulation or a claim that all finished images pass.
- The notes below describe prior isolated experiments; their additional heuristics are not enabled by this set of plan steps.

### Local garment color before shadow and detail

[Wasabi's garment demonstration](https://tips.clip-studio.com/en-us/articles/670)
uses separate garment base-color and shadow layers so a color correction does
not repaint folds or neighboring features. The experimental recipe corrects
explicit dark-blue coat requests before colored finishing, clips that operation
to eligible upper-clothing pixels, and preserves darker folds. Later finish
brushes may not reintroduce the old pigment on those pixels. If the area is
ambiguous the general path skips; a special red-scarf, explicitly waist-up,
neutral-background portrait fallback is not a general person parser.

### 2026-12-09: opaque brush texture is not a post-process filter
- [Winsor & Newton, gouache vs watercolour](https://www.winsornewton.com/blogs/guides/difference-between-gouache-watercolour): concentrated opaque pigment and coverage make local overlapping color strokes different from glazing.
- [Winsor & Newton, watercolour questions](https://www.winsornewton.com/blogs/articles/top-watercolour-questions): drier tools produce broken pigmented marks, not uniform image noise.
- [James Gurney, Gradients: Color, Form, Illusion](https://jamesgurney.com/products/gradients-color-form-illusion): the author's study description identifies gradients as useful for form, including gouache. Only the public description was checked here, not the paid footage.
- Implementation inference: curate contrast and working area of the marks around material and light. A first uniformly strong scumble looked more like scratched enamel in the actual bronze-blue crop, so that variant was rejected. The follow-on test conservatively skips ceramic glare centers and limits pigment variation by material; this is not a claim of fidelity to professional gouache.

### Hand construction and finishing probes

- [Stan Prokopenko: How to Draw Hands from Imagination](https://www.proko.com/course-lesson/how-to-draw-hands-from-imagination-step-by-step): determine which side of the palm faces the viewer and use the outer fingers to establish the fan. Shorten projected lengths according to palm orientation rather than making fingers uniformly long.
- [Miyuli: 構造を意識する！立体的な手と足の描き方講座](https://www.clipstudio.net/oekaki/archives/156460): establish a simple mitten-like mass first; reserve separate tips, varying contours and details for the next pass. In evaluation, do not require nails on the palmar view.
- [しぐれうい: さまざまな手の描き方講座](https://www.clipstudio.net/oekaki/archives/151412): distinguish palm, four fingers, thumb, and thumb base. For an explicitly frontal, open pose, validate a connected wrist/palm, four fingers with a non-flat knuckle arc, distinct opposed thumb, and readable web spaces before paying for finish. For occluded or foreshortened poses do not simply require five visible tips.
