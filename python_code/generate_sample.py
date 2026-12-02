"""Generate grid-view sample files (one JSON file per sample).

The player is always at (0, 0) and the target is always at (10, 10), so the
target is always down-right of the player.

Each file looks like:
{
  "view": [["0","M1","0"], ["0","P","R"], ["0","M2","0"]],   # (2n+1) x (2n+1)
  "target": {"row": 10, "column": 10},
  "result": [1, 2]
}

Cells (see terrain.py)
- "0" = free ground (height 0), "P" = the player (always the centre).
- "M<h>" = mountain of height h (1 <= h <= --max-height), e.g. "M1", "M2", "M3".
  The bot may only step between neighbouring cells whose heights differ by at
  most 1 (|next_height - cur_height| <= 1); ground counts as height 0.
  There are no walls: the old wall "1" is just a mountain of height 1.
- "R" = river: the bot cannot swim, so it can never enter a river cell.
- "X" = outside the map (only with --wall-outside-map).
- Full boards (--board-size) can also hold "V" vision pickups (widen the view to
  5x5) and "W" teleporters (jump to a random non-river cell).

Rules
- The cell at view offset (dr, dc) from P has absolute position (dr, dc).
- Moves: 0 = up, 1 = right, 2 = down, 3 = left.
- "result" is the shortest *legal* path (inside the view) from P to the reachable
  cell that is closest (Manhattan distance) to the target. [] means P is already
  the closest reachable cell.

Examples
  python generate_sample.py -f 10                  # 10 files in ./samples
  python generate_sample.py -f 100 -n 3 -o out     # 100 files, 7x7 views, in ./out
  python generate_sample.py -f 5 --seed 42 --wall-outside-map
  python generate_sample.py -f 20 --board-size 30 --max-height 4 --rivers 2 --vision 3 --teleports 2
"""

import argparse
import heapq
import json
import os
import random
from collections import deque

from terrain import (
    FREE,
    OUTSIDE,
    RIVER,
    TELEPORT,
    VISION,
    cell_height,
    height_ok,
    mountain,
)

PLAYER = (0, 0)  # absolute position of the player, always
TARGET = (10, 10)  # (row, column), always fixed
DIRS = [(-1, 0), (0, 1), (1, 0), (0, -1)]  # 0 up, 1 right, 2 down, 3 left


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


MOUNTAIN_STYLES = ("ridge", "random")
RIDGE_JITTER = (
    0.1  # chance that a ridge cell is nudged by +-1, which makes the odd cliff / pass
)


def paint_mountains(grid, rng, max_height, mountain_prob, style="ridge"):
    """Overlay mountains of height 1..max_height on the free ("0") cells of `grid`.

    Rivers are never overwritten. `mountain_prob` is the approximate share of the
    grid that ends up as mountain.

    style="random": every free cell independently becomes a mountain with a
        uniformly random height. Heights jump around, so there are many cliffs.
    style="ridge":  cone-shaped peaks are stacked until the requested coverage is
        reached. Heights fall by 1 per cell away from a peak, so every range has
        a climbable slope; a little jitter (RIDGE_JITTER) adds occasional cliffs.
    """
    if max_height < 1 or mountain_prob <= 0:
        return
    if style not in MOUNTAIN_STYLES:
        raise ValueError(
            f"mountain style must be one of {MOUNTAIN_STYLES}, got {style!r}"
        )
    rows, cols = len(grid), len(grid[0])

    if style == "random":
        for r in range(rows):
            for c in range(cols):
                if grid[r][c] == FREE and rng.random() < mountain_prob:
                    grid[r][c] = mountain(rng.randint(1, max_height))
        return

    heights = [[0] * cols for _ in range(rows)]
    wanted = mountain_prob * rows * cols
    covered = 0
    for _ in range(
        rows * cols // 2 + 10
    ):  # bounded, even if rivers make `wanted` unreachable
        if covered >= wanted:
            break
        pr, pc = rng.randrange(rows), rng.randrange(cols)
        peak = rng.randint(1, max_height)
        for r in range(max(0, pr - peak + 1), min(rows, pr + peak)):
            for c in range(max(0, pc - peak + 1), min(cols, pc + peak)):
                h = peak - abs(r - pr) - abs(c - pc)
                if h > heights[r][c] and grid[r][c] == FREE:
                    if heights[r][c] == 0:
                        covered += 1
                    heights[r][c] = h
    for r in range(rows):
        for c in range(cols):
            h = heights[r][c]
            if h > 0:
                if rng.random() < RIDGE_JITTER:
                    h = min(max_height, max(1, h + rng.choice((-1, 1))))
                grid[r][c] = mountain(h)


