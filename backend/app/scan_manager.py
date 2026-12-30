"""Single-flight background task manager for scans and backtests."""
from threading import Event, Lock, Thread
from datetime import datetime, timezone

_lock = Lock()
_cancel = Event()


class Cancelled(Exception):
    pass


def request_cancel(task_name):
    """Ask a running task to stop at its next checkpoint."""
    with _lock:
        if not (_state["running"] and _state["task"] == task_name):
            return False
        _cancel.set()
        _state["message"] = "Cancelling"
        return True


def forget_result(task_name, owner=None):
    """Drop a finished task's result, so a cleared result does not come back."""
    with _lock:
        if _state["task"] == task_name and _state["owner"] == owner and not _state["running"]:
            _state["result"] = None


def check_cancel():
    if _cancel.is_set():
        raise Cancelled()
_state = {
    "running": False, "task": None, "status": "idle", "progress": 0,
    "total": 0, "message": "Ready", "started_at": None, "finished_at": None,
    "result": None, "error": None, "owner": None,
}


def get_state():
    with _lock:
        return dict(_state)


def update_progress(progress=None, total=None, message=None):
    with _lock:
        if progress is not None:
            _state["progress"] = int(progress)
        if total is not None:
            _state["total"] = int(total)
        if message is not None:
            _state["message"] = str(message)


def _run(task_name, fn):
    try:
        result = fn(progress_callback=update_progress)
        with _lock:
            _state.update(status="completed", progress=_state["total"] or 1,
                          message="Completed", result=result, error=None,
                          finished_at=datetime.now(timezone.utc).isoformat())
    except Cancelled:
        with _lock:
            _state.update(status="cancelled", message="Cancelled", error=None,
                          finished_at=datetime.now(timezone.utc).isoformat())
    except Exception as exc:
        with _lock:
            _state.update(status="failed", message="Task failed", error=str(exc),
                          finished_at=datetime.now(timezone.utc).isoformat())
    finally:
        with _lock:
            _state["running"] = False


def start_task(task_name, fn, owner=None):
    with _lock:
        if _state["running"]:
            return {"accepted": False, **dict(_state)}
        _cancel.clear()
        _state.update(
            running=True, task=task_name, owner=owner, status="running", progress=0, total=0,
            message="Starting " + task_name, started_at=datetime.now(timezone.utc).isoformat(),
            finished_at=None, result=None, error=None,
        )
        thread = Thread(target=_run, args=(task_name, fn), daemon=True)
        thread.start()
        return {"accepted": True, **dict(_state)}
