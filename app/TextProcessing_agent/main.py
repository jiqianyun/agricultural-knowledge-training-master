# main.py - 入口文件
"""
TextProcessing Agent 入口文件
支持命令行参数运行

使用方法：
1. 首先复制 .env.example 为 .env 并填入配置
2. 运行: python main.py -i ./input/ -o ./output/

配置优先级：命令行参数 > 环境变量 > .env 文件 > 默认值
"""
import sys
import argparse
from pathlib import Path
from datetime import datetime
from loguru import logger

from settings import settings, load_settings, find_env_file


def setup_logging(verbose: bool = False):
    """
    配置日志
    
    Args:
        verbose: 是否显示详细日志
    """
    # 移除默认 handler
    logger.remove()

    # 控制台输出级别
    console_level = "DEBUG" if verbose else "INFO"
    
    # 控制台输出
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{message}</cyan>",
        level=console_level
    )

    # 文件日志
    log_file = Path(settings.log_path) / f"processing_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    logger.add(
        log_file,
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
        level="DEBUG",
        rotation="10 MB",
        retention="7 days"
    )

    logger.info(f"日志文件: {log_file}")


def check_env_file():
    """检查 .env 文件是否存在"""
    # 使用 settings 模块中的 find_env_file 函数
    env_path = find_env_file()
    
    if env_path:
        logger.info(f"使用配置文件: {env_path}")
        return True
    
    # 检查是否有 .env.example 文件
    possible_example_paths = [
        Path(".env.example"),
        Path("../.env.example"),
        Path(__file__).parent / ".env.example",
    ]
    
    example_exists = any(p.exists() for p in possible_example_paths)
    
    if example_exists:
        logger.warning("未找到 .env 配置文件")
        logger.info("请复制 .env.example 为 .env 并填入实际配置：")
        logger.info("  cp .env.example .env")
        logger.info("  然后编辑 .env 文件填入 API 密钥等配置")
    else:
        logger.warning("未找到 .env 和 .env.example 文件")
        logger.info("将使用环境变量或默认配置")
    
    return False


def validate_config(current_settings):
    """
    验证关键配置
    
    Args:
        current_settings: 配置对象
    
    Raises:
        SystemExit: 配置错误时退出
    """
    errors = []
    warnings = []
    
    # 检查 Embedding 配置
    if current_settings.embedding_type == "api":
        if not current_settings.embedding_api_key:
            errors.append("EMBEDDING_API_KEY 未设置（API 模式必需）")
        if not current_settings.embedding_api_url:
            errors.append("EMBEDDING_API_URL 未设置（API 模式必需）")
    
    # 检查 LLM 配置（如果启用）
    if current_settings.enable_llm_tagging or current_settings.enable_llm_planning:
        if not current_settings.llm_api_key:
            errors.append("LLM_API_KEY 未设置（启用 LLM 功能时必需）")
    
    # 检查路径
    input_path = Path(current_settings.input_path)
    if not input_path.exists():
        warnings.append(f"输入路径不存在: {input_path}")
    
    # 输出警告
    for warning in warnings:
        logger.warning(warning)
    
    # 输出错误并退出
    if errors:
        logger.error("配置验证失败:")
        for error in errors:
            logger.error(f"  ✗ {error}")
        logger.info("")
        logger.info("请检查 .env 文件或设置环境变量")
        logger.info("参考 .env.example 文件了解所需配置项")
        sys.exit(1)
    
    logger.info("配置验证通过 ✓")


