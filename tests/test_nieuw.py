"""Tests voor het zoeken van nieuwe berichten (--nieuwe-rijen), zonder netwerk."""
import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bijwerken", ROOT / "scripts" / "bijwerken.py")
bw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bw)
RIJEN = json.loads((ROOT / "data" / "vergunningen.json").read_text(encoding="utf-8"))
GRENS = max(r["gepubliceerd_op"] for r in RIJEN)


def artikel(slug, titel, dag):
    return ('<article class="node node--news node--teaser"><a href="/%s" class="x node--teaser__link">%s</a><time datetime="%sT09:00:00Z"></time></article>'
            % (slug, titel, dag))


def lezer(paginas, berichten):
    """paginas: lijst met html per nieuwslijstpagina; berichten: {slug: tekst}."""
    def lees(url):
        if "/nieuws?page=" in url:
            n = int(url.rsplit("=", 1)[1])
            return (200, paginas[n]) if n < len(paginas) else (200, "")
        slug = url.rsplit("/", 1)[1]
        return (200, "<main>" + berichten[slug] + "</main>") if slug in berichten else (404, "")
    return lees


class Nieuw(unittest.TestCase):
    def test_titels(self):
        self.assertEqual(bw.titel_gebeurtenis("Foo Gaming B.V. nieuwe Koa-vergunninghouder"), ("verleend", "Foo Gaming B.V.", "verleend"))
        self.assertEqual(bw.titel_gebeurtenis("Ksa verleent Koa-vergunning aan Bar Ltd."), ("verleend", "Bar Ltd.", "verleend"))
        self.assertEqual(bw.titel_gebeurtenis("Vervolgvergunning Baz N.V. voor online gokaanbod verleend")[0], "vervolgvergunning_verleend")
        self.assertIsNone(bw.titel_gebeurtenis("Twee nieuwe Koa-vergunninghouders"))
        self.assertIsNone(bw.titel_gebeurtenis("Tonybet O� nieuwe Koa-vergunninghouder"))

    def test_nieuwe_rij_komt_erbij_en_is_geldig_de_rest_wordt_kandidaat(self):
        pagina = "".join([
            artikel("foo-gaming-nieuw", "Foo Gaming B.V. nieuwe Koa-vergunninghouder", "2026-12-20"),
            artikel("twee-nieuwe", "Twee nieuwe Koa-vergunninghouders", "2026-12-19"),
            artikel("boete", "Boete voor een aanbieder zonder vergunning", "2026-12-18"),
            artikel("loterij", "Loterijvergunning verleend aan een loterij", "2026-12-17"),
            artikel("oud", "Oude Houder nieuwe Koa-vergunninghouder", "2020-01-01"),
        ])
        nieuw, kandidaten, fouten = bw.zoek_nieuw(RIJEN, lezer([pagina], {"foo-gaming-nieuw": "Aan Foo Gaming B.V. is een vergunning verleend."}), "2026-12-21")
        self.assertEqual([r["houder"] for r in nieuw], ["Foo Gaming B.V."])
        self.assertEqual(nieuw[0]["id"], "2026-foo-gaming-b-v-verleend")
        self.assertEqual((nieuw[0]["merken"], nieuw[0]["geldig_van"], nieuw[0]["geldig_tot"]), ("", "", ""))
        self.assertIn("nog niet aangevuld", nieuw[0]["opmerking"])
        self.assertEqual(bw.valideer(RIJEN + nieuw), [])
        self.assertEqual([k["url"].rsplit("/", 1)[1] for k in kandidaten], ["twee-nieuwe"])
        self.assertEqual(fouten, [])

    def test_houder_die_niet_op_de_pagina_staat_wordt_geen_rij(self):
        pagina = artikel("foo", "Foo Gaming B.V. nieuwe Koa-vergunninghouder", "2026-12-20")
        nieuw, kandidaten, _ = bw.zoek_nieuw(RIJEN, lezer([pagina], {"foo": "Een ander bericht."}), "2026-12-21")
        self.assertEqual((nieuw, len(kandidaten)), ([], 1))

    def test_bekend_bericht_en_bekende_houder_worden_niet_opnieuw_toegevoegd(self):
        pagina = artikel("x", "TOTO Online B.V. nieuwe Koa-vergunninghouder", GRENS) + artikel("y", "Wie dan ook", GRENS).replace("/y", RIJEN[-1]["bron_url"].replace("https://kansspelautoriteit.nl", ""))
        nieuw, kandidaten, _ = bw.zoek_nieuw(RIJEN, lezer([pagina], {"x": "TOTO Online B.V."}), "2026-12-21")
        self.assertEqual(nieuw, [])
        self.assertEqual(len(kandidaten), 1)  # bekende houder: een mens kijkt

    def test_rijen_schrijven_zelfde_opmaak(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "v.json"
            bw.schrijf_rijen(RIJEN, p)
            self.assertEqual(p.read_bytes(), (ROOT / "data" / "vergunningen.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