def paint_rivers(grid, rng, count):
    """Draw `count` meandering one-cell-wide rivers ("R") from one edge of `grid` to the opposite one.

    Rivers overwrite whatever was there (mountains, ground). The cells of one
    river are 4-connected, so nothing can slip through it diagonally.
    """
    rows, cols = len(grid), len(grid[0])
    for _ in range(count):
        vertical = rng.random() < 0.5  # runs top->bottom, otherwise left->right
        length, width = (rows, cols) if vertical else (cols, rows)
        lo = width // 5
        pos = rng.randrange(lo, max(lo + 1, width - lo))
        for i in range(length):
            nxt = min(width - 1, max(0, pos + rng.choice((-1, 0, 0, 1))))
            for across in {
                pos,
                nxt,
            }:  # a sideways jog paints both cells, keeping the river connected
                r, c = (i, across) if vertical else (across, i)
                grid[r][c] = RIVER
            pos = nxt


def generate_view(
    n,
    rng,
    wall_outside_map,
    max_height=3,
    mountain_prob=0.3,
    mountain_style="ridge",
    rivers=1,
):
    size = 2 * n + 1
    view = [[FREE] * size for _ in range(size)]
    paint_mountains(view, rng, max_height, mountain_prob, mountain_style)
    paint_rivers(view, rng, rivers)

    # Optionally mark cells with negative row/column (outside the map) as "X".
    if wall_outside_map:
        for r in range(size):
            for c in range(size):
                if PLAYER[0] + r - n < 0 or PLAYER[1] + c - n < 0:
                    view[r][c] = OUTSIDE

    view[n][n] = "P"

    # If the target happens to be visible (n >= 10), make sure it is a free cell.
    tr = TARGET[0] - PLAYER[0] + n
    tc = TARGET[1] - PLAYER[1] + n
    if 0 <= tr < size and 0 <= tc < size and (tr, tc) != (n, n):
        view[tr][tc] = FREE
    return view


def carve_path(board, start, target, rng):
    """Edit `board` in place so that `target` is reachable from `start` under the movement rule.

    A Dijkstra search finds the route that needs the fewest cells changed. Every
    cell can be entered in two ways: "as is" (free ground or a mountain, cost 0)
    or "flattened" to free ground (cost 1) - that is how a river or a mountain
    gets broken through (a ford / a pass). Neighbouring cells on the
    route must differ in height by at most 1, so a route over mountains is only
    used when its slopes are actually climbable.

    """
    rows, cols = len(board), len(board[0])

    def options(r, c):
        """Ways to enter (r, c) as (mode, resulting height, cost); mode 1 = flatten."""
        h = cell_height(board[r][c])
        if h == 0:
            return ((0, 0, 0),)
        if h is None:
            return ((1, 0, 1),)
        return ((0, h, 0), (1, 0, 1))

    def height_of(node):
        r, c, mode = node
        return 0 if mode == 1 else cell_height(board[r][c])

    start_node = (start[0], start[1], 0)
    dist = {start_node: 0}
    prev = {start_node: None}
    pq = [(0, rng.random(), start_node)]
    goal = None

    while pq:
        cost, _, node = heapq.heappop(pq)
        r, c, _mode = node
        if (r, c) == target:
            goal = node
            break
        if cost > dist[node]:
            continue
        h = height_of(node)
        for dr, dc in DIRS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols:
                for mode, nh, step_cost in options(nr, nc):
                    if not height_ok(h, nh):
                        continue
                    nxt = (nr, nc, mode)
                    new_cost = cost + step_cost
                    if new_cost < dist.get(nxt, float("inf")):
                        dist[nxt] = new_cost
                        prev[nxt] = node
                        heapq.heappush(pq, (new_cost, rng.random(), nxt))

    if goal is None:  # cannot happen: flattening every cell always yields a route
        raise RuntimeError("carve_path found no route")
    cur = goal
    while cur is not None:
        if cur[2] == 1:
            board[cur[0]][cur[1]] = FREE
        cur = prev[cur]


def _path_cells(start, path):
    cells = [start]
    r, c = start
    for d in path:
        r, c = r + DIRS[d][0], c + DIRS[d][1]
        cells.append((r, c))
    return cells


