import logging
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend import main


def safe_reading(index, node_id=None):
    return main.SensorReading(
        node_id=node_id or f"MINE_TUNNEL_{index:02d}",
        location=f"Tunnel {index}",
        co=7 + index % 9,
        temperature=20 + index % 8,
        humidity=35 + (index * 3) % 36,
        smoke_density=1 + index % 6,
        air_flow=round(2.2 + (index % 20) / 10, 1),
    )


def safe_feature_vector(index):
    reading = safe_reading(index)
    return [
        reading.co,
        reading.temperature,
        reading.humidity,
        reading.smoke_density,
        reading.air_flow,
    ]


class SensorAPIStateTests(unittest.TestCase):
    def setUp(self):
        with main._state_lock:
            self.old_history = list(main.ai_history)
            self.old_latest = dict(main.latest_readings)
            main.ai_history.clear()
            main.latest_readings.clear()

    def tearDown(self):
        with main._state_lock:
            main.ai_history[:] = self.old_history
            main.latest_readings.clear()
            main.latest_readings.update(self.old_latest)

    def test_batch_trains_at_100_and_returns_four_real_model_predictions(self):
        for index in range(99):
            self.assertEqual(main.analyze_ai_anomaly(safe_reading(index).model_dump(), "SAFE")["status"], "LEARNING")

        readings = [safe_reading(index, f"MINE_TUNNEL_0{index + 1}") for index in range(4)]
        response = main.receive_sensor_batch(readings, learn=True)

        self.assertEqual(len(main.ai_history), 103)
        self.assertEqual(set(response["data"]), {reading.node_id for reading in readings})
        for result in response["data"].values():
            self.assertIn(result["risk"], {"SAFE", "WARNING", "DANGER"})
            self.assertIn(result["ai_status"], {"NORMAL", "ANOMALY"})
            self.assertIsInstance(result["ai_anomaly_score"], float)

    def test_learning_false_and_repeated_batches_preserve_training_history(self):
        main.ai_history.extend([safe_feature_vector(index) for index in range(100)])
        reading = safe_reading(101, "REPEATED_NODE")

        first = main.receive_sensor_batch([reading], learn=False)
        second = main.receive_sensor_batch([reading], learn=False)

        self.assertEqual(len(main.ai_history), 100)
        self.assertIn(first["data"][reading.node_id]["ai_status"], {"NORMAL", "ANOMALY"})
        self.assertIn(second["data"][reading.node_id]["ai_status"], {"NORMAL", "ANOMALY"})
        self.assertIsInstance(first["data"][reading.node_id]["ai_anomaly_score"], float)

    def test_parallel_batches_serialize_shared_model_fit_and_state_updates(self):
        main.ai_history.extend([safe_feature_vector(index) for index in range(100)])
        original_fit = main.ai_model.fit
        fit_counter_lock = threading.Lock()
        active_fits = 0
        maximum_active_fits = 0

        def observed_fit(*args, **kwargs):
            nonlocal active_fits, maximum_active_fits
            with fit_counter_lock:
                active_fits += 1
                maximum_active_fits = max(maximum_active_fits, active_fits)
            time.sleep(0.01)
            try:
                return original_fit(*args, **kwargs)
            finally:
                with fit_counter_lock:
                    active_fits -= 1

        def submit(index):
            reading = safe_reading(index, f"CONCURRENT_{index}")
            return main.receive_sensor_batch([reading], learn=False)

        with patch.object(main.ai_model, "fit", side_effect=observed_fit):
            with ThreadPoolExecutor(max_workers=4) as executor:
                responses = list(executor.map(submit, range(4)))

        self.assertEqual(maximum_active_fits, 1)
        self.assertEqual(len(responses), 4)
        self.assertEqual(len(main.ai_history), 100)
        self.assertTrue(all("data" in response for response in responses))

    def test_invalid_sensor_values_are_rejected_by_request_model(self):
        valid = safe_reading(1).model_dump()
        missing_feature = dict(valid)
        missing_feature.pop("co")
        non_finite = dict(valid, temperature=float("nan"))
        blank_node = dict(valid, node_id="   ")

        for invalid in (missing_feature, non_finite, blank_node):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError):
                    main.SensorReading.model_validate(invalid)

        route = next(route for route in main.app.routes if route.path == "/sensor-data/batch")
        self.assertIn("readings", route.body_field.name)

    def test_empty_and_duplicate_batches_are_rejected_as_client_errors(self):
        reading = safe_reading(1)
        with self.assertRaises(HTTPException) as empty_error:
            main.receive_sensor_batch([], learn=True)
        self.assertEqual(empty_error.exception.status_code, 422)

        with self.assertRaises(HTTPException) as duplicate_error:
            main.receive_sensor_batch([reading, reading], learn=True)
        self.assertEqual(duplicate_error.exception.status_code, 422)

    def test_processing_errors_are_logged_with_traceback_and_reraised(self):
        main.ai_history.extend([safe_feature_vector(index) for index in range(100)])
        readings = [safe_reading(0, "FAIL_TEST")]

        with self.assertLogs("backend.main", level=logging.ERROR) as captured:
            with patch.object(main.ai_model, "fit", side_effect=RuntimeError("test fit failure")):
                with self.assertRaisesRegex(RuntimeError, "test fit failure"):
                    main.receive_sensor_batch(readings, learn=False)

        self.assertIn("Failed to process sensor batch", captured.output[0])
        self.assertTrue(any("Traceback" in line for line in captured.output))


if __name__ == "__main__":
    unittest.main()
