r"""
Run folders: one folder per run, HDF5 files with their metadata as attributes, written so that an interrupt never leaves a half-written file.

A run folder holds ``<name>.h5`` (the arrays, and the metadata in categories such as ``run``, ``parameters``, ``results`` and ``format`` as
attributes) with its copy ``<name>.json`` of the metadata, ``history.{h5,json}`` (one row per step), ``config.json`` (the arguments),
``job.txt`` (the job that wrote it), and figure data ``figdata/<figure>/<figure>.h5`` (exactly what one figure draws). Code reads the
``.h5`` files; the ``.json`` copies are for people and agents to check a run quickly. A run is finished when the attribute ``run`` of its
result file says ``status = "done"``. NumPy and h5py are imported when a function needs them, so the logging part of the package keeps no
dependency.

-----------------------------------------------
Author            : Maks Kliczkowski
File              : run.py
-----------------------------------------------
"""

from __future__ import annotations

import dataclasses
import enum
import functools
import json
import os
import platform
import subprocess
import sys
from collections.abc    import Callable
from pathlib            import Path
from typing             import Any, NamedTuple

from .runtime           import _BYTES_PER_GIB

# -------------------------------------------

FORMAT                  = "run/1"
IF_EXISTS               = ("stop", "overwrite", "new")

# -------------------------------------------
# Time, code and job
# -------------------------------------------


def now_iso() -> str:
    """The local time with its UTC offset, to the second, in ISO 8601 (``2026-12-07T14:03:22+01:00``)."""
    from datetime import datetime

    return datetime.now().astimezone().isoformat(timespec="seconds")


@functools.cache
def git_revision(path: str | os.PathLike) -> str:
    """
    ``branch@commit`` of the git repository that holds ``path``, plus `` +dirty`` when tracked files differ from ``HEAD``.

    The answer is cached per ``path`` for the life of the process: a run records the code it started with, and git runs once.

    Parameters
    ----------
    path : str or os.PathLike
        A folder inside the repository.

    Returns
    -------
    str
        The revision, empty when ``path`` is outside a repository or git is missing.
    """
    def run(*words: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(path), *words], capture_output=True, text=True)

    try:
        if run("rev-parse", "--git-dir").returncode:
            return ""
    except FileNotFoundError:
        return ""
    dirty = " +dirty" if run("diff", "--quiet", "HEAD", "--").returncode else ""
    return f"{run('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()}@{run('rev-parse', '--short', 'HEAD').stdout.strip()}{dirty}"


def folder_size_gib(folder: str | os.PathLike) -> float:
    r"""
    Total size in GiB of the files under ``folder``, its subfolders included.

    Parameters
    ----------
    folder : str or os.PathLike
        The folder. Links are counted by the size of their target.

    Returns
    -------
    float
        $\sum\,\mathrm{size}/2^{30}$ over the files.
    """
    return sum(item.stat().st_size for item in Path(folder).rglob("*") if item.is_file()) / _BYTES_PER_GIB


def write_job(folder: str | os.PathLike, *, git: str = "") -> str:
    """
    Write ``job.txt`` into ``folder``: the job, the script, its arguments, the host, the date, the code revision and the scheduler log.

    Inside a Slurm job, ``scontrol show job`` gives the submitted script and its log, because ``sys.argv[0]`` may be a copy of the script.
    The file names the job that wrote the folder, so its data can be traced back to the log.

    Parameters
    ----------
    folder : str or os.PathLike
        An existing folder.
    git : str
        The code revision to record (``git_revision``); the caller knows which repository ran.

    Returns
    -------
    str
        The path of the scheduler log, empty outside a Slurm job.
    """
    import shutil
    import socket

    script  = Path(sys.argv[0]).resolve()
    log     = ""
    job     = os.environ.get("SLURM_JOB_ID")
    if job and shutil.which("scontrol"):
        # scontrol prints "Key=value" words.
        shown   = subprocess.run(["scontrol", "show", "job", job, "-o"], capture_output=True, text=True).stdout.split()
        fields  = dict(item.split("=", 1) for item in shown if "=" in item)
        script  = Path(fields.get("Command", script)).resolve()
        log     = fields.get("StdOut", "")
    entries = {
        "job"       : job or "local",
        "name"      : os.environ.get("SLURM_JOB_NAME", Path(sys.argv[0]).name),
        "task"      : os.environ.get("SLURM_ARRAY_TASK_ID", ""),
        "log"       : log,
        "script"    : script,
        "arguments" : " ".join(sys.argv[1:]),
        "folder"    : os.getcwd(),
        "host"      : socket.gethostname(),
        "date"      : now_iso(),
        "git"       : git,
        "modules"   : os.environ.get("LOADEDMODULES", "").replace(":", " "),
    }
    (Path(folder) / "job.txt").write_text("".join(f"{key}={value}\n" for key, value in entries.items()))
    return log


