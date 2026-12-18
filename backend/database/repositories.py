"""Repository interface and local JSON implementation for Shpres data."""

from __future__ import annotations

import json
import os
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from backend.database.models import NightlyLog, Report, Shelter, Team
from backend.utils.exceptions import (
    InsufficientCapacityError,
    NotFoundError,
    ValidationError,
)
from backend.utils.validators import (
    validate_nightly_log,
    validate_report,
    validate_shelter,
    validate_team,
)

T = TypeVar("T")

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"


class DataRepository(ABC):
    """Abstract storage interface for Shpres entities."""

    # Reports
    @abstractmethod
    def add_report(self, report: Report) -> Report: ...

    @abstractmethod
    def get_report(self, report_id: str) -> Report | None: ...

    @abstractmethod
    def list_reports(self) -> list[Report]: ...

    @abstractmethod
    def update_report(self, report: Report) -> Report: ...

    # Shelters
    @abstractmethod
    def add_shelter(self, shelter: Shelter) -> Shelter: ...

    @abstractmethod
    def get_shelter(self, shelter_id: str) -> Shelter | None: ...

    @abstractmethod
    def list_shelters(self) -> list[Shelter]: ...

    @abstractmethod
    def update_shelter(self, shelter: Shelter) -> Shelter: ...

    @abstractmethod
    def update_shelter_beds(self, shelter_id: str, bed_delta: int) -> Shelter:
        """Adjust occupied beds by ``bed_delta`` (+ to occupy, - to release).

        Refuses updates that would make ``available_beds`` negative or
        ``occupied_beds`` negative.
        """

    # Teams
    @abstractmethod
    def add_team(self, team: Team) -> Team: ...

    @abstractmethod
    def get_team(self, team_id: str) -> Team | None: ...

    @abstractmethod
    def list_teams(self) -> list[Team]: ...

    @abstractmethod
    def update_team(self, team: Team) -> Team: ...

    # NightlyLogs
    @abstractmethod
    def add_nightly_log(self, log: NightlyLog) -> NightlyLog: ...

    @abstractmethod
    def get_nightly_log(self, log_id: str) -> NightlyLog | None: ...

    @abstractmethod
    def list_nightly_logs(self) -> list[NightlyLog]: ...

    @abstractmethod
    def update_nightly_log(self, log: NightlyLog) -> NightlyLog: ...


