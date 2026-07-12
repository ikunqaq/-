/* ═══════════════════════════════════════════════════════
   app.js v2.3 — App Shell + WebView 主逻辑
   DrawerManager · WorkspaceManager · CommandPalette
   ═══════════════════════════════════════════════════════ */

const WS_URL = 'ws://127.0.0.1:8080/ws';
let ws = null, reconnectAttempt = 0, isRunning = false, runTimer = null, runStartTime = 0, stopTimeoutTimer = null;
let pendingStopWorkspaceId = null;
let _wsConnectionState = 'disconnected';
let _lastAppliedResultKey = '';
let _disconnectDuringRun = false;

// ─── NexaFlow SVG 图标体系（24px 统一 stroke） ───
const NZ_SVG = {
  requirements: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.5"/><path d="M12 12V4.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M12 12a8.5 8.5 0 0 1 7.5 4.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" opacity="0.45"/><circle cx="15.5" cy="8.5" r="1.25" fill="currentColor"/></svg>',
  design: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="4" y="5" width="16" height="14" stroke="currentColor" stroke-width="1.5"/><path d="M4 10h16M9 5v14M15 10v9" stroke="currentColor" stroke-width="1" opacity="0.55"/></svg>',
  coding: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M8.5 8.5 5 12l3.5 3.5M15.5 8.5 19 12l-3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M13.5 5 10.5 19" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  testing: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="5.5" stroke="currentColor" stroke-width="1.5"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="12" cy="12" r="1.75" fill="currentColor"/></svg>',
  deploy: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4.5 17.5c0-5 3.5-10 7.5-10s7.5 5 7.5 10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M17.5 8.5 20.5 10l-3.5 1.5z" fill="currentColor"/><circle cx="4.5" cy="17.5" r="2" stroke="currentColor" stroke-width="1.5"/></svg>',
  integration: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4.5 17.5c0-5 3.5-10 7.5-10s7.5 5 7.5 10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M17.5 8.5 20.5 10l-3.5 1.5z" fill="currentColor"/><circle cx="4.5" cy="17.5" r="2" stroke="currentColor" stroke-width="1.5"/></svg>',
  workspace: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="5" width="8" height="14" rx="1" stroke="currentColor" stroke-width="1.5"/><rect x="13" y="5" width="8" height="9" rx="1" stroke="currentColor" stroke-width="1.5"/><path d="M13 18h8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  files: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 6.5h5.5L12 4h7v16H5V6.5z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M10.5 6.5V4" stroke="currentColor" stroke-width="1.5"/></svg>',
  tools: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M14.5 6.5a4.5 4.5 0 0 0-6 6L4 17l3 3 4.5-4.5a4.5 4.5 0 0 0 3-9z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M16 4l4 4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  outline: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 6h12M6 10h12M6 14h8M6 18h10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  history: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.5"/><path d="M12 8v4l3 2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  knowledge: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 5.5h8a3 3 0 0 1 0 6H5V5.5zM5 11.5h9a3 3 0 0 1 0 6H5v-6z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M19 7v10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  log: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="1.5" stroke="currentColor" stroke-width="1.5"/><path d="M8 9h8M8 12h8M8 15h5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  pipeline: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="5" cy="12" r="2.25" stroke="currentColor" stroke-width="1.5"/><circle cx="12" cy="12" r="2.25" stroke="currentColor" stroke-width="1.5"/><circle cx="19" cy="12" r="2.25" stroke="currentColor" stroke-width="1.5"/><path d="M7.25 12h2.5M14.75 12h2.5" stroke="currentColor" stroke-width="1.5"/></svg>',
  play: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M8 6.5v11l9-5.5-9-5.5z" fill="currentColor"/></svg>',
  stop: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="1" fill="currentColor"/></svg>',
  menu: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 7h14M5 12h14M5 17h14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  command: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 9h12M9 6v12" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><rect x="4" y="4" width="16" height="16" rx="2" stroke="currentColor" stroke-width="1.5"/></svg>',
  reconnect: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M18 6A7.5 7.5 0 0 0 7.5 9H6M6 18a7.5 7.5 0 0 0 10.5-3H18" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M15 4h3v3M6 20H3v-3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  project: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 7.5h14v11H5z" stroke="currentColor" stroke-width="1.5"/><path d="M9 7.5V6a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 6v1.5" stroke="currentColor" stroke-width="1.5"/></svg>',
  logo: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3 20 8v8l-8 5-8-5V8l8-5z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M12 8v8M8.5 10.5 12 12l3.5-1.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  chat: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 6.5h14v9H9.5L5 18.5V6.5z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>',
  add: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 6v12M6 12h12" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  monitor: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="1.5" stroke="currentColor" stroke-width="1.5"/><path d="M8 20h8M12 17v3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M7 9h4v3H7zM13 8h4v5h-4z" stroke="currentColor" stroke-width="1" opacity="0.55"/></svg>',
  database: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><ellipse cx="12" cy="6" rx="7" ry="2.5" stroke="currentColor" stroke-width="1.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6" stroke="currentColor" stroke-width="1.5"/><path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5" stroke="currentColor" stroke-width="1.5" opacity="0.55"/></svg>'
};

const STAGE_KEYS = ['requirements', 'design', 'coding', 'testing', 'deploy'];
const STAGE_LABELS = {
  requirements: '需求分析', design: '系统设计', coding: '代码开发',
  testing: '系统测试', deploy: '部署交付', integration: '集成部署'
};
const STAGE_TO_AGENT = {
  requirements: 'requirements',
  design: 'design',
  coding: 'coding',
  testing: 'testing',
  deploy: 'integration'
};
const AGENT_NAMES = {
  requirements: '需求分析', design: '系统设计', coding: '代码开发',
  testing: '系统测试', integration: '集成部署'
};

function stageToAgent(stage) {
  return STAGE_TO_AGENT[stage] || stage;
}

function agentToStage(agent) {
  const base = (agent || '').replace('_refine', '').split(' ')[0];
  return base === 'integration' ? 'deploy' : base;
}

function inferDefaultStage(pipeline) {
  if (!pipeline) return 'requirements';
  if (pipeline.activeStage && STAGE_KEYS.includes(pipeline.activeStage)) {
    const st = pipeline.stages?.[pipeline.activeStage] || {};
    if (dotClassToState(st.dotClass || '') === 'running') return pipeline.activeStage;
  }
  for (const s of STAGE_KEYS) {
    const st = pipeline.stages?.[s] || {};
    const state = dotClassToState(st.dotClass || '');
    if (state !== 'done') return s;
  }
  return 'deploy';
}

function updateAgentDisplay(agent) {
  const name = AGENT_NAMES[agent] || agent || '—';
  const display = document.getElementById('agent-display-value');
  if (display) display.textContent = name;
  const hidden = document.getElementById('agent-select');
  if (hidden) hidden.value = agent || 'requirements';
}

function getCurrentAgent() {
  const ws = WorkspaceManager.getActive();
  if (ws?.agent) return ws.agent;
  const hidden = document.getElementById('agent-select');
  return hidden?.value || 'requirements';
}

function setCurrentStage(stage, save = true, showHistory = false) {
  if (!STAGE_KEYS.includes(stage)) return;
  const ws = WorkspaceManager.getActive();
  if (!ws) return;
  const agent = stageToAgent(stage);
  ws.currentStage = stage;
  ws.agent = agent;
  updateAgentDisplay(agent);
  document.querySelectorAll('#pipeline-stages .stage-item').forEach(s => {
    s.classList.toggle('active', s.dataset.stage === stage);
  });
  if (ws.pipeline) {
    ws.pipeline.activeStage = stage;
    STAGE_KEYS.forEach(s => {
      if (ws.pipeline.stages[s]) ws.pipeline.stages[s].active = s === stage;
    });
  }
  if (save) WorkspaceManager._save();
  updateStatusBar();
  if (showHistory) showStageHistory(stage);
}

function syncAgentFromPipeline(ws) {
  if (!ws) return;
  let stage;
  if (isRunning && activeRunWorkspaceId === ws.id && ws.pipeline?.activeStage) {
    stage = ws.pipeline.activeStage;
  } else if (ws.currentStage && STAGE_KEYS.includes(ws.currentStage)) {
    stage = ws.currentStage;
  } else {
    stage = inferDefaultStage(ws.pipeline);
  }
  setCurrentStage(stage, false);
}

function nzIconHtml(name, extraClass) {
  const svg = NZ_SVG[name];
  if (!svg) return '';
  return '<span class="nz-icon' + (extraClass ? ' ' + extraClass : '') + '">' + svg + '</span>';
}

function initNzIcons() {
  document.querySelectorAll('[data-nz-icon]').forEach(el => {
    const name = el.dataset.nzIcon;
    if (NZ_SVG[name]) el.innerHTML = NZ_SVG[name];
  });
}

function dotClassToState(dotClass) {
  if (!dotClass) return 'idle';
  if (dotClass.includes('running')) return 'running';
  if (dotClass.includes('done')) return 'done';
  if (dotClass.includes('error')) return 'error';
  return 'idle';
}

function isStageDone(st) {
  if (!st) return false;
  if (st.status === 'done') return true;
  return dotClassToState(st.dotClass || '') === 'done';
}

function countDoneStages(pipeline) {
  if (!pipeline?.stages) return 0;
  return STAGE_KEYS.filter(s => {
    const st = pipeline.stages[s] || {};
    if (dotClassToState(st.dotClass || '') === 'done') return true;
    const text = st.text || '';
    return text.includes('完成') || text === '已完成';
  }).length;
}

function updatePipelineProgressDisplay(n) {
  pipelineProgress = n;
  const fill = document.getElementById('progress-fill');
  const summary = document.getElementById('pipeline-summary-count');
  if (fill) fill.style.width = `${(n / 5) * 100}%`;
  if (summary) summary.textContent = `${n}/5`;
  setGlobalProgress((n / 5) * 100);
  updateStatusBar();
}

function syncPipelineProgressFromPipeline(pipeline) {
  const n = countDoneStages(pipeline);
  if (pipeline) pipeline.progress = n;
  updatePipelineProgressDisplay(n);
}

function applyStageSignalState(stageId, dotClass) {
  const stage = document.querySelector('#pipeline-stages .stage-item[data-stage="' + stageId + '"]');
  const state = dotClassToState(dotClass || '');
  if (stage) {
    stage.classList.remove('state-idle', 'state-running', 'state-done', 'state-error');
    stage.classList.add('state-' + state);
    stage.dataset.state = state;
  }
}

/** @deprecated 别名 */
function applyStageDotState(stageId, dotClass) {
  applyStageSignalState(stageId, dotClass);
}

// ─── 初始化 ──────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initNzIcons();
  initAppShell();
  initUILayout();
  initTabs();
  initKeyboard();
  initPipelineStages();
  ToolRegistry.init({ listEl: 'tools-list' });
  initClock();
  initAppVersion();
  initRunButtons();
  initLaunchSystem();
  connectWS();
  loadSettings();
  loadKnowledgeDocs();
  setInterval(() => { wsSend({ command: 'ping' }, { silent: true }); }, 15000);
});

// ═══ APP SHELL — RightSidebar / WorkspaceManager ═══════

let activeRunWorkspaceId = null;

function createDefaultPipeline() {
  const stages = {};
  ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
    stages[s] = { text: '待命', dotClass: 'state-idle', active: false, color: 'var(--text-muted)' };
  });
  return {
    projectName: '演示项目',
    progress: 0,
    stages,
    agentStatuses: { requirements: 'idle', design: 'idle', coding: 'idle', testing: 'idle', integration: 'idle' },
    statusText: '就绪',
    activeStage: null
  };
}

function migrateWorkspace(ws) {
  if (!ws.pipeline) ws.pipeline = createDefaultPipeline();
  if (ws.chatHTML === undefined) ws.chatHTML = '';
  if (!ws.statusText) ws.statusText = '就绪';
  if (!ws.outlineHTML) ws.outlineHTML = '';
  if (!ws.currentStage) ws.currentStage = ws.agent ? agentToStage(ws.agent) : inferDefaultStage(ws.pipeline);
  if (!ws.agent) ws.agent = stageToAgent(ws.currentStage);
  if (ws.projectSlug === undefined) ws.projectSlug = '';
  if (ws.projectPath === undefined) ws.projectPath = '';
  if (ws.projectRootPath === undefined) ws.projectRootPath = ws.projectPath || '';
  if (ws.projectSource === undefined) ws.projectSource = 'platform';
  const name = (ws.pipeline.projectName || ws.title || '未命名项目').trim() || '未命名项目';
  ws.title = name;
  ws.pipeline.projectName = name;
  ws.pipeline.progress = countDoneStages(ws.pipeline);
  return ws;
}

function syncWorkspaceProjectName(name, save = true) {
  const ws = WorkspaceManager.getActive();
  if (!ws) return;
  const n = (name || '未命名项目').trim() || '未命名项目';
  ws.title = n;
  if (!ws.pipeline) ws.pipeline = createDefaultPipeline();
  ws.pipeline.projectName = n;
  WorkspaceManager._renderTabs();
  if (save) WorkspaceManager._save();
}

function getActiveProjectName() {
  const ws = WorkspaceManager.getActive();
  if (!ws) return '未命名项目';
  migrateWorkspace(ws);
  return (ws.pipeline?.projectName || ws.title || '未命名项目').trim() || '未命名项目';
}

function getActiveProjectSlug() {
  const ws = WorkspaceManager.getActive();
  if (!ws) return '';
  migrateWorkspace(ws);
  return ws.projectSlug || '';
}

function abbreviatePath(path) {
  if (!path) return '';
  const p = String(path);
  if (p.length <= 28) return p;
  return '…' + p.slice(-26);
}

function isValidLocalPath(path) {
  if (!path || !String(path).trim()) return false;
  const raw = String(path).trim();
  return /^[A-Za-z]:\\/.test(raw) || /^\\\\/.test(raw) || raw.startsWith('/');
}

function basenameFromPath(path) {
  const raw = String(path || '').trim().replace(/[/\\]+$/, '');
  const parts = raw.split(/[/\\]/);
  return (parts[parts.length - 1] || '').trim() || '未命名项目';
}

function getActiveProjectPath() {
  const ws = WorkspaceManager.getActive();
  if (!ws) return '';
  migrateWorkspace(ws);
  return ws.projectRootPath || ws.projectPath || '';
}

function getStatusBarProjectFullPath() {
  const ws = WorkspaceManager.getActive();
  if (!ws) return '';
  migrateWorkspace(ws);
  const rootPath = ws.projectRootPath || ws.projectPath;
  if (rootPath) return rootPath;
  if (ws.projectSlug) return 'projects/' + ws.projectSlug;
  return '';
}

function getStatusBarProjectDisplay() {
  const full = getStatusBarProjectFullPath();
  if (!full) return '—';
  return abbreviatePath(full);
}

async function createProjectOnServer(name, workspaceId, opts = {}) {
  const body = { name, workspace_id: workspaceId };
  if (opts.rootPath) body.root_path = opts.rootPath;
  if (opts.gitInit) body.git_init = true;
  const resp = await fetch('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const err = await resp.text();
    throw new Error(err || '创建项目失败');
  }
  return resp.json();
}

async function bindProjectOnServer(name, rootPath, workspaceId = '') {
  const body = { name, root_path: rootPath };
  if (workspaceId) body.workspace_id = workspaceId;
  const resp = await fetch('/api/projects/bind', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const err = await resp.text();
    throw new Error(err || '绑定项目失败');
  }
  return resp.json();
}

let _projectListCache = [];
let _projectListFetchedAt = 0;
const PROJECT_LIST_TTL_MS = 30000;

