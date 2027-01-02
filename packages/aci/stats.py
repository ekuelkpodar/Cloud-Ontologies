"""Small statistics shared by reports."""


def wilson(successes: float, n: int, z: float = 1.959964) -> list[float]:
    """The Wilson score interval for a proportion of n independent cases, at 95% by default."""
    if n <= 0:
        raise ValueError("an interval needs at least one case")
    p = successes / n
    centre, half = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return [round(max(0.0, (centre - half) / (1 + z * z / n)), 6), round(min(1.0, (centre + half) / (1 + z * z / n)), 6)]
