import asyncio
from dotenv import load_dotenv
from claude_agent_sdk import query, ClaudeAgentOptions, AssistantMessage, TextBlock

load_dotenv()  # 读取 .env 里的环境变量

async def main():
    options = ClaudeAgentOptions(
        max_turns=3,
        allowed_tools=[],   # 第一次先什么工具都不给，纯聊天
    )
    async for message in query(
        prompt="用一句话介绍 BPE tokenization 是什么。",
        options=options,
    ):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(block.text)

if __name__ == "__main__":
    asyncio.run(main())