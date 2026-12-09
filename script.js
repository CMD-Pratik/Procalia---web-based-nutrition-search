
/* =====================================================
   PROCALIA - Food Search
   Indian + USDA Food Database
   Search, nutrition filters, categories, sorting,
   serving-size calculator and dietary labels/filters
   ===================================================== */

/* ---------- 1. DOM REFERENCES ---------- */

const $ = (id) => document.getElementById(id);

const inputs = {
  protein: $("protein"),
  minCal: $("minCal"),
  maxCal: $("maxCal"),
  query: $("query"),
  category: $("category"),
  sort: $("sort"),
};

const form = $("filters");
const resultsEl = $("results");
const countEl = $("count");

let allFoods = [];
let searchTimer;
let latestSearchId = 0;

/* Serving-size calculator settings.
   Nutrition data is stored per 100 g (or per 100 ml). */
const SERVING_SIZES = [50, 100, 150, 200];
const DEFAULT_SERVING = 100;

// Remembers the serving size chosen on each card (food key -> size),
// so it survives filtering, sorting and re-rendering.
const servingSizes = new Map();

/* ---------- 2. NORMALIZE FOOD DATA ---------- */

function normalizeUSDAFood(food) {
  return {
    id: `usda-${food.fdc_id}`,
    key: `usda-${food.fdc_id ?? food.name}`,
    fdc_id: food.fdc_id,
    name: food.name || "Unnamed food",
    category: food.category || food.data_type || "Other",
    serving: food.basis === "per_100ml" ? "100 ml" : "100 g",
    kcal: food.nutrients?.calories_kcal ?? null,
    protein: food.nutrients?.protein_g ?? null,
    carbs: food.nutrients?.carbs_g ?? null,
    fat: food.nutrients?.fat_g ?? null,
    fiber: food.nutrients?.fiber_g ?? null,
    ...dietFields(food),
    source: food.data_type
      ? `USDA · ${food.data_type}`
      : "USDA FoodData Central",
  };
}

function normalizeIndianFood(food) {
  return {
    id: `indian-${food.id ?? food.name}`,
    key: `indian-${food.id ?? food.name}`,
    fdc_id: null,
    name: food.name || "Unnamed food",
    category: food.category || "Indian foods",
    serving: food.basis === "per_100ml" ? "100 ml" : "100 g",
    kcal: food.nutrients?.calories_kcal ?? null,
    protein: food.nutrients?.protein_g ?? null,
    carbs: food.nutrients?.carbs_g ?? null,
    fat: food.nutrients?.fat_g ?? null,
    fiber: food.nutrients?.fiber_g ?? null,
    ...dietFields(food),
    source: food.source || "Indian food dataset",
  };
}

/* ---------- 2b. DIETARY DATA ---------- */
/* The server sends the same structure for Indian and USDA foods:
   food.dietary = {
     diet_type: "vegan" | "vegetarian" | "non_vegetarian" | "unknown",
     gluten_free: true | false | null,    (null = not verified)
     dairy_free:  true | false | null,
     notes: [...]
   }
   Anything missing or unexpected is treated as unknown, never as a match. */

const DIET_TYPES = ["vegan", "vegetarian", "non_vegetarian"];

function readDietary(food) {
  const raw = food && typeof food.dietary === "object" && food.dietary
    ? food.dietary
    : {};

  // Older API responses only had a flat "diet" string.
  const type = raw.diet_type ?? food?.diet;

  return {
    diet_type: DIET_TYPES.includes(type) ? type : "unknown",
    gluten_free: raw.gluten_free === true || raw.gluten_free === false
      ? raw.gluten_free
      : null,
    dairy_free: raw.dairy_free === true || raw.dairy_free === false
      ? raw.dairy_free
      : null,
    notes: Array.isArray(raw.notes) ? raw.notes.filter((n) => typeof n === "string") : [],
  };
}

// Fields every normalized food carries: dietary (full) and diet (flat).
function dietFields(food) {
  const dietary = readDietary(food);
  return { dietary, diet: dietary.diet_type };
}

/* ---------- 3. FETCH FOOD DATA ---------- */

