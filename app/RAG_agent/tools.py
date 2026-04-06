"""
RAG Agent 工具集 — 封装三个核心检索工具

1. fetch_farmer_profile  → PostgreSQL (关联 basic/production/profile_result 表)
2. search_vector_db      → Milvus (agri_knowledge)
3. search_knowledge_graph→ Neo4j

✅ 修复：Neo4j 查询改用 COALESCE(n.name, n.title) 兼容 Source 节点，
   并支持双向 CONTAINS 匹配（关键词包含实体名 OR 实体名包含关键词）。
"""

import os
import json
import logging
from typing import Optional, List, Dict, Any

from dotenv import load_dotenv
from langchain_core.tools import tool
from pymilvus import connections, Collection, utility
from neo4j import GraphDatabase

load_dotenv()
logger = logging.getLogger(__name__)

# ============================================================
# 连接配置
# ============================================================
MILVUS_HOST       = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT       = os.getenv("MILVUS_PORT", "19530")
MILVUS_COLLECTION = os.getenv("MILVUS_COLLECTION", "agri_knowledge")
MILVUS_TOKEN      = os.getenv("MILVUS_TOKEN", "")

NEO4J_URI      = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")


# ============================================================
# DashScope Embedding 封装（兼容 text-embedding-v3）
# ============================================================
class DashScopeEmbeddingWrapper:
    """
    封装阿里云 DashScope text-embedding-v3 接口，
    替代 langchain_openai.OpenAIEmbeddings，解决请求格式不兼容问题。
    """

    def __init__(
        self,
        model: str = "text-embedding-v3",
        api_key: str = "",
        api_url: str = "",
    ):
        self.model = model
        self.api_key = api_key
        self.api_url = api_url.rstrip("/") if api_url else ""

    def _call_api(self, texts: List[str]) -> List[List[float]]:
        """调用 DashScope Embedding API"""
        import requests

        # DashScope 兼容 OpenAI 格式的端点
        url = self.api_url or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        url = url.rstrip("/") + "/embeddings"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "input": texts,
        }

        resp = requests.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        # 按 index 排序，确保顺序一致
        embeddings = sorted(data["data"], key=lambda x: x["index"])
        return [item["embedding"] for item in embeddings]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """批量文本向量化"""
        return self._call_api(texts)

    def embed_query(self, text: str) -> List[float]:
        """单条文本向量化"""
        return self._call_api([text])[0]


embeddings = DashScopeEmbeddingWrapper(
    model=os.getenv("EMBEDDING_MODEL_NAME", "text-embedding-v3"),
    api_key=os.getenv("EMBEDDING_API_KEY", ""),
    api_url=os.getenv("EMBEDDING_API_URL", ""),
)


# ============================================================
# 连接辅助函数
# ============================================================
def _get_milvus_connection():
    alias = "default"
    if not connections.has_connection(alias):
        params = {"alias": alias, "host": MILVUS_HOST, "port": MILVUS_PORT}
        if MILVUS_TOKEN:
            params["token"] = MILVUS_TOKEN
        connections.connect(**params)
    return alias


def _get_neo4j_driver():
    driver = GraphDatabase.driver(
        NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD)
    )
    return driver