async function fetchProjectList(forceRefresh = false) {
  const now = Date.now();
  if (!forceRefresh && _projectListCache.length && now - _projectListFetchedAt < PROJECT_LIST_TTL_MS) {
    return _projectListCache;
  }
  try {
    const resp = await fetch('/api/projects');
    if (!resp.ok) return _projectListCache;
    const data = await resp.json();
    _projectListCache = data.projects || [];
    _projectListFetchedAt = now;
    return _projectListCache;
  } catch (e) {
    console.warn('fetchProjectList', e);
    return _projectListCache;
  }
}

function fillProjectSelect(selectEl, projects, selectedSlug) {
  if (!selectEl) return;
  const prev = selectedSlug || selectEl.value || '';
  selectEl.innerHTML = '';
  const empty = document.createElement('option');
  empty.value = '';
  empty.textContent = '— 选择项目 —';
  selectEl.appendChild(empty);
  (projects || []).forEach(p => {
    if (!p?.slug) return;
    const opt = document.createElement('option');
    opt.value = p.slug;
    const label = p.name && p.name !== p.slug ? (p.name + ' (' + p.slug + ')') : p.slug;
    opt.textContent = label;
    opt.title = p.root_path || ('projects/' + p.slug);
    selectEl.appendChild(opt);
  });
  if (prev && [...selectEl.options].some(o => o.value === prev)) {
    selectEl.value = prev;
  }
}

function applyProjectMetaToWorkspace(ws, data) {
  if (!ws || !data) return;
  migrateWorkspace(ws);
  const slug = data.slug || '';
  ws.projectSlug = slug;
  ws.projectPath = data.path || data.root_path || '';
  ws.projectRootPath = data.root_path || data.path || '';
  ws.projectSource = data.source || 'platform';
  const name = (data.name || slug || '未命名项目').trim();
  ws.title = name;
  if (!ws.pipeline) ws.pipeline = createDefaultPipeline();
  ws.pipeline.projectName = name;
  if (data.current_stage) ws.currentStage = data.current_stage;
}

async function refreshProjectSelector() {
  const projects = await fetchProjectList(true);
  fillProjectSelect(document.getElementById('ws-open-select'), projects, '');
}

async function switchActiveProject(slug) {
  const ws = WorkspaceManager.getActive();
  if (!ws || !slug || ws.projectSlug === slug) return;
  try {
    const resp = await fetch('/api/projects/' + encodeURIComponent(slug));
    if (!resp.ok) throw new Error('项目不存在');
    applyProjectMetaToWorkspace(ws, await resp.json());
    await loadPipelineFromProject(ws);
    WorkspaceManager._renderTabs();
    WorkspaceManager._applyPipeline(ws.pipeline);
    syncAgentFromPipeline(ws);
    WorkspaceManager._save();
    updateStatusBar();
    wsSend({ command: 'get_state', project_slug: slug });
    syncLastResult();
    if (window._historyStageSelected) renderStageHistoryPanel();
    if (typeof ToolRegistry !== 'undefined') {
      ToolRegistry.notifyProjectChange(slug, getActiveProjectPath());
    }
    if (typeof FileWorkspace !== 'undefined') FileWorkspace.onProjectChange();
    showToast('已加载项目: ' + (ws.title || slug), 'success');
  } catch (e) {
    showToast('加载项目失败: ' + (e.message || e), 'error');
    refreshProjectSelector();
  }
}

function initProjectSelector() {
  refreshProjectSelector();
}

async function ensureProjectForWorkspace(ws) {
  if (!ws) return '';
  migrateWorkspace(ws);
  if (ws.projectSlug) return ws.projectSlug;
  const name = (ws.pipeline?.projectName || ws.title || '未命名项目').trim() || '未命名项目';
  try {
    const data = await createProjectOnServer(name, ws.id, {
      rootPath: ws.projectRootPath || '',
      gitInit: false,
    });
    ws.projectSlug = data.slug;
    ws.projectPath = data.path;
    ws.projectRootPath = data.root_path || data.path;
    ws.projectSource = data.source || 'platform';
    WorkspaceManager._save();
    const loc = data.source === 'external' ? abbreviatePath(data.path) : ('projects/' + data.slug);
    showToast('项目目录: ' + loc, 'info');
    return data.slug;
  } catch (e) {
    console.warn('ensureProjectForWorkspace', e);
  }
  return '';
}

async function loadPipelineFromProject(ws) {
  if (!ws?.projectSlug) return;
  try {
    const resp = await fetch('/api/projects/' + encodeURIComponent(ws.projectSlug));
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.name) {
      ws.title = data.name;
      if (ws.pipeline) ws.pipeline.projectName = data.name;
    }
    if (data.current_stage) ws.currentStage = data.current_stage;
    const pipe = data.pipeline;
    if (!pipe?.stages) return;
    const p = ws.pipeline || createDefaultPipeline();
    Object.keys(pipe.stages).forEach(s => {
      const st = pipe.stages[s];
      if (!p.stages[s]) return;
      if (st.status === 'done') {
        p.stages[s].text = '✅ 完成';
        p.stages[s].dotClass = 'state-done';
        p.stages[s].color = 'var(--accent-green)';
      } else if (st.status === 'running') {
        p.stages[s].text = '执行中';
        p.stages[s].dotClass = 'state-running';
        p.stages[s].color = 'var(--accent-amber)';
        p.stages[s].active = true;
        p.activeStage = s;
      }
    });
    p.progress = pipe.progress != null ? pipe.progress : countDoneStages(p);
    ws.pipeline = p;
  } catch (e) {
    console.warn('loadPipelineFromProject', e);
  }
}

function syncPipelineToServer(ws) {
  if (!ws?.projectSlug || !ws.pipeline) return;
  const pipeData = {
    current_stage: ws.currentStage || 'requirements',
    progress: ws.pipeline.progress || 0,
    stages: {},
  };
  ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
    const st = ws.pipeline.stages?.[s] || {};
    const done = (st.dotClass || '').includes('done');
    pipeData.stages[s] = { status: done ? 'done' : 'idle', progress: done ? 100 : 0 };
  });
  wsSend({ command: 'sync_pipeline', project_slug: ws.projectSlug, pipeline: pipeData });
}

let _wsNameResolve = null;

function promptNewWorkspaceName() {
  return new Promise((resolve) => {
    const overlay = document.getElementById('ws-name-overlay');
    const input = document.getElementById('ws-name-input');
    const pathInput = document.getElementById('ws-path-input');
    const locPlatform = document.getElementById('ws-loc-platform');
    const locCustom = document.getElementById('ws-loc-custom');
    const confirmBtn = document.getElementById('ws-name-confirm');
    const cancelBtn = document.getElementById('ws-name-cancel');
    if (!overlay || !input) {
      resolve({ name: '未命名项目', location: 'platform', rootPath: '', gitInit: false });
      return;
    }
    _wsNameResolve = resolve;
    input.value = '';
    input.disabled = false;
    if (pathInput) pathInput.value = '';
    if (locPlatform) locPlatform.checked = true;
    if (locCustom) locCustom.checked = false;
    if (pathInput) pathInput.disabled = true;
    overlay.classList.add('open');
    overlay.setAttribute('aria-hidden', 'false');
    setTimeout(() => { input.focus(); input.select(); }, 50);

    const syncPathInput = () => {
      const custom = locCustom && locCustom.checked;
      if (pathInput) pathInput.disabled = !custom;
      if (confirmBtn) confirmBtn.textContent = custom ? '绑定' : '创建';
      if (custom && pathInput) pathInput.focus();
    };
    locPlatform?.addEventListener('change', syncPathInput);
    locCustom?.addEventListener('change', syncPathInput);
    syncPathInput();

    const finish = (value) => {
      overlay.classList.remove('open');
      overlay.setAttribute('aria-hidden', 'true');
      _wsNameResolve = null;
      resolve(value);
    };
    confirmBtn.onclick = () => {
      const name = (input.value || '未命名项目').trim() || '未命名项目';
      const custom = locCustom && locCustom.checked;
      const rootPath = custom && pathInput ? pathInput.value.trim() : '';
      if (custom && rootPath && !isValidLocalPath(rootPath)) {
        showToast('请输入有效绝对路径，如 D:\\work\\my-app', 'error');
        pathInput?.focus();
        return;
      }
      finish({
        name,
        location: custom ? 'custom' : 'platform',
        rootPath,
        gitInit: false,
      });
    };
    cancelBtn.onclick = () => finish(null);
    input.onkeydown = (e) => {
      if (e.key === 'Enter') { e.preventDefault(); confirmBtn.click(); }
      if (e.key === 'Escape') { e.preventDefault(); cancelBtn.click(); }
    };
    overlay.onclick = (e) => { if (e.target === overlay) cancelBtn.click(); };
  });
}

function promptOpenExistingProject() {
  return new Promise((resolve) => {
    const overlay = document.getElementById('ws-open-overlay');
    const select = document.getElementById('ws-open-select');
    const pathInput = document.getElementById('ws-open-path-input');
    const locList = document.getElementById('ws-open-loc-list');
    const locPath = document.getElementById('ws-open-loc-path');
    const confirmBtn = document.getElementById('ws-open-confirm');
    const cancelBtn = document.getElementById('ws-open-cancel');
    if (!overlay || !select) {
      resolve(null);
      return;
    }
    if (locList) locList.checked = true;
    if (locPath) locPath.checked = false;
    if (pathInput) {
      pathInput.value = '';
      pathInput.disabled = true;
    }
    select.disabled = false;
    refreshProjectSelector().then(() => {
      overlay.classList.add('open');
      overlay.setAttribute('aria-hidden', 'false');
      setTimeout(() => select.focus(), 50);
    });

    const syncOpenMode = () => {
      const usePath = locPath && locPath.checked;
      if (select) {
        select.disabled = !!usePath;
        select.style.display = usePath ? 'none' : '';
      }
      if (pathInput) {
        pathInput.disabled = !usePath;
        pathInput.style.display = usePath ? '' : 'none';
      }
      if (confirmBtn) confirmBtn.textContent = usePath ? '绑定并打开' : '打开';
      if (usePath && pathInput) pathInput.focus();
      else if (select) select.focus();
    };
    locList?.addEventListener('change', syncOpenMode);
    locPath?.addEventListener('change', syncOpenMode);
    syncOpenMode();

    const finish = (value) => {
      overlay.classList.remove('open');
      overlay.setAttribute('aria-hidden', 'true');
      resolve(value);
    };
    confirmBtn.onclick = () => {
      const usePath = locPath && locPath.checked;
      if (usePath) {
        const rootPath = pathInput ? pathInput.value.trim() : '';
        if (!rootPath) {
          showToast('请输入本地项目目录路径', 'error');
          pathInput?.focus();
          return;
        }
        if (!isValidLocalPath(rootPath)) {
          showToast('请输入有效绝对路径，如 D:\\work\\my-app', 'error');
          pathInput?.focus();
          return;
        }
        finish({ mode: 'path', rootPath, name: basenameFromPath(rootPath) });
        return;
      }
      const slug = select.value || '';
      if (!slug) {
        showToast('请选择要加载的项目', 'error');
        select.focus();
        return;
      }
      finish({ mode: 'list', slug });
    };
    cancelBtn.onclick = () => finish(null);
    const onKeydown = (e) => {
      if (e.key === 'Enter') { e.preventDefault(); confirmBtn.click(); }
      if (e.key === 'Escape') { e.preventDefault(); cancelBtn.click(); }
    };
    select.onkeydown = onKeydown;
    if (pathInput) pathInput.onkeydown = onKeydown;
    overlay.onclick = (e) => { if (e.target === overlay) cancelBtn.click(); };
  });
}

function createWorkspaceWithPrompt() {
  promptNewWorkspaceName().then(async (cfg) => {
    if (cfg === null) return;
    await WorkspaceManager.create(cfg.name, true, cfg);
  });
}

function openProjectWithPrompt() {
  promptOpenExistingProject().then(async (choice) => {
    if (!choice) return;
    if (choice.mode === 'path') {
      await WorkspaceManager.openByPath(choice.rootPath, choice.name, true);
      return;
    }
    await WorkspaceManager.openExisting(choice.slug, true);
  });
}

const DRAWER_TITLES = {
  outline: '输出大纲',
  knowledge: '领域知识',
  log: '执行日志'
};

const DrawerManager = {
  activeDrawer: null,

  init() {
    document.querySelectorAll('.tool-btn[data-panel]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        this.toggle(btn.dataset.panel);
      });
    });
    document.querySelectorAll('[data-panel]').forEach(btn => {
      if (btn.closest('.float-panel') || btn.classList.contains('tool-btn')) return;
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        const panel = btn.dataset.panel;
        if (panel === 'pipeline') return;
        this.toggle(panel);
      });
    });
    document.getElementById('drawer-close')?.addEventListener('click', () => this.close());
    document.getElementById('drawer-backdrop')?.addEventListener('click', () => this.close());
    this._loadState();
  },

  toggle(type) {
    if (!type || type === 'pipeline') return;
    if (this.activeDrawer === type) this.close();
    else this.open(type);
  },

  open(type) {
    if (!type || type === 'pipeline') return;
    this.activeDrawer = type;
    const drawer = document.getElementById('tool-drawer');
    const backdrop = document.getElementById('drawer-backdrop');
    const titleEl = document.getElementById('drawer-title');
    if (titleEl) titleEl.textContent = DRAWER_TITLES[type] || type;
    document.querySelectorAll('.drawer-view').forEach(v => {
      v.classList.toggle('active', v.dataset.drawer === type);
    });
    drawer?.classList.add('open');
    drawer?.setAttribute('aria-hidden', 'false');
    backdrop?.classList.add('visible');
    backdrop?.setAttribute('aria-hidden', 'false');
    document.body.classList.add('drawer-open');
    document.querySelectorAll('.tool-btn[data-panel]').forEach(b => {
      b.classList.toggle('active', b.dataset.panel === type);
    });
    if (type === 'knowledge') loadKnowledgeDocs();
    this._saveState();
    updateStatusBar();
  },

  close() {
    this.activeDrawer = null;
    document.getElementById('tool-drawer')?.classList.remove('open');
    document.getElementById('tool-drawer')?.setAttribute('aria-hidden', 'true');
    document.getElementById('drawer-backdrop')?.classList.remove('visible');
    document.getElementById('drawer-backdrop')?.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('drawer-open');
    document.querySelectorAll('.tool-btn[data-panel]').forEach(b => b.classList.remove('active'));
    this._saveState();
    updateStatusBar();
  },

  closeAll() { this.close(); },

  _saveState() {
    localStorage.setItem('mil-drawer', JSON.stringify({ activeDrawer: this.activeDrawer }));
  },

  _loadState() {
    /* 抽屉默认关闭，不恢复上次打开状态，避免页面加载时常驻显示 */
    localStorage.removeItem('mil-drawer');
    localStorage.removeItem('mil-right-sidebar');
  }
};

/** @deprecated 保留别名 */
const RightSidebar = {
  get activeTab() { return DrawerManager.activeDrawer; },
  get isOpen() { return !!DrawerManager.activeDrawer; },
  init() { DrawerManager.init(); },
  toggle(tab) { DrawerManager.toggle(tab); },
  open(tab) { DrawerManager.open(tab); },
  close() { DrawerManager.close(); },
  closeAll() { DrawerManager.closeAll(); },
  clearTab() { DrawerManager.close(); }
};

/** @deprecated 保留别名，统一走抽屉 */
const PanelManager = {
  openPanels: { size: 0, has() { return DrawerManager.activeDrawer != null; }, delete() {}, add() {} },
  init() { DrawerManager.init(); },
  open(id) { DrawerManager.open(id); },
  close() { DrawerManager.close(); },
  closeAll() { DrawerManager.closeAll(); }
};

