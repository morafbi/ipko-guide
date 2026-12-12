"""Daily updater for ipko_en.json - ALL channels except DigitAlb (169 ch).
Keeps existing 9 DigitAlb logic (stargate high-accuracy + XMLTV fallback),
adds remaining AL1 guide channels via same conservative TMDB fallback.
Incremental: MAX_NEW_PER_RUN limits TMDB calls so daily workflow never times out.
File is never truncated, existing pairs kept.
Stdlib only.
"""
import gzip
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

CHANNELS_STARGATE = [
    "FILMHITSHD", "FILMAKSION", "FILMKOMEDI", "FILMAUTOR",
    "GOLDHD", "MAXHD", "FAMILYHD", "FILMTHRILLER", "FILMDRAME",
]

# DigitAlb 9 already covered - excluded below
DIGITALB_XML = {
    "Film.Hits.HD.al", "Film.Aksion.al", "Film.Komedi.al", "Film.Autor.al",
    "Gold.HD.al", "Max.HD.al", "Family.HD.al", "Film.Thriller.al", "Film.Drame.al",
}

# All remaining AL1 channels (169) - everything except DigitAlb film bouquet
CHANNELS_XML = [
    "21.Junior.al", "21.Plus.al", "21.Popullore.al", "24.TV.al", "3.Plus.al",
    "A.Haber.al", "A.News.al", "A.Para.al", "A.Spor.al", "A2.CNN.al", "A2.al",
    "ALB.UK.TV.al", "ATD.TV.al", "ATV.al", "Alsat.M.al", "BBF.al", "Bang.Bang.al",
    "Beat.TV.al", "Bubble.al", "Click.TV.al", "Club.TV.al", "Cufo.al", "DTV.al",
    "Doku.1.al", "Doku.2.al", "Dorcel.XXX.al", "Dream.Porn.al", "Dream.Turk.al",
    "E.-TV.al", "EXP.Histori.al", "EXP.Shkence.al", "Elrodi.al", "Episode.al",
    "Eroxxx.al", "Euro.D.al", "Euro.Star.al", "EuroFilm.al", "Euronews.Albania.al",
    "Fax.News.al", "Ferma.VIP.AL.1.al", "Ferma.VIP.AL.2.al", "First.Channel.al",
    "Folk.+.al", "France.24.al", "Gurmania.al", "Haber.Turk.al", "Halk.TV.al",
    "IPKO.Promo.al", "Junior.TV.al", "K-Sport.1.al", "K-Sport.2.al", "K-Sport.3.al",
    "K-Sport.4.al", "KB.Peja.al", "KTV.al", "Kanal.10.al", "Kanal.7.al",
    "KanalD.Drama.al", "Kanali.7.al", "Kids.al", "Kino.1.al", "Kino.2.al", "Kino.3.al",
    "Klan.Kosova.al", "Klan.Music.al", "Klan.News.al", "Klan.Plus.al", "Klan.al",
    "Life.HD.al", "Living.HD.al", "Muse.al", "My.Music.al", "NTV.al", "Novelas.al",
    "PRO1.al", "Peace.TV.al", "Positive.Gold.al", "Power.Turk.al", "Premiere.1.al",
    "Premiere.2.al", "Premiere.3.al", "Premiere.4.al", "Premium.Channel.al",
    "Prime.TV.al", "Prince.Kids.al", "RTK.1.al", "RTK.2.al", "RTK.3.al", "RTK.4.al",
    "RTSH.1.al", "RTSH.24.al", "RTSH.3.al", "RTSH.Muzike.al", "RTSH.Plus.al",
    "RTSH.Shqip.al", "RTV.21.al", "Show.Maxx.al", "Show.Turk.al", "Sky.360.al",
    "Smile.al", "Sofia.al", "Sport.1.al", "Sport.2.al", "Sport.3.al", "Sport.4.al",
    "Sport.5.al", "Sport.6.al", "Star.Life.al", "Star.Movies.al", "Star.Plus.TV.al",
    "Star.al", "Stinet.al", "Suite.al", "SuperSport.1.al", "SuperSport.2.al",
    "SuperSport.3.al", "SuperSport.4.al", "SuperSport.5.al", "SuperSport.6.al",
    "SuperSport.7.al", "Syri.TV.al", "T.HD.al", "T7.al", "TGRT.Belgesel.al",
    "TGRT.EU.al", "TGRT.Haber.al", "TOP.Channel.al", "TOP.News.al", "TRT.1.al",
    "TRT.Belgesel.al", "TRT.Cocuk.al", "TRT.Haber.al", "TRT.MUZIK.al", "TRT.Spor.al",
    "TRT.Turk.al", "TRT.World.al", "TV.4.al", "TV.Arta.al", "TV.Dukagjini.al",
    "TV.Festina.al", "TV.Llapi.al", "TV.Mitrovica.al", "TV.Puls.al",
    "TV.Syri.Vision.al", "TV8-Int.al", "Tao.Tao.al", "TeVe.1.al", "Terra.HD.al",
    "Travelingo.al", "Tring.Action.HD.al", "Tring.Classics.al", "Tring.Collection.al",
    "Tring.Comedy.al", "Tring.Family.al", "Tring.Fantasy.al", "Tring.History.al",
    "Tring.Kids.al", "Tring.Life.al", "Tring.Originals.al", "Tring.Planet.al",
    "Tring.Series.al", "Tring.Shqip.al", "Tring.Super.HD.al", "Tring.Tring.al",
    "Tring.World.al", "Turkish.Stories.al", "Ulke.TV.al", "Vizion.+.HD.al", "Zico.TV.al",
] + sorted(list(DIGITALB_XML))

