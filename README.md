# Smart Mine Safety System

An independently developed software prototype for exploring how simulated mine-condition readings can be monitored, classified and reviewed. I developed the project for the Smart India Hackathon (SIH). The repository contains a four-tunnel browser dashboard, a separate Python FastAPI service, a sensor-data simulator, a Python Isolation Forest pipeline, and a rover demonstration.

> **Prototype scope:** Sensor values, worker location, and rover activity are simulated. The project has not been connected to physical mine sensors, tested in an operating mine, or validated for real safety decisions.

## Problem statement

Underground mine teams need clear, timely information about changing environmental conditions. A monitoring tool can help operators review readings from several areas and notice conditions that deserve attention. This project explores that software workflow: generating sensor-like readings, applying transparent threshold rules, and comparing those rules with an unsupervised anomaly detector.

The project is a demonstration of that workflow. It does not establish that the chosen sensors, thresholds, model or alerts are suitable for an actual mine.

## Proposed solution

The prototype presents four tunnel views and a control-room interface for simulated measurements such as carbon monoxide (CO), temperature, humidity, smoke density and airflow. A standalone Python simulator sends readings to a FastAPI backend. The backend calculates a rule-based risk level and, separately, can score a reading with a scikit-learn Isolation Forest after it has collected enough safe readings.

The browser dashboard continues to generate synthetic sensor values because physical sensors are unavailable. In this branch, it submits those values to the Python FastAPI backend, which calculates threshold risk and Isolation Forest results. Vercel Services configuration routes the frontend and backend through the same deployment URL. The deployed production site only uses this path after the Vercel project is configured for Services and redeployed from this branch.

## Key features

- Four simulated tunnel monitoring views with changing readings.
- A FastAPI service for sensor and rover telemetry.
- Rule-based `SAFE`, `WARNING` and `DANGER` classification from environmental thresholds.
- A Python pipeline using `StandardScaler` and scikit-learn `IsolationForest` for sensor-pattern anomaly detection.
- A `learn` query parameter on the evaluation branch to keep held-out readings out of the Python model's training history.
- A browser dashboard that generates simulated readings and sends them to the Python backend for risk classification and Isolation Forest predictions when deployed with the Vercel Services configuration.
- Control-room alerts and trends, simulated personnel-location selection, worker status, wristband-style visual alerts with simulated vibration-status labels, and rescue-response coordination prompts.
- A 3D rover demonstration with simulated mission controls, tunnel navigation, obstacle response, thermal-view/rescue-target visualization, and telemetry. These are software simulations, not physical rover functions.

## Technology stack

| Area | Technologies |
|---|---|
| Backend API | Python, FastAPI, Uvicorn |
| Python anomaly pipeline | scikit-learn `Pipeline`, `StandardScaler`, `IsolationForest` |
| Sensor simulator | Python, `random`, `time`, `requests` |
| Dashboard | HTML, CSS and JavaScript |
| Rover visualization | JavaScript module in `frontend/rover.js` |

The backend dependencies used for the Vercel Python service are listed in `backend/requirements.txt`. The local setup commands below install those packages along with Uvicorn and Requests for local API hosting and simulator use.

## Four-tunnel monitoring simulation

The Python simulator sends readings for four node IDs (`MINE_TUNNEL_01` through `MINE_TUNNEL_04`). It changes sensor values on each loop using bounded, randomized profiles, sends one reading per node, and then waits one second. It sends simulated CO, temperature, humidity, smoke-density and airflow values to `http://127.0.0.1:8000/sensor-data`.

The dashboard has a browser-side generator for four sector views. It varies readings over time and periodically creates a synthetic alert interval, then submits those values to FastAPI. Risk labels and anomaly predictions returned to the dashboard are calculated by the backend; they describe simulated readings, not measurements or ground truth from a mine. The simulator's profiles are also test controls, not permanent tunnel states.

## AI-based anomaly detection

The Python backend's model is an unsupervised Isolation Forest. In simple terms, it builds many randomized trees that split sensor readings into smaller groups. Readings that are isolated with fewer splits are treated as more unusual compared with the data used to build the forest.