const WorkspaceManager = {
  workspaces: [],
  activeId: null,
  counter: 1,

  init() {
    this._load();
    this.workspaces.forEach(migrateWorkspace);
    if (this.workspaces.length === 0) {
      this.create('演示项目', false).then(() => this._renderTabs());
    } else {
      this._renderTabs();
    }
    document.getElementById('ws-btn-new-project')?.addEventListener('click', () => createWorkspaceWithPrompt());
    document.getElementById('ws-btn-open-project')?.addEventListener('click', () => openProjectWithPrompt());
    document.getElementById('ws-btn-close-workspace')?.addEventListener('click', () => this.closeActive());
  },

  _welcomeHtml() {
    return '<div class="empty-state welcome-workspace" id="welcome-workspace"><div class="empty-icon nz-icon nz-icon-xl" data-nz-icon="logo" aria-hidden="true"></div><div class="empty-text">指挥台就绪</div><div class="empty-hint">输入任务后 Enter 执行当前阶段，或点击右侧流水线切换阶段</div><div class="welcome-actions"><button class="btn" type="button" onclick="openPanel(\'knowledge\')"><span class="btn-icon-inline nz-icon" data-nz-icon="knowledge" aria-hidden="true"></span><span>知识库</span></button></div></div>';
  },

  _noWorkspaceHtml() {
    return '<div class="empty-state welcome-workspace no-workspace" id="welcome-workspace"><div class="empty-icon nz-icon nz-icon-xl" data-nz-icon="workspace" aria-hidden="true"></div><div class="empty-text">无工作区</div><div class="empty-hint">点击左侧 + 新建项目，或打开已有项目</div><div class="welcome-actions"><button class="btn" type="button" onclick="createWorkspaceWithPrompt()"><span class="btn-icon-inline nz-icon" data-nz-icon="add" aria-hidden="true"></span><span>新建项目</span></button><button class="btn" type="button" onclick="openProjectWithPrompt()"><span class="btn-icon-inline nz-icon" data-nz-icon="project" aria-hidden="true"></span><span>打开项目</span></button></div></div>';
  },

  _showEmptyState() {
    document.getElementById('main-input').value = '';
    document.getElementById('detail-select').value = 'detailed';
    const container = document.getElementById('output-container');
    if (container) container.innerHTML = this._noWorkspaceHtml();
    initNzIcons();
    const chatContainer = document.getElementById('chat-messages');
    if (chatContainer) chatContainer.innerHTML = '<div class="chat-msg system">自由对话 — 与指挥台助手对话</div>';
    const outlineList = document.getElementById('outline-list');
    if (outlineList) outlineList.innerHTML = '';
    const outlineActions = document.getElementById('outline-actions');
    if (outlineActions) outlineActions.style.display = 'none';
    this._applyPipeline(createDefaultPipeline());
    updateAgentDisplay('requirements');
    document.querySelectorAll('#pipeline-stages .stage-item').forEach(s => s.classList.remove('active'));
    switchToMainTab('output');
    syncRunButtonsForActiveWorkspace();
    updateStatusBar();
    refreshProjectSelector();
    if (typeof ToolRegistry !== 'undefined') ToolRegistry.notifyProjectChange('', '');
    if (typeof FileWorkspace !== 'undefined') FileWorkspace.onProjectChange();
  },

  closeActive() {
    if (!this.activeId) {
      showToast('当前无工作区可关闭', 'info');
      return;
    }
    this.close(this.activeId);
  },

  getActive() {
    return this.workspaces.find(w => w.id === this.activeId);
  },

  async create(title, switchTo, opts = {}) {
    const name = (title || '未命名项目').trim() || '未命名项目';
    const id = 'ws-' + Date.now();
    let projectSlug = '';
    let projectPath = '';
    let projectRootPath = '';
    let projectSource = 'platform';
    try {
      const data = await createProjectOnServer(name, id, {
        rootPath: opts.location === 'custom' ? (opts.rootPath || '') : '',
        gitInit: !!opts.gitInit,
      });
      projectSlug = data.slug;
      projectPath = data.path;
      projectRootPath = data.root_path || data.path;
      projectSource = data.source || 'platform';
    } catch (e) {
      console.warn('创建项目目录失败', e);
      showToast('创建项目失败: ' + (e.message || e), 'error');
    }
    const pipeline = createDefaultPipeline();
    pipeline.projectName = name;
    this.workspaces.push(migrateWorkspace({
      id, title: name, projectSlug, projectPath, projectRootPath, projectSource,
      input: '', outputHTML: '', chatHTML: '', outlineHTML: '',
      agent: 'requirements', currentStage: 'requirements', detail: 'detailed', activeTab: 'output',
      statusText: '就绪',
      pipeline
    }));
    this.counter++;
    this._renderTabs();
    if (switchTo !== false) this.switchTo(id);
    this._save();
    refreshProjectSelector();
    return id;
  },

  async openExisting(slug, switchTo = true) {
    if (!slug) return null;
    try {
      const resp = await fetch('/api/projects/' + encodeURIComponent(slug));
      if (!resp.ok) throw new Error('项目不存在');
      const data = await resp.json();
      const id = 'ws-' + Date.now();
      const pipeline = createDefaultPipeline();
      pipeline.projectName = data.name || slug;
      const ws = migrateWorkspace({
        id, title: data.name || slug,
        projectSlug: data.slug || slug,
        projectPath: data.path || data.root_path || '',
        projectRootPath: data.root_path || data.path || '',
        projectSource: data.source || 'platform',
        input: '', outputHTML: '', chatHTML: '', outlineHTML: '',
        agent: 'requirements', currentStage: data.current_stage || 'requirements',
        detail: 'detailed', activeTab: 'output', statusText: '就绪',
        pipeline
      });
      this.workspaces.push(ws);
      this.counter++;
      await loadPipelineFromProject(ws);
      this._renderTabs();
      if (switchTo !== false) {
        this.switchTo(id);
        wsSend({ command: 'get_state', project_slug: data.slug || slug });
        syncLastResult();
      } else {
        this._save();
      }
      refreshProjectSelector();
      showToast('已打开项目: ' + (data.name || slug), 'success');
      return id;
    } catch (e) {
      console.warn('openExisting', e);
      showToast('打开项目失败: ' + (e.message || e), 'error');
      return null;
    }
  },

  async openByPath(rootPath, name, switchTo = true) {
    if (!rootPath) return null;
    try {
      const bound = await bindProjectOnServer(name || basenameFromPath(rootPath), rootPath);
      _projectListFetchedAt = 0;
      return this.openExisting(bound.slug, switchTo);
    } catch (e) {
      console.warn('openByPath', e);
      showToast('打开项目失败: ' + (e.message || e), 'error');
      return null;
    }
  },

  switchTo(id) {
    if (this.activeId) this._saveCurrent();
    this.activeId = id;
    const ws = this.workspaces.find(w => w.id === id);
    if (!ws) return;
    migrateWorkspace(ws);
    loadPipelineFromProject(ws).then(() => {
      if (this.activeId === id) this._applyPipeline(ws.pipeline);
    });
    document.getElementById('main-input').value = ws.input || '';
    document.getElementById('detail-select').value = ws.detail || 'detailed';
    const container = document.getElementById('output-container');
    if (ws.outputHTML) container.innerHTML = ws.outputHTML;
    else container.innerHTML = this._welcomeHtml();
    initNzIcons();
    const chatContainer = document.getElementById('chat-messages');
    if (chatContainer) {
      chatContainer.innerHTML = ws.chatHTML || '<div class="chat-msg system">自由对话 — 与指挥台助手对话</div>';
    }
    const outlineList = document.getElementById('outline-list');
    if (outlineList && ws.outlineHTML) outlineList.innerHTML = ws.outlineHTML;
    const outlineActions = document.getElementById('outline-actions');
    if (outlineActions) outlineActions.style.display = ws.outlineHTML && !ws.outlineHTML.includes('outline-empty') ? 'flex' : 'none';
    this._applyPipeline(ws.pipeline);
    syncAgentFromPipeline(ws);
    switchToMainTab(ws.activeTab || 'output');
    this._renderTabs();
    syncRunButtonsForActiveWorkspace();
    updateStatusBar();
    if (window._historyStageSelected) renderStageHistoryPanel();
    this._save();
    if (typeof ToolRegistry !== 'undefined') {
      ToolRegistry.notifyProjectChange(getActiveProjectSlug(), getActiveProjectPath());
    }
    if (typeof FileWorkspace !== 'undefined') FileWorkspace.onProjectChange();
  },

  close(id) {
    const idx = this.workspaces.findIndex(w => w.id === id);
    if (idx < 0) return;
    if (activeRunWorkspaceId === id) activeRunWorkspaceId = null;
    const wasActive = this.activeId === id;
    if (wasActive) this._saveCurrent();
    this.workspaces.splice(idx, 1);
    if (this.workspaces.length === 0) {
      this.activeId = null;
      this._showEmptyState();
      this._renderTabs();
      this._save();
      return;
    }
    if (wasActive) this.switchTo(this.workspaces[Math.max(0, idx - 1)].id);
    else {
      this._renderTabs();
      this._save();
    }
  },

  _capturePipeline() {
    const ws = this.workspaces.find(w => w.id === this.activeId);
    const p = createDefaultPipeline();
    p.projectName = ws?.title || getActiveProjectName();
    p.statusText = ws?.statusText || '就绪';
    ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
      const statusEl = document.getElementById('status-' + s);
      const stageEl = document.querySelector('#pipeline-stages .stage-item[data-stage="' + s + '"]');
      const state = stageEl?.dataset.state || dotClassToState(p.stages?.[s]?.dotClass || '');
      p.stages[s] = {
        text: statusEl?.textContent || '待命',
        dotClass: 'state-' + state,
        active: stageEl?.classList.contains('active') || false,
        color: statusEl?.style.color || 'var(--text-muted)'
      };
    });
    p.progress = countDoneStages(p);
    const wsPipe = ws?.pipeline;
    if (wsPipe?.agentStatuses) p.agentStatuses = { ...wsPipe.agentStatuses };
    if (ws) {
      p.activeStage = ws.currentStage || inferDefaultStage(p);
      STAGE_KEYS.forEach(s => {
        if (p.stages[s]) p.stages[s].active = s === p.activeStage;
      });
    }
    return p;
  },

  _applyPipeline(p) {
    if (!p) p = createDefaultPipeline();
    const projectName = p.projectName || '未命名项目';
    const ws = this.workspaces.find(w => w.id === this.activeId);
    if (ws && ws.title !== projectName) {
      ws.title = projectName;
      this._renderTabs();
    }
    ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
      const st = p.stages?.[s] || {};
      const statusEl = document.getElementById('status-' + s);
      const stageEl = document.querySelector('#pipeline-stages .stage-item[data-stage="' + s + '"]');
      if (statusEl) {
        statusEl.textContent = st.text || '待命';
        statusEl.style.color = st.color || 'var(--text-muted)';
      }
      applyStageSignalState(s, st.dotClass || 'state-idle');
      if (stageEl) stageEl.classList.toggle('active', !!st.active);
    });
    setStatusText(p.statusText || '就绪');
    syncPipelineProgressFromPipeline(p);
    updateLaunchUI(this.workspaces.find(w => w.id === this.activeId));
  },

  updatePipelineFor(id, updater) {
    const ws = this.workspaces.find(w => w.id === id);
    if (!ws) return;
    migrateWorkspace(ws);
    updater(ws.pipeline);
    if (id === this.activeId) this._applyPipeline(ws.pipeline);
    else this._save();
  },

  _saveCurrent() {
    const ws = this.workspaces.find(w => w.id === this.activeId);
    if (!ws) return;
    ws.input = document.getElementById('main-input').value;
    ws.agent = getCurrentAgent();
    ws.currentStage = ws.currentStage || inferDefaultStage(ws.pipeline);
    ws.detail = document.getElementById('detail-select').value;
    ws.outputHTML = document.getElementById('output-container').innerHTML;
    ws.chatHTML = document.getElementById('chat-messages')?.innerHTML || '';
    ws.outlineHTML = document.getElementById('outline-list')?.innerHTML || '';
    ws.pipeline = this._capturePipeline();
    ws.title = ws.pipeline.projectName || ws.title;
    ws.statusText = ws.statusText || '就绪';
    const activeTab = document.querySelector('.main-tabs .tab.active');
    ws.activeTab = activeTab?.dataset.tab || 'output';
  },

  _renderTabs() {
    const container = document.getElementById('ws-tabs');
    const navList = document.getElementById('workspace-nav-list');
    const closeBtn = document.getElementById('ws-btn-close-workspace');
    if (closeBtn) closeBtn.disabled = !this.activeId;
    if (!container) return;
    container.innerHTML = '';
    if (navList) navList.innerHTML = '';
    if (this.workspaces.length === 0) {
      if (navList) navList.innerHTML = '<div class="sidebar-nav-empty">无工作区 · 新建或打开项目</div>';
      return;
    }
    this.workspaces.forEach(ws => {
      const tab = document.createElement('button');
      tab.className = 'ws-tab' + (ws.id === this.activeId ? ' active' : '');
      tab.innerHTML = '<span class="ws-tab-label">' + escapeHtml(ws.title) + '</span>' +
        '<span class="ws-tab-close" data-close="' + ws.id + '">×</span>';
      tab.onclick = (e) => { if (!e.target.classList.contains('ws-tab-close')) this.switchTo(ws.id); };
      tab.querySelector('.ws-tab-close')?.addEventListener('click', (e) => { e.stopPropagation(); this.close(ws.id); });
      container.appendChild(tab);
      if (navList) {
        const nav = document.createElement('button');
        nav.className = 'sidebar-nav-item' + (ws.id === this.activeId ? ' active' : '');
        nav.innerHTML = '<span class="nav-icon">◧</span><span>' + escapeHtml(ws.title) + '</span>';
        nav.onclick = () => this.switchTo(ws.id);
        navList.appendChild(nav);
      }
    });
  },

  _save() {
    if (this.activeId) {
      this._saveCurrent();
      const ws = this.getActive();
      syncPipelineToServer(ws);
    }
    localStorage.setItem('mil-workspaces', JSON.stringify({ workspaces: this.workspaces, activeId: this.activeId, counter: this.counter }));
  },

  _load() {
    try {
      const data = JSON.parse(localStorage.getItem('mil-workspaces') || '{}');
      if (data.workspaces?.length) {
        this.workspaces = data.workspaces.map(migrateWorkspace);
        this.activeId = data.activeId;
        this.counter = data.counter || this.workspaces.length;
      }
    } catch (e) {}
  }
};

function syncPipelineDetailTab() { /* 流水线已常驻右侧栏，无需详情 Tab */ }

function getRunWorkspaceId() {
  return activeRunWorkspaceId || pendingStopWorkspaceId || WorkspaceManager.activeId;
}

function persistStageStatus(agent, text) {
  const wsId = getRunWorkspaceId();
  if (!wsId) return;
  const stage = agentToStage(agent);
  WorkspaceManager.updatePipelineFor(wsId, (p) => {
    const st = { text: '待命', dotClass: 'state-idle', active: false, color: 'var(--text-muted)' };
    if (text.includes('完成')) { st.text = '已完成'; st.dotClass = 'state-done'; st.color = 'var(--accent-green)'; }
    else if (text.includes('失败')) { st.text = '失败'; st.dotClass = 'state-error'; st.color = 'var(--accent-red)'; }
    else if (text.includes('执行')) { st.text = '执行中'; st.dotClass = 'state-running'; st.color = 'var(--accent-amber)'; st.active = true; }
    p.stages[stage] = st;
    p.activeStage = st.active ? stage : p.activeStage;
    p.progress = countDoneStages(p);
  });
}

function persistAgentStatus(name, status) {
  const wsId = getRunWorkspaceId();
  if (!wsId) return;
  WorkspaceManager.updatePipelineFor(wsId, (p) => { p.agentStatuses[name] = status; });
}

