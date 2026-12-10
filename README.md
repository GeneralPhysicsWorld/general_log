# General Log

Console and file logging for Python on top of the standard `logging` module: levels, colors, indentation, column layout, tables, timing and progress bars. Python 3.10+, no required dependencies. Use it as a pip package or as a git submodule.

## Install

```bash
pip install -e .
git submodule add https://github.com/your-org/general_log vendor/general_log   # or vendored
```

Extras: `general-log[progress]` (tqdm), `general-log[notebook]` (tqdm and ipywidgets), `general-log[color]` (colorama on Windows), `general-log[run]` (NumPy and h5py, for the run folders of `general_log.run`).

## Quick start

`get_global_logger()` returns one logger per process. `Logger(name="app")` creates a standalone one.

```python
from general_log import get_global_logger

logger = get_global_logger()
logger.info("Hello, world!")        # 17_09_2026_17-19-34 [INFO] Hello, world!
```

- `use_ts_in_cmd=False` drops the console timestamp.
- `bare=True` on `info`, `debug`, `warning`, `error` or `say` writes only the message, for lines that other tools parse.

## Levels

The default level is INFO. Set it with `get_global_logger(lvl="debug")`, `logger.set_level("debug")` or `PYLOGLEVEL=warning`. `logger.level` gives the level as an int, and `logger.verbose` is true when DEBUG is recorded.

## Messages

```python
logger.say("Loading data", "Preprocessing")             # two lines; end=False joins them
logger.title("Training", desired_size=50, fill="=")     # [INFO] =====Training=====
logger.info("Inner detail", lvl=1)                      # [INFO] 	->Inner detail

@logger.timing                                          # debug lines before and after the call
def train(): ...

with logger.timed("train"):                             # started / finished in X s / failed after X s
    ...
```

## Columns and tables

Pass a list as the message and `column_width` (one int, or one per column), `align` (`left`, `right`, `center`) and `separator`. Widths are minimums, ANSI codes do not count, and long values are not cut.

```python
logger.info(["arm", "energy", "variance"], column_width=(20, 14, 12))
logger.info(["rbm/iite", "-1.234567", "2.30e-06"], column_width=(20, 14, 12), align=("left", "right", "right"), lvl=1)
```

`logger.table(rows, header=None, align="left", separator=" ", lvl=0, color=None)` sizes the columns to the widest entry and puts a dashed rule under the header. `logger.block(lines, lvl=0, log="info")` logs several lines as one record.

```python
logger.table([["rbm/ite", "ns_8192"], ["rbm/iite/pow_1", "ns_8192"]], header=["arm", "sampling"])
```

In a Jupyter kernel the logger writes plain stream text by default. Jupyter joins it into one output that scrolls and collapses, but draws it in a proportional font, so padded columns do not line up. `html=True` (or `logger.set_html(True)`) shows each record as one monospace HTML block instead. Terminals and log files are not affected.

## Progress bars

`logger.progress(...)` returns a `tqdm` bar: notebook widgets when available, else a terminal bar (`backend="notebook"` or `"terminal"` forces one). Keyword arguments go to tqdm. Log messages use `tqdm.write` while a bar is active, and bar refreshes do not go to the log file.

```python
with logger.progress(range(100), desc="Training", unit="step") as steps:
    for step in steps:
        steps.set_postfix(loss=f"{train_step(step):.3e}")
```

## File output

```python
logger = Logger(name="app", logfile="run")                  # ./log/run.log
logger = Logger(name="app", logfile="run", append_ts=True)  # ./log/run_17_09_2026_17-19-34.log
```

- The file starts with a header: time, user, machine and Python version. ANSI codes are stripped.
- The directory is created `0700` and the file `0600`. If the file cannot be created, the logger warns and continues on the console only. `logger.handler_added` tells which case applies.
- `configure(directory)` moves the file. `close()` flushes and detaches the handlers.
- `capture_warnings(lvl=1)` sends every Python warning to the logger as a warning line, so it reaches the log file. The hook is process-wide: the last logger that calls it receives the warnings.

For a long-lived application, `default_log_dir(app)` gives the per-user log directory (`%LOCALAPPDATA%\<app>\logs`, `~/Library/Logs/<app>`, or `$XDG_STATE_HOME/<app>/logs`). `max_bytes` makes sessions append to one file that rotates at that size, with three older copies. `console=False` gives a file-only logger, for example under curses.

```python
logger = Logger(name="app", logfile=f"{default_log_dir('app')}/app.log", max_bytes=1_000_000, console=False)
```

## Colors

Each level has a color, and `color="cyan"` colors one message. Colors are on for a TTY only. `NO_COLOR` turns them off. `PYLOGCOLORS=1` or `0` overrides both.

## Helpers

```python
printV("detail", v=verbose)                              # print gated on a flag
printJust(sys.stdout, elements=[1.0, 2.5], width=10)     # fixed-width columns
printDictionary({"lr": 1e-3, "epochs": 10})              # "lr: 1e-3, epochs: 10"

timer = Timer()
with timer("train"):                                     # repeated phases add up
    ...
log_timing_summary(logger, timer, total_duration=elapsed)
```

`print_arguments` logs the options of an `argparse` parser as a table. `log_timing_summary` adds a Total row and warns when `total_duration` differs from the sum of the phases.

## Environment variables

| Variable | Effect |
| --- | --- |
| `PYLOGCOLORS=1` / `0` | Force console colors on or off. |
| `NO_COLOR` | Turn console colors off (https://no-color.org). |
| `PYLOGFILE=<path>` | Log file when no `logfile` is given. |
| `PYLOGLEVEL=<level>` | Level when no `lvl` is given. |

Section 3 of `AGENTS.md` lists every public function, `Logger` method and environment variable by task.

## C++

The header-only C++20 file `cpp/include/general_log/log.hpp` writes the same lines, `dd_mm_yyyy_HH-MM-SS [INFO] message`, so the output of C++ and Python programs reads alike. Add `cpp/include` to the include path.

```cpp
#include <general_log/log.hpp>

auto& logger = general_log::get_global_logger();    // one logger per process, on std::cout
logger.info("Hello, world!");                       // 17_09_2026_17-19-34 [INFO] Hello, world!
logger.warning("not converged", 1);                 // 17_09_2026_17-19-34 [WARNING] 	->not converged
```

- The levels are `Debug`, `Info`, `Warning` and `Error`, with the numbers of the Python `logging` module. `PYLOGLEVEL` sets the default level, and `set_level` changes it.
- `general_log::Logger logger(stream, level)` writes to another stream. A mutex keeps the lines of concurrent threads whole.
- The C++ logger has no colors, files, tables or progress bars.
- `cpp/tests/log.cpp` checks the line format, the level filter and the level names.

## Development

```bash
pip install -e ".[dev,run]"
pytest
mypy general_log
```

## License

MIT. See [LICENSE](LICENSE).