# film-first priority so movie channels resolve first each run
PRIORITY_SUBSTR = ("tring.", "kino.", "premiere.", "star.movies", "star.", "eurofilm", "film.", "novelas", "kanald")
MAX_NEW_PER_RUN = 120

STARGATE = "https://stargate.ipko.tv/api/titan.tv.WebEpg/GetWebEpgData"
AL1 = "https://epgshare01.online/epgshare01/epg_ripper_AL1.xml.gz"
TR = ("https://translate.googleapis.com/translate_a/single"
      "?client=gtx&sl=sq&tl=en&dt=t&q=")
TMDB = "https://api.themoviedb.org/3"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
BUILTIN_KEY = "1f834eb425728133b9a2c1c0c82980eb"
MANUAL = {
    "Nou fo": ("Raging Fire", 2021, "7.1/10"),
    "Su ren te gong": ("The Rookies", 2019, "5.3/10"),
}
NAME_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b")

def tmdb_key():
    k = os.environ.get("TMDB_API_KEY", "").strip()
    if k:
        return k
    try:
        with open(os.path.join(".github", "workflows", "Secrets"), encoding="utf-8") as f:
            k = f.read().strip()
            if len(k) >= 32:
                return k
    except OSError:
        pass
    return BUILTIN_KEY

def get_json(url, body=None, timeout=25):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if data:
        headers.update({
            "Content-Type": "application/json",
            "Origin": "https://ipko.tv",
            "Referer": "https://ipko.tv/tv-guide",
            "X-Requested-With": "XMLHttpRequest",
        })
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def tmdb(path, key):
    with urllib.request.urlopen(
        urllib.request.Request(
            f"{TMDB}{path}{'&' if '?' in path else '?'}"
            f"api_key={key}&language=en-US", headers={"User-Agent": UA}), timeout=20) as r:
        return json.load(r)

def translate(text):
    try:
        with urllib.request.urlopen(TR + urllib.parse.quote(text), timeout=15) as r:
            j = json.load(r)
            return "".join(s[0] for s in j[0] if s and s[0]).strip()
    except Exception:
        return ""

def vote_str(v):
    return f"{round(float(v), 1)}/10" if v not in (None, "") else ""