const COMMANDS = [
  { id: 'run-agent', icon: '▶', label: '执行当前智能体', shortcut: 'Enter', action: () => runAgent() },
  { id: 'launch-system', icon: '⏵', label: '启动生成的系统', action: () => launchGeneratedSystem() },
  { id: 'run-pipeline', icon: '⬡', label: '执行全流程', action: () => runPipeline() },
  { id: 'panel-outline', icon: '◫', label: '打开输出大纲', action: () => openPanel('outline') },
  { id: 'panel-knowledge', icon: '◈', label: '打开领域知识', action: () => openPanel('knowledge') },
  { id: 'panel-log', icon: '▤', label: '打开执行日志', action: () => openPanel('log') },
  { id: 'new-workspace', icon: '+', label: '新建工作区', action: () => createWorkspaceWithPrompt() },
  { id: 'open-project', icon: '◧', label: '打开已有项目', action: () => openProjectWithPrompt() },
  { id: 'toggle-sidebar', icon: '☰', label: '切换侧栏', shortcut: 'Ctrl+B', action: () => toggleSidebar() },
  { id: 'connect', icon: '⟳', label: '重连 WebSocket', action: () => connectWS() },
  { id: 'tab-output', icon: '◧', label: '切换到输出结果', action: () => switchToMainTab('output') },
  { id: 'tab-chat', icon: '💬', label: '切换到自由对话', action: () => switchToMainTab('chat') },
];

let _cmdSelected = 0;

function initCommandPalette() {
  document.getElementById('cmd-trigger')?.addEventListener('click', openCommandPalette);
  const overlay = document.getElementById('command-palette');
  const input = document.getElementById('command-input');
  overlay?.addEventListener('click', (e) => { if (e.target === overlay) closeCommandPalette(); });
  input?.addEventListener('input', () => renderCommandList(input.value));
  input?.addEventListener('keydown', (e) => {
    const items = overlay.querySelectorAll('.command-item');
    if (e.key === 'ArrowDown') { e.preventDefault(); _cmdSelected = Math.min(_cmdSelected + 1, items.length - 1); highlightCommand(items); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); _cmdSelected = Math.max(_cmdSelected - 1, 0); highlightCommand(items); }
    else if (e.key === 'Enter') { e.preventDefault(); items[_cmdSelected]?.click(); }
    else if (e.key === 'Escape') closeCommandPalette();
  });
}

function openCommandPalette() {
  const overlay = document.getElementById('command-palette');
  const input = document.getElementById('command-input');
  if (!overlay) return;
  overlay.classList.add('open');
  overlay.setAttribute('aria-hidden', 'false');
  input.value = '';
  _cmdSelected = 0;
  renderCommandList('');
  setTimeout(() => input.focus(), 50);
}

function closeCommandPalette() {
  const overlay = document.getElementById('command-palette');
  overlay?.classList.remove('open');
  overlay?.setAttribute('aria-hidden', 'true');
}

function renderCommandList(query) {
  const list = document.getElementById('command-list');
  if (!list) return;
  const q = query.toLowerCase();
  const filtered = COMMANDS.filter(c => !q || c.label.toLowerCase().includes(q));
  _cmdSelected = 0;
  list.innerHTML = filtered.map((c, i) =>
    '<div class="command-item' + (i === 0 ? ' selected' : '') + '" data-idx="' + i + '">' +
    '<span class="command-item-icon">' + c.icon + '</span>' +
    '<span class="command-item-text">' + escapeHtml(c.label) + '</span>' +
    (c.shortcut ? '<span class="command-item-shortcut">' + c.shortcut + '</span>' : '') +
    '</div>'
  ).join('');
  list.querySelectorAll('.command-item').forEach((el, i) => {
    el.addEventListener('click', () => { closeCommandPalette(); filtered[i].action(); });
    el.addEventListener('mouseenter', () => { _cmdSelected = i; highlightCommand(list.querySelectorAll('.command-item')); });
  });
}

function highlightCommand(items) {
  items.forEach((el, i) => el.classList.toggle('selected', i === _cmdSelected));
  items[_cmdSelected]?.scrollIntoView({ block: 'nearest' });
}

function initActivityBar() {
  document.querySelectorAll('.activity-item[data-activity]').forEach(btn => {
    btn.addEventListener('click', () => {
      const view = btn.dataset.activity;
      document.querySelectorAll('.activity-item').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.querySelectorAll('.sidebar-view').forEach(v => v.classList.remove('active'));
      const target = document.querySelector('.sidebar-view[data-sidebar="' + view + '"]');
      if (target) target.classList.add('active');
      if (view !== 'settings') setSidebarCollapsed(false);
      if (typeof FileWorkspace !== 'undefined') {
        FileWorkspace.switchActivity(view === 'explorer' ? 'explorer' : 'workspace');
      }
    });
  });
}

function initSplashScreen() {
  const splash = document.getElementById('splash-screen');
  if (!splash) return;
  const duration = 1800 + Math.random() * 700;
  requestAnimationFrame(() => {
    setTimeout(() => {
      splash.classList.add('fade-out');
      splash.setAttribute('aria-hidden', 'true');
      const remove = () => splash.remove();
      splash.addEventListener('transitionend', remove, { once: true });
      setTimeout(remove, 900);
    }, duration);
  });
}

function initAppShell() {
  DrawerManager.init();
  const mainRow = document.getElementById('main-row');
  if (mainRow) mainRow.classList.add('has-right-sidebar');
  const sidebar = document.getElementById('right-sidebar');
  if (sidebar) sidebar.classList.add('open');
  WorkspaceManager.init();
  initProjectSelector();
  initCommandPalette();
  initActivityBar();
  if (typeof FileWorkspace !== 'undefined') FileWorkspace.init();
  initSplashScreen();
  initSidebarResize();
  initRightSidebarResize();
  if (WorkspaceManager.activeId) WorkspaceManager.switchTo(WorkspaceManager.activeId);
  document.getElementById('setting-sidebar-width')?.addEventListener('input', (e) => {
    document.documentElement.style.setProperty('--sidebar-w', e.target.value + 'px');
    localStorage.setItem('mil-sidebar-width', e.target.value);
  });
  document.getElementById('setting-right-sidebar-width')?.addEventListener('input', (e) => {
    document.documentElement.style.setProperty('--right-sidebar-w', e.target.value + 'px');
    localStorage.setItem('mil-right-sidebar-width', e.target.value);
  });
  const savedWidth = localStorage.getItem('mil-sidebar-width');
  if (savedWidth) {
    document.documentElement.style.setProperty('--sidebar-w', savedWidth + 'px');
    const slider = document.getElementById('setting-sidebar-width');
    if (slider) slider.value = savedWidth;
  }
  const savedRightWidth = localStorage.getItem('mil-right-sidebar-width');
  if (savedRightWidth) {
    document.documentElement.style.setProperty('--right-sidebar-w', savedRightWidth + 'px');
    const rslider = document.getElementById('setting-right-sidebar-width');
    if (rslider) rslider.value = savedRightWidth;
  } else {
    document.documentElement.style.setProperty('--right-sidebar-w', '280px');
  }
}

function initSidebarResize() {
  const handle = document.getElementById('sidebar-resize');
  if (!handle) return;
  let startX, startW;
  handle.addEventListener('mousedown', (e) => {
    e.preventDefault();
    startX = e.clientX;
    startW = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--sidebar-w')) || 260;
    const onMove = (ev) => {
      const w = Math.max(200, Math.min(400, startW + ev.clientX - startX));
      document.documentElement.style.setProperty('--sidebar-w', w + 'px');
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      const w = getComputedStyle(document.documentElement).getPropertyValue('--sidebar-w');
      localStorage.setItem('mil-sidebar-width', parseInt(w));
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  });
}

function initRightSidebarResize() {
  const handle = document.getElementById('right-sidebar-resize');
  if (!handle) return;
  let startX, startW;
  handle.addEventListener('mousedown', (e) => {
    e.preventDefault();
    startX = e.clientX;
    startW = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--right-sidebar-w')) || 280;
    const onMove = (ev) => {
      const w = Math.max(260, Math.min(480, startW + startX - ev.clientX));
      document.documentElement.style.setProperty('--right-sidebar-w', w + 'px');
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      const w = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--right-sidebar-w'));
      localStorage.setItem('mil-right-sidebar-width', w);
      const slider = document.getElementById('setting-right-sidebar-width');
      if (slider) slider.value = w;
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  });
}

function resetUILayout() {
  localStorage.removeItem('mil-drawer');
  localStorage.removeItem('mil-right-sidebar');
  localStorage.removeItem('mil-panel-state');
  localStorage.removeItem('mil-sidebar-collapsed');
  localStorage.removeItem('mil-sidebar-width');
  localStorage.removeItem('mil-right-sidebar-width');
  location.reload();
}

function openPanel(name) { DrawerManager.open(name); }
function openDrawer(name) { DrawerManager.open(name); }
function closeDrawer() { DrawerManager.close(); }

function updateStatusBar() {
  const gProgress = document.getElementById('global-progress');
  if (gProgress) gProgress.setAttribute('aria-hidden', isRunning ? 'false' : 'true');

  const wsDot = document.getElementById('status-ws-dot');
  const wsLabel = document.getElementById('status-ws-label');
  if (wsDot && wsLabel) {
    if (_wsConnectionState === 'connected') {
      wsDot.className = 'sys-dot online';
      wsLabel.textContent = '已连接';
    } else if (_wsConnectionState === 'connecting') {
      wsDot.className = 'sys-dot offline';
      wsLabel.textContent = '连接中';
    } else {
      wsDot.className = 'sys-dot offline';
      wsLabel.textContent = '未连接';
    }
  }

  const agentNameEl = document.getElementById('status-agent-name');
  if (agentNameEl) {
    const agent = getCurrentAgent();
    agentNameEl.textContent = AGENT_NAMES[agent] || agent || '—';
  }

  const projectNameEl = document.getElementById('status-project-name');
  if (projectNameEl) {
    const slug = getActiveProjectSlug();
    const name = getActiveProjectName();
    projectNameEl.textContent = slug ? name : '—';
    projectNameEl.title = slug ? (getActiveProjectPath() || ('projects/' + slug)) : '';
  }
}

function formatDisplayVersion(version) {
  const parts = String(version || '2.2.0').split('.');
  return 'v' + parts.slice(0, 2).join('.');
}

async function initAppVersion() {
  const statusEl = document.getElementById('status-version');
  const titleEl = document.querySelector('.title-ver');
  const fallback = formatDisplayVersion('2.2.0');
  const apply = (ver) => {
    if (statusEl) statusEl.textContent = ver;
    if (titleEl) titleEl.textContent = ver;
  };
  try {
    const resp = await fetch('/api/health');
    const data = await resp.json();
    if (data.version) apply(formatDisplayVersion(data.version));
    else apply(fallback);
  } catch (_) {
    apply(fallback);
  }
}

function setGlobalProgress(pct) {
  const fill = document.getElementById('global-progress-fill');
  if (fill) fill.style.width = pct + '%';
}

// ─── UI 布局：侧栏折叠 / 面板 / Toast ────────────────
let _openDrawer = null;

function initUILayout() {
  const sidebarToggle = document.getElementById('sidebar-toggle');

  const savedCollapsed = localStorage.getItem('mil-sidebar-collapsed') === '1';
  if (savedCollapsed || window.innerWidth < 1024) setSidebarCollapsed(true);

  sidebarToggle?.addEventListener('click', () => toggleSidebar());

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (document.querySelector('.lightbox-overlay')) return;
      if (document.getElementById('command-palette')?.classList.contains('open')) { closeCommandPalette(); return; }
      if (DrawerManager.activeDrawer) { DrawerManager.close(); return; }
    }
  });

  window.addEventListener('resize', () => {
    if (window.innerWidth < 768 && !document.body.classList.contains('sidebar-collapsed')) {
      setSidebarCollapsed(true);
    }
  });

  ['main-input', 'detail-select', 'chat-input'].forEach(id => {
    const el = document.getElementById(id);
    el?.addEventListener('change', () => { WorkspaceManager._save(); updateStatusBar(); });
    el?.addEventListener('input', () => WorkspaceManager._save());
  });
}

function setSidebarCollapsed(collapsed) {
  document.body.classList.toggle('sidebar-collapsed', collapsed);
  localStorage.setItem('mil-sidebar-collapsed', collapsed ? '1' : '0');
}

function toggleSidebar(forceCollapse) {
  if (forceCollapse === false) { setSidebarCollapsed(false); return; }
  if (forceCollapse === true) { setSidebarCollapsed(true); return; }
  setSidebarCollapsed(!document.body.classList.contains('sidebar-collapsed'));
}

function closeAllDrawers(clearActive = true) {
  DrawerManager.closeAll();
  _openDrawer = null;
}

function switchToMainTab(tabName) {
  document.querySelectorAll('.main-tabs .tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
  const tab = document.querySelector('.main-tabs .tab[data-tab="' + tabName + '"]');
  const panel = document.getElementById('tab-' + tabName);
  if (tab) tab.classList.add('active');
  if (panel) panel.classList.add('active');
  WorkspaceManager._save();
}

function showToast(msg, type = 'info', duration = 3200) {
  const stack = document.getElementById('toast-stack');
  if (!stack) return;
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateX(20px)'; el.style.transition = '0.3s'; setTimeout(() => el.remove(), 300); }, duration);
}

// ─── 断线恢复：拉取 last-run 并补发 UI ─────────────────
function _resultSyncKey(data) {
  if (!data) return '';
  if (data.type === 'pipeline_complete') {
    const last = (data.results || []).slice(-1)[0];
    return 'pipeline:' + (last?.task_id || data.completed_at || '');
  }
  if (data.type === 'pipeline_error') {
    return 'pipeline_error:' + (data.completed_at || data.error || '');
  }
  return 'agent:' + (data.task_id || data.completed_at || (data.agent + ':' + data.status));
}

async function syncLastResult() {
  const wsTab = WorkspaceManager.getActive();
  const slug = wsTab?.projectSlug;
  if (!slug) return;
  try {
    const resp = await fetch('/api/projects/' + encodeURIComponent(slug) + '/last-run');
    if (!resp.ok) return;
    processLastRunData(await resp.json());
  } catch (e) {
    console.warn('syncLastResult failed:', e);
  }
}

function processLastRunData(data) {
  if (!data) return;
  const running = data.running_task;
  if (running && running.status === 'running' && (_disconnectDuringRun || isRunning)) {
    addLog(`[后台] ${running.agent} 仍在执行（${running.started_at || '进行中'}）`, 'info');
    if (!isRunning) {
      isRunning = true;
      activeRunWorkspaceId = WorkspaceManager.activeId;
      toggleRunButtons(true);
      const agent = String(running.agent || '').replace('_refine', '');
      if (agent) setAgentStatus(agent, 'running');
    }
  }
  const last = data.last_result;
  if (!last) return;
  const key = _resultSyncKey(last);
  if (!key || key === _lastAppliedResultKey) return;
  const shouldRecover = _disconnectDuringRun || isRunning
    || !!document.querySelector('#output-container .loading-indicator');
  if (!shouldRecover) return;
  applyRecoveredResult(last, key);
}

function applyRecoveredResult(result, key) {
  _lastAppliedResultKey = key || _resultSyncKey(result);
  _disconnectDuringRun = false;
  addLog('已从持久化结果恢复任务输出（断线重连）', 'success');
  showToast('已同步后台完成的结果', 'success');
  if (result.type === 'pipeline_complete') {
    handleMessage({ ...result, type: 'pipeline_complete' });
  } else if (result.type === 'pipeline_error') {
    handleMessage({ ...result, type: 'pipeline_error' });
  } else {
    handleMessage({ ...result, type: 'agent_result', recovered: true });
  }
}

// ─── WebSocket（指数退避重连）─────────────────────────
function connectWS() {
  if (ws && ws.readyState === WebSocket.OPEN) ws.close();
  setWSStatus('connecting');
  try {
    ws = new WebSocket(WS_URL);
    ws.onopen = () => {
      reconnectAttempt = 0;
      setWSStatus('connected');
      addLog('已连接到后端服务', 'success');
      const slug = WorkspaceManager.getActive()?.projectSlug || '';
      ws.send(JSON.stringify({ command: 'get_state', project_slug: slug }));
      syncLastResult();
      if (typeof ToolRegistry !== 'undefined') ToolRegistry.refreshMetrics();
    };
    ws.onmessage = (e) => {
      try {
        const data = JSON.parse(e.data);
        handleMessage(data);
      } catch (err) {
        console.error('消息处理错误:', err);
        addLog('消息处理错误: ' + err.message, 'error');
      }
    };
    ws.onclose = () => {
      setWSStatus('disconnected');
      if (isRunning) {
        _disconnectDuringRun = true;
        showToast('连接中断，后台仍在执行，重连后将同步结果', 'info');
        addLog('连接中断，后台任务继续执行；重连后将自动同步结果', 'system');
      }
      const delay = Math.min(1000 * Math.pow(2, reconnectAttempt), 30000);
      reconnectAttempt++;
      addLog(`连接断开，${delay/1000}s 后重连 (第${reconnectAttempt}次)`, 'system');
      setTimeout(connectWS, delay);
    };
    ws.onerror = () => {};
  } catch (err) {
    setWSStatus('disconnected');
    setTimeout(connectWS, 5000);
  }
}

function setWSStatus(state) {
  _wsConnectionState = state;
  if (typeof ToolRegistry !== 'undefined') ToolRegistry.setConnectionState(state);
  updateStatusBar();
}

function getStatePayload() {
  const slug = WorkspaceManager.getActive()?.projectSlug || '';
  return { command: 'get_state', project_slug: slug };
}

function wsSend(data, opts = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(data));
  } else if (!opts.silent) {
    if (data.command === 'ping') return;
    if (isRunning && _disconnectDuringRun) {
      addLog('WebSocket 重连中，后台任务不受影响', 'system');
      return;
    }
    addLog('WebSocket 未连接，请确保后端服务已启动', 'error');
    finishRun({ reason: 'error' });
  }
}

