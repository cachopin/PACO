"""One cooperative writer per DuckDB file, across threads and processes."""

import os
from pathlib import Path
from threading import Lock

_OWNERS = set()
_GUARD = Lock()


class WriterBusy(RuntimeError):
    pass


class WriterLease:
    def __init__(self, path):
        self.key = os.path.normcase(str(Path(path).resolve()))
        self.file = None
        with _GUARD:
            if self.key in _OWNERS:
                raise WriterBusy(
                    "Database already has a PACO writer; use its shared service boundary"
                )
            _OWNERS.add(self.key)
        try:
            self.file = open(self.key + ".writer.lock", "a+b")
            if self.file.seek(0, 2) == 0:
                self.file.write(b"0")
                self.file.flush()
            self.file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException as exc:
            if self.file:
                self.file.close()
            with _GUARD:
                _OWNERS.discard(self.key)
            if isinstance(exc, OSError):
                raise WriterBusy(
                    "Database has another writer or its ownership lock is unavailable"
                ) from exc
            raise

    def close(self):
        if self.file is not None:
            self.file.close()  # The OS releases locks on close/process death.
            self.file = None
            with _GUARD:
                _OWNERS.discard(self.key)
