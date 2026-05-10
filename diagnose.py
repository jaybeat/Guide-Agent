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

    # ---------- 2. 代码块统计 ----------
    print("\n【2】代码块统计")
    no_code = []
    for ch in structure["chapters"]:
        idx = ch["index"]
        md_path = chapter_dir / f"ch{idx:02d}.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8")
        code_blocks = len(re.findall(r"```\w*\n", text))
        if code_blocks == 0:
            no_code.append((idx, ch["title"]))
    if no_code:
        print(f"  这些章节没有代码块(可能正常,也可能丢了):")
        for idx, title in no_code:
            print(f"    ch{idx:02d}: {title}")
    else:
        print("  所有章节都有代码块")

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

    # ---------- 5. 章节起始句模式 ----------
    print("\n【5】章节起始句(看是否有模板化问题)")
    for ch in structure["chapters"]:
        idx = ch["index"]
        md_path = chapter_dir / f"ch{idx:02d}.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8")
        # 跳过标题行,取第一段第一句
        lines = [l.strip() for l in text.split("\n") if l.strip() and not l.startswith("#")]
        if lines:
            first_sentence = lines[0][:80]
            print(f"  ch{idx:02d}: {first_sentence}...")


if __name__ == "__main__":
    diagnose(sys.argv[1])