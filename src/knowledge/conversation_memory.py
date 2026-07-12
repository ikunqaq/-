"""
对话记忆引擎 — 基于 ChromaDB 的向量存储
替换原来的 results_history.json，支持语义检索历史对话
"""
import os, logging, json, time
from pathlib import Path
from uuid import uuid4
from typing import List, Dict, Optional, Any

from .rag_store import SimpleChineseEmbeddings

try:
    from ..core.project_manager import PROJECTS_ROOT, get_default_project_manager
except ImportError:
    PROJECTS_ROOT = Path(__file__).parent.parent.parent / "projects"

    def get_default_project_manager():
        return None

log = logging.getLogger("memory")


def _resolve_project_dir(project_slug: str) -> Optional[Path]:
    """解析 slug → 项目根（支持外部 root_path）"""
    if not project_slug or ".." in project_slug:
        return None
    try:
        pm = get_default_project_manager()
        if pm is not None:
            return pm.get_project_path(project_slug)
    except Exception:
        pass
    legacy = Path(PROJECTS_ROOT) / project_slug
    return legacy if legacy.is_dir() else None

_STAGE_LABELS = {
    "requirements": "需求分析",
    "design": "系统设计",
    "coding": "代码开发",
    "testing": "系统测试",
    "deploy": "部署交付",
    "integration": "集成部署",
}


def agent_to_stage(agent_name: str) -> str:
    """智能体名 → 流水线阶段键（deploy 对应 integration）"""
    base = (agent_name or "").replace("_refine", "").split(" ")[0]
    return "deploy" if base == "integration" else base