The Python pipeline in `backend/main.py` uses these five features, in this order:

1. CO
2. Temperature
3. Humidity
4. Smoke density
5. Airflow

The backend applies `StandardScaler` and then an `IsolationForest` configured with 100 trees, `contamination=0.05`, and `random_state=42`. It starts in `LEARNING` state. It adds readings to its in-memory baseline only when the rule-based classifier says `SAFE` and learning is enabled. It requires at least 100 such readings before predicting. The model is fitted from the accumulated history for prediction requests; the project does not load a pre-trained model file.

The `contamination` setting controls the detector's assumed outlier proportion when choosing its decision threshold; it is not measured accuracy or a false-alarm rate. The returned `ai_anomaly_score` is a model score, not a probability.

On the `ieee-ai-evaluation` branch, `POST /sensor-data?learn=false` disables adding that request's reading to `ai_history`. The endpoint can still make a prediction from the existing history once 100 safe training readings are available. If training is not complete, it returns `LEARNING` with a null score. With the default `learn=true`, normal simulator behavior is unchanged.

The backend's history and latest readings are held in process memory. Restarting the backend starts a new baseline. No accuracy, detection-rate or latency results are claimed here because the repository does not include a labeled real-mine dataset or a completed benchmark.

### Simulated inputs and Python model

The browser generates simulated readings and posts them to `/sensor-data`. The Python backend applies its threshold rules and Isolation Forest to those submitted readings. The dashboard displays the backend's returned risk and AI fields; the frontend no longer calculates an Isolation Forest score for this data path. Rover telemetry is also posted to the backend's `/rover-data` route.

The readings remain simulated. In this branch, `vercel.json` defines a frontend service and a FastAPI service routed through the same deployment URL. The Vercel project must use the Services framework setting and the repository root for this configuration to take effect. Until that configuration is enabled and deployed, the existing public deployment may continue using its previous browser-only demo behavior.

## Rule-based risk classification and ML anomaly detection

These mechanisms answer different questions and are calculated separately by the backend:

| Mechanism | What it checks | Output |
|---|---|---|
| Threshold rules | Whether individual readings cross the configured CO, temperature, smoke-density or airflow limits | `risk`, `risk_score`, and `risk_reasons` |
| Isolation Forest | Whether the five-feature sensor pattern differs from the learned baseline | `ai_status`, `ai_anomaly_score`, and `ai_message` |

The current rule thresholds in `backend/main.py` are:

| Reading | Warning condition | Danger condition |
|---|---:|---:|
| CO | Above 30 | Above 40 |
| Temperature | Above 30 °C | Above 33 °C |
| Smoke density | Above 10% | Above 20% |
| Airflow | Below 2.0 m/s | Below 1.5 m/s |

Each warning condition adds one point and each danger condition adds two points. A total of three or more points produces `DANGER`; one or two produces `WARNING`; zero produces `SAFE`. Humidity is included in the Isolation Forest feature vector, but the current threshold rules do not assign it a risk score. An ML anomaly does not automatically change the rule-based risk level.

## System architecture

The dashboard sends one batch of simulated readings to FastAPI on each refresh. The standalone Python simulator can also post readings directly to the same API:

```mermaid
flowchart LR
  subgraph Python[Local Python backend path]
    SIM["sensor_simulator.py"] -->|POST readings| API["FastAPI /sensor-data"]
    API --> RULES["Threshold risk rules"]
    API --> SAFE["Collect SAFE samples when learn=true"]
    SAFE --> SCALE["StandardScaler"]
    SCALE --> IF["scikit-learn IsolationForest"]
    RULES --> RESP["POST response: risk + AI fields"]
    IF --> RESP
    API --> STORE["Latest readings in process memory"]
    STORE --> GET["GET /sensor-data"]
  end

  subgraph Browser[Dashboard and simulated inputs]
    GEN["Browser-generated sensor values"] -->|POST simulated readings| API
    API -->|Python risk + AI results| UI["Dashboard and control-room views"]
    UI -->|POST rover telemetry| API
  end
```

