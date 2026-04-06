# tools.py - 所有工具类整合文件（11个Tool）
"""
TextProcessing Agent 工具集
所有 11 个工具整合在一个文件中，便于管理和维护

修改说明（v2 — 全农业领域泛化）:
- TaggingTool：删除硬编码 AGRI_KEYWORDS，改为从 processing_rules.yaml 配置文件读取
- NoiseRemovalTool：省级导航正则由枚举省份改为通用行政区划匹配
- 其余工具保持原有逻辑不变
"""
import re
import time
import string
import json
import hashlib
import functools
import yaml
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Any
from datetime import datetime
from loguru import logger
import jieba
import jieba.analyse

from settings import settings
from schemas import (
    RawArticle, ProcessedArticle, TextChunk, EmbeddedChunk,
    DataStatistics
)


# ==================== 1. DataLoaderTool ====================
class DataLoaderTool:
    """
    数据加载工具
    功能：加载 JSONL 数据文件，进行初步解析和统计分析
    """

    def __init__(self):
        self.loaded_files: List[str] = []

    def load(self, input_path: Path) -> List[RawArticle]:
        """
        加载 JSONL 文件或目录下所有 JSONL 文件

        Args:
            input_path: 输入文件或目录路径

        Returns:
            原始文章列表
        """
        articles = []
        files = self._get_jsonl_files(input_path)

        # 只加载 articles_*.jsonl 文件，忽略 results_*.jsonl 等状态文件
        files = [f for f in files if f.name.startswith('articles_')]

        if not files:
            logger.warning(f"未找到 JSONL 文件: {input_path}")
            return articles

        for file_path in files:
            logger.info(f"加载文件: {file_path}")
            file_articles = self._load_single_file(file_path)
            articles.extend(file_articles)
            self.loaded_files.append(str(file_path))

        logger.info(f"共加载 {len(articles)} 篇文章，来自 {len(files)} 个文件")
        return articles

    def _get_jsonl_files(self, path: Path) -> List[Path]:
        """获取所有 JSONL 文件"""
        path = Path(path)
        if path.is_file() and path.suffix == '.jsonl':
            return [path]
        if path.is_dir():
            return list(path.glob("*.jsonl"))
        return []

    def _load_single_file(self, file_path: Path) -> List[RawArticle]:
        """加载单个文件"""
        articles = []
        with open(file_path, 'r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    article = RawArticle(**data)
                    articles.append(article)
                except json.JSONDecodeError as e:
                    logger.warning(f"JSON 解析失败 [{file_path}:{line_num}]: {e}")
                except Exception as e:
                    logger.warning(f"文章解析失败 [{file_path}:{line_num}]: {e}")
        return articles

    def get_statistics(self, articles: List[RawArticle]) -> DataStatistics:
        """
        统计数据特征

        Args:
            articles: 文章列表

        Returns:
            数据统计信息
        """
        if not articles:
            return DataStatistics()

        word_counts = [a.word_count for a in articles]
        domains = [a.domain for a in articles]
        domain_counts = {}
        for d in domains:
            domain_counts[d] = domain_counts.get(d, 0) + 1

        return DataStatistics(
            total_count=len(articles),
            total_words=sum(word_counts),
            avg_word_count=sum(word_counts) / len(articles),
            min_word_count=min(word_counts),
            max_word_count=max(word_counts),
            domains=list(set(domains)),
            domain_counts=domain_counts
        )

    def quick_statistics(self, input_path: Path, sample_size: int = 50) -> DataStatistics:
        """
        快速采样统计（不完整加载所有数据）
        用于 Planner 阶段，避免重复加载

        Args:
            input_path: 输入路径
            sample_size: 采样数量

        Returns:
            数据统计信息
        """
        files = self._get_jsonl_files(input_path)
        files = [f for f in files if f.name.startswith('articles_')]

        if not files:
            return DataStatistics()

        # 统计总行数和采样
        total_count = 0
        sampled_articles = []

        for file_path in files:
            with open(file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                total_count += len([l for l in lines if l.strip()])

                # 采样
                for line in lines[:sample_size // len(files) + 1]:
                    if len(sampled_articles) >= sample_size:
                        break
                    try:
                        data = json.loads(line.strip())
                        sampled_articles.append(RawArticle(**data))
                    except:
                        pass

        if not sampled_articles:
            return DataStatistics(total_count=total_count)

        word_counts = [a.word_count for a in sampled_articles]
        domains = [a.domain for a in sampled_articles]
        domain_counts = {}
        for d in domains:
            domain_counts[d] = domain_counts.get(d, 0) + 1

        return DataStatistics(
            total_count=total_count,
            total_words=sum(word_counts) * (total_count // len(sampled_articles)),
            avg_word_count=sum(word_counts) / len(sampled_articles),
            min_word_count=min(word_counts),
            max_word_count=max(word_counts),
            domains=list(set(domains)),
            domain_counts=domain_counts
        )


# ==================== 2. TextNormalizeTool ====================
class TextNormalizeTool:
    """
    文本规范化工具
    功能：统一编码、处理零宽字符、特殊 Unicode 字符、HTML 实体等
    """

    # 零宽字符和特殊 Unicode 字符
    ZERO_WIDTH_CHARS = re.compile(r'[\u200b-\u200f\u2028-\u202f\u2060-\u206f\ufeff]')

    # HTML 实体映射
    HTML_ENTITIES = {
        '&nbsp;': ' ',
        '&lt;': '<',
        '&gt;': '>',
        '&amp;': '&',
        '&quot;': '"',
        '&apos;': "'",
        '&#39;': "'",
        '&#34;': '"',
        '&ldquo;': '\u201c',
        '&rdquo;': '\u201d',
        '&lsquo;': '\u2018',
        '&rsquo;': '\u2019',
        '&mdash;': '\u2014',
        '&ndash;': '\u2013',
        '&hellip;': '\u2026',
        '&copy;': '\u00a9',
        '&reg;': '\u00ae',
        '&trade;': '\u2122',
    }

    def normalize(self, text: str) -> str:
        """
        规范化文本

        Args:
            text: 原始文本

        Returns:
            规范化后的文本
        """
        if not text:
            return ""

        # 1. 移除零宽字符
        text = self.ZERO_WIDTH_CHARS.sub('', text)

        # 2. 替换 HTML 实体
        for entity, char in self.HTML_ENTITIES.items():
            text = text.replace(entity, char)

        # 3. 处理 HTML 数字实体 &#xxx;
        text = re.sub(r'&#(\d+);', lambda m: chr(int(m.group(1))), text)
        text = re.sub(r'&#x([0-9a-fA-F]+);', lambda m: chr(int(m.group(1), 16)), text)

        # 4. 统一换行符
        text = text.replace('\r\n', '\n').replace('\r', '\n')

        # 5. 统一空白字符（保留换行）
        text = re.sub(r'[^\S\n]+', ' ', text)

        # 6. 移除连续的空行（保留最多两个换行）
        text = re.sub(r'\n{3,}', '\n\n', text)

        # 7. 移除行首行尾空格
        lines = [line.strip() for line in text.split('\n')]
        text = '\n'.join(lines)

        return text.strip()

    def normalize_article(self, article: RawArticle) -> RawArticle:
        """规范化整篇文章"""
        return RawArticle(
            url=article.url,
            title=self.normalize(article.title),
            content=self.normalize(article.content),
            word_count=article.word_count,
            overall_score=article.overall_score,
            domain=article.domain,
            saved_at=article.saved_at
        )


# ==================== 3. NoiseRemovalTool (增强版 — 通用化) ====================
class NoiseRemovalTool:
    """
    噪声去除工具（增强版 — 全领域通用化）
    功能：移除网站版权声明、广告信息、导航栏文字、平台特征噪声、政府网站导航链接等

    v2 修改说明：
    - 省级导航正则由枚举省份名称改为通用行政区划匹配（[\u4e00-\u9fa5]{2,8}）
    - 政府网站导航正则由枚举"林业|农业"改为通用局/委/厅/部匹配
    - 其余规则保持不变
    """

    # 默认噪声模式（通用化版本）
    DEFAULT_PATTERNS = [
        # ========== 搜狐平台 ==========
        (r'返回搜狐，查看更多', '搜狐导航'),
        (r'责任编辑：[^\n]{0,20}', '编辑信息'),
        (r'声明：该文观点仅代表作者本人[^\n]*', '免责声明'),

        # ========== 通用版权声明 ==========
        (r'版权所有[^\n]*保留所有权利[^\n]*', '版权声明'),
        (r'Copyright[^\n]*All Rights Reserved[^\n]*', '版权声明'),
        (r'本文[由来]源于网络[^\n]*', '来源声明'),
        (r'转载请注明[^\n]*', '转载声明'),
        (r'©\s*\d{4}[^\n]*', '版权年份'),
        (r'版权所有\s*Copyright[^\n]*', '版权声明'),

        # ========== 政府网站导航链接（通用化） ==========
        # 通用行政区划 + 部委/厅/局/委 匹配，不再枚举具体省份
        (r'(?:[\u4e00-\u9fa5]{2,8}(?:省|市|自治区|地区|新区|特别行政区))?'
         r'\s*(?:[\u4e00-\u9fa5]{2,10})'
         r'(?:局|厅|部|委|委员会|办公室|中心|站|所|院)'
         r'(?:\s*http://[^\s]+)?',
         '政府导航链接'),
        (r'关注[\u4e00-\u9fa5]*网\s*', '网站链接'),
        (r'主办单位：[^\n]+\s*', '网站信息'),
        (r'承办单位：[^\n]+\s*', '网站信息'),
        (r'开办单位：[^\n]+\s*', '网站信息'),
        (r'联系方式：[\d\-]+\s*', '联系方式'),
        (r'新公网安备\s*\d+号\s*', '备案信息'),
        # 通用 ICP 备案号（不再枚举省份简称）
        (r'[\u4e00-\u9fa5]ICP备\d+号[\-\d]*\s*', '备案信息'),
        (r'政府网站标识码：\d+\s*', '政府标识'),
        (r'https?://[a-zA-Z0-9\.\-/_]+\.gov\.cn[^\s]*\s*', '政府网址'),

        # ========== 网站底部信息 ==========
        (r'共\s*\d+\s*页\s*首页\s*上一页[^\n]*下一页[^\n]*末页[^\n]*', '分页导航'),
        (r'跳转至\s*页\s*GO', '分页导航'),
        (r'首页\s*上一页\s*\d+\s*\d+\s*\d+\s*下一页\s*末页', '分页导航'),

        # ========== 关注引导 ==========
        (r'关注[我们]*.*?微信公众号[^\n]*', '公众号推广'),
        (r'点击[上下方]*.*?关注[^\n]*', '关注引导'),
        (r'扫描[二维码]*.*?关注[^\n]*', '关注引导'),
        (r'长按[识别]*.*?关注[^\n]*', '关注引导'),

        # ========== 广告相关 ==========
        (r'广告[：:][^\n]*', '广告'),
        (r'推广[：:][^\n]*', '推广'),
        (r'赞助[^\n]*', '赞助'),

        # ========== 编辑信息 ==========
        (r'编辑[：:][^\n]{0,30}', '编辑信息'),
        (r'来源[：:][^\n]{0,50}', '来源信息'),
        (r'作者[：:][^\n]{0,30}', '作者信息'),
        (r'记者[：:][^\n]{0,30}', '记者信息'),
        (r'发布者：[^\n]{0,50}', '发布者信息'),
        (r'发布时间：[^\n]{0,30}', '发布时间'),
        (r'浏览次数：\s*\d+\s*', '浏览次数'),
        (r'产生日期：[\d\-\s:]+', '产生日期'),

        # ========== 阅读引导 ==========
        (r'阅读原文', '阅读引导'),
        (r'展开全文', '展开引导'),
        (r'点击查看更多', '查看引导'),
        (r'更多精彩[^\n]*', '更多引导'),

        # ========== 网页残留标记 ==========
        (r'图片均为受访者提供', '图片说明'),
        (r'（\s*记者\s*[^\)]+\s*）', '记者署名'),
    ]

    def __init__(self, rules_path: Optional[str] = None):
        """
        初始化噪声去除工具

        Args:
            rules_path: 自定义规则文件路径（YAML格式）
        """
        self.patterns = self._load_patterns(rules_path)
        logger.info(f"NoiseRemovalTool 加载了 {len(self.patterns)} 条噪声模式")

    def _load_patterns(self, rules_path: Optional[str]) -> List[Tuple[re.Pattern, str]]:
        """加载噪声模式"""
        patterns = []

        # 加载默认模式
        for pattern, name in self.DEFAULT_PATTERNS:
            try:
                compiled = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
                patterns.append((compiled, name))
            except re.error as e:
                logger.warning(f"正则表达式编译失败 [{pattern}]: {e}")

        # 加载自定义规则
        if rules_path:
            custom_rules_path = Path(rules_path)
            if custom_rules_path.exists():
                try:
                    with open(custom_rules_path, 'r', encoding='utf-8') as f:
                        config = yaml.safe_load(f)
                    for rule in config.get('noise_patterns', []):
                        pattern = re.compile(rule['pattern'], re.IGNORECASE | re.MULTILINE)
                        patterns.append((pattern, rule.get('name', 'custom')))
                    logger.info(f"加载了 {len(config.get('noise_patterns', []))} 条自定义规则")
                except Exception as e:
                    logger.warning(f"加载自定义规则失败: {e}")
            else:
                logger.debug(f"自定义规则文件不存在: {rules_path}")

        return patterns

    def remove(self, text: str) -> Tuple[str, int]:
        """
        移除噪声

        Args:
            text: 输入文本

        Returns:
            (清理后文本, 移除的噪声数量)
        """
        if not text:
            return "", 0

        removed_count = 0

        for pattern, _ in self.patterns:
            text, count = pattern.subn('', text)
            removed_count += count

        # 清理多余空行
        text = re.sub(r'\n{3,}', '\n\n', text)

        # 清理行首行尾空格
        lines = [line.strip() for line in text.split('\n')]
        text = '\n'.join(line for line in lines if line)

        return text.strip(), removed_count

    def remove_from_article(self, article: RawArticle) -> Tuple[RawArticle, int]:
        """从文章中移除噪声"""
        cleaned_content, removed_count = self.remove(article.content)
        cleaned_title, title_removed = self.remove(article.title)

        return RawArticle(
            url=article.url,
            title=cleaned_title,
            content=cleaned_content,
            word_count=len(cleaned_content),
            overall_score=article.overall_score,
            domain=article.domain,
            saved_at=article.saved_at
        ), removed_count + title_removed


# ==================== 4. ContentQualityFilterTool ====================
class ContentQualityFilterTool:
    """
    内容质量过滤工具
    功能：识别并过滤纯目录/大纲型内容，过滤字数过少的文本
    """

    # 目录指示词
    TOC_INDICATORS = [
        '第一章', '第二章', '第三章', '第四章', '第五章',
        '第一节', '第二节', '第三节',
        '目录', '章节', '索引',
        '···', '...', '……',
        '页码', 'Page',
    ]

    # 低质量内容特征
    LOW_QUALITY_PATTERNS = [
        r'^[\d\s\.、，。]+$',  # 纯数字和标点
        r'^[\s]+$',  # 纯空白
    ]

    def __init__(self, min_length: int = None, max_length: int = None):
        """
        初始化内容质量过滤工具

        Args:
            min_length: 最小内容长度
            max_length: 最大内容长度
        """
        self.min_length = min_length or settings.min_content_length
        self.max_length = max_length or settings.max_content_length
        self.low_quality_patterns = [re.compile(p) for p in self.LOW_QUALITY_PATTERNS]

    def filter(self, article: RawArticle) -> Tuple[bool, str, float]:
        """
        判断文章是否应该保留

        Args:
            article: 待检查的文章

        Returns:
            (是否保留, 原因, 质量分数)
        """
        content = article.content

        # 检查最小长度
        if len(content) < self.min_length:
            return False, f"内容过短: {len(content)} < {self.min_length}", 0.0

        # 检查最大长度
        if len(content) > self.max_length:
            return False, f"内容过长: {len(content)} > {self.max_length}", 0.0

        # 检查是否为目录型内容
        if self._is_toc_content(content):
            return False, "检测为目录/大纲型内容", 0.2

        # 检查内容密度
        density = self._content_density(content)
        if density < 0.3:
            return False, f"内容密度过低: {density:.2f}", density

        # 检查低质量模式
        for pattern in self.low_quality_patterns:
            if pattern.match(content):
                return False, "匹配低质量模式", 0.1

        # 计算综合质量分数
        quality_score = self._calculate_quality_score(content, density)

        return True, "通过质量检查", quality_score

    def _is_toc_content(self, text: str) -> bool:
        """检测是否为目录型内容"""
        indicator_count = sum(1 for ind in self.TOC_INDICATORS if ind in text)

        # 如果目录指示词超过3个，且内容较短
        if indicator_count >= 3 and len(text) < 1000:
            return True

        # 检查是否大部分是短行（目录特征）
        lines = [l for l in text.split('\n') if l.strip()]
        if lines:
            short_lines = sum(1 for l in lines if len(l) < 30)
            if short_lines / len(lines) > 0.7:
                return True

        return False

    def _content_density(self, text: str) -> float:
        """
        计算内容密度（中文字符占比）
        """
        if not text:
            return 0.0
        chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', text))
        return chinese_chars / len(text)

    def _calculate_quality_score(self, content: str, density: float) -> float:
        """计算综合质量分数"""
        # 基础分：内容密度
        score = density * 0.5

        # 长度加分
        length = len(content)
        if 500 <= length <= 5000:
            score += 0.3
        elif 200 <= length < 500 or 5000 < length <= 10000:
            score += 0.2
        else:
            score += 0.1

        # 段落结构加分
        paragraphs = [p for p in content.split('\n\n') if p.strip()]
        if 3 <= len(paragraphs) <= 20:
            score += 0.2
        elif len(paragraphs) > 0:
            score += 0.1

        return min(score, 1.0)


# ==================== 5. InternalDeduplicationTool ====================
class InternalDeduplicationTool:
    """
    内部去重工具
    功能：移除文章内部重复的段落或句子
    """

    def __init__(self, similarity_threshold: float = 0.9):
        """
        初始化内部去重工具

        Args:
            similarity_threshold: 相似度阈值
        """
        self.similarity_threshold = similarity_threshold

    def remove_internal_duplicates(self, text: str) -> Tuple[str, int]:
        """
        移除文章内部重复段落

        Args:
            text: 输入文本

        Returns:
            (去重后文本, 移除的重复段落数)
        """
        if not text:
            return "", 0

        # 按段落分割（双换行或单换行）
        paragraphs = re.split(r'\n\s*\n|\n', text)
        paragraphs = [p.strip() for p in paragraphs if p.strip()]

        if len(paragraphs) <= 1:
            return text, 0

        # 记录已见段落的哈希
        seen_hashes = {}
        unique_paragraphs = []
        removed_count = 0

        for para in paragraphs:
            # 忽略太短的段落
            if len(para) < 20:
                unique_paragraphs.append(para)
                continue

            # 计算段落哈希（规范化后）
            normalized = re.sub(r'\s+', '', para)
            para_hash = hashlib.md5(normalized.encode()).hexdigest()

            # 检查是否重复
            if para_hash in seen_hashes:
                removed_count += 1
                continue

            # 检查相似性（针对略有不同的重复）
            is_similar = False
            for seen_para, _ in seen_hashes.values():
                if self._is_similar(para, seen_para):
                    is_similar = True
                    removed_count += 1
                    break

            if not is_similar:
                seen_hashes[para_hash] = (para, len(unique_paragraphs))
                unique_paragraphs.append(para)

        return '\n\n'.join(unique_paragraphs), removed_count

    def _is_similar(self, text1: str, text2: str) -> bool:
        """检查两段文本是否相似"""
        # 长度差异过大，不相似
        if abs(len(text1) - len(text2)) / max(len(text1), len(text2)) > 0.3:
            return False

        # 简单的字符级相似度
        set1 = set(text1)
        set2 = set(text2)
        intersection = len(set1 & set2)
        union = len(set1 | set2)

        if union == 0:
            return False

        similarity = intersection / union
        return similarity >= self.similarity_threshold


# ==================== 6. DeduplicationTool ====================
class DeduplicationTool:
    """
    文章去重工具
    功能：基于标题相似度和内容 SimHash 检测并合并/去除重复文章
    """

    # 中文标点符号
    CHINESE_PUNCTUATION = '，。！？；：""''【】（）《》、·…—～￥％＃＠＆＊'

    def __init__(self, threshold: float = None):
        """
        初始化去重工具

        Args:
            threshold: 相似度阈值（0-1），超过此值认为重复
        """
        self.threshold = threshold or settings.similarity_threshold
        self.seen_hashes: Dict[str, Tuple[str, str]] = {}  # hash -> (article_id, title)
        self.seen_titles: Dict[str, str] = {}  # normalized_title -> article_id

    def reset(self):
        """重置去重状态"""
        self.seen_hashes.clear()
        self.seen_titles.clear()

    def is_duplicate(self, article_id: str, title: str, content: str) -> Tuple[bool, Optional[str], str]:
        """
        检查是否重复

        Args:
            article_id: 当前文章ID
            title: 文章标题
            content: 文章内容

        Returns:
            (是否重复, 重复的原文ID, 原因)
        """
        # 1. 标题完全匹配检查
        normalized_title = self._normalize_title(title)
        if normalized_title in self.seen_titles:
            return True, self.seen_titles[normalized_title], "标题完全匹配"

        # 2. SimHash 相似度检查
        content_hash = self._compute_simhash(title + " " + content)

        for existing_hash, (existing_id, existing_title) in self.seen_hashes.items():
            similarity = self._hash_similarity(content_hash, int(existing_hash))
            if similarity >= self.threshold:
                return True, existing_id, f"内容相似度 {similarity:.2%} >= {self.threshold:.2%}"

        # 记录当前文章
        self.seen_titles[normalized_title] = article_id
        self.seen_hashes[str(content_hash)] = (article_id, title)

        return False, None, "非重复"

    def _normalize_title(self, title: str) -> str:
        """
        标准化标题用于比较
        移除空白和标点符号
        """
        if not title:
            return ""

        # 移除空白字符
        title = re.sub(r'\s+', '', title)

        # 移除中英文标点符号
        all_punctuation = string.punctuation + self.CHINESE_PUNCTUATION
        title = ''.join(c for c in title if c not in all_punctuation)

        return title.lower()

    def _compute_simhash(self, text: str) -> int:
        """计算 SimHash 值"""
        # 使用 jieba 分词
        words = list(jieba.cut(text))

        # 计算特征向量
        v = [0] * 64
        for word in words:
            if len(word) < 2:
                continue
            # 计算词的 hash
            word_hash = int(hashlib.md5(word.encode('utf-8')).hexdigest(), 16)
            for i in range(64):
                if word_hash & (1 << i):
                    v[i] += 1
                else:
                    v[i] -= 1

        # 生成 SimHash
        simhash = 0
        for i in range(64):
            if v[i] > 0:
                simhash |= (1 << i)

        return simhash

    def _hash_similarity(self, hash1: int, hash2: int) -> float:
        """计算两个 SimHash 的相似度"""
        # 计算汉明距离
        xor = hash1 ^ hash2
        distance = bin(xor).count('1')
        # 转换为相似度
        return 1 - distance / 64


# ==================== 7. ReferenceExtractorTool ====================
class ReferenceExtractorTool:
    """
    参考文献提取工具
    功能：清理文内引用标记 [1]，分离并保留参考文献列表作为元数据
    """

    # 文内引用标记模式
    CITATION_PATTERNS = [
        re.compile(r'\[(\d+)\]'),  # [1]
        re.compile(r'\[(\d+)[-~](\d+)\]'),  # [1-3] 或 [1~3]
        re.compile(r'\[(\d+(?:,\s*\d+)+)\]'),  # [1,2,3]
        re.compile(r'\[\d+(?:,\s*\d+)*[-~]\d+\]'),  # [1,2,3-5]
    ]

    # 参考文献部分匹配
    REF_SECTION_PATTERNS = [
        re.compile(r'(?:^|\n)\s*参考文献[：:]?\s*\n(.+)', re.DOTALL),
        re.compile(r'(?:^|\n)\s*References[：:]?\s*\n(.+)', re.DOTALL | re.IGNORECASE),
        re.compile(r'(?:^|\n)\s*引用文献[：:]?\s*\n(.+)', re.DOTALL),
        re.compile(r'(?:^|\n)\s*文献[：:]?\s*\n(.+)', re.DOTALL),
    ]

    def extract(self, text: str) -> Tuple[str, List[str]]:
        """
        提取参考文献并清理引用标记

        Args:
            text: 输入文本

        Returns:
            (清理后文本, 参考文献列表)
        """
        if not text:
            return "", []

        references = []

        # 1. 提取参考文献部分
        for pattern in self.REF_SECTION_PATTERNS:
            match = pattern.search(text)
            if match:
                ref_text = match.group(1)
                references = self._parse_references(ref_text)
                # 移除参考文献部分
                text = text[:match.start()]
                break

        # 2. 清理正文中的引用标记
        for pattern in self.CITATION_PATTERNS:
            text = pattern.sub('', text)

        # 3. 清理多余空格
        text = re.sub(r' +', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)

        return text.strip(), references

    def _parse_references(self, ref_text: str) -> List[str]:
        """解析参考文献列表"""
        references = []

        # 按编号分割
        parts = re.split(r'\[\d+\]', ref_text)

        for part in parts:
            part = part.strip()
            if part and len(part) > 10:  # 过滤太短的内容
                references.append(part)

        # 如果没有编号，尝试按行分割
        if not references:
            lines = ref_text.strip().split('\n')
            for line in lines:
                line = line.strip()
                if line and len(line) > 10:
                    references.append(line)

        return references


# ==================== 8. TextSegmentationTool ====================
class TextSegmentationTool:
    """
    文本分段工具
    功能：将长文本按语义合理分段，识别标题、正文、摘要等结构
    """

    # 标题模式
    HEADING_PATTERNS = [
        # 中文数字序号
        re.compile(r'^[一二三四五六七八九十]+[、.．]\s*(.+)$', re.MULTILINE),
        # 阿拉伯数字序号
        re.compile(r'^\d+[、.．]\s*(.+)$', re.MULTILINE),
        # 章节
        re.compile(r'^第[一二三四五六七八九十\d]+[章节部分]\s*(.*)$', re.MULTILINE),
        # 括号序号
        re.compile(r'^[（(][一二三四五六七八九十\d]+[)）]\s*(.+)$', re.MULTILINE),
    ]

    # 摘要标识
    ABSTRACT_PATTERNS = [
        re.compile(r'^摘\s*要[：:]?\s*(.+?)(?=\n\n|$)', re.DOTALL),
        re.compile(r'^Abstract[：:]?\s*(.+?)(?=\n\n|$)', re.DOTALL | re.IGNORECASE),
        re.compile(r'^内容提要[：:]?\s*(.+?)(?=\n\n|$)', re.DOTALL),
    ]

    def segment(self, text: str) -> Dict[str, Any]:
        """
        分析文本结构

        Args:
            text: 输入文本

        Returns:
            结构化结果，包含 sections、headings、abstract 等
        """
        result = {
            'abstract': None,
            'headings': [],
            'sections': [],
            'raw_paragraphs': [],
        }

        if not text:
            return result

        # 1. 提取摘要
        for pattern in self.ABSTRACT_PATTERNS:
            match = pattern.search(text)
            if match:
                result['abstract'] = match.group(1).strip()
                text = text[:match.start()] + text[match.end():]
                break

        # 2. 识别标题
        headings = []
        for pattern in self.HEADING_PATTERNS:
            for match in pattern.finditer(text):
                headings.append({
                    'position': match.start(),
                    'text': match.group(0).strip(),
                    'content': match.group(1).strip() if match.groups() else ''
                })

        # 按位置排序
        headings.sort(key=lambda x: x['position'])
        result['headings'] = headings

        # 3. 按标题分段
        if headings:
            sections = []
            last_pos = 0

            for i, heading in enumerate(headings):
                # 标题前的内容
                if last_pos < heading['position']:
                    content = text[last_pos:heading['position']].strip()
                    if content:
                        sections.append({
                            'type': 'content',
                            'text': content
                        })

                # 标题
                sections.append({
                    'type': 'heading',
                    'text': heading['text']
                })

                # 更新位置
                last_pos = heading['position'] + len(heading['text'])

            # 最后一个标题后的内容
            if last_pos < len(text):
                content = text[last_pos:].strip()
                if content:
                    sections.append({
                        'type': 'content',
                        'text': content
                    })

            result['sections'] = sections

        # 4. 原始段落
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        result['raw_paragraphs'] = paragraphs

        return result


# ==================== 9. TaggingTool (配置驱动版) ====================
class TaggingTool:
    """
    自动打标签工具（配置驱动版）
    功能：基于关键词提取 / TF-IDF / LLM 为内容打上农业领域标签

    v2 修改说明：
    - 彻底删除硬编码的 AGRI_KEYWORDS 字典
    - 关键词映射表完全从 processing_rules.yaml 的 agriculture_keywords 节点读取
    - 若配置文件未提供或读取失败，默认为空字典（不会崩溃，仅日志警告）
    """

    def __init__(self, rules_path: Optional[str] = None, use_llm: bool = None):
        """
        初始化标签工具

        Args:
            rules_path: processing_rules.yaml 配置文件路径
            use_llm: 是否使用 LLM 增强标签（可选）
        """
        self.use_llm = use_llm if use_llm is not None else settings.enable_llm_tagging
        self.agri_keywords: Dict[str, List[str]] = self._load_keywords(rules_path)
        logger.info(
            f"TaggingTool 初始化完成: 加载 {len(self.agri_keywords)} 个标签类别, "
            f"LLM={self.use_llm}"
        )

    def _load_keywords(self, rules_path: Optional[str]) -> Dict[str, List[str]]:
        """
        从 YAML 配置文件加载 agriculture_keywords

        Args:
            rules_path: 配置文件路径。若为 None，尝试使用默认路径。

        Returns:
            标签 -> 关键词列表 的字典；读取失败时返回空字典。
        """
        # 确定配置文件路径
        if rules_path:
            config_path = Path(rules_path)
        else:
            # 尝试常见默认路径
            candidates = [
                Path("config/processing_rules.yaml"),
                Path("processing_rules.yaml"),
                Path(__file__).parent / "config" / "processing_rules.yaml",
                Path(__file__).parent / "processing_rules.yaml",
            ]
            config_path = None
            for candidate in candidates:
                if candidate.exists():
                    config_path = candidate
                    break

        if config_path is None or not config_path.exists():
            logger.warning(
                f"未找到 processing_rules.yaml 配置文件 (尝试路径: {rules_path})，"
                f"TaggingTool 将使用空关键词字典"
            )
            return {}

        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            keywords = config.get('agriculture_keywords', {})
            if not keywords:
                logger.warning(f"配置文件 {config_path} 中未找到 agriculture_keywords 节点")
                return {}

            # 展平嵌套结构：支持一级分类 -> 二级标签 -> 关键词列表
            flat_keywords: Dict[str, List[str]] = {}
            for key, value in keywords.items():
                if isinstance(value, list):
                    # 一级结构：标签名 -> [关键词列表]
                    flat_keywords[key] = value
                elif isinstance(value, dict):
                    # 二级结构：大类 -> {子标签 -> [关键词列表]}
                    for sub_key, sub_value in value.items():
                        if isinstance(sub_value, list):
                            flat_keywords[sub_key] = sub_value
                        else:
                            logger.warning(
                                f"跳过非法配置项: agriculture_keywords.{key}.{sub_key}"
                            )
                else:
                    logger.warning(f"跳过非法配置项: agriculture_keywords.{key}")

            logger.info(f"从 {config_path} 加载了 {len(flat_keywords)} 个标签类别")
            return flat_keywords

        except Exception as e:
            logger.warning(f"读取配置文件 {config_path} 失败: {e}，使用空关键词字典")
            return {}

    def tag(self, text: str, title: str = "") -> List[str]:
        """
        为文本生成标签

        Args:
            text: 文本内容
            title: 文章标题（可选）

        Returns:
            标签列表（只返回配置中定义的规范标签）
        """
        full_text = f"{title} {text}"
        tags = set()

        # 1. 基于关键词匹配
        for tag, keywords in self.agri_keywords.items():
            if any(kw in full_text for kw in keywords):
                tags.add(tag)

        # 2. 使用 jieba 提取关键词进行二次匹配
        try:
            extracted_keywords = jieba.analyse.extract_tags(
                full_text, topK=15, withWeight=False
            )
            for kw in extracted_keywords:
                for tag, tag_keywords in self.agri_keywords.items():
                    if any(tk in kw or kw in tk for tk in tag_keywords):
                        tags.add(tag)
        except Exception as e:
            logger.warning(f"jieba 关键词提取失败: {e}")

        # 3. 如果标签太少且启用 LLM，尝试 LLM 增强（仅返回配置中定义的标签）
        if self.use_llm and len(tags) < 2:
            llm_tags = self._llm_tagging(title, text[:500])
            # 过滤：只保留配置中定义的标签
            valid_llm_tags = [t for t in llm_tags if t in self.agri_keywords]
            tags.update(valid_llm_tags)

        return list(tags)[:5]  # 最多返回5个标签

    def _llm_tagging(self, title: str, content_summary: str) -> List[str]:
        """使用 LLM 生成标签（可选功能）"""
        try:
            # 验证 LLM 配置
            settings.validate_llm_config()

            from openai import OpenAI
            from prompts import TAGGING_SYSTEM_PROMPT, TAGGING_USER_PROMPT

            client = OpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url
            )

            # 将当前可用标签列表注入 Prompt，帮助 LLM 选择
            available_tags = list(self.agri_keywords.keys())
            tag_list_str = "、".join(available_tags) if available_tags else "（未配置标签）"

            response = client.chat.completions.create(
                model=settings.llm_model_name,
                messages=[
                    {"role": "system", "content": TAGGING_SYSTEM_PROMPT},
                    {"role": "user", "content": TAGGING_USER_PROMPT.format(
                        title=title,
                        content_summary=content_summary,
                        available_tags=tag_list_str,
                    )}
                ],
                temperature=0.3,
                max_tokens=100
            )

            result = response.choices[0].message.content.strip()
            # 解析 JSON 数组
            tags = json.loads(result)
            return tags if isinstance(tags, list) else []

        except ValueError as e:
            logger.warning(f"LLM 配置错误: {e}")
            return []
        except Exception as e:
            logger.warning(f"LLM 标签生成失败: {e}")
            return []


# ==================== 10. ChunkingTool (改进版) ====================
class ChunkingTool:
    """
    智能分块工具（改进版）
    功能：采用语义感知的分块策略，支持基于段落/章节的分块，保持语义完整性
    """

    # 噪声分块特征（用于识别无效分块）
    NOISE_PATTERNS = [
        re.compile(r'^[\s\d\.\-_]+$'),  # 纯数字和符号
        re.compile(r'^[http://|https://]'),  # 以URL开头
        re.compile(r'版权所有|Copyright|ICP备|政府网站标识码', re.IGNORECASE),
        re.compile(r'首页.*上一页.*下一页.*末页'),  # 分页导航
    ]

    def __init__(self, chunk_size: int = None, chunk_overlap: int = None, min_chunk_size: int = None):
        """
        初始化分块工具

        Args:
            chunk_size: 分块大小（字符数）
            chunk_overlap: 分块重叠大小
            min_chunk_size: 最小分块大小
        """
        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap
        self.min_chunk_size = min_chunk_size or 80  # 默认最小80字

        # 初始化分割器
        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
            self.splitter = RecursiveCharacterTextSplitter(
                chunk_size=self.chunk_size,
                chunk_overlap=self.chunk_overlap,
                separators=["\n\n", "\n", "。", "！", "？", "；", "，", " "],
                length_function=len,
            )
            logger.info(
                f"ChunkingTool 初始化: chunk_size={self.chunk_size}, "
                f"overlap={self.chunk_overlap}, min={self.min_chunk_size}"
            )
        except ImportError:
            logger.warning("langchain_text_splitters 未安装，使用简单分块")
            self.splitter = None

    def chunk(self, article: ProcessedArticle) -> List[TextChunk]:
        """
        将文章分块

        Args:
            article: 处理后的文章

        Returns:
            文本块列表（已过滤无效分块）
        """
        content = article.content

        if not content:
            return []

        # 分割文本
        if self.splitter:
            chunks = self.splitter.split_text(content)
        else:
            chunks = self._simple_split(content)

        # 验证和过滤分块
        valid_chunks = []
        for chunk in chunks:
            is_valid, chunk_text = self._validate_chunk(chunk)
            if is_valid:
                valid_chunks.append(chunk_text)

        # 合并过小的分块
        valid_chunks = self._merge_small_chunks(valid_chunks)

        # 创建 TextChunk 对象
        return [
            TextChunk(
                chunk_id=f"{article.id}_chunk_{i:03d}",
                article_id=article.id,
                title=article.title,
                url=article.url,
                domain=article.domain,
                tags=article.tags,
                text=chunk,
                chunk_index=i,
                total_chunks=len(valid_chunks),
                word_count=len(chunk),
                is_valid=True
            )
            for i, chunk in enumerate(valid_chunks)
        ]

    def _validate_chunk(self, chunk: str) -> Tuple[bool, str]:
        """
        验证分块质量

        Args:
            chunk: 分块文本

        Returns:
            (是否有效, 清理后的文本)
        """
        # 清理首尾
        chunk = chunk.strip()

        # 修复句子开头被截断的问题
        if chunk and chunk[0] in '。！？；，、':
            chunk = chunk[1:].strip()

        # 检查是否太短
        if len(chunk) < self.min_chunk_size:
            return False, chunk

        # 检查是否匹配噪声模式
        for pattern in self.NOISE_PATTERNS:
            if pattern.search(chunk):
                return False, chunk

        # 检查中文内容比例
        chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', chunk))
        if chinese_chars / max(len(chunk), 1) < 0.3:
            return False, chunk

        return True, chunk

    def _merge_small_chunks(self, chunks: List[str]) -> List[str]:
        """
        合并过小的分块

        Args:
            chunks: 分块列表

        Returns:
            合并后的分块列表
        """
        if len(chunks) <= 1:
            return chunks

        merged = []
        buffer = ""

        for chunk in chunks:
            if len(buffer) + len(chunk) < self.min_chunk_size * 2:
                buffer = buffer + "\n" + chunk if buffer else chunk
            else:
                if buffer:
                    merged.append(buffer)
                buffer = chunk

        if buffer:
            # 如果最后的buffer太短，合并到上一个
            if merged and len(buffer) < self.min_chunk_size:
                merged[-1] = merged[-1] + "\n" + buffer
            else:
                merged.append(buffer)

        return merged

    def _simple_split(self, text: str) -> List[str]:
        """简单分块（备用方案）"""
        chunks = []
        start = 0

        while start < len(text):
            end = start + self.chunk_size

            # 尝试在句子结束处分割
            if end < len(text):
                for sep in ['。', '！', '？', '\n']:
                    pos = text.rfind(sep, start, end)
                    if pos > start:
                        end = pos + 1
                        break

            chunks.append(text[start:end])
            start = end - self.chunk_overlap

        return chunks


# ==================== 11. EmbeddingTool ====================
class EmbeddingTool:
    """
    文本向量化工具
    功能：使用 Embedding 模型对每个 chunk 生成向量表示
    支持本地模型（HuggingFace）和 API 调用两种方式
    """

    def __init__(self):
        """初始化向量化工具"""
        self.model = None
        self.embedding_type = settings.embedding_type

        # 验证配置
        self._validate_config()

        # 初始化模型
        self._init_model()

    def _validate_config(self):
        """验证 Embedding 配置"""
        try:
            settings.validate_embedding_config()
            logger.info("Embedding 配置验证通过")
        except ValueError as e:
            logger.error(f"Embedding 配置错误: {e}")
            raise

    def _init_model(self):
        """初始化 Embedding 模型"""
        if self.embedding_type == "local":
            try:
                from sentence_transformers import SentenceTransformer
                model_path = settings.embedding_local_model_path
                self.model = SentenceTransformer(model_path)
                logger.info(f"加载本地 Embedding 模型: {model_path}")
            except ImportError:
                logger.error("sentence_transformers 未安装，请运行: pip install sentence-transformers")
                raise
            except Exception as e:
                logger.error(f"加载本地模型失败: {e}")
                raise
        else:
            # API 模式，验证配置
            logger.info(f"使用 API Embedding:")
            logger.info(f"  URL: {settings.embedding_api_url}")
            logger.info(f"  模型: {settings.embedding_model_name}")
            logger.info(f"  API Key: {settings.mask_sensitive(settings.embedding_api_key)}")

    def embed(self, texts: List[str]) -> List[List[float]]:
        """
        批量向量化

        Args:
            texts: 文本列表

        Returns:
            向量列表
        """
        if not texts:
            return []

        if self.embedding_type == "local":
            return self._local_embed(texts)
        else:
            return self._api_embed(texts)

    def _local_embed(self, texts: List[str]) -> List[List[float]]:
        """本地模型向量化"""
        embeddings = self.model.encode(
            texts,
            normalize_embeddings=True,
            batch_size=settings.embedding_batch_size,
            show_progress_bar=len(texts) > 100
        )
        return embeddings.tolist()

    def _api_embed(self, texts: List[str]) -> List[List[float]]:
        """API 调用向量化"""
        try:
            from openai import OpenAI

            client = OpenAI(
                api_key=settings.embedding_api_key,
                base_url=settings.embedding_api_url
            )

            all_embeddings = []
            batch_size = settings.embedding_batch_size

            for i in range(0, len(texts), batch_size):
                batch = texts[i:i + batch_size]

                try:
                    response = client.embeddings.create(
                        input=batch,
                        model=settings.embedding_model_name
                    )
                    batch_embeddings = [item.embedding for item in response.data]
                    all_embeddings.extend(batch_embeddings)

                    if len(texts) > batch_size:
                        logger.debug(f"Embedding 进度: {min(i + batch_size, len(texts))}/{len(texts)}")

                except Exception as e:
                    logger.error(f"API 调用失败 (batch {i // batch_size + 1}): {e}")
                    raise

            return all_embeddings

        except ImportError:
            logger.error("openai 库未安装，请运行: pip install openai")
            raise
        except Exception as e:
            logger.error(f"API 向量化失败: {e}")
            raise

    def embed_chunks(self, chunks: List[TextChunk]) -> List[EmbeddedChunk]:
        """
        为文本块生成向量

        Args:
            chunks: 文本块列表

        Returns:
            带向量的文本块列表
        """
        if not chunks:
            return []

        logger.info(f"开始向量化 {len(chunks)} 个文本块...")

        texts = [chunk.text for chunk in chunks]
        embeddings = self.embed(texts)

        logger.info(f"向量化完成，维度: {len(embeddings[0]) if embeddings else 0}")

        return [
            EmbeddedChunk(
                **chunk.model_dump(),
                embedding=emb
            )
            for chunk, emb in zip(chunks, embeddings)
        ]


# ==================== 重试装饰器 ====================

def retry_operation(max_retries: int = 3, delay: float = 2.0, backoff: float = 2.0):
    """
    重试装饰器，用于 Milvus 等网络操作

    Args:
        max_retries: 最大重试次数
        delay: 初始重试间隔（秒）
        backoff: 间隔递增倍数
    """

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            current_delay = delay
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt < max_retries:
                        logger.warning(
                            f"[{func.__name__}] 第 {attempt + 1} 次执行失败: {e}，"
                            f"{current_delay:.1f}s 后重试..."
                        )
                        time.sleep(current_delay)
                        current_delay *= backoff
                    else:
                        logger.error(
                            f"[{func.__name__}] 达到最大重试次数 {max_retries}，最终失败: {e}"
                        )

            raise last_exception

        return wrapper

    return decorator


# ==================== 12. MilvusStoreTool ====================
class MilvusStoreTool:
    """
    Milvus 向量数据库操作工具（优化版）
    功能：连接、建表、批量插入、查询验证
    支持 Milvus Lite（本地文件模式）和 Milvus Standalone（生产环境）
    """

    def __init__(self):
        """初始化 Milvus 工具"""
        self.collection = None
        self.connected = False

    def connect(self):
        """
        连接 Milvus
        如果已存在活跃连接则复用，避免重复连接
        """
        from pymilvus import connections

        # 检查是否已连接，复用现有连接
        if self.connected:
            try:
                existing = connections.list_connections()
                if any(alias == "default" for alias, _ in existing):
                    logger.debug("复用已有的 Milvus 连接")
                    return
            except Exception:
                self.connected = False
                logger.info("已有连接失效，重新建立连接...")

        try:
            try:
                connections.disconnect("default")
            except Exception:
                pass

            if settings.milvus_mode == "lite":
                uri = settings.get_milvus_uri()
                connections.connect(
                    alias="default",
                    uri=uri
                )
                logger.info(f"Milvus Lite 连接成功: {uri}")
            else:
                connections.connect(
                    alias="default",
                    host=settings.milvus_host,
                    port=settings.milvus_port
                )
                logger.info(f"Milvus Standalone 连接成功: {settings.milvus_host}:{settings.milvus_port}")

            self.connected = True

        except Exception as e:
            logger.error(f"Milvus 连接失败: {e}")
            raise

    def create_collection(self, drop_existing: bool = False):
        """
        创建 Collection（Dynamic Schema 模式）

        Args:
            drop_existing: 是否删除已存在的同名 Collection
        """
        from pymilvus import (
            Collection, FieldSchema, CollectionSchema, DataType,
            utility
        )

        if not self.connected:
            self.connect()

        collection_name = settings.milvus_collection_name

        if utility.has_collection(collection_name):
            if drop_existing:
                utility.drop_collection(collection_name)
                logger.info(f"删除已存在的 Collection: {collection_name}")
            else:
                self.collection = Collection(collection_name)
                logger.info(f"使用已存在的 Collection: {collection_name}")
                return

        fields = [
            FieldSchema(name="chunk_id", dtype=DataType.VARCHAR, max_length=128, is_primary=True),
            FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=settings.embedding_dimension),
            FieldSchema(name="article_id", dtype=DataType.VARCHAR, max_length=128),
            FieldSchema(name="chunk_index", dtype=DataType.INT32),
        ]

        schema = CollectionSchema(
            fields=fields,
            description="农业知识文本块向量库",
            enable_dynamic_field=True
        )

        self.collection = Collection(
            name=collection_name,
            schema=schema
        )

        logger.info(f"创建 Collection（Dynamic Schema）: {collection_name}")

        self._create_index()

    def _create_index(self):
        """创建向量索引"""
        index_params = {
            "index_type": "IVF_FLAT",
            "metric_type": "IP",
            "params": {"nlist": 128}
        }

        self.collection.create_index(
            field_name="embedding",
            index_params=index_params
        )

        logger.info("创建向量索引完成")

    @retry_operation(max_retries=3, delay=2.0, backoff=2.0)
    def insert(self, chunks: List[EmbeddedChunk]) -> int:
        """
        批量插入数据（带重试机制）

        Args:
            chunks: 带向量的文本块列表

        Returns:
            插入的数量
        """
        if not chunks:
            return 0

        if self.collection is None:
            self.create_collection()

        rows = []
        for chunk in chunks:
            row = {
                "chunk_id": chunk.chunk_id,
                "embedding": chunk.embedding,
                "article_id": chunk.article_id,
                "chunk_index": chunk.chunk_index,
                "text": chunk.text,
                "title": chunk.title,
                "url": chunk.url,
                "domain": chunk.domain,
                "tags": json.dumps(chunk.tags, ensure_ascii=False),
                "total_chunks": chunk.total_chunks,
                "word_count": chunk.word_count,
                "created_at": chunk.created_at.isoformat(),
            }
            rows.append(row)

        result = self.collection.insert(rows)
        self.collection.flush()

        inserted_count = result.insert_count
        logger.info(f"插入 {inserted_count} 条向量数据")

        return inserted_count

    def search(self, query_vector: List[float], top_k: int = 10) -> List[Dict]:
        """
        向量检索

        Args:
            query_vector: 查询向量
            top_k: 返回数量

        Returns:
            检索结果列表
        """
        if self.collection is None:
            raise ValueError("Collection 未初始化")

        self.collection.load()

        results = self.collection.search(
            data=[query_vector],
            anns_field="embedding",
            param={"metric_type": "IP", "params": {"nprobe": 16}},
            limit=top_k,
            output_fields=["text", "title", "url", "tags"]
        )

        hits = []
        for result in results[0]:
            hits.append({
                "id": result.id,
                "score": result.score,
                "text": result.entity.get("text"),
                "title": result.entity.get("title"),
                "url": result.entity.get("url"),
                "tags": result.entity.get("tags"),
            })

        return hits

    def get_collection_stats(self) -> Dict:
        """获取 Collection 统计信息"""
        if self.collection is None:
            return {}

        self.collection.flush()

        return {
            "name": self.collection.name,
            "num_entities": self.collection.num_entities,
            "schema": str(self.collection.schema),
        }

    def close(self):
        """关闭连接"""
        from pymilvus import connections
        connections.disconnect("default")
        self.connected = False
        logger.info("Milvus 连接已关闭")