class LocalJSONRepository(DataRepository):
    """File-backed repository storing validated JSON arrays locally (no AWS)."""

    _REPORTS_FILE = "reports.json"
    _SHELTERS_FILE = "shelters.json"
    _TEAMS_FILE = "teams.json"
    _LOGS_FILE = "nightly_logs.json"

    def __init__(self, data_dir: str | Path = DEFAULT_DATA_DIR) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _file_path(self, filename: str) -> Path:
        return self.data_dir / filename

    def _read_raw(self, filename: str) -> list[dict[str, Any]]:
        path = self._file_path(filename)
        if not path.exists():
            return []
        content = path.read_text(encoding="utf-8")
        data = json.loads(content)
        if not isinstance(data, list):
            raise ValidationError(f"{filename} must contain a JSON array.")
        return data

    def _write_raw(self, filename: str, records: list[dict[str, Any]]) -> None:
        path = self._file_path(filename)
        payload = json.dumps(records, indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(dir=self.data_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                tmp_file.write(payload)
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def _load_all(self, filename: str, validator: Callable[[dict[str, Any]], T]) -> list[T]:
        return [validator(record) for record in self._read_raw(filename)]

    def _save_all(self, filename: str, items: list[Any]) -> None:
        self._write_raw(filename, [item.to_dict() for item in items])

    def _add(
        self,
        filename: str,
        item: T,
        id_attr: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> T:
        validated = validator(item.to_dict())
        items = self._load_all(filename, validator)
        new_id = getattr(validated, id_attr)
        if any(getattr(existing, id_attr) == new_id for existing in items):
            raise ValidationError(f"Duplicate {id_attr}: '{new_id}' already exists.")
        items.append(validated)
        self._save_all(filename, items)
        return validated

    def _get(
        self,
        filename: str,
        entity_id: str,
        id_attr: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> T | None:
        for existing in self._load_all(filename, validator):
            if getattr(existing, id_attr) == entity_id:
                return existing
        return None

    def _update(
        self,
        filename: str,
        item: T,
        id_attr: str,
        validator: Callable[[dict[str, Any]], T],
    ) -> T:
        validated = validator(item.to_dict())
        items = self._load_all(filename, validator)
        target_id = getattr(validated, id_attr)
        for index, existing in enumerate(items):
            if getattr(existing, id_attr) == target_id:
                items[index] = validated
                self._save_all(filename, items)
                return validated
        raise NotFoundError(f"Record with {id_attr}='{target_id}' was not found.")

    # --- Reports ---
    def add_report(self, report: Report) -> Report:
        return self._add(self._REPORTS_FILE, report, "report_id", validate_report)

    def get_report(self, report_id: str) -> Report | None:
        return self._get(self._REPORTS_FILE, report_id, "report_id", validate_report)

    def list_reports(self) -> list[Report]:
        return self._load_all(self._REPORTS_FILE, validate_report)

    def update_report(self, report: Report) -> Report:
        return self._update(self._REPORTS_FILE, report, "report_id", validate_report)

    # --- Shelters ---
    def add_shelter(self, shelter: Shelter) -> Shelter:
        return self._add(self._SHELTERS_FILE, shelter, "shelter_id", validate_shelter)

    def get_shelter(self, shelter_id: str) -> Shelter | None:
        return self._get(self._SHELTERS_FILE, shelter_id, "shelter_id", validate_shelter)

    def list_shelters(self) -> list[Shelter]:
        return self._load_all(self._SHELTERS_FILE, validate_shelter)

    def update_shelter(self, shelter: Shelter) -> Shelter:
        return self._update(self._SHELTERS_FILE, shelter, "shelter_id", validate_shelter)

    def update_shelter_beds(self, shelter_id: str, bed_delta: int) -> Shelter:
        """Atomically adjust a shelter's occupied beds by ``bed_delta``.

        Raises:
            ValidationError: if ``bed_delta`` is not an integer.
            NotFoundError: if ``shelter_id`` does not exist.
            InsufficientCapacityError: if the update would push available beds
                below 0 or occupied beds below 0.
        """
        if isinstance(bed_delta, bool) or not isinstance(bed_delta, int):
            raise ValidationError("bed_delta must be an integer.")

        shelters = self._load_all(self._SHELTERS_FILE, validate_shelter)
        for index, shelter in enumerate(shelters):
            if shelter.shelter_id == shelter_id:
                new_occupied = shelter.occupied_beds + bed_delta
                if new_occupied > shelter.total_beds:
                    raise InsufficientCapacityError(
                        f"Shelter '{shelter_id}' only has {shelter.available_beds} "
                        f"available bed(s); cannot occupy {bed_delta} more."
                    )
                if new_occupied < 0:
                    raise InsufficientCapacityError(
                        f"Shelter '{shelter_id}' only has {shelter.occupied_beds} "
                        f"occupied bed(s); cannot release {-bed_delta}."
                    )
                updated = Shelter(
                    shelter_id=shelter.shelter_id,
                    name=shelter.name,
                    latitude=shelter.latitude,
                    longitude=shelter.longitude,
                    total_beds=shelter.total_beds,
                    occupied_beds=new_occupied,
                    is_synthetic=shelter.is_synthetic,
                )
                shelters[index] = updated
                self._save_all(self._SHELTERS_FILE, shelters)
                return updated

        raise NotFoundError(f"Shelter '{shelter_id}' was not found.")

    # --- Teams ---
    def add_team(self, team: Team) -> Team:
        return self._add(self._TEAMS_FILE, team, "team_id", validate_team)

    def get_team(self, team_id: str) -> Team | None:
        return self._get(self._TEAMS_FILE, team_id, "team_id", validate_team)

    def list_teams(self) -> list[Team]:
        return self._load_all(self._TEAMS_FILE, validate_team)

    def update_team(self, team: Team) -> Team:
        return self._update(self._TEAMS_FILE, team, "team_id", validate_team)

    # --- NightlyLogs ---
    def add_nightly_log(self, log: NightlyLog) -> NightlyLog:
        return self._add(self._LOGS_FILE, log, "log_id", validate_nightly_log)

    def get_nightly_log(self, log_id: str) -> NightlyLog | None:
        return self._get(self._LOGS_FILE, log_id, "log_id", validate_nightly_log)

    def list_nightly_logs(self) -> list[NightlyLog]:
        return self._load_all(self._LOGS_FILE, validate_nightly_log)

    def update_nightly_log(self, log: NightlyLog) -> NightlyLog:
        return self._update(self._LOGS_FILE, log, "log_id", validate_nightly_log)


class DynamoDBRepository(DataRepository):
    """Placeholder for a future AWS DynamoDB repository implementation.

    Intentionally unimplemented while Shpres runs locally without AWS.
    """

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise NotImplementedError(
            "DynamoDBRepository is a placeholder for future AWS integration."
        )

    def add_report(self, report: Report) -> Report:
        raise NotImplementedError

    def get_report(self, report_id: str) -> Report | None:
        raise NotImplementedError

    def list_reports(self) -> list[Report]:
        raise NotImplementedError

    def update_report(self, report: Report) -> Report:
        raise NotImplementedError

    def add_shelter(self, shelter: Shelter) -> Shelter:
        raise NotImplementedError

    def get_shelter(self, shelter_id: str) -> Shelter | None:
        raise NotImplementedError

    def list_shelters(self) -> list[Shelter]:
        raise NotImplementedError

    def update_shelter(self, shelter: Shelter) -> Shelter:
        raise NotImplementedError

    def update_shelter_beds(self, shelter_id: str, bed_delta: int) -> Shelter:
        raise NotImplementedError

    def add_team(self, team: Team) -> Team:
        raise NotImplementedError

    def get_team(self, team_id: str) -> Team | None:
        raise NotImplementedError

    def list_teams(self) -> list[Team]:
        raise NotImplementedError

    def update_team(self, team: Team) -> Team:
        raise NotImplementedError

    def add_nightly_log(self, log: NightlyLog) -> NightlyLog:
        raise NotImplementedError

    def get_nightly_log(self, log_id: str) -> NightlyLog | None:
        raise NotImplementedError

    def list_nightly_logs(self) -> list[NightlyLog]:
        raise NotImplementedError

    def update_nightly_log(self, log: NightlyLog) -> NightlyLog:
        raise NotImplementedError
