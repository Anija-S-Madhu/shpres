"""Tests for Phase 3 cold severity scoring, weather service, and /api/weather."""

from unittest.mock import Mock, patch

import pytest
import requests

from backend.app import create_app
from backend.config import TestingConfig
from backend.ml.cold_severity import calculate_cold_severity, classify_alert
from backend.services.weather_service import fetch_weather_forecast
from backend.utils.exceptions import ValidationError, WeatherServiceError


# --- Cold severity tests ---
@pytest.mark.parametrize(
    "temp_c,wind_kmh,expected",
    [
        (15.0, 0.0, 0.0),
        (20.0, 35.0, 0.0),
        (15.0, 40.0, 0.0),
        (2.0, 0.0, 0.75),
        (2.0, 40.0, 1.0),
        (-5.0, 80.0, 1.0),
        (8.5, 0.0, 0.375),
        (8.5, 20.0, 0.4375),
    ],
)
def test_calculate_cold_severity_boundaries(temp_c, wind_kmh, expected):
    assert calculate_cold_severity(temp_c, wind_kmh) == pytest.approx(expected)


def test_calculate_cold_severity_monotonic_and_bounded():
    temps = [25.0, 15.0, 12.0, 8.0, 5.0, 2.0, -3.0, -10.0]
    winds = [0.0, 5.0, 15.0, 30.0, 40.0, 60.0]

    for wind in winds:
        scores = [calculate_cold_severity(t, wind) for t in temps]
        assert all(0.0 <= s <= 1.0 for s in scores)
        assert all(scores[i] <= scores[i + 1] for i in range(len(scores) - 1))

    for temp in temps:
        scores = [calculate_cold_severity(temp, w) for w in winds]
        assert all(0.0 <= s <= 1.0 for s in scores)
        assert all(scores[i] <= scores[i + 1] for i in range(len(scores) - 1))


@pytest.mark.parametrize(
    "bad_temp,bad_wind",
    [
        (None, 10.0),
        (5.0, None),
        (float("nan"), 10.0),
        (5.0, float("nan")),
        (float("inf"), 10.0),
        (5.0, float("-inf")),
        (True, 10.0),
        (5.0, False),
        ("5", 10.0),
        (-95.0, 10.0),
        (65.0, 10.0),
        (5.0, -1.0),
        (5.0, 450.0),
    ],
)
def test_calculate_cold_severity_rejects_invalid_inputs(bad_temp, bad_wind):
    with pytest.raises(ValidationError):
        calculate_cold_severity(bad_temp, bad_wind)


@pytest.mark.parametrize(
    "severity,expected_label",
    [
        (0.0, "none"),
        (0.24, "none"),
        (0.25, "moderate"),
        (0.49, "moderate"),
        (0.5, "high"),
        (0.74, "high"),
        (0.75, "severe"),
        (1.0, "severe"),
    ],
)
def test_classify_alert_thresholds(severity, expected_label):
    assert classify_alert(severity) == expected_label


@pytest.mark.parametrize("bad_severity", [-0.1, 1.1, None, True, float("nan"), "0.5"])
def test_classify_alert_rejects_invalid(bad_severity):
    with pytest.raises(ValidationError):
        classify_alert(bad_severity)


# --- Weather service tests (offline with mocked requests) ---
def _mock_response(status_code=200, json_data=None, json_error=False):
    resp = Mock()
    resp.status_code = status_code
    if json_error:
        resp.json.side_effect = ValueError("Invalid JSON")
    else:
        resp.json.return_value = json_data
    return resp


def test_fetch_weather_forecast_success():
    payload = {
        "daily": {
            "time": ["2026-12-19", "2026-12-20", "2026-12-21"],
            "temperature_2m_min": [8.5, 4.0, 16.0],
            "wind_speed_10m_max": [10.0, 20.0, 12.0],
        }
    }

    with patch("backend.services.weather_service.requests.get") as mock_get:
        mock_get.return_value = _mock_response(200, payload)
        result = fetch_weather_forecast()

    mock_get.assert_called_once()
    _, kwargs = mock_get.call_args
    assert kwargs["params"]["latitude"] == 28.61
    assert kwargs["params"]["longitude"] == 77.21
    assert kwargs["params"]["timezone"] == "Asia/Kolkata"
    assert kwargs["params"]["forecast_days"] == 3
    assert kwargs["timeout"] > 0

    assert len(result) == 3
    assert set(result[0].keys()) == {
        "date",
        "min_temp_c",
        "max_wind_kmh",
        "cold_severity",
        "alert_level",
    }
    assert result[2]["cold_severity"] == 0.0
    assert result[2]["alert_level"] == "none"


