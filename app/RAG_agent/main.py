import asyncio
import sys
import os
import logging
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

# ── 配置日志 ──
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        # 可选：同时写入文件
        # logging.FileHandler("rag_agent.log", encoding="utf-8"),
    ],
)
# 降低第三方库的日志级别，避免干扰
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

# 1. 确保能导入 app 模块
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# 2. 导入您生成的 Graph 对象
# 注意：根据 Prompt，Compiled Graph 实例名为 'app'
from app.RAG_agent.graph import rag_agent as app

# 加载环境变量 (Milvus/Neo4j/Postgres 配置)
load_dotenv()


async def run_consultant_mode():
    print("\n========== 测试 1: 农户智能问答 (Consultant Mode) ==========")

    # 构造输入状态
    # 这里的 farmer_id 必须在您的 PostgreSQL 数据库 'farmer_basic' 表里存在
    inputs = {
        "messages": [HumanMessage(content="我的鸡不吃东西，而且不下蛋，该怎么治？")],
        "farmer_id": "40c1d4fa3c5043198fbaca4d39047a55",
        # 如果您的 Planner 比较智能，它会自动识别意图；
        # 但为了保险，建议在 State 中显式传递 metadata 或通过 prompt 引导
    }

    print(f"输入问题: {inputs['messages'][0].content}")
    print("正在思考和检索中 (Plan -> Execute -> Generate)...")

    # invoke 是同步调用，ainvoke 是异步调用
    try:
        config = {"configurable": {"thread_id": "consultant_001"}}  # 这里的 ID 可以自定义
        final_state = await app.ainvoke(inputs, config=config)

        # 提取最终回复
        ai_response = final_state["messages"][-1].content
        print(f"\n[AI 回答]:\n{ai_response}")

        # (可选) 查看它检索到了什么上下文
        # print(f"\n[检索到的上下文]:\n{final_state.get('context', 'No context')}")

    except Exception as e:
        print(f"运行出错: {e}")


async def run_examiner_mode():
    print("\n========== 测试 2: 知识刷题模式 (Examiner Mode) ==========")

    inputs = {
        "messages": [HumanMessage(content="我是养鸡的，给我出几道关于病虫害防治的题")],
        "farmer_id": "40c1d4fa3c5043198fbaca4d39047a55"
    }

    print(f"输入指令: {inputs['messages'][0].content}")
    print("正在生成题目 (Retrieve -> Generate Quiz JSON)...")

    try:
        config = {"configurable": {"thread_id": "examiner_001"}}
        final_state = await app.ainvoke(inputs, config=config)

        # 提取生成的 JSON
        quiz_json = final_state["messages"][-1].content
        print(f"\n[生成的题目 JSON]:\n{quiz_json}")

    except Exception as e:
        print(f"运行出错: {e}")


if __name__ == "__main__":
    # Windows 下如果报错 "RuntimeError: Event loop is closed" 可以忽略，这是 asyncio 的已知小问题
    try:
        # asyncio.run(run_consultant_mode())
        # 运行完上面的再取消注释下面的
        asyncio.run(run_examiner_mode())
    except KeyboardInterrupt:
        pass
