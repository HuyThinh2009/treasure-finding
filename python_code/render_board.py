"""Show a board (mountain heights, rivers, walls) and optionally the path the bot takes.

Terminal legend:  .  ground   #  wall   ~  river   1-9  mountain height (A=10, B=11 ...)
                  S  start    T  target  *  cells the bot walked through

Usage
  python render_board.py samples/terrain_20x20/board_001.json --run
  python render_board.py --board-size 25 --max-height 4 --rivers 2 --wall-prob 0.1 --seed 3 --run
  python render_board.py --board-size 30 --max-height 5 --rivers 1 --run --html board.html
"""

import argparse
import html
import json
import random

from evaluate_bot import load_bot, run_board_episode
from generate_sample import MOUNTAIN_STYLES, make_board_sample
from state_const import DIRS
from terrain import cell_height


def symbol(cell):
    h = cell_height(cell)
    if cell == "1":
        return "#"
    if cell == "R":
        return "~"
    if cell in ("P",):
        return "S"
    if cell == "T":
        return "T"
    if h == 0:
        return "."
    return str(h) if h < 10 else chr(ord("A") + h - 10)


def walked_cells(start, path):
    r, c = start
    cells = {(r, c)}
    for d in path:
        r, c = r + DIRS[d][0], c + DIRS[d][1]
        cells.add((r, c))
    return cells


def render_text(board, walked=()):
    lines = []
    for r, row in enumerate(board):
        lines.append(
            " ".join(
                "*" if (r, c) in walked and cell not in ("P", "T") else symbol(cell)
                for c, cell in enumerate(row)
            )
        )
    return "\n".join(lines)


def render_html(board, walked=()):
    def colour(cell):
        h = cell_height(cell)
        if cell == "1":
            return "#222"
        if cell == "R":
            return "#3b82f6"
        if h == 0:
            return "#f1ead8"
        shade = max(0, 200 - 28 * h)  # taller = darker
        return f"rgb({shade},{shade - 20 if shade > 20 else 0},{shade - 60 if shade > 60 else 0})"

    rows = []
    for r, row in enumerate(board):
        tds = []
        for c, cell in enumerate(row):
            mark = {"P": "S", "T": "T"}.get(cell, "")
            border = "outline:2px solid #e11d48;outline-offset:-2px;" if (r, c) in walked else ""
            label = mark or (str(cell_height(cell)) if cell.startswith("M") else "")
            tds.append(
                f'<td title="{html.escape(cell)}" style="background:{colour(cell)};{border}">{label}</td>'
            )
        rows.append("<tr>" + "".join(tds) + "</tr>")
    return (
        "<!doctype html><meta charset=utf-8><title>treasure board</title>"
        "<style>td{width:22px;height:22px;text-align:center;font:12px monospace;color:#fff}"
        "table{border-collapse:collapse}</style>"
        "<p>Ground = cream, river = blue, wall = black, mountains darker with height; red outline = bot path.</p>"
        "<table>" + "".join(rows) + "</table>"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", help="board JSON file (omit to generate one)")
    ap.add_argument("--board-size", type=int, nargs="+", default=[20], metavar=("ROWS", "COLS"))
    ap.add_argument("--wall-prob", type=float, default=0.1)
    ap.add_argument("--max-height", type=int, default=3, metavar="K")
    ap.add_argument("--mountain-prob", type=float, default=0.25)
    ap.add_argument("--mountain-style", choices=MOUNTAIN_STYLES, default="ridge")
    ap.add_argument("--rivers", type=int, default=1)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--run", action="store_true", help="run the bot and mark its path")
    ap.add_argument("-b", "--bot", default=None, help="module:ClassName (default BasicBot)")
    ap.add_argument("--view-size", type=int, default=5)
    ap.add_argument("--html", metavar="FILE", help="also write a coloured HTML view")
    args = ap.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            sample = json.load(f)
    else:
        rows, cols = (args.board_size * 2)[:2]
        sample = make_board_sample(
            rows, cols, wall_prob=args.wall_prob, rng=random.Random(args.seed),
            max_height=args.max_height, mountain_prob=args.mountain_prob,
            mountain_style=args.mountain_style, rivers=args.rivers,
        )
    board = sample["board"]
    start = (sample["start"]["row"], sample["start"]["column"])
    target = (sample["target"]["row"], sample["target"]["column"])

    walked = set()
    if args.run:
        ep = run_board_episode(load_bot(args.bot), board, start, target, (args.view_size - 1) // 2)
        walked = walked_cells(start, ep.path)
        print(f"bot: {ep.stop_reason}, {len(ep.path)} moves (shortest legal path: {len(sample['result'])})\n")
    print(render_text(board, walked))
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(render_html(board, walked))
        print(f"\nwrote {args.html}")


if __name__ == "__main__":
    main()
