"""
📦 数据结构定义 - schemas.py (动态自适应版)

重构内容：
1. ⭐ 新增 bad_queries 字段，记录转化率为 0 的搜索词
2. ⭐ 新增 SAFETY_MAX_ITERATIONS 安全熔断值
3. ⭐ 保留原有 depth、pop_pending 等功能
"""
from datetime import datetime
from typing import List, Dict, Set, Optional, Any, Tuple
from pydantic import BaseModel, Field
from enum import Enum

# 导入统一的工具函数
from utils import (
    generate_url_hash,
    generate_content_hash,
    extract_domain,
    should_crawl_deeper,
    calculate_child_priority
)

# ⭐ 安全熔断值：防止死循环，但不再作为业务停止条件
SAFETY_MAX_ITERATIONS = 500


class SearchEngine(str, Enum):
    """搜索引擎"""
    BAIDU = "baidu"
    BING = "bing"
    ALL = "all"


class URLStatus(str, Enum):
    """URL状态"""
    PENDING = "pending"
    FETCHING = "fetching"
    VISITED = "visited"
    FAILED = "failed"
    SAVED = "saved"


class SearchResult(BaseModel):
    """搜索结果"""
    url: str
    title: str = ""
    snippet: str = ""
    source: str = ""
    priority: int = 50
    search_query: str = ""
    depth: int = 0


class SearchResponse(BaseModel):
    """搜索响应"""
    query: str
    results: List[SearchResult] = Field(default_factory=list)
    error: Optional[str] = None


class PageContent(BaseModel):
    """页面内容"""
    url: str
    title: str = ""
    content: str = ""
    word_count: int = 0
    links: List[Dict[str, Any]] = Field(default_factory=list)
    error: Optional[str] = None
    domain: str = ""
    priority: int = 50
    depth: int = 0
    search_query: str = ""

    def is_valid(self) -> bool:
        return self.error is None and len(self.content) > 100


class EvaluationResult(BaseModel):
    """评估结果"""
    url: str
    title: str = ""
    is_relevant: bool = False
    relevance_score: float = 0.0
    quality_score: float = 0.0
    overall_score: float = 0.0
    reason: str = ""
    is_duplicate: bool = False
    prefilter_blocked: bool = False
    content_type: str = ""

    def is_acceptable(self, threshold: float = 0.5) -> bool:
        return self.is_relevant and self.overall_score >= threshold and not self.is_duplicate


class Action(BaseModel):
    """单个行动"""
    tool: str
    args: Dict[str, Any] = Field(default_factory=dict)
    expected_outcome: str = ""
    result: Optional[Any] = None
    error: Optional[str] = None
    duration: float = 0.0


class Plan(BaseModel):
    """行动计划"""
    plan_id: str = Field(default_factory=lambda: datetime.now().strftime("%H%M%S"))
    goal: str
    reasoning: str = ""
    actions: List[Action] = Field(default_factory=list)


class ExecutionReport(BaseModel):
    """执行报告"""
    plan_id: str
    total_actions: int = 0
    success_count: int = 0
    failure_count: int = 0
    pages_fetched: int = 0
    pages_saved: int = 0
    pages_duplicate: int = 0
    child_links_added: int = 0
    total_duration: float = 0.0
    action_results: List[Dict[str, Any]] = Field(default_factory=list)


class Reflection(BaseModel):
    """反思结果"""
    plan_id: str
    overall_success: bool = False
    success_rate: float = 0.0
    lessons_learned: List[str] = Field(default_factory=list)
    strategy_adjustments: List[str] = Field(default_factory=list)
    should_replan: bool = False
    task_completed: bool = False
    summary: str = ""


class Memory(BaseModel):
    """Agent 记忆"""
    reflections: List[Reflection] = Field(default_factory=list)

    def add(self, reflection: Reflection):
        self.reflections.append(reflection)
        if len(self.reflections) > 15:
            self.reflections = self.reflections[-15:]

    def get_lessons(self, n: int = 8) -> List[str]:
        lessons = []
        for r in reversed(self.reflections):
            lessons.extend(r.lessons_learned)
            if len(lessons) >= n:
                break
        return lessons[:n]

    def get_adjustments(self, n: int = 5) -> List[str]:
        adjustments = []
        for r in reversed(self.reflections):
            adjustments.extend(r.strategy_adjustments)
            if len(adjustments) >= n:
                break
        return adjustments[:n]


