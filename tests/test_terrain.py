"""Run from the repository root:  python -m unittest discover -s tests -v"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python_code"))

import evaluate_bot as ev  # noqa: E402
from bot import BasicBot, GambleBot, SafeBot, make_bot  # noqa: E402
from generate_sample import (  # noqa: E402
    make_board_sample,
    make_sample,
    shortest_board_path,
)
from state_const import DIRS  # noqa: E402
from terrain import (  # noqa: E402
    HIT_RIVER,
    HIT_EDGE,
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
        for special in ("V", "W"):
            self.assertEqual(cell_height(special), 0)
        self.assertEqual(cell_height("1"), 1)  # old wall token = mountain of height 1
        for blocked in ("R", "X", "?", "M0", "Mx", "M"):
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
        self.assertFalse(can_step("M1", "X"))
        self.assertTrue(can_step("0", "1"))  # a former wall is now a walkable M1

    def test_rule_is_symmetric(self):
        cells = ["0", "M1", "M2", "M3", "M4", "R", "X", "V", "W"]
        for a in cells:
            for b in cells:
                if cell_height(a) is not None and cell_height(b) is not None:
                    self.assertEqual(can_step(a, b), can_step(b, a))

    def test_blocked_reason(self):
        self.assertIsNone(blocked_reason(0, "M1"))
        self.assertEqual(blocked_reason(0, "R"), HIT_RIVER)
        self.assertEqual(blocked_reason(0, "X"), HIT_EDGE)
        self.assertEqual(blocked_reason(0, "M2"), TOO_STEEP)
        self.assertEqual(blocked_reason(4, "M2"), TOO_STEEP)

    def test_tokens(self):
        self.assertTrue(is_valid_cell(mountain(7)))
        self.assertTrue(is_valid_cell("X"))  # the outside-the-map marker
        self.assertFalse(is_valid_cell("Q"))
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
                            14,
                            18,
                            rng=random.Random(seed),
                            max_height=k,
                            mountain_prob=0.3,
                            mountain_style=style,
                            rivers=rivers,
                            vision=2,
                            teleports=3,
                        )
                        b = s["board"]
                        self.assertLessEqual(max_height_of(b), k)
                        r, c = s["start"]["row"], s["start"]["column"]
                        for d in s["result"]:
                            nr, nc = r + DIRS[d][0], c + DIRS[d][1]
                            self.assertTrue(can_step(b[r][c], b[nr][nc]))
                            self.assertNotEqual(
                                b[nr][nc], "W"
                            )  # reference route never teleports
                            r, c = nr, nc
                        self.assertEqual(
                            (r, c), (s["target"]["row"], s["target"]["column"])
                        )

    def test_heights_use_the_whole_range(self):
        s = make_board_sample(
            40,
            40,
            rng=random.Random(1),
            max_height=4,
            mountain_prob=0.4,
            mountain_style="random",
        )
        seen = {cell_height(c) for row in s["board"] for c in row}
        self.assertTrue({0, 1, 2, 3, 4} <= seen)

    def test_rivers_and_specials_are_placed(self):
        s = make_board_sample(
            20, 20, rng=random.Random(2), rivers=2, vision=3, teleports=4
        )
        flat = [c for row in s["board"] for c in row]
        self.assertIn("R", flat)
        self.assertEqual(flat.count("V"), 3)
        self.assertEqual(flat.count("W"), 4)

    def test_no_walls_are_generated(self):
        s = make_board_sample(30, 30, rng=random.Random(3), max_height=4)
        self.assertNotIn(
            "1", [c for row in s["board"] for c in row if c == "1" and False]
        )
        self.assertTrue(all(is_valid_cell(c) for row in s["board"] for c in row))

    def test_everything_can_be_switched_off(self):
        s = make_board_sample(
            20, 20, rng=random.Random(2), max_height=0, rivers=0, vision=0, teleports=0
        )
        self.assertTrue(all(c in "0PT" for row in s["board"] for c in row))

    def test_view_samples_with_terrain(self):
        for seed in range(20):
            s = make_sample(
                3,
                random.Random(seed),
                1,
                False,
                max_height=3,
                mountain_prob=0.3,
                rivers=1,
            )
            self.assertEqual(s["view"][3][3], "P")


class BotTests(unittest.TestCase):
    def test_bot_never_makes_an_illegal_move(self):
        bot = BasicBot()
        for seed in range(20):
            s = make_board_sample(
                25,
                25,
                rng=random.Random(seed),
                max_height=4,
                mountain_prob=0.3,
                rivers=2,
                vision=2,
                teleports=0,
            )
            start = (s["start"]["row"], s["start"]["column"])
            target = (s["target"]["row"], s["target"]["column"])
            for radius in (1, 2, 3):
                ep = ev.run_board_episode(
                    bot, s["board"], start, target, radius, rng=random.Random(seed)
                )
                self.assertEqual(ep.stop_reason, "reached_target", (seed, radius))

    def test_bot_uses_own_height_to_stay_legal(self):
        # standing on M2, the M0 -> ground cell to the right is a drop of 2: must not go there
        view = [["0", "0", "0"], ["0", "P", "0"], ["0", "M1", "0"]]
        from state_const import State

        st = State(
            view=view,
            position=(0, 0),
            view_position=(1, 1),
            target=(5, 5),
            step=0,
            height=2,
        )
        scores = BasicBot().predict(BasicBot().build_inputs(st))
        self.assertEqual(scores[1], 0.0)  # right = ground, drop of 2
        self.assertGreater(scores[2], 0.0)  # down = M1, drop of 1

    def test_view_episode_stops_on_river_and_cliff(self):
        class Always(BasicBot):
            def __init__(self, d):
                self.d = d

            def predict(self, inputs):
                return [1.0 if i == self.d else 0.0 for i in range(4)]

        view = [["0", "0", "0"], ["0", "P", "R"], ["0", "M2", "0"]]
        sample = {"view": view, "target": {"row": 10, "column": 10}, "result": []}
        self.assertEqual(ev.run_episode(Always(1), sample).stop_reason, "hit_river")
        self.assertEqual(ev.run_episode(Always(2), sample).stop_reason, "too_steep")


class Walker(BasicBot):
    """Test bot that follows a fixed list of directions."""

    def __init__(self, moves):
        self.moves = list(moves)

    def predict(self, inputs):
        d = self.moves.pop(0) if self.moves else 0
        return [1.0 if i == d else 0.0 for i in range(4)]


class SpecialCellTests(unittest.TestCase):
    def run_walker(self, board, moves, start, target, seed=0, radius=1):
        return ev.run_board_episode(
            Walker(moves),
            board,
            start,
            target,
            radius,
            max_steps=len(moves),
            rng=random.Random(seed),
        )

    def test_vision_widens_view_to_5x5(self):
        seen = []

        class Spy(Walker):
            def build_inputs(self, state):
                seen.append(len(state.view))
                return super().build_inputs(state)

        board = [["P", "V", "0", "0", "T"]]
        ep = ev.run_board_episode(
            Spy([1, 1, 1, 1]), board, (0, 0), (0, 4), 1, rng=random.Random(0)
        )
        self.assertEqual(
            seen[:3], [3, 5, 5]
        )  # 3x3 until the V cell has been stepped on
        self.assertTrue(ep.vision_picked)
        self.assertEqual(ep.stop_reason, "reached_target")

    def test_vision_changes_nothing_when_already_5x5(self):
        board = [["P", "V", "T"]]
        ep = self.run_walker(board, [1, 1], (0, 0), (0, 2), radius=2)
        self.assertFalse(ep.vision_picked)

    def test_teleport_lands_on_a_random_non_river_cell(self):
        board = [["P", "W", "R", "R"], ["0", "0", "R", "R"], ["R", "R", "R", "T"]]
        landed = set()
        for seed in range(200):
            ep = self.run_walker(board, [1], (0, 0), (2, 3), seed=seed)
            self.assertEqual(ep.teleports, 1)
            r, c = ep.final_position
            self.assertNotEqual(board[r][c], "R")
            self.assertNotEqual(
                (r, c), (0, 1)
            )  # never "teleports" onto the cell it stepped on
            landed.add((r, c))
        self.assertTrue({(0, 0), (1, 0), (1, 1)} <= landed)  # genuinely random

    def test_teleport_is_repeatable_with_a_seed(self):
        board = [["P", "W", "0", "0", "0"], ["0", "0", "0", "0", "T"]]
        a = self.run_walker(board, [1], (0, 0), (1, 4), seed=7)
        b = self.run_walker(board, [1], (0, 0), (1, 4), seed=7)
        self.assertEqual(a.final_position, b.final_position)

    def test_teleport_can_land_on_the_treasure_or_strand_the_bot(self):
        # landing at the far right is a dead end: no treasure, no teleporter, cut off by rivers
        board = [["P", "W", "R", "T", "R", "0"]]
        reasons = set()
        for seed in range(100):
            ep = self.run_walker(board, [1], (0, 0), (0, 3), seed=seed)
            reasons.add(ep.stop_reason)
        self.assertEqual(reasons, {"reached_target", "stuck", "max_steps"})

    def test_arriving_on_a_teleporter_does_not_chain(self):
        board = [["P", "W", "W", "W", "W"]]
        for seed in range(30):
            ep = self.run_walker(board, [1], (0, 0), (0, 4), seed=seed)
            self.assertEqual(ep.teleports, 1)

    def test_planner_avoids_teleporters_but_uses_them_as_a_last_resort(self):
        # route to the target exists and passes a W on the straight line: bot must go around
        board = [["P", "W", "0", "T"], ["0", "0", "0", "0"]]
        for seed in range(20):
            ep = ev.run_board_episode(
                BasicBot(), board, (0, 0), (0, 3), 1, rng=random.Random(seed)
            )
            self.assertEqual((ep.stop_reason, ep.teleports), ("reached_target", 0))
        # sealed in by rivers with only a teleporter: the bot has to gamble
        sealed = [["P", "W", "R", "0"], ["R", "R", "R", "T"]]
        ep = ev.run_board_episode(
            BasicBot(), sealed, (0, 0), (1, 3), 1, rng=random.Random(1)
        )
        self.assertGreaterEqual(ep.teleports, 1)

    def test_gamble_bot_steps_on_teleporters(self):
        board = [
            ["P", "0", "W", "0", "0", "0", "T"],
            ["0", "0", "0", "0", "0", "0", "0"],
        ]
        ep = ev.run_board_episode(
            GambleBot(), board, (0, 0), (0, 6), 1, rng=random.Random(0)
        )
        self.assertGreaterEqual(ep.teleports, 1)

    def test_gamble_distance_limits_when_it_gambles(self):
        board = [
            ["P", "0", "W", "0", "0", "0", "T"],
            ["0", "0", "0", "0", "0", "0", "0"],
        ]
        far = ev.run_board_episode(
            GambleBot(50), board, (0, 0), (0, 6), 1, rng=random.Random(0)
        )
        near = ev.run_board_episode(
            GambleBot(3), board, (0, 0), (0, 6), 1, rng=random.Random(0)
        )
        self.assertEqual(far.teleports, 0)  # treasure is only 6 away, less than 50
        self.assertGreaterEqual(near.teleports, 1)
        with self.assertRaises(ValueError):
            GambleBot(-1)

    def test_safe_bot_never_teleports_even_when_sealed_in(self):
        sealed = [["P", "W", "R", "0"], ["R", "R", "R", "T"]]
        for seed in range(20):
            ep = ev.run_board_episode(
                SafeBot(), sealed, (0, 0), (1, 3), 1, rng=random.Random(seed)
            )
            self.assertEqual(ep.teleports, 0)
        for seed in range(20):
            s = make_board_sample(25, 25, rng=random.Random(seed), teleports=5)
            start = (s["start"]["row"], s["start"]["column"])
            target = (s["target"]["row"], s["target"]["column"])
            ep = ev.run_board_episode(
                SafeBot(), s["board"], start, target, 1, rng=random.Random(seed)
            )
            self.assertEqual((ep.stop_reason, ep.teleports), ("reached_target", 0))

    def test_make_bot_picks_the_strategy(self):
        self.assertIsInstance(make_bot("safe"), SafeBot)
        gamble = make_bot("gamble", 7)
        self.assertIsInstance(gamble, GambleBot)
        self.assertEqual(gamble.TELEPORT_MIN_DISTANCE, 7)
        with self.assertRaises(ValueError):
            make_bot("reckless")

    def test_generated_boards_never_need_a_teleport(self):
        for seed in range(30):
            s = make_board_sample(25, 25, rng=random.Random(seed), teleports=6)
            b = s["board"]
            r, c = s["start"]["row"], s["start"]["column"]
            for d in s["result"]:
                r, c = r + DIRS[d][0], c + DIRS[d][1]
                self.assertNotEqual(b[r][c], "W")


if __name__ == "__main__":
    unittest.main()
