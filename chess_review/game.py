from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from pathlib import Path
import re

import chess
import chess.pgn


class PgnError(ValueError):
    pass


class _GameBuilder(chess.pgn.GameBuilder):
    def handle_error(self, error: Exception) -> None:
        self.game.errors.append(error)


@dataclass(frozen=True)
class Player:
    name: str
    rating: int | None


@dataclass(frozen=True)
class Game:
    white: Player
    black: Player
    result: str
    time_control: str
    site: str
    moves: tuple[chess.Move, ...]
    positions: tuple[chess.Board, ...]

    @property
    def time_class(self) -> str | None:
        if not re.fullmatch(r"\d+(?:\+\d+)?", self.time_control):
            return None
        base, _, increment = self.time_control.partition("+")
        seconds = int(base) + 40 * int(increment or "0")
        if seconds >= 600:
            return "rapid"
        if seconds >= 180:
            return "blitz"
        return "bullet"

    def player(self, color: chess.Color) -> Player:
        return self.white if color else self.black

    def move_name(self, index: int) -> str:
        board = self.positions[index]
        dots = "." if board.turn else "..."
        return f"{board.fullmove_number}{dots} {board.san(self.moves[index])}"

    def title(self) -> str:
        return f"{self.white.name} – {self.black.name}  ·  {self.result}"


def _player(headers: chess.pgn.Headers, color: str) -> Player:
    name = headers.get(color, "?")
    rating = headers.get(f"{color}Elo", "")
    return Player(
        name if name and name != "?" else {"White": "Weiß", "Black": "Schwarz"}[color],
        int(rating) if re.fullmatch(r"[1-9]\d{0,4}", rating) else None,
    )


_COMMENTS = re.compile(r"\{[^}]*\}|(?m:^[ \t]*%[^\n]*)|;[^\n]*")
_TAGS = re.compile(r'^\s*\[\w+\s+"(?:[^"\\]|\\.)*"\]\s*$', re.MULTILINE)
_NUMBERS = re.compile(r"\b\d+\.(?:\.\.)?")
_TOKENS = re.compile(
    r"\s+|1/2-1/2|1-0|0-1|\*|\(|\)|\$\d+|[!?]{1,2}|"
    r"(?:[O0]-[O0](?:-[O0])?|[KQRBN]?[a-h]?[1-8]?[-x]?[a-h][1-8](?:=?[QRBNqrbn])?)[+#]?"
)


def parse_pgn(source: str) -> list[Game]:
    source = source.lstrip("\ufeff").strip()
    if not source:
        raise PgnError("Füge den PGN-Text einer Partie ein oder öffne eine PGN-Datei.")
    if len(source) > 5_000_000:
        raise PgnError("Diese PGN ist zu groß. Exportiere eine kleinere Auswahl von Partien.")
    # python-chess tolerates unknown tokens. Catch typos before importing a partial game.
    movetext = _NUMBERS.sub("", _COMMENTS.sub(" ", _TAGS.sub(" ", source)))
    offset = balance = 0
    while offset < len(movetext):
        token = _TOKENS.match(movetext, offset)
        if token is None:
            snippet = movetext[offset:offset + 25].split("\n", 1)[0]
            raise PgnError(f"Ungültige PGN-Notation nahe „{snippet}“.")
        if token.group() == "(":
            balance += 1
        if token.group() == ")":
            balance -= 1
        if balance < 0:
            break
        offset = token.end()
    if balance:
        raise PgnError("Eine PGN-Variante hat eine fehlende oder überzählige Klammer.")

    games: list[Game] = []
    stream = StringIO(source)
    while (parsed := chess.pgn.read_game(stream, Visitor=_GameBuilder)) is not None:
        if parsed.errors:
            raise PgnError(f"Partie {len(games) + 1} enthält einen ungültigen Zug: {parsed.errors[0]}")
        try:
            board = parsed.board()
        except ValueError as error:
            raise PgnError(f"Die Startstellung ist ungültig: {error}") from error
        if type(board) is not chess.Board or board.chess960:
            raise PgnError("Die Review unterstützt Standardschach.")
        if not board.is_valid():
            raise PgnError("Die Startstellung ist ungültig.")
        moves = tuple(parsed.mainline_moves())
        if not moves:
            raise PgnError(f"Partie {len(games) + 1} enthält keine Züge.")
        if len(moves) > 600:
            raise PgnError("Eine Partie darf höchstens 600 Halbzüge enthalten.")
        positions = [board.copy()]
        for move in moves:
            if move not in board.legal_moves or board.outcome() is not None:
                raise PgnError(f"Zug {board.fullmove_number} ist in dieser Stellung nicht möglich.")
            board.push(move)
            positions.append(board.copy())
        games.append(Game(
            _player(parsed.headers, "White"), _player(parsed.headers, "Black"),
            parsed.headers.get("Result", "*"), parsed.headers.get("TimeControl", "?"),
            parsed.headers.get("Site", "?"), moves, tuple(positions),
        ))
    if not games:
        raise PgnError("Keine Partie in der PGN gefunden.")
    return games


def read_pgn(path: Path) -> str:
    payload = path.read_bytes()
    try:
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        return payload.decode("cp1252", errors="replace")
