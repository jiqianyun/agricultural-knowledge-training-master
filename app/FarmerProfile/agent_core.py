"""
agent_core.py - 农户画像智能体核心
对外的高层业务接口，供 FastAPI 路由和其他智能体调用。
封装 db_manager 操作，提供 RAG 上下文生成等智能体能力。
"""

from typing import Optional
from sqlalchemy.orm import Session

from .db_manager import FarmerDBManager
from .schemas import (
    FarmerCreate, ProductionUpdate,
    LearningUpdate, FarmerContext
)


class FarmerProfileAgent:
    """
    农户画像智能体

    职责：
    1. 管理农户全生命周期数据
    2. 为 RAG 智能体生成用户上下文
    3. 提供标准化的业务操作接口
    """

    def __init__(self, session: Session):
        self.db = FarmerDBManager(session)

    # =============================================
    # 核心功能 1: RAG 上下文生成
    # =============================================
    def get_user_profile_for_rag(
            self, farmer_id: str
    ) -> str:
        """
        为 RAG 智能体生成结构化的自然语言用户上下文。

        此方法是连接 FarmerProfile 智能体与 RAG
        问答智能体的核心桥梁。生成的文本将被注入到
        RAG 的 System Prompt 中，使回答个性化。

        Args:
            farmer_id: 农户唯一标识

        Returns:
            格式化的自然语言用户画像描述，或默认提示

        Example Output:
            "当前用户张三，男，45岁，位于河南省郑州市，
             学历高中。主要种植小麦、玉米（50.0亩），
             经营类型为家庭农场。农业基础水平：中等，
             当前学习进度：第三章-土壤管理。
             薄弱知识点包括：施肥技术、病虫害防治、
             土壤改良。经验等级评估为中级。
             重点关注领域：小麦种植、土壤管理、有机农业。"
        """
        profile = self.db.get_full_profile(farmer_id)

        if not profile:
            return (
                "当前用户信息未录入系统，"
                "请以通用农业知识进行回答，"
                "并建议用户先完善个人信息。"
            )

        # --- 构建自然语言上下文 ---
        parts = []

        # 基础信息
        basic_info = f"当前用户{profile.name}"
        if profile.gender:
            basic_info += f"，{profile.gender}"
        if profile.age:
            basic_info += f"，{profile.age}岁"
        if profile.region:
            basic_info += f"，位于{profile.region}"
        if profile.education:
            basic_info += f"，学历{profile.education}"
        parts.append(basic_info + "。")

        # 生产信息
        if profile.production:
            p = profile.production
            crops = "、".join(p.main_crops) if p.main_crops else "未记录"
            prod_info = f"主要种植{crops}"
            if p.scale:
                prod_info += f"（{p.scale}{p.scale_unit}）"
            if p.operation_type:
                prod_info += f"，经营类型为{p.operation_type}"
            parts.append(prod_info + "。")

        # 学习信息
        if profile.learning:
            l = profile.learning
            if l.agri_foundation:
                parts.append(
                    f"农业基础水平：{l.agri_foundation}，"
                    f"当前学习进度：{l.course_chapter}。"
                )
            if l.weak_topics:
                topics = "、".join(str(t) for t in l.weak_topics)
                parts.append(f"薄弱知识点包括：{topics}。")

        # 画像结果
        if profile.profile_result:
            pr = profile.profile_result
            if pr.experience_level:
                parts.append(
                    f"经验等级评估为{pr.experience_level}。"
                )
            if pr.focus_topics:
                focuses = "、".join(
                    str(t) for t in pr.focus_topics
                )
                parts.append(f"重点关注领域：{focuses}。")

        return "".join(parts)

    # =============================================
    # 核心功能 2: 业务操作封装
    # =============================================

    def register_farmer(
            self, data: FarmerCreate
    ) -> dict:
        """
        注册新农户
        供 FastAPI 的 POST /farmers/ 调用
        """
        try:
            farmer = self.db.create_farmer(data)
            return {
                "status": "success",
                "message": f"农户 {farmer.name} 注册成功",
                "farmer_id": farmer.farmer_id,
            }
        except ValueError as e:
            return {
                "status": "error",
                "message": str(e),
            }

    def update_production_info(
            self, farmer_id: str, data: ProductionUpdate
    ) -> dict:
        """
        更新农户生产信息
        供 FastAPI 的 PUT /farmers/{id}/production 调用
        """
        try:
            production = self.db.update_production(
                farmer_id, data
            )
            return {
                "status": "success",
                "message": "生产信息更新成功",
                "crops": production.main_crops,
            }
        except ValueError as e:
            return {
                "status": "error",
                "message": str(e),
            }

    def update_learning(
            self, farmer_id: str, data: LearningUpdate
    ) -> dict:
        """
        更新学习行为记录
        供 FastAPI 的 PUT /farmers/{id}/learning 调用
        """
        try:
            learning = self.db.add_learning_record(
                farmer_id, data
            )
            return {
                "status": "success",
                "message": "学习记录更新成功",
                "current_chapter": learning.course_chapter,
                "weak_topics_count": len(
                    learning.weak_topics or []
                ),
            }
        except ValueError as e:
            return {
                "status": "error",
                "message": str(e),
            }

    def get_farmer_context(
            self, farmer_id: str
    ) -> Optional[FarmerContext]:
        """
        获取农户完整上下文（结构化数据）
        供 FastAPI 的 GET /farmers/{id}/context 调用
        """
        return self.db.get_full_profile(farmer_id)

    def get_farmer_summary(
            self, farmer_id: str
    ) -> str:
        """
        获取农户摘要信息（自然语言）
        可被 LangChain Tool 直接调用
        """
        return self.get_user_profile_for_rag(farmer_id)