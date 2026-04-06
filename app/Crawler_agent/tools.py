"""
🔧 工具实现 - tools.py (动态自适应版)

修改内容：
1. ⭐ generate_search_queries 支持 exclude_queries 参数和 supplement 模式
2. ⭐ 新增 supplement_search_queries 方法用于动态补充搜索词
3. ⭐ 保留原有的域名失败跟踪、预过滤等功能
"""
import json
import re
from typing import List, Dict, Optional, Any, Set
from datetime import datetime
from pathlib import Path
from collections import defaultdict

from langchain_openai import ChatOpenAI
from loguru import logger

from settings import settings, get_url_priority
from schemas import (
    AgentState, SearchResult, SearchResponse, PageContent,
    EvaluationResult
)
from prompts import (
    SEARCH_STRATEGY_SYSTEM, SEARCH_STRATEGY_USER,
    SEARCH_STRATEGY_SUPPLEMENT_SYSTEM, SEARCH_STRATEGY_SUPPLEMENT_USER,
    EVALUATOR_SYSTEM, EVALUATOR_USER
)
from browser_service import BrowserService

from utils import (
    generate_url_hash,
    generate_content_hash,
    extract_domain,
    should_crawl_deeper,
    calculate_child_priority,
    get_max_depth_for_priority
)


# ==============================================================================
# 硬规则过滤配置（保持不变）
# ==============================================================================

TITLE_BLOCK_KEYWORDS = [
    '列表', '目录', '索引', '汇总', '合集', '大全', '导航',
    '公示', '公告', '通知', '通报', '文件', '批复', '函',
    '招标', '中标', '采购', '投标', '竞标',
    '视察', '调研', '考察', '参观', '座谈', '会见', '接见',
    '会议', '会上', '出席', '主持', '召开',
    '签约', '揭牌', '开工', '奠基', '剪彩', '启动仪式',
    '加盟', '代理', '招商', '合作商', '经销商',
    '优惠', '促销', '特价', '限时', '抢购',
]

CONTENT_BLOCK_KEYWORDS = [
    '根据上级指示', '按照领导要求', '在...的领导下',
    '会议指出', '会议强调', '会议要求',
    '同志指出', '同志强调', '同志要求',
    '欢迎咨询', '联系电话', '联系我们', '免费咨询',
    '详情请咨询', '欢迎来电', '期待您的来电',
]

DATE_PATTERN = re.compile(
    r'(\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2}[日号]?)|'
    r'(\d{1,2}[-/月]\d{1,2}[日号]?)|'
    r'(发布时间[：:]\s*\d+)'
)

ACCEPTABLE_CONTENT_TYPES = {
    "技术文章",
    "政策法规",
    "产业分析",
    "经验案例",
    "科普知识",
    "未知",
}

REJECT_CONTENT_TYPES = {
    "列表页面",
    "广告软文",
    "空泛报道",
    "无关内容",
}


