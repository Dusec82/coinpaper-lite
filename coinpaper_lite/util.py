"""Small filesystem helpers shared by configuration, service and adapters."""
import os
from pathlib import Path
import tempfile


def atomic_write(path, data, mode=0o644):
    """Replace a file atomically; a final symlink is replaced, not followed."""
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
