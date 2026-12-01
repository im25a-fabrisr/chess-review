import unittest

import chess

from chess_review.engine import Profile, analyse_game
from chess_review.game import PgnError, parse_pgn
from chess_review.openings import book_moves
from chess_review.review import (
    LABELS, Line, Score, _sacrifice, basic_label, game_accuracy, game_rating, grade,
)


OPERA = """[Event "Opera Game"]
[White "Paul Morphy"]
[Black "Duke Karl / Count Isouard"]
[Result "1-0"]
[TimeControl "600"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5
6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5
11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6
15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0
"""


class ImportTests(unittest.TestCase):
    def test_pgn_headers_clocks_variations_and_multiple_games(self):
        games = parse_pgn(
            '[White "Élodie"]\n[WhiteElo "1435"]\n[TimeControl "600+5"]\n\n'
            '1. e4 {[%clk 0:09:58]} e5 $1 (1... c5) 2.Nf3!? Nc6 *\n\n'
            '1. d4 d5 *'
        )
        self.assertEqual(len(games), 2)
        self.assertEqual((games[0].white.name, games[0].white.rating), ("Élodie", 1435))
        self.assertEqual(games[0].time_class, "rapid")
        self.assertEqual(games[0].move_name(3), "2... Nc6")
        self.assertEqual(len(games[0].positions[3].move_stack), 3)

    def test_invalid_notation_and_illegal_move_rejected(self):
        for text in ("", "1. e9 *", "1. e4 (1. d4 *", "1. e4 e5 2. Ke1 *"):
            with self.subTest(text=text), self.assertRaises(PgnError):
                parse_pgn(text)

    def test_en_passant_castling_and_promotion(self):
        ep = parse_pgn("1. e4 a6 2. e5 d5 3. exd6 *")[0]
        self.assertTrue(ep.positions[4].is_en_passant(ep.moves[4]))
        opera = parse_pgn(OPERA)[0]
        self.assertTrue(opera.positions[22].is_castling(opera.moves[22]))
        promotion = parse_pgn('[SetUp "1"]\n[FEN "7k/P7/8/8/8/8/8/7K w - - 0 1"]\n\n1. a8=R+ *')[0]
        self.assertEqual(promotion.positions[1].piece_at(chess.A8), chess.Piece(chess.ROOK, chess.WHITE))

    def test_repetition_history_and_resignation_are_retained(self):
        game = parse_pgn("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 1/2-1/2")[0]
        self.assertTrue(game.positions[-1].is_repetition(3))
        resignation = parse_pgn("1. e4 1-0")[0]
        self.assertIsNone(resignation.positions[-1].outcome())


