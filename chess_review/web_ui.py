from __future__ import annotations

import json
from pathlib import Path
import sys
from threading import Event

import chess
from PySide6.QtCore import QObject, QThread, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMainWindow

from . import VERSION
from .engine import AnalysisCancelled, DEFAULT_PROFILE, ENGINE_NAME, Profile, analyse_position
from .game import Game, PgnError, parse_pgn, read_pgn
from .review import CLASSIFIER, REVIEW_LABELS, Line, MoveReview, expected_points, game_accuracy, game_rating, rating_decisions
from .ui import Worker


def _side(color: chess.Color) -> str:
    return "white" if color else "black"


def _board_asset_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "web"


def game_payload(game: Game) -> dict:
    players = {}
    for color in chess.COLORS:
        player = game.player(color)
        players[_side(color)] = {"name": player.name, "rating": player.rating}
    moves = []
    for index, move in enumerate(game.moves):
        board = game.positions[index]
        moves.append({
            "name": game.move_name(index), "number": board.fullmove_number,
            "san": board.san(move), "uci": move.uci(), "color": _side(board.turn),
        })
    return {"players": players, "result": game.result, "moves": moves,
            "positions": [board.board_fen() for board in game.positions]}


def _line_payload(board: chess.Board, review: MoveReview, line: Line) -> dict:
    next_board = board.copy(stack=False)
    steps = []
    for step in line.pv:
        next_board.push(step)
        steps.append({"fen": next_board.board_fen(), "uci": step.uci()})
    score = review.for_white(line)
    return {
        "name": board.variation_san(line.pv[:12]), "uci": line.move.uci(), "steps": steps,
        "evaluation": score.text(), "points": expected_points(score),
    }


def review_payload(game: Game, review: MoveReview) -> dict:
    board = game.positions[review.index]
    best = review.for_white(review.best)
    played = review.for_white(review.played)
    return {
        "index": review.index, "label": review.label, "depth": review.depth, "color": _side(review.color),
        "before": best.text(), "after": played.text(), "points": expected_points(played),
        "beforePoints": expected_points(best), "playedUci": review.played.move.uci(),
        "playedSan": board.san(review.played.move), "bestSan": board.san(review.best.move),
        "equivalent": review.can_compare and review.equivalent, "explanation": review.explanation,
        "lines": [_line_payload(board, review, line) for line in review.alternatives],
    }


class VariationWorker(QThread):
    result = Signal(int, object)

    def __init__(self, board: chess.Board, request: int, parent: QObject) -> None:
        super().__init__(parent)
        self.board = board
        self.request = request
        self.cancellation = Event()

    def cancel(self) -> None:
        self.cancellation.set()

    def run(self) -> None:
        try:
            line = analyse_position(self.board, self.cancellation)
        except AnalysisCancelled:
            return
        except Exception:
            self.result.emit(self.request, {"error": "Die Engine-Antwort konnte nicht geladen werden."})
            return
        score = line.score if self.board.turn else line.score.flipped()
        self.result.emit(self.request, {
            "name": self.board.san(line.move), "uci": line.move.uci(), "evaluation": score.text(),
            "points": expected_points(score),
        })


