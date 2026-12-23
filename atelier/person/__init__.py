"""人物を描く・測る・検品する部品。CharacterDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

API = 1   # 口の版。部品の名前や返す物の形を変えたら上げる
FOLDER, REVISION, WHY = specialties.choose("person", API)
__path__ = [str(FOLDER)] if FOLDER else []
