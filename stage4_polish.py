"""阶段 4:全局打磨。"""

import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from claude_agent_sdk import (
    AgentDefinition,
    AssistantMessage,
    ClaudeAgentOptions,
    TextBlock,
    query,
)

load_dotenv()


# ============================================================
# 任务 1: 术语统一 (用确定性脚本做,不用 LLM)
# ============================================================
def unify_terminology(video_id: str, replacements: list):
    """用确定性规则统一术语,不走 LLM。
    replacements: [(pattern, target), ...] 比如 [(r'\\bbackprop\\b', 'backpropagation')]
    """
    import re
    workspace = Path("workspace") / video_id
    chapter_dir = workspace / "chapters"

    total_changes = 0
    for md_path in sorted(chapter_dir.glob("ch*.md")):
        text = md_path.read_text(encoding="utf-8")
        original = text
        # 注意:不替换代码块里的内容
        # 简化策略:把代码块挖出来,替换主体后再放回去
        code_blocks = []
        def extract(m):
            code_blocks.append(m.group(0))
            return f"§§§CODE{len(code_blocks)-1}§§§"
        text_no_code = re.sub(r"```.*?```", extract, text, flags=re.DOTALL)

        for pattern, target in replacements:
            text_no_code = re.sub(pattern, target, text_no_code)

        # 还原代码块
        for i, code in enumerate(code_blocks):
            text_no_code = text_no_code.replace(f"§§§CODE{i}§§§", code)

        if text_no_code != original:
            md_path.write_text(text_no_code, encoding="utf-8")
            total_changes += 1
            print(f"  [unify] 修改了 {md_path.name}")
    print(f"[unify] 共修改 {total_changes} 个文件\n")


# ============================================================
# 任务 2: 章节过渡句 (用 LLM 给特定章节加开头/结尾)
# ============================================================
TRANSITION_PROMPT = """You are editing a chapter of a written guide that
follows from a previous chapter and leads into a next chapter.

You will be given:
- The previous chapter's last paragraph
- The current chapter's full content
- The next chapter's first paragraph (if any)

Your job: ensure smooth narrative flow.

DO:
- If the current chapter's opening jumps abruptly from the previous one,
  rewrite ONLY the opening paragraph to bridge them.
- If the current chapter ends abruptly while the next chapter assumes a
  setup, add a 1-sentence forward-looking line at the end.

DO NOT:
- Rewrite the body content.
- Change any code, formula, numerical example, or timestamp.
- Make the chapter longer than necessary — transitions should be 1-2 sentences.

If the chapter already flows well from previous to next, output the
chapter UNCHANGED. Don't change for the sake of changing.

Use the Read tool to read the current chapter file.
Use the Write tool to overwrite it with your edited version.
"""


async def polish_transitions(video_id: str, chapter_indices: list[int]):
    """给指定章节添加过渡句。chapter_indices 来自你的修订单。"""
    workspace = Path("workspace") / video_id
    chapter_dir = workspace / "chapters"
    structure = json.loads((workspace / "structure.json").read_text(encoding="utf-8"))
    chapters = structure["chapters"]

    transition_agent = AgentDefinition(
        description="Adds smooth transitions between chapters of a written guide.",
        prompt=TRANSITION_PROMPT,
        tools=["Read", "Write"],
        model="inherit",
    )

    options = ClaudeAgentOptions(
        system_prompt={"type": "preset", "preset": "claude_code"},
        agents={"transition-agent": transition_agent},
        allowed_tools=["Task", "Read", "Write"],
        cwd=str(workspace.absolute()),
        max_turns=15,
        permission_mode="bypassPermissions",
    )

    for idx in chapter_indices:
        ch = next((c for c in chapters if c["index"] == idx), None)
        if ch is None:
            continue

        # 找出前后章节
        prev_md = ""
        next_md = ""
        if idx > 1:
            prev_path = chapter_dir / f"ch{idx-1:02d}.md"
            if prev_path.exists():
                lines = prev_path.read_text(encoding="utf-8").strip().split("\n\n")
                prev_md = lines[-1] if lines else ""
        if idx < len(chapters):
            next_path = chapter_dir / f"ch{idx+1:02d}.md"
            if next_path.exists():
                lines = [l for l in next_path.read_text(encoding="utf-8").split("\n\n") if l.strip() and not l.strip().startswith("#")]
                next_md = lines[0] if lines else ""

        user_prompt = f"""Edit chapters/ch{idx:02d}.md to ensure smooth flow.

Previous chapter's ending paragraph:
\"\"\"
{prev_md if prev_md else "(this is the first chapter)"}
\"\"\"

Next chapter's opening paragraph:
\"\"\"
{next_md if next_md else "(this is the last chapter)"}
\"\"\"

Read chapters/ch{idx:02d}.md, decide if it needs transition adjustments,
and write the result back. If no changes are needed, write the file
unchanged but say so.
"""

        print(f"[polish] ch{idx:02d}: {ch['title']}")
        async for message in query(prompt=user_prompt, options=options):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        print("  ", block.text[:150])


# ============================================================
# 入口
# ============================================================
async def main():
    video_id = sys.argv[1]

    # 任务 1: 根据你的诊断报告填这个表
    # 例子:发现 backprop 和 backpropagation 混用,统一成后者
    unify_terminology(video_id, replacements=[
        # 把这里换成你诊断报告里发现的真实情况
        # (r"\bbackprop\b", "backpropagation"),
        # (r"\bback prop\b", "backpropagation"),
    ])

    # 任务 2: 根据你通读发现的衔接问题列表
    # 比如发现 ch08 → ch09 衔接生硬,就把 9 加进去
    transition_indices = [
        # 把这里换成你修订单里需要打磨过渡的章节 index
        # 9, 15, 22,
        8,20,
    ]
    if transition_indices:
        await polish_transitions(video_id, transition_indices)


if __name__ == "__main__":
    asyncio.run(main())