def main():
    """主函数"""
    # 使用模块级别的 settings 作为默认配置
    current_settings = settings
    
    parser = argparse.ArgumentParser(
        description='TextProcessing Agent - 农业知识文本预处理与数据清洗',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  python main.py                                    # 使用默认配置
  python main.py -i ./data/articles.jsonl           # 指定输入文件
  python main.py -i ./input/ -o ./output/           # 指定输入输出目录
  python main.py --chunk-size 768 --chunk-overlap 100  # 自定义分块参数
  python main.py --show-config                      # 显示当前配置

环境配置:
  1. 复制 .env.example 为 .env
  2. 编辑 .env 填入 API 密钥等配置
  3. 或者通过环境变量设置: export EMBEDDING_API_KEY=your-key
        '''
    )

    # 路径参数
    parser.add_argument(
        '-i', '--input',
        type=str,
        default=None,
        help=f'输入 JSONL 文件或目录路径 (默认: {current_settings.input_path})'
    )
    parser.add_argument(
        '-o', '--output',
        type=str,
        default=None,
        help=f'输出目录路径 (默认: {current_settings.output_path})'
    )

    # 处理参数
    parser.add_argument(
        '--chunk-size',
        type=int,
        default=None,
        help=f'分块大小 (默认: {current_settings.chunk_size})'
    )
    parser.add_argument(
        '--chunk-overlap',
        type=int,
        default=None,
        help=f'分块重叠大小 (默认: {current_settings.chunk_overlap})'
    )
    parser.add_argument(
        '--min-length',
        type=int,
        default=None,
        help=f'最小内容长度 (默认: {current_settings.min_content_length})'
    )
    parser.add_argument(
        '--similarity-threshold',
        type=float,
        default=None,
        help=f'去重相似度阈值 (默认: {current_settings.similarity_threshold})'
    )

    # 其他选项
    parser.add_argument(
        '--max-retries',
        type=int,
        default=None,
        help=f'每个步骤最大重试次数 (默认: {current_settings.max_retries})'
    )
    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='显示详细日志'
    )
    parser.add_argument(
        '--show-config',
        action='store_true',
        help='显示当前配置并退出'
    )
    parser.add_argument(
        '--skip-validation',
        action='store_true',
        help='跳过配置验证（不推荐）'
    )
    parser.add_argument(
        '--env-file',
        type=str,
        default=None,
        help='指定 .env 文件路径'
    )

    args = parser.parse_args()

    # 如果指定了 env 文件，重新加载配置
    if args.env_file:
        current_settings = load_settings(args.env_file)

    # 更新设置（命令行参数覆盖配置文件）
    if args.chunk_size is not None:
        current_settings.chunk_size = args.chunk_size
    if args.chunk_overlap is not None:
        current_settings.chunk_overlap = args.chunk_overlap
    if args.min_length is not None:
        current_settings.min_content_length = args.min_length
    if args.similarity_threshold is not None:
        current_settings.similarity_threshold = args.similarity_threshold
    if args.max_retries is not None:
        current_settings.max_retries = args.max_retries

    # 确定输入输出路径
    input_path = Path(args.input) if args.input else Path(current_settings.input_path)
    output_path = Path(args.output) if args.output else Path(current_settings.output_path)

    # 配置日志
    setup_logging(verbose=args.verbose)

    # 检查 .env 文件
    check_env_file()

    # 显示配置并退出
    if args.show_config:
        current_settings.print_config(logger)
        sys.exit(0)

    # 打印配置信息
    logger.info("=" * 60)
    logger.info("TextProcessing Agent - 农业知识文本预处理系统")
    logger.info("=" * 60)
    
    # 打印配置（隐藏敏感信息）
    current_settings.print_config(logger)
    
    logger.info(f"输入路径: {input_path}")
    logger.info(f"输出路径: {output_path}")
    logger.info("=" * 60)

    # 验证配置
    if not args.skip_validation:
        validate_config(current_settings)
    else:
        logger.warning("已跳过配置验证")

    # 检查输入路径
    if not input_path.exists():
        logger.error(f"输入路径不存在: {input_path}")
        logger.info("请确保输入路径正确，或使用 -i 参数指定输入路径")
        sys.exit(1)

    # 创建输出目录
    output_path.mkdir(parents=True, exist_ok=True)

    try:
        # 创建并运行 Agent
        from agent_core import TextProcessingAgent
        
        agent = TextProcessingAgent(
            input_path=input_path,
            output_path=output_path,
            max_retries=current_settings.max_retries
        )

        result = agent.run()

        # 打印最终结果
        logger.info("")
        logger.info("=" * 60)
        logger.info("处理完成！")
        logger.info("=" * 60)
        logger.info(f"处理文章数: {result.processed_count}")
        logger.info(f"过滤文章数: {result.filtered_count}")
        logger.info(f"去重数量: {result.duplicates_removed}")
        logger.info(f"生成块数: {result.chunks_created}")
        logger.info(f"入库向量数: {result.vectors_stored}")
        logger.info(f"总耗时: {result.processing_time:.2f} 秒")

        if result.errors:
            logger.warning(f"错误数: {len(result.errors)}")
            for error in result.errors:
                logger.warning(f"  - {error}")

        if result.warnings:
            logger.info(f"警告数: {len(result.warnings)}")

        logger.info("=" * 60)
        logger.info(f"输出目录: {output_path}")
        logger.info("=" * 60)

        # 返回码
        sys.exit(0 if not result.errors else 1)

    except KeyboardInterrupt:
        logger.warning("用户中断执行")
        sys.exit(130)
    except ValueError as e:
        # 配置错误
        logger.error(f"配置错误: {e}")
        logger.info("请检查 .env 文件或环境变量配置")
        sys.exit(1)
    except Exception as e:
        logger.exception(f"执行出错: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