# ============================================================
# Tool 1: 获取农户画像
# ============================================================
@tool
def fetch_farmer_profile(farmer_id: str) -> dict:
    """
    基于 farmer_basic, farmer_production, farmer_profile_result 表获取画像。
    """
    try:
        import psycopg2

        conn = psycopg2.connect(
            host=os.getenv("PG_HOST", "localhost"),
            port=os.getenv("PG_PORT", "5432"),
            database=os.getenv("PG_NAME", "agri_platform"),
            user=os.getenv("PG_USER", "postgres"),
            password=os.getenv("PG_PASSWORD", "password"),
        )
        cur = conn.cursor()

        sql = """
            SELECT 
                b.farmer_id, 
                b.name, 
                b.region, 
                p.main_crops, 
                r.weaknesses,
                r.experience_level
            FROM farmer_basic b
            LEFT JOIN farmer_production p ON b.farmer_id = p.farmer_id
            LEFT JOIN farmer_profile_result r ON b.farmer_id = r.farmer_id
            WHERE b.farmer_id = %s
            LIMIT 1
        """

        cur.execute(sql, (farmer_id,))
        row = cur.fetchone()
        cur.close()
        conn.close()

        if row is None:
            logger.warning(f"⚠️ 未找到农户 {farmer_id}")
            return _default_profile(farmer_id)

        fid = row[0]
        name = row[1]
        region = row[2]
        crops = row[3] if row[3] else []

        weak_topics = []
        if row[4]:
            if isinstance(row[4], list):
                weak_topics = row[4]
            elif isinstance(row[4], dict):
                weak_topics = list(row[4].values())
            else:
                weak_topics = [str(row[4])]

        # ── 详细日志：农户画像查询结果 ──
        logger.info("=" * 60)
        logger.info(f"👤 [PostgreSQL] 农户画像查询 farmer_id={farmer_id}")
        logger.info("-" * 60)
        logger.info(f"  farmer_id      : {fid}")
        logger.info(f"  name           : {name}")
        logger.info(f"  region         : {region}")
        logger.info(f"  main_crops     : {crops}")
        logger.info(f"  weaknesses     : {weak_topics}")
        logger.info(f"  experience_level: {row[5]}")
        logger.info("=" * 60)

        return {
            "farmer_id": fid,
            "name": name,
            "region": region,
            "crops": crops,
            "growth_stage": "未知",
            "soil_type": "未知",
            "recent_issues": [],
            "weak_topics": weak_topics,
            "experience_level": row[5]
        }

    except Exception as e:
        logger.error(f"❌ 获取画像失败: {e}")
        return _default_profile(farmer_id)


def _default_profile(farmer_id: str) -> dict:
    return {
        "farmer_id": farmer_id, "name": "未知", "region": "未知",
        "crops": [], "growth_stage": "未知", "soil_type": "未知",
        "recent_issues": [], "weak_topics": [],
    }


# ============================================================
# Tool 2: Milvus 向量检索
# ============================================================
@tool
def search_vector_db(
    query: str,
    top_k: int = 5,
    category_filter: Optional[str] = None,
) -> List[str]:
    """
    Milvus 检索: agri_knowledge
    """
    try:
        if query is None:
            return []
        query = str(query).strip()
        if not query:
            return []

        _get_milvus_connection()

        if not utility.has_collection(MILVUS_COLLECTION):
            return [f"[Error] Collection '{MILVUS_COLLECTION}' not found"]

        collection = Collection(name=MILVUS_COLLECTION)
        collection.load()

        # 使用 DashScope 封装，直接调用 embed_query
        query_vector = embeddings.embed_query(query)

        search_params = {
            "metric_type": "IP",
            "params": {"nprobe": 16},
        }

        # 确保 output_fields 包含动态字段 'text'
        results = collection.search(
            data=[query_vector],
            anns_field="embedding",
            param=search_params,
            limit=top_k,
            output_fields=["text", "article_id", "chunk_index"],
        )

        retrieved = []
        for hits in results:
            for hit in hits:
                # 获取动态字段 text
                text_content = hit.entity.get("text")
                if text_content is None:
                    text_content = ""

                article_id = hit.entity.get("article_id")
                chunk_index = hit.entity.get("chunk_index")
                score = hit.score

                # ── 详细日志：每条检索结果 ──
                logger.info(
                    f"  📄 [Milvus Hit] article_id={article_id} "
                    f"chunk_index={chunk_index} "
                    f"score={score:.4f} "
                    f"text_preview={text_content[:120]}..."
                )

                retrieved.append(
                    f"[ArticleID: {article_id} | 相似度: {score:.4f}]\n{text_content}"
                )

        logger.info(f"✅ Milvus 检索: '{query[:40]}...' -> {len(retrieved)} 条")
        return retrieved

    except Exception as e:
        logger.error(f"❌ Milvus 检索失败: {e}")
        # 返回空列表而不是错误字符串，避免污染 LLM 上下文
        return []


