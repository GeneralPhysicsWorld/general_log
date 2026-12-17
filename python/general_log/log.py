"""Logging helpers with verbosity, indentation, color, and file output.

The :class:`Logger` class wraps the standard :mod:`logging` module behind a
compact, colored API.  Module helpers (``printV``, ``printDictionary``,
``printJust``, ``print_arguments``, ``log_timing_summary``) and the
process-wide :func:`get_global_logger` singleton complete the surface.

Environment variables configure defaults:
``PYLOGCOLORS=1``   forces console colors, ``PYLOGCOLORS=0`` disables them
                    (``NO_COLOR`` is honored; otherwise colors auto-enable on a TTY or in a Jupyter kernel);
``PYLOGFILE``       sets a default log file (used when no ``logfile`` is passed);
``PYLOGLEVEL``      sets the default level (e.g. ``PYLOGLEVEL=warning``).

:func:`default_log_dir` returns the per-user log directory of an application on
Windows, macOS and Linux.

Console level fields are colored per level on ANSI-capable terminals; file
output always strips color codes.  The module is re-exported through
``general_log`` and stays importable as ``general_log.log``.
"""

from __future__ import annotations

import functools
import getpass
import html
import logging
import logging.handlers
import os
import platform
import re
import sys
import threading
import time
import traceback
import warnings
from collections.abc    import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib         import contextmanager
from datetime           import datetime
from typing             import Any, Final, Literal, TextIO, TypeVar

# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------

__all__ = [
    "Logger",
    "Colors",
    "StripAnsiFormatter",
    "colorize",
    "coerce_level",
    "print_tab",
    "printV",
    "printJust",
    "printDictionary",
    "print_arguments",
    "log_timing_summary",
    "Timer",
    "get_global_logger",
    "get_logger",
    "default_log_dir",
    "ENV_LOGGER_FILE",
    "ENV_LOGGER_COLORS",
    "ENV_LOGGER_LEVEL",
]

T = TypeVar("T")

ENV_LOGGER_FILE: Final   = "PYLOGFILE"
ENV_LOGGER_COLORS: Final = "PYLOGCOLORS"
ENV_LOGGER_LEVEL: Final  = "PYLOGLEVEL"

DEFAULT_LOG_DIRECTORY: Final = "./log"

#: Rotated copies kept next to a size-limited log file (``max_bytes``).
LOG_BACKUPS: Final = 3

#: Timestamp format for file names and console/file time fields.
DATE_FMT: Final = "%d_%m_%Y_%H-%M-%S"

_LEVELS: Final[dict[int, str]] = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warning",
    logging.ERROR: "error",
    logging.CRITICAL: "critical",
}
_LEVELS_R: Final[dict[str, int]] = {v: k for k, v in _LEVELS.items()}

# ---------------------------------------------------------------------------
# ANSI colors
# ---------------------------------------------------------------------------

#: ANSI reset code; doubles as the ``white`` entry for the legacy ``Colors`` API.
_RESET: Final = "\x1b[0m"
_CODES: Final[dict[str, str]] = {
    "black": "\x1b[30m",
    "red": "\x1b[31m",
    "green": "\x1b[32m",
    "yellow": "\x1b[33m",
    "blue": "\x1b[34m",
    "white": _RESET,
}

#: Regex for ANSI CSI sequences (ESC [ ... m).
_ansi_escape: Final = re.compile(r"\x1b\[[0-9;]*m")

#: Per-level ANSI color for the console levelname field.
_LEVEL_COLORS: Final[dict[int, str]] = {
    logging.DEBUG: "\x1b[36m",     # cyan
    logging.INFO: "\x1b[32m",      # green
    logging.WARNING: "\x1b[33m",   # yellow
    logging.ERROR: "\x1b[31m",     # red
    logging.CRITICAL: "\x1b[35m",  # magenta
}


class Colors:
    """ANSI color wrapper.

    ``Colors("red")("text")`` wraps ``text`` in red escape codes.  Legacy
    attribute access (``Colors.red``) returns the raw code; ``str(Colors(name))``
    resolves a name (case-insensitive) to its code.  Unknown names resolve to
    the reset code.
    """

    black: Final  = _CODES["black"]
    red: Final    = _CODES["red"]
    green: Final  = _CODES["green"]
    yellow: Final = _CODES["yellow"]
    blue: Final   = _CODES["blue"]
    white: Final  = _RESET

    def __init__(self, color: str) -> None:
        self.color = color

    def __str__(self) -> str:
        return _CODES.get(str(self.color).lower(), _RESET)

    def __repr__(self) -> str:
        return str(self)

    def __call__(self, text: object) -> str:
        """Wrap ``text`` in this color followed by a reset code."""
        return f"{self}{text}{_RESET}"

    def __len__(self) -> int:
        return len(str(self))


class _BareFormatter(logging.Formatter):
    """Formatter that writes only the message for records logged with ``bare=True`` (no level, no time stamp)."""

    def format(self, record: logging.LogRecord) -> str:
        if getattr(record, "bare", False):
            return record.getMessage()
        return super().format(record)


class StripAnsiFormatter(_BareFormatter):
    """Formatter that removes ANSI color sequences from log records."""

    def format(self, record: logging.LogRecord) -> str:
        return _ansi_escape.sub("", super().format(record))


def colorize(text: object, color: str | None) -> str:
    """Wrap ``text`` in the named color.

    ``None``, the empty string, ``"white"``, and unknown names return
    ``str(text)`` unchanged.
    """
    if not color or color.lower() == "white":
        return str(text)
    return f"{Colors(color)}{text}{_RESET}"


# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------

def coerce_level(level: int | str | None) -> int:
    """Resolve a level: ``logging`` int, name/letter shorthand, or ``None``.

    String values match by name (``"warning"``) or first letter (``"w"``,
    ``"WARN"``) against ``debug/info/warning/error/critical``.  Unknown
    strings and ``None`` default to ``logging.INFO``; ints pass through.
    """
    if level is None:
        return logging.INFO
    if not isinstance(level, str):
        return int(level)
    key = level.strip().lower()
    if key in _LEVELS_R:
        return _LEVELS_R[key]
    for name, num in _LEVELS_R.items():
        if name[:1] == key[:1]:
            return num
    return logging.INFO


