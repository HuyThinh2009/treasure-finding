"""Terrain model shared by the sample generator, the evaluation harness and the bots.

Every map cell is a short string token:

    "0"      free ground, height 0
    "1"      wall           (never walkable)
    "R"      river          (never walkable - the bot cannot swim)
    "M<h>"   mountain of height h, 1 <= h <= max_height   ("M1", "M2", "M3", ...)
    "P"      player / start (ground, height 0)
    "T"      target         (ground, height 0)
    "?"      unknown        (only used inside `known_map`)

Movement rule
-------------
The bot moves one cell up / right / down / left. A move from a cell of height
`a` to a cell of height `b` is legal only when

    |b - a| <= 1

Free ground has height 0, so the bot can step from the ground onto an "M1"
mountain, from "M1" onto "M2", and so on - but it can NOT jump from the ground
onto "M2" or from "M3" down onto the ground. Walls and rivers can never be
entered. The rule is symmetric (a -> b is legal exactly when b -> a is), which
is what lets the planners treat the map as an ordinary undirected graph.
"""

from functools import lru_cache
from typing import Optional

FREE = "0"
WALL = "1"
RIVER = "R"
UNKNOWN = "?"
PLAYER = "P"
TARGET = "T"
MOUNTAIN = "M"

MAX_STEP = 1  # largest allowed |height difference| between two neighbouring cells

# Why a move was refused (also used as `Episode.stop_reason` by the harness).
HIT_WALL = "hit_wall"
HIT_RIVER = "hit_river"
TOO_STEEP = "too_steep"


def mountain(height: int) -> str:
    """Token for a mountain cell of the given height (>= 1)."""
    if height < 1:
        raise ValueError(f"mountain height must be >= 1, got {height}")
    return f"{MOUNTAIN}{height}"


def is_mountain(cell: str) -> bool:
    return len(cell) > 1 and cell[0] == MOUNTAIN and cell[1:].isdigit() and int(cell[1:]) >= 1


@lru_cache(maxsize=None)
def is_valid_cell(cell: str) -> bool:
    """True for every token this module knows how to interpret."""
    return cell in (FREE, WALL, RIVER, UNKNOWN, PLAYER, TARGET) or is_mountain(cell)


@lru_cache(maxsize=None)
def cell_height(cell: str) -> Optional[int]:
    """Height of a walkable cell, or None for walls, rivers and unknown cells."""
    if cell == FREE or cell == PLAYER or cell == TARGET:
        return 0
    if is_mountain(cell):
        return int(cell[1:])
    return None


def is_walkable(cell: str) -> bool:
    return cell_height(cell) is not None


def height_ok(from_height: int, to_height: Optional[int]) -> bool:
    """The core rule: the target cell is walkable and |to - from| <= 1."""
    return to_height is not None and abs(to_height - from_height) <= MAX_STEP


def can_step(from_cell: str, to_cell: str) -> bool:
    """Convenience wrapper of `height_ok` that works on tokens."""
    h = cell_height(from_cell)
    return h is not None and height_ok(h, cell_height(to_cell))


def blocked_reason(from_height: int, to_cell: str) -> Optional[str]:
    """None if moving onto `to_cell` is legal, otherwise HIT_WALL / HIT_RIVER / TOO_STEEP."""
    to_height = cell_height(to_cell)
    if to_height is None:
        return HIT_RIVER if to_cell == RIVER else HIT_WALL
    if abs(to_height - from_height) > MAX_STEP:
        return TOO_STEEP
    return None


def max_height_of(board) -> int:
    """Highest mountain on a board / view (0 when there are no mountains)."""
    best = 0
    for row in board:
        for cell in row:
            h = cell_height(cell)
            if h is not None and h > best:
                best = h
    return best
