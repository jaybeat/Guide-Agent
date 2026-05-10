"""Day 4 诊断:用确定性规则给 Day 3 的产物画像。"""

import json
import re
from collections import Counter
from pathlib import Path
import sys


def diagnose(video_id: str):
    workspace = Path("workspace") / video_id
    chapter_dir = workspace / "chapters"
    structure = json.loads((workspace / "structure.json").read_text(encoding="utf-8"))

    print(f"\n{'='*60}\n  诊断报告:{video_id}\n{'='*60}\n")

    # ---------- 1. 每章长度分布 ----------
    print("【1】每章字数 + 视频时长 + 比例")
    print(f"{'idx':>4} {'words':>6} {'sec':>5} {'w/min':>7}  title")

    def to_sec(ts):
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + int(s)

    word_counts = []
    for ch in structure["chapters"]:
        idx = ch["index"]
        md_path = chapter_dir / f"ch{idx:02d}.md"
        if not md_path.exists():
            print(f"  ✗ ch{idx:02d} 文件缺失")
            continue
        text = md_path.read_text(encoding="utf-8")
        words = len(text.split())
        word_counts.append(words)
        sec = to_sec(ch["end"]) - to_sec(ch["start"])
        wpm = words / (sec / 60) if sec > 0 else 0
        flag = "" if 100 < wpm < 400 else "⚠"
        print(f"  {idx:>3}  {words:>6}  {sec:>4}s  {wpm:>5.0f}  {flag} {ch['title']}")

    if word_counts:
        print(f"\n  汇总: 总 {sum(word_counts)} 字, 平均 {sum(word_counts)//len(word_counts)} 字/章")
        print(f"        最短 {min(word_counts)} 字, 最长 {max(word_counts)} 字")

    # ---------- 2. 内容形态统计(代码块 + 数学块 + inline code) ----------
    print("\n【2】内容形态统计")
    no_content_marker = []
    for ch in structure["chapters"]:
        idx = ch["index"]
        md_path = chapter_dir / f"ch{idx:02d}.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8")
        code_blocks = len(re.findall(r"```\w*\n", text))
        math_blocks = len(re.findall(r"\$\$.+?\$\$", text, re.DOTALL))
        inline_code = len(re.findall(r"`[^`\n]+`", text))
        inline_math = len(re.findall(r"(?<!\$)\$[^$\n]+\$(?!\$)", text))
        has_any = code_blocks + math_blocks + inline_code + inline_math
        if has_any == 0:
            no_content_marker.append((idx, ch["title"]))
        else:
            # 用图标显示内容形态
            marks = []
            if code_blocks: marks.append(f"```×{code_blocks}")
            if math_blocks: marks.append(f"$$×{math_blocks}")
            if inline_code: marks.append(f"`×{inline_code}")
            if inline_math: marks.append(f"$×{inline_math}")
            # 不打印每章,太长;只打印问题章节

    if no_content_marker:
        print("  ⚠ 这些章节既没有代码也没有数学,可能是纯散文(检查是否合理):")
        for idx, title in no_content_marker:
            print(f"    ch{idx:02d}: {title}")
    else:
        print("  全部章节都有至少一种技术内容标记")

    # ---------- 3. 时间戳引用统计 ----------
    print("\n【3】时间戳引用统计 (<sub>[HH:MM:SS]</sub>)")
    citation_pattern = re.compile(r"<sub>\[\d{2}:\d{2}:\d{2}\]</sub>")
    cit_counts = []
    for ch in structure["chapters"]:
        idx = ch["index"]
        md_path = chapter_dir / f"ch{idx:02d}.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8")
        cits = len(citation_pattern.findall(text))
        cit_counts.append((idx, cits, ch["title"]))
    print(f"  目标: 每章 2-5 个")
    bad_cits = [t for t in cit_counts if t[1] < 1 or t[1] > 8]
    if bad_cits:
        for idx, cnt, title in bad_cits:
            flag = "太少" if cnt < 1 else "太多"
            print(f"    ⚠ ch{idx:02d}: {cnt} 个({flag}) — {title}")
    else:
        print("  全部章节引用数在合理范围")

    # ---------- 4. 术语一致性扫描 ----------
    print("\n【4】术语一致性扫描")
    term_pairs = [
        # (变体 A, 变体 B, 它们指的是同一个概念)
        (r"\bbackprop\b", r"\bbackpropagation\b", "backprop / backpropagation"),
        (r"\bback prop\b", r"\bbackpropagation\b", "back prop / backpropagation"),
        (r"梯度", r"gradient", "梯度 / gradient (中英混用)"),
        (r"反向传播", r"backpropagation", "反向传播 / backpropagation"),
        (r"\bgrad\b", r"\bgradient\b", "grad / gradient (短形式)"),
        (r"\bnn\b", r"\bneural network\b", "nn / neural network"),
        (r"\bMLP\b", r"\bmulti-layer perceptron\b", "MLP / multi-layer perceptron"),
    ]
    for pat_a, pat_b, label in term_pairs:
        cnt_a = sum(
            len(re.findall(pat_a, (chapter_dir / f"ch{ch['index']:02d}.md").read_text(encoding="utf-8")))
            for ch in structure["chapters"]
            if (chapter_dir / f"ch{ch['index']:02d}.md").exists()
        )
        cnt_b = sum(
            len(re.findall(pat_b, (chapter_dir / f"ch{ch['index']:02d}.md").read_text(encoding="utf-8")))
            for ch in structure["chapters"]
            if (chapter_dir / f"ch{ch['index']:02d}.md").exists()
        )
        if cnt_a > 0 and cnt_b > 0:
            print(f"  ⚠ {label}: A={cnt_a}, B={cnt_b} (混用)")

# ---------- 5. 章节起始句 + 检测缺标题问题 ----------
    print("\n【5】章节起始句")
    missing_heading = []
    for ch in structure["chapters"]:
        idx = ch["index"]
        md_path = chapter_dir / f"ch{idx:02d}.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8")
        first_line = text.strip().split("\n", 1)[0].strip()

        # 检测:第一行是不是 markdown 标题(以 # 开头)?
        if not first_line.startswith("#"):
            # 不是标题,但内容像标题(短、和章节 title 高度重合)
            if len(first_line) < 80 and ch["title"].lower() in first_line.lower():
                missing_heading.append((idx, ch["title"]))

        # 取真正的开篇句
        body_lines = [l.strip() for l in text.split("\n")
                    if l.strip() and not l.strip().startswith("#")]
        first_para = body_lines[0][:80] if body_lines else "(empty)"
        print(f"  ch{idx:02d}: {first_para}...")

    if missing_heading:
        print("\n  ⚠ 这些章节缺少 ## 标题前缀(标题文字裸奔在正文前):")
        for idx, title in missing_heading:
            print(f"    ch{idx:02d}: {title}")


if __name__ == "__main__":
    diagnose(sys.argv[1])