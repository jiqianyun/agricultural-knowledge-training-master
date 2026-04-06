#!/usr/bin/env python3
"""
KGBuilding_agent 执行入口（LangGraph 重构版）

变更摘要（v2 — 审查修复）：
- [P0] 完全重写以适配异步架构
  - 删除对已移除的 KGBuildingAgent 的引用
  - 使用 asyncio.run() 驱动异步流程
  - 编排逻辑委托给 agent_core.KGBuildingOrchestrator（消除职责重叠）
- [P6] executor.py 仅作为 CLI 薄入口（参数解析 + 日志配置 + 调用编排器）

使用方法：
    python executor.py --input path/to/chunks.jsonl
    python executor.py --input path/to/chunks.jsonl --no-resume
    python executor.py --input path/to/chunks.jsonl --articles article_0001 article_0002
"""

import argparse
import asyncio
import sys
import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from loguru import logger

# 导入配置和编排器
from settings import Settings, get_settings, reload_settings
from agent_core import KGBuildingOrchestrator


# ============================================================
# 日志配置
# ============================================================

def setup_logging(settings: Settings):
    """
    配置日志系统。

    Args:
        settings: 配置对象
    """
    # 移除默认处理器
    logger.remove()

    # 控制台输出
    if settings.logging.console_output:
        logger.add(
            sys.stderr,
            level=settings.logging.level,
            format=settings.logging.format,
            colorize=True,
        )

    # 文件输出
    log_dir = settings.get_absolute_path(settings.paths.logs)
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / f"kg_building_{datetime.now().strftime('%Y%m%d')}.log"
    logger.add(
        str(log_file),
        level=settings.logging.level,
        format=settings.logging.format,
        rotation=settings.logging.rotation,
        retention=settings.logging.retention,
        encoding="utf-8",
    )

    logger.info(f"日志文件: {log_file}")


# ============================================================
# 报告输出（CLI 友好格式）
# ============================================================

def print_summary(report: Dict[str, Any]):
    """
    在终端打印处理摘要。

    Args:
        report: KGBuildingOrchestrator.run() 返回的报告字典
    """
    duration = report.get("duration_seconds", 0)
    total = report.get("total_chunks", 0)

    print("\n" + "=" * 60)
    print("  知识图谱构建完成")
    print("=" * 60)
    print(f"  总 Chunk 数:          {total}")
    print(f"  成功处理:             {report.get('successful_chunks', 0)}")
    print(f"  跳过(空抽取):         {report.get('skipped_chunks', 0)}")
    print(f"  放弃(校验耗尽):       {report.get('aborted_chunks', 0)}")
    print(f"  失败:                 {report.get('failed_chunks', 0)}")
    print(f"  创建节点:             {report.get('total_nodes_created', 0)}")
    print(f"  创建关系:             {report.get('total_rels_created', 0)}")
    print(f"  总耗时:               {duration:.2f} 秒")

    if total > 0:
        avg_time = duration / total
        print(f"  平均每 Chunk:         {avg_time:.2f} 秒")

    errors = report.get("errors", [])
    if errors:
        print(f"\n  失败的 Chunks ({len(errors)} 个):")
        for err in errors[:5]:
            chunk_id = err.get("chunk_id", "unknown")
            err_msgs = err.get("errors", [])
            first_msg = err_msgs[0][:60] if err_msgs else "未知错误"
            print(f"    - {chunk_id}: {first_msg}...")
        if len(errors) > 5:
            print(f"    ... 还有 {len(errors) - 5} 个错误")

    print("=" * 60)


# ============================================================
# 异步主流程
# ============================================================

async def async_main(
    input_path: str,
    article_ids: List[str] = None,
    resume: bool = True,
    settings: Settings = None,
) -> Dict[str, Any]:
    """
    异步主流程：初始化编排器 → 运行 → 关闭。

    Args:
        input_path: JSONL 输入文件路径
        article_ids: 要处理的文章 ID 列表
        resume: 是否启用断点续传
        settings: 配置对象

    Returns:
        处理报告字典
    """
    async with KGBuildingOrchestrator(settings) as orchestrator:
        return await orchestrator.run(input_path, article_ids, resume)


# ============================================================
# CLI 入口
# ============================================================

def main():
    """CLI 主函数。"""
    parser = argparse.ArgumentParser(
        description="KGBuilding_agent — 农业知识图谱构建（LangGraph 版）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python executor.py --input ../TextProcessing_agent/output/chunks.jsonl
  python executor.py --input data.jsonl --no-resume
  python executor.py --input data.jsonl --articles article_0001 article_0002
  python executor.py --input data.jsonl --verbose
        """,
    )

    parser.add_argument(
        "--input",
        "-i",
        type=str,
        help="JSONL 输入文件路径",
    )

    parser.add_argument(
        "--resume",
        "-r",
        action="store_true",
        default=True,
        help="启用断点续传（默认启用）",
    )

    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="禁用断点续传，从头开始",
    )

    parser.add_argument(
        "--articles",
        "-a",
        nargs="+",
        type=str,
        help="只处理指定的文章 ID",
    )

    parser.add_argument(
        "--config",
        "-c",
        type=str,
        help="配置文件路径（暂未实现自定义路径加载）",
    )

    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="启用详细日志",
    )

    args = parser.parse_args()

    # ---- 加载配置 ----
    settings = reload_settings()

    if args.verbose:
        settings.logging.level = "DEBUG"

    # ---- 配置日志 ----
    setup_logging(settings)

    logger.info("=" * 50)
    logger.info("KGBuilding_agent 启动（LangGraph 异步模式）")
    logger.info("=" * 50)

    # ---- 验证配置 ----
    if not settings.validate():
        logger.error("配置验证失败，请检查 .env 文件")
        sys.exit(1)

    # ---- 确定输入路径 ----
    input_path = args.input
    if not input_path:
        default_input = settings.get_absolute_path(settings.paths.input)
        jsonl_files = list(Path(default_input).glob("*.jsonl"))
        if not jsonl_files:
            logger.error(f"未找到 JSONL 文件: {default_input}")
            sys.exit(1)
        input_path = str(jsonl_files[0])
        logger.info(f"使用默认输入文件: {input_path}")

    if not Path(input_path).exists():
        logger.error(f"输入文件不存在: {input_path}")
        sys.exit(1)

    # ---- 处理参数 ----
    resume = args.resume and not args.no_resume

    logger.info(f"输入文件: {input_path}")
    logger.info(f"断点续传: {'启用' if resume else '禁用'}")
    if args.articles:
        logger.info(f"文章过滤: {args.articles}")

    # ---- 运行异步主流程 ----
    try:
        report = asyncio.run(
            async_main(
                input_path=input_path,
                article_ids=args.articles,
                resume=resume,
                settings=settings,
            )
        )

        # 打印终端摘要
        print_summary(report)

        logger.info("KGBuilding_agent 执行完成")

    except KeyboardInterrupt:
        logger.warning("用户中断执行")
        sys.exit(130)
    except Exception as e:
        logger.exception(f"执行过程中发生异常: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
