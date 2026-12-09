"""
Procalia backend
================
A small Flask server that searches the USDA FoodData Central (FDC) API and
returns food data in one consistent, easy-to-use format.

Run it with:   python app.py
Test it with:  pytest

File layout (top to bottom):
  1. Settings
  2. Errors (one error type, one JSON error format)
  3. Input validation
  4. USDA API calls            <- talks to the internet, nothing else
  5. Normalization             <- turns USDA's raw JSON into our format
  6. Routes (the URLs the frontend calls)

Dietary labels (vegetarian, vegan, non-vegetarian, gluten-free, dairy-free)
are added by classify_indian_dietary() and classify_usda_dietary(). They are
cautious: anything that cannot be supported by the data is reported as
unknown (diet_type "unknown", gluten_free/dairy_free null), never guessed.
"""

import math
import os
import json
import re
import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

# Read variables from a local ".env" file (if it exists) into os.environ.
# This is how USDA_API_KEY gets in without ever being written in the code.
load_dotenv()

app = Flask(__name__)
app.json.sort_keys = False  # keep JSON keys in the order we write them

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

INDIAN_FOODS_FILE = os.path.join(BASE_DIR, "foods.json")

VEGAN_CATEGORIES = {
    "cereals and millets",
    "grain legumes",
    "green leafy vegetables",
    "other vegetables",
    "fruits",
    "roots and tubers",
    "condiments and spices",
    "nuts and oil seeds",
    "mushrooms",
}

VEGETARIAN_CATEGORIES = VEGAN_CATEGORIES | {
    "milk and milk products",
}

# --- Dietary classification rules (Indian dataset) ---------------------------
# foods.json has NO ingredient lists, only a category, names and (for most
# cereals) a scientific name. So labels are derived from those facts only.

# Categories made of single, unprocessed foods (raw plants, fish, meat, eggs).
# Sugars, edible oils and "miscellaneous" are left out on purpose: they hold
# honey, toddy (alcohol), refined products... so they stay unknown.
SINGLE_INGREDIENT_CATEGORIES = {
    "cereals and millets", "grain legumes", "green leafy vegetables",
    "other vegetables", "fruits", "roots and tubers", "condiments and spices",
    "nuts and oil seeds", "mushrooms", "marine fish",
    "fresh water fish and shellfish", "marine shellfish", "marine mollusks",
    "animal meat", "poultry", "egg and egg products",
}
DAIRY_CATEGORIES = {"milk and milk products"}
# Gluten-free is judged per food for cereals (by species), so cereals are
# excluded here. Dairy foods are left unknown (cheese, flavoured buttermilk...
# can contain additives we cannot see).
GLUTEN_FREE_CATEGORIES = SINGLE_INGREDIENT_CATEGORIES - {"cereals and millets"}

# Cereals: judged by the genus in the scientific name (first word).
GLUTEN_GRAIN_GENERA = {"triticum", "hordeum", "secale", "triticale"}  # wheat, barley, rye
GLUTEN_FREE_GRAIN_GENERA = {
    "oryza", "zea", "pennisetum", "sorghum", "eleusine", "panicum",
    "setaria", "echinochloa", "paspalum", "chenopodium", "amaranthus",
}  # rice, maize, millets, quinoa, amaranth. Oats are NOT listed (cross-contact).

# Names that signal a processed or prepared form. These can only DOWNGRADE a
# label to unknown (ingredients are not listed); they never create a label.
PROCESSED_NAME_RE = re.compile(
    r"\b(omlet|omelet|flour|flakes|puffed|powder|vermicelli|semolina|bulgur|"
    r"bran|meal|juice|paste|sauce|pickle|chutney|coconut milk)\b",
    re.IGNORECASE,
)
# Known cases where the usual category rule is not safe (lowercase names).
GLUTEN_UNCERTAIN_NAMES = {"asafoetida"}   # commercial hing is often mixed with wheat flour
VEGETARIAN_UNCERTAIN_NAMES = {"cheese"}   # may be made with animal rennet

