"""Compile the pinned Lichess opening lines into a position/move lookup."""

from argparse import ArgumentParser
import csv
import gzip
from io import StringIO
import json
from pathlib import Path
import shutil

import chess.pgn


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    revision = (args.source / "revision.txt").read_text(encoding="utf-8-sig").strip()
    positions: dict[str, dict[str, str]] = {}
    opening_count = 0
    for filename in "abcde":
        with (args.source / f"{filename}.tsv").open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source, delimiter="\t"):
                game = chess.pgn.read_game(StringIO(row["pgn"]))
                if game is None or game.errors:
                    raise ValueError(f"Invalid source opening: {row}")
                moves = list(game.mainline_moves())
                board = game.board()
                for index, move in enumerate(moves):
                    choices = positions.setdefault(board.epd(), {})
                    if index == len(moves) - 1:
                        choices.setdefault(move.uci(), "")
                        if not choices[move.uci()]:
                            choices[move.uci()] = f'{row["eco"]} · {row["name"]}'
                    else:
                        choices.setdefault(move.uci(), "")
                    board.push(move)
                opening_count += 1
    target = Path(__file__).resolve().parents[1] / "chess_review" / "data"
    target.mkdir(exist_ok=True)
    with (target / "openings.json.gz").open("wb") as output:
        payload = {"revision": revision, "opening_count": opening_count, "positions": positions}
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        output.write(gzip.compress(data, mtime=0))
    shutil.copyfile(args.source / "COPYING.txt", target / "lichess-openings-CC0.txt")
    print(f"{opening_count} openings · {len(positions)} positions · {revision}")


if __name__ == "__main__":
    main()
