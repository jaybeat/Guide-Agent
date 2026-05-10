"""主流程编排。当前只跑到阶段 2(章节识别)。"""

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

from stage1_download import run_stage1

load_dotenv()


async def run_stage2_high_level(video_id: str):
    """Pass 1: 识别高层学习目标(粗骨架)。"""
    workspace = Path("workspace") / video_id
    blocks_path = workspace / "blocks.json"
    output_path = workspace / "high_level_topics.json"
    author_chapters_path = workspace / "author_chapters.json"

    # 把作者章节(如有)加进 prompt 作为参考
    author_hint = ""
    if author_chapters_path.exists():
        author_hint = f"""
The author has marked the following chapters on YouTube. Treat these as a
strong hint about the high-level structure, but you may merge or split them
if they don't align with conceptual boundaries:

{author_chapters_path.read_text(encoding="utf-8")}
"""

    high_level_agent = AgentDefinition(
        description=(
            "Identifies high-level learning topics in an educational video. "
            "Outputs 5-10 coarse topics, each representing one learning goal."
        ),
        prompt=f"""You are a curriculum analyzer for educational technical videos.

Your job: read `blocks.json` and identify the HIGH-LEVEL LEARNING TOPICS —
the core capabilities or concepts the instructor wants the student to acquire.

A high-level topic = ONE learning goal. The student finishes this topic and
can say "I now understand X" or "I can now do Y".

For a 2-hour technical lecture, there should be 5–10 high-level topics.
NOT 20. NOT 40. We are doing the COARSE pass here. Detail comes later.

============================================================
EXAMPLES of what a high-level topic looks like
============================================================

GOOD topics (one learning goal each):
  - "Understanding derivatives from single to multivariable"
    (covers single-input intuition AND multi-input generalization —
     these are two evolutions of ONE concept; they belong together at this layer)
  - "Building a scalar autograd engine (the Value class)"
    (covers all the implementation steps — init, add, mul, graph tracking,
     visualization — because these are all PART OF building one thing)
  - "Manual backpropagation through computation graphs"
    (covers the rule, all the example walk-throughs, the chain rule —
     because they are all serving one goal: learning to do backprop by hand)

BAD topics (too fine — these are SECTIONS, not TOPICS):
  - "Backprop through multiplication"  ← this is an example WITHIN a topic
  - "Implementing the add method"      ← this is a step WITHIN building Value
  - "Graph visualization with draw_dot" ← this is a tool WITHIN building Value

============================================================
RULE OF THUMB
============================================================

Ask yourself: "After this segment, what new capability does the student have
that they didn't have 30 minutes ago?"

- If the answer is a NEW capability → topic boundary
- If the answer is "the same capability, more practiced / better understood" → same topic

{author_hint}

============================================================
WORKFLOW
============================================================

1. Read `blocks.json` — read EVERY block, no skipping.
2. Identify the natural high-level structure: where does one learning goal
   end and another begin?
3. Write `high_level_topics.json`:
   {{
     "high_level_topics": [
       {{
         "topic_id": "T1",
         "name": "<topic name>",
         "start_block": "B0001",
         "end_block":   "B0040",
         "what_student_should_learn": "<1-2 sentences on the capability acquired>"
       }},
       ...
     ]
   }}
4. Validate: 5-10 topics. If you have more than 12, you're being too fine —
   merge sub-topics that serve the same learning goal.
5. Briefly report the topic names.
""",
        tools=["Read", "Write", "Glob"],
        model="inherit",
    )

    options = ClaudeAgentOptions(
        system_prompt={"type": "preset", "preset": "claude_code"},
        agents={"high-level-agent": high_level_agent},
        allowed_tools=["Task", "Read", "Write", "Glob"],
        cwd=str(workspace.absolute()),
        max_turns=30,
        permission_mode="bypassPermissions",
    )

    print(f"[stage2-pass1] 识别高层学习目标...")
    async for message in query(
        prompt="Use the high-level-agent to analyze blocks.json and produce high_level_topics.json with 5-10 high-level learning topics.",
        options=options,
    ):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print("[main]", block.text[:200])

    if not output_path.exists():
        raise RuntimeError("Pass 1 没有产出 high_level_topics.json")
    topics = json.loads(output_path.read_text(encoding="utf-8"))
    print(f"\n[stage2-pass1] ✓ 识别了 {len(topics['high_level_topics'])} 个高层主题:")
    for t in topics["high_level_topics"]:
        print(f"  [{t['start_block']} - {t['end_block']}] {t['name']}")
    return output_path


