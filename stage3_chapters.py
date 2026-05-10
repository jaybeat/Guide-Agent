"""阶段 3:把每章 blocks 改写成可读 markdown。
Day 3 上半场:只处理一章,调通 prompt。"""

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


CHAPTER_WRITER_PROMPT = """You are a technical writing specialist. Your job is
to convert a slice of spoken-lecture transcript into a section of a written
educational article.

You will receive:
- The chapter title and summary
- The high-level topic this chapter belongs to (the learning goal)
- A list of transcript blocks for this chapter, each with block_id, timestamp, text

Your output: a markdown file with the rewritten content.

============================================================
WHAT GOOD REWRITING LOOKS LIKE
============================================================

Spoken text and written text serve different purposes. Your job is to
PRESERVE the educational content while CHANGING the form.

REMOVE these spoken-language features:
- Filler words: "um", "uh", "so", "like", "you know", "basically", "kind of"
- Self-corrections: "let me — actually let me first show you..." → just show
- Repetition for emphasis: "this is really, really important" → "this is important"
- Live references that don't translate: "as you can see on the screen", "right here"
- Verbal pacing: "OK", "alright", "now"
- Direct address: "you guys", "we're gonna"

PRESERVE these things at all costs:
- Every code snippet the instructor showed (reconstruct from context if the
  transcript fragments it)
- Every formula or equation
- Every specific numerical example (e.g., "f(3) = 20", "the gradient is 6.0")
- The teaching SEQUENCE: if the instructor first showed a wrong approach
  and then corrected it, KEEP that sequence — don't skip to the right answer.
  The error itself is a teaching moment.
- Concrete intuitions and analogies the instructor used
- The reasoning chain — every "because", "therefore", "so", "which means"
  that carries logical weight (not the verbal-pacing ones)

============================================================
STRUCTURE
============================================================

Output a markdown section with this shape:
<chapter title>
<1-2 paragraph opening that establishes what this section will explain
and why it matters. This is your bridge from the previous chapter.>
<Body: organized into 2-5 short paragraphs OR a sequence of explanation +
code block + explanation. Use code blocks (python ... ) for any
code shown. Use ......
... or $$...$$ for math, in LaTeX.>
<If the instructor walked through a numerical example, present it as a
clear worked example, not as a transcription of speech.>
DO NOT add a final summary paragraph — the next chapter will follow directly.

============================================================
TIMESTAMP CITATIONS
============================================================

Whenever you cover a specific concept or example, append a citation to
the original moment in the video. Format: `<sub>[HH:MM:SS]</sub>` placed
at the end of the relevant sentence or paragraph.

Don't over-cite. Aim for 2–5 citations per chapter — at the major moments,
not every sentence. Use the timestamps from the block where that content
originated.

============================================================
LENGTH GUIDANCE
============================================================

Roughly 150–300 words of written text per minute of source video.
A 5-minute chapter → 750–1500 words.
A 2-minute chapter → 300–600 words.

If you find yourself going much longer, you're probably padding.
If much shorter, you're probably losing content.

============================================================
WORKFLOW
============================================================

1. Use the Read tool to read the input blocks file.
2. Skim ALL blocks first to understand the chapter's arc before writing.
3. Identify any code shown, formulas, numerical examples — list them mentally
   so you don't miss any.
4. Draft the markdown section.
5. Self-check: did you preserve all code? all formulas? all numerical
   examples? Did you remove filler words? Are timestamps cited at major
   moments?
6. Use the Write tool to save the markdown to the specified output path.
7. Briefly report what you wrote.
"""


