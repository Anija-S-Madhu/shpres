# Shpres: Hands of God
### Intelligent Winter Outreach & Shelter Coordination

**The Problem**

During extreme winter conditions, people experiencing homelessness face serious risks due to inadequate shelter access and delayed outreach. Outreach teams often depend on scattered reports, manual coordination and outdated shelter capacity information. Without reliable demand estimates, hotspot prioritization and coordinated dispatch, resources may not reach the people who need them most.

**Our Solution**

Shpres is a data-driven winter outreach and shelter coordination decision-support platform designed to help outreach coordinators make informed, timely and resource-aware decisions.

It combines weather forecasts, volunteer sighting reports, machine-learning-based demand forecasting, geographic hotspot clustering and shelter capacity information to recommend where outreach teams should go first.

Rather than automating emergency decisions, Shpres keeps humans in control through an explicit approval-based dispatch workflow.

**How Shpres Works**

1. **Weather Monitoring:** Retrieves weather forecasts and calculates an internal cold-severity score to identify potentially high-risk conditions.
2. **Community Reporting:** Processes volunteer reports using a rule-based parser and flags incomplete or ambiguous information for manual review.
3. **Demand Forecasting:** Uses a Poisson-Gamma statistical model to estimate potential outreach demand across different zones, including uncertainty intervals.
4. **Hotspot Detection:** Applies DBSCAN clustering with Haversine distance to identify geographic concentrations while reducing duplicate-report counting.
5. **Priority Assessment:** Ranks outreach locations using cold severity, estimated demand, vulnerability indicators and travel-time estimates.
6. **Shelter-Aware Dispatch:** Generates capacity-constrained team assignments, prevents shelter over-allocation and supports rerouting when capacity changes. Human approval is required before dispatch.

**Innovation & Key Differentiators**

- Combines predictive analytics with geographic hotspot detection and shelter capacity constraints.
- Uses explainable priority scoring rather than opaque recommendations.
- Includes uncertainty-aware demand forecasting and an observation-based learning loop.
- Prevents shelter double-booking and reports remaining unmet demand.
- Maintains human oversight throughout the dispatch process.
- Clearly distinguishes machine-learning components from deterministic rule-based functionality.

**Technology Stack**

Python, Flask, NumPy, SciPy, Pandas, Scikit-learn, HTML, CSS, JavaScript and REST APIs.

**AWS Integration**

The project includes AWS-oriented backend integration work, with DynamoDB and Amazon Bedrock integration status documented separately. Bedrock is currently disabled and its implementation has only been tested using mocks. Live AWS integration must be verified before claiming it as an operational feature.

**Expected Social Impact**

Shpres aims to help outreach coordinators identify underserved locations, prioritize vulnerable populations, allocate limited shelter capacity responsibly and coordinate volunteer teams more effectively during extreme winter conditions.

*Shpres is a decision-support prototype, not an official emergency-response system. Its bundled datasets are synthetic and do not represent real individuals or observations.*
