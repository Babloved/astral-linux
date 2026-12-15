"""Виджеты главного экрана: круглая кнопка питания, карточка, чипы."""

from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QConicalGradient, QFont, QPainter, QPen, QRadialGradient
from PyQt5.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(16, 14, 16, 14)
        self.layout.setSpacing(8)


class PowerButton(QWidget):
    """Круглая кнопка подключения с анимацией ожидания."""

    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None, size: int = 190) -> None:
        super().__init__(parent)
        self._state = "off"
        self._angle = 0
        self._enabled = True
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def _tick(self) -> None:
        self._angle = (self._angle + 9) % 360
        self.update()

    def set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        if state == "connecting":
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._enabled and event.button() == Qt.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    # -- отрисовка ---------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        size = min(self.width(), self.height())
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = size / 2 - 10

        state = self._state
        ring_color = {
            "off": QColor(theme.ACCENT),
            "connecting": QColor(theme.ACCENT),
            "connected": QColor(theme.GREEN),
            "error": QColor(theme.RED),
        }.get(state, QColor(theme.ACCENT))

        # внешнее свечение
        glow = QColor(ring_color)
        glow.setAlpha(34)
        glow_pen = QPen(glow)
        glow_pen.setWidth(16)
        painter.setPen(glow_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(center, radius - 2, radius - 2)

        # кольцо
        ring_pen = QPen(ring_color)
        ring_pen.setWidth(6)
        ring_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(ring_pen)
        painter.setBrush(Qt.NoBrush)
        if state == "connecting":
            painter.drawArc(
                QRectF(center.x() - (radius - 2), center.y() - (radius - 2), (radius - 2) * 2, (radius - 2) * 2),
                int((90 - self._angle) * 16),
                int(-110 * 16),
            )
            faded = QColor(ring_color)
            faded.setAlpha(55)
            ring_pen.setColor(faded)
            painter.setPen(ring_pen)
            painter.drawEllipse(center, radius - 2, radius - 2)
        else:
            painter.drawEllipse(center, radius - 2, radius - 2)

        # внутренний диск
        inner = radius - 16
        gradient = QRadialGradient(center, inner * 1.15)
        if state == "connected":
            gradient.setColorAt(0.0, QColor("#17703f"))
            gradient.setColorAt(1.0, QColor("#08251a"))
        elif state == "error":
            gradient.setColorAt(0.0, QColor("#6b1d22"))
            gradient.setColorAt(1.0, QColor("#251013"))
        else:
            gradient.setColorAt(0.0, QColor("#1b3f72"))
            gradient.setColorAt(1.0, QColor("#0b1626"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(center, inner, inner)

        # глиф: кнопка питания или квадрат «стоп»
        glyph_pen = QPen(QColor("#eaf2ff"))
        glyph_pen.setWidth(max(5, int(size * 0.035)))
        glyph_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(glyph_pen)
        painter.setBrush(Qt.NoBrush)
        if state == "connected":
            side = inner * 0.46
            glyph_pen.setWidth(int(max(6, size * 0.05)))
            glyph_pen.setCapStyle(Qt.SquareCap)
            painter.setPen(glyph_pen)
            painter.drawRoundedRect(
                QRectF(center.x() - side / 2, center.y() - side / 2, side, side),
                side * 0.18,
                side * 0.18,
            )
        else:
            glyph_radius = inner * 0.42
            rect = QRectF(
                center.x() - glyph_radius,
                center.y() - glyph_radius + inner * 0.06,
                glyph_radius * 2,
                glyph_radius * 2,
            )
            painter.drawArc(rect, int(125 * 16), int(290 * 16))
            top = center.y() - inner * 0.56
            bottom = center.y() - inner * 0.12
            painter.drawLine(QPointF(center.x(), top), QPointF(center.x(), bottom))

        painter.end()


class StatusPill(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("pill")
        self.setAlignment(Qt.AlignCenter)

    def set_tone(self, tone: str, text: str) -> None:
        colors = {
            "ok": theme.GREEN,
            "warn": theme.AMBER,
            "err": theme.RED,
            "muted": theme.MUTED,
        }
        color = colors.get(tone, theme.MUTED)
        self.setText(text)
        self.setStyleSheet(
            "QLabel#pill { color: %s; border: 1px solid %s; background: %s; }"
            % (color, color if tone != "muted" else theme.BORDER, theme.CARD)
        )


class Chip(QPushButton):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("chip")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)


class TitleLabel(QLabel):
    def __init__(self, text: str, role: str = "h2", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName(role)
        font = QFont(self.font())
        font.setBold(True)
        self.setFont(font)
