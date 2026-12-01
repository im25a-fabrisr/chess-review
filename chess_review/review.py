from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from math import exp
from statistics import fmean, pstdev

import chess

from .game import Game


LABELS = ("Brilliant", "Great", "Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder")
REVIEW_LABELS = (*LABELS[:5], "Book", *LABELS[5:])
LOSS_LIMITS = (0.02, 0.05, 0.10, 0.20)
KINDS = {
    chess.PAWN: "Bauer", chess.KNIGHT: "Springer", chess.BISHOP: "Läufer",
    chess.ROOK: "Turm", chess.QUEEN: "Dame",
}
MATERIAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
CLASSIFIER = "XP-0.2"


@dataclass(frozen=True)
class Score:
    """Evaluation from a specified color's point of view."""

    cp: int = 0
    mate: int | None = None

    def flipped(self) -> Score:
        return Score(-self.cp, None if self.mate is None else -self.mate)

    @property
    def order(self) -> int:
        if self.mate is None:
            return self.cp
        return (100_000 - abs(self.mate)) * (1 if self.mate > 0 else -1)

    def text(self) -> str:
        if self.mate is not None:
            return f"{'+' if self.mate > 0 else '−'}M{abs(self.mate)}"
        return f"{self.cp / 100:+.2f}".replace("-", "−").replace(".", ",")


@dataclass(frozen=True)
class Line:
    score: Score
    pv: tuple[chess.Move, ...]
    depth: int

    @property
    def move(self) -> chess.Move:
        return self.pv[0]


@dataclass(frozen=True)
class MoveReview:
    index: int
    color: chess.Color
    best: Line
    played: Line
    alternatives: tuple[Line, ...]
    label: str
    loss: float
    accuracy: float
    forced: bool
    explanation: str

    @property
    def depth(self) -> int:
        return min(self.best.depth, self.played.depth)

    @property
    def can_compare(self) -> bool:
        return self.best.move != self.played.move

    @property
    def equivalent(self) -> bool:
        if self.best.score.mate is not None or self.played.score.mate is not None:
            return self.best.score.mate == self.played.score.mate
        return abs(self.best.score.cp - self.played.score.cp) <= 8

    def for_white(self, line: Line) -> Score:
        return line.score if self.color == chess.WHITE else line.score.flipped()


def _clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def expected_points(score: Score, rating: int | None = None) -> float:
    if score.mate is not None:
        return float(score.mate > 0)
    # The public Lichess curve is the neutral starting point. The rating adjustment
    # is a separate, provisional approximation of human conversion chances.
    rating_factor = 1.0 if rating is None else _clamp(1 + (rating - 1500) / 9000, .85, 1.15)
    cp = _clamp(score.cp, -1000, 1000)
    return 1 / (1 + exp(-.00368208 * rating_factor * cp))


def move_accuracy(lost_points: float) -> float:
    if lost_points <= 0:
        return 100.0
    return _clamp(103.1668 * exp(-4.354 * lost_points) - 3.1669, 0, 100)


def basic_label(loss: float, is_best: bool) -> str:
    if is_best:
        return "Best"
    # Rounding stabilizes exact band edges when subtracting two floating point values.
    return LABELS[3 + bisect_right(LOSS_LIMITS, round(loss, 10))]


def _capture_value(board: chess.Board, move: chess.Move) -> int:
    captured = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
    return MATERIAL.get(captured, 0) + (MATERIAL[move.promotion] - 1 if move.promotion else 0)


def _exchange(board: chess.Board, square: chess.Square) -> int:
    """Best material result of repeated legal captures on one square."""
    captures = [move for move in board.legal_moves if move.to_square == square and board.is_capture(move)]
    if not captures:
        return 0
    may_stop = board.legal_moves.count() > len(captures)
    values = [0] if may_stop else []
    for move in captures:
        gain = _capture_value(board, move)
        board.push(move)
        values.append(gain - _exchange(board, square))
        board.pop()
    return max(values)


def _material_continuation(board: chess.Board, depth: int, budget: list[int]) -> int | None:
    """Look for a quick, forced material refund on any square."""
    if depth == 0:
        return 0
    budget[0] -= 1
    if budget[0] < 0:
        return None
    values: list[int] = []
    in_check = board.is_check()
    for move in list(board.legal_moves):
        if not in_check and not (board.is_capture(move) or move.promotion):
            if not values or values[0] != 0:
                values.insert(0, 0)
            continue
        gain = _capture_value(board, move)
        board.push(move)
        reply = _material_continuation(board, depth - 1, budget)
        board.pop()
        if reply is None:
            return None
        values.append(gain - reply)
    return max(values, default=0)


