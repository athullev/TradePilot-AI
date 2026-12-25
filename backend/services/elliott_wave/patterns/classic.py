"""
CLASSIC_PROFILE 1.1.0-proposed: C01-C21 only (spec B1, B7-B13).

No 50%/51.5% wave-4 ceiling, no Modern fallback. C14, C15 and C20 expose
their evidence even when a source conflict prevents acceptance.
"""

from __future__ import annotations

from types import MappingProxyType

from . import predicates as _p
from .template import Template

PROFILE = "CLASSIC_PROFILE"
VERSION = "1.1.0-proposed"

_T = lambda **kw: Template(profile=PROFILE, version=VERSION, **kw)  # noqa: E731

_TEMPLATES = (
    _T(id="C01", name="Impulse", pages="10-11,36-37", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=("ORIGIN2", "NS3", "CLEAR4", "BEYOND5"), family="IMPULSE",
       evidence=("F01", "F02", "F03", "F04", "F05", "K1", "K2", "K3", "K4"),
       context="Waves 1,3,5 and A,C. Strongest third unless fifth extends; different corrections in 2 and 4.",
       ambiguity="Occasional 1/A overlap exceptions are undefined; kept as a disputed branch.",
       synthetic_path=(100, 110, 105, 125, 117, 132), test_notes="4=109 fails CLEAR4; 5=125 fails BEYOND5."),
    _T(id="C02", name="Extension 1", pages="11-12", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=("ORIGIN2", "NS3", "CLEAR4", "BEYOND5", "EXPAND1"),
       family="IMPULSE", evidence=("F01", "F02", "F03", "F04", "F05", "K1", "K2", "K3", "K4"),
       context="Unusually long first leg with visible subdivisions.",
       ambiguity="Five listed on p11 versus nine minimum on p12; length alone is insufficient.",
       synthetic_path=(100, 130, 120, 140, 135, 151), test_notes="Needs a five-leg child in 1; 4=128 fails CLEAR4."),
    _T(id="C03", name="Extension 3", pages="11-12,39", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=("ORIGIN2", "NS3", "CLEAR4", "BEYOND5", "EXPAND3"),
       family="IMPULSE", evidence=("F01", "F02", "F03", "F04", "F05", "K1", "K2", "K3", "K4", "K7"),
       context="Third extends most often.", ambiguity="Can resemble a double zigzag or running flat.",
       synthetic_path=(100, 110, 105, 145, 135, 150), test_notes="Expansion in 3 required."),
    _T(id="C04", name="Extension 5", pages="11-12,29,33", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=("ORIGIN2", "NS3", "CLEAR4", "BEYOND5", "EXPAND5"),
       family="IMPULSE", evidence=("F01", "F02", "F03", "F04", "F05", "K1", "K2", "K3", "K4"),
       context="Fifth subdivides; channel overshoot possible.", ambiguity="No fixed extension multiple.",
       synthetic_path=(100, 110, 106, 122, 116, 150), test_notes="3=115, 4=112 makes 3 uniquely shortest."),
    _T(id="C05", name="Diagonal type 1", pages="12-13", labels=("1", "2", "3", "4", "5"),
       children=("R", "R", "R", "R", "R"), tests=("OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "CONVERGE", "DIAG1POS"),
       family="DIAGONAL", evidence=("F05", "K8"),
       context="Terminal 5 or C, occasionally 1 (disputed in Classic). Convergence explicit. Placement "
               "separates it from a contracting triangle (p12-13).",
       ambiguity="Length comparison set and wedge anchors are conventions.",
       synthetic_path=(100, 120, 106, 123, 110, 121), test_notes="An impulsive third or parallel lines fail."),
    _T(id="C06", name="Diagonal type 2", pages="13-14", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=("OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "ROLE12"),
       family="DIAGONAL", evidence=("F01", "F03", "K8"),
       context="Starts in 1 or A.", ambiguity="Observed in 5 or C but placement limits it to 1/A (disputed).",
       synthetic_path=(100, 120, 106, 123, 110, 121), test_notes="A corrective third fails; parent 5 fails."),
    _T(id="C07", name="Failure / truncated fifth", pages="14-15", labels=("1", "2", "3", "4", "5"),
       children=("I", "R", "I", "R", "I"), tests=("ORIGIN2", "NS3", "CLEAR4", "NOTBEYOND5", "ROLE5C"),
       family="FAILURE", evidence=("F01", "F02", "F03", "F04", "F05", "K1", "K2", "K3", "K4"),
       context="Only 5 or C.", ambiguity="Prose permits slight excess; rule list requires none.",
       synthetic_path=(100, 110, 105, 125, 117, 123), test_notes="Parent C passes, parent 1 fails, 5=126 fails."),
    _T(id="C08", name="Zigzag", pages="15-16", labels=("A", "B", "C"), children=("I", "R", "I"),
       tests=("BMAX", "CBEYOND"), family="ZIGZAG", evidence=("FA", "FAz", "FB", "FC", "K1"),
       context="Sharp correction.", ambiguity="Do not ban Y/Z roles.",
       synthetic_path=(100, 120, 110, 130), test_notes="B=107 fails cap; C=120 fails continuation."),
    _T(id="C09", name="Double zigzag", pages="9-10,16-17,31", labels=("W", "X", "Y"), children=("ZZ", "X", "ZZ"),
       tests=("LINK",), family="COMBINATION", evidence=("FA", "FB", "FC", "FX", "FDZ", "K7"),
       context="Two zigzags plus a corrective connector.", ambiguity="Connector may itself be complex.",
       synthetic_path=(100, 120, 112, 135), test_notes="W and Y must both pass C08."),
    _T(id="C10", name="Triple zigzag", pages="9-10,16-17", labels=("W", "X1", "Y", "X2", "Z"),
       children=("ZZ", "X", "ZZ", "X", "ZZ"), tests=("LINK",), family="COMBINATION",
       evidence=("FA", "FB", "FC", "FX"), context="Three zigzags.", ambiguity="Rare.",
       synthetic_path=(100, 120, 112, 135, 125, 150), test_notes="Unobserved X2 is pending."),
    _T(id="C11", name="Flat", pages="17-18", labels=("A", "B", "C"), children=("R", "R", "I"), tests=("BMIN",),
       family="FLAT", evidence=("FA", "FB", "FBf", "FC"), context="Sideways; B near full retracement.",
       ambiguity="C overshoot of A end is soft (warning only).",
       synthetic_path=(100, 120, 100, 120), test_notes="B=109 fails depth; impulsive A fails."),
    _T(id="C12", name="Expanded / irregular flat", pages="18-19,37", labels=("A", "B", "C"),
       children=("R", "R", "I"), tests=("BORIGIN",), family="EXPANDED_FLAT", evidence=("FA", "FB", "FBx", "FC"),
       context="B passes the previous impulse end.", ambiguity="p19 says five but prints 3-3-5.",
       synthetic_path=(100, 120, 92, 125), test_notes="B=100 fails strict excess."),
    _T(id="C13", name="Contracting triangle", pages="19-20,30,33-34", labels=("A", "B", "C", "D", "E"),
       children=("R", "R", "R", "R", "R"), tests=("TRI", "OVER14", "HOLD2", "NS3", "LONG1", "SHORT5", "ELEC"),
       family="TRIANGLE_CONTRACTING", evidence=("FCt", "FD", "FE", "K5", "K6"),
       context="A longest and E shortest. Only B, X, 4.", ambiguity="Terminal combination placement disputed.",
       synthetic_path=(100, 120, 104, 116, 107, 113), test_notes="Parent B passes, parent 2 fails; E=121 fails."),
    _T(id="C14", name="Expanding triangle", pages="19-20", labels=("A", "B", "C", "D", "E"),
       children=("R", "R", "R", "R", "R"), tests=("TRI", "OVER14", "HOLD2", "NS3", "SHORT1", "LONG5"),
       family="TRIANGLE_EXPANDING", evidence=("K5", "K6"), context="A shortest and E longest.",
       ambiguity="The expanding drawing conflicts with HOLD2; drawing-only match is DISPUTED.",
       synthetic_path=(100, 108, 98, 112, 96, 115), test_notes="Drawing case disputed; D=99 text-compatible."),
    _T(id="C15", name="Running triangle", pages="19-20", labels=("A", "B", "C", "D", "E"),
       children=("R", "R", "R", "R", "R"), tests=("TRI", "OVER14", "HOLD2", "NS3", "BORIGIN"),
       family="TRIANGLE_RUNNING", evidence=("K5", "K6"), context="B passes the origin of A (modifier).",
       ambiguity="B>A conflicts with A longest for contraction; base kept conditional.",
       synthetic_path=(100, 120, 96, 114, 101, 110), test_notes="B=100 fails; cannot validate C13."),
    _T(id="C16", name="Combination WXY", pages="20-21,23", labels=("W", "X", "Y"), children=("R", "X", "R"),
       tests=("LINK",), family="COMBINATION", evidence=("FX",), context="Two corrections and a corrective X.",
       ambiguity="Prose and diagram orders differ; not spliced.",
       synthetic_path=(100, 120, 108, 126), test_notes="Impulsive X fails."),
    _T(id="C17", name="Combination WXYXZ", pages="9,17,20-21,23", labels=("W", "X1", "Y", "X2", "Z"),
       children=("R", "X", "R", "X", "R"), tests=("LINK",), family="COMBINATION", evidence=("FX",),
       context="Three corrections with two connectors.", ambiguity="No extra connector inferred.",
       synthetic_path=(100, 120, 108, 126, 116, 134), test_notes="Remove X2 to fail."),
    _T(id="C18", name="Double three", pages="21,23", labels=("W", "X", "Y"), children=("FL", "X", "FL"),
       tests=("LINK",), family="COMBINATION", evidence=("FB", "FC", "FX"), context="Two flats and an X.",
       ambiguity="Regular flats only for this named form.",
       synthetic_path=(100, 120, 108, 126), test_notes="Change W to a zigzag to reject only this subtype."),
    _T(id="C19", name="Triple three", pages="21,23", labels=("W", "X1", "Y", "X2", "Z"),
       children=("FL", "X", "FL", "X", "FL"), tests=("LINK",), family="COMBINATION", evidence=("FB", "FC", "FX"),
       context="Three flats and two connectors.", ambiguity="Repetition weakens alternation only.",
       synthetic_path=(100, 120, 108, 126, 116, 134), test_notes="Impulsive X2 fails the whole."),
    _T(id="C20", name="Running flat (Classic)", pages="22-23", labels=("A", "B", "C"), children=("R", "R3", "I5"),
       tests=("ELON", "CMAX", "C60A", "SHORTC"), family="RUNNING_FLAT", evidence=("FB", "FC"),
       context="Elongated B in three, very short C in five.",
       ambiguity="'Very short' has no threshold; remains DISPUTED.",
       synthetic_path=(100, 120, 80, 93), test_notes="C=92 fails 60%; C=121 fails B cap."),
    _T(id="C21", name="X connector", pages="16-17,21,23,34", labels=("X",), children=("R",), tests=("BRIDGE",),
       family="CONNECTOR", evidence=("FX",), context="One connector between corrections.",
       ambiguity="No standalone speculative X.", synthetic_path=(120, 110), top_level=False,
       test_notes="Valid between W and Y; lone X fails."),
)

REGISTRY = MappingProxyType({t.id: t for t in _TEMPLATES})
PREDICATES = MappingProxyType({gate: _p.ALL_PREDICATES[gate]
                               for t in _TEMPLATES for gate in t.tests})

# Leaf witnesses (depth-1 child proof) are drawn from this profile only.
WITNESS = MappingProxyType({
    "I": ("C01", "C05", "C06", "C07"),     # motive five geometry (outer H gates)
    "R3": ("C08", "C11", "C12", "C20"),    # corrective three geometry
    "R5": ("C13", "C14", "C15"),           # corrective triangle geometry
    "ZZ": ("C08",),
    "FL": ("C11",),
    "COMBO3": "C08|C11|C12",              # W and Y of a compressed WXY
})