def year_of(item, fallback=""):
    rd = item.get("release_date") or item.get("first_air_date") or ""
    if len(rd) >= 4 and rd[:4].isdigit():
        return int(rd[:4])
    try:
        return int(str(fallback)[:4])
    except (ValueError, TypeError):
        return ""

def enrich_original(al, orig, year, key):
    if orig in MANUAL:
        en, y, imdb = MANUAL[orig]
        return {"al": al, "en": en, "year": y, "imdb": imdb}
    best = None
    for ep in ("search/movie", "search/tv", "search/multi"):
        try:
            res = tmdb(f"/{ep}?query={urllib.parse.quote(orig)}" + (f"&year={int(str(year)[:4])}" if ep == "search/movie" and str(year)[:4].isdigit() else ""), key)
            if res.get("results"):
                def score(it):
                    s = float(it.get("popularity", 0))
                    rd = (it.get("release_date") or it.get("first_air_date") or "")
                    if str(year) and str(year) in rd:
                        s += 100
                    q = orig.lower()
                    if ((it.get("original_title") or it.get("original_name") or "").lower() == q or (it.get("title") or it.get("name") or "").lower() == q):
                        s += 200
                    return s
                best = sorted(res["results"], key=score, reverse=True)[0]
                break
        except Exception as e:
            print(f"WARN tmdb {orig}: {e}")
        time.sleep(1)
    if best is None:
        if orig != al:
            return enrich_original(al, al, year, key)
        return {"al": al, "en": orig, "year": year, "imdb": ""}
    title = best.get("title") or best.get("name") or orig
    return {"al": al, "en": title, "year": year_of(best, year), "imdb": vote_str(best.get("vote_average"))}

def cast_names(desc):
    out = []
    for m in NAME_RE.finditer(desc or ""):
        n = m.group(1)
        if n not in out and len(n.split()) <= 3:
            out.append(n)
        if len(out) >= 4:
            break
    return out[:2]

def enrich_fallback(al, desc, year, key, gloss_cache):
    names = cast_names(desc)
    cands = []
    for name in names:
        try:
            pr = tmdb(f"/search/person?query={urllib.parse.quote(name)}", key).get("results", [])
        except Exception:
            continue
        pid = next((p["id"] for p in pr if p.get("name", "").lower() == name.lower()), None)
        if pid is None:
            continue
        for kind, ykey in (("movie", "primary_release_year"), ("tv", "first_air_date_year")):
            try:
                dr = tmdb(f"/discover/{kind}?with_cast={pid}"
                          f"&{ykey}={int(str(year)[:4])}", key)
                cands += [(f"{kind}:{x['id']}", x) for x in dr.get("results", [])]
            except Exception:
                continue
            time.sleep(0.2)
        if cands:
            break
    uniq = {k: v for k, v in cands}.values()
    uniq = list(uniq)
    if len(uniq) == 1:
        b = uniq[0]
        title = b.get("title") or b.get("name") or ""
        if title:
            return {"al": al, "en": title, "year": year_of(b, year), "imdb": vote_str(b.get("vote_average"))}
    if al not in gloss_cache:
        gloss_cache[al] = translate(al)
        time.sleep(0.2)
    gloss = gloss_cache.get(al, "")
    if gloss:
        try:
            res = tmdb(f"/search/movie?query={urllib.parse.quote(gloss)}", key).get("results", [])
        except Exception:
            res = []
        same_year = [x for x in res if str(year) in (x.get("release_date") or "")]
        if len(same_year) == 1:
            b = same_year[0]
            surnames = {n.split()[-1].lower() for n in names}
            try:
                kind = ("tv" if b.get("name") and not b.get("title") else "movie")
                cr = tmdb(f"/{kind}/{b['id']}/credits", key)
                cast = ([c.get("name", "") for c in cr.get("cast", [])] + [c.get("name", "") for c in cr.get("crew", [])])
                if any(s in c.lower() for s in surnames for c in cast):
                    return {"al": al, "en": b.get("title") or b.get("name") or gloss, "year": year_of(b, year), "imdb": vote_str(b.get("vote_average"))}
            except Exception:
                pass
    return None

