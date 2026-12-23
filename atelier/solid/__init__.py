"""絵を立体にする部品。3DDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

FOLDER, REVISION, WHY = specialties.choose("solid")
__path__ = [str(FOLDER)] if FOLDER else []
