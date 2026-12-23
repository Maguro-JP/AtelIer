"""窓の部品: 拡張のメニュー。各 Designer の拡張が入っているかを見せ、無い物は押すだけで入れる"""
from __future__ import annotations

from atelier.app import extension_setup

WHAT = {"person": "人物・キャラクターを、目・口・手・髪・体の形を測って描き、検品します。三面図・表情差分・キャラクターシートも作れます",
        "machine": "乗り物の車輪を測って検品します", "interior": "部屋の傾きを測って検品します",
        "garment": "服の色と形を測って直します", "logo": "ロゴ・マーク・スタンプを作ります", "solid": "絵を 3D の形にします",
        "emblem": "エンブレムを作ります", "stamp": "はんこ・スタンプの形を作ります", "virtual": "アバター・空間・道具を作ります"}


class ExtensionsMixin:
    def fill_extensions_menu(self):
        self.extensions_menu.clear()
        self.extensions_menu.setToolTipsVisible(True)
        for field, pin in extension_setup.catalog().items():
            have = extension_setup.installed(field)
            act = self.extensions_menu.addAction(f"{pin['title']}（入っています）" if have else f"{pin['title']} を入れる",
                                                 lambda f=field: self.add_extension(f))
            act.setToolTip(WHAT.get(field, ""))
            act.setEnabled(not have)

    def add_extension(self, field: str):
        """拡張を取って入れる。部品は起動のときに読むので、次の起動から使える"""
        title = extension_setup.catalog()[field]["title"]
        if getattr(self, "thread", None):
            self.busy("拡張を入れる")
            return
        self.activity.begin(f"{title} を入れる", "拡張")

        def ready(_where):
            self.activity.end(f"{title} を入れました", None, record=False)
            self.notify(f"{title} を入れました", "ok", "AtelIer を閉じて、もう一度開くと使えます")
        self._run_task(lambda on_step: str(extension_setup.fetch(field, on_step)), ready)

    def need_extension(self, field: str) -> bool:
        """その分野の部品が無ければ、入れられることを知らせて True を返す"""
        from atelier import specialties
        if specialties.ready(field):
            return False
        title = specialties.FIELDS[field].title
        if extension_setup.installed(field):
            self.notify(f"{title} は次の起動から使えます", "info", "AtelIer を閉じて、もう一度開いてください")
        else:
            self.notify(f"{title} の拡張が要ります", "info", f"{WHAT[field]}。ここを押すと入れます", on_click=lambda: self.add_extension(field))
        return True