// ─── 消息处理 ────────────────────────────────────────
function handleMessage(msg) {
  switch (msg.type) {
    case 'connected':
      addLog(`已连接 | 智能体: ${msg.agents.map(a=>a.name).join(', ')}`, 'info');
      updateAgentPanel(msg.agents);
      updateKnowledgeList(msg.knowledge_keys);
      break;

    case 'agent_started':
      if (stopTimeoutTimer) { clearTimeout(stopTimeoutTimer); stopTimeoutTimer = null; }
      isRunning = true;
      runStartTime = Date.now();
      if (getRunWorkspaceId() === WorkspaceManager.activeId) {
        const stage = agentToStage(msg.agent);
        setCurrentStage(stage, false);
        setAgentStatus(msg.agent, 'running');
        setStageStatus(msg.agent, '⏳ 执行中...');
        toggleRunButtons(true);
        initStreamBlock(msg.agent);
      } else {
        persistAgentStatus(msg.agent, 'running');
        persistStageStatus(msg.agent, '⏳ 执行中...');
      }
      addLog(`[${msg.agent}] 开始执行`, 'info');
      clearInterval(runTimer);
      runTimer = setInterval(() => {
        if (getRunWorkspaceId() === WorkspaceManager.activeId) {
          const sec = Math.floor((Date.now() - runStartTime) / 1000);
          setStatusText(`⏳ 执行中... ${sec}s`);
        }
      }, 1000);
      break;

    case 'agent_stream':
      // 流式增量：追加文本到当前输出块
      appendStreamChunk(msg.agent, msg.chunk);
      break;

    case 'agent_result':
      if (msg.task_id) _lastAppliedResultKey = 'agent:' + msg.task_id;
      _disconnectDuringRun = false;
      const elapsed = Math.floor((Date.now() - runStartTime) / 1000);
      const isDone = msg.status === 'done';
      const isCancelled = msg.status === 'cancelled';
      const resultWsId = getRunWorkspaceId();
      const onActiveWs = resultWsId === WorkspaceManager.activeId;
      if (onActiveWs) {
        setAgentStatus(msg.agent, isDone ? 'done' : (isCancelled ? 'done' : 'error'));
        setStageStatus(msg.agent, isDone ? '✅ 完成' : (isCancelled ? '⏹ 已停止' : '❌ 失败'));
      } else {
        persistAgentStatus(msg.agent, isDone ? 'done' : (isCancelled ? 'done' : 'error'));
        persistStageStatus(msg.agent, isDone ? '✅ 完成' : (isCancelled ? '⏹ 已停止' : '❌ 失败'));
      }
      finishRun({
        reason: isCancelled ? 'cancelled' : (isDone ? 'done' : 'error'),
        statusText: onActiveWs
          ? (isDone ? `✅ 完成 (${elapsed}s)` : (isCancelled ? `⏹ 已停止 (${elapsed}s)` : '❌ 失败'))
          : null,
      });
      if (msg.refine) msg.agent = msg.agent + ' (微调)';
      const hasStreamBlock = onActiveWs && _streamBlock && _streamAgent === msg.agent.replace(' (微调)', '');
      if (hasStreamBlock) {
        finalizeStreamBlock(msg);
      } else if (onActiveWs) {
        showResult(msg);
      } else if (resultWsId) {
        WorkspaceManager.updatePipelineFor(resultWsId, (p) => {
          p.statusText = isDone ? `✅ 完成 (${elapsed}s)` : '❌ 失败';
        });
      }
      addLog(`[${msg.agent}] ${msg.status}${msg.refine ? ' (微调)' : ''}${msg.recovered ? ' (已恢复)' : ''} (${elapsed}s)`, msg.status === 'done' ? 'success' : (msg.status === 'cancelled' ? 'info' : 'error'));
      if (msg.errors && msg.errors.length > 0) {
        msg.errors.forEach(e => addLog(`  错误: ${e}`, 'error'));
      }
      if (onActiveWs) WorkspaceManager._saveCurrent();
      if (isDone) refreshHistory();
      break;

    case 'chat_typing':
      addChatMessage('assistant', '⏳ 助手分析中...', true);
      break;

    case 'chat_reply':
      updateLastChatMessage(msg.content);
      break;

    case 'knowledge_injected':
      addLog(`知识已注入: ${msg.key}`, 'success');
      wsSend(getStatePayload());
      break;

    case 'state':
      updateAgentPanel(Object.entries(msg.agents).map(([k,v])=>({name:k,...v})));
      updateKnowledgeList(msg.knowledge_keys);
      if (msg.history) {
        renderHistory(msg.history);
      }
      if (msg.last_run) processLastRunData(msg.last_run);
      break;

    case 'history_saved':
      if (msg.error) {
        addLog('❌ 保存失败: ' + msg.error, 'error');
      } else {
        addLog('💾 已保存到历史记录', 'success');
        if (msg.history) renderHistory(msg.history);
      }
      break;

    case 'cancelled':
      addLog('⏹ 执行已取消', 'info');
      finishRun({ reason: 'cancelled', statusText: '⏹ 已停止' });
      break;

    case 'pipeline_started':
      if (stopTimeoutTimer) { clearTimeout(stopTimeoutTimer); stopTimeoutTimer = null; }
      isRunning = true;
      addLog(`🚀 流水线启动: ${msg.project}`, 'stage');
      if (getRunWorkspaceId() === WorkspaceManager.activeId) {
        resetPipeline();
        toggleRunButtons(true);
      } else {
        WorkspaceManager.updatePipelineFor(getRunWorkspaceId(), (p) => {
          p.progress = 0;
          p.projectName = msg.project || p.projectName;
          ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
            p.stages[s] = { text: '待命', dotClass: 'state-idle', active: false, color: 'var(--text-muted)' };
          });
        });
      }
      break;

    case 'orchestrator_event':
      handleOrchestratorEvent(msg);
      break;

    case 'pipeline_complete':
      if (msg.results?.length) {
        const last = msg.results[msg.results.length - 1];
        if (last?.task_id) _lastAppliedResultKey = 'pipeline:' + last.task_id;
      }
      _disconnectDuringRun = false;
      const completeWsId = getRunWorkspaceId();
      const onActiveComplete = completeWsId === WorkspaceManager.activeId;
      addLog('✅ 流水线执行完成', 'success');
      finishRun({ reason: 'done', statusText: onActiveComplete ? '✅ 流水线完成' : null });
      if (onActiveComplete) {
        const ws = WorkspaceManager.getActive();
        if (ws?.pipeline) syncPipelineProgressFromPipeline(ws.pipeline);
        if (msg.results) showPipelineResults(msg.results);
        WorkspaceManager._saveCurrent();
        updateLaunchUI(ws);
        refreshLaunchStatus();
      } else if (completeWsId) {
        WorkspaceManager.updatePipelineFor(completeWsId, (p) => {
          p.progress = countDoneStages(p);
          p.statusText = '✅ 流水线完成';
        });
      }
      break;

    case 'pipeline_error':
      addLog(`❌ 流水线错误: ${msg.error}`, 'error');
      finishRun({ reason: 'error', statusText: '❌ 流水线失败' });
      break;

    case 'error':
      addLog(`⚠ ${msg.message}`, 'error');
      break;

    case 'pong':
    case 'heartbeat':
      break;
  }
}

// ─── 运行状态指示 ────────────────────────────────────────
function finishRun(opts = {}) {
  const { reason = '', statusText = null } = opts;
  isRunning = false;
  clearInterval(runTimer);
  runTimer = null;
  if (stopTimeoutTimer) {
    clearTimeout(stopTimeoutTimer);
    stopTimeoutTimer = null;
  }
  const wsId = activeRunWorkspaceId;
  const onActiveWs = wsId === WorkspaceManager.activeId;
  toggleRunButtons(false);
  if (onActiveWs && statusText) {
    setStatusText(statusText);
  } else if (onActiveWs && reason === 'cancelled') {
    setStatusText('⏹ 已停止');
  }
  activeRunWorkspaceId = null;
  pendingStopWorkspaceId = null;
}

function beginStop() {
  pendingStopWorkspaceId = activeRunWorkspaceId || WorkspaceManager.activeId;
  setStatusText('⏹ 正在停止...');
  toggleRunButtons(false, true);
  if (stopTimeoutTimer) clearTimeout(stopTimeoutTimer);
  stopTimeoutTimer = setTimeout(() => {
    stopTimeoutTimer = null;
    if (isRunning) {
      finishRun({ reason: 'cancelled', statusText: '⏹ 已停止' });
      showToast('停止请求超时，已强制恢复界面', 'error');
    }
  }, 5000);
}

function toggleRunButtons(running, keepRunWorkspace) {
  const pipelineBar = document.getElementById('pipeline-bar');
  pipelineBar?.classList.toggle('is-running', running);
  const runBtn = document.getElementById('btn-run-agent');
  const stopBtn = document.getElementById('btn-stop-agent');
  if (runBtn) runBtn.hidden = !!running;
  if (stopBtn) stopBtn.hidden = !running;
  if (!running && !keepRunWorkspace) activeRunWorkspaceId = null;
  updateStatusBar();
}

function initRunButtons() {
  document.getElementById('btn-run-agent')?.addEventListener('click', () => runAgent());
  document.getElementById('btn-stop-agent')?.addEventListener('click', () => stopAgent());
}

function syncRunButtonsForActiveWorkspace() {
  const running = isRunning && activeRunWorkspaceId === WorkspaceManager.activeId;
  toggleRunButtons(running, isRunning);
}

function stopPipeline() {
  addLog('⏹ 正在停止流水线...', 'system');
  beginStop();
  wsSend({ command: 'cancel' });
}

function stopAgent() {
  addLog('⏹ 正在停止...', 'system');
  beginStop();
  wsSend({ command: 'cancel' });
}

// ─── 智能体操作 ──────────────────────────────────────
function runAgent() {
  const agent = getCurrentAgent();
  const input = document.getElementById('main-input').value.trim();
  const detail = document.getElementById('detail-select').value;
  const ws = WorkspaceManager.getActive();
  const stage = ws?.currentStage || agentToStage(agent);
  const project = getActiveProjectName();
  if (!input) { addLog('请输入任务描述', 'error'); return; }
  activeRunWorkspaceId = WorkspaceManager.activeId;
  WorkspaceManager._saveCurrent();
  const container = document.getElementById('output-container');
  container.innerHTML = '<div class="loading-indicator">⏳ 智能体执行中...</div>';
  ensureProjectForWorkspace(ws).then(projectSlug => {
    wsSend({
      command: 'run_agent', agent, input, detail,
      project_name: project, project_slug: projectSlug, stage,
    });
  });
}

function runPipeline() {
  const project = getActiveProjectName();
  const input = document.getElementById('main-input').value.trim();
  if (!input) { addLog('请输入项目需求', 'error'); return; }
  syncWorkspaceProjectName(project, false);
  activeRunWorkspaceId = WorkspaceManager.activeId;
  resetPipeline();
  WorkspaceManager.updatePipelineFor(activeRunWorkspaceId, (p) => {
    p.projectName = project;
    p.progress = 0;
  });
  document.getElementById('output-container').innerHTML = '';
  openPanel('log');
  showToast('全流程已启动', 'info');
  const ws = WorkspaceManager.getActive();
  ensureProjectForWorkspace(ws).then(projectSlug => {
    wsSend({
      command: 'run_pipeline', project, input, project_slug: projectSlug,
    });
  });
}

function handleOrchestratorEvent(msg) {
  const wsId = getRunWorkspaceId();
  switch (msg.event_type) {
    case 'stage_start':
      addLog(`▶ ${msg.stage} 开始`, 'stage');
      if (wsId === WorkspaceManager.activeId) {
        const stage = agentToStage(msg.agent);
        setCurrentStage(stage, false);
        setStageStatus(msg.agent, '⏳ 执行中...');
        setAgentStatus(msg.agent, 'running');
      } else {
        persistStageStatus(msg.agent, '⏳ 执行中...');
        persistAgentStatus(msg.agent, 'running');
      }
      break;
    case 'stage_end':
      const stageCancelled = msg.status === 'cancelled';
      const stageDone = msg.status === 'done';
      addLog(`✓ ${msg.stage} ${stageCancelled ? '已停止' : '完成'} (${msg.status})`, stageDone ? 'success' : (stageCancelled ? 'info' : 'error'));
      const endText = stageDone ? '✅ 完成' : (stageCancelled ? '⏹ 已停止' : '❌ 失败');
      if (wsId === WorkspaceManager.activeId) {
        setStageStatus(msg.agent, endText);
        setAgentStatus(msg.agent, stageDone ? 'done' : (stageCancelled ? 'done' : 'error'));
      } else {
        persistStageStatus(msg.agent, endText);
        persistAgentStatus(msg.agent, stageDone ? 'done' : (stageCancelled ? 'done' : 'error'));
      }
      if (stageCancelled) finishRun({ reason: 'cancelled', statusText: '⏹ 已停止' });
      if (msg.data && msg.data.output && wsId === WorkspaceManager.activeId) showStageResult(msg.stage, msg.data.output);
      break;
    case 'agent_status':
      if (wsId === WorkspaceManager.activeId) setAgentStatus(msg.agent, msg.status);
      else persistAgentStatus(msg.agent, msg.status);
      break;
    case 'pytest_result':
      handlePytestResult(msg);
      break;
  }
}

function handlePytestResult(msg) {
  const data = msg.data || {};
  if (data.skipped) {
    addLog('pytest 跳过: ' + (data.reason || '无测试文件'), 'info');
    showToast('pytest 跳过: ' + (data.reason || ''), 'info');
    return;
  }
  const passed = data.passed;
  const summary = passed ? 'pytest 通过' : ('pytest 失败 (code ' + (data.returncode ?? '?') + ')');
  addLog(summary + (data.log_path ? ' → ' + data.log_path : ''), passed ? 'success' : 'error');
  showToast(summary, passed ? 'success' : 'error');
  if (data.output) addLog(data.output.slice(-800), passed ? 'info' : 'error');
}

