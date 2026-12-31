"""The icon of the program and the icons of the assistant's states.

The states are drawn, so that they stay sharp at any size. They differ in shape
and not only in colour, to be told apart at a glance and by colour-blind drivers.
"""

from importlib.resources import files

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

from ..status import State

APP_ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)  # Those Windows asks for.

COLORS = {
    State.NOT_READY: QColor("#8b95a3"),
    State.WAITING: QColor("#e8eaed"),
    State.LISTENING: QColor("#ffb000"),
    State.PROCESSING: QColor("#4da3ff"),
    State.SUCCESS: QColor("#3ecf6e"),
    State.FAILURE: QColor("#ff5a52"),
}
_DARK = QColor("#14171c")


def paint_state(painter: QPainter, area: QRectF, state: State) -> None:
    """Draw the icon in the largest square that fits in the middle of the area."""
    side = min(area.width(), area.height())
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(area.center())
    painter.scale(side / 100, side / 100)  # Below, the icon is 100 x 100 around 0.
    color = COLORS[state]
    match state:
        case State.NOT_READY:
            _outline(painter, color)
            painter.drawEllipse(QPointF(0, 0), 42, 42)
            painter.drawLine(QPointF(-29, 29), QPointF(29, -29))
        case State.WAITING:
            _outline(painter, color)
            painter.drawEllipse(QPointF(0, 0), 42, 42)
            _microphone(painter, color)
        case State.LISTENING:
            _fill(painter, color)
            painter.drawEllipse(QPointF(0, 0), 47, 47)
            _microphone(painter, _DARK)
        case State.PROCESSING:
            _fill(painter, color)
            painter.drawRoundedRect(QRectF(-46, -30, 92, 60), 30, 30)
            _fill(painter, _DARK)
            for x in (-23, 0, 23):
                painter.drawEllipse(QPointF(x, 0), 7.5, 7.5)
        case State.SUCCESS:
            _fill(painter, color)
            painter.drawRoundedRect(QRectF(-44, -44, 88, 88), 20, 20)
            _outline(painter, _DARK, 12)
            painter.drawPolyline(
                QPolygonF([QPointF(-23, 2), QPointF(-7, 18), QPointF(24, -16)])
            )
        case State.FAILURE:
            _fill(painter, color)
            far, near = 47, 19.5
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(x, y)
                        for x, y in (
                            (-near, -far),
                            (near, -far),
                            (far, -near),
                            (far, near),
                            (near, far),
                            (-near, far),
                            (-far, near),
                            (-far, -near),
                        )
                    ]
                )
            )
            _outline(painter, _DARK, 12)
            painter.drawLine(QPointF(-17, -17), QPointF(17, 17))
            painter.drawLine(QPointF(-17, 17), QPointF(17, -17))
    painter.restore()


def _outline(painter: QPainter, color: QColor, width: float = 7) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _fill(painter: QPainter, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)


def _microphone(painter: QPainter, color: QColor) -> None:
    _fill(painter, color)
    painter.drawRoundedRect(QRectF(-8, -27, 16, 32), 8, 8)
    _outline(painter, color, 5)
    # Angles are in sixteenths of a degree: the lower half of a circle.
    painter.drawArc(QRectF(-16, -19, 32, 32), 180 * 16, 180 * 16)
    painter.drawLine(QPointF(0, 13), QPointF(0, 24))
    painter.drawLine(QPointF(-9, 24), QPointF(9, 24))


def app_icon() -> QIcon:
    """The icon of the program, from a square picture with a transparent background."""
    picture = QImage.fromData((files(__package__) / "icon.png").read_bytes())
    icon = QIcon()
    for size in APP_ICON_SIZES:
        icon.addPixmap(
            QPixmap.fromImage(
                picture.scaled(
                    size,
                    size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        )
    return icon


class StateIcon(QWidget):
    def __init__(self, size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self._state = State.NOT_READY
        self.setFixedSize(size, size)

    def set_state(self, state: State) -> None:
        if state is not self._state:
            self._state = state
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_state(painter, QRectF(self.rect()), self._state)
        painter.end()
