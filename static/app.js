(() => {
  'use strict';

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  let latestBenchmark = null;
  let noticeTimer = null;

  const titles = {
    monitor: 'System Monitor',
    allocation: 'Allocation Lab',
    taskqueue: 'Memory-aware Task Queue',
    experiments: 'Allocation Experiments'
  };

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
  }

  function showNotice(message, type = 'success') {
    const node = $('#notice');
    node.textContent = message;
    node.className = `notice show${type === 'error' ? ' error' : type === 'warning' ? ' warning' : ''}`;
    if (noticeTimer) clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { node.className = 'notice'; }, 4800);
  }

  async function requestJSON(url, options = {}) {
    const response = await fetch(url, {
      headers: { 'Content-Type': 'application/json' },
      ...options
    });
    let data;
    try { data = await response.json(); }
    catch (_) { throw new Error(`Server returned an unreadable response (${response.status}).`); }
    if (!response.ok && data && !data.message) {
      throw new Error(`Request failed (${response.status}).`);
    }
    return data;
  }

  function post(url, body = {}) {
    return requestJSON(url, { method: 'POST', body: JSON.stringify(body) });
  }

  function activateTab(tabName) {
    $$('.nav-link').forEach((button) => button.classList.toggle('active', button.dataset.tab === tabName));
    $$('.page-section').forEach((section) => section.classList.toggle('active', section.id === `tab-${tabName}`));
    $('#page-title').textContent = titles[tabName] || 'RAMPilot';
    if (tabName === 'monitor') refreshLive();
    if (tabName === 'allocation') refreshLab();
    if (tabName === 'taskqueue') refreshTasks();
    if (tabName === 'experiments' && latestBenchmark) renderBenchmark(latestBenchmark);
  }

  $$('.nav-link').forEach((button) => button.addEventListener('click', () => activateTab(button.dataset.tab)));

  async function refreshLive() {
    try {
      const data = await requestJSON('/api/live');
      $('#last-refresh').textContent = data.timestamp ? `Updated ${data.timestamp}` : 'Refresh unavailable';
      if (!data.available) {
        $('#live-total').textContent = 'Unavailable';
        $('#live-used').textContent = '—';
        $('#live-available').textContent = '—';
        $('#live-percent').textContent = '—';
        $('#live-progress').style.width = '0%';
        $('#hostname').textContent = 'System data unavailable';
        $('#process-table').innerHTML = `<tr><td class="empty-cell" colspan="5">${escapeHtml(data.error || 'Could not read system memory.')}</td></tr>`;
        return;
      }
      $('#live-total').textContent = `${data.total_gb} GB`;
      $('#live-used').textContent = `${data.used_gb} GB`;
      $('#live-available').textContent = `${data.available_gb} GB`;
      $('#live-percent').textContent = `${data.used_pct}%`;
      $('#live-progress').style.width = `${Math.max(0, Math.min(100, data.used_pct))}%`;
      $('#live-process-count').textContent = `Processes observed: ${data.process_count}`;
      $('#hostname').textContent = `${data.hostname || 'This computer'} · Started ${data.boot_time || '—'}`;
      if (!data.processes || data.processes.length === 0) {
        $('#process-table').innerHTML = '<tr><td class="empty-cell" colspan="5">No process data available.</td></tr>';
      } else {
        $('#process-table').innerHTML = data.processes.map((process) => `
          <tr>
            <td class="process-name">${escapeHtml(process.name)}</td>
            <td>${escapeHtml(process.pid)}</td>
            <td>${Number(process.memory_mb).toFixed(1)} MB</td>
            <td>${Number(process.memory_pct).toFixed(2)}%</td>
            <td>${escapeHtml(process.status)}</td>
          </tr>`).join('');
      }
    } catch (error) {
      $('#last-refresh').textContent = 'Refresh failed';
      showNotice(error.message, 'error');
    }
  }
  $('#refresh-live').addEventListener('click', refreshLive);

  function renderEvents(target, events, emptyMessage) {
    const node = $(target);
    if (!events || events.length === 0) {
      node.innerHTML = `<div class="empty-cell">${escapeHtml(emptyMessage)}</div>`;
      return;
    }
    node.innerHTML = events.map((event) => `
      <div class="event-row">
        <div class="event-time">${escapeHtml(event.time)}</div>
        <div><div class="event-title">${escapeHtml(event.title)}</div><div class="event-detail">${escapeHtml(event.detail)}</div></div>
      </div>`).join('');
  }

  function renderLab(state) {
    const metrics = state.metrics;
    $('#sim-total').textContent = `${metrics.total_mb.toLocaleString()} MB`;
    $('#sim-used').textContent = `${metrics.used_mb} MB`;
    $('#sim-free').textContent = `${metrics.free_mb} MB`;
    $('#sim-largest').textContent = `${metrics.largest_hole_mb} MB`;
    $('#sim-frag').textContent = `${metrics.external_fragmentation_mb} MB`;
    $('#hole-count').textContent = `${metrics.free_holes} free hole${metrics.free_holes === 1 ? '' : 's'}`;
    $('#memory-map').innerHTML = state.blocks.map((block) => {
      const allocated = block.pid !== null;
      const name = allocated ? block.pid : 'FREE';
      return `<div class="memory-block ${allocated ? 'allocated' : 'free'}" style="flex:${block.size} 1 0%" title="${escapeHtml(name)}, start ${block.start}, size ${block.size} MB">
        <span class="block-name">${escapeHtml(name)}</span>
        <span class="block-size">${block.size} MB</span>
        <span class="block-start">@ ${block.start}</span>
      </div>`;
    }).join('');
    $('#block-table').innerHTML = state.blocks.map((block) => {
      const end = block.start + block.size - 1;
      const name = block.pid === null ? 'FREE' : block.pid;
      return `<tr><td>${escapeHtml(name)}</td><td>${block.start} MB</td><td>${block.size} MB</td><td>${end} MB</td><td>${block.pid === null ? '<span class="pill queued">Free</span>' : '<span class="pill running">Allocated</span>'}</td></tr>`;
    }).join('');
    renderEvents('#sim-events', state.events, 'No events recorded yet.');
  }

  async function refreshLab() {
    try {
      const state = await requestJSON('/api/state');
      renderLab(state);
    } catch (error) { showNotice(error.message, 'error'); }
  }

  $('#allocate-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const lookahead = $('#lookahead').value.split(',').map((item) => item.trim()).filter(Boolean);
    try {
      const data = await post('/api/allocate', {
        pid: $('#process-id').value,
        size: $('#process-size').value,
        algorithm: $('#allocation-algorithm').value,
        lookahead
      });
      showNotice(data.message, data.ok ? 'success' : 'warning');
      renderLab(data.state);
    } catch (error) { showNotice(error.message, 'error'); }
  });

  $('#release-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      const data = await post('/api/deallocate', { pid: $('#release-id').value });
      showNotice(data.message, data.ok ? 'success' : 'warning');
      renderLab(data.state);
      if (data.ok) $('#release-id').value = '';
    } catch (error) { showNotice(error.message, 'error'); }
  });

  $('#compact-memory').addEventListener('click', async () => {
    try {
      const data = await post('/api/compact');
      const moved = data.report && data.report.moved ? data.report.moved.length : 0;
      showNotice(`Compaction completed. ${moved} allocated block(s) changed address. Total free memory is unchanged.`);
      renderLab(data.state);
    } catch (error) { showNotice(error.message, 'error'); }
  });

  $('#reset-lab').addEventListener('click', async () => {
    try {
      const data = await post('/api/reset');
      $('#prediction-result').className = 'prediction-result hidden';
      renderLab(data.state);
      showNotice('Simulation reset. All 1,024 MB is free.');
    } catch (error) { showNotice(error.message, 'error'); }
  });

  $('#load-demo').addEventListener('click', async () => {
    try {
      const data = await post('/api/demo');
      renderLab(data.state);
      $('#prediction-result').className = 'prediction-result hidden';
      $('#process-id').value = 'P4';
      $('#process-size').value = 320;
      showNotice('Example loaded: 474 MB is free, but the largest hole is 300 MB. Try predicting 320 MB.');
    } catch (error) { showNotice(error.message, 'error'); }
  });

  $('#predict-request').addEventListener('click', async () => {
    try {
      const data = await post('/api/predict', { size: $('#process-size').value });
      if (!data.prediction) throw new Error(data.message || 'Enter a valid request size first.');
      const p = data.prediction;
      const result = $('#prediction-result');
      const cls = p.level === 'FITS NOW' ? 'good' : p.level === 'FRAGMENTATION RISK' ? 'warning' : 'bad';
      result.className = `prediction-result ${cls}`;
      result.innerHTML = `<strong>${escapeHtml(p.title)} · ${escapeHtml(p.level)}</strong><p>${escapeHtml(p.detail)}</p><p>${escapeHtml(p.recommendation)}</p>${p.would_fit_after_compaction ? '<p><strong>Compaction check:</strong> total free memory is large enough after compaction.</p>' : '<p><strong>Compaction check:</strong> compaction alone cannot create enough space for this request.</p>'}`;
      showNotice('Prediction completed for the simulated memory map.');
    } catch (error) { showNotice(error.message, 'error'); }
  });

  function statusPill(status) { return `<span class="pill ${escapeHtml(status)}">${escapeHtml(status.charAt(0).toUpperCase() + status.slice(1))}</span>`; }

  async function refreshTasks() {
    try {
      const data = await requestJSON('/api/tasks');
      $('#queue-system-available').textContent = data.system_available_mb === null || data.system_available_mb === undefined ? 'Unavailable' : `${(data.system_available_mb / 1024).toFixed(1)} GB`;
      $('#queue-waiting').textContent = data.queue_length;
      $('#queue-running').textContent = data.running_count;
      $('#queue-reserved').textContent = `${data.active_reserved_mb} MB`;
      $('#queue-reserve').textContent = `${data.safety_reserve_mb} MB`;
      const jobs = data.jobs || [];
      if (!jobs.length) {
        $('#task-table').innerHTML = '<tr><td colspan="6" class="empty-cell">No tasks yet. Add a demo task above.</td></tr>';
      } else {
        $('#task-table').innerHTML = jobs.map((job) => {
          const result = job.status === 'queued'
            ? `<span class="muted">${escapeHtml(job.queue_reason || 'Waiting for admission.')}</span><br><button class="task-action" data-cancel="${escapeHtml(job.id)}">Cancel waiting task</button>`
            : escapeHtml(job.result || job.error || (job.status === 'running' ? 'Working…' : '—'));
          return `<tr>
            <td><strong>${escapeHtml(job.id)}</strong><br><span class="muted">${escapeHtml(job.name)}</span></td>
            <td>${job.memory_mb} MB</td><td>${escapeHtml(job.priority_label)}</td>
            <td>${statusPill(job.status)}</td><td>${job.waiting_sec}s</td><td>${result}</td>
          </tr>`;
        }).join('');
      }
      renderEvents('#task-events', data.events, 'No scheduler events yet.');
      $$('#task-table [data-cancel]').forEach((button) => button.addEventListener('click', async () => {
        try {
          const result = await post(`/api/tasks/${encodeURIComponent(button.dataset.cancel)}/cancel`);
          showNotice(result.message, result.ok ? 'success' : 'warning');
          await refreshTasks();
        } catch (error) { showNotice(error.message, 'error'); }
      }));
    } catch (error) { showNotice(error.message, 'error'); }
  }

  $('#task-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      const data = await post('/api/tasks', {
        name: $('#task-name').value,
        memory_mb: $('#task-memory').value,
        priority: $('#task-priority').value,
        duration_sec: $('#task-duration').value
      });
      showNotice(data.message, data.ok ? 'success' : 'warning');
      if (data.ok) {
        $('#task-name').value = '';
        await refreshTasks();
      } else if (data.message) {
        showNotice(data.message, 'error');
      }
    } catch (error) { showNotice(error.message, 'error'); }
  });

  $('#add-sample-tasks').addEventListener('click', async () => {
    const sample = [
      { name: 'Sample: image batch', memory_mb: 48, priority: 2, duration_sec: 7 },
      { name: 'Sample: report generation', memory_mb: 24, priority: 3, duration_sec: 4 },
      { name: 'Sample: dataset checksum', memory_mb: 64, priority: 1, duration_sec: 9 },
      { name: 'Sample: preview render', memory_mb: 16, priority: 2, duration_sec: 5 }
    ];
    let added = 0;
    for (const task of sample) {
      const data = await post('/api/tasks', task);
      if (data.ok) added += 1;
    }
    showNotice(`${added} sample task(s) added. Observe how priority, waiting time and available memory affect admission.`);
    await refreshTasks();
  });

  $('#clear-task-history').addEventListener('click', async () => {
    try {
      const data = await post('/api/tasks/clear');
      showNotice(data.message);
      await refreshTasks();
    } catch (error) { showNotice(error.message, 'error'); }
  });

  function renderBenchmark(data) {
    latestBenchmark = data;
    const results = data.results || [];
    if (!results.length) return;
    const bestSuccess = Math.max(...results.map((item) => item.allocation_successes));
    const lowestFail = Math.min(...results.map((item) => item.allocation_failures));
    const lowestFrag = Math.min(...results.map((item) => item.fragmentation_mb));
    const bestLargestHole = Math.max(...results.map((item) => item.largest_hole_mb));
    $('#benchmark-summary').innerHTML = [
      { label: 'Most successful allocations', value: `${bestSuccess}`, foot: 'out of the tested allocation requests' },
      { label: 'Fewest allocation failures', value: `${lowestFail}`, foot: 'on this workload' },
      { label: 'Lowest fragmentation indicator', value: `${lowestFrag} MB`, foot: 'free total minus largest hole' },
      { label: 'Largest final free hole', value: `${bestLargestHole} MB`, foot: 'after all workload events' }
    ].map((metric) => `<article class="metric-card"><div class="metric-label">${escapeHtml(metric.label)}</div><div class="metric-value">${escapeHtml(metric.value)}</div><div class="metric-foot">${escapeHtml(metric.foot)}</div></article>`).join('');
    $('#benchmark-table').innerHTML = results.map((item) => `<tr>
      <td><strong>${escapeHtml(item.algorithm)}</strong></td><td>${item.allocation_successes}</td><td>${item.allocation_failures}</td>
      <td>${item.search_steps_estimate}</td><td>${item.free_mb} MB</td><td>${item.largest_hole_mb} MB</td>
      <td>${item.fragmentation_mb} MB</td><td>${item.utilization_pct}%</td>
    </tr>`).join('');
    $('#benchmark-bars').innerHTML = results.map((item) => `<div class="benchmark-bar-row">
      <div class="benchmark-bar-label">${escapeHtml(item.algorithm)}</div>
      <div class="benchmark-bar-track"><div class="benchmark-bar-fill" style="width:${Math.max(0, Math.min(100, item.largest_hole_mb / 1024 * 100))}%"></div></div>
      <div class="benchmark-bar-value">${item.largest_hole_mb} MB</div>
    </div>`).join('');
    renderTimeline();
  }

  function renderTimeline() {
    if (!latestBenchmark || !latestBenchmark.results) return;
    const index = Number($('#timeline-policy').value || 0);
    const item = latestBenchmark.results[index];
    if (!item) return;
    const events = item.timeline.map((step, index) => ({
      time: `Step ${index + 1}`,
      title: `${step.ok ? 'SUCCESS' : 'FAILED'} · ${step.action}`,
      detail: step.message
    }));
    renderEvents('#benchmark-timeline', events, 'No benchmark steps.');
  }

  $('#run-benchmark').addEventListener('click', async () => {
    const button = $('#run-benchmark');
    button.disabled = true;
    button.textContent = 'Running…';
    try {
      const data = await post('/api/benchmark');
      if (!data.ok) throw new Error(data.message || 'Benchmark failed.');
      renderBenchmark(data);
      showNotice('Benchmark finished. Compare the measured results; no policy is guaranteed to win every workload.');
    } catch (error) { showNotice(error.message, 'error'); }
    finally { button.disabled = false; button.textContent = 'Run benchmark'; }
  });
  $('#timeline-policy').addEventListener('change', renderTimeline);

  // Initial load and lightweight refresh cycles.
  refreshLive();
  refreshLab();
  refreshTasks();
  setInterval(() => {
    if ($('#tab-monitor').classList.contains('active')) refreshLive();
  }, 8000);
  setInterval(() => {
    if ($('#tab-taskqueue').classList.contains('active')) refreshTasks();
  }, 1500);
})();
