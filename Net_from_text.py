import re
import unicodedata
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
import pandas as pd
from nltk.tokenize import wordpunct_tokenize

# ---------------------------------------------------------------
# Konfiguracja
SCIEZKA = Path("Processed_data/powiaty_atrybuty.csv")
KATALOG = Path("Wyniki_grafu_semantycznego")
KATALOG.mkdir(exist_ok=True)

POZIOMY = ["niski", "sredni", "wysoki"]
POZIOMY_LUDNOSCI = ["maly", "sredni", "duzy"]

# ---------------------------------------------------------------
# Wczytanie danych
dane = pd.read_csv(
    SCIEZKA,
    sep=";",
    encoding="utf-8-sig",
    dtype={"Kod": str})

dane.columns = dane.columns.str.strip()

wymagane_kolumny = [
    "Kod",
    "Nazwa",
    "ludnosc",
    "przestepstwa",
    "przestepstwa_na_1000"]

brakujace = [k for k in wymagane_kolumny if k not in dane.columns]
if brakujace:
    raise ValueError(
        f"Brakuje kolumn w CSV: {brakujace}. "
        f"Dostepne kolumny: {dane.columns.tolist()}")

# ---------------------------------------------------------------
# Przygotowanie danych
kolumny_liczbowe = ["ludnosc", "przestepstwa", "przestepstwa_na_1000"]

for kolumna in kolumny_liczbowe:
    dane[kolumna] = pd.to_numeric(
        dane[kolumna].astype(str).str.replace(",", ".", regex=False),
        errors="coerce")

dane["Nazwa"] = dane["Nazwa"].astype(str).str.strip()
dane["Kod"] = dane["Kod"].astype(str).str.strip()

dane = dane.dropna(subset=wymagane_kolumny).reset_index(drop=True)


# ---------------------------------------------------------------
# Przepustowość i klasyfikacja poziomów
def oblicz_przepustowosc(p):
    return 100 / (1 + p / 10)


def klasyfikuj(wartosc, q1, q2, etykiety=("niski", "sredni", "wysoki")):
    if wartosc <= q1:
        return etykiety[0]
    if wartosc <= q2:
        return etykiety[1]
    return etykiety[2]


dane["przepustowosc"] = dane["przestepstwa_na_1000"].apply(
    oblicz_przepustowosc)

q_przepustowosc = dane["przepustowosc"].quantile([0.33, 0.66])
q_ludnosc = dane["ludnosc"].quantile([0.33, 0.66])

# bezpieczeństwo: dzielone ze względu na przepustowość
dane["poziom_bezpieczenstwa"] = dane["przepustowosc"].apply(
    lambda x: klasyfikuj(x, q_przepustowosc.iloc[0], q_przepustowosc.iloc[1]))

# ludność: dzielona wg liczby mieszkańców
dane["poziom_ludnosci"] = dane["ludnosc"].apply(
    lambda x: klasyfikuj(
        x, q_ludnosc.iloc[0], q_ludnosc.iloc[1],
        etykiety=tuple(POZIOMY_LUDNOSCI)))


def formatuj_nazwe_powiatowa(nazwa):
    if re.match(r"^powiat\b", nazwa, flags=re.IGNORECASE):
        return nazwa
    return f"Powiat {nazwa}"


# ---------------------------------------------------------------
# Generowanie tekstu
teksty = []

for _, wiersz in dane.iterrows():
    nazwa = formatuj_nazwe_powiatowa(wiersz["Nazwa"])

    tekst = (
        f"{nazwa} ma {wiersz['poziom_bezpieczenstwa']} "
        f"poziom bezpieczenstwa. "
        f"{nazwa} ma {wiersz['poziom_ludnosci']} "
        f"poziom ludnosci. "
        f"Liczba mieszkancow wynosi {wiersz['ludnosc']:.0f}. "
        f"Liczba przestepstw na 1000 mieszkancow wynosi "
        f"{wiersz['przestepstwa_na_1000']:.2f}. "
        f"Przepustowosc wynosi {wiersz['przepustowosc']:.2f}.")

    teksty.append(tekst)

with open(KATALOG / "teksty_powiatow.txt", "w", encoding="utf-8") as plik:
    plik.write("\n".join(teksty))

# ---------------------------------------------------------------
# Przetwarzanie tekstu (NLTK)
stop_words = {
    "i", "oraz", "a", "w", "z", "na", "do", "od",
    "się", "jest", "ma", "dla", "przez", "który",
    "która", "które", "ten", "ta", "to"}


def podziel_zdania(tekst):
    return re.split(
        r"(?<=[.!?])\s+(?=(?:Powiat|Liczba|Przepustowosc)\b)",
        tekst)


def normalizuj(tekst):
    tekst = unicodedata.normalize("NFKD", tekst)
    tekst = "".join(z for z in tekst if not unicodedata.combining(z))
    return tekst.lower()


analiza_tekstu = []

for tekst in teksty:
    for zdanie in podziel_zdania(tekst):
        tokeny = [
            slowo for slowo in wordpunct_tokenize(zdanie.lower())
            if slowo.isalpha() and normalizuj(slowo) not in stop_words]

        analiza_tekstu.append({
            "zdanie": zdanie,
            "tokeny": ", ".join(tokeny)})