class GradeTests(unittest.TestCase):
    def test_bands(self):
        actual = [basic_label(0, True)] + [basic_label(loss, False) for loss in (0, .02, .05, .10, .20)]
        self.assertEqual(tuple(actual), LABELS[2:])

    def test_proven_queen_offer_and_false_bishop_offer(self):
        game = parse_pgn(OPERA)[0]
        move = game.moves[30]
        board = game.positions[30]
        best = Line(Score(mate=2), (move,), 20)
        other = Line(Score(35), (board.parse_san("Qd5"),), 20)
        self.assertEqual(grade(game, 30, (best, other), best).label, "Brilliant")
        fake = parse_pgn('[SetUp "1"]\n[FEN "r2r2k1/pp4pp/4p3/qP1bNp2/P2Q4/7P/5P2/R3R1K1 b - - 0 1"]'
                         '\n\n1... Bg2 *')[0]
        self.assertIsNone(_sacrifice(fake.positions[0], fake.moves[0]))

    def test_single_good_move_is_great_for_black(self):
        game = parse_pgn("1. e4 e5 *")[0]
        best = Line(Score(10), (game.moves[1],), 20)
        alternative = Line(Score(-250), (game.positions[1].parse_san("a6"),), 20)
        review = grade(game, 1, (best, alternative), best)
        self.assertEqual(review.label, "Great")
        self.assertEqual(review.for_white(best).cp, -10)

    def test_punishing_a_mistake_can_be_great_with_two_close_replies(self):
        game = parse_pgn("1. e4 a6 2. d4 *")[0]
        opponent = game.positions[1]
        alternative = Line(Score(0), (opponent.parse_san("e5"),), 20)
        mistake = Line(Score(-205), (game.moves[1],), 20)
        previous = grade(game, 1, (alternative, mistake), mistake)
        white = game.positions[2]
        top = Line(Score(221), (white.parse_san("Nf3"),), 20)
        actual = Line(Score(214), (game.moves[2],), 20)
        self.assertEqual(grade(game, 2, (top, actual), actual, previous).label, "Great")

    def test_book_classifies_known_opening_and_stops_at_deviation(self):
        classic = parse_pgn("1. e4 e5 2. Nf3 Nc6 3. Bb5 *")[0]
        self.assertEqual(list(book_moves(classic)), list(range(5)))
        deviation = parse_pgn("1. e4 a6 2. Ke2 h6 *")[0]
        self.assertNotIn(2, book_moves(deviation))

    def test_short_game_has_no_rating(self):
        game = parse_pgn('[TimeControl "600"]\n\n1. e4 e5 *')[0]
        reviews = []
        for index, move in enumerate(game.moves):
            line = Line(Score(), (move,), 20)
            reviews.append(grade(game, index, (line,), line))
        self.assertEqual(game_accuracy(reviews, chess.WHITE), 100)
        self.assertIsNone(game_rating(game, reviews, chess.WHITE))

    def test_game_rating_can_use_pgn_without_clock_or_rating(self):
        game = parse_pgn("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 *")[0]
        reviews = []
        for index, move in enumerate(game.moves):
            line = Line(Score(40), (move,), 20)
            reviews.append(grade(game, index, (line,), line))
        estimate = game_rating(game, reviews, chess.WHITE)
        self.assertIsNotNone(estimate)
        self.assertTrue(estimate.rough)
        self.assertIn("ohne bekannte Bedenkzeit", estimate.detail)

    def test_one_legal_move_is_forced(self):
        game = parse_pgn('[SetUp "1"]\n[FEN "7k/R7/6K1/8/8/8/8/8 b - - 0 1"]\n\n1... Kg8 *')[0]
        line = Line(Score(-200), (game.moves[0],), 20)
        self.assertEqual(grade(game, 0, (line,), line, opening="").label, "Forced")

    def test_mate_in_one_missed_while_still_winning(self):
        game = parse_pgn('[SetUp "1"]\n[FEN "7k/8/5KQ1/8/8/8/8/8 w - - 0 1"]\n\n1. Qg5 *')[0]
        board = game.positions[0]
        best = Line(Score(mate=1), (board.parse_san("Qg7#"),), 20)
        played = Line(Score(900), (game.moves[0],), 20)
        review = grade(game, 0, (best, played), played)
        self.assertEqual(review.label, "Miss")
        self.assertLess(review.accuracy, 100)

    def test_big_drop_without_material_is_not_blunder(self):
        game = parse_pgn("1. a3 *")[0]
        board = game.positions[0]
        best = Line(Score(40), (board.parse_san("e4"),), 20)
        played = Line(Score(-300), (game.moves[0],), 20)
        self.assertEqual(grade(game, 0, (best, played), played).label, "Mistake")


class StockfishTests(unittest.TestCase):
    def test_mate_and_legal_lines(self):
        game = parse_pgn("1. f3 e5 2. g4 Qh4# 0-1")[0]
        reviews = analyse_game(game, Profile(depth=8, nodes=12_000, threads=1))
        self.assertEqual(len(reviews), 4)
        self.assertEqual(reviews[-1].played.score.mate, 1)
        self.assertEqual(reviews[-1].for_white(reviews[-1].played).mate, -1)
        for review in reviews:
            for line in (review.best, review.played, *review.alternatives):
                self.assertTrue(game.positions[review.index].variation_san(line.pv))

    def test_stalemate_is_draw_even_if_engine_can_win(self):
        game = parse_pgn('[SetUp "1"]\n[FEN "k7/2Q5/2K5/8/8/8/8/8 w - - 0 1"]\n\n1. Qb6 1/2-1/2')[0]
        self.assertTrue(game.positions[-1].is_stalemate())
        review = analyse_game(game, Profile(depth=9, nodes=20_000, threads=1))[0]
        self.assertEqual(review.played.score, Score())
        self.assertTrue(review.can_compare)
