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
    # local view centered on player: "P" player, "0" free ground, "M<h>" mountain of height h,
    # "R" river, "V" vision pickup, "W" teleporter, "X" outside the map (see terrain.py).
    # The view is 3x3 at first and becomes 5x5 once the bot has stepped on a "V" cell.
    position: Tuple[
        int, int
    ]  # current relative (row, column) from start; starts at (0, 0)
    view_position: Tuple[
        int, int
    ]  # current (row, column) inside `view` (always the center)
    target: Tuple[int, int]  # relative (row, column) of the target from start
    step: int  # number of moves made so far
    prev_positions: List[Tuple[int, int]] = field(default_factory=list)
    known_map: Dict[Tuple[int, int], str] = field(default_factory=dict)
    # known_map: relative position -> "0" (free), "M<h>" (mountain), "R" (river), "V", "W",
    # "X" (outside the map). Grows every step as the local view is merged in.
    # After a teleport the bot still knows its true relative position, so the map stays valid.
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
    # "exit_view" | "reached_target" | "max_steps" | "hit_edge" | "hit_river" | "too_steep"
    # | "stuck" (a teleport left the bot where neither the treasure nor another teleporter is reachable)
    all_scores: List[List[float]] = field(
        default_factory=list
    )  # scores returned by the bot at each step
    teleports: int = 0  # how many times the bot stepped on a "W" teleporter
    vision_picked: bool = (
        False  # True once the bot stepped on a "V" cell (view became 5x5)
    )
    trail: List[Tuple[int, int]] = field(default_factory=list)
    # board episodes only: every absolute (row, column) the bot stood on, in order, teleport landings included
