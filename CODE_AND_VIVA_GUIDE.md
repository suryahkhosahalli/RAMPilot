# RAMPilot — Code Explanation and Viva Guide

## 1. Thirty-second project introduction

“RAMPilot is a memory-management mini-project with four parts: a live Windows memory monitor, a contiguous-memory allocation lab, a memory-aware task queue, and a benchmark comparing allocation policies. The extra contribution is my Look-Ahead Fit heuristic and a scheduler that admits small demo jobs according to available memory, a safety reserve, priority, and waiting time. The real system monitor and simulated contiguous-memory map are deliberately separate.”

## 2. Explain each file

### `app.py` — the backend

This file contains the core logic and the Flask routes.

- `read_memory_snapshot()` uses `psutil` to read the OS-visible RAM counters and process list. It reads process RSS values, not the complete physical-memory layout.
- `MemoryLab` stores a list of memory blocks. Each block has a process ID or `None` for a free block, a size in MB, and a starting address.
- `recalc()` merges neighbouring free blocks, recalculates starting addresses, and checks that all blocks still add up to exactly 1,024 MB.
- `metrics()` calculates used space, total free space, largest free hole, utilisation, and the fragmentation indicator.
- `allocate()` validates the request, finds fitting holes, selects one according to the policy, splits the hole if required, and logs the result.
- `deallocate()` changes a process block to free and calls `recalc()` so adjacent free blocks can be merged.
- `compact()` moves allocated blocks to the start of the simulated map and combines remaining free space into one block. It is a simulation; it does not compact real Windows RAM.
- `TaskManager` owns the queue, job states, scheduler thread and event log. The scheduler checks live available RAM, preserves a safety reserve, enforces a 192 MB maximum concurrent reservation, and picks an eligible task based on priority, waiting time and size.
- `_run_job()` allocates a limited byte buffer, touches its pages, computes a checksum, holds the buffer briefly, records completion, and releases it.
- Flask routes such as `/api/live`, `/api/allocate`, `/api/tasks`, and `/api/benchmark` connect the browser interface to the Python functions.

### `templates/index.html` — structure

Contains the four navigation sections, forms, metric cards, memory map container, tables, and the controls. JavaScript fills dynamic data into these elements.

### `static/style.css` — appearance

Defines the sidebar, layout, colours, buttons, tables, memory blocks, responsive styles, and status labels. It contains no allocation algorithms.

### `static/app.js` — browser behaviour

- `requestJSON()` calls the Flask API and reads its JSON response.
- `refreshLive()` fills the system memory cards and process table.
- `renderLab()` draws the allocation map and address table from backend state.
- The allocation and release form handlers send user choices to the backend.
- `refreshTasks()` displays task status and queue statistics.
- `renderBenchmark()` displays metrics and the workload timeline.
- Polling refreshes system data and task statuses while their tabs are open.

## 3. Core Operating Systems concepts

### Contiguous memory allocation

The simulator models one 1,024 MB address range split into allocated blocks and free holes. A request must fit inside one contiguous free hole.

- **First Fit:** select the first hole large enough for the request.
- **Best Fit:** select the smallest hole that can accommodate the request.
- **Worst Fit:** select the largest hole that can accommodate the request.
- **Look-Ahead Fit (proposed):** estimate the leftover size for each fitting hole; prefer a remainder that could fit more of the next three known requests, then penalise tiny remainders, then prefer the smaller remainder.

### External fragmentation

The indicator is calculated as:

`external fragmentation indicator = total free MB − largest free hole MB`

It estimates free space that is outside the largest single hole in this simplified model. It is not a universal measurement of all memory fragmentation in Windows.

### Coalescing and compaction

Coalescing combines adjacent free blocks after deallocation. Compaction relocates allocated blocks together in the simulation so free space becomes one larger hole. In this model, compaction changes the arrangement but not total free memory.

### Task admission and scheduling

Each demo task requests 4–64 MB and runs for 2–15 seconds. The scheduler:

1. Checks current OS-visible available RAM.
2. Preserves a reserve of at least 512 MB or 10% of total visible RAM, whichever is greater.
3. Enforces a maximum combined estimated reservation of 192 MB for concurrently running demo jobs.
4. Selects an eligible queued job with a score using priority, waiting time and memory size.
5. Starts the bounded task, then reevaluates the queue as tasks finish.

This is an application-level scheduler for this program's own demo jobs. Windows itself continues to schedule threads and manage physical memory.

## 4. Best live demonstration

1. Open **System Monitor** and explain the live data source (`psutil`).
2. Open **Allocation Lab** and click **Load example**.
3. Predict a 320 MB request. Explain that 474 MB is free in total but the largest hole is only 300 MB.
4. Click **Compact simulated memory**. The largest hole becomes 474 MB while total free space remains the same. Allocate 320 MB to prove the difference.
5. Open **Task Queue** and click **Add sample workload**. Watch queued, running, and completed statuses. Mention the job and total-memory caps.
6. Open **Experiments**, run the benchmark, and compare four policies on the same workload. Explain that outcomes depend on the workload and the new heuristic is not guaranteed to win.

## 5. Common viva questions

**Q: What is your main contribution beyond the textbook algorithms?**

A: I integrated a real system-memory monitor, a bounded memory-aware task queue, and a repeatable experimental comparison. I also proposed a Look-Ahead Fit heuristic that evaluates whether the remainder of a candidate hole can accommodate upcoming requests.

**Q: Is Look-Ahead Fit a standard algorithm?**

A: No. It is my proposed heuristic for this project. I compare its results with First Fit, Best Fit and Worst Fit; it is not guaranteed to be better on every workload.

**Q: Why can a request fail when total free memory is enough?**

A: Because a contiguous request needs one hole at least as large as the request. Several smaller holes cannot be treated as one block unless the model is compacted or the allocation strategy changes the layout.

**Q: Does compaction increase free memory?**

A: No. It changes the layout of allocated and free regions. The total free amount remains constant, but the largest continuous hole can increase.

**Q: Does this project control actual Windows RAM allocation?**

A: No. The live monitor reads Windows-visible counters, but the 1,024 MB allocation map is simulated. The task manager gates only its own bounded demo jobs. Windows still controls physical memory and process scheduling.

**Q: What is the safety reserve?**

A: A guard that prevents the demo scheduler from starting a buffer allocation if doing so would reduce currently available memory below at least 512 MB or 10% of visible RAM. It is a cautious application-level rule, not a guarantee against all system memory pressure.

**Q: How is the new policy evaluated fairly?**

A: Each allocation policy starts from the same demo memory map and receives the same deterministic sequence of allocations and releases. I compare allocation success/failure, search steps estimate, final largest hole, free total, fragmentation indicator and utilisation.

**Q: What are the limitations?**

A: The benchmark uses a small synthetic workload; memory estimates are simplified; the task queue controls only its own jobs; and this app cannot inspect the full physical-RAM hole map in Windows. More workloads and parameter tuning would make the evaluation stronger.

## 6. Statements to avoid

- Do not say that the program directly allocates physical RAM to Windows processes.
- Do not claim the system monitor can show physical RAM fragmentation holes.
- Do not say Look-Ahead Fit always outperforms the standard algorithms.
- Do not describe estimated search steps as measured execution time.
- Do not claim that an unusual memory trend proves malware or ransomware.

## 7. Suggested project problem statement

“Design and evaluate a memory-aware task admission tool combined with a contiguous-memory allocation laboratory. The tool monitors OS-visible memory statistics, schedules bounded demonstration jobs under a configurable safety reserve, and compares standard allocation methods against a proposed look-ahead placement heuristic.”
