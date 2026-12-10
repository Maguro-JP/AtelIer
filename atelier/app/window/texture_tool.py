"""Material texture dialog, shared with the deterministic drawing tool."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QLabel, QSpinBox, QVBoxLayout)
from PIL import Image
from atelier.app.window.image_convert import gray_to_pil, qimage_from_pil, qimage_to_pil_rgba
from atelier.paint import material_texture as textures


class MaterialDialog(QDialog):
    def __init__(self, parent=None, preview_base=None):
        super().__init__(parent)
        self.setWindowTitle("素材の質感")
        self.preview_base = preview_base if preview_base is not None else Image.new("RGB", (240, 150), "#b4ae9c")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.material = QComboBox(self)
        for key, label in textures.PRESETS.items():
            self.material.addItem(label, key)
        form.addRow("素材", self.material)

        def spin(name, lo, hi, initial, suffix=""):
            control = QSpinBox(self)
            control.setRange(lo, hi)
            control.setValue(initial)
            control.setSuffix(suffix)
            form.addRow(name, control)
            return control

        self.count = spin("数（256 px あたり）", 1, 128, textures.DEFAULT_COUNT)
        self.density = spin("濃度", 0, 100, 35, " %")
        self.angle = spin("向き", -180, 180, 0, "°")
        self.protect = QCheckBox("濃い線を保護する", self)
        self.protect.setChecked(True)
        form.addRow(self.protect)
        layout.addWidget(QLabel("質感の見本（適用すると別レイヤーになります）", self))
        self.preview = QLabel(self)
        layout.addWidget(self.preview)
        btn = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        btn.accepted.connect(self.accept)
        btn.rejected.connect(self.reject)
        layout.addWidget(btn)
        self.material.currentIndexChanged.connect(self.render_sample)
        for widget in (self.count, self.density, self.angle):
            widget.valueChanged.connect(self.render_sample)
        self.protect.toggled.connect(self.render_sample)
        self.render_sample()

    def settings(self):
        return dict(material=self.material.currentData(), count=self.count.value(),
                    density=self.density.value(), angle=self.angle.value(),
                    protect_ink=self.protect.isChecked())

    def render_sample(self):
        mask = Image.new("L", self.preview_base.size, 255)
        sample = textures.apply(self.preview_base, mask, **self.settings())
        self.preview.setPixmap(QPixmap.fromImage(qimage_from_pil(sample)))


def open_material_tool(window, mark=0):
    if window.thread or not window.canvas.layers:
        return False
    if mark:
        marks = window.canvas.redpen.masks()
        mask = gray_to_pil(marks[mark-1]).convert("L") if 1 <= mark <= len(marks) else None
    else:
        mask = window._region_mask()
    if mask is None or not mask.getbbox():
        window.notify("質感を入れる場所を選んでください", "info", "選択ツールか赤ペンで先に囲みます")
        return False
    base = qimage_to_pil_rgba(window.canvas.flatten())
    x0,y0,x1,y1 = mask.getbbox()
    cx,cy = (x0+x1)//2,(y0+y1)//2
    sample = base.crop((max(x0,cx-120),max(y0,cy-75),min(x1,cx+120),min(y1,cy+75)))
    if min(sample.size) < 24:
        sample = Image.new("RGB", (240,150), "#b4ae9c")
    dlg = MaterialDialog(window, sample)
    if not dlg.exec():
        return False
    options = dlg.settings()
    overlay = textures.layer(base, mask, **options)
    if not overlay.getbbox():
        return False
    with TemporaryDirectory(prefix="atelier-texture-") as folder:
        p = Path(folder)/"texture.png"
        overlay.save(p)
        window.canvas.add_image_layer(str(p), f"質感：{textures.PRESETS[options['material']]}")
    window._refresh_layers()
    return True
