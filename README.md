# Procalia backend

A small Flask server that searches the [USDA FoodData Central API](https://fdc.nal.usda.gov/api-guide/)
and returns foods in one consistent JSON format. Your API key stays on the server and is never sent to the browser.

## 1. Setup (macOS / Safari-friendly)

Put `app.py`, `requirements.txt`, `.env.example`, `.gitignore` and the `tests/` folder in your project folder
(next to `index.html`, `styles.css`, `script.js`). Then in Terminal:

```bash
cd path/to/your/project
python3 -m venv venv              # create an isolated Python environment
source venv/bin/activate          # turn it on (do this every new Terminal session)
pip install -r requirements.txt   # install Flask, requests, python-dotenv, pytest
```

### Create your `.env` file

```bash
cp .env.example .env
```

Open `.env` in a text editor and replace `your_usda_api_key_here` with your key. Nothing else, no quotes:

```
USDA_API_KEY=abc123yourrealkey
```

`.env` is listed in `.gitignore`, so git will not upload it. Only `.env.example` (with a placeholder) is committed.

### Getting a key

* **Personal key (recommended):** free, instant, by email at <https://fdc.nal.usda.gov/api-key-signup>.
  At the time of writing the limit is about 1,000 requests per hour per IP address.
* **`DEMO_KEY`:** works with no signup (`USDA_API_KEY=DEMO_KEY`) but is shared by everyone and has a tiny limit
  (roughly 30 requests/hour and 50/day per IP). You will see `429 rate_limited` quickly. Fine for a first test only.

Check the USDA site for current limits; they can change.

## 2. Run the server

```bash
python app.py
```

It starts at **http://127.0.0.1:5001** (port 5001 because macOS uses 5000 for AirPlay Receiver).
Stop it with `Ctrl+C`.

## 3. Try it in Safari

Open these addresses:

| What | URL |
|---|---|
| Is it running? | http://127.0.0.1:5001/api/health |
| Search | http://127.0.0.1:5001/api/foods/search?q=chicken |
| Page 2, 10 per page | http://127.0.0.1:5001/api/foods/search?q=chicken&page=2&page_size=10 |
| Include supermarket products | http://127.0.0.1:5001/api/foods/search?q=granola&data_type=Branded |
| One food by FDC ID | http://127.0.0.1:5001/api/foods/171477 |
| Your frontend (served by Flask) | http://127.0.0.1:5001/ |

Search parameters: `q` (required, max 100 chars), `page` (default 1), `page_size` (1 to 50, default 25),
`data_type` (comma list of `Foundation`, `SR Legacy`, `Survey (FNDDS)`, `Branded`; default is the first three).

## 4. Response format

*(Illustrative example. Real values always come from USDA, and nothing is made up by this server.)*

`GET /api/foods/search?q=chicken breast`

```json
{
  "page": 1,
  "page_size": 25,
  "total_hits": 120,
  "total_pages": 5,
  "results": [
    {
      "fdc_id": 171477,
      "name": "Chicken, broilers or fryers, breast, meat only, cooked, roasted",
      "data_type": "SR Legacy",
      "category": "Poultry Products",
      "brand": null,
      "description": null,
      "basis": "per_100g",
      "nutrients": {
        "calories_kcal": 165.0,
        "protein_g": 31.02,
        "carbs_g": 0.0,
        "fat_g": 3.57,
        "fiber_g": null
      },
      "serving": null
    }
  ],
  "query": "chicken breast"
}
```

### The important data rules

* **`nutrients` are measured against `basis`**, which is `"per_100g"` (or `"per_100ml"` for Branded liquids).
  This is USDA's standard measure. It is **not** a serving.
* **`serving`** is only what USDA reports (mostly Branded foods), e.g.
  `{"size": 40, "unit": "g", "household_text": "1/2 cup"}`. It is `null` when USDA gives none.
  The server never multiplies nutrients by a serving size for you.
* **Missing = `null`**, never `0`. (A real zero, like 0 g carbs in chicken, stays `0.0`.)
* Units are checked: mg and µg are converted to grams; an unknown unit gives `null` instead of a guess.
  Energy only counts when USDA gives kcal (kJ is ignored, not converted). If energy number 208 is absent,
  the Atwater kcal values (957, 958) are used as a fallback.
* Duplicate IDs and identical records are removed.
* `GET /api/foods/<fdc_id>` returns the same fields plus `portions`
  (USDA household measures with gram weights, mostly for Foundation / SR Legacy foods).

### Errors

Every error has the same shape:

```json
{ "error": { "code": "missing_query", "message": "Please provide a search term, e.g. ?q=chicken" } }
```

| Status | `code` | Meaning |
|---|---|---|
| 400 | `missing_query`, `query_too_long`, `invalid_parameter`, `invalid_fdc_id` | Bad input |
| 404 | `not_found` | Unknown FDC ID or URL |
| 429 | `rate_limited` | USDA rate limit hit |
| 500 | `server_misconfigured` | `USDA_API_KEY` not set |
| 502 | `usda_unreachable`, `usda_auth_failed`, `usda_error`, `usda_malformed_response` | USDA problem |
| 504 | `usda_timeout` | USDA too slow (10 s limit) |

The server never silently falls back to `foods.json`. If USDA fails, you get an error.

## 5. Run the tests

```bash
pytest
```

They cover input validation, nutrient normalization (units, missing values, serving vs per-100g) and error
handling. They use fake USDA responses, so they need no internet and use none of your quota.

## 6. Connecting the frontend (not done yet)

I did **not** change your frontend files. Things to know before you do:

1. **Data source.** `script.js` loads everything through `getFoods()` from the hardcoded `RAW_FOODS` list and
   filters it in the browser on every keystroke. USDA must be searched by text, so you would call
   `/api/foods/search?q=...` when the user types (ideally after a short pause, to protect your rate limit),
   then apply protein/calorie filters to the returned results.
2. **Per serving vs per 100 g.** The cards and filters currently treat `kcal` and `protein` as *per serving*.
   USDA data is *per 100 g*. Decide whether to label cards "per 100 g" or to calculate servings yourself.
   Mixing them silently would give wrong results.
3. **Field mapping.** The frontend expects `name, category, serving, kcal, protein, carbs, fat, tags`.
   Roughly: `kcal ← nutrients.calories_kcal`, `protein ← nutrients.protein_g`, `carbs ← nutrients.carbs_g`,
   `fat ← nutrients.fat_g`, `category ← category or data_type`.
4. **`null` values.** `cardHTML` does `f.protein * 4`, so `null` shows as 0 in the bar and `"null g"` in text.
   It needs a "not available" display.
5. **Dietary filters.** `tags` (`vegan`, `gf`, `df`, ...) don't exist in USDA data, and I will not guess them.
   The diet chips and the category dropdown (your 6 hardcoded categories) will not work with USDA data
   until you decide how to handle them (hide them, or filter on USDA's own categories).
6. **Escaping.** `cardHTML` inserts `f.name` straight into `innerHTML`. With external data you should
   escape text first (or use `textContent`) to avoid HTML injection.
7. **File name.** Your project uses `styles.css`; the brief said `style.css`. I used `styles.css`
   because that's what `index.html` links to.
8. **Same address.** Open the frontend via `http://127.0.0.1:5001/` (served by Flask). If you open
   `index.html` as a file instead, the browser blocks API calls unless CORS is added.
