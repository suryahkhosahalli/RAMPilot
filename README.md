# RAMPilot — Memory Management Lab

RAMPilot is a Windows-friendly academic mini-project that combines live system-memory observation, a contiguous-memory allocation simulator, a bounded memory-aware task queue, and a repeatable allocation-policy benchmark.

## Features

### 1. System Monitor
- Reads total, used, and available RAM via `psutil.virtual_memory()`.
- Lists the top 20 processes by RSS (resident set size).
- Shows process IDs, process status, and OS-reported memory percentage.

### 2. Allocation Lab
- Uses a 1,024 MB synthetic contiguous-memory model.
- Implements First Fit, Best Fit, Worst Fit, and the proposed Look-Ahead Fit heuristic.
- Supports allocation, release, adjacent-hole coalescing, compaction, prediction, a visual map, and an event log.
- Invariant: the sum of every allocated and free block must remain exactly 1,024 MB.

### 3. Memory-aware Task Queue
- Accepts user-submitted demonstration jobs with a 4–64 MB declared buffer and a 2–15 second display duration.
- Starts a bounded buffer/checksum workload inside the RAMPilot process.
- Admits work only when current available RAM stays above a safety reserve of at least 512 MB or 10% of visible RAM, and estimated concurrent demo reservation remains at or below 192 MB.
- Selects eligible jobs using priority, waiting time, and a small-job tie-breaker.
- Allows cancellation of queued jobs and keeps a job/event history.

### 4. Allocation Experiments
- Replays one deterministic sequence of allocations and releases from the same starting map for each policy.
- Compares allocation success/failure, estimated search steps, final free memory, largest hole, fragmentation indicator, and utilisation.
- Shows a per-step timeline.

## The proposed heuristic: Look-Ahead Fit

For every currently fitting free hole, estimate the remainder after placing the current request. Consider the next three allocation requests in the known workload. Score each candidate by:

1. Prefer the remainder that can fit more upcoming requests.
2. Penalise a non-zero remainder that is smaller than every upcoming request.
3. Break remaining ties by preferring the smaller remainder.

This is a proposed project heuristic, not a guaranteed improvement. Benchmark results only demonstrate performance on the particular workload shown; test additional workloads before drawing broad conclusions.

## Important separation of concerns

- The System Monitor shows actual OS-visible memory statistics.
- The contiguous-memory model is synthetic and does not reveal Windows physical-RAM hole locations.
- The task queue controls only bounded demonstration jobs inside the RAMPilot Python process. It does not suspend, kill, or manage arbitrary Windows processes.
- The queue's requested memory is an estimate and a configured budget, not a guaranteed peak-memory value for arbitrary applications.

## Run on Windows as a Desktop Application

### Option A — One-Click Native Desktop Window (Recommended)
Double-click `Launch_RAMPilot_App.bat` or `Launch_Silent.vbs`, or run the standalone executable:
```powershell
dist\RAMPilot\RAMPilot.exe
```
This opens RAMPilot in its own native desktop window with no browser tabs, no address bar, and no terminal needed!

You can also double-click `Create_Desktop_Shortcut.bat` to place a shortcut directly on your Windows Desktop.

### Option B — Run Python Desktop Script
```powershell
python run_desktop.py
```

### Option C — Classic Browser Server Mode
```powershell
python app.py
```
Then visit `http://127.0.0.1:5000` in any web browser.

## Project structure

```text
RAMPilot/
  run_desktop.py          Desktop app entry point (pywebview + WebView2)
  dist/RAMPilot/          Standalone native Windows desktop application
    RAMPilot.exe          Direct Windows desktop executable
  Launch_RAMPilot_App.bat One-click desktop launcher
  Launch_Silent.vbs       Silent launcher (no CMD window)
  Create_Desktop_Shortcut.bat Adds desktop icon to your Windows desktop
  app_icon.ico            Custom application icon
  app.py                  Flask routes, simulation, scheduler, bounded jobs
  templates/index.html    Dashboard structure and controls
  static/style.css        Layout and styling
  static/app.js           Fetch calls, interactions, rendering, polling
  requirements.txt        Dependencies (Flask, psutil, pywebview)
  RUN_WINDOWS.bat         Windows desktop launcher
  START_HERE.txt          Setup and presentation guide for Viva/Sir
  CODE_AND_VIVA_GUIDE.md  Explanation script and likely viva questions
```
