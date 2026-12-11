"""Build docs/benchmarks/dashboard.html from the latest benchmark JSON files.

    python scripts/build_benchmark_report.py

Reads the newest docs/benchmarks/ai-*.json (scripts/ai_benchmark.py) and web-*.json (Lighthouse, load test,
retrieval, page load) and writes one self-contained page: inline SVG, no scripts, no network, so it opens offline
for a presentation and renders the same everywhere.
"""
import json
from html import escape
from pathlib import Path
from decimal import ROUND_HALF_UP, Decimal
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "docs" / "benchmarks"


def sec(v):
    """One decimal, rounded half up like the README tables (58.55 -> 58.6, not float's 58.5)."""
    return str(Decimal(str(v)).quantize(Decimal("0.1"), ROUND_HALF_UP))


def latest(prefix):
    files = sorted(BENCH.glob(f"{prefix}-*.json"))
    if not files:
        raise SystemExit(f"{BENCH}에 {prefix}-*.json이 없습니다.")
    return json.loads(files[-1].read_text(encoding="utf-8")), files[-1].name


def bars(rows, segments, width=760, row_h=30, reference=None, groups=False, label_w=210):
    """Horizontal bars as inline SVG. segments: [(label, key, css_class, formatter)]."""
    per_row = len(segments) if groups else 1
    height = len(rows) * row_h * per_row + 28
    values = [r[key] for r in rows for _, key, _, _ in segments] if groups else [sum(r[key] for _, key, _, _ in segments) for r in rows]
    top = max(values + [reference or 0]) * 1.08 or 1
    scale = lambda v: (width - label_w - 70) * v / top
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="막대 차트">']
    for i, row in enumerate(rows):
        y0 = i * row_h * per_row
        out.append(f'<text class="name" x="{label_w - 10}" y="{y0 + row_h * per_row / 2 + 4}" text-anchor="end">{escape(row["_label"])}</text>')
        start = 0
        for j, (seg_label, key, css, fmt) in enumerate(segments):
            v = row[key]
            x = label_w + (0 if groups else scale(start))
            y = y0 + (j * row_h if groups else 0) + 6
            out.append(f'<rect class="{css}" x="{x:.1f}" y="{y}" width="{max(scale(v), 0):.1f}" height="{row_h - 12}" rx="2"><title>{escape(row["_label"])} · {seg_label}: {fmt(v)}</title></rect>')
            if groups or j == len(segments) - 1:
                end = x + scale(v)
                text = fmt(v) if groups else fmt(sum(row[k] for _, k, _, _ in segments))
                out.append(f'<text x="{end + 6:.1f}" y="{y + (row_h - 12) / 2 + 4}">{text}</text>')
            start += v
    if reference:
        x = label_w + scale(reference)
        out.append(f'<line class="ref" x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{height - 22}"/><text x="{x + 4:.1f}" y="{height - 6}">{reference}</text>')
    out.append("</svg>")
    return "".join(out)


