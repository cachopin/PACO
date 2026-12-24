"""Exact rational interval arithmetic, with explicit infinite endpoints."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from fractions import Fraction


def rational(value) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, int | str | Decimal | Fraction):
        raise ValueError("Exact values require int, decimal string, Decimal or Fraction")
    return Fraction(value)


@dataclass(frozen=True)
class Interval:
    """None means -infinity on the left, +infinity on the right, never zero.

    Values are numeric only: business units are checked by the aggregation layer.
    Unknown dependencies/correlations are conservatively enclosed, not inferred.
    """

    lower: Fraction | None
    upper: Fraction | None

    def __post_init__(self):
        for field in ("lower", "upper"):
            value = getattr(self, field)
            if value is not None:
                object.__setattr__(self, field, rational(value))
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise ValueError("Interval lower bound exceeds upper bound")

    @classmethod
    def point(cls, value):
        value = rational(value)
        return cls(value, value)

    @classmethod
    def unknown(cls):
        return cls(None, None)

    def contains(self, value) -> bool:
        value = rational(value)
        return (self.lower is None or self.lower <= value) and (
            self.upper is None or value <= self.upper
        )

    def __add__(self, other):
        return Interval(
            None if self.lower is None or other.lower is None else self.lower + other.lower,
            None if self.upper is None or other.upper is None else self.upper + other.upper,
        )

    def __neg__(self):
        return Interval(
            None if self.upper is None else -self.upper,
            None if self.lower is None else -self.lower,
        )

    def __sub__(self, other):
        return self + (-other)

    def __mul__(self, other):
        if any(x is None for x in (self.lower, self.upper, other.lower, other.upper)):
            # Sound, deliberately coarse for unbounded operands; no infinity*0 rules.
            return Interval.unknown()
        products = [a * b for a in (self.lower, self.upper) for b in (other.lower, other.upper)]
        return Interval(min(products), max(products))

    def __truediv__(self, other):
        if other.contains(0):
            raise ZeroDivisionError("Interval denominator includes zero")
        reciprocal = Interval(
            0 if other.upper is None else 1 / other.upper,
            0 if other.lower is None else 1 / other.lower,
        )
        return self * reciprocal

    def decimal_bounds(self, precision=28) -> tuple[str | None, str | None]:
        """Outward-rounded presentation; exact Fraction endpoints remain authoritative."""
        if type(precision) is not int or precision < 1:
            raise ValueError("Precision must be a positive integer")
        output = []
        for value, rounding in ((self.lower, ROUND_FLOOR), (self.upper, ROUND_CEILING)):
            if value is None:
                output.append(None)
            else:
                with localcontext() as ctx:
                    ctx.prec = precision
                    ctx.rounding = rounding
                    output.append(str(Decimal(value.numerator) / Decimal(value.denominator)))
        return tuple(output)
