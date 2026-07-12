/* ═══ Tool: 存储管理 ═══ */

(function () {

  const POLL_MS = 8000;



  function formatBytes(bytes) {

    if (bytes == null || isNaN(bytes)) return '—';

    const units = ['B', 'KB', 'MB', 'GB', 'TB'];

    let v = Math.max(0, bytes);

    let i = 0;

    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }

    return (i === 0 ? v.toFixed(0) : v.toFixed(1)) + ' ' + units[i];

  }



  function createStorageDOM() {

    const root = document.createElement('div');

    root.className = 'system-monitor-panel storage-manager-panel hud-panel';

    root.setAttribute('aria-label', '存储管理');

    root.innerHTML =

      '<div class="system-monitor-header">' +

        '<div class="system-monitor-brand">' +

          '<span class="hud-tag">DISK</span>' +

          '<span class="system-monitor-title">存储管理</span>' +

        '</div>' +

        '<span class="system-monitor-refresh" data-ref="refresh-time" title="上次刷新">--:--</span>' +

      '</div>' +

      '<div class="storage-section" data-ref="global-section">' +

        '<div class="storage-section-title">全局占用</div>' +

        '<div class="storage-row"><span>memory_db</span><span data-ref="g-memory">—</span></div>' +

        '<div class="storage-row"><span>knowledge_db</span><span data-ref="g-knowledge">—</span></div>' +

        '<div class="storage-row"><span>projects</span><span data-ref="g-projects">—</span></div>' +

        '<div class="storage-row storage-row-total"><span>合计</span><span data-ref="g-total">—</span></div>' +

        '<div class="storage-meta" data-ref="g-count">项目数 —</div>' +

      '</div>' +

      '<div class="storage-section" data-ref="project-section">' +

        '<div class="storage-section-title">当前项目</div>' +

        '<div class="storage-hint" data-ref="project-hint">未选择项目</div>' +

        '<div class="storage-project-rows" data-ref="project-rows" hidden></div>' +

      '</div>' +

      '<div class="storage-actions">' +

        '<button type="button" class="storage-btn" data-action="prune-artifacts">清理 artifacts</button>' +

        '<button type="button" class="storage-btn storage-btn-warn" data-action="prune-ephemeral">清理测试项目</button>' +

      '</div>' +

      '<div class="storage-status" data-ref="status" aria-live="polite"></div>';

    const refs = {};

    root.querySelectorAll('[data-ref]').forEach(el => { refs[el.dataset.ref] = el; });

    return { root, refs };

  }



  function renderProjectRows(container, breakdown) {

    if (!container || !breakdown) return;

    const fmt = breakdown.formatted || {};

    const keys = ['docs', 'src', 'artifacts', 'history', 'chroma', 'knowledge'];

    container.innerHTML = keys.map(k =>

      '<div class="storage-row"><span>' + k + '</span><span>' + escapeHtml(fmt[k] || formatBytes(breakdown[k] || 0)) + '</span></div>'

    ).join('') +

      '<div class="storage-row storage-row-total"><span>合计</span><span>' +

      escapeHtml(fmt.total || formatBytes(breakdown.total || 0)) + '</span></div>';

    container.hidden = false;

  }



  registerTool(NzToolBase.define({

    id: 'storage-manager',

    name: '存储管理',

    icon: 'database',



    mount(container, ctx) {

      const { root, refs } = createStorageDOM();

      container.appendChild(root);

      let pollTimer = null;

      let currentSlug = ctx.getProjectSlug();



      function setStatus(msg, type) {

        if (!refs.status) return;

        refs.status.textContent = msg || '';

        refs.status.className = 'storage-status' + (type ? ' storage-status-' + type : '');

      }



      function apiUrl(path) {

        const base = (ctx.apiBase || '').replace(/\/$/, '');

        return base + path;

      }



      function fetchError(url, resp) {

        const hint = resp.status === 404

          ? '（接口不存在，请重启 server.py 后刷新页面）'

          : '';

        return new Error('GET ' + url + ' → HTTP ' + resp.status + hint);

      }



      async function loadGlobal() {

        const url = apiUrl('/api/storage/summary');

        const resp = await fetch(url);

        if (!resp.ok) throw fetchError(url, resp);

        const data = await resp.json();

        const f = data.formatted || {};

        if (refs['g-memory']) refs['g-memory'].textContent = f.memory_db || formatBytes(data.memory_db_bytes);

        if (refs['g-knowledge']) refs['g-knowledge'].textContent = f.knowledge_db || formatBytes(data.knowledge_db_bytes);

        if (refs['g-projects']) refs['g-projects'].textContent = f.projects || formatBytes(data.projects_bytes);

        if (refs['g-total']) refs['g-total'].textContent = f.total || formatBytes(data.total_bytes);

        if (refs['g-count']) refs['g-count'].textContent = '项目数 ' + (data.project_count ?? '—');

      }



      async function loadProject(slug) {

        if (!slug) {

          if (refs['project-hint']) {

            refs['project-hint'].textContent = '未选择项目';

            refs['project-hint'].hidden = false;

          }

          if (refs['project-rows']) {

            refs['project-rows'].hidden = true;

            refs['project-rows'].innerHTML = '';

          }

          return;

        }

        const url = apiUrl('/api/projects/' + encodeURIComponent(slug) + '/storage');

        const resp = await fetch(url);

        if (!resp.ok) throw fetchError(url, resp);

        const data = await resp.json();

        if (refs['project-hint']) refs['project-hint'].hidden = true;

        renderProjectRows(refs['project-rows'], data.breakdown);

      }



      async function refresh() {

        try {

          await loadGlobal();

          await loadProject(currentSlug);

          setStatus('');

        } catch (e) {

          setStatus('刷新失败: ' + (e.message || e), 'error');

        }

        if (refs['refresh-time']) {

          const now = new Date();

          refs['refresh-time'].textContent = now.toLocaleTimeString('zh-CN', {

            hour: '2-digit', minute: '2-digit', second: '2-digit'

          });

        }

      }



      root.querySelector('[data-action="prune-artifacts"]')?.addEventListener('click', async () => {

        if (!currentSlug) {

          ctx.showToast('请先选择项目', 'warn');

          return;

        }

        setStatus('正在清理 artifacts…');

        try {

          const pruneUrl = apiUrl('/api/projects/' + encodeURIComponent(currentSlug) + '/storage/prune');

          const resp = await fetch(pruneUrl, { method: 'POST' });

          const data = await resp.json();

          if (!resp.ok) throw new Error(data.detail || '清理失败');

          ctx.showToast('已删除 ' + (data.deleted_count || 0) + ' 个旧快照', 'success');

          setStatus('artifacts 已清理', 'ok');

          await refresh();

        } catch (e) {

          setStatus(e.message || '清理失败', 'error');

          ctx.showToast(e.message || '清理失败', 'error');

        }

      });



      root.querySelector('[data-action="prune-ephemeral"]')?.addEventListener('click', async () => {

        if (!confirm('将删除过期的 stress-* / e2e-* 测试项目（默认 7 天），是否继续？')) return;

        setStatus('正在清理测试项目…');

        try {

          const ephemeralUrl = apiUrl('/api/storage/prune-ephemeral');

          const resp = await fetch(ephemeralUrl, {

            method: 'POST',

            headers: { 'Content-Type': 'application/json' },

            body: '{}'

          });

          const data = await resp.json();

          if (!resp.ok) throw new Error(data.detail || '清理失败');

          const n = data.removed_count || 0;

          ctx.showToast('已删除 ' + n + ' 个测试项目', n ? 'success' : 'info');

          setStatus(n ? '已删除 ' + n + ' 个项目' : '无过期测试项目', 'ok');

          await refresh();

        } catch (e) {

          setStatus(e.message || '清理失败', 'error');

          ctx.showToast(e.message || '清理失败', 'error');

        }

      });



      refresh();

      pollTimer = setInterval(refresh, POLL_MS);



      return {

        refresh,

        onProjectChange(slug) {

          currentSlug = slug;

          refresh();

        },

        destroy() {

          if (pollTimer) clearInterval(pollTimer);

          pollTimer = null;

        }

      };

    },



    unmount(instance) {

      instance?.destroy?.();

    },



    onProjectChange(slug, _path, ctx) {

      const inst = ToolRegistry._instances.get('storage-manager');

      if (inst?.onProjectChange) inst.onProjectChange(slug, ctx);

    }

  }));

})();

