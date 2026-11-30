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
import sys
from collections import Counter, deque
from bot import BasicBot
from generate_sample import generate_board
from state_const import DIRS, START, Episode, State


def run_episode(bot, sample, max_steps=None):
    view = sample["view"]
    size = len(view)
    n = size // 2
    target = (sample["target"]["row"], sample["target"]["column"])
    if max_steps is None:
        max_steps = size * size  # a shortest path can never be longer than this

    pos = START
    path = []
    reason = "max_steps"
    all_scores = []
    prev_positions = []
    for step in range(max_steps):
        vr, vc = pos[0]+n, pos[1]+n
        state = State(
            view=view,
            position=pos,
            view_position=(vr, vc),
            target=target,
            step=step,
            prev_positions=prev_positions,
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
        if view[nr][nc] == "1":
            reason = "hit_wall"  # blocked by a wall, the bot can't continue
            break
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

    Cells outside the board are marked as walls ("1"), the target ("T") is
    exposed as walkable ("0"), and the center is marked as "P".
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
                row.append("1" if board[r][c] == "1" else "0")
            else:
                row.append("1")
        view.append(row)
    return view


def shortest_board_path(board, start, target):
    """Return a shortest path (list of direction indices) from start to target."""
    rows = len(board)
    cols = len(board[0])
    prev = {start: None}
    queue = deque([start])

    while queue:
        r, c = queue.popleft()
        if (r, c) == target:
            break
        for d, (dr, dc) in enumerate(DIRS):
            nr, nc = r + dr, c + dc
            if (
                0 <= nr < rows
                and 0 <= nc < cols
                and board[nr][nc] != "1"
                and (nr, nc) not in prev
            ):
                prev[(nr, nc)] = ((r, c), d)
                queue.append((nr, nc))

    if target not in prev:
        raise ValueError(f"Target {target} is not reachable from {start}")

    path = []
    cur = target
    while prev[cur] is not None:
        parent, d = prev[cur]
        path.append(d)
        cur = parent
    path.reverse()
    return path


def generate_boards(count, rows, cols=None, wall_prob=0.3, seed=None):
    """Generate `count` full boards with their random start, target, and shortest path."""
    import random

    rng = random.Random(seed)
    width = max(3, len(str(count)))
    boards = []
    for i in range(1, count + 1):
        board, start, target = generate_board(rows, cols, wall_prob=wall_prob, rng=rng)
        expected = shortest_board_path(board, start, target)
        boards.append((f"board_{i:0{width}d}", board, start, target, expected))
    return boards


def run_board_episode(bot, board, start, target, view_radius=3, max_steps=None):
    """Run `bot` on a full board from `start` until it reaches `target`, hits a wall, or loops."""
    rows = len(board)
    cols = len(board[0])
    if max_steps is None:
        max_steps = rows * cols * 2

    pos = start
    path = []
    reason = "max_steps"
    all_scores = []
    prev_positions = []
    view_center = (view_radius, view_radius)

    for step in range(max_steps):
        if pos == target:
            reason = "reached_target"
            break

        view = extract_view(board, pos, view_radius)
        state = State(
            view=view,
            position=pos,
            view_position=view_center,
            target=target,
            step=step,
            prev_positions=prev_positions,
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
        nr, nc = pos[0] + dr, pos[1] + dc
        if not (0 <= nr < rows and 0 <= nc < cols) or board[nr][nc] == "1":
            reason = "hit_wall"
            break

        prev_positions.append(pos)
        pos = (nr, nc)
        path.append(direction)
        if pos == target:
            reason = "reached_target"
            break

    return Episode(path, pos, reason, all_scores=all_scores)


def load_samples(path):
    if os.path.isdir(path):
        files = sorted(glob.glob(os.path.join(path, "*.json")))
    else:
        files = [path]
    if not files:
        raise SystemExit(f"No .json files found in {path}")

    samples = []
    for fp in files:
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        items = data if isinstance(data, list) else [data]
        for i, item in enumerate(items):
            name = os.path.basename(fp) + (f"[{i}]" if isinstance(data, list) else "")
            samples.append((name, item))
    return samples


def load_bot(spec):
    if not spec:
        return BasicBot()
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
        total_score += bot.accuracy(expected, ep.path, ep.all_scores, is_end, ep.stop_reason)
    return total_score / len(samples)


def score_board_bot(bot, boards, view_radius=3, max_steps=None):
    total_score = 0
    for name, board, start, target, expected in boards:
        ep = run_board_episode(bot, board, start, target, view_radius, max_steps)
        is_end = ep.final_position == target
        total_score += bot.accuracy(
            expected, ep.path, ep.all_scores, is_end, ep.stop_reason
        )
    return total_score / len(boards)


def evaluate_boards(
    bot, boards, view_radius=3, max_steps=None, verbose=False, verbose_failed=False
):
    total = len(boards)
    exact = 0
    end_ok = 0
    reasons = Counter()
    avg_score = 0
    for name, board, start, target, expected in boards:
        ep = run_board_episode(bot, board, start, target, view_radius, max_steps)
        is_exact = ep.path == expected
        is_end = ep.final_position == target
        exact += is_exact
        end_ok += is_end
        reasons[ep.stop_reason] += 1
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
    print(
        f"Exact path match:  {exact}/{total} ({100 * exact / total:.2f}%)"
    )
    print(
        f"Reached target:    {end_ok}/{total} ({100 * end_ok / total:.2f}%)  <- accuracy"
    )
    print(
        "Stopped by:        "
        + ", ".join(f"{k}={v}" for k, v in sorted(reasons.items()))
    )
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
        total_score = bot.accuracy(sample["result"], ep.path, ep.all_scores, is_end, ep.stop_reason)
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
        help="your bot as module:ClassName (default: built-in BasicBot)",
    )
    ap.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="safety limit on moves per sample (default (2n+1)^2)",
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
        "--wall-prob",
        type=float,
        default=0.3,
        help="wall probability for generated full boards (default 0.3)",
    )
    ap.add_argument(
        "--view-radius",
        type=int,
        default=3,
        help="local view radius n around player on full boards (view is (2n+1)x(2n+1), default 3)",
    )
    ap.add_argument(
        "--seed",
        type=int,
        default=None,
        help="random seed for generated full boards",
    )
    args = ap.parse_args()

    bot = load_bot(args.bot)

    if args.board_size is not None:
        if len(args.board_size) == 1:
            rows = cols = args.board_size[0]
        elif len(args.board_size) == 2:
            rows, cols = args.board_size
        else:
            ap.error("--board-size accepts 1 (ROWS) or 2 (ROWS COLS) integers")

        boards = generate_boards(
            args.num_boards,
            rows,
            cols,
            wall_prob=args.wall_prob,
            seed=args.seed,
        )
        if args.train:
            best_args = bot.training(
                lambda b: score_board_bot(b, boards, args.view_radius, args.max_steps),
                steps=args.steps,
            )
            print(f"Best ARGS: {best_args}")

        evaluate_boards(
            bot, boards, args.view_radius, args.max_steps, args.verbose, args.verbose_failed
        )
        return

    samples = load_samples(args.samples)

    if args.train:
        best_args = bot.training(
            lambda b: score_bot(b, samples, args.max_steps),
            steps=args.steps,
        )
        print(f"Best ARGS: {best_args}")

    evaluate(bot, samples, args.max_steps, args.verbose, args.verbose_failed)


if __name__ == "__main__":
    main()