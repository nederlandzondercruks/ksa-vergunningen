# Wie kreeg wanneer een vergunning voor online kansspelen in Nederland, en wie raakte haar kwijt

Uitgegeven door [onlinecasinozondercruks.io](https://onlinecasinozondercruks.io/ksa-vergunningen-tijdlijn/), waar deze tijdlijn als gewone pagina staat.

Sinds 1 oktober 2021 mag in Nederland alleen online gegokt worden bij een aanbieder met een vergunning van de Kansspelautoriteit
(KSA). De KSA meldt elke nieuwe vergunning, intrekking en weigering in een kort nieuwsbericht. Deze repository zet die
berichten in één tabel: per gebeurtenis de houder, de datum, het merk, de geldigheid en de link naar het bericht.

Niet elke vergunninghouder staat erin. De lijst bevat alleen gebeurtenissen die wij in een bericht van de KSA zelf hebben
gelezen. Het officiële register op kansspelautoriteit.nl is de bron voor de actuele stand; deze tabel vertelt de geschiedenis
en is geen register.

## Bestanden

| Pad | Inhoud |
|---|---|
| `data/vergunningen.json` | Eén rij per gebeurtenis, in volgorde van datum. |
| `data/vergunningen.csv` | Dezelfde rijen als CSV. |
| `data/status.json` | Uitkomst van de laatste `--controleer`-ronde. |
| `scripts/bijwerken.py` | Valideert de tabel en controleert of de bronberichten nog zeggen wat wij noteerden. |
| `tests/` | Tests. |

Per rij:

- `gebeurtenis`: `verleend`, `vervolgvergunning_verleend`, `ingetrokken_eigen_verzoek` of `geweigerd_beslissing_bevestigd`.
- `datum` en `datum_soort`: de dag zelf. `ingang` betekent dat de vergunning op die dag begint of eindigt, `bekendgemaakt`
  dat de KSA het die dag meldde zonder de ingangsdag te noemen.
- `houder`, `merken`, `domeinen`: zoals het bericht ze noemt. Een leeg veld betekent dat het bericht ze niet noemt.
- `geldig_van`, `geldig_tot`: alleen als het bericht of een volgend bericht ze geeft; soms alleen de maand.
- `bron_url`, `gepubliceerd_op`, `controle_zin`: waar we het lazen, wanneer de KSA het publiceerde, en een zin die op die pagina
  moet staan.
- `opmerking`: een feitelijke toelichting van ons, bijvoorbeeld hoeveel vergunninghouders de KSA na een vergunning telde.

## Zo is de tabel opgebouwd

Een mens leest het bericht van de KSA, schrijft de rij in eigen woorden en voegt de zin toe waarmee het bericht te controleren
is. Het programma leest de berichten en zegt als er iets niet meer klopt. Met `--nieuwe-rijen` leest het ook de nieuwslijst van de
KSA: een nieuw bericht dat één houder en een verleende vergunning noemt, wordt een rij met de houder uit de titel en een opmerking
dat merken en geldigheid nog ontbreken. Andere berichten over vergunningen meldt het als kandidaat; een mens leest ze en schrijft de rij.

```
python -I scripts/bijwerken.py --valideer       # opbouw controleren, zonder netwerk
python -I scripts/bijwerken.py --controleer     # elk bericht lezen en de controlezin zoeken
python -I scripts/bijwerken.py --controleer --nieuwe-rijen   # ook nieuwe berichten zoeken en toevoegen
python -I scripts/bijwerken.py --csv            # de CSV opnieuw maken
```

Alleen de standaardbibliotheek van Python 3. Hoogstens één verzoek per seconde, een eigen User-Agent. Een site die
geautomatiseerd lezen verbiedt, lezen we niet. Tests: `python -m unittest discover -s tests`.

## Wat er niet in staat

- Gebeurtenissen waar de KSA geen bericht over schreef, en vergunningswijzigingen zonder bericht.
- De namen van aanvragers die de KSA weigerde, tenzij de KSA ze noemt.
- Aanbieders met een vergunning voor landgebonden spelen of loterijen.

## Gebruik

Gegevens en tekst: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); code: MIT. Noem bij hergebruik
"onlinecasinozondercruks.io, naar berichten van de Kansspelautoriteit". Een ontbrekende of foute rij meld je via een issue.
