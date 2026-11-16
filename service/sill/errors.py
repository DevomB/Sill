"""Errors the service answers with or stops on."""

from __future__ import annotations


class ContractError(Exception):
    """A refusal the contract has a code for. Nothing the call did is stored."""

    def __init__(self, code: str, message: str, detail: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


class StartupError(Exception):
    """The service cannot start. `status` is the process exit status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# Exit statuses of `python3 -m sill`.
EXIT_OK = 0            # stopped by SIGTERM or SIGINT
EXIT_USAGE = 2         # a bad argument, profile or data directory
EXIT_BUS = 3           # no session bus, or the bus or the name was lost
EXIT_RUNNING = 4       # another service holds the name or the data directory
EXIT_STORE = 5         # the store cannot be opened or is from a later version
