#!/usr/bin/env python3
"""Krzywe utrzymania i statystyki każdego filmu kanału, do pilota „symulatora widza” (repozytorium mapy).

Uruchamiany tylko ręcznie przez workflow `retention.yml` (te same sekrety co update_stats.py: YT_CLIENT_ID,
YT_CLIENT_SECRET, YT_REFRESH_TOKEN z zakresem yt-analytics.readonly, YT_API_KEY). Zapisuje jeden plik JSON
(--out), który workflow szyfruje kluczem publicznym (scripts/retention_pub.pem) przed wysłaniem jako artefakt:
repozytorium jest publiczne, a klucz prywatny jest tylko na komputerze autora. Do logów idą wyłącznie liczby
zapytań i błędów, nigdy dane.

Dla każdego filmu (YouTube Analytics API, od CHANNEL_START do wczoraj):
  - retention: audienceWatchRatio, relativeRetentionPerformance (i startedWatching/stoppedWatching, jeśli API
    je da) po elapsedVideoTimeRatio, wszystkie wyświetlenia oraz osobno ruch organiczny (audienceType==ORGANIC);
  - totals: wyświetlenia, minuty, średni czas i odsetek oglądania, polubienia, udostępnienia, komentarze,
    subskrypcje, dodania do playlist;
  - traffic, devices, subscribed: wyświetlenia i minuty po źródle ruchu, urządzeniu i statusie subskrypcji;
plus z Data API: tytuł, data publikacji, długość.

    python3 scripts/fetch_retention.py --out out/retention.json
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_stats import CHANNEL_START, access_token, analytics, data_api  # noqa: E402

TOTALS = ('views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,dislikes,shares,comments,'
          'subscribersGained,subscribersLost,videosAddedToPlaylists,videosRemovedFromPlaylists')


def try_query(errors, key, *args, **kw):
    try:
        return analytics(*args, **kw)
    except HTTPError as e:
        errors[key] = errors.get(key, 0) + 1
        return {"error": e.code}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True, type=Path)
    a = ap.parse_args()
    end = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    tok = access_token()
    errors = {}
    vids = analytics(tok, CHANNEL_START, end, 'views', 'video', sort='-views', max_results=200)
    ids = [r[0] for r in vids.get('rows', [])]
    meta = {}
    for i in range(0, len(ids), 50):
        for it in data_api('videos', {'part': 'snippet,contentDetails', 'id': ','.join(ids[i:i + 50])}).get('items', []):
            meta[it['id']] = {'title': it['snippet']['title'], 'published': it['snippet']['publishedAt'],
                              'duration': it['contentDetails']['duration']}
    out = {'end': end, 'start': CHANNEL_START, 'videos': {}}
    for vid in ids:
        f = f'video=={vid}'
        rec = {'meta': meta.get(vid, {})}
        ret = try_query(errors, 'retention_full', tok, CHANNEL_START, end,
                        'audienceWatchRatio,relativeRetentionPerformance,startedWatching,stoppedWatching',
                        'elapsedVideoTimeRatio', filters=f)
        if 'error' in ret:
            ret = try_query(errors, 'retention', tok, CHANNEL_START, end, 'audienceWatchRatio,relativeRetentionPerformance',
                            'elapsedVideoTimeRatio', filters=f)
        rec['retention'] = ret
        rec['retention_organic'] = try_query(errors, 'retention_organic', tok, CHANNEL_START, end,
                                             'audienceWatchRatio,relativeRetentionPerformance', 'elapsedVideoTimeRatio',
                                             filters=f + ';audienceType==ORGANIC')
        rec['totals'] = try_query(errors, 'totals', tok, CHANNEL_START, end, TOTALS, filters=f)
        rec['traffic'] = try_query(errors, 'traffic', tok, CHANNEL_START, end, 'views,estimatedMinutesWatched',
                                   'insightTrafficSourceType', filters=f)
        rec['devices'] = try_query(errors, 'devices', tok, CHANNEL_START, end, 'views,estimatedMinutesWatched',
                                   'deviceType', filters=f)
        rec['subscribed'] = try_query(errors, 'subscribed', tok, CHANNEL_START, end,
                                      'views,estimatedMinutesWatched,averageViewDuration', 'subscribedStatus', filters=f)
        out['videos'][vid] = rec
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False), 'utf-8')
    # only counts in the log: the repository is public
    print(f'fetch_retention: {len(ids)} videos; failed queries by kind: {errors or "none"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
