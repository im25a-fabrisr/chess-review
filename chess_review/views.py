from __future__ import annotations

from math import cos, sin, atan2

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

from .review import MoveReview, Score, expected_points


PALE = "#e0dfd1"
SLATE = "#68847e"
MINT = "#7ee1b4"
PLAYED = "#f5bb72"
INK = "#131b24"
MUTED = "#a4b7c6"
LABEL_COLORS = {
    "Brilliant": "#69e2d2", "Great": "#9dbafa", "Best": "#86e0aa", "Excellent": "#b7dca0",
    "Good": "#bac6cf", "Book": "#dfb798", "Inaccuracy": "#efcf7d", "Mistake": "#f4ad75",
    "Miss": "#f6a58f", "Blunder": "#fc939b", "Forced": "#c7c2bc",
}
LABEL_SYMBOLS = {
    "Brilliant": "!!", "Great": "!", "Best": "★", "Excellent": "✓",
    "Good": "•", "Book": "B", "Inaccuracy": "?!", "Mistake": "?", "Miss": "×", "Blunder": "??", "Forced": "□",
}


def _font(size: int, bold: bool = False) -> QFont:
    font = QFont("Segoe UI")
    font.setPixelSize(size)
    font.setBold(bold)
    return font


class BoardView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.board = chess.Board()
        self.flipped = False
        self.highlight: chess.Move | None = None
        self.arrows: list[tuple[chess.Move, str]] = []
        self.score: Score | None = None
        self.badge = ""
        self.setMinimumSize(350, 330)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Schachbrett mit Stellungsbewertung")
        self.pieces = {
            piece: QSvgRenderer(QByteArray(chess.svg.piece(piece).encode()))
            for piece in (chess.Piece.from_symbol(symbol) for symbol in "PNBRQKpnbrqk")
        }

    def show_position(self, board: chess.Board, flipped: bool, highlight: chess.Move | None,
                      arrows: list[tuple[chess.Move, str]], score: Score | None, badge: str = "") -> None:
        self.board, self.flipped, self.highlight = board, flipped, highlight
        self.arrows, self.score, self.badge = arrows, score, badge
        self.update()

    def _square_rect(self, square: chess.Square, rect: QRectF) -> QRectF:
        file = chess.square_file(square)
        rank = chess.square_rank(square)
        col, row = (7 - file, rank) if self.flipped else (file, 7 - rank)
        cell = rect.width() / 8
        return QRectF(rect.x() + col * cell, rect.y() + row * cell, cell, cell)

    def _draw_meter(self, p: QPainter, rect: QRectF) -> None:
        meter = QRectF(rect.x() - 40, rect.y(), 24, rect.height())
        frame = QPainterPath()
        frame.addRoundedRect(meter, 5, 5)
        p.save()
        p.setClipPath(frame)
        p.fillRect(meter, QColor("#2c3e4d"))
        share = expected_points(self.score) if self.score is not None else .5
        if self.flipped:
            share = 1 - share
        height = meter.height() * share
        p.fillRect(QRectF(meter.x(), meter.bottom() - height, meter.width(), height), QColor("#dae3dd"))
        p.restore()
        if self.score is not None:
            p.setPen(QColor(MUTED))
            p.setFont(_font(10, True))
            p.drawText(QRectF(meter.x() - 9, rect.bottom() + 2, 42, 16), Qt.AlignmentFlag.AlignCenter,
                       self.score.text())

    def _draw_arrow(self, p: QPainter, rect: QRectF, move: chess.Move, color: str) -> None:
        start = self._square_rect(move.from_square, rect).center()
        end = self._square_rect(move.to_square, rect).center()
        heading = atan2(end.y() - start.y(), end.x() - start.x())
        unit = QPointF(cos(heading), sin(heading))
        normal = QPointF(-unit.y(), unit.x())
        cell = rect.width() / 8
        tip = end + unit * (cell * .22)
        base = tip - unit * (cell * .36)
        thickness = cell * .075
        wing = cell * .19
        shade = QColor(color)
        shade.setAlpha(205)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shade)
        p.drawPolygon(QPolygonF([
            start + normal * thickness, base + normal * thickness, base + normal * wing,
            tip, base - normal * wing, base - normal * thickness, start - normal * thickness,
        ]))

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width() - 50, self.height() - 22, 716)
        rect = QRectF((self.width() - side + 40) / 2, (self.height() - side - 14) / 2, side, side)
        self._draw_meter(p, rect)
        frame = QPainterPath()
        frame.addRoundedRect(rect, 8, 8)
        p.save()
        p.setClipPath(frame)
        for square in chess.SQUARES:
            cell = self._square_rect(square, rect)
            dark = (chess.square_file(square) + chess.square_rank(square)) % 2 == 0
            p.fillRect(cell, QColor(SLATE if dark else PALE))
            if self.highlight and square in (self.highlight.from_square, self.highlight.to_square):
                p.fillRect(cell, QColor(187, 216, 99, 120))
            if self.board.is_check() and square == self.board.king(self.board.turn):
                p.fillRect(cell, QColor(239, 123, 109, 128))
            p.setFont(_font(11, True))
            p.setPen(QColor(PALE if dark else "#425f58"))
            if abs(cell.left() - rect.left()) < 1:
                p.drawText(cell.adjusted(4, 2, -3, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                           str(chess.square_rank(square) + 1))
            if abs(cell.bottom() - rect.bottom()) < 1:
                p.drawText(cell.adjusted(0, 0, -4, -2), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight,
                           chess.FILE_NAMES[chess.square_file(square)])
        for square, piece in self.board.piece_map().items():
            cell = self._square_rect(square, rect)
            margin = cell.width() * .055
            self.pieces[piece].render(p, cell.adjusted(margin, margin, -margin, -margin))
        for move, color in self.arrows:
            self._draw_arrow(p, rect, move, color)
        if self.highlight and self.badge in LABEL_COLORS:
            cell = self._square_rect(self.highlight.to_square, rect)
            diameter = cell.width() * .37
            marker = QRectF(cell.right() - diameter - 3, cell.y() + 3, diameter, diameter)
            p.setPen(QPen(QColor(INK), 1.3))
            p.setBrush(QColor(LABEL_COLORS[self.badge]))
            p.drawEllipse(marker)
            p.setPen(QColor(INK))
            p.setFont(_font(max(10, round(diameter * .55)), True))
            p.drawText(marker, Qt.AlignmentFlag.AlignCenter, LABEL_SYMBOLS[self.badge])
        p.restore()
        p.setPen(QPen(QColor("#405461"), 1))
        p.drawPath(frame)


class EvalChart(QWidget):
    selected = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.total = 0
        self.cursor = 0
        self.points: list[Score] = []
        self.setMinimumHeight(89)
        self.setMaximumHeight(103)
        self.setMouseTracking(True)
        self.setAccessibleName("Bewertungsverlauf. Auf einen Punkt klicken, um zum Zug zu springen.")

    def set_game(self, count: int) -> None:
        self.total, self.cursor = count, 0
        self.points = []
        self.update()

    def add_move(self, review: MoveReview) -> None:
        if not self.points:
            self.points.append(review.for_white(review.best))
        self.points.append(review.for_white(review.played))
        self.update()

    def set_cursor(self, index: int) -> None:
        self.cursor = index
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(24, 9, self.width() - 36, self.height() - 27)

    def _index(self, x: float) -> int:
        plot = self._plot()
        fraction = max(0.0, min(1.0, (x - plot.left()) / plot.width()))
        return round(fraction * self.total)

    def mousePressEvent(self, event) -> None:
        if self.total and event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self._index(event.position().x()))

    def mouseMoveEvent(self, event) -> None:
        index = self._index(event.position().x())
        if index < len(self.points):
            self.setToolTip(f"{index}. Halbzug · {self.points[index].text()} aus Weißsicht")
        else:
            self.setToolTip("")

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = self._plot()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#111b25"))
        p.drawRoundedRect(plot, 5, 5)
        p.setPen(QPen(QColor("#3a4d5b"), 1, Qt.PenStyle.DotLine))
        p.drawLine(QPointF(plot.left(), plot.center().y()), QPointF(plot.right(), plot.center().y()))
        p.setPen(QColor(MUTED))
        p.setFont(_font(10, True))
        p.drawText(5, 15, "W")
        p.drawText(5, int(plot.bottom()), "S")
        p.drawText(int(plot.left()), self.height() - 3, "Start")
        if not self.total:
            return
        p.drawText(QRectF(plot.right() - 70, plot.bottom() + 3, 70, 12), Qt.AlignmentFlag.AlignRight,
                   f"{self.total} Halbzüge")
        step = plot.width() / self.total
        if self.points:
            coords = [QPointF(plot.left() + index * step, plot.bottom() - expected_points(score) * plot.height())
                      for index, score in enumerate(self.points)]
            line = QPainterPath(coords[0])
            for point in coords[1:]:
                line.lineTo(point)
            area = QPainterPath(line)
            area.lineTo(coords[-1].x(), plot.bottom())
            area.lineTo(coords[0].x(), plot.bottom())
            area.closeSubpath()
            p.fillPath(area, QColor(126, 225, 180, 29))
            p.setPen(QPen(QColor(MINT), 2))
            p.drawPath(line)
        x = plot.left() + self.cursor * step
        p.setPen(QPen(QColor("#e5f2ec"), 1))
        p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
