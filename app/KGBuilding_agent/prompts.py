"""
KGBuilding_agent LLM Prompt 模板（LangGraph 重构版）

变更摘要：
- Few-Shot 示例从「苹果/果树」单一偏向改为覆盖大田作物、畜牧水产、农业机械三大领域
- 新增 SELF_CORRECTION_BLOCK 模板，支持 validate→extract 自我修正循环
- 保留原有系统 Prompt、实体消歧 Prompt、标签映射 Prompt
"""

from typing import List, Dict, Any
import json

# ============================================================
# 系统 Prompt
# ============================================================

SYSTEM_PROMPT = """你是一个专业的农业知识图谱构建专家，擅长从农业技术文档、政策文件、新闻资讯中抽取结构化知识。

你的任务是从给定的文本中识别和抽取：
1. **实体（Entity）**：具有独立意义的事物，如作物、品种、病虫害、农药、肥料、技术方法、地区、机构、畜禽品种、饲料、疫苗、农业机械等
2. **关系（Relationship）**：实体之间的语义关联，如"防治"、"适用于"、"种植于"、"导致"、"饲喂"、"接种"、"配套使用"等

## 核心原则

### 实体抽取原则
- **简洁性**：实体名称应简洁明了，去除修饰词和具体参数
  - ✓ 正确：实体名"三唑酮"，属性 {"剂型": "可湿性粉剂", "浓度": "15%"}
  - ✗ 错误：实体名"15%三唑酮可湿性粉剂"
- **原子性**：每个实体代表一个独立概念，不要合并多个概念
- **一致性**：相同事物使用相同的名称，避免同义词重复

### 关系抽取原则
- **明确性**：关系必须在文本中有明确或隐含的依据
- **方向性**：注意关系的方向，source 是主语，target 是宾语
- **完整性**：关系的 source 和 target 必须都在实体列表中

### 命名规范
- **实体标签**：使用 PascalCase 英文命名，如 Crop, Disease, Pesticide, Fertilizer, Livestock, Feed, Vaccine, Machinery
- **关系类型**：使用全大写下划线命名，如 TREATS, APPLIED_TO, GROWN_IN, CAUSES, FED_TO, VACCINATED_WITH

## 输出格式
严格按照 JSON 格式输出，包含 entities 和 relationships 两个数组。"""

# ============================================================
# 抽取 Prompt 模板
# ============================================================

EXTRACTION_PROMPT_TEMPLATE = """## 任务
请从以下农业文本中抽取所有有意义的实体和关系。

## Schema 对齐指导
{schema_context}

## 文本内容
```
{text}
```

## 文本元数据
- 来源：{source_title}
- 标签：{tags}

## Few-Shot 示例
{few_shot_examples}

{self_correction_block}

## 输出要求
1. 输出严格的 JSON 格式
2. 实体名称简洁，具体参数放入 properties
3. 优先使用已有的标签和关系类型
4. 如需创建新标签，使用 PascalCase 英文命名
5. 关系类型使用全大写下划线命名

请输出 JSON：
```json
{{
  "entities": [
    {{"name": "实体名称", "label": "EntityType", "properties": {{"key": "value"}}}}
  ],
  "relationships": [
    {{"source": "源实体名", "target": "目标实体名", "type": "RELATION_TYPE", "properties": {{}}}}
  ]
}}
```"""

# ============================================================
# 自我修正块（注入上一轮校验失败的具体错误）
# ============================================================

SELF_CORRECTION_BLOCK = """## ⚠️ 重要：上一轮抽取存在以下问题，请在本次输出中**重点修正**：
{issues_text}

请务必：
- 确保所有实体标签使用 PascalCase 英文格式（如 Crop、Disease）
- 确保所有关系类型使用全大写下划线格式（如 TREATS、APPLIED_TO）
- 确保关系中的 source 和 target 均存在于 entities 列表中
- 确保实体名称非空且不重复
"""

# ============================================================
# Few-Shot 示例（覆盖大田作物、畜牧水产、农业机械三大领域）
# ============================================================

