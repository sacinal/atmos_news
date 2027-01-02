"""检索「火排放 / 中南半岛」专题候选，供人工判断后写入 fire.json。
用法：
  每日增量：python3 tools/fire_candidates.py --from YYYY-MM-DD --out /tmp/fire_cand.json   （出版日期从 FROM 往前回看 60 天）
  首次建库：加 --baseline（高水平期刊 + ACP + GRL 从 2016 年起；其他来源只查近一年）
来源 OpenAlex（题目+摘要）。两条规则：
  A 层 = TOP_ISSN 里的期刊，时间不限；B 层 = 任何来源，只收近一年的。
预筛只做粗筛（题目或摘要要同时碰到主题词），是否收录、放哪一类由任务自己判断。已在 fire.json 或 tools/fire_seen.json（判断过、没收的）里的自动排除。
  判断完后：python3 tools/fire_candidates.py --mark /tmp/fire_cand.json  把这批候选全部记为已判断，下次不再出现。"""
import json, os, re, sys, time, argparse, datetime, urllib.request, urllib.error, urllib.parse

TOP_ISSN = ['0028-0836', '0036-8075', '2375-2548', '2041-1723', '1758-678X', '1752-0894', '0027-8424', '2398-9629',
            '2662-138X', '2095-5138', '2662-4435', '2397-3722', '2397-334X', '2590-3322', '2576-604X', '1680-7316', '0094-8276']
FIRE = ('("biomass burning" OR wildfire OR wildfires OR "forest fire" OR "forest fires" OR "fire emissions" OR "burned area" OR "peat fire" OR "peat fires" '
        'OR "fire activity" OR "fire regime" OR "vegetation fires" OR "landscape fires" OR "residue burning" OR "straw burning" OR "open burning" OR pyrogenic '
        'OR pyrocumulonimbus OR "smoke aerosol" OR "wildland fire" OR "extreme fire" OR "fire carbon" OR "tropical fires" OR "deforestation fires" OR "agricultural fires")')
REG = ('(Indochina OR "Southeast Asia" OR "Southeast Asian" OR Thailand OR Vietnam OR Myanmar OR Laos OR Cambodia OR Mekong OR Indonesia OR Borneo OR Sumatra '
       'OR "Maritime Continent" OR "tropical Asia")')
ATM = '(CO2 OR carbon OR emissions OR fire OR aerosol OR aerosols OR methane OR haze OR ozone OR smoke OR "carbon monoxide" OR photosynthesis)'
EMI = '(emission OR emissions OR carbon OR CO2 OR "carbon monoxide" OR aerosol OR atmospheric OR plume)'
T_FIRE = re.compile(r'\bfires?\b|wildfire|biomass[- ]burning|burned|burning|burnt|smoke|pyrogenic|pyro[cC]|\bhaze\b', re.I)
T_REG = re.compile(r'indochin|south-?\s?east asia|\bASEAN\b|thai|vietnam|viet nam|myanmar|\blaos?\b|lao pdr|cambodia|mekong|indonesia|borneo|sumatra|kalimantan|maritime continent|tropical asia|bangkok|hanoi|chiang mai|malaysia|singapore|philippin', re.I)
T_ATM = re.compile(r'carbon|CO2|CO 2|CO₂|methane|CH4|emission|flux|aerosol|haze|ozone|PM2|PM 2|PM₂|smoke|fire|burn|photosynth|primary prod|atmospher|trace gas|NO2|formaldehyde|isoprene|sink|biomass|peat|deforest|forest loss|air quality|pollution', re.I)
BAD_TYPES = {'peer-review', 'erratum', 'supplementary-materials', 'editorial', 'paratext', 'dataset', 'dissertation', 'book', 'book-chapter', 'other', 'libguides'}

BAD_VENUE = re.compile(r'zenodo|figshare|conference abstracts|dataverse|pangaea|e3s web|iop conference|ebooks', re.I)

def get(params):
    url = 'https://api.openalex.org/works?' + urllib.parse.urlencode(params)
    for k in range(6):
        try:
            return json.load(urllib.request.urlopen(url, timeout=90))
        except urllib.error.HTTPError as ex:
            err = ex
            if ex.code < 500 and ex.code != 429: break
            time.sleep(3 + 4 * k)
        except Exception as ex:
            err = ex; time.sleep(3 + 4 * k)
    raise err

def abstract(w):
    ii = w.get('abstract_inverted_index') or {}
    return ' '.join(k for p, k in sorted((p, k) for k, v in ii.items() for p in v))