# ============================================================
# Tool 3: Neo4j 知识图谱检索
# ============================================================
@tool
def search_knowledge_graph(
    query: str,
    keywords: Optional[List[str]] = None,
    entity_types: Optional[List[str]] = None,
    max_depth: int = 2,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """
    Neo4j 检索 — 支持多关键词 OR 匹配

    ✅ 修复说明：
      1. 用 COALESCE(n.name, n.title, '') 兼容 Source 节点（用 title 而非 name）
      2. 双向 CONTAINS：关键词包含实体名 OR 实体名包含关键词
      3. toLower() 忽略大小写

    Args:
        query: 原始查询（作为 fallback）
        keywords: LLM 提取的关键词列表（优先使用）
        entity_types: 限定实体类型
        max_depth: 关系查询最大深度
        limit: 每个关键词的返回上限
    """
    try:
        # ── 确定搜索关键词 ──
        search_terms = []
        if keywords and len(keywords) > 0:
            search_terms = [k.strip() for k in keywords if k.strip()]
        if not search_terms:
            # fallback: 简单分词（按空格/逗号/问号等拆分）
            import re
            search_terms = [
                w for w in re.split(r'[，,。？?！!\s]+', query)
                if len(w) >= 2  # 至少2个字才有意义
            ]
        if not search_terms:
            search_terms = [query]

        logger.info(f"🔑 [Neo4j] 搜索关键词: {search_terms}")

        driver = _get_neo4j_driver()

        all_entity_res = []
        all_rel_res = []
        seen_entities = set()  # 去重
        seen_relations = set()

        with driver.session() as session:
            type_filter = ""
            if entity_types:
                safe_types = [t for t in entity_types if t.isalnum()]
                if safe_types:
                    type_filter = ":" + ":".join(safe_types)

            per_keyword_limit = max(limit // len(search_terms), 3)

            for kw in search_terms:
                params = {"q_str": kw, "limit": per_keyword_limit}

                # ✅ 修复：实体查询
                #   1. COALESCE(n.name, n.title, '') 兼容 Source（用 title）和其他节点（用 name）
                #   2. 双向 CONTAINS：实体名包含关键词 OR 关键词包含实体名
                #   3. toLower() 忽略大小写
                entity_cypher = f"""
                    MATCH (n{type_filter})
                    WITH n, COALESCE(n.name, n.title, '') AS node_name
                    WHERE node_name <> ''
                      AND (
                        toLower(node_name) CONTAINS toLower($q_str)
                        OR toLower($q_str) CONTAINS toLower(node_name)
                      )
                    RETURN node_name AS name, labels(n) AS types
                    LIMIT $limit
                """
                entity_res = session.run(
                    entity_cypher, parameters=params
                ).data()

                for e in entity_res:
                    key = e["name"]
                    if key and key not in seen_entities:
                        seen_entities.add(key)
                        all_entity_res.append(e)
                        logger.info(
                            f"  🔵 [Neo4j Entity] keyword='{kw}' "
                            f"name={e['name']} labels={e['types']}"
                        )

                # ✅ 修复：关系查询（同样的双属性 + 双向匹配）
                rel_cypher = f"""
                    MATCH (n)
                    WITH n, COALESCE(n.name, n.title, '') AS node_name
                    WHERE node_name <> ''
                      AND (
                        toLower(node_name) CONTAINS toLower($q_str)
                        OR toLower($q_str) CONTAINS toLower(node_name)
                      )
                    MATCH path = (n)-[r*1..{max_depth}]-(m)
                    RETURN node_name AS src,
                           [rel IN r | type(rel)] AS rels,
                           COALESCE(m.name, m.title, '') AS tgt,
                           labels(m) AS tgt_types
                    LIMIT $limit
                """
                rel_res = session.run(
                    rel_cypher, parameters=params
                ).data()

                for r in rel_res:
                    src = r['src'] or '?'
                    tgt = r['tgt'] or '?'
                    key = f"{src}->{tgt}"
                    if key not in seen_relations:
                        seen_relations.add(key)
                        all_rel_res.append(r)
                        logger.info(
                            f"  🔗 [Neo4j Relation] keyword='{kw}' "
                            f"{src} --{r['rels']}--> {tgt} "
                            f"(types={r.get('tgt_types', [])})"
                        )

        driver.close()

        results = []
        for e in all_entity_res:
            results.append({
                "type": "entity",
                "name": e["name"],
                "labels": e["types"],
                "desc": ""
            })
        for r in all_rel_res:
            results.append({
                "type": "relation",
                "source": r["src"],
                "relations": r["rels"],
                "target": r["tgt"],
                "target_types": r.get("tgt_types", [])
            })

        logger.info(
            f"✅ Neo4j 检索: {len(results)} 条结果 "
            f"(实体: {len(all_entity_res)}, 关系: {len(all_rel_res)}) "
            f"| 关键词: {search_terms}"
        )
        return results

    except Exception as e:
        logger.error(f"❌ Neo4j 检索失败: {e}")
        return []
