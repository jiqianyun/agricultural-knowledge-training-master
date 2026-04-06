"""
🔧 工具函数模块 - utils.py (增强版 v2.0)

增强功能：
1. ⭐ 统一哈希计算：MD5 → SHA-256
2. ⭐ 关键词提取：正则切分 → jieba TF-IDF（含优雅回退）
3. ⭐ URL 规范化：协议统一 / www 归一化 / 跟踪参数清除
4. ⭐ 添加日志辅助函数
5. ⭐ 添加统计计算函数
"""
import re
import hashlib
import logging as _logging
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode
from typing import Optional, Dict, List, Any
from datetime import datetime

# ==============================================================================
# jieba 依赖检查（启动时执行一次）
# ==============================================================================
_logger = _logging.getLogger(__name__)

try:
    import jieba
    import jieba.analyse
    _HAS_JIEBA = True
    _logger.info("jieba 库加载成功，将使用 TF-IDF 关键词提取。")
except ImportError:
    _HAS_JIEBA = False
    _logger.warning(
        "jieba 库未安装，关键词提取将回退到正则模式。"
        "建议执行: pip install jieba"
    )


# ==============================================================================
# URL 规范化常量
# ==============================================================================
_TRACKING_PARAMS = frozenset({
    'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
    'fbclid', 'gclid', 'msclkid', 'mc_cid', 'mc_eid',
    'ref', 'referer', 'source', 'spm',
})


# ==============================================================================
# 文本清理 & 哈希
# ==============================================================================

def clean_text_for_hash(text: str, max_length: int = 800) -> str:
    """
    清理文本用于哈希计算

    Args:
        text: 原始文本
        max_length: 最大长度限制

    Returns:
        清理后的文本
    """
    cleaned = ''.join(text.split())
    cleaned = re.sub(r'[^\u4e00-\u9fa5a-zA-Z0-9]', '', cleaned)
    return cleaned[:max_length]


def generate_url_hash(url: str) -> str:
    """
    生成 URL 的 SHA-256 哈希。

    优化说明：由 MD5 升级为 SHA-256，降低碰撞概率，
    适应百万级 URL 去重场景。

    Args:
        url: URL 地址

    Returns:
        64 位 SHA-256 十六进制字符串
    """
    return hashlib.sha256(url.encode('utf-8')).hexdigest()


def generate_content_hash(content: str, max_length: int = 800) -> str:
    """
    生成内容的 SHA-256 哈希（用于去重）。

    优化说明：由 MD5 升级为 SHA-256。

    Args:
        content: 内容文本
        max_length: 用于哈希的最大长度

    Returns:
        64 位 SHA-256 十六进制字符串
    """
    cleaned = clean_text_for_hash(content, max_length)
    return hashlib.sha256(cleaned.encode('utf-8')).hexdigest()


def generate_text_hash(text: str, max_length: int = 100) -> str:
    """
    生成短文本的 SHA-256 哈希（用于段落级去重）。

    优化说明：由 MD5 升级为 SHA-256。

    Args:
        text: 文本
        max_length: 用于哈希的最大长度

    Returns:
        64 位 SHA-256 十六进制字符串
    """
    cleaned = clean_text_for_hash(text, max_length)
    return hashlib.sha256(cleaned.encode('utf-8')).hexdigest()


# ==============================================================================
# 域名 & URL 工具
# ==============================================================================

def extract_domain(url: str) -> str:
    """
    从URL提取域名

    Args:
        url: URL地址

    Returns:
        域名字符串（小写）
    """
    try:
        parsed = urlparse(url)
        return parsed.netloc.lower()
    except Exception:
        return ""


def get_base_domain(url: str) -> str:
    """
    获取URL的基础域名（去除子域名）

    例如: www.example.com -> example.com
         blog.example.com -> example.com

    Args:
        url: URL地址

    Returns:
        基础域名
    """
    domain = extract_domain(url)
    if not domain:
        return ""

    parts = domain.split('.')
    common_second_level = {'com', 'org', 'net', 'edu', 'gov', 'co'}

    if len(parts) >= 3:
        if parts[-2] in common_second_level or len(parts[-2]) <= 3:
            return '.'.join(parts[-3:])
        return '.'.join(parts[-2:])

    return domain


