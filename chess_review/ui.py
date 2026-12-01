from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys
from threading import Event

import chess
from PySide6.QtCore import QSignalBlocker, QThread, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QMainWindow, QPlainTextEdit, QProgressBar, QPushButton,
    QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from . import VERSION
from .engine import AnalysisCancelled, DEFAULT_PROFILE, ENGINE_NAME, Profile, analyse_game
from .game import Game, PgnError, parse_pgn, read_pgn
from .review import CLASSIFIER, REVIEW_LABELS, Line, MoveReview, game_accuracy, game_rating, rating_decisions
from .views import BoardView, EvalChart, LABEL_COLORS, LABEL_SYMBOLS, MINT, PLAYED


STYLE = """
QWidget { background: #131b24; color: #f1f5f5; }
QWidget#workspace { background: #131b24; }
QFrame#topbar { background: #17222d; border-bottom: 1px solid #2c3d4b; }
QFrame#panel, QFrame#detail, QFrame#scoreCard { background: #192632; border: 1px solid #304350; border-radius: 9px; }
QFrame#panel QLabel, QFrame#detail QLabel, QFrame#scoreCard QLabel, QFrame#topbar QLabel { background: transparent; }
QLabel#appTitle { font-size: 20px; font-weight: 700; }
QFrame#topbar QLabel#brand { background: #75d9a9; color: #112b21; border-radius: 7px; font-size: 25px; font-weight: 700; }
QLabel#heading { font-size: 23px; font-weight: 700; }
QLabel#subheading { font-size: 15px; font-weight: 700; }
QLabel#secondary { color: #adbfcc; }
QLabel#score { font-size: 21px; font-weight: 700; }
QLabel#error { color: #ffb0b4; }
QPushButton, QComboBox { background: #233542; color: #f1f5f5; border: 1px solid #38515f;
    border-radius: 6px; padding: 5px 11px; min-height: 20px; }
QPushButton:hover, QComboBox:hover { background: #2b4453; }
QPushButton:disabled { color: #8496a3; background: #1a2732; border-color: #2c3c49; }
QPushButton:focus, QComboBox:focus, QPlainTextEdit:focus { border: 1px solid #82e0b8; }
QPushButton#primary { background: #80dfb3; color: #10291d; border: 1px solid #80dfb3; font-weight: 700; }
QPushButton#primary:hover { background: #a2eccb; }
QPushButton#primary:disabled { background: #334d47; border-color: #334d47; color: #a4c1b5; }
QPlainTextEdit { background: #111b25; color: #e6f1ee; border: 1px solid #395060; padding: 9px;
    border-radius: 7px; font-family: Consolas; selection-background-color: #395b55; }
QTabWidget::pane { border: 1px solid #304350; border-radius: 5px; top: -1px; }
QTabBar::tab { padding: 5px 14px; color: #a8bbc8; background: #15202a;
    border: 1px solid #304350; border-top-left-radius: 5px; border-top-right-radius: 5px; }
QTabBar::tab:selected { color: #f4f8f6; background: #233643; }
QTableWidget { background: #17242f; alternate-background-color: #1a2935; border: none;
    selection-background-color: #355653; selection-color: #ffffff; }
QHeaderView::section { color: #acc1ce; background: #20313d; border: none; padding: 5px 7px; }
QProgressBar { border: 0; border-radius: 3px; background: #263c49; min-height: 5px; max-height: 5px; }
QProgressBar::chunk { background: #80dfb3; border-radius: 3px; }
QSplitter::handle { background: #131b24; }
QToolTip { color: #f1f5f5; background: #233542; border: 1px solid #537486; padding: 4px; }
"""


def label(value: str = "", role: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(value)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    widget.setWordWrap(wrap)
    return widget


def button(value: str, handler, primary: bool = False) -> QPushButton:
    widget = QPushButton(value)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(handler)
    return widget


class Worker(QThread):
    engine_ready = Signal(str)
    move_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, game: Game, profile: Profile, parent: QWidget) -> None:
        super().__init__(parent)
        self.game, self.profile = game, profile
        self.cancellation = Event()

    def cancel(self) -> None:
        self.cancellation.set()

    def run(self) -> None:
        try:
            analyse_game(self.game, self.profile, self.engine_ready.emit, self.move_ready.emit, self.cancellation)
        except AnalysisCancelled:
            return
        except Exception as error:
            self.failed.emit(str(error))


