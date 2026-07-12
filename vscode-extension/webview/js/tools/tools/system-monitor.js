/* ═══ Tool: 系统性能监测 ═══ */
(function () {
  const METRICS_POLL_MS = 1500;

  function formatBytes(bytes) {
    if (bytes == null || isNaN(bytes)) return '—';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let v = Math.max(0, bytes);
    let i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return (i === 0 ? v.toFixed(0) : v.toFixed(1)) + ' ' + units[i];
  }

  function formatFreq(mhz) {
    if (mhz == null || isNaN(mhz)) return '—';
    return mhz >= 1000 ? (mhz / 1000).toFixed(2) + ' GHz' : Math.round(mhz) + ' MHz';
  }

  function perfLevel(pct) {
    if (pct >= 85) return 'critical';
    if (pct >= 65) return 'warn';
    return 'ok';
  }

  function setPerfBar(barEl, wrapEl, valueEl, pct, kind) {
    if (!barEl) return;
    const clamped = Math.max(0, Math.min(100, pct ?? 0));
    barEl.style.width = clamped + '%';
    const level = perfLevel(clamped);
    barEl.className = 'perf-bar-fill ' + (kind === 'cpu' ? 'perf-cpu-fill' : 'perf-mem-fill') +
      (level === 'warn' ? ' perf-warn' : level === 'critical' ? ' perf-critical' : '');
    if (wrapEl) wrapEl.setAttribute('aria-valuenow', String(Math.round(clamped)));
    if (valueEl) {
      valueEl.textContent = clamped.toFixed(1) + '%';
      valueEl.className = 'perf-metric-value' +
        (level === 'warn' ? ' perf-warn' : level === 'critical' ? ' perf-critical' : '');
    }
  }

  function createMonitorDOM() {
    const root = document.createElement('div');
    root.className = 'system-monitor-panel hud-panel';
    root.setAttribute('aria-label', '系统性能监测');
    root.innerHTML =
      '<div class="system-monitor-header">' +
        '<div class="system-monitor-brand">' +
          '<span class="hud-tag">PERF</span>' +
          '<span class="system-monitor-title">系统性能监测</span>' +
        '</div>' +
        '<span class="system-monitor-refresh" data-ref="refresh-time" title="上次刷新">--:--</span>' +
      '</div>' +
      '<div class="perf-status-row" aria-label="连接状态">' +
        '<span class="perf-status-item">' +
          '<span class="sys-dot offline" data-ref="ws-dot"></span>' +
          '<span data-ref="ws-label">未连接</span>' +
        '</span>' +
        '<span class="perf-status-sep">│</span>' +
        '<span class="perf-status-item" data-ref="server">服务 —</span>' +
      '</div>' +
      '<div class="perf-metrics">' +
        '<div class="perf-metric" aria-label="CPU 使用率">' +
          '<div class="perf-metric-head">' +
            '<span class="perf-metric-label">CPU</span>' +
            '<span class="perf-metric-value" data-ref="cpu-pct">—%</span>' +
          '</div>' +
          '<div class="perf-bar-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-ref="cpu-bar-wrap">' +
            '<div class="perf-bar-fill perf-cpu-fill" data-ref="cpu-bar" style="width:0%"></div>' +
          '</div>' +
          '<div class="perf-metric-sub" data-ref="cpu-freq">频率 —</div>' +
        '</div>' +
        '<div class="perf-metric" aria-label="内存占用">' +
          '<div class="perf-metric-head">' +
            '<span class="perf-metric-label">内存</span>' +
            '<span class="perf-metric-value" data-ref="mem-pct">—%</span>' +
          '</div>' +
          '<div class="perf-bar-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-ref="mem-bar-wrap">' +
            '<div class="perf-bar-fill perf-mem-fill" data-ref="mem-bar" style="width:0%"></div>' +
          '</div>' +
          '<div class="perf-metric-sub" data-ref="mem-detail">— / —</div>' +
        '</div>' +
      '</div>' +
      '<div class="perf-footer">' +
        '<span class="perf-footer-item" data-ref="disk">磁盘 —</span>' +
        '<span class="perf-footer-item" data-ref="procs">进程 —</span>' +
      '</div>';
    const refs = {};
    root.querySelectorAll('[data-ref]').forEach(el => { refs[el.dataset.ref] = el; });
    return { root, refs };
  }

  registerTool(NzToolBase.define({
    id: 'system-monitor',
    name: '系统性能监测',
    icon: 'monitor',

    mount(container) {
      const { root, refs } = createMonitorDOM();
      container.appendChild(root);
      let pollTimer = null;

      function setServer(online) {
        const el = refs.server;
        if (!el) return;
        el.textContent = online ? '服务 在线' : '服务 离线';
        el.className = 'perf-status-item' + (online ? ' perf-ok' : ' perf-error');
      }

      function applyMetrics(data) {
        if (!data) return;
        const cpu = data.cpu || {};
        const mem = data.memory || {};
        setPerfBar(refs['cpu-bar'], refs['cpu-bar-wrap'], refs['cpu-pct'], cpu.percent, 'cpu');
        const freqEl = refs['cpu-freq'];
        if (freqEl) {
          const f = cpu.frequency;
          if (f && f.available && f.current_mhz != null) {
            const maxPart = f.max_mhz ? ' / ' + formatFreq(f.max_mhz) : '';
            freqEl.textContent = '频率 ' + formatFreq(f.current_mhz) + maxPart +
              (cpu.count ? ' · ' + cpu.count + ' 核' : '');
          } else {
            freqEl.textContent = cpu.count ? cpu.count + ' 逻辑核 · 频率不可用' : '频率 —';
          }
        }
        setPerfBar(refs['mem-bar'], refs['mem-bar-wrap'], refs['mem-pct'], mem.percent, 'mem');
        if (refs['mem-detail']) {
          refs['mem-detail'].textContent = formatBytes(mem.used_bytes) + ' / ' + formatBytes(mem.total_bytes);
        }
        if (refs.disk && data.disk) {
          refs.disk.textContent = '磁盘 ' + (data.disk.percent != null ? data.disk.percent.toFixed(1) + '%' : '—');
        }
        if (refs.procs && data.process_count != null) {
          refs.procs.textContent = '进程 ' + data.process_count;
        }
      }

      async function refresh() {
        try {
          const resp = await fetch('/api/system/metrics');
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          const data = await resp.json();
          applyMetrics(data);
          setServer(!data.errors || data.errors.length === 0 || !!(data.cpu || data.memory));
        } catch (_) {
          setServer(false);
        }
        if (refs['refresh-time']) {
          const now = new Date();
          refs['refresh-time'].textContent = now.toLocaleTimeString('zh-CN', {
            hour: '2-digit', minute: '2-digit', second: '2-digit'
          });
        }
      }

      function updateConnectionState(state) {
        const dot = refs['ws-dot'];
        const label = refs['ws-label'];
        if (state === 'connected') {
          if (dot) dot.className = 'sys-dot online';
          if (label) label.textContent = '已连接';
        } else if (state === 'connecting') {
          if (dot) dot.className = 'sys-dot offline';
          if (label) label.textContent = '连接中';
        } else {
          if (dot) dot.className = 'sys-dot offline';
          if (label) label.textContent = '未连接';
        }
      }

      updateConnectionState(ToolRegistry.getContext().getConnectionState());
      refresh();
      pollTimer = setInterval(refresh, METRICS_POLL_MS);

      return {
        refresh,
        updateConnectionState,
        destroy() {
          if (pollTimer) clearInterval(pollTimer);
          pollTimer = null;
        }
      };
    },

    unmount(instance) {
      instance?.destroy?.();
    }
  }));
})();
