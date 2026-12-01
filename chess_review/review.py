from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from math import exp
from statistics import fmean

import chess

from .game import Game


LABELS = ("Brilliant", "Great", "Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder")
REVIEW_LABELS = (*LABELS[:5], "Book", *LABELS[5:-1], "Miss", "Blunder", "Forced")
LOSS_LIMITS = (0.02, 0.05, 0.10, 0.20)
KINDS = {
    chess.PAWN: "Bauer", chess.KNIGHT: "Springer", chess.BISHOP: "Läufer",
    chess.ROOK: "Turm", chess.QUEEN: "Dame",
}
MATERIAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
CLASSIFIER = "XP-0.3"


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
    rating_factor = 1.0 if rating is None else .73 + .27 * _clamp((rating - 2600) / 400, 0, 1)
    cp = _clamp(score.cp, -2400, 2400)
    return 1 / (1 + exp(-.00368208 * rating_factor * cp))


def move_accuracy(lost_points: float) -> float:
    if lost_points <= 0:
        return 100.0
    return _clamp(103.1668 * exp(-4.354 * lost_points) - 3.1669, 0, 100)


def _review_accuracy(lost_points: float) -> float:
    return _clamp(103.1668 * exp(-7 * lost_points) - 3.1669, 0, 100)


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


def _sacrifice(board: chess.Board, played: chess.Move, minimum: int = 1) -> tuple[int, chess.Square, chess.Move] | None:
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
        if sustained_loss < minimum or _exchange(before, origin) >= sustained_loss:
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


def _special_label(game: Game, index: int, played: Line, alternatives: tuple[Line, ...],
                   previous: MoveReview | None, loss: float, rating: int | None) -> tuple[str, str] | None:
    other = alternatives[0]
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
    if (not position.is_check() and played_points >= .45 and other_points < .93
            and (material_left > 16 or gap >= minimum_gap)):
        evidence = _sacrifice(position, played.move, minimum=1 if rating and rating < 1200 else 2)
        quiet = next((line for line in alternatives if not _sacrifice(position, line.move)), None) if evidence else None
        if quiet and played_points - expected_points(quiet.score, rating) >= .01:
            piece, target, accept = evidence
            board = game.positions[index + 1]
            figure = "eine Dame" if piece == chess.QUEEN else f"einen {KINDS[piece]}"
            return "Brilliant", (
                f"Du bietest auf {chess.square_name(target)} {figure} an. "
                f"{board.san(accept)} ist möglich, doch der Zug hält der besten Verteidigung stand."
            )
    after = game.positions[index + 1]
    free_capture = position.is_capture(played.move) and not any(
        move.to_square == played.move.to_square for move in after.generate_legal_captures()
    )
    if (free_capture or played.move.promotion or (played.score.mate or 0) > 0
            or other_points >= .93):
        return None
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


def _material_change(position: chess.Board, line: Line, horizon: int) -> int:
    board = position.copy(stack=False)
    material = 0
    for index, move in enumerate(line.pv[:horizon]):
        material += (1 if index % 2 == 0 else -1) * _capture_value(board, move)
        board.push(move)
    return material


def _tactical_label(position: chess.Board, best: Line, played: Line, base: str, loss: float,
                    rating: int | None) -> tuple[str, str] | None:
    before, after = best.score, played.score
    if before.mate == 1 and after.mate != 1 and (after.mate or 0) >= 0:
        return "Miss", "Stockfish sieht ein direktes Matt, das der gespielte Zug auslässt."
    if (after.mate or 0) < 0 and (before.mate is None or before.mate > 0):
        distance = abs(after.mate)
        label = "Blunder" if distance <= 2 or (before.mate or 0) > 0 else "Mistake" if distance <= 5 else "Inaccuracy"
        return label, f"Die beste Antwort erzwingt Matt in {distance}."
    if (before.mate or 0) > 0 and after.mate is None:
        if after.cp >= 200:
            return "Miss", "Das erzwungene Matt geht verloren. Die Stellung bleibt im Vorteil."
        base = "Mistake" if after.cp >= 0 else "Blunder"
    if before.mate is not None and after.mate is not None and before.mate * after.mate > 0:
        delay = (after.mate - before.mate)
        if delay > 0:
            return ("Excellent" if delay < 2 else "Good" if delay < 7 else "Inaccuracy",
                    "Der Zug verändert die Distanz zum erzwungenen Matt.")
    if base not in {"Inaccuracy", "Mistake", "Blunder"}:
        return None
    horizon = min(10, len(best.pv), len(played.pv))
    if horizon > 2:
        horizon -= horizon % 2
    played_gain = _material_change(position, played, horizon)
    direct_loss = (after.mate or 0) < 0 or played_gain <= -2
    best_points = expected_points(before, rating)
    played_points = expected_points(after, rating)
    missed_win = best_points >= .70 > played_points >= .30
    missed_material = _material_change(position, best, horizon) - played_gain >= 2
    if (not direct_loss and (missed_win or missed_material)
            and (base != "Inaccuracy" or best_points - played_points >= .10)):
        return "Miss", "Der Zug lässt eine konkrete Gewinnchance aus."
    if base == "Blunder" and not direct_loss:
        return "Mistake", "Der Zug verschlechtert die Stellung deutlich. Die Variante zeigt weder unmittelbaren Figurenverlust noch erzwungenes Matt."
    return base, _explain(position, best, played, base, False)


