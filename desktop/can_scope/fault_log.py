"""Write unexpected background errors to a log file and tell the user.

Windowed builds run without a console (``sys.stderr`` is ``None``), so an
exception in a worker thread, an asyncio task or a Qt slot used to vanish
without a trace.  ``setup()`` sends the ``can_scope`` logger to a small
rotating file in the app data folder, and ``install_hooks()`` routes uncaught
exceptions there and to a callback that shows a short notice in the window.
"""
import logging
import logging.handlers
import os
from pathlib import Path
import sys
import threading

LOG = logging.getLogger('can_scope')
FILE_NAME = 'can-scope.log'
MAX_BYTES = 1_000_000
BACKUPS = 2


def setup(folder):
    """Log to ``<folder>/logs/can-scope.log``; returns the path, or None if it cannot be written."""
    path = Path(folder) / 'logs' / FILE_NAME
    for handler in LOG.handlers:
        if getattr(handler, 'baseFilename', None) == str(path):
            return path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            path.parent.chmod(0o700)
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding='utf-8')
    except OSError:
        return None
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s [%(threadName)s] %(message)s'))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    # Keep these records out of the root logger: windowed builds have no stderr.
    LOG.propagate = False
    return path


def install_hooks(notify):
    """Log every uncaught exception and call ``notify()`` (from any thread).

    ``notify`` must be thread-safe, e.g. a Qt signal's ``emit``.  Returns a
    function that restores the previous hooks.
    """
    previous_sys, previous_thread = sys.excepthook, threading.excepthook

    def tell():
        try:
            notify()
        except Exception:
            LOG.exception('could not show the error notice')

    def sys_hook(kind, value, trace):
        if issubclass(kind, KeyboardInterrupt):
            previous_sys(kind, value, trace)
            return
        LOG.error('uncaught exception', exc_info=(kind, value, trace))
        if sys.stderr is not None:
            previous_sys(kind, value, trace)
        tell()

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread is not None else '?'
        LOG.error('uncaught exception in thread %s', name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        if sys.stderr is not None:
            previous_thread(args)
        tell()

    sys.excepthook, threading.excepthook = sys_hook, thread_hook

    def restore():
        sys.excepthook, threading.excepthook = previous_sys, previous_thread
    return restore


def loop_handler(notify):
    """An asyncio exception handler that logs the context and calls ``notify()``."""
    def handle(loop, context):
        exc = context.get('exception')
        message = context.get('message') or 'asyncio error'
        task = context.get('task') or context.get('future')
        where = f' ({task.get_name()})' if hasattr(task, 'get_name') else ''
        LOG.error('%s%s', message, where, exc_info=(type(exc), exc, exc.__traceback__) if exc else None)
        try:
            notify()
        except Exception:
            LOG.exception('could not show the error notice')
    return handle