def _reachable_from(board, start):
    """All cells the player can walk to from `start` with legal moves (teleporters excluded)."""
    rows, cols = len(board), len(board[0])
    seen = {start}
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        h = cell_height(board[r][c])
        for dr, dc in DIRS:
            nr, nc = r + dr, c + dc
            if (
                0 <= nr < rows
                and 0 <= nc < cols
                and (nr, nc) not in seen
                and board[nr][nc] != TELEPORT
                and height_ok(h, cell_height(board[nr][nc]))
            ):
                seen.add((nr, nc))
                queue.append((nr, nc))
    return seen


def place_specials(board, start, target, rng, vision, teleports):
    """Put `vision` "V" cells and `teleports` "W" cells on free ground the player can walk to.

    Teleporters stay off one shortest legal route, so a board can always be solved
    without gambling on a teleport. Fewer cells are placed if the board is too small.
    """
    if vision <= 0 and teleports <= 0:
        return
    on_route = set(_path_cells(start, shortest_board_path(board, start, target)))
    free = sorted(
        cell
        for cell in _reachable_from(board, start)
        if board[cell[0]][cell[1]] == FREE and cell not in (start, target)
    )
    rng.shuffle(free)
    for cell in free[:vision]:
        board[cell[0]][cell[1]] = VISION
    for cell in [c for c in free[vision:] if c not in on_route][:teleports]:
        board[cell[0]][cell[1]] = TELEPORT


def generate_board(
    rows,
    cols=None,
    rng=None,
    seed=None,
    start_symbol="P",
    target_symbol="T",
    max_height=3,
    mountain_prob=0.3,
    mountain_style="ridge",
    rivers=1,
    vision=2,
    teleports=2,
):
    """Create a full rows x cols board guaranteed to have a legal path from start to target.

    Args:
        rows: Number of rows (also used as cols if cols is None).
        cols: Number of columns. Defaults to rows (square board).
        rng: Optional random.Random instance.
        seed: Optional seed used when rng is None.
        start_symbol: Symbol placed at the random start cell (default "P").
        target_symbol: Symbol placed at the random target cell (default "T").
        max_height: Tallest mountain ("M<max_height>"). 0 = no mountains.
        mountain_prob: Approximate share of the board covered by mountains.
        mountain_style: "ridge" (climbable cone-shaped ranges) or "random" (heights jump).
        rivers: Number of rivers ("R") crossing the board edge to edge.
        vision: Number of "V" cells that widen the bot's view to 5x5.
        teleports: Number of "W" cells that teleport the bot to a random non-river cell.

    Returns:
        (board, start, target) where board is a 2D list of strings, and
        start / target are distinct (row, col) tuples.
    """
    if cols is None:
        cols = rows
    if rows < 1 or cols < 1 or rows * cols < 2:
        raise ValueError("Board must have at least 2 cells so start != target.")
    if not 0.0 <= mountain_prob <= 1.0:
        raise ValueError("mountain_prob must be between 0.0 and 1.0.")
    if min(max_height, rivers, vision, teleports) < 0:
        raise ValueError("max_height, rivers, vision and teleports must be >= 0.")

    if rng is None:
        rng = random.Random(seed)

    board = [[FREE] * cols for _ in range(rows)]
    paint_mountains(board, rng, max_height, mountain_prob, mountain_style)
    paint_rivers(board, rng, rivers)

    start = (rng.randrange(rows), rng.randrange(cols))
    target = start
    while target == start:
        target = (rng.randrange(rows), rng.randrange(cols))

    board[start[0]][start[1]] = FREE
    board[target[0]][target[1]] = FREE

    carve_path(board, start, target, rng)
    place_specials(board, start, target, rng, vision, teleports)

    board[start[0]][start[1]] = start_symbol
    board[target[0]][target[1]] = target_symbol
    return board, start, target


