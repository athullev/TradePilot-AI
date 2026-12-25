"""
MODERN_PROFILE 1.1.0-proposed (spec B1, B14-B16).

M01-M07 are the named discoveries. A separate Modern-local base grammar
copies only the predicate semantics it needs (impulse, zigzag, flat,
running flat, contracting triangle, diagonal 1 and 2 as wave-1 child
options). Local bases are reference-only: ``top_level=False``, never
promoted to discoveries. Nothing here imports the Classic registry.
"""

from __future__ import annotations

from types import MappingProxyType

from . import predicates as _p
from .template import Template

PROFILE = "MODERN_PROFILE"
VERSION = "1.1.0-proposed"

_T = lambda **kw: Template(profile=PROFILE, version=VERSION, **kw)  # noqa: E731

_IMPULSE_TESTS = ("ORIGIN2", "NS3", "CLEAR4", "BEYOND5")

_NAMED = (
    _T(id="M01", name="Impulse 2", pages="23-24", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=_IMPULSE_TESTS + ("DEEP4", "NOT3"), family="IMPULSE",
       evidence=("F01", "F02", "F03", "F04", "F05", "K1", "K2", "K3", "K4"),
       context="Modified impulse; fourth often a zigzag. Typical 1, A, C; never 3.",
       ambiguity="51.5% software cap is not a universal Classic rule; denominator is a convention.",
       synthetic_path=(100, 110, 105, 135, 117, 145), test_notes="4=116 fails the 62% ceiling; parent 3 fails."),
    _T(id="M02", name="ZigzagFlat", pages="24-25", labels=("A", "B", "C"), children=("I", "R", "I"),
       tests=("BDEEP", "CBEYOND"), family="ZIGZAG", evidence=("FA", "FB", "FC", "K1"),
       context="Zigzag with B deeper than 61.8% of A.", ambiguity="No replacement upper limit given.",
       synthetic_path=(100, 120, 105, 130), test_notes="B=110 fails split; C=120 fails."),
    _T(id="M03", name="Running zigzag", pages="25", labels=("A", "B", "C"), children=("I", "R", "I"),
       tests=("BMAX", "CSHORTA", "CNOTBEYOND"), family="ZIGZAG", evidence=("FA", "FB", "FC", "K1"),
       context="Failure in C of 2, B, X or C/E of 4.", ambiguity="BMAX inheritance is interpretive.",
       synthetic_path=(100, 120, 110, 117), test_notes="C=120 passes; C=121 fails."),
    _T(id="M04", name="Failed flat", pages="26", labels=("A", "B", "C"), children=("R", "R", "I"),
       tests=("BMIN", "CBEFORE", "CSHORTB"), family="FLAT", evidence=("FA", "FB", "FC"),
       context="Flat whose C stops short of A and is shorter than B.", ambiguity="Overlaps regular flat.",
       synthetic_path=(100, 120, 100, 114), test_notes="C=120 fails; B=111 fails."),
    _T(id="M05", name="Running flat (Modern)", pages="26-27,22", labels=("A", "B", "C"), children=("R", "R3", "I5"),
       tests=("ELON", "CMAX", "CBEFORE", "MOD60"), family="RUNNING_FLAT", evidence=("FB", "FC"),
       context="Elongated B; C fails to reach A end; >60% retracement.",
       ambiguity="Reference leg for 60% is missing: both readings reported.",
       synthetic_path=(100, 120, 85, 102), test_notes="17/20 passes A, 17/35 fails B: disputed."),
    _T(id="M06", name="Ascending triangle", pages="20,27", labels=("A", "B", "C", "D", "E"),
       children=("R", "R", "R", "R", "R"), tests=("TRI", "OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "ELEC", "UP"),
       family="TRIANGLE_CONTRACTING", evidence=("FCt", "FD", "FE", "K5", "K6"),
       context="Contracting template with rising midline.", ambiguity="No boundary/axis named in the source.",
       synthetic_path=(100, 120, 104, 118, 111, 116), test_notes="Midline +1.25; level midline fails."),
    _T(id="M07", name="Descending triangle", pages="20,27", labels=("A", "B", "C", "D", "E"),
       children=("R", "R", "R", "R", "R"), tests=("TRI", "OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "ELEC", "DOWN"),
       family="TRIANGLE_CONTRACTING", evidence=("FCt", "FD", "FE", "K5", "K6"),
       context="Contracting template with falling midline.", ambiguity="No mandatory horizontal boundary.",
       synthetic_path=(100, 80, 96, 82, 89, 84), test_notes="Midline -1.25; positive slope fails."),
)

# Modern-local reference bases (copied semantics; never discoveries).
_LOCAL = (
    _T(id="MB_IMPULSE", name="Modern-local impulse base (C01 semantics)", pages="23-24", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=_IMPULSE_TESTS, family="IMPULSE", top_level=False),
    _T(id="MB_ZIGZAG", name="Modern-local zigzag base (C08 semantics)", pages="24-25", labels=("A", "B", "C"),
       children=("I", "R", "I"), tests=("BMAX", "CBEYOND"), family="ZIGZAG", top_level=False),
    _T(id="MB_FLAT", name="Modern-local flat base (C11 semantics)", pages="26", labels=("A", "B", "C"),
       children=("R", "R", "I"), tests=("BMIN",), family="FLAT", top_level=False),
    _T(id="MB_RUNNING_FLAT", name="Modern-local running flat base (p22 structure)", pages="22,26-27",
       labels=("A", "B", "C"), children=("R", "R3", "I5"), tests=("ELON", "CMAX"), family="RUNNING_FLAT",
       top_level=False),
    _T(id="MB_CONTRACTING_TRIANGLE", name="Modern-local contracting triangle base (C13 semantics)", pages="20,27",
       labels=("A", "B", "C", "D", "E"), children=("R", "R", "R", "R", "R"),
       tests=("TRI", "OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "ELEC"), family="TRIANGLE_CONTRACTING",
       top_level=False),
    _T(id="MB_DIAGONAL_1", name="Modern-local diagonal 1 (wave-1 child option, p23)", pages="12-13,23",
       labels=("1", "2", "3", "4", "5"), children=("R", "R", "R", "R", "R"),
       tests=("OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "CONVERGE", "MDIAG1POS"), family="DIAGONAL",
       top_level=False),
    _T(id="MB_DIAGONAL_2", name="Modern-local diagonal 2 (wave-1 child option, p23)", pages="13-14,23",
       labels=("1", "2", "3", "4", "5"), children=("I", "R", "I", "R", "I"),
       tests=("OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "ROLE12"), family="DIAGONAL", top_level=False),
)

REGISTRY = MappingProxyType({t.id: t for t in _NAMED + _LOCAL})
PREDICATES = MappingProxyType({gate: _p.ALL_PREDICATES[gate]
                               for t in _NAMED + _LOCAL for gate in t.tests})

WITNESS = MappingProxyType({
    "I": ("MB_IMPULSE", "M01", "MB_DIAGONAL_1", "MB_DIAGONAL_2"),
    "R3": ("MB_ZIGZAG", "MB_FLAT", "MB_RUNNING_FLAT", "M02", "M03", "M04", "M05"),
    "R5": ("MB_CONTRACTING_TRIANGLE", "M06", "M07"),
    "ZZ": ("MB_ZIGZAG",),
    "FL": ("MB_FLAT",),
    "COMBO3": "MB_ZIGZAG|MB_FLAT",
})