def _norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(s.split())


def _sim(a, b):
    import difflib
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def resolve_tmdb(al, desc, year, key):
    """Conservative second pass for XMLTV-only titles (cast + year + title check)."""
    y = str(year or "")[:4]
    en = translate(al) or al
    cands = {}
    for path in ("search/movie", "search/tv"):
        params = {"query": en}
        if y.isdigit():
            params["year" if path == "search/movie" else "first_air_date_year"] = y
        try:
            for r in tmdb(f"/{path}?" + urllib.parse.urlencode(params), key).get("results", []):
                cands[(r.get("media_type", "movie"), r["id"])] = r
        except Exception:
            pass
    ns = cast_names(desc)
    for nm in ns[:2]:
        try:
            pr = tmdb(f"/search/person?query={urllib.parse.quote(nm)}", key).get("results", [])
        except Exception:
            continue
        pid = next((p["id"] for p in pr if _norm(p.get("name", "")) == _norm(nm)), None)
        if pid is None:
            continue
        for kind, ykey in (("movie", "primary_release_year"), ("tv", "first_air_date_year")):
            params = {"with_cast": pid}
            if y.isdigit():
                params[ykey] = y
            try:
                for r in tmdb(f"/discover/{kind}?" + urllib.parse.urlencode(params), key).get("results", []):
                    cands[(kind, r["id"])] = r
            except Exception:
                pass
    best = None
    for (kind, mid), r in cands.items():
        t = r.get("title") or r.get("name") or ""
        ot = r.get("original_title") or r.get("original_name") or ""
        rd = (r.get("release_date") or r.get("first_air_date") or "")[:4]
        ts = max(_sim(en, t), _sim(en, ot), _sim(al, t))
        ym = 1 if (y.isdigit() and rd.isdigit() and abs(int(rd) - int(y)) <= 1) else 0
        cast, director = [], []
        try:
            cr = tmdb(f"/{kind}/{mid}/credits", key)
            cast = [c.get("name", "") for c in (cr.get("cast") or [])[:12]]
            director = [c.get("name", "") for c in (cr.get("crew") or []) if c.get("job") == "Director"]
        except Exception:
            pass
        co = 0
        for nm in ns:
            if _norm(nm) in [_norm(c) for c in cast] or _norm(nm) in [_norm(c) for c in director]:
                co += 1
        score = ts + 0.5 * ym + 0.6 * min(co, 2)
        if best is None or score > best[0]:
            best = (score, ts, ym, co, t or ot)
    if not best:
        return None
    _, ts, ym, co, t = best
    if not t:
        return None
    if (co >= 1 and ym and ts >= 0.75) or (ts >= 0.94 and ym) or (ts >= 0.985):
        return t
    return None


def fetch_stargate():
    now = int(time.time())
    seen = {}
    ok = 0
    for ch in CHANNELS_STARGATE:
        try:
            j = get_json(STARGATE, {"ch_ext_id": ch, "from": now - 7200, "to": now + 93600})
            shows = j.get("shows", []) or []
            ok += 1
        except Exception as e:
            print(f"WARN stargate {ch}: {e}")
            continue
        for s in shows:
            al = (s.get("title") or "").strip()
            en = (s.get("original_title") or "").strip()
            if al and en and al not in seen:
                seen[al] = (en, s.get("year", ""))
    return seen if ok >= 5 and len(seen) >= 30 else {}

