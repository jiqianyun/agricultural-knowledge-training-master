"""
⚙️ 配置文件 - settings.py (全农业领域通用版)

修改内容：
1. ⭐ FilterSettings.agriculture_keywords 从具体作物名改为通用农业大类词汇
2. ⭐ 将知乎从 trusted_domains(68) 移至 low_priority_domains(40)（保留原修复）
3. ⭐ 新增 domain_failure_threshold 配置（保留原修复）
"""
import os
from pathlib import Path
from typing import List, Set, Dict
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


class LLMSettings(BaseSettings):
    """LLM 配置"""
    api_key: str = os.getenv("LLM_API_KEY", "")
    base_url: str = os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    model_name: str = os.getenv("LLM_MODEL_NAME", "qwen-plus")

    temperature_planning: float = 0.7
    temperature_evaluation: float = 0.2
    temperature_reflection: float = 0.5
    max_tokens: int = 2000


class BrowserSettings(BaseSettings):
    """浏览器配置"""
    headless: bool = True
    timeout: int = 15000
    viewport_width: int = 1920
    viewport_height: int = 1080

    blocked_resources: List[str] = ['image', 'media', 'font']

    user_agents: List[str] = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    ]

    site_rules: dict = {
        'zhihu.com': """(function(){document.querySelectorAll('.Modal-wrapper,.signFlowModal').forEach(e=>e.remove());document.body.style.overflow='auto'})();""",
        'csdn.net': """(function(){document.querySelectorAll('.passport-login-container,.hide-article-box').forEach(e=>e.remove())})();""",
    }


class AgentSettings(BaseSettings):
    """Agent 配置"""
    max_iterations: int = 50
    max_actions_per_plan: int = 8
    batch_size: int = 5

    min_delay: float = 1.5
    max_delay: float = 3.0

    # 评估阈值（降低以获取更多内容）
    relevance_threshold: float = 0.5
    quality_threshold: float = 0.4
    overall_threshold: float = 0.5
    min_content_length: int = 150

    urls_per_search: int = 15
    max_search_queries: int = 20

    reflect_every_n: int = 3
    max_consecutive_failures: int = 5

    # 域名连续失败阈值（同一域名连续失败超过此数则跳过）
    domain_failure_threshold: int = 3


class PrioritySettings(BaseSettings):
    """
    网站优先级配置

    优先级范围：0-100
    - 90-100: 官方权威网站
    - 70-89: 高可信度网站
    - 50-69: 普通网站
    - 30-49: 低优先级
    - 0-29: 最低优先级
    """

    # 官方/权威网站 - 最高优先级 (95)
    official_domains: Dict[str, int] = {
        # 政府网站
        ".gov.cn": 95,
        ".gov": 95,
        "moa.gov.cn": 98,  # 农业农村部
        "agri.cn": 95,
        "natesc.org.cn": 95,  # 全国农技推广中心

        # 学术/教育网站
        ".edu.cn": 90,
        ".edu": 90,
        ".ac.cn": 92,  # 中科院系统
        "cnki.net": 90,
        "wanfangdata.com.cn": 88,

        # 权威农业门户
        "farmer.com.cn": 88,  # 中国农网
        "agrogene.cn": 85,
        "chinagrain.cn": 85,
    }

    # 高可信度网站 (75)
    trusted_domains: Dict[str, int] = {
        # 知名农业平台
        "nongyezhishi.com": 75,
        "nongye.com": 75,
        "tuliu.com": 72,
        "191.cn": 72,  # 农人社区

        # 知名综合平台（农业板块）
        "baike.baidu.com": 70,
        "jianshu.com": 65,
        "sohu.com": 60,
        "sina.com": 60,

        # 技术站点
        "csdn.net": 55,
        "juejin.cn": 55,
    }

    # 低优先级网站（广告多、质量不稳定）
    low_priority_domains: Dict[str, int] = {
        "baijiahao.baidu.com": 40,
        "toutiao.com": 40,
        # 知乎反爬严重（登录墙、动态加载），大部分页面内容提取为空或不足100字
        "zhihu.com": 35,
        "360doc.com": 35,
        "docin.com": 30,
        "doc88.com": 30,
        "wenku.baidu.com": 25,  # 百度文库（需付费）
    }

    # 默认优先级
    default_priority: int = 50

    # 根据内容特征调整优先级
    priority_boost_keywords: Dict[str, int] = {
        # 标题中包含这些词时增加优先级
        "技术": 5,
        "研究": 8,
        "方法": 5,
        "指南": 5,
        "规范": 8,
        "标准": 10,
        "报告": 5,
        "论文": 10,
        "实验": 8,
    }

    priority_reduce_keywords: Dict[str, int] = {
        # 标题中包含这些词时降低优先级
        "广告": -20,
        "推广": -15,
        "促销": -20,
        "优惠": -15,
        "加盟": -25,
        "代理": -20,
        "招商": -20,
    }

    def get_domain_priority(self, domain: str) -> int:
        """获取域名优先级"""
        domain_lower = domain.lower()

        # 检查官方域名
        for pattern, priority in self.official_domains.items():
            if pattern in domain_lower or domain_lower.endswith(pattern):
                return priority

        # 检查高可信度域名
        for pattern, priority in self.trusted_domains.items():
            if pattern in domain_lower:
                return priority

        # 检查低优先级域名
        for pattern, priority in self.low_priority_domains.items():
            if pattern in domain_lower:
                return priority

        return self.default_priority

    def adjust_priority_by_title(self, base_priority: int, title: str) -> int:
        """根据标题调整优先级"""
        priority = base_priority
        title_lower = title.lower()

        for keyword, boost in self.priority_boost_keywords.items():
            if keyword in title_lower:
                priority += boost

        for keyword, reduce in self.priority_reduce_keywords.items():
            if keyword in title_lower:
                priority += reduce  # reduce 是负数

        return max(0, min(100, priority))  # 限制在 0-100