class ReviewBridge(QObject):
    message = Signal(str)

    def __init__(self, window: HtmlReview, profile: Profile) -> None:
        super().__init__(window)
        self.window = window
        self.profile = profile
        self.game: Game | None = None
        self.worker: Worker | None = None
        self.variation_worker: VariationWorker | None = None
        self.pending_variation: tuple[chess.Board, int] | None = None
        self.reviews: list[MoveReview] = []
        self.engine_name = ENGINE_NAME
        self.error = ""

    def send(self, kind: str, data) -> None:
        self.message.emit(json.dumps({"type": kind, "data": data}, ensure_ascii=False))

    @Slot(str)
    def importPgn(self, source: str) -> None:
        if self.worker:
            return
        try:
            games = parse_pgn(source)
        except PgnError as error:
            self.send("input-error", str(error))
            return
        selected = 0
        if len(games) > 1:
            options = [f"{index + 1}. {game.title()}" for index, game in enumerate(games)]
            choice, accepted = QInputDialog.getItem(
                self.window, "Partie wählen", "Die PGN enthält mehrere Partien.", options, editable=False,
            )
            if not accepted:
                return
            selected = options.index(choice)
        self.start(games[selected])

    @Slot()
    def openPgn(self) -> None:
        if self.worker:
            return
        file, _ = QFileDialog.getOpenFileName(self.window, "PGN öffnen", "", "Schachpartien (*.pgn);;Alle Dateien (*)")
        if not file:
            return
        try:
            self.importPgn(read_pgn(Path(file)))
        except OSError as error:
            self.send("input-error", str(error))

    @Slot()
    def clearGame(self) -> None:
        if self.worker is None:
            self.cancelVariation()
            self.game = None
            self.reviews.clear()

    def start(self, game: Game) -> None:
        self.cancelVariation()
        self.game = game
        self.error = ""
        self.reviews.clear()
        self.send("game", game_payload(game))
        self.worker = Worker(game, self.profile, self.window)
        self.worker.engine_ready.connect(self._engine_started)
        self.worker.move_ready.connect(self._received)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    @Slot(int, str, str, int, result=str)
    def tryMove(self, base: int, encoded: str, candidate: str, request: int) -> str:
        if not self.game or not 0 <= base < len(self.game.positions):
            return json.dumps({"error": "Wähle zuerst eine Stellung in einer Partie aus."})
        board = self.game.positions[base].copy()
        try:
            history = json.loads(encoded)
            if not isinstance(history, list) or len(history) >= 200:
                raise ValueError
            for token in history:
                move = board.parse_uci(token)
                if not move or move not in board.legal_moves:
                    raise ValueError
                board.push(move)
            if board.is_game_over():
                return json.dumps({"error": "Die Stellung ist bereits entschieden."})
            if len(candidate) == 4:
                promotions = [move.uci()[-1] for move in board.legal_moves
                              if move.promotion and move.uci().startswith(candidate)]
                if promotions:
                    return json.dumps({"promotion": promotions})
            move = board.parse_uci(candidate)
            if not move or move not in board.legal_moves:
                raise ValueError
        except (TypeError, ValueError):
            return json.dumps({"error": "Dieser Zug ist in der Stellung nicht möglich."})
        san = board.san(move)
        board.push(move)
        outcome = board.outcome()
        self.cancelVariation()
        if outcome is None:
            self.pending_variation = (board, request)
            self._next_variation()
        return json.dumps({
            "fen": board.board_fen(), "uci": move.uci(), "san": san,
            "outcome": ({"text": outcome.result(), "points": .5 if outcome.winner is None
                         else float(outcome.winner)} if outcome is not None else None),
        })

    @Slot()
    def cancelVariation(self) -> None:
        self.pending_variation = None
        if self.variation_worker:
            self.variation_worker.cancel()

    def _next_variation(self) -> None:
        if self.pending_variation is None or self.variation_worker is not None:
            return
        board, request = self.pending_variation
        self.pending_variation = None
        self.variation_worker = VariationWorker(board, request, self)
        self.variation_worker.result.connect(self._variation_result)
        self.variation_worker.finished.connect(self._variation_finished)
        self.variation_worker.start()

    @Slot(int, object)
    def _variation_result(self, request: int, data: dict) -> None:
        self.send("variation-eval", {"request": request, **data})

    @Slot()
    def _variation_finished(self) -> None:
        worker, self.variation_worker = self.variation_worker, None
        worker.deleteLater()
        if self.window.close_pending:
            if self.worker is None:
                self.window.close()
            return
        self._next_variation()

    @Slot()
    def cancel(self) -> None:
        if self.worker:
            self.worker.cancel()

    @Slot()
    def retry(self) -> None:
        if self.game and self.worker is None:
            self.start(self.game)

    @Slot(str)
    def _engine_started(self, name: str) -> None:
        self.engine_name = name
        self.send("engine", name)

    @Slot(object)
    def _received(self, review: MoveReview) -> None:
        self.reviews.append(review)
        self.send("move", review_payload(self.game, review))

    @Slot(str)
    def _failed(self, message: str) -> None:
        self.error = message

    @Slot()
    def _finished(self) -> None:
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if self.window.close_pending:
            if self.variation_worker is None:
                self.window.close()
            return
        total = len(self.game.moves)
        stats = None
        if self.error:
            status = self.error
        elif len(self.reviews) == total:
            depths = [r.depth for r in self.reviews if not r.forced] or [self.reviews[0].depth]
            depth_text = str(depths[0]) if min(depths) == max(depths) else f"{min(depths)}–{max(depths)}"
            status = f"{total} Halbzüge analysiert · Tiefe {depth_text}"
            stats = {}
            for color in chess.COLORS:
                rating = game_rating(self.game, self.reviews, color)
                stats[_side(color)] = {
                    "accuracy": game_accuracy(self.reviews, color),
                    "rating": rating.rating if rating else None,
                    "low": rating.low if rating else None, "high": rating.high if rating else None,
                    "rough": rating.rough if rating else False,
                    "detail": rating.detail if rating else "",
                    "decisions": len(rating_decisions(self.reviews, color)),
                }
        else:
            status = f"Abgebrochen · {len(self.reviews)} von {total} Halbzügen verfügbar"
        self.send("finished", {"status": status, "stats": stats, "error": bool(self.error)})

    @Slot(int, str)
    def copyComparison(self, index: int, original: str) -> None:
        if not self.game or not 0 <= index < len(self.reviews):
            return
        review = self.reviews[index]
        board = self.game.positions[index]
        reference = original if original in REVIEW_LABELS else ""
        lines = [
            f"Chess Review {VERSION} · {CLASSIFIER}",
            f"Zug: {self.game.move_name(index)}",
            f"FEN vor dem Zug: {board.fen()}",
            f"FEN der Startstellung: {self.game.positions[0].fen()}",
            "Zughistorie ab Startstellung: " + (" ".join(move.uci() for move in board.move_stack) or "–"),
            f"Lokale Note: {review.label}",
            f"Chess.com-Note: {reference}",
            f"Gespielt: {board.variation_san(review.played.pv[:8])}",
            f"Bester Zug: {board.variation_san(review.best.pv[:8])}",
            f"Bewertung aus Weißsicht: {review.for_white(review.best).text()} → "
            f"{review.for_white(review.played).text()}",
            f"Erwarteter Punktverlust: {review.loss:.4f}",
            f"{self.engine_name} · {self.profile.description()}",
        ]
        QApplication.clipboard().setText("\n".join(lines))
        self.send("copied", None)


