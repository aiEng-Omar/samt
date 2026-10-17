"""The board: the first ten players, ranked; equal scores share a rank."""

from app import scores


def render():
    rows = []
    rank, previous = 0, None
    for place, (player, score) in enumerate(scores.standings()[:10], start=1):
        if score != previous:
            rank, previous = place, score
        rows.append(f"{rank:>2}. {player:<16}{score:>8}")
    return "\n".join(rows)
