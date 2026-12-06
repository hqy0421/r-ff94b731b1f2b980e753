"""Own repair choices and produce a fresh fit for every use of the trial plan."""

from dataclasses import dataclass, replace

from bookmend.casework import RESERVE_UM, LocalTension, Loss, Material, Survey
from bookmend.cutting import cut_guard, cut_lining
from bookmend.fitting import Fit, compare


@dataclass(frozen=True)
class GuardChoice:
    stock: str = "kozo"
    lap: int = 5


class Job:
    def __init__(self, survey: Survey, catalog: dict[str, Material]):
        self.original = survey
        self.survey = survey
        self.catalog = catalog
        self.guards = {loss.key: GuardChoice() for loss in survey.losses}
        self.lining = "tissue"
        self.tension = "normal"
        self.reversible = True
        self.local_tension: LocalTension | None = None

    def configure(self, lining: str, tension: str, reversible: bool) -> None:
        if lining not in self.catalog or tension not in RESERVE_UM:
            raise ValueError("Choose a known lining and tension.")
        self.lining = lining
        self.tension = tension
        self.reversible = reversible
        if self.local_tension is not None and RESERVE_UM[self.local_tension.tension] <= RESERVE_UM[tension]:
            # The local head check only makes sense while it stays stricter than the bench default.
            self.local_tension = None

    def set_local_tension(self, end: int | None, tension: str | None) -> None:
        if end is None or tension is None:
            self.local_tension = None
            return
        zone = LocalTension(end, tension)
        zone.validate(self.survey.height)
        if RESERVE_UM[zone.tension] <= RESERVE_UM[self.tension]:
            raise ValueError("Local tension must be stricter than the bench-wide tension.")
        self.local_tension = zone

    def change_guard(self, key: str, start: int, end: int, depth: int, stock: str, lap: int) -> None:
        if key not in self.guards or stock not in self.catalog:
            raise ValueError("Choose a known loss and guard stock.")
        if not 0 <= lap <= 30:
            raise ValueError("Lap must be 0–30 mm.")
        old = next(loss for loss in self.survey.losses if loss.key == key)
        updated: Loss = replace(old, start=start, end=end, depth=depth)
        updated.validate(self.survey.height)
        self.survey = replace(
            self.survey,
            losses=tuple(updated if loss.key == key else loss for loss in self.survey.losses),
        )
        self.guards[key] = GuardChoice(stock, lap)

    def change_trial_reading(self, index: int, clearance: int) -> None:
        readings = list(self.survey.readings)
        item = replace(readings[index], trial_um=clearance)
        item.validate()
        readings[index] = item
        self.survey = replace(self.survey, readings=tuple(readings))

    def preview(self) -> Fit:
        parts = []
        if self.lining:
            parts.append(cut_lining(
                self.survey, self.catalog[self.lining], self.tension, self.reversible,
            ))
        for loss in self.survey.losses:
            choice = self.guards[loss.key]
            part_start, part_end = loss.start - choice.lap, loss.end + choice.lap
            local = self.local_tension is not None and self.local_tension.reaches(part_start, part_end)
            parts.append(cut_guard(
                self.survey, loss, self.catalog[choice.stock], choice.lap,
                self.local_tension.tension if local else self.tension, self.reversible,
                "local head" if local else "selected",
            ))
        return compare(self.survey, tuple(parts), self.tension, self.local_tension)
