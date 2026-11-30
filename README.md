# Treasure Finding

A grid-navigation bot, sample generator, and evaluation/training harness in Python. The bot navigates unknown grids toward a target using only a local sensor view (`3×3`, `5×5`, `7×7`, ...) and an accumulating `known_map` with frontier-based BFS.

## Project Structure

```text
treasure-finding/
├── python_code/
│   ├── bot.py              # Bot abstract base class and BasicBot implementation
│   ├── evaluate_bot.py     # Evaluate and train bots on view samples or full boards
│   ├── generate_sample.py  # Generate local-view or full-board JSON samples
│   ├── state_const.py      # DIRS, START, State, and Episode dataclasses
│   └── GENERATE_SAMPLE.md  # Detailed docs for generate_sample.py
└── samples/
    ├── 3x3/, 5x5/, 7x7/, 9x9/         # Single-view sample JSON files
    ├── boards_10x10/, boards_100x100/ # Full-board sample JSON files
    └── map/                           # Map data CSV
```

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

## Conventions

- **Directions**: `0` = up, `1` = right, `2` = down, `3` = left (`DIRS` in `python_code/state_const.py`)
- **Grid cells**: `"0"` = free, `"1"` = wall, `"P"` = player/start, `"T"` = target (on full boards), `"?"` = unknown
- **Custom bots**: Subclass `Bot` in `python_code/bot.py` and implement `build_inputs(state)`, `predict(inputs)`, `accuracy(...)`, and optionally `training(evaluate_fn, steps)`.