def exit_with(main: Callable[[], int]) -> None:
    """
    Run ``main()`` as the entry point of a program, print its exit status as the last stamped line, and exit with it.

    A ``SystemExit`` with a message has no number; the interpreter then exits with 1, and that is the status printed.

    Parameters
    ----------
    main : callable
        Returns the exit status.
    """
    from .log import stamped

    status = 1
    try:
        status = main()
    except SystemExit as stop:
        status = stop.code if isinstance(stop.code, int) else 1
        raise
    finally:
        stamped(f"exit: {status}")
    sys.exit(status)


# -------------------------------------------
# Files
# -------------------------------------------


def write_atomically(path: Path, data: bytes) -> None:
    """
    Write ``data`` to ``path`` through a temporary file beside it, so that a kill during the write keeps the old file.

    The folder must exist. A failed write removes the temporary file and raises.
    """
    temporary = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def json_dumps(payload: Any) -> str:
    """
    Stable JSON text with sorted keys.

    Dataclasses become dicts, enums their values, NumPy arrays lists and NumPy scalars numbers, paths strings, and non-finite floats ``null``.
    """
    import numpy as np

    def convert(value: Any) -> Any:
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return {field.name: convert(getattr(value, field.name)) for field in dataclasses.fields(value)}
        if isinstance(value, enum.Enum):
            return convert(value.value)
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, np.ndarray):
            return convert(value.tolist())
        if isinstance(value, np.generic):
            return convert(value.item())
        if isinstance(value, float) and not np.isfinite(value):
            return None
        if isinstance(value, dict):
            return {str(key): convert(item) for key, item in value.items()}
        if isinstance(value, (tuple, list)):
            return [convert(item) for item in value]
        return value

    return json.dumps(convert(payload), indent=2, sort_keys=True, allow_nan=False) + "\n"


def write_json(path: str | os.PathLike, payload: Any) -> Path:
    """Write ``json_dumps(payload)`` to ``path`` atomically, creating the parent folder, and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(path, json_dumps(payload).encode("utf-8"))
    return path


# -------------------------------------------
# The life of a run
# -------------------------------------------


def finished(folder: str | os.PathLike, result: str) -> bool:
    """Whether ``folder`` holds a finished run: the attribute ``run`` of its HDF5 result file ``result`` says ``status = "done"``. No dataset is read."""
    path = Path(folder) / result
    return path.is_file() and read_h5(path, [])[1].get("run", {}).get("status") == "done"


class Target(NamedTuple):
    """Where a run goes, after the rule for a finished run in its folder: the folder, the finished run kept aside, the action in words, and whether to stop."""

    folder  : Path
    parent  : str
    action  : str
    stop    : bool


def existing_run(folder: str | os.PathLike, result: str, if_exists: str, *, keep: bool = False) -> Target:
    """
    Apply the rule ``if_exists`` to a finished run in ``folder``, and say what happens to the files there.

    ``stop`` keeps a finished run and stops. ``overwrite`` replaces it. ``new`` keeps it and moves to the first free folder
    ``<folder>_2``, ``<folder>_3``, ... An unfinished run is replaced under every rule, unless ``keep`` is set.

    Parameters
    ----------
    folder : str or os.PathLike
        The folder that the options of the run give.
    result : str
        The HDF5 result file that marks a finished run.
    if_exists : str
        One of ``IF_EXISTS``.
    keep : bool
        The files in the folder stay: a resumed run, or a folder that several results share.

    Returns
    -------
    Target
        The folder to write, the finished run kept aside (empty when none), the action in words, and ``stop``.
    """
    if if_exists not in IF_EXISTS:
        raise ValueError(f"if_exists must be one of {IF_EXISTS}, got {if_exists!r}")
    folder  = Path(folder)
    done    = finished(folder, result)
    parent  = ""
    if done and if_exists == "new":
        parent  = str(folder)
        index   = 2
        while finished(folder.with_name(f"{folder.name}_{index}"), result):
            index += 1
        folder  = folder.with_name(f"{folder.name}_{index}")
        done    = False
    stop    = done and if_exists == "stop"
    if stop:
        action  = "STOP, the folder holds a finished run"
    elif done:
        action  = "the finished run in the folder is REPLACED"
    elif parent:
        action  = f"new folder, the finished run stays in {parent}"
    elif not folder.exists():
        action  = "no finished run in the folder"
    else:
        action  = "no finished run, the files in the folder are kept" if keep else "no finished run, the unfinished run in the folder is REPLACED"
    return Target(folder, parent, action, stop)


def clear_run(path: str | os.PathLike, folders: tuple[str, ...] = ()) -> None:
    """
    Remove what a run wrote into its folder ``path``: data, metadata, log and pickle files, the figure data, and the subfolders ``folders``.

    Files with other suffixes and other subfolders stay.

    Parameters
    ----------
    path : str or os.PathLike
        The run folder.
    folders : tuple of str
        Names or ``fnmatch`` patterns of more subfolders that the run writes, e.g. ``("weights", "weights_c*")``.
    """
    import fnmatch
    import shutil

    patterns = ("figdata", *folders)
    for stale in Path(path).glob("*"):
        if stale.is_file() and stale.suffix in {".h5", ".json", ".npz", ".log", ".txt", ".pkl"}:
            stale.unlink()
        elif stale.is_dir() and any(fnmatch.fnmatch(stale.name, pattern) for pattern in patterns):
            shutil.rmtree(stale)


@dataclasses.dataclass
class Run:
    """A started run: its folder and the metadata category ``run`` (``name``, ``step``, ``started``, ``status``, ...)."""

    folder  : Path
    meta    : dict

    def closed(self, status: str = "done") -> dict:
        """The category ``run`` with the end time and ``status`` (``done``, ``failed`` or ``stopped``)."""
        return {**self.meta, "status": status, "finished": now_iso()}


def write_config(path: Path, config: dict[str, Any], *, git: str = "") -> None:
    """``config.json`` in the run folder ``path``: the arguments, enough to run the step again; entries are merged into an existing file."""
    saved    = path / "config.json"
    previous = json.loads(saved.read_text())["parameters"] if saved.exists() else {}
    write_json(saved, {"parameters": {**previous, **json.loads(json_dumps(config))}, "run": {"python": platform.python_version(), "git": git}, "format": FORMAT})


def _scalar_columns(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Numeric scalar columns of a row list, NaN where a row lacks the key or holds null; all columns have the length of ``rows``."""
    import numpy as np

    names = sorted({key for row in rows for key, value in row.items() if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool)})
    return {name: np.asarray([np.nan if row.get(name) is None else float(row[name]) for row in rows], dtype=np.float64) for name in names}


