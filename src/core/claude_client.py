"""
Claude Code CLI 客户端 — 封装对 Claude Code 的调用
处理 Windows 编码、超时、重试
"""
import asyncio, subprocess, os, shutil, logging, json
from pathlib import Path

log = logging.getLogger("claude")

def _find_claude() -> str:
    for cmd in ["claude", "claude.cmd"]:
        if p := shutil.which(cmd):
            return p
    npm_dir = Path(os.environ.get("APPDATA", "")) / "npm"
    for f in ["claude.cmd", "claude"]:
        if (npm_dir / f).exists():
            return str(npm_dir / f)
    return "claude"

class ClaudeClient:
    """Claude Code CLI 调用封装"""

    def __init__(self, timeout: int = 900, cwd: str = None, system_prompt: str = None, model: str = None):
        self.cmd = _find_claude()
        self.timeout = timeout
        self.cwd = cwd or os.getcwd()
        self.model = model
        # 从 settings.json 读取环境变量
        self.env = self._load_env()
        self.system_prompt = system_prompt or (
            "你是一个企业软件开发助手。直接输出用户要求的内容，"
            "不要反问、不要问候、不要解释背景、不要提供额外建议。"
            "严格遵循用户指定的输出格式。"
        )
        self._cancel_event: asyncio.Event = None
        self._current_proc: subprocess.Popen = None
        log.info(f"ClaudeClient: {self.cmd} cwd={self.cwd}" + (f" (model: {model})" if model else ""))

    def set_cwd(self, cwd: str):
        """切换工作目录（项目隔离）"""
        if cwd:
            path = Path(cwd).resolve()
            path.mkdir(parents=True, exist_ok=True)
            self.cwd = str(path)
            log.info(f"ClaudeClient cwd → {self.cwd}")

    def cancel(self):
        """取消当前正在执行的 Claude Code 进程"""
        if self._cancel_event:
            self._cancel_event.set()
        if self._current_proc and self._current_proc.returncode is None:
            try:
                self._current_proc.kill()
                log.info("Claude Code 进程已被用户取消")
            except Exception as e:
                log.warning(f"取消进程失败: {e}")

    def _load_env(self) -> dict:
        """从 Claude Code 配置加载环境变量"""
        env = dict(os.environ)
        settings_path = Path(os.environ.get("APPDATA", "")) / "Claude" / "settings.json"
        if settings_path.exists():
            try:
                import json
                data = json.loads(settings_path.read_text(encoding="utf-8"))
                claude_env = data.get("env", {})
                # 只注入 Anthropic/DeepSeek 相关变量
                for k, v in claude_env.items():
                    if any(prefix in k.upper() for prefix in ["ANTHROPIC", "DEEPSEEK", "DISABLE_AUTO"]):
                        env[k] = v
                log.info(f"已加载 Claude 环境变量: {[k for k in claude_env if 'ANTHROPIC' in k or 'DEEPSEEK' in k]}")
            except Exception as e:
                log.warning(f"加载 settings.json 失败: {e}")
        # 如果传了 model 参数但没有 ANTHROPIC_MODEL，就设置它
        if self.model and "ANTHROPIC_MODEL" not in env:
            env["ANTHROPIC_MODEL"] = self.model
        return env

    async def invoke(self, prompt: str, system_prompt: str = None, timeout: int = None) -> str:
        """调用 Claude Code，返回文本（非流式，兼容旧接口）"""
        chunks = []
        async for chunk in self.invoke_stream(prompt, system_prompt, timeout):
            chunks.append(chunk)
        return ''.join(chunks)

    async def _read_stream(self, proc, total_timeout: int):
        """读取 stream-json 输出，解析文本增量（内部实现）"""
        stderr_task = asyncio.create_task(proc.stderr.read())
        buffer = b''
        idle_timeout = 300  # 空闲超时 5 分钟（代码生成场景下 LLM 模块间停顿较长）
        idle_warn_at = 60   # 空闲 60s 后发出提示
        idle_warned = False
        start_time = asyncio.get_event_loop().time()
        last_data = start_time

        while True:
            # 检查用户取消
            if self._cancel_event and self._cancel_event.is_set():
                try: proc.kill()
                except: pass
                yield "\n\n[已取消] 用户手动停止"
                break

            elapsed_total = asyncio.get_event_loop().time() - start_time
            if elapsed_total > total_timeout:
                try: proc.kill()
                except: pass
                yield f"\n\n[超时] 执行超过 {total_timeout}s（{total_timeout//60}分钟），进程已强制终止"
                break

            # 使用较短的轮询间隔来支持取消检查
            try:
                chunk = await asyncio.wait_for(proc.stdout.read(256), timeout=min(idle_timeout, 5))
            except asyncio.TimeoutError:
                # 5s 小超时 → 回到循环顶部检查 cancel / total_timeout
                idle_elapsed = asyncio.get_event_loop().time() - last_data
                if idle_elapsed > idle_timeout:
                    try: proc.kill()
                    except: pass
                    yield f"\n\n[超时] 已 {int(idle_elapsed)}s 无输出，自动停止"
                    break
                if idle_elapsed > idle_warn_at and not idle_warned:
                    idle_warned = True
                    yield f"\n\n[提示] LLM 思考中，已等待 {int(idle_elapsed)}s..."
                continue
            if not chunk:
                break
            last_data = asyncio.get_event_loop().time()
            buffer += chunk

            while b'\n' in buffer:
                line, buffer = buffer.split(b'\n', 1)
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line.decode('utf-8'))
                    inner = data.get('event', {})
                    inner_type = inner.get('type', '')
                    if inner_type == 'content_block_delta':
                        delta = inner.get('delta', {})
                        text = delta.get('text', '')
                        if text:
                            yield text
                    elif inner_type == 'content_block_start':
                        cb = inner.get('content_block', {})
                        text = cb.get('text', '')
                        if text:
                            yield text
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass

        if buffer:
            try:
                decoded = buffer.decode('utf-8', errors='replace').strip()
                if decoded:
                    data = json.loads(decoded)
                    inner = data.get('event', {})
                    delta = inner.get('delta', {})
                    text = delta.get('text', '')
                    if text:
                        yield text
            except:
                pass

        await proc.wait()
        stderr_data = await stderr_task
        if proc.returncode != 0:
            err = stderr_data.decode('utf-8', errors='replace')
            if "no stdin data" not in err.lower():
                yield f"\n[Claude 错误] {err[:500]}"

    async def invoke_stream(self, prompt: str, system_prompt: str = None, timeout: int = None):
        """调用 Claude Code，流式返回文本块。总时长超过 timeout 自动终止进程。"""
        if timeout is None:
            timeout = self.timeout

        # 每次调用创建新的取消事件
        self._cancel_event = asyncio.Event()
        self._current_proc = None

        if system_prompt:
            full_prompt = f"{system_prompt}\n\n---\n\n[用户任务]\n{prompt}"
        else:
            full_prompt = prompt

        args = [
            self.cmd,
            "--output-format", "stream-json",
            "--include-partial-messages",
            "--verbose",
            "--system-prompt", self.system_prompt,
            "-p",
        ]
        if self.model:
            args.insert(1, "--model")
            args.insert(2, self.model)

        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.cwd,
                env=self.env,
                **kwargs,
            )
            self._current_proc = proc
            proc.stdin.write(full_prompt.encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()

            async for chunk in self._read_stream(proc, timeout):
                yield chunk

        except asyncio.TimeoutError:
            if proc and proc.returncode is None:
                try: proc.kill()
                except: pass
            yield f"\n\n[超时] 执行超过 {timeout}s（{timeout//60}分钟），进程已强制终止"
        except Exception as e:
            if proc and proc.returncode is None:
                try: proc.kill()
                except: pass
            yield f"\n[调用异常] {e}"
        finally:
            self._current_proc = None
            self._cancel_event = None