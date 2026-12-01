import os
from time import monotonic, sleep
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from chess_review.engine import Profile
from chess_review.game import parse_pgn
from chess_review.ui import STYLE, ReviewWindow


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        self.window = ReviewWindow(Profile(depth=8, nodes=10_000, threads=1))
        self.window.show()

    def tearDown(self):
        self.window.close()
        self._until(lambda: self.window.worker is None)

    def _until(self, condition, timeout=15):
        deadline = monotonic() + timeout
        while not condition():
            self.app.processEvents()
            self.assertLess(monotonic(), deadline)
            sleep(.02)
        self.app.processEvents()

    def test_paste_review_compare_flip_and_copy(self):
        window = self.window
        window.pgn_box.setPlainText("1. f3 a6 2. g4 e5 3. a3 Qh4# 0-1")
        window.import_game()
        self.assertEqual(window.pages.currentIndex(), 1)
        self.assertEqual(window.moves.rowCount(), 6)
        window._navigate(2)
        self.assertEqual(window.board.board.fen(), window.game.positions[2].fen())
        self._until(lambda: window.worker is None)
        self.assertEqual(window.error, "")
        self.assertTrue(all(window.moves.item(row, 1).text() != "–" for row in range(6)))
        black = next(review for review in window.reviews if not review.color and review.can_compare)
        window._navigate(black.index + 1)
        window.best_button.click()
        self.assertEqual(window.board.board.fen(), window.game.positions[black.index].fen())
        self.assertEqual([move for move, _ in window.board.arrows], [black.played.move, black.best.move])
        window._flip()
        self.assertTrue(window.board.flipped)
        window.pv_button.click()
        self.assertEqual(window.board.highlight, black.best.move)
        window.copy_button.click()
        self.assertIn("Chess.com-Note:", self.app.clipboard().text())
        self.assertIn(window.game.move_name(black.index), self.app.clipboard().text())
        window.best_button.click()
        self.assertEqual(window.board.board.fen(), window.game.positions[black.index + 1].fen())

    def test_cancel_and_restart(self):
        window = self.window
        window.start_game(parse_pgn("1. e4 e5 2. Nf3 Nc6 *")[0])
        window.analyse_button.click()
        self._until(lambda: window.worker is None)
        self.assertIn("Abgebrochen", window.progress_label.text())
        window.analyse_button.click()
        self._until(lambda: window.worker is None)
        self.assertEqual(len(window.reviews), 4)
        self.assertEqual(window.error, "")
