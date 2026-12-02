# Treasure Finding

A grid-navigation bot, sample generator, and evaluation/training harness in Python. The bot navigates unknown grids toward a target using only a local sensor view (`3×3`, `5×5`, `7×7`, ...) and an accumulating `known_map` with frontier-based planning that respects mountain heights and rivers.

## Project Structure

```text
treasure-finding/
├── python_code/
│   ├── bot.py              # Bot abstract base class and BasicBot implementation
│   ├── evaluate_bot.py     # Evaluate and train bots on view samples or full boards
│   ├── generate_sample.py  # Generate local-view or full-board JSON samples (mountains, rivers, V / W cells)
│   ├── render_board.py     # Print / export a board and the path the bot walks
│   ├── terrain.py          # Cell tokens, mountain heights and the movement rule
│   ├── state_const.py      # DIRS, START, State, and Episode dataclasses
│   └── GENERATE_SAMPLE.md  # Detailed docs for generate_sample.py
├── tests/                  # unittest suite for the terrain rules, generator, harness and bot
└── samples/
    ├── 3x3/, 5x5/, 7x7/, 9x9/         # Single-view sample JSON files (mountains + rivers)
    ├── boards_10x10/, boards_100x100/ # Full-board sample JSON files
    ├── terrain_20x20/, terrain_50x50/ # More full boards (mountains, rivers, V and W cells)
    └── map/                           # Map data CSV
```

Run the tests with `python -m unittest discover -s tests -v`.

## Setup

