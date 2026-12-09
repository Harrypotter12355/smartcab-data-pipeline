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
Set your Postgres password in `app/db.py` (or via the `DB_PASSWORD` env variable).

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