function showStageResult(stage, output) {
  const container = document.getElementById('output-container');
  const block = document.createElement('div');
  block.className = 'result-block';
  const stageAgentMap = {
    '需求分析': 'requirements', '系统设计': 'design',
    '代码开发': 'coding', '系统测试': 'testing', '部署交付': 'integration'
  };
  const agent = stageAgentMap[stage] || '';
  block.innerHTML = `
    <div class="result-header">
      <span>${stage}</span>
      <span style="color:var(--accent-green)">完成</span>
      ${agent ? `<button class="btn-refine" title="对此结果进行微调">微调</button>` : ''}
    </div>
    <div class="result-body">${renderMarkdown(output)}</div>
  `;
  block._refine_original_output = output;
  block._refine_agent = agent;
  container.appendChild(block);
  if (agent) block.querySelector('.btn-refine')?.addEventListener('click', () => openRefineModal(block));
  updateOutline(output);
}

function showPipelineResults(results) {
  if (!results || !results.length) return;
  const container = document.getElementById('output-container');
  results.forEach(r => {
    const block = document.createElement('div');
    block.className = 'result-block';
    block.innerHTML = `
      <div class="result-header">
        <span>${r.agent}</span>
        <span style="color:${r.status==='done'?'var(--accent-green)':'var(--accent-red)'}">${r.status}</span>
        <span style="color:var(--text-muted);font-size:11px">${r.duration_ms}ms</span>
        <button class="btn-refine" title="对此结果进行微调">✎ 微调</button>
      </div>
      <div class="result-body">${renderMarkdown(r.output || '')}</div>
    `;
    block._refine_original_output = r.output;
    block._refine_agent = r.agent;
    container.appendChild(block);
    block.querySelector('.btn-refine')?.addEventListener('click', () => openRefineModal(block));
  });
  const last = results[results.length - 1];
  if (last && last.output) updateOutline(last.output);
}

let pipelineProgress = 0;

function updateProgress(n) {
  updatePipelineProgressDisplay(n);
  const ws = WorkspaceManager.getActive();
  if (ws?.pipeline) ws.pipeline.progress = n;
}

function resetPipeline() {
  pipelineProgress = 0;
  updatePipelineProgressDisplay(0);
  ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
    const el = document.getElementById(`status-${s}`);
    if (el) { el.textContent = '待命'; el.style.color = 'var(--text-muted)'; }
    applyStageSignalState(s, 'state-idle');
  });
  document.querySelectorAll('#pipeline-stages .stage-item').forEach(s => s.classList.remove('active'));
  const wsId = getRunWorkspaceId() || WorkspaceManager.activeId;
  if (wsId) WorkspaceManager.updatePipelineFor(wsId, (p) => {
    p.progress = 0;
    p.activeStage = null;
    ['requirements', 'design', 'coding', 'testing', 'deploy'].forEach(s => {
      p.stages[s] = { text: '待命', dotClass: 'state-idle', active: false, color: 'var(--text-muted)' };
    });
    Object.keys(p.agentStatuses).forEach(k => { p.agentStatuses[k] = 'idle'; });
  });
}

// ─── 对话 ────────────────────────────────────────────
function initKeyboard() {
  document.getElementById('chat-input').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    if (e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    sendChat();
  });
  document.getElementById('main-input').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    if (e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    runAgent();
  });
  document.getElementById('rag-search-input')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') ragSearch();
  });
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.key === 'k') { e.preventDefault(); openCommandPalette(); }
    if (e.ctrlKey && e.key === 'b') { e.preventDefault(); toggleSidebar(); }
  });
}

function sendChat() {
  const input = document.getElementById('chat-input');
  const content = input.value.trim();
  if (!content) return;
  addChatMessage('user', content);
  wsSend({ command: 'chat', content });
  input.value = '';
}

function addChatMessage(role, content, isPending = false) {
  const container = document.getElementById('chat-messages');
  const div = document.createElement('div');
  div.className = `chat-msg ${role}${isPending ? ' pending' : ''}`;
  div.textContent = content;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function updateLastChatMessage(content) {
  const msgs = document.querySelectorAll('#chat-messages .chat-msg.assistant');
  const last = msgs[msgs.length - 1];
  if (last) {
    last.innerHTML = renderMarkdown(content);
    last.scrollIntoView();
  }
}

// ─── 流式输出 ────────────────────────────────────────
let _streamBlock = null;  // 当前流式输出块 DOM 元素
let _streamBuffer = '';   // 累积的原始文本
let _streamAgent = '';    // 当前流式的智能体

function initStreamBlock(agent) {
  const container = document.getElementById('output-container');
  const loading = container.querySelector('.loading-indicator');
  if (loading) loading.remove();
  const empty = container.querySelector('.empty-state');
  if (empty) empty.remove();
  // 重置大纲、隐藏快捷操作
  const outlineList = document.getElementById('outline-list');
  if (outlineList) outlineList.innerHTML = '<div class="outline-empty">⏳ 正在生成...</div>';
  const actions = document.getElementById('outline-actions');
  if (actions) actions.style.display = 'none';

  _streamBlock = document.createElement('div');
  _streamBlock.className = 'result-block stream-block';
  _streamBlock.innerHTML = `
    <div class="result-header">
      <span>${agent}</span>
      <span class="stream-status">⏳ 生成中...</span>
    </div>
    <div class="result-body stream-body"></div>
  `;
  container.appendChild(_streamBlock);
  _streamBuffer = '';
  _streamAgent = agent;
  _streamBlock.scrollIntoView({ behavior: 'smooth' });
}

function appendStreamChunk(agent, chunk) {
  if (!_streamBlock || _streamAgent !== agent) {
    initStreamBlock(agent);
  }
  _streamBuffer += chunk;
  const body = _streamBlock.querySelector('.stream-body');
  if (body) {
    // 检测用户是否在底部（容忍 50px 误差），仅在底部时自动跟随
    const container = document.getElementById('output-container');
    const atBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 50;
    body.innerHTML = renderMarkdown(_streamBuffer);
    if (atBottom) {
      _streamBlock.scrollIntoView({ behavior: 'auto', block: 'end' });
    }
  }
}

function finalizeStreamBlock(msg) {
  if (_streamBlock) {
    // 用最终完整输出替换流式内容，确保 PlantUML 等正确渲染
    _streamBlock.querySelector('.stream-body').innerHTML = renderMarkdown(msg.output);
    _streamBlock.querySelector('.stream-status').textContent =
      msg.status === 'done' ? '✅ 完成' : (msg.status === 'cancelled' ? '⏹ 已停止' : '❌ 失败');
    _streamBlock._refine_original_output = msg.output;
    _streamBlock._refine_agent = msg.agent;
    // 添加微调按钮（快照 _streamBlock，避免闭包引用被置 null）
    const header = _streamBlock.querySelector('.result-header');
    const blockRef = _streamBlock;
    const btn = document.createElement('button');
    btn.className = 'btn-refine';
    btn.title = '对此结果进行微调';
    btn.textContent = '✎ 微调';
    btn.addEventListener('click', () => openRefineModal(blockRef));
    header.appendChild(btn);
    // 如果 refine，更新标题
    if (msg.refine) {
      header.querySelector('span').textContent = msg.agent + ' (微调)';
    }
    _streamBlock = null;
    _streamBuffer = '';
    _streamAgent = '';
    updateOutline(msg.output);
  }
}

// ─── 结果显示（增量追加）─────────────────────────────
function showResult(msg) {
  const container = document.getElementById('output-container');
  const loading = container.querySelector('.loading-indicator');
  if (loading) loading.remove();
  const empty = container.querySelector('.empty-state');
  if (empty) empty.remove();

  const block = document.createElement('div');
  block.className = 'result-block';
  const agentNames = STAGE_LABELS;
  const statusColor = msg.status === 'done' ? 'var(--green)' : 'var(--red)';
  const statusText = msg.status === 'done' ? '完成' : '失败';

  block.innerHTML = `
    <div class="result-header">
      <span>${agentNames[msg.agent] || msg.agent}</span>
      <span style="color:${statusColor}">${statusText} · ${msg.status}</span>
      <span style="color:var(--text3);font-size:11px">${msg.duration_ms}ms</span>
      ${msg.artifacts && Object.keys(msg.artifacts).length > 0
        ? `<span style="color:var(--text3);font-size:11px">提取: ${Object.keys(msg.artifacts).join(', ')}</span>`
        : ''}
      <button class="btn-refine" data-agent="${msg.agent}" title="对此结果进行微调">✎ 微调</button>
    </div>
    <div class="result-body">${renderMarkdown(msg.output)}</div>
    ${msg.artifacts ? renderArtifacts(msg.artifacts) : ''}
  `;
  block._refine_original_output = msg.output;
  block._refine_agent = msg.agent;
  container.appendChild(block);
  block.querySelector('.btn-refine').addEventListener('click', () => openRefineModal(block));
  block.scrollIntoView({ behavior: 'smooth' });
  updateOutline(msg.output);
}

function renderArtifacts(artifacts) {
  if (!artifacts || Object.keys(artifacts).length === 0) return '';
  let html = '<div class="artifacts-section">';
  for (const [key, values] of Object.entries(artifacts)) {
    if (!values || values.length === 0) continue;
    html += `<div class="artifact-group"><strong>📦 ${key}:</strong>`;
    if (Array.isArray(values)) {
      html += '<ul>';
      values.forEach(v => {
        if (typeof v === 'object') {
          html += `<li>${Object.entries(v).map(([k,v])=>`<strong>${k}</strong>: ${v}`).join(' | ')}</li>`;
        } else {
          html += `<li>${v}</li>`;
        }
      });
      html += '</ul>';
    }
    html += '</div>';
  }
  html += '</div>';
  return html;
}

// ─── Markdown 渲染 ───────────────────────────────────
function renderMarkdown(text) {
  if (!text) return '';

  // 步骤1: 提取 PlantUML 块
  var plantStore = {};
  var plantId = 0;
  var html = text;
  html = html.replace(/\r\n/g, '\n').replace(/\r/g, '\n');

  html = html.replace(/```plantuml\n([\s\S]*?)```/g, function(_, code) {
    var id = 'PLANTUML_' + (plantId++);
    plantStore[id] = code.trim();
    return id;
  });
  html = html.replace(/@startuml([\s\S]*?)@enduml/g, function(_, code) {
    var id = 'PLANTUML_' + (plantId++);
    plantStore[id] = '@startuml' + code + '@enduml';
    return id;
  });

  // 步骤2: HTML 转义
  html = html.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

  // 步骤3: 占位符 → img 标签（直连本地 Java 渲染，零网络依赖）
  for (var pid in plantStore) {
    var b64 = btoa(unescape(encodeURIComponent(plantStore[pid])));
    html = html.replace(pid,
      '<div class="plantuml-diagram">' +
      '<img src="/api/plantuml/svg?q=' + encodeURIComponent(b64) + '" style="max-width:100%" onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'block\'" loading="lazy">' +
      '<pre class="plantuml-fallback" style="display:none">' + plantStore[pid].replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;') + '</pre>' +
      '</div>');
  }

  // 步骤4: 正常 Markdown 处理
  // 代码块
  html = html.replace(/```(\w*)\n([\s\S]*?)```/g,
    (_, lang, code) => `<pre><code class="lang-${lang}">${code.trim()}</code></pre>`);
  // 行内代码
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
  // 粗体/斜体
  html = html.replace(/\*\*\*(.+?)\*\*\*/g, '<strong><em>$1</em></strong>');
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
  // 标题（带 id 锚点，用于大纲跳转）
  html = html.replace(/^#### (.+)$/gm, (_, t) => `<h5 id="h-${slugify(t)}">${t}</h5>`);
  html = html.replace(/^### (.+)$/gm, (_, t) => `<h4 id="h-${slugify(t)}">${t}</h4>`);
  html = html.replace(/^## (.+)$/gm, (_, t) => `<h3 id="h-${slugify(t)}">${t}</h3>`);
  html = html.replace(/^# (.+)$/gm, (_, t) => `<h2 id="h-${slugify(t)}">${t}</h2>`);
  // 表格
  html = html.replace(/(?:^\|.+\|[\t ]*\n?)+/gm, (block) => {
    var rows = block.trim().split('\n');
    var thead = '', tbody = '';
    var pastHeader = false;
    for (var i = 0; i < rows.length; i++) {
      var cells = rows[i].split('|').filter(function(c) { return c.trim(); });
      if (cells.length === 0) continue;
      if (cells.every(function(c) { return /^[-:]+$/.test(c.trim()); })) { pastHeader = true; continue; }
      var tag = pastHeader ? 'td' : 'th';
      var tr = '<tr>' + cells.map(function(c) { return '<' + tag + '>' + c.trim() + '</' + tag + '>'; }).join('') + '</tr>';
      if (pastHeader) { tbody += tr; } else { thead += tr; }
    }
    return '<table>' + (thead ? '<thead>'+thead+'</thead>' : '') + (tbody ? '<tbody>'+tbody+'</tbody>' : '') + '</table>';
  });
  // 列表
  html = html.replace(/^(\s*)[-*] (.+)$/gm, '<li>$2</li>');
  html = html.replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>');
  // 换行
  html = html.replace(/\n\n/g, '</p><p>');
  html = html.replace(/\n/g, '<br>');
  return '<div class="md-body">' + html + '</div>';
}

// ─── 知识管理 ────────────────────────────────────────
function addKnowledge() {
  document.getElementById('knowledge-form').style.display = 'flex';
}
function cancelKnowledge() {
  document.getElementById('knowledge-form').style.display = 'none';
}
function saveKnowledge() {
  const key = document.getElementById('knowledge-key').value.trim();
  const content = document.getElementById('knowledge-content').value.trim();
  if (!key || !content) { addLog('请填写知识标识和内容', 'error'); return; }
  wsSend({ command: 'inject_knowledge', key, content });
  document.getElementById('knowledge-form').style.display = 'none';
  document.getElementById('knowledge-key').value = '';
  document.getElementById('knowledge-content').value = '';
}
function updateKnowledgeList(keys) {
  const container = document.getElementById('knowledge-list');
  if (!keys || keys.length === 0) {
    container.innerHTML = '<div class="empty-state"><div class="empty-text">暂无注入知识</div></div>';
    return;
  }
  container.innerHTML = keys.map(k =>
    `<div class="knowledge-item"><div class="k-name">📚 ${k}</div><div class="k-preview">已加载</div></div>`
  ).join('');
  updateStatusBar();
}

// ─── UI 更新 ─────────────────────────────────────────
function setAgentStatus(name, status) {
  persistAgentStatus(name, status);
}

function setStageStatus(agent, text) {
  const stage = agentToStage(agent);
  const el = document.getElementById(`status-${stage}`);
  if (el) {
    if (text.includes('完成')) { el.textContent = '已完成'; el.style.color = 'var(--accent-green)'; }
    else if (text.includes('失败')) { el.textContent = '失败'; el.style.color = 'var(--accent-red)'; }
    else if (text.includes('执行')) { el.textContent = '执行中'; el.style.color = 'var(--accent-amber)'; }
    else { el.textContent = '待命'; el.style.color = 'var(--text-muted)'; }
  }
  if (text.includes('完成')) applyStageSignalState(stage, 'state-done');
  else if (text.includes('执行')) applyStageSignalState(stage, 'state-running');
  else if (text.includes('失败')) applyStageSignalState(stage, 'state-error');
  else applyStageSignalState(stage, 'state-idle');
  persistStageStatus(agent, text);
}

// ─── 文档上传 ────────────────────────────────────────
async function uploadKnowledgeDoc(event) {
  const files = event.target.files;
  if (!files || files.length === 0) return;
  for (const file of files) {
    try {
      const formData = new FormData();
      formData.append('file', file);
      const slug = getActiveProjectSlug();
      const url = slug
        ? '/api/knowledge/upload?project_slug=' + encodeURIComponent(slug)
        : '/api/knowledge/upload';
      const resp = await fetch(url, { method: 'POST', body: formData });
      const result = await resp.json();
      if (result.ok) {
        addLog('文档已上传: ' + file.name, 'success');
        const reader = new FileReader();
        reader.onload = () => {
          wsSend({ command: 'inject_knowledge', key: file.name.replace(/\.[^.]+$/, ''), content: reader.result.substring(0, 5000) });
        };
        reader.readAsText(file);
      }
    } catch (err) {
      addLog('上传失败: ' + file.name, 'error');
    }
  }
  event.target.value = '';
  setTimeout(() => loadKnowledgeDocs(), 1000);
}

async function loadKnowledgeDocs() {
  try {
    const resp = await fetch('/api/knowledge/docs');
    const docs = await resp.json();
    const container = document.getElementById('docs-list');
    if (!container) return;
    if (!docs || docs.length === 0) { container.innerHTML = ''; return; }
    container.innerHTML = '<div style="font-family:var(--font-body);font-size:12px;color:var(--text-secondary);margin-bottom:8px">已上传文档</div>' +
      docs.map(d => '<div class="knowledge-item" style="display:flex;align-items:center;justify-content:space-between">' +
        '<div style="flex:1;min-width:0"><div class="k-name">📄 ' + d.original_name + '</div>' +
        '<div class="k-preview">' + formatFileSize(d.size) + ' · ' + d.uploaded_at + '</div></div>' +
        '<div style="display:flex;gap:4px;flex-shrink:0">' +
        '<button class="topbar-btn" onclick="viewKnowledgeDoc(\'' + d.id + '\')" style="font-size:10px;padding:2px 6px">查看</button>' +
        '<button class="topbar-btn" onclick="deleteKnowledgeDoc(\'' + d.id + '\')" style="font-size:10px;padding:2px 6px;color:var(--accent-red);border-color:var(--accent-red)">删除</button>' +
        '</div></div>').join('');
  } catch (err) { console.error(err); }
}

async function viewKnowledgeDoc(docId) {
  try {
    const resp = await fetch('/api/knowledge/docs/' + docId + '/content');
    const data = await resp.json();
    const container = document.getElementById('output-container');
    const empty = container.querySelector('.empty-state');
    if (empty) empty.remove();
    const block = document.createElement('div');
    block.className = 'result-block';
    block.innerHTML = '<div class="result-header"><span>📄 ' + data.original_name + '</span></div>' +
      '<div class="result-body">' + renderMarkdown(data.content.substring(0, 5000)) + '</div>';
    container.appendChild(block);
    switchToMainTab('output');
    block.scrollIntoView({ behavior: 'smooth' });
  } catch (err) { addLog('查看失败', 'error'); }
}

async function deleteKnowledgeDoc(docId) {
  if (!confirm('确定删除？')) return;
  try {
    await fetch('/api/knowledge/docs/' + docId, { method: 'DELETE' });
    addLog('文档已删除', 'success');
    loadKnowledgeDocs();
  } catch (err) { addLog('删除失败', 'error'); }
}

function formatFileSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

// ─── RAG 语义搜索 ────────────────────────────────────
async function ragSearch() {
  var query = document.getElementById('rag-search-input').value.trim();
  if (!query) { addLog('请输入搜索关键词', 'error'); return; }
  var resultsDiv = document.getElementById('rag-results');
  resultsDiv.style.display = 'block';
  resultsDiv.innerHTML = '<div style="color:var(--text-muted);font-size:12px;padding:8px">搜索中...</div>';
  try {
    var resp = await fetch('/api/rag/search', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({query: query, top_k: 5}) });
    var data = await resp.json();
    if (!data.results || data.results.length === 0) {
      resultsDiv.innerHTML = '<div style="color:var(--text-muted);font-size:12px;padding:8px">未找到相关内容</div>';
      return;
    }
    resultsDiv.innerHTML = '<div style="font-size:12px;color:var(--text-secondary);margin-bottom:8px">找到 ' + data.results.length + ' 条结果 (共 ' + data.stats.total_chunks + ' 条记录)</div>' +
      data.results.map(function(r, i) {
        return '<div class="knowledge-item" style="cursor:pointer;margin-bottom:6px" onclick="injectRagResult(' + i + ')">' +
          '<div class="k-name">#' + (i+1) + ' 相关度: ' + (r.score ? r.score.toFixed(2) : '0') + '</div>' +
          '<div class="k-preview">' + (r.content ? r.content.substring(0, 300) : '') + '...</div>' +
          '</div>';
      }).join('');
    // 存储结果供注入使用
    window._ragResults = data.results;
  } catch (err) {
    resultsDiv.innerHTML = '<div style="color:var(--accent-red);font-size:12px;padding:8px">搜索失败: ' + err.message + '</div>';
  }
}

function injectRagResult(index) {
  var r = window._ragResults && window._ragResults[index];
  if (!r) return;
  wsSend({ command: 'inject_knowledge', key: 'rag_result_' + (index+1), content: r.content });
  addLog('已注入搜索结果 #' + (index+1), 'success');
  document.getElementById('rag-results').style.display = 'none';
}

// ─── 视觉特效 ────────────────────────────────────────
function initDataParticles() {
  var container = document.getElementById('data-particles');
  if (!container) return;
  var chars = '01';
  for (var i = 0; i < 15; i++) {
    var span = document.createElement('span');
    span.className = 'data-particle';
    span.textContent = Array.from({length: 8}, () => chars[Math.floor(Math.random() * 2)]).join('');
    span.style.left = Math.random() * 100 + '%';
    span.style.animationDuration = (8 + Math.random() * 15) + 's';
    span.style.animationDelay = Math.random() * 10 + 's';
    container.appendChild(span);
  }
}

function setStatusText(text) {
  const ws = WorkspaceManager.getActive();
  if (ws) ws.statusText = text;
  updateStatusBar();
}

function updateAgentPanel(agents) {
  window._lastAgents = agents;
  agents.forEach((a) => {
    const item = document.querySelector(`.agent-item[data-agent="${a.name}"]`);
    if (item) {
      const dot = item.querySelector('.agent-indicator');
      if (dot) dot.className = `agent-indicator ${a.status || 'idle'}`;
    }
  });
}

// ─── Tab 切换 ────────────────────────────────────────
function initTabs() {
  document.querySelectorAll('.main-tabs .tab').forEach(tab => {
    tab.addEventListener('click', () => switchToMainTab(tab.dataset.tab));
  });
}

// ─── 日志 ────────────────────────────────────────────
function addLog(msg, type = 'system') {
  const container = document.getElementById('log-container');
  const div = document.createElement('div');
  div.className = `log-entry ${type}`;
  div.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  // 最多保留 200 条
  while (container.children.length > 200) container.firstChild.remove();
}

// ─── 设置持久化 ──────────────────────────────────────
function loadSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem('mil-dev-settings') || '{}');
    const ws = WorkspaceManager.getActive();
    if (saved.projectName && ws) {
      syncWorkspaceProjectName(saved.projectName, false);
    }
  } catch(e) {}
}

// ─── 流水线阶段点击 ──────────────────────────────────
function initPipelineStages() {
  document.querySelectorAll('#pipeline-stages .stage-item').forEach(stage => {
    stage.addEventListener('click', () => {
      setCurrentStage(stage.dataset.stage, true, true);
    });
    stage.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        setCurrentStage(stage.dataset.stage, true, true);
      }
    });
  });
}