# ---------------------------------------------------------------------------
# Console detection
# ---------------------------------------------------------------------------

def _console_stream() -> TextIO:
    """Return stdout, or stderr when stdout is unavailable."""
    if sys.stdout is not None:
        return sys.stdout
    assert sys.stderr is not None
    return sys.stderr


def _stdout_supports_color() -> bool:
    """Whether the console stream is an ANSI-capable TTY.

    ``NO_COLOR`` (https://no-color.org) disables colors regardless of the
    stream; non-TTY streams disable them too.
    """
    if os.environ.get("NO_COLOR") is not None:
        return False
    isatty = getattr(_console_stream(), "isatty", None)
    if isatty is None:
        return False
    try:
        return bool(isatty())
    except (ValueError, OSError):
        return False


def _enable_windows_ansi() -> bool:
    """Enable Windows ANSI processing via colorama when installed.

    No-op (returns True) on other platforms.  Without colorama, Windows keeps
    colors off because ANSI codes would render as garbage.
    """
    if os.name != "nt":
        return True
    try:
        import colorama  # type: ignore[import-untyped]
    except ImportError:
        return False
    colorama.just_fix_windows_console()
    return True


def _colors_enabled() -> bool:
    """Whether colored console output is requested and supported.

    ``PYLOGCOLORS`` overrides detection: falsy values (``0``, ``false``, ...)
    disable colors; any other value forces them on.  Without it, ``NO_COLOR``
    disables colors; a Jupyter kernel enables them (its stream is never a TTY,
    but the HTML handler renders the codes); otherwise a non-TTY stream
    disables them.
    """
    force = os.environ.get(ENV_LOGGER_COLORS)
    if force is not None:
        return force.strip().lower() not in {"0", "false", "no", "off"} and _enable_windows_ansi()
    if os.environ.get("NO_COLOR") is not None:
        return False
    if _is_html_notebook():
        return True
    if not _stdout_supports_color():
        return False
    return _enable_windows_ansi()


def _is_interactive_notebook() -> bool:
    """Whether running inside a Jupyter notebook or IPython shell.

    Notebooks attach duplicate handlers to the root logger, repeating console
    output; detection lets the console handler be shared instead.
    """
    try:
        from IPython.core.getipython import get_ipython  # type: ignore[import-not-found]
    except ImportError:
        return False
    try:
        shell = get_ipython()
    except (RuntimeError, AttributeError):
        return False
    if shell is None:
        return False
    return shell.__class__.__name__ in ("ZMQInteractiveShell", "TerminalInteractiveShell")


def _is_html_notebook() -> bool:
    """Whether the shell is a Jupyter kernel that renders HTML output (not a terminal IPython)."""
    try:
        from IPython.core.getipython import get_ipython  # type: ignore[import-not-found]
        shell = get_ipython()
    except (ImportError, RuntimeError, AttributeError):
        return False
    return shell is not None and shell.__class__.__name__ == "ZMQInteractiveShell"


# ---------------------------------------------------------------------------
# Print helpers
# ---------------------------------------------------------------------------

def print_tab(lvl: int = 0) -> str:
    """Indentation prefix: ``lvl`` tabs plus ``->`` for positive levels."""
    return "\t" * lvl + ("->" if lvl > 0 else "")


def printV(what: object, v: bool = True, tabulators: int = 0) -> None:
    """Print ``what`` to stdout only when verbosity ``v`` is enabled."""
    if v:
        print("\t" * tabulators + "->" + str(what))


def printDictionary(d: Mapping[Any, Any] | None) -> str:
    """Comma-separated ``key: value`` string of ``d``; empty string for falsy input."""
    if not d:
        return ""
    return ", ".join(f"{key}: {value}" for key, value in d.items())


def printJust(
    file: TextIO,
    sep: str = "\t",
    elements: Sequence[Any] | None = None,
    width: int = 8,
    endline: bool = True,
    scientific: bool = False,
) -> None:
    """Write ``elements`` to ``file`` as fixed-width, left-justified columns.

    Each element is padded with ``sep`` to ``width`` characters; the row ends
    with a newline when ``endline`` is True.  With ``scientific``, elements
    are formatted in scientific notation (``"{:e}"``).
    """
    if not elements:
        return
    for item in elements:
        token = f"{item:e}" if scientific else str(item)
        file.write((token + sep).ljust(max(1, width)))
    if endline:
        file.write("\n")


# ---------------------------------------------------------------------------
# Log file plumbing
# ---------------------------------------------------------------------------

def default_log_dir(app: str) -> str:
    """Return the per-user log directory for ``app`` without creating it.

    Windows uses ``%LOCALAPPDATA%\\<app>\\logs``, macOS ``~/Library/Logs/<app>``,
    and other systems ``$XDG_STATE_HOME/<app>/logs`` (``~/.local/state`` when
    unset).

    Args:
        app: Application directory name, for example ``"shubbard"``.

    Returns:
        str: Absolute directory path.
    """
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return os.path.join(base, app, "logs")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Logs", app)
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state")
    return os.path.join(base, app, "logs")


