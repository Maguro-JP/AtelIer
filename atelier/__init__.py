from atelier import moved as _moved
from atelier import pillow_crop as _pillow_crop
from atelier import specialties as _specialties

_pillow_crop.install()   # numpy の数の囲みで切り出せるようにする
_moved.install()         # 移した部品を、前の名前でも読めるようにする
_specialties.install()   # 拡張の無い分野の部品に「測れない」と答える
