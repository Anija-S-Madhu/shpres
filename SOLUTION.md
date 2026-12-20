# Shpres: Hands of God
### Data-Driven Winter Outreach & Shelter Coordination

## 1. Problem Statement

During severe winter conditions, people experiencing homelessness face increased risks due to cold weather, limited shelter availability, and delays in receiving assistance.

Outreach teams often depend on phone calls, scattered reports, and manually collected information to decide where help is needed most. Shelter capacity may change throughout the night, making it difficult to coordinate volunteers and available beds efficiently.

This creates several challenges:

- Identifying areas with the greatest need.
- Estimating how many people may require assistance.
- Prioritising vulnerable individuals and high-risk locations.
- Finding shelters with available capacity.
- Preventing teams from being assigned to already-full shelters.
- Adapting outreach plans when conditions change.

There is a need for a coordinated, data-driven system that helps outreach teams make better decisions.

## 2. Our Solution

**Shpres: Hands of God** is a winter outreach and shelter coordination platform designed to support volunteers, outreach coordinators, and shelter teams.

It combines weather information, volunteer reports, demand forecasting, hotspot detection, priority scoring, and shelter-capacity-aware dispatch planning into one coordinated workflow.

Instead of relying entirely on manual coordination, Shpres analyses available information and generates actionable recommendations.

The platform helps answer three important questions:

1. **Where is help needed most?**
2. **How many people may need assistance?**
3. **Which available shelter can accommodate them?**

Shpres is a decision-support system. It proposes outreach plans, but human approval is required before dispatch is finalised.

## 3. How It Works

### Step 1: Weather Monitoring

The platform retrieves weather forecasts using the Open-Meteo API and calculates an internal cold-severity score.

This helps outreach coordinators understand changing weather conditions and identify potentially high-risk nights.

### Step 2: Volunteer Reports

Volunteers can submit location-based reports containing information about people who may need assistance.

A rule-based report parser extracts useful details from English and Roman-script Hindi-English (Hinglish) reports.

Ambiguous reports, missing counts, and unknown locations are flagged for manual review.

### Step 3: Demand Forecasting

Shpres uses a **Poisson-Gamma forecasting model** to estimate potential demand across different zones.

It generates Negative Binomial prediction intervals to represent uncertainty in its estimates.

The model also supports an observation-based learning loop, allowing recorded headcounts to update future estimates.

### Step 4: Hotspot Detection

The platform uses **DBSCAN clustering with Haversine distance** to identify geographical concentrations of reported sightings.

Reports are grouped into hotspots, helping coordinators understand where outreach may be needed.

Median aggregation is used to reduce the impact of duplicate reports.

### Step 5: Explainable Priority Scoring

Each hotspot receives a priority score based on:

- Cold severity.
- Estimated demand.
- Vulnerability indicators.
- Estimated travel time.

The scoring formula is:

**Priority = (C × P × V) / (1 + T_eff)**

Where:

- C = Cold severity.
- P = Estimated demand or population requiring assistance.
- V = Vulnerability factor.
- T_eff = Effective travel time.

This makes prioritisation more transparent by showing the factors contributing to each recommendation.

### Step 6: Shelter-Aware Dispatch Planning

Shpres generates outreach plans using a nearest-neighbour, capacity-constrained routing heuristic.

The system considers:

- Available shelter beds.
- Team availability.
- Estimated demand.
- Shelter capacity.
- Travel-distance estimates.

It prevents team over-allocation and shelter double-booking.

If a shelter becomes full, the platform supports targeted rerouting. When capacity is insufficient, remaining unmet demand is recorded rather than silently ignored.

All proposed dispatch plans require explicit human approval before teams are assigned.

### Step 7: Continuous Monitoring and Evaluation

Outreach observations can be submitted to update the forecasting model.

The analytics module provides rolling one-step-ahead evaluation metrics, helping assess how closely previous forecasts matched recorded observations.

This supports continuous improvement and more informed future planning.