def norm(t): return re.sub(r'\W+', '', re.sub(r'<[^>]+>', '', t or '').lower())

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--from', dest='frm'); ap.add_argument('--out'); ap.add_argument('--mark')
    ap.add_argument('--lookback', type=int, default=60); ap.add_argument('--baseline', action='store_true')
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); seenf = os.path.join(root, 'tools', 'fire_seen.json')
    judged = set(json.load(open(seenf))) if os.path.exists(seenf) else set()
    if a.mark:
        new = {c['url'].lower() for c in json.load(open(a.mark, encoding='utf-8'))['candidates']}
        json.dump(sorted(judged | new), open(seenf, 'w'), indent=0)
        print(f'已判断记录 {len(judged)} -> {len(judged | new)}'); return
    if not (a.frm and a.out): ap.error('需要 --from 和 --out')
    frm = datetime.date.fromisoformat(a.frm)
    year_from = (frm - datetime.timedelta(days=365 if a.baseline else a.lookback)).isoformat()
    top_from = '2016-01-01' if a.baseline else year_from
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'fire.json')
    have_u, have_t = set(judged), set()
    if os.path.exists(path):
        d = json.load(open(path, encoding='utf-8'))
        have_u |= {x['url'].lower() for x in d['items']}; have_t = {norm(x['title']) for x in d['items']}
    sel = 'id,doi,title,publication_date,type,primary_location,authorships,abstract_inverted_index,cited_by_count'
    jobs = []
    for i in TOP_ISSN:
        for n, q in (('火', FIRE), ('区域', REG + ' AND ' + ATM)):
            jobs.append(('A', f'{n}@{i}', f'title_and_abstract.search:{q},from_publication_date:{top_from},primary_location.source.issn:{i}'))
    jobs.append(('B', '火+排放', f'title_and_abstract.search:{FIRE} AND {EMI},from_publication_date:{year_from}'))
    jobs.append(('B', '火+区域', f'title_and_abstract.search:{FIRE} AND {REG},from_publication_date:{year_from}'))
    jobs.append(('B', '区域+大气碳', f'title.search:{REG},title_and_abstract.search:{ATM},from_publication_date:{year_from}'))
    out, log = {}, []
    for tier, name, flt in jobs:
        page, n = 1, 0  # 不用 cursor：OpenAlex 的游标翻页需要 API key，page 翻页不需要（上限 1 万条）
        while page:
            time.sleep(0.4)
            try: r = get({'filter': flt, 'per_page': 200, 'page': page, 'select': sel})
            except Exception as ex: log.append(f'FAIL {tier} {name}: {ex}'); break
            for w in r['results']:
                n += 1
                if w['id'] in out:
                    if tier == 'A': out[w['id']]['tier'] = 'A'
                    continue
                title = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', w.get('title') or '')).strip()
                if not title or w.get('type') in BAD_TYPES: continue
                url = w.get('doi') or w['id']
                venue = ((w.get('primary_location') or {}).get('source') or {}).get('display_name') or ''
                if BAD_VENUE.search(venue): continue
                if url.lower() in have_u or norm(title) in have_t: continue
                ab = abstract(w); nf = len(T_FIRE.findall(ab))
                tf, tr, ta = bool(T_FIRE.search(title)), bool(T_REG.search(title)), bool(T_ATM.search(title))
                if not (tf or (tr and ta) or (tier == 'A' and ta and nf >= 3) or (ta and nf >= 3 and T_REG.search(ab))): continue
                au = w.get('authorships') or []
                out[w['id']] = {'title': title, 'url': url, 'date': w.get('publication_date'), 'type': w.get('type'),
                    'venue': venue,
                    'authors': [x['author']['display_name'] for x in au[:3]], 'n_authors': len(au), 'cited': w.get('cited_by_count', 0),
                    'tier': tier, 't_fire': tf, 't_reg': tr, 'region': tr or bool(T_REG.search(ab)), 'abstract': ab[:1800]}
            page = page + 1 if len(r['results']) == 200 and page < 50 else None
            if not page: log.append(f"ok {tier} {name}: {n}/{r['meta']['count']}")
    seen, cands = set(), []
    for c in sorted(out.values(), key=lambda c: (c['tier'], c['type'] == 'preprint', c['date'])):
        k = norm(c['title'])
        if k in seen: continue
        seen.add(k); cands.append(c)
    json.dump({'from': a.frm, 'candidates': cands, 'log': log}, open(a.out, 'w'), ensure_ascii=False, indent=1)
    fails = [l for l in log if l.startswith('FAIL')]
    print(f"{len(cands)} candidates (A {sum(c['tier']=='A' for c in cands)}, 区域 {sum(c['region'] for c in cands)})", file=sys.stderr)
    print('failed: ' + ('; '.join(fails) if fails else 'none'), file=sys.stderr)

if __name__ == '__main__':
    main()