class LocalRequests(QWebEngineUrlRequestInterceptor):
    def __init__(self, root: Path, parent: QObject) -> None:
        super().__init__(parent)
        self.root = root.resolve()

    def interceptRequest(self, info) -> None:
        url: QUrl = info.requestUrl()
        if url.scheme() == "qrc" and url.path() == "/qtwebchannel/qwebchannel.js":
            return
        if url.isLocalFile():
            try:
                if Path(url.toLocalFile()).resolve().is_relative_to(self.root):
                    return
            except OSError:
                pass
        info.block(True)


class HtmlReview(QMainWindow):
    def __init__(self, profile: Profile = DEFAULT_PROFILE) -> None:
        super().__init__()
        self.setWindowTitle("Chess Review")
        self.setMinimumSize(760, 610)
        self.resize(1230, 840)
        self.close_pending = False
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        self.web_profile = QWebEngineProfile(self.view)
        self.web_profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        self.interceptor = LocalRequests(_board_asset_root(), self.web_profile)
        self.web_profile.setUrlRequestInterceptor(self.interceptor)
        self.page = QWebEnginePage(self.web_profile, self.view)
        self.page.setBackgroundColor(QColor("#20160f"))
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, False)
        self.view.setPage(self.page)

        self.bridge = ReviewBridge(self, profile)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("reviewBridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.view.load(QUrl.fromLocalFile(str(_board_asset_root() / "index.html")))

    def closeEvent(self, event) -> None:
        if self.bridge.worker or self.bridge.variation_worker:
            self.close_pending = True
            self.bridge.cancel()
            self.bridge.cancelVariation()
            event.ignore()
        else:
            self.view.stop()
            self.page.setWebChannel(None)
            self.page.deleteLater()
            event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Chess Review")
    window = HtmlReview()
    window.show()
    return app.exec()
