from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import Any

BOT_PACKAGE_PATH = Path(__file__).parent
BOT_MODULE_PATH = Path(__file__).with_name("bot.py")
DEFAULT_LOG_PATH = Path("modules/telegram_store/logs/bot.log")
DEFAULT_LOCK_PATH = Path("modules/telegram_store/data/bot.lock")
DEFAULT_RELOAD_PATH = Path("modules/telegram_store/data/reload.request")

def code_fingerprint(path: str | Path = BOT_PACKAGE_PATH) -> str:
    target = Path(path)
    if target.is_dir():
        digest = hashlib.sha256()
        for source in sorted(target.glob("*.py")):
            digest.update(source.name.encode("utf-8"))
            digest.update(source.read_bytes())
        return digest.hexdigest()[:12]
    return hashlib.sha256(target.read_bytes()).hexdigest()[:12]

LOADED_FINGERPRINT = code_fingerprint()

def code_stale(
    path: str | Path = BOT_PACKAGE_PATH,
    loaded: str | None = None,
) -> bool:
    try:
        current = code_fingerprint(path)
    except OSError:
        return False
    return current != str(LOADED_FINGERPRINT if loaded is None else loaded)

def request_reload(path: str | Path | None = None, note: str = "") -> Path:
    """Ask a supervised bot to restart by dropping a marker file.

    The marker is a file instead of a signal so it also works on Windows,
    where the bot may be started hidden without a console.
    """
    target = Path(DEFAULT_RELOAD_PATH if path is None else path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"{time.time():.3f} {note}\n", encoding="utf-8")
    return target

def reload_requested(path: str | Path | None = None) -> bool:
    """Return True once when a reload marker exists, consuming it."""
    target = Path(DEFAULT_RELOAD_PATH if path is None else path)
    try:
        target.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return False
    return True

def acquire_instance_lock(path: str | Path = DEFAULT_LOCK_PATH) -> Any | None:
    locked_path = Path(path)
    locked_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(locked_path, "a+")
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle

def release_instance_lock(handle: Any) -> None:
    if handle is None:
        return
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        handle.close()