## 4. Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML, CSS, JavaScript |
| Database | Amazon DynamoDB |
| Data Processing | Pandas, NumPy |
| Forecasting | Poisson-Gamma, Negative Binomial |
| Hotspot Detection | DBSCAN, Haversine Distance |
| Routing | Nearest-neighbour heuristic |
| Weather Data | Open-Meteo API |
| Testing | Pytest |
| Version Control | Git and GitHub |

## 5. AWS Integration

Shpres integrates four AWS services in its demo implementation.

| AWS Service | Purpose |
|---|---|
| **AWS Lambda** | Executes backend application logic in a serverless environment. |
| **Amazon API Gateway** | Provides the API entry point for communication between the frontend and backend. |
| **Amazon DynamoDB** | Stores and manages application data, including shelter and coordination information. |
| **Amazon S3** | Provides object storage for the project. |

### AWS Architecture

The application follows a serverless architecture:

**Frontend → Amazon API Gateway → AWS Lambda → Amazon DynamoDB / Amazon S3**

This architecture connects the user-facing application with backend processing and AWS storage services.

It provides a foundation for a scalable application without requiring the management of traditional application servers.

## 6. Innovation and Key Features

Shpres combines multiple analytical components into a single outreach coordination workflow.

Its key features include:

- **Demand Forecasting:** Estimates potential assistance requirements across geographical zones.
- **Geographical Hotspot Detection:** Identifies concentrations of reported sightings.
- **Explainable Prioritisation:** Makes the reasoning behind outreach priorities understandable.
- **Capacity-Aware Dispatch:** Considers available shelter beds before proposing assignments.
- **Dynamic Rerouting:** Supports changes when shelter capacity becomes unavailable.
- **Human-in-the-Loop Approval:** Keeps final dispatch decisions under human control.
- **Continuous Evaluation:** Uses recorded observations to evaluate and update forecasts.

## 7. Social Impact

Shpres aims to make winter outreach more organised, responsive, and data-driven.

Potential benefits include:

- Helping outreach teams identify high-priority locations.
- Supporting faster and more informed coordination.
- Improving the use of available shelter capacity.
- Reducing avoidable allocation conflicts.
- Helping coordinators respond when shelter availability changes.
- Supporting more transparent and accountable outreach decisions.

The goal is not to replace human compassion or decision-making, but to provide teams with better information when it matters most.

## 8. AI Development Tools and Credits

AI-assisted development tools used:

- Claude
- Google Antigravity

The project uses open-source Python libraries and public APIs. Third-party dependencies and external resources are credited according to their respective licences.

The volunteer report parser and dispatch briefing generator are deterministic implementations, not LLM-generated features.

## 9. Transparency and Limitations

Shpres is a prototype decision-support platform and is not an official emergency response system.

Important limitations:

- Bundled datasets are synthetic and do not represent real people or verified field observations.
- Weather severity is calculated using an internal heuristic and is not an official IMD cold-wave classification.
- Travel times are estimates based on geographical distance, a detour factor, and assumed average speed. They are not live traffic navigation.
- Dispatch routing uses a greedy heuristic and is not guaranteed to produce a globally optimal route.
- Volunteer reports may contain incomplete or inaccurate information and may require human verification.
- Forecasts are estimates and should not be treated as confirmed headcounts.
- Human approval is required before dispatch plans are finalised.

For real emergencies in India, contact **112**.

## 10. Project Information

**Project Name:** Shpres: Hands of God

**Category:** Social Impact | AI & Data Science | Cloud Computing

**Hackathon:** Winter Hacks 2026 — AWS × WeMakeDevs

**GitHub Repository:** Anija-S-Madhu/shpres

**Core Objective:**

To help outreach teams make informed winter-response decisions by connecting weather conditions, demand estimates, volunteer reports, geographical priorities, and shelter capacity through a coordinated platform.

**Shpres: Hands of God — Technology supporting humanity, one outreach decision at a time.**