def _write_header(logfile: str, levelname: str, append: bool = False) -> None:
    """Write the session header block into the log file.

    A fresh file gets the full block.  With ``append`` the file is kept and a
    one-line session marker is added, so a long-lived log stays readable.
    """
    stamp = datetime.now().strftime(DATE_FMT)
    if append:
        lines = [
            "--------------------------------------------------",
            f"Session started {stamp} | pid {os.getpid()} | {platform.system()} {platform.release()}"
            f" | Python {platform.python_version()} | level {levelname}",
        ]
    else:
        lines = [
            "--------------------------------------------------",
            "This is the log file for the current session.",
            f"Log file created on {stamp}.",
            f"Log level set to: {levelname}.",
            f"Author: {getpass.getuser() or 'unknown'}",
            f"Machine: {platform.node() or 'unknown'}",
            f"OS: {platform.system()} {platform.release()} {platform.version()}",
            f"Python version: {sys.version}",
            f"Python executable: {sys.executable}",
            f"Current working directory: {os.getcwd()}",
            f"Log file: {logfile}",
            f"Log level: {levelname}",
            f"Log file created on {stamp}",
            f"Log level set to: {levelname}",
            "--------------------------------------------------",
        ]
    with open(logfile, "a" if append else "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Logger
# ---------------------------------------------------------------------------

#: CSS colors of the ANSI foreground codes 30-37 (90-97 map to the same entries).
_ANSI_CSS: Final[dict[int, str]] = {30: "#555555", 31: "#d1453b", 32: "#2e9e4f", 33: "#c28b00", 34: "#3b78d1", 35: "#b03fb0", 36: "#1b9aaa", 37: "#999999"}

#: Notebook output style: a monospace font, so that space-padded columns line up, and no wrapping, so that rows stay rows.
#: The background is reset because VS Code gives every ``<pre>`` a code-block background that hides the level colors.
_PRE_STYLE: Final = "margin:0;padding:0;background:transparent;font-family:Menlo,Consolas,'DejaVu Sans Mono',monospace;line-height:1.35;tab-size:4;white-space:pre"

_ansi_sgr: Final = re.compile(r"\x1b\[([0-9;]*)m")


def _ansi_to_html(text: str) -> str:
    """HTML-escape ``text`` and turn its ANSI color sequences into ``<span>`` elements (reset closes the span)."""
    out, last, open_span = [], 0, False
    for match in _ansi_sgr.finditer(text):
        out.append(html.escape(text[last:match.start()]))
        last = match.end()
        for code in (int(c) for c in match.group(1).split(";") if c) or [0]:
            if open_span and code in (0, 30, 31, 32, 33, 34, 35, 36, 37, 90, 91, 92, 93, 94, 95, 96, 97):
                out.append("</span>")
                open_span = False
            if code in _ANSI_CSS or code - 60 in _ANSI_CSS:
                out.append(f'<span style="color:{_ANSI_CSS.get(code, _ANSI_CSS.get(code - 60))}">')
                open_span = True
    out.append(html.escape(text[last:]))
    return "".join(out) + ("</span>" if open_span else "")


class _NotebookHtmlHandler(logging.Handler):
    """Emit each record as one monospace HTML block in a Jupyter output."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from IPython.display import HTML, display  # type: ignore[import-not-found]
            display(HTML(f'<pre style="{_PRE_STYLE}">{_ansi_to_html(self.format(record))}</pre>'))
        except Exception:
            self.handleError(record)


class _ProgressConsoleHandler(logging.StreamHandler):
    """Emit console records through tqdm when it is loaded, preserving active bars."""

    def emit(self, record: logging.LogRecord) -> None:
        if "tqdm" not in sys.modules:
            super().emit(record)
            return
        try:
            from tqdm import tqdm
            tqdm.write(self.format(record), file=self.stream, end=self.terminator)
            self.flush()
        except Exception:
            self.handleError(record)


class Logger:
    """Console and file logger with verbosity, indentation, and color.

    Wraps a standard :mod:`logging` logger behind a compact API (``info`` /
    ``debug`` / ``warning`` / ``error`` / ``say``, ``title``, ``timing``).  A
    console handler attaches once per logger name; notebook environments share
    a single console handler so output is not duplicated.
    """

    LEVELS: Final[dict[int, str]] = _LEVELS
    LEVELS_R: Final[dict[str, int]] = _LEVELS_R

    #: Shared console handler across all Logger instances in notebook mode.
    _shared_console_handler: logging.Handler | None = None

    class _ColoredLevelFormatter(_BareFormatter):
        """Formatter wrapping the levelname field in a per-level ANSI color."""

        def format(self, record: logging.LogRecord) -> str:
            original = record.levelname
            try:
                code = _LEVEL_COLORS.get(record.levelno, _RESET)
                record.levelname = f"{code}{original}{_RESET}"
                return super().format(record)
            finally:
                record.levelname = original

    def __init__(
        self,
        name            : str = "Global",
        logfile         : str | None = None,
        lvl             : int | str | None = None,
        append_ts       : bool = False,
        use_ts_in_cmd   : bool = False,
        max_bytes       : int = 0,
        console         : bool = True,
        html            : bool = False,
    ) -> None:
        """Initialize the logger.

        Args:
            name: Logger name (default ``"Global"``).
            logfile: Optional log file.  A bare file name is placed in
                ``./log``; a directory component is honored as the location.
                When ``None``, the ``PYLOGFILE`` environment variable is used
                if set.
            lvl: Minimum level to record: ``logging`` int, name/letter
                shorthand, or ``None``.  ``None`` resolves to the
                ``PYLOGLEVEL`` environment variable, then to INFO.
            append_ts: Append the timestamp to the log file name.
            use_ts_in_cmd: Include the timestamp in console output.
            max_bytes: When positive, keep one long-lived log file: sessions
                append to it and it rotates at this size, keeping
                ``LOG_BACKUPS`` older copies.  ``0`` starts a fresh file.
            console: Attach a console handler.  ``False`` gives a file-only
                logger, for example under a curses interface.
            html: In a Jupyter kernel, show each record as an HTML block
                (aligned columns, one output per record).  ``False`` writes
                plain text to the stream instead, which Jupyter joins into one
                output that can be scrolled or collapsed.  Terminals and files
                are not affected.
        """
        self.max_bytes = max(0, int(max_bytes))
        self.now      = datetime.now()
        self.now_str  = self.now.strftime(DATE_FMT)
        if lvl is None:
            lvl = os.environ.get(ENV_LOGGER_LEVEL)
        self.lvl            = coerce_level(lvl)
        self.handler_added  = False
        self.has_colors     = _colors_enabled()
        self.html           = html
        self._console       = console
        self._use_ts        = use_ts_in_cmd

        self.logger           = logging.getLogger(name or __name__)
        self.logger.setLevel(self.lvl)
        self.logger.propagate = False

        if console:
            self._attach_console_handler(use_ts_in_cmd)

        # Log file selection: explicit ``logfile`` wins, then PYLOGFILE.
        path = logfile or os.environ.get(ENV_LOGGER_FILE)
        self.working = True
        if path:
            directory, base = os.path.split(path)
            if base.endswith(".log"):
                base = base[:-4]
            base = base or self.now_str
            if append_ts:
                base = f"{base}_{self.now_str}"
            self._logfile_base = base
            self.logfile       = base  # provisional; configure() sets the full path
            self.configure(directory or DEFAULT_LOG_DIRECTORY)
        else:
            self._logfile_base = self.now_str
            self.logfile       = self._logfile_base

    # ------------------------------------------------------------- core setup

    def set_level(self, level: int | str | None) -> None:
        """Change the minimum logging level at runtime.

        Accepts the same values as the ``lvl`` constructor argument.  Applies
        to the wrapped logger and all attached handlers.
        """
        self.lvl = coerce_level(level)
        self.logger.setLevel(self.lvl)
        for handler in self.logger.handlers:
            handler.setLevel(self.lvl)

    def set_html(self, html: bool) -> None:
        """Switch the console output of a Jupyter kernel between HTML blocks (``True``) and plain stream text (``False``, collapsible).

        Replaces this logger's console handler; it has no effect on a file-only logger or outside a notebook.
        """
        self.html = html
        if not self._console:
            return
        for handler in list(self.logger.handlers):
            if isinstance(handler, (_NotebookHtmlHandler, _ProgressConsoleHandler)):
                self.logger.removeHandler(handler)
        Logger._shared_console_handler = None
        self._attach_console_handler(self._use_ts)

    @property
    def level(self) -> int:
        """The current minimum logging level as a ``logging`` int."""
        return self.lvl

    @property
    def verbose(self) -> bool:
        """True when DEBUG and above are recorded."""
        return self.lvl <= logging.DEBUG

    def _console_formatter(self, use_timestamp: bool) -> logging.Formatter:
        """Console formatter; with colors on, the level field is colored."""
        fmt = "%(asctime)s [%(levelname)s] %(message)s" if use_timestamp else "[%(levelname)s] %(message)s"
        formatter_cls = self._ColoredLevelFormatter if self.has_colors else _BareFormatter
        return formatter_cls(fmt, datefmt=DATE_FMT if use_timestamp else None)

    def _attach_console_handler(self, use_timestamp: bool) -> None:
        """Attach exactly one console handler to the wrapped logger.

        In notebook mode a single shared handler serves all loggers.  In
        normal mode exactly one ``StreamHandler`` per logger name is kept; it
        is recreated whenever it binds to a stream different from the current
        console stream (e.g. pytest swaps ``sys.stdout`` between tests), so
        stale handlers on discarded capture buffers never accumulate.
        """
        stream = _console_stream()

        def make_handler() -> logging.Handler:
            formatter                   = self._console_formatter(use_timestamp)
            handler: logging.Handler    = _NotebookHtmlHandler() if self.html and _is_html_notebook() else _ProgressConsoleHandler(stream)
            handler.setLevel(self.lvl)
            handler.setFormatter(formatter)
            return handler

        if _is_interactive_notebook():
            shared = Logger._shared_console_handler
            if shared is not None and isinstance(shared, _NotebookHtmlHandler) != (self.html and _is_html_notebook()):
                self.logger.removeHandler(shared)           # created with the other html setting
                shared = None
            if shared is None:
                shared = Logger._shared_console_handler = make_handler()
            self.logger.addHandler(shared)
            return

        bound_to_current = [
            h for h in self.logger.handlers
            if isinstance(h, logging.StreamHandler) and h.stream is stream
        ]
        for handler in list(self.logger.handlers):
            if isinstance(handler, logging.StreamHandler) and handler.stream is not stream:
                self.logger.removeHandler(handler)
        if not bound_to_current:
            self.logger.addHandler(make_handler())

    def progress(self, iterable: Iterable[T] | None = None, *, backend: Literal["auto", "notebook", "terminal"] = "auto", **kwargs: Any) -> Any:
        """progress(iterable=None, *, backend='auto', **kwargs): return a native tqdm bar.

        ``auto`` selects notebook widgets when available, otherwise a terminal bar. Explicit
        ``notebook`` requires ipywidgets. All kwargs pass to tqdm, including ``total``, ``desc``,
        ``position``, ``leave``, and ``disable``. The returned bar supports iteration, context
        management, ``update``, and ``set_postfix``. Logs retain their indentation and file output.
        Install ``general-log[progress]`` for tqdm, or ``general-log[notebook]`` for widgets.
        """
        if backend not in ("auto", "notebook", "terminal"):
            raise ValueError("backend must be 'auto', 'notebook', or 'terminal'")
        try:
            if backend == "notebook":
                from tqdm.notebook import tqdm
            elif backend == "terminal":
                from tqdm import tqdm
            else:
                from tqdm.auto import tqdm
        except ImportError as error:
            raise ImportError("Logger.progress requires tqdm; install general-log[progress]") from error
        return tqdm(iterable, **kwargs)

    # ------------------------------------------------------------- file setup

    def configure(self, directory: str) -> None:
        """Move the log file into ``directory`` and (re)attach the file handler.

        The base file name (from ``logfile``/``append_ts`` or the timestamp)
        is preserved.  When the directory differs from the current one, any
        existing file handler is closed and re-created at the new path.  The
        directory is created private (``0700``) and the file is ``0600``.  If
        the file cannot be created, a warning is logged and the logger keeps
        running without file output (``handler_added`` stays ``False``).
        """
        directory    = directory or DEFAULT_LOG_DIRECTORY
        new_path     = os.path.join(directory, f"{self._logfile_base}.log")
        moved        = new_path != self.logfile
        self.logfile = new_path
        self.working = False

        if moved:
            for handler in list(self.logger.handlers):
                if isinstance(handler, logging.FileHandler):
                    try:
                        handler.flush()
                        handler.close()
                    finally:
                        self.logger.removeHandler(handler)
            self.handler_added = False

        if not self.handler_added:
            try:
                os.makedirs(directory, mode=0o700, exist_ok=True)
                _write_header(self.logfile, self.LEVELS.get(self.lvl, "info"), append=self.max_bytes > 0)
                if self.max_bytes > 0:
                    fh: logging.FileHandler = logging.handlers.RotatingFileHandler(
                        self.logfile, maxBytes=self.max_bytes, backupCount=LOG_BACKUPS, encoding="utf-8"
                    )
                else:
                    fh = logging.FileHandler(self.logfile, encoding="utf-8")
            except OSError as exc:
                self.working = True
                self._log_message(logging.WARNING, f"Log file unavailable ({exc}); continuing without file output")
                return
            try:
                os.chmod(self.logfile, 0o600)
            except OSError:
                pass
            fh.setLevel(self.lvl)
            fh.setFormatter(StripAnsiFormatter("%(asctime)s [%(levelname)s] %(message)s", datefmt=DATE_FMT))
            self.logger.addHandler(fh)
            self.handler_added = True
            self._log_message(logging.INFO, f"Log file created: {self.logfile}")
            self._log_message(logging.INFO, f"Log level set to: {self.LEVELS.get(self.lvl, 'info')}")
        self.working = True

    # ------------------------------------------------------------- formatting

    @staticmethod
    def _format_columns(msg: object, column_width: int | Sequence[int] | None, align: str | Sequence[str], separator: str = " ") -> str:
        """_format_columns(msg, column_width, align, separator): pad scalar or sequence values to minimum widths.

        Widths count characters excluding ANSI color codes. Values are never truncated. Columns are joined by ``separator``.
        A sequence supplies one value per column; a scalar supplies one column.
        """
        if column_width is None:
            return str(msg)
        values = list(msg)                      if isinstance(msg, Sequence) and not isinstance(msg, (str, bytes, bytearray)) else [msg]
        widths = [column_width] * len(values)   if isinstance(column_width, int) else list(column_width)
        aligns = [align]        * len(values)   if isinstance(align, str) else list(align)

        if len(widths) != len(values) or len(aligns) != len(values):
            raise ValueError("column_width and align must have one entry per column")
        if any(not isinstance(width, int) or isinstance(width, bool) or width < 0 for width in widths):
            raise ValueError("column widths must be non-negative integers")
        if any(alignment not in ("left", "right", "center") for alignment in aligns):
            raise ValueError("align must be 'left', 'right', or 'center' for each column")

        columns = []
        for value, width, alignment in zip(values, widths, aligns):
            token   = str(value)
            padding = max(0, width - len(_ansi_escape.sub("", token)))
            left    = padding if alignment == "right" else padding // 2 if alignment == "center" else 0
            columns.append(" " * left + token + " " * (padding - left))
        return separator.join(columns)

    @staticmethod
    def colorize(txt: object, color: str | None) -> str:
        """Wrap ``txt`` in the ANSI code for ``color`` (see :func:`colorize`)."""
        return colorize(txt, color)

    def block(self, lines: str | Sequence[object], lvl: int = 0, log: int | str | None = logging.INFO, color: str | None = None) -> None:
        """block(lines, lvl=0, log=INFO, color=None): log several lines as one message with a single prefix.

        Args:
            lines: A string (split at newlines) or a sequence of lines; entries are ``str()``-coerced.
            lvl: Indentation level.
            log: Log level: ``logging`` int, name/letter shorthand, or None (INFO).
            color: Optional color name applied to every line when console colors are on.

        The timestamp and level appear once, on the line before the block; the lines follow unprefixed, so they stay
        aligned in the console, the log file, and a Jupyter notebook (monospace HTML). Each line is indented by ``lvl``
        tabs without the ``->`` marker used by single-line messages. The block follows the logger level and goes to
        the log file too.
        """
        rows = lines.split("\n") if isinstance(lines, str) else [str(line) for line in lines]
        if color is not None and self.has_colors:
            rows = [self.colorize(row, color) for row in rows]
        self.logger.log(coerce_level(log), "\n" + "\n".join("\t" * lvl + row for row in rows))

    def table(self, rows: Sequence[Sequence[object]], header: Sequence[object] | None = None, *, widths: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", separator: str = " ", lvl: int = 0, color: str | None = None) -> None:
        """table(rows, header=None, ...): log ``rows`` as columns sized to their widest entry.

        Args:
            rows: One sequence of values per row, all of the same length; values are ``str()``-coerced.
            header: Optional column names; logged first and followed by a dashed rule.
            widths: Optional shared column width or one width per column. If omitted, widths are calculated from the contents.
            align: Shared alignment or one of left/right/center per column.
            separator: String between columns (default one space), e.g. ``" | "``. It also joins the dashed rule.
            lvl: Indentation level.
            color: Optional color name applied to every line.

        The table is logged with :meth:`block`: one INFO message, the timestamp and level once on the line before the rows.
        Columns are separated by one space (see ``column_width`` of :meth:`info`).

        Example:
            logger.table(
                rows=[["Alice", 30], ["Bob", 25]],
                header=["Name", "Age"],
                widths=[10, 3],
                align=["left", "right"],
                lvl=1,
                color="green"
            )
        """
        lines = [list(map(str, row)) for row in ([header] if header is not None else []) + list(rows)]
        if len({len(line) for line in lines}) > 1:
            raise ValueError("every table row must have as many entries as the header")
        if not lines:
            return
        column_count = len(lines[0])

        if widths is None:
            widths = [max(len(_ansi_escape.sub("", line[c])) for line in lines) for c in range(column_count)]
        elif isinstance(widths, int) and not isinstance(widths, bool):
            widths = [widths] * column_count
        else:
            widths = list(widths)

        if len(widths) != column_count:
            raise ValueError("widths must have one entry per table column")
        if any(not isinstance(width, int) or isinstance(width, bool) or width < 0 for width in widths):
            raise ValueError("widths must be non-negative integers")
        if header is not None:
            lines.insert(1, ["-" * width for width in widths])
        self.block([self._format_columns(line, widths, align, separator) for line in lines], lvl=lvl, color=color)

    @staticmethod
    def print(msg: str, lvl: int = 0) -> str:
        """Prefix ``msg`` with the indentation for ``lvl``."""
        return print_tab(lvl) + str(msg)

    # ``print_tab`` is exposed as both a module function and a static method.
    print_tab = staticmethod(print_tab)

    # ------------------------------------------------------------- emit

    def _log_message(self, log_level: int, msg: str, lvl: int = 0, bare: bool = False) -> None:
        """Route ``msg`` to the wrapped logger at ``log_level`` with indentation; ``bare`` drops level and time stamp."""
        method = getattr(self.logger, self.LEVELS.get(log_level, "info"))
        method(self.print(msg, lvl), extra={"bare": bare})

    def say(self, *args: object, end: bool = True, log: int | str | None = logging.INFO, lvl: int = 0, verbose: bool = True, color: str | None = None, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", separator: str = " ", bare: bool = False) -> None:
        """say(*args, ...): log multiple messages, optionally as a fixed-width column row.

        Args:
            *args: Messages to log; each is ``str()``-coerced.
            end: Join messages with newlines (True) or spaces (False).
            log: Log level: ``logging`` int, name/letter shorthand, or None
                (INFO).
            lvl: Indentation level.
            verbose: Whether to log at all (default True).
            color: Optional color name applied when console colors are on.
            column_width: Optional shared width or one minimum width per message.
                With this option, args form columns in a single row; ``end`` is ignored.
            align: Shared alignment or one of left/right/center per column.
            separator: String between columns (default one space).
            bare: Write only the message, without level and time stamp (for lines other tools parse).
        """
        level = coerce_level(log)
        if not verbose or level < self.lvl:
            return
        messages = [str(arg) for arg in args]
        combined = self._format_columns(args, column_width, align, separator) if column_width is not None else "\n".join(messages) if end else " ".join(messages)
        if color is not None and self.has_colors:
            combined = self.colorize(combined, color)
        self._log_message(level, combined, lvl, bare)

    def info(self, msg: object, lvl: int = 0, verbose: bool = True, color: str | None = None, *, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", separator: str = " ", bare: bool = False) -> None:
        """info(msg, ...): log an informational message, optionally with fixed-width columns joined by ``separator``; ``bare=True`` writes only the message."""
        if not verbose:
            return
        msg = self._format_columns(msg, column_width, align, separator)
        if color is not None and self.has_colors:
            msg = self.colorize(msg, color)
        self.logger.info(self.print(str(msg), lvl), extra={"bare": bare})

    def debug(self, msg: object, lvl: int = 0, verbose: bool = True, color: str | None = None, *, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", separator: str = " ", bare: bool = False) -> None:
        """debug(msg, ...): log a debug message, optionally with fixed-width columns."""
        if not verbose:
            return
        msg = self._format_columns(msg, column_width, align, separator)
        if color is not None and self.has_colors:
            msg = self.colorize(msg, color)
        self.logger.debug(self.print(str(msg), lvl), extra={"bare": bare})

    def warning(self, msg: object, lvl: int = 0, verbose: bool = True, color: str = "yellow", *, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", separator: str = " ", bare: bool = False) -> None:
        """warning(msg, ...): log a warning message, optionally with fixed-width columns."""
        if not verbose:
            return
        msg = self._format_columns(msg, column_width, align, separator)
        if self.has_colors:
            msg = self.colorize(msg, color)
        self.logger.warning(self.print(str(msg), lvl), extra={"bare": bare})

    def error(self, msg: object, lvl: int = 0, verbose: bool = True, color: str = "red", *, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", separator: str = " ", bare: bool = False) -> None:
        """error(msg, ...): log an error message, optionally with fixed-width columns."""
        if not verbose:
            return
        msg = self._format_columns(msg, column_width, align, separator)
        if self.has_colors:
            msg = self.colorize(msg, color)
        self.logger.error(self.print(str(msg), lvl), extra={"bare": bare})

    def exception(self, msg: object = "", lvl: int = 0, *, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left", **kwargs: Any) -> None:
        """exception(msg='', ...): log an optional column row with the current traceback.

        Call inside an ``except`` block; outside one it behaves like
        :meth:`error`.  The traceback is passed via ``exc_info=True`` so the
        file handler records it too.
        """
        msg = self._format_columns(msg, column_width, align)
        try:
            self.logger.error(self.print(str(msg), lvl), exc_info=True, **kwargs)
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------------------- utilities

    @staticmethod
    def breakline(n: int) -> None:
        """Print ``n`` blank lines to stdout."""
        for _ in range(n):
            print()

    def title(self, tail: str, desired_size: int = 50, fill: str = "=", lvl: int = 0, verbose: bool = True, color: str | None = None, column_width: int | Sequence[int] | None = None, align: str | Sequence[str] = "left") -> None:
        """title(tail, ...): log a title centered with ``fill`` and optional column padding.

        Args:
            tail: Text centered within the title.
            desired_size: Target total width of the title.
            fill: Filler character(s) repeated either side of ``tail``.
            lvl: Indentation level.
            verbose: Whether to log (default True).
            color: Optional color name applied when console colors are on.
            column_width: Optional minimum width of the generated title column.
            align: Alignment of the generated title in that column.
        """
        if not verbose:
            return
        tail_length = len(tail)
        lvl_len     = 2 + lvl * 3 * 2
        if tail_length + lvl_len > desired_size:
            self.info(tail, lvl, verbose, color, column_width=column_width, align=align)
            return
        fill_len  = max(1, len(fill))
        fill_size = (desired_size - tail_length) // (2 * fill_len)
        out       = (fill * fill_size) + tail + (fill * fill_size)
        if len(out) < desired_size:
            out += fill[0] * max(0, desired_size - len(out) - 1)
        elif len(out) > desired_size:
            out = out[:desired_size]
        self.info(out, lvl, verbose, color, column_width=column_width, align=align)

    def timing(self, func: Callable[..., T]) -> Callable[..., T]:
        """Decorate ``func`` to log its execution time at debug level.

        Emits ``Starting 'name'...`` before the call and
        ``Finished 'name' in X seconds.`` after it.  Use as ``@logger.timing``.
        """
        name = getattr(func, "__name__", type(func).__name__)

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            self.debug(f"Starting '{name}'...")
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                elapsed = time.perf_counter() - start
                self.debug(f"Finished '{name}' in {elapsed:.4f} seconds.")

        return wrapper

    @contextmanager
    def timed(self, name: str, lvl: int = 0, *, verbose: bool = True, color: str | None = None) -> Iterator[None]:
        """Time a block and log its start, end and failure.

        Emits ``name | started`` before the block, ``name | finished in X s``
        after it, and ``name | failed after X s`` at error level when the block
        raises; the exception propagates unchanged.

        Args:
            name: Label of the block.
            lvl: Indentation level of the records.
            verbose: Emit the records only when true.
            color: Color of the start and finish records; the failure record is red.
        """
        self.info(f"{name} | started", lvl, verbose, color)
        started = time.perf_counter()
        try:
            yield
        except BaseException:
            self.error(f"{name} | failed after {time.perf_counter() - started:.3f} s", lvl, verbose, color="red")
            raise
        else:
            self.info(f"{name} | finished in {time.perf_counter() - started:.3f} s", lvl, verbose, color)

    def capture_warnings(self, lvl: int = 1) -> None:
        """
        Send every Python warning to this logger, as a warning line at depth ``lvl``, in place of the plain text on ``stderr``.

        The hook is process-wide (``warnings.showwarning``): the last logger that calls it receives the warnings, and with it the log
        file of a run. The filters of ``warnings`` still decide which warnings appear; by default a warning from one place appears once.
        """
        def show(message, category, filename, lineno, file=None, line=None) -> None:
            self.warning(f"{category.__name__}: {message}", lvl=lvl)

        warnings.showwarning = show

    # ------------------------------------------------------------- lifecycle

    def close(self) -> None:
        """Flush, close, and detach every handler attached to this logger."""
        for handler in list(self.logger.handlers):
            try:
                handler.flush()
                handler.close()
            finally:
                self.logger.removeHandler(handler)

    def __enter__(self) -> Logger:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> Literal[False]:
        self.close()
        return False


# ---------------------------------------------------------------------------
# Argument table
# ---------------------------------------------------------------------------

def print_arguments(
    parser: Any,
    logger: Any | None = None,
    title: str = "Options for the script",
    columnsize: int = 30,
) -> None:
    """Print ``parser``'s options in a formatted table.

    Args:
        parser: An ``argparse.ArgumentParser`` (or anything with ``_actions``).
        logger: Optional ``Logger``; when None the table is printed to stdout.
        title: Title displayed above the options table.
        columnsize: Width of the "Option" column.
    """
    default_size      = 15
    description_size  = 70
    border            = f"|{'-' * (columnsize + 2)}|{'-' * (default_size + 2)}|{'-' * (description_size + 2)}|"
    header            = (
        f"| {'Option':<{columnsize}} | {'Default':<{default_size}} "
        f"| {'Description':<{description_size}} |"
    )
    rows = [
        f"| {a.dest:<{columnsize}} | {str(a.default):<{default_size}} |"
        f" {str(a.help):<{description_size}} |"
        for a in parser._actions
    ]

    if logger is None:
        print("\n")
        print(f"Title: {title}")
        for line in [border, header, border, *rows, border]:
            print(line)
    else:
        logger.breakline(1)
        logger.title(title, 50, "#", 0)
        for line in [border, header, border, *rows, border]:
            logger.info(line, lvl=0)
        logger.breakline(1)


# ---------------------------------------------------------------------------
# Timing summary
# ---------------------------------------------------------------------------

class Timer(dict):
    """Accumulating wall time per named phase.

    Each ``with timer(name):`` adds one more interval to ``name``, so a phase
    entered several times (per step, per increment) reports its total. The dict
    is the ``phase_durations`` argument of :func:`log_timing_summary`.
    """

    @contextmanager
    def __call__(self, name: str) -> Iterator[None]:
        """Add the duration of the block to ``name``; a failing block still counts."""
        started = time.perf_counter()
        try:
            yield
        finally:
            self[name] = self.get(name, 0.0) + time.perf_counter() - started


def _isclose(a: float, b: float, rtol: float = 1e-3, atol: float = 1e-4) -> bool:
    """Sameness check within relative/absolute tolerance (no numpy)."""
    return abs(a - b) <= max(rtol * max(abs(a), abs(b)), atol)


def log_timing_summary(
    logger: Logger,
    phase_durations: dict[str, float] | None = None,
    total_duration: float | None = None,
    title: str = "Timing Summary",
    phase_col_width: int = 18,
    duration_col_width: int = 14,
    duration_precision: int = 4,
    lvl: int = 0,
    add_total_row: bool = True,
    extra_info: Iterable[str] | None = None,
) -> None:
    """Log a timing summary in a tabular format using ``logger``.

    Args:
        logger: Logger instance used to emit the table.
        phase_durations: Mapping of phase name (str) to duration (float).
        total_duration: Overall duration (optional).  With ``add_total_row``, a
            "Total" row is appended; if the value differs from the phase sum
            beyond tolerance, a warning is logged.
        title: Title displayed above the table.
        phase_col_width: Width of the "Phase" column.
        duration_col_width: Width of the "Duration (s)" column.
        duration_precision: Decimal places for durations.
        lvl: Base indentation level.
        add_total_row: Include a Total row (the computed sum when
            ``total_duration`` is None).
        extra_info: Optional extra lines logged below the table; lines
            mentioning "samples/sec" or "performance" are moved after the
            table.
    """
    if logger is None:
        print("Error: Logger instance is required for log_timing_summary.")
        return

    phase_durations = phase_durations or {}

    phase_header       = "Phase"
    duration_header    = "Duration (s)"
    phase_col_width    = max(phase_col_width, len(phase_header))
    duration_col_width = max(duration_col_width, len(duration_header))

    separator = f"|{'-' * (phase_col_width + 2)}|{'-' * (duration_col_width + 2)}|"
    header_fmt = f"| {phase_header:<{phase_col_width}} | {duration_header:>{duration_col_width}} |"
    row_fmt = (
        f"| {{phase_name:<{phase_col_width}}} "
        f"| {{duration:>{duration_col_width}.{duration_precision}f}} |"
    )
    empty_row_fmt = f"| {{msg:<{phase_col_width + duration_col_width + 3}}} |"

    logger.title(f"{title}", 50, "#", lvl)

    # Split extra info: performance lines are held for below the table.
    perf_string = None
    filtered    = []
    for info in extra_info or ():
        lowered = info.lower()
        if "samples/sec" in lowered or "performance" in lowered:
            perf_string = info
        else:
            filtered.append(info)
    for info in filtered:
        logger.info(info, lvl=lvl + 1)

    # Table header, then phase durations, then the total row.
    logger.info(separator, lvl=lvl + 1)
    logger.info(header_fmt, lvl=lvl + 1)
    logger.info(separator, lvl=lvl + 1)

    calculated_sum = 0.0
    if phase_durations:
        for name, duration in phase_durations.items():
            logger.info(row_fmt.format(phase_name=name, duration=duration), lvl=lvl + 1)
            calculated_sum += duration
    else:
        logger.info(empty_row_fmt.format(msg="No phases timed"), lvl=lvl + 1)

    if add_total_row:
        logger.info(separator, lvl=lvl + 1)
        if total_duration is not None and not _isclose(total_duration, calculated_sum):
            logger.warning(
                f"Provided total duration ({total_duration:.4f}s) differs from sum of "
                f"phases ({calculated_sum:.4f}s). Using provided total.",
                lvl=lvl + 2,
            )
        actual_total = total_duration if total_duration is not None else calculated_sum
        if actual_total is not None:
            logger.info(row_fmt.format(phase_name="Total", duration=actual_total), lvl=lvl + 1)
        else:
            logger.info(empty_row_fmt.format(msg="Total duration not available"), lvl=lvl + 1)

    logger.info(separator, lvl=lvl + 1)
    if perf_string:
        logger.info(perf_string, lvl=lvl + 1)


# ---------------------------------------------------------------------------
# Global logger singleton
# ---------------------------------------------------------------------------

_G_LOGGER: Logger | None = None
_G_LOGGER_PID: int | None = None
_G_LOCK = threading.Lock()


def _apply_html(logger: Logger, kwargs: Mapping[str, Any]) -> Logger:
    """Apply an explicit ``html`` setting of ``get_global_logger`` to the cached logger, so re-running a notebook cell with ``html=False`` takes effect."""
    if "html" in kwargs and kwargs["html"] != logger.html:
        logger.set_html(kwargs["html"])
    return logger


def get_global_logger(**kwargs: Any) -> Logger:
    """Return one ``Logger`` per process (PID), safe across threads and forks.

    The first call in a process constructs the logger; later calls return the
    cached instance.  The initialization banner is emitted at most once per
    program, guarded by an inherited environment sentinel so forked workers do
    not repeat it.

    Args:
        **kwargs: Forwarded to :class:`Logger`; supports ``name``, ``lvl``,
            ``append_ts``, ``use_ts_in_cmd``, ``logfile``, ``html``.

    Returns:
        Logger: The process-wide logger instance.
    """
    global _G_LOGGER, _G_LOGGER_PID
    pid = os.getpid()

    if _G_LOGGER is not None and _G_LOGGER_PID == pid:
        return _apply_html(_G_LOGGER, kwargs)

    with _G_LOCK:
        if _G_LOGGER is not None and _G_LOGGER_PID == pid:
            return _apply_html(_G_LOGGER, kwargs)

        logger = Logger(
            name            = kwargs.get("name", "Global"),
            lvl             = kwargs.get("lvl"),
            append_ts       = kwargs.get("append_ts", True),
            use_ts_in_cmd   = kwargs.get("use_ts_in_cmd", True),
            logfile         = kwargs.get("logfile"),
            html            = kwargs.get("html", False),
        )

        # Banner once per program; the sentinel survives fork() so workers
        # (which inherit it) stay quiet.
        if os.environ.get("GEN_PYTHON_LOGGER_INIT_DONE", "0") != "1":
            os.environ["GEN_PYTHON_LOGGER_INIT_DONE"] = "1"
            if os.environ.get("PY_BACKEND_INFO", "0") != "0":
                logger.title("Global Logger initialized!", 50, "#", 0)

        _G_LOGGER     = logger
        _G_LOGGER_PID = pid
        return _G_LOGGER


def get_logger(**kwargs: Any) -> Logger:
    """Create a new ``Logger`` instance (no caching).

    Args:
        **kwargs: Forwarded to :class:`Logger`; supports ``name``, ``lvl``,
            ``append_ts``, ``use_ts_in_cmd``, ``logfile``, ``html``.

    Returns:
        Logger: A new Logger instance.
    """
    return Logger(
        name            = kwargs.get("name", "Global"),
        lvl             = kwargs.get("lvl"),
        append_ts       = kwargs.get("append_ts", True),
        use_ts_in_cmd   = kwargs.get("use_ts_in_cmd", True),
        logfile         = kwargs.get("logfile"),
        html            = kwargs.get("html", False),
    )


def stamped(text: str) -> None:
    """
    Print ``text`` after a time stamp in ``DATE_FMT``, for a console line that is no log record (a preview, an exit status).

    The line goes to standard output and is flushed at once, so it keeps its place among the lines of a job log.
    """
    print(f"{datetime.now().strftime(DATE_FMT)} {text}", flush=True)


from .runtime import SlurmMonitor, memory_usage_gb, peak_memory_gb  # noqa: E402,F401


# ---------------------------------------------------------------------------
#! EOF
# ---------------------------------------------------------------------------