def is_same_domain(url1: str, url2: str, strict: bool = False) -> bool:
    """
    检查两个URL是否属于同一域名

    Args:
        url1: 第一个URL
        url2: 第二个URL
        strict: 是否严格匹配

    Returns:
        是否同域名
    """
    if strict:
        return extract_domain(url1) == extract_domain(url2)
    else:
        return get_base_domain(url1) == get_base_domain(url2)


def normalize_url(url: str) -> str:
    """
    规范化 URL（增强版）。

    优化说明
    --------
    在原有去除锚点(#)和末尾斜杠的基础上，新增：
    1. 统一协议头：http → https
    2. 统一 www 前缀：移除 www.
    3. 去除常见跟踪参数（utm_*, fbclid, gclid 等）

    Args:
        url: 原始 URL

    Returns:
        规范化后的 URL（str）
    """
    if not url:
        return ""

    url = url.strip()

    # 1. 去除锚点（fragment）
    if '#' in url:
        url = url.split('#')[0]

    # 2. 解析 URL 结构
    parsed = urlparse(url)

    # 3. 统一协议头为 https
    scheme = parsed.scheme.lower()
    if scheme == 'http':
        scheme = 'https'
    elif not scheme:
        scheme = 'https'

    # 4. 统一域名：小写 + 去除 www 前缀
    netloc = parsed.netloc.lower()
    if netloc.startswith('www.'):
        netloc = netloc[4:]

    # 5. 去除跟踪参数
    query_params = parse_qs(parsed.query, keep_blank_values=False)
    cleaned_params = {
        k: v for k, v in query_params.items()
        if k.lower() not in _TRACKING_PARAMS
    }
    cleaned_query = urlencode(cleaned_params, doseq=True)

    # 6. 重建 URL
    path = parsed.path
    while path.endswith('/') and len(path) > 1:
        path = path[:-1]

    normalized = urlunparse((
        scheme,
        netloc,
        path,
        parsed.params,
        cleaned_query,
        '',
    ))

    return normalized


# ==============================================================================
# 爬取策略
# ==============================================================================

def get_max_depth_for_priority(priority: int) -> int:
    """
    根据优先级获取最大爬取深度

    Args:
        priority: URL优先级 (0-100)

    Returns:
        最大允许深度
    """
    if priority >= 80:
        return 5
    elif priority >= 50:
        return 2
    else:
        return 0


def should_crawl_deeper(priority: int, current_depth: int) -> bool:
    """
    判断是否应该继续深度爬取

    Args:
        priority: 当前页面优先级
        current_depth: 当前深度

    Returns:
        是否允许继续深度爬取
    """
    max_depth = get_max_depth_for_priority(priority)
    return current_depth < max_depth


def calculate_child_priority(parent_priority: int, decay: int = 5) -> int:
    """
    计算子链接的优先级（带衰减）

    Args:
        parent_priority: 父页面优先级
        decay: 优先级衰减值

    Returns:
        子链接优先级
    """
    if parent_priority >= 80:
        min_priority = 70
    elif parent_priority >= 50:
        min_priority = 40
    else:
        min_priority = 20

    return max(min_priority, parent_priority - decay)


def is_pdf_url(url: str) -> bool:
    """
    ⭐ 检查URL是否为PDF文件

    Args:
        url: URL地址

    Returns:
        是否为PDF
    """
    url_lower = url.lower()
    url_path = url_lower.split('?')[0]
    return url_path.endswith('.pdf')


# ==============================================================================
# 格式化工具
# ==============================================================================

def format_duration(seconds: float) -> str:
    """
    ⭐ 格式化时间长度

    Args:
        seconds: 秒数

    Returns:
        格式化的时间字符串
    """
    if seconds < 60:
        return f"{seconds:.1f}秒"
    elif seconds < 3600:
        minutes = int(seconds // 60)
        secs = seconds % 60
        return f"{minutes}分{secs:.0f}秒"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}小时{minutes}分"


def format_number(num: int) -> str:
    """
    ⭐ 格式化数字（添加千位分隔符）

    Args:
        num: 数字

    Returns:
        格式化的数字字符串
    """
    return f"{num:,}"


def calculate_pass_rate(passed: int, total: int) -> float:
    """
    ⭐ 计算通过率

    Args:
        passed: 通过数量
        total: 总数量

    Returns:
        通过率 (0-1)
    """
    if total == 0:
        return 0.0
    return passed / total