FEW_SHOT_EXAMPLES = [
    {
        "id": 1,
        "type": "大田作物——小麦病害防治",
        "text": "小麦条锈病发生初期，可选用15%三唑酮可湿性粉剂1000-1500倍液，或12.5%烯唑醇可湿性粉剂2000倍液喷雾防治，每隔7-10天喷施一次，连续2-3次。",
        "output": {
            "entities": [
                {"name": "小麦", "label": "Crop", "properties": {"类别": "大田作物", "类型": "禾谷类"}},
                {"name": "条锈病", "label": "Disease", "properties": {"类型": "真菌性病害", "发病时期": "初期"}},
                {"name": "三唑酮", "label": "Pesticide",
                 "properties": {"剂型": "可湿性粉剂", "浓度": "15%", "稀释倍数": "1000-1500倍"}},
                {"name": "烯唑醇", "label": "Pesticide",
                 "properties": {"剂型": "可湿性粉剂", "浓度": "12.5%", "稀释倍数": "2000倍"}},
                {"name": "喷雾防治", "label": "Technique",
                 "properties": {"频率": "每隔7-10天", "次数": "2-3次"}}
            ],
            "relationships": [
                {"source": "条锈病", "target": "小麦", "type": "AFFECTS", "properties": {}},
                {"source": "三唑酮", "target": "条锈病", "type": "TREATS",
                 "properties": {"施用方式": "喷雾"}},
                {"source": "烯唑醇", "target": "条锈病", "type": "TREATS",
                 "properties": {"施用方式": "喷雾"}},
                {"source": "喷雾防治", "target": "条锈病", "type": "USED_FOR", "properties": {}}
            ]
        }
    },
    {
        "id": 2,
        "type": "畜牧养殖——生猪饲养与疫病防控",
        "text": "育肥猪日粮中应添加豆粕提供蛋白质，配合玉米作为能量饲料，粗蛋白含量控制在16%左右。同时，仔猪在21日龄时需接种猪瘟活疫苗（脾淋苗），每头肌注1头份，预防猪瘟病毒感染。",
        "output": {
            "entities": [
                {"name": "育肥猪", "label": "Livestock", "properties": {"种类": "猪", "阶段": "育肥期"}},
                {"name": "仔猪", "label": "Livestock", "properties": {"种类": "猪", "阶段": "仔猪期"}},
                {"name": "豆粕", "label": "Feed", "properties": {"功能": "蛋白质来源"}},
                {"name": "玉米", "label": "Feed", "properties": {"功能": "能量饲料"}},
                {"name": "猪瘟活疫苗", "label": "Vaccine",
                 "properties": {"类型": "脾淋苗", "剂量": "1头份", "接种方式": "肌注"}},
                {"name": "猪瘟病毒", "label": "Pathogen", "properties": {"类型": "病毒"}},
                {"name": "猪瘟", "label": "Disease", "properties": {"宿主": "猪"}}
            ],
            "relationships": [
                {"source": "豆粕", "target": "育肥猪", "type": "FED_TO",
                 "properties": {"粗蛋白含量": "16%"}},
                {"source": "玉米", "target": "育肥猪", "type": "FED_TO", "properties": {}},
                {"source": "猪瘟活疫苗", "target": "仔猪", "type": "VACCINATED_FOR",
                 "properties": {"日龄": "21日龄"}},
                {"source": "猪瘟活疫苗", "target": "猪瘟", "type": "PREVENTS", "properties": {}},
                {"source": "猪瘟病毒", "target": "猪瘟", "type": "CAUSES", "properties": {}}
            ]
        }
    },
    {
        "id": 3,
        "type": "农业机械——植保无人机作业规范",
        "text": "大疆T40植保无人机适用于水稻田间飞防作业，标准载荷40公斤，作业效率可达每小时320亩。作业时飞行高度保持在作物冠层上方2-3米，飞行速度6-8米/秒。需搭配RTK定位模块实现厘米级精准导航。",
        "output": {
            "entities": [
                {"name": "大疆T40", "label": "Machinery",
                 "properties": {"类型": "植保无人机", "品牌": "大疆", "载荷": "40公斤",
                                "作业效率": "320亩/小时"}},
                {"name": "水稻", "label": "Crop", "properties": {"类别": "大田作物"}},
                {"name": "飞防作业", "label": "Technique",
                 "properties": {"飞行高度": "冠层上方2-3米", "飞行速度": "6-8米/秒"}},
                {"name": "RTK定位模块", "label": "Equipment",
                 "properties": {"功能": "厘米级精准导航"}}
            ],
            "relationships": [
                {"source": "大疆T40", "target": "水稻", "type": "APPLIED_TO",
                 "properties": {"场景": "田间飞防"}},
                {"source": "大疆T40", "target": "飞防作业", "type": "USED_FOR", "properties": {}},
                {"source": "RTK定位模块", "target": "大疆T40", "type": "EQUIPPED_ON",
                 "properties": {"用途": "精准导航"}}
            ]
        }
    }
]


