"""Small filesystem helpers shared by configuration, service and adapters."""
import os
from pathlib import Path
import tempfile


def atomic_write(path, data, mode=0o644):
    """Replace a file atomically, preserving a final symlink."""
    path = Path(path)
    target = path
    if path.is_symlink():
        try:
            target = path.resolve(strict=False)
        except (OSError, RuntimeError) as error:
            raise OSError(f"cannot resolve symlink {path}: {error}") from None
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix="." + target.name + ".")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
