"""
🎭 浏览器服务 - browser_service.py (修复版)

修复内容：
1. ⭐ 修复 _remove_noise_elements 中的 'NoneType' 错误
2. ⭐ 简化 class 属性获取逻辑
3. ⭐ 增加对 settings 属性的防御性检查
"""
import asyncio
import random
import re
import time
from typing import Optional, List, Dict, Tuple
from urllib.parse import urljoin, urlparse, quote
from contextlib import asynccontextmanager

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Route,
    TimeoutError as PlaywrightTimeout
)
from bs4 import BeautifulSoup, Tag
from loguru import logger

try:
    from playwright_stealth import stealth_async
    HAS_STEALTH = True
except ImportError:
    HAS_STEALTH = False

from settings import settings, get_url_priority
from schemas import PageContent, SearchResult

# 导入统一的工具函数
from utils import (
    generate_text_hash,
    extract_domain,
    is_same_domain,
    normalize_url
)

# ⭐ 需要拦截的二进制文件扩展名
IGNORED_EXTENSIONS = [
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
    '.zip', '.rar', '.7z', '.tar', '.gz',
    '.exe', '.msi', '.dmg', '.iso', '.pkg',
    '.mp4', '.mp3', '.avi', '.mkv', '.mov', '.wmv', '.flv',
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.svg', '.ico',
    '.woff', '.woff2', '.ttf', '.eot', '.otf',
]

# ⭐ 需要移除的噪音元素关键词
NOISE_KEYWORDS = [
    'footer', 'header', 'nav', 'navbar', 'navigation', 'menu', 'sidebar',
    'aside', 'widget', 'breadcrumb',
    'copyright', 'copy-right', 'legal', 'disclaimer', 'license',
    'related', 'recommend', 'suggestion', 'more-link', 'read-more',
    'friend-link', 'friendlink', 'blogroll', 'link-list', 'links',
    'ad', 'ads', 'advert', 'advertisement', 'banner', 'promo', 'sponsor',
    'share', 'social', 'follow', 'subscribe', 'newsletter',
    'comment', 'comments', 'respond', 'reply', 'discussion',
    'popup', 'modal', 'overlay', 'toast', 'notification',
    'pagination', 'pager', 'page-nav',
    'author-bio', 'author-info', 'about-author',
    'tag-cloud', 'category-list', 'archive',
]

DATE_PATTERNS = [
    r'\d{4}[-/年]\d{1,2}[-/月]\d{1,2}[日号]?',
    r'\d{4}\.\d{1,2}\.\d{1,2}',
    r'\d{1,2}[-/月]\d{1,2}[日号]?',
    r'发布时间[：:]\s*\d+',
    r'更新时间[：:]\s*\d+',
]


class RateLimiter:
    """速率限制器"""

    def __init__(self, min_interval: float = 1.5, max_concurrent: int = 5):
        self.min_interval = min_interval
        self._last_time = 0.0
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()

    @asynccontextmanager
    async def limit(self):
        await self._semaphore.acquire()
        try:
            async with self._lock:
                elapsed = time.time() - self._last_time
                if elapsed < self.min_interval:
                    await asyncio.sleep(self.min_interval - elapsed)
                self._last_time = time.time()
            yield
        finally:
            self._semaphore.release()