def shortest_board_path(board, start, target):
    """Return a shortest legal path (list of direction indices) from start to target.

    A move is legal when the next cell is walkable (not a river) and its height
    differs from the current cell by at most 1. Teleporters ("W") are never used:
    they would send the bot somewhere random, so the reference route avoids them.
    """
    rows = len(board)
    cols = len(board[0])
    prev = {start: None}
    queue = deque([start])

    while queue:
        r, c = queue.popleft()
        if (r, c) == target:
            break
        h = cell_height(board[r][c])
        for d, (dr, dc) in enumerate(DIRS):
            nr, nc = r + dr, c + dc
            if (
                0 <= nr < rows
                and 0 <= nc < cols
                and (nr, nc) not in prev
                and board[nr][nc] != TELEPORT
                and height_ok(h, cell_height(board[nr][nc]))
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


def make_board_sample(rows, cols=None, rng=None, seed=None, **terrain):
    """Generate a full board sample dict with start, target, and shortest result path.

    `terrain` takes the optional generate_board() settings: max_height,
    mountain_prob, mountain_style, rivers, vision, teleports.
    """
    board, start, target = generate_board(rows, cols, rng=rng, seed=seed, **terrain)
    result = shortest_board_path(board, start, target)
    return {
        "board": board,
        "start": {"row": start[0], "column": start[1]},
        "target": {"row": target[0], "column": target[1]},
        "result": result,
    }


def format_board_sample(s):
    """Pretty JSON with one board row per line."""
    rows = ",\n".join(f"    {json.dumps(r)}" for r in s["board"])
    parts = [
        f'  "board": [\n{rows}\n  ]',
        f'  "start": {json.dumps(s["start"])}',
        f'  "target": {json.dumps(s["target"])}',
        f'  "result": {json.dumps(s["result"])}',
    ]
    return "{\n" + ",\n".join(parts) + "\n}"


def save_board_samples(samples, output_dir, prefix="board"):
    """Write full-board sample dicts to <prefix>_001.json ... inside output_dir."""
    os.makedirs(output_dir, exist_ok=True)
    width = max(3, len(str(len(samples))))
    paths = []
    for i, sample in enumerate(samples, start=1):
        fp = os.path.join(output_dir, f"{prefix}_{i:0{width}d}.json")
        with open(fp, "w", encoding="utf-8") as f:
            f.write(format_board_sample(sample) + "\n")
        paths.append(fp)
    return paths


def solve(view, n):
    """BFS from P; stop at the first cell on the edge of the view.

    Edge cells are terminal: the path ends as soon as it touches one and never
    walks along the edge. Among the edge cells reached this way, the one nearest
    the target wins (ties: shorter path). If P is enclosed and no edge cell is
    reachable, return the path to the reachable cell nearest the target instead.
    """
    size = len(view)
    start = (n, n)

    def dist_to_target(r, c):
        return manhattan((PLAYER[0] + r - n, PLAYER[1] + c - n), TARGET)

    def on_edge(r, c):
        return r in (0, size - 1) or c in (0, size - 1)

    prev = {start: None}
    depth = {start: 0}
    queue = deque([start])
    best = start  # fallback: nearest reachable cell
    best_key = (dist_to_target(*start), 0)  # (distance to target, path length)
    best_edge = None  # nearest edge cell reached
    best_edge_key = None

    while queue:
        r, c = queue.popleft()
        key = (dist_to_target(r, c), depth[(r, c)])
        if on_edge(r, c):
            if best_edge is None or key < best_edge_key:
                best_edge, best_edge_key = (r, c), key
            continue  # stop here, do not expand from an edge cell
        if key < best_key:
            best, best_key = (r, c), key
        for d, (dr, dc) in enumerate(DIRS):
            nr, nc = r + dr, c + dc
            if (
                0 <= nr < size
                and 0 <= nc < size
                and (nr, nc) not in prev
                and height_ok(cell_height(view[r][c]), cell_height(view[nr][nc]))
            ):
                prev[(nr, nc)] = ((r, c), d)
                depth[(nr, nc)] = depth[(r, c)] + 1
                queue.append((nr, nc))

    cur = best_edge if best_edge is not None else best
    path = []
    while prev[cur] is not None:
        parent, d = prev[cur]
        path.append(d)
        cur = parent
    path.reverse()
    return path


def ends_on_edge(path, n):
    """True if following `path` from the center of the view ends on the edge."""
    size = 2 * n + 1
    r = c = n
    for d in path:
        r += DIRS[d][0]
        c += DIRS[d][1]
    return r in (0, size - 1) or c in (0, size - 1)


def make_sample(n, rng, min_path, wall_outside_map, max_tries=10000, **terrain):
    for _ in range(max_tries):
        view = generate_view(n, rng, wall_outside_map, **terrain)
        path = solve(view, n)
        # keep only samples where P can reach the edge of the view
        if len(path) >= min_path and ends_on_edge(path, n):
            return {
                "view": view,
                "target": {"row": TARGET[0], "column": TARGET[1]},
                "result": path,
            }
    raise RuntimeError(
        "Could not generate a sample with the requested constraints; "
        "try a lower --mountain-prob, --rivers or --min-path."
    )


def format_sample(s):
    """Pretty JSON with one view row per line (like the example)."""
    rows = ",\n".join(f"    {json.dumps(r)}" for r in s["view"])
    parts = [
        f'  "view": [\n{rows}\n  ]',
        f'  "target": {json.dumps(s["target"])}',
        f'  "result": {json.dumps(s["result"])}',
    ]
    return "{\n" + ",\n".join(parts) + "\n}"


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "-f",
        "--files",
        type=int,
        default=1,
        help="number of files to generate, one sample per file (default 1)",
    )
    ap.add_argument(
        "-o",
        "--output-dir",
        default="samples",
        help="directory to write the files into (default ./samples)",
    )
    ap.add_argument(
        "--prefix",
        default="sample",
        help="file name prefix, files are named <prefix>_001.json, ... (default 'sample')",
    )
    ap.add_argument(
        "-n",
        type=int,
        default=2,
        help="view distance from centre; view size is (2n+1)x(2n+1) (default 2)",
    )
    ap.add_argument(
        "--max-height",
        type=int,
        default=3,
        metavar="K",
        help="mountains have height 1..K (cells 'M1'..'MK'); 0 = no mountains (default 3)",
    )
    ap.add_argument(
        "--mountain-prob",
        type=float,
        default=0.3,
        help="approximate share of the map covered by mountains (default 0.3)",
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
        help="number of rivers ('R', impassable) crossing the map edge to edge (default 1)",
    )
    ap.add_argument(
        "--vision",
        type=int,
        default=2,
        metavar="N",
        help="full boards only: number of 'V' cells that widen the bot's view to 5x5 (default 2)",
    )
    ap.add_argument(
        "--teleports",
        type=int,
        default=2,
        metavar="N",
        help="full boards only: number of 'W' cells that teleport the bot to a random non-river cell (default 2)",
    )
    ap.add_argument(
        "--min-path",
        type=int,
        default=1,
        help="minimum length of 'result' (default 1, i.e. no empty paths)",
    )
    ap.add_argument(
        "--wall-outside-map",
        action="store_true",
        help="mark cells with negative row/column (outside the map) as 'X' (never walkable)",
    )
    ap.add_argument(
        "--board-size",
        type=int,
        nargs="+",
        default=None,
        metavar=("ROWS", "COLS"),
        help="generate full boards of size ROWS [COLS] instead of local views",
    )
    ap.add_argument("--seed", type=int, default=None, help="random seed")
    args = ap.parse_args()

    if args.files < 1:
        ap.error("-f/--files must be >= 1")
    if args.n < 1:
        ap.error("-n must be >= 1")
    if args.max_height < 0:
        ap.error("--max-height must be >= 0")
    if not 0.0 <= args.mountain_prob <= 1.0:
        ap.error("--mountain-prob must be between 0.0 and 1.0")
    if min(args.rivers, args.vision, args.teleports) < 0:
        ap.error("--rivers, --vision and --teleports must be >= 0")
    terrain = {
        "max_height": args.max_height,
        "mountain_prob": args.mountain_prob if args.max_height > 0 else 0.0,
        "mountain_style": args.mountain_style,
        "rivers": args.rivers,
    }
    specials = {"vision": args.vision, "teleports": args.teleports}  # full boards only

    os.makedirs(args.output_dir, exist_ok=True)
    rng = random.Random(args.seed)

    if args.board_size is not None:
        if len(args.board_size) == 1:
            rows = cols = args.board_size[0]
        elif len(args.board_size) == 2:
            rows, cols = args.board_size
        else:
            ap.error("--board-size accepts 1 (ROWS) or 2 (ROWS COLS) integers")
        samples = [
            make_board_sample(rows, cols, rng=rng, **terrain, **specials)
            for _ in range(args.files)
        ]
        prefix = "board" if args.prefix == "sample" else args.prefix
        save_board_samples(samples, args.output_dir, prefix=prefix)
        print(
            f"Generated {args.files} board file(s) in {os.path.abspath(args.output_dir)}"
        )
        return

    width = max(3, len(str(args.files)))

    for i in range(1, args.files + 1):
        sample = make_sample(
            args.n, rng, args.min_path, args.wall_outside_map, **terrain
        )
        path = os.path.join(args.output_dir, f"{args.prefix}_{i:0{width}d}.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(format_sample(sample) + "\n")

    print(f"Generated {args.files} file(s) in {os.path.abspath(args.output_dir)}")


if __name__ == "__main__":
    main()