def grade(game: Game, index: int, root_lines: tuple[Line, ...], played: Line,
          previous: MoveReview | None = None, opening: str | None = None) -> MoveReview:
    position = game.positions[index]
    best = root_lines[0]
    rating = game.player(position.turn).rating
    forced = position.legal_moves.count() == 1
    loss = max(0.0, expected_points(best.score) - expected_points(played.score))
    similar_cp = (best.score.mate is None and played.score.mate is None
                  and abs(best.score.cp - played.score.cp) <= 10 and loss < .005)
    is_best = best.move == played.move or similar_cp
    accuracy = _review_accuracy(loss)
    label = basic_label(loss, is_best)
    explanation = _explain(position, best, played, label, forced)
    if forced:
        label = "Forced"
    elif opening is not None and loss < .05:
        label = "Book"
        explanation = f"Bekannte Eröffnung · {opening}" if opening else "Der Zug ist Teil einer bekannten Eröffnungsfolge."
    elif game.positions[index + 1].is_checkmate():
        label, explanation = "Best", "Der Zug setzt direkt matt."
    else:
        if not is_best:
            tactical = _tactical_label(position, best, played, label, loss, rating)
            if tactical is not None:
                label, explanation = tactical
        others = tuple(line for line in root_lines if line.move != played.move)
        if others and label in {"Best", "Excellent"}:
            special = _special_label(game, index, played, others, previous, loss, rating)
            if special is not None:
                label, explanation = special
    if label in {"Book", "Forced"}:
        accuracy = 100.0
    elif label == "Miss" and best.score.mate == 1:
        accuracy = _review_accuracy(max(.10, loss))
    return MoveReview(index, position.turn, best, played, root_lines, label, loss,
                      accuracy, forced, explanation)


def game_accuracy(reviews: list[MoveReview], color: chess.Color) -> float | None:
    scores = [review.accuracy for review in reviews if review.color == color and not review.forced]
    return _clamp(1.444 * fmean(scores) - 43.3, 0, 100) if scores else None


# Observed Rapid accuracy percentiles by rating band, from the public Ginzoh/chess-review
# calibration. The display accuracy above is independent from this model's feature.
RAPID_CURVE = (
    (100, 46.40, 57.35, 64.64), (300, 49.09, 60.52, 69.80), (500, 55.85, 64.82, 73.87),
    (700, 61.76, 69.72, 77.09), (900, 65.43, 72.08, 79.30), (1100, 65.86, 73.61, 80.50),
    (1300, 67.91, 73.92, 80.94), (1500, 69.68, 76.42, 83.02), (1700, 69.81, 76.42, 83.02),
    (1900, 71.11, 76.82, 83.81), (2100, 75.26, 80.81, 86.04), (2300, 80.26, 84.20, 87.61),
    (2500, 80.26, 85.87, 89.71), (2700, 83.68, 88.56, 92.44),
)
BLITZ_CURVE = (
    (100, 48.78, 62.24, 73.49), (300, 58.52, 66.28, 75.81), (500, 58.73, 68.70, 77.31),
    (700, 61.54, 71.32, 78.61), (900, 64.49, 73.02, 79.67), (1100, 66.94, 74.80, 81.78),
    (1300, 68.73, 75.25, 81.87), (1500, 69.04, 75.57, 83.24), (1700, 71.55, 77.48, 83.24),
    (1900, 71.55, 77.98, 83.36), (2100, 73.31, 79.12, 84.21), (2300, 75.18, 81.06, 87.50),
    (2500, 77.62, 82.49, 87.50), (2700, 78.29, 82.64, 87.50), (2900, 79.84, 84.18, 88.40),
    (3100, 80.86, 86.46, 91.72), (3300, 83.82, 88.63, 92.74),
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
    rough: bool
    detail: str


def game_rating(game: Game, reviews: list[MoveReview], color: chess.Color) -> RatingEstimate | None:
    decisions = rating_decisions(reviews, color)
    if len(decisions) < 4:
        return None
    feature = _clamp(1.944 * fmean(_rating_feature(review) for review in decisions) - 93.5, 0, 100)
    time_class = game.time_class
    curve = BLITZ_CURVE if time_class in {"blitz", "bullet"} else RAPID_CURVE
    model = {"blitz": "Blitz", "rapid": "Rapid", "bullet": "grober Blitz-Vergleich für Bullet"}.get(
        time_class, "grober Rapid-Vergleich ohne bekannte Bedenkzeit")
    rough = len(decisions) < 10 or time_class not in {"rapid", "blitz"} or game.positions[0].fen() != chess.STARTING_FEN
    median = _interpolate([(row[2], row[0]) for row in curve], feature)
    low = _interpolate([(row[3], row[0]) for row in curve], feature)
    high = _interpolate([(row[1], row[0]) for row in curve], feature)
    recorded = game.player(color).rating
    if recorded and "lichess.org" not in game.site.lower():
        weight = min(.35, .35 * len(decisions) / 10)
        median = recorded + _clamp(weight * (median - recorded), -600, 600)
    central = round(_clamp(median, 100, 3500) / 50) * 50
    padding = 350 if rough else 100
    return RatingEstimate(
        central, max(100, min(central - padding, round(low / 50) * 50)),
        min(3500, max(central + padding, round(high / 50) * 50)),
        rough, f"{model} · {len(decisions)} bewertete Züge",
    )


def rating_decisions(reviews: list[MoveReview], color: chess.Color) -> list[MoveReview]:
    return [review for review in reviews if review.color == color and not review.forced and review.label != "Book"]
