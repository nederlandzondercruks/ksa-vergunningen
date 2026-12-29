"""Controleert het overzicht van vergunningen voor online kansspelen (data/vergunningen.json) tegen de berichten van de KSA.

Elke rij is een gebeurtenis (vergunning verleend, vervolgvergunning, ingetrokken, geweigerd) met een bron_url op
kansspelautoriteit.nl en een controle_zin die op die pagina moet staan. Het programma leest de pagina's, zoekt de zin en
schrijft het resultaat naar data/status.json. Het wijzigt data/vergunningen.json alleen met --nieuwe-rijen, en dan alleen
door rijen toe te voegen voor een nieuw bericht dat één houder en een verleende vergunning noemt; een mens vult merken en
geldigheid aan en leest alle andere berichten.

Gebruik:
  python -I scripts/bijwerken.py --valideer                 opbouw controleren, zonder netwerk
  python -I scripts/bijwerken.py --controleer               bronnen lezen en data/status.json schrijven
  python -I scripts/bijwerken.py --controleer --map <map>   opgeslagen pagina's (map met _log.tsv) lezen in plaats van het web
  python -I scripts/bijwerken.py --csv                      data/vergunningen.csv opnieuw maken
  python -I scripts/bijwerken.py --controleer --nieuwe-rijen  ook de nieuwslijst van de KSA lezen: een bericht met één houder en een
                                                            verleende vergunning wordt een rij (merken en geldigheid leeg, met een
                                                            opmerking); andere berichten over vergunningen worden als KANDIDAAT
                                                            gemeld voor een mens

Alleen de standaardbibliotheek. Hoogstens 1 verzoek per seconde, een eigen User-Agent, robots.txt gevolgd. Een site die
geautomatiseerd lezen verbiedt, lezen we niet.
"""
import argparse
import csv
import datetime as dt
import html
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
USER_AGENT = "ocz-ksa-vergunningen/1.0 (open timeline of Dutch online gambling licences; https://onlinecasinozondercruks.io/ksa-vergunningen-tijdlijn/)"
MIN_INTERVAL = 3.0  # kansspelautoriteit.nl: hoogstens een verzoek per 3 seconden
HOST = "kansspelautoriteit.nl"
GEBEURTENISSEN = {"verleend", "vervolgvergunning_verleend", "ingetrokken_eigen_verzoek", "geweigerd_beslissing_bevestigd"}
DATUMSOORTEN = {"ingang", "bekendgemaakt"}
VELDEN = ["id", "datum", "datum_soort", "gebeurtenis", "houder", "merken", "domeinen", "geldig_van", "geldig_tot", "bron_titel", "bron_url",
          "gepubliceerd_op", "controle_zin", "gelezen_op", "opmerking"]


def is_datum(s, deel=False):
    try:
        dt.date.fromisoformat(s if not deel else s + "-01")
        return True
    except ValueError:
        return False


def valideer(rijen):
    fouten, ids = [], set()
    for r in rijen:
        w = r.get("id", "?")
        for v in VELDEN:
            if v not in r:
                fouten.append("%s: veld %s ontbreekt" % (w, v))
        if w in ids:
            fouten.append("%s: dubbel id" % w)
        ids.add(w)
        if r.get("gebeurtenis") not in GEBEURTENISSEN:
            fouten.append("%s: onbekende gebeurtenis" % w)
        if r.get("datum_soort") not in DATUMSOORTEN:
            fouten.append("%s: onbekende datum_soort" % w)
        for v in ("datum", "gepubliceerd_op", "gelezen_op"):
            if not is_datum(r.get(v, "")):
                fouten.append("%s: %s is geen datum" % (w, v))
        for v in ("geldig_van", "geldig_tot"):
            x = r.get(v, "")
            if x and not (is_datum(x) or (re.fullmatch(r"\d{4}-\d\d", x) and is_datum(x, True))):
                fouten.append("%s: %s is geen datum of maand" % (w, v))
        if r.get("geldig_van") and r.get("geldig_tot") and r["geldig_van"] > r["geldig_tot"]:
            fouten.append("%s: geldig_van ligt na geldig_tot" % w)
        if not r.get("houder"):
            fouten.append("%s: houder ontbreekt" % w)
        u = r.get("bron_url", "")
        if urllib.parse.urlparse(u).netloc != HOST or not u.startswith("https://"):
            fouten.append("%s: bron_url niet op %s" % (w, HOST))
        if not r.get("controle_zin"):
            fouten.append("%s: controle_zin ontbreekt" % w)
        if r.get("gepubliceerd_op", "") > r.get("gelezen_op", "9"):
            fouten.append("%s: gelezen voor publicatie" % w)
    return fouten


