"""Compare untouched clearance with a trial assembly in the same spine frame."""

from dataclasses import dataclass

from bookmend.casework import RESERVE_UM, LocalTension, Survey
from bookmend.cutting import Part


@dataclass(frozen=True)
class Band:
    start: int
    end: int
    before_um: int
    trial_um: int
    stack_um: int
    reserve_um: int
    part_keys: tuple[str, ...]

    @property
    def before_slack(self) -> int:
        return self.before_um - self.reserve_um

    @property
    def slack(self) -> int:
        return self.trial_um - self.stack_um - self.reserve_um

    @property
    def clearance_note(self) -> str:
        if self.slack >= 0:
            return ""
        return (
            f"No room left after stacking at {self.start}–{self.end} mm: the trial clearance "
            f"covers the {self.stack_um} µm stack but not the {self.reserve_um} µm tension reserve "
            f"({self.slack:+d} µm margin)."
        )


@dataclass(frozen=True)
class Fit:
    survey: Survey
    parts: tuple[Part, ...]
    bands: tuple[Band, ...]
    uncovered: tuple[str, ...]
    tension: str = "normal"
    local_tension: LocalTension | None = None

    @property
    def ready(self) -> bool:
        return not self.uncovered and all(not part.problems for part in self.parts) and all(
            band.slack >= 0 for band in self.bands
        )

    @property
    def stock_failures(self) -> tuple[tuple[str, str], ...]:
        """Guards whose own paper rating is below the tension they have to meet."""
        zone = self.local_tension
        failures = []
        for part in self.parts:
            required = self.tension
            if zone is not None and part.role == "guard" and zone.reaches(part.start, part.end):
                required = zone.tension
            if RESERVE_UM[part.material.rating] < RESERVE_UM[required]:
                issue = next(
                    (text for text in part.problems if "not strong enough" in text),
                    "Stock rating is below the required tension.",
                )
                failures.append((part.key, issue))
        return tuple(failures)

    @property
    def clearance_failures(self) -> tuple[str, ...]:
        """Bands where accepted material fits the rating but the stacked gauges leave no room."""
        return tuple(band.clearance_note for band in self.bands if band.slack < 0)


def compare(
    survey: Survey, parts: tuple[Part, ...], tension: str, local_tension: LocalTension | None = None,
) -> Fit:
    usable = tuple(part for part in parts if not part.problems)
    boundaries = {0, survey.height}
    boundaries.update(reading.end for reading in survey.readings)
    for part in usable:
        boundaries.update((part.start, part.end))

    def local_requirement(part: Part, end: int) -> int:
        if local_tension is None or part.role != "guard" or end > local_tension.end:
            return RESERVE_UM[tension]
        # On a band fully inside the zone, the local reserve applies only to a guard
        # that reaches into the zone. A guard ending exactly on the boundary never
        # reaches in, so it keeps the bench-wide requirement everywhere.
        if local_tension.reaches(part.start, part.end):
            return RESERVE_UM[local_tension.tension]
        return RESERVE_UM[tension]

    bands = []
    edges = sorted(boundaries)
    for start, end in zip(edges, edges[1:]):
        reading = next(item for item in survey.readings if item.start <= start < item.end)
        layers = tuple(part for part in usable if part.start <= start < part.end)
        reserve = max(
            (local_requirement(part, end) for part in layers),
            default=RESERVE_UM[tension],
        )
        bands.append(Band(
            start, end, reading.before_um, reading.trial_um,
            sum(part.material.gauge_um for part in layers), reserve,
            tuple(part.key for part in layers),
        ))

    guards = {part.key: part for part in usable if part.role == "guard"}
    uncovered = tuple(
        loss.key for loss in survey.losses
        if loss.key not in guards
        or guards[loss.key].start > loss.start
        or guards[loss.key].end < loss.end
    )
    return Fit(survey, parts, tuple(bands), uncovered, tension, local_tension)
