# generate_sample.py

Generates grid-view samples as JSON files, one sample per file.

## Usage

```bash
python generate_sample.py -f 10
```

Creates `samples/sample_001.json` ... `samples/sample_010.json`.

## Arguments

| Argument | Description | Default |
|---|---|---|
| `-f`, `--files` | Number of files to generate | `1` |
| `-o`, `--output-dir` | Folder to write the files into (created if missing) | `samples` |
| `--prefix` | File name prefix (`<prefix>_001.json`, ...) | `sample` |
| `-n` | View distance from the center; the view is `(2n+1) x (2n+1)` | `2` |
| `--max-height` | Mountains have height `1..K` (cells `M1`..`MK`). `0` = no mountains | `3` |
| `--mountain-prob` | Approximate share of the map covered by mountains (needs `--max-height`) | `0.3` |
| `--mountain-style` | `ridge` = cone-shaped ranges with climbable slopes, `random` = heights jump from cell to cell | `ridge` |
| `--rivers` | Number of impassable rivers (`R`) crossing the map edge to edge | `1` |
| `--vision` | Full boards only: number of `V` cells that widen the bot's view to 5x5 | `2` |
| `--teleports` | Full boards only: number of `W` cells that teleport the bot to a random non-river cell | `2` |
| `--board-size` | Generate full `ROWS [COLS]` boards instead of local views | off |
| `--min-path` | Minimum length of `result` | `1` |
| `--wall-outside-map` | Mark cells with negative row/column (outside the map) as `X` (never walkable) | off |
| `--seed` | Random seed, for reproducible output | none |

Examples:

```bash
python python_code/generate_sample.py -f 100 -n 3 -o samples/7x7      # 100 files, 7x7 views, in ./out
python python_code/generate_sample.py -f 5 --seed 42          # same files on every run
python python_code/generate_sample.py -f 50 --prefix train    # train_001.json, ...
# mountains up to height 4, 2 rivers, full 50x50 boards
python python_code/generate_sample.py -f 20 --board-size 50 --max-height 4 --rivers 2 --vision 3 --teleports 2 -o samples/terrain_50x50
```

## JSON format

```json
{
  "view": [
    ["1", "1", "0"],
    ["0", "P", "0"],
    ["0", "1", "0"]
  ],
  "target": {"row": 10, "column": 10},
  "result": [1, 2]
}
```

| Field | Description |
|---|---|
| `view` | `(2n+1) x (2n+1)` grid. `"P"` is the player, always at the center and at absolute position (0, 0). `"0"` is free ground, `"M<h>"` a mountain of height `h`, `"R"` a river, `"X"` outside the map. |
| `target` | Always row 10, column 10. |
| `result` | Shortest *legal* path from `P` to the reachable cell closest to the target, as a list of moves. |

### Terrain rules

* There are no walls: the old wall `1` is simply a mountain of height 1 (`M1`).
* The bot can never enter a river (`R`) or leave the map (`X`) - it cannot swim.
* A move from height `a` to height `b` is legal only if `|b - a| <= 1`. Ground is height 0, so ground -> `M1` -> `M2` is fine, but ground -> `M2` or `M3` -> ground is not.
* Full boards can also hold `V` (vision: the view becomes 5x5) and `W` (teleporter: jump to a random non-river cell). They are placed on ground the player can walk to; `W` cells never lie on the stored shortest route, so every board is solvable without teleporting.
* Generated full boards are always solvable under these rules (the generator opens a ford / pass where needed, changing as few cells as possible).

Moves in `result`:

| Value | Direction |
|---|---|
| `0` | up |
| `1` | right |
| `2` | down |
| `3` | left |