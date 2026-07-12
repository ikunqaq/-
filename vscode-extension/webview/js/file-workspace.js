/* ═══ 文件资源管理器 + 主区标签页编辑器（VS Code 式交互） ═══ */

(function () {

  const EXT_MODE = {

    py: 'python', js: 'javascript', jsx: 'javascript', ts: 'javascript', tsx: 'javascript',

    json: { name: 'javascript', json: true }, md: 'markdown', css: 'css',

    html: 'htmlmixed', htm: 'htmlmixed', xml: 'xml', yaml: 'yaml', yml: 'yaml',

    sh: 'shell', bash: 'shell', sql: 'sql', java: 'text/x-java', go: 'go', rs: 'rust',

    vue: 'htmlmixed', scss: 'css', less: 'css', toml: 'toml', ini: 'properties',

  };



  function extOf(path) {

    const i = (path || '').lastIndexOf('.');

    return i >= 0 ? path.slice(i + 1).toLowerCase() : '';

  }



  function modeForPath(path) {

    const ext = extOf(path);

    return EXT_MODE[ext] || 'text/plain';

  }



  function fileIcon(path) {

    const ext = extOf(path);

    if (['py'].includes(ext)) return '🐍';

    if (['js', 'ts', 'jsx', 'tsx'].includes(ext)) return '⚡';

    if (['md'].includes(ext)) return '📝';

    if (['json', 'yaml', 'yml', 'toml'].includes(ext)) return '⚙';

    if (['css', 'scss', 'less'].includes(ext)) return '🎨';

    if (['html', 'htm', 'vue'].includes(ext)) return '🌐';

    if (['puml'].includes(ext)) return '📐';

    return '📄';

  }



  function buildTree(flat) {

    const root = { name: '', path: '', type: 'dir', children: [] };

    const map = { '': root };

    (flat || []).forEach(item => {

      if (item.type === 'dir') {

        if (!map[item.path]) {

          map[item.path] = { ...item, children: [] };

        } else {

          Object.assign(map[item.path], item, { children: map[item.path].children || [] });

        }

        const parentPath = item.path.includes('/') ? item.path.slice(0, item.path.lastIndexOf('/')) : '';

        const parent = map[parentPath] || root;

        if (!parent.children.some(c => c.path === item.path)) parent.children.push(map[item.path]);

      }

    });

    (flat || []).forEach(item => {

      if (item.type !== 'file') return;

      const parentPath = item.path.includes('/') ? item.path.slice(0, item.path.lastIndexOf('/')) : '';

      const parent = map[parentPath] || root;

      parent.children.push({ ...item, children: null });

    });

    function sortNode(node) {

      if (!node.children) return;

      node.children.sort((a, b) => {

        if (a.type !== b.type) return a.type === 'dir' ? -1 : 1;

        return a.name.localeCompare(b.name, 'zh-CN');

      });

      node.children.forEach(sortNode);

    }

    sortNode(root);

    return root.children;

  }



  const FileWorkspace = {

    _collapsed: new Set(),

    _tabs: new Map(),

    _activePath: null,

    _cm: null,

    _treeEl: null,

    _tabBarEl: null,

    _editorEl: null,

    _emptyEl: null,

    _saveBtn: null,

    _pathLabel: null,



    init() {

      this._treeEl = document.getElementById('explorer-tree');

      this._tabBarEl = document.getElementById('file-editor-tabs');

      this._editorEl = document.getElementById('file-editor-mount');

      this._emptyEl = document.getElementById('file-editor-empty');

      this._saveBtn = document.getElementById('file-editor-save');

      this._pathLabel = document.getElementById('file-editor-path');



      document.getElementById('explorer-refresh')?.addEventListener('click', () => this.refreshTree());

      this._saveBtn?.addEventListener('click', () => this.saveActive());

      document.addEventListener('keydown', (e) => {

        if ((e.ctrlKey || e.metaKey) && e.key === 's' && this._activePath && this.isEditorVisible()) {

          e.preventDefault();

          this.saveActive();

        }

      });



      this._initCodeMirror();

      this.refreshTree();

    },



    _initCodeMirror() {

      if (!this._editorEl || typeof CodeMirror === 'undefined') return;

      this._cm = CodeMirror(this._editorEl, {

        value: '',

        mode: 'text/plain',

        theme: 'nezhacm',

        lineNumbers: true,

        lineWrapping: false,

        indentUnit: 4,

        tabSize: 4,

        indentWithTabs: false,

        extraKeys: { Tab: cm => cm.replaceSelection('    ', 'end') },

      });

      this._cm.on('change', () => {

        if (!this._activePath) return;

        const tab = this._tabs.get(this._activePath);

        if (tab) {

          tab.dirty = tab.content !== this._cm.getValue();

          this._renderTabs();

        }

      });

      this._cm.setSize('100%', '100%');

    },



    isEditorVisible() {

      const panel = document.getElementById('file-editor-panel');

      return panel && !panel.hidden;

    },



    switchActivity(view) {

      const cmdPanel = document.getElementById('command-center-panel');

      const editorPanel = document.getElementById('file-editor-panel');

      if (view === 'explorer') {

        if (cmdPanel) cmdPanel.hidden = true;

        if (editorPanel) editorPanel.hidden = false;

        this.refreshTree();

        if (this._cm) setTimeout(() => this._cm.refresh(), 50);

      } else {

        if (cmdPanel) cmdPanel.hidden = false;

        if (editorPanel) editorPanel.hidden = true;

      }

    },



    onProjectChange() {

      this._tabs.clear();

      this._activePath = null;

      this._renderTabs();

      this._showEditorContent(false);

      if (this._cm) this._cm.setValue('');

      this.refreshTree();

    },



    async refreshTree() {

      if (!this._treeEl) return;

      const slug = typeof getActiveProjectSlug === 'function' ? getActiveProjectSlug() : '';

      const pathEl = document.getElementById('explorer-project-path');

      if (pathEl) {

        pathEl.textContent = slug

          ? (typeof abbreviatePath === 'function' ? abbreviatePath(getActiveProjectPath()) : slug) || slug

          : '—';

      }

      if (!slug) {

        this._treeEl.innerHTML = '<div class="outline-empty">请先选择或创建工作区</div>';

        return;

      }

      this._treeEl.innerHTML = '<div class="outline-empty">加载中…</div>';

      try {

        const resp = await fetch('/api/projects/' + encodeURIComponent(slug) + '/tree');

        if (!resp.ok) throw new Error('加载失败');

        const data = await resp.json();

        const nodes = buildTree(data.tree || []);

        this._renderTreeNodes(nodes, this._treeEl, 0);

      } catch (_) {

        this._treeEl.innerHTML = '<div class="outline-empty">加载失败</div>';

      }

    },



    _renderTreeNodes(nodes, container, depth) {

      container.innerHTML = '';

      if (!nodes.length) {

        container.innerHTML = '<div class="outline-empty">docs/src/tests 暂无文件</div>';

        return;

      }

      nodes.forEach(node => {

        if (node.type === 'dir') {

          const row = document.createElement('div');

          row.className = 'explorer-tree-row';

          const collapsed = this._collapsed.has(node.path);

          const btn = document.createElement('button');

          btn.type = 'button';

          btn.className = 'explorer-tree-dir';

          btn.style.paddingLeft = (8 + depth * 14) + 'px';

          btn.innerHTML =

            '<span class="explorer-chevron' + (collapsed ? ' collapsed' : '') + '" aria-hidden="true"></span>' +

            '<span class="explorer-icon">📁</span><span class="explorer-name">' + escapeHtml(node.name) + '</span>';

          btn.addEventListener('click', () => {

            if (this._collapsed.has(node.path)) this._collapsed.delete(node.path);

            else this._collapsed.add(node.path);

            this.refreshTree();

          });

          row.appendChild(btn);

          container.appendChild(row);

          if (!collapsed && node.children?.length) {

            const childWrap = document.createElement('div');

            childWrap.className = 'explorer-tree-children';

            this._renderTreeNodes(node.children, childWrap, depth + 1);

            container.appendChild(childWrap);

          }

        } else {

          const btn = document.createElement('button');

          btn.type = 'button';

          btn.className = 'explorer-tree-file' + (this._activePath === node.path ? ' active' : '');

          btn.style.paddingLeft = (22 + depth * 14) + 'px';

          btn.innerHTML =

            '<span class="explorer-icon">' + fileIcon(node.path) + '</span>' +

            '<span class="explorer-name">' + escapeHtml(node.name) + '</span>';

          btn.addEventListener('click', () => this.openFile(node.path));

          container.appendChild(btn);

        }

      });

    },



    async openFile(relPath) {

      const slug = typeof getActiveProjectSlug === 'function' ? getActiveProjectSlug() : '';

      if (!slug || !relPath) return;

      this._ensureExplorerView();

      if (this._tabs.has(relPath)) {

        this._activateTab(relPath);

        return;

      }

      try {

        const resp = await fetch(

          '/api/projects/' + encodeURIComponent(slug) + '/files?path=' + encodeURIComponent(relPath)

        );

        if (!resp.ok) throw new Error('读取失败');

        const data = await resp.json();

        const content = data.content || '';

        const name = relPath.split('/').pop();

        this._tabs.set(relPath, { path: relPath, name, content, dirty: false });

        this._activateTab(relPath, content);

        this.refreshTree();

      } catch (_) {

        if (typeof showToast === 'function') showToast('读取文件失败', 'error');

      }

    },



    _ensureExplorerView() {

      const btn = document.querySelector('.activity-item[data-activity="explorer"]');

      if (btn && !btn.classList.contains('active')) btn.click();

      else this.switchActivity('explorer');

    },



    _activateTab(relPath, content) {

      this._activePath = relPath;

      const tab = this._tabs.get(relPath);

      if (!tab) return;

      const text = content != null ? content : tab.content;

      tab.content = text;

      tab.dirty = false;

      this._renderTabs();

      this._showEditorContent(true);

      if (this._cm) {

        const mode = modeForPath(relPath);

        this._cm.setOption('mode', mode);

        this._cm.setValue(text);

        this._cm.clearHistory();

        setTimeout(() => this._cm.refresh(), 30);

      }

      if (this._pathLabel) this._pathLabel.textContent = relPath;

      if (this._saveBtn) this._saveBtn.disabled = false;

    },



    _renderTabs() {

      if (!this._tabBarEl) return;

      this._tabBarEl.innerHTML = '';

      this._tabs.forEach((tab, path) => {

        const el = document.createElement('button');

        el.type = 'button';

        el.className = 'file-editor-tab' + (path === this._activePath ? ' active' : '');

        el.title = path;

        el.innerHTML =

          '<span class="file-editor-tab-icon">' + fileIcon(path) + '</span>' +

          '<span class="file-editor-tab-name">' + escapeHtml(tab.name) + (tab.dirty ? ' •' : '') + '</span>' +

          '<span class="file-editor-tab-close" data-path="' + escapeHtml(path) + '" title="关闭">×</span>';

        el.addEventListener('click', (e) => {

          if (e.target.classList.contains('file-editor-tab-close')) {

            e.stopPropagation();

            this.closeTab(path);

          } else {

            this._activateTab(path);

          }

        });

        this._tabBarEl.appendChild(el);

      });

    },



    closeTab(path) {

      this._tabs.delete(path);

      if (this._activePath === path) {

        const remaining = [...this._tabs.keys()];

        if (remaining.length) this._activateTab(remaining[remaining.length - 1]);

        else {

          this._activePath = null;

          this._showEditorContent(false);

          if (this._cm) this._cm.setValue('');

          if (this._pathLabel) this._pathLabel.textContent = '—';

          if (this._saveBtn) this._saveBtn.disabled = true;

        }

      }

      this._renderTabs();

      this.refreshTree();

    },



    _showEditorContent(show) {
      const body = this._editorEl?.closest('.file-editor-body');
      if (body) body.classList.toggle('has-file', show);
      if (this._emptyEl) this._emptyEl.hidden = show;
    },



    async saveActive() {

      const slug = typeof getActiveProjectSlug === 'function' ? getActiveProjectSlug() : '';

      if (!slug || !this._activePath || !this._cm) return;

      const content = this._cm.getValue();

      try {

        const resp = await fetch('/api/projects/' + encodeURIComponent(slug) + '/files', {

          method: 'PUT',

          headers: { 'Content-Type': 'application/json' },

          body: JSON.stringify({ path: this._activePath, content }),

        });

        if (!resp.ok) throw new Error('保存失败');

        const tab = this._tabs.get(this._activePath);

        if (tab) {

          tab.content = content;

          tab.dirty = false;

          this._renderTabs();

        }

        if (typeof showToast === 'function') showToast('已保存 ' + this._activePath, 'success');

      } catch (_) {

        if (typeof showToast === 'function') showToast('保存失败', 'error');

      }

    },

  };



  window.FileWorkspace = FileWorkspace;

})();