// ─── 阶段历史（项目 → 阶段 → 日期）──────────────────
window._allHistory = [];
window._historyStageSelected = null;

function normalizeHistoryRecord(h) {
  if (!h) return null;
  const agent = h.agent || h.agent_name || '';
  const stage = h.stage || agentToStage(agent);
  const ts = h.timestamp || (h.completed_at ? ('1970-01-01 ' + h.completed_at) : '');
  const id = h.id || h.task_id || '';
  return {
    id,
    projectName: h.projectName || h.project_name || '',
    projectSlug: h.projectSlug || h.project_slug || '',
    stage,
    timestamp: ts,
    title: h.title || h.input_preview || STAGE_LABELS[stage] || agent,
    content: h.content || h.output || '',
    agent,
    status: h.status || 'done',
    task_id: id,
    agent_name: agent,
    output: h.content || h.output || '',
    completed_at: ts ? ts.split(' ').slice(1).join(' ') || ts : (h.completed_at || ''),
  };
}

function historyMatchesProject(record, projectName) {
  const ws = WorkspaceManager.getActive();
  const slug = ws?.projectSlug || '';
  if (slug && record.projectSlug === slug) return true;
  const pn = (record.projectName || '').trim();
  if (!pn) return !slug;
  return pn === projectName;
}

function historyMatchesStage(record, stage) {
  const recordStage = record.stage || agentToStage(record.agent || record.agent_name);
  return recordStage === stage;
}

/** 阶段历史仅展示智能体执行产出，排除落盘文件条目 */
function isStageAgentHistory(record) {
  if (!record) return false;
  if (record.fromArtifact) return false;
  const id = String(record.id || record.task_id || '');
  if (id.startsWith('art-')) return false;
  return true;
}

function formatHistoryDateLabel(timestamp) {
  if (!timestamp) return '未知日期';
  const datePart = timestamp.split(' ')[0];
  const parts = datePart.split('-');
  if (parts.length !== 3) return datePart;
  const [y, m, d] = parts.map(Number);
  return `${y}年${m}月${d}日`;
}

function groupHistoryByDate(records) {
  const groups = new Map();
  records.forEach(r => {
    const label = formatHistoryDateLabel(r.timestamp);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(r);
  });
  return Array.from(groups.entries()).sort((a, b) => {
    const ta = a[1][0]?.timestamp || '';
    const tb = b[1][0]?.timestamp || '';
    return tb.localeCompare(ta);
  });
}

function showStageHistory(stage) {
  window._historyStageSelected = stage;
  renderStageHistoryPanel();
}

function resetStageHistoryPanel() {
  window._historyStageSelected = null;
  const container = document.getElementById('stage-history-container');
  const titleEl = document.getElementById('stage-history-title');
  if (titleEl) titleEl.textContent = '阶段历史';
  if (!container) return;
  container.innerHTML = '<div class="empty-state stage-history-empty"><div class="empty-icon nz-icon" data-nz-icon="history" aria-hidden="true"></div><div class="empty-text">选择阶段查看历史产出</div><div class="empty-hint">按项目与阶段分组展示执行记录</div></div>';
  initNzIcons();
}

function renderStageHistoryPanel() {
  const container = document.getElementById('stage-history-container');
  const titleEl = document.getElementById('stage-history-title');
  const stage = window._historyStageSelected;
  if (!container) return;

  if (!stage) {
    resetStageHistoryPanel();
    return;
  }

  const project = getActiveProjectName();
  const stageLabel = STAGE_LABELS[stage] || stage;
  if (titleEl) {
    const pathHint = getActiveProjectPath() ? ' · ' + getActiveProjectPath() : '';
    titleEl.textContent = stageLabel + ' · ' + project + pathHint;
  }

  let filtered = (window._allHistory || [])
    .map(normalizeHistoryRecord)
    .filter(r => r && isStageAgentHistory(r) && historyMatchesProject(r, project) && historyMatchesStage(r, stage));

  const renderList = (records) => {
    if (records.length === 0) {
      container.innerHTML = '<div class="empty-state stage-history-empty"><div class="empty-icon nz-icon" data-nz-icon="history" aria-hidden="true"></div><div class="empty-text">暂无该阶段历史记录</div><div class="empty-hint">' + escapeHtml(stageLabel) + ' · ' + escapeHtml(project) + ' 尚无执行记录</div></div>';
      initNzIcons();
      return;
    }
    records.sort((a, b) => (b.timestamp || '').localeCompare(a.timestamp || ''));
    const groups = groupHistoryByDate(records);
    let html = '';
    groups.forEach(([dateLabel, items]) => {
      html += '<div class="stage-history-date-group"><div class="stage-history-date-label">' + escapeHtml(dateLabel) + '</div>';
      items.forEach(item => {
        const timeStr = item.timestamp ? item.timestamp.split(' ').slice(1).join(' ') : (item.completed_at || '');
        const statusColor = item.status === 'done' ? 'var(--green)' : 'var(--red)';
        html += '<div class="stage-history-item" data-history-id="' + escapeAttr(item.id) + '">' +
          '<div class="stage-history-item-header" onclick="toggleStageHistoryItem(this.parentElement)">' +
          '<span class="stage-history-item-title">' + escapeHtml(item.title) + '</span>' +
          '<span class="stage-history-item-status" style="color:' + statusColor + '">' + escapeHtml(item.status) + '</span>' +
          '<span class="stage-history-item-time">' + escapeHtml(timeStr) + '</span>' +
          '<span class="stage-history-item-actions">' +
          '<button class="topbar-btn" type="button" onclick="event.stopPropagation();loadHistoryPreview(\'' + escapeAttr(item.id) + '\')" style="font-size:10px;padding:2px 6px">预览</button>' +
          '<button class="topbar-btn" type="button" onclick="event.stopPropagation();deleteHistoryItem(\'' + escapeAttr(item.id) + '\')" style="font-size:10px;padding:2px 6px;color:var(--accent-red);border-color:var(--accent-red)">删除</button>' +
          '</span></div>' +
          '<div class="stage-history-item-detail">' + renderMarkdown(item.content) + '</div></div>';
      });
      html += '</div>';
    });
    container.innerHTML = html;
  };

  renderList(filtered);
}

function toggleStageHistoryItem(el) {
  if (!el) return;
  el.classList.toggle('expanded');
}

function loadHistoryPreview(recordId) {
  const record = (window._allHistory || []).map(normalizeHistoryRecord).find(r => r && r.id === recordId);
  if (!record || !record.content) {
    addLog('无法加载历史记录', 'error');
    return;
  }
  switchToMainTab('output');
  const container = document.getElementById('output-container');
  container.innerHTML = '';
  showResult({
    agent: record.agent || record.agent_name,
    status: record.status || 'done',
    output: record.content,
    duration_ms: record.duration_ms || 0,
    errors: [],
  });
  addLog('已加载历史记录: ' + (record.title || recordId), 'info');
}

function refreshHistory() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(getStatePayload()));
  }
}

function renderHistory(history) {
  window._allHistory = (history || []).map(normalizeHistoryRecord).filter(Boolean);
  if (window._historyStageSelected) renderStageHistoryPanel();
}