# USDA categories that are animal flesh. Everything else stays unknown.
USDA_NON_VEGETARIAN_CATEGORIES = {
    "beef products", "pork products", "poultry products",
    "lamb, veal, and game products", "sausages and luncheon meats",
    "finfish and shellfish products",
}



# ---------------------------------------------------------------------------
# 1. SETTINGS
# ---------------------------------------------------------------------------

USDA_BASE_URL = "https://api.nal.usda.gov/fdc/v1"
REQUEST_TIMEOUT_SECONDS = 10  # never wait forever for USDA

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 50
MAX_QUERY_LENGTH = 100

# USDA has several datasets ("data types"). We map lowercase -> official name
# so users can type "foundation" or "Foundation".
ALLOWED_DATA_TYPES = {
    "foundation": "Foundation",
    "sr legacy": "SR Legacy",
    "survey (fndds)": "Survey (FNDDS)",
    "branded": "Branded",
}
# By default we search generic foods (chicken, lentils...) and skip the huge
# "Branded" supermarket-product dataset, which is noisy. Ask for it with
# ?data_type=Branded when you want it.
DEFAULT_DATA_TYPES = ["Foundation", "SR Legacy", "Survey (FNDDS)"]

# Frontend files Flask may serve (optional convenience, see the "/" route).
# Only these exact names are served, so your .env can never be downloaded.
STATIC_FILES = {"index.html", "styles.css", "script.js"}

# USDA identifies nutrients by a "nutrient number". We look for these.
# Several numbers per nutrient = fallbacks, tried in order.
#   208 = Energy (kcal)   957/958 = Energy via Atwater factors (kcal)
#   203 = Protein   205 = Carbohydrate   204 = Total fat   298 = Total fat (NLEA)
#   291 = Fiber
NUTRIENT_NUMBERS = {
    "calories_kcal": ["208", "957", "958"],
    "protein_g": ["203"],
    "carbs_g": ["205"],
    "fat_g": ["204", "298"],
    "fiber_g": ["291"],
}

# Multipliers to convert a USDA unit into grams (so mg is never read as g).
GRAMS_PER_UNIT = {"G": 1.0, "MG": 0.001, "UG": 0.000001, "µG": 0.000001}


# ---------------------------------------------------------------------------
# 2. ERRORS
# ---------------------------------------------------------------------------

class ApiError(Exception):
    """An error we want to send to the frontend as JSON.

    Anywhere in the code we can `raise ApiError(400, "code", "message")` and
    the handler at the bottom of this file turns it into a JSON response.
    """

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status, code, message):
    """Every error from this server has this exact shape."""
    return jsonify({"error": {"code": code, "message": message}}), status


# ---------------------------------------------------------------------------
# 3. INPUT VALIDATION
# ---------------------------------------------------------------------------

def get_api_key():
    """Read the USDA key from the environment. Fail clearly if it's missing."""
    key = os.environ.get("USDA_API_KEY", "").strip()
    if not key:
        raise ApiError(
            500,
            "server_misconfigured",
            "The server has no USDA_API_KEY set. See the README for setup.",
        )
    return key


def parse_int(raw, name, default, minimum, maximum):
    """Turn a query-string value into an int, or raise a friendly 400 error."""
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ApiError(400, "invalid_parameter", f"'{name}' must be a whole number.")
    if value < minimum or value > maximum:
        raise ApiError(
            400, "invalid_parameter", f"'{name}' must be between {minimum} and {maximum}."
        )
    return value


