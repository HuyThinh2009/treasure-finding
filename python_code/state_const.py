from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

DIRS = [(-1, 0), (0, 1), (1, 0), (0, -1)]  # 0 up, 1 right, 2 down, 3 left
START = (0, 0)  # the player always starts at absolute (0, 0)


# --------------------------------------------------------------------------- #
# What the bot sees
# --------------------------------------------------------------------------- #
@dataclass
class State:
    view: List[List[str]]
    # local view centered on player: "P" player, "1" wall, "R" river, "0" free ground,
    # "M<h>" mountain of height h (see terrain.py), "?" unknown
    position: Tuple[int, int]  # current relative (row, column) from start; starts at (0, 0)
    view_position: Tuple[
        int, int
    ]  # current (row, column) inside `view` (always the center)
    target: Tuple[int, int]  # relative (row, column) of the target from start
    step: int  # number of moves made so far
    prev_positions: List[Tuple[int, int]] = field(default_factory=list)
    known_map: Dict[Tuple[int, int], str] = field(default_factory=dict)
    # known_map: relative position -> "0" (free), "1" (wall), "R" (river),
    # "M<h>" (mountain), "?" (unknown). Grows every step as the local view is merged in.
    # The cell the player stands on keeps its real terrain token (never "P").
    height: int = 0
    # height of the cell the player is standing on (0 = ground). The view shows "P" in
    # the centre, so this is the only place the bot can read its own height from.
    # Legal move rule: |height of next cell - height| <= 1 (see terrain.can_step).


# --------------------------------------------------------------------------- #
# Harness
# --------------------------------------------------------------------------- #
@dataclass
class Episode:
    path: List[int]  # moves the bot made inside the view
    final_position: Tuple[int, int]
    stop_reason: str
    # "exit_view" | "reached_target" | "max_steps" | "hit_wall" | "hit_river" | "too_steep"
    all_scores: List[List[float]] = field(
        default_factory=list
    )  # scores returned by the bot at each step
