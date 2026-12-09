# Smart Cab Data Pipeline — Phase 1 & 2

## 1. Setup (once)
```bash
# Windows (PowerShell)                 # Mac / Linux
python -m venv venv                    python3 -m venv venv
venv\Scripts\activate                  source venv/bin/activate
pip install -r requirements.txt
```

## 2. Create the database
Open `psql` (or pgAdmin) and run:
```sql
CREATE DATABASE smartcab;
```
Then, from the project root, load the schema:
```bash
psql -U postgres -d smartcab -f sql/schema.sql
```
Set `DB_PASSWORD` in the shell before starting the API or running dbt. Use `DB_HOST`, `DB_PORT`, `DB_NAME`, and `DB_USER` if your PostgreSQL setup differs from `localhost:5432`, database `smartcab`, and user `postgres`.

## 3. Test the connection (Phase 1 deliverable)
```bash
python -m app.db
```
Expected: `Connected OK: PostgreSQL ...`

## 4. Load sample data
```bash
python -m scripts.generate_data
```

## 5. Run the API (Phase 2 deliverable)
```bash
uvicorn app.main:app --reload
```
Open http://localhost:8000/docs and try:
- `GET /drivers`
- `POST /bookings` with e.g.
```json
{
  "customer_id": 1,
  "pickup_address": "Kothrud",
  "pickup_lat": 18.5074,
  "pickup_lng": 73.8077,
  "destination_address": "Hinjewadi",
  "dest_lat": 18.5912,
  "dest_lng": 73.7389,
  "vehicle_type": "sedan"
}
```
- `GET /bookings/{booking_id}` using the id returned above.

Verify in the database: `SELECT * FROM bookings ORDER BY booking_id DESC LIMIT 5;`


## Run PostgreSQL and Airflow with Docker

With Docker Desktop running, start the services from the project root:

```powershell
docker compose up --build -d
```

This starts PostgreSQL on port 5433 and Airflow at http://localhost:8080
using the local demo configuration. In Airflow, enable and trigger
`smart_cab_pipeline` to run the simulation, Python ETL, and dbt models and tests.

Run FastAPI separately in PowerShell from the project root after installing
`requirements.txt`. These settings match the bundled demo database:

```powershell
$env:DB_PORT = '5433'
$env:DB_PASSWORD = 'postgres'
python -m uvicorn app.main:app --reload
```

Open http://localhost:8000/web/ for the customer and driver demo, or
http://localhost:8000/docs for the API. See [the web platform guide](docs/web_platform.md)
for a complete booking walkthrough.

## Run the tests

With a local PostgreSQL instance running and the matching environment variables
set, install the development dependencies and run:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The PostgreSQL user must be able to create `smartcab_test`. The tests recreate
the public schema in that database, so reserve it for tests.
