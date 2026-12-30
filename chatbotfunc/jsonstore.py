"""Crash-safe JSON writes for the small stores under data/."""

import json
import os
import tempfile


def write_json(path: str, data, **dump_kwargs) -> None:
    """Write via a temp file + rename, so a crash or kill mid-write leaves the
    previous file intact instead of a truncated one."""
    dump_kwargs.setdefault("indent", 2)
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=os.path.basename(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, **dump_kwargs)
        os.chmod(tmp, 0o644)  # mkstemp defaults to 0600
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
