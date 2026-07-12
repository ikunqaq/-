/* ═══ Tool Base — 插件接口约定（可选辅助） ═══ */
/**
 * 工具插件定义约定：
 *
 * @typedef {Object} ToolDefinition
 * @property {string} id          - 唯一标识，如 'system-monitor'
 * @property {string} name          - 侧栏显示名称
 * @property {string} [icon]        - NZ_SVG 图标 key（默认 'tools'）
 * @property {function(HTMLElement, ToolContext): *} mount
 *   在侧栏 mount 容器内渲染 UI，返回实例（可选，供 unmount 使用）
 * @property {function(*): void} [unmount]  - 卸载/清理（停止轮询、解绑事件等）
 * @property {function(string, string, ToolContext): void} [onProjectChange]
 *   工作区切换时调用 (projectSlug, projectPath)
 *
 * @typedef {Object} ToolContext
 * @property {function(): string} getProjectSlug
 * @property {function(): string} getProjectPath
 * @property {string} apiBase
 * @property {function(string, string=): void} showToast
 * @property {function(string): string} abbreviatePath
 * @property {function(): void} initIcons
 */

window.NzToolBase = {
  /**
   * 校验并规范化工具定义
   * @param {ToolDefinition} def
   * @returns {ToolDefinition}
   */
  define(def) {
    if (!def || typeof def !== 'object') throw new Error('Tool 定义无效');
    if (!def.id || typeof def.id !== 'string') throw new Error('Tool 需要 id');
    if (!def.name || typeof def.name !== 'string') throw new Error('Tool 需要 name');
    if (typeof def.mount !== 'function') throw new Error('Tool 需要 mount(el, ctx)');
    if (!def.icon) def.icon = 'tools';
    return def;
  }
};
