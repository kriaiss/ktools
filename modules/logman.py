import os
import time
from contextlib import contextmanager
from PyQt6.QtCore import QObject, pyqtSignal

KTOOLS_PROFILE = os.environ.get("KTOOLS_PROFILE", "") == "1"


def perf_now():
    return time.perf_counter()


def perf_log(tag, start_ts, threshold_ms=0.0):
    if not KTOOLS_PROFILE:
        return
    elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
    if elapsed_ms >= threshold_ms:
        sys_stdout = getattr(perf_log, "_stdout", None)
        line = f"ktools[perf]: {tag} = {elapsed_ms:.2f} ms\n"
        if sys_stdout is not None:
            sys_stdout.write(line)
        else:
            print(line, end="")


@contextmanager
def perf_span(tag, threshold_ms=8.0):
    if not KTOOLS_PROFILE:
        yield
        return
    t0 = time.perf_counter()
    try:
        yield
    finally:
        perf_log(tag, t0, threshold_ms=threshold_ms)


class LogEmitter(QObject):
    sig_log = pyqtSignal(str)


class LogStream:
    def __init__(self, emitter, original_stream):
        self.emitter = emitter
        self.original_stream = original_stream
        self._buffer = ""
        perf_log._stdout = original_stream

    def write(self, text):
        self.original_stream.write(text)
        self._buffer += str(text)
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.strip()
            if line:
                self.emitter.sig_log.emit(line)

    def flush(self):
        self.original_stream.flush()
        if self._buffer.strip():
            self.emitter.sig_log.emit(self._buffer.strip())
            self._buffer = ""

    def isatty(self):
        return getattr(self.original_stream, "isatty", lambda: False)()

    def fileno(self):
        return getattr(self.original_stream, "fileno", lambda: 1)()

    @property
    def encoding(self):
        return getattr(self.original_stream, "encoding", "utf-8")

    @property
    def errors(self):
        return getattr(self.original_stream, "errors", "replace")

    @property
    def buffer(self):
        return getattr(self.original_stream, "buffer", self.original_stream)

    def writable(self):
        return True

    def readable(self):
        return False
