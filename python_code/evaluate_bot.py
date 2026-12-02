"""Evaluate a bot (your model) against sample JSON files.

For every sample the harness:
  1. reads the sample JSON (view, target, result)
  2. gives the bot the current player position, the view and the target
  3. asks the bot to build one input per direction          -> Bot.build_inputs()
  4. asks the bot to score the 4 directions                 -> Bot.predict()
  5. moves the player in the direction with the highest score
  6. repeats 3-5 until the player leaves the view (or can't move any further),
     then compares the path taken with "result" from the sample
  7. reports the accuracy over all samples

Directions (index in every list): 0 = up, 1 = right, 2 = down, 3 = left.

Terrain (see terrain.py): the bot can never enter a river ("R") or leave the map, and it
can only step between neighbouring cells whose heights differ by at most 1
(|next_height - cur_height| <= 1; free ground is height 0, a mountain "M<h>" is height h).
An illegal move ends the episode with stop reason hit_edge / hit_river / too_steep.

Special cells on full boards: stepping on "V" widens the view from 3x3 to 5x5 for the rest
of the episode; stepping on "W" teleports the bot to a random non-river cell (pure luck -
if it lands where the treasure can't be reached the episode ends with stop reason "stuck").
Pass --seed to make the teleports repeatable.

Usage
  python evaluate_bot.py                                  # built-in BasicBot on ./samples
  python evaluate_bot.py -s samples -b my_model:MyBot     # your bot, class MyBot in my_model.py
  python evaluate_bot.py -s samples/sample_001.json -v    # one file, print every sample
  python evaluate_bot.py --train                          # train weights then evaluate
"""

import argparse
import glob
import importlib
import json
import os
import random
import sys
import time
from collections import Counter, deque
from bot import STRATEGIES, make_bot
from generate_sample import (
    MOUNTAIN_STYLES,
    make_board_sample,
    save_board_samples,
    shortest_board_path,
)
from state_const import DIRS, START, Episode, State
from terrain import (
    FREE,
    OUTSIDE,
    PLAYER,
    RIVER,
    TARGET,
    TELEPORT,
    UNKNOWN,
    VISION,
    VISION_RADIUS,
    blocked_reason,
    cell_height,
    height_ok,
    is_valid_cell,
    mountain,
)


def run_episode(bot, sample, max_steps=None):
    view = sample["view"]
    size = len(view)
    n = size // 2
    target = (sample["target"]["row"], sample["target"]["column"])
    if max_steps is None:
        max_steps = size * size  # a shortest path can never be longer than this

    pos = START
    height = 0  # the start cell is always free ground
    path = []
    reason = "max_steps"
    all_scores = []
    prev_positions = []
    # The whole view is known from the start (relative to the start cell); everything beyond
    # its edge is unknown, so the view's border cells are the frontier the planner explores.
    known_map = {
        (r - n, c - n): (FREE if view[r][c] == PLAYER else view[r][c])
        for r in range(size)
        for c in range(size)
    }
    for step in range(max_steps):
        vr, vc = pos[0] + n, pos[1] + n
        state = State(
            view=view,
            position=pos,
            view_position=(vr, vc),
            target=target,
            step=step,
            prev_positions=prev_positions,
            known_map=known_map,
            height=height,
        )

        inputs = bot.build_inputs(state)
        if len(inputs) != 4:
            raise ValueError(f"build_inputs() must return 4 items, got {len(inputs)}")
        scores = bot.predict(inputs)
        all_scores.append(scores)
        if len(scores) != 4:
            raise ValueError(f"predict() must return 4 scores, got {len(scores)}")

        direction = max(range(4), key=lambda i: scores[i])  # ties -> lowest index

        dr, dc = DIRS[direction]
        if 0 == vr or vr == size - 1 or 0 == vc or vc == size - 1:
            reason = "exit_view"  # Player is standing on the edge of the view
            break
        nr, nc = vr + dr, vc + dc
        if not (0 <= nr < size and 0 <= nc < size):
            reason = (
                "exit_view"  # the move that leaves the view is not part of the path
            )
            break
        blocked = blocked_reason(height, view[nr][nc])
        if blocked:
            reason = blocked  # hit_edge / hit_river / too_steep: the bot can't continue
            break
        height = cell_height(view[nr][nc])
        prev_positions.append(pos)
        pos = (pos[0] + dr, pos[1] + dc)
        path.append(direction)

    return Episode(path, pos, reason, all_scores=all_scores)


