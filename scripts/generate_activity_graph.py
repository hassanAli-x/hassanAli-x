#!/usr/bin/env python3
"""Generate a portfolio-themed GitHub Contribution Activity Graph SVG."""

from __future__ import annotations

import argparse
import datetime as dt
import math
import re
import urllib.request
from pathlib import Path


def fetch_contributions_html(username: str) -> str:
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; ActivityGraphBot/1.0)",
            "Accept": "text/html",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_contributions(html: str) -> list[tuple[str, int]]:
    id_to_date: dict[str, str] = {}
    for m in re.finditer(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="([^"]+)"', html):
        id_to_date[m.group(2)] = m.group(1)

    if not id_to_date:
        for m in re.finditer(r'id="([^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"', html):
            id_to_date[m.group(1)] = m.group(2)

    date_counts: dict[str, int] = {date: 0 for date in id_to_date.values()}
    for m in re.finditer(r'for="([^"]+)"[^>]*>([^<]+)<', html):
        tid, text = m.group(1), m.group(2).strip()
        if tid in id_to_date:
            num = re.match(r"(\d+)\s+contribution", text)
            date_counts[id_to_date[tid]] = int(num.group(1)) if num else 0

    return sorted(date_counts.items())


def format_short_date(iso_date: str) -> str:
    d = dt.date.fromisoformat(iso_date)
    return d.strftime("%b %-d") if hasattr(d, "strftime") else iso_date[5:]


def build_smooth_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return ""
    if len(points) == 1:
        x, y = points[0]
        return f"M {x:.2f} {y:.2f}"

    cmds = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    for i in range(len(points) - 1):
        p0 = points[max(i - 1, 0)]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[min(i + 2, len(points) - 1)]

        # Catmull-Rom to cubic Bezier, clamped so valleys never dip below baseline
        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = p1[1] + (p2[1] - p0[1]) / 6.0
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = p2[1] - (p3[1] - p1[1]) / 6.0

        min_y = min(p1[1], p2[1])
        max_y = max(p1[1], p2[1])
        c1y = max(min_y, min(max_y, c1y))
        c2y = max(min_y, min(max_y, c2y))

        cmds.append(f"C {c1x:.2f} {c1y:.2f}, {c2x:.2f} {c2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}")
    return " ".join(cmds)


def render_svg(username: str, all_days: list[tuple[str, int]], window_days: int = 31) -> str:
    if not all_days:
        raise ValueError("No contribution data found to render.")

    recent = all_days[-window_days:]
    total_year = sum(c for _, c in all_days)
    total_recent = sum(c for _, c in recent)
    peak_recent = max(c for _, c in recent)

    # Chart geometry
    width, height = 1200, 330
    left, right = 74.0, 1158.0
    top, bottom = 104.0, 266.0
    chart_w = right - left
    chart_h = bottom - top

    # Nice Y-axis maximum
    raw_max = max(peak_recent, 4)
    step = max(1, math.ceil(raw_max / 4))
    y_max = step * 4

    n = len(recent)
    points: list[tuple[float, float]] = []
    for idx, (_, count) in enumerate(recent):
        x = left + (idx / max(n - 1, 1)) * chart_w
        y = bottom - (count / y_max) * chart_h
        points.append((x, y))

    line_path = build_smooth_path(points)
    area_path = f"{line_path} L {points[-1][0]:.2f} {bottom:.2f} L {points[0][0]:.2f} {bottom:.2f} Z"

    # Horizontal gridlines & Y ticks
    grid_lines = []
    for i in range(5):
        val = i * step
        y = bottom - (val / y_max) * chart_h
        opacity = "0.34" if i == 0 else "0.16"
        dash = "" if i == 0 else ' stroke-dasharray="4,5"'
        grid_lines.append(
            f'  <line x1="{left:.1f}" y1="{y:.1f}" x2="{right:.1f}" y2="{y:.1f}" '
            f'stroke="#F7B37C" stroke-opacity="{opacity}" stroke-width="1"{dash}/>'
        )
        grid_lines.append(
            f'  <text x="{left - 14:.1f}" y="{y + 4:.1f}" text-anchor="end" class="sans" '
            f'font-size="11.5" font-weight="600" fill="#F7B37C" fill-opacity="0.78">{val}</text>'
        )

    # X-axis labels every 5 days + last day
    x_labels = []
    tick_indices = list(range(0, n, 5))
    if (n - 1) not in tick_indices:
        if tick_indices and (n - 1 - tick_indices[-1]) < 3:
            tick_indices[-1] = n - 1
        else:
            tick_indices.append(n - 1)

    for idx in tick_indices:
        iso_date, _ = recent[idx]
        x = points[idx][0]
        label = format_short_date(iso_date)
        x_labels.append(
            f'  <line x1="{x:.1f}" y1="{bottom:.1f}" x2="{x:.1f}" y2="{bottom + 5:.1f}" '
            f'stroke="#F7B37C" stroke-opacity="0.4" stroke-width="1"/>'
        )
        x_labels.append(
            f'  <text x="{x:.1f}" y="{bottom + 21:.1f}" text-anchor="middle" class="sans" '
            f'font-size="11.5" font-weight="600" fill="#FFF0E6" fill-opacity="0.8">{label}</text>'
        )

    # Data point markers (highlight active days & peak labels)
    dots = []
    for idx, (_, count) in enumerate(recent):
        x, y = points[idx]
        if count > 0:
            dots.append(f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="8" fill="#1AD4FF" fill-opacity="0.18"/>')
            dots.append(
                f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="4.5" fill="#F7B37C" stroke="#23080B" stroke-width="1.6"/>'
            )
            dots.append(
                f'  <text x="{x:.2f}" y="{y - 11:.2f}" text-anchor="middle" class="sans" '
                f'font-size="11.5" font-weight="800" fill="#FFFFFF">{count}</text>'
            )
        else:
            dots.append(f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="2.2" fill="#1AD4FF" fill-opacity="0.45"/>')

    latest_date = recent[-1][0]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{username} Contribution Activity Graph">
  <defs>
    <linearGradient id="cbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#5C141C"/>
      <stop offset="55%" stop-color="#4B1015"/>
      <stop offset="100%" stop-color="#360A0E"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#1AD4FF" stop-opacity="0.34"/>
      <stop offset="65%" stop-color="#F7B37C" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#4B1015" stop-opacity="0.02"/>
    </linearGradient>
    <style>
      .serif {{ font-family: Georgia, 'Times New Roman', serif; }}
      .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; }}
    </style>
  </defs>

  <!-- Outer #4B1015 Red Card -->
  <rect x="2" y="2" width="{width - 4}" height="{height - 4}" rx="16" fill="url(#cbg)" stroke="#F7B37C" stroke-opacity="0.52" stroke-width="1.5"/>

  <!-- Top Header Strip -->
  <rect x="2" y="2" width="{width - 4}" height="74" rx="16" fill="#360A0E" fill-opacity="0.62"/>
  <rect x="2" y="60" width="{width - 4}" height="16" fill="#360A0E" fill-opacity="0.62"/>
  <line x1="2" y1="76" x2="{width - 2}" y2="76" stroke="#F7B37C" stroke-opacity="0.28" stroke-width="1"/>

  <text x="32" y="30" class="sans" font-size="11" font-weight="700" fill="#F7B37C" letter-spacing="2">CONTRIBUTION ACTIVITY · LAST {window_days} DAYS</text>
  <text x="32" y="59" class="serif" font-size="25" font-weight="800" fill="#FFFFFF">Commit Velocity<tspan fill="#1AD4FF">.</tspan></text>

  <!-- Right Live Summary Pills -->
  <rect x="752" y="22" width="136" height="34" rx="17" fill="#2A070B" stroke="#1AD4FF" stroke-opacity="0.55"/>
  <text x="820" y="43.5" text-anchor="middle" class="sans" font-size="12" font-weight="700" fill="#1AD4FF">30d: {total_recent} commits</text>

  <rect x="898" y="22" width="116" height="34" rx="17" fill="#2A070B" stroke="#F7B37C" stroke-opacity="0.5"/>
  <text x="956" y="43.5" text-anchor="middle" class="sans" font-size="12" font-weight="700" fill="#F7B37C">Peak: {peak_recent}/day</text>

  <rect x="1024" y="22" width="144" height="34" rx="17" fill="#F7B37C"/>
  <text x="1096" y="43.5" text-anchor="middle" class="sans" font-size="12" font-weight="800" fill="#4B1015">12m: {total_year} total</text>

  <!-- Chart Grid & Axes -->
{chr(10).join(grid_lines)}
{chr(10).join(x_labels)}

  <!-- Area Fill & Cyan Curve -->
  <path d="{area_path}" fill="url(#areaGrad)"/>
  <path d="{line_path}" fill="none" stroke="#1AD4FF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>

  <!-- Data Points -->
{chr(10).join(dots)}

  <!-- Subtle Footer Caption -->
  <text x="32" y="314" class="sans" font-size="11" font-weight="600" fill="#FFF0E6" fill-opacity="0.62">@{username} · Live GitHub Contributions</text>
  <text x="1168" y="314" text-anchor="end" class="sans" font-size="11" font-weight="600" fill="#F7B37C" fill-opacity="0.78">Updated {latest_date}</text>
</svg>
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", default="hassanAli-x")
    parser.add_argument("--input", help="Optional path to pre-fetched contributions HTML")
    parser.add_argument("--output", default="assets/activity-graph.svg")
    args = parser.parse_args()

    html = Path(args.input).read_text(encoding="utf-8") if args.input else fetch_contributions_html(args.username)
    all_days = parse_contributions(html)
    svg = render_svg(args.username, all_days)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Wrote {out_path} ({len(all_days)} days parsed, 31d total={sum(c for _, c in all_days[-31:])})")


if __name__ == "__main__":
    main()