def _sacrifice(board: chess.Board, played: chess.Move) -> tuple[int, chess.Square, chess.Move] | None:
    if played.promotion:
        return None
    immediate_gain = _capture_value(board, played)
    after = board.copy(stack=False)
    after.push(played)
    before = board.copy(stack=False)
    before.push(chess.Move.null())
    for accept in list(after.generate_legal_captures()):
        target = accept.to_square
        piece = after.piece_type_at(target)
        if piece not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        origin = played.from_square if target == played.to_square else target
        accepted_gain = _capture_value(after, accept)
        after.push(accept)
        immediate_loss = accepted_gain - immediate_gain - _exchange(after, target)
        refund = _material_continuation(after, 3, [450]) if immediate_loss > 0 else None
        after.pop()
        if refund is None:
            continue
        sustained_loss = min(immediate_loss, accepted_gain - immediate_gain - refund)
        if sustained_loss <= 0 or _exchange(before, origin) >= sustained_loss:
            continue
        return piece, target, accept
    return None


def _position_band(points: float) -> int:
    return -1 if points < .40 else (1 if points >= .60 else 0)


def _great_reason(played_points: float, other_points: float, previous: MoveReview | None,
                  rating: int | None) -> str | None:
    if played_points < .40:
        return None
    beginner = bool(rating and rating < 1000)
    gap = played_points - other_points
    minimum_gap = .075 if beginner else .095
    if gap >= minimum_gap and _position_band(played_points) > _position_band(other_points):
        return "Mit der besten anderen Fortsetzung wäre der Stellungsausgang deutlich schlechter."
    if gap >= (.12 if beginner else .15) and other_points <= .78:
        return "Dieser Zug ist deutlich stärker als die beste andere Fortsetzung."
    if previous is not None:
        past_points = expected_points(previous.best.score.flipped(), rating)
        swing = played_points - past_points
        if (previous.loss >= minimum_gap and swing >= (.11 if beginner else .13)
                and _position_band(played_points) > _position_band(past_points)):
            return "Damit nutzt du den Fehler im letzten gegnerischen Zug entscheidend aus."
    return None


def _special_label(game: Game, index: int, played: Line, other: Line,
                   previous: MoveReview | None, loss: float, rating: int | None) -> tuple[str, str] | None:
    allowance = .022 if rating and rating < 1000 else .02
    if loss >= allowance or abs(played.depth - other.depth) > 1:
        return None
    position = game.positions[index]
    played_points = expected_points(played.score, rating)
    other_points = expected_points(other.score, rating)
    gap = played_points - other_points
    minimum_gap = .085 if rating and rating < 1000 else .10
    material_left = sum(len(position.pieces(kind, color)) * MATERIAL[kind]
                        for kind in (chess.QUEEN, chess.ROOK, chess.KNIGHT, chess.BISHOP)
                        for color in chess.COLORS)
    if played_points >= .45 and other_points < .90 and (material_left > 16 or gap >= minimum_gap):
        evidence = _sacrifice(position, played.move)
        if evidence:
            piece, target, accept = evidence
            board = game.positions[index + 1]
            figure = "eine Dame" if piece == chess.QUEEN else f"einen {KINDS[piece]}"
            return "Brilliant", (
                f"Du bietest auf {chess.square_name(target)} {figure} an. "
                f"{board.san(accept)} ist möglich, doch der Zug hält der besten Verteidigung stand."
            )
    if reason := _great_reason(played_points, other_points, previous, rating):
        return "Great", reason
    return None


def _explain(position: chess.Board, best: Line, played: Line, label: str, forced: bool) -> str:
    if forced:
        return "In dieser Stellung gibt es nur einen legalen Zug."
    if played.score.mate is not None and played.score.mate < 0 and best.score.mate != played.score.mate:
        return f"Die beste Antwort führt zu Matt in {abs(played.score.mate)}."
    if best.score.mate is not None and best.score.mate > 0 and played.score.mate is None:
        return f"Mit {position.san(best.move)} findet Stockfish ein erzwungenes Matt."
    if played.move == best.move:
        return "Stockfish bevorzugt diesen Zug."
    if label == "Excellent":
        return "Der Zug liegt nahe an der besten Engine-Variante."
    return f"Mit {position.san(best.move)} bewertet Stockfish die Stellung günstiger."