class ReviewWindow(QMainWindow):
    def __init__(self, profile: Profile = DEFAULT_PROFILE) -> None:
        super().__init__()
        self.profile = profile
        self.game: Game | None = None
        self.reviews: list[MoveReview] = []
        self.worker: Worker | None = None
        self.engine_name = ENGINE_NAME
        self.ply = 0
        self.flipped = False
        self.active_line: Line | None = None
        self.variation_step = 0
        self.close_pending = False
        self.error = ""
        self.setWindowTitle("Chess Review")
        self.setMinimumSize(900, 650)
        self.resize(1220, 830)
        self._make_ui()

    def _make_ui(self) -> None:
        workspace = QWidget()
        workspace.setObjectName("workspace")
        self.setCentralWidget(workspace)
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("topbar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(22, 10, 22, 10)
        brand = label("♞", "brand")
        brand.setFont(QFont("Segoe UI Symbol"))
        brand.setFixedSize(33, 33)
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(brand)
        header_layout.addWidget(label("Chess Review", "appTitle"))
        header_layout.addStretch()
        self.engine_header = label(f"Offline · {self.engine_name}", "secondary")
        header_layout.addWidget(self.engine_header)
        self.new_button = button("Neue PGN", self.show_import)
        header_layout.addWidget(self.new_button)
        layout.addWidget(header)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(12)
        board_panel = QWidget()
        board_layout = QVBoxLayout(board_panel)
        board_layout.setContentsMargins(17, 14, 0, 15)
        board_layout.setSpacing(4)
        self.top_player = label("Schwarz", "subheading")
        self.bottom_player = label("Weiß", "subheading")
        board_layout.addWidget(self.top_player)
        self.board = BoardView()
        board_layout.addWidget(self.board, 1)
        board_layout.addWidget(self.bottom_player)
        controls = QHBoxLayout()
        controls.setSpacing(5)
        self.first_button = button("│◀", lambda: self._navigate(0))
        self.prev_button = button("◀", lambda: self._step(-1))
        self.next_button = button("▶", lambda: self._step(1))
        self.last_button = button("▶│", lambda: self._navigate(len(self.game.moves) if self.game else 0))
        self.first_button.setToolTip("Zur Startstellung")
        self.prev_button.setToolTip("Zurück")
        self.next_button.setToolTip("Weiter")
        self.last_button.setToolTip("Zum letzten Zug")
        controls.addWidget(self.first_button)
        controls.addWidget(self.prev_button)
        controls.addWidget(self.next_button)
        controls.addWidget(self.last_button)
        self.board_status = label("Startstellung", "secondary")
        controls.addWidget(self.board_status, 1)
        controls.addWidget(button("Brett drehen", self._flip))
        board_layout.addLayout(controls)
        split.addWidget(board_panel)

        self.pages = QStackedWidget()
        self.pages.setMinimumWidth(438)
        self.pages.addWidget(self._import_page())
        self.pages.addWidget(self._review_page())
        split.addWidget(self.pages)
        split.setSizes([700, 520])
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 4)
        layout.addWidget(split, 1)
        self.navigation: list[QShortcut] = []
        for key, handler in (("Left", lambda: self._step(-1)), ("Right", lambda: self._step(1)),
                             ("Home", lambda: self._navigate(0)),
                             ("End", lambda: self._navigate(len(self.game.moves) if self.game else 0))):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(handler)
            self.navigation.append(shortcut)
        self.open_shortcut = QShortcut(QKeySequence.StandardKey.Open, self)
        self.open_shortcut.activated.connect(self.open_file)
        self._render_board()
        self.pgn_box.setFocus()

    def _import_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(7, 18, 19, 17)
        layout.setSpacing(13)
        layout.addWidget(label("Partie analysieren", "heading"))
        layout.addWidget(label("Füge den PGN-Text deiner fertigen Partie ein oder öffne die exportierte Datei.",
                               "secondary", True))
        self.pgn_box = QPlainTextEdit()
        self.pgn_box.setAccessibleName("PGN-Text")
        self.pgn_box.setPlaceholderText('[White "Weiß"]\n[Black "Schwarz"]\n\n1. e4 e5 2. Nf3 …')
        layout.addWidget(self.pgn_box, 1)
        self.import_error = label("", "error", True)
        self.import_error.hide()
        layout.addWidget(self.import_error)
        actions = QHBoxLayout()
        actions.addWidget(button("PGN öffnen …", self.open_file))
        actions.addStretch()
        actions.addWidget(button("Analysieren", self.import_game, primary=True))
        layout.addLayout(actions)
        layout.addWidget(label("Die Partie bleibt auf diesem Rechner und wird beim Schließen verworfen.",
                               "secondary", True))
        return page

    def _score_card(self, color: chess.Color) -> QFrame:
        card = QFrame()
        card.setObjectName("scoreCard")
        box = QGridLayout(card)
        box.setContentsMargins(10, 7, 10, 7)
        box.setHorizontalSpacing(12)
        box.setVerticalSpacing(2)
        name = label("Weiß" if color else "Schwarz", "subheading")
        box.addWidget(name, 0, 0, 1, 2)
        box.addWidget(label("Accuracy", "secondary"), 1, 0)
        box.addWidget(label("Spiel-Elo", "secondary"), 1, 1)
        accuracy, rating = label("–", "score"), label("–", "score")
        accuracy.setToolTip("Lokale Annäherung an die Chess.com-Skala.")
        rating.setToolTip("Geschätztes Spielniveau in dieser Partie.")
        box.addWidget(accuracy, 2, 0)
        box.addWidget(rating, 2, 1)
        self.scores[color] = (name, accuracy, rating)
        return card

    def _review_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(7, 13, 19, 13)
        layout.setSpacing(8)
        toolbar = QHBoxLayout()
        self.review_title = label("Partieübersicht", "heading")
        toolbar.addWidget(self.review_title)
        toolbar.addStretch()
        self.analyse_button = button("Abbrechen", self._analyse_action)
        toolbar.addWidget(self.analyse_button)
        layout.addLayout(toolbar)
        self.progress_label = label("", "secondary", True)
        layout.addWidget(self.progress_label)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        self.scores: dict[chess.Color, tuple[QLabel, QLabel, QLabel]] = {}
        cards = QHBoxLayout()
        cards.setSpacing(8)
        cards.addWidget(self._score_card(chess.WHITE))
        cards.addWidget(self._score_card(chess.BLACK))
        layout.addLayout(cards)
        self.chart = EvalChart()
        self.chart.selected.connect(self._navigate)
        layout.addWidget(self.chart)
        tabs = QTabWidget()
        tabs.addTab(self._move_tab(), "Züge")
        tabs.addTab(self._statistics_tab(), "Statistik")
        layout.addWidget(tabs, 1)
        layout.addWidget(self._detail_panel())
        self.engine_status = label("", "secondary")
        layout.addWidget(self.engine_status)
        return page

    @staticmethod
    def _table(columns: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(26)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        return table

    def _move_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        filters = QHBoxLayout()
        filters.setContentsMargins(5, 4, 5, 4)
        self.filter = QComboBox()
        self.filter.addItems(("Alle Züge", "Schlüsselzüge", *REVIEW_LABELS))
        self.filter.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.filter)
        filters.addStretch()
        filters.addWidget(button("Nächster Treffer", self._next_match))
        layout.addLayout(filters)
        self.moves = self._table(["Zug", "Bewertung", "Stellung"])
        self.moves.setMinimumHeight(77)
        self.moves.currentCellChanged.connect(lambda row, *_: self._select_move(row))
        layout.addWidget(self.moves)
        return tab

    def _statistics_tab(self) -> QWidget:
        stats = self._table(["Bewertung", "Weiß", "Schwarz"])
        stats.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        stats.setRowCount(len(REVIEW_LABELS))
        for row, name in enumerate(REVIEW_LABELS):
            item = QTableWidgetItem(name)
            item.setForeground(QColor(LABEL_COLORS[name]))
            stats.setItem(row, 0, item)
            for column in (1, 2):
                item = QTableWidgetItem("0")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                stats.setItem(row, column, item)
        self.stats = stats
        return stats

    def _detail_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("detail")
        box = QVBoxLayout(panel)
        box.setSpacing(5)
        box.setContentsMargins(10, 7, 10, 8)
        self.move_title = label("", "subheading")
        box.addWidget(self.move_title)
        self.played_best = label("", "secondary", True)
        box.addWidget(self.played_best)
        self.explanation = label("", "", True)
        box.addWidget(self.explanation)
        self.variation_text = label("", "secondary", True)
        box.addWidget(self.variation_text)
        actions = QHBoxLayout()
        actions.setSpacing(5)
        self.best_button = button("Besten Zug zeigen", self._toggle_comparison, primary=True)
        self.pv_button = button("Variante ▶", self._advance_variation)
        self.copy_button = button("Vergleich kopieren", self._copy_comparison)
        actions.addWidget(self.best_button)
        actions.addWidget(self.pv_button)
        actions.addStretch()
        actions.addWidget(self.copy_button)
        box.addLayout(actions)
        return panel

    def show_import(self) -> None:
        if self.worker:
            return
        self.pages.setCurrentIndex(0)
        self._render_board()
        self.pgn_box.setFocus()

    def open_file(self) -> None:
        if self.worker:
            return
        path, _ = QFileDialog.getOpenFileName(self, "PGN öffnen", "", "Schachpartien (*.pgn);;Alle Dateien (*)")
        if path:
            try:
                self.show_import()
                self.pgn_box.setPlainText(read_pgn(Path(path)))
                self.import_game()
            except OSError as error:
                self._show_import_error(str(error))

    def import_game(self) -> None:
        try:
            games = parse_pgn(self.pgn_box.toPlainText())
        except PgnError as error:
            self._show_import_error(str(error))
            return
        game = games[0]
        if len(games) > 1:
            names = [f"{index + 1}. {candidate.title()}" for index, candidate in enumerate(games)]
            choice, ok = QInputDialog.getItem(self, "Partie wählen", "Diese Datei enthält mehrere Partien.",
                                              names, editable=False)
            if not ok:
                return
            game = games[names.index(choice)]
        self.import_error.hide()
        self.pgn_box.clear()
        self.start_game(game)

    def _show_import_error(self, message: str) -> None:
        self.import_error.setText(message)
        self.import_error.show()

    def start_game(self, game: Game) -> None:
        self.game, self.reviews = game, []
        self.error = ""
        self.ply = 0
        self.active_line = None
        self.variation_step = 0
        self.pages.setCurrentIndex(1)
        self.chart.set_game(len(game.moves))
        self.review_title.setText(f"Partieübersicht  {game.result}")
        self.engine_status.setText(self.profile.description())
        self.progress.setRange(0, len(game.moves))
        self.progress.setValue(0)
        self._set_progress("Stockfish wird gestartet …")
        with QSignalBlocker(self.moves):
            self.moves.setRowCount(len(game.moves))
            self.moves.clearSelection()
            self.moves.setCurrentCell(-1, -1)
            for row in range(len(game.moves)):
                self.moves.setItem(row, 0, QTableWidgetItem(game.move_name(row)))
                self.moves.setItem(row, 1, QTableWidgetItem("–"))
                self.moves.setItem(row, 2, QTableWidgetItem("–"))
        self.filter.setCurrentIndex(0)
        self._apply_filter()
        self._update_stats(complete=False)
        self._update_detail()
        self._render_board()
        self.worker = Worker(game, self.profile, self)
        self.worker.engine_ready.connect(self._engine_ready)
        self.worker.move_ready.connect(self._render_move)
        self.worker.failed.connect(self._analysis_error)
        self.worker.finished.connect(self._analysis_finished)
        self.new_button.setEnabled(False)
        self.analyse_button.setText("Abbrechen")
        self.analyse_button.setEnabled(True)
        self.worker.start()

    def _engine_ready(self, name: str) -> None:
        self.engine_name = name
        self.engine_header.setText(f"Offline · {name}")
        self.engine_status.setText(f"{name}  ·  {self.profile.description()}")
        self._set_progress(f"Analysiere 0 von {len(self.game.moves)} Halbzügen …")

    def _set_progress(self, text: str, error: bool = False) -> None:
        self.progress_label.setText(text)
        self.progress_label.setStyleSheet("color: #ffb0b4;" if error else "")

    def _render_move(self, review: MoveReview) -> None:
        self.reviews.append(review)
        row = review.index
        cell = self.moves.item(row, 1)
        cell.setText(f"{LABEL_SYMBOLS[review.label]}  {review.label}")
        cell.setForeground(QColor(LABEL_COLORS[review.label]))
        self.moves.item(row, 2).setText(review.for_white(review.played).text())
        self.moves.item(row, 2).setToolTip("Stellungswert aus Weißsicht")
        self.chart.add_move(review)
        self.progress.setValue(len(self.reviews))
        self._set_progress(f"Analysiere {len(self.reviews)} von {len(self.game.moves)} Halbzügen "
                           f"· zuletzt Tiefe {review.depth}")
        self._apply_filter()
        if self.ply in (row, row + 1):
            self._render_board()
            self._update_detail()

    def _analysis_error(self, message: str) -> None:
        self.error = message

    def _analysis_finished(self) -> None:
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if self.close_pending:
            self.close()
            return
        self.new_button.setEnabled(True)
        self.analyse_button.setText("Erneut analysieren")
        self.analyse_button.setEnabled(True)
        complete = len(self.reviews) == len(self.game.moves) and not self.error
        if self.error:
            self._set_progress(self.error, error=True)
        elif complete:
            depths = [review.depth for review in self.reviews if not review.forced] or [self.reviews[0].depth]
            self._set_progress(f"{len(self.reviews)} Halbzüge analysiert · Tiefe {min(depths)}–{max(depths)}")
        else:
            self._set_progress(f"Abgebrochen · {len(self.reviews)} von {len(self.game.moves)} Halbzügen verfügbar")
        self._update_stats(complete)

    def _analyse_action(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.analyse_button.setEnabled(False)
            self._set_progress("Analyse wird abgebrochen …")
        elif self.game:
            self.start_game(self.game)

    def _update_stats(self, complete: bool) -> None:
        for color in chess.COLORS:
            name, accuracy, rating = self.scores[color]
            player = self.game.player(color)
            name.setText(player.name)
            name.setToolTip(f"Spieler-Rating: {player.rating or 'unbekannt'}")
            if player.rating:
                name.setText(f"{player.name}  ·  {player.rating}")
            acc = game_accuracy(self.reviews, color) if complete else None
            accuracy.setText(f"{acc:.1f} %".replace(".", ",") if acc is not None else "–")
            estimate = game_rating(self.game, self.reviews, color) if complete else None
            rating.setStyleSheet("font-size: 12px;" if complete and estimate is None else "")
            rating.setText(f"≈ {estimate.rating:,}".replace(",", ".") if estimate else
                           (f"{len(rating_decisions(self.reviews, color))}/4 Züge" if complete else "–"))
            if estimate:
                rating.setToolTip(f"{estimate.detail} · Schätzbereich {estimate.low}–{estimate.high} Elo")
            else:
                reason = ("Mindestens vier bewertbare Züge außerhalb der Theorie pro Seite."
                          if complete else "Verfügbar nach der vollständigen Analyse.")
                rating.setToolTip(reason)
            counts = Counter(review.label for review in self.reviews if review.color == color)
            for index, name in enumerate(REVIEW_LABELS):
                self.stats.item(index, 1 if color else 2).setText(str(counts[name]))

    def _review(self) -> MoveReview | None:
        if 0 < self.ply <= len(self.reviews):
            return self.reviews[self.ply - 1]
        return None

    def _select_move(self, row: int) -> None:
        if row >= 0:
            self._navigate(row + 1)

    def _navigate(self, ply: int) -> None:
        if not self.game or self.pages.currentIndex() != 1:
            return
        self.ply = max(0, min(len(self.game.moves), ply))
        self.active_line = None
        self.variation_step = 0
        with QSignalBlocker(self.moves):
            if self.ply and not self.moves.isRowHidden(self.ply - 1):
                self.moves.setCurrentCell(self.ply - 1, 0)
                self.moves.scrollToItem(self.moves.item(self.ply - 1, 0))
            else:
                self.moves.clearSelection()
                self.moves.setCurrentCell(-1, -1)
        self.chart.set_cursor(self.ply)
        self._update_detail()
        self._render_board()

    def _step(self, delta: int) -> None:
        if self.active_line is not None:
            self.variation_step = max(0, min(len(self.active_line.pv), self.variation_step + delta))
            self._render_board()
            self._update_detail()
        else:
            self._navigate(self.ply + delta)

    def _flip(self) -> None:
        self.flipped = not self.flipped
        self._render_board()

    def _render_board(self) -> None:
        in_review = self.pages.currentIndex() == 1 if hasattr(self, "pages") else False
        for shortcut in getattr(self, "navigation", []):
            shortcut.setEnabled(in_review)
        if not self.game or not in_review:
            self.board.show_position(chess.Board(), self.flipped, None, [], None)
            self.board_status.setText("Startstellung")
            self.top_player.setText("Weiß" if self.flipped else "Schwarz")
            self.bottom_player.setText("Schwarz" if self.flipped else "Weiß")
            for control in (self.first_button, self.prev_button, self.next_button, self.last_button):
                control.setEnabled(False)
            return
        game = self.game
        top_color = chess.WHITE if self.flipped else chess.BLACK
        self.top_player.setText(self._player_text(top_color))
        self.bottom_player.setText(self._player_text(not top_color))
        review = self._review()
        if self.active_line is not None and review is not None:
            board = game.positions[review.index].copy(stack=False)
            moves = self.active_line.pv[:self.variation_step]
            for move in moves:
                board.push(move)
            arrows = [] if moves or not review.can_compare else [(review.played.move, PLAYED), (review.best.move, MINT)]
            self.board.show_position(board, self.flipped, moves[-1] if moves else None, arrows,
                                     review.for_white(self.active_line))
            self.board_status.setText(f"Beste Variante · {self.variation_step}/{len(self.active_line.pv)}")
        else:
            move = game.moves[self.ply - 1] if self.ply else None
            score = review.for_white(review.played) if review else None
            if self.ply == 0 and self.reviews:
                score = self.reviews[0].for_white(self.reviews[0].best)
            self.board.show_position(game.positions[self.ply], self.flipped, move, [], score,
                                     review.label if review else "")
            self.board_status.setText(game.move_name(self.ply - 1) if self.ply else "Startstellung")
        self.first_button.setEnabled(self.ply > 0)
        self.last_button.setEnabled(self.ply < len(game.moves))
        self.prev_button.setEnabled(self.variation_step > 0 if self.active_line else self.ply > 0)
        self.next_button.setEnabled(self.variation_step < len(self.active_line.pv) if self.active_line
                                    else self.ply < len(game.moves))

    def _player_text(self, color: chess.Color) -> str:
        player = self.game.player(color)
        symbol = "○" if color else "●"
        return f"{symbol}  {player.name}" + (f"  ·  {player.rating}" if player.rating else "")

    def _update_detail(self) -> None:
        review = self._review()
        variation = self.active_line is not None
        self.copy_button.setText("Vergleich kopieren")
        self.copy_button.setEnabled(review is not None)
        self.best_button.setEnabled(bool(review and (review.can_compare or variation)))
        self.best_button.setText("Zurück zur Partie" if variation else "Besten Zug zeigen")
        self.pv_button.setEnabled(bool(review and (not variation or self.variation_step < len(self.active_line.pv))))
        if review is None:
            self.move_title.setText(self.game.move_name(self.ply - 1) if self.ply else "Startstellung")
            self.move_title.setStyleSheet("")
            self.played_best.setText("")
            self.explanation.setText("Die Bewertung erscheint nach der Analyse dieses Zugs." if self.ply
                                     else "Wähle einen Zug in der Liste oder im Bewertungsverlauf.")
            self.variation_text.setText("")
            return
        board = self.game.positions[review.index]
        self.move_title.setText(f"{self.game.move_name(review.index)}   ·   {review.label}")
        self.move_title.setStyleSheet(f"color: {LABEL_COLORS[review.label]};")
        best, played = review.for_white(review.best), review.for_white(review.played)
        if review.can_compare:
            qualifier = " (gleichwertig)" if review.equivalent else ""
            self.played_best.setText(f"Gespielt  {board.san(review.played.move)} ({played.text()})     "
                                     f"Bester Zug  {board.san(review.best.move)} ({best.text()}){qualifier}")
        else:
            self.played_best.setText(f"Bewertung aus Weißsicht  {best.text()} → {played.text()}  ·  Tiefe {review.depth}")
        self.explanation.setText(review.explanation)
        self.variation_text.setText(
            "Beste Variante   " + board.variation_san(review.best.pv[:7]) if variation else ""
        )

    def _toggle_comparison(self) -> None:
        if self.active_line is not None:
            self._navigate(self.ply)
        elif (review := self._review()) is not None:
            self.active_line = review.best
            self.variation_step = 0
            self._update_detail()
            self._render_board()

    def _advance_variation(self) -> None:
        if self.active_line is None:
            self._toggle_comparison()
        self._step(1)

    def _copy_comparison(self) -> None:
        review = self._review()
        if review is None:
            return
        board = self.game.positions[review.index]
        alternatives = "\n".join(f"- {line.score.text()} (ziehende Farbe) · Tiefe {line.depth} · "
                                 f"{board.variation_san(line.pv[:8])}" for line in review.alternatives)
        QApplication.clipboard().setText(
            f"Chess Review {VERSION} · {CLASSIFIER}\n"
            f"Zug: {self.game.move_name(review.index)}\nFEN vor dem Zug: {board.fen()}\n"
            f"FEN der Startstellung: {self.game.positions[0].fen()}\n"
            f"Zughistorie ab Startstellung: {' '.join(move.uci() for move in board.move_stack) or '–'}\n"
            f"Lokale Note: {review.label}\nChess.com-Note: \n"
            f"Gespielt: {board.variation_san(review.played.pv[:8])}\n"
            f"Bester Zug: {board.variation_san(review.best.pv[:8])}\n"
            f"Bewertung aus Weißsicht: {review.for_white(review.best).text()} → "
            f"{review.for_white(review.played).text()}\n"
            f"Erwarteter Punktverlust: {review.loss:.4f}\n"
            f"{self.engine_name} · {self.profile.description()}\n{alternatives}"
        )
        self.copy_button.setText("Kopiert ✓")

    def _match(self, index: int) -> bool:
        text = self.filter.currentText()
        if text == "Alle Züge":
            return True
        if index >= len(self.reviews):
            return False
        name = self.reviews[index].label
        return name == text or (text == "Schlüsselzüge" and name in
                                {"Brilliant", "Great", "Inaccuracy", "Mistake", "Miss", "Blunder"})

    def _apply_filter(self) -> None:
        if not hasattr(self, "moves"):
            return
        for index in range(self.moves.rowCount()):
            self.moves.setRowHidden(index, not self._match(index))

    def _next_match(self) -> None:
        if not self.game:
            return
        count = len(self.game.moves)
        for index in range(self.ply, self.ply + count):
            row = index % count
            if self._match(row):
                self._navigate(row + 1)
                return

    def closeEvent(self, event) -> None:
        if self.worker:
            self.close_pending = True
            self.worker.cancel()
            event.ignore()
        else:
            event.accept()


def main() -> int:
    application = QApplication(sys.argv)
    application.setApplicationName("Chess Review")
    application.setStyle("Fusion")
    application.setFont(QFont("Segoe UI", 10))
    application.setStyleSheet(STYLE)
    window = ReviewWindow()
    window.show()
    return application.exec()