Activate the virtual environment from the repository root (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
```

## Usage

### 1. Evaluate or train on local-view samples

```powershell
# Evaluate BasicBot on 7x7 view samples
python python_code\evaluate_bot.py -s samples\7x7

# Train weights with coordinate descent, then evaluate
python python_code\evaluate_bot.py -s samples\7x7 --train --steps 20
```

### 2. Generate and run on full-board maps (local view + `known_map`)

When `--board-size` is used, `evaluate_bot.py` generates solvable boards (guaranteed legal path from a random `start` to a random `target`), saves them as JSON files in `samples\terrain_<ROWS>x<COLS>` before running, and restricts the bot to a `--view-size` window (default `3` = `3×3`) while updating `state.known_map` each step:

```powershell
# Generate 20 10x10 boards, save them, and evaluate (3x3 view, widened to 5x5 by V cells)
python python_code\evaluate_bot.py --board-size 10 --num-boards 20

# Rectangular 8x12 boards with training
python python_code\evaluate_bot.py --board-size 8 12 --num-boards 20 --train --steps 10

# Re-run or train on previously saved boards
python python_code\evaluate_bot.py -s samples\boards_100x100
```

Useful flags:
- `--boards-dir DIR`: Custom directory for saved board JSONs (or `--no-save-boards` to skip saving)
- `--max-height K`, `--mountain-prob`, `--mountain-style`, `--rivers N`, `--vision N`, `--teleports N`: shape the generated boards (see below)
- `--seed 42`: Reproducible boards **and** reproducible teleport destinations (leave it out and teleports are different every run)
- `-v` / `-vf`: Print per-sample/board results (all or failed only)
- `--strategy safe|gamble`: Pick the built-in bot (see *Two built-in bots* below); `--gamble-distance N` tunes the gambler
- `-b module:ClassName`: Load a custom `Bot` subclass (overrides `--strategy`)

### 3. Generate sample files only

See [GENERATE_SAMPLE.md](python_code/GENERATE_SAMPLE.md) for all options:

```powershell
# Generate 50 local 7x7 view samples
python python_code\generate_sample.py -f 50 -n 3 -o samples\7x7

# Generate 20 full 10x10 board samples
python python_code\generate_sample.py -f 20 --board-size 10 --vision 2 --teleports 2 -o samples\boards_10x10
```

## Mountains, rivers and special cells

There are no walls any more - a wall was just a mountain of height 1, so the old `1` cell now means `M1` (walkable). Maps are made of:

| Cell | Meaning |
|---|---|
| `0` | free ground (height 0) |
| `M1` ... `Mk` | mountain of height `1..k` (`k` is set with `--max-height`) |
| `R` | river - never walkable, the bot cannot swim |
| `V` | **vision** - stepping on it widens the bot's view from 3x3 to 5x5 for the rest of the run |
| `W` | **teleporter** - stepping on it sends the bot to a random place |
| `P` / `T` | start / treasure (ground) |
| `X` | outside the map (only seen in views, never walkable) |

**Movement rule:** the bot may step to a neighbouring cell only if `|next_height - cur_height| <= 1`. Ground counts as height 0, so it can walk ground -> `M1` -> `M2` -> `M3` and back down, but it cannot jump from ground to `M2` or drop from `M3` to the ground. A bot that tries an illegal move stops with `hit_river`, `hit_edge` or `too_steep`.

**Teleporters are random on purpose.** The destination is drawn uniformly from every cell that is not a river (never the cell you stepped on), and arriving does not trigger anything, so teleports never chain. The bot still knows its true position, but it may land next to the treasure or in a pocket cut off by cliffs and rivers where the treasure can't be reached - the run then ends with stop reason `stuck` (unless another teleporter is reachable to try again). Boards are always solvable *without* teleporting: `W` cells are kept off one shortest route, and that route is what `result` stores. `V` and `W` cells appear on full boards only.

```powershell
# 30x30 boards: mountains up to height 5, 2 rivers, 3 vision cells, 2 teleporters
python python_code\evaluate_bot.py --board-size 30 --num-boards 50 --max-height 5 --rivers 2 --vision 3 --teleports 2 --seed 1

# Change K later by changing the flag: --max-height 2 is gentle, --max-height 8 is very rugged
# Heights that jump randomly instead of forming climbable ranges:
python python_code\evaluate_bot.py --board-size 30 --max-height 3 --mountain-style random

# No special cells at all
python python_code\evaluate_bot.py --board-size 30 --vision 0 --teleports 0

# The gambling bot: runs for teleporters, sometimes lucky, sometimes stranded
python python_code\evaluate_bot.py --strategy gamble --board-size 30 --num-boards 150 --seed 5

# Look at a board and the route the bot takes (terminal, or --html board.html)
python python_code\render_board.py --board-size 25 --max-height 4 --rivers 2 --seed 3 --run
```

Terminal legend of `render_board.py`: `.` ground, `~` river, digits = mountain height, `V` vision, `W` teleporter, `*` the bot's path, `!` where a teleport dropped it.

Generated boards are always solvable under the rule (the generator opens a ford / pass where needed, changing as few cells as possible). The old `--wall-prob` option is gone; `evaluate_bot.py` prints how many boards used teleporters and how many of those still reached the treasure.

### Two built-in bots

Both read their own height from `state.height` and plan with A* over `known_map` using only legal moves; both grab a `V` cell when one is within `VISION_DETOUR` (8) steps. They differ only in how they treat teleporters:

| `--strategy` | Class | Behaviour |
|---|---|---|
| `safe` (default) | `SafeBot` | Never steps on a `W`. Success never depends on luck. |
| `gamble` | `GambleBot` | Runs for the nearest known `W`. `--gamble-distance N` makes it gamble only while the treasure is at least `N` cells away (default `0` = always). |

Same 200 boards (30x30, `--seed 5`):

| Bot | Reached treasure | Teleported on | Won after teleporting |
|---|---|---|---|
| `safe` | 100% | 0 boards | - |
| `gamble` (distance 0) | 90% | 47 boards | 27 |
| `gamble --gamble-distance 15` | 99% | 19 boards | 18 |
| `gamble --gamble-distance 30` | 99.5% | 3 boards | 3 |

`BasicBot` (the base class) behaves like `SafeBot` except that it gambles on a `W` as a last resort, when it has no route and nothing left to explore. Set `BasicBot.PREFER_KNOWN_ROUTE = True` to make it follow a fully known route instead of heading for the best unexplored spot (about 1% shorter paths, 3-6x slower). Use `-b module:ClassName` for your own bot.

## Conventions

- **Directions**: `0` = up, `1` = right, `2` = down, `3` = left (`DIRS` in `python_code/state_const.py`)
- **Grid cells**: `"0"` = free, `"M<h>"` = mountain of height h (`"1"` is the old name of `"M1"`), `"R"` = river, `"V"` = vision, `"W"` = teleporter, `"X"` = outside the map, `"P"` = player/start, `"T"` = target (on full boards), `"?"` = unknown (see `terrain.py`)
- **Custom bots**: Subclass `Bot` in `python_code/bot.py` and implement `build_inputs(state)`, `predict(inputs)`, `accuracy(...)`, and optionally `training(evaluate_fn, steps)`.
