"""检索新的 DQ-1（大气一号）相关论文候选，供每日任务人工判断后写入 dq1.json。
用法：python3 tools/dq1_candidates.py --from YYYY-MM-DD --out /tmp/dq1_cand.json
按 OpenAlex 题目+摘要检索 DQ-1 各种名称与载荷名（出版日期从 FROM 往前回看 120 天），自动排除 dq1.json 里已有的 DOI。
只做检索和去重，是否收录、放哪一类由任务自己判断。"""
import json, os, re, sys, time, argparse, datetime, urllib.request, urllib.error, urllib.parse

TERMS = [
    '"DQ-1" AND (satellite OR lidar OR XCO2 OR CO2 OR aerosol OR polarimeter OR cloud OR spaceborne)',
    '"Daqi-1"', '"DaQi-1"', '"Da Qi-1"', '"Daqi 1"', '"DQ1" AND (satellite OR lidar OR XCO2)',
    '"Atmospheric Environment Monitoring Satellite"',
    '"AEMS" AND (satellite OR lidar OR spaceborne) AND (aerosol OR CO2 OR XCO2 OR cloud OR polarization OR NO2)',
    '"ACDL" AND (lidar OR satellite OR spaceborne)',
    '"Aerosol and Carbon Detection Lidar"', '"Aerosol and Carbon Dioxide Detection Lidar"', '"Aerosol and Carbon Dioxide Lidar"',
    '"IPDA" AND (spaceborne OR satellite) AND (CO2 OR XCO2)',
    '"POSP" AND (polarimeter OR polarization OR aerosol)', '"Particulate Observing Scanning Polarimeter"',
    '"EMI-II"', '"EMI-2" AND (satellite OR NO2 OR trace)', '"DPC-II"', '"DPC-3"',
    '"DPC-2" AND (polarization OR aerosol OR satellite)', '"Wide Swath Imager" AND (DQ OR AEMS OR Daqi)',
    '"大气一号"', '"大气环境监测卫星"',
]
KEY = re.compile(r'DQ-?1\b|DQ01|Daqi|Da Qi|DaQi|Atmospheric Environment Monitoring Satellite|\bAEMS\b|\bACDL\b|大气一号|大气环境监测卫星|DPC-3', re.I)
GF = re.compile(r'GF-?5 ?\(?0?2\)?|GF-?5B|Gaofen-?5 ?\(?0?2|Gaofen-?5B', re.I)
BAD_TYPES = {'peer-review', 'erratum', 'supplementary-materials', 'editorial', 'paratext'}

def get(url):
    for k in range(3):
        try:
            return json.load(urllib.request.urlopen(url, timeout=60))
        except urllib.error.HTTPError as ex:
            if ex.code < 500 and ex.code != 429: raise
            err = ex; time.sleep(2 + 3 * k)
        except Exception as ex:
            err = ex; time.sleep(2 + 3 * k)
    raise err

def abstract(w):
    ii = w.get('abstract_inverted_index') or {}
    return ' '.join(k for p, k in sorted((p, k) for k, v in ii.items() for p in v))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--from', dest='frm', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--lookback', type=int, default=120, help='出版日期往前回看的天数（OpenAlex 免费接口不能按收录日期筛，收录常晚于出版）')
    a = ap.parse_args()
    pub_from = (datetime.date.fromisoformat(a.frm) - datetime.timedelta(days=a.lookback)).isoformat()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = json.load(open(os.path.join(here, 'dq1.json'), encoding='utf-8'))
    have = {it['url'].lower() for it in d['items'] + d.get('datasets', [])}
    have_t = {re.sub(r'\W+', '', it['title'].lower()) for it in d['items']}
    seen, cands, log = set(), [], []
    for t in TERMS:
        page = 1
        while page:
            time.sleep(0.4)
            q = urllib.parse.urlencode({'filter': f'title_and_abstract.search:{t},from_publication_date:{pub_from}', 'per-page': 200, 'page': page})
            try:
                r = get('https://api.openalex.org/works?' + q)
            except Exception as ex:
                log.append(f'FAIL {t}: {ex}'); break
            log.append(f'ok {t} page{page}: {len(r["results"])}')
            for w in r['results']:
                if w['id'] in seen: continue
                seen.add(w['id'])
                if w.get('type') in BAD_TYPES: continue
                doi = (w.get('doi') or w['id']).lower()
                title = w.get('title') or ''
                if doi in have or re.sub(r'\W+', '', title.lower()) in have_t: continue
                ab = abstract(w); txt = title + ' ' + ab
                au = w.get('authorships') or []
                cands.append({
                    'title': title, 'url': w.get('doi') or w['id'], 'date': w.get('publication_date'),
                    'type': w.get('type'), 'venue': ((w.get('primary_location') or {}).get('source') or {}).get('display_name', ''),
                    'authors': [x['author']['display_name'] for x in au[:4]] + (['…'] if len(au) > 4 else []),
                    'mentions_dq1': bool(KEY.search(txt)), 'mentions_gf5b': bool(GF.search(txt)), 'abstract': ab[:1500],
                })
            page = page + 1 if len(r['results']) == 200 and page < 5 else None
    cands.sort(key=lambda c: (not c['mentions_dq1'], c['title']))
    json.dump({'from': a.frm, 'candidates': cands, 'log': log}, open(a.out, 'w'), ensure_ascii=False, indent=1)
    fails = [l for l in log if l.startswith('FAIL')]
    print(f'{len(cands)} candidates ({sum(c["mentions_dq1"] for c in cands)} mention DQ-1)', file=sys.stderr)
    print('failed: ' + ('; '.join(fails) if fails else 'none'), file=sys.stderr)

if __name__ == '__main__':
    main()
