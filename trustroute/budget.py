"""Process-lifetime spending ledger. Every submitted attempt needs a reservation."""
from decimal import Decimal, InvalidOperation
from threading import Lock

from .policy import POLICIES


class BudgetExhausted(Exception):
    pass


def dollars(value):
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and amount >= 0:
            return amount
    except (InvalidOperation, ValueError):
        pass
    raise ValueError("Invalid USD amount")


class Budget:
    def __init__(self, limits):
        if limits.keys() - POLICIES.keys():
            raise ValueError("Unknown budget profile")
        self.limits = {name: dollars(value) for name, value in limits.items()}
        self.reserved = dict.fromkeys(self.limits, Decimal(0))
        self.actual = self.reserved.copy()
        self.uncertain = self.reserved.copy()
        self.frozen = set()
        self.lock = Lock()

    def reserve(self, profile, amount):
        with self.lock:
            if profile not in self.limits or profile in self.frozen:
                raise BudgetExhausted()
            exposure = self.reserved[profile] + self.actual[profile] + self.uncertain[profile]
            if exposure + amount > self.limits[profile]:
                raise BudgetExhausted()
            self.reserved[profile] += amount

    def reconcile(self, profile, reserved, actual):
        with self.lock:
            self.reserved[profile] -= reserved
            if actual is None:
                self.uncertain[profile] += reserved
            else:
                self.actual[profile] += actual
                if actual > reserved:
                    self.frozen.add(profile)
