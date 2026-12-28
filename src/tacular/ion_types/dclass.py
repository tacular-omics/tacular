"""``FragmentIonInfo``: mass/composition/properties for a fragment ion type (a, b, c, x, y,
z, ...), plus the ``IonTypeProperty`` flag enum used to classify them.
"""

import typing
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Flag, auto
from typing import Any, Self

from .._util import _round
from ..elements import ElementInfo
from ..elements.lookup import _CompositionCache
from ..errors import TacularError

# type checking
if typing.TYPE_CHECKING:
    from .data import IonType

__all__ = ["FragmentIonInfo", "IonTypeProperty"]


class IonTypeProperty(Flag):
    """Flag enum for ion type properties."""

    NONE = 0
    FORWARD = auto()  # a, b, c
    BACKWARD = auto()  # x, y, z
    INTERNAL = auto()  # internal fragments
    INTACT = auto()  # precursor, neutral
    AA_SPECIFIC_FWD = auto()  # d, da, db
    AA_SPECIFIC_BWD = auto()  # v, w, wa, wb


@dataclass(frozen=True, slots=True)
class FragmentIonInfo(_CompositionCache):
    """A fragment ion type: its mass/composition offset and :class:`IonTypeProperty` flags."""

    id: str
    """ProForma/mzPAF ion id, e.g. ``"b"``, ``"y"``, ``"z."``."""
    name: str
    """Human-readable name, e.g. ``"b-ion"``."""
    formula: str | None
    """Offset formula relative to the summed residues, or ``None``."""
    monoisotopic_mass: float | None
    """Monoisotopic mass offset in Da, or ``None``."""
    average_mass: float | None
    """Average mass offset in Da, or ``None``."""
    dict_composition: Mapping[str, int] | None = field(hash=False)
    """Offset composition as ``{symbol: count}``, or ``None``. Read-only (mutating it raises ``TypeError``)."""
    properties: IonTypeProperty = IonTypeProperty.NONE
    """Classification flags (forward, backward, internal, ...)."""

    @property
    def ion_type(self) -> "IonType":
        """Resolve `id` to its :class:`~tacular.ion_types.data.IonType` enum member
        (returned unchanged if `id` is already an `IonType`)."""
        from .data import IonType

        if isinstance(self.id, IonType):
            return self.id
        return IonType(self.id)

    @property
    def is_forward(self) -> bool:
        """Check if ion is a forward ion type (a, b, c)"""
        return bool(self.properties & IonTypeProperty.FORWARD)

    @property
    def is_backward(self) -> bool:
        """Check if ion is a backward ion type (x, y, z)"""
        return bool(self.properties & IonTypeProperty.BACKWARD)

    @property
    def is_internal(self) -> bool:
        """Check if ion is an internal fragment"""
        return bool(self.properties & IonTypeProperty.INTERNAL)

    @property
    def is_intact(self) -> bool:
        """Check if ion is an intact ion (precursor, neutral)"""
        return bool(self.properties & IonTypeProperty.INTACT)

    @property
    def is_aa_specific_forward(self) -> bool:
        """Check if ion is an amino acid-specific forward ion (d, da, db)"""
        return bool(self.properties & IonTypeProperty.AA_SPECIFIC_FWD)

    @property
    def is_aa_specific_backward(self) -> bool:
        """Check if ion is an amino acid-specific backward ion (v, w, wa, wb)"""
        return bool(self.properties & IonTypeProperty.AA_SPECIFIC_BWD)

    def get_mass(self, *, monoisotopic: bool = True) -> float:
        """The monoisotopic (default) or average mass offset in Da.

        Raises:
            TacularError: if that mass is not available for this ion type.
        """
        mass = self.monoisotopic_mass if monoisotopic else self.average_mass
        if mass is None:
            kind = "Monoisotopic" if monoisotopic else "Average"
            raise TacularError(f"{kind} mass is not available for ion type {str(self.id)!r}.")
        return mass

    @property
    def composition(self) -> Counter[ElementInfo]:
        """The composition keyed by :class:`~tacular.ElementInfo` (a fresh copy on each access).

        Raises:
            TacularError: if this ion type has no composition.
        """
        if self.dict_composition is None:
            raise TacularError(f"Composition is not available for ion type {str(self.id)!r}.")
        return self._composition_copy(self.dict_composition)

    def to_dict(self, *, float_precision: int | None = 6) -> dict[str, object]:
        """Convert to a plain, JSON-serializable dictionary.

        Keys: ``id``, ``name``, ``formula``, ``monoisotopic_mass``, ``average_mass``,
        ``composition``, ``properties``. ``properties`` lists the names of every set
        :class:`IonTypeProperty` flag in definition order (``["FORWARD"]`` for ``b``,
        ``["FORWARD", "AA_SPECIFIC_FWD"]`` for ``d``, ``[]`` for no flags).
        ``float_precision`` rounds the masses (default 6); ``None`` keeps full precision.
        """
        return {
            "id": str(self.id),
            "name": self.name,
            "formula": self.formula,
            "monoisotopic_mass": _round(self.monoisotopic_mass, float_precision),
            "average_mass": _round(self.average_mass, float_precision),
            "composition": dict(self.dict_composition) if self.dict_composition is not None else None,
            "properties": [
                flag.name
                for flag in IonTypeProperty
                if flag is not IonTypeProperty.NONE and flag.name is not None and flag in self.properties
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Reconstruct an entry from its :meth:`to_dict` representation."""
        properties = IonTypeProperty.NONE
        for name in data.get("properties", ()):
            properties |= IonTypeProperty[name]
        return cls(
            id=data["id"],
            name=data["name"],
            formula=data.get("formula"),
            monoisotopic_mass=data.get("monoisotopic_mass"),
            average_mass=data.get("average_mass"),
            dict_composition=data.get("composition"),
            properties=properties,
        )