def validate_search_params(args):
    """Check ?q=, ?page=, ?page_size=, ?data_type= and return clean values."""
    query = (args.get("q") or "").strip()
    if not query:
        raise ApiError(400, "missing_query", "Please provide a search term, e.g. ?q=chicken")
    if len(query) > MAX_QUERY_LENGTH:
        raise ApiError(
            400, "query_too_long", f"Search term must be {MAX_QUERY_LENGTH} characters or fewer."
        )

    page = parse_int(args.get("page"), "page", default=1, minimum=1, maximum=1000)
    page_size = parse_int(
        args.get("page_size"), "page_size", default=DEFAULT_PAGE_SIZE,
        minimum=1, maximum=MAX_PAGE_SIZE,
    )

    raw_types = (args.get("data_type") or "").strip()
    if not raw_types:
        data_types = list(DEFAULT_DATA_TYPES)
    else:
        data_types = []
        for item in raw_types.split(","):
            official = ALLOWED_DATA_TYPES.get(item.strip().lower())
            if official is None:
                allowed = ", ".join(ALLOWED_DATA_TYPES.values())
                raise ApiError(
                    400, "invalid_parameter", f"Unknown data_type '{item.strip()}'. Allowed: {allowed}."
                )
            if official not in data_types:
                data_types.append(official)

    return {"query": query, "page": page, "page_size": page_size, "data_types": data_types}


def validate_fdc_id(raw):
    """An FDC ID is a positive whole number (digits only)."""
    raw = (raw or "").strip()
    if not (raw.isascii() and raw.isdigit()) or len(raw) > 10 or int(raw) == 0:
        raise ApiError(400, "invalid_fdc_id", "The FDC ID must be a positive whole number.")
    return int(raw)


# ---------------------------------------------------------------------------
# 4. USDA API CALLS  (no normalization here, just fetching)
# ---------------------------------------------------------------------------

