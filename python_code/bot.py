from abc import ABC, abstractmethod
from collections import deque
from typing import Any, Sequence

from state_const import DIRS, State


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
    def accuracy(self, result, path, all_scores, is_end_the_same_cell, stop_reason="exit_view"):
        pass

    def training(self, evaluate_fn, steps=5):
        pass


class BasicBot(Bot):
    """Greedy bot with BFS-based reachability and wall-safe scoring."""

    ARGS = [1, 0.7, 0.01, 0.03, 0.38]
    # weights: [wall_flag, known_map_bfs, bfs_free_view, direction_priority, revisit_penalty]

    def build_inputs(self, state):
        size = len(state.view)
        vr, vc = state.view_position
        old_dist = self._calculate_dist(state.position, state.target)

        # BFS on accumulated known_map → best direction index (-1 if unknown)
        best_known_dir = self._known_map_bfs_dir(state)

        # BFS reachability in local view (shared across 4 directions)
        reachable = self._bfs_reachable(state.view, vr, vc)

        inputs = []
        for d_idx, (dr, dc) in enumerate(DIRS):
            nr, nc = vr + dr, vc + dc
            is_wall = not (0 <= nr < size and 0 <= nc < size) or state.view[nr][nc] == "1"
            next_pos = (state.position[0] + dr, state.position[1] + dc)

            # known_map BFS score: 1 if this direction is on the BFS path, else dist_gain fallback
            if best_known_dir == d_idx:
                known_score = 1.0
            elif best_known_dir >= 0:
                known_score = 0.0
            else:
                # No known_map path yet — fall back to Manhattan distance gain
                new_dist = self._calculate_dist(next_pos, state.target)
                known_score = (old_dist - new_dist) / max(1, old_dist)

            # BFS-reachable fraction in the forward half of the local view
            bfs_free = self._bfs_half_free(reachable, size, vr, vc, dr, dc)

            # Slight static direction preference (up > right > down > left)
            dir_prio = (4 - (d_idx + 1)) / 4

            # Revisit penalty: exponential decay — escapes loops in ~2-3 steps
            revisit_count = sum(1 for p in state.prev_positions if p == next_pos)
            revisit_score = 0.5 ** revisit_count

            inputs.append([int(is_wall), known_score, bfs_free, dir_prio, revisit_score])
        return inputs

    # ------------------------------------------------------------------
    def _calculate_dist(self, position, target):
        return abs(position[0] - target[0]) + abs(position[1] - target[1])

    def _known_map_bfs_dir(self, state):
        """BFS on known_map toward target, or best unexplored frontier (f = g + h)."""
        pos = state.position
        target = state.target
        known = state.known_map
        if not known:
            return -1

        prev = {pos: None}
        steps = {pos: 0}
        queue = deque([pos])
        best_goal = None
        best_key = None

        while queue:
            cur = queue.popleft()
            if cur == target:
                best_goal = cur
                break

            has_unknown = False
            for dr, dc in DIRS:
                nb = (cur[0] + dr, cur[1] + dc)
                cell = known.get(nb)
                if cell is None or cell == "?":
                    has_unknown = True
                    continue
                if cell == "1" or nb in prev:
                    continue
                prev[nb] = cur
                steps[nb] = steps[cur] + 1
                queue.append(nb)

            if has_unknown and cur != pos:
                h = self._calculate_dist(cur, target)
                key = (steps[cur] + h, h)
                if best_key is None or key < best_key:
                    best_key = key
                    best_goal = cur

        if best_goal is None or best_goal not in prev:
            return -1

        cur = best_goal
        while prev[cur] != pos:
            if prev[cur] is None:
                return -1
            cur = prev[cur]

        step_dr, step_dc = cur[0] - pos[0], cur[1] - pos[1]
        for d_idx, (dr, dc) in enumerate(DIRS):
            if dr == step_dr and dc == step_dc:
                return d_idx
        return -1

    def _bfs_reachable(self, view, start_r, start_c):
        """Return set of (r, c) reachable from (start_r, start_c) in view (not through walls)."""
        size = len(view)
        visited = {(start_r, start_c)}
        queue = [(start_r, start_c)]
        for r, c in queue:
            for dr, dc in DIRS:
                nr, nc = r + dr, c + dc
                if (
                    0 <= nr < size and 0 <= nc < size
                    and (nr, nc) not in visited
                    and view[nr][nc] != "1"
                ):
                    visited.add((nr, nc))
                    queue.append((nr, nc))
        return visited

    def _bfs_half_free(self, reachable, size, vr, vc, dr, dc):
        """Fraction of cells in the forward half of the local view that are BFS-reachable."""
        total = 0
        count = 0
        for r in range(size):
            for c in range(size):
                if dr < 0 and r >= vr: continue
                if dr > 0 and r <= vr: continue
                if dc < 0 and c >= vc: continue
                if dc > 0 and c <= vc: continue
                total += 1
                if (r, c) in reachable:
                    count += 1
        return count / max(1, total)

    def _values(self, input):
        return [arg * input[index] for index, arg in enumerate(self.ARGS)]

    def predict(self, inputs):
        results = []
        for inp in inputs:
            if inp[0] >= 1:          # wall — never pick this
                results.append(0.0)
                continue
            values = self._values(inp)
            # values[0] is wall weight (unused here since walls already filtered)
            score = values[1] + values[2] + values[3] + values[4]
            results.append(max(1e-9, score))
        return results

    def accuracy(self, result, path, all_scores, is_end_the_same_cell, stop_reason="exit_view"):
        if stop_reason not in ("exit_view", "reached_target"):
            return -len(result)*20
        right_move = []
        right_move_index = []
        for i in range(len(path)):
            if right_move and right_move[0] == (path[i] + 2) % 4:
                right_move.pop(0)
                right_move_index.pop(0)
            else:
                right_move = [path[i]] + right_move
                right_move_index = [i] + right_move_index
        redundant_move = len(path) - len(right_move)

        total_score = len(result) - 0.3 * redundant_move
        for i in range(len(right_move_index)):
            total_diff = 0
            for j in range(4):
                if j == right_move[i]:
                    total_diff += abs(1 - all_scores[right_move_index[i]][j])
                else:
                    total_diff += all_scores[right_move_index[i]][j]
            total_score -= total_diff/4
        if right_move != result:
            total_score -= len(result)/4 
        if not is_end_the_same_cell:
            total_score -= len(result)
        return total_score 

    def training(self, evaluate_fn, steps=200, rounds=3):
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