The Vercel Services configuration in this branch routes dashboard sensor and rover requests to the Python API. The production website uses this wiring only after the Vercel project is switched to the Services framework and redeployed from this branch.

## Dashboard and project screenshots

The [public Vercel demo](https://smart-mine-safety-system-app.vercel.app/) is a browser-simulated presentation and is not connected to the Python FastAPI backend.

These repository screenshots are example interface snapshots. Their displayed statuses are generated examples, not permanent tunnel conditions or validated sensor records.

### Main dashboard

![Main dashboard screenshot](./screenshots/dashboard.png)

### Control room and response view

![Control room screenshot](./screenshots/control-room.png)

### Rover operations

![Rover operations screenshot](./screenshots/rover.png)

## Installation and local execution

The following commands use Windows PowerShell and assume Git and Python are installed. Clone the evaluation branch, which contains the `learn` query parameter, then enter the repository:

```powershell
git clone --branch ieee-ai-evaluation https://github.com/kunalGupta5780/smart-mine-safety-system-app.git
cd smart-mine-safety-system-app
```

Run the remaining commands from the repository root (the folder containing `backend`, `frontend` and `sensor_simulator.py`). The virtual environment is created beside the repository so it does not add environment files to the project.

```powershell
python -m venv ..\smart-mine-safety-venv
& ..\smart-mine-safety-venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install fastapi uvicorn scikit-learn requests
```

Start the FastAPI service in the first terminal:

```powershell
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, activate the same environment, change to the repository root, and start the simulator:

```powershell
& ..\smart-mine-safety-venv\Scripts\Activate.ps1
python .\sensor_simulator.py
```

The simulator runs continuously. Stop it with `Ctrl+C`. It prints each generated reading and the response returned by FastAPI.

Useful local URLs:

- `http://127.0.0.1:8000/` — backend health message.
- `http://127.0.0.1:8000/docs` — interactive FastAPI documentation.
- `http://127.0.0.1:8000/dashboard/` — dashboard files served by FastAPI. The dashboard JavaScript still uses its browser-generated demo feed, as described above; this URL does not connect the UI to the Python model.

To run the local Python model test, watch simulator responses until `ai_status` is no longer `LEARNING`. Training begins after 100 readings have been classified `SAFE`. The random profile may add safe training readings too, so the simulator's wall-clock time to reach 100 can vary.

## API endpoints and usage

FastAPI also provides the interactive endpoint list at `/docs` while the local backend is running.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Returns a backend-running message when running locally. |
| `GET` | `/health` | Returns a backend health message; routed to the Python service in the Vercel configuration. |
| `POST` | `/sensor-data` | Classifies and stores one sensor reading; learning defaults to enabled. |
| `POST` | `/sensor-data/batch` | Classifies a list of readings for one dashboard refresh; learning defaults to enabled. |
| `GET` | `/sensor-data` | Returns the latest stored reading for each node ID. |
| `POST` | `/rover-data` | Stores the submitted rover telemetry fields in process memory. |
| `GET` | `/rover-data` | Returns the latest stored rover telemetry. |

### Submit a sensor reading (PowerShell)

```powershell
$reading = @{
  node_id = "LOCAL_TEST_01"
  location = "Local test"
  co = 10
  temperature = 26
  humidity = 55
  smoke_density = 3
  air_flow = 3.0
}

$result = Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/sensor-data" `
  -Method Post `
  -ContentType "application/json" `
  -Body ($reading | ConvertTo-Json)

$result | ConvertTo-Json -Depth 5
```

The backend accepts a JSON object and reads `node_id`, `co`, `temperature`, `humidity`, `smoke_density` and `air_flow` for its processing. It does not require `location` to calculate risk or make a model prediction. The existing simulator includes `location`, and the API accepts and retains that extra field in the stored reading and response. The example includes it to match the simulator payload. The response has rule-based fields at the top level and includes `risk`, `risk_score`, `risk_reasons`, `ai_status`, `ai_anomaly_score` and `ai_message` inside its `data` object.

### Submit a held-out reading without training on it

After the backend has collected 100 safe training readings, send an evaluation reading with `learn=false`:

```powershell
$heldOut = @{
  node_id = "HELD_OUT_01"
  location = "Evaluation case"
  co = 29
  temperature = 29
  humidity = 90
  smoke_density = 10
  air_flow = 2.0
}

$result = Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/sensor-data?learn=false" `
  -Method Post `
  -ContentType "application/json" `
  -Body ($heldOut | ConvertTo-Json)

$result.data | Select-Object risk, ai_status, ai_anomaly_score, ai_message
```

This example is at the current rule boundaries, so the rule-based result should be `SAFE`. The model's prediction depends on its training history and should be recorded rather than assumed. With fewer than 100 safe training readings, the response remains `LEARNING` and its AI score is null. `learn=false` is a query parameter supported on the `ieee-ai-evaluation` branch; the default `learn=true` preserves simulator behavior.

## Testing and evaluation

The repository does not currently include a formal automated test suite or a labeled field dataset. The following is a repeatable manual evaluation outline for the Python backend:

1. Start the backend and simulator, then let the backend collect at least 100 safe readings.
2. Stop the simulator so its new readings do not mix with the held-out cases.
3. Send held-out readings with `?learn=false`. Include both typical normal examples and unusual combinations that still pass the rule thresholds.
4. Decide the expected label for each test case before observing the model result. Keep that label separate from the API's `risk` field.
5. Record each input, expected label, rule-based `risk`, model `ai_status`, and `ai_anomaly_score`.

Use these definitions when tallying results:

| Expected case | Model says `ANOMALY` | Model says `NORMAL` |
|---|---|---|
| Unusual | True positive | False negative |
| Normal | False positive | True negative |

Then calculate:

- **Precision** = TP / (TP + FP)
- **Recall** (true-positive rate) = TP / (TP + FN)
- **False-positive rate** = FP / (FP + TN)
- **False-negative rate** = FN / (FN + TP)

Exclude `LEARNING` responses because no prediction was made. If a denominator is zero, report that the metric cannot be calculated for that test set. These metrics describe the synthetic evaluation set only; they should not be presented as real-mine performance.

## Current limitations

- Sensor readings are simulated; there is no physical sensor or mine-system integration.
- The Python backend's training history, fitted model state and latest readings are held in memory and reset when its process restarts.
- The backend requires 100 safe readings before its first prediction, and it has no checked-in trained model artifact.
- The Vercel deployment uses simulated browser readings, not physical sensor inputs. The Python service may be restarted or scaled to multiple instances; because model history is in process memory, each instance can have an incomplete or newly reset baseline.
- Rule thresholds and the simulated distribution have not been calibrated or validated by mine-safety specialists.
- The API has no persistent database, device authentication or production monitoring configuration in this repository.
- No accuracy, false-alarm rate or real-world impact result is claimed.

## Future improvements

- Configure the Vercel project to use Services and deploy this branch so the dashboard/API routing in `vercel.json` is active.
- Persist sensor history and model state, with defined startup and retraining behavior.
- Build an independently labeled evaluation dataset, keep train and test sets separate, and report confusion-matrix metrics and their limits.
- Add request validation, timestamps, stale-data indicators and sensor-failure handling.
- Review thresholds, features and alert behavior with qualified mine-safety domain experts before any operational use.
- Add automated tests for the threshold rules, API responses, training cutoff and `learn=false` behavior.

## Project background and development contribution

I independently developed this software prototype for SIH. My work combines the simulated tunnel-data flow, FastAPI backend, rule-based risk calculation, Python Isolation Forest pipeline, browser dashboard, and rover/control-room simulations in one project.

The Python model and the public browser demo are intentionally described separately so reviewers can see which implementation produces each result. This project is a learning and demonstration prototype; it is not deployed or validated as an operational mine-safety system.
