# 🚗 RideCompare – Smart Ride Fare Comparator

### A Mathematical Model for Multi-Factor Ride Selection under Variable Transportation Conditions

RideCompare is a web-based smart ride comparison platform developed as a science exhibition project for **RSBVP Project 2026**.

It uses mathematical modelling, computational thinking, route information and dynamic simulation to compare estimated ride fares across different transportation options.

The platform helps users understand how distance, travel time, demand and changing transportation conditions can influence ride selection.

> **Project Theme:** Science, Technology, and Innovation for a Sustainable & Viksit Bharat  
> **Sub-theme:** Mathematical Modelling and Computational Thinking

---

## 📌 Table of Contents

- [Project Overview](#-project-overview)
- [Key Features](#-key-features)
- [How It Works](#-how-it-works)
- [Mathematical Model](#-mathematical-model)
- [Recommendation Engine](#-recommendation-engine)
- [Dynamic Simulation](#-dynamic-simulation)
- [Google Maps Integration](#-google-maps-integration)
- [Gemini AI Integration](#-gemini-ai-integration)
- [Research Lab](#-research-lab)
- [Offline Exhibition Demo](#-offline-exhibition-demo)
- [Technology Stack](#-technology-stack)
- [Project Structure](#-project-structure)
- [Installation and Local Setup](#-installation-and-local-setup)
- [Environment Variables](#-environment-variables)
- [Deployment](#-deployment)
- [Limitations](#-limitations)
- [Future Scope](#-future-scope)
- [Project Objective](#-project-objective)

---

## 🌟 Project Overview

Choosing a suitable ride often involves comparing multiple factors, including estimated fare, travel time and changing transportation conditions.

RideCompare addresses this problem through a mathematical and computational approach.

It compares three ride-service-inspired fare models:

- Uber-inspired
- Ola-inspired
- Rapido-inspired

Users can compare three vehicle categories:

- Bike
- Auto
- Cab

The application uses actual route information obtained through Google Maps Platform and applies configurable mathematical fare models to generate estimated prices.

RideCompare is an independent educational project. It does not represent or operate as an official product of any ride-hailing company.

---

## ✨ Key Features

### 1. Multi-Provider Fare Comparison
Compare estimated fares across Uber-inspired, Ola-inspired and Rapido-inspired models for Bike, Auto and Cab categories.

### 2. Route-Based Comparison
- Location autocomplete.
- Source and destination selection.
- Actual road distance.
- Estimated travel duration.
- Route visualization on an interactive map.
- Alternative route support where available.

### 3. Smart Recommendations

RideCompare identifies:

- **Cheapest:** Lowest estimated fare.
- **Fastest:** Shortest estimated route duration.
- **Best Overall:** A mathematical combination of normalized fare and travel-time scores.

### 4. Dynamic Simulator
Experiment with different transportation conditions:

- Normal, Moderate and Heavy Traffic.
- Clear and Rainy Weather.
- Adjustable demand multiplier.

Observe how simulated conditions affect estimated travel time and fare.

### 5. Analytics Dashboard
Explore saved journey data through visual summaries and analytical insights.

### 6. Journey History
- Save journeys explicitly.
- Revisit previously saved comparisons.
- View journey details.
- Maintain a persistent history using SQLite storage.

### 7. Research Lab
Conduct controlled experiments, compare baseline and simulated conditions, rerun experiments and export research results as CSV files.

### 8. Gemini AI Assistant
- AI-generated ride comparison insights.
- Floating AI assistant available throughout the application.
- Contextual explanations to help users understand comparison results.

### 9. Feedback System
Submit project feedback through a dedicated feedback page.

### 10. Offline Exhibition Demo
Explore predefined sample journeys without requiring live Google Maps API calls.

---

## ⚙️ How It Works

The application follows a structured workflow:

1. The user selects a source and destination.
2. Google Maps Platform provides route information.
3. The application obtains route distance and estimated duration.
4. The fare calculation engine processes the route information using configurable fare parameters.
5. Estimated fares are calculated for the selected provider-inspired models and vehicle categories.
6. The recommendation engine evaluates the results.
7. Results are displayed through comparison cards, recommendations, maps and visualizations.
8. Users can save journeys and explore them through History, Analytics and Research Lab.

---

## 🧮 Mathematical Model

RideCompare uses a mathematical fare calculation model.

The estimated fare is calculated using the following components:

**Distance Charge**

Distance Charge = Distance × Per-kilometre Rate

**Time Charge**

Time Charge = Duration × Per-minute Rate

**Raw Fare**

Raw Fare = Base Fare + Distance Charge + Time Charge

**Fare Before Demand**

Fare Before Demand = Maximum (Raw Fare, Minimum Fare)

**Demand-Adjusted Fare**

Demand-Adjusted Fare = Fare Before Demand × Demand Multiplier

**Final Estimated Fare**

Final Fare = Demand-Adjusted Fare + Fixed Charges

The calculation uses decimal arithmetic and rounds the final result to two decimal places.

### Illustrative Example

Suppose the following parameters are used:

| Parameter | Value |
|---|---:|
| Base Fare | ₹50 |
| Distance | 10 km |
| Per-km Rate | ₹12 |
| Duration | 20 minutes |
| Per-minute Rate | ₹2 |
| Minimum Fare | ₹80 |
| Demand Multiplier | 1.2 |
| Fixed Charges | ₹10 |

Calculation:

- Distance Charge = 10 × 12 = ₹120
- Time Charge = 20 × 2 = ₹40
- Raw Fare = 50 + 120 + 40 = ₹210
- Demand-Adjusted Fare = 210 × 1.2 = ₹252
- Final Estimated Fare = 252 + 10 = **₹262**

This is an illustrative mathematical example, not an actual ride-service quotation.

---

## 🏆 Recommendation Engine

RideCompare uses a multi-factor recommendation model.

### Cheapest

The option with the lowest estimated fare is selected.

### Fastest

The option with the shortest route duration is selected.

### Best Overall

The Best Overall recommendation uses normalized fare and travel-time values.

The normalization formula is:

P = (Fare − Minimum Fare) / (Maximum Fare − Minimum Fare)

T = (Duration − Minimum Duration) / (Maximum Duration − Minimum Duration)

The effective weighted score is:

**Score = (0.50 × P + 0.30 × T) / 0.80**

The effective weights are:

| Factor | Weight |
|---|---:|
| Price | 62.5% |
| Travel Time | 37.5% |

A lower score represents a better overall result.

Availability is not included because actual provider availability is not independently verified.

---

## 🔄 Dynamic Simulation

The Dynamic Simulator allows users to examine how changing transportation conditions can affect a journey.

### Simulation Parameters

| Parameter | Available Conditions |
|---|---|
| Traffic | Normal, Moderate, Heavy |
| Weather | Clear, Rainy |
| Demand | Adjustable multiplier from 1.0x to 2.0x |

### Simulation Behaviour

- Traffic conditions influence simulated travel duration.
- Weather conditions influence simulated travel duration.
- Demand multiplier influences estimated fare.
- The same underlying fare calculation and recommendation methodology is maintained.

The simulator uses illustrative assumptions rather than real-time traffic, weather or market-surge telemetry.

---

## 🗺️ Google Maps Integration

RideCompare integrates Google Maps Platform for geographical and routing functionality.

The integration includes:

- Places API (New) for location search and autocomplete.
- Place Details for location information.
- Routes API for route calculation.
- Traffic-aware route information where supported.
- Alternative routes where available.
- Google Maps JavaScript API for interactive map visualization.

The geographical distance and route duration are based on available Google Maps routing information.

The fare calculations themselves are generated by RideCompare's mathematical models.

---

## 🤖 Gemini AI Integration

RideCompare integrates Google's Gemini API to provide AI-powered assistance.

### AI Insights
Users can receive AI-generated explanations related to ride comparison results.

### Floating AI Assistant
A floating chatbot is available across the application to answer questions related to RideCompare and its functionality.

### Technical Implementation
- Server-side API integration.
- API key stored in environment variables.
- Dedicated AI status endpoint.
- Dedicated ride-insight endpoint.
- Dedicated chat endpoint.
- Input validation and request-size limits.
- Restricted conversation history.
- Gemini requests are blocked in Offline Exhibition Demo Mode.

AI-generated explanations supplement the mathematical comparison engine. They do not replace its fare calculations.

---

## 🔬 Research Lab

The Research Lab provides an experimental environment for studying ride-selection models.

Features include:

- Controlled simulation experiments.
- Baseline versus simulated comparisons.
- Experiment reruns.
- Research snapshots based on saved journey data.
- Analytical result summaries.
- CSV export for further analysis.

Baseline conditions use Normal Traffic, Clear Weather and a 1.0x demand multiplier.

Simulated conditions allow demand and environmental parameters to be changed for comparative analysis.

Research experiments use stored data and do not require additional Google Maps API calls.

---

## 📴 Offline Exhibition Demo

RideCompare includes an Offline Exhibition Demo Mode designed for demonstrations where live API access may not be available.

It contains five predefined sample routes:

1. Delhi → Agra
2. Delhi → Jaipur
3. Mumbai → Pune
4. Lucknow → Kanpur
5. Delhi CP → Noida Sector 18

### Offline Demo Characteristics

- Uses predefined route data.
- Does not require Google Maps API calls.
- Uses local visual assets.
- Includes fare comparison and recommendation functionality.
- Keeps demo data separate from normal journey history, analytics and research records.
- Does not silently switch from live mode to demo mode.

Live routing and Gemini AI features require internet access and valid API configuration.

---

## 💻 Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Backend programming |
| Flask | Web application framework |
| HTML5 | Page structure |
| CSS3 | Styling and responsive design |
| JavaScript | Frontend functionality |
| SQLite | Data storage |
| Google Maps Platform | Places, Routes and Maps |
| Google Gemini API | AI-powered assistance |
| Chart.js | Data visualization |
| Waitress | Production WSGI server |
| Git & GitHub | Version control |
| Render | Application hosting |

---

## 📁 Project Structure

The project follows a Flask-based application structure.

Key components include:

- `app.py` – Application entry point.
- `requirements.txt` – Python dependencies.
- `.env.example` – Environment variable template.
- `tests/` – Automated test suite.
- `ridecompare/` – Main application package, services, templates and static assets.
- `README.md` – Project documentation.

The application separates fare calculation, recommendations, simulations, history, analytics, research and feedback into dedicated service components.

---

## 🚀 Installation and Local Setup

### Prerequisites

Install the following:

- Python 3.12
- Git
- A code editor such as Visual Studio Code

### 1. Clone the Repository

```bash
git clone https://github.com/codecraftpython-dev/Ridecompare-RSBVP-project-2026.git
```

### 2. Open the Project Directory

```bash
cd Ridecompare-RSBVP-project-2026
```

### 3. Create a Virtual Environment

```bash
python -m venv .venv
```

### 4. Activate the Virtual Environment

Windows Command Prompt:

```bash
.venv\Scripts\activate
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 5. Install Dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure Environment Variables

Create a `.env` file using `.env.example` as the reference and add the required API credentials.

Never upload your `.env` file or expose API keys publicly.

### 7. Run the Application

```bash
python app.py
```

If the application is configured to use a separate Waitress production command, use the deployment command documented below.

Open the local application address printed by the Flask server in your browser.

---

## 🔐 Environment Variables

The application uses environment variables to manage API credentials and configuration.

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Google Gemini API authentication |
| `GOOGLE_MAPS_BROWSER_KEY` | Browser-side Google Maps integration |
| `GOOGLE_MAPS_SERVER_KEY` | Server-side Google Maps requests |
| `GEMINI_MODEL` | Gemini model configuration, if configured |
| `GEMINI_TIMEOUT_SECONDS` | Optional Gemini request timeout configuration |

Use `.env.example` to check the expected configuration.

**Security Note:** Never commit API keys, passwords or private credentials to GitHub.

---

## ☁️ Deployment

RideCompare is deployed using **Render**.

The production application uses Waitress as its WSGI server.

Start command:

```bash
waitress-serve --listen=0.0.0.0:$PORT app:app
```

Configure the required environment variables in the Render dashboard before deployment.

The repository is connected to GitHub for source-code version control and deployment.

---

## ⚠️ Limitations

RideCompare is an educational mathematical modelling and simulation project.

- Fare values are estimated using configurable mathematical models.
- They are not official or live Uber, Ola or Rapido quotations.
- Actual provider pricing, availability and discounts are not verified.
- Ride booking and payment functionality are not provided.
- Driver tracking is not provided.
- Simulated traffic, weather and demand conditions are illustrative assumptions.
- Google Maps live functionality depends on internet access, API credentials, quotas and service availability.
- Gemini AI functionality depends on internet access and valid API configuration.
- Offline Demo Mode uses predefined sample routes rather than live geographical routing.

---

## 🔮 Future Scope

Possible future research directions include:

- Calibration of mathematical fare parameters using independently collected datasets.
- Validation of simulated conditions against real-world observations.
- Additional transportation models.
- More advanced multi-factor optimization.
- Expanded research and statistical analysis.

These are potential future directions, not claims about currently implemented features.

---

## 🎯 Project Objective

The primary objective of RideCompare is to demonstrate how mathematical modelling and computational thinking can be applied to a real-world transportation problem.

By combining route information, fare estimation, normalization, weighted recommendations and dynamic simulation, the project demonstrates a systematic approach to multi-factor decision-making.

RideCompare aims to make transportation comparison easier to understand while showcasing the practical application of mathematics, programming and technology.

---

## 👨‍💻 Project Information

**Project Name:** RideCompare – Smart Ride Fare Comparator

**Project Year:** 2026

**Project Category:** Science Exhibition / Mathematical Modelling / Computational Thinking

**Repository:** [RideCompare on GitHub](https://github.com/codecraftpython-dev/Ridecompare-RSBVP-project-2026)

**Deployment Platform:** Render

---

© 2026 RideCompare. All rights reserved.