async function fetchResults(url) {
  const response = await fetch(url);

  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`);
  }

  const data = await response.json();

  return Array.isArray(data.results)
    ? data.results
    : [];
}


async function getFoods(query) {
  const searchTerm = (query || "").trim();
  const encoded = encodeURIComponent(searchTerm);

  // Always load Indian foods. With a blank query, this returns all 620.
  const indianResponse = await fetch(
    `/api/indian-foods/search?q=${encoded}`
  );

  if (!indianResponse.ok) {
    throw new Error("Could not load Indian food data.");
  }

  const indianData = await indianResponse.json();

  const indianFoods = (indianData.results || []).map((food) => ({
    id: food.id,
    key: `indian-${food.id ?? food.name}`,
    name: food.name || "Unnamed food",
    category: food.category || "Indian foods",
    serving: "100 g",
    kcal: food.nutrients?.calories_kcal ?? null,
    protein: food.nutrients?.protein_g ?? null,
    carbs: food.nutrients?.carbs_g ?? null,
    fat: food.nutrients?.fat_g ?? null,
    fiber: food.nutrients?.fiber_g ?? null,
    tags: [],
    ...dietFields(food),
    source: "Indian food dataset",
  }));

  // USDA needs a food-name query, so skip it when the search is blank.
  if (!searchTerm) {
    return indianFoods;
  }

  // Search USDA alongside the Indian database.
  const usdaResponse = await fetch(
    `/api/foods/search?q=${encoded}`
  );

  if (!usdaResponse.ok) {
    console.warn("USDA search unavailable. Showing Indian results.");
    return indianFoods;
  }

  const usdaData = await usdaResponse.json();

  const usdaFoods = (usdaData.results || []).map((food) => ({
    id: food.fdc_id,
    key: `usda-${food.fdc_id ?? food.name}`,
    name: food.name || "Unnamed food",
    category: food.category || food.data_type || "Other",
    serving: food.basis === "per_100ml" ? "100 ml" : "100 g",
    kcal: food.nutrients?.calories_kcal ?? null,
    protein: food.nutrients?.protein_g ?? null,
    carbs: food.nutrients?.carbs_g ?? null,
    fat: food.nutrients?.fat_g ?? null,
    fiber: food.nutrients?.fiber_g ?? null,
    tags: [],
    ...dietFields(food),
    source: "USDA",
  }));

  return [...indianFoods, ...usdaFoods];
}


/* ---------- 4. VALIDATION ---------- */

function validate() {
  const errors = {};

  const check = (key, label, max) => {
    const raw = inputs[key].value.trim();

    if (raw === "") return null;

    const number = Number(raw);

    if (!Number.isFinite(number)) {
      errors[key] = `${label} must be a valid number.`;
    } else if (number < 0) {
      errors[key] = `${label} cannot be negative.`;
    } else if (number > max) {
      errors[key] = `${label} cannot exceed ${max}.`;
    }

    return number;
  };

  check("protein", "Protein", 100);

  const min = check("minCal", "Minimum calories", 1500);
  const max = check("maxCal", "Maximum calories", 1500);

  if (
    !errors.minCal &&
    !errors.maxCal &&
    min !== null &&
    max !== null &&
    min > max
  ) {
    errors.maxCal =
      "Maximum calories must be at least the minimum.";
  }

  return errors;
}

function showErrors(errors) {
  ["protein", "minCal", "maxCal"].forEach((key) => {
    const errorElement = $(key + "Err");

    if (errorElement) {
      errorElement.textContent = errors[key] || "";
    }

    inputs[key].setAttribute(
      "aria-invalid",
      errors[key] ? "true" : "false"
    );
  });
}

/* ---------- 5. FILTER AND SORT ---------- */
/* Filters and sorting compare the original per-100 g values,
   so results do not reshuffle when a card's serving changes. */

const sorters = {
  "protein-desc": (a, b) =>
    (b.protein ?? -Infinity) -
    (a.protein ?? -Infinity),

  "protein-asc": (a, b) =>
    (a.protein ?? Infinity) -
    (b.protein ?? Infinity),

  "cal-asc": (a, b) =>
    (a.kcal ?? Infinity) -
    (b.kcal ?? Infinity),

  "cal-desc": (a, b) =>
    (b.kcal ?? -Infinity) -
    (a.kcal ?? -Infinity),
};

// Each rule answers "yes" (verified match), "no" (verified mismatch)
// or "unknown" (not verified). Only "yes" can match a filter.
const dietRules = {
  vegetarian: (d) =>
    d.diet_type === "unknown" ? "unknown"
      : ["vegan", "vegetarian"].includes(d.diet_type) ? "yes" : "no",
  vegan: (d) =>
    d.diet_type === "unknown" ? "unknown"
      : d.diet_type === "vegan" ? "yes" : "no",
  nonveg: (d) =>
    d.diet_type === "unknown" ? "unknown"
      : d.diet_type === "non_vegetarian" ? "yes" : "no",
  gf: (d) => d.gluten_free === null ? "unknown" : d.gluten_free ? "yes" : "no",
  df: (d) => d.dairy_free === null ? "unknown" : d.dairy_free ? "yes" : "no",
};

function getSelectedDiets() {
  return [
    ...document.querySelectorAll('input[name="diet"]:checked'),
  ]
    .map((input) => input.value.trim().toLowerCase())
    .filter((value) => value in dietRules);
}

// AND logic: with several filters ticked, a food must verifiably match all.
function matchesDiets(food, selectedDiets) {
  const dietary = readDietary(food);
  return selectedDiets.every((diet) => dietRules[diet](dietary) === "yes");
}

function filterFoods({ ignoreDiet = false } = {}) {
  const minProtein =
    inputs.protein.value.trim() === ""
      ? null
      : Number(inputs.protein.value);

  const minCal =
    inputs.minCal.value.trim() === ""
      ? null
      : Number(inputs.minCal.value);

  const maxCal =
    inputs.maxCal.value.trim() === ""
      ? null
      : Number(inputs.maxCal.value);

  const category = inputs.category.value;

  const selectedDiets = ignoreDiet ? [] : getSelectedDiets();

  return allFoods
    .filter((food) => {

      // Dietary filter: every selected option must be verified.
      if (!matchesDiets(food, selectedDiets)) return false;

      // Protein filter.
      // Missing protein is allowed when no protein
      // minimum has been entered.
      if (minProtein !== null) {
        if (
          food.protein === null ||
          food.protein === undefined ||
          food.protein < minProtein
        ) {
          return false;
        }
      }

      // Minimum calorie filter.
      if (minCal !== null) {
        if (
          food.kcal === null ||
          food.kcal === undefined ||
          food.kcal < minCal
        ) {
          return false;
        }
      }

      // Maximum calorie filter.
      if (maxCal !== null) {
        if (
          food.kcal === null ||
          food.kcal === undefined ||
          food.kcal > maxCal
        ) {
          return false;
        }
      }

      // Category filter.
      if (category && food.category !== category) {
        return false;
      }

      return true;
    })
    .sort(
      sorters[inputs.sort.value] ||
      sorters["protein-desc"]
    );
}

/* ---------- 6. SAFE HTML AND DISPLAY ---------- */

function escapeHTML(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (character) => {
      const entities = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      };

      return entities[character];
    }
  );
}

function displayNumber(value, digits = 1) {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(Number(value))
  ) {
    return "—";
  }

  return Number(value)
    .toFixed(digits)
    .replace(/\.0$/, "");
}

/* ---------- 7. SERVING-SIZE CALCULATOR ---------- */

// Stable identifier for a food, used to remember its serving size.
function foodKey(food) {
  return String(food.key ?? food.id ?? food.name);
}

// Foods measured per 100 ml use ml; everything else uses g.
function servingUnit(food) {
  return String(food.serving).includes("ml") ? "ml" : "g";
}

function getServingSize(food) {
  const saved = servingSizes.get(foodKey(food));
  return SERVING_SIZES.includes(saved) ? saved : DEFAULT_SERVING;
}

// original value × selected serving size / 100 (missing values stay missing)
function scaleValue(value, size) {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(Number(value))
  ) {
    return null;
  }

  return (Number(value) * size) / 100;
}

function scaleNutrients(food, size) {
  return {
    kcal: scaleValue(food.kcal, size),
    protein: scaleValue(food.protein, size),
    carbs: scaleValue(food.carbs, size),
    fat: scaleValue(food.fat, size),
    fiber: scaleValue(food.fiber, size),
  };
}

// Re-draw just the card whose serving dropdown changed.
function handleServingChange(event) {
  const select = event.target.closest(".serving-select");
  if (!select) return;

  const key = select.dataset.key;
  const food = allFoods.find((item) => foodKey(item) === key);
  if (!food) return;

  const size = Number(select.value);
  servingSizes.set(key, SERVING_SIZES.includes(size) ? size : DEFAULT_SERVING);

  const card = select.closest(".card");
  if (!card) return;

  card.outerHTML = cardHTML(food);

  // Keep keyboard focus on the dropdown after the card is redrawn.
  const selects = resultsEl.querySelectorAll(".serving-select");
  const newSelect = [...selects].find((item) => item.dataset.key === key);
  if (newSelect) newSelect.focus();
}

/* ---------- 8. FOOD CARDS ---------- */

const DIET_BADGES = {
  vegan: { label: "Vegan", cls: "vegan" },
  vegetarian: { label: "Vegetarian", cls: "vegetarian" },
  non_vegetarian: { label: "Non-vegetarian", cls: "non-veg" },
  unknown: { label: "Unverified", cls: "unverified" },
};

function dietBadgeHTML(food) {
  const badge = DIET_BADGES[readDietary(food).diet_type];
  const title = badge.cls === "unverified"
    ? ' title="Vegetarian/vegan status could not be verified from the available data"'
    : "";
  return `<span class="type ${badge.cls}"${title}>${badge.label}</span>`;
}

function dietTagsHTML(food) {
  const d = readDietary(food);
  const tag = (value, yes, no, unknown) => {
    if (value === true) return `<span class="tag">${yes}</span>`;
    if (value === false) return `<span class="tag warn">${no}</span>`;
    return `<span class="tag unverified">${unknown}</span>`;
  };
  const notes = d.notes.length
    ? ` title="${escapeHTML(d.notes.join(" "))}"`
    : "";
  return `<span class="tags-inner"${notes}>${
    tag(d.gluten_free, "Gluten-free", "Contains gluten", "Gluten: unverified")
  }${
    tag(d.dairy_free, "Dairy-free", "Contains dairy", "Dairy: unverified")
  }</span>`;
}


function cardHTML(food) {
  const size = getServingSize(food);
  const unit = servingUnit(food);
  const key = escapeHTML(foodKey(food));
  const nutrients = scaleNutrients(food, size);

  const hasMacros = [
    nutrients.protein,
    nutrients.carbs,
    nutrients.fat,
  ].every((value) => value !== null);

  const p = hasMacros ? nutrients.protein * 4 : 0;
  const c = hasMacros ? nutrients.carbs * 4 : 0;
  const fatCalories = hasMacros ? nutrients.fat * 9 : 0;
  const total = p + c + fatCalories || 1;

  const pct = (n) => ((n / total) * 100).toFixed(1);

  const name = escapeHTML(food.name);
  const category = escapeHTML(food.category);

  const servingOptions = SERVING_SIZES.map(
    (option) =>
      `<option value="${option}"${option === size ? " selected" : ""}>${option} ${unit}</option>`
  ).join("");

  const macroBar = hasMacros
    ? `<div class="bar-macro" role="img" aria-label="Calories from protein ${pct(p)}%, carbs ${pct(c)}%, fat ${pct(fatCalories)}% for a ${size} ${unit} serving">
        <div class="seg p" style="width:${pct(p)}%"></div>
        <div class="seg c" style="width:${pct(c)}%"></div>
        <div class="seg f" style="width:${pct(fatCalories)}%"></div>
      </div>`
    : `<p class="meta">Macronutrient breakdown unavailable</p>`;

  return `
    <article class="card">
      <div class="card-top">
        <div>
          <h3>${name}</h3>
          <div class="meta">${category} · ${size} ${unit}</div>
        </div>
        ${dietBadgeHTML(food)}
      </div>

      <label class="serving">
        <span class="serving-label">Serving size</span>
        <select class="serving-select" data-key="${key}" aria-label="Serving size for ${name}">
          ${servingOptions}
        </select>
      </label>

      <div class="big">
        <strong>${displayNumber(nutrients.protein)}<small>g</small></strong>
        <span>${displayNumber(nutrients.kcal, 0)} kcal</span>
      </div>

      ${macroBar}

      <div class="macros">
        <span>Protein ${displayNumber(nutrients.protein)} g</span>
        <span>Carbs ${displayNumber(nutrients.carbs)} g</span>
        <span>Fat ${displayNumber(nutrients.fat)} g</span>
        <span>Fiber ${displayNumber(nutrients.fiber)} g</span>
      </div>

      <div class="tags">${dietTagsHTML(food)}</div>
    </article>`;
}


/* ---------- 9. RENDER RESULTS ---------- */

function render() {
  const errors = validate();

  showErrors(errors);

  if (Object.keys(errors).length > 0) {
    countEl.textContent = "Check your filters";
    if ($("dietNote")) $("dietNote").textContent = "";

    resultsEl.innerHTML = `
      <div class="empty">
        <strong>Some values need fixing.</strong>
        Correct the highlighted fields to see results.
      </div>
    `;

    return;
  }

  const list = filterFoods();

  countEl.textContent =
    `${list.length} ${
      list.length === 1 ? "food match" : "foods match"
    }`;

  resultsEl.innerHTML = list.length
    ? list.map(cardHTML).join("")
    : `
      <div class="empty">
        <strong>No foods match these limits.</strong>
        ${emptyHint()}
      </div>
    `;

  showDietNote();
}

/* ---------- 9b. DIETARY MESSAGES ---------- */

function emptyHint() {
  const diets = getSelectedDiets();
  if (diets.includes("vegetarian") && diets.includes("nonveg")) {
    return "Vegetarian and Non-vegetarian cannot both apply to one food. Untick one.";
  }
  if (diets.includes("vegan") && diets.includes("nonveg")) {
    return "Vegan and Non-vegetarian cannot both apply to one food. Untick one.";
  }
  return "Try another search term or adjust your filters.";
}

// Tells the user how many foods were hidden only because their dietary
// status could not be verified (so they are not silently missing).
function showDietNote() {
  const note = $("dietNote");
  if (!note) return;

  const diets = getSelectedDiets();
  if (diets.length === 0) {
    note.textContent = "";
    return;
  }

  const hidden = filterFoods({ ignoreDiet: true }).filter((food) => {
    const dietary = readDietary(food);
    const answers = diets.map((diet) => dietRules[diet](dietary));
    // Hidden ONLY for lack of data: nothing contradicts a selected filter.
    return !answers.includes("no") && answers.includes("unknown");
  }).length;

  note.textContent = hidden
    ? `${hidden} ${hidden === 1 ? "food was" : "foods were"} hidden because the selected dietary information could not be verified.`
    : "";
}

/* ---------- 10. UPDATE CATEGORIES ---------- */

function updateCategories() {
  const previousCategory = inputs.category.value;

  inputs.category.replaceChildren(
    new Option("All categories", "")
  );

  const categories = [
    ...new Set(
      allFoods
        .map((food) => food.category)
        .filter(Boolean)
    ),
  ].sort((a, b) => a.localeCompare(b));

  categories.forEach((category) => {
    inputs.category.add(
      new Option(category, category)
    );
  });

  const categoryExists = [
    ...inputs.category.options,
  ].some(
    (option) => option.value === previousCategory
  );

  inputs.category.value = categoryExists
    ? previousCategory
    : "";
}

/* ---------- 11. LOAD FOODS ---------- */

async function loadFoods(query) {
  const searchTerm = (query || "").trim();
  const searchId = ++latestSearchId;

  resultsEl.textContent = "Loading foods…";
  countEl.textContent = "Loading…";

  try {
    const foods = await getFoods(searchTerm);

    // Ignore older responses if a newer search has started.
    if (searchId !== latestSearchId) return;

    allFoods = foods;
    updateCategories();
    render();
  } catch (error) {
    if (searchId !== latestSearchId) return;

    console.error("Food loading failed:", error);
    countEl.textContent = "Loading failed";
    resultsEl.textContent =
      "Could not load foods. Check that the Procalia server is running, then try again.";
  }
}


/* ---------- 12. EVENT LISTENERS ---------- */


function init() {
  // Search and filter inputs
  form.addEventListener("input", (event) => {
    if (event.target === inputs.query) {
      clearTimeout(searchTimer);

      searchTimer = setTimeout(() => {
        loadFoods(inputs.query.value);
      }, 400);
    } else {
      render();
    }
  });

  // Serving-size dropdowns on the food cards
  resultsEl.addEventListener("change", handleServingChange);

  // Search form submission
  form.addEventListener("submit", (event) => {
    event.preventDefault();

    clearTimeout(searchTimer);
    loadFoods(inputs.query.value);
  });

  // Reset filters and reload foods
  form.addEventListener("reset", () => {
    setTimeout(() => {
      clearTimeout(searchTimer);
      loadFoods(inputs.query.value);
    }, 0);
  });

  // Preset buttons
  document
    .querySelectorAll(".presets [data-p]")
    .forEach((button) => {
      button.addEventListener("click", () => {
        inputs.protein.value = button.dataset.p;
        inputs.minCal.value = "";
        inputs.maxCal.value = button.dataset.c;

        render();
      });
    });

  // Mobile navigation
  const menuButton = $("menuBtn");
  const nav = $("nav");

  if (menuButton && nav) {
    const setMenu = (open) => {
      nav.classList.toggle("open", open);
      menuButton.setAttribute("aria-expanded", String(open));
    };

    menuButton.addEventListener("click", () => {
      setMenu(!nav.classList.contains("open"));
    });

    nav.addEventListener("click", (event) => {
      if (event.target.closest("a")) {
        setMenu(false);
      }
    });
  }

  // Footer year
  const year = $("year");

  if (year) {
    year.textContent = new Date().getFullYear();
  }

  // Initialize categories and display
  updateCategories();
  render();

  // Load all Indian foods when the search box is empty
  loadFoods(inputs.query.value);
}

init();