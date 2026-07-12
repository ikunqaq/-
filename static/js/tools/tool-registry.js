/* ═══ Tool Registry — 工具集插件接入框架 ═══ */
/**
 * 注册工具：registerTool({ id, name, icon, mount, unmount, onProjectChange })
 * 初始化：ToolRegistry.init({ listEl: 'tools-list' })
 */

window.ToolRegistry = {
  _tools: [],
  _instances: new Map(),
  _activeId: null,
  _listEl: null,
  _connectionState: 'disconnected',

  registerTool(def) {
    const tool = window.NzToolBase ? NzToolBase.define(def) : def;
    if (this._tools.some(t => t.id === tool.id)) {
      console.warn('[ToolRegistry] 重复注册:', tool.id);
      return;
    }
    this._tools.push(tool);
    if (this._listEl) this._renderList();
  },

  init(opts = {}) {
    this._listEl = document.getElementById(opts.listEl || 'tools-list');
    if (!this._listEl) return;
    this._renderList();
  },

  getContext() {
    return {
      getProjectSlug: () => (typeof getActiveProjectSlug === 'function' ? getActiveProjectSlug() : ''),
      getProjectPath: () => (typeof getActiveProjectPath === 'function' ? getActiveProjectPath() : ''),
      apiBase: '',
      showToast: (msg, type) => { if (typeof showToast === 'function') showToast(msg, type); },
      abbreviatePath: (p) => (typeof abbreviatePath === 'function' ? abbreviatePath(p) : p),
      initIcons: () => { if (typeof initNzIcons === 'function') initNzIcons(); },
      getConnectionState: () => ToolRegistry._connectionState,
    };
  },

  _renderList() {
    if (!this._listEl) return;
    const ctx = this.getContext();
    this._listEl.innerHTML = '';
    if (!this._tools.length) {
      this._listEl.innerHTML = '<div class="tools-placeholder"><p class="tools-placeholder-hint">暂无已注册工具</p></div>';
      return;
    }
    this._tools.forEach(tool => {
      const item = document.createElement('div');
      item.className = 'tool-item expandable collapsed';
      item.dataset.toolId = tool.id;
      const iconKey = tool.icon || 'tools';
      item.innerHTML =
        '<button class="tool-item-header" type="button" aria-expanded="false">' +
          '<span class="tool-item-icon nz-icon" data-nz-icon="' + iconKey + '" aria-hidden="true"></span>' +
          '<span class="tool-item-name">' + escapeHtml(tool.name) + '</span>' +
          '<span class="tool-item-chevron" aria-hidden="true"></span>' +
        '</button>' +
        '<div class="tool-item-body" hidden>' +
          '<div class="tool-mount-slot" data-tool-mount="' + tool.id + '"></div>' +
        '</div>';
      const header = item.querySelector('.tool-item-header');
      const body = item.querySelector('.tool-item-body');
      const slot = item.querySelector('.tool-mount-slot');
      header.addEventListener('click', () => {
        const expanded = !item.classList.contains('expanded');
        if (expanded) this._collapseAllExcept(tool.id);
        this._setExpanded(item, body, header, expanded);
        if (expanded) this._activateTool(tool, slot, ctx);
        else if (this._activeId === tool.id) this._deactivateTool(tool.id);
      });
      this._listEl.appendChild(item);
    });
    ctx.initIcons();
  },

  _setExpanded(item, body, header, expanded) {
    item.classList.toggle('expanded', expanded);
    item.classList.toggle('collapsed', !expanded);
    if (body) body.hidden = !expanded;
    header.setAttribute('aria-expanded', expanded ? 'true' : 'false');
  },

  _collapseAllExcept(keepId) {
    this._listEl?.querySelectorAll('.tool-item[data-tool-id]').forEach(item => {
      if (item.dataset.toolId === keepId) return;
      const body = item.querySelector('.tool-item-body');
      const header = item.querySelector('.tool-item-header');
      this._setExpanded(item, body, header, false);
      if (this._activeId === item.dataset.toolId) this._deactivateTool(item.dataset.toolId);
    });
  },

  _activateTool(tool, slot, ctx) {
    if (this._activeId && this._activeId !== tool.id) {
      this._deactivateTool(this._activeId);
    }
    this._activeId = tool.id;
    if (!slot) return;
    slot.innerHTML = '';
    const instance = tool.mount(slot, ctx);
    this._instances.set(tool.id, instance != null ? instance : { tool });
    if (tool.id === 'system-monitor' && typeof this.refreshMetrics === 'function') {
      this.refreshMetrics();
    }
    if (tool.onProjectChange) {
      tool.onProjectChange(ctx.getProjectSlug(), ctx.getProjectPath(), ctx);
    }
  },

  _deactivateTool(id) {
    const tool = this._tools.find(t => t.id === id);
    const instance = this._instances.get(id);
    if (tool?.unmount) {
      try { tool.unmount(instance); } catch (e) { console.warn('[ToolRegistry] unmount error:', id, e); }
    } else if (instance?.destroy) {
      try { instance.destroy(); } catch (e) { console.warn('[ToolRegistry] destroy error:', id, e); }
    }
    this._instances.delete(id);
    const slot = this._listEl?.querySelector('[data-tool-mount="' + id + '"]');
    if (slot) slot.innerHTML = '';
    if (this._activeId === id) this._activeId = null;
  },

  notifyProjectChange(slug, path) {
    const ctx = this.getContext();
    if (!this._activeId) return;
    const tool = this._tools.find(t => t.id === this._activeId);
    const inst = this._instances.get(this._activeId);
    if (inst?.onProjectChange) inst.onProjectChange(slug, path, ctx);
    else if (tool?.onProjectChange) tool.onProjectChange(slug, path, ctx);
  },

  setConnectionState(state) {
    this._connectionState = state;
    const inst = this._instances.get('system-monitor');
    if (inst?.updateConnectionState) inst.updateConnectionState(state);
  },

  refreshMetrics() {
    const inst = this._instances.get('system-monitor');
    if (inst?.refresh) inst.refresh();
  }
};

/** @param {import('./tool-base').ToolDefinition} def */
window.registerTool = function registerTool(def) {
  ToolRegistry.registerTool(def);
};
