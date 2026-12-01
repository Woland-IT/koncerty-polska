# Koncerty w Polsce

Prosta lista nadchodzących koncertów w największych miastach Polski, publikowana na GitHub Pages i odświeżana automatycznie co kilka dni.

- Strona: [https://woland-it.github.io/koncerty-polska/](https://woland-it.github.io/koncerty-polska/)
- Repozytorium: [https://github.com/Woland-IT/koncerty-polska](https://github.com/Woland-IT/koncerty-polska)

## Jak to działa

`index.html` wczytuje `data/concerts.json` i pokazuje zakładki dla miast: Warszawa, Kraków, Wrocław, Łódź, Poznań, Trójmiasto (Gdańsk, Gdynia, Sopot), Katowice i Szczecin. Przy każdym wydarzeniu są data, artysta, miejsce i link do Songkick.

Dane pochodzą z publicznych stron miesięcznych Songkick (JSON-LD), bez płatnego API. Skrypt `scripts/update.py` zapisuje też `data/concerts.csv`.

GitHub Action (`.github/workflows/update.yml`) uruchamia się co 3 dni około 7:00 czasu warszawskiego (`0 6 */3 * *` UTC) oraz ręcznie (`workflow_dispatch`). Jeśli lista się zmieni, bot zatwierdza nowy JSON i CSV.

## Aktualizacja lokalna

```bash
python3 scripts/update.py
```

Skrypt używa tylko biblioteki standardowej Pythona 3. Jeśli pobranie jednego miasta się nie uda, zostaje poprzednia lista tego miasta (bez wydarzeń, które już minęły).

Okno dat: od dzisiaj (strefa `Europe/Warsaw`) do końca trzeciego kolejnego miesiąca kalendarzowego.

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

Songkick czasem odpowiada `HTTP 406` albo `403` na zwykłe żądania albo z adresów runnerów GitHub Actions. Skrypt wysyła nagłówki przeglądarki; gdyby automatyczna aktualizacja przestała przechodzić, listę można odświeżyć lokalnie i wypchnąć pliki.

## Włączenie GitHub Pages

W ustawieniach repozytorium: **Settings → Pages → Source: Deploy from a branch**, gałąź `main`, katalog `/ (root)`.
