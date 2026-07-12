/**
 * NexaFlow 企业软件开发 AI 辅助平台 — VS Code 扩展入口
 * 在 WebView Panel 中加载平台界面，与后端 WebSocket 通信
 */
const vscode = require('vscode');
const path = require('path');
const fs = require('fs');

let currentPanel = null;

function activate(context) {
    console.log('[NexaFlow] 扩展激活');

    const cmd = vscode.commands.registerCommand('nexaflow-dev-platform.open', () => {
        openPanel(context);
    });
    context.subscriptions.push(cmd);

    // 自动打开
    openPanel(context);
}

function deactivate() {
    console.log('[NexaFlow] 扩展停用');
}

function rewriteWebviewAssets(html, webview, extensionPath) {
    const webviewRoot = path.join(extensionPath, 'webview');
    const attrPattern = /((?:href|src)=["'])(\.\/[^"']+)(["'])/g;
    return html.replace(attrPattern, (match, prefix, relPath, suffix) => {
        const absPath = path.join(webviewRoot, relPath.replace(/^\.\//, '').split('?')[0]);
        if (!fs.existsSync(absPath)) return match;
        const uri = webview.asWebviewUri(vscode.Uri.file(absPath)).toString();
        const query = relPath.includes('?') ? '?' + relPath.split('?').slice(1).join('?') : '';
        return prefix + uri + query + suffix;
    });
}

function openPanel(context) {
    if (currentPanel) {
        currentPanel.reveal(vscode.ViewColumn.One);
        return;
    }

    currentPanel = vscode.window.createWebviewPanel(
        'nexaflow-dev-platform',
        'NexaFlow 企业开发 AI 平台',
        vscode.ViewColumn.One,
        {
            enableScripts: true,
            retainContextWhenHidden: true,
        }
    );

    const htmlPath = path.join(context.extensionPath, 'webview', 'index.html');
    if (fs.existsSync(htmlPath)) {
        let html = fs.readFileSync(htmlPath, 'utf-8');
        html = rewriteWebviewAssets(html, currentPanel.webview, context.extensionPath);
        currentPanel.webview.html = html;
    } else {
        currentPanel.webview.html = getFallbackHTML();
    }

    currentPanel.onDidDispose(() => {
        currentPanel = null;
    }, null, context.subscriptions);
}

function getFallbackHTML() {
    return `<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
body{font-family:sans-serif;background:#0d1117;color:#e6edf3;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
a{color:#58a6ff;font-size:18px}
</style></head>
<body><a href="http://127.0.0.1:8080">打开 NexaFlow 企业开发平台 Web 界面</a></body></html>`;
}

module.exports = { activate, deactivate };