def grade(game: Game, index: int, root_lines: tuple[Line, ...], played: Line,
          previous: MoveReview | None = None, opening: str | None = None) -> MoveReview:
    position = game.positions[index]
    best = root_lines[0]
    rating = game.player(position.turn).rating
    forced = position.legal_moves.count() == 1
    is_best = best.move == played.move
    loss = max(0.0, expected_points(best.score, rating) - expected_points(played.score, rating))
    accuracy = move_accuracy(max(0.0, expected_points(best.score) - expected_points(played.score)))
    label = basic_label(loss, is_best)
    explanation = _explain(position, best, played, label, forced)
    if opening is not None:
        label = "Book"
        explanation = f"Bekannte Eröffnung · {opening}" if opening else "Der Zug ist Teil einer bekannten Eröffnungsfolge."
    elif not forced:
        other = next((line for line in root_lines if line.move != played.move), None)
        if other is not None:
            special = _special_label(game, index, played, other, previous, loss, rating)
            if special is not None:
                label, explanation = special
    return MoveReview(index, position.turn, best, played, root_lines, label, loss,
                      accuracy, forced, explanation)


def game_accuracy(reviews: list[MoveReview], color: chess.Color) -> float | None:
    if not reviews:
        return None
    timeline = [expected_points(reviews[0].for_white(reviews[0].best))]
    timeline.extend(expected_points(review.for_white(review.played)) for review in reviews)
    window = min(8, max(2, len(reviews) // 10))
    weights = []
    for index in range(len(reviews)):
        start = max(0, index - window + 2)
        sample = timeline[start:start + window]
        weights.append(_clamp(pstdev(sample) * 100, .5, 12))
    pairs = [(review.accuracy, weights[index]) for index, review in enumerate(reviews)
             if review.color == color and not review.forced]
    if not pairs:
        return None
    average = sum(score * weight for score, weight in pairs) / sum(weight for _, weight in pairs)
    harmonic = 0 if any(score == 0 for score, _ in pairs) else len(pairs) / sum(1 / score for score, _ in pairs)
    return (average + harmonic) / 2


# Observed Rapid accuracy percentiles by rating band, from the public Ginzoh/chess-review
# calibration. The display accuracy above is independent from this model's feature.
RAPID_CURVE = (
    (100, 46.40, 57.35, 64.64), (300, 49.09, 60.52, 69.80), (500, 55.85, 64.82, 73.87),
    (700, 61.76, 69.72, 77.09), (900, 65.43, 72.08, 79.30), (1100, 65.86, 73.61, 80.50),
    (1300, 67.91, 73.92, 80.94), (1500, 69.68, 76.42, 83.02), (1700, 69.81, 76.42, 83.02),
    (1900, 71.11, 76.82, 83.81), (2100, 75.26, 80.81, 86.04), (2300, 80.26, 84.20, 87.61),
    (2500, 80.26, 85.87, 89.71), (2700, 83.68, 88.56, 92.44),
)


def _rating_feature(review: MoveReview) -> float:
    before, after = review.best.score, review.played.score
    if not review.can_compare:
        return 80.0 if before.mate is not None and before.mate < 0 else 100.0
    win_loss = max(0, expected_points(before) - expected_points(after)) * 100
    cp_loss = _clamp(before.order, -1500, 1500) - _clamp(after.order, -1500, 1500)
    mate_loss = ((before.mate is not None and before.mate > 0 and after.mate is None)
                 or (before.mate is None and after.mate is not None and after.mate < 0))
    loss = min(60, max(win_loss, .04 * cp_loss, 25 if mate_loss else 0))
    score = move_accuracy(loss / 100)
    return min(80.0, score) if before.mate is not None and before.mate < 0 else score


def _interpolate(points: list[tuple[float, float]], value: float) -> float:
    if value <= points[0][0]:
        return points[0][1]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if value <= x2 and x2 > x1:
            return y1 + (value - x1) / (x2 - x1) * (y2 - y1)
    return points[-1][1]


@dataclass(frozen=True)
class RatingEstimate:
    rating: int
    low: int
    high: int


def game_rating(game: Game, reviews: list[MoveReview], color: chess.Color) -> RatingEstimate | None:
    if game.time_class != "rapid" or game.positions[0].fen() != chess.STARTING_FEN:
        return None
    decisions = [review for review in reviews if review.color == color and not review.forced]
    if len(decisions) < 10:
        return None
    feature = _clamp(1.944 * fmean(_rating_feature(review) for review in decisions) - 93.5, 0, 100)
    median = _interpolate([(row[2], row[0]) for row in RAPID_CURVE], feature)
    low = _interpolate([(row[3], row[0]) for row in RAPID_CURVE], feature)
    high = _interpolate([(row[1], row[0]) for row in RAPID_CURVE], feature)
    recorded = game.player(color).rating
    if recorded and "lichess.org" not in game.site.lower():
        median = .70 * median + .30 * recorded
    central = round(_clamp(median, 100, 3000) / 50) * 50
    return RatingEstimate(central, min(central, round(low / 50) * 50), max(central, round(high / 50) * 50))
