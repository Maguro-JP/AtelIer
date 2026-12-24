"""機械と乗り物の部品。MechanicalDesigner の拡張から読む（atelier/specialties.py）。ここに部品を置かない"""
from atelier import specialties

FOLDER, REVISION, WHY = specialties.choose("machine")
__path__ = [str(FOLDER)] if FOLDER else []
