"""Show a board (mountain heights, rivers, special cells) and optionally the path the bot takes.

Terminal legend:  .  ground   ~  river   1-9  mountain height (A=10, B=11 ...)
                  S  start    T  target  V  vision pickup (view -> 5x5)   W  teleporter
                  *  cells the bot walked through   !  where a teleport dropped the bot

Usage
  python render_board.py samples/terrain_20x20/board_001.json --run
  python render_board.py --board-size 25 --max-height 4 --rivers 2 --seed 3 --run
  python render_board.py --board-size 30 --max-height 5 --rivers 1 --run --html board.html
"""

import argparse
import html
import json
import random

from bot import STRATEGIES
from evaluate_bot import load_bot, run_board_episode
from generate_sample import MOUNTAIN_STYLES, make_board_sample
from terrain import cell_height


def symbol(cell):
    h = cell_height(cell)
    if cell == "R":
        return "~"
    if cell == "P":
        return "S"
    if cell in ("T", "V", "W"):
        return cell
    if h == 0:
        return "."
    return str(h) if h < 10 else chr(ord("A") + h - 10)


def landings(trail):
    """Cells where a teleport dropped the bot: a step in the trail that is not to a neighbour."""
    return {
        b for a, b in zip(trail, trail[1:]) if abs(a[0] - b[0]) + abs(a[1] - b[1]) != 1
    }


def render_text(board, walked=(), landed=()):
    lines = []
    for r, row in enumerate(board):
        out = []
        for c, cell in enumerate(row):
            if (r, c) in landed:
                out.append("!")
            elif (r, c) in walked and cell not in ("P", "T", "V", "W"):
                out.append("*")
            else:
                out.append(symbol(cell))
        lines.append(" ".join(out))
    return "\n".join(lines)


def render_html(board, walked=()):
    def colour(cell):
        h = cell_height(cell)
        if cell == "R":
            return "#3b82f6"
        if cell == "V":
            return "#16a34a"
        if cell == "W":
            return "#9333ea"
        if h == 0:
            return "#f1ead8"
        shade = max(0, 200 - 28 * h)  # taller = darker
        return f"rgb({shade},{shade - 20 if shade > 20 else 0},{shade - 60 if shade > 60 else 0})"

    rows = []
    for r, row in enumerate(board):
        tds = []
        for c, cell in enumerate(row):
            mark = {"P": "S", "T": "T", "V": "V", "W": "W"}.get(cell, "")
            border = (
                "outline:2px solid #e11d48;outline-offset:-2px;"
                if (r, c) in walked
                else ""
            )
            label = mark or (str(cell_height(cell)) if cell.startswith("M") else "")
            tds.append(
                f'<td title="{html.escape(cell)}" style="background:{colour(cell)};{border}">{label}</td>'
            )
        rows.append("<tr>" + "".join(tds) + "</tr>")
    return (
        "<!doctype html><meta charset=utf-8><title>treasure board</title>"
        "<style>td{width:22px;height:22px;text-align:center;font:12px monospace;color:#fff}"
        "table{border-collapse:collapse}</style>"
        "<p>Ground = cream, river = blue, mountains darker with height, V = vision (green), W = teleporter (purple); red outline = bot path.</p>"
        "<table>" + "".join(rows) + "</table>"
    )


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("file", nargs="?", help="board JSON file (omit to generate one)")
    ap.add_argument(
        "--board-size", type=int, nargs="+", default=[20], metavar=("ROWS", "COLS")
    )
    ap.add_argument("--max-height", type=int, default=3, metavar="K")
    ap.add_argument("--mountain-prob", type=float, default=0.3)
    ap.add_argument("--mountain-style", choices=MOUNTAIN_STYLES, default="ridge")
    ap.add_argument("--rivers", type=int, default=1)
    ap.add_argument("--vision", type=int, default=2, help="number of V cells")
    ap.add_argument("--teleports", type=int, default=2, help="number of W cells")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--run", action="store_true", help="run the bot and mark its path")
    ap.add_argument(
        "-b",
        "--bot",
        default=None,
        help="module:ClassName (default: built-in bot of --strategy)",
    )
    ap.add_argument(
        "--strategy",
        choices=sorted(STRATEGIES),
        default="safe",
        help="safe = avoid teleporters, gamble = use them",
    )
    ap.add_argument(
        "--gamble-distance",
        type=int,
        default=0,
        help="gamble only while the treasure is this far away",
    )
    ap.add_argument(
        "--view-size", type=int, default=3, help="starting view size (3 = 3x3)"
    )
    ap.add_argument("--html", metavar="FILE", help="also write a coloured HTML view")
    args = ap.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            sample = json.load(f)
    else:
        rows, cols = (args.board_size * 2)[:2]
        sample = make_board_sample(
            rows,
            cols,
            rng=random.Random(args.seed),
            max_height=args.max_height,
            mountain_prob=args.mountain_prob,
            mountain_style=args.mountain_style,
            rivers=args.rivers,
            vision=args.vision,
            teleports=args.teleports,
        )
    board = sample["board"]
    start = (sample["start"]["row"], sample["start"]["column"])
    target = (sample["target"]["row"], sample["target"]["column"])

    walked, landed = set(), set()
    if args.run:
        rng = random.Random(args.seed)
        ep = run_board_episode(
            load_bot(args.bot, args.strategy, args.gamble_distance),
            board,
            start,
            target,
            (args.view_size - 1) // 2,
            rng=rng,
        )
        walked, landed = set(ep.trail), landings(ep.trail)
        extra = f", teleported {ep.teleports}x" if ep.teleports else ""
        extra += ", picked up vision" if ep.vision_picked else ""
        print(
            f"bot: {ep.stop_reason}, {len(ep.path)} moves{extra} "
            f"(shortest legal path: {len(sample['result'])})\n"
        )
    print(render_text(board, walked, landed))
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(render_html(board, walked))
        print(f"\nwrote {args.html}")


if __name__ == "__main__":
    main()