class AgentState(BaseModel):
    """
    Agent 状态 (动态自适应版)

    新增：
    1. ⭐ bad_queries: 记录转化率为 0 的搜索词
    2. ⭐ query_effectiveness: 记录每个搜索词的保存数
    3. ⭐ replan_requested: Reflector 是否要求重新规划
    """
    # 任务信息
    topic: str
    keywords: List[str] = Field(default_factory=list)
    target_count: int = 50
    task_id: str = Field(default_factory=lambda: datetime.now().strftime("%Y%m%d_%H%M%S"))

    # 进度
    current_count: int = 0
    iteration: int = 0
    max_iterations: int = SAFETY_MAX_ITERATIONS  # ⭐ 改为安全熔断值

    # URL 管理 (内存缓存，与数据库同步)
    visited_urls: Set[str] = Field(default_factory=set)
    pending_urls: List[str] = Field(default_factory=list)
    failed_urls: Dict[str, str] = Field(default_factory=dict)

    # 正在抓取中的URL（防止重复获取）
    fetching_urls: Set[str] = Field(default_factory=set)

    # 搜索词管理
    search_queries_used: List[str] = Field(default_factory=list)
    search_queries_pending: List[str] = Field(default_factory=list)

    # ⭐ 新增：无效搜索词（转化率为 0 或极低的词）
    bad_queries: List[str] = Field(default_factory=list)

    # ⭐ 新增：每个搜索词的保存效果统计 {query: saved_count}
    query_effectiveness: Dict[str, int] = Field(default_factory=dict)

    # ⭐ 新增：Reflector 是否要求重新规划
    replan_requested: bool = False

    # 当前正在处理的搜索词
    current_search_query: Optional[str] = None

    # 去重 (内存缓存)
    content_hashes: Set[str] = Field(default_factory=set)
    url_hashes: Set[str] = Field(default_factory=set)

    # 统计
    consecutive_failures: int = 0
    total_evaluated: int = 0
    total_rejected: int = 0
    total_duplicate: int = 0
    total_child_links_added: int = 0

    # 优先级统计
    urls_by_priority: Dict[str, int] = Field(default_factory=lambda: {
        "high": 0,
        "medium": 0,
        "low": 0
    })

    # 深度统计
    urls_by_depth: Dict[int, int] = Field(default_factory=lambda: {
        0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0
    })

    # 记忆
    memory: Memory = Field(default_factory=Memory)

    # 结果
    saved_articles: List[Dict[str, Any]] = Field(default_factory=list)

    # 时间
    start_time: str = Field(default_factory=lambda: datetime.now().isoformat())

    # 存储引用
    _storage: Any = None

    class Config:
        arbitrary_types_allowed = True
        underscore_attrs_are_private = True

    def set_storage(self, storage):
        """设置存储引用"""
        self._storage = storage

    def is_completed(self) -> bool:
        return self.current_count >= self.target_count

    def is_safety_limit_reached(self) -> bool:
        """⭐ 是否达到安全熔断值"""
        return self.iteration >= SAFETY_MAX_ITERATIONS

    def is_resources_exhausted(self) -> bool:
        """⭐ 是否所有资源（URL + 搜索词）都已耗尽"""
        has_pending = len(self.pending_urls) > 0
        has_fetching = len(self.fetching_urls) > 0
        has_queries = len(self.search_queries_pending) > 0

        # 还需要检查数据库中是否有待处理的
        if self._storage:
            db_pending = self._storage.get_url_stats().get("pending", 0)
            db_retry = self._storage.get_url_stats().get("retry", 0)
            has_pending = has_pending or db_pending > 0 or db_retry > 0

        return not has_pending and not has_fetching and not has_queries

    def record_query_save(self, query: str):
        """⭐ 记录某个搜索词成功保存了一篇文章"""
        if query:
            self.query_effectiveness[query] = self.query_effectiveness.get(query, 0) + 1

    def mark_query_as_bad(self, query: str):
        """⭐ 标记搜索词为无效"""
        if query and query not in self.bad_queries:
            self.bad_queries.append(query)

    def get_all_used_and_bad_queries(self) -> List[str]:
        """⭐ 获取所有已使用 + 无效的搜索词（用于排除）"""
        return list(set(self.search_queries_used + self.bad_queries))

    def add_visited(self, url: str):
        """标记URL为已访问"""
        self.visited_urls.add(url)
        self.fetching_urls.discard(url)
        if self._storage:
            self._storage.mark_url_visited(url)

    def _is_url_known(self, url: str) -> bool:
        """检查URL是否已知（任何状态）"""
        if url in self.visited_urls:
            return True
        if url in self.fetching_urls:
            return True
        if url in self.pending_urls:
            return True
        if self._storage:
            return self._storage.is_url_exists(url)
        return False

    def add_pending(
        self,
        urls: List[Dict],
        source: str = "search",
        parent_depth: int = -1,
        parent_priority: int = 50
    ) -> Tuple[int, int]:
        """添加待处理URL"""
        added = 0
        skipped = 0
        urls_to_add = []

        for item in urls:
            if isinstance(item, str):
                url = item
                priority = parent_priority
                title = ""
                depth = 0 if parent_depth < 0 else parent_depth + 1
            else:
                url = item.get("url", "")
                priority = item.get("priority", parent_priority)
                title = item.get("title", "")
                if "depth" in item:
                    depth = item["depth"]
                else:
                    depth = 0 if parent_depth < 0 else parent_depth + 1

            if not url:
                continue

            if self._is_url_known(url):
                skipped += 1
                continue

            self.pending_urls.append(url)
            added += 1

            if priority >= 80:
                self.urls_by_priority["high"] += 1
            elif priority >= 50:
                self.urls_by_priority["medium"] += 1
            else:
                self.urls_by_priority["low"] += 1

            if depth in self.urls_by_depth:
                self.urls_by_depth[depth] += 1
            else:
                self.urls_by_depth[depth] = 1

            urls_to_add.append({
                "url": url,
                "title": title,
                "priority": priority,
                "depth": depth,
                "search_query": self.current_search_query or source
            })

        if self._storage and urls_to_add:
            db_added, db_skipped = self._storage.add_urls(urls_to_add, source)
            skipped += db_skipped

        return added, skipped

    def add_child_links(
        self,
        links: List[Dict],
        parent_url: str,
        parent_priority: int,
        parent_depth: int,
        parent_search_query: str
    ) -> int:
        """添加子链接（深度爬取专用）"""
        if not should_crawl_deeper(parent_priority, parent_depth):
            return 0

        child_priority = calculate_child_priority(parent_priority)
        child_depth = parent_depth + 1

        original_query = self.current_search_query
        self.current_search_query = parent_search_query

        child_urls = []
        for link in links:
            if isinstance(link, dict):
                child_urls.append({
                    "url": link.get("url", ""),
                    "title": link.get("text", link.get("title", "")),
                    "priority": child_priority,
                    "depth": child_depth
                })
            else:
                child_urls.append({
                    "url": link,
                    "title": "",
                    "priority": child_priority,
                    "depth": child_depth
                })

        added, skipped = self.add_pending(
            child_urls,
            source=f"depth_{child_depth}",
            parent_depth=parent_depth,
            parent_priority=parent_priority
        )

        self.current_search_query = original_query
        self.total_child_links_added += added

        return added

    def pop_pending(self, n: int = 1, priority_level: str = "all") -> List[str]:
        """弹出待处理URL（立即标记为 fetching 状态）"""
        if self._storage:
            items = self._storage.pop_and_mark_fetching(n, priority_level)
            urls = [item['url'] for item in items]
            for url in urls:
                self.fetching_urls.add(url)
                if url in self.pending_urls:
                    self.pending_urls.remove(url)
            return urls
        else:
            result = self.pending_urls[:n]
            self.pending_urls = self.pending_urls[n:]
            for url in result:
                self.fetching_urls.add(url)
            return result

    def get_url_info(self, url: str) -> Optional[Dict]:
        """获取URL的详细信息"""
        if self._storage:
            return self._storage.get_url_info(url)
        return None

    def mark_failed(self, url: str, error: str):
        """标记URL为失败"""
        self.failed_urls[url] = error
        self.fetching_urls.discard(url)
        if self._storage:
            self._storage.mark_url_failed(url, error)

    def get_next_query(self) -> Optional[str]:
        """获取下一个搜索词"""
        if self._storage:
            query = self._storage.get_next_query()
            if query:
                self.search_queries_used.append(query)
                self.current_search_query = query
                self._storage.mark_query_used(query)
                return query
        elif self.search_queries_pending:
            query = self.search_queries_pending.pop(0)
            self.search_queries_used.append(query)
            self.current_search_query = query
            return query
        return None

    def add_search_queries(self, queries: List[str], to_front: bool = False) -> int:
        """
        添加搜索词

        Args:
            queries: 待添加的搜索词列表
            to_front: ⭐ 如果为 True，将新词插入到待处理队列的最前面（紧急插队）。
                      用于止损/变轨场景，确保新生成的救火搜索词被优先执行。
        """
        added = 0
        all_known = set(self.search_queries_used + self.search_queries_pending + self.bad_queries)
        new_queries = []
        for q in queries:
            if q not in all_known:
                new_queries.append(q)
                added += 1

        if to_front:
            # ⭐ 紧急插队：新词插入队列最前面，确保下一轮立即使用
            self.search_queries_pending = new_queries + self.search_queries_pending
        else:
            self.search_queries_pending.extend(new_queries)

        if self._storage:
            self._storage.add_search_queries(queries)

        return added

    def is_content_duplicate(self, content: str, add_to_cache: bool = False) -> tuple:
        """检查内容是否重复"""
        content_hash = generate_content_hash(content)

        if content_hash in self.content_hashes:
            self.total_duplicate += 1
            return True, None

        if self._storage:
            is_dup, existing_url = self._storage.is_content_duplicate(content)
            if is_dup:
                self.total_duplicate += 1
                return True, existing_url

        if add_to_cache:
            self.content_hashes.add(content_hash)
        return False, None

    def save_article(
        self,
        url: str,
        title: str,
        content: str,
        relevance_score: float = 0.0,
        quality_score: float = 0.0,
        overall_score: float = 0.0
    ) -> tuple:
        """保存文章"""
        is_dup, existing_url = self.is_content_duplicate(content, add_to_cache=True)
        if is_dup:
            return False, f"内容重复" + (f"，与 {existing_url[:30]}... 相同" if existing_url else "")

        for article in self.saved_articles:
            if article.get("url") == url:
                return False, "URL已保存"

        if self._storage:
            success, msg = self._storage.save_article(
                url=url,
                title=title,
                content=content,
                relevance_score=relevance_score,
                quality_score=quality_score,
                overall_score=overall_score
            )
            if not success:
                return False, msg

        article = {
            "url": url,
            "title": title,
            "content": content,
            "score": overall_score,
            "word_count": len(content),
            "save_time": datetime.now().isoformat()
        }
        self.saved_articles.append(article)
        self.current_count = len(self.saved_articles)
        self.consecutive_failures = 0

        # ⭐ 记录搜索词效果
        if self.current_search_query:
            self.record_query_save(self.current_search_query)

        self.add_visited(url)
        if self._storage:
            self._storage.mark_url_saved(url)

        return True, f"保存成功，共 {self.current_count} 篇"

    def get_high_priority_count_for_current_query(self) -> int:
        """获取当前搜索词对应的高优先级URL数量"""
        if self._storage and self.current_search_query:
            return self._storage.get_pending_count_by_query(
                self.current_search_query,
                min_priority=80
            )
        return 0

    def get_progress_summary(self) -> Dict[str, Any]:
        """获取进度摘要"""
        from datetime import datetime as dt
        elapsed = (dt.now() - dt.fromisoformat(self.start_time)).total_seconds()

        url_stats = {}
        query_stats = {}
        if self._storage:
            url_stats = self._storage.get_url_stats()
            query_stats = self._storage.get_query_stats()

        return {
            "saved": self.current_count,
            "target": self.target_count,
            "remaining": self.target_count - self.current_count,
            "progress_pct": round(self.current_count / self.target_count * 100, 1),
            "visited": url_stats.get("visited", len(self.visited_urls)),
            "pending": url_stats.get("pending", len(self.pending_urls)),
            "fetching": url_stats.get("fetching", len(self.fetching_urls)),
            "failed": url_stats.get("failed", len(self.failed_urls)),
            "duplicate": self.total_duplicate,
            "evaluated": self.total_evaluated,
            "rejected": self.total_rejected,
            "child_links_added": self.total_child_links_added,
            "queries_used": query_stats.get("used", len(self.search_queries_used)),
            "queries_pending": query_stats.get("pending", len(self.search_queries_pending)),
            "current_query": self.current_search_query,
            "bad_queries": len(self.bad_queries),
            "elapsed_seconds": round(elapsed, 1),
            "pages_per_minute": round(len(self.visited_urls) / max(1, elapsed / 60), 2),
            "urls_by_priority": self.urls_by_priority,
            "urls_by_depth": self.urls_by_depth,
            "consecutive_failures": self.consecutive_failures,
            "replan_requested": self.replan_requested,
        }

    def get_state_dict(self) -> Dict:
        """获取状态字典（用于持久化）"""
        return {
            "task_id": self.task_id,
            "topic": self.topic,
            "keywords": self.keywords,
            "target_count": self.target_count,
            "current_count": self.current_count,
            "iteration": self.iteration,
            "consecutive_failures": self.consecutive_failures,
            "total_evaluated": self.total_evaluated,
            "total_rejected": self.total_rejected,
            "total_duplicate": self.total_duplicate,
            "total_child_links_added": self.total_child_links_added,
            "search_queries_used": self.search_queries_used,
            "search_queries_pending": self.search_queries_pending,
            "bad_queries": self.bad_queries,
            "query_effectiveness": self.query_effectiveness,
            "current_search_query": self.current_search_query,
            "start_time": self.start_time,
            "urls_by_depth": self.urls_by_depth,
            "memory": {
                "reflections": [r.model_dump() for r in self.memory.reflections]
            }
        }

    @classmethod
    def from_state_dict(cls, data: Dict, storage=None) -> "AgentState":
        """从状态字典恢复"""
        state = cls(
            topic=data["topic"],
            keywords=data.get("keywords", []),
            target_count=data.get("target_count", 50),
            task_id=data.get("task_id", "")
        )

        state.current_count = data.get("current_count", 0)
        state.iteration = data.get("iteration", 0)
        state.consecutive_failures = data.get("consecutive_failures", 0)
        state.total_evaluated = data.get("total_evaluated", 0)
        state.total_rejected = data.get("total_rejected", 0)
        state.total_duplicate = data.get("total_duplicate", 0)
        state.total_child_links_added = data.get("total_child_links_added", 0)
        state.search_queries_used = data.get("search_queries_used", [])
        state.search_queries_pending = data.get("search_queries_pending", [])
        state.bad_queries = data.get("bad_queries", [])
        state.query_effectiveness = data.get("query_effectiveness", {})
        state.current_search_query = data.get("current_search_query", None)
        state.start_time = data.get("start_time", datetime.now().isoformat())
        state.urls_by_depth = data.get("urls_by_depth", {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0})

        if "memory" in data and "reflections" in data["memory"]:
            for r_data in data["memory"]["reflections"]:
                state.memory.add(Reflection(**r_data))

        if storage:
            state.set_storage(storage)

        return state


class SavedResult(BaseModel):
    """保存的结果"""
    url: str
    title: str
    content: str
    score: float
    word_count: int
    domain: str = ""
    priority: int = 50
    depth: int = 0
    save_time: str = Field(default_factory=lambda: datetime.now().isoformat())
