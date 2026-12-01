from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Event, Thread
from time import monotonic

import chess

from .game import Game
from .openings import book_moves
from .review import Line, MoveReview, Score, grade


ENGINE_NAME = "Stockfish 19"
BINARY = "stockfish-windows-x86-64-universal.exe"
_INFO = re.compile(r"\bdepth (\d+).*?\bmultipv (\d+) score (cp|mate) (-?\d+)(.*?)\bpv (.+)$")


class AnalysisError(RuntimeError):
    pass


class AnalysisCancelled(Exception):
    pass


@dataclass(frozen=True)
class Profile:
    depth: int = 20
    nodes: int = 1_200_000
    threads: int = min(4, max(1, (os.cpu_count() or 2) - 1))
    variations: int = 3

    def description(self) -> str:
        return f"Zieltiefe {self.depth} · {self.nodes:,} Knoten/Suche · {self.threads} Threads".replace(",", ".")


DEFAULT_PROFILE = Profile()


def engine_path() -> Path:
    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).parent / "engine" / BINARY
        missing = "Stockfish 19 fehlt. Entpacke den gesamten portablen Ordner erneut."
    else:
        project = Path(__file__).resolve().parents[1]
        candidate = project / "engine" / "stockfish-19" / "stockfish" / BINARY
        missing = "Stockfish 19 fehlt. Entpacke das offizielle Windows-x64-Archiv in engine/stockfish-19."
    if not candidate.is_file():
        raise AnalysisError(missing)
    return candidate


