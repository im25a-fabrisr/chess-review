"""Compare an archived or manually annotated set of Rapid reviews."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from statistics import fmean
import sys
from time import monotonic

import chess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chess_review.engine import Profile, analyse_game
from chess_review.game import parse_pgn
from chess_review.review import LABELS, REVIEW_LABELS, game_accuracy, game_rating


def cp_baseline(review):
    if not review.can_compare:
        return "Best"
    loss = review.best.score.order - review.played.score.order
    return LABELS[3 + sum(loss >= cutoff for cutoff in (20, 50, 100, 200))]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="JSON mit games, pgn und optional accuracies, game_ratings, labels")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--depth", type=int, default=20)
    parser.add_argument("--nodes", type=int, default=1_200_000)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    archive = json.loads(args.archive.read_text(encoding="utf-8-sig"))
    references = [item for item in archive["games"]
                  if item.get("time_class", "rapid") == "rapid" and item.get("rules", "chess") == "chess"]
    profile = Profile(args.depth, args.nodes, args.threads)
    accuracy_errors, rating_errors = [], []
    pairs = Counter()
    baselines = Counter()
    outside = 0
    for item in references[:args.limit]:
        game = parse_pgn(item["pgn"])[0]
        start = monotonic()
        reviews = analyse_game(game, profile)
        print(item.get("url", game.title()), f"· {len(reviews)} Halbzüge · {monotonic() - start:.1f} s", flush=True)
        for color, side in ((chess.WHITE, "white"), (chess.BLACK, "black")):
            local_accuracy = game_accuracy(reviews, color)
            original_accuracy = item.get("accuracies", {}).get(side)
            local_rating = game_rating(game, reviews, color)
            original_rating = item.get("game_ratings", {}).get(side)
            if local_accuracy is not None and original_accuracy is not None:
                accuracy_errors.append(abs(local_accuracy - original_accuracy))
            if local_rating is not None and original_rating is not None:
                rating_errors.append(abs(local_rating.rating - original_rating))
            print(f"  {side}: Accuracy lokal={local_accuracy:.1f}" if local_accuracy is not None else
                  f"  {side}: Accuracy lokal=–", end="")
            print(f" · Original={original_accuracy} · Spiel-Elo lokal={local_rating.rating if local_rating else '–'}")
        labels = item.get("labels") or []
        for review, actual in zip(reviews, labels):
            if actual in REVIEW_LABELS:
                pairs[actual, review.label] += 1
                baselines[actual, cp_baseline(review)] += 1
            elif actual is not None:
                outside += 1
    for label, errors in (("Accuracy-MAE (Prozentpunkte)", accuracy_errors), ("Spiel-Elo-MAE", rating_errors)):
        print(f"{label}: {fmean(errors):.2f} (n={len(errors)})" if errors else f"{label}: keine Originalwerte")
    count = pairs.total()
    if count:
        exact = sum(pairs[name, name] for name in REVIEW_LABELS)
        baseline = sum(baselines[name, name] for name in REVIEW_LABELS)
        print(f"Zugnoten: {exact}/{count} exakt · Centipawn-Basis {baseline}/{count} · außerhalb der lokalen Labels: {outside}")
        print("Häufigste Abweichungen:", [(pair, n) for pair, n in pairs.most_common() if pair[0] != pair[1]][:6])
        for special in ("Brilliant", "Great"):
            correct = pairs[special, special]
            predicted = sum(pairs[name, special] for name in REVIEW_LABELS)
            observed = sum(pairs[special, name] for name in REVIEW_LABELS)
            print(f"{special}: Precision {correct}/{predicted}, Recall {correct}/{observed}")
    else:
        print("Zugnoten: keine Originalnoten in diesem Vergleichssatz.")


if __name__ == "__main__":
    main()
