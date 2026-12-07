import heapq
from abc import ABC, abstractmethod
from collections import deque
from typing import Any, Sequence

from state_const import DIRS, State
from terrain import (
    OUTSIDE,
    TELEPORT,
    UNKNOWN,
    VISION,
    VISION_RADIUS,
    cell_height,
    height_ok,
)


class Bot(ABC):
    @abstractmethod
    def build_inputs(self, state: State) -> Sequence[Any]:
        """Transform the raw data into model parameters, one item per direction.

        Must return exactly 4 items, in the order: up, right, down, left.
        """

    @abstractmethod
    def predict(self, inputs: Sequence[Any]) -> Sequence[float]:
        """Apply your model to the 4 items returned by build_inputs().

        Must return exactly 4 scores (higher = better), same order as the inputs.
        """

    @abstractmethod
    def accuracy(
        self, result, path, all_scores, is_end_the_same_cell, stop_reason="exit_view"
    ):
        pass

    def training(self, evaluate_fn, steps=5):
        pass


class BasicBot(Bot):
    """Greedy bot with terrain-aware planning and safe scoring.

    Terrain: rivers and the map edge can never be entered, and a move is only legal
    when |next_height - cur_height| <= 1 (see terrain.py). The bot reads its own
    height from `state.height` and every other cell's height from the view / `known_map`.

    Special cells: "V" widens the view to 5x5, so the bot grabs one when it is close
    (VISION_DETOUR). "W" teleports to a random place - a gamble - so the planner never
    walks over one, and the bot only steps on one as a last resort, when it has no route
    to the target and nothing left to explore (USE_TELEPORTS).
    """

    # ARGS = [1, 0.7, 0.01, 0.03, 0.38]
    ARGS = [1, 0.98, 0.01, 0.01, 0.01]
    # weights: [blocked_flag, known_map_plan, bfs_free_view, direction_priority, revisit_penalty]

    # False: always head for the most promising spot, even through unexplored cells
    #        (stops searching at the first best frontier: 3-6x faster, ~1% longer paths).
    # True : if the known map already contains a legal route to the target, walk it
    #        (the original behaviour - never trades a sure route for a guess).
    PREFER_KNOWN_ROUTE = False

    VISION_DETOUR = (
        8  # walk at most this many steps out of the way for a "V" cell (0 = never)
    )
    USE_TELEPORTS = True  # gamble on a "W" cell when there is no other way forward
    TELEPORT_FIRST = False  # True: head for the nearest known "W" first (see GambleBot)
    TELEPORT_MIN_DISTANCE = 0  # ... but only while the target is at least this far away

    def build_inputs(self, state):
        size = len(state.view)
        vr, vc = state.view_position
        cur_h = state.height
        old_dist = self._calculate_dist(state.position, state.target)

        # Plan on the accumulated known_map -> best direction index (-1 if unknown)
        best_known_dir = -1
        if self.TELEPORT_FIRST and old_dist >= self.TELEPORT_MIN_DISTANCE:
            found = self._nearest_token_dir(state, TELEPORT)
            if found:
                best_known_dir = found[0]
        if best_known_dir < 0:
            best_known_dir = self._vision_detour_dir(state)
        if best_known_dir < 0:
            best_known_dir = self._known_map_plan_dir(state)
        if best_known_dir < 0 and self.USE_TELEPORTS:
            # Stuck: no route, nothing left to explore -> gamble on the nearest teleporter
            found = self._nearest_token_dir(state, TELEPORT)
            if found:
                best_known_dir = found[0]

        # BFS reachability in local view (shared across 4 directions)
        reachable = self._bfs_reachable(state.view, vr, vc, cur_h)

        inputs = []
        for d_idx, (dr, dc) in enumerate(DIRS):
            nr, nc = vr + dr, vc + dc
            # blocked = outside the view, river, a climb/drop of more than 1, or a
            # teleporter we are not deliberately walking to
            cell = (
                state.view[nr][nc] if (0 <= nr < size and 0 <= nc < size) else OUTSIDE
            )
            is_blocked = not height_ok(cur_h, cell_height(cell)) or (
                cell == TELEPORT and best_known_dir != d_idx
            )
            next_pos = (state.position[0] + dr, state.position[1] + dc)

            # known_map plan score: 1 if this direction starts the plan, else dist_gain fallback
            if best_known_dir == d_idx:
                known_score = 1.0
            elif best_known_dir >= 0:
                known_score = 0.0
            else:
                # No known_map plan yet — fall back to Manhattan distance gain
                new_dist = self._calculate_dist(next_pos, state.target)
                known_score = (old_dist - new_dist) / max(1, old_dist)

            # BFS-reachable fraction in the forward half of the local view
            bfs_free = self._bfs_half_free(reachable, size, vr, vc, dr, dc)

            # Slight static direction preference (up > right > down > left)
            dir_prio = (4 - (d_idx + 1)) / 4

            # Revisit penalty: exponential decay — escapes loops in ~2-3 steps
            revisit_count = state.prev_positions.count(next_pos)
            revisit_score = 0.5**revisit_count

            inputs.append(
                [int(is_blocked), known_score, bfs_free, dir_prio, revisit_score]
            )
        return inputs

    # ------------------------------------------------------------------
    def _calculate_dist(self, position, target):
        return abs(position[0] - target[0]) + abs(position[1] - target[1])

    def _known_map_plan_dir(self, state):
        """A* on known_map toward the target, or toward the best unexplored frontier (f = g + h).

        Only legal moves are expanded: the next cell must not be a river / outside the
        map and its height may differ from the current cell by at most 1. Teleporters
        are never walked over. A "frontier" is a
        known, reachable cell that still has an unknown neighbour. Returns the first
        direction of the chosen route, or -1 if there is none.
        """
        pos = state.position
        target = state.target
        known = state.known_map
        if not known or pos == target:
            return -1

        h0 = self._calculate_dist(pos, target)
        heights = {pos: state.height}  # height of every cell reached so far
        steps = {pos: 0}
        prev = {pos: None}
        heap = [(h0, h0, 0, pos)]  # (f = g + h, h, g, cell)
        goal = None
        frontier = None  # best frontier cell seen so far
        frontier_key = None

        while heap:
            f, h, g, cur = heapq.heappop(heap)
            if g > steps[cur]:
                continue  # stale heap entry
            if cur == target:
                goal = cur
                break

            cur_h = heights[cur]
            has_unknown = False
            for dr, dc in DIRS:
                nb = (cur[0] + dr, cur[1] + dc)
                cell = known.get(nb)
                if cell is None or cell == UNKNOWN:
                    has_unknown = True
                    continue
                if cell == TELEPORT:
                    continue  # a random jump - not part of a plan
                nb_h = cell_height(cell)
                if not height_ok(cur_h, nb_h):
                    continue  # river, outside the map, or too steep
                ng = g + 1
                if ng < steps.get(nb, ng + 1):
                    steps[nb] = ng
                    heights[nb] = nb_h
                    prev[nb] = cur
                    nh = self._calculate_dist(nb, target)
                    heapq.heappush(heap, (ng + nh, nh, ng, nb))

            if has_unknown and cur != pos:
                key = (f, h)
                if not self.PREFER_KNOWN_ROUTE:
                    goal = cur  # A* pops in f order, so this is the best frontier
                    break
                if frontier_key is None or key < frontier_key:
                    frontier, frontier_key = cur, key

        if goal is None:
            goal = frontier
        if goal is None:
            return -1

        cur = goal
        while prev[cur] != pos:
            cur = prev[cur]

        step_dr, step_dc = cur[0] - pos[0], cur[1] - pos[1]
        for d_idx, (dr, dc) in enumerate(DIRS):
            if dr == step_dr and dc == step_dc:
                return d_idx
        return -1

    def _nearest_token_dir(self, state, token, max_steps=None):
        """(first direction, steps) to the nearest known cell equal to `token`, or None.

        Breadth-first over known cells with legal moves only; other teleporters are
        never walked across. `max_steps` limits how far away the cell may be.
        """
        pos = state.position
        known = state.known_map
        first = {pos: None}
        queue = deque([(pos, state.height, 0)])
        while queue:
            cur, cur_h, dist = queue.popleft()
            if max_steps is not None and dist >= max_steps:
                continue
            for d_idx, (dr, dc) in enumerate(DIRS):
                nb = (cur[0] + dr, cur[1] + dc)
                if nb in first:
                    continue
                cell = known.get(nb)
                if cell is None or cell == UNKNOWN:
                    continue
                nb_h = cell_height(cell)
                if not height_ok(cur_h, nb_h):
                    continue
                first_dir = d_idx if cur == pos else first[cur]
                if cell == token:
                    return first_dir, dist + 1
                if cell == TELEPORT:
                    continue
                first[nb] = first_dir
                queue.append((nb, nb_h, dist + 1))
        return None

    def _vision_detour_dir(self, state):
        """Direction toward a nearby "V" cell while the view is still smaller than 5x5, else -1."""
        if self.VISION_DETOUR <= 0 or len(state.view) >= 2 * VISION_RADIUS + 1:
            return -1
        remaining = abs(state.position[0] - state.target[0]) + abs(
            state.position[1] - state.target[1]
        )
        found = self._nearest_token_dir(
            state, VISION, min(self.VISION_DETOUR, remaining // 2)
        )
        return found[0] if found else -1

    def _bfs_reachable(self, view, start_r, start_c, start_h=0):
        """Return set of (r, c) reachable from (start_r, start_c) in view with legal moves.

        `start_h` is the height of the player's own cell (the view only shows "P" there).
        """
        size = len(view)
        visited = {(start_r, start_c)}
        height = {(start_r, start_c): start_h}
        queue = [(start_r, start_c)]
        for r, c in queue:
            for dr, dc in DIRS:
                nr, nc = r + dr, c + dc
                if 0 <= nr < size and 0 <= nc < size and (nr, nc) not in visited:
                    nh = None if view[nr][nc] == TELEPORT else cell_height(view[nr][nc])
                    if height_ok(height[(r, c)], nh):
                        visited.add((nr, nc))
                        height[(nr, nc)] = nh
                        queue.append((nr, nc))
        return visited

    def _bfs_half_free(self, reachable, size, vr, vc, dr, dc):
        """Fraction of cells in the forward half of the local view that are BFS-reachable."""
        total = 0
        count = 0
        for r in range(size):
            for c in range(size):
                if dr < 0 and r >= vr:
                    continue
                if dr > 0 and r <= vr:
                    continue
                if dc < 0 and c >= vc:
                    continue
                if dc > 0 and c <= vc:
                    continue
                total += 1
                if (r, c) in reachable:
                    count += 1
        return count / max(1, total)

    def _values(self, input):
        return [arg * input[index] for index, arg in enumerate(self.ARGS)]

    def predict(self, inputs):
        results = []
        for inp in inputs:
            if (
                inp[0] >= 1
            ):  # blocked (river / outside / too steep / teleporter) — never pick this
                results.append(0.0)
                continue
            values = self._values(inp)
            # values[0] is the blocked weight (unused here since blocked moves are already filtered)
            score = values[1] + values[2] + values[3] + values[4]
            results.append(max(1e-9, score))
        return results

    def accuracy(
        self, result, path, all_scores, is_end_the_same_cell, stop_reason="exit_view"
    ):
        # right_move = the moves left after cutting out every loop (in order)
        here = (0, 0)
        trail = [
            here
        ]  # cells of the loop-free route; trail[k] = cell after k remaining moves
        cell_index = {here: 0}
        right_move = []
        right_move_index = []  # step number of each remaining move (to find its scores)
        for i, move in enumerate(path):
            here = (here[0] + DIRS[move][0], here[1] + DIRS[move][1])
            if (
                here in cell_index
            ):  # back on a cell we already stood on: cut the loop out
                keep = cell_index[here]
                for cell in trail[keep + 1 :]:
                    del cell_index[cell]
                del trail[keep + 1 :]
                del right_move[keep:]
                del right_move_index[keep:]
            else:
                cell_index[here] = len(trail)
                trail.append(here)
                right_move.append(move)
                right_move_index.append(i)
        redundant_move = len(path) - len(right_move)

        total_score = len(result) -  redundant_move * 10 / len(result)

        for k in range(max(len(right_move), len(result))):
            if k >= len(right_move) or k >= len(result):
                total_score -= 10 / len(result)
                continue
            scores = all_scores[right_move_index[k]]
            chosen = right_move[k]
            total_diff = 0
            for j in range(4):
                score = min(1, max(0, scores[j]))
                if j == chosen:
                    total_diff += abs(1 - score)
                else:
                    total_diff += abs(0 - score)
            total_score -= total_diff / 8

        total_score = max(0, total_score)
        penalty = 0
        if stop_reason not in ("exit_view", "reached_target"):
            penalty += total_score / 2
        return (total_score - penalty) * 100 / len(result)

    def training(self, evaluate_fn, steps=100, rounds=3):
        best_args = list(self.ARGS)
        best_score = evaluate_fn(self)
        values = [i / steps for i in range(1, steps + 1)]

        for _ in range(rounds):
            improved = False
            for idx in range(1, 5):  # tune a, b, c, d one at a time
                for val in values:
                    candidate = list(best_args)
                    candidate[idx] = val
                    self.ARGS = candidate
                    score = evaluate_fn(self)
                    if score > best_score:
                        best_score = score
                        best_args = candidate
                        improved = True
            if not improved:
                break

        self.ARGS = best_args
        return best_args


class SafeBot(BasicBot):
    """Plays it safe: never steps on a teleporter, so the run is not left to luck.

    Teleports are random (see terrain.py), so avoiding them means the bot can never
    end up in a pocket it can't leave. Generated boards are always solvable without
    teleporting, so this bot is not hurt by skipping them.
    """

    USE_TELEPORTS = False
    TELEPORT_FIRST = False


class GambleBot(BasicBot):
    """Gambles: runs for the nearest teleporter it knows about.

    Teleports land on a random non-river cell, so this bot sometimes ends up next to
    the treasure and sometimes in a pocket it can never leave ("stuck").

    gamble_distance: only gamble while the treasure is at least this many cells away
        (Manhattan distance). 0 (default) = gamble as soon as a teleporter is known.
    """

    TELEPORT_FIRST = True

    def __init__(self, gamble_distance=0):
        if gamble_distance < 0:
            raise ValueError("gamble_distance must be >= 0")
        self.TELEPORT_MIN_DISTANCE = gamble_distance


GamblerBot = GambleBot  # old name

STRATEGIES = {"safe": SafeBot, "gamble": GambleBot}


def make_bot(strategy="safe", gamble_distance=0):
    """Build the built-in bot for `strategy` ("safe" or "gamble")."""
    if strategy == "gamble":
        return GambleBot(gamble_distance)
    if strategy == "safe":
        return SafeBot()
    raise ValueError(f"strategy must be one of {sorted(STRATEGIES)}, got {strategy!r}")