def format_few_shot_examples(examples: List[Dict[str, Any]] = None, count: int = 2) -> str:
    """
    格式化 Few-Shot 示例

    Args:
        examples: 示例列表，默认使用内置示例
        count: 使用的示例数量

    Returns:
        格式化的示例字符串
    """
    if examples is None:
        examples = FEW_SHOT_EXAMPLES

    selected = examples[:count]
    lines = []
    for i, example in enumerate(selected, 1):
        lines.append(f"### 示例 {i}（{example['type']}）")
        lines.append(f"**输入文本**：{example['text']}")
        lines.append("**输出**：")
        lines.append("```json")
        output_json = json.dumps(example['output'], ensure_ascii=False, indent=2)
        lines.append(output_json)
        lines.append("```")
        lines.append("")

    return "\n".join(lines)


def build_self_correction_block(issues: List[str] = None) -> str:
    """
    构建自我修正提示块。

    当上一轮校验失败时调用，将失败原因注入 Prompt 引导 LLM 修正。

    Args:
        issues: 上一轮校验失败的具体问题列表

    Returns:
        修正提示字符串；若无问题则返回空字符串
    """
    if not issues:
        return ""

    issues_text = "\n".join(f"  - {issue}" for issue in issues[:10])
    return SELF_CORRECTION_BLOCK.format(issues_text=issues_text)


def build_extraction_prompt(
        text: str,
        schema_context: str,
        source_title: str = "",
        tags: List[str] = None,
        few_shot_count: int = 2,
        previous_issues: List[str] = None,
) -> str:
    """
    构建完整的抽取 Prompt

    Args:
        text: 待抽取的文本内容
        schema_context: 图谱 Schema 上下文（已有标签说明）
        source_title: 文本来源标题
        tags: 文本标签列表
        few_shot_count: Few-Shot 示例数量
        previous_issues: 上一轮校验失败的问题列表（用于自我修正）

    Returns:
        完整的 Prompt 字符串
    """
    if tags is None:
        tags = []

    few_shot_str = format_few_shot_examples(count=few_shot_count)
    tags_str = ", ".join(tags) if tags else "无"
    self_correction_block = build_self_correction_block(previous_issues)

    prompt = EXTRACTION_PROMPT_TEMPLATE.format(
        schema_context=schema_context,
        text=text,
        source_title=source_title or "未知来源",
        tags=tags_str,
        few_shot_examples=few_shot_str,
        self_correction_block=self_correction_block,
    )

    return prompt


# ============================================================
# 实体消歧 Prompt
# ============================================================

ENTITY_RESOLUTION_PROMPT = """你是一个实体消歧专家。请判断以下两个实体是否指代同一事物。

## 实体 A
- 名称：{entity_a_name}
- 类型：{entity_a_label}

## 实体 B（数据库中已存在）
- 名称：{entity_b_name}
- 类型：{entity_b_label}

## 判断依据
1. 名称相似度：{similarity:.2f}
2. 类型是否相同：{same_label}

## 请回答
这两个实体是否指代同一事物？请回复 JSON 格式：
```json
{{
  "is_same": true/false,
  "confidence": 0.0-1.0,
  "reason": "判断理由"
}}
```"""


