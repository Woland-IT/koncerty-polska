# Koncerty w Polsce

Prosta lista nadchodzących koncertów w największych miastach Polski, publikowana na GitHub Pages i odświeżana automatycznie co kilka dni.

- Strona: [https://woland-it.github.io/koncerty-polska/](https://woland-it.github.io/koncerty-polska/)
- Repozytorium: [https://github.com/Woland-IT/koncerty-polska](https://github.com/Woland-IT/koncerty-polska)

## Jak to działa

`index.html` wczytuje `data/concerts.json` i pokazuje zakładki dla miast: Warszawa, Kraków, Wrocław, Łódź, Poznań, Trójmiasto (Gdańsk, Gdynia, Sopot), Katowice i Szczecin. Przy każdym wydarzeniu są data, artysta, miejsce i link do źródła (Songkick albo KupBilecik).

Dane pochodzą z publicznych stron, bez płatnego API:

- miesięczne listy Songkick (JSON-LD)
- listy koncertów KupBilecik w danym mieście (JSON-LD)

Skrypt `scripts/update.py` łączy oba źródła, usuwa powtórzenia (ta sama data oraz podobny artysta i miejsce) i zapisuje też `data/concerts.csv`. Jeśli jedno źródło nie odpowie, lista z drugiego zostaje, a ewentualnie używana jest poprzednia wersja tego źródła.

GitHub Action (`.github/workflows/update.yml`) uruchamia się co 3 dni około 7:00 czasu warszawskiego (`0 6 */3 * *` UTC) oraz ręcznie (`workflow_dispatch`). Jeśli lista się zmieni, bot zatwierdza nowy JSON i CSV.

## Aktualizacja lokalna

```bash
python3 scripts/update.py
```

Skrypt używa tylko biblioteki standardowej Pythona 3. Okno dat: od dzisiaj (strefa `Europe/Warsaw`) do końca trzeciego kolejnego miesiąca kalendarzowego.

## Źródła Songkick

| Zakładka | Metro ID | Adres |
|---|---|---|
| Warszawa | 31787 | https://www.songkick.com/metro-areas/31787-poland-warsaw |
| Kraków | 34786 | https://www.songkick.com/metro-areas/34786-poland-krakow |
| Wrocław | 53772 | https://www.songkick.com/metro-areas/53772-poland-wroclaw |
| Łódź | 54715 | https://www.songkick.com/metro-areas/54715-poland-lodz |
| Poznań | 31765 | https://www.songkick.com/metro-areas/31765-poland-poznan |
| Trójmiasto | 31736 (Gdańsk), 31737 (Gdynia) | Sopot jest w obszarze Gdyni |
| Katowice | 31745 | https://www.songkick.com/metro-areas/31745-poland-katowice |
| Szczecin | 31779 | https://www.songkick.com/metro-areas/31779-poland-szczecin |

## Źródła KupBilecik

| Zakładka | Identyfikator miasta | Adres |
|---|---|---|
| Warszawa | 3 | https://www.kupbilecik.pl/pl/concerts?qc=3 |
| Kraków | 2 | https://www.kupbilecik.pl/pl/concerts?qc=2 |
| Wrocław | 78 | https://www.kupbilecik.pl/pl/concerts?qc=78 |
| Łódź | 9 | https://www.kupbilecik.pl/pl/concerts?qc=9 |
| Poznań | 27 | https://www.kupbilecik.pl/pl/concerts?qc=27 |
| Trójmiasto | 55 (Gdańsk), 113 (Gdynia), 64 (Sopot) | osobne listy, potem złożone w jedną zakładkę |
| Katowice | 61 | https://www.kupbilecik.pl/pl/concerts?qc=61 |
| Szczecin | 10 | https://www.kupbilecik.pl/pl/concerts?qc=10 |

KupBilecik domyślnie pokazuje też wydarzenia z okolic. Skrypt zawęża odległość (`qcd=1`) i zostawia tylko lokale z adresem w wybranym mieście (w Trójmieście: Gdańsk, Gdynia albo Sopot).

## Uwagi

Songkick czasem odpowiada `HTTP 406` albo `403` na zwykłe żądania albo z adresów runnerów GitHub Actions. KupBilecik może zmienić strukturę stron albo ograniczyć automatyczne pobieranie. Skrypt wysyła nagłówki przeglądarki i przy błędzie jednego źródła nie kasuje drugiego; gdyby automatyczna aktualizacja przestała przechodzić, listę można odświeżyć lokalnie i wypchnąć pliki.

Na KupBilecik jest sporo regularnych, turystycznych koncertów (na przykład chopinowskich w Warszawie). Trafiają na listę, jeśli serwis podaje konkretną datę, miejsce i miasto. Stand-up i kabaret są pomijane.

Nie używamy eBilet, bo wiele kart to całe trasy bez jednego miasta i daty, ani Going, bo lista wymaga JavaScriptu.

## Włączenie GitHub Pages

W ustawieniach repozytorium: **Settings → Pages → Source: Deploy from a branch**, gałąź `main`, katalog `/ (root)`.