def end_position(moves):
    r, c = START
    for m in moves:
        r += DIRS[m][0]
        c += DIRS[m][1]
    return (r, c)


def extract_view(board, pos, view_radius=3):
    """Build a (2*view_radius+1) square view centered on `pos`.

    Cells outside the board are marked "X" (outside the map), the target ("T") is
    exposed as walkable ("0"), and the center is marked as "P". Rivers ("R") and
    mountains ("M<h>") and the special cells "V" / "W" are passed through unchanged.
    """
    rows = len(board)
    cols = len(board[0])
    pr, pc = pos
    view = []
    for dr in range(-view_radius, view_radius + 1):
        row = []
        r = pr + dr
        for dc in range(-view_radius, view_radius + 1):
            c = pc + dc
            if dr == 0 and dc == 0:
                row.append("P")
            elif 0 <= r < rows and 0 <= c < cols:
                cell = board[r][c]
                row.append(FREE if cell in (PLAYER, TARGET) else cell)
            else:
                row.append(OUTSIDE)
        view.append(row)
    return view


def generate_boards(
    count,
    rows,
    cols=None,
    seed=None,
    save_dir=None,
    prefix="board",
    **terrain,
):
    """Generate `count` full boards, optionally save them as JSON files, and return episodes.

    `terrain` takes max_height, mountain_prob, mountain_style, rivers, vision and
    teleports (see generate_sample.py).
    """
    rng = random.Random(seed)
    board_samples = [
        make_board_sample(rows, cols, rng=rng, **terrain) for _ in range(count)
    ]
    if save_dir:
        save_board_samples(board_samples, save_dir, prefix=prefix)
        print(f"Saved {len(board_samples)} board(s) to {os.path.abspath(save_dir)}")

    width = max(3, len(str(count)))
    return [
        (
            f"{prefix}_{i:0{width}d}",
            s["board"],
            (s["start"]["row"], s["start"]["column"]),
            (s["target"]["row"], s["target"]["column"]),
            s["result"],
        )
        for i, s in enumerate(board_samples, start=1)
    ]


def boards_from_samples(samples):
    """Convert loaded board sample JSON items into (name, board, start, target, expected)."""
    boards = []
    for name, item in samples:
        board = item["board"]
        start = (item["start"]["row"], item["start"]["column"])
        target = (item["target"]["row"], item["target"]["column"])
        expected = item.get("result")
        if expected is None:
            expected = shortest_board_path(board, start, target)
        boards.append((name, board, start, target, expected))
    return boards


def can_still_win(board, pos, target):
    """True if from `pos` the target - or another teleporter to gamble on - can still be reached.

    Used only to end hopeless episodes early (stop reason "stuck"); bots never see this.
    """
    rows, cols = len(board), len(board[0])
    seen = {pos}
    queue = deque([pos])
    while queue:
        r, c = queue.popleft()
        h = cell_height(board[r][c])
        for dr, dc in DIRS:
            nr, nc = r + dr, c + dc
            if (
                0 <= nr < rows
                and 0 <= nc < cols
                and height_ok(h, cell_height(board[nr][nc]))
            ):
                if (nr, nc) == target or board[nr][nc] == TELEPORT:
                    return True
                if (nr, nc) not in seen:
                    seen.add((nr, nc))
                    queue.append((nr, nc))
    return False


