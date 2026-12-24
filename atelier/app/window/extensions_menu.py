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

    def tell_extension_troubles(self):
        """読めなかった・付けられなかった拡張を、理由つきで知らせる。黙っていると、メニューが出ない訳が分からない"""
        from atelier import extensions, specialties
        said = extensions.take_troubles()
        for field in specialties.FIELDS:
            try:
                folder, _revision, why = specialties.choose(field)
            except ImportError as e:   # 開発で決めた置き場が合わない
                folder, why = None, str(e)
            if folder is None and why:
                said.append(why)
        if said:
            self.notify("使えない拡張があります", "error", "　".join(said) + "　AtelIer を開き直しても出るときは、その拡張を入れ直してください")

    def add_extension(self, field: str):
        """拡張を取って入れる。描く部品はその場で使え、拡張のメニューは次の起動から出る"""
        self.add_extensions([field])

    def add_extensions(self, fields: list, then=None) -> bool:
        """拡張をまとめて入れ、終わったら then を呼ぶ（入らなくても呼ぶ）。描いている間なら始めずに False"""
        from atelier import specialties
        if self.busy("拡張を入れる"):
            return False
        pins = extension_setup.catalog()
        titles = "・".join(pins[f]["title"] for f in fields)
        self.activity.begin(f"{titles} を入れる", "拡張")

        def work(_step):
            failed = {}
            for f in fields:
                title = pins[f]["title"]
                try:
                    if not extension_setup.installed(f):
                        extension_setup.fetch(f, lambda i, n, t=title: self.task.status.emit(f"{t} を入れています（{i}/{n}）"))
                except (OSError, RuntimeError, ValueError) as e:
                    failed[f] = f"{type(e).__name__}: {e}"
                    break   # ネットに届かないときに、残りの分も待たせない
            return failed

        def ready(failed):
            usable = [f for f in fields if f in specialties.FIELDS and extension_setup.installed(f) and specialties.reopen(f)]
            missed = [f for f in fields if not extension_setup.installed(f)]
            self._end("拡張を入れました" if not missed else "入らなかった拡張があります")
            menus = [f for f in fields if f not in missed and "package" in pins[f]]
            if len(missed) < len(fields):
                self.notify("・".join(pins[f]["title"] for f in fields if f not in missed) + " を入れました", "ok",
                            "　".join(t for t in ("描く部品は、このまま使えます" if usable else "",
                                                 "足したメニューは、AtelIer を開き直すと出ます" if menus else "") if t))
            if missed:
                self.notify("・".join(pins[f]["title"] for f in missed) + " を入れられませんでした", "error",
                            "　".join(failed.values()) or "ヘルプの「拡張（各 Designer）」から、もう一度入れてください")
            if then is not None:
                then()
        self._run_task(work, ready)
        return True

    def pro_needs(self) -> list:
        """Pro の質に要る拡張のうち、まだ使えない物。開発と試験で「読まない」と決めた物は数えない"""
        import os
        from atelier import specialties
        return [f for f in extension_setup.PRO if os.environ.get(specialties.dir_env(f)) != "none" and not specialties.ready(f)]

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
