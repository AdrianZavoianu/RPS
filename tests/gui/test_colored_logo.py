"""The coloured RPS logo is computed once per colour, pixel for pixel as before (plan R12).

GUI modules are imported inside the tests, after qt_app exists.
"""

import pytest


def _bytes(image):
    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    return bytes(bits)


def _per_pixel_reference(color):
    """The loop the main window, preview pages and PDF generator each ran before R12."""
    from PyQt6.QtGui import QColor, QImage

    from gui.icon_utils import ICONS_DIR

    image = QImage(str(ICONS_DIR / "RPS_Logo.png")).convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() > 0:
                new_color = QColor(color)
                new_color.setAlpha(pixel.alpha())
                image.setPixelColor(x, y, new_color)
    return image


@pytest.mark.parametrize("color", ["#1f5c6a", "#6b9dad"])
def test_logo_matches_the_per_pixel_recolouring(qt_app, color):
    from gui.icon_utils import colored_logo_image

    image = colored_logo_image(color)
    reference = _per_pixel_reference(color)

    assert (image.width(), image.height()) == (reference.width(), reference.height())
    assert image.format() == reference.format()
    assert _bytes(image) == _bytes(reference)


def test_logo_is_coloured_once_per_colour(qt_app):
    from gui.icon_utils import colored_logo_image
    from gui.reporting.report_header_footer import PRINT_LOGO_COLOR
    from gui.reporting.report_preview_widget import ReportPageWidget

    colored_logo_image.cache_clear()
    for number in range(3):
        ReportPageWidget("Tower", page_number=number + 1)

    info = colored_logo_image.cache_info()
    assert (info.misses, info.hits) == (1, 2)
    assert colored_logo_image(PRINT_LOGO_COLOR) is colored_logo_image(PRINT_LOGO_COLOR)


def test_an_invalid_colour_is_rejected(qt_app):
    from gui.icon_utils import colored_logo_image

    with pytest.raises(ValueError, match="Invalid brand color"):
        colored_logo_image("not-a-colour")