def usda_get(path, params=None):
    """Call the USDA API and return its JSON (a dict).

    All the ways this can go wrong are translated into ApiError here, so the
    rest of the code never has to think about network problems.
    The key is sent in the X-Api-Key header, which keeps it out of URLs/logs.
    """
    api_key = get_api_key()
    try:
        response = requests.get(
            f"{USDA_BASE_URL}{path}",
            params=params,
            headers={"X-Api-Key": api_key},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.exceptions.Timeout:
        raise ApiError(504, "usda_timeout", "The USDA service took too long to respond. Try again.")
    except requests.exceptions.RequestException:
        raise ApiError(502, "usda_unreachable", "Could not reach the USDA service.")

    status = response.status_code
    if status == 429:
        raise ApiError(
            429, "rate_limited",
            "USDA rate limit reached. Wait a while, or use your own API key (see README).",
        )
    if status == 404:
        raise ApiError(404, "not_found", "USDA has no food with that ID.")
    if status in (401, 403):
        # Our server's key is the problem, not the visitor's request.
        raise ApiError(502, "usda_auth_failed", "The server's USDA API key was rejected.")
    if status != 200:
        app.logger.error(
            "USDA returned status %s: %s",
            status,
            getattr(response, "text", "")
        )
        raise ApiError(
            502,
            "usda_error",
            f"USDA returned an unexpected status ({status}). Check the VS Code terminal.",
        )

    try:
        data = response.json()
    except ValueError:
        raise ApiError(502, "usda_malformed_response", "USDA returned data that is not valid JSON.")
    if not isinstance(data, dict):
        raise ApiError(502, "usda_malformed_response", "USDA returned an unexpected data shape.")
    return data


def usda_search(query, page, page_size, data_types):
    """USDA endpoint: GET /foods/search"""
    return usda_get(
        "/foods/search",
        {
            "query": query,
            "pageNumber": page,
            "pageSize": page_size,
            "dataType": ",".join(data_types),
        },
    )


def usda_food_details(fdc_id):
    """USDA endpoint: GET /food/{fdcId}"""
    return usda_get(f"/food/{fdc_id}")


# ---------------------------------------------------------------------------
# 5. NORMALIZATION  (raw USDA JSON -> our consistent format)
# ---------------------------------------------------------------------------

def is_number(value):
    """True for real numbers only (not text, not True/False, not NaN)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean_text(value):
    """Return a stripped string, or None if it's empty / not text."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def read_nutrient_row(row):
    """Return (nutrient_number, unit, value) from one USDA nutrient entry.

    USDA uses two shapes:
      search results: {"nutrientNumber": "203", "unitName": "G", "value": 31.0}
      food details:   {"nutrient": {"number": "203", "unitName": "g"}, "amount": 31.0}
    Returns None if the row is unusable.
    """
    if not isinstance(row, dict):
        return None
    if isinstance(row.get("nutrient"), dict):  # details shape
        info = row["nutrient"]
        number, unit, value = info.get("number"), info.get("unitName"), row.get("amount")
    else:  # search shape
        number, unit, value = row.get("nutrientNumber"), row.get("unitName"), row.get("value")

    number = clean_text(str(number)) if number is not None else None
    unit = clean_text(unit)
    if number is None or unit is None or not is_number(value) or value < 0:
        return None
    return number, unit.upper(), float(value)


def extract_nutrients(food_nutrients):
    """Pick our five nutrients out of USDA's list. Missing ones stay None."""
    found = {}  # nutrient number -> (unit, value); first occurrence wins
    if isinstance(food_nutrients, list):
        for row in food_nutrients:
            parsed = read_nutrient_row(row)
            if parsed and parsed[0] not in found:
                found[parsed[0]] = (parsed[1], parsed[2])

    result = {}
    for field, numbers in NUTRIENT_NUMBERS.items():
        result[field] = None
        for number in numbers:
            if number not in found:
                continue
            unit, value = found[number]
            if field == "calories_kcal":
                if unit != "KCAL":  # skip kJ entries; we never convert/guess
                    continue
                result[field] = round(value, 1)
            else:
                factor = GRAMS_PER_UNIT.get(unit)
                if factor is None:  # unknown unit: don't guess
                    continue
                result[field] = round(value * factor, 2)
            break
    return result


def get_category(raw):
    """Category is a string in search results but {"description": ...} in details."""
    category = raw.get("foodCategory")
    if isinstance(category, dict):
        category = category.get("description")
    return clean_text(category) or clean_text(raw.get("brandedFoodCategory"))


def get_basis(raw):
    """What the nutrient numbers are measured against.

    USDA reports nutrients per 100 g (Branded liquids per 100 ml). This is NOT
    the serving size, so we label it explicitly.
    """
    unit = clean_text(raw.get("servingSizeUnit"))
    if raw.get("dataType") == "Branded" and unit and unit.lower() in ("ml", "mlt"):
        return "per_100ml"
    return "per_100g"


def normalize_serving(raw):
    """USDA's *reported* serving info (mostly Branded foods). None if absent."""
    size = raw.get("servingSize")
    size = size if is_number(size) and size > 0 else None
    unit = clean_text(raw.get("servingSizeUnit"))
    unit_map = {"grm": "g", "g": "g", "mlt": "ml", "ml": "ml"}
    if unit:
        unit = unit_map.get(unit.lower(), unit.lower())
    household = clean_text(raw.get("householdServingFullText"))

    if size is None and household is None:
        return None
    return {"size": size, "unit": unit if size is not None else None, "household_text": household}


def normalize_food(raw):
    """Convert one raw USDA food into our format. Returns None if unusable."""
    if not isinstance(raw, dict):
        return None
    fdc_id, name = raw.get("fdcId"), clean_text(raw.get("description"))
    if not (isinstance(fdc_id, int) and not isinstance(fdc_id, bool)) or name is None:
        return None

    category = get_category(raw)
    dietary = classify_usda_dietary(category)

    return {
        "fdc_id": fdc_id,
        "name": name,
        "data_type": clean_text(raw.get("dataType")),
        "category": category,
        "brand": clean_text(raw.get("brandOwner")) or clean_text(raw.get("brandName")),
        "description": clean_text(raw.get("additionalDescriptions")) or clean_text(raw.get("ingredients")),
        "basis": get_basis(raw),
        "nutrients": extract_nutrients(raw.get("foodNutrients")),
        "serving": normalize_serving(raw),
        "diet": dietary["diet_type"],
        "dietary": dietary,
    }


def remove_duplicates(foods):
    """Drop repeated IDs, and records with identical name/type/brand/nutrients."""
    seen_ids, seen_keys, unique = set(), set(), []
    for food in foods:
        key = (
            food["name"].lower(), food["data_type"], food["brand"],
            tuple(food["nutrients"].values()),
        )
        if food["fdc_id"] in seen_ids or key in seen_keys:
            continue
        seen_ids.add(food["fdc_id"])
        seen_keys.add(key)
        unique.append(food)
    return unique


def normalize_search_response(raw, page, page_size):
    """Build the final JSON for /api/foods/search."""
    foods = raw.get("foods")
    if not isinstance(foods, list):
        raise ApiError(502, "usda_malformed_response", "USDA search results were missing 'foods'.")

    results = remove_duplicates([f for f in map(normalize_food, foods) if f is not None])
    total_hits = raw.get("totalHits")
    total_pages = raw.get("totalPages")
    return {
        "page": page,
        "page_size": page_size,
        "total_hits": total_hits if is_number(total_hits) else None,
        "total_pages": total_pages if is_number(total_pages) else None,
        "results": results,
    }


def normalize_portions(raw_portions):
    """USDA 'household measures' for Foundation/SR Legacy foods (details only)."""
    portions = []
    for item in raw_portions if isinstance(raw_portions, list) else []:
        if not isinstance(item, dict) or not is_number(item.get("gramWeight")):
            continue
        portions.append({
            "amount": item.get("amount") if is_number(item.get("amount")) else None,
            "description": clean_text(item.get("portionDescription")) or clean_text(item.get("modifier")),
            "gram_weight": item["gramWeight"],
        })
    return portions


def normalize_food_details(raw):
    """Build the final JSON for /api/foods/<fdc_id>."""
    food = normalize_food(raw)
    if food is None:
        raise ApiError(502, "usda_malformed_response", "USDA returned an incomplete food record.")
    food["portions"] = normalize_portions(raw.get("foodPortions"))
    return food


# ---------------------------------------------------------------------------
# 6. ROUTES
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    """Is the server running? (Also says whether a key is configured.)"""
    return jsonify({"status": "ok", "usda_key_configured": bool(os.environ.get("USDA_API_KEY", "").strip())})


def load_indian_food_records():
    """Load food records from foods.json, supporting common JSON layouts."""
    try:
        with open(INDIAN_FOODS_FILE, "r", encoding="utf-8") as file:
            dataset = json.load(file)
    except FileNotFoundError:
        app.logger.exception("Indian food dataset file was not found.")
        raise ApiError(500, "indian_dataset_error", "The Indian food dataset file is missing.")
    except (OSError, json.JSONDecodeError):
        app.logger.exception("Could not read the Indian food dataset.")
        raise ApiError(500, "indian_dataset_error", "Could not read the Indian food dataset.")

    # The dataset may be either a plain list or an object containing the list.
    if isinstance(dataset, list):
        records = dataset
    elif isinstance(dataset, dict):
        records = dataset.get("foods")
        if not isinstance(records, list):
            # Fall back to the first top-level list that looks like food records.
            records = next(
                (value for value in dataset.values()
                 if isinstance(value, list) and value and isinstance(value[0], dict)
                 and ("name" in value[0] or "foodName" in value[0])),
                [],
            )
    else:
        records = []

    if not isinstance(records, list):
        raise ApiError(500, "indian_dataset_error", "The Indian food dataset has an unexpected format.")
    return records


def classify_indian_food(category, name=None):
    """Apply cautious category-based labels; unknown means not verified.

    `name` is optional. It is only used to turn a label into "unknown" for
    foods whose category rule is not safe (e.g. cheese and animal rennet).
    """
    category = (category or "").strip().lower()
    if (name or "").strip().lower() in VEGETARIAN_UNCERTAIN_NAMES:
        return "unknown"
    if category in VEGAN_CATEGORIES:
        return "vegan"
    if category in VEGETARIAN_CATEGORIES:
        return "vegetarian"
    if category in {
        "marine fish", "fresh water fish and shellfish", "marine shellfish",
        "marine mollusks", "animal meat", "poultry", "egg and egg products",
    }:
        # Eggs are classified as vegetarian in some diets and non-vegetarian in
        # others, so leave them unknown rather than imposing one definition.
        if category == "egg and egg products":
            return "unknown"
        return "non_vegetarian"
    return "unknown"



def make_dietary(diet_type="unknown", gluten_free=None, dairy_free=None,
                 basis="none", notes=None):
    """The one dietary shape used for Indian AND USDA foods.

    diet_type:   "vegan" | "vegetarian" | "non_vegetarian" | "unknown"
    gluten_free: True (no gluten source found) | False (contains gluten) | None (unknown)
    dairy_free:  True (no dairy source found)  | False (contains dairy)  | None (unknown)
    """
    return {
        "diet_type": diet_type,
        "gluten_free": gluten_free,
        "dairy_free": dairy_free,
        "basis": basis,  # "category", "usda_category" or "none"
        "cross_contamination_assessed": False,  # the data can never tell us
        "notes": notes or [],
    }


def classify_indian_dietary(category, name=None, scientific_name=None):
    """Dietary labels for one Indian dataset record. Unsure means unknown."""
    cat = (category or "").strip().lower()
    name_lower = (name or "").strip().lower()
    processed = bool(PROCESSED_NAME_RE.search(name_lower))
    notes = []

    diet_type = classify_indian_food(cat, name)
    if name_lower in VEGETARIAN_UNCERTAIN_NAMES:
        notes.append("Cheese may be made with animal rennet, so it is not labelled vegetarian.")
    if cat == "egg and egg products":
        notes.append("Eggs count as vegetarian in some diets and not in others, so they are not labelled.")

    # Dairy-free
    if cat in DAIRY_CATEGORIES:
        dairy_free = False
    elif cat in SINGLE_INGREDIENT_CATEGORIES and not processed:
        dairy_free = True
    else:
        dairy_free = None

    # Gluten-free
    genus = ((scientific_name or "").strip().split() or [""])[0].lower()
    if cat == "cereals and millets":
        if genus in GLUTEN_GRAIN_GENERA:
            gluten_free = False
        elif genus in GLUTEN_FREE_GRAIN_GENERA and not processed:
            gluten_free = True
        else:
            gluten_free = None  # no scientific name, oats, or a processed form
    elif cat in GLUTEN_FREE_CATEGORIES and not processed and name_lower not in GLUTEN_UNCERTAIN_NAMES:
        gluten_free = True
    else:
        gluten_free = None
    if name_lower in GLUTEN_UNCERTAIN_NAMES:
        notes.append("Commercial asafoetida is often mixed with wheat flour, so gluten-free is not claimed.")
    if processed and (dairy_free is None or gluten_free is None):
        notes.append("Processed or prepared form: ingredients are not listed.")

    known = diet_type != "unknown" or gluten_free is not None or dairy_free is not None
    return make_dietary(diet_type, gluten_free, dairy_free, "category" if known else "none", notes)


def classify_usda_dietary(category):
    """USDA foods are NOT classified from their names.

    Only USDA categories that are animal flesh give a reliable label. Gluten
    and dairy cannot be verified without an ingredient list, so they stay null.
    """
    cat = (category or "").strip().lower()
    if cat in USDA_NON_VEGETARIAN_CATEGORIES:
        return make_dietary("non_vegetarian", basis="usda_category")
    return make_dietary()


@app.get("/api/indian-foods/search")
def search_indian_foods():
    """Search Indian foods, or return all foods when q is empty."""
    query = (request.args.get("q") or "").strip().lower()

    if len(query) > MAX_QUERY_LENGTH:
        raise ApiError(
            400,
            "query_too_long",
            f"Search term must be {MAX_QUERY_LENGTH} characters or fewer.",
        )

    records = load_indian_food_records()
    results = []

    for food in records:
        if not isinstance(food, dict):
            continue

        name = clean_text(food.get("name") or food.get("foodName"))
        if not name:
            continue

        hindi_name = clean_text(food.get("nameHindi")) or ""
        scientific_name = clean_text(food.get("scientificName")) or ""

        searchable = f"{name} {hindi_name} {scientific_name}".lower()

        # If a search term exists, match it.
        # If the search box is empty, include every food.
        if query and query not in searchable:
            continue

        category = clean_text(food.get("category"))

        nutrients = {
            "calories_kcal": food.get("energy"),
            "protein_g": food.get("protein"),
            "carbs_g": food.get("carbs"),
            "fat_g": food.get("fat"),
            "fiber_g": food.get("fiber"),
        }

        nutrients = {
            key: (
                round(value, 2)
                if is_number(value) and value >= 0
                else None
            )
            for key, value in nutrients.items()
        }

        dietary = classify_indian_dietary(category, name, scientific_name)

        results.append({
            "id": food.get("id", food.get("code")),
            "code": clean_text(food.get("code")),
            "name": name,
            "name_hindi": hindi_name or None,
            "scientific_name": scientific_name or None,
            "data_type": "Indian food dataset",
            "category": category,
            "brand": None,
            "description": None,
            "basis": "per_100g",
            "serving": {
                "size": 100,
                "unit": "g",
                "household_text": None,
            },
            "nutrients": nutrients,
            "diet": dietary["diet_type"],
            "dietary": dietary,
            "source": clean_text(food.get("source")) or "Indian food dataset",
            "data_quality": clean_text(food.get("dataQuality")),
        })

    return jsonify({
        "query": query,
        "total": len(results),
        "results": results,
    })




@app.get("/api/foods/search")
def search_foods():
    """Example: /api/foods/search?q=chicken&page=1&page_size=25"""
    params = validate_search_params(request.args)
    raw = usda_search(params["query"], params["page"], params["page_size"], params["data_types"])
    body = normalize_search_response(raw, params["page"], params["page_size"])
    body["query"] = params["query"]
    return jsonify(body)


@app.get("/api/foods/<fdc_id>")
def food_details(fdc_id):
    """Example: /api/foods/171477"""
    raw = usda_food_details(validate_fdc_id(fdc_id))
    return jsonify(normalize_food_details(raw))


# --- Optional: serve the existing frontend from Flask -----------------------
# Opening index.html from this same server avoids browser "CORS" problems,
# because the page and the API share one address.

@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/<filename>")
def frontend_file(filename):
    if filename not in STATIC_FILES:
        return error_response(404, "not_found", "Not found.")
    return send_from_directory(BASE_DIR, filename)


# --- Error handlers ---------------------------------------------------------

@app.errorhandler(ApiError)
def handle_api_error(err):
    return error_response(err.status, err.code, err.message)


@app.errorhandler(404)
def handle_404(_err):
    return error_response(404, "not_found", "Not found.")


@app.errorhandler(405)
def handle_405(_err):
    return error_response(405, "method_not_allowed", "That method is not allowed here.")


@app.errorhandler(Exception)
def handle_unexpected(err):
    # Never leak internals to the browser. Log the detail on the server instead.
    app.logger.exception("Unexpected error: %s", err)
    return error_response(500, "internal_error", "Something went wrong on the server.")


if __name__ == "__main__":
    # Port 5001, not 5000: on recent macOS, AirPlay Receiver already uses 5000.
    port = int(os.environ.get("PORT", "5001"))
    app.run(host="127.0.0.1", port=port, debug=True)
