"""
RAG 知识库引擎 — 基于 ChromaDB 的文档向量化存储与语义检索
"""
import os, re, logging
from pathlib import Path
from uuid import uuid4
from typing import List, Optional

log = logging.getLogger("rag")

# ============================================================
# 轻量级中文分词 + TF-IDF 向量化（零外部依赖，开箱即用）
# ============================================================

class SimpleChineseEmbeddings:
    """轻量级中文嵌入：基于字符级 TF-IDF + 词汇特征"""

    def __init__(self):
        self._vocab = {}
        self._idf = {}

    def _tokenize(self, text: str) -> List[str]:
        """简单分词：中文按字符 + 2-gram，英文按单词"""
        tokens = []
        # 中文 2-gram
        chinese_chars = []
        for ch in text:
            if '一' <= ch <= '鿿' or '㐀' <= ch <= '䶿':
                chinese_chars.append(ch)
            else:
                if chinese_chars:
                    s = ''.join(chinese_chars)
                    for i in range(len(s) - 1):
                        tokens.append(s[i:i+2])
                    tokens.extend(chinese_chars)
                    chinese_chars = []
        if chinese_chars:
            s = ''.join(chinese_chars)
            for i in range(len(s) - 1):
                tokens.append(s[i:i+2])
            tokens.extend(chinese_chars)
        # 英文单词
        words = re.findall(r'[a-zA-Z]{2,}', text)
        tokens.extend(w.lower() for w in words)
        # 数字
        tokens.extend(re.findall(r'\d+', text))
        return tokens

    def _build_vocab(self, texts: List[str]):
        """构建词汇表"""
        df = {}
        for text in texts:
            seen = set()
            for token in self._tokenize(text):
                df[token] = df.get(token, 0) + 1
                if token not in seen:
                    seen.add(token)
        # IDF
        N = len(texts)
        for token, count in df.items():
            self._idf[token] = (N + 1) / (count + 1)  # smooth IDF

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """批量嵌入文档"""
        self._build_vocab(texts)
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        """嵌入查询"""
        return self._embed_one(text)

    def _embed_one(self, text: str) -> List[float]:
        """单文本嵌入"""
        tokens = self._tokenize(text)
        if not tokens:
            return [0.0] * 128
        # TF 向量
        tf = {}
        for t in tokens:
            tf[t] = tf.get(t, 0) + 1
        max_tf = max(tf.values()) if tf else 1
        # 构建稀疏向量并压缩到 128 维
        vec = [0.0] * 128
        for t, count in tf.items():
            h = hash(t) % 128
            weight = (count / max_tf) * (self._idf.get(t, 1.0))
            vec[h] += weight
        # 归一化
        norm = (sum(v * v for v in vec)) ** 0.5
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

# ============================================================
# ChromaDB 向量存储
# ============================================================