def calculate_average(values: List[float]) -> float:
    """
    ⭐ 计算平均值

    Args:
        values: 数值列表

    Returns:
        平均值
    """
    if not values:
        return 0.0
    return sum(values) / len(values)


def truncate_string(s: str, max_length: int = 50, suffix: str = "...") -> str:
    """
    ⭐ 截断字符串

    Args:
        s: 原始字符串
        max_length: 最大长度
        suffix: 后缀

    Returns:
        截断后的字符串
    """
    if len(s) <= max_length:
        return s
    return s[:max_length - len(suffix)] + suffix


def mask_sensitive(text: str, visible_chars: int = 4) -> str:
    """
    ⭐ 脱敏敏感信息

    Args:
        text: 原始文本
        visible_chars: 首尾可见字符数

    Returns:
        脱敏后的文本
    """
    if not text or len(text) <= visible_chars * 2:
        return "****"
    return f"{text[:visible_chars]}****{text[-visible_chars:]}"


def get_timestamp() -> str:
    """
    ⭐ 获取当前时间戳字符串

    Returns:
        时间戳字符串 (YYYY-MM-DD HH:MM:SS)
    """
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def format_stats_table(stats: Dict[str, Any], title: str = "统计信息") -> str:
    """
    ⭐ 格式化统计信息为表格字符串

    Args:
        stats: 统计字典
        title: 标题

    Returns:
        格式化的表格字符串
    """
    lines = []
    lines.append("=" * 50)
    lines.append(f"📊 {title}")
    lines.append("=" * 50)

    for key, value in stats.items():
        if isinstance(value, float):
            lines.append(f"   {key}: {value:.2f}")
        elif isinstance(value, dict):
            lines.append(f"   {key}:")
            for k, v in value.items():
                lines.append(f"      {k}: {v}")
        else:
            lines.append(f"   {key}: {value}")

    lines.append("=" * 50)
    return "\n".join(lines)


# ==============================================================================
# 关键词提取
# ==============================================================================

def extract_keywords_from_text(text: str, top_n: int = 10) -> List[str]:
    """
    从文本中提取关键词（增强版）。

    优化说明
    --------
    - 优先使用 jieba TF-IDF 算法，可准确识别 "智慧农业"、
      "水肥一体化" 等农业专有名词。
    - 若 jieba 未安装，则自动回退到原有的正则 + 词频统计逻辑。
    - 函数签名（参数和返回类型）保持不变。

    Args:
        text: 文本内容
        top_n: 返回前 N 个关键词

    Returns:
        关键词列表（List[str]）
    """
    stopwords = {
        '的', '了', '是', '在', '我', '有', '和', '就', '不', '人',
        '都', '一', '一个', '上', '也', '很', '到', '说', '要', '去',
        '你', '会', '着', '没有', '看', '好', '自己', '这', '可以',
        '什么', '没', '他',
    }

    # 模式 A：jieba TF-IDF
    if _HAS_JIEBA:
        raw_keywords = jieba.analyse.extract_tags(
            text, topK=top_n * 2, withWeight=False
        )
        filtered = [
            w for w in raw_keywords
            if w not in stopwords and len(w) >= 2
        ]
        return filtered[:top_n]

    # 模式 B：回退到正则 + 词频（原有逻辑）
    from collections import Counter
    words = re.findall(r'[\u4e00-\u9fa5]{2,6}', text)
    filtered = [w for w in words if w not in stopwords and len(w) >= 2]
    counter = Counter(filtered)
    return [word for word, _ in counter.most_common(top_n)]


# ==============================================================================
# 导出
# ==============================================================================

__all__ = [
    'clean_text_for_hash',
    'generate_url_hash',
    'generate_content_hash',
    'generate_text_hash',
    'extract_domain',
    'get_base_domain',
    'is_same_domain',
    'normalize_url',
    'get_max_depth_for_priority',
    'should_crawl_deeper',
    'calculate_child_priority',
    'is_pdf_url',
    'format_duration',
    'format_number',
    'calculate_pass_rate',
    'calculate_average',
    'truncate_string',
    'mask_sensitive',
    'get_timestamp',
    'format_stats_table',
    'extract_keywords_from_text',
]