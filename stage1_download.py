"""阶段 1：下载视频的字幕。
不下载视频本身——视频太大，前期我们只用字幕。
关键帧抽取等下次需要时再做。"""

import json
import subprocess
import sys
from pathlib import Path

import webvtt


def download_subtitle(youtube_url: str, video_id: str) -> Path:
    """用 yt-dlp 下载 YouTube 字幕（优先人工字幕，没有就用自动字幕）。
    返回 VTT 文件路径。"""
    workspace = Path("workspace") / video_id / "raw"
    workspace.mkdir(parents=True, exist_ok=True)

    # yt-dlp 命令解释:
    #   --skip-download:   不下载视频本体
    #   --write-subs:      下载人工字幕
    #   --write-auto-subs: 兜底,下载自动生成字幕
    #   --sub-langs en:    只要英文(Karpathy 的视频是英文)
    #   --sub-format vtt:  输出 VTT 格式
    #   -o:                输出文件名模板
    cmd = [
        "yt-dlp",
        "--skip-download",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs", "en",
        "--sub-format", "vtt",
        "-o", str(workspace / "%(id)s.%(ext)s"),
        youtube_url,
    ]
    print(f"[stage1] running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)

    # yt-dlp 会生成形如 xxx.en.vtt 的文件,找出来
    vtt_files = list(workspace.glob("*.vtt"))
    if not vtt_files:
        raise RuntimeError("没有找到字幕文件——这个视频可能没有英文字幕")
    return vtt_files[0]

def fetch_youtube_chapters(youtube_url: str, video_id: str) -> Path | None:
    """尝试从 YouTube 拿作者标的章节。拿不到返回 None,不报错。"""
    workspace = Path("workspace") / video_id
    info_path = workspace / "video_info.json"

    cmd = [
        "yt-dlp",
        "--skip-download",
        "--write-info-json",
        "--no-write-subs",
        "-o", str(workspace / "%(id)s.%(ext)s"),
        youtube_url,
    ]
    print(f"[stage1] fetching video info for chapters...")
    subprocess.run(cmd, check=True)

    # yt-dlp 写出 xxx.info.json
    info_files = list(workspace.glob("*.info.json"))
    if not info_files:
        return None

    info = json.loads(info_files[0].read_text(encoding="utf-8"))
    chapters = info.get("chapters")  # 可能是 None 或 []
    if not chapters:
        print("[stage1] 这个视频没有作者标的章节,会让 LLM 全部自己切")
        return None

    # 规整成简单格式
    simplified = [
        {
            "title": ch.get("title", ""),
            "start_seconds": ch.get("start_time", 0),
            "end_seconds": ch.get("end_time", 0),
        }
        for ch in chapters
    ]
    out_path = workspace / "author_chapters.json"
    out_path.write_text(
        json.dumps(simplified, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[stage1] ✓ 拿到作者标的 {len(simplified)} 个章节 → {out_path}")
    return out_path

def parse_vtt_to_json(vtt_path: Path) -> Path:
    """把 VTT 字幕解析成 [{start, end, text}] 列表,存成 JSON。
    后续 LLM 看这个 JSON 比看 VTT 原文方便。"""
    segments = []
    for caption in webvtt.read(str(vtt_path)):
        segments.append({
            "start": caption.start,    # 形如 "00:01:23.456"
            "end": caption.end,
            "text": caption.text.strip().replace("\n", " "),
        })

    out_path = vtt_path.parent.parent / "subtitle.json"
    out_path.write_text(
        json.dumps(segments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[stage1] parsed {len(segments)} segments → {out_path}")
    return out_path

def make_blocks(subtitle_json_path: Path, window_seconds: int = 30) -> Path:
    """把细碎的字幕条目合并成 30 秒一个块,降低 LLM 处理压力,
    并给每块一个稳定 ID。"""
    segments = json.loads(subtitle_json_path.read_text(encoding="utf-8"))

    def to_seconds(ts: str) -> float:
        # "00:01:23.456" -> 83.456
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    def to_timestamp(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    blocks = []
    current_text = []
    current_start = None
    block_idx = 1

    for seg in segments:
        seg_start = to_seconds(seg["start"])
        if current_start is None:
            current_start = seg_start

        # 当前块的时长够 window_seconds 了,封一个块
        if seg_start - current_start >= window_seconds and current_text:
            blocks.append({
                "block_id": f"B{block_idx:04d}",
                "start": to_timestamp(current_start),
                "end": to_timestamp(seg_start),
                "text": " ".join(current_text),
            })
            block_idx += 1
            current_text = []
            current_start = seg_start

        current_text.append(seg["text"])

    # 收尾最后一个块
    if current_text:
        blocks.append({
            "block_id": f"B{block_idx:04d}",
            "start": to_timestamp(current_start),
            "end": to_timestamp(to_seconds(segments[-1]["end"])),
            "text": " ".join(current_text),
        })

    out_path = subtitle_json_path.parent / "blocks.json"
    out_path.write_text(
        json.dumps(blocks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[stage1] {len(segments)} segments -> {len(blocks)} blocks -> {out_path}")
    return out_path

def run_stage1(youtube_url: str, video_id: str) -> Path:
    vtt_path = download_subtitle(youtube_url, video_id)
    json_path = parse_vtt_to_json(vtt_path)
    blocks_path = make_blocks(json_path, window_seconds=30)  # ← 新加
    fetch_youtube_chapters(youtube_url, video_id)  # 失败也不影响
    return json_path



if __name__ == "__main__":
    # 单独测试这个脚本时用
    if len(sys.argv) < 3:
        print("Usage: python stage1_download.py <youtube_url> <video_id>")
        sys.exit(1)
    run_stage1(sys.argv[1], sys.argv[2])