class UciEngine:
    """A persistent local Stockfish process, read on a dedicated pipe thread."""

    def __init__(self, executable: Path, profile: Profile, cancellation: Event) -> None:
        self.profile = profile
        self.cancellation = cancellation
        self.output: Queue[str | None] = Queue()
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            self.process = subprocess.Popen(
                [str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                creationflags=flags, bufsize=1,
            )
        except OSError as error:
            raise AnalysisError(f"Stockfish konnte nicht gestartet werden: {error}") from error
        self.reader = Thread(target=self._read_output, name="Stockfish stdout", daemon=True)
        self.reader.start()

    def _read_output(self) -> None:
        try:
            for line in self.process.stdout:
                self.output.put(line.strip())
        except (OSError, ValueError):
            pass
        finally:
            self.output.put(None)

    def _send(self, command: str) -> None:
        try:
            self.process.stdin.write(command + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as error:
            raise AnalysisError("Die Verbindung zu Stockfish wurde geschlossen.") from error

    def _receive(self, ending: str, timeout: float):
        deadline = monotonic() + timeout
        while not self.cancellation.is_set():
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise AnalysisError("Stockfish hat zu lange nicht geantwortet. Starte die Analyse erneut.")
            try:
                line = self.output.get(timeout=min(.1, remaining))
            except Empty:
                continue
            if line is None:
                raise AnalysisError("Stockfish wurde unerwartet beendet.")
            if line.startswith("info string CRITICAL ERROR:"):
                detail = line.removeprefix("info string CRITICAL ERROR:").strip()
                raise AnalysisError(f"Stockfish hat die Analyse abgebrochen. {detail}")
            yield line
            if line.startswith(ending):
                return
        raise AnalysisCancelled

    def start(self) -> str:
        self._send("uci")
        name = "Stockfish"
        for line in self._receive("uciok", 12):
            if line.startswith("id name "):
                name = line.removeprefix("id name ")
        self._send(f"setoption name Threads value {self.profile.threads}")
        self._send("setoption name Hash value 96")
        self.reset_position()
        return name

    def reset_position(self) -> None:
        self._send("ucinewgame")
        self._send("isready")
        list(self._receive("readyok", 12))

    def search(self, board: chess.Board, variations: int, roots: list[chess.Move] | None = None,
               profile: Profile | None = None) -> tuple[Line, ...]:
        self._send(f"setoption name MultiPV value {variations}")
        initial_fen = board.root().fen(en_passant="fen")
        position = "startpos" if initial_fen == chess.STARTING_FEN else f"fen {initial_fen}"
        history = " moves " + " ".join(move.uci() for move in board.move_stack) if board.move_stack else ""
        self._send(f"position {position}{history}")
        restriction = " searchmoves " + " ".join(move.uci() for move in roots) if roots else ""
        limits = profile or self.profile
        self._send(f"go depth {limits.depth} nodes {limits.nodes}{restriction}")
        groups: dict[int, dict[int, Line]] = {}
        final_move = ""
        for message in self._receive("bestmove", 30):
            if message.startswith("bestmove "):
                final_move = message.split()[1]
                break
            match = _INFO.search(message) if message.startswith("info ") else None
            if not match:
                continue
            depth, index, kind, amount, qualifiers, pv = match.groups()
            if "lowerbound" in qualifiers or "upperbound" in qualifiers:
                continue
            score = Score(cp=int(amount)) if kind == "cp" else Score(mate=int(amount) or -1)
            moves = tuple(chess.Move.from_uci(move) for move in pv.split())
            groups.setdefault(int(depth), {})[int(index)] = Line(score, moves, int(depth))
        ranks = range(1, variations + 1)
        complete = [group for depth, group in sorted(groups.items(), reverse=True)
                    if all(rank in group for rank in ranks)
                    and len({group[rank].move for rank in ranks}) == variations]
        if not complete:
            raise AnalysisError("Stockfish hat keine vollständige Variante zurückgegeben.")
        # Keep candidate evaluations from one completed iteration.
        group = next((entry for entry in complete[:2] if entry[1].move.uci() == final_move), complete[0])
        return tuple(group[rank] for rank in ranks)

    def close(self) -> None:
        if self.process.poll() is None:
            try:
                self._send("stop")
                self._send("quit")
                self.process.wait(timeout=.7)
            except (AnalysisError, subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait(timeout=2)
        self.reader.join(timeout=1)
        self.process.stdin.close()
        self.process.stdout.close()


def _analyse_move(engine: UciEngine, game: Game, index: int,
                  profile: Profile, previous: MoveReview | None, opening: str | None) -> MoveReview:
    board = game.positions[index]
    played_move = game.moves[index]
    count = min(profile.variations, board.legal_moves.count())
    lines = engine.search(board, count)
    played = next((line for line in lines if line.move == played_move), None)
    if played is None:
        # Recheck the strongest alternatives and the actual move in one search.
        roots = [line.move for line in lines[:2]] + [played_move]
        lines = engine.search(board, len(roots), roots)
        played = next(line for line in lines if line.move == played_move)
    outcome = game.positions[index + 1].outcome()
    if outcome is not None:
        exact = Score(mate=1 if outcome.winner == board.turn else -1) if outcome.winner is not None else Score()
        played = Line(exact, (played.move,), played.depth)
        lines = tuple(played if line.move == played.move else line for line in lines)
    review = grade(game, index, lines, played, previous, opening)
    if review.label in {"Great", "Brilliant", "Miss", "Mistake", "Blunder"} and profile.depth >= 18 and outcome is None:
        # Confirm important ratings with a larger budget on the same legal alternatives.
        deeper = replace(profile, depth=profile.depth + 4, nodes=min(3_000_000, profile.nodes * 2))
        checked = engine.search(board, len(lines), [line.move for line in lines], deeper)
        if checked[0].depth > lines[0].depth:
            checked_played = next(line for line in checked if line.move == played_move)
            review = grade(game, index, checked, checked_played, previous, opening)
    return review


def analyse_game(game: Game, profile: Profile = DEFAULT_PROFILE,
                 on_engine: Callable[[str], None] = lambda _: None,
                 on_move: Callable[[MoveReview], None] = lambda _: None,
                 cancellation: Event | None = None) -> list[MoveReview]:
    token = cancellation or Event()
    if token.is_set():
        raise AnalysisCancelled
    engine = UciEngine(engine_path(), profile, token)
    try:
        on_engine(engine.start())
        openings = book_moves(game)
        in_theory = bool(openings)
        reviews: list[MoveReview] = []
        for index, _ in enumerate(game.moves):
            if token.is_set():
                raise AnalysisCancelled
            if profile.threads == 1 and index:
                engine.reset_position()
            opening = openings.get(index) if in_theory else None
            review = _analyse_move(engine, game, index, profile, reviews[-1] if reviews else None, opening)
            in_theory = opening is not None and review.label in {"Book", "Forced"}
            reviews.append(review)
            on_move(review)
        return reviews
    finally:
        engine.close()


def analyse_position(board: chess.Board, cancellation: Event) -> Line:
    profile = Profile(depth=16, nodes=200_000, threads=1, variations=1)
    if cancellation.is_set():
        raise AnalysisCancelled
    engine = UciEngine(engine_path(), profile, cancellation)
    try:
        engine.start()
        return engine.search(board, 1)[0]
    finally:
        engine.close()
