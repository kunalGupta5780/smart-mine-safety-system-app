import logging
from pathlib import Path
from threading import RLock

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

app = FastAPI()
logger = logging.getLogger(__name__)


class SensorReading(BaseModel):
    """Validated shape shared by the single-reading and batch API routes."""

    model_config = ConfigDict(extra="ignore")

    node_id: str = Field(min_length=1)
    location: str | None = None
    co: FiniteFloat
    temperature: FiniteFloat
    humidity: FiniteFloat
    smoke_density: FiniteFloat
    air_flow: FiniteFloat

    @field_validator("node_id")
    @classmethod
    def node_id_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("node_id must not be blank")
        return value


# Keep the dashboard route available for local development. Vercel serves
# frontend/ through its separate frontend service.
frontend_directory = Path(__file__).resolve().parent.parent / "frontend"
if frontend_directory.is_dir():
    app.mount(
        "/dashboard",
        StaticFiles(directory=str(frontend_directory), html=True),
        name="dashboard"
    )


latest_readings = {}
_state_lock = RLock()

ai_history = []

ai_model = make_pipeline(
    StandardScaler(),
    IsolationForest(
        n_estimators=100,
        contamination=0.05,
        random_state=42
    )
)

AI_MIN_SAMPLES = 100


@app.get("/")
@app.get("/health")
def home():
    return {
        "message": "Smart Mine Safety System backend is running!"
    }

def analyze_ai_anomaly(data, risk, learn=True):
    with _state_lock:
        features = [[
            data["co"],
            data["temperature"],
            data["humidity"],
            data["smoke_density"],
            data["air_flow"]
        ]]

        # Learn only from readings that the existing safety rules
        # consider safe. This prevents obvious danger states from
        # becoming part of the normal baseline.
        if learn and risk == "SAFE":
            ai_history.append(features[0])

        if len(ai_history) < AI_MIN_SAMPLES:
            return {
                "status": "LEARNING",
                "score": None,
                "message": f"Learning normal conditions ({len(ai_history)}/{AI_MIN_SAMPLES})"
            }

        # The pipeline is mutable. Keep fitting and predicting in one
        # critical section so concurrent requests cannot race on it.
        ai_model.fit(ai_history)

        prediction = ai_model.predict(features)[0]
        score = ai_model.decision_function(features)[0]

        if prediction == -1:
            return {
                "status": "ANOMALY",
                "score": round(float(score), 4),
                "message": "Unusual sensor pattern detected"
            }

        return {
            "status": "NORMAL",
            "score": round(float(score), 4),
            "message": "Sensor pattern is within the learned baseline"
        }

def _process_sensor_reading(data: dict, learn: bool = True):

    # Risk detection
    risk_score = 0
    risk_reasons = []


    # CO gas risk
    if data["co"] > 40:
        risk_score += 2
        risk_reasons.append("High CO Gas")

    elif data["co"] > 30:
        risk_score += 1
        risk_reasons.append("Elevated CO Gas")


    # Temperature risk
    if data["temperature"] > 33:
        risk_score += 2
        risk_reasons.append("High Temperature")

    elif data["temperature"] > 30:
        risk_score += 1
        risk_reasons.append("Elevated Temperature")


    # Smoke density risk
    if data["smoke_density"] > 20:
        risk_score += 2
        risk_reasons.append("High Smoke Density")

    elif data["smoke_density"] > 10:
        risk_score += 1
        risk_reasons.append("Elevated Smoke Density")


    # Air flow / ventilation risk
    if data["air_flow"] < 1.5:
        risk_score += 2
        risk_reasons.append("Low Air Flow")

    elif data["air_flow"] < 2.0:
        risk_score += 1
        risk_reasons.append("Reduced Air Flow")


    # Overall risk
    if risk_score >= 3:
        risk = "DANGER"

    elif risk_score >= 1:
        risk = "WARNING"

    else:
        risk = "SAFE"


    # If no risk factors were detected
    if not risk_reasons:
        risk_reasons.append("No abnormal conditions detected")

    ai_result = analyze_ai_anomaly(data, risk, learn=learn)


    data["risk"] = risk
    data["risk_score"] = risk_score
    data["risk_reasons"] = risk_reasons
    data["ai_status"] = ai_result["status"]
    data["ai_anomaly_score"] = ai_result["score"]
    data["ai_message"] = ai_result["message"]


    # Store latest reading for each node
    latest_readings[data["node_id"]] = data


    return {
        "message": "Sensor data received",
        "data": data,
        "risk": risk,
        "risk_score": risk_score,
        "risk_reasons": risk_reasons
    }


@app.post("/sensor-data")
def receive_sensor_data(data: SensorReading, learn: bool = True):
    try:
        with _state_lock:
            return _process_sensor_reading(
                data.model_dump(exclude_none=True),
                learn=learn
            )
    except Exception:
        logger.exception("Failed to process sensor reading for node_id=%s", data.node_id)
        raise


@app.get("/sensor-data")
def get_sensor_data():
    with _state_lock:
        return dict(latest_readings)


@app.post("/sensor-data/batch")
def receive_sensor_batch(readings: list[SensorReading], learn: bool = True):
    """Process one dashboard refresh in a single backend request."""
    if not readings:
        raise HTTPException(status_code=422, detail="A sensor batch must include at least one reading")

    node_ids = [reading.node_id for reading in readings]
    if len(node_ids) != len(set(node_ids)):
        raise HTTPException(status_code=422, detail="Each batch reading must have a unique node_id")

    try:
        # Treat a dashboard batch as one operation: another request cannot
        # interleave model fitting or partially replace the same tunnel data.
        with _state_lock:
            results = {}
            for reading in readings:
                result = _process_sensor_reading(
                    reading.model_dump(exclude_none=True),
                    learn=learn
                )
                results[reading.node_id] = result["data"]

        return {
            "message": "Sensor batch received",
            "data": results
        }
    except Exception:
        logger.exception(
            "Failed to process sensor batch (count=%d, learn=%s)",
            len(readings),
            learn
        )
        raise

# =========================================================
# ROVER DATA
# =========================================================

latest_rover_data = {}


@app.post("/rover-data")
def receive_rover_data(data: dict):

    latest_rover_data.update(data)

    return {
        "message": "Rover data received",
        "data": latest_rover_data
    }


@app.get("/rover-data")
def get_rover_data():

    return latest_rover_data