def run_board_episode(
    bot, board, start, target, view_radius=1, max_steps=None, rng=None
):
    """Run `bot` on a full board using only a local (2*view_radius+1) square view.

    Every move is checked against the terrain rules: rivers and the map edge can't
    be entered and neighbouring cells may differ in height by at most 1. A bot that
    tries an illegal move stops with hit_edge / hit_river / too_steep.

    Special cells: stepping on "V" raises the view radius to VISION_RADIUS (5x5);
    stepping on "W" teleports the bot to a random non-river cell (drawn from `rng`,
    pass a seeded random.Random to repeat it). Arriving somewhere never triggers
    that cell. After a teleport the bot still receives its true position relative
    to the start. If it lands where neither the target nor another teleporter can be
    reached, the episode stops with reason "stuck".
    """
    rows = len(board)
    cols = len(board[0])
    if max_steps is None:
        # generous but bounded: rivers / mountains can force a long detour while exploring
        max_steps = max((rows + cols) * 4, rows * cols // 2)
    if rng is None:
        rng = random.Random()

    board_pos = start
    rel_target = (target[0] - start[0], target[1] - start[1])
    path = []
    reason = "max_steps"
    all_scores = []
    prev_positions = []
    known_map = {}  # rel_pos -> terrain token ("0", "M<h>", "R", "V", "W", "X")
    teleports = 0
    vision_picked = False
    destinations = None  # every cell a teleport can land on (built on first use)
    trail = [start]

    for step in range(max_steps):
        if board_pos == target:
            reason = "reached_target"
            break

        view = extract_view(board, board_pos, view_radius)
        view_center = (view_radius, view_radius)
        rel_pos = (board_pos[0] - start[0], board_pos[1] - start[1])
        height = cell_height(board[board_pos[0]][board_pos[1]])  # "P" / "T" are ground

        # Merge local view into known_map (relative coords from start)
        for vr in range(len(view)):
            for vc in range(len(view[0])):
                cell = view[vr][vc]
                map_key = (
                    rel_pos[0] + (vr - view_radius),
                    rel_pos[1] + (vc - view_radius),
                )
                if cell == PLAYER:
                    # The view hides the terrain under the player. It was recorded when the
                    # bot saw this cell from a neighbour; after a teleport it is new, so
                    # fall back to what the bot's height implies.
                    known_map.setdefault(map_key, mountain(height) if height else FREE)
                else:
                    known_map[map_key] = cell

        state = State(
            view=view,
            position=rel_pos,
            view_position=view_center,
            target=rel_target,
            step=step,
            prev_positions=prev_positions,
            known_map=known_map,
            height=height,
        )

        inputs = bot.build_inputs(state)
        if len(inputs) != 4:
            raise ValueError(f"build_inputs() must return 4 items, got {len(inputs)}")
        scores = bot.predict(inputs)
        all_scores.append(scores)
        if len(scores) != 4:
            raise ValueError(f"predict() must return 4 scores, got {len(scores)}")

        direction = max(range(4), key=lambda i: scores[i])
        dr, dc = DIRS[direction]
        nr, nc = board_pos[0] + dr, board_pos[1] + dc
        if not (0 <= nr < rows and 0 <= nc < cols):
            reason = "hit_edge"  # the edge of the board
            break
        blocked = blocked_reason(height, board[nr][nc])
        if blocked:
            reason = blocked  # hit_edge / hit_river / too_steep
            break

        prev_positions.append(rel_pos)
        board_pos = (nr, nc)
        path.append(direction)
        trail.append(board_pos)
        if board_pos == target:
            reason = "reached_target"
            break

        token = board[nr][nc]
        if token == VISION and view_radius < VISION_RADIUS:
            view_radius = VISION_RADIUS
            vision_picked = True
        elif token == TELEPORT:
            teleports += 1
            if destinations is None:
                destinations = [
                    (r, c)
                    for r in range(rows)
                    for c in range(cols)
                    if cell_height(board[r][c]) is not None
                ]
            origin = board_pos
            while board_pos == origin:
                board_pos = rng.choice(destinations)
            trail.append(board_pos)
            if board_pos == target:
                reason = "reached_target"
                break
            if not can_still_win(board, board_pos, target):
                reason = "stuck"
                break

    return Episode(
        path,
        board_pos,
        reason,
        all_scores=all_scores,
        teleports=teleports,
        vision_picked=vision_picked,
        trail=trail,
    )


def load_csv_map(fp, rng):
    """Load a CSV grid map (e.g. converted_map_data-v2.csv) into a board sample dict."""
    with open(fp, encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]

    def is_cell(token):
        return token in ("P", "T") or (
            is_valid_cell(token) and token not in (UNKNOWN, OUTSIDE)
        )

    grid_start = None
    for idx, line in enumerate(lines):
        tokens = [t.strip() for t in line.split(",") if t.strip() != ""]
        if len(tokens) >= 3 and all(is_cell(t) for t in tokens):
            grid_start = idx
            break
    if grid_start is None:
        raise ValueError(f"No grid rows found in CSV map {fp}")

    header_coords = []
    for line in lines[:grid_start]:
        parts = [p.strip() for p in line.split(",") if p.strip() != ""]
        if len(parts) == 2 and all(p.lstrip("-").isdigit() for p in parts):
            header_coords.append((int(parts[0]), int(parts[1])))

    raw_rows = []
    for line in lines[grid_start:]:
        row = [t.strip() for t in line.split(",") if is_cell(t.strip())]
        if row:
            raw_rows.append(row)

    rows = len(raw_rows)
    cols = max(len(r) for r in raw_rows)
    board = [r + [RIVER] * (cols - len(r)) for r in raw_rows]

    start = None
    target = None
    for r, row in enumerate(board):
        for c, cell in enumerate(row):
            if cell == "P":
                start = (r, c)
            elif cell == "T":
                target = (r, c)

    if start is None and len(header_coords) >= 2:
        cand = header_coords[-1]
        if (
            0 <= cand[0] < rows
            and 0 <= cand[1] < cols
            and cell_height(board[cand[0]][cand[1]]) == 0
        ):
            start = cand

    if start is None:
        free = [(r, c) for r in range(rows) for c in range(cols) if board[r][c] == FREE]
        if len(free) < 2:
            raise ValueError(f"Not enough free cells in {fp}")
        start = rng.choice(free)

    if target is None:
        visited = {start}
        queue = deque([start])
        while queue:
            r, c = queue.popleft()
            for dr, dc in DIRS:
                nr, nc = r + dr, c + dc
                if (
                    0 <= nr < rows
                    and 0 <= nc < cols
                    and (nr, nc) not in visited
                    and height_ok(cell_height(board[r][c]), cell_height(board[nr][nc]))
                ):
                    visited.add((nr, nc))
                    queue.append((nr, nc))
        visited.discard(start)
        if not visited:
            raise ValueError(f"No reachable target from {start} in {fp}")
        target = rng.choice(sorted(visited))

    result = shortest_board_path(board, start, target)
    return {
        "board": board,
        "start": {"row": start[0], "column": start[1]},
        "target": {"row": target[0], "column": target[1]},
        "result": result,
    }


def load_samples(path, seed=None):
    if os.path.isdir(path):
        files = sorted(
            glob.glob(os.path.join(path, "*.json"))
            + glob.glob(os.path.join(path, "*.csv"))
        )
    else:
        files = [path]
    if not files:
        raise SystemExit(f"No .json or .csv files found in {path}")

    rng = random.Random(seed)
    samples = []
    for fp in files:
        if fp.lower().endswith(".csv"):
            samples.append((os.path.basename(fp), load_csv_map(fp, rng)))
            continue
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        items = data if isinstance(data, list) else [data]
        for i, item in enumerate(items):
            name = os.path.basename(fp) + (f"[{i}]" if isinstance(data, list) else "")
            samples.append((name, item))
    return samples


def load_bot(spec, strategy="safe", gamble_distance=0):
    """Custom bot from `spec` (module:ClassName), else the built-in bot for `strategy`."""
    if not spec:
        return make_bot(strategy, gamble_distance)
    if ":" not in spec:
        raise SystemExit("--bot must look like module:ClassName (e.g. my_model:MyBot)")
    module_name, class_name = spec.split(":", 1)
    sys.path.insert(0, os.getcwd())
    bot = getattr(importlib.import_module(module_name), class_name)()
    if not (hasattr(bot, "build_inputs") and hasattr(bot, "predict")):
        raise SystemExit(f"{spec} must implement build_inputs() and predict()")
    return bot


def score_bot(bot, samples, max_steps=None):
    total_score = 0
    for name, sample in samples:
        ep = run_episode(bot, sample, max_steps)
        expected = sample["result"]
        is_end = ep.final_position == end_position(expected)
        total_score += bot.accuracy(
            expected, ep.path, ep.all_scores, is_end, ep.stop_reason
        )
    return total_score / len(samples)


def episode_rng(seed, name):
    """Teleport randomness of one board: repeatable when a seed is given, random otherwise."""
    return random.Random(f"{seed}:{name}") if seed is not None else random.Random()


def score_board_bot(bot, boards, view_radius=1, max_steps=None, seed=None):
    total_score = 0
    for name, board, start, target, expected in boards:
        ep = run_board_episode(
            bot, board, start, target, view_radius, max_steps, episode_rng(seed, name)
        )
        is_end = ep.final_position == target
        total_score += bot.accuracy(
            expected, ep.path, ep.all_scores, is_end, ep.stop_reason
        )
    return total_score / len(boards)


def evaluate_boards(
    bot,
    boards,
    view_radius=1,
    max_steps=None,
    verbose=False,
    verbose_failed=False,
    seed=None,
):
    total = len(boards)
    exact = 0
    end_ok = 0
    reasons = Counter()
    avg_score = 0
    efficiency = (
        []
    )  # shortest legal path length / bot path length, on boards the bot solved
    teleported = 0  # boards where the bot stepped on a teleporter
    teleported_ok = 0  # ... and still reached the target
    vision_boards = 0  # boards where the bot picked up a vision cell
    started = time.perf_counter()
    for name, board, start, target, expected in boards:
        ep = run_board_episode(
            bot, board, start, target, view_radius, max_steps, episode_rng(seed, name)
        )
        is_exact = ep.path == expected
        is_end = ep.final_position == target
        exact += is_exact
        end_ok += is_end
        reasons[ep.stop_reason] += 1
        if ep.teleports:
            teleported += 1
            teleported_ok += is_end
        vision_boards += ep.vision_picked
        if (
            is_end and ep.path and not ep.teleports
        ):  # a teleport shortcut would skew this
            efficiency.append(len(expected) / len(ep.path))
        total_score = bot.accuracy(
            expected, ep.path, ep.all_scores, is_end, ep.stop_reason
        )
        avg_score += total_score
        if verbose:
            tag = "OK  " if is_end else "FAIL"
            print(
                f"{tag} {name}  start={start}  target={target}  "
                f"expected={expected}  got={ep.path}  stop={ep.stop_reason}"
            )
            print(f"Total score:       {total_score}")
        elif verbose_failed and not is_end:
            print(
                f"FAIL {name}  start={start}  target={target}  "
                f"expected={expected}  got={ep.path}  stop={ep.stop_reason}"
            )
            print(f"Total score:       {total_score}")

    print()
    print(f"Boards:            {total}")
    print(f"Average score:     {avg_score / total:.2f}")
    print(f"Exact path match:  {exact}/{total} ({100 * exact / total:.2f}%)")
    print(
        f"Reached target:    {end_ok}/{total} ({100 * end_ok / total:.2f}%)  <- accuracy"
    )
    if efficiency:
        print(
            f"Path efficiency:   {sum(efficiency) / len(efficiency):.3f}"
            "  (shortest legal path / bot path, 1.000 = optimal; boards without teleports)"
        )
    if teleported or vision_boards:
        print(
            f"Special cells:     teleported on {teleported} boards "
            f"(reached target anyway: {teleported_ok}), vision picked on {vision_boards} boards"
        )
    print(
        "Stopped by:        "
        + ", ".join(f"{k}={v}" for k, v in sorted(reasons.items()))
    )
    print(f"Time:              {time.perf_counter() - started:.2f}s")
    return end_ok / total


def evaluate(bot, samples, max_steps=None, verbose=False, verbose_failed=False):
    total = len(samples)
    exact = 0
    end_ok = 0
    reasons = Counter()
    AVG_score = 0
    for name, sample in samples:
        ep = run_episode(bot, sample, max_steps)
        expected = sample["result"]
        is_exact = ep.path == expected
        is_end = ep.final_position == end_position(expected)
        exact += is_exact
        end_ok += is_end
        reasons[ep.stop_reason] += 1
        total_score = bot.accuracy(
            sample["result"], ep.path, ep.all_scores, is_end, ep.stop_reason
        )
        AVG_score += total_score
        if verbose:
            tag = "OK  " if is_exact else "FAIL"
            print(
                f"{tag} {name}  expected={expected}  got={ep.path}  stop={ep.stop_reason}"
            )
            # for i, scores in enumerate(ep.all_scores):
            #     print(f"  step {i:02d}: scores={scores}")
            print(f"Total score:       {total_score}")
        elif verbose_failed and not is_exact:
            print(
                f"FAIL {name}  expected={expected}  got={ep.path}  stop={ep.stop_reason}"
            )
            # for i, scores in enumerate(ep.all_scores):
            #     print(f"  step {i:02d}: scores={scores}")
            print(f"Total score:       {total_score}")

    print()
    print(f"Samples:           {total}")
    print(f"Average score:     {AVG_score / total:.2f}")
    print(
        f"Exact path match:  {exact}/{total} ({100 * exact / total:.2f}%)  <- accuracy"
    )
    print(f"Same end cell:     {end_ok}/{total} ({100 * end_ok / total:.2f}%)")
    print(
        "Stopped by:        "
        + ", ".join(f"{k}={v}" for k, v in sorted(reasons.items()))
    )
    return exact / total


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "-s",
        "--samples",
        default="samples",
        help="sample .json file or a directory of them (default ./samples)",
    )
    ap.add_argument(
        "-b",
        "--bot",
        default=None,
        help="your bot as module:ClassName (default: the built-in bot chosen by --strategy)",
    )
    ap.add_argument(
        "--strategy",
        choices=sorted(STRATEGIES),
        default="safe",
        help="built-in bot: 'safe' never steps on a teleporter, 'gamble' runs for teleporters (default safe)",
    )
    ap.add_argument(
        "--gamble-distance",
        type=int,
        default=0,
        metavar="N",
        help="--strategy gamble only: gamble while the treasure is at least N cells away (default 0 = always)",
    )
    ap.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="safety limit on moves per sample (default (2n+1)^2 for view samples, max(4*(rows+cols), rows*cols/2) for boards)",
    )
    ap.add_argument(
        "-v", "--verbose", action="store_true", help="print the result of every sample"
    )
    ap.add_argument(
        "-vf",
        "--verbose_failed",
        action="store_true",
        help="print the result of every failed sample",
    )
    ap.add_argument(
        "--train", action="store_true", help="tune bot weights before evaluating"
    )
    ap.add_argument(
        "--steps",
        type=int,
        default=5,
        help="grid search steps per weight during training (default 5)",
    )
    ap.add_argument(
        "--board-size",
        type=int,
        nargs="+",
        default=None,
        metavar=("ROWS", "COLS"),
        help="run on generated full boards of size ROWS [COLS] instead of sample JSONs",
    )
    ap.add_argument(
        "--num-boards",
        type=int,
        default=50,
        help="number of full boards to generate when --board-size is used (default 50)",
    )
    ap.add_argument(
        "--max-height",
        type=int,
        default=3,
        metavar="K",
        help="generated boards get mountains of height 1..K (cells M1..MK); 0 = none (default 3)",
    )
    ap.add_argument(
        "--mountain-prob",
        type=float,
        default=0.3,
        help="approximate share of a generated board covered by mountains (default 0.3)",
    )
    ap.add_argument(
        "--mountain-style",
        choices=MOUNTAIN_STYLES,
        default="ridge",
        help="'ridge': climbable cone-shaped ranges, 'random': heights jump cell to cell (default ridge)",
    )
    ap.add_argument(
        "--rivers",
        type=int,
        default=1,
        metavar="N",
        help="number of impassable rivers crossing each generated board (default 1)",
    )
    ap.add_argument(
        "--vision",
        type=int,
        default=2,
        metavar="N",
        help="number of 'V' cells per generated board; stepping on one widens the view to 5x5 (default 2)",
    )
    ap.add_argument(
        "--teleports",
        type=int,
        default=2,
        metavar="N",
        help="number of 'W' cells per generated board; stepping on one teleports the bot to a random non-river cell (default 2)",
    )
    ap.add_argument(
        "--view-size",
        type=int,
        default=3,
        help="starting view window size (odd; 3 for 3x3, 5 for 5x5; default 3). On boards a 'V' cell upgrades it to 5x5",
    )
    ap.add_argument(
        "--view-radius",
        type=int,
        default=None,
        help="local view radius n (overrides --view-size; view is (2n+1)x(2n+1))",
    )
    ap.add_argument(
        "--boards-dir",
        default=None,
        help="directory to save generated board sample JSON files before running (default: samples/terrain_<ROWS>x<COLS>)",
    )
    ap.add_argument(
        "--no-save-boards",
        action="store_true",
        help="skip saving generated boards to JSON sample files before running",
    )
    ap.add_argument(
        "--seed",
        type=int,
        default=None,
        help="random seed for generated full boards and for teleport destinations",
    )
    args = ap.parse_args()

    if args.view_radius is not None:
        if args.view_radius < 1:
            ap.error("--view-radius must be >= 1")
        view_radius = args.view_radius
    else:
        if args.view_size < 3 or args.view_size % 2 == 0:
            ap.error("--view-size must be an odd integer >= 3 (e.g. 3 or 5)")
        view_radius = (args.view_size - 1) // 2

    if min(args.max_height, args.rivers, args.vision, args.teleports) < 0:
        ap.error("--max-height, --rivers, --vision and --teleports must be >= 0")
    if not 0.0 <= args.mountain_prob <= 1.0:
        ap.error("--mountain-prob must be between 0.0 and 1.0")
    terrain = {
        "max_height": args.max_height,
        "mountain_prob": args.mountain_prob if args.max_height > 0 else 0.0,
        "mountain_style": args.mountain_style,
        "rivers": args.rivers,
        "vision": args.vision,
        "teleports": args.teleports,
    }

    if args.gamble_distance < 0:
        ap.error("--gamble-distance must be >= 0")
    bot = load_bot(args.bot, args.strategy, args.gamble_distance)

    if args.board_size is not None:
        if len(args.board_size) == 1:
            rows = cols = args.board_size[0]
        elif len(args.board_size) == 2:
            rows, cols = args.board_size
        else:
            ap.error("--board-size accepts 1 (ROWS) or 2 (ROWS COLS) integers")

        save_dir = None
        if not args.no_save_boards:
            save_dir = args.boards_dir or os.path.join(
                "samples", f"terrain_{rows}x{cols}"
            )

        boards = generate_boards(
            args.num_boards,
            rows,
            cols,
            seed=args.seed,
            save_dir=save_dir,
            **terrain,
        )
        if args.train:
            best_args = bot.training(
                lambda b: score_board_bot(
                    b, boards, view_radius, args.max_steps, args.seed
                ),
                steps=args.steps,
            )
            print(f"Best ARGS: {best_args}")

        evaluate_boards(
            bot,
            boards,
            view_radius,
            args.max_steps,
            args.verbose,
            args.verbose_failed,
            args.seed,
        )
        return

    samples = load_samples(args.samples, seed=args.seed)
    if "board" in samples[0][1]:
        boards = boards_from_samples(samples)
        if args.train:
            best_args = bot.training(
                lambda b: score_board_bot(
                    b, boards, view_radius, args.max_steps, args.seed
                ),
                steps=args.steps,
            )
            print(f"Best ARGS: {best_args}")

        evaluate_boards(
            bot,
            boards,
            view_radius,
            args.max_steps,
            args.verbose,
            args.verbose_failed,
            args.seed,
        )
        return

    if args.train:
        best_args = bot.training(
            lambda b: score_bot(b, samples, args.max_steps),
            steps=args.steps,
        )
        print(f"Best ARGS: {best_args}")

    evaluate(bot, samples, args.max_steps, args.verbose, args.verbose_failed)


if __name__ == "__main__":
    main()