class BrowserService:
    """浏览器服务 (修复版)"""

    def __init__(self):
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.playwright = None

        self.rate_limiter = RateLimiter(
            min_interval=settings.agent.min_delay,
            max_concurrent=settings.agent.batch_size
        )

        self.stats = {
            "fetched": 0,
            "success": 0,
            "failed": 0,
            "searches": 0,
            "search_results": 0,
            "same_domain_links": 0,
            "cross_domain_links_skipped": 0,
            "resources_blocked": 0,
            "list_pages_detected": 0,
            "noise_elements_removed": 0,
        }

    async def start(self):
        """启动浏览器"""
        if self.browser:
            return

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=settings.browser.headless,
            args=['--no-sandbox', '--disable-dev-shm-usage']
        )

        self.context = await self.browser.new_context(
            viewport={'width': settings.browser.viewport_width, 'height': settings.browser.viewport_height},
            user_agent=random.choice(settings.browser.user_agents),
            locale='zh-CN',
        )

        await self.context.route("**/*", self._handle_route)
        logger.info("🎭 浏览器已启动")

    async def stop(self):
        """关闭浏览器"""
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

        self.browser = None
        self.context = None
        logger.info(f"🎭 浏览器已关闭 | 统计: 抓取={self.stats['fetched']}, 成功={self.stats['success']}, "
                   f"失败={self.stats['failed']}, 列表页={self.stats['list_pages_detected']}, "
                   f"去噪={self.stats['noise_elements_removed']}")

    async def _handle_route(self, route: Route):
        """拦截资源"""
        try:
            # 防御性检查
            blocked = settings.browser.blocked_resources or []
            if route.request.resource_type in blocked:
                self.stats["resources_blocked"] += 1
                await route.abort()
                return

            url_lower = route.request.url.lower()
            url_path = url_lower.split('?')[0]
            if any(url_path.endswith(ext) for ext in IGNORED_EXTENSIONS):
                self.stats["resources_blocked"] += 1
                await route.abort()
                return

            await route.continue_()
        except Exception:
            # 路由处理出错不应导致崩溃
            try:
                await route.continue_()
            except:
                pass

    def _is_valid_url(self, url: str) -> bool:
        """检查 URL 有效性"""
        if not url or not url.startswith('http'):
            return False
        url_lower = url.lower()
        if 'baidu.com/link' in url_lower:
            return False
        # 防御性检查
        blacklist = settings.filter.url_blacklist or []
        for pattern in blacklist:
            if pattern in url_lower:
                return False
        return True

    def _is_baidu_redirect(self, url: str) -> bool:
        """检查是否是百度跳转链接"""
        return 'baidu.com/link' in url.lower()

    @asynccontextmanager
    async def _get_page(self):
        """获取页面上下文"""
        if not self.browser:
            await self.start()

        page = await self.context.new_page()
        if HAS_STEALTH:
            try:
                await stealth_async(page)
            except:
                pass

        try:
            yield page
        finally:
            if not page.is_closed():
                await page.close()

    async def _apply_site_rules(self, page: Page, url: str):
        """应用站点规则"""
        try:
            domain = urlparse(url).netloc
            site_rules = settings.browser.site_rules or {}
            for site, js in site_rules.items():
                if site in domain:
                    try:
                        await page.evaluate(js)
                    except:
                        pass
                    break
        except Exception:
            pass

    # ==========================================================================
    # ⭐ 修复：_remove_noise_elements 方法
    # ==========================================================================

    def _get_tag_attribute(self, tag, attr_name: str) -> str:
        """安全获取标签属性字符串"""
        if not tag:
            return ""
        try:
            value = tag.get(attr_name)
            if value is None:
                return ""
            if isinstance(value, list):
                return " ".join(value)
            return str(value)
        except Exception:
            return ""

    def _remove_noise_elements(self, soup: BeautifulSoup) -> int:
        """
        ⭐ 激进去噪：移除所有可能的噪音元素 (修复版)
        """
        removed_count = 0

        # 1. 移除标准的无用标签
        for tag_name in ['script', 'style', 'nav', 'footer', 'header', 'aside',
                         'form', 'iframe', 'noscript', 'svg', 'button', 'input',
                         'select', 'textarea', 'canvas', 'video', 'audio']:
            for tag in soup.find_all(tag_name):
                tag.decompose()
                removed_count += 1

        # 2. 移除包含噪音关键词的 class 或 id
        noise_pattern = re.compile(
            '|'.join(NOISE_KEYWORDS),
            re.IGNORECASE
        )

        # 转换为 list 以避免在迭代时修改树结构导致的问题
        for tag in list(soup.find_all(True)):
            # 🛡️ 修复核心：安全获取属性
            class_str = self._get_tag_attribute(tag, 'class')
            id_str = self._get_tag_attribute(tag, 'id')

            # 如果 class 或 id 包含噪音关键词，移除该元素
            if noise_pattern.search(class_str) or noise_pattern.search(id_str):
                tag.decompose()
                removed_count += 1

        # 3. 移除隐藏元素
        hidden_pattern = re.compile(r'hidden|hide|invisible|display:\s*none', re.IGNORECASE)
        for tag in list(soup.find_all(True)):
            style = self._get_tag_attribute(tag, 'style')
            class_str = self._get_tag_attribute(tag, 'class')

            if hidden_pattern.search(style) or hidden_pattern.search(class_str):
                tag.decompose()
                removed_count += 1

        return removed_count

    def _remove_dense_link_areas(self, soup: BeautifulSoup, threshold: float = 0.7) -> int:
        """移除链接密集区域"""
        removed_count = 0

        for container in soup.find_all(['div', 'ul', 'ol', 'section', 'nav']):
            total_text = container.get_text(strip=True)
            if len(total_text) < 50:
                continue

            links = container.find_all('a')
            if len(links) < 5:
                continue

            link_text = ' '.join([a.get_text(strip=True) for a in links])

            if len(total_text) > 0:
                link_ratio = len(link_text) / len(total_text)
                if link_ratio > threshold and len(links) >= 5:
                    container.decompose()
                    removed_count += 1

        return removed_count

    def _detect_list_page(self, text: str, min_dates: int = 5, max_text_length: int = 1500) -> Tuple[bool, str]:
        """检测是否为列表页"""
        if not text:
            return True, "内容为空"

        date_count = 0
        for pattern in DATE_PATTERNS:
            matches = re.findall(pattern, text)
            date_count += len(matches)

        text_length = len(text.replace(' ', '').replace('\n', ''))
        if date_count >= min_dates and text_length < max_text_length:
            return True, f"日期密集({date_count}个)且内容较短({text_length}字)"

        if date_count >= 15:
            return True, f"日期过多({date_count}个)"

        list_indicators = [
            '更多>>', '更多 >>', '[详情]', '[详细]', '查看详情', '阅读全文',
            '...更多', '>>更多', '点击查看', '查看更多',
        ]
        indicator_count = sum(1 for ind in list_indicators if ind in text)
        if indicator_count >= 5:
            return True, f"列表页特征词过多({indicator_count}个)"

        read_more_pattern = r'(阅读全文|查看详情|了解更多|点击查看|查看全部)'
        read_more_count = len(re.findall(read_more_pattern, text))
        if read_more_count >= 5:
            return True, f"重复的'阅读更多'链接({read_more_count}个)"

        return False, ""

    def _deduplicate_content(self, content: str) -> str:
        """对提取的内容进行去重"""
        paragraphs = content.split('\n')
        seen_hashes = set()
        unique_paragraphs = []

        for para in paragraphs:
            para = para.strip()
            if len(para) < 20:
                continue

            para_hash = generate_text_hash(para)
            if para_hash not in seen_hashes:
                seen_hashes.add(para_hash)
                unique_paragraphs.append(para)

        return '\n'.join(unique_paragraphs)

    def _extract_same_domain_links(
        self,
        soup: BeautifulSoup,
        base_url: str,
        max_links: int = 20
    ) -> List[Dict]:
        """提取同域名链接"""
        links = []
        seen_urls = set()

        try:
            for a in soup.find_all('a', href=True):
                href = a['href']
                if not href or href.startswith(('#', 'javascript:', 'mailto:', 'tel:')):
                    continue

                full_url = urljoin(base_url, href)
                full_url = normalize_url(full_url)

                if not self._is_valid_url(full_url):
                    continue

                if full_url in seen_urls or full_url == base_url:
                    continue

                if not is_same_domain(full_url, base_url, strict=False):
                    self.stats["cross_domain_links_skipped"] += 1
                    continue

                seen_urls.add(full_url)
                link_title = a.get_text(strip=True)[:80]
                priority = get_url_priority(full_url, link_title)

                links.append({
                    "url": full_url,
                    "text": link_title,
                    "priority": priority,
                    "domain": extract_domain(full_url)
                })

                self.stats["same_domain_links"] += 1
                if len(links) >= max_links:
                    break
        except Exception as e:
            logger.debug(f"提取链接出错: {e}")

        links.sort(key=lambda x: x.get("priority", 50), reverse=True)
        return links

    def _extract_all_links(
        self,
        soup: BeautifulSoup,
        base_url: str,
        max_links: int = 20
    ) -> List[Dict]:
        """提取所有有效链接"""
        links = []
        seen_urls = set()

        try:
            for a in soup.find_all('a', href=True):
                href = a['href']
                full_url = urljoin(base_url, href)
                full_url = normalize_url(full_url)

                if not self._is_valid_url(full_url):
                    continue

                if full_url in seen_urls or full_url == base_url:
                    continue

                seen_urls.add(full_url)
                link_title = a.get_text(strip=True)[:80]
                priority = get_url_priority(full_url, link_title)

                links.append({
                    "url": full_url,
                    "text": link_title,
                    "priority": priority
                })

                if len(links) >= max_links:
                    break
        except Exception:
            pass

        links.sort(key=lambda x: x.get("priority", 50), reverse=True)
        return links

    def _extract_content(
        self,
        html: str,
        url: str,
        extract_same_domain_only: bool = True
    ) -> PageContent:
        """提取页面内容"""
        # 如果HTML为空，直接返回错误
        if not html:
            return PageContent(url=url, error="页面内容为空")

        try:
            soup = BeautifulSoup(html, 'lxml')
        except Exception as e:
            return PageContent(url=url, error=f"解析HTML失败: {e}")

        # 标题
        title = ""
        if soup.title:
            title = soup.title.get_text(strip=True)
        elif soup.find('h1'):
            title = soup.find('h1').get_text(strip=True)

        # 步骤1：激进去噪
        try:
            noise_removed = self._remove_noise_elements(soup)
            self.stats["noise_elements_removed"] += noise_removed
        except Exception as e:
            logger.debug(f"去噪过程出错: {e}")

        # 步骤2：移除链接密集区域
        try:
            dense_link_removed = self._remove_dense_link_areas(soup)
            self.stats["noise_elements_removed"] += dense_link_removed
        except Exception:
            pass

        # 主内容区域
        main = (
            soup.find('article') or
            soup.find('main') or
            soup.find(class_=re.compile(r'^(content|article|post|entry|body|main-content|post-content)$', re.I)) or
            soup.find(id=re.compile(r'^(content|article|post|main|main-content)$', re.I)) or
            soup.body
        )

        content = ""
        if main:
            texts = []
            seen_hashes = set()

            for p in main.find_all('p'):
                text = p.get_text(separator=' ', strip=True)
                if len(text) > 20:
                    text_hash = generate_text_hash(text)
                    if text_hash not in seen_hashes:
                        seen_hashes.add(text_hash)
                        texts.append(text)

            if len(''.join(texts)) < 500:
                for tag in main.find_all(['h2', 'h3', 'h4', 'li', 'td', 'span']):
                    text = tag.get_text(separator=' ', strip=True)
                    if len(text) > 20:
                        text_hash = generate_text_hash(text)
                        if text_hash not in seen_hashes:
                            seen_hashes.add(text_hash)
                            texts.append(text)

            if len(''.join(texts)) < 500:
                for div in main.find_all('div'):
                    if not div.find('div'):
                        text = div.get_text(separator=' ', strip=True)
                        if len(text) > 30:
                            text_hash = generate_text_hash(text)
                            if text_hash not in seen_hashes:
                                seen_hashes.add(text_hash)
                                texts.append(text)

            content = '\n'.join(texts)

        if len(content) < 100:
            content = soup.get_text(separator='\n', strip=True)

        content = re.sub(r'\s+', ' ', content)

        # 步骤3：列表页检测
        is_list_page, list_reason = self._detect_list_page(content)
        if is_list_page:
            self.stats["list_pages_detected"] += 1
            return PageContent(
                url=url,
                title=title[:150],
                content="",
                word_count=0,
                links=[],
                domain=extract_domain(url),
                error=f"列表页: {list_reason}",
                is_list_page=True
            )

        content = self._deduplicate_content(content)
        content = content[:12000]

        links = []
        try:
            if extract_same_domain_only:
                links = self._extract_same_domain_links(soup, url)
            else:
                links = self._extract_all_links(soup, url)
        except Exception:
            pass

        return PageContent(
            url=url,
            title=title[:150],
            content=content,
            word_count=len(content),
            links=links,
            domain=extract_domain(url),
            is_list_page=False
        )

    async def fetch_page(
        self,
        url: str,
        extract_same_domain_only: bool = True
    ) -> PageContent:
        """抓取页面"""
        self.stats["fetched"] += 1

        try:
            async with self.rate_limiter.limit():
                async with self._get_page() as page:
                    # 增加页面加载超时容错
                    try:
                        response = await page.goto(url, timeout=settings.browser.timeout, wait_until='domcontentloaded')
                    except Exception as e:
                        # 如果导航失败，直接返回错误
                        self.stats["failed"] += 1
                        return PageContent(url=url, error=f"导航失败: {str(e)[:100]}")

                    if not response:
                        self.stats["failed"] += 1
                        return PageContent(url=url, error="无响应")

                    final_url = page.url
                    if final_url != url:
                        logger.debug(f"   重定向: {url[:40]}... -> {final_url[:40]}...")

                    await self._apply_site_rules(page, final_url)

                    try:
                        await page.evaluate("window.scrollBy(0, 500)")
                        await asyncio.sleep(0.3)
                    except:
                        pass

                    try:
                        html = await page.content()
                    except Exception as e:
                        return PageContent(url=url, error=f"获取HTML失败: {str(e)}")

                    result = self._extract_content(html, final_url, extract_same_domain_only)

                    self.stats["success"] += 1
                    return result

        except PlaywrightTimeout:
            self.stats["failed"] += 1
            return PageContent(url=url, error="超时")
        except Exception as e:
            self.stats["failed"] += 1
            # 捕获所有未预料的异常，确保不会崩溃
            import traceback
            traceback.print_exc()
            return PageContent(url=url, error=f"未知错误: {str(e)[:100]}")

    async def batch_fetch(
        self,
        urls: List[str],
        extract_same_domain_only: bool = True
    ) -> List[PageContent]:
        """批量抓取"""
        tasks = [self.fetch_page(url, extract_same_domain_only) for url in urls]
        return await asyncio.gather(*tasks)

    async def _resolve_baidu_redirect(self, page: Page, href: str) -> Optional[str]:
        """解析百度跳转链接"""
        try:
            test_page = await self.context.new_page()
            try:
                await test_page.goto(href, timeout=8000, wait_until='domcontentloaded')
                final_url = test_page.url

                if 'baidu.com' not in final_url:
                    return final_url
            finally:
                if not test_page.is_closed():
                    await test_page.close()
        except:
            pass
        return None

    async def search_baidu(self, query: str, num: int = 10) -> List[SearchResult]:
        """百度搜索"""
        self.stats["searches"] += 1
        results = []

        async with self._get_page() as page:
            try:
                await page.goto(f"https://www.baidu.com/s?wd={quote(query)}", timeout=settings.browser.timeout)
                await asyncio.sleep(1.5)

                items = await page.query_selector_all('.result.c-container, .c-container')

                for item in items[:num * 2]:
                    try:
                        real_url = None

                        mu = await item.get_attribute('mu')
                        if mu and mu.startswith('http') and 'baidu.com' not in mu:
                            real_url = mu

                        if not real_url:
                            data_log = await item.get_attribute('data-log')
                            if data_log:
                                import json
                                try:
                                    log_data = json.loads(data_log)
                                    if 'mu' in log_data and log_data['mu'].startswith('http'):
                                        real_url = log_data['mu']
                                except:
                                    pass

                        title_elem = await item.query_selector('h3 a')
                        if not title_elem:
                            continue

                        title = await title_elem.inner_text()
                        href = await title_elem.get_attribute('href')

                        if not real_url and href and self._is_baidu_redirect(href):
                            real_url = await self._resolve_baidu_redirect(page, href)

                        if not real_url:
                            real_url = href

                        if real_url and self._is_valid_url(real_url):
                            priority = get_url_priority(real_url, title.strip())

                            results.append(SearchResult(
                                url=real_url,
                                title=title.strip(),
                                priority=priority,
                                source='baidu'
                            ))
                    except Exception:
                        continue

            except Exception as e:
                logger.error(f"百度搜索出错: {e}")

        self.stats["search_results"] += len(results)
        return results[:num]

    async def search_bing(self, query: str, num: int = 10) -> List[SearchResult]:
        """Bing 搜索"""
        self.stats["searches"] += 1
        results = []

        async with self._get_page() as page:
            try:
                await page.goto(f"https://cn.bing.com/search?q={quote(query)}", timeout=settings.browser.timeout)
                await asyncio.sleep(1.5)

                items = await page.query_selector_all('li.b_algo')

                for item in items[:num * 2]:
                    try:
                        title_elem = await item.query_selector('h2 a')
                        if not title_elem:
                            continue

                        title = await title_elem.inner_text()
                        url = await title_elem.get_attribute('href')

                        if url and self._is_valid_url(url):
                            priority = get_url_priority(url, title.strip())
                            results.append(SearchResult(
                                url=url,
                                title=title.strip(),
                                priority=priority,
                                source='bing'
                            ))
                    except Exception:
                        continue

            except Exception as e:
                logger.error(f"Bing搜索出错: {e}")

        self.stats["search_results"] += len(results)
        return results[:num]

    async def search_all(self, query: str, num: int = 10) -> List[SearchResult]:
        """综合搜索"""
        results_baidu = await self.search_baidu(query, num)
        # 如果百度结果少，尝试 Bing
        if len(results_baidu) < 5:
            results_bing = await self.search_bing(query, num)

            # 合并去重
            urls = {r.url for r in results_baidu}
            for r in results_bing:
                if r.url not in urls:
                    results_baidu.append(r)

        return results_baidu[:num]

    def get_stats(self) -> Dict:
        """获取统计信息"""
        return self.stats.copy()