def save_history(path: Path, history: dict[str, list[dict[str, Any]]], *, run: dict[str, Any], results: dict[str, Any] | None = None) -> None:
    r"""
    Rewrite ``history.json`` and ``history.h5`` (``history/<stage>/<column>``) in the run folder ``path``, safe against interrupts.

    Parameters
    ----------
    history : dict
        One list of row dictionaries per stage, e.g. ``{"train": [...], "outer": [...]}``.
    run : dict
        Category ``run`` of the metadata.
    results : dict, optional
        Scalar summaries, category ``results``.
    """
    import h5py

    meta = {"run": {**run, "updated": now_iso()}, "results": results or {}, "history": history, "format": FORMAT}
    write_json(path / "history.json", meta)
    tmp = path / "history.h5.tmp"
    with h5py.File(tmp, "w") as handle:
        for category in ("run", "results"):
            handle.attrs[category] = str(meta[category])
        for stage, rows in history.items():
            group = handle.require_group(f"history/{stage}")
            for column, values in _scalar_columns(rows).items():
                group.create_dataset(column, data=values)
    os.replace(tmp, path / "history.h5")


class History:
    r"""
    The history of a run in progress: written now and then while the run works, and with its status when the run ends early.

    Inside ``with History(run, stages):`` the files ``history.json`` and ``history.h5`` (``save_history``) are rewritten by ``update`` at
    most once per ``period`` seconds. When the block ends with an exception they are written once more, with the status ``stopped``
    (``KeyboardInterrupt``) or ``failed``, and the exception goes on. A block that ends without one writes nothing: the run then saves
    its last history with its results.

    Parameters
    ----------
    run : Run
        The run; its folder receives the files.
    stages : callable
        Returns the rows of every stage now, as ``save_history`` takes them. It is called at each write, so the rows can grow or be replaced.
    period : float
        Least time between two writes of ``update``, in seconds.
    """

    def __init__(self, run: Run, stages: Callable[[], dict[str, list[dict[str, Any]]]], *, period: float = 60.0) -> None:
        import time

        self.run        = run
        self.stages     = stages
        self.period     = period
        self._clock     = time.perf_counter
        self._written   = self._clock()

    def update(self) -> None:
        """Rewrite the history files when ``period`` seconds have passed since the last write."""
        if self._clock() - self._written > self.period:
            save_history(self.run.folder, self.stages(), run=self.run.meta)
            self._written = self._clock()

    def __enter__(self) -> History:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: object) -> None:
        if exc_type is not None:
            status = "stopped" if issubclass(exc_type, KeyboardInterrupt) else "failed"
            save_history(self.run.folder, self.stages(), run=self.run.closed(status))