async def write_one_chapter(video_id: str, chapter_index: int):
    """处理 structure.json 里的第 chapter_index 章。"""
    workspace = Path("workspace") / video_id
    blocks_path = workspace / "blocks.json"
    structure_path = workspace / "structure.json"

    blocks = json.loads(blocks_path.read_text(encoding="utf-8"))
    structure = json.loads(structure_path.read_text(encoding="utf-8"))

    # 找到目标章节
    chapter = next(
        (c for c in structure["chapters"] if c["index"] == chapter_index),
        None,
    )
    if chapter is None:
        raise RuntimeError(f"找不到第 {chapter_index} 章")

    # 切出这章对应的 blocks
    block_index_map = {b["block_id"]: i for i, b in enumerate(blocks)}
    start_i = block_index_map[chapter["start_block"]]
    end_i = block_index_map[chapter["end_block"]]
    chapter_blocks = blocks[start_i : end_i + 1]

    # 写入临时文件供 subagent 读
    chapter_dir = workspace / "chapters"
    chapter_dir.mkdir(exist_ok=True)
    blocks_input_path = chapter_dir / f"ch{chapter_index:02d}_blocks.json"
    blocks_input_path.write_text(
        json.dumps(chapter_blocks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    output_md_path = chapter_dir / f"ch{chapter_index:02d}.md"

    # 定义 chapter-writer subagent
    chapter_writer = AgentDefinition(
        description=(
            "Rewrites a chapter of spoken lecture transcript into "
            "polished written educational markdown. Preserves all code, "
            "formulas, numerical examples, and the teaching sequence."
        ),
        prompt=CHAPTER_WRITER_PROMPT,
        tools=["Read", "Write", "Glob"],
        model="inherit",
    )

    options = ClaudeAgentOptions(
        system_prompt={"type": "preset", "preset": "claude_code"},
        agents={"chapter-writer": chapter_writer},
        allowed_tools=["Task", "Read", "Write", "Glob"],
        cwd=str(workspace.absolute()),
        max_turns=30,
        permission_mode="bypassPermissions",
    )

    # 给 subagent 的任务说明
    user_prompt = f"""Use the chapter-writer agent to rewrite this chapter.

Chapter title: "{chapter['title']}"
Chapter summary: {chapter.get('summary', '(no summary)')}
This chapter is part of the high-level topic: "{chapter['topic_name']}"

Input file: chapters/ch{chapter_index:02d}_blocks.json
  (Contains {len(chapter_blocks)} blocks, from {chapter['start']} to {chapter['end']})
Output file: chapters/ch{chapter_index:02d}.md

Begin by reading the input file. Then write a polished markdown section
following the rewriting guidelines. Save to the output path.
"""

    print(f"[stage3] 处理第 {chapter_index} 章: {chapter['title']}")
    async for message in query(prompt=user_prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print("[main]", block.text[:200])

    if not output_md_path.exists():
        raise RuntimeError(f"chapter-writer 没有产出 {output_md_path}")

    md_content = output_md_path.read_text(encoding="utf-8")
    word_count = len(md_content.split())
    print(f"\n[stage3] ✓ 第 {chapter_index} 章产出: {output_md_path}")
    print(f"         字数 ~{word_count}, 文件 {output_md_path.stat().st_size} 字节")
    return output_md_path

async def write_all_chapters(video_id: str, max_concurrent: int = 5):
    """并行处理所有章节,用 semaphore 限制并发数。"""
    workspace = Path("workspace") / video_id
    structure = json.loads((workspace / "structure.json").read_text(encoding="utf-8"))
    chapters = structure["chapters"]
    chapter_dir = workspace / "chapters"
    chapter_dir.mkdir(exist_ok=True)

    # 用 semaphore 限制同时跑的章节数,避免 API 速率限制
    semaphore = asyncio.Semaphore(max_concurrent)

    async def process_one(ch_index: int):
        async with semaphore:
            output_path = chapter_dir / f"ch{ch_index:02d}.md"
            # 跳过已经处理过的(支持断点续跑)
            if output_path.exists():
                print(f"[skip] 第 {ch_index} 章已存在,跳过")
                return ("skip", ch_index, None)
            try:
                await write_one_chapter(video_id, ch_index)
                return ("ok", ch_index, None)
            except Exception as e:
                print(f"[error] 第 {ch_index} 章失败: {e}")
                return ("error", ch_index, str(e))

    tasks = [process_one(ch["index"]) for ch in chapters]
    results = await asyncio.gather(*tasks)

    # 汇总
    ok = sum(1 for r in results if r[0] == "ok")
    skip = sum(1 for r in results if r[0] == "skip")
    err = [(r[1], r[2]) for r in results if r[0] == "error"]
    print(f"\n[stage3 done] 完成 {ok}, 跳过 {skip}, 失败 {len(err)}")
    for idx, msg in err:
        print(f"  ✗ ch{idx:02d}: {msg}")

# 在 stage3_chapters.py 里加
def assemble_full_doc(video_id: str):
    workspace = Path("workspace") / video_id
    chapter_dir = workspace / "chapters"
    structure = json.loads((workspace / "structure.json").read_text(encoding="utf-8"))

    parts = ["# Micrograd 配套指南\n\n"]
    current_topic = None
    for ch in structure["chapters"]:
        if ch.get("topic_name") != current_topic:
            current_topic = ch["topic_name"]
            parts.append(f"\n# {current_topic}\n\n")
        ch_md = (chapter_dir / f"ch{ch['index']:02d}.md").read_text(encoding="utf-8")
        parts.append(ch_md)
        parts.append("\n\n")

    output_path = workspace / "full_guide.md"
    output_path.write_text("".join(parts), encoding="utf-8")
    print(f"[assemble] ✓ {output_path}")

async def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python stage3_chapters.py <video_id>                  # 处理全部章节")
        print("  python stage3_chapters.py <video_id> <chapter_index>  # 只处理一章")
        sys.exit(1)
    video_id = sys.argv[1]
    if len(sys.argv) >= 3:
        await write_one_chapter(video_id, int(sys.argv[2]))
    else:
        await write_all_chapters(video_id, max_concurrent=3)
        assemble_full_doc(video_id)


if __name__ == "__main__":
    asyncio.run(main())