pd.DataFrame(analiza_tekstu).to_csv(
    KATALOG / "analiza_nltk.csv",
    index=False,
    encoding="utf-8-sig")

# ---------------------------------------------------------------
# Graf semantyczny
graf = nx.DiGraph()

# pojęcia
for pojecie in ["Bezpieczenstwo", "Ludnosc"]:
    graf.add_node(pojecie, typ="pojecie")

# kategorie: bezpieczeństwo (dzielone wg przepustowości)
for poziom in POZIOMY:
    graf.add_node(f"Bezpieczenstwo_{poziom}", typ="kategoria", poziom=poziom)
    graf.add_edge(
        f"Bezpieczenstwo_{poziom}", "Bezpieczenstwo", relacja="jest_poziomem")

# kategorie: ludność
for poziom in POZIOMY_LUDNOSCI:
    graf.add_node(f"Ludnosc_{poziom}", typ="kategoria", poziom=poziom)
    graf.add_edge(f"Ludnosc_{poziom}", "Ludnosc", relacja="jest_poziomem")

# powiaty i ich relacje (po dwie krawędzie na powiat)
for _, wiersz in dane.iterrows():
    id_powiat = f"Powiat_{wiersz['Kod']}"

    graf.add_node(
        id_powiat,
        typ="powiat",
        nazwa=wiersz["Nazwa"],
        kod=wiersz["Kod"],
        ludnosc=float(wiersz["ludnosc"]),
        przestepstwa=float(wiersz["przestepstwa"]),
        przestepstwa_na_1000=float(wiersz["przestepstwa_na_1000"]),
        przepustowosc=float(wiersz["przepustowosc"]))

    graf.add_edge(
        id_powiat,
        f"Bezpieczenstwo_{wiersz['poziom_bezpieczenstwa']}",
        relacja="ma_poziom_bezpieczenstwa")
    graf.add_edge(
        id_powiat,
        f"Ludnosc_{wiersz['poziom_ludnosci']}",
        relacja="ma_poziom_ludnosci")

# ---------------------------------------------------------------
# Zapis wyników
nx.write_graphml(graf, KATALOG / "graf_semantyczny.graphml")

relacje = [
    {"zrodlo": a, "cel": b, "relacja": d["relacja"]}
    for a, b, d in graf.edges(data=True)]

pd.DataFrame(relacje).to_csv(
    KATALOG / "relacje_semantyczne.csv",
    index=False,
    encoding="utf-8-sig")

# ---------------------------------------------------------------
# Walidacja
print("\nWALIDACJA")
print("----------------------------")

odlaczone = [n for n in graf.nodes() if graf.degree(n) == 0]
print("Odłączone wierzchołki:", odlaczone if odlaczone else "brak")

relacje_na_powiat = {
    "ma_poziom_bezpieczenstwa",
    "ma_poziom_ludnosci"}

bledne = []
for n, atr in graf.nodes(data=True):
    if atr["typ"] != "powiat":
        continue
    wychodzace = [d["relacja"] for _, _, d in graf.out_edges(n, data=True)]
    if sorted(wychodzace) != sorted(relacje_na_powiat):
        bledne.append((n, wychodzace))

print("Powiaty z niepoprawną liczbą/typem relacji:",
      bledne if bledne else "brak")


# ---------------------------------------------------------------
# Wizualizacja
plt.figure(figsize=(20, 16))
pozycje = nx.spring_layout(graf, seed=39, k=0.45, iterations=217)
# pozycje = nx.shell_layout(graf)

kolory_typow = {
    "powiat": "lightblue",
    "pojecie": "orange",
    "kategoria": "lightgreen"}
rozmiary_typow = {"powiat": 180, "pojecie": 1800, "kategoria": 900}

kolory = [kolory_typow[graf.nodes[n]["typ"]] for n in graf.nodes()]
rozmiary = [rozmiary_typow[graf.nodes[n]["typ"]] for n in graf.nodes()]

nx.draw_networkx_edges(
    graf, pozycje, alpha=0.2, arrows=True, arrowsize=8, width=0.8)
nx.draw_networkx_nodes(
    graf, pozycje, node_color=kolory, node_size=rozmiary)

etykiety = {n: n for n in graf.nodes() if graf.nodes[n]["typ"] != "powiat"}
nx.draw_networkx_labels(graf, pozycje, labels=etykiety, font_size=8)

plt.title("Graf semantyczny bezpieczenstwa powiatow")
plt.axis("off")
plt.tight_layout()
plt.savefig(
    KATALOG / "graf_semantyczny.png",
    dpi=200,
    bbox_inches="tight")
plt.show()

# ---------------------------------------------------------------
# Podsumowanie
print("\nANALIZA ZAKONCZONA")
print("----------------------------")
print("Liczba powiatow:", len(dane))
print("Liczba wierzcholkow:", graf.number_of_nodes())
print("Liczba krawedzi:", graf.number_of_edges())
print("\nZapisane pliki:")
print("1. teksty_powiatow.txt")
print("2. analiza_nltk.csv")
print("3. graf_semantyczny.graphml")
print("4. relacje_semantyczne.csv")
print("5. graf_semantyczny.png")
print("\nKatalog:", KATALOG)