def table(headers, rows):
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def main():
    ai, ai_file = latest("ai")
    web, web_file = latest("web")
    plans, talks, s = ai["plans"], ai["conversations"], ai["summary"]
    ok = sum(p["ai_used"] and p["valid"] for p in plans)
    cite = round(100 * s["citation_rate"])  # AI plans only, like ai_benchmark.py; rule-based fallbacks would inflate it
    hybrid = next(r for r in web["retrieval"] if r["mode"] == "하이브리드")
    lh_min = min(min(r["accessibility"], r["best_practices"], r["seo"]) for r in web["lighthouse"] if r["stage"] == "after")
    for p in plans:
        p["_label"] = p["scenario"].replace("자료 부족: ", "자료 부족 · ")
        p["_research"] = (p["research"] or {}).get("seconds", 0)
    load_names = {"정적 화면 GET /": "정적 화면", "최근 계획 GET /api/projects": "최근 계획 조회", "계획 생성 POST /api/plan (규칙 기반)": "계획 생성"}
    for r in web["load_test"]:
        r["_label"] = load_names.get(r["request"], r["request"])
    for r in web["retrieval"]:
        r["_label"] = r["mode"]
    tiles = [
        ("AI 계획 성공", f"{ok}/{len(plans)}", "AI 계획 사용 + 검증 통과"),
        ("계획 소요 중앙값", f"{sec(median(p['plan_seconds'] for p in plans))}초", f"최대 {max(p['plan_seconds'] for p in plans):.1f}초 · 예산 120초"),
        ("계획당 토큰", f"{round(mean(p['input_tokens'] + p['output_tokens'] for p in plans)):,}", "입력+출력 평균"),
        ("근거 인용 업무", f"{cite}%", "AI 계획 업무 중 근거 ID가 달린 비율"),
        ("대화 입력 완료", f"{sum(t['done'] for t in talks)}/{len(talks)}", "요약에 사용자 동의"),
        ("검색 Hit@4", f"{hybrid['hits']}/{hybrid['total']}", "하이브리드 · 한영 12개 질의"),
        ("Lighthouse 최저", str(lh_min), "로그인 + 5개 보기 + 지식 지도"),
    ]
    tile_html = "".join(f'<div class="card tile"><span class="label">{a}</span><span class="value">{b}</span><span class="sub">{c}</span></div>' for a, b, c in tiles)
    plan_chart = bars(plans, [("웹 자료 수집", "_research", "muted", lambda v: f"{v:.1f}초"), ("AI 계획", "plan_seconds", "main", lambda v: f"{v:.1f}초")], reference=120)
    load_chart = bars(web["load_test"], [("연결 풀 전", "before_ms", "muted", lambda v: f"{v:,.0f}ms"), ("연결 풀 후", "after_ms", "main", lambda v: f"{v:,.0f}ms")], groups=True, label_w=130, width=520)
    search_chart = bars(web["retrieval"], [("Hit@4", "hits", "main", lambda v: f"{v}/12")], reference=12, label_w=100, width=520)
    plan_rows = [[p["_label"], f"{p['total_seconds']:.1f}", f"{p['research']['items']}건" if p["research"] else "없음", p["model_calls"],
                  f"{p['input_tokens'] + p['output_tokens']:,}", p["tasks"], p["cited_tasks"], p["web_cited_tasks"], f"{p['mandatory_covered']}/{p['mandatory_total']}"] for p in plans]
    names = {"genre": "장르", "mandatory_features": "필수 기능", "members": "팀원", "duration_weeks": "기간", "goal": "목표", "engine": "엔진", "dimension": "2D/3D"}
    talk_rows = [[t["conversation"], t["turns"], f"{t['seconds']:.1f}", f"{t['seconds_per_turn']:.1f}", f"{t['tokens']:,}", ", ".join(names.get(k, k) for k in t["flagged_unsaid"]) or "없음"] for t in talks]
    lh_rows = [[r["page"], r["accessibility"], r["best_practices"], r["seo"]] for r in web["lighthouse"]]
    pl_rows = [[r["label"], f"{r['value']}{r['unit']}", f"≤ {r['good']}{r['unit']}"] for r in web["page_load"]]
    page = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GameWeaver 벤치마크</title>
