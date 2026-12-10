# CODE_AGENTS

Editing and writing rules for this repository. The file contains two independent rule sets. The first set governs code. The second set governs theory notes and readme-style documentation.

## 1. Code

## 1.1 General

- Understand the existing code and the broader problem before modifying it.
- Prefer the simplest correct solution, but think beyond the immediate patch.
- Generalize a concept only when it is genuinely shared or likely to be reused.
- Reuse existing functionality and avoid unrelated refactors.
- Ask about the broader design or intended use when it materially affects the right abstraction.

## 1.2 Style

- Match the repository's established convention for indentation, layout, and alignment, unless the tooling (formatter, linter, or language standard) requires otherwise. Where no convention exists, choose one scheme, typically tabs or four spaces, and apply it consistently.
- Keep code compact, readable, and logically structured.
- Use descriptive mathematical, physical, or algorithmic names.
- Align related assignments, declarations, and type annotations where it aids readability.

## 1.3 Comments and docstrings

- Write comments and docstrings in clear, precise, compact language with short sentences. Avoid undefined buzzwords and unnecessarily ornate phrasing.
- Start a docstring with the signature and a one-line statement of purpose. Then state the conventions, assumptions, and the return value.
- Order every docstring as: general description, then a `Parameters` section, then the remaining sections. The `Parameters` header is underlined with dashes on the next line. Each parameter is `<name> : <type>` followed by an indented description. Further sections (`Returns`, `Notes`) follow the same header-and-underline form.

```
"""
<general description>

Parameters
----------
<name> : <type>
    <what it is: meaning, shape, units, conventions>
...

Returns
-------
<type>
    <what it is>
"""
```
- In scientific or numerical code, state the mathematical or physical setting and define notation before use. Record units, normalizations, and basis, sign, or ordering conventions explicitly.
- Distinguish exact results from approximations, heuristics, and assumptions.
- Comments explain reasoning, mathematics, assumptions, and non-obvious behavior. They do not restate what the code trivially does.
- Keep docstrings concise. Document substantial new concepts or mathematics in the readme instead of the docstring.

## 1.4 Design

- Do not overengineer.
- Generalize around meaningful concepts, shared behavior, and expected extension points.
- Avoid unnecessary wrappers, tiny helpers, duplicated functionality, deep hierarchies, and premature configuration machinery.
- Prefer coherent implementations over excessive fragmentation.
- Before adding an abstraction, understand what concept it represents and why it is useful.

## 1.5 Correctness

- Correctness and clarity take priority over elegance.
- For scientific or numerical code, preserve conventions and assumptions explicitly and use stable formulations.
- Distinguish exact results, approximations, heuristics, and assumptions.
- Never fabricate results, benchmarks, or claims.

## 1.6 Tests

- Test only crucial behavior: core workflows, important invariants, meaningful edge cases, and realistic regressions.
- Do not add tests merely for coverage or trivial implementation details.
- Prefer a few meaningful tests over many superficial ones.

## 2. Theory notes and readmes

## 2.1 Prose

- Write clear, precise, compact scientific prose in a Physical Review-style tone.
- Keep sentences short and declarative. Split clauses that pile up commas, parentheses, or subordinate phrases into separate sentences.
- Avoid first-person pronouns unless the writing intends them.
- Avoid undefined buzzwords, rhetorical flourish, and unnecessarily over-intellectual language. Prefer the plain, standard scientific term.
- Use connected prose. State the problem and its setting, define the relevant objects, then introduce the results.
- Prefer to resolve the requested point and stop. Do not pad with generic introductions, summaries, or motivational filler.

## 2.2 Mathematics

- Inline mathematics uses $...$. Display mathematics uses $$...$$ on separate lines.
- Define every symbol before or at its first use. Reuse existing notation and never silently rename symbols.
- Display equations finish with either `\;.` or `\;,` depending on whether the sentence ends or continues. Do not introduce a display equation with a colon.
- Check signs, normalization factors, dimensions, operator ordering, Hermiticity, basis conventions, index ranges, and limiting cases.
- Distinguish definitions, exact identities, approximations, asymptotic statements, heuristics, and conjectures.

## 2.3 Claims and references

