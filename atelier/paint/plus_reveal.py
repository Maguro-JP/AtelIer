"""Brush-path presentation of the accepted Plus raster (not new painting)."""
import math

from PIL import Image, ImageChops, ImageDraw


class _PathReplay:
    def __init__(self, before, after):
        from atelier.app.window.image_convert import qimage_from_pil
        self.before = before.convert("RGB")
        self.after = after.convert("RGB")
        self.paper = qimage_from_pil(self.before)
        difference = ImageChops.difference(self.before, self.after)
        r, g, b = difference.split()
        self.remaining = ImageChops.lighter(ImageChops.lighter(r, g), b)
        self.current = self.before.copy()
        self.steps = iter(())

    def _dab(self, start, end, radius):
        """Copy accepted pixels only inside the swept, round brush footprint."""
        x, y = end
        left = max(0, int(min(start[0], x) - radius))
        top = max(0, int(min(start[1], y) - radius))
        right = min(self.after.width, math.ceil(max(start[0], x) + radius + 1))
        bottom = min(self.after.height, math.ceil(max(start[1], y) + radius + 1))
        box = left, top, right, bottom
        if right <= left or bottom <= top or not self.remaining.crop(box).getbbox():
            return False
        mask = Image.new("L", (right-left, bottom-top))
        draw = ImageDraw.Draw(mask)
        a = start[0]-left, start[1]-top
        b = x-left, y-top
        draw.line((a, b), fill=255, width=2*radius+1)
        for px, py in (a,b):
            draw.ellipse((px-radius,py-radius,px+radius,py+radius), fill=255)
        if not ImageChops.multiply(mask, self.remaining.crop(box)).getbbox():
            return False
        self.current.paste(self.after.crop(box), (left, top), mask)
        self.remaining.paste(0, box, mask)
        return True

    def _sweep(self, divisions):
        """Move across remaining color or missed ink in adjacent short passes."""
        box = self.remaining.getbbox()
        if box is None:
            return
        left, top, right, bottom = box
        radius = max(3, math.ceil(math.hypot(right-left, bottom-top) / divisions))
        pitch = max(1, int(radius * .75))
        for row, y in enumerate(range(top, bottom, pitch)):
            xs = list(range(left, right, pitch))
            if row % 2:
                xs.reverse()
            previous = None
            for x in xs:
                # Break the stroke over empty paper; don't connect separate marks.
                point = x,y
                if self._dab(previous or point, point, radius):
                    previous = point
                    yield x, y, radius
                else:
                    previous = None

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        tip = next(self.steps)
        return qimage_from_pil(self.current), tip


class ColorReplay:
    """Reveal accepted color inside the brush footprint, over accepted ink."""
    def __init__(self, before, after):
        from atelier.app.window.image_convert import qimage_from_pil

        self.visible = before.convert("RGB")
        self.after = after.convert("RGB")
        self.paper = qimage_from_pil(self.visible)
        self.radius = max(1, min(self.after.size) // 9)
        step = max(1, int(self.radius * 1.25))
        w, h = self.after.size
        xs = sorted({*range(0, w, step), w - 1})
        ys = sorted({*range(0, h, step), h - 1})
        self.points = iter((x, y) for row, y in enumerate(ys)
                           for x in (xs if row % 2 == 0 else reversed(xs)))
        r = self.radius
        self.dab = Image.new("L", (2 * r + 1, 2 * r + 1))
        ImageDraw.Draw(self.dab).ellipse((0, 0, 2 * r, 2 * r), fill=255)

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil

        w, h = self.after.size
        r = self.radius
        for x, y in self.points:
            l, t = max(0, x - r), max(0, y - r)
            box = (l, t, min(w, x + r + 1), min(h, y + r + 1))
            mask = self.dab.crop((l - x + r, t - y + r, box[2] - x + r, box[3] - y + r))
            before, after = self.visible.crop(box), self.after.crop(box)
            shown = Image.composite(after, before, mask)
            if ImageChops.difference(before, shown).getbbox() is not None:
                self.visible.paste(shown, box)
                return qimage_from_pil(self.visible), (x, y, r)
        raise StopIteration


class InkTraceReplay(_PathReplay):
    """Follow trace paths before covering any remaining accepted marks locally."""

    def __init__(self, before, after, strokes, source_size, frames=45):
        super().__init__(before, after)
        self.frames = frames
        self.steps = self._trace(strokes, source_size, frames)

    def _trace(self, strokes, source_size, frames):
        w, h = self.after.size
        sw, sh = source_size
        paths = [[(round(x*w/sw), round(y*h/sh)) for x, y, _ in op["points"]]
                 for op in strokes if op["points"]]
        distance = sum(math.dist(a, b) for path in paths for a, b in zip(path, path[1:]))
        step = max(2, distance / max(1, frames - len(paths)))
        radius = max(2, round(max(w,h)/260))
        count = 0
        # The presentation stays short even if extraction produced many specks.
        # Before exceeding the budget, switch to local sweeps for the residue.
        for path in paths:
            if count >= frames:
                break
            start = path[0]
            travel = 0.
            changed = self._dab(start, start, radius)
            for a, b in zip(path, path[1:]):
                n = max(1, math.ceil(math.dist(a, b)/step))
                for i in range(1, n+1):
                    end = tuple(round(p + (q-p)*i/n) for p, q in zip(a, b))
                    changed = self._dab(start, end, radius) or changed
                    travel += math.dist(start, end)
                    start = end
                    if travel >= step and changed:
                        count += 1
                        yield *end, radius
                        travel, changed = 0., False
                        if count >= frames:
                            break
                if count >= frames:
                    break
            if changed:
                count += 1
                yield *start, radius
        for point in self._sweep(15):
            count += 1
            yield point
        # Nothing to reveal in remaining ticks on a very short path.
        for _ in range(max(0, frames-count)):
            yield None