<style>
:root {{ color-scheme: dark; --bg: #0f0f23; --panel: #1a1830; --line: #4c2a99; --fg: #ece9ff; --muted: #9591b8; --main: #8b5cf6; --soft: #3a3560; --ref: #fb7185; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.6 Pretendard, "Noto Sans KR", system-ui, sans-serif; }}
main {{ max-width: 1120px; margin: 0 auto; padding: 32px max(16px, 3vw) 48px; display: grid; gap: 24px; }}
h1 {{ margin: 0; font-size: 30px; font-weight: 600; }} h2 {{ margin: 0 0 12px; font-size: 18px; font-weight: 600; }}
.note {{ margin: 4px 0 0; color: var(--muted); font-size: 13px; }}
.lead {{ margin: 8px 0 0; max-width: 70ch; }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 12px; }}
.card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 20px; min-width: 0; }}
.tile {{ display: grid; gap: 4px; }} .tile .label, .tile .sub {{ color: var(--muted); font-size: 12px; }}
.tile .value {{ font-size: 28px; font-weight: 600; font-variant-numeric: tabular-nums; }}
.two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }}
svg {{ display: block; width: 100%; height: auto; }} svg text {{ fill: var(--muted); font-size: 12px; }} svg .name {{ fill: var(--fg); }}
.main {{ fill: var(--main); }} .muted {{ fill: var(--soft); }} .ref {{ stroke: var(--ref); stroke-dasharray: 4 3; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 16px; margin: 0 0 8px; color: var(--muted); font-size: 12px; }}
.legend i {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }}
.scroll {{ overflow-x: auto; }} table {{ width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 8px 10px; border-bottom: 1px solid var(--soft); text-align: right; white-space: nowrap; }}
th:first-child, td:first-child {{ text-align: left; white-space: normal; }} th {{ color: var(--muted); font-weight: 500; }}
footer {{ color: var(--muted); font-size: 12px; }}
</style></head>
<body><main>
<header><h1>GameWeaver 벤치마크</h1>
<p class="note">{escape(ai['run_at'][:10])} · {escape(web['environment'])} · {escape(s['model'])} · reasoning {escape(str(s['reasoning_effort']))} · AI 예산 {s['ai_budget_seconds']:.0f}초 · 실제 모델 호출</p>
<p class="lead">고정 시나리오 {len(plans)}개에서 AI 계획이 {ok}개 성공했고(검증 통과), 소요 시간 중앙값은 {sec(median(p['plan_seconds'] for p in plans))}초였습니다. 자료가 부족한 시나리오에서는 웹 자료를 먼저 모아 근거로 썼고, 대화형 입력 {len(talks)}개는 모두 사용자 동의로 끝났습니다.</p></header>
<section class="tiles">{tile_html}</section>
<section class="card"><h2>시나리오별 AI 계획 소요 시간</h2><p class="legend"><span><i style="background:var(--soft)"></i>웹 자료 수집 (자료 부족일 때)</span><span><i style="background:var(--main)"></i>AI 계획 작성·검증</span><span>점선: AI 예산 120초</span></p>{plan_chart}</section>
<section class="card"><h2>시나리오 상세</h2>{table(["시나리오", "전체(초)", "웹 자료", "모델 호출", "토큰", "업무", "근거 인용", "웹 인용", "필수 기능"], plan_rows)}</section>
<section class="card"><h2>대화형 입력</h2><p class="note">사용자가 말하지 않은 값은 '확인 필요'로 남기고, 요약에 동의해야 끝나는지 봅니다.</p>{table(["대화", "턴", "시간(초)", "턴당(초)", "토큰", "확인 요청한 추정값"], talk_rows)}</section>
<div class="two">
<section class="card"><h2>서버 응답 시간 (연결 풀 전후)</h2><p class="legend"><span><i style="background:var(--soft)"></i>전</span><span><i style="background:var(--main)"></i>후</span><span>중앙값 ms</span></p>{load_chart}</section>
<section class="card"><h2>근거 검색 품질 (Hit@4)</h2><p class="note">개발자가 만든 6개 주제 × 영어·한국어. 기대 문서가 상위 4개에 있으면 Hit.</p>{search_chart}</section>
</div>
<div class="two">
<section class="card"><h2>Lighthouse</h2>{table(["화면", "접근성", "모범 사례", "SEO"], lh_rows)}</section>
<section class="card"><h2>페이지 로딩</h2>{table(["지표", "측정값", "좋음 기준"], pl_rows)}</section>
</div>
<footer>데이터: docs/benchmarks/{escape(ai_file)}, docs/benchmarks/{escape(web_file)} · 생성: python scripts/build_benchmark_report.py · 한 대의 로컬 PC 측정이며 AI 결과는 실행마다 달라질 수 있습니다.</footer>
</main></body></html>
"""
    out = BENCH / "dashboard.html"
    out.write_text(page, encoding="utf-8", newline="\n")
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
