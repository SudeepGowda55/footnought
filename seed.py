"""Pick real papers and work out the right answers without a model. Writes papers.json (checked in, so runs repeat)."""
import json, random, sys, time, urllib.parse, urllib.request

random.seed(20261222)


def get(url):
    for wait in (0, 5, 20):
        time.sleep(1.1 + wait)  # Crossref allows 1 anonymous request per second
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "footnought/0.1"}), timeout=40))
        except Exception as e:
            print("  retry", url[:90], e, file=sys.stderr)
    return None


def day(parts):
    y, m, d = (list(parts) + [None, None])[:3]
    return f"{y:04d}" + (f"-{m:02d}" if m else "") + (f"-{d:02d}" if d else "")


def retractions(dois):
    """{doi: earliest retraction date} for the retracted ones, asked in small batches with rows set."""
    out = {}
    for i in range(0, len(dois), 15):
        q = ",".join("doi:" + urllib.parse.quote(d, safe="") for d in dois[i:i + 15])
        r = get(f"https://api.crossref.org/works?filter={q}&rows=100&select=DOI,updated-by")
        for it in r["message"]["items"] if r else []:
            ds = [day(u["updated"]["date-parts"][0]) for u in it.get("updated-by", []) if u["type"] == "retraction"]
            if ds:
                out[it["DOI"].lower()] = min(ds)
    return out


def paper(doi):
    r = get("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe=""))
    if not r:
        return None
    m = r["message"]
    refs = m.get("reference", [])
    pub = (m.get("published") or {}).get("date-parts", [[None]])[0]
    if m["type"] != "journal-article" or not 8 <= len(refs) <= 45 or len(pub) < 2 or m.get("updated-by"):
        return None
    dois = sorted({x["DOI"].lower() for x in refs if x.get("DOI")})
    if len(dois) < 6:
        return None
    ret, p = retractions(dois), day(pub)
    # A retraction in the same month as publication has no clear before/after answer.
    if any(d[:7] == p[:7] or len(d) < 7 for d in ret.values()):
        return None
    return {"doi": m["DOI"].lower(), "published": p, "refs": len(refs), "refs_with_doi": len(dois),
            "retracted": ret, "already": sorted(d for d, t in ret.items() if t[:7] < p[:7])}


def main():
    out, seen = [], set()
    while sum(bool(p["retracted"]) for p in out) < 22:
        batch = get("https://api.crossref.org/works?filter=update-type:retraction&sample=60&select=DOI,update-to")
        for it in batch["message"]["items"]:
            d = it["update-to"][0]["DOI"].lower()
            w = get(f"https://api.openalex.org/works/doi:{urllib.parse.quote(d)}?select=id,cited_by_count")
            if not w or w["cited_by_count"] < 5:
                continue
            c = get(f"https://api.openalex.org/works?filter=cites:{w['id'].split('/')[-1]},type:article&select=doi&per-page=25")
            cands = [x["doi"][16:].lower() for x in (c or {}).get("results", []) if x.get("doi")]
            for x in random.sample(cands, min(3, len(cands))):
                if x in seen:
                    continue
                seen.add(x)
                p = paper(x)
                if p and p["retracted"]:
                    out.append(p); print(len(out), p["doi"], p["refs"], p["retracted"], flush=True)
                    json.dump(out, open("papers.json", "w"), indent=1)
                    break
            if sum(bool(p["retracted"]) for p in out) >= 22:
                break
    while len(out) < 32:  # papers with a clean list, so "none" is sometimes the right answer
        for it in get("https://api.crossref.org/works?filter=type:journal-article,has-references:true,from-pub-date:2012&sample=40&select=DOI")["message"]["items"]:
            p = paper(it["DOI"])
            if p and not p["retracted"]:
                out.append(p); print(len(out), p["doi"], p["refs"], "clean", flush=True)
                json.dump(out, open("papers.json", "w"), indent=1)
            if len(out) >= 32:
                break
    random.shuffle(out)
    json.dump(out, open("papers.json", "w"), indent=1)


main()