class ConversationMemory:
    """对话记忆：全局 ChromaDB + 项目级 .meta/history/ 与可选 .meta/chroma/"""

    def __init__(self, persist_dir: str = None, embeddings=None):
        self.persist_dir = persist_dir or str(
            Path(__file__).parent.parent.parent / "memory_db"
        )
        self.embeddings = embeddings or SimpleChineseEmbeddings()
        self._client = None
        self._collection = None
        self._project_clients: Dict[str, Any] = {}
        self._init_db()

    def _init_db(self):
        """初始化 ChromaDB collection"""
        try:
            import chromadb
            os.makedirs(self.persist_dir, exist_ok=True)
            self._client = chromadb.PersistentClient(path=self.persist_dir)
            self._collection = self._client.get_or_create_collection(
                "conversation_history"
            )
            count = self._collection.count()
            log.info(f"对话记忆已加载: {count} 条记录")
        except ImportError:
            log.warning("chromadb 未安装，使用 JSON 文件兜底")
            self._collection = None
            self._fallback_file = Path(self.persist_dir) / "fallback_history.json"
            self._fallback: List[dict] = self._load_fallback()

    # ─── 兜底 JSON 存储 ──────────────────────────────
    def _load_fallback(self) -> List[dict]:
        if self._fallback_file.exists():
            try:
                return json.loads(self._fallback_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return []

    def _save_fallback(self):
        self._fallback_file.write_text(
            json.dumps(self._fallback, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ─── 添加记录 ────────────────────────────────────
    @staticmethod
    def _preview_limit() -> int:
        try:
            from ..core.storage_policy import get_policy
            return int(get_policy().get("history_preview_chars", 2000))
        except Exception:
            return 2000

    def add(
        self,
        agent_name: str,
        input_text: str,
        output: str,
        status: str = "done",
        duration_ms: float = 0,
        task_id: str = "",
        project_name: str = "",
        project_slug: str = "",
        stage: str = "",
        artifact_path: str = "",
    ) -> str:
        """添加一条对话记录，返回 task_id"""
        if not task_id:
            task_id = uuid4().hex[:12]
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        stage = stage or agent_to_stage(agent_name)
        project_name = (project_name or "").strip()
        project_slug = (project_slug or "").strip()
        preview_len = self._preview_limit()
        output_preview = output[:preview_len]
        artifact_path = (artifact_path or "").strip().replace("\\", "/")

        # Chroma 嵌入文本：有 artifact 指针时仅 embed 预览，完整内容在 artifacts/
        embed_output = output_preview if artifact_path else output
        proj_label = project_slug or project_name or "未命名项目"
        doc_text = (
            f"[{proj_label}][{stage}] [{agent_name}] "
            f"任务: {input_text[:500]}\n"
            f"结果: {embed_output}\n"
            f"状态: {status} | 耗时: {duration_ms:.0f}ms"
        )
        metadata = {
            "agent_name": agent_name,
            "status": status,
            "duration_ms": duration_ms,
            "timestamp": timestamp,
            "task_id": task_id,
            "input_preview": input_text[:200],
            "output_preview": output_preview[:200],
            "project_name": project_name,
            "project_slug": project_slug,
            "stage": stage,
        }
        if artifact_path:
            metadata["artifact_path"] = artifact_path

        if self._collection is not None:
            embedding = self.embeddings.embed_query(doc_text)
            self._collection.add(
                ids=[task_id],
                embeddings=[embedding],
                documents=[doc_text],
                metadatas=[metadata],
            )
            if project_slug:
                self._add_to_project_chroma(
                    project_slug, task_id, doc_text, metadata, embedding,
                )
        else:
            self._fallback.append({
                "task_id": task_id,
                "agent_name": agent_name,
                "input": input_text,
                "output": output,
                "status": status,
                "duration_ms": duration_ms,
                "timestamp": timestamp,
                "project_name": project_name,
                "project_slug": project_slug,
                "stage": stage,
            })
            self._save_fallback()

        self._append_project_index(project_slug, {
            "task_id": task_id,
            "agent_name": agent_name,
            "stage": stage,
            "timestamp": timestamp,
            "status": status,
            "input_preview": input_text[:200],
            "output_preview": output[:200],
        })
        self._write_project_history_file(project_slug, {
            "task_id": task_id,
            "agent_name": agent_name,
            "status": status,
            "duration_ms": duration_ms,
            "timestamp": timestamp,
            "project_name": project_name,
            "project_slug": project_slug,
            "stage": stage,
            "input_preview": input_text[:200],
            "output_preview": output_preview,
            "artifact_path": artifact_path,
        })

        log.info(f"记忆已存储: [{agent_name}] {task_id}")
        return task_id

    def _project_chroma_dir(self, project_slug: str) -> Path:
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return Path(PROJECTS_ROOT) / project_slug / ".meta" / "chroma"
        return project_dir / ".meta" / "chroma"

    def _get_project_collection(self, project_slug: str):
        """项目级 Chroma 子目录（可选，与全局 memory_db 并存）"""
        if not project_slug or ".." in project_slug or self._collection is None:
            return None
        if project_slug in self._project_clients:
            return self._project_clients[project_slug]

        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return None
        try:
            import chromadb
            chroma_dir = self._project_chroma_dir(project_slug)
            chroma_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(chroma_dir))
            collection = client.get_or_create_collection("conversation_history")
            self._project_clients[project_slug] = collection
            return collection
        except Exception as e:
            log.warning(f"项目 Chroma 初始化失败 [{project_slug}]: {e}")
            return None

    def _add_to_project_chroma(
        self,
        project_slug: str,
        task_id: str,
        doc_text: str,
        metadata: dict,
        embedding: list,
    ):
        collection = self._get_project_collection(project_slug)
        if collection is None:
            return
        try:
            collection.add(
                ids=[task_id],
                embeddings=[embedding],
                documents=[doc_text],
                metadatas=[metadata],
            )
        except Exception as e:
            log.warning(f"项目 Chroma 写入失败 [{project_slug}]: {e}")

    def _write_project_history_file(self, project_slug: str, record: dict):
        """单条记忆 → projects/{slug}/.meta/history/{task_id}.json"""
        if not project_slug or ".." in project_slug:
            return
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return
        try:
            history_dir = project_dir / ".meta" / "history"
            history_dir.mkdir(parents=True, exist_ok=True)
            task_id = record.get("task_id") or uuid4().hex[:12]
            path = history_dir / f"{task_id}.json"
            path.write_text(
                json.dumps(record, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            log.warning(f"项目 history 写入失败 [{project_slug}]: {e}")

    def get_project_history_files(self, project_slug: str, n: int = 20) -> List[dict]:
        """读取 .meta/history/*.json（按修改时间倒序）"""
        if not project_slug:
            return []
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return []
        history_dir = project_dir / ".meta" / "history"
        if not history_dir.exists():
            return []
        files = sorted(
            history_dir.glob("*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:n]
        items = []
        for f in files:
            try:
                record = json.loads(f.read_text(encoding="utf-8"))
                if not record.get("output"):
                    record["output"] = self._load_output_from_artifact(record) or record.get("output_preview", "")
                items.append(record)
            except Exception:
                continue
        return items

    def _append_project_index(self, project_slug: str, record: dict):
        """项目级记忆索引 → projects/{slug}/.meta/conversations.json"""
        if not project_slug or ".." in project_slug:
            return
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return
        index_path = project_dir / ".meta" / "conversations.json"
        if not project_dir.exists():
            return
        try:
            index_path.parent.mkdir(parents=True, exist_ok=True)
            items = []
            if index_path.exists():
                items = json.loads(index_path.read_text(encoding="utf-8"))
            items.append(record)
            # 保留最近 500 条索引
            index_path.write_text(
                json.dumps(items[-500:], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            log.warning(f"项目记忆索引写入失败 [{project_slug}]: {e}")

    def get_project_index(self, project_slug: str, n: int = 50) -> List[dict]:
        """读取项目级 conversations.json 索引"""
        if not project_slug:
            return []
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return []
        index_path = project_dir / ".meta" / "conversations.json"
        if not index_path.exists():
            return []
        try:
            items = json.loads(index_path.read_text(encoding="utf-8"))
            return list(reversed(items))[:n]
        except Exception:
            return []

    @staticmethod
    def _merge_where(base: dict = None, project_slug: str = None) -> Optional[dict]:
        """构建 ChromaDB where 过滤（严格 project_slug）"""
        clauses = []
        if base:
            clauses.append(base)
        if project_slug:
            clauses.append({"project_slug": project_slug})
        if not clauses:
            return None
        if len(clauses) == 1:
            return clauses[0]
        return {"$and": clauses}

    def _search_collection(
        self,
        collection,
        query: str,
        top_k: int,
        agent_name: str = None,
        project_slug: str = None,
    ) -> List[dict]:
        if collection is None:
            return []
        try:
            query_embedding = self.embeddings.embed_query(query)
            agent_filter = {"agent_name": agent_name} if agent_name else None
            where_filter = self._merge_where(agent_filter, project_slug)
            results = collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where=where_filter,
            )
            return [
                {
                    "task_id": meta.get("task_id", ""),
                    "agent_name": meta.get("agent_name", ""),
                    "status": meta.get("status", ""),
                    "output": doc,
                    "duration_ms": meta.get("duration_ms", 0),
                    "timestamp": meta.get("timestamp", ""),
                    "project_slug": meta.get("project_slug", ""),
                    "score": round(1 - dist, 4) if dist else 0,
                }
                for doc, meta, dist in zip(
                    results.get("documents", [[]])[0],
                    results.get("metadatas", [[]])[0],
                    results.get("distances", [[]])[0],
                )
            ]
        except Exception as e:
            log.error(f"记忆搜索失败: {e}")
            return []

    def search_priority(
        self,
        query: str,
        top_k: int = 5,
        agent_name: str = None,
        project_slug: str = None,
    ) -> List[dict]:
        """优先项目内记忆，不足时用全局 memory_db 补充"""
        results: List[dict] = []
        seen_ids = set()

        if project_slug:
            proj_col = self._get_project_collection(project_slug)
            proj_hits = self._search_collection(
                proj_col, query, top_k, agent_name, project_slug,
            )
            if not proj_hits:
                proj_hits = self.search(
                    query, top_k=top_k, agent_name=agent_name, project_slug=project_slug,
                )
            for r in proj_hits:
                tid = r.get("task_id", "")
                if tid and tid not in seen_ids:
                    results.append(r)
                    seen_ids.add(tid)

        if len(results) < top_k:
            global_hits = self.search(
                query,
                top_k=top_k * 2,
                agent_name=agent_name,
                project_slug=None,
            )
            for r in global_hits:
                tid = r.get("task_id", "")
                ps = r.get("project_slug", "")
                if project_slug and ps and ps != project_slug:
                    continue
                if tid and tid in seen_ids:
                    continue
                results.append(r)
                if tid:
                    seen_ids.add(tid)
                if len(results) >= top_k:
                    break

        return results[:top_k]

    # ─── 语义搜索 ────────────────────────────────────
    def search(
        self,
        query: str,
        top_k: int = 5,
        agent_name: str = None,
        project_slug: str = None,
    ) -> List[dict]:
        """语义搜索相关历史记录（可选按 project_slug 严格过滤）"""
        if self._collection is not None:
            return self._search_collection(
                self._collection, query, top_k, agent_name, project_slug,
            )
        else:
            # 兜底：简单的文本匹配
            query_lower = query.lower()
            scored = []
            for item in self._fallback:
                text = item.get("input", "") + item.get("output", "")
                score = sum(
                    1 for word in query_lower.split() if word in text.lower()
                )
                if agent_name and item.get("agent_name") != agent_name:
                    continue
                if project_slug and item.get("project_slug") != project_slug:
                    continue
                if score > 0:
                    scored.append({**item, "score": score})
            scored.sort(key=lambda x: x["score"], reverse=True)
            return scored[:top_k]

    # ─── 最近记录 ────────────────────────────────────
    def get_recent(
        self,
        n: int = 20,
        agent_name: str = None,
        project_slug: str = None,
    ) -> List[dict]:
        """获取最近 N 条记录（按时间排序，可选 project_slug 过滤）"""
        if self._collection is not None:
            try:
                agent_filter = {"agent_name": agent_name} if agent_name else None
                where_filter = self._merge_where(agent_filter, project_slug)
                results = self._collection.get(
                    where=where_filter,
                )
                items = []
                for doc, meta in zip(
                    results.get("documents", []),
                    results.get("metadatas", []),
                ):
                    rec = {
                        "task_id": meta.get("task_id", ""),
                        "agent_name": meta.get("agent_name", ""),
                        "status": meta.get("status", ""),
                        "output": doc,
                        "duration_ms": meta.get("duration_ms", 0),
                        "timestamp": meta.get("timestamp", ""),
                        "project_name": meta.get("project_name", ""),
                        "project_slug": meta.get("project_slug", ""),
                        "stage": meta.get("stage", "") or agent_to_stage(meta.get("agent_name", "")),
                        "input_preview": meta.get("input_preview", ""),
                        "output_preview": meta.get("output_preview", ""),
                        "artifact_path": meta.get("artifact_path", ""),
                    }
                    full = self._load_output_from_artifact(rec)
                    if full:
                        rec["output"] = full
                    items.append(rec)
                # 按时间降序
                items.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
                return items[:n]
            except Exception as e:
                log.error(f"获取最近记录失败: {e}")
                return []
        else:
            items = self._fallback
            if agent_name:
                items = [i for i in items if i.get("agent_name") == agent_name]
            if project_slug:
                items = [i for i in items if i.get("project_slug") == project_slug]
            return sorted(
                items, key=lambda x: x.get("timestamp", ""), reverse=True
            )[:n]

    # ─── Agent 上下文 ────────────────────────────────
    def get_context_for_agent(
        self,
        agent_name: str,
        current_input: str,
        top_k: int = 3,
        project_slug: str = None,
    ) -> str:
        """获取与当前任务最相关的历史上下文（优先同项目，全局补充）"""
        results = self.search_priority(
            current_input,
            top_k=top_k,
            agent_name=agent_name,
            project_slug=project_slug,
        )
        if not results:
            return ""

        scope = f"项目 [{project_slug}]" if project_slug else "全局"
        context = f"\n\n---\n## 历史相关任务（{scope}，项目优先 / 全局补充）\n\n"
        for i, r in enumerate(results, 1):
            src = r.get("project_slug") or "global"
            context += (
                f"### 相关记录 {i} (来源: {src}, 相似度: {r.get('score', 0):.2f})\n"
                f"{r['output'][:1000]}\n\n"
            )
        return context

    def _load_output_from_artifact(self, record: dict) -> str:
        """从 artifact_path 读取全量输出；失败则 fallback preview/旧字段"""
        artifact_path = (record.get("artifact_path") or "").strip()
        slug = record.get("project_slug", "")
        if artifact_path and slug:
            project_dir = _resolve_project_dir(slug)
            if project_dir:
                rel = artifact_path.replace("\\", "/").lstrip("/")
                if ".." not in rel.split("/"):
                    target = (project_dir / rel).resolve()
                    if str(target).startswith(str(project_dir.resolve())) and target.is_file():
                        try:
                            text = target.read_text(encoding="utf-8", errors="replace")
                            # 跳过自动生成的标题行
                            lines = text.split("\n", 2)
                            if len(lines) >= 3 and lines[0].startswith("# "):
                                return lines[2] if lines[1] == "" else "\n".join(lines[1:])
                            return text
                        except OSError:
                            pass
        if record.get("output"):
            return record["output"]
        preview = record.get("output_preview", "")
        if preview:
            return preview
        return ""

    def _remove_from_project_index(self, project_slug: str, task_id: str):
        if not project_slug or not task_id:
            return
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return
        index_path = project_dir / ".meta" / "conversations.json"
        if not index_path.exists():
            return
        try:
            items = json.loads(index_path.read_text(encoding="utf-8"))
            items = [i for i in items if i.get("task_id") != task_id]
            index_path.write_text(
                json.dumps(items, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:
            log.warning(f"项目索引清理失败 [{project_slug}]: {e}")

    def _delete_project_history_file(self, project_slug: str, task_id: str) -> bool:
        if not project_slug or not task_id:
            return False
        project_dir = _resolve_project_dir(project_slug)
        if not project_dir:
            return False
        path = project_dir / ".meta" / "history" / f"{task_id}.json"
        if path.exists():
            try:
                path.unlink()
                return True
            except OSError as e:
                log.warning(f"删除 history 文件失败 [{task_id}]: {e}")
        return False

    def _delete_from_project_chroma(self, project_slug: str, task_id: str) -> bool:
        collection = self._get_project_collection(project_slug)
        if collection is None:
            return False
        try:
            collection.delete(ids=[task_id])
            return True
        except Exception as e:
            log.warning(f"项目 Chroma 删除失败 [{project_slug}/{task_id}]: {e}")
            return False

    # ─── 删除 ────────────────────────────────────────
    def delete(self, task_id: str, project_slug: str = "") -> bool:
        """删除指定记录（全局 memory_db + 可选项目 history/chroma）"""
        ok = False
        slug = (project_slug or "").strip()

        if not slug and self._collection is not None:
            try:
                got = self._collection.get(ids=[task_id], include=["metadatas"])
                metas = got.get("metadatas") or []
                if metas and metas[0]:
                    slug = (metas[0].get("project_slug") or "").strip()
            except Exception:
                pass

        if self._collection is not None:
            try:
                self._collection.delete(ids=[task_id])
                ok = True
            except Exception as e:
                log.error(f"删除全局记忆失败: {e}")
        else:
            before = len(self._fallback)
            self._fallback = [
                i for i in self._fallback if i.get("task_id") != task_id
            ]
            if len(self._fallback) < before:
                self._save_fallback()
                ok = True

        if slug:
            self._delete_from_project_chroma(slug, task_id)
            self._delete_project_history_file(slug, task_id)
            self._remove_from_project_index(slug, task_id)

        if ok:
            log.info(f"记忆已删除: {task_id} (slug={slug or '-'})")
        return ok

    def purge_project(self, project_slug: str) -> dict:
        """按 project_slug 清理全局 memory_db 向量（删项目前调用）"""
        if not project_slug or ".." in project_slug:
            return {"deleted": 0, "error": "invalid slug"}

        deleted = 0
        if self._collection is not None:
            try:
                results = self._collection.get(
                    where={"project_slug": project_slug},
                    include=[],
                )
                ids = results.get("ids") or []
                if ids:
                    self._collection.delete(ids=ids)
                    deleted = len(ids)
            except Exception as e:
                log.error(f"purge 项目记忆失败 [{project_slug}]: {e}")
                return {"deleted": deleted, "error": str(e)}
        else:
            before = len(self._fallback)
            self._fallback = [
                i for i in self._fallback
                if i.get("project_slug") != project_slug
            ]
            deleted = before - len(self._fallback)
            if deleted:
                self._save_fallback()

        if project_slug in self._project_clients:
            self._project_clients.pop(project_slug, None)

        log.info(f"项目记忆已 purge: {project_slug} ({deleted} 条)")
        return {"deleted": deleted, "project_slug": project_slug}

    def _record_to_display(self, r: dict, max_output_chars: int = None) -> dict:
        """统一历史记录展示格式（兼容旧数据；优先 artifact_path 全量）"""
        agent = r.get("agent_name", "")
        stage = r.get("stage", "") or agent_to_stage(agent)
        ts = r.get("timestamp", "")
        task_id = r.get("task_id", "")
        project = r.get("project_name", "") or ""
        slug = r.get("project_slug", "") or ""
        content = r.get("output", "") or self._load_output_from_artifact(r)
        if not content:
            content = r.get("output_preview", "")
        if max_output_chars and len(content) > max_output_chars:
            content = content[:max_output_chars] + "\n\n…[内容已截断，完整输出见项目落盘或重新执行]"
        title = (
            r.get("input_preview")
            or r.get("input", "")[:80]
            or _STAGE_LABELS.get(stage, stage)
        )
        return {
            "id": task_id,
            "projectName": project,
            "projectSlug": slug,
            "stage": stage,
            "timestamp": ts,
            "title": title,
            "content": content,
            "agent": agent,
            # 兼容旧前端字段
            "task_id": task_id,
            "agent_name": agent,
            "output": content,
            "status": r.get("status", "done"),
            "duration_ms": r.get("duration_ms", 0),
            "completed_at": ts.split(" ")[-1] if ts else "",
        }

    # ─── 历史列表（兼容旧接口）────────────────────────
    def get_all_for_display(
        self,
        n: int = 100,
        project_slug: str = None,
        max_output_chars: int = 8000,
    ) -> List[dict]:
        """获取历史记录列表，格式兼容前端展示（可按项目过滤并截断输出）"""
        records = self.get_recent(n, project_slug=project_slug or None)
        return [self._record_to_display(r, max_output_chars=max_output_chars) for r in records]

    # ─── 统计 ────────────────────────────────────────
    def get_stats(self) -> dict:
        if self._collection is not None:
            try:
                total = self._collection.count()
            except Exception as e:
                log.warning(f"ChromaDB count 失败，尝试重建 collection: {e}")
                try:
                    self._collection = self._client.get_or_create_collection(
                        "conversation_history"
                    )
                    total = self._collection.count()
                except Exception as e2:
                    log.error(f"重建 conversation_history 失败: {e2}")
                    return {
                        "total_records": 0,
                        "storage": "chromadb_error",
                        "persist_dir": self.persist_dir,
                        "error": str(e2),
                    }
            return {
                "total_records": total,
                "storage": "chromadb",
                "persist_dir": self.persist_dir,
            }
        return {
            "total_records": len(self._fallback),
            "storage": "json_fallback",
            "persist_dir": str(self._fallback_file),
        }

    def clear(self):
        """清空记忆"""
        if self._collection is not None:
            self._client.delete_collection("conversation_history")
            self._collection = self._client.create_collection("conversation_history")
        else:
            self._fallback = []
            self._save_fallback()
        log.info("对话记忆已清空")