def normaal(t):
    t = html.unescape(t).replace("’", "'").replace("‘", "'").replace(" ", " ")
    return " ".join(re.sub(r"<[^>]+>", " ", t).split()).lower()


def zichtbaar(raw):
    return normaal(re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1>", " ", raw))


def controleer_rij(r, lees):
    uit = {"id": r["id"], "bron_url": r["bron_url"]}
    status, tekst = lees(r["bron_url"])
    uit["http"] = status
    if status != 200:
        uit.update(zin_gevonden=False, probleem="bron niet bereikbaar")
        return uit
    uit["zin_gevonden"] = normaal(r["controle_zin"]) in zichtbaar(tekst)
    if not uit["zin_gevonden"]:
        uit["probleem"] = "controle_zin staat niet meer op de pagina: lees de bron opnieuw"
    return uit


def lees_json(pad, standaard):
    p = pathlib.Path(pad)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else standaard


def schrijf_json(pad, waarde):
    pathlib.Path(pad).write_text(json.dumps(waarde, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def schrijf_csv(rijen, pad):
    with open(pad, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_ALL)
        w.writerow(VELDEN)
        for r in sorted(rijen, key=lambda r: (r["datum"], r["id"])):
            w.writerow([";".join(r[v]) if v == "domeinen" else r[v] for v in VELDEN])


def schrijf_rijen(rijen, pad):
    """Zelfde opmaak als het bestand al had: één rij per regel, zonder spaties, zodat alleen nieuwe rijen als verschil tellen."""
    tekst = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rijen) + "\n]\n"
    pathlib.Path(pad).write_bytes(tekst.encode("utf-8"))


# ---------- nieuwe berichten zoeken (alleen titels die de houder eenduidig noemen worden een rij; de rest gaat naar een mens) ----------
NIEUWS = "https://" + HOST + "/nieuws"
MAX_NIEUWSPAGINAS = 60
TITELS = [
    (re.compile(r"^(?P<h>.+?) nieuwe (?:Koa-)?vergunninghouder$"), "verleend", "verleend"),
    (re.compile(r"^Ksa verleent (?:Koa-)?vergunning aan (?P<h>.+)$"), "verleend", "verleend"),
    (re.compile(r"^Vervolgvergunning (?P<h>.+?) voor online gokaanbod verleend$"), "vervolgvergunning_verleend", "vervolg"),
]
LIJKT_OP_VERGUNNING = re.compile(r"vergunning|vergunninghouder", re.I)
GEBEURT = re.compile(r"verleend|verleent|ingetrokken|intrekking|geweigerd|weigering|nieuwe|opnieuw", re.I)
GEEN_ONLINE_VERGUNNING = re.compile(r"loterij|monopolie|totalisator|exploitatie|behendigheid|speelautomaat|reclame|boete|dwangsom|spreekt|waarschuwt|beleidsregel|gunnings|oplichting", re.I)
NOTITIE_AUTO = "Automatisch toegevoegd uit de titel van het bericht; merken, domeinen en geldigheid zijn nog niet aangevuld."


def lees_nieuwslijst(raw):
    uit = []
    for a in re.findall(r'(?s)<article class="node node--news node--teaser.*?</article>', raw):
        link = re.search(r'href="([^"]+)"', a)
        titel = re.search(r'node--teaser__link"[^>]*>(.*?)</a>', a, re.S)
        dag = re.search(r'datetime="(\d{4}-\d\d-\d\d)', a)
        if link and titel and dag:
            uit.append({"url": urllib.parse.urljoin("https://" + HOST + "/", html.unescape(link.group(1))),
                        "titel": " ".join(html.unescape(re.sub(r"<[^>]+>", "", titel.group(1))).split()), "datum": dag.group(1)})
    return uit


def titel_gebeurtenis(titel):
    """(gebeurtenis, houder, id-eind) als de titel één houder en een verleende vergunning noemt, anders None."""
    for p, gebeurtenis, eind in TITELS:
        m = p.match(titel)
        if m and "�" not in m.group("h"):
            return gebeurtenis, m.group("h").strip(), eind
    return None


def maak_nieuwe_rij(it, gebeurtenis, houder, eind, vandaag):
    slug = re.sub(r"[^a-z0-9]+", "-", houder.lower()).strip("-")
    return {"id": "%s-%s-%s" % (it["datum"][:4], slug, eind), "datum": it["datum"], "datum_soort": "bekendgemaakt", "gebeurtenis": gebeurtenis,
            "houder": houder, "merken": "", "domeinen": [], "geldig_van": "", "geldig_tot": "", "bron_titel": "Bericht: " + it["titel"],
            "bron_url": it["url"], "gepubliceerd_op": it["datum"], "controle_zin": houder, "gelezen_op": vandaag, "opmerking": NOTITIE_AUTO}


def zoek_nieuw(rijen, lees, vandaag, max_paginas=MAX_NIEUWSPAGINAS):
    """Leest de nieuwslijst van de KSA tot de datum van de laatste rij. Geeft (nieuwe rijen, kandidaten voor een mens, fouten)."""
    grens = max(r["gepubliceerd_op"] for r in rijen)
    bekend = {r["bron_url"] for r in rijen}
    items, fouten = [], []
    for p in range(max_paginas):
        status, tekst = lees("%s?page=%d" % (NIEUWS, p))
        if status != 200:
            fouten.append("nieuwslijst pagina %d: %s" % (p, status))
            break
        lijst = lees_nieuwslijst(tekst)
        if not lijst:
            break
        items += lijst
        if min(i["datum"] for i in lijst) < grens:
            break
    nieuw, kandidaten, ids = [], [], {r["id"] for r in rijen}
    for it in items:
        if it["datum"] < grens or it["url"] in bekend:
            continue
        g = titel_gebeurtenis(it["titel"])
        if g:
            status, tekst = lees(it["url"])
            rij = maak_nieuwe_rij(it, *g, vandaag)
            houder_bekend = any(r["houder"] == g[1] and r["gebeurtenis"] == g[0] for r in rijen)
            if status == 200 and normaal(g[1]) in zichtbaar(tekst) and rij["id"] not in ids and not houder_bekend:
                nieuw.append(rij)
                ids.add(rij["id"])
                continue
            if status != 200:
                fouten.append("%s: %s" % (it["url"], status))
            kandidaten.append(it)
        elif LIJKT_OP_VERGUNNING.search(it["titel"]) and GEBEURT.search(it["titel"]) and not GEEN_ONLINE_VERGUNNING.search(it["titel"]):
            kandidaten.append(it)
    return nieuw, kandidaten, fouten


class Lezer:
    """1 verzoek per seconde, robots.txt gevolgd, desnoods via curl en een socks-proxy."""

    def __init__(self, map_=None):
        self.laatste = 0.0
        proxy = __import__("os").environ.get("ALL_PROXY", "")
        self.via_curl = proxy.lower().startswith("socks")
        self.robots = {}
        self.dicht, self.gezien = {}, {}  # host -> reden; adres -> antwoord
        self.map = None
        if map_:
            self.map = {}
            for regel in (pathlib.Path(map_) / "_log.tsv").read_text(encoding="utf-8").splitlines():
                url, status, _g, naam, _d = regel.split("\t")
                self.map[url] = (int(status), (pathlib.Path(map_) / naam).read_text(encoding="utf-8", errors="replace"))

    def _ophalen(self, url):
        rest = MIN_INTERVAL - (time.monotonic() - self.laatste)
        if rest > 0:
            time.sleep(rest)
        self.laatste = time.monotonic()
        if self.via_curl:
            r = subprocess.run(["curl", "-s", "-L", "--compressed", "-m", "40", "-A", USER_AGENT, "-w", "\n%{http_code}", url], capture_output=True)
            kop, _, status = r.stdout.decode("utf-8", "replace").rpartition("\n")
            return int(status or 0), kop
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=40) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except OSError as e:
            return 0, str(e)

    def get(self, url):
        if self.map is not None:
            return self.map.get(url, (0, "niet opgeslagen"))
        if url not in self.gezien:
            self.gezien[url] = self._lees(url)
        return self.gezien[url]

    def _sluit(self, url, status):
        """401/403/429, een weigerende robots.txt of geen antwoord: deze host vragen we deze run niet meer."""
        host = urllib.parse.urlparse(url).netloc
        if status not in (0, 401, 403, 429, "robots") or host in self.dicht:
            return
        if status:
            print("refused: %s %s" % (host, status), flush=True)
        self.dicht[host] = "host overgeslagen: " + ("HTTP %s" % status if status else "geen antwoord")

    def _lees(self, url):
        p = urllib.parse.urlparse(url)
        host = p.scheme + "://" + p.netloc
        if p.netloc in self.dicht:
            return 0, self.dicht[p.netloc]
        if host not in self.robots:
            st, txt = self._ophalen(host + "/robots.txt")
            self._sluit(url, st)
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(txt.splitlines() if st == 200 else [])
            blokken = re.split(r"\n\s*\n", txt if st == 200 else "")
            noemt = any(re.search(r"(?im)^disallow:\s*\S", b) and any(re.search(r"claude|anthropic|gpt|ccbot|perplexity|bytespider", a, re.I) for a in re.findall(r"(?im)^user-agent:\s*(\S+)", b) if a != "*") for b in blokken)
            self.robots[host] = None if (st >= 500 or st == 0 or noemt) else rp
        rp = self.robots[host]
        if p.netloc in self.dicht:
            return 0, self.dicht[p.netloc]
        if rp is None or not rp.can_fetch(USER_AGENT, url):
            self._sluit(url, "robots")
            return 403, "robots.txt verbiedt dit of geeft een serverfout"
        uit = self._kop(url) if url.lower().endswith(".pdf") else self._ophalen(url)
        self._sluit(url, uit[0])
        return uit

    def _kop(self, url):
        """Voor een pdf alleen de statuscode, geen inhoud."""
        rest = MIN_INTERVAL - (time.monotonic() - self.laatste)
        if rest > 0:
            time.sleep(rest)
        self.laatste = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT}), timeout=40) as resp:
                return resp.status, ""
        except urllib.error.HTTPError as e:
            return e.code, ""
        except OSError as e:
            return 0, str(e)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("--valideer", "--controleer", "--csv", "--nieuwe-rijen"):
        ap.add_argument(k, action="store_true")
    ap.add_argument("--map")
    a = ap.parse_args(argv)
    rijen = lees_json(DATA / "vergunningen.json", [])
    if a.csv:
        schrijf_csv(rijen, DATA / "vergunningen.csv")
        return 0
    if a.valideer:
        f = valideer(rijen)
        print("\n".join(f) if f else "in orde: %d rijen" % len(rijen))
        return 1 if f else 0
    if a.controleer:
        lezer = Lezer(a.map)
        if a.nieuwe_rijen:
            nieuw, kandidaten, zoekfouten = zoek_nieuw(rijen, lezer.get, dt.date.today().isoformat())
            for k in kandidaten:
                print("KANDIDAAT\t%s\t%s\t%s" % (k["datum"], k["url"], k["titel"]))
            for f in zoekfouten:
                print("FOUT\t" + f)
            if nieuw and valideer(rijen + nieuw):
                print("FOUT\tnieuwe rijen zijn niet geldig, niet geschreven: " + "; ".join(valideer(rijen + nieuw)[:3]))
                nieuw = []
            if nieuw:
                rijen = rijen + nieuw
                schrijf_rijen(rijen, DATA / "vergunningen.json")
                schrijf_csv(rijen, DATA / "vergunningen.csv")
                print("nieuwe rijen: %d (%s)" % (len(nieuw), ", ".join(r["id"] for r in nieuw)))
        res = []
        for r in rijen:
            res.append(controleer_rij(r, lezer.get))
        slecht = [x for x in res if not x["zin_gevonden"]]
        schrijf_json(DATA / "status.json", {"gecontroleerd_op": dt.date.today().isoformat(), "rijen": len(res), "in_orde": len(res) - len(slecht), "resultaat": res})
        print("%d van %d rijen in orde" % (len(res) - len(slecht), len(res)))
        for x in slecht:
            print("  controleren:", x["id"], x.get("probleem", ""))
        return 1 if slecht else 0
    ap.error("kies --valideer, --controleer of --csv")


if __name__ == "__main__":
    sys.exit(main())
