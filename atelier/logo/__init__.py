"""ロゴ・マークとスタンプの部品。LogoDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

FOLDER, REVISION, WHY = specialties.choose("logo")
__path__ = [str(FOLDER)] if FOLDER else []
