"""The package list, kept in step with 17TRACK. Pure Python."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib

from .const import ACTIVE_STATUSES, STATUS_DELIVERED, STATUS_NOT_FOUND, STATUS_RANK
from .seventeentrack import TrackInfo


def package_id(number: str) -> str:
    return hashlib.sha1(number.encode()).hexdigest()[:12]


@dataclass
class Package:
    """One tracking number being followed."""

    id: str
    tracking_number: str
    status: str
    first_seen: str
    updated: str
    name: str | None = None
    carrier: str | None = None
    eta: str | None = None
    detail: str | None = None
    location: str | None = None
    delivered_at: str | None = None

    @property
    def active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Change:
    """A package whose status moved, for announcements and events."""

    package: Package
    old_status: str | None
    new_status: str
    when: datetime | None = None  # when the carrier reported it, if known


class PackageBook:
    """All known packages, keyed by id."""

    def __init__(self, data: dict | None = None) -> None:
        self.packages: dict[str, Package] = {}
        for item in (data or {}).get("packages", []):
            try:
                pkg = Package(**item)
            except TypeError:
                continue
            self.packages[pkg.id] = pkg

    def as_dict(self) -> dict:
        return {"packages": [p.as_dict() for p in self.packages.values()]}

    def by_number(self, number: str) -> Package | None:
        return self.packages.get(package_id(number))

    def apply(self, info: TrackInfo, now: datetime | None = None) -> Change | None:
        """Take in what 17TRACK says about a number. Returns a Change when its status moved or it is new.

        17TRACK is the source of truth, so its status is taken as it is, also when it goes back
        (a delivery failure after out for delivery, or a carrier correcting itself).
        """
        now = now or datetime.now(timezone.utc)
        when = (info.event_time or now).astimezone(timezone.utc).isoformat()
        status = info.status or STATUS_NOT_FOUND
        pkg = self.by_number(info.number)
        if pkg is None:
            pkg = Package(id=package_id(info.number), tracking_number=info.number, status=status,
                          first_seen=now.isoformat(), updated=when)
            self.packages[pkg.id] = pkg
            old = None
        else:
            old = pkg.status
        for attr in ("name", "carrier", "eta", "detail", "location"):
            value = getattr(info, attr)
            if value:
                setattr(pkg, attr, value)
        if info.event_time:
            pkg.updated = max(pkg.updated, when)
        if old == status:
            return None
        pkg.status = status
        if status == STATUS_DELIVERED:
            pkg.delivered_at = when
        else:
            pkg.delivered_at = None
        return Change(pkg, old, status, info.event_time)

    def keep_only(self, numbers: set[str]) -> list[Package]:
        """Drop packages whose number is no longer in the 17TRACK account."""
        gone = [p for p in self.packages.values() if p.tracking_number not in numbers]
        for pkg in gone:
            del self.packages[pkg.id]
        return gone

    def hidden(self, pkg: Package, keep_delivered_days: int, now: datetime | None = None) -> bool:
        """Delivered longer ago than the option: kept in 17TRACK, left off the list."""
        if pkg.status != STATUS_DELIVERED:
            return False
        now = now or datetime.now(timezone.utc)
        delivered = datetime.fromisoformat(pkg.delivered_at or pkg.updated)
        return now - delivered > timedelta(days=keep_delivered_days)

    def visible(self, keep_delivered_days: int, now: datetime | None = None) -> list[Package]:
        """Packages to show, closest to arriving first, delivered ones last."""
        return sorted(
            (p for p in self.packages.values() if not self.hidden(p, keep_delivered_days, now)),
            key=lambda p: (p.status == STATUS_DELIVERED, -STATUS_RANK.get(p.status, 0), p.eta or "9999", p.updated),
        )
