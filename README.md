# Procalia – Indian Food Nutrition Search Engine

**Procalia** is a web-based nutrition search and food analysis system that helps users explore nutritional information for Indian and other foods. It combines a local Indian food dataset with the **USDA FoodData Central API** to provide food search, nutritional details, dietary filtering, and serving-size-based nutrition calculations.

The application is developed using Python Flask for the backend and HTML, CSS, and JavaScript for the frontend.

---

## 1. Project Overview

Finding reliable nutritional information for everyday Indian foods can be challenging. Procalia addresses this by providing a centralized platform where users can search for foods and view their nutritional values through a simple and user-friendly interface.

The system combines locally stored Indian food records with data retrieved from the USDA FoodData Central API, making food information easier to explore.

## 2. Project Objectives

- Develop a user-friendly web-based nutrition search application.
- Provide nutritional information for Indian and other food items.
- Integrate a local food dataset with the USDA FoodData Central API.
- Allow users to filter foods based on dietary preferences.
- Calculate nutritional values according to selected serving sizes.
- Present food information through a clean and responsive interface.

## 3. Key Features

### Food Search
- Search for food items by name.
- Display results from the local Indian food dataset and USDA FoodData Central API.
- Load the local Indian food records when the search field is empty.
- Restore the default Indian food results when the search is cleared.

### Nutritional Information
Display important nutritional values, including:

- Calories
- Protein
- Carbohydrates
- Fat
- Fiber

### Dietary Filters
Users can filter food items using the available dietary categories:

- Vegetarian
- Vegan
- Non-vegetarian
- Gluten-free
- Dairy-free

Multiple dietary filters can be selected together.

### Serving Size Calculator
- Select serving sizes of 50 g, 100 g, 150 g, or 200 g.
- Automatically recalculate nutritional values based on the selected serving size.
- Display updated nutritional information without manually calculating values.

### Food Categories and Sorting
- Browse food items using category filters.
- Sort food results using the available sorting options.

## 4. Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python |
| Backend Framework | Flask |
| Local Data Storage | JSON |
| External Nutrition Data | USDA FoodData Central API |
| Environment Configuration | Python dotenv |
| Development Environment | Visual Studio Code |

## 5. Food Data Sources

Procalia uses two sources of nutritional information:

**1. Local Indian Food Dataset**

The application includes approximately 620 Indian food records. The dataset is stored in `foods.json` and uses nutritional references from:

- Indian Food Composition Tables (IFCT), 2017
- Gopalan et al., 2004

**2. USDA FoodData Central API**

The application integrates the USDA FoodData Central API to retrieve additional food information through online search.

## 6. System Architecture

Procalia follows a frontend–backend architecture.

**Frontend:**
- `index.html` provides the structure of the application.
- `styles.css` controls the visual appearance and layout.
- `script.js` handles user interactions, search operations, filters, and serving-size calculations.

**Backend:**
- `app.py` runs the Flask application and handles backend operations.
- The backend connects the frontend with the local food dataset and external nutrition API.

**Data Storage:**
- `foods.json` stores the local Indian food records.
- The USDA API provides additional food information.
- `.env` stores the API key securely as an environment variable.

## 7. Frontend and Backend Integration – Completed

The frontend and backend have been successfully connected using Flask.

The application supports communication between the user interface and backend services. Users can search for foods, retrieve nutritional information, apply dietary filters, and calculate nutritional values according to serving size.

The website has been run and tested locally, and its main features are functioning.

## 8. Project Structure

```text
procalia/
│
├── app.py
├── index.html
├── styles.css
├── script.js
├── foods.json
│
├── static/
│   └── images/
│       └── hero-bowl.png
│
├── requirements.txt
├── README.md
├── .gitignore
├── .env.example
├── test_app.py
└── .env
```

**Note:** `.env` is a local configuration file and must not be uploaded to GitHub. The `.env.example` file provides the required environment variable format without exposing the actual API key.

## 9. Installation and Execution

Follow these steps to run Procalia locally.

### Prerequisites

- Python 3
- pip
- Visual Studio Code (recommended)
- USDA FoodData Central API key for external food search

### Step 1: Clone the Repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
```

Replace `YOUR_GITHUB_REPOSITORY_URL` with the actual repository URL.

### Step 2: Navigate to the Project Folder

```bash
cd procalia
```

### Step 3: Create a Virtual Environment

```bash
python3 -m venv .venv
```

### Step 4: Activate the Virtual Environment

For macOS and Linux:

```bash
source .venv/bin/activate
```

### Step 5: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 6: Configure the API Key

Create a `.env` file in the project root directory and add:

```env
USDA_API_KEY=your_actual_api_key
```

Replace the placeholder with your own USDA FoodData Central API key.

### Step 7: Run the Application

```bash
python3 app.py
```

### Step 8: Open the Website

Open your browser and visit:

```text
http://127.0.0.1:5001/
```

The Procalia application should now be accessible locally.

## 10. Testing

The application has been run locally to verify the frontend and backend integration and the main user-facing features.

The frontend test suite has also reported 10 passing tests during development.

## 11. Future Enhancements

Possible future improvements include:

- User accounts and personalized nutrition profiles.
- Daily food intake tracking.
- Meal planning and nutrition summaries.
- Additional Indian regional food records.
- Enhanced nutritional analysis and reporting.
- Improved mobile responsiveness.


## 12. Conclusion

Procalia provides a simple and accessible platform for exploring nutritional information about Indian and other foods. By combining a local Indian food dataset with the USDA FoodData Central API, the system offers food search, nutritional details, dietary filtering, and serving-size calculations through an integrated web application.

The project demonstrates the practical use of frontend technologies, Python Flask, JSON-based data storage, and external API integration to develop a functional nutrition search system.
