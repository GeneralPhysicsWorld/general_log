from __future__ import annotations

import json

import pytest

from general_log.run import History, Run


def test_history_marks_an_interrupted_run(tmp_path):
    """A block that ends with an exception writes the rows it has, with the status; a block that ends normally writes nothing."""
    rows = [{"step": 0, "energy": -1.0}]
    run  = Run(tmp_path, {"name": "test"})
    with History(run, lambda: {"train": rows}):
        pass
    assert not (tmp_path / "history.json").exists()

    with pytest.raises(KeyboardInterrupt), History(run, lambda: {"train": rows}):
        rows.append({"step": 1, "energy": -2.0})
        raise KeyboardInterrupt
    saved = json.loads((tmp_path / "history.json").read_text())
    assert saved["run"]["status"] == "stopped" and saved["history"]["train"] == rows