function deleteHistoryItem(taskId) {
  if (!confirm('确定删除这条记录？')) return;
  wsSend({ command: 'delete_history', task_id: taskId });
}
function escapeHtml(text) {
  if (!text) return '';
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

function escapeAttr(text) {
  if (!text) return '';
  return text.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function slugify(text) {
  return text.replace(/[^\w一-鿿]+/g, '-').replace(/^-|-$/g, '').toLowerCase() || 'section';
}

// PlantUML 已改为本地 Java 渲染（server.py），前端直接 <img src="/api/plantuml/svg?q=..."> 即可

// ─── 输出大纲 ────────────────────────────────────────
function updateOutline(rawMarkdown) {
  const panel = document.getElementById('outline-panel');
  const list = document.getElementById('outline-list');
  if (!panel || !list || !rawMarkdown) return;

  const items = [];
  // 提取标题
  const headingRe = /^(#{1,4})\s+(.+)$/gm;
  let m;
  while ((m = headingRe.exec(rawMarkdown))) {
    const level = m[1].length;
    const title = m[2].replace(/`/g, '').replace(/\*\*/g, '').trim();
    items.push({ type: 'heading', level, title, id: 'h-' + slugify(title) });
  }
  // 提取 PlantUML 图
  const pumlRe = /@startuml\s*(.*?)\n/g;
  while ((m = pumlRe.exec(rawMarkdown))) {
    const caption = m[1].trim() || '架构图';
    items.push({ type: 'diagram', title: '🖼 ' + caption, id: null });
  }

  if (items.length === 0) {
    list.innerHTML = '<div class="outline-empty">未检测到章节标题或架构图</div>';
    return;
  }

  let html = '';
  let lastDiagramIdx = -1;
  items.forEach((item, i) => {
    if (item.type === 'heading') {
      const indent = (item.level - 1) * 14;
      html += `<div class="outline-item outline-h lvl-${item.level}"
        style="padding-left:${indent + 8}px"
        onclick="scrollToHeading('${item.id}')" title="${escapeHtml(item.title)}">
        <span class="outline-bullet">${'●○◎'[Math.min(item.level - 1, 2)]}</span>
        <span class="outline-text">${escapeHtml(item.title)}</span>
      </div>`;
    } else {
      // 图：找上方最近的标题作为父级
      let parentTitle = '';
      for (let j = i - 1; j >= 0; j--) {
        if (items[j].type === 'heading') { parentTitle = items[j].title; break; }
      }
      const diagramIdx = ++lastDiagramIdx;
      html += `<div class="outline-item outline-diagram"
        onclick="scrollToDiagram(${diagramIdx})" title="点击定位到图">
        <span class="outline-bullet">📐</span>
        <span class="outline-text">${escapeHtml(item.title)}</span>
        <span class="outline-parent">${escapeHtml(parentTitle)}</span>
      </div>`;
    }
  });

  list.innerHTML = html;
  panel.style.display = 'block';
  // 显示快捷操作栏
  const actions = document.getElementById('outline-actions');
  if (actions) actions.style.display = 'flex';
}

// ─── 快捷操作 ────────────────────────────────────────
let _lastOutputText = '';

function refineLastResult() {
  const blocks = document.querySelectorAll('#output-container .result-block');
  if (blocks.length === 0) { addLog('没有可微调的输出', 'error'); return; }
  const last = blocks[blocks.length - 1];
  if (last._refine_agent && last._refine_original_output) {
    openRefineModal(last);
  } else {
    addLog('当前输出不支持微调', 'error');
  }
}

function copyOutput() {
  const blocks = document.querySelectorAll('#output-container .result-block');
  if (blocks.length === 0) { addLog('没有可复制的内容', 'error'); return; }
  const text = Array.from(blocks).map(b => b._refine_original_output || '').join('\n\n---\n\n');
  navigator.clipboard.writeText(text).then(() => {
    addLog('✅ 已复制全部输出到剪贴板', 'success');
    showToast('已复制到剪贴板', 'success');
  }).catch(() => addLog('复制失败', 'error'));
}

function exportOutput() {
  const blocks = document.querySelectorAll('#output-container .result-block');
  if (blocks.length === 0) { addLog('没有可导出的内容', 'error'); return; }
  const text = Array.from(blocks).map(b => b._refine_original_output || '').join('\n\n---\n\n');
  const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `output_${new Date().toISOString().slice(0,10)}.md`;
  a.click();
  URL.revokeObjectURL(url);
  addLog('✅ 已导出 Markdown 文件', 'success');
}

function saveToHistory() {
  const blocks = document.querySelectorAll('#output-container .result-block');
  if (blocks.length === 0) { addLog('没有可保存的内容', 'error'); return; }
  const last = blocks[blocks.length - 1];
  const output = last._refine_original_output || '';
  const agent = last._refine_agent || '';
  const ws = WorkspaceManager.getActive();
  const stage = ws?.currentStage || agentToStage(agent);
  const project = getActiveProjectName();
  if (!output) { addLog('当前输出为空，无法保存', 'error'); return; }
  addLog('💾 正在保存...', 'info');
  wsSend({ command: 'save_history', agent, output, project_name: project, stage });
}

function scrollToHeading(id) {
  const el = document.getElementById(id);
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    // 高亮闪烁
    el.style.transition = 'background .3s';
    el.style.background = 'rgba(212,175,55,.2)';
    setTimeout(() => { el.style.background = ''; }, 1500);
  }
}

function scrollToDiagram(idx) {
  const diagrams = document.querySelectorAll('.plantuml-diagram');
  if (diagrams[idx]) {
    diagrams[idx].scrollIntoView({ behavior: 'smooth', block: 'center' });
    diagrams[idx].style.transition = 'box-shadow .3s';
    diagrams[idx].style.boxShadow = '0 0 20px rgba(212,175,55,.6)';
    setTimeout(() => { diagrams[idx].style.boxShadow = ''; }, 1500);
  }
}

// ─── 微调功能 ────────────────────────────────────────
function openRefineModal(block) {
  const agent = block._refine_agent || '';
  const output = block._refine_original_output || '';
  const existing = document.getElementById('refine-modal');
  if (existing) existing.remove();

  const agentLabels = {
    requirements: '需求分析', design: '系统设计',
    coding: '代码开发', testing: '系统测试', integration: '集成部署'
  };

  const overlay = document.createElement('div');
  overlay.id = 'refine-modal';
  overlay.className = 'refine-overlay';
  overlay._refine_agent = agent;
  overlay._refine_original_output = output;
  overlay.innerHTML = `
    <div class="refine-dialog">
      <div class="refine-header">
        <span>✎ 微调 — ${agentLabels[agent] || agent}</span>
        <button class="refine-close" onclick="closeRefineModal()">✕</button>
      </div>
      <div class="refine-body">
        <div class="refine-label">修改意见（描述哪里需要改、怎么改）</div>
        <textarea id="refine-feedback" class="refine-textarea" rows="6"
          placeholder="例如：&#10;1. 把架构图从单体改成微服务架构&#10;2. 补充 Redis 缓存层的设计&#10;3. ER 图中 User 表缺少 email 字段"></textarea>
        <div class="refine-actions">
          <button class="btn" onclick="closeRefineModal()">取消</button>
          <button class="btn primary" id="btn-send-refine" onclick="sendRefine()">▶ 提交微调</button>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(overlay);

  // 点击遮罩关闭
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) closeRefineModal();
  });

  // Esc 关闭
  overlay._escHandler = (e) => { if (e.key === 'Escape') closeRefineModal(); };
  document.addEventListener('keydown', overlay._escHandler);

  // 聚焦输入框
  setTimeout(() => document.getElementById('refine-feedback').focus(), 100);
}

function closeRefineModal() {
  const overlay = document.getElementById('refine-modal');
  if (!overlay) return;
  if (overlay._escHandler) document.removeEventListener('keydown', overlay._escHandler);
  overlay.remove();
}

function sendRefine() {
  const overlay = document.getElementById('refine-modal');
  const agent = overlay._refine_agent || '';
  const originalOutput = overlay._refine_original_output || '';
  const feedback = document.getElementById('refine-feedback').value.trim();

  if (!feedback) {
    addLog('请输入修改意见', 'error');
    return;
  }
  const btn = document.getElementById('btn-send-refine');
  btn.disabled = true;
  btn.textContent = '⏳ 提交中...';

  wsSend({
    command: 'refine_agent',
    agent,
    original_output: originalOutput,
    feedback,
    project_slug: WorkspaceManager.getActive()?.projectSlug || '',
  });

  closeRefineModal();
  addLog(`[微调] 已提交 ${agent} 微调请求`, 'system');
  showToast('微调请求已提交', 'info');
  document.getElementById('output-container').innerHTML = '<div class="loading-indicator">⏳ 正在根据反馈重新生成...</div>';
  switchToMainTab('output');
  closeAllDrawers();
}

// ─── 时钟 ────────────────────────────────────────────
function initClock() {
  function update() {
    const now = new Date();
    const time = now.toTimeString().split(' ')[0];
    const el = document.getElementById('sys-clock');
    if (el) el.textContent = time + ' Z';
  }
  update();
  setInterval(update, 1000);
}


// ═══════════════════════════════════════════════════════
// PlantUML 图片全屏灯箱 — 点击放大 / 滚轮缩放 / 拖拽平移
// ═══════════════════════════════════════════════════════
(function() {
  var overlay = null, img = null, scale = 1, translateX = 0, translateY = 0;
  var isDragging = false, dragStartX = 0, dragStartY = 0, startTX = 0, startTY = 0;

  function openLightbox(src) {
    // 创建遮罩
    overlay = document.createElement('div');
    overlay.className = 'lightbox-overlay';
    img = document.createElement('img');
    img.src = src;
    img.draggable = false;
    scale = 1; translateX = 0; translateY = 0;
    img.style.transform = 'scale(1)';

    // 工具栏
    var toolbar = document.createElement('div');
    toolbar.className = 'lightbox-toolbar';
    toolbar.innerHTML =
      '<button id="lb-zoom-out" title="缩小">−</button>' +
      '<span class="lb-zoom-pct" id="lb-pct">100%</span>' +
      '<button id="lb-zoom-in" title="放大">+</button>' +
      '<button id="lb-reset" title="重置">↺</button>' +
      '<button id="lb-close" title="关闭">✕</button>';

    overlay.appendChild(img);
    overlay.appendChild(toolbar);
    document.body.appendChild(overlay);
    document.body.style.overflow = 'hidden';

    // 事件绑定
    overlay.addEventListener('click', function(e) { if (e.target === overlay) closeLightbox(); });
    document.getElementById('lb-close').addEventListener('click', closeLightbox);
    document.getElementById('lb-zoom-in').addEventListener('click', function() { zoom(1.25); });
    document.getElementById('lb-zoom-out').addEventListener('click', function() { zoom(0.8); });
    document.getElementById('lb-reset').addEventListener('click', resetZoom);

    // 滚轮缩放
    overlay.addEventListener('wheel', function(e) {
      e.preventDefault();
      zoom(e.deltaY < 0 ? 1.1 : 0.9);
    }, { passive: false });

    // 拖拽平移
    img.addEventListener('mousedown', function(e) {
      isDragging = true;
      dragStartX = e.clientX; dragStartY = e.clientY;
      startTX = translateX; startTY = translateY;
      img.style.cursor = 'grabbing';
      e.preventDefault();
    });
    window.addEventListener('mousemove', function(e) {
      if (!isDragging) return;
      translateX = startTX + (e.clientX - dragStartX);
      translateY = startTY + (e.clientY - dragStartY);
      applyTransform();
    });
    window.addEventListener('mouseup', function() {
      isDragging = false;
      if (img) img.style.cursor = scale > 1 ? 'grab' : 'zoom-out';
    });

    // 键盘
    window.addEventListener('keydown', keyHandler);
  }

  function closeLightbox() {
    if (overlay) { overlay.remove(); overlay = null; img = null; }
    document.body.style.overflow = '';
    scale = 1; translateX = 0; translateY = 0;
    window.removeEventListener('keydown', keyHandler);
  }

  function zoom(factor) {
    scale = Math.max(0.2, Math.min(10, scale * factor));
    applyTransform();
    updatePct();
  }

  function resetZoom() {
    scale = 1; translateX = 0; translateY = 0;
    applyTransform();
    updatePct();
  }

  function applyTransform() {
    if (img) img.style.transform = 'translate(' + translateX + 'px,' + translateY + 'px) scale(' + scale + ')';
  }

  function updatePct() {
    var el = document.getElementById('lb-pct');
    if (el) el.textContent = Math.round(scale * 100) + '%';
  }

  function keyHandler(e) {
    if (e.key === 'Escape') closeLightbox();
    if (e.key === '+' || e.key === '=') zoom(1.25);
    if (e.key === '-') zoom(0.8);
    if (e.key === '0') resetZoom();
  }

  // 全局委托：点击 .plantuml-diagram img 打开灯箱
  document.addEventListener('click', function(e) {
    var target = e.target;
    if (target && target.tagName === 'IMG' && target.closest('.plantuml-diagram')) {
      openLightbox(target.src);
    }
  });
})();

// ─── 生成系统启动 / 预览 ───────────────────────────────
let _launchPollTimer = null;
let _generatedSystemUrl = '';

function initLaunchSystem() {
  document.getElementById('btn-launch-system')?.addEventListener('click', () => launchGeneratedSystem());
  document.getElementById('btn-stop-system')?.addEventListener('click', () => stopGeneratedSystem());
  refreshLaunchStatus();
}

function canShowLaunchButton(ws) {
  if (!ws?.projectSlug) return false;
  const p = ws.pipeline;
  if (!p?.stages) return false;
  return isStageDone(p.stages.deploy);
}

function updateLaunchUI(ws) {
  ws = ws || WorkspaceManager.getActive();
  const launchBtn = document.getElementById('btn-launch-system');
  const show = canShowLaunchButton(ws);
  if (launchBtn) {
    launchBtn.title = show ? '启动流水线生成的可运行系统' : '请先完成部署交付阶段';
    if (!document.getElementById('pipeline-launch-strip')?.classList.contains('is-running')) {
      launchBtn.hidden = !show;
    }
  }
}

function applyLaunchStatus(data) {
  const launchBtn = document.getElementById('btn-launch-system');
  const stopBtn = document.getElementById('btn-stop-system');
  const openBtn = document.getElementById('btn-open-system');
  const statusEl = document.getElementById('launch-status');
  const strip = document.getElementById('pipeline-launch-strip');
  if (data?.running) {
    strip?.classList.add('is-running');
    if (launchBtn) launchBtn.hidden = true;
    if (stopBtn) stopBtn.hidden = false;
    if (openBtn && data.url) {
      openBtn.hidden = false;
      openBtn.href = data.url;
      _generatedSystemUrl = data.url;
    }
    if (statusEl) statusEl.textContent = '运行中' + (data.port ? ` :${data.port}` : '');
  } else {
    strip?.classList.remove('is-running');
    if (stopBtn) stopBtn.hidden = true;
    if (openBtn) {
      openBtn.hidden = true;
      openBtn.removeAttribute('href');
    }
    _generatedSystemUrl = '';
    updateLaunchUI(WorkspaceManager.getActive());
    if (statusEl && !data?.starting) statusEl.textContent = '';
  }
}

async function refreshLaunchStatus() {
  const slug = getActiveProjectSlug();
  if (!slug) return;
  try {
    const resp = await fetch('/api/projects/' + encodeURIComponent(slug) + '/run-status');
    if (!resp.ok) return;
    const data = await resp.json();
    applyLaunchStatus(data);
    if (data.running) startLaunchPoll();
  } catch (_) { /* 忽略轮询错误 */ }
}

async function launchGeneratedSystem() {
  const slug = getActiveProjectSlug();
  if (!slug) {
    showToast('请先创建或打开项目', 'error');
    return;
  }
  const launchBtn = document.getElementById('btn-launch-system');
  const statusEl = document.getElementById('launch-status');
  if (launchBtn) launchBtn.disabled = true;
  if (statusEl) statusEl.textContent = '正在启动...';
  try {
    const resp = await fetch('/api/projects/' + encodeURIComponent(slug) + '/run', { method: 'POST' });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.detail || data.error || '启动失败');
    applyLaunchStatus({ ...data, running: true });
    showToast('生成系统已启动', 'success');
    addLog('🚀 生成系统已启动: ' + (data.url || ''), 'success');
    if (data.url) window.open(data.url, '_blank', 'noopener');
    startLaunchPoll();
  } catch (e) {
    showToast(String(e.message || e), 'error');
    addLog('❌ 启动生成系统失败: ' + (e.message || e), 'error');
    if (statusEl) statusEl.textContent = '';
  } finally {
    if (launchBtn) launchBtn.disabled = false;
  }
}

async function stopGeneratedSystem() {
  const slug = getActiveProjectSlug();
  if (!slug) return;
  try {
    const resp = await fetch('/api/projects/' + encodeURIComponent(slug) + '/stop', { method: 'POST' });
    if (!resp.ok) throw new Error('停止失败');
    applyLaunchStatus({ running: false });
    showToast('已停止生成系统', 'info');
    stopLaunchPoll();
  } catch (e) {
    showToast(String(e.message || e), 'error');
  }
}

function startLaunchPoll() {
  stopLaunchPoll();
  _launchPollTimer = setInterval(refreshLaunchStatus, 5000);
}

function stopLaunchPoll() {
  if (_launchPollTimer) {
    clearInterval(_launchPollTimer);
    _launchPollTimer = null;
  }
}
