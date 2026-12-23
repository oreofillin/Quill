"""
Run Quill on a thread with a big stack, so deep recursion works.

Why this is needed
------------------
Every Quill function call is a few nested *Python* calls, and every Python
call (on CPython 3.9/3.10) also uses space on the *C* stack. Two limits apply:

  * Python's recursion limit (sys.setrecursionlimit). Hitting it raises a
    catchable RecursionError, which Quill reports as "Stack overflow".
  * The real C stack of the thread. Running out of THAT is a hard crash
    (segfault/bus error) with no error message at all.

The main thread's C stack is fixed by the OS (8 MB on macOS), which only fits
a few thousand Quill calls. So we can't just raise the recursion limit. We
need a bigger stack too. Python lets us choose the stack size of *new*
threads, so Quill runs on its own thread with a large stack, and the
recursion limit is set so that Python always stops us *before* that stack
runs out.

Sizing (measured on Python 3.9, macOS): one Quill call costs about 2.7 KB of
C stack (about 4 Python frames at ~700 bytes each). The limit is the smaller
of MAX_FRAMES and stack_size / BYTES_PER_FRAME (2.5 KB, ~3x what a frame
needs), so Python always gives up well before the stack runs out.

MAX_FRAMES = 200,000 is about 50,000 nested Quill calls (the main thread
managed ~2,450). It is capped, not as big as 1 GB allows, because runaway
recursion fills the whole allowance before failing, and each frame also
costs heap memory: 200k frames peak around 300 MB, while ~420k would be
~650 MB just to report a bug. The 1 GB is virtual address space. The OS
only commits pages the stack actually touches, so a shallow program uses
no extra memory.
"""

import ctypes
import sys
import threading

STACK_SIZES = (1024 << 20, 256 << 20, 64 << 20)   # try 1 GB, then smaller
BYTES_PER_FRAME = 2560                             # ~3x the measured cost
MAX_FRAMES = 200_000                               # ~50,000 Quill calls

_state = threading.local()      # .deep is True on threads run_deep created


def run_deep(fn, *args):
    """Call fn(*args) on a big-stack thread and return its result (or raise
    its exception) as if it had been called directly."""
    if getattr(_state, "deep", False):          # already on a deep thread
        return fn(*args)

    result = {}

    def worker(limit):
        _state.deep = True
        sys.setrecursionlimit(limit)
        try:
            result["value"] = fn(*args)
        except BaseException as e:              # re-raised on the caller's thread
            result["error"] = e

    # Read the old limit BEFORE starting the thread: the worker raises it as
    # its first step, so reading it afterwards races and may "restore" the
    # raised limit, leaving the main thread unprotected.
    old_limit = sys.getrecursionlimit()
    thread = _start(worker)
    try:
        _join(thread)
    finally:
        # The limit is process-wide: put it back once the deep thread is done,
        # so the main thread (with its small 8 MB stack) stays safe.
        sys.setrecursionlimit(old_limit)

    if "error" in result:
        raise result["error"].with_traceback(result["error"].__traceback__)
    return result.get("value")


def _start(worker):
    """Start `worker` on the biggest stack the OS will give us."""
    old_size = threading.stack_size()
    try:
        for size in STACK_SIZES:
            try:
                threading.stack_size(size)
                limit = min(MAX_FRAMES, size // BYTES_PER_FRAME)
                thread = threading.Thread(target=worker, args=(limit,),
                                          daemon=True, name="quill")
                thread.start()
                return thread
            except (ValueError, RuntimeError):  # size refused / thread won't start
                continue
        # Last resort: default stack and Python's current, safe limit.
        threading.stack_size(0)
        thread = threading.Thread(target=worker, args=(sys.getrecursionlimit(),),
                                  daemon=True, name="quill")
        thread.start()
        return thread
    finally:
        threading.stack_size(old_size)


def _join(thread):
    """Wait for the thread, passing Ctrl-C on to it.

    Signals (Ctrl-C) are only delivered to Python's main thread, so a Quill
    infinite loop on the worker would ignore them. When the main thread gets
    KeyboardInterrupt we raise the same exception inside the worker, which
    unwinds it cleanly, then let it propagate here as usual."""
    try:
        thread.join()
    except KeyboardInterrupt:
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(thread.ident), ctypes.py_object(KeyboardInterrupt))
        # If the worker is blocked in C (e.g. waiting in input()), it can't
        # notice until it returns. It's a daemon thread, so it won't keep
        # the process alive.
        thread.join(timeout=1.0)
        raise
