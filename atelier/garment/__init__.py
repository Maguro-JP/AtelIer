"""服の部品。FashionDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

FOLDER, REVISION, WHY = specialties.choose("garment")
__path__ = [str(FOLDER)] if FOLDER else []
