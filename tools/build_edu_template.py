#!/usr/bin/env python3
"""교육일지 한글(.hwpx) 틀 만들기.

사용자가 보낸 "사회복무요원 개인정보보호 교육일지"(1~12월, 한 달 한 쪽) 한글 파일에서
한 달 쪽의 모양(제목 + 7줄 표)과 12달 교육 내용(교육명·목적·교육내용)을 뽑아
index.html의 <script type="application/json" id="eduTpl"> 안에 넣습니다.

- 일시·강사·장소·참여인원·교육사진 칸은 {{WHEN}} 같은 자리표시만 남깁니다.
- 강사·장소의 사람 이름·기관 이름은 남기지 않고, 뒷부분("사회복무담당자", "3층 프로그램실")만 남깁니다
  (화면에서 관찰일지 작성자·복무기관 기본값을 앞에 붙임).
- 원본 .hwpx는 저장소에 올리지 않습니다.

    python3 tools/build_edu_template.py 원본.hwpx index.html

lxml이 필요합니다(python-hwpx를 설치하면 함께 설치됨).
"""
import json
import re
import sys
import zipfile
from copy import deepcopy

from lxml import etree

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
HC = "{http://www.hancom.co.kr/hwpml/2011/core}"
WHEN_BLANK = "    일 (    )    :    ~    :   "
COUNT_BLANK = "(총      명)"


def strip_ns(s):
    """잘라 낸 조각에 lxml이 붙인 xmlns 선언을 뺌(문서 맨 위 hs:sec에 모두 선언돼 있음)."""
    return re.sub(r' xmlns:[A-Za-z0-9]+="[^"]*"', "", s)


def ser(el):
    return strip_ns(etree.tostring(el, encoding="unicode"))


def drop_linesegs(el):
    """줄 배치 정보(hp:linesegarray)는 지움. 한글이 열 때 다시 계산함."""
    for ls in list(el.iter(HP + "linesegarray")):
        ls.getparent().remove(ls)


def text_of(el):
    return "".join(t.text or "" for t in el.iter(HP + "t"))


def only_t(p):
    """문단 하나에 글 조각(hp:t)이 하나뿐인지 확인하고 그 조각을 돌려줌."""
    runs = p.findall(HP + "run")
    assert len(runs) == 1, "글 덩어리가 여러 개인 문단"
    ts = runs[0].findall(HP + "t")
    assert len(ts) == 1 and len(runs[0]) == 1, "글 말고 다른 것이 든 문단"
    return ts[0]


def cells_of(tbl):
    out = {}
    for tc in tbl.iter(HP + "tc"):
        a = tc.find(HP + "cellAddr")
        out[(int(a.get("colAddr")), int(a.get("rowAddr")))] = tc
    return out


def cell_paras(tc):
    return tc.find(HP + "subList").findall(HP + "p")


def para_info(h, pid):
    el = h.find(f".//{HH}paraPr[@id='{pid}']")
    m = el.find(HH + "margin")
    val = lambda tag: int(m.find(HC + tag).get("value"))
    ls = el.find(HH + "lineSpacing")
    return {"align": el.find(HH + "align").get("horizontal"), "ind": val("intent"), "left": val("left"),
            "prev": val("prev"), "next": val("next"), "ls": int(ls.get("value")), "lsType": ls.get("type")}


def char_info(h, cid):
    el = h.find(f".//{HH}charPr[@id='{cid}']")
    font_id = el.find(HH + "fontRef").get("hangul")
    face = h.find(f".//{HH}fontface[@lang='HANGUL']/{HH}font[@id='{font_id}']").get("face")
    return {"pt": int(el.get("height")) / 100, "bold": el.find(HH + "bold") is not None, "font": face}


def main(src, html_path):
    z = zipfile.ZipFile(src)
    raw = {n: z.read(n).decode("utf-8") for n in z.namelist() if not n.startswith("BinData/") and n != "Preview/PrvImage.png"}
    sec_raw = raw["Contents/section0.xml"]
    sec_open = sec_raw[: sec_raw.index(">", sec_raw.index("<hs:sec")) + 1]
    head = etree.fromstring(raw["Contents/header.xml"].encode("utf-8"))

    root = etree.fromstring(sec_raw.encode("utf-8"))
    paras = list(root)
    for p in paras:
        drop_linesegs(p)
    assert len(paras) == 24, f"한 달에 문단 두 개(제목·표)씩 12달이어야 함: {len(paras)}"

    # 제목: "2027년 1월 사회복무요원 개인정보보호 교육일지" → 달마다 앞의 연·월만 바뀜
    titles = [text_of(paras[2 * k]) for k in range(12)]
    tail = None
    for k, t in enumerate(titles):
        m = re.match(r"^\d{4}년 (\d{1,2})월 (.+)$", t)
        assert m and int(m.group(1)) == k + 1, f"{k + 1}월 제목이 예상과 다름: {t}"
        assert tail in (None, m.group(2)), "달마다 제목 뒷부분이 다름"
        tail = m.group(2)

    t0 = deepcopy(paras[0])
    assert t0.find(f".//{HP}secPr") is not None, "첫 제목 문단에 쪽 설정이 없음"
    ts0 = t0.findall(f".//{HP}t")
    assert len(ts0) == 1, "첫 제목 문단에 글 조각이 여러 개"
    ts0[0].text = "{{TITLE}}"
    t1 = deepcopy(paras[2])
    assert t1.get("pageBreak") == "1" and t1.find(f".//{HP}secPr") is None, "둘째 달 제목이 쪽 나누기 문단이 아님"
    only_t(t1).text = "{{TITLE}}"

    # 표(첫 달)를 틀로
    tp = deepcopy(paras[1])
    tbl = tp.find(f".//{HP}tbl")
    assert tbl is not None and tbl.get("rowCnt") == "7" and tbl.get("colCnt") == "4", "7줄 4칸 표가 아님"
    tbl.set("id", "{{TID}}")
    tbl.set("zOrder", "{{Z}}")
    cs = cells_of(tbl)
    labels = [text_of(cs[(0, r)]) for r in range(7)] + [text_of(cs[(2, 2)])]
    assert labels[0].replace(" ", "") == "교육명" and labels[4] == "참여인원" and labels[5] == "교육내용" and labels[6] == "교육사진", labels

    cell_style = {}

    def put(col, row, holder):
        ps = cell_paras(cs[(col, row)])
        assert len(ps) == 1, f"칸 ({col},{row})에 문단이 여러 개"
        t = only_t(ps[0])
        old = t.text or ""
        t.text = "{{" + holder + "}}"
        cell_style[holder.lower()] = [ps[0].get("paraPrIDRef"), ps[0].find(HP + "run").get("charPrIDRef")]
        return old

    put(1, 0, "NAME")
    put(1, 1, "GOAL")
    when = put(1, 2, "WHEN")
    assert re.match(r"^\d{4}년 \d{2}월" + re.escape(WHEN_BLANK) + "$", when), f"일시 칸 모양이 예상과 다름: {when!r}"
    teacher = put(3, 2, "TEACHER")
    place = put(1, 3, "PLACE")
    count = put(1, 4, "COUNT")
    assert count == COUNT_BLANK, f"참여인원 칸 모양이 예상과 다름: {count!r}"
    teacher_tail = teacher.split(" ", 1)[1] if " " in teacher else teacher
    place_tail = place.split(" ", 1)[1] if " " in place else place
    secret = [w for w in (teacher.split(" ")[0] if " " in teacher else "", place.split(" ")[0] if " " in place else "") if w]

    # 교육내용 칸: 문단 목록 → {{BODY}}
    body_sub = cs[(1, 5)].find(HP + "subList")
    body_tpl_p = deepcopy(body_sub.findall(HP + "p")[0])
    for x in list(body_sub):
        body_sub.remove(x)
    body_sub.text = "{{BODY}}"
    run = body_tpl_p.find(HP + "run")
    for ch in list(run):
        run.remove(ch)
    run.text = "{{RUN}}"
    body_tpl_p.set("paraPrIDRef", "{{PP}}")
    run.set("charPrIDRef", "{{CP}}")
    body_p = ser(body_tpl_p)

    # 교육사진 칸: 빈 문단 → {{PHOTO}}. 사진 문단은 표가 든 문단과 같은 모양(가운데, 줄 간격 100%)으로
    photo_sub = cs[(1, 6)].find(HP + "subList")
    ph = photo_sub.findall(HP + "p")
    assert len(ph) == 1 and text_of(ph[0]) == "", "교육사진 칸이 비어 있지 않음"
    photo_empty = ser(ph[0])
    photo_tpl = deepcopy(ph[0])
    pp_tbl = tp.get("paraPrIDRef")
    pi = para_info(head, pp_tbl)
    if pi["align"] == "CENTER" and pi["ls"] == 100 and pi["lsType"] == "PERCENT" and not (pi["ind"] or pi["left"] or pi["prev"] or pi["next"]):
        photo_tpl.set("paraPrIDRef", pp_tbl)
    else:
        print("주의: 가운데·줄 간격 100% 문단 모양을 찾지 못해 사진 칸의 원래 문단 모양을 씀")
    prun = photo_tpl.find(HP + "run")
    for ch in list(prun):
        prun.remove(ch)
    prun.text = "{{RUN}}"
    photo_para = ser(photo_tpl)
    photo_sub.remove(ph[0])
    photo_sub.text = "{{PHOTO}}"

    tbl_xml = ser(tp)
    cell_sz = cs[(1, 6)].find(HP + "cellSz")
    cell_m = cs[(1, 6)].find(HP + "cellMargin")
    cols = [int(cs[(c, 2)].find(HP + "cellSz").get("width")) for c in range(4)]
    rows = [int(cs[(0, r)].find(HP + "cellSz").get("height")) for r in range(7)]

    # 12달 내용과, 표 모양이 첫 달과 같은지 확인
    def masked(tblp):
        s = ser(tblp)
        s = re.sub(r'<hp:tbl id="[^"]*" zOrder="[^"]*"', "<hp:tbl", s)
        return re.sub(r"<hp:t>[^<]*</hp:t>|<hp:t/>", "<hp:t/>", s)

    base = None
    months = []
    used_pp, used_cp = set(), set()
    for k in range(12):
        p = paras[2 * k + 1]
        c = cells_of(p.find(f".//{HP}tbl"))
        name = text_of(c[(1, 0)])
        goal = text_of(c[(1, 1)])
        body = []
        for bp in cell_paras(c[(1, 5)]):
            t = only_t(bp)
            pp, cp = bp.get("paraPrIDRef"), bp.find(HP + "run").get("charPrIDRef")
            rebuilt = body_p.replace("{{PP}}", pp).replace("{{CP}}", cp).replace("{{RUN}}", ser(t))
            assert rebuilt == ser(bp), f"{k + 1}월 교육내용 문단 모양이 틀과 다름"
            body.append([int(pp), int(cp), t.text or ""])
            used_pp.add(pp)
            used_cp.add(cp)
        months.append({"name": name, "goal": goal, "body": body})
        m = masked(p)
        if base is None:
            base = m
        assert m == base, f"{k + 1}월 표 모양이 1월과 다름"
        assert text_of(c[(3, 2)]) == teacher and text_of(c[(1, 3)]) == place, f"{k + 1}월 강사·장소가 1월과 다름"

    # 화면·인쇄용 문단·글자 모양(표 칸에 쓰인 것)
    for tc in cs.values():
        for p in cell_paras(tc):
            used_pp.add(p.get("paraPrIDRef"))
            for r in p.findall(HP + "run"):
                used_cp.add(r.get("charPrIDRef"))
    used_pp |= {t0.get("paraPrIDRef"), tp.get("paraPrIDRef")}
    used_cp |= {t0.find(HP + "run").get("charPrIDRef")}
    used_pp.discard("{{PP}}")
    used_cp.discard("{{CP}}")

    # 쪽 모양(인쇄용)
    page_pr = t0.find(f".//{HP}pagePr")
    mg = page_pr.find(HP + "margin")
    page = {k: int(page_pr.get(k)) for k in ("width", "height")}
    page.update({k: int(mg.get(k)) for k in ("left", "right", "top", "bottom", "header", "footer")})

    hpf = raw["Contents/content.hpf"]
    hpf = re.sub(r"(<opf:title>)[^<]*", r"\g<1>{{TITLE}}", hpf)
    hpf = re.sub(r"(<opf:meta name=\"CreatedDate\" content=\"text\">)[^<]*", r"\g<1>{{CREATED}}", hpf)
    hpf = re.sub(r"(<opf:meta name=\"ModifiedDate\" content=\"text\">)[^<]*", r"\g<1>{{MODIFIED}}", hpf)
    hpf = re.sub(r"(<opf:meta name=\"date\" content=\"text\">)[^<]*", r"\g<1>{{DATEKO}}", hpf)
    hpf = re.sub(r"(<opf:meta name=\"creator\" content=\"text\">)[^<]*", r"\g<1>{{CREATOR}}", hpf)
    sec_item = re.search(r'<opf:item id="section0"[^>]*/>', hpf)
    assert sec_item, "content.hpf에 section0 항목이 없음"
    hpf = hpf[: sec_item.end()] + "{{ITEMS}}" + hpf[sec_item.end():]
    for h in ("{{TITLE}}", "{{CREATED}}", "{{MODIFIED}}", "{{DATEKO}}", "{{CREATOR}}", "{{ITEMS}}"):
        assert h in hpf, f"content.hpf에 {h} 자리가 없음"
    settings = re.sub(r"<ha:CaretPosition [^>]*/>", '<ha:CaretPosition listIDRef="0" paraIDRef="0" pos="0"/>', raw["settings.xml"])

    tpl = {
        "src": "사용자 개인정보보호 교육일지 한글 파일(2026-12-18, 1~12월)에서 뽑은 한 달 쪽 틀과 12달 교육 내용",
        "files": {
            "mimetype": raw["mimetype"],
            "version.xml": raw["version.xml"],
            "Contents/header.xml": raw["Contents/header.xml"],
            "settings.xml": settings,
            "META-INF/container.rdf": raw["META-INF/container.rdf"],
            "META-INF/container.xml": raw["META-INF/container.xml"],
            "META-INF/manifest.xml": raw["META-INF/manifest.xml"],
        },
        "hpf": hpf,
        "secOpen": sec_open,
        "titleFirst": ser(t0),
        "titleNext": ser(t1),
        "titleText": tail,
        "tbl": tbl_xml,
        "bodyP": body_p,
        "photoEmpty": photo_empty,
        "photoPara": photo_para,
        "labels": labels,
        "labelStyle": [cell_paras(cs[(0, 0)])[0].get("paraPrIDRef"), cell_paras(cs[(0, 0)])[0].find(HP + "run").get("charPrIDRef")],
        "cellStyle": cell_style,
        "teacherTail": teacher_tail,
        "placeTail": place_tail,
        "cols": cols,
        "rows": rows,
        "cell": {"w": int(cell_sz.get("width")), "h": int(cell_sz.get("height")),
                 "l": int(cell_m.get("left")), "r": int(cell_m.get("right")), "t": int(cell_m.get("top")), "b": int(cell_m.get("bottom"))},
        "page": page,
        "pp": {k: para_info(head, k) for k in sorted(used_pp, key=int)},
        "cp": {k: char_info(head, k) for k in sorted(used_cp, key=int)},
        "titlePP": t0.get("paraPrIDRef"),
        "titleCP": t0.find(HP + "run").get("charPrIDRef"),
        "months": months,
    }
    js = json.dumps(tpl, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    # 사람 이름·기관 이름이 틀에 남지 않았는지 확인
    for w in secret:
        assert w not in js, f"틀에 이름이 남음: {w}"
    allowed = set(labels) | {""}
    texts = re.findall(r"<hp:t>([^<]*)</hp:t>", "".join([tpl["titleFirst"], tpl["titleNext"], tpl["tbl"], tpl["photoEmpty"]]))
    leftover = [t for t in texts if t not in allowed and not t.startswith("{{")]
    assert not leftover, f"틀에 실제 내용이 남음: {leftover[:10]}"

    html = open(html_path, encoding="utf-8").read()
    start = '<script type="application/json" id="eduTpl">'
    if start in html:
        i = html.index(start) + len(start)
        j = html.index("</script>", i)
        html = html[:i] + js + html[j:]
    else:
        anchor = '<script type="application/json" id="hwpxTpl">'
        a = html.index(anchor)
        b = html.index("</script>", a) + len("</script>")
        html = html[:b] + "\n" + start + js + "</script>" + html[b:]
    open(html_path, "w", encoding="utf-8").write(html)
    print("교육일지 틀을 넣었습니다:", len(js), "글자,", len(months), "달, 제목", repr(tail), "강사 뒷부분", repr(teacher_tail), "장소 뒷부분", repr(place_tail))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