class FilterSettings(BaseSettings):
    """过滤配置"""
    url_blacklist: List[str] = [
        '/login', '/register', '/signin', '/signup',
        '/user/', '/account/', '/cart', '/checkout',
        '.pdf', '.doc', '.zip', '.exe',
        'javascript:', 'mailto:', 'tel:',
    ]

    hard_block_keywords: List[str] = [
        "炒股", "股市", "理财产品", "证券",
        "赌场", "六合彩", "时时彩",
        "游戏攻略", "游戏下载", "网游",
        "玄幻小说", "言情小说",
        "色情",
    ]

    # ⭐ 全农业领域通用关键词（去除具体作物名，改为大类词汇）
    agriculture_keywords: Set[str] = {
        # ---------- 核心概念 ----------
        "农业", "三农", "乡村振兴", "农林牧渔", "农村",

        # ---------- 生产动作 ----------
        "种植", "养殖", "繁育", "栽培", "植保",
        "灌溉", "施肥", "防疫", "饲养", "捕捞",
        "育种", "嫁接", "移栽", "田间管理",

        # ---------- 对象大类 ----------
        "农作物", "家禽", "家畜", "水产", "渔业", "林业",
        "食用菌", "中药材", "花卉", "饲料", "种子",
        "牧草", "经济林", "果树", "蔬菜",

        # ---------- 农机装备 ----------
        "农机", "农业机械", "收割机", "播种机", "拖拉机",
        "植保无人机", "喷灌", "滴灌",

        # ---------- 现代农业 ----------
        "智慧农业", "精准农业", "大棚", "温室", "物联网",
        "冷链", "农产品加工", "农产品检测",

        # ---------- 农业经济与政策 ----------
        "农业补贴", "土地流转", "合作社", "农业保险",
        "农产品市场", "粮食安全",

        # ---------- 病虫害与防治 ----------
        "病虫害", "农药", "肥料", "土壤",
        "生物防治", "绿色防控",
    }


class StorageSettings(BaseSettings):
    """存储配置"""
    output_dir: Path = BASE_DIR / "output"
    logs_dir: Path = BASE_DIR / "logs"

    # SQLite 数据库配置
    db_file: Path = BASE_DIR / "data" / "crawler.db"

    # 是否保存内容到JSONL
    save_content: bool = True

    # 导出配置
    export_on_complete: bool = True


class LogSettings(BaseSettings):
    """日志配置"""
    # 日志级别
    console_level: str = "INFO"
    file_level: str = "DEBUG"

    # 详细日志选项
    log_all_search_queries: bool = True
    log_url_details: bool = True
    log_evaluation_details: bool = True
    log_state_summary: bool = True

    # 日志格式
    console_format: str = "<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}"
    file_format: str = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}"


class Settings(BaseSettings):
    """主配置"""
    debug: bool = True

    llm: LLMSettings = LLMSettings()
    browser: BrowserSettings = BrowserSettings()
    agent: AgentSettings = AgentSettings()
    priority: PrioritySettings = PrioritySettings()
    filter: FilterSettings = FilterSettings()
    storage: StorageSettings = StorageSettings()
    log: LogSettings = LogSettings()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.storage.output_dir.mkdir(parents=True, exist_ok=True)
        self.storage.logs_dir.mkdir(parents=True, exist_ok=True)
        self.storage.db_file.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()


# ==============================================================================
# 便捷函数
# ==============================================================================

def get_url_priority(url: str, title: str = "") -> int:
    """获取URL的优先级"""
    from urllib.parse import urlparse

    try:
        domain = urlparse(url).netloc.lower()
    except:
        domain = ""

    base_priority = settings.priority.get_domain_priority(domain)

    if title:
        return settings.priority.adjust_priority_by_title(base_priority, title)

    return base_priority


def is_official_domain(url: str) -> bool:
    """检查是否为官方域名"""
    from urllib.parse import urlparse

    try:
        domain = urlparse(url).netloc.lower()
    except:
        return False

    for pattern in settings.priority.official_domains.keys():
        if pattern in domain or domain.endswith(pattern):
            return True

    return False


def print_priority_config():
    """打印优先级配置"""
    print("\n" + "=" * 60)
    print("📊 网站优先级配置")
    print("=" * 60)
    
    print("\n🏛️ 官方/权威网站 (优先级 90-100):")
    for domain, priority in sorted(settings.priority.official_domains.items(), key=lambda x: -x[1]):
        print(f"   {priority:3d} | {domain}")
    
    print("\n✅ 高可信度网站 (优先级 55-75):")
    for domain, priority in sorted(settings.priority.trusted_domains.items(), key=lambda x: -x[1]):
        print(f"   {priority:3d} | {domain}")
    
    print("\n⚠️ 低优先级网站 (优先级 25-40):")
    for domain, priority in sorted(settings.priority.low_priority_domains.items(), key=lambda x: -x[1]):
        print(f"   {priority:3d} | {domain}")
    
    print(f"\n📌 默认优先级: {settings.priority.default_priority}")
    print("=" * 60)


if __name__ == "__main__":
    print_priority_config()
