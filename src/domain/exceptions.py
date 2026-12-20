"""Domain-level errors raised by services and use cases."""


class DomainError(Exception):
    """Base class for recoverable domain failures."""


class ValidationError(DomainError):
    """Raised when an input violates a domain invariant."""


class NotFoundError(DomainError):
    """Raised when a requested aggregate does not exist."""


class InsufficientLiquidityError(DomainError):
    """Raised when a market order cannot be filled."""


class ChainUnavailableError(DomainError):
    """Raised when the default chain client cannot complete a request."""
