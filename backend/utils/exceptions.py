"""Custom exceptions for the Shpres backend."""


class ShpresError(Exception):
    """Base exception for all Shpres domain errors."""


class ValidationError(ShpresError):
    """Raised when input data fails schema or business-rule validation."""


class NotFoundError(ShpresError):
    """Raised when a requested record cannot be found in a repository."""


class InsufficientCapacityError(ValidationError):
    """Raised when a shelter bed update would exceed available or total beds."""


class WeatherServiceError(ShpresError):
    """Raised when fetching or parsing upstream weather forecast data fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code
