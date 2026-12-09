# Web platform: customers and drivers

Start the API (the web pages are served by the same program):

```
uvicorn app.main:app --reload
```

| Page | Address |
|---|---|
| Login / create account | http://localhost:8000/web/ |
| Customer app | http://localhost:8000/web/customer.html |
| Driver app | http://localhost:8000/web/driver.html |
| API documentation | http://localhost:8000/docs |

## Try it with two browser tabs (each tab keeps its own login)

1. **Tab 1, driver:** create a *Driver* account (choose vehicle type and plate), click the map where you are,
   press **Go online**.
2. **Tab 2, customer:** create a *Customer* account, click the map for pickup, click again for destination,
   choose the same vehicle type, press **Request ride**.
3. **Tab 1:** an offer appears with a 20 second countdown. Press **Accept**.
4. **Tab 2** shows the driver on the way. **Tab 1:** press **Start trip**, then **Complete trip**.
5. Run `python -m etl.etl_pipeline` and `dbt run` to see the real trip in the analytics tables and dashboard.

## How a ride is dispatched

1. A ride request creates a booking with status `requested` (shown as "searching").
2. The nearest eligible driver (online, right vehicle type, has a login, no open offer) gets an **offer**:
   a `driver_assignments` row with `response = NULL`.
3. The driver has 20 seconds to accept or reject. Silence counts as `timeout`; then the next driver is asked.
4. Customer and driver pages poll every 2 seconds. Each poll also moves the search forward.
5. If nobody accepts within 60 seconds the ride becomes `unassigned`.
6. `trips` rows are written only when the driver completes the trip, so the ETL never sees half-finished trips.

## Two APIs side by side

| | Simulation API | Web platform API |
|---|---|---|
| Endpoints | `POST /bookings` | `POST /rides`, `/driver/...` |
| Driver answers | random (simulated) | real drivers, via the driver page |
| Drivers used | all drivers in the table | only drivers who registered an account |

Do not run `python -m scripts.simulate_trips` while you are testing the web pages: it treats every driver as simulated
and resets their status.

## Known limits (good "future work" items)

- Polling every 2 seconds instead of WebSockets.
- Straight-line distances, no road routing; fares use the same simple formula as the simulator.
- Simple username/password login with server-side sessions; no password reset, no HTTPS in local mode.
- Driver location only changes when the driver clicks the map or uses GPS.