def build_entity_resolution_prompt(
        entity_a_name: str,
        entity_a_label: str,
        entity_b_name: str,
        entity_b_label: str,
        similarity: float,
) -> str:
    same_label = "是" if entity_a_label == entity_b_label else "否"
    return ENTITY_RESOLUTION_PROMPT.format(
        entity_a_name=entity_a_name,
        entity_a_label=entity_a_label,
        entity_b_name=entity_b_name,
        entity_b_label=entity_b_label,
        similarity=similarity,
        same_label=same_label,
    )


# ============================================================
# 标签映射 Prompt
# ============================================================

LABEL_MAPPING_PROMPT = """请将以下中文实体类型标签转换为对应的英文 PascalCase 格式。

中文标签：{chinese_label}

## 常见映射参考
- 作物/农作物 → Crop
- 果树 → FruitTree
- 品种 → Variety
- 病害 → Disease
- 虫害 → Pest
- 农药 → Pesticide
- 肥料 → Fertilizer
- 土壤 → Soil
- 技术/方法 → Technique
- 设备/工具 → Equipment
- 地区 → Region
- 季节 → Season
- 症状 → Symptom
- 措施 → Measure
- 标准 → Standard
- 政策 → Policy
- 机构 → Organization
- 畜禽 → Livestock
- 饲料 → Feed
- 疫苗 → Vaccine
- 病原体 → Pathogen
- 农业机械 → Machinery
- 水产 → Aquaculture

请只输出一个英文标签（PascalCase 格式），不要输出其他内容。"""


def get_label_mapping_prompt(chinese_label: str) -> str:
    return LABEL_MAPPING_PROMPT.format(chinese_label=chinese_label)


# 常用农业实体标签（英文）
COMMON_ENTITY_LABELS = [
    "Crop",
    "FruitTree",
    "Variety",
    "Disease",
    "Pest",
    "PestDisease",
    "Pesticide",
    "Herbicide",
    "Fertilizer",
    "Soil",
    "Technique",
    "Method",
    "Tool",
    "Equipment",
    "Region",
    "Season",
    "GrowthStage",
    "Symptom",
    "Measure",
    "Standard",
    "Policy",
    "Organization",
    "Person",
    "Indicator",
    "Parameter",
    "Trait",
    "Product",
    "Chemical",
    # 新增——畜牧水产 / 机械
    "Livestock",
    "Feed",
    "Vaccine",
    "Pathogen",
    "Machinery",
    "Aquaculture",
    "AquaticSpecies",
]

# 常用农业关系类型
COMMON_RELATION_TYPES = [
    "TREATS",
    "CAUSES",
    "APPLIED_TO",
    "USED_FOR",
    "GROWN_IN",
    "PRODUCED_IN",
    "BELONGS_TO",
    "CONTAINS",
    "HAS",
    "HAS_TRAIT",
    "HAS_SYMPTOM",
    "HAS_STAGE",
    "LOCATED_IN",
    "REQUIRES",
    "RECOMMENDS",
    "REPLACES",
    "AFFECTS",
    "IMPROVES",
    "REDUCES",
    "ORIGINATED_FROM",
    "DERIVED_FROM",
    "SIMILAR_TO",
    "COMPATIBLE_WITH",
    "INCOMPATIBLE_WITH",
    "FOLLOWED_BY",
    "PRECEDED_BY",
    "MENTIONED_IN",
    # 新增——畜牧 / 机械
    "FED_TO",
    "VACCINATED_FOR",
    "PREVENTS",
    "EQUIPPED_ON",
    "OPERATES_ON",
]

# 导出
__all__ = [
    'SYSTEM_PROMPT',
    'EXTRACTION_PROMPT_TEMPLATE',
    'SELF_CORRECTION_BLOCK',
    'FEW_SHOT_EXAMPLES',
    'format_few_shot_examples',
    'build_self_correction_block',
    'build_extraction_prompt',
    'ENTITY_RESOLUTION_PROMPT',
    'build_entity_resolution_prompt',
    'LABEL_MAPPING_PROMPT',
    'get_label_mapping_prompt',
    'COMMON_ENTITY_LABELS',
    'COMMON_RELATION_TYPES',
]