def save_result(path: Path, name: str, arrays: dict[str, Any], **categories: dict[str, Any]) -> None:
    r"""
    Write ``<name>.h5`` and its metadata ``<name>.json`` into the run folder ``path``, safe against interrupts.

    The HDF5 file is written under a temporary name and renamed at the end, so a finished ``run.status`` in it always comes with its
    arrays. The JSON copy follows it.

    Parameters
    ----------
    arrays : dict
        One dataset per key; a ``/`` in a key makes a group, e.g. ``participation_entropy/value``.
    **categories : dict
        Metadata categories, e.g. ``run``, ``parameters``, ``results``. They go to the JSON file, with ``format``, and as attributes
        into the HDF5 file (``read_h5``), so each file is enough alone.
    """
    import h5py

    meta = {**categories, "format": FORMAT}
    tmp  = path / f"{name}.h5.tmp"
    with h5py.File(tmp, "w") as handle:
        _fill(handle, arrays, meta)
    os.replace(tmp, path / f"{name}.h5")
    write_json(path / f"{name}.json", meta)


def read_h5(path: str | os.PathLike, keys: list[str] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    The datasets and the attributes of the HDF5 file ``path``, as ``save_result``, ``write_figure`` and ``write_groups`` write them.

    Parameters
    ----------
    path : str or os.PathLike
        The file.
    keys : list of str, optional
        Full keys (``group/name``) of the datasets to read; ``None`` reads all of them.

    Returns
    -------
    (dict, dict)
        ``key -> array``, and ``name -> value`` of the attributes of the root, with a list or a dictionary decoded from its JSON text.
    """
    import h5py
    import numpy as np

    with h5py.File(path, "r") as handle:
        attrs = {key: (json.loads(value) if isinstance(value, str) and value[:1] in ("[", "{") else value) for key, value in handle.attrs.items()}
        if keys is not None:
            return {key: np.asarray(handle[key]) for key in keys}, attrs
        arrays: dict[str, Any] = {}
        handle.visititems(lambda key, item: arrays.update({key: np.asarray(item)}) if isinstance(item, h5py.Dataset) else None)
        return arrays, attrs


# -------------------------------------------
# Figure data
# -------------------------------------------


def _figure_file(root: str | Path, name: str) -> Path:
    return Path(root) / name / f"{name}.h5"


def _fill(group, arrays: dict[str, Any], attrs: dict) -> None:
    """Write ``arrays`` as datasets and ``attrs`` as attributes of the HDF5 ``group``; a list or a dictionary is stored as JSON text."""
    import numpy as np

    for key, values in arrays.items():
        group.create_dataset(key, data=np.asarray(values))
    for key, value in attrs.items():
        group.attrs[key] = json_dumps(value) if isinstance(value, (list, tuple, dict)) else value


def read_figure(root: str | Path, name: str) -> tuple[dict[str, Any], dict]:
    """Arrays (keys like ``o1/energy_per_site``) and attributes of the figure data ``<root>/<name>/<name>.h5``."""
    return read_h5(_figure_file(root, name))


def write_figure(run: str | Path, name: str, arrays: dict[str, Any], *, git: str = "", **attrs) -> Path:
    r"""
    Write the figure data ``<run>/figdata/<name>/<name>.h5`` atomically, with the attributes ``attrs``, ``date`` and ``git``.

    The arrays sit in groups by series, ``o<k>/<column>``. A plot reads only this file, so the run data is never parsed again to change
    how a figure looks.
    """
    import h5py

    path = _figure_file(Path(run) / "figdata", name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with h5py.File(tmp, "w") as handle:
        _fill(handle, arrays, {**attrs, "date": now_iso(), "git": git})
    tmp.replace(path)
    return path


def write_groups(path: str | Path, groups: dict[str, tuple[dict[str, Any], dict]]) -> Path:
    """Write the data file of a drawn figure atomically: one group per entry of ``groups``, each with the arrays and attributes of one figure data file as ``read_figure`` returns them."""
    import h5py

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with h5py.File(tmp, "w") as handle:
        for name, (arrays, attrs) in groups.items():
            _fill(handle.create_group(name), arrays, attrs)
    tmp.replace(path)
    return path


# -------------------------------------------
#! EOF
# -------------------------------------------
