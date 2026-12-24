#!/usr/bin/env python3
"""원고 파일 → 원장님(대표님) 컨펌 페이지 (blog-craft PUBLISH_PREP §2).

원고는 병원 원고작성규칙의 마커 형식 그대로 쓴다. 이 도구는 그 원고를 모바일 블로그 모양 HTML로 바꾼다.

사용:
  python3 build.py <원고.txt> <사진폴더> <출력폴더> --by "○○한의원 ○○○ 대표원장" [--rules 원고작성규칙.md]

인식하는 마커 (원고작성규칙과 같음):
  제목: / 카테고리: / 태그 후보: / 영상: / 대본 기반 여부:   (머리 정보 — 제목·카테고리만 화면에)
  [도입 따옴표] … [/도입 따옴표]                         → 가운데 따옴표 상자
  ■ 소제목                                              → 소제목
  [사진 _NN] / [사진 _NN | 설명: 캡션]                    → 사진폴더의 *_NN.jpg 또는 *_NN.gif (+ 사진 아래 캡션)
  [원장님 사진]                                          → 첫 번째 = 원장님_프로필.jpg, 두 번째 = 원장님_마무리.jpg (없으면 프로필)
  [소개박스: 이름]                                       → --rules 파일의 「[소개박스: 이름]」 바로 아래 ``` 블록
  [그림: 설명 / URL]                                     → 점선 빈칸 (그림 자리)
  ▼ 문구 / [지도: 이름] / [영상: URL] / [링크: URL]          → 링크 카드
  ---                                                   → 구분선
  [본문 끝]                                              → 여기서 끝
  [확인: 메모] … [/확인]   (컨펌 전용)                    → 노란 상자. 🔴 어사이드 원고에서는 마커 두 줄을 지운다
  [근거: 성실지 0013·0028 / 원장님 12-15 답]              → 화면엔 안 그림. 검사만 (아래)
  [강조]문장[/강조]   (한 줄 안에서)                       → 굵게 + 강조색. 색은 --rules 파일의 「강조색: #RRGGBB」 줄 (없으면 굵게만)
그 밖의 줄 = 본문. 빈 줄로 문단을 나눈다.

🔴 근거 검사 (SKILL 「근거 줄」, 2026-12-15): 도입(첫 ■ 앞)과 ■ 섹션마다 [근거: …]가 있어야 한다.
  「없음」뿐이면 실패. 지도가 있는 병원(기본)은 도입·첫 ■ 섹션 근거에 「성실지 + 번호」가 있어야 한다.
  하나라도 어기면 페이지를 만들지 않고 멈춘다(종료 코드 2). 지도가 없는 병원만 --no-map.
✏️ 바로 고치기 (2026-12-18 오너): 페이지 아래 「수정하기」→ 글 고치기·「강조」·「줄 바꾸기」→「저장」.
  표시 줄(사진·소개박스·링크·근거 등)은 data-src에 원문 그대로 숨겨 두고, 저장 때 화면 글과 합쳐 원고 형식 그대로 되살린다(빈 줄까지).
  아티팩트에 db 기능을 선언하면 edits/latest 문서({build,savedAt,text,html})로 저장 → Claude가 db_get으로 읽어 원고.txt로 쓴다.
  db가 없으면(원장님 키트 등) 「저장」 = 수정본을 클립보드로 복사.
🔴 도입 틀 검사 (2026-12-17): --rules 파일에 [도입 따옴표] 틀이 있으면 원고 본문 첫 줄이 [도입 따옴표]여야 한다. 아니면 같은 방식으로 멈춘다.
"""
import argparse, glob, html, os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def esc(s):
    return html.escape(s, quote=True)


attr = esc  # data-src(원고 원문)용 — [강조] 표시를 바꾸지 않고 그대로 숨겨 둔다


def em_color(rules_path):
    if not rules_path or not os.path.exists(rules_path):
        return ""
    m = re.search(r"강조색:\s*(#[0-9A-Fa-f]{6})", open(rules_path, encoding="utf-8").read())
    return m.group(1) if m else ""