async def run_stage2_fine_grained(video_id: str):
    """Pass 2: 在每个高层主题内部做细切。"""
    workspace = Path("workspace") / video_id
    blocks_path = workspace / "blocks.json"
    topics_path = workspace / "high_level_topics.json"
    output_path = workspace / "structure.json"

    blocks = json.loads(blocks_path.read_text(encoding="utf-8"))
    block_lookup = {b["block_id"]: b for b in blocks}
    block_index = {b["block_id"]: i for i, b in enumerate(blocks)}
    topics = json.loads(topics_path.read_text(encoding="utf-8"))["high_level_topics"]

    fine_agent = AgentDefinition(
        description=(
            "Splits a single high-level topic into fine-grained chapters, "
            "distinguishing CONCEPTUAL EVOLUTION (split) from "
            "EXPLANATORY EXPANSION (don't split)."
        ),
        prompt="""You are analyzing ONE high-level topic from a technical lecture.
You receive a slice of blocks belonging to this topic, plus the topic's
learning goal. Your job: identify the chapters WITHIN this topic.

============================================================
THE KEY DISTINCTION (read this carefully)
============================================================

There are TWO kinds of "moving forward" in a lecture, and they are NOT both
chapter boundaries:

(A) CONCEPTUAL EVOLUTION → IS a chapter boundary
    Definition: the student gains a new ability or new understanding.
    Markers:
      - "Now let's see what happens with multiple inputs..." (single → multi)
      - "Now let's do this automatically..." (manual → auto)
      - "There's a bug here that we need to fix..." (working → broken → fixed)
      - "Let's add a new operation..." (existing system → extended system)

(B) EXPLANATORY EXPANSION → NOT a chapter boundary
    Definition: the instructor is ELABORATING the same concept — adding code,
    visualizations, more examples — but the conceptual goal hasn't changed.
    Markers:
      - "Let me also implement multiplication..." (just another method)
      - "Let me draw this as a graph..." (visualization of the same thing)
      - "Here's a second example of the same rule..." (same rule, more practice)
      - "Let me show the code for what I just described..." (same idea, in code)

============================================================
HEURISTIC
============================================================

For each candidate boundary, ask:
  "If I cut here, would the chapter title above and below describe
   genuinely DIFFERENT things the student now understands?"

If yes → cut.
If both halves would have basically the same title with minor variation → don't cut.

============================================================
GOOD vs BAD examples
============================================================

Topic: "Building a scalar autograd engine (the Value class)"

BAD (over-segmented — these are all (B), explanatory expansion):
  - "Implementing __init__"
  - "Implementing __add__"
  - "Implementing __mul__"
  - "Adding _children tracking"
  - "Drawing the graph with draw_dot"

GOOD (one chapter — they're all building the same thing):
  - "Building the Value class with operator overloading and graph tracking"

----

Topic: "Understanding derivatives from single to multivariable"

GOOD (split — (A) conceptual evolution):
  - "Derivative of a function with one input"
  - "Derivative of a function with multiple inputs"

These ARE separate chapters because the student goes from "I understand
1D derivatives" to "I understand multivariate partial derivatives" — that's
a new capability, not just more practice.

----

Topic: "Manual backpropagation"

BAD (over-segmented — both are (B), the same chain rule applied twice):
  - "Backprop through multiplication"
  - "Backprop through addition"

GOOD (one chapter — same mechanism, two examples):
  - "Manual backprop example #1: simple expression"

GOOD (separate chapter — (A) conceptual evolution, scaling up to a real use case):
  - "Manual backprop example #2: a single neuron"

============================================================
WORKFLOW
============================================================

You will be told:
- Which file to read (a slice of blocks for ONE topic)
- The topic's learning goal
- The output file path

1. Read the blocks for this topic.
2. Identify chapter boundaries using the (A) vs (B) distinction above.
3. Aim for 1-5 chapters per topic. If you produce 6+, double-check you're
   not over-segmenting.
4. Write the chapters JSON to the specified output file.
""",
        tools=["Read", "Write", "Glob"],
        model="inherit",
    )

    all_chapters = []

    for topic in topics:
        topic_id = topic["topic_id"]
        # 切出这个 topic 对应的 blocks slice
        start_i = block_index[topic["start_block"]]
        end_i = block_index[topic["end_block"]]
        topic_blocks = blocks[start_i : end_i + 1]

        slice_path = workspace / f"topic_{topic_id}_blocks.json"
        slice_path.write_text(
            json.dumps(topic_blocks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        result_path = workspace / f"topic_{topic_id}_chapters.json"

        options = ClaudeAgentOptions(
            system_prompt={"type": "preset", "preset": "claude_code"},
            agents={"fine-agent": fine_agent},
            allowed_tools=["Task", "Read", "Write", "Glob"],
            cwd=str(workspace.absolute()),
            max_turns=20,
            permission_mode="bypassPermissions",
        )

        user_prompt = f"""Use the fine-agent to split the following high-level topic into chapters.

Topic: "{topic['name']}"
Learning goal: {topic['what_student_should_learn']}
Block range: {topic['start_block']} – {topic['end_block']} ({len(topic_blocks)} blocks)
Input file: topic_{topic_id}_blocks.json
Output file: topic_{topic_id}_chapters.json

Output JSON schema:
{{
  "chapters": [
    {{
      "title": "<short title>",
      "start_block": "<block_id>",
      "end_block": "<block_id>",
      "summary": "<1-2 sentences>",
      "evolution_type": "<short note: what conceptual evolution justified this split>"
    }}
  ]
}}

Remember: distinguish CONCEPTUAL EVOLUTION from EXPLANATORY EXPANSION.
Aim for 1-5 chapters in this topic.
"""

        print(f"\n[stage2-pass2] 处理 {topic_id}: {topic['name']}...")
        async for message in query(prompt=user_prompt, options=options):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        print(f"  [{topic_id}]", block.text[:150])

        if not result_path.exists():
            print(f"  ⚠ {topic_id} 没有产出,跳过")
            continue

        topic_chapters = json.loads(result_path.read_text(encoding="utf-8"))["chapters"]
        for ch in topic_chapters:
            ch["topic_id"] = topic_id
            ch["topic_name"] = topic["name"]
            all_chapters.append(ch)

    # 编号 + 反查时间戳
    for i, ch in enumerate(all_chapters, 1):
        ch["index"] = i
        sb = block_lookup[ch["start_block"]]
        eb = block_lookup[ch["end_block"]]
        ch["start"] = sb["start"]
        ch["end"] = eb["end"]

    structure = {"chapters": all_chapters}
    output_path.write_text(
        json.dumps(structure, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"\n[stage2] ✓ 最终生成了 {len(all_chapters)} 个章节:")
    current_topic = None
    for ch in all_chapters:
        if ch["topic_id"] != current_topic:
            current_topic = ch["topic_id"]
            print(f"\n  ▸ {ch['topic_name']}")
        print(f"    [{ch['start']} - {ch['end']}] {ch['title']}")
    return output_path



async def main():
    if len(sys.argv) < 3:
        print("Usage: python pipeline.py <youtube_url> <video_id>")
        sys.exit(1)
    youtube_url, video_id = sys.argv[1], sys.argv[2]

    run_stage1(youtube_url, video_id)
    await run_stage2_high_level(video_id)
    await run_stage2_fine_grained(video_id)
    print("\n✓ 端到端跑通 阶段1 + 阶段2")


if __name__ == "__main__":
    asyncio.run(main())