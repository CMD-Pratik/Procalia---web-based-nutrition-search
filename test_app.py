"""Basic tests. Run from the project folder with:  pytest

None of these tests contact USDA: network calls are replaced with fakes.
"""

import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as procalia  # noqa: E402


# ---------- helpers ----------

class FakeResponse:
    def __init__(self, status_code=200, data=None, bad_json=False):
        self.status_code = status_code
        self._data = data
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._data


SEARCH_ROW = [
    {"nutrientId": 1008, "nutrientNumber": "208", "unitName": "KCAL", "value": 165},
    {"nutrientId": 1003, "nutrientNumber": "203", "unitName": "G", "value": 31.02},
    {"nutrientId": 1005, "nutrientNumber": "205", "unitName": "G", "value": 0},
    {"nutrientId": 1004, "nutrientNumber": "204", "unitName": "G", "value": 3.57},
]

RAW_SEARCH = {
    "totalHits": 2,
    "totalPages": 1,
    "foods": [
        {"fdcId": 1, "description": "Chicken breast", "dataType": "SR Legacy",
         "foodCategory": "Poultry Products", "foodNutrients": SEARCH_ROW},
        {"fdcId": 1, "description": "Chicken breast", "dataType": "SR Legacy",
         "foodNutrients": SEARCH_ROW},  # same ID -> duplicate
        {"description": "No id, should be skipped"},
    ],
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("USDA_API_KEY", "test-key")
    return procalia.app.test_client()


# ---------- input validation ----------

def test_search_requires_query():
    for args in ({}, {"q": ""}, {"q": "   "}):
        with pytest.raises(procalia.ApiError) as err:
            procalia.validate_search_params(args)
        assert err.value.status == 400 and err.value.code == "missing_query"


def test_search_defaults():
    params = procalia.validate_search_params({"q": " chicken "})
    assert params["query"] == "chicken"
    assert params["page"] == 1
    assert params["page_size"] == procalia.DEFAULT_PAGE_SIZE
    assert params["data_types"] == procalia.DEFAULT_DATA_TYPES


@pytest.mark.parametrize("args", [
    {"q": "x", "page": "0"},
    {"q": "x", "page": "abc"},
    {"q": "x", "page_size": "0"},
    {"q": "x", "page_size": "9999"},
    {"q": "x", "data_type": "pizza"},
    {"q": "x" * 101},
])
def test_search_rejects_bad_input(args):
    with pytest.raises(procalia.ApiError) as err:
        procalia.validate_search_params(args)
    assert err.value.status == 400


def test_data_type_is_case_insensitive():
    params = procalia.validate_search_params({"q": "x", "data_type": "branded, FOUNDATION"})
    assert params["data_types"] == ["Branded", "Foundation"]


@pytest.mark.parametrize("bad", ["abc", "-5", "0", "1.5", "", "12345678901"])
def test_fdc_id_rejects_bad_values(bad):
    with pytest.raises(procalia.ApiError):
        procalia.validate_fdc_id(bad)


def test_fdc_id_accepts_digits():
    assert procalia.validate_fdc_id("171477") == 171477


# ---------- nutrition normalization ----------

def test_extract_nutrients_search_shape():
    n = procalia.extract_nutrients(SEARCH_ROW)
    assert n == {"calories_kcal": 165.0, "protein_g": 31.02, "carbs_g": 0.0,
                 "fat_g": 3.57, "fiber_g": None}


def test_extract_nutrients_details_shape():
    rows = [{"nutrient": {"number": "203", "unitName": "g"}, "amount": 20.5},
            {"nutrient": {"number": "291", "unitName": "g"}, "amount": 3}]
    n = procalia.extract_nutrients(rows)
    assert n["protein_g"] == 20.5 and n["fiber_g"] == 3.0 and n["fat_g"] is None


def test_missing_nutrients_are_none_not_zero():
    assert all(v is None for v in procalia.extract_nutrients([]).values())
    assert all(v is None for v in procalia.extract_nutrients(None).values())


def test_milligrams_are_converted_to_grams():
    rows = [{"nutrientNumber": "203", "unitName": "MG", "value": 500}]
    assert procalia.extract_nutrients(rows)["protein_g"] == 0.5


def test_unknown_unit_is_not_guessed():
    rows = [{"nutrientNumber": "203", "unitName": "IU", "value": 500}]
    assert procalia.extract_nutrients(rows)["protein_g"] is None


def test_kilojoules_are_not_used_as_calories():
    rows = [{"nutrientNumber": "208", "unitName": "KJ", "value": 690}]
    assert procalia.extract_nutrients(rows)["calories_kcal"] is None


def test_atwater_energy_is_used_when_208_missing():
    rows = [{"nutrientNumber": "957", "unitName": "KCAL", "value": 120}]
    assert procalia.extract_nutrients(rows)["calories_kcal"] == 120.0


def test_serving_is_separate_from_per_100g_basis():
    raw = {"fdcId": 5, "description": "Granola", "dataType": "Branded",
           "servingSize": 40, "servingSizeUnit": "GRM",
           "householdServingFullText": "1/2 cup", "foodNutrients": SEARCH_ROW}
    food = procalia.normalize_food(raw)
    assert food["basis"] == "per_100g"
    assert food["serving"] == {"size": 40, "unit": "g", "household_text": "1/2 cup"}


def test_no_serving_means_none():
    food = procalia.normalize_food({"fdcId": 5, "description": "Lentils", "foodNutrients": []})
    assert food["serving"] is None


def test_branded_liquid_basis_is_per_100ml():
    raw = {"fdcId": 6, "description": "Juice", "dataType": "Branded", "servingSizeUnit": "ml"}
    assert procalia.normalize_food(raw)["basis"] == "per_100ml"


def test_category_handles_string_and_object():
    assert procalia.get_category({"foodCategory": "Dairy"}) == "Dairy"
    assert procalia.get_category({"foodCategory": {"description": "Dairy"}}) == "Dairy"
    assert procalia.get_category({"brandedFoodCategory": "Snacks"}) == "Snacks"
    assert procalia.get_category({}) is None


def test_malformed_foods_return_none():
    assert procalia.normalize_food("nope") is None
    assert procalia.normalize_food({"fdcId": "x", "description": "a"}) is None
    assert procalia.normalize_food({"fdcId": 1}) is None


def test_search_response_is_deduplicated_and_skips_bad_rows():
    body = procalia.normalize_search_response(RAW_SEARCH, page=1, page_size=25)
    assert len(body["results"]) == 1
    assert body["total_hits"] == 2


def test_search_response_without_foods_is_an_error():
    with pytest.raises(procalia.ApiError) as err:
        procalia.normalize_search_response({}, 1, 25)
    assert err.value.status == 502


# ---------- USDA error handling ----------

@pytest.mark.parametrize("status, expected", [
    (429, 429), (404, 404), (403, 502), (500, 502),
])
def test_usda_status_codes_are_translated(monkeypatch, client, status, expected):
    monkeypatch.setattr(procalia.requests, "get", lambda *a, **k: FakeResponse(status))
    response = client.get("/api/foods/search?q=rice")
    assert response.status_code == expected
    assert "error" in response.get_json()


def test_timeout_returns_504(monkeypatch, client):
    def boom(*a, **k):
        raise requests.exceptions.Timeout()
    monkeypatch.setattr(procalia.requests, "get", boom)
    assert client.get("/api/foods/search?q=rice").status_code == 504


def test_network_failure_returns_502(monkeypatch, client):
    def boom(*a, **k):
        raise requests.exceptions.ConnectionError()
    monkeypatch.setattr(procalia.requests, "get", boom)
    assert client.get("/api/foods/search?q=rice").status_code == 502


def test_invalid_json_from_usda_returns_502(monkeypatch, client):
    monkeypatch.setattr(procalia.requests, "get", lambda *a, **k: FakeResponse(200, bad_json=True))
    assert client.get("/api/foods/search?q=rice").status_code == 502


def test_api_key_goes_in_header_not_url(monkeypatch, client):
    seen = {}
    def fake_get(url, params=None, headers=None, timeout=None):
        seen.update(url=url, params=params, headers=headers, timeout=timeout)
        return FakeResponse(200, RAW_SEARCH)
    monkeypatch.setattr(procalia.requests, "get", fake_get)
    client.get("/api/foods/search?q=rice")
    assert seen["headers"]["X-Api-Key"] == "test-key"
    assert "api_key" not in (seen["params"] or {})
    assert seen["timeout"] == procalia.REQUEST_TIMEOUT_SECONDS


# ---------- endpoints ----------

def test_health(client):
    body = client.get("/api/health").get_json()
    assert body["status"] == "ok" and body["usda_key_configured"] is True


def test_search_empty_query_is_400(client):
    response = client.get("/api/foods/search?q=")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "missing_query"


def test_search_success(monkeypatch, client):
    monkeypatch.setattr(procalia.requests, "get", lambda *a, **k: FakeResponse(200, RAW_SEARCH))
    body = client.get("/api/foods/search?q=chicken").get_json()
    assert body["query"] == "chicken"
    assert body["results"][0]["nutrients"]["protein_g"] == 31.02


def test_missing_api_key_is_500(monkeypatch):
    monkeypatch.delenv("USDA_API_KEY", raising=False)
    response = procalia.app.test_client().get("/api/foods/search?q=rice")
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "server_misconfigured"


def test_details_invalid_id_is_400(client):
    assert client.get("/api/foods/abc").status_code == 400


def test_details_success_includes_portions(monkeypatch, client):
    raw = {"fdcId": 9, "description": "Cheddar", "dataType": "SR Legacy",
           "foodCategory": {"description": "Dairy"}, "foodNutrients": [],
           "foodPortions": [{"amount": 1, "modifier": "slice", "gramWeight": 28}]}
    monkeypatch.setattr(procalia.requests, "get", lambda *a, **k: FakeResponse(200, raw))
    body = client.get("/api/foods/9").get_json()
    assert body["category"] == "Dairy"
    assert body["portions"] == [{"amount": 1, "description": "slice", "gram_weight": 28}]


def test_unknown_route_returns_json_404(client):
    response = client.get("/nothing-here")
    assert response.status_code == 404 and "error" in response.get_json()


def test_env_file_cannot_be_downloaded(client):
    assert client.get("/.env").status_code == 404
