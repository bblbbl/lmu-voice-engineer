"""A small icon of the state, shown over the game."""

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..status import State
from .icons import paint_state

MARGIN = 0.11  # Of the size, between the icon and the edge of its background.
ROUNDING = 0.25  # Of the size.
DEFAULT_OFFSET = 48  # From the top right corner of the main screen.


class Overlay(QWidget):
    """An ordinary window on top of the others, not injected into the game.

    Clicks go through it and it never takes the focus, except while it is being
    moved. It is redrawn only when the state changes. A game in exclusive full
    screen covers it.
    """

    moved = Signal(int, int)  # The new position, after it has been dragged or resized.

    def __init__(self, position: tuple[int, int] | None, size: int) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool  # Not in the taskbar.
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # Otherwise macOS hides it when another program is active.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setWindowTitle("LMU Voice Engineer overlay")
        self.setFixedSize(size, size)
        self._state = State.NOT_READY
        self._movable = False
        self._grabbed_at: QPoint | None = None  # Relative to the corner.
        self._position = QPoint(*position) if position else None

    @property
    def movable(self) -> bool:
        return self._movable

    def set_state(self, state: State) -> None:
        if state is not self._state:
            self._state = state
            self.update()

    def set_shown(self, shown: bool) -> None:
        if shown:
            # The monitor it was on may have been disconnected.
            if self._position is None or not self._is_on_screen():
                self._position = self._default_position()
            self.move(self._position)
        else:
            self.set_movable(False)
        self.setVisible(shown)

    def set_size(self, size: int) -> None:
        """Resize around the middle, without leaving the screen."""
        center = self.geometry().center()
        self.setFixedSize(size, size)
        if not self.isVisible():
            return
        corner = center - QPoint((size - 1) // 2, (size - 1) // 2)
        screen = QGuiApplication.screenAt(center)
        if screen is not None:
            area = screen.geometry()
            corner.setX(max(area.left(), min(corner.x(), area.right() + 1 - size)))
            corner.setY(max(area.top(), min(corner.y(), area.bottom() + 1 - size)))
        self._go_to(corner)

    def set_movable(self, movable: bool) -> None:
        if movable == self._movable:
            return
        self._movable = movable
        self._grabbed_at = None
        self.setCursor(
            Qt.CursorShape.SizeAllCursor if movable else Qt.CursorShape.ArrowCursor
        )
        visible, position = self.isVisible(), self.pos()
        # Changing a flag hides the window.
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not movable)
        if visible:
            self.move(position)
            self.show()
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._movable and event.button() == Qt.MouseButton.LeftButton:
            self._grabbed_at = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._grabbed_at is not None:
            self.move(event.globalPosition().toPoint() - self._grabbed_at)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._grabbed_at is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self._grabbed_at = None
        self._go_to(self.pos())

    def _go_to(self, position: QPoint) -> None:
        self.move(position)
        if position != self._position:
            self._position = position
            self.moved.emit(position.x(), position.y())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        margin = self.width() * MARGIN
        rounding = self.width() * ROUNDING
        # Keeps the icon visible against a bright sky.
        painter.setBrush(QColor(20, 23, 28, 170))
        if self._movable:
            painter.setPen(QPen(QColor("#ffb000"), 2, Qt.PenStyle.DashLine))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), rounding, rounding)
        paint_state(
            painter, area.adjusted(margin, margin, -margin, -margin), self._state
        )
        painter.end()

    def _is_on_screen(self) -> bool:
        center = QRect(self._position, self.size()).center()
        return QGuiApplication.screenAt(center) is not None

    def _default_position(self) -> QPoint:
        corner = QGuiApplication.primaryScreen().availableGeometry().topRight()
        return corner + QPoint(-DEFAULT_OFFSET - self.width(), DEFAULT_OFFSET)
