# Shpres

Shpres is an AI-powered winter outreach and shelter coordination platform built for Winter Hacks 2026. It helps outreach teams find vulnerable people on cold nights, forecast demand, prioritize hotspots, and route teams to shelters with available beds.

> Note: No real outreach or shelter data is included. Any datasets placed under `data/synthetic/` are synthetic and must not be represented as real.

## Local Setup (Phase 1)

1. Create and activate a virtual environment:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   pip install -r backend/requirements.txt
   ```

3. (Optional) Copy the example environment file:

   ```powershell
   Copy-Item backend\.env.example .env
   ```

   No AWS credentials are required to run the backend locally.

4. Run the Flask server:

   ```powershell
   python -m backend.app
   ```

   The server starts at `http://127.0.0.1:5000` by default.

5. Check the health endpoint:

   ```powershell
   curl http://127.0.0.1:5000/api/health
   ```

   Expected response:

   ```json
   {"status": "success", "project": "Shpres", "message": "Backend is running"}
   ```

6. Run tests:

   ```powershell
   pytest
   ```
