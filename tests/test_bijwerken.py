"""Tests voor scripts/bijwerken.py en voor de samenhang van data/vergunningen.json."""
import csv
import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bijwerken", ROOT / "scripts" / "bijwerken.py")
bw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bw)
RIJEN = json.loads((ROOT / "data" / "vergunningen.json").read_text(encoding="utf-8"))


class Gegevens(unittest.TestCase):
    def test_opbouw_in_orde(self):
        self.assertEqual(bw.valideer(RIJEN), [])

    def test_csv_hoort_bij_json(self):
        with open(ROOT / "data" / "vergunningen.csv", encoding="utf-8", newline="") as f:
            rijen = list(csv.DictReader(f))
        self.assertEqual({r["id"] for r in rijen}, {r["id"] for r in RIJEN})
        self.assertEqual(list(rijen[0]), bw.VELDEN)

    def test_slechte_rij_wordt_geweigerd(self):
        slecht = dict(RIJEN[0], gebeurtenis="gewonnen", bron_url="https://example.org/x", geldig_van="2030-01-01", geldig_tot="2020-01-01")
        fouten = bw.valideer([RIJEN[0], dict(RIJEN[0]), slecht])
        for woord in ("dubbel", "gebeurtenis", "bron_url", "geldig_van ligt na"):
            self.assertTrue(any(woord in f for f in fouten), woord)

    def test_een_vergunning_eindigt_na_hoogstens_vijf_jaar_en_een_dag(self):
        for r in RIJEN:
            if r["geldig_van"] and r["geldig_tot"] and len(r["geldig_van"]) == 10 and len(r["geldig_tot"]) == 10:
                self.assertLessEqual(int(r["geldig_tot"][:4]) - int(r["geldig_van"][:4]), 5, r["id"])

    def test_elke_intrekking_hoort_bij_een_eerder_verleende_vergunning(self):
        verleend = {r["houder"] for r in RIJEN if r["gebeurtenis"] == "verleend"}
        for r in RIJEN:
            if r["gebeurtenis"] == "ingetrokken_eigen_verzoek":
                self.assertIn(r["houder"], verleend)


class Controle(unittest.TestCase):
    def test_zin_gevonden_ondanks_opmaak(self):
        rij = dict(RIJEN[0], controle_zin="De Ksa verleent 10 vergunningen")
        pagina = "<html><body><p>de   <b>Ksa</b> verleent 10&nbsp;vergunningen</p></body></html>"
        self.assertTrue(bw.controleer_rij(rij, lambda u: (200, pagina))["zin_gevonden"])

    def test_zin_in_script_telt_niet(self):
        rij = dict(RIJEN[0], controle_zin="geheime zin")
        pagina = "<script>var x='geheime zin'</script><p>niets</p>"
        self.assertFalse(bw.controleer_rij(rij, lambda u: (200, pagina))["zin_gevonden"])

    def test_onbereikbare_bron(self):
        self.assertEqual(bw.controleer_rij(RIJEN[0], lambda u: (404, ""))["probleem"], "bron niet bereikbaar")


if __name__ == "__main__":
    unittest.main()
