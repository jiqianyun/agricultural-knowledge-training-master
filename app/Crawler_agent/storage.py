"""
💾 SQLite 持久化存储 - storage.py (增强版)

增强功能：
1. ⭐ 重试机制支持
2. ⭐ PDF链接单独记录
3. ⭐ 增强的统计功能
4. ⭐ 支持恢复 saved_articles
"""
import sqlite3
import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple
from contextlib import contextmanager

from loguru import logger

from utils import (
    generate_url_hash,
    generate_content_hash,
    extract_domain
)


class CrawlerStorage:
    """
    爬虫持久化存储 (增强版)

    增强功能：
    1. 重试机制支持
    2. PDF链接记录
    3. 完整的文章恢复
    """

    def __init__(self, db_path: Path, task_id: str = None):
        self.db_path = db_path
        self.task_id = task_id or datetime.now().strftime("%Y%m%d_%H%M%S")

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

        logger.info(f"💾 存储初始化: {self.db_path} (任务: {self.task_id})")

    @contextmanager
    def _get_conn(self):
        """获取数据库连接"""
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def _init_db(self):
        """初始化数据库表"""
        with self._get_conn() as conn:
            cursor = conn.cursor()

            # 任务表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    keywords TEXT,
                    target_count INTEGER DEFAULT 50,
                    current_count INTEGER DEFAULT 0,
                    iteration INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'running',
                    created_at TEXT,
                    updated_at TEXT,
                    state_snapshot TEXT
                )
            """)

            # URL表 - 增加 retry_count 字段
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS urls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    url_hash TEXT NOT NULL,
                    title TEXT,
                    status TEXT DEFAULT 'pending',
                    priority INTEGER DEFAULT 50,
                    depth INTEGER DEFAULT 0,
                    retry_count INTEGER DEFAULT 0,
                    source TEXT,
                    search_query TEXT,
                    domain TEXT,
                    parent_url TEXT,
                    error TEXT,
                    created_at TEXT,
                    visited_at TEXT,
                    UNIQUE(task_id, url_hash)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_urls_task_status ON urls(task_id, status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_urls_priority ON urls(task_id, status, priority DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_urls_search_query ON urls(task_id, search_query, status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_urls_depth ON urls(task_id, status, depth)")

            # 检查并添加列（兼容旧数据库）
            self._ensure_column(cursor, "urls", "depth", "INTEGER DEFAULT 0")
            self._ensure_column(cursor, "urls", "parent_url", "TEXT")
            self._ensure_column(cursor, "urls", "retry_count", "INTEGER DEFAULT 0")

            # 文章表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    url_hash TEXT NOT NULL,
                    title TEXT,
                    content TEXT,
                    content_hash TEXT NOT NULL,
                    word_count INTEGER,
                    relevance_score REAL,
                    quality_score REAL,
                    overall_score REAL,
                    domain TEXT,
                    source TEXT,
                    depth INTEGER DEFAULT 0,
                    saved_at TEXT,
                    UNIQUE(task_id, url_hash),
                    UNIQUE(task_id, content_hash)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_task ON articles(task_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_content_hash ON articles(task_id, content_hash)")

            # 搜索词表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS search_queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    query TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    results_count INTEGER DEFAULT 0,
                    high_priority_count INTEGER DEFAULT 0,
                    source TEXT DEFAULT 'initial',
                    used_at TEXT,
                    UNIQUE(task_id, query)
                )
            """)
            
            # 检查并添加 source 列
            self._ensure_column(cursor, "search_queries", "source", "TEXT DEFAULT 'initial'")

            # 内容哈希表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS content_hashes (
                    task_id TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    url TEXT,
                    created_at TEXT,
                    PRIMARY KEY(task_id, content_hash)
                )
            """)

            # ⭐ PDF链接表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pdf_urls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    url_hash TEXT NOT NULL,
                    title TEXT,
                    priority INTEGER DEFAULT 50,
                    source TEXT,
                    status TEXT DEFAULT 'pending',
                    added_at TEXT,
                    UNIQUE(task_id, url_hash)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_pdf_urls_task ON pdf_urls(task_id)")

            logger.debug("数据库表初始化完成")

    def _ensure_column(self, cursor, table: str, column: str, definition: str):
        """确保列存在"""
        try:
            cursor.execute(f"SELECT {column} FROM {table} LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            logger.info(f"📋 已为 {table} 表添加 {column} 列")

    # ==========================================================================
    # 任务管理
    # ==========================================================================

    def create_task(self, topic: str, keywords: List[str], target_count: int) -> str:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            now = datetime.now().isoformat()

            cursor.execute("""
                INSERT OR REPLACE INTO tasks 
                (task_id, topic, keywords, target_count, current_count, iteration, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, 0, 0, 'running', ?, ?)
            """, (self.task_id, topic, json.dumps(keywords, ensure_ascii=False), target_count, now, now))

            logger.info(f"📝 创建任务: {self.task_id} - {topic}")
            return self.task_id

    def get_task(self, task_id: str = None) -> Optional[Dict]:
        task_id = task_id or self.task_id
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
            row = cursor.fetchone()
            if row:
                return dict(row)
        return None

    def update_task_progress(self, current_count: int, iteration: int):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE tasks SET current_count = ?, iteration = ?, updated_at = ?
                WHERE task_id = ?
            """, (current_count, iteration, datetime.now().isoformat(), self.task_id))

    def save_state_snapshot(self, state_dict: Dict):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE tasks SET state_snapshot = ?, updated_at = ?
                WHERE task_id = ?
            """, (json.dumps(state_dict, ensure_ascii=False), datetime.now().isoformat(), self.task_id))

    def load_state_snapshot(self) -> Optional[Dict]:
        task = self.get_task()
        if task and task.get('state_snapshot'):
            return json.loads(task['state_snapshot'])
        return None

    def mark_task_completed(self):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE tasks SET status = 'completed', updated_at = ?
                WHERE task_id = ?
            """, (datetime.now().isoformat(), self.task_id))

    def list_tasks(self, status: str = None) -> List[Dict]:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            if status:
                cursor.execute("SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC", (status,))
            else:
                cursor.execute("SELECT * FROM tasks ORDER BY created_at DESC")
            return [dict(row) for row in cursor.fetchall()]

    # ==========================================================================
    # URL 管理（增强版）
    # ==========================================================================

    def add_urls(self, urls: List[Dict], source: str = "search") -> Tuple[int, int]:
        """
        批量添加URL

        Returns:
            Tuple[int, int]: (新增数量, 跳过重复数量)
        """
        added = 0
        skipped = 0
        now = datetime.now().isoformat()

        with self._get_conn() as conn:
            cursor = conn.cursor()

            for item in urls:
                url = item.get("url", item) if isinstance(item, dict) else item
                title = item.get("title", "") if isinstance(item, dict) else ""
                priority = item.get("priority", 50) if isinstance(item, dict) else 50
                depth = item.get("depth", 0) if isinstance(item, dict) else 0
                search_query = item.get("search_query", source) if isinstance(item, dict) else source
                parent_url = item.get("parent_url", "") if isinstance(item, dict) else ""

                url_hash = generate_url_hash(url)
                domain = extract_domain(url)

                try:
                    cursor.execute("""
                        INSERT OR IGNORE INTO urls 
                        (task_id, url, url_hash, title, status, priority, depth, retry_count, source, search_query, domain, parent_url, created_at)
                        VALUES (?, ?, ?, ?, 'pending', ?, ?, 0, ?, ?, ?, ?, ?)
                    """, (self.task_id, url, url_hash, title, priority, depth, source, search_query, domain, parent_url, now))

                    if cursor.rowcount > 0:
                        added += 1
                    else:
                        skipped += 1
                except sqlite3.IntegrityError:
                    skipped += 1

        if added > 0 or skipped > 0:
            logger.debug(f"📥 URL添加: 新增={added}, 跳过重复={skipped} (来源: {source})")

        return added, skipped

    def pop_and_mark_fetching(self, limit: int = 5, priority_level: str = "all") -> List[Dict]:
        """获取URL并标记为fetching"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            now = datetime.now().isoformat()

            if priority_level == "high":
                priority_condition = "AND priority >= 80"
            elif priority_level == "medium":
                priority_condition = "AND priority >= 50 AND priority < 80"
            elif priority_level == "low":
                priority_condition = "AND priority < 50"
            else:
                priority_condition = ""

            cursor.execute(f"""
                SELECT id, url, title, priority, depth, domain, source, search_query, parent_url, retry_count
                FROM urls 
                WHERE task_id = ? AND status IN ('pending', 'retry') {priority_condition}
                ORDER BY priority DESC, depth ASC, retry_count ASC, created_at ASC
                LIMIT ?
            """, (self.task_id, limit))

            rows = cursor.fetchall()

            if not rows:
                return []

            url_ids = [row['id'] for row in rows]
            placeholders = ','.join('?' * len(url_ids))
            cursor.execute(f"""
                UPDATE urls SET status = 'fetching', visited_at = ?
                WHERE id IN ({placeholders})
            """, [now] + url_ids)

            logger.debug(f"📤 获取 {len(rows)} 个URL并标记为 fetching (priority: {priority_level})")

            return [dict(row) for row in rows]

    def mark_url_for_retry(self, url: str, retry_count: int):
        """⭐ 标记URL为重试状态"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE urls SET status = 'retry', retry_count = ?
                WHERE task_id = ? AND url_hash = ?
            """, (retry_count, self.task_id, generate_url_hash(url)))
            logger.debug(f"🔄 URL标记为重试 (第{retry_count}次): {url[:50]}...")

    def get_url_info(self, url: str) -> Optional[Dict]:
        """获取URL详细信息"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT url, title, status, priority, depth, domain, source, search_query, parent_url, retry_count
                FROM urls 
                WHERE task_id = ? AND url_hash = ?
            """, (self.task_id, generate_url_hash(url)))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_pending_urls(self, limit: int = 5, min_priority: int = 0) -> List[Dict]:
        """获取待处理URL"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT url, title, priority, depth, domain, source, retry_count
                FROM urls 
                WHERE task_id = ? AND status IN ('pending', 'retry') AND priority >= ?
                ORDER BY priority DESC, depth ASC, retry_count ASC, created_at ASC
                LIMIT ?
            """, (self.task_id, min_priority, limit))

            return [dict(row) for row in cursor.fetchall()]

    def get_pending_urls_by_priority(self, priority_level: str, limit: int = 5) -> List[Dict]:
        """按优先级级别获取待处理URL"""
        with self._get_conn() as conn:
            cursor = conn.cursor()

            if priority_level == "high":
                condition = "priority >= 80"
            elif priority_level == "medium":
                condition = "priority >= 50 AND priority < 80"
            elif priority_level == "low":
                condition = "priority < 50"
            else:
                condition = "1=1"

            cursor.execute(f"""
                SELECT url, title, priority, depth, domain, source, search_query, retry_count
                FROM urls 
                WHERE task_id = ? AND status IN ('pending', 'retry') AND {condition}
                ORDER BY priority DESC, depth ASC, retry_count ASC, created_at ASC
                LIMIT ?
            """, (self.task_id, limit))

            return [dict(row) for row in cursor.fetchall()]

    def get_pending_count_by_query(self, search_query: str, min_priority: int = 0) -> int:
        """获取指定搜索词的待处理URL数量"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM urls 
                WHERE task_id = ? AND search_query = ? AND status IN ('pending', 'retry') AND priority >= ?
            """, (self.task_id, search_query, min_priority))
            return cursor.fetchone()[0]

    def mark_url_visited(self, url: str):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE urls SET status = 'visited', visited_at = ?
                WHERE task_id = ? AND url_hash = ?
            """, (datetime.now().isoformat(), self.task_id, generate_url_hash(url)))

    def mark_url_failed(self, url: str, error: str):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE urls SET status = 'failed', error = ?, visited_at = ?
                WHERE task_id = ? AND url_hash = ?
            """, (error[:500], datetime.now().isoformat(), self.task_id, generate_url_hash(url)))

    def mark_url_saved(self, url: str):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE urls SET status = 'saved', visited_at = ?
                WHERE task_id = ? AND url_hash = ?
            """, (datetime.now().isoformat(), self.task_id, generate_url_hash(url)))

    def is_url_visited(self, url: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 1 FROM urls 
                WHERE task_id = ? AND url_hash = ? AND status NOT IN ('pending', 'retry')
            """, (self.task_id, generate_url_hash(url)))
            return cursor.fetchone() is not None

    def is_url_exists(self, url: str) -> bool:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 1 FROM urls WHERE task_id = ? AND url_hash = ?
            """, (self.task_id, generate_url_hash(url)))
            return cursor.fetchone() is not None

    def get_url_stats(self) -> Dict:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT status, COUNT(*) as count
                FROM urls WHERE task_id = ?
                GROUP BY status
            """, (self.task_id,))

            stats = {"pending": 0, "fetching": 0, "visited": 0, "failed": 0, "saved": 0, "retry": 0, "total": 0}
            for row in cursor.fetchall():
                stats[row['status']] = row['count']
                stats['total'] += row['count']

            return stats

    def get_depth_distribution(self, status: str = None) -> Dict[int, int]:
        """
        获取URL的深度分布

        Args:
            status: URL状态过滤，如 'pending', 'saved', None表示全部

        Returns:
            Dict[int, int]: {depth: count}
        """
        with self._get_conn() as conn:
            cursor = conn.cursor()

            if status == 'pending':
                cursor.execute("""
                    SELECT depth, COUNT(*) as count
                    FROM urls WHERE task_id = ? AND status IN ('pending', 'retry')
                    GROUP BY depth
                    ORDER BY depth
                """, (self.task_id,))
            elif status:
                cursor.execute("""
                    SELECT depth, COUNT(*) as count
                    FROM urls WHERE task_id = ? AND status = ?
                    GROUP BY depth
                    ORDER BY depth
                """, (self.task_id, status))
            else:
                cursor.execute("""
                    SELECT depth, COUNT(*) as count
                    FROM urls WHERE task_id = ?
                    GROUP BY depth
                    ORDER BY depth
                """, (self.task_id,))

            dist = {}
            for row in cursor.fetchall():
                dist[row['depth']] = row['count']

            return dist

    def get_priority_distribution(self) -> Dict:
        """获取待处理URL的优先级分布"""
        with self._get_conn() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT 
                    CASE 
                        WHEN priority >= 80 THEN 'high'
                        WHEN priority >= 50 THEN 'medium'
                        ELSE 'low'
                    END as level,
                    COUNT(*) as count
                FROM urls 
                WHERE task_id = ? AND status IN ('pending', 'retry')
                GROUP BY level
            """, (self.task_id,))

            dist = {"high": 0, "medium": 0, "low": 0}
            for row in cursor.fetchall():
                dist[row['level']] = row['count']

            # 获取高优先级URL预览
            cursor.execute("""
                SELECT url, title, priority, depth, domain, search_query
                FROM urls 
                WHERE task_id = ? AND status IN ('pending', 'retry') AND priority >= 80
                ORDER BY priority DESC, depth ASC
                LIMIT 5
            """, (self.task_id,))
            dist["high_urls"] = [dict(row) for row in cursor.fetchall()]

            # 获取中优先级URL预览
            cursor.execute("""
                SELECT url, title, priority, depth, domain
                FROM urls 
                WHERE task_id = ? AND status IN ('pending', 'retry') AND priority >= 50 AND priority < 80
                ORDER BY priority DESC, depth ASC
                LIMIT 3
            """, (self.task_id,))
            dist["medium_urls"] = [dict(row) for row in cursor.fetchall()]

            return dist

    def reset_fetching_to_pending(self):
        """将所有fetching状态重置为pending"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE urls SET status = 'pending'
                WHERE task_id = ? AND status = 'fetching'
            """, (self.task_id,))
            count = cursor.rowcount
            if count > 0:
                logger.info(f"🔄 重置 {count} 个 fetching 状态的URL为 pending")
            return count

    def get_retry_stats(self) -> Dict:
        """⭐ 获取重试统计"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT retry_count, COUNT(*) as count
                FROM urls WHERE task_id = ? AND retry_count > 0
                GROUP BY retry_count
            """, (self.task_id,))

            stats = {}
            for row in cursor.fetchall():
                stats[f"retry_{row['retry_count']}"] = row['count']

            return stats

    # ==========================================================================
    # PDF链接管理
    # ==========================================================================

    def add_pdf_url(self, url: str, title: str, priority: int, source: str):
        """⭐ 添加PDF链接"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            url_hash = generate_url_hash(url)
            now = datetime.now().isoformat()

            try:
                cursor.execute("""
                    INSERT OR IGNORE INTO pdf_urls 
                    (task_id, url, url_hash, title, priority, source, status, added_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """, (self.task_id, url, url_hash, title, priority, source, now))

                if cursor.rowcount > 0:
                    logger.debug(f"📄 添加PDF链接: {url[:50]}...")
            except sqlite3.IntegrityError:
                pass

    def get_pdf_urls(self, status: str = None, limit: int = None) -> List[Dict]:
        """获取PDF链接"""
        with self._get_conn() as conn:
            cursor = conn.cursor()

            query = "SELECT * FROM pdf_urls WHERE task_id = ?"
            params = [self.task_id]

            if status:
                query += " AND status = ?"
                params.append(status)

            query += " ORDER BY priority DESC, added_at ASC"

            if limit:
                query += f" LIMIT {limit}"

            cursor.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def get_pdf_count(self) -> int:
        """获取PDF链接数量"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM pdf_urls WHERE task_id = ?", (self.task_id,))
            return cursor.fetchone()[0]

    # ==========================================================================
    # 文章管理（增强版）
    # ==========================================================================

    def is_content_duplicate(self, content: str) -> Tuple[bool, Optional[str]]:
        """检查内容是否重复"""
        content_hash = generate_content_hash(content)

        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT url FROM content_hashes
                WHERE task_id = ? AND content_hash = ?
            """, (self.task_id, content_hash))
            row = cursor.fetchone()

            if row:
                return True, row['url']
            return False, None

    def save_article(
        self,
        url: str,
        title: str,
        content: str,
        relevance_score: float = 0.0,
        quality_score: float = 0.0,
        overall_score: float = 0.0,
        source: str = "",
        depth: int = 0
    ) -> Tuple[bool, str]:
        """保存文章"""
        url_hash = generate_url_hash(url)
        content_hash = generate_content_hash(content)
        domain = extract_domain(url)
        now = datetime.now().isoformat()

        with self._get_conn() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT 1 FROM articles WHERE task_id = ? AND url_hash = ?
            """, (self.task_id, url_hash))
            if cursor.fetchone():
                return False, "URL已保存"

            cursor.execute("""
                SELECT url FROM content_hashes WHERE task_id = ? AND content_hash = ?
            """, (self.task_id, content_hash))
            row = cursor.fetchone()
            if row:
                return False, f"内容重复，与 {row['url'][:50]}... 相同"

            try:
                cursor.execute("""
                    INSERT INTO articles 
                    (task_id, url, url_hash, title, content, content_hash, word_count,
                     relevance_score, quality_score, overall_score, domain, source, depth, saved_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    self.task_id, url, url_hash, title, content, content_hash, len(content),
                    relevance_score, quality_score, overall_score, domain, source, depth, now
                ))

                cursor.execute("""
                    INSERT OR IGNORE INTO content_hashes (task_id, content_hash, url, created_at)
                    VALUES (?, ?, ?, ?)
                """, (self.task_id, content_hash, url, now))

                cursor.execute("""
                    UPDATE urls SET status = 'saved' WHERE task_id = ? AND url_hash = ?
                """, (self.task_id, url_hash))

                return True, "保存成功"

            except sqlite3.IntegrityError as e:
                return False, f"保存失败: {str(e)}"

    def get_saved_articles(self, limit: int = None, include_content: bool = False) -> List[Dict]:
        """⭐ 获取已保存的文章（支持包含内容）"""
        with self._get_conn() as conn:
            cursor = conn.cursor()

            if include_content:
                query = """
                    SELECT url, title, content, word_count, overall_score as score, 
                           relevance_score, quality_score, domain, depth, saved_at
                    FROM articles WHERE task_id = ?
                    ORDER BY saved_at DESC
                """
            else:
                query = """
                    SELECT url, title, word_count, overall_score as score, 
                           relevance_score, quality_score, domain, depth, saved_at
                    FROM articles WHERE task_id = ?
                    ORDER BY saved_at DESC
                """

            if limit:
                query += f" LIMIT {limit}"

            cursor.execute(query, (self.task_id,))
            return [dict(row) for row in cursor.fetchall()]

    def get_article_count(self) -> int:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM articles WHERE task_id = ?
            """, (self.task_id,))
            return cursor.fetchone()[0]

    def get_article_with_content(self, url: str) -> Optional[Dict]:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM articles WHERE task_id = ? AND url_hash = ?
            """, (self.task_id, generate_url_hash(url)))
            row = cursor.fetchone()
            return dict(row) if row else None

    def export_articles(self, output_path: Path, include_content: bool = True):
        with self._get_conn() as conn:
            cursor = conn.cursor()

            if include_content:
                cursor.execute("""
                    SELECT url, title, content, word_count, overall_score, domain, depth, saved_at
                    FROM articles WHERE task_id = ?
                """, (self.task_id,))
            else:
                cursor.execute("""
                    SELECT url, title, word_count, overall_score, domain, depth, saved_at
                    FROM articles WHERE task_id = ?
                """, (self.task_id,))

            with open(output_path, 'w', encoding='utf-8') as f:
                for row in cursor.fetchall():
                    f.write(json.dumps(dict(row), ensure_ascii=False) + '\n')

        logger.info(f"📤 导出文章到: {output_path}")

    def get_evaluation_stats(self) -> Dict:
        """
        ⭐ 获取评估统计（增强版）

        Returns:
            包含通过率、平均分数等统计信息
        """
        with self._get_conn() as conn:
            cursor = conn.cursor()

            # 已保存文章的统计
            cursor.execute("""
                SELECT 
                    COUNT(*) as total,
                    AVG(relevance_score) as avg_relevance,
                    AVG(quality_score) as avg_quality,
                    AVG(overall_score) as avg_overall,
                    MIN(overall_score) as min_score,
                    MAX(overall_score) as max_score
                FROM articles WHERE task_id = ?
            """, (self.task_id,))

            row = cursor.fetchone()
            saved_count = row['total'] or 0

            # 获取已访问（被评估过）的URL数量
            cursor.execute("""
                SELECT COUNT(*) as count FROM urls 
                WHERE task_id = ? AND status IN ('visited', 'saved', 'failed')
            """, (self.task_id,))
            evaluated_count = cursor.fetchone()['count'] or 0

            # 计算通过率
            pass_rate = (saved_count / evaluated_count * 100) if evaluated_count > 0 else 0.0
            rejected_count = evaluated_count - saved_count

            return {
                "total_saved": saved_count,
                "total_evaluated": evaluated_count,
                "total_rejected": rejected_count,
                "pass_rate": round(pass_rate, 1),
                "avg_relevance": round(row['avg_relevance'] or 0, 3),
                "avg_quality": round(row['avg_quality'] or 0, 3),
                "avg_overall": round(row['avg_overall'] or 0, 3),
                "min_score": round(row['min_score'] or 0, 3),
                "max_score": round(row['max_score'] or 0, 3),
            }

    def get_saved_articles_depth_distribution(self) -> Dict[int, int]:
        """
        ⭐ 获取已保存文章的深度分布

        Returns:
            Dict[int, int]: {depth: count}
        """
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT depth, COUNT(*) as count
                FROM articles WHERE task_id = ?
                GROUP BY depth
                ORDER BY depth
            """, (self.task_id,))

            dist = {}
            for row in cursor.fetchall():
                dist[row['depth']] = row['count']

            return dist

    def get_saved_articles_domain_distribution(self) -> Dict[str, int]:
        """
        ⭐ 获取已保存文章的域名分布

        Returns:
            Dict[str, int]: {domain: count}，按数量降序排列
        """
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT domain, COUNT(*) as count
                FROM articles WHERE task_id = ?
                GROUP BY domain
                ORDER BY count DESC
            """, (self.task_id,))

            dist = {}
            for row in cursor.fetchall():
                domain = row['domain'] or 'unknown'
                dist[domain] = row['count']

            return dist

    # ==========================================================================
    # 搜索词管理（增强版）
    # ==========================================================================

    def add_search_queries(self, queries: List[str], source: str = "initial") -> int:
        """添加搜索词"""
        added = 0
        with self._get_conn() as conn:
            cursor = conn.cursor()
            for query in queries:
                try:
                    cursor.execute("""
                        INSERT OR IGNORE INTO search_queries (task_id, query, status, source)
                        VALUES (?, ?, 'pending', ?)
                    """, (self.task_id, query, source))
                    if cursor.rowcount > 0:
                        added += 1
                except:
                    pass

        logger.debug(f"📝 新增 {added} 个搜索词 (来源: {source})")
        return added

    def get_pending_queries(self, limit: int = None) -> List[str]:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            query = """
                SELECT query FROM search_queries 
                WHERE task_id = ? AND status = 'pending'
                ORDER BY id ASC
            """
            if limit:
                query += f" LIMIT {limit}"

            cursor.execute(query, (self.task_id,))
            return [row['query'] for row in cursor.fetchall()]

    def mark_query_used(self, query: str, results_count: int = 0):
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE search_queries 
                SET status = 'used', results_count = ?, used_at = ?
                WHERE task_id = ? AND query = ?
            """, (results_count, datetime.now().isoformat(), self.task_id, query))

    def get_next_query(self) -> Optional[str]:
        queries = self.get_pending_queries(limit=1)
        return queries[0] if queries else None

    def get_query_stats(self) -> Dict:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT status, COUNT(*) as count
                FROM search_queries WHERE task_id = ?
                GROUP BY status
            """, (self.task_id,))

            stats = {"pending": 0, "used": 0, "total": 0}
            for row in cursor.fetchall():
                stats[row['status']] = row['count']
                stats['total'] += row['count']

            return stats

    def get_all_queries(self) -> List[Dict]:
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT query, status, results_count, source, used_at
                FROM search_queries WHERE task_id = ?
                ORDER BY id ASC
            """, (self.task_id,))
            return [dict(row) for row in cursor.fetchall()]

    def get_used_queries(self) -> List[str]:
        """获取已使用的搜索词"""
        with self._get_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT query FROM search_queries 
                WHERE task_id = ? AND status = 'used'
                ORDER BY used_at ASC
            """, (self.task_id,))
            return [row['query'] for row in cursor.fetchall()]

    # ==========================================================================
    # 统计与报告（增强版）
    # ==========================================================================

    def get_full_stats(self) -> Dict:
        """获取完整统计（增强版）"""
        url_stats = self.get_url_stats()
        query_stats = self.get_query_stats()
        article_count = self.get_article_count()
        depth_dist_all = self.get_depth_distribution()
        depth_dist_pending = self.get_depth_distribution(status='pending')
        retry_stats = self.get_retry_stats()
        eval_stats = self.get_evaluation_stats()
        pdf_count = self.get_pdf_count()
        task = self.get_task()
        priority_dist = self.get_priority_distribution()
        saved_depth_dist = self.get_saved_articles_depth_distribution()
        saved_domain_dist = self.get_saved_articles_domain_distribution()

        return {
            "task_id": self.task_id,
            "topic": task.get("topic") if task else "",
            "target": task.get("target_count", 0) if task else 0,
            "saved": article_count,
            "urls": url_stats,
            "queries": query_stats,
            "depth_distribution": depth_dist_all,
            "pending_depth_distribution": depth_dist_pending,
            "pending_priority_distribution": priority_dist,
            "saved_depth_distribution": saved_depth_dist,
            "saved_domain_distribution": saved_domain_dist,
            "retry_stats": retry_stats,
            "evaluation": eval_stats,
            "pdf_count": pdf_count,
            "status": task.get("status") if task else "unknown"
        }

    def generate_report(self) -> Dict:
        """生成报告"""
        stats = self.get_full_stats()
        articles = self.get_saved_articles()
        queries = self.get_all_queries()
        pdf_urls = self.get_pdf_urls()

        return {
            "stats": stats,
            "articles": articles,
            "queries": queries,
            "pdf_urls": pdf_urls,
            "generated_at": datetime.now().isoformat()
        }


# ==============================================================================
# 便捷函数
# ==============================================================================

def resume_task(db_path: Path, task_id: str) -> Optional[CrawlerStorage]:
    storage = CrawlerStorage(db_path, task_id)
    task = storage.get_task()

    if task:
        storage.reset_fetching_to_pending()

        logger.info(f"🔄 恢复任务: {task_id}")
        logger.info(f"   主题: {task.get('topic')}")
        logger.info(f"   进度: {task.get('current_count')}/{task.get('target_count')}")
        return storage

    return None


def list_all_tasks(db_path: Path) -> List[Dict]:
    if not db_path.exists():
        return []

    storage = CrawlerStorage(db_path, "temp")
    return storage.list_tasks()
