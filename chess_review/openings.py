from functools import cache
import gzip
import json
from pathlib import Path
import sys

import chess

from .game import Game


DATA_NAME = "openings.json.gz"


@cache
def _opening_edges() -> dict[str, dict[str, str]]:
    if getattr(sys, "frozen", False):
        data_dir = Path(sys._MEIPASS) / "chess_review" / "data"
    else:
        data_dir = Path(__file__).resolve().with_name("data")
    with gzip.open(data_dir / DATA_NAME, "rt", encoding="utf-8") as source:
        return json.load(source)["positions"]


def book_moves(game: Game) -> dict[int, str]:
    if game.positions[0].fen() != chess.STARTING_FEN:
        return {}
    positions = _opening_edges()
    matches = {}
    for index, move in enumerate(game.moves):
        opening = positions.get(game.positions[index].epd(), {}).get(move.uci())
        if opening is None:
            break
        matches[index] = opening
    return matches
