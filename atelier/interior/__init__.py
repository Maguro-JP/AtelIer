"""室内の部品。InteriorDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

FOLDER, REVISION, WHY = specialties.choose("interior")
__path__ = [str(FOLDER)] if FOLDER else []