- Treat scientific claims conservatively. State the range of validity when known, and avoid overstating generality.
- Never fabricate papers, authors, journals, identifiers, equation numbers, or quotations. If a source cannot be verified, say so explicitly.

## 2.4 Formatting

- Use the plain ASCII hyphen `-` for dashes. Never use Unicode em or en dashes.
- Use `- ` prefixed bullets with no leading spaces. Never use `*` for bullets.
- For tables use GitHub-flavored markdown with a header row, a delimiter row, and a blank line above the table.
- Prefer Mermaid diagrams for flows, phase spaces, and conceptual schemas when a diagram clarifies complex relationships.
- Render math inside Mermaid flowchart and sequence diagrams by wrapping the expression in `$$...$$` inside the node or edge label (KaTeX, Mermaid 10.9+). Do not use single `$...$`.
- I don't care if the line is longer, as long as it's not too long you can keep inline - I prefer this rather than very long files...

## 3. API index

Use these before writing a logger or a print helper. Both import paths expose the same objects:
`general_log` and `general_log.log`.

### Construction and levels

| Function or attribute | Use |
| --- | --- |
| `get_global_logger(**kwargs)` | One process-wide logger; first call constructs it. |
| `get_logger(**kwargs)` | New uncached `Logger`. |
| `Logger(name, logfile=, lvl=, append_ts=, use_ts_in_cmd=, max_bytes=, console=, html=)` | Standalone logger. |
| `logger.set_level(level)`, `logger.level`, `logger.verbose` | Change and inspect the level. |
| `coerce_level(level)` | Convert int, name or letter to a logging int. |
| `logger.set_html(bool)` | Switch notebook HTML blocks on or off. |
| `logger.handler_added` | Whether file output was attached. |

`PYLOGLEVEL`, `PYLOGFILE`, `PYLOGCOLORS` and `NO_COLOR` set the level, file, colors and color opt-out.

### Messages

| Method or attribute | Use |
| --- | --- |
| `logger.debug`, `info`, `warning`, `error`, `exception` | One message at that level. |
| `logger.say(*args, end=True, ...)` | Several messages as lines, or joined with spaces. |
| `logger.print(msg, lvl=0)` | Formatted text without a log level. |
| `logger.title(text, desired_size=50, fill="=", ...)` | Centered title. |
| `logger.block(lines, lvl=0, log="info", ...)` | Several lines with one timestamp and level. |
| `logger.table(rows, header=None, align="left", separator=" ", ...)` | Auto-width columns with a header rule. |
| `logger.breakline(n)` | `n` blank lines. |
| `logger.colorize(text, color)` | Wrap text in an ANSI color. |

Every message accepts `lvl` (indentation), `color`, and, where listed in the signature, `bare=True`,
`column_width`, `align` and `separator`. `bare=True` writes only the message, for lines other tools parse.

### Progress, timing and files

| Function or attribute | Use |
| --- | --- |
| `logger.progress(iterable=None, backend="auto", **tqdm_kwargs)` | Native tqdm bar; `set_postfix`, `update`, context manager. |
| `logger.timing` | Decorator that logs start and duration. |
| `logger.timed(name, lvl=0, ...)` | Context manager that logs start, duration and failure. |
| `Timer()` | Accumulating wall time per named phase; feeds `log_timing_summary`. |
| `log_timing_summary(logger, phases, total_duration=, ...)` | Phase table with a Total row and a mismatch warning. |
| `print_arguments(parser, logger=None, ...)` | Argparse options as a table. |
| `logger.configure(directory)` | Move file output at runtime. |
| `logger.capture_warnings(lvl=1)` | Send every Python warning to this logger (process-wide `warnings.showwarning`). |
| `logger.close()` | Flush and detach handlers. |
| `with logger:` | Context manager that closes on exit. |
| `default_log_dir(app)` | Per-user log directory for the platform. |

### Print helpers

| Function | Use |
| --- | --- |
| `printV(what, v=True, tabulators=0)` | Print only when a flag is true. |
| `printJust(stream, elements, width, ...)` | Fixed-width columns. |
| `printDictionary(mapping)` | `"key: value, ..."` one-liner. |
| `print_tab(lvl)` | Indentation string. |
| `Colors(name)` | Callable ANSI color wrapper. |
| `StripAnsiFormatter` | Logging formatter that removes ANSI codes. |

