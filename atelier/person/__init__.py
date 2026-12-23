"""人物を描く・測る・検品する部品。CharacterDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

FOLDER, REVISION, WHY = specialties.choose("person")
__path__ = [str(FOLDER)] if FOLDER else []