class ToolBox:
    """工具箱 (动态自适应版)"""

    def __init__(self, state: AgentState):
        self.state = state
        self.browser: Optional[BrowserService] = None

        self.llm = ChatOpenAI(
            api_key=settings.llm.api_key,
            base_url=settings.llm.base_url,
            model=settings.llm.model_name,
            temperature=settings.llm.temperature_evaluation,
            max_tokens=settings.llm.max_tokens,
        )

        # ⭐ 用于生成搜索词的 LLM（温度稍高，增加创造性）
        self.llm_planning = ChatOpenAI(
            api_key=settings.llm.api_key,
            base_url=settings.llm.base_url,
            model=settings.llm.model_name,
            temperature=settings.llm.temperature_planning,
            max_tokens=settings.llm.max_tokens,
        )

        self.output_dir = settings.storage.output_dir
        self.results_file = self.output_dir / f"results_{self.state.task_id}.jsonl"
        self.content_file = self.output_dir / f"content_{self.state.task_id}.jsonl"

        self._saved_urls_in_jsonl: Set[str] = set()
        self._load_existing_jsonl_urls()

        self._domain_failure_count: Dict[str, int] = defaultdict(int)
        self._domain_skip_set: Set[str] = set()

        self.stats: Dict[str, Any] = {
            "searches": 0,
            "fetches": 0,
            "evaluations": 0,
            "saves": 0,
            "duplicates_skipped": 0,
            "jsonl_duplicates_skipped": 0,
            "child_links_added": 0,
            "depth_crawls": {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
            "prefilter_blocked": 0,
            "prefilter_title_blocked": 0,
            "prefilter_short_content": 0,
            "prefilter_date_density": 0,
            "prefilter_content_keywords": 0,
            "prefilter_list_page": 0,
            "domain_skipped": 0,
            # ⭐ 新增
            "supplement_queries_generated": 0,
        }

        logger.info(f"🔧 ToolBox 初始化 (任务: {self.state.task_id})")

    def _load_existing_jsonl_urls(self):
        """加载已存在于JSONL中的URL"""
        if self.results_file.exists():
            try:
                with open(self.results_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            try:
                                article = json.loads(line)
                                if 'url' in article:
                                    self._saved_urls_in_jsonl.add(article['url'])
                            except json.JSONDecodeError:
                                continue
                if self._saved_urls_in_jsonl:
                    logger.info(f"   📋 从JSONL加载 {len(self._saved_urls_in_jsonl)} 个已保存URL")
            except Exception as e:
                logger.warning(f"   ⚠️ 加载JSONL失败: {e}")

    async def start(self):
        if not self.browser:
            self.browser = BrowserService()
            await self.browser.start()

    async def stop(self):
        if self.browser:
            await self.browser.stop()

    def _parse_json(self, text: str) -> Optional[Dict]:
        import re
        try:
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                return json.loads(match.group())
        except:
            pass
        return None

    def _save_jsonl(self, path: Path, data: Dict) -> bool:
        """保存JSONL（带去重）"""
        url = data.get('url', '')
        if url and url in self._saved_urls_in_jsonl:
            self.stats["jsonl_duplicates_skipped"] += 1
            logger.debug(f"   ⏭️ JSONL跳过重复: {url[:50]}...")
            return False

        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(data, ensure_ascii=False) + '\n')

        if url:
            self._saved_urls_in_jsonl.add(url)
        return True

    # ==========================================================================
    # 域名失败跟踪（保持不变）
    # ==========================================================================

    def _record_domain_failure(self, url: str):
        domain = extract_domain(url)
        if not domain:
            return
        self._domain_failure_count[domain] += 1
        threshold = settings.agent.domain_failure_threshold
        if self._domain_failure_count[domain] >= threshold and domain not in self._domain_skip_set:
            self._domain_skip_set.add(domain)
            logger.warning(f"   🚫 域名 {domain} 连续失败 {self._domain_failure_count[domain]} 次，后续将跳过")

    def _record_domain_success(self, url: str):
        domain = extract_domain(url)
        if domain and domain in self._domain_failure_count:
            self._domain_failure_count[domain] = 0

    def _is_domain_blocked(self, url: str) -> bool:
        domain = extract_domain(url)
        return domain in self._domain_skip_set

    # ==========================================================================
    # 硬规则预过滤（保持不变）
    # ==========================================================================

    def _prefilter_title(self, title: str) -> tuple[bool, str]:
        if not title:
            return True, ""
        title_lower = title.lower()
        for keyword in TITLE_BLOCK_KEYWORDS:
            if keyword in title_lower:
                return False, f"标题含拦截词: {keyword}"
        for keyword in settings.filter.hard_block_keywords:
            if keyword.lower() in title_lower:
                return False, f"标题含硬拦截词: {keyword}"
        return True, ""

    def _prefilter_content_length(self, content: str, min_length: int = 200) -> tuple[bool, str]:
        if not content:
            return False, "内容为空"
        clean_content = re.sub(r'\s+', '', content)
        content_length = len(clean_content)
        if content_length < min_length:
            return False, f"内容过短({content_length}字 < {min_length}字)"
        return True, ""

    def _prefilter_date_density(self, content: str, max_dates: int = 8, max_density: float = 0.01) -> tuple[bool, str]:
        if not content:
            return True, ""
        dates = DATE_PATTERN.findall(content)
        date_count = len(dates)
        content_length = len(content)
        if date_count > max_dates:
            return False, f"日期过多({date_count}个)，疑似列表页"
        if content_length > 0:
            density = date_count / content_length
            if density > max_density and date_count >= 5:
                return False, f"日期密度过高({date_count}个/{content_length}字)，疑似列表页"
        return True, ""

    def _prefilter_content_keywords(self, content: str, max_hits: int = 3) -> tuple[bool, str]:
        if not content:
            return True, ""
        hit_count = 0
        hit_keywords = []
        for keyword in CONTENT_BLOCK_KEYWORDS:
            count = content.count(keyword)
            if count > 0:
                hit_count += count
                hit_keywords.append(f"{keyword}({count})")
        if hit_count >= max_hits:
            return False, f"内容含过多拦截特征: {', '.join(hit_keywords[:3])}"
        return True, ""

    def _prefilter_list_page(self, page: PageContent) -> tuple[bool, str]:
        if hasattr(page, 'is_list_page') and page.is_list_page:
            return False, f"列表页: {page.error or '已在提取阶段识别'}"
        return True, ""

    def _run_prefilter(self, url: str, title: str, content: str, page: Optional[PageContent] = None) -> tuple[bool, str]:
        if page:
            passed, reason = self._prefilter_list_page(page)
            if not passed:
                self.stats["prefilter_list_page"] += 1
                self.stats["prefilter_blocked"] += 1
                return False, reason
        passed, reason = self._prefilter_title(title)
        if not passed:
            self.stats["prefilter_title_blocked"] += 1
            self.stats["prefilter_blocked"] += 1
            return False, reason
        passed, reason = self._prefilter_content_length(content)
        if not passed:
            self.stats["prefilter_short_content"] += 1
            self.stats["prefilter_blocked"] += 1
            return False, reason
        passed, reason = self._prefilter_date_density(content)
        if not passed:
            self.stats["prefilter_date_density"] += 1
            self.stats["prefilter_blocked"] += 1
            return False, reason
        passed, reason = self._prefilter_content_keywords(content)
        if not passed:
            self.stats["prefilter_content_keywords"] += 1
            self.stats["prefilter_blocked"] += 1
            return False, reason
        return True, ""

    # ==========================================================================
    # 搜索工具（⭐ 修改：支持排除已用词）
    # ==========================================================================

    async def generate_search_queries(
        self,
        exclude_queries: Optional[List[str]] = None
    ) -> List[str]:
        """
        生成搜索词（⭐ 支持排除已用词）

        Args:
            exclude_queries: 需要排除的已用搜索词列表。如果为 None，自动从 state 获取。

        Returns:
            新生成的搜索词列表
        """
        if exclude_queries is None:
            exclude_queries = self.state.get_all_used_and_bad_queries()

        used_queries_str = "\n".join(
            [f"  - {q}" for q in exclude_queries]
        ) if exclude_queries else "（无，这是首次生成）"

        messages = [
            {"role": "system", "content": SEARCH_STRATEGY_SYSTEM},
            {"role": "user", "content": SEARCH_STRATEGY_USER.format(
                topic=self.state.topic,
                keywords=", ".join(self.state.keywords) if self.state.keywords else "无",
                used_queries=used_queries_str
            )}
        ]

        try:
            response = await self.llm_planning.ainvoke(messages)
            data = self._parse_json(response.content)
            if data:
                queries = data.get("search_queries", [])

                # 后处理：严格去重
                existing = set(exclude_queries)
                filtered = []
                for q in queries:
                    if q not in existing:
                        filtered.append(q)
                        existing.add(q)

                # 确保主题词在首次生成时存在
                if not exclude_queries and self.state.topic not in existing:
                    filtered.insert(0, self.state.topic)

                # 添加关键词组合（仅首次）
                if not exclude_queries:
                    for kw in self.state.keywords[:3]:
                        combo = f"{self.state.topic} {kw}"
                        if combo not in existing:
                            filtered.append(combo)
                            existing.add(combo)

                filtered = filtered[:settings.agent.max_search_queries]
                logger.info(f"🔑 生成 {len(filtered)} 个搜索词（排除 {len(exclude_queries)} 个已用词）")
                return filtered
        except Exception as e:
            logger.error(f"生成搜索词失败: {e}")

        # 降级方案
        return [self.state.topic] + [f"{self.state.topic} {kw}" for kw in self.state.keywords[:3]]

    async def supplement_search_queries(self) -> List[str]:
        """
        ⭐ 新增：动态补充搜索词（用于资源不足或策略失效时）

        与 generate_search_queries 的区别：
        1. 使用专门的 supplement prompt，更强调"突破瓶颈"
        2. 生成 3-5 个词（更少但更精准）
        3. 额外传入 bad_queries 和效果统计

        Returns:
            新生成的补充搜索词列表
        """
        exclude_queries = self.state.get_all_used_and_bad_queries()
        used_queries_str = "\n".join([f"  - {q}" for q in exclude_queries]) if exclude_queries else "（无）"
        bad_queries_str = "\n".join([f"  - {q}" for q in self.state.bad_queries]) if self.state.bad_queries else "（无）"

        # 格式化效果统计
        effectiveness_str = ""
        if self.state.query_effectiveness:
            items = sorted(self.state.query_effectiveness.items(), key=lambda x: x[1], reverse=True)
            effectiveness_str = ", ".join([f"'{q}': {c}篇" for q, c in items[:10]])
        else:
            effectiveness_str = "尚无统计数据"

        messages = [
            {"role": "system", "content": SEARCH_STRATEGY_SUPPLEMENT_SYSTEM},
            {"role": "user", "content": SEARCH_STRATEGY_SUPPLEMENT_USER.format(
                topic=self.state.topic,
                keywords=", ".join(self.state.keywords) if self.state.keywords else "无",
                used_queries=used_queries_str,
                bad_queries=bad_queries_str,
                saved_count=self.state.current_count,
                target_count=self.state.target_count,
                query_effectiveness=effectiveness_str
            )}
        ]

        try:
            response = await self.llm_planning.ainvoke(messages)
            data = self._parse_json(response.content)
            if data:
                queries = data.get("search_queries", [])

                # 严格去重
                existing = set(exclude_queries)
                filtered = []
                for q in queries:
                    if q not in existing:
                        filtered.append(q)
                        existing.add(q)

                filtered = filtered[:5]  # 最多 5 个
                self.stats["supplement_queries_generated"] += len(filtered)
                logger.info(f"🔑 补充生成 {len(filtered)} 个新搜索词")
                for i, q in enumerate(filtered, 1):
                    logger.info(f"   {i}. {q}")
                return filtered
        except Exception as e:
            logger.error(f"补充搜索词生成失败: {e}")

        # 降级：尝试用主题 + 不同组合
        fallback = []
        for kw in self.state.keywords:
            combo = f"{self.state.topic} {kw}"
            if combo not in set(exclude_queries):
                fallback.append(combo)
                if len(fallback) >= 3:
                    break
        return fallback

    async def search_web(self, query: str, engine: str = "all") -> SearchResponse:
        """搜索网页"""
        self.stats["searches"] += 1
        await self.start()

        logger.info(f"🔍 搜索: '{query}' (引擎: {engine})")

        if query in self.state.search_queries_pending:
            self.state.search_queries_pending.remove(query)
            if query not in self.state.search_queries_used:
                self.state.search_queries_used.append(query)

        self.state.current_search_query = query

        if self.state._storage:
            self.state._storage.mark_query_used(query)

        try:
            if engine == "baidu":
                results = await self.browser.search_baidu(query, settings.agent.urls_per_search)
            elif engine == "bing":
                results = await self.browser.search_bing(query, settings.agent.urls_per_search)
            else:
                results = await self.browser.search_all(query, settings.agent.urls_per_search)

            enriched_results = []
            for r in results:
                if r.url in self.state.visited_urls:
                    continue
                priority = get_url_priority(r.url, r.title)
                r.priority = priority
                r.search_query = query
                r.depth = 0
                enriched_results.append(r)

            enriched_results.sort(key=lambda x: x.priority, reverse=True)

            url_items = [
                {
                    "url": r.url,
                    "title": r.title,
                    "priority": r.priority,
                    "depth": 0,
                    "search_query": query
                }
                for r in enriched_results
            ]
            added, skipped = self.state.add_pending(url_items, source=engine, parent_depth=-1)

            high_priority = sum(1 for r in enriched_results if r.priority >= 80)
            mid_priority = sum(1 for r in enriched_results if 50 <= r.priority < 80)
            low_priority = sum(1 for r in enriched_results if r.priority < 50)

            logger.info(f"   找到 {len(results)} 个结果，新增 {added} 个到队列，跳过 {skipped} 个重复URL")
            logger.info(f"   优先级分布: 🔴高={high_priority}, 🟡中={mid_priority}, ⚪低={low_priority}")
            logger.info(f"   待用搜索词还剩: {len(self.state.search_queries_pending)} 个")

            # ⭐ 如果搜索完全没有新增URL，标记为无效词
            if added == 0 and len(results) > 0:
                logger.warning(f"   ⚠️ 搜索词 '{query}' 没有产生新URL（全部重复），标记为无效")
                self.state.mark_query_as_bad(query)

            return SearchResponse(query=query, results=enriched_results)

        except Exception as e:
            logger.error(f"搜索失败: {e}")
            return SearchResponse(query=query, error=str(e))

    # ==========================================================================
    # 评估工具（保持不变）
    # ==========================================================================

    async def evaluate_content(
        self,
        url: str,
        title: str,
        content: str,
        page: Optional[PageContent] = None
    ) -> EvaluationResult:
        """评估内容"""
        self.stats["evaluations"] += 1
        self.state.total_evaluated += 1

        prefilter_passed, prefilter_reason = self._run_prefilter(url, title, content, page)
        if not prefilter_passed:
            logger.info(f"   🚫 预过滤拒绝: {prefilter_reason}")
            return EvaluationResult(
                url=url, title=title,
                is_relevant=False, relevance_score=0.0, quality_score=0.0, overall_score=0.0,
                reason=f"[预过滤] {prefilter_reason}", prefilter_blocked=True
            )

        is_dup, existing_url = self.state.is_content_duplicate(content)
        if is_dup:
            self.stats["duplicates_skipped"] += 1
            reason = "内容重复"
            if existing_url:
                reason += f"，与 {existing_url[:40]}... 相同"
            logger.info(f"   ⏭️ 跳过: {reason}")
            return EvaluationResult(url=url, title=title, reason=reason, is_duplicate=True)

        messages = [
            {"role": "system", "content": EVALUATOR_SYSTEM},
            {"role": "user", "content": EVALUATOR_USER.format(
                topic=self.state.topic,
                keywords=", ".join(self.state.keywords[:8]) if self.state.keywords else self.state.topic,
                title=title,
                content=content[:2000]
            )}
        ]

        try:
            response = await self.llm.ainvoke(messages)
            data = self._parse_json(response.content)

            if data:
                content_type = data.get("content_type", "未知")
                relevance = float(data.get("relevance_score", 0))
                quality = float(data.get("quality_score", 0))
                overall = float(data.get("overall_score", relevance * 0.6 + quality * 0.4))

                is_relevant = (
                    (data.get("is_relevant", False) or relevance >= 0.5) and
                    overall >= settings.agent.overall_threshold and
                    content_type in ACCEPTABLE_CONTENT_TYPES
                )

                if content_type in REJECT_CONTENT_TYPES:
                    is_relevant = False
                    if overall > 0.3:
                        overall = 0.1

                domain = extract_domain(url)
                status = "✅" if is_relevant else "❌"
                content_length = len(content) if content else 0
                logger.info(f"   {status} 评估: 类型={content_type}, 相关={relevance:.2f}, 质量={quality:.2f}, 总分={overall:.2f} ({content_length:,}字) | {domain}")

                return EvaluationResult(
                    url=url, title=title,
                    is_relevant=is_relevant,
                    relevance_score=relevance, quality_score=quality, overall_score=overall,
                    reason=data.get("reason", ""), content_type=content_type
                )

        except Exception as e:
            logger.error(f"评估失败: {e}")

        return EvaluationResult(url=url, title=title, reason="评估失败")

    # ==========================================================================
    # 保存工具（保持不变）
    # ==========================================================================

    async def save_result(
        self,
        url: str,
        title: str,
        content: str,
        score: float,
        depth: int = 0
    ) -> Dict[str, Any]:
        """保存结果"""
        self.stats["saves"] += 1

        success, message = self.state.save_article(
            url=url, title=title, content=content, overall_score=score
        )

        if success:
            article = {
                "url": url,
                "title": title,
                "score": round(score, 3),
                "word_count": len(content),
                "domain": extract_domain(url),
                "depth": depth,
                "save_time": datetime.now().isoformat()
            }
            jsonl_saved = self._save_jsonl(self.results_file, article)

            if settings.storage.save_content and jsonl_saved:
                self._save_jsonl(self.content_file, {"url": url, "title": title, "content": content, "depth": depth})

            logger.success(f"💾 保存: {title[:35]}... (深度={depth}, 共 {self.state.current_count} 篇)")
        else:
            logger.warning(f"   保存失败: {message}")

        return {"success": success, "message": message}

    # ==========================================================================
    # 深度爬取逻辑（保持不变）
    # ==========================================================================

    def _should_add_child_links(self, priority: int, depth: int) -> bool:
        return should_crawl_deeper(priority, depth)

    def _process_child_links(self, page: PageContent, priority: int, depth: int, search_query: str) -> int:
        if not self._should_add_child_links(priority, depth):
            max_allowed = get_max_depth_for_priority(priority)
            if depth >= max_allowed and max_allowed > 0:
                logger.debug(f"   📊 已达最大深度 {max_allowed}，不再添加子链接")
            return 0

        if not page.links:
            return 0

        child_priority = calculate_child_priority(priority)
        child_depth = depth + 1

        child_links = []
        for link in page.links:
            child_links.append({
                "url": link.get("url", ""),
                "title": link.get("text", ""),
                "priority": child_priority,
                "depth": child_depth,
                "parent_url": page.url
            })

        added = self.state.add_child_links(
            links=child_links,
            parent_url=page.url,
            parent_priority=priority,
            parent_depth=depth,
            parent_search_query=search_query
        )

        if added > 0:
            self.stats["child_links_added"] += added
            max_depth = get_max_depth_for_priority(priority)
            logger.info(f"   🔗 深度爬取: 添加 {added} 个子链接 (depth={child_depth}, max={max_depth}, priority={child_priority})")

        return added

    # ==========================================================================
    # 核心抓取工具（保持不变）
    # ==========================================================================

    async def fetch_by_priority(self, priority_level: str = "high", limit: int = 5) -> Dict[str, Any]:
        """按优先级抓取URL"""
        await self.start()

        level_names = {
            "high": "🔴 高优先级",
            "medium": "🟡 中优先级",
            "low": "⚪ 低优先级",
            "all": "📋 全部"
        }

        logger.info(f"📥 按优先级抓取: {level_names.get(priority_level, priority_level)}")

        if self.state._storage:
            url_items = self.state._storage.pop_and_mark_fetching(limit, priority_level)
        else:
            urls = self.state.pop_pending(limit, priority_level)
            url_items = [{"url": u, "priority": 50, "depth": 0, "search_query": ""} for u in urls]

        if not url_items:
            logger.warning(f"   没有 {priority_level} 优先级的URL可抓取")
            return {
                "fetched": 0, "valid": 0, "saved": 0, "duplicate": 0,
                "prefilter_blocked": 0, "child_links_added": 0,
                "priority_level": priority_level, "error": "没有URL"
            }

        logger.info(f"   准备抓取 {len(url_items)} 个 {priority_level} 优先级URL")

        fetched_count = 0
        valid_count = 0
        saved_count = 0
        duplicate_count = 0
        prefilter_blocked_count = 0
        total_child_links = 0

        for item in url_items:
            url = item['url']
            url_priority = item.get('priority', 50)
            url_depth = item.get('depth', 0)
            search_query = item.get('search_query', self.state.current_search_query or "")

            if self._is_domain_blocked(url):
                domain = extract_domain(url)
                self.stats["domain_skipped"] += 1
                self.state.mark_failed(url, f"域名 {domain} 连续失败，已跳过")
                logger.info(f"   ⏭️ 跳过: 域名 {domain} 已被标记为不可达")
                continue

            if url_depth in self.stats["depth_crawls"]:
                self.stats["depth_crawls"][url_depth] += 1

            self.stats["fetches"] += 1
            self.state.add_visited(url)

            logger.info(f"   📄 [{fetched_count + 1}/{len(url_items)}] 抓取: {url[:60]}... (depth={url_depth}, priority={url_priority})")
            if search_query:
                logger.info(f"      来源搜索词: {search_query}")

            page = await self.browser.fetch_page(url, extract_same_domain_only=True)
            fetched_count += 1

            if not page.is_valid():
                if page.error:
                    error_msg = page.error
                elif not page.content or len(page.content) == 0:
                    error_msg = "页面内容为空（可能被反爬拦截或需要登录）"
                else:
                    error_msg = f"内容不足(仅{len(page.content)}字，需>100字)"

                self.state.mark_failed(url, error_msg)
                self.state.consecutive_failures += 1
                logger.warning(f"      ❌ 抓取失败: {error_msg}")
                self._record_domain_failure(url)
                continue

            self.state.consecutive_failures = 0
            valid_count += 1
            self._record_domain_success(url)

            page.priority = url_priority
            page.depth = url_depth
            page.search_query = search_query

            content_length = len(page.content) if page.content else 0
            logger.info(f"      📝 标题: {page.title[:50] if page.title else 'N/A'}...")
            logger.info(f"      📏 正文长度: {content_length:,} 字")

            evaluation = await self.evaluate_content(page.url, page.title, page.content, page)

            if hasattr(evaluation, 'prefilter_blocked') and evaluation.prefilter_blocked:
                prefilter_blocked_count += 1
                continue

            if evaluation.is_duplicate:
                duplicate_count += 1
                continue

            if evaluation.is_acceptable():
                result = await self.save_result(
                    page.url, page.title, page.content,
                    evaluation.overall_score, depth=url_depth
                )

                if result.get("success"):
                    saved_count += 1
                    child_added = self._process_child_links(
                        page=page, priority=url_priority,
                        depth=url_depth, search_query=search_query
                    )
                    total_child_links += child_added
                    if page.links:
                        logger.info(f"      🔗 提取子链接: {len(page.links)} 个 (新增 {child_added} 个)")
            else:
                self.state.total_rejected += 1
                logger.info(f"      ❌ 拒绝原因: {evaluation.reason[:80]}...")

            if self.state.is_completed():
                logger.success("🎉 已达到目标数量!")
                break

        logger.info(f"   📊 {priority_level} 优先级抓取完成:")
        logger.info(f"      抓取={fetched_count}, 有效={valid_count}, 保存={saved_count}")
        logger.info(f"      重复={duplicate_count}, 预过滤拦截={prefilter_blocked_count}")
        if total_child_links > 0:
            logger.info(f"      🔗 新增子链接={total_child_links}")
        if self._domain_skip_set:
            logger.info(f"      🚫 已标记不可达域名: {', '.join(self._domain_skip_set)}")

        return {
            "fetched": fetched_count,
            "valid": valid_count,
            "saved": saved_count,
            "duplicate": duplicate_count,
            "prefilter_blocked": prefilter_blocked_count,
            "child_links_added": total_child_links,
            "priority_level": priority_level
        }

    # ==========================================================================
    # 统计
    # ==========================================================================

    def get_stats(self) -> Dict[str, Any]:
        result: Dict[str, Any] = dict(self.stats)
        if self.browser:
            result["browser"] = self.browser.get_stats()

        result["state"] = {
            "saved": self.state.current_count,
            "visited": len(self.state.visited_urls),
            "pending": len(self.state.pending_urls),
            "fetching": len(self.state.fetching_urls),
            "duplicate": self.state.total_duplicate,
            "evaluated": self.state.total_evaluated,
            "rejected": self.state.total_rejected,
            "child_links_added": self.state.total_child_links_added
        }

        result["jsonl"] = {
            "saved_urls": len(self._saved_urls_in_jsonl),
            "duplicates_skipped": self.stats.get("jsonl_duplicates_skipped", 0)
        }

        result["depth_distribution"] = self.stats.get("depth_crawls", {})

        result["prefilter"] = {
            "total_blocked": self.stats.get("prefilter_blocked", 0),
            "title_blocked": self.stats.get("prefilter_title_blocked", 0),
            "short_content": self.stats.get("prefilter_short_content", 0),
            "date_density": self.stats.get("prefilter_date_density", 0),
            "content_keywords": self.stats.get("prefilter_content_keywords", 0),
            "list_page": self.stats.get("prefilter_list_page", 0),
        }

        result["domain_tracking"] = {
            "blocked_domains": list(self._domain_skip_set),
            "domain_skipped_count": self.stats.get("domain_skipped", 0),
            "failure_counts": dict(self._domain_failure_count),
        }

        return result
