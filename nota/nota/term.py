"""Что умеет терминал: настоящие картинки (Kitty / Sixel) или только символы."""
from textual_image.renderable import Image as _AutoRenderable
from textual_image.renderable.halfcell import Image as _HalfRenderable
from textual_image.renderable.unicode import Image as _UniRenderable

REAL_HD = _AutoRenderable not in (_HalfRenderable, _UniRenderable)


from textual_image.widget import Image as _HDImage


class KeepSent:
    """Картинка Kitty/Sixel, которая не пересылается в терминал при каждой перерисовке.

    textual-image на любой refresh (наведение мыши, смена фона, фокус) удаляет картинку
    в терминале и заново кодирует+шлёт её целиком → лаги при водении мышью по сетке.
    Здесь та же картинка того же размера переиспользуется.
    """

    def render(self):
        if not self._image:
            return ""
        key = (id(self._image), self._get_styled_size(), tuple(self.content_region.size))
        if self._renderable is not None and getattr(self, "_nota_key", None) == key:
            return self._renderable
        r = super().render()
        self._nota_key = key
        return r


class HDImage(KeepSent, _HDImage, Renderable=_HDImage._Renderable):
    pass