### C++ (`cpp/include/general_log/log.hpp`)

| Name | Use |
| --- | --- |
| `general_log::get_global_logger()` | One process-wide logger on `std::cout`; first call constructs it. |
| `general_log::Logger(stream, level)` | Logger on another stream. |
| `logger.debug`, `info`, `warning`, `error`, `log(level, msg, lvl)` | One line at that level, with the indentation `lvl`. |
| `logger.set_level(level)`, `logger.level()` | Change and inspect the level. |
| `Level`, `parse_level(text)`, `level_from_env()`, `timestamp()`, `print_tab(lvl)` | Levels with the numbers of `logging`, the reading of `PYLOGLEVEL`, the time stamp and the indentation of the Python logger. |

The line format, the level names, `PYLOGLEVEL` and `print_tab` must stay equal to the Python side. `cpp/tests/log.cpp` checks them.

### JAX setup (`general_log.runtime`)

| Function | Use |
| --- | --- |
| `configure_jax(x64=, platform=, cache_dir=, preallocate=, memory_fraction=, matmul_precision=, debug_nans=, host_devices=)` | Precision (JAX and NetKet), the only backend, the persistent compilation cache, GPU memory, float32 matmul precision, NaN checks and fake CPU devices. Call it before NetKet is imported and before the first array exists. |

### Run folders (`general_log.run`)

One folder per run: `<name>.h5` (arrays, and the metadata categories `run`, `parameters`, `results`, `format` as attributes) with its copy `<name>.json` of the metadata. Code reads the `.h5`; the `.json` is for people and agents to check a run quickly. NumPy and h5py are imported only by the functions that write or read HDF5.

| Function or attribute | Use |
| --- | --- |
| `existing_run(folder, result, if_exists, keep=False)` | Rule `stop`, `overwrite` or `new` (`IF_EXISTS`) for a finished run in the folder; returns the folder, the kept run, the action and `stop`. |
| `finished(folder, result)` | Whether the attribute `run` of the HDF5 result file says `status = "done"`. |
| `clear_run(path, folders=())` | Remove the data, metadata, log and pickle files, `figdata/` and the subfolders named or matched by `folders`. |
| `Run(folder, meta)`, `run.closed(status)` | A started run and its category `run` with the end time. |
| `write_config(path, config, git=)` | `config.json`, merged into an existing file. |
| `save_result(path, name, arrays, **categories)` | `<name>.h5` and `<name>.json`, safe against interrupts. |
| `save_history(path, history, run=, results=)` | `history.json` and `history.h5`, one column per scalar. |
| `with History(run, stages, period=60.0) as history:`, `history.update()` | The history of a run in progress: rewritten at most once per `period` seconds, and with the status `stopped` or `failed` when the block ends with an exception. |
| `read_h5(path, keys=None)` | The datasets by their full key and the attributes (lists and dictionaries decoded from JSON) of a file of `save_result` or of figure data. |
| `write_figure(run, name, arrays, git=, **attrs)`, `read_figure(root, name)`, `write_groups(path, groups)` | Figure data `figdata/<name>/<name>.h5`, and the data file of a drawn figure. |
| `write_json(path, payload)`, `json_dumps(payload)`, `write_atomically(path, data)` | Stable JSON and atomic writes. |
| `write_job(folder, git=)` | `job.txt`: the job, script, host, date, code revision and Slurm log. |
| `git_revision(path)`, `now_iso()`, `folder_size_gib(folder)` | Code revision, ISO time stamp, folder size in GiB. |
| `exit_with(main)` | Run `main()`, print the exit status as the last stamped line, exit with it. |

`stamped(text)` (package level) prints a line after the time stamp of the log, for a preview or an exit status.

### Formatted output

- `logger.table` sizes columns to the widest entry. `column_width` in `info`, `say` and the other message
  methods gives minimum widths instead, with `align` per column and `separator` between them.
- File output strips ANSI codes, creates the directory private and rotates when `max_bytes` is set.
- In a Jupyter kernel the logger writes plain stream text by default, which collapses and scrolls. `html=True`
  shows each record as one monospace HTML block, so padded columns line up.
