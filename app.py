"""RAMPilot: memory-aware task admission + contiguous-memory allocation lab.

This application has two deliberately separate views of memory:
1. Windows-visible live RAM statistics gathered through psutil.
2. A synthetic contiguous-memory model used for allocation/fragmentation experiments.

The job queue starts small, bounded demonstration workloads inside this Python process.
It does not take control of Windows' real memory manager or allocate OS physical pages directly.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime
import hashlib
import os
import threading
import time
from typing import Any

from flask import Flask, jsonify, render_template, request

try:
    import psutil
except ImportError:  # The app can still show its simulator if psutil is missing.
    psutil = None

app = Flask(__name__)
TOTAL_MB = 1024
MAX_JOB_MB = 64
MAX_ACTIVE_DEMO_MB = 192
MAX_JOBS_IN_HISTORY = 40


def clock_text(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts or time.time()).strftime("%H:%M:%S")


def read_memory_snapshot() -> dict[str, Any]:
    """Read real OS-visible memory counters; never infer a physical hole map."""
    if psutil is None:
        return {
            "available": False,
            "error": "psutil is not installed. Run RUN_WINDOWS.bat or install requirements.txt.",
            "timestamp": clock_text(),
        }
    try:
        vm = psutil.virtual_memory()
        processes = []
        for proc in psutil.process_iter(["pid", "name", "memory_info", "memory_percent", "status"]):
            try:
                info = proc.info
                mem_info = info.get("memory_info")
                processes.append({
                    "pid": info.get("pid"),
                    "name": info.get("name") or "Unknown process",
                    "memory_mb": round(mem_info.rss / (1024 * 1024), 1) if mem_info else 0,
                    "memory_pct": round(float(info.get("memory_percent") or 0), 2),
                    "status": info.get("status") or "unknown",
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        processes.sort(key=lambda item: item["memory_mb"], reverse=True)
        try:
            boot_time = datetime.fromtimestamp(psutil.boot_time()).strftime("%Y-%m-%d %H:%M")
        except Exception:
            boot_time = "Unavailable"
        return {
            "available": True,
            "timestamp": clock_text(),
            "hostname": os.environ.get("COMPUTERNAME", os.environ.get("HOSTNAME", "This computer")),
            "boot_time": boot_time,
            "total_gb": round(vm.total / (1024 ** 3), 2),
            "available_gb": round(vm.available / (1024 ** 3), 2),
            "used_gb": round((vm.total - vm.available) / (1024 ** 3), 2),
            "used_pct": round(vm.percent, 1),
            "process_count": len(processes),
            "processes": processes[:20],
            "available_mb": int(vm.available / (1024 ** 2)),
            "total_mb": int(vm.total / (1024 ** 2)),
        }
    except Exception as exc:
        return {"available": False, "error": f"Could not read system memory: {exc}", "timestamp": clock_text()}


class MemoryLab:
    """Synthetic contiguous memory with a strict total-size invariant."""

    def __init__(self, total: int = TOTAL_MB):
        self.total = total
        self.blocks: list[dict[str, Any]] = [{"pid": None, "size": total, "start": 0}]
        self.events: list[dict[str, str]] = []
        self.log("Initialized", f"{total} MB contiguous-memory model created.")

    def log(self, title: str, detail: str) -> None:
        self.events.insert(0, {"time": clock_text(), "title": title, "detail": detail})
        self.events = self.events[:30]

    def recalc(self) -> None:
        merged: list[dict[str, Any]] = []
        for block in self.blocks:
            if merged and merged[-1]["pid"] is None and block["pid"] is None:
                merged[-1]["size"] += block["size"]
            else:
                merged.append({"pid": block["pid"], "size": block["size"], "start": 0})
        cursor = 0
        for block in merged:
            block["start"] = cursor
            cursor += block["size"]
        if cursor != self.total:
            raise RuntimeError(f"Memory invariant broken: {cursor} != {self.total}")
        self.blocks = merged

    def metrics(self) -> dict[str, Any]:
        holes = [block["size"] for block in self.blocks if block["pid"] is None]
        used = sum(block["size"] for block in self.blocks if block["pid"] is not None)
        free = sum(holes)
        largest = max(holes, default=0)
        return {
            "total_mb": self.total,
            "used_mb": used,
            "free_mb": free,
            "largest_hole_mb": largest,
            "external_fragmentation_mb": max(0, free - largest) if free else 0,
            "utilization_pct": round(100 * used / self.total, 1),
            "free_holes": len(holes),
        }

    @staticmethod
    def _adaptive_score(hole_size: int, request_size: int, lookahead: list[int]) -> tuple[int, int, int]:
        """Look-Ahead Fit score: preserve a remainder useful for near-future jobs.

        First prefer a remainder that can accommodate more of the next three requests.
        Then penalize a non-zero remainder too small for the smallest forecast request.
        Finally prefer the smaller remainder to avoid needless waste.
        """
        remainder = hole_size - request_size
        next_requests = [n for n in lookahead[:3] if n > 0]
        future_fit_count = sum(1 for n in next_requests if remainder >= n)
        tiny_remainder_penalty = 0
        if remainder > 0 and next_requests and remainder < min(next_requests):
            tiny_remainder_penalty = 1
        return (-future_fit_count, tiny_remainder_penalty, remainder)

    def allocate(self, pid: Any, size: Any, algorithm: str = "first", lookahead: list[int] | None = None) -> tuple[bool, str, int]:
        pid = str(pid or "").strip()
        try:
            size = int(size)
        except (TypeError, ValueError):
            return False, "Size must be a whole number of MB.", 0
        if not pid:
            return False, "Enter a process ID.", 0
        if len(pid) > 16:
            return False, "Process ID must be 16 characters or fewer.", 0
        if size <= 0:
            return False, "Size must be greater than zero.", 0
        if size > self.total:
            return False, f"Request exceeds simulated capacity ({self.total} MB).", 0
        if any(block["pid"] and str(block["pid"]).lower() == pid.lower() for block in self.blocks):
            return False, f"{pid} is already allocated.", 0

        fitting = [i for i, block in enumerate(self.blocks) if block["pid"] is None and block["size"] >= size]
        if not fitting:
            metrics = self.metrics()
            if metrics["free_mb"] >= size:
                msg = (f"Fragmentation risk: {metrics['free_mb']} MB is free, but the largest hole is "
                       f"{metrics['largest_hole_mb']} MB; request needs {size} MB.")
            else:
                msg = f"Insufficient simulated memory: {metrics['free_mb']} MB free; request needs {size} MB."
            self.log("Allocation failed", msg)
            return False, msg, len(self.blocks)

        steps = 0
        if algorithm == "best":
            steps = len(self.blocks)
            idx = min(fitting, key=lambda i: self.blocks[i]["size"])
        elif algorithm == "worst":
            steps = len(self.blocks)
            idx = max(fitting, key=lambda i: self.blocks[i]["size"])
        elif algorithm == "adaptive":
            steps = len(self.blocks)
            idx = min(fitting, key=lambda i: self._adaptive_score(self.blocks[i]["size"], size, lookahead or []))
        else:
            idx = fitting[0]
            steps = idx + 1

        hole = self.blocks[idx]
        replacement = [{"pid": pid, "size": size, "start": hole["start"]}]
        remaining = hole["size"] - size
        if remaining:
            replacement.append({"pid": None, "size": remaining, "start": hole["start"] + size})
        self.blocks[idx:idx + 1] = replacement
        self.recalc()
        labels = {"first": "First Fit", "best": "Best Fit", "worst": "Worst Fit", "adaptive": "Look-Ahead Fit"}
        msg = f"{pid} allocated {size} MB using {labels.get(algorithm, 'First Fit')}."
        self.log("Allocation succeeded", msg)
        return True, msg, steps

    def deallocate(self, pid: Any) -> tuple[bool, str]:
        pid = str(pid or "").strip()
        for block in self.blocks:
            if block["pid"] and str(block["pid"]).lower() == pid.lower():
                released = block["size"]
                block["pid"] = None
                self.recalc()
                msg = f"Released {pid} ({released} MB); adjacent free holes were merged when possible."
                self.log("Process released", msg)
                return True, msg
        return False, f"Allocated process {pid or '(empty)'} not found."

    def compact(self) -> dict[str, Any]:
        before = self.metrics()
        old_starts = {block["pid"]: block["start"] for block in self.blocks if block["pid"]}
        allocated = [{"pid": b["pid"], "size": b["size"], "start": 0} for b in self.blocks if b["pid"]]
        used = sum(block["size"] for block in allocated)
        cursor = 0
        for block in allocated:
            block["start"] = cursor
            cursor += block["size"]
        self.blocks = allocated + ([{"pid": None, "size": self.total - used, "start": used}] if used < self.total else [])
        self.recalc()
        after = self.metrics()
        moved = [{"pid": block["pid"], "from": old_starts[block["pid"]], "to": block["start"], "size": block["size"]}
                 for block in self.blocks if block["pid"] and old_starts[block["pid"]] != block["start"]]
        self.log("Compaction completed", f"Largest hole {before['largest_hole_mb']} → {after['largest_hole_mb']} MB; total free space remains {after['free_mb']} MB.")
        return {"before": before, "after": after, "moved": moved}

    def reset(self) -> None:
        self.blocks = [{"pid": None, "size": self.total, "start": 0}]
        self.events = []
        self.log("Reset", "All simulated memory is free.")

    def demo(self) -> None:
        self.blocks = [
            {"pid": "P1", "size": 100, "start": 0},
            {"pid": None, "size": 300, "start": 100},
            {"pid": "P3", "size": 200, "start": 400},
            {"pid": None, "size": 150, "start": 600},
            {"pid": "P5", "size": 250, "start": 750},
            {"pid": None, "size": 24, "start": 1000},
        ]
        self.recalc()
        self.log("Demo loaded", "474 MB free across three separated holes. Try predicting or allocating 320 MB.")


class TaskManager:
    """Runs bounded demonstration jobs and uses a memory-aware adaptive queue."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.jobs: dict[str, dict[str, Any]] = {}
        self.queue: deque[str] = deque()
        self.next_id = 1
        self.events: list[dict[str, str]] = []
        self.stop_event = threading.Event()
        self._log("Task manager started", "Background scheduler is ready.")
        self.scheduler = threading.Thread(target=self._scheduler_loop, name="rampilot-scheduler", daemon=True)
        self.scheduler.start()

    def _log(self, title: str, detail: str) -> None:
        self.events.insert(0, {"time": clock_text(), "title": title, "detail": detail})
        self.events = self.events[:25]

    def add(self, name: Any, memory_mb: Any, priority: Any, duration: Any) -> tuple[bool, str, dict[str, Any] | None]:
        name = str(name or "").strip()
        if not name:
            return False, "Enter a task name.", None
        if len(name) > 60:
            return False, "Task name must be 60 characters or fewer.", None
        try:
            memory_mb = int(memory_mb)
            priority = int(priority)
            duration = int(duration)
        except (TypeError, ValueError):
            return False, "Memory, priority and duration must be whole numbers.", None
        if not 4 <= memory_mb <= MAX_JOB_MB:
            return False, f"Demo jobs must request between 4 and {MAX_JOB_MB} MB.", None
        if priority not in (1, 2, 3):
            return False, "Choose a valid priority.", None
        if not 2 <= duration <= 15:
            return False, "Demo duration must be between 2 and 15 seconds.", None

        with self.lock:
            if len(self.jobs) >= MAX_JOBS_IN_HISTORY:
                terminal_ids = [key for key, job in self.jobs.items() if job["status"] in ("completed", "failed", "cancelled")]
                for key in terminal_ids[:max(1, len(self.jobs) - MAX_JOBS_IN_HISTORY + 1)]:
                    self.jobs.pop(key, None)
            if len(self.jobs) >= MAX_JOBS_IN_HISTORY:
                return False, "Task history is full while all listed tasks are still queued or running. Wait for a task to finish or clear finished history.", None
            job_id = f"J{self.next_id:03d}"
            self.next_id += 1
            now = time.time()
            job = {
                "id": job_id, "name": name, "memory_mb": memory_mb, "priority": priority,
                "duration_sec": duration, "status": "queued", "created_at": now,
                "started_at": None, "finished_at": None, "waiting_sec": 0,
                "queue_reason": "Waiting for scheduler admission.", "result": None, "error": None,
            }
            self.jobs[job_id] = job
            self.queue.append(job_id)
            self._log("Task queued", f"{job_id}: {name}, estimated {memory_mb} MB.")
            return True, f"{job_id} added to the memory-aware queue.", self._public_job(job)

    def cancel(self, job_id: str) -> tuple[bool, str]:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return False, "Task not found."
            if job["status"] != "queued":
                return False, "Only waiting tasks can be cancelled. Running demo jobs finish automatically."
            job["status"] = "cancelled"
            job["finished_at"] = time.time()
            self.queue = deque(item for item in self.queue if item != job_id)
            self._log("Task cancelled", f"{job_id}: {job['name']} removed from the waiting queue.")
            return True, f"{job_id} cancelled."

    def clear_finished(self) -> None:
        with self.lock:
            terminal = {"completed", "failed", "cancelled"}
            for job_id in list(self.jobs):
                if self.jobs[job_id]["status"] in terminal:
                    self.jobs.pop(job_id, None)
            self._log("History cleared", "Completed, failed and cancelled task records were removed.")

    @staticmethod
    def _public_job(job: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        created = job.get("created_at") or now
        started = job.get("started_at")
        finished = job.get("finished_at")
        waiting_end = started or finished or now
        return {
            "id": job["id"], "name": job["name"], "memory_mb": job["memory_mb"],
            "priority": job["priority"], "priority_label": {1: "Low", 2: "Normal", 3: "High"}.get(job["priority"], "Normal"),
            "duration_sec": job["duration_sec"], "status": job["status"],
            "created_at": clock_text(created), "started_at": clock_text(started) if started else None,
            "finished_at": clock_text(finished) if finished else None,
            "waiting_sec": round(max(0, waiting_end - created), 1),
            "queue_reason": job.get("queue_reason"),
            "result": job.get("result"), "error": job.get("error"),
        }

    def snapshot(self) -> dict[str, Any]:
        # A lightweight read is sufficient for the queue summary; only the monitor
        # endpoint enumerates the process list.
        available_mb = total_mb = None
        if psutil is not None:
            try:
                vm = psutil.virtual_memory()
                available_mb = int(vm.available / (1024 * 1024))
                total_mb = int(vm.total / (1024 * 1024))
            except Exception:
                pass
        reserve_mb = max(512, int(total_mb * 0.10)) if total_mb else 512
        with self.lock:
            jobs = [self._public_job(job) for job in sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)]
            active_reserved = sum(job["memory_mb"] for job in self.jobs.values() if job["status"] == "running")
            return {
                "jobs": jobs,
                "queue_length": sum(1 for job in self.jobs.values() if job["status"] == "queued"),
                "running_count": sum(1 for job in self.jobs.values() if job["status"] == "running"),
                "active_reserved_mb": active_reserved,
                "active_limit_mb": MAX_ACTIVE_DEMO_MB,
                "max_job_mb": MAX_JOB_MB,
                "system_available_mb": available_mb,
                "safety_reserve_mb": reserve_mb,
                "memory_reading_available": available_mb is not None,
                "events": list(self.events),
                "policy": "Adaptive memory-aware admission",
                "note": "Demo jobs allocate 4–64 MB inside this Python process; total concurrent reservation is capped at 192 MB. They do not control arbitrary Windows processes.",
            }

    def _memory_gate(self, job: dict[str, Any]) -> tuple[bool, str]:
        # The scheduler needs only the OS memory counters. Avoid enumerating all
        # processes in every scheduler tick; the detailed process table is for UI refreshes.
        if psutil is None:
            return True, "Live RAM metrics unavailable; bounded demo limits still apply."
        try:
            vm = psutil.virtual_memory()
            available = int(vm.available / (1024 * 1024))
            total = int(vm.total / (1024 * 1024))
        except Exception:
            return True, "Live RAM metrics unavailable; bounded demo limits still apply."
        reserve = max(512, int(total * 0.10))
        if available - job["memory_mb"] < reserve:
            return False, f"Waiting: keep {reserve} MB available as a system safety reserve."
        return True, "System memory gate passed."

    def _scheduler_loop(self) -> None:
        while not self.stop_event.is_set():
            time.sleep(0.5)
            selected: dict[str, Any] | None = None
            reason = ""
            with self.lock:
                running_reserved = sum(job["memory_mb"] for job in self.jobs.values() if job["status"] == "running")
                queued = [self.jobs[jid] for jid in self.queue if jid in self.jobs and self.jobs[jid]["status"] == "queued"]
                eligible: list[tuple[float, dict[str, Any]]] = []
                for job in queued:
                    if running_reserved + job["memory_mb"] > MAX_ACTIVE_DEMO_MB:
                        job["queue_reason"] = "Waiting for an available demo-memory slot."
                        continue
                    passes, note = self._memory_gate(job)
                    if not passes:
                        job["queue_reason"] = note
                        continue
                    job["queue_reason"] = "Eligible; waiting for scheduler admission."
                    age = max(0.0, time.time() - job["created_at"])
                    # High priority is preferred, waiting time gradually earns priority,
                    # and a smaller task is favoured when other factors are similar.
                    score = job["priority"] * 20 + min(age, 120) * 0.45 - job["memory_mb"] * 0.12
                    eligible.append((score, job))
                if eligible:
                    eligible.sort(key=lambda item: item[0], reverse=True)
                    selected = eligible[0][1]
                    self.queue = deque(jid for jid in self.queue if jid != selected["id"])
                    selected["status"] = "running"
                    selected["started_at"] = time.time()
                    selected["queue_reason"] = None
                    reason = f"{selected['id']} admitted; estimated concurrent reservation is bounded by {MAX_ACTIVE_DEMO_MB} MB."
                    self._log("Task admitted", reason)
            if selected:
                worker = threading.Thread(target=self._run_job, args=(selected["id"],), name=f"rampilot-{selected['id']}", daemon=True)
                worker.start()

    def _run_job(self, job_id: str) -> None:
        memory_buffer = None
        try:
            with self.lock:
                job = self.jobs.get(job_id)
                if not job:
                    return
                memory_mb = int(job["memory_mb"])
                duration = int(job["duration_sec"])
                name = job["name"]
            # Bounded, real allocation to make the task manager demonstrable.
            # Touch one byte per page so the pages are committed as the OS permits.
            memory_buffer = bytearray(memory_mb * 1024 * 1024)
            page = 4096
            for offset in range(0, len(memory_buffer), page):
                memory_buffer[offset] = (offset // page) % 251
            digest = hashlib.sha256(memory_buffer).hexdigest()[:16]
            # Hold the bounded buffer for the selected demo duration to show a running state.
            time.sleep(duration)
            result = f"Checksum {digest}; {memory_mb} MB demo buffer released after {duration}s."
            with self.lock:
                job = self.jobs.get(job_id)
                if job:
                    job["status"] = "completed"
                    job["finished_at"] = time.time()
                    job["result"] = result
                    self._log("Task completed", f"{job_id}: {name}. {result}")
        except Exception as exc:
            with self.lock:
                job = self.jobs.get(job_id)
                if job:
                    job["status"] = "failed"
                    job["finished_at"] = time.time()
                    job["error"] = str(exc)
                    self._log("Task failed", f"{job_id}: {exc}")
        finally:
            # Release the object before this worker exits; the OS may update counters shortly after.
            memory_buffer = None


lab = MemoryLab()
lab_lock = threading.RLock()
tasks = TaskManager()


def lab_state() -> dict[str, Any]:
    return {"blocks": lab.blocks, "metrics": lab.metrics(), "events": lab.events, "total_mb": lab.total}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/live")
def api_live():
    return jsonify(read_memory_snapshot())


@app.route("/api/state")
def api_state():
    with lab_lock:
        return jsonify(lab_state())


@app.route("/api/allocate", methods=["POST"])
def api_allocate():
    data = request.get_json(silent=True) or {}
    algorithm = data.get("algorithm", "first")
    if algorithm not in ("first", "best", "worst", "adaptive"):
        algorithm = "first"
    raw_lookahead = data.get("lookahead", [])
    if isinstance(raw_lookahead, str):
        raw_lookahead = raw_lookahead.split(",")
    lookahead = []
    if isinstance(raw_lookahead, list):
        for val in raw_lookahead[:10]:
            try:
                n = int(val)
                if 1 <= n <= TOTAL_MB:
                    lookahead.append(n)
            except (TypeError, ValueError):
                continue
    with lab_lock:
        ok, message, steps = lab.allocate(data.get("pid"), data.get("size"), algorithm, lookahead)
        return jsonify({"ok": ok, "message": message, "search_steps": steps, "state": lab_state()})


@app.route("/api/deallocate", methods=["POST"])
def api_deallocate():
    data = request.get_json(silent=True) or {}
    with lab_lock:
        ok, message = lab.deallocate(data.get("pid"))
        return jsonify({"ok": ok, "message": message, "state": lab_state()})


@app.route("/api/compact", methods=["POST"])
def api_compact():
    with lab_lock:
        report = lab.compact()
        return jsonify({"ok": True, "message": "Compaction completed in the simulated model.", "report": report, "state": lab_state()})


@app.route("/api/reset", methods=["POST"])
def api_reset():
    with lab_lock:
        lab.reset()
        return jsonify({"ok": True, "state": lab_state()})


@app.route("/api/demo", methods=["POST"])
def api_demo():
    with lab_lock:
        lab.demo()
        return jsonify({"ok": True, "state": lab_state()})


@app.route("/api/predict", methods=["POST"])
def api_predict():
    data = request.get_json(silent=True) or {}
    try:
        size = int(data.get("size", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "message": "Enter a valid whole-number size."}), 400
    if size <= 0:
        return jsonify({"ok": False, "message": "Request size must be greater than zero."}), 400
    with lab_lock:
        metrics = lab.metrics()
        if size > lab.total:
            level, title, detail = "NO FIT", "Request exceeds model capacity", f"{size} MB exceeds {lab.total} MB."
        elif any(block["pid"] is None and block["size"] >= size for block in lab.blocks):
            level, title, detail = "FITS NOW", "A contiguous hole is available", f"Request {size} MB; largest hole {metrics['largest_hole_mb']} MB."
        elif metrics["free_mb"] >= size:
            level, title, detail = "FRAGMENTATION RISK", "Free space is split across holes", f"{metrics['free_mb']} MB is free, but the largest hole is {metrics['largest_hole_mb']} MB; request needs {size} MB."
        else:
            level, title, detail = "MODEL MEMORY SHORTAGE", "Not enough free simulated memory", f"Request needs {size} MB; only {metrics['free_mb']} MB is free."
        return jsonify({
            "ok": True,
            "prediction": {"level": level, "title": title, "detail": detail,
                           "recommendation": "This applies only to the contiguous-memory simulator. Windows manages actual process memory separately.",
                           "metrics": metrics, "would_fit_after_compaction": metrics["free_mb"] >= size},
        })


@app.route("/api/tasks", methods=["GET", "POST"])
def api_tasks():
    if request.method == "GET":
        return jsonify(tasks.snapshot())
    data = request.get_json(silent=True) or {}
    ok, message, job = tasks.add(data.get("name"), data.get("memory_mb"), data.get("priority", 2), data.get("duration_sec", 5))
    return jsonify({"ok": ok, "message": message, "job": job, "state": tasks.snapshot()}), (200 if ok else 400)


@app.route("/api/tasks/<job_id>/cancel", methods=["POST"])
def api_task_cancel(job_id: str):
    ok, message = tasks.cancel(job_id)
    return jsonify({"ok": ok, "message": message, "state": tasks.snapshot()}), (200 if ok else 400)


@app.route("/api/tasks/clear", methods=["POST"])
def api_tasks_clear():
    tasks.clear_finished()
    return jsonify({"ok": True, "message": "Finished task history cleared.", "state": tasks.snapshot()})


@app.route("/api/benchmark", methods=["POST"])
def api_benchmark():
    # A deterministic, fragmentation-prone illustrative workload is replayed equally
    # against every policy from the same starting map. It demonstrates a case, not a universal winner.
    workload = [
        ("X1", 60, "alloc"), ("X2", 80, "alloc"),
        ("P3", 0, "free"), ("P5", 0, "free"), ("P1", 0, "free"),
        ("X3", 200, "alloc"), ("X4", 200, "alloc"), ("X5", 300, "alloc"),
        ("X6", 140, "alloc"), ("X7", 100, "alloc"),
        ("X8", 100, "alloc"), ("X9", 120, "alloc"),
    ]
    algorithms = [("first", "First Fit"), ("best", "Best Fit"), ("worst", "Worst Fit"), ("adaptive", "Look-Ahead Fit")]
    results = []
    for algorithm, label in algorithms:
        sim = MemoryLab()
        sim.demo()
        alloc_success = alloc_fail = search_steps = 0
        timeline = []
        for index, (pid, size, action) in enumerate(workload):
            if action == "free":
                ok, message = sim.deallocate(pid)
            else:
                future = [future_size for _, future_size, future_action in workload[index + 1:]
                          if future_action == "alloc"][:3]
                ok, message, steps = sim.allocate(pid, size, algorithm, future)
                search_steps += steps
                alloc_success += int(ok)
                alloc_fail += int(not ok)
            timeline.append({"action": f"Release {pid}" if action == "free" else f"Allocate {pid} ({size} MB)",
                             "ok": ok, "message": message})
        metrics = sim.metrics()
        results.append({
            "algorithm": label,
            "allocation_successes": alloc_success,
            "allocation_failures": alloc_fail,
            "search_steps_estimate": search_steps,
            "used_mb": metrics["used_mb"], "free_mb": metrics["free_mb"],
            "largest_hole_mb": metrics["largest_hole_mb"],
            "fragmentation_mb": metrics["external_fragmentation_mb"],
            "utilization_pct": metrics["utilization_pct"], "timeline": timeline,
        })
    return jsonify({"ok": True, "results": results,
                    "note": "All policies receive the same synthetic workload. Search steps are simplified educational estimates, not timings of Windows' allocator."})


if __name__ == "__main__":
    # Disable the reloader so it does not create a second scheduler thread.
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, threaded=True)