class RAGKnowledgeStore:
    """RAG 知识库：文档分块、向量化、语义检索"""

    def __init__(self, persist_dir: str = None):
        self.persist_dir = persist_dir or str(Path(__file__).parent.parent.parent / "knowledge_db")
        self.embeddings = SimpleChineseEmbeddings()
        self._client = None
        self._collection = None
        self._init_db()

    def _init_db(self):
        """初始化 ChromaDB"""
        try:
            import chromadb
            os.makedirs(self.persist_dir, exist_ok=True)
            self._client = chromadb.PersistentClient(path=self.persist_dir)
            self._collection = self._client.get_or_create_collection("enterprise_knowledge")
            count = self._collection.count()
            log.info(f"RAG 知识库已加载: {count} 条记录")
        except ImportError:
            log.warning("chromadb 未安装，使用内存存储")
            self._collection = None
            self._memory_docs = []

    # ---- 文档处理 ----

    def _chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 100) -> List[str]:
        """将长文本切分为重叠块"""
        if len(text) <= chunk_size:
            return [text]
        chunks = []
        start = 0
        while start < len(text):
            end = start + chunk_size
            # 尽量在句号/换行处断开
            if end < len(text):
                for sep in ['\n\n', '\n', '。', '；', '，', ' ']:
                    pos = text.rfind(sep, start, end)
                    if pos > start + chunk_size // 2:
                        end = pos + 1
                        break
            chunks.append(text[start:end].strip())
            start = end - overlap
        return [c for c in chunks if len(c) > 20]

    def add_document(self, content: str, metadata: dict = None) -> int:
        """添加文档到知识库，返回块数。metadata 可含 project_slug 用于项目级隔离"""
        chunks = self._chunk_text(content)
        if not chunks:
            return 0
        meta = dict(metadata or {})
        meta.setdefault("scope", "global" if not meta.get("project_slug") else "project")
        if self._collection is not None:
            # ChromaDB 存储
            ids = [str(uuid4()) for _ in chunks]
            metas = [{**meta, "chunk_index": i, "total_chunks": len(chunks)} for i in range(len(chunks))]
            embeddings = self.embeddings.embed_documents(chunks)
            self._collection.add(ids=ids, embeddings=embeddings, documents=chunks, metadatas=metas)
        else:
            # 内存存储
            for chunk in chunks:
                self._memory_docs.append({"content": chunk, "metadata": meta})
        log.info(f"RAG: 添加文档 ({len(chunks)} 块)")
        return len(chunks)

    @staticmethod
    def _build_where(project_slug: str = None, scope: str = None) -> dict:
        """ChromaDB where 过滤"""
        if project_slug:
            return {"project_slug": project_slug}
        if scope == "global":
            return {"scope": "global"}
        return None

    def search(
        self,
        query: str,
        top_k: int = 5,
        project_slug: str = None,
        include_global: bool = True,
    ) -> List[dict]:
        """语义搜索；project_slug 存在时优先/仅检索该项目文档"""
        if self._collection is not None:
            try:
                query_embedding = self.embeddings.embed_query(query)
                merged = []

                if project_slug:
                    pf = self._build_where(project_slug=project_slug)
                    pr = self._collection.query(
                        query_embeddings=[query_embedding],
                        n_results=top_k,
                        where=pf,
                    )
                    merged.extend(self._format_results(pr))

                if include_global or not project_slug:
                    gr = self._collection.query(
                        query_embeddings=[query_embedding],
                        n_results=top_k * 2,
                    )
                    for r in self._format_results(gr):
                        meta = r.get("metadata") or {}
                        ps = meta.get("project_slug") or ""
                        if not project_slug or not ps or ps == project_slug:
                            merged.append(r)

                # 去重 + 按分数排序
                seen = set()
                unique = []
                for r in sorted(merged, key=lambda x: x["score"], reverse=True):
                    key = r["content"][:80]
                    if key not in seen:
                        seen.add(key)
                        unique.append(r)
                return unique[:top_k]
            except Exception as e:
                log.error(f"搜索失败: {e}")
                return []
        else:
            query_embedding = self.embeddings.embed_query(query)
            results = []
            for doc in self._memory_docs:
                meta = doc.get("metadata", {})
                if project_slug and meta.get("project_slug") not in (project_slug, None):
                    if not include_global or meta.get("scope") != "global":
                        continue
                doc_embedding = self.embeddings.embed_query(doc["content"])
                score = sum(a * b for a, b in zip(query_embedding, doc_embedding))
                results.append({"content": doc["content"], "metadata": meta, "score": score})
            results.sort(key=lambda x: x["score"], reverse=True)
            return results[:top_k]

    @staticmethod
    def _format_results(results) -> List[dict]:
        return [
            {"content": doc, "metadata": meta, "score": 1 - dist if dist else 0}
            for doc, meta, dist in zip(
                results.get("documents", [[]])[0],
                results.get("metadatas", [[]])[0],
                results.get("distances", [[]])[0],
            )
        ]

    def search_legacy(self, query: str, top_k: int = 5) -> List[dict]:
        """兼容旧接口：无项目过滤"""
        return self.search(query, top_k=top_k)

    def get_context(
        self,
        query: str,
        top_k: int = 3,
        project_slug: str = None,
        include_global: bool = True,
    ) -> str:
        """获取搜索上下文（用于注入智能体）"""
        results = self.search(
            query, top_k, project_slug=project_slug, include_global=include_global,
        )
        if not results:
            return ""
        context = "## 相关知识库检索结果\n\n"
        for i, r in enumerate(results, 1):
            context += f"### 结果 {i} (相关度: {r['score']:.2f})\n{r['content'][:800]}\n\n"
        return context

    def get_stats(self) -> dict:
        """获取知识库统计"""
        if self._collection is not None:
            try:
                count = self._collection.count()
            except Exception as e:
                log.warning(f"RAG ChromaDB count 失败，尝试重建 collection: {e}")
                try:
                    self._collection = self._client.get_or_create_collection(
                        "enterprise_knowledge"
                    )
                    count = self._collection.count()
                except Exception as e2:
                    log.error(f"重建 enterprise_knowledge 失败: {e2}")
                    return {
                        "total_chunks": 0,
                        "persist_dir": self.persist_dir,
                        "error": str(e2),
                    }
        else:
            count = len(self._memory_docs)
        return {"total_chunks": count, "persist_dir": self.persist_dir}

    def delete_by_doc_id(self, doc_id: str, source_name: str = "") -> int:
        """按 doc_id 或 source 文件名删除 RAG chunks"""
        deleted = 0
        if self._collection is not None:
            ids_to_delete: List[str] = []
            try:
                if doc_id:
                    got = self._collection.get(where={"doc_id": doc_id}, include=[])
                    ids_to_delete.extend(got.get("ids") or [])
            except Exception:
                pass
            if not ids_to_delete and source_name:
                try:
                    got = self._collection.get(where={"source": source_name}, include=[])
                    ids_to_delete.extend(got.get("ids") or [])
                except Exception:
                    pass
            if ids_to_delete:
                self._collection.delete(ids=list(set(ids_to_delete)))
                deleted = len(set(ids_to_delete))
        else:
            before = len(self._memory_docs)
            self._memory_docs = [
                d for d in self._memory_docs
                if (d.get("metadata") or {}).get("doc_id") != doc_id
                and (d.get("metadata") or {}).get("source") != source_name
            ]
            deleted = before - len(self._memory_docs)
        if deleted:
            log.info(f"RAG: 删除文档 chunks doc_id={doc_id} ({deleted} 块)")
        return deleted

    def clear(self):
        """清空知识库"""
        if self._collection is not None:
            self._client.delete_collection("enterprise_knowledge")
            self._collection = self._client.create_collection("enterprise_knowledge")
        else:
            self._memory_docs = []
        log.info("RAG 知识库已清空")