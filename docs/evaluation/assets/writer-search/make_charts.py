#!/usr/bin/env python3
"""Generate slide-sized SVGs and, when rsvg-convert is available, 300 dpi PNGs."""

from html import escape
from pathlib import Path
import shutil
import struct
import subprocess
import zlib


# b-report.md, "합본 회차 보정 정답표": test, primary, all, @8.
GOLDV2 = {"Hit@8": (0.696, 0.760), "MRR@8": (0.514, 0.544), "원고 Recall@8": (0.396, 0.396)}
# b-report.md, "개발 선택과 구성별 결과": 보정 전 test, 인물 카드 제외.
METHODS = [
    ("현재 경로", 0.640, 0.474),
    ("GBrain 유사", 0.704, 0.472),
    ("원고 보존 + GBrain", 0.708, 0.502),
    ("LLM 재순위", 0.772, 0.604),
]
# novelbrain-hp-search.md, "작가 · 엄격 독립 정답 · 전체": 보정 전 test,
# 인물 카드 포함. 다른 패널과 직접 비교하지 않는다.
OLD_GRAPH = [("현재 경로", 0.648, 0.476), ("Graph PPR", 0.824, 0.791)]
K_VALUES = {
    "현재 Hit": (0.612, 0.648, 0.664), "Graph Hit": (0.820, 0.824, 0.824),
    "현재 MRR": (0.471, 0.476, 0.478), "Graph MRR": (0.790, 0.791, 0.791),
}
# b-report.md "시험 집합 짝 비교" / "합본 회차 보정 정답표";
# 정밀 구간과 p값은 novelbrain-hp-search.md "작가 검색의 GBrain 방식 추가 평가".
PAIRS = [
    ("보정 전", 35, 10, 205, 0.0286, 0.0106, 0.0476, "0.000247"),
    ("goldv2", 37, 11, 202, 0.0295, 0.0113, 0.0488, "0.000222"),
]
# b-report.md "개발 선택과 구성별 결과": GBrain 유사 test MRR=0.472,
# 제외 시 벡터=0.000, 나머지=0.472. 개선안이 아닌 GBrain 유사의 ablation.
ABLATION = [("벡터", -0.472), ("키워드", 0), ("제목", 0), ("코사인 재점수", 0), ("중복 제거", 0), ("그래프 신호", 0)]

OUT = Path(__file__).resolve().parent
INK, MUTED, TEAL, BLUE, PURPLE, ORANGE = "#17243a", "#59677a", "#008981", "#6684a2", "#7664b8", "#d66a4c"
PAPER, PANEL, GRID = "#f7f9fb", "#ffffff", "#dfe7ef"


def text(x, y, value, size=24, color=INK, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>'


def rect(x, y, width, height, fill, radius=0):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}"/>'


def line(x1, y1, x2, y2, color=GRID, width=2):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"/>'


def circle(x, y, radius, fill):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}"/>'


def chart(title, subtitle):
    return [rect(0, 0, 1600, 900, PAPER), text(75, 80, title, 42, weight=700), text(75, 125, subtitle, 22, MUTED)]


