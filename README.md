# Treasure Finding

A grid-navigation bot, sample generator, and evaluation/training harness in Python. The bot navigates unknown grids toward a target using only a local sensor view (`3×3`, `5×5`, `7×7`, ...) and an accumulating `known_map` with frontier-based planning that respects mountain heights and rivers.

## Project Structure

```text
treasure-finding/
├── python_code/
│   ├── bot.py              # Bot abstract base class and BasicBot implementation
│   ├── evaluate_bot.py     # Evaluate and train bots on view samples or full boards
│   ├── generate_sample.py  # Generate local-view or full-board JSON samples (walls, mountains, rivers)
│   ├── render_board.py     # Print / export a board and the path the bot walks
│   ├── terrain.py          # Cell tokens, mountain heights and the movement rule
│   ├── state_const.py      # DIRS, START, State, and Episode dataclasses
│   └── GENERATE_SAMPLE.md  # Detailed docs for generate_sample.py
├── tests/                  # unittest suite for the terrain rules, generator, harness and bot
└── samples/
    ├── 3x3/, 5x5/, 7x7/, 9x9/         # Single-view sample JSON files
    ├── boards_10x10/, boards_100x100/ # Full-board sample JSON files
    ├── terrain_7x7/, terrain_20x20/, terrain_50x50/  # Samples with mountains + rivers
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

When `--board-size` is used, `evaluate_bot.py` generates solvable boards (guaranteed path from random `start` to random `target`), saves them as JSON files in `samples\boards_<ROWS>x<COLS>` before running, and restricts the bot to a `--view-size` window (`3` for `3×3`, `5` for `5×5`) while updating `state.known_map` each step:

```powershell
# Generate 20 10x10 boards, save them, and evaluate with a 5x5 view
python python_code\evaluate_bot.py --board-size 10 --num-boards 20 --view-size 5

# Rectangular 8x12 boards with a 3x3 view and training
python python_code\evaluate_bot.py --board-size 8 12 --num-boards 20 --view-size 3 --train --steps 10

# Re-run or train on previously saved boards
python python_code\evaluate_bot.py -s samples\boards_100x100 --view-size 5
```

Useful flags:
- `--boards-dir DIR`: Custom directory for saved board JSONs (or `--no-save-boards` to skip saving)
- `--wall-prob 0.3`: Wall density for generated boards
- `--seed 42`: Reproducible board generation
- `-v` / `-vf`: Print per-sample/board results (all or failed only)
- `-b module:ClassName`: Load a custom `Bot` subclass

### 3. Generate sample files only

See [GENERATE_SAMPLE.md](python_code/GENERATE_SAMPLE.md) for all options:

```powershell
# Generate 50 local 7x7 view samples
python python_code\generate_sample.py -f 50 -n 3 -o samples\7x7

# Generate 20 full 10x10 board samples
python python_code\generate_sample.py -f 20 --board-size 10 -o samples\boards_10x10
```

## Mountains and rivers

Maps can contain more than walls:

| Cell | Meaning |
|---|---|
| `0` | free ground (height 0) |
| `1` | wall - never walkable |
| `R` | river - never walkable, the bot cannot swim |
| `M1` ... `Mk` | mountain of height `1..k` (`k` is set with `--max-height`) |

**Movement rule:** the bot may step to a neighbouring cell only if `|next_height - cur_height| <= 1`. Ground counts as height 0, so it can walk ground -> `M1` -> `M2` -> `M3` and back down, but it cannot jump from ground to `M2` or drop from `M3` to the ground. A bot that tries an illegal move stops with `hit_wall`, `hit_river` or `too_steep`.

```powershell
# 30x30 boards, mountains up to height 5, 2 rivers, little wall noise
python python_code\evaluate_bot.py --board-size 30 --num-boards 50 --max-height 5 --rivers 2 --wall-prob 0.1 --seed 1

# Change K later by changing the flag: --max-height 2 is gentle, --max-height 8 is very rugged
# Heights that jump randomly instead of forming climbable ranges:
python python_code\evaluate_bot.py --board-size 30 --max-height 3 --mountain-style random --rivers 1

# Look at a board and the route the bot takes (terminal, or --html board.html)
python python_code\render_board.py --board-size 25 --max-height 4 --rivers 2 --seed 3 --run
```

Generated boards are always solvable under the rule. Boards saved from `evaluate_bot.py` with terrain go to `samples/terrain_<ROWS>x<COLS>` so the classic `boards_*` folders are never overwritten. Without `--max-height` / `--rivers` generation is identical to before (same seeds give the same boards).

The bot reads its own height from `state.height` (the view shows `P` in the centre); `known_map` stores the real terrain token of every cell it has seen. `BasicBot` plans with A* over `known_map` using only legal moves. Set `BasicBot.PREFER_KNOWN_ROUTE = True` to make it always follow a fully known route instead of heading for the best unexplored spot (about 1% shorter paths, 3-6x slower).

## Conventions

- **Directions**: `0` = up, `1` = right, `2` = down, `3` = left (`DIRS` in `python_code/state_const.py`)
- **Grid cells**: `"0"` = free, `"1"` = wall, `"R"` = river, `"M<h>"` = mountain of height h, `"P"` = player/start, `"T"` = target (on full boards), `"?"` = unknown (see `terrain.py`)
- **Custom bots**: Subclass `Bot` in `python_code/bot.py` and implement `build_inputs(state)`, `predict(inputs)`, `accuracy(...)`, and optionally `training(evaluate_fn, steps)`.