def test_fetch_weather_forecast_timeout():
    with patch("backend.services.weather_service.requests.get") as mock_get:
        mock_get.side_effect = requests.Timeout("timed out")
        with pytest.raises(WeatherServiceError) as exc_info:
            fetch_weather_forecast()
    assert exc_info.value.status_code == 504


def test_fetch_weather_forecast_bad_status():
    with patch("backend.services.weather_service.requests.get") as mock_get:
        mock_get.return_value = _mock_response(503, {})
        with pytest.raises(WeatherServiceError) as exc_info:
            fetch_weather_forecast()
    assert exc_info.value.status_code == 502


def test_fetch_weather_forecast_invalid_json():
    with patch("backend.services.weather_service.requests.get") as mock_get:
        mock_get.return_value = _mock_response(200, json_error=True)
        with pytest.raises(WeatherServiceError):
            fetch_weather_forecast()


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        {},
        {"daily": {}},
        {"daily": {"time": [], "temperature_2m_min": [], "wind_speed_10m_max": []}},
        {
            "daily": {
                "time": ["2026-12-19", "2026-12-20"],
                "temperature_2m_min": [8.0],
                "wind_speed_10m_max": [10.0, 12.0],
            }
        },
        {
            "daily": {
                "time": ["2026-12-19"],
                "temperature_2m_min": [None],
                "wind_speed_10m_max": [10.0],
            }
        },
    ],
)
def test_fetch_weather_forecast_malformed_payload(bad_payload):
    with patch("backend.services.weather_service.requests.get") as mock_get:
        mock_get.return_value = _mock_response(200, bad_payload)
        with pytest.raises(WeatherServiceError):
            fetch_weather_forecast()


# --- /api/weather endpoint tests ---
@pytest.fixture()
def client():
    app = create_app(TestingConfig)
    with app.test_client() as test_client:
        yield test_client


def test_api_weather_success_default_and_note(client):
    fake_forecast = [
        {
            "date": "2026-12-19",
            "min_temp_c": 7.5,
            "max_wind_kmh": 11.2,
            "cold_severity": 0.4731,
            "alert_level": "moderate",
        }
    ]
    with patch(
        "backend.routes.weather_routes.fetch_weather_forecast",
        return_value=fake_forecast,
    ) as mock_fetch:
        resp = client.get("/api/weather")

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    assert data["source"] == "Open-Meteo"
    assert "not an official IMD classification" in data["note"]
    assert data["forecast"] == fake_forecast
    assert mock_fetch.call_args.kwargs["lat"] == 28.61
    assert mock_fetch.call_args.kwargs["lon"] == 77.21


def test_api_weather_custom_coords(client):
    with patch(
        "backend.routes.weather_routes.fetch_weather_forecast",
        return_value=[],
    ) as mock_fetch:
        resp = client.get("/api/weather?lat=28.66&lon=77.23")

    assert resp.status_code == 200
    assert mock_fetch.call_args.kwargs["lat"] == 28.66
    assert mock_fetch.call_args.kwargs["lon"] == 77.23


@pytest.mark.parametrize(
    "query",
    [
        "?lat=28.66",
        "?lon=77.23",
        "?lat=abc&lon=77.23",
        "?lat=95&lon=77.23",
        "?lat=28.66&lon=190",
        "?lat=nan&lon=77.23",
    ],
)
def test_api_weather_invalid_coords(client, query):
    resp = client.get(f"/api/weather{query}")
    assert resp.status_code == 400
    assert resp.get_json()["status"] == "error"


def test_api_weather_upstream_failure(client):
    with patch(
        "backend.routes.weather_routes.fetch_weather_forecast",
        side_effect=WeatherServiceError("Upstream timeout", status_code=504),
    ):
        resp = client.get("/api/weather")

    assert resp.status_code == 504
    body = resp.get_json()
    assert body["status"] == "error"
    assert "timeout" in body["message"].lower()