def save(name, parts):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="16in" height="9in" viewBox="0 0 1600 900">'
           '<style>text { font-family: AppleGothic, sans-serif; }</style>' + "".join(parts) + "</svg>")
    (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
    if shutil.which("rsvg-convert"):
        png = OUT / f"{name}.png"
        subprocess.run(["rsvg-convert", "--dpi-x", "300", "--dpi-y", "300", "-o", str(png)], input=svg.encode(), check=True)
        # librsvg renders at 300 dpi but omits the PNG physical-resolution field.
        data = png.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
        physical = b"pHYs" + struct.pack(">IIB", 11811, 11811, 1)
        png.write_bytes(data[:33] + struct.pack(">I", 9) + physical + struct.pack(">I", zlib.crc32(physical)) + data[33:])


p = chart("핵심 지표: 더 자주 찾고, 원고는 지켰습니다", "시험 250문항 · goldv2 엄격 독립 정답 · 인물 통합 카드는 정답에서 제외")
p += [rect(70, 160, 1460, 580, PANEL, 18), rect(95, 785, 18, 18, BLUE), text(125, 801, "현재 경로", 21),
      rect(285, 785, 18, 18, TEAL), text(315, 801, "원고 보존 + GBrain 유사", 21),
      text(75, 856, "원고 Recall은 원고 정답이 있는 235문항만 계산 · 출처: B 보고서 / goldv2", 19, MUTED)]
for i, (label, (old, new)) in enumerate(GOLDV2.items()):
    y = 250 + i * 155
    p += [text(110, y + 32, label, 29, weight=700), rect(420, y, old * 1000, 40, BLUE, 5),
          rect(420, y + 54, new * 1000, 40, TEAL, 5), text(435 + old * 1000, y + 30, f"{old:.3f}", 25, BLUE, 700),
          text(435 + new * 1000, y + 84, f"{new:.3f}", 25, TEAL, 700)]
save("01-core-metrics", p)

p = chart("대안 비교: 같은 정답 기준끼리만 비교", "시험 250문항 · 보정 전 @8 · 그래프 평가는 정답 기준이 달라 별도 패널")
p += [rect(55, 155, 940, 590, PANEL, 18), rect(1015, 155, 530, 590, PANEL, 18),
      text(85, 207, "인물 통합 카드 제외", 27, weight=700), text(1045, 207, "인물 통합 카드 포함", 27, weight=700),
      text(1045, 245, "다른 정답 기준 · 직접 비교 불가", 18, ORANGE),
      rect(85, 785, 18, 18, TEAL), text(112, 801, "Hit@8", 21), rect(240, 785, 18, 18, PURPLE), text(268, 801, "MRR@8", 21),
      text(75, 856, "GBrain 유사와 LLM은 대체 실험 · 출처: B 보고서 / 이전 500문항 보고서", 19, MUTED)]
for i, (label, hit, mrr) in enumerate(METHODS):
    y = 255 + i * 112
    p += [text(86, y + 31, label, 22, weight=700), rect(370, y, hit * 510, 27, TEAL, 4),
          rect(370, y + 36, mrr * 510, 27, PURPLE, 4), text(380 + hit * 510, y + 22, f"{hit:.3f}", 20, TEAL),
          text(380 + mrr * 510, y + 58, f"{mrr:.3f}", 20, PURPLE)]
for i, (label, hit, mrr) in enumerate(OLD_GRAPH):
    y = 310 + i * 170
    p += [text(1045, y, label, 23, weight=700), rect(1045, y + 20, hit * 365, 27, TEAL, 4),
          rect(1045, y + 57, mrr * 365, 27, PURPLE, 4), text(1055 + hit * 365, y + 42, f"{hit:.3f}", 19, TEAL),
          text(1055 + mrr * 365, y + 79, f"{mrr:.3f}", 19, PURPLE)]
save("02-methods", p)

p = chart("같은 문항을 비교하면 개선 쪽 승리가 많습니다", "MRR@8 짝 비교 · 동률 제외한 양측 정확 부호 검정 · 시험 250문항")
p += [rect(70, 160, 1460, 570, PANEL, 18), text(110, 215, "문항별 승 / 패", 26, weight=700),
      text(850, 215, "MRR 차이와 사건 묶음 95% 구간", 26, weight=700),
      text(75, 856, "같은 사건의 문항이 있어 p값의 독립성 가정에는 주의 · 출처: B 보고서 / 이전 500문항 보고서", 19, MUTED)]
for i, (label, wins, losses, ties, delta, lo, hi, probability) in enumerate(PAIRS):
    y = 280 + i * 185
    p += [text(110, y, label, 26, weight=700), rect(110, y + 25, wins * 14, 45, TEAL, 5),
          rect(110 + wins * 14, y + 25, losses * 14, 45, ORANGE, 5),
          text(115, y + 58, f"{wins}승", 22, "#ffffff", 700),
          text(115 + wins * 14, y + 58, f"{losses}패", 21, "#ffffff", 700),
          text(110, y + 108, f"동률 {ties}문항 · p={probability}", 20, MUTED)]
    origin, scale = 875, 9800
    p += [line(origin, y + 50, origin + 590, y + 50, GRID, 3),
          line(origin + lo * scale, y + 50, origin + hi * scale, y + 50, PURPLE, 7),
          circle(origin + delta * scale, y + 50, 10, PURPLE),
          text(origin + delta * scale, y + 20, f"+{delta:.4f}", 21, PURPLE, 700, "middle"),
          text(origin, y + 100, f"95% [{lo:.4f}, {hi:.4f}]", 19, MUTED)]
p += [text(875, 690, "0", 18, MUTED), text(1430, 690, "+0.06", 18, MUTED)]
save("03-paired-comparison", p)

p = chart("구성 요소를 빼 보면: 벡터가 핵심", "보정 전 시험 · GBrain 유사 기본 MRR@8 = 0.472 · 제거 후 MRR 변화")
p += [rect(70, 160, 1460, 570, PANEL, 18), line(1220, 210, 1220, 675, MUTED, 2),
      text(1220, 205, "변화 없음", 18, MUTED, anchor="middle"),
      text(75, 805, "이 데이터에서는 엄격 AND와 제목 후보가 비어 있어, 0 변화가 모든 환경에서 무효라는 뜻은 아닙니다.", 20, MUTED),
      text(75, 856, "출처: B 보고서 / 구성별 결과 · 개선안이 아닌 GBrain 유사 구성의 제거 실험", 19, MUTED)]
for i, (label, delta) in enumerate(ABLATION):
    y = 245 + i * 71
    p += [text(120, y + 24, label, 25, weight=700), line(370, y + 20, 1220, y + 20),
          rect(1220 + delta * 1550, y, -delta * 1550, 40, ORANGE, 5) if delta else circle(1220, y + 20, 6, BLUE),
          text(1260, y + 27, f"{delta:+.3f}", 24, ORANGE if delta else BLUE, 700)]
save("04-ablation", p)

p = chart("이전 평가의 K별 추이", "보정 전 · 인물 카드 포함 · 현재 경로와 Graph PPR만 비교 (개선안의 K=5·10 자료 없음)")
p += [rect(70, 160, 1460, 580, PANEL, 18), rect(95, 785, 18, 18, BLUE), text(123, 801, "현재 경로", 21),
      rect(285, 785, 18, 18, TEAL), text(313, 801, "Graph PPR", 21),
      text(75, 856, "출처: 이전 500문항 보고서 / 작가 엄격 독립 정답 전체 · 시험 250문항", 19, MUTED)]
for panel, metric in enumerate(("Hit", "MRR")):
    left = 130 + panel * 730
    p += [text(left, 225, metric + "@K", 27, weight=700)]
    for level in (0.4, 0.6, 0.8, 1.0):
        yy = 650 - (level - 0.4) * 600
        p += [line(left + 45, yy, left + 585, yy), text(left + 28, yy + 7, f"{level:.1f}", 17, MUTED, anchor="end")]
    for label, color in (("현재", BLUE), ("Graph", TEAL)):
        values = K_VALUES[f"{label} {metric}"]
        points = [(left + 100 + i * 210, 650 - (v - 0.4) * 600) for i, v in enumerate(values)]
        for first, second in zip(points, points[1:]):
            p.append(line(*first, *second, color, 5))
        for (x, y), value in zip(points, values):
            p += [circle(x, y, 8, color), text(x, y - 17, f"{value:.3f}", 20, color, 700, "middle")]
    for i, k in enumerate((5, 8, 10)):
        p.append(text(left + 100 + i * 210, 690, f"@{k}", 20, MUTED, anchor="middle"))
save("05-k-curves", p)

p = chart("검색 흐름: 기존 원고 위치를 보호하고 나머지를 개선", "운영 코드가 아닌 평가에서 재현한 경로 · 질문의 사건 회차까지 검색")
p += [rect(70, 160, 1460, 250, PANEL, 18), rect(70, 455, 1460, 275, PANEL, 18),
      text(105, 215, "현재 경로", 28, weight=700), text(105, 510, "개선 평가 경로", 28, weight=700)]

def box(x, y, width, title, detail, fill):
    return [rect(x, y, width, 100, fill, 12), text(x + 22, y + 38, title, 22, "#ffffff", 700),
            text(x + 22, y + 75, detail, 19, "#ffffff")]

p += box(110, 250, 320, "원고 E5 검색", "원고 발췌 후보", BLUE)
p += box(470, 250, 320, "카드·관계 BM25", "키워드 후보", BLUE)
p += box(880, 250, 290, "순위 융합", "기존 RRF", PURPLE)
p += box(1220, 250, 260, "상위 8개", "원고 + 설정", TEAL)
p += [line(270, 350, 270, 375, MUTED), line(630, 350, 630, 375, MUTED),
      line(270, 375, 845, 375, MUTED), line(845, 375, 845, 305, MUTED),
      text(845, 310, "→", 38, MUTED), text(1175, 310, "→", 38, MUTED)]
p += box(110, 550, 320, "현재 상위 8개", "원고 위치 그대로 고정", BLUE)
p += box(535, 550, 400, "카드·관계 E5 의미 순위", "GBrain 유사 후보에서 선택", PURPLE)
p += box(1040, 550, 440, "남은 슬롯 채우기", "원고 위치는 바꾸지 않음", TEAL)
p += [text(455, 610, "→", 38, MUTED), text(970, 610, "→", 38, MUTED),
      text(75, 805, "정확한 표현: 기존 상위 8개 안의 원고를 각 원래 자리에 유지합니다.", 20, MUTED),
      text(75, 856, "출처: B 보고서 / 개발 선택과 구현 대응", 19, MUTED)]
save("06-search-flow", p)