def intro_boxes(rules_path):
    boxes = {}
    if not rules_path or not os.path.exists(rules_path):
        return boxes
    t = open(rules_path, encoding="utf-8").read()
    for m in re.finditer(r"\[소개박스:\s*([^\]]+)\][^\n]*\n```[^\n]*\n(.*?)```", t, re.S):
        boxes[m.group(1).strip()] = m.group(2).strip("\n")
    return boxes


def render_intro(text):
    lines = text.splitlines()
    name = lines[0] if lines else ""
    rest = lines[1:]
    if "" in rest:  # 빈 줄 앞 = 소개 문장, 뒤 = 경력 목록
        i = rest.index("")
        desc, career = rest[:i], [x for x in rest[i + 1:] if x.strip()]
    else:
        desc, career = rest, []
    out = f'<div class="intro"><div class="intro-name">{esc(name)}</div>\n'
    if desc:
        out += "<p>" + "<br>".join(esc(x) for x in desc) + "</p>\n"
    if career:
        out += "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in career) + "</ul>"
    return out + "</div>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manuscript")
    ap.add_argument("photos")
    ap.add_argument("out")
    ap.add_argument("--by", required=True)
    ap.add_argument("--rules")
    ap.add_argument("--no-map", action="store_true", help="고객 목소리 지도가 없는 병원: 성실지 번호 검사 생략")
    a = ap.parse_args()

    src = open(a.manuscript, encoding="utf-8").read().splitlines()
    boxes = intro_boxes(a.rules)
    emc = em_color(a.rules)
    em_open = '<b class="em">'

    def esc(s):  # 본문 escape + [강조] 표시를 굵은 강조색으로
        return html.escape(s, quote=True).replace("[강조]", em_open).replace("[/강조]", "</b>")
    os.makedirs(os.path.join(a.out, "img"), exist_ok=True)

    meta, body, para, warn = {}, [], [], []
    # 강조는 한 번에 한 문장까지 (2026-12-19 오너: 두 문장 연속 강조 안 함)
    _prev_em = None
    for _n, _l in enumerate(src, 1):
        for _m in re.finditer(r"\[강조\](.*?)\[/강조\]", _l):
            if len(re.findall(r"[.?!](?=\s|$)", _m.group(1).strip())) >= 2:
                warn.append(f"{_n}번째 줄 — 강조 안에 두 문장: 「{_m.group(1)[:30]}…」 한 문장으로 합치거나 한 문장만 강조")
        if re.search(r"\[/강조\][^\[]{0,3}\[강조\]", _l):
            warn.append(f"{_n}번째 줄 — 강조 문장 바로 다음 문장도 강조")
        _s = _l.strip()
        if not _s:
            continue
        _full = _s.startswith("[강조]") and _s.endswith("[/강조]") and _s.count("[강조]") == 1
        if _full and _prev_em:
            warn.append(f"{_prev_em}·{_n}번째 줄 — 강조 문장이 두 줄 연속")
        _prev_em = _n if _full else (None if not _s.startswith("[") else _prev_em if not _s.startswith(("[근거", "[사진")) else None)
    doc_n = 0
    in_quote = False
    pending_lk = None
    pending_lk_src = None
    lk_tight = False
    sections = [{"name": "도입", "refs": []}]  # 근거 검사용
    closing = False  # --- 뒤(맺음)는 검사 안 함
    first_line = None  # 도입 틀 검사용 (머리 정보 다음 첫 줄)

    def flush():
        if para:
            body.append("<p>" + "<br>".join(esc(x) for x in para) + "</p>")
            para.clear()

    def photo(path, alt="", cap="", src=""):
        name = os.path.basename(path)
        shutil.copy(path, os.path.join(a.out, "img", name))
        fc = f'<figcaption>{esc(cap)}</figcaption>' if cap else ""
        return f'<figure class="ph" data-src="{attr(src)}"><img src="img/{esc(name)}" alt="{esc(alt)}" loading="lazy">{fc}</figure>'

    n0, tight, prev = 0, False, ""

    def mark_tight():  # 앞 줄과 빈 줄 없이 붙어 있던 표시 줄 → 수정본 저장 때도 붙여서 돌려줌
        for i in range(n0, len(body)):
            if tight and ' data-src="' in body[i]:
                body[i] = body[i].replace(' data-src="', ' data-tight="1" data-src="', 1)

    for raw in src:
        s = raw.strip()
        mark_tight()
        n0, tight, prev = len(body), prev != "", s
        hm = re.match(r"^(제목|카테고리|태그 후보|영상|대본 기반 여부):\s*(.*)$", s)
        if hm and not body and not para:
            meta[hm.group(1)] = hm.group(2)
            continue
        if s == "[본문 끝]":
            break
        if first_line is None and s and not s.startswith("[확인"):  # 컨펌용 확인 상자는 건너뜀
            first_line = s
        if s == "[도입 따옴표]":
            flush(); in_quote = True; body.append('<blockquote class="q">'); continue
        if s == "[/도입 따옴표]":
            in_quote = False; body.append("</blockquote>"); continue
        if in_quote:
            if s:
                body.append(f"<p>{esc(s)}</p>")
            elif body and not body[-1].startswith("<blockquote"):
                body.append('<p class="sp"></p>')  # 따옴표 묶음 사이 빈 줄 (2026-12-17 오너: 한 사람 말 = 2줄 묶음)
            continue
        if not s:
            flush(); continue
        m = re.match(r"^\[근거:\s*(.*)\]$", s)
        if m:
            flush()
            if not closing:
                sections[-1]["refs"].append(m.group(1).strip())
            body.append(f'<div class="ref" data-src="{attr(s)}"></div>')  # 화면엔 안 보임, 수정본 저장 때 그대로 돌려줌
            continue
        if s.startswith("■"):
            sections.append({"name": s.lstrip("■ ").strip(), "refs": []})
            flush(); body.append(f"<h2>{esc(s.lstrip('■ ').strip())}</h2>"); continue
        m = re.match(r"^\[사진 _(\d+)(?:\s*\|\s*설명:\s*(.*?))?\]$", s)
        if m:
            flush()
            hits = sorted(glob.glob(os.path.join(a.photos, f"*_{m.group(1)}.jpg")) + glob.glob(os.path.join(a.photos, f"*_{m.group(1)}.gif")))  # GIF도 (2026-12-19)
            if hits:
                body.append(photo(hits[0], cap=(m.group(2) or "").strip(), src=s))
            else:
                warn.append(f"사진 _{m.group(1)} 파일 없음")
                body.append(f'<div class="slot" data-src="{attr(s)}">사진 _{esc(m.group(1))} (파일 없음)</div>')
            continue
        if s == "[원장님 사진]":
            flush(); doc_n += 1
            cand = ["원장님_프로필.jpg"] if doc_n == 1 else ["원장님_마무리.jpg", "원장님_프로필.jpg"]
            p = next((os.path.join(a.photos, c) for c in cand if os.path.exists(os.path.join(a.photos, c))), None)
            if p:
                body.append(photo(p, "원장님 사진", src=s))
            else:
                warn.append(f"원장님 사진 {doc_n}번째 파일 없음")
                body.append(f'<div class="slot" data-src="{attr(s)}">원장님 사진 (파일 없음)</div>')
            continue
        m = re.match(r"^\[소개박스:\s*([^\]]+)\]$", s)
        if m:
            flush()
            k = m.group(1).strip()
            if k in boxes:
                body.append(render_intro(boxes[k]).replace('<div class="intro">', f'<div class="intro" data-src="{attr(s)}">', 1))
            else:
                warn.append(f"소개박스 「{k}」 문구를 규칙 파일에서 못 찾음")
                body.append(f'<div class="slot" data-src="{attr(s)}">소개박스: {esc(k)}</div>')
            continue
        m = re.match(r"^\[그림:\s*(.*)\]$", s)
        if m:
            flush(); body.append(f'<div class="slot" data-src="{attr(s)}">그림 자리 — {esc(m.group(1))}</div>'); continue
        m = re.match(r"^\[확인:\s*(.*)\]$", s)
        if m:
            flush(); body.append(f'<div class="chk" data-memo="{attr(m.group(1))}"><div class="chk-h">확인 필요 — {esc(m.group(1))}</div>'); continue
        if s == "[/확인]":
            flush(); body.append("</div>"); continue
        if s == "---":
            closing = True
            flush(); body.append('<hr data-src="---">'); continue
        if s.startswith("▼"):
            flush(); pending_lk = s; lk_tight = tight; continue
        m = re.match(r"^\[(지도|영상|링크):\s*(.*)\]$", s)
        if m:
            flush()
            kind, val = m.group(1), m.group(2).strip()
            head = f'<div class="lk-h">{esc(pending_lk)}</div>' if pending_lk else ""
            pending_lk, pending_lk_src = None, pending_lk
            if kind == "지도":
                card = f'<div class="card">지도 카드: {esc(val)} <span>(발행 시 네이버 지도로 들어갑니다)</span></div>'
            else:
                url = val.split()[0] if val else ""
                label = "유튜브 영상 카드" if kind == "영상" else "링크 카드"
                card = f'<a class="card" href="{esc(url)}" target="_blank" rel="noopener">{label} <span>{esc(url)}</span></a>'
            src_lk = (pending_lk_src + "\n" if pending_lk_src else "") + s
            body.append(f'<div class="lk"{" data-tight=\"1\"" if (lk_tight if pending_lk_src else tight) else ""} data-src="{attr(src_lk)}">{head}{card}</div>')
            n0 = len(body)  # 위에서 직접 붙임 정함
            continue
        if re.match(r"^\[(링크 영역|/?도입|사진|소개박스)", s):
            flush(); continue  # 형식 표시용 마커는 화면에 안 씀
        para.append(s)
    mark_tight()
    flush()

    errs = []
    # 도입 틀 검사 (2026-12-17 오너): 규칙 파일에 [도입 따옴표] 틀이 있으면 원고는 그걸로 시작해야 한다
    if a.rules and os.path.exists(a.rules) and "[도입 따옴표]" in open(a.rules, encoding="utf-8").read():
        if first_line != "[도입 따옴표]":
            errs.append(f"「도입」 — 병원 규칙상 환자 말 [도입 따옴표]가 맨 앞이어야 하는데 「{(first_line or '')[:30]}」로 시작함")
    for i, sec in enumerate(sections):
        refs = [r for r in sec["refs"] if r and r != "없음"]
        if not refs:
            why = "「없음」만 있음" if sec["refs"] else "근거 줄 없음"
            errs.append(f"「{sec['name']}」 — {why}")
        elif not a.no_map and i <= 1 and not any(re.search(r"성실지[^\d]*\d", r) for r in refs):
            errs.append(f"「{sec['name']}」 — 공감·문제 자리인데 성실지 번호 없음")
    if errs:
        print("❌ 원고 검사 실패 — 페이지를 만들지 않았어요. 아래를 고치세요 (근거 줄·도입 틀):")
        for e in errs:
            print("  -", e)
        sys.exit(2)

    title = meta.get("제목", "(제목 없음)")
    import json, time
    meta_json = json.dumps({k: v for k, v in meta.items() if k != "제목"}, ensure_ascii=False).replace("<", "\\u003c")
    build_id = time.strftime("%Y%m%d-%H%M%S")
    tpl = open(os.path.join(HERE, "tpl.html"), encoding="utf-8").read()
    out = (tpl.replace("__TITLE__", esc(title))
              .replace("__CATEGORY__", esc(meta.get("카테고리", "")))
              .replace("__BY__", esc(a.by))
              .replace("__EMC__", emc or "inherit")
              .replace("__META__", meta_json)
              .replace("__BUILD__", build_id)
              .replace("__BODY__", "\n".join(body)))
    open(os.path.join(a.out, "index.html"), "w", encoding="utf-8").write(out)
    print(f"완성: {os.path.join(a.out, 'index.html')} · 사진 {len(os.listdir(os.path.join(a.out, 'img')))}장")
    for w in warn:
        print("⚠️", w)
    if warn:
        sys.exit(1)


if __name__ == "__main__":
    main()
