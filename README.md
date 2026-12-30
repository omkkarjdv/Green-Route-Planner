# 🌱 Green Route Planner

### Air Quality-Aware Route Planning System (Google Maps Platform)

Green Route Planner recommends driving routes by balancing **air quality**, **traffic-aware travel time**, and **distance**. It is powered by the **Google Maps Platform**:

- **Places API (New)** — autocomplete location search with session tokens and coordinate resolution
- **Routes API** — driving routes, live traffic-aware ETA, and alternative routes (`computeAlternativeRoutes`)
- **Air Quality API** — hyperlocal (500 m × 500 m) air quality lookups (`ind_cpcb` India CPCB NAQI + `uaqi` fallback), PM2.5/PM10 concentrations, and optional heatmap tile overlays
- **Maps JavaScript API** — interactive map displaying routes, popups, map pin picker, and optional air quality heatmap

---

## 🏗️ System Architecture

```text
User (React + Vite + Chart.js + Google Maps JS API)
   │
   ├── Loads map directly with VITE_GOOGLE_MAPS_API_KEY (browser-restricted)
   │
   └── Calls Flask REST API (backend/app.py)
          ├── GET  /api/locations                  → Places API (New) Autocomplete
          ├── GET  /api/places/<place_id>          → Places API (New) Details
          ├── POST /api/find-route                 → Routes API + Air Quality API (deduplicated)
          └── GET  /api/air-quality-tiles/...      → Air Quality API Heatmap Tile Proxy
```

---

## ☁️ Google Cloud Setup (Required)

> **Important:** You must create and link a Google Cloud billing account yourself (with a payment method on file). Set a **budget alert** and **per-API quota caps** in Google Cloud Console to keep usage inside the free monthly allowances.

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create or select a project.
2. Open **Billing** and link a billing account to the project.
3. Open **APIs & Services → Library** and enable these **4 APIs**:
   - **Maps JavaScript API**
   - **Routes API**
   - **Air Quality API**
   - **Places API (New)**
4. Open **APIs & Services → Credentials** and create **two restricted API keys**:
   - **Server key** (for `backend/.env` as `GOOGLE_MAPS_API_KEY`):
     - API restrictions: restrict to **Places API (New)**, **Routes API**, and **Air Quality API** only.
     - (In production, also restrict by server IP address.)
   - **Browser key** (for `frontend/.env` as `VITE_GOOGLE_MAPS_API_KEY`):
     - Application restrictions: **HTTP referrers** → add `http://localhost:5173/*` and `http://127.0.0.1:5173/*` (plus your deployed domain).
     - API restrictions: restrict to **Maps JavaScript API** only.
5. *(Recommended)* Go to **Billing → Budgets & alerts** and **APIs & Services → Quotas** to set monthly alerts and daily request caps.

---

## 🚀 Local Setup & Run

### 1. Backend (Flask)

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit backend/.env and set GOOGLE_MAPS_API_KEY
python app.py
```

The backend runs on `http://127.0.0.1:5000`.

### 2. Frontend (React + Vite)

```bash
cd frontend
npm install
cp .env.example .env
# Edit frontend/.env and set VITE_GOOGLE_MAPS_API_KEY
npm run dev
```

Open the URL printed by Vite (default `http://localhost:5173`).

---

## 🧪 Tests & Verification

```bash
# Backend unit tests (mocked Google Maps API responses)
cd backend && venv/bin/python -m unittest test_app.py -v

# Frontend lint and production build
cd frontend && npm run lint && npm run build
```

---

## 🧮 Green Route Scoring

Lower **Green Route Score** is better (0–100):

- **Multiple routes (`scoring_mode: "relative"`):** min-max normalized across routes with weights:
  - **50%** Air Quality (India CPCB NAQI `ind_cpcb` when available on all routes; otherwise Google `uaqi` inverted so higher pollution = higher penalty)
  - **30%** Travel Time (traffic-aware)
  - **20%** Distance
- **Single route (`scoring_mode: "absolute_single_route"`):** reflects absolute air quality burden so a heavily polluted solo route is never scored as `0`.

Air quality lookups are **deduplicated** across routes on a ~110 m grid (`AIR_QUALITY_SAMPLE_POINTS`, default `5`) to minimize per-coordinate API usage.

---

## 📸 Project Preview

> Screenshots below are from the original version prior to the Google Maps migration.

![Green Route Planner Dashboard](images/dashboard.png)
![Green Route Planner Map](images/route-map.png)
![Route Comparison Chart](images/route-comparison.png)
