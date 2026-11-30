"""给 Copernicus 讨论稿 / EGUsphere 预印本补充投稿期刊与见刊信息，原地更新 data.json。
新增字段（可选）：
  target   投稿期刊，如 "Atmospheric Chemistry and Physics (ACP)"（仅 EGUsphere：优先读预印本页面的 Status；
           讨论结束后页面不再写期刊，则按 Crossref group-title 的学科分类格式推断，只用确定的规则）
  pub_url  正式发表版本的 DOI 链接（Crossref relation is-preprint-of）
  pub_venue 正式发表的期刊名
失败一律跳过，不影响其他步骤。用法：python3 tools/egu_status.py [data.json]
"""
import json, os, re, sys, html, urllib.request, concurrent.futures as cf

MAILTO = "atmos-digest@users.noreply.github.com"
UA = {"User-Agent": f"atmos_news/1.0 (mailto:{MAILTO})"}
PRE = re.compile(r"doi\.org/(10\.5194/([a-z]+)-(\d{4})-(\d+))$", re.I)


def get(url, timeout=25):
    import time
    for k in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and k < 3:
                time.sleep(2 + 3 * k); continue
            raise
        except Exception:
            if k < 3:
                time.sleep(2 + 3 * k); continue
            raise


ACP_LAST = re.compile(r"^(Chemistry|Physics) \(")
AMT_MID = {"Remote Sensing", "In Situ Measurement", "Laboratory Measurement", "Data Processing and Information Retrieval",
           "Validation and Intercomparisons", "Instruments and Platforms", "Laboratory Studies"}
BG_PRE = ("Biogeochemistry:", "Ecosystem Ecology:", "Biogeophysics:")
GMD_TOPICS = {"Atmospheric sciences", "Biogeosciences", "Climate and Earth system modeling", "Oceanography",
              "Hydrology", "Cryosphere", "Numerical methods", "Solid earth", "Geophysics"}


def infer_target(gt):
    if not gt:
        return None
    parts = [x.strip() for x in gt.split("/")]
    if len(parts) == 4 and ACP_LAST.match(parts[3]):
        return "Atmospheric Chemistry and Physics (ACP)"
    if len(parts) == 3 and parts[1] in AMT_MID:
        return "Atmospheric Measurement Techniques (AMT)"
    if gt.startswith(BG_PRE):
        return "Biogeosciences (BG)"
    if gt in GMD_TOPICS:
        return "Geoscientific Model Development (GMD)"
    return None


def published(doi):
    m = json.loads(get(f"https://api.crossref.org/works/{doi}?mailto={MAILTO}"))["message"]
    published.gt[doi] = m.get("group-title")
    rel = (m.get("relation") or {}).get("is-preprint-of") or []
    for r in rel:
        if r.get("id-type") == "doi":
            pd = r["id"]
            try:
                pm = json.loads(get(f"https://api.crossref.org/works/{pd}?mailto={MAILTO}"))["message"]
                venue = (pm.get("container-title") or [""])[0]
            except Exception:
                venue = ""
            return "https://doi.org/" + pd, venue
    return None, None
published.gt = {}


def egu_target(year, num):
    t = get(f"https://egusphere.copernicus.org/preprints/{year}/egusphere-{year}-{num}/")
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)))
    m = re.search(r"Status\s*:\s*[^.]{0,200}?review for (?:the journal )?([A-Z][^.]{3,120}?\))", t)
    if m:
        return m.group(1).strip()
    m = re.search(r"Status\s*:\s*[^.]{0,200}?(?:for|in) (?:the journal )?([A-Z][A-Za-z &:-]{3,80}\([A-Z]{2,8}\))", t)
    return m.group(1).strip() if m else None


def work(it):
    m = PRE.search(it.get("url", ""))
    if not m:
        return False
    doi, jr, year, num = m.groups()
    changed = False
    if not it.get("pub_url"):
        try:
            pu, pv = published(doi)
            if pu:
                it["pub_url"] = pu
                if pv:
                    it["pub_venue"] = pv
                changed = True
        except Exception:
            pass
    if jr.lower() == "egusphere" and not it.get("target"):
        try:
            try:
                tg = egu_target(year, num)
            except Exception:
                tg = None
            tg = tg or infer_target(published.gt.get(doi))
            if tg:
                it["target"] = tg
                changed = True
        except Exception:
            pass
    return changed


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data.json")
    d = json.load(open(path, encoding="utf-8"))
    todo = [it for it in d["items"] if PRE.search(it.get("url", "")) and not it.get("pub_url")]
    with cf.ThreadPoolExecutor(3) as ex:
        n = sum(ex.map(work, todo))
    if n:
        json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    allp = [it for it in d["items"] if PRE.search(it.get("url", ""))]
    print(f"egu_status: 讨论稿/预印本 {len(allp)} 篇，本次更新 {n} 篇；已知投稿期刊 {sum(1 for i in allp if i.get('target'))}，已见刊 {sum(1 for i in allp if i.get('pub_url'))}", file=sys.stderr)


if __name__ == "__main__":
    main()