def fetch_xmltv():
    req = urllib.request.Request(AL1, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = gzip.GzipFile(fileobj=io.BytesIO(r.read())).read()
    root = ET.fromstring(raw)
    now = time.time()
    out = {}
    for pg in root.iter("programme"):
        if pg.get("channel") not in CHANNELS_XML:
            continue
        try:
            start = time.mktime(time.strptime(pg.get("start")[:14], "%Y%m%d%H%M%S"))
        except (TypeError, ValueError):
            continue
        if not (now - 7200 <= start <= now + 2 * 86400):
            continue
        t = pg.findtext("title") or ""
        d = pg.findtext("desc") or ""
        y = (pg.findtext("date") or "").strip()[:4]
        t = " ".join(t.split())
        if t and t not in out:
            out[t] = (" ".join(d.split()), int(y) if y.isdigit() else "", pg.get("channel"))
    return out

def main():
    key = tmdb_key()
    with open("ipko_en.json", encoding="utf-8") as f:
        live = json.load(f)["pairs"]
    have = {p["al"] for p in live}
    new_pairs = {}
    sg = fetch_stargate()
    if sg:
        print(f"stargate OK: {len(sg)} titles (high-accuracy path)")
        for al, (en0, y) in sorted(sg.items()):
            if al in have or al in new_pairs:
                continue
            try:
                y = int(str(y)[:4])
            except (ValueError, TypeError):
                y = ""
            new_pairs[al] = enrich_original(al, en0, y, key)
            time.sleep(0.2)
    else:
        print("stargate blocked/empty -> XMLTV fallback path")
    try:
        xml = fetch_xmltv()
    except Exception as e:
        print(f"WARN xmltv unavailable: {e}")
        xml = {}
    print(f"xmltv programmes (48h, {len(CHANNELS_XML)}ch): {len(xml)}")
    SKIP = {"film aksion", "film komedi", "film drame", "film thriller", "film autor", "film hits", "film familjar"}
    missing = {a: v for a, v in xml.items() if a not in have and a not in new_pairs
               and len(a) > 2 and any(c.isalpha() for c in a)
               and a.strip().lower() not in SKIP and (v[0] or v[1])}
    print(f"missing titles to resolve: {len(missing)}")
    # film-first priority
    def prio(k):
        kl = k.lower()
        if xml.get(k, ("", "", ""))[2] in DIGITALB_XML:
            return 0
        return 1 if any(s in kl for s in PRIORITY_SUBSTR) else 2
    # sort: film channels first, then alphabetical; cap per run
    items = sorted(missing.items(), key=lambda kv: (prio(kv[0]), kv[0]))[:MAX_NEW_PER_RUN]
    print(f"processing capped {len(items)}/{len(missing)} this run")
    gloss_cache = {}
    for al, (desc, y, ch) in items:
        r = enrich_fallback(al, desc, y, key, gloss_cache)
        if not r and ch in DIGITALB_XML:
            t = resolve_tmdb(al, desc, y, key)
            if t:
                r = {"al": al, "en": t, "year": y, "imdb": ""}
                try:
                    res = tmdb(f"/search/movie?query={urllib.parse.quote(t)}&year={y}", key).get("results", [])
                    if res and res[0].get("vote_average"):
                        r["imdb"] = f"{round(float(res[0]['vote_average']), 1)}/10"
                except Exception:
                    pass
        if r:
            print(f"ADD {al} -> {r['en']} ({r['year']})")
            new_pairs[al] = r
        time.sleep(0.2)
    idx = {p["al"]: i for i, p in enumerate(live)}
    added = updated = 0
    for al, c in new_pairs.items():
        if al in idx:
            i = idx[al]
            if live[i]["en"] != c["en"]:
                print(f"UPDATE {al}: '{live[i]['en']}' -> '{c['en']}'")
                updated += 1
            live[i]["en"] = c["en"]
            if c["year"]:
                live[i]["year"] = c["year"]
            if c["imdb"]:
                live[i]["imdb"] = c["imdb"]
        else:
            live.append(c)
            added += 1
    dedup = {}
    for p in live:
        dedup[p["al"]] = p
    with open("ipko_en.json", "w", encoding="utf-8") as f:
        json.dump({"pairs": list(dedup.values())}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"done: added={added} updated={updated} total={len(dedup)}")

if __name__ == "__main__":
    main()
