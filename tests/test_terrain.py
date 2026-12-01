"""Run from the repository root:  python -m unittest discover -s tests -v"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python_code"))

import evaluate_bot as ev  # noqa: E402
from bot import BasicBot  # noqa: E402
from generate_sample import (  # noqa: E402
    make_board_sample,
    make_sample,
    shortest_board_path,
)
from state_const import DIRS  # noqa: E402
from terrain import (  # noqa: E402
    HIT_RIVER,
    HIT_WALL,
    TOO_STEEP,
    blocked_reason,
    can_step,
    cell_height,
    is_valid_cell,
    max_height_of,
    mountain,
)


class RuleTests(unittest.TestCase):
    def test_heights(self):
        self.assertEqual(cell_height("0"), 0)
        self.assertEqual(cell_height("P"), 0)
        self.assertEqual(cell_height("T"), 0)
        self.assertEqual(cell_height("M1"), 1)
        self.assertEqual(cell_height("M12"), 12)
        for blocked in ("1", "R", "?", "M0", "Mx", "M"):
            self.assertIsNone(cell_height(blocked), blocked)

    def test_step_rule(self):
        self.assertTrue(can_step("0", "M1"))
        self.assertTrue(can_step("M1", "M2"))
        self.assertTrue(can_step("M3", "M2"))
        self.assertTrue(can_step("M2", "M2"))
        self.assertFalse(can_step("0", "M2"))  # climb of 2
        self.assertFalse(can_step("M3", "0"))  # drop of 3
        self.assertFalse(can_step("M1", "M3"))
        self.assertFalse(can_step("0", "R"))
        self.assertFalse(can_step("M1", "1"))

    def test_rule_is_symmetric(self):
        cells = ["0", "M1", "M2", "M3", "M4", "R", "1"]
        for a in cells:
            for b in cells:
                if cell_height(a) is not None and cell_height(b) is not None:
                    self.assertEqual(can_step(a, b), can_step(b, a))

    def test_blocked_reason(self):
        self.assertIsNone(blocked_reason(0, "M1"))
        self.assertEqual(blocked_reason(0, "R"), HIT_RIVER)
        self.assertEqual(blocked_reason(0, "1"), HIT_WALL)
        self.assertEqual(blocked_reason(0, "M2"), TOO_STEEP)
        self.assertEqual(blocked_reason(4, "M2"), TOO_STEEP)

    def test_tokens(self):
        self.assertTrue(is_valid_cell(mountain(7)))
        self.assertFalse(is_valid_cell("X"))
        with self.assertRaises(ValueError):
            mountain(0)


class PathTests(unittest.TestCase):
    def test_shortest_path_climbs_stairs_and_avoids_river(self):
        board = [
            ["P", "M1", "M2", "M1", "T"],
            ["0", "R", "R", "R", "0"],
        ]
        self.assertEqual(shortest_board_path(board, (0, 0), (0, 4)), [1, 1, 1, 1])

    def test_cliff_blocks_and_detour_is_used(self):
        board = [
            ["P", "M2", "T"],
            ["0", "0", "0"],
        ]
        self.assertEqual(shortest_board_path(board, (0, 0), (0, 2)), [2, 1, 1, 0])

    def test_unreachable_raises(self):
        board = [["P", "R", "T"]]
        with self.assertRaises(ValueError):
            shortest_board_path(board, (0, 0), (0, 2))


class GeneratorTests(unittest.TestCase):
    def test_boards_are_solvable_and_result_is_legal(self):
        for style in ("ridge", "random"):
            for k in (1, 2, 4):
                for rivers in (0, 2):
                    for seed in range(15):
                        s = make_board_sample(
                            14, 18, wall_prob=0.2, rng=random.Random(seed),
                            max_height=k, mountain_prob=0.3, mountain_style=style, rivers=rivers,
                        )
                        b = s["board"]
                        self.assertLessEqual(max_height_of(b), k)
                        r, c = s["start"]["row"], s["start"]["column"]
                        for d in s["result"]:
                            nr, nc = r + DIRS[d][0], c + DIRS[d][1]
                            self.assertTrue(can_step(b[r][c], b[nr][nc]))
                            r, c = nr, nc
                        self.assertEqual((r, c), (s["target"]["row"], s["target"]["column"]))

    def test_heights_use_the_whole_range(self):
        s = make_board_sample(40, 40, wall_prob=0.0, rng=random.Random(1),
                              max_height=4, mountain_prob=0.4, mountain_style="random")
        seen = {cell_height(c) for row in s["board"] for c in row}
        self.assertTrue({0, 1, 2, 3, 4} <= seen)

    def test_rivers_exist_and_no_terrain_by_default(self):
        s = make_board_sample(20, 20, wall_prob=0.0, rng=random.Random(2), rivers=2)
        self.assertTrue(any(c == "R" for row in s["board"] for c in row))
        plain = make_board_sample(20, 20, rng=random.Random(2))
        self.assertTrue(all(c in "01PT" for row in plain["board"] for c in row))

    def test_view_samples_with_terrain(self):
        for seed in range(20):
            s = make_sample(3, 0.1, random.Random(seed), 1, False,
                            max_height=3, mountain_prob=0.3, rivers=1)
            self.assertEqual(s["view"][3][3], "P")


class BotTests(unittest.TestCase):
    def test_bot_never_makes_an_illegal_move(self):
        bot = BasicBot()
        for seed in range(20):
            s = make_board_sample(25, 25, wall_prob=0.15, rng=random.Random(seed),
                                  max_height=4, mountain_prob=0.3, rivers=2)
            start = (s["start"]["row"], s["start"]["column"])
            target = (s["target"]["row"], s["target"]["column"])
            for radius in (1, 2, 3):
                ep = ev.run_board_episode(bot, s["board"], start, target, radius)
                self.assertEqual(ep.stop_reason, "reached_target", (seed, radius))

    def test_bot_uses_own_height_to_stay_legal(self):
        # standing on M2, the M0 -> ground cell to the right is a drop of 2: must not go there
        view = [["0", "0", "0"], ["0", "P", "0"], ["0", "M1", "0"]]
        from state_const import State
        st = State(view=view, position=(0, 0), view_position=(1, 1), target=(5, 5), step=0, height=2)
        scores = BasicBot().predict(BasicBot().build_inputs(st))
        self.assertEqual(scores[1], 0.0)  # right = ground, drop of 2
        self.assertGreater(scores[2], 0.0)  # down = M1, drop of 1

    def test_view_episode_stops_on_river_and_cliff(self):
        class Always(BasicBot):
            def __init__(self, d): self.d = d
            def predict(self, inputs): return [1.0 if i == self.d else 0.0 for i in range(4)]
        view = [["0", "0", "0"], ["0", "P", "R"], ["0", "M2", "0"]]
        sample = {"view": view, "target": {"row": 10, "column": 10}, "result": []}
        self.assertEqual(ev.run_episode(Always(1), sample).stop_reason, "hit_river")
        self.assertEqual(ev.run_episode(Always(2), sample).stop_reason, "too_steep")


if __name__ == "__main__":
    unittest.main()
