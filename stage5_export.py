"""阶段 5:导出 HTML,带视频跳转。"""

import json
import re
import sys
from pathlib import Path

import markdown  # pip install markdown


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    height: 100%;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", sans-serif;
    color: #2d3436;
    background: #f5f6fa;
  }}

  /* 左右两栏布局 */
  .layout {{
    display: flex;
    height: 100vh;
  }}

  /* 左栏:视频固定不动 */
  .video-pane {{
    width: 42%;
    background: #1e272e;
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 12px;
    border-right: 1px solid #353b48;
  }}
  .video-pane h1 {{
    color: #f5f6fa;
    margin: 0;
    font-size: 18px;
    font-weight: 600;
  }}
  .video-wrap {{
    aspect-ratio: 16 / 9;
    width: 100%;
  }}
  .video-wrap iframe {{
    width: 100%;
    height: 100%;
    border: 0;
    border-radius: 4px;
  }}
  .video-meta {{
    color: #b2bec3;
    font-size: 13px;
    line-height: 1.5;
  }}

  /* 右栏:文章独立滚动 */
  .article-pane {{
    flex: 1;
    overflow-y: auto;
    padding: 40px 60px;
    background: white;
  }}
  .article-pane > * {{ max-width: 720px; }}

  /* 排版 */
  h1 {{
    border-bottom: 2px solid #2d3436;
    padding-bottom: 10px;
    margin-top: 50px;
  }}
  h2 {{
    margin-top: 50px;
    color: #0984e3;
    border-left: 4px solid #0984e3;
    padding-left: 12px;
  }}
  h3 {{ color: #00b894; margin-top: 32px; }}
  p {{ line-height: 1.75; }}
  pre {{
    background: #2d3436;
    color: #dfe6e9;
    padding: 16px 20px;
    border-radius: 6px;
    overflow-x: auto;
    line-height: 1.5;
  }}
  pre code {{ font-family: "Menlo", "Consolas", monospace; font-size: 14px; }}
  :not(pre) > code {{
    background: #f1f2f6;
    padding: 2px 6px;
    border-radius: 3px;
    color: #d63031;
    font-family: "Menlo", "Consolas", monospace;
    font-size: 0.92em;
  }}

  /* 时间戳:点击不滚动文章 */
  sub a.ts-jump {{
    color: #74b9ff;
    text-decoration: none;
    font-size: 0.85em;
    cursor: pointer;
    padding: 1px 6px;
    border-radius: 3px;
    background: #f1f2f6;
  }}
  sub a.ts-jump:hover {{
    background: #74b9ff;
    color: white;
  }}

  /* 移动端兜底:窄屏堆叠 */
  @media (max-width: 900px) {{
    .layout {{ flex-direction: column; height: auto; }}
    .video-pane {{ width: 100%; position: sticky; top: 0; z-index: 100; }}
    .article-pane {{ padding: 24px; }}
  }}
</style>
</head>
<body>

<div class="layout">
  <aside class="video-pane">
    <h1>{title}</h1>
    <div class="video-wrap">
      <iframe id="player"
        src="https://www.youtube.com/embed/{youtube_id}?enablejsapi=1"
        title="YouTube video player"
        frameborder="0"
        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
        allowfullscreen></iframe>
    </div>
    <div class="video-meta">
      Click any timestamp in the article to jump the video here —
      the article keeps its position.
    </div>
  </aside>

  <main class="article-pane">
    {content}
  </main>
</div>

<script>
// 时间戳点击 → 只换视频 src,不滚动文章
document.querySelectorAll('a.ts-jump').forEach(a => {{
  a.addEventListener('click', function(e) {{
    e.preventDefault();
    e.stopPropagation();
    const seconds = parseInt(this.dataset.seconds, 10);
    const player = document.getElementById('player');
    // 用 autoplay=1 让视频立即播放
    player.src = `https://www.youtube.com/embed/{youtube_id}?start=${{seconds}}&autoplay=1`;
    // 关键:不调用 scrollTo,文章栏保持在原位置
  }});
}});
</script>
</body>
</html>
"""
def ts_to_seconds(ts: str) -> int:
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def export_html(video_id: str, youtube_video_id: str, title: str = "Companion Guide"):
    workspace = Path("workspace") / video_id
    chapter_dir = workspace / "chapters"
    structure = json.loads((workspace / "structure.json").read_text(encoding="utf-8"))

    # 拼接所有章节
    parts = []
    current_topic = None
    for ch in structure["chapters"]:
        if ch.get("topic_name") != current_topic:
            current_topic = ch["topic_name"]
            parts.append(f"\n# {current_topic}\n\n")
        md_path = chapter_dir / f"ch{ch['index']:02d}.md"
        if md_path.exists():
            parts.append(md_path.read_text(encoding="utf-8"))
            parts.append("\n\n")
    full_md = "".join(parts)

    # 转 HTML
    html_body = markdown.markdown(full_md, extensions=["fenced_code", "tables"])

    # 把 <sub>[HH:MM:SS]</sub> 转成可点击的链接
    def replace_ts(m):
        ts = m.group(1)
        sec = ts_to_seconds(ts)
        return f'<sub><a href="#" class="ts-jump" data-seconds="{sec}">[{ts}]</a></sub>'

    html_body = re.sub(r"<sub>\[(\d{2}:\d{2}:\d{2})\]</sub>", replace_ts, html_body)

    # 套模板
    final_html = HTML_TEMPLATE.format(
        title=title,
        youtube_id=youtube_video_id,
        content=html_body,
    )

    output_path = workspace / "guide.html"
    output_path.write_text(final_html, encoding="utf-8")
    print(f"✓ 导出到 {output_path}")
    print(f"   双击打开,或在 PowerShell 里跑: start {output_path}")


if __name__ == "__main__":
    # 用法: python stage5_export.py <video_id> <youtube_video_id> [title]
    video_id = sys.argv[1]
    youtube_id = sys.argv[2]  # 比如 micrograd 视频是 "VMj-3S1tku0"
    title = sys.argv[3] if len(sys.argv) > 3 else "Companion Guide"
    export_html(video_id, youtube_id, title)