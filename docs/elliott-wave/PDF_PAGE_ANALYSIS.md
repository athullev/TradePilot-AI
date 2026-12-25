# PDF Page Analysis: Visual and Text Review

| Item | Value |
|---|---|
| Audit | Final source-accuracy audit before remediation, 2026-12-25 |
| Commit | `fba6a104eeb4f17f8955c3a216fa81f7443c3bf2` (branch `feature/elliott-wave-intelligence`) |
| Mode | Read-only. No implementation file was changed. |

## 0. Method and tooling

No rasteriser was installed: no `pdftoppm`, `pdftocairo`, `mutool`, Ghostscript, ImageMagick, PyMuPDF, pypdfium2 or Pillow. Only `pdftotext` was available. To close the gap without touching the project or its venv:

1. Created an **isolated virtual environment in the session scratchpad** (`…\scratchpad\pdfvenv`, built from the system Python 3.12).
2. Installed **PyMuPDF 2.3 (MuPDF 1.28.7)** there. No tracked project file, lockfile or project venv was changed.
3. Rendered every page to PNG:
   - Theory PDF: 100 dpi single pages. Text-only pages (2, 3, 4, 8, 9, 32–38, 46, 47) as two-up sheets at 75 dpi.
   - Specification: two-up sheets at 78 dpi.
4. **Inspected every rendered image visually**, page by page. `pdftotext` was used alongside for exact quotations.
5. Used PyMuPDF's page inventory (embedded images, vector drawing count) to locate the figures. The theory PDF draws its figures as vector art on pp. 5–7, 10–31, 39–45. The specification has no embedded images; its only graphic is the synthetic cover chart on p. 1.

| PDF | SHA-256 | Pages | Visually inspected |
|---|---|---|---|
| `Elliot Wave Theory.pdf` | `50d1af48…5531b92` | 47 | **All 47** |
| `TradePilot_Elliott_Wave_Specification.pdf` | `8edfd83b…db8203` | 66 | **All 66** |

**Legibility limits.** Tiny axis and tick labels on the historical bar charts (pp. 7, 40–45) are only partly legible at the render resolution. The wave labels on those charts were readable: (3), (4), (5), (a), (b), (c), (y), (z), E, (W), (Y), Z. They are X-class illustrations, and no rule is derived from them. These residual items are marked UNRESOLVED-LEGIBILITY. No figure that carries a rule was illegible.

**Page numbering.** The theory PDF's back index points about one page early (index "Impulse … 9", actual page 10). This report uses **physical PDF page numbers**, as the source matrix and specification do (spec A1).

---

## 1. Elliott Wave Theory PDF: page-by-page

The "Matrix" column gives source-matrix IDs. The "Rule / gate" column gives rulebook gates, templates or measurements. The "Impl." column gives the implementation location; `pat/` = `backend/services/elliott_wave/patterns/`.

**Verdict values:**

| Verdict | Meaning |
|---|---|
| AGREES | The implementation matches the figure or text |
| CONFLICT | The implementation contradicts it |
| N/A | No implementation obligation |
| UNRESOLVED | The figure or text is ambiguous |

| Page | Content (visual + text) | Figure details: labels, relationships | Matrix | Rule / gate | Impl. | Verdict |
|---|---|---|---|---|---|---|
| 1 | Cover: "ELWAVE … Elliott Wave Theory"; logo chart; distributor banner | Decorative zig-zag, not a wave count | A01 | n/a | manifest digest | N/A |
| 2 | Contents, part 1 | none | A01 | n/a | n/a | N/A |
| 3 | Contents, part 2 (Fibonacci, Trading) | none | A01 | n/a | n/a | N/A |
| 4 | Introduction: fractal nature, Dow theory, Frost and Prechter | none | A02 | n/a | depth-1 child proof | N/A |
| 5 | Basic theory: "five distinct price movements, three in the direction of the trend (I, III, V) and two against (II and IV)" | **Fig. 5-1:** bullish 0-1-2-3-4-5 with a dashed context arrow; thin channel lines 0-2 base and 1-3 upper. Waves 1, 3, 5 up; 2, 4 down. | A03 | C01 grammar | `pat/classic.py` C01 | AGREES |
| 6 | Sub-wave structure; ABC correction | **Fig. 6-1:** impulse with internal fives in 1, 3, 5 and threes in 2, 4. **Fig. 6-2:** ABC down, A and C each five sub-waves, B three; channel drawn. Text: "waves A and C … are impulsive and composed of five waves". | A03 | C08 children [I R I] | C08 | AGREES |
| 7 | Trend vs correction illustration on a historical bar chart | Arcs mark trends; ovals mark overlapping corrections; "larger trends consist of smaller trends" | A02, A04 | overlap evidence only | OVER14/CLEAR4 | AGREES (illustration); axis text UNRESOLVED-LEGIBILITY |
| 8 | Nine-degree table (Grand Supercycle … Sub minuette) with glyph styles | Table glyphs: circled I/A, (I)/(A), I/II, circled 1/A, (1)/(a), 1/A, i/a, underlined 1/a, i./a. | A05 | none | **not modelled** | CONFLICT (NOT IMPLEMENTED, DEF-13) |
| 9 | Classic vs Modern rule sets. "pattern … *in which wave* explains in which wave … the patterns **normally** occur". Classic = "very strict interpretation". | none | A06, A07 | profiles | `counting.profile_specs` | AGREES, but see Modern-scope conflict SC-05 |
| 10 | **Impulse.** Rules: "Wave 2 cannot be longer in price than wave 1, and it must not go beyond the origin of wave 1." "Wave 3 is never the shortest when compared to waves 1 and 5." "**Wave 4 cannot overlap wave 1, except in diagonal triangles and sometimes in wave 1 or A waves, but never in a third wave.** In most cases there should not be an overlap between wave 1 and A." "As a guideline the third wave shows the greatest momentum…" "Wave 5 must exceed the end of wave 3." "As a guideline … alternation…" | **Fig. 10-1:** bull 1-2-3-4-5 labelled "1, 3, 5, A or C"; bear mirror preceded by "2, 4, X or B"; channels 0-2 / 1-3. Wave 4 stays above the top of 1. | C01, A04 | ORIGIN2, NS3, CLEAR4, BEYOND5 | `pat/predicates.py` | AGREES on gates. Exception scope: see p. 12 (DEF-03) and DEF-04. |
| 11 | Impulse placement: "Impulse patterns occur in waves 1, 3, 5 and in waves A and C". Internal 5-3-5-3-5. **Extension** begins. | **Fig. 11-1:** Extension 3: outer 1-2-3-4-5 with nested (1)(2)(3)(4)(5) and 1-2-3-4-5 inside wave 3; labelled "1, 3, 5, A or C" / "2, 4, X or B" | C01, C02–C04 | EXPAND*, leaves 9/13/17 | `pat/leaf.py::_compress_extension` | AGREES for k=1; k≥2 not resolvable (DEF-12) |
| 12 | Extension rules: "Wave 2 cannot be longer … Wave 3 is never the shortest … **Wave 4 cannot overlap wave 1.** Wave 5 exceeds the end of wave 3." Placement: "1, 3, 5, and in A and C". Internal "As a minimum … 9 waves, though 13 or 17 could occur". **Diagonal type 1** begins: "Diagonals are sort of impulsive patterns, which normally occur in terminal waves like a fifth or a C wave. **Don't confuse them with corrective triangles.**" | **Fig. 12-1 (Diagonal 1):** wedge 1-2-3-4-5, 4 overlaps 1, converging lines 1-3 / 2-4; labelled "5 or C", preceded by "4 or B" | C02–C05, K8 | CLEAR4 (no exception), CONVERGE | CLEAR4 | **CONFLICT:** CLEAR4 attaches the 1/A exception in C02–C04 (DEF-03) |
| 13 | Diagonal 1 rules: "composed of 5 waves. Waves 4 and 1 do overlap. Wave 4 can't go beyond the origin of wave 3. Wave 3) cannot be the shortest wave. Internally all waves … corrective. Wave 1 is the longest wave and wave 5 the shortest. The channel lines of Diagonals must converge." **In which wave: "Diagonal triangles type 1 occur in waves 5, C and sometimes in wave 1."** Internal 3-3-3-3-3. **Diagonal type 2** begins: "normally occurs in the first or A wave … **Experience shows it can also occur in a wave 5 or C, though the Elliott Wave Principle does not allow this.** Don't confuse this with corrective triangles." | **Fig. 13-1 (Diagonal 2):** wedge with 5-wave 1, 3, 5; labelled "1 or A", preceded by "5 or C" | C05, C06 | OVER14, HOLD2, NS3, LONG1, SHORT5, CONVERGE; ROLE12 | C05 template; **witness sets** | **CONFLICT:** C05 has no placement mask and witnesses role-3 children and triangles (DEF-01, DEF-21). ROLE12 lacks the disputed 5/C variant (DEF-22). |
| 14 | Diagonal 2 rules (as Diagonal 1, but "waves 1, 3 and 5 have an impulsive wave structure"; no convergence rule). **In which wave: "waves 1 and A".** Internal 5-3-5-3-5. **Failure** begins: "a failure is an impulsive pattern in which the fifth wave does not exceed the third … Fifth waves which travel only slightly beyond the top of wave 3 can also be classified as a kind of failure." | **Fig. 14-1 (Failure):** 5 below the dotted 3-level; labelled **"1, 5, A? or C"**, preceded by "2, 4, X or B" | C06, C07 | ROLE12; NOTBEYOND5 | C06/C07 | AGREES (C06 children I,R,I,R,I). Failure figure vs text: UNRESOLVED (SC-07). Near-miss not tracked (DEF-24). |
| 15 | Failure rules incl. "Wave 4 cannot overlap wave 1, except for diagonal triangles and sometimes in waves 1 or A, but never in a third wave." "Wave 5 fails to go beyond the end of wave 3." **In which wave: "A failure can only occur in a fifth wave or a C wave, but normally not in the fifth wave of wave 3."** **Zigzag** begins. | **Fig. 15-1 (Zigzag):** A(5)-B(3)-C(5) with channel; labelled "2, 4, X or B / a, x or triangle", preceded by "1, 3, 5 or A" | C07, C08 | ROLE5C; C08 | ROLE5C | AGREES ("only" is mandatory; "normally not … wave 3" is a guideline and is not gated) |
| 16 | Zigzag rules: "composed of 3 waves. Waves A and C are impulses, wave B is corrective. **The B wave retraces no more then 61.8% of A. The C wave must go beyond the end of A.** The C wave normally is at least equal to A." Placement "Most of the time … A, X or 2 … B … sometimes 4". "zigzag can only be the first part of a corrective structure". | **Fig. 16-1 (Double zigzag):** a-b-c (W), X, a-b-c (Y) in a parallel channel; labelled "2, 4? or B", "a, x, triangle a, c or e" | C08, C09 | BMAX, CBEYOND, LINK | C08/C09 | AGREES ("normally at least equal" is not gated: correct). "Only first part" conflicts with double zigzag: UNRESOLVED (SC-12). Spec: do not ban Y/Z. |
| 17 | WXY labelling rationale. **Flat:** "Wave C is an impulse, wave A and B are corrective. **Wave B retraces more then 61.8% of A.** … Wave C shouldn't go beyond the end of A. Normally wave C is at least equal to A." | **Fig. 17-1 (Flat):** sideways A-B-C with dotted A/B levels; labelled "1, 3 or A / a, x or leg triangle in 5-x-b" | C11 | BMIN | C11 | AGREES. "Shouldn't" is treated as a guideline (not gated): UNRESOLVED wording (SC-11). |
| 18 | Flat placement and internals 3-3-5. **Expanded flat:** "Wave B retraces beyond the end of the previous impulse, which is the start of wave A. The C wave normally is much longer then A." Placement 2, 4, B, X. | **Fig. 18-1:** B above the start of A; C below the end of A | C11, C12 | BORIGIN | C12 | AGREES |
| 19 | Expanded flat internal "composed of five waves, which have an internal structure of 3-3-5" (sic). **Contracting triangle.** Rules: "Wave 4 and 1 do overlap. Wave 4 can't go beyond the origin of wave 3. Wave 3 cannot be the shortest. … In a contracting Triangle, wave 1 is the longest wave and wave 5 the shortest. In an expanding Triangle, wave 1 is the shortest and wave 5 the longest. Triangles normally have a wedged shape." | **Fig. 19-1:** A-B-C-D-E converging; labelled **"B, X or E"**, preceded by "3 or A" | C12, C13, C14 | TRI, OVER14, HOLD2, NS3, LONG1/SHORT5, SHORT1/LONG5 | C13/C14 | AGREES on gates. Figure "B, X or E" vs text "B, X and 4": UNRESOLVED (SC-06). The "five waves" typo is noted (SC-13). |
| 20 | **"Triangles occur only in waves B, X and 4. Never in wave 2 or A."** Internal 3-3-3-3-3. Expanding-triangle figure. Ascending/descending → Modern. "Running Triangle: … B wave exceeds the origin of wave A." | **Fig. 20-1 (Expanding):** diverging A-E; labelled "B, X or E" | C13–C15, M06/M07 | TRI, BORIGIN | `_role(("B","X","X1","X2","4"))` | AGREES with the text. Terminal-combination triangle: see p. 21. |
| 21 | **Combination:** "All types of corrective patterns can combine … **A triangle in a Combination should normally occur at the end.** Corrective patterns in a Combination normally show alternation." Placement "mostly in B, X and 4, less common in A and rare in 2". Internal example "5-3-5(Zigzag)-5-3-5(X)-3-3-5(Flat)-3-3-3-3-3(Triangle)". | **Fig. 21-1:** Zigzag (W) – Flat (X) – **Triangle (Y)**; labelled "2, 4, A?, B, X or triangle" | C16, C17, C21 | LINK, BRIDGE; TRI | leaf child proof | **CONFLICT:** a terminal triangle Y is FAILed (TRI has no Y/Z policy, and C05 mis-witnesses it as "I"). DEF-21. |
| 22 | **Running flat (Classic):** "B wave must be composed of three waves. The C wave must be composed of five waves. Wave C must be very short and normally will not reach the price territory of A. **Wave C must not retrace more than 100% of wave B but more than 60% of wave A.**" ELWAVE prefers the extension label. | **Fig. 22-1:** elongated B beyond the origin; short C; labelled "1, 3, 5 or A", "2, 4, X or B" | C20 | ELON, CMAX, C60A, SHORTC | C20 | AGREES. ELON alternative not recorded (DEF-23). |
| 23 | Running flat placement 2/B; internal 3-3-5. **X wave:** "always corrective and can take many forms like a Zigzag, Double Zigzag, Flat, Expanded Flat, combination and a triangle." **Modern:** "wave 1 may also contain a diagonal1, diagonal2 and impulse 2 pattern, in addition to the other trend patterns that a classic interpretation accepts." Impulse 2 begins. | **Fig. 23-1 (Impulse 2):** horizontal line at the top of 1; wave 4 just above it; labelled "1, 3, 5, A or C" | C21, A06, M01 | BRIDGE; Modern `witness_by_role` | `pat/modern.py` | AGREES (BRIDGE corrective). Modern wave-1 additions: see SC-01 and SC-05. |
| 24 | M01: "maximum retracement of 51.5% for wave 4 … witnessed a retracement up to 62%". Rules: "**Wave 4 is allowed to retrace between 51.5% and 62%, without penetrating the region of wave 1.** As a guideline, wave 4 very often is a Zigzag." **"Impulse 2 patterns mostly occur in waves 1, A or C, never in a wave 3!"** **ZigzagFlat** figure begins. | **Fig. 24-1 (ZigzagFlat):** as the zigzag figure | M01, M02 | DEEP4, CLEAR4 (no exception), NOT3 | M01 | AGREES on DEEP4/NOT3. **CONFLICT:** the 1/A exception is attached to M01 (DEF-03). |
| 25 | ZigzagFlat: "exactly the same as a Zigzag, except … B wave is allowed to retrace more than 61.8% of wave A." **Running zigzag:** "Wave C fails to go beyond the end of wave A." Placement "C wave of wave 2, C or E of wave 4, C of B or X". | **Fig. 25-1:** C just short of the dotted A-level; labelled "2, 4, X or B / a, b or x" | M02, M03 | BDEEP, CBEYOND; BMAX, CSHORTA, CNOTBEYOND | M02/M03 | AGREES |
| 26 | **Failed flat:** "exactly the same as a Flat, except … wave C does not reach the end of wave A and therefore is shorter than wave B." **Running flat (modern):** "must retrace more than 60%…" | **Fig. 26-1:** flat with C short of A. **Fig. 26-2:** running flat. | M04, M05 | BMIN, CBEFORE, CSHORTB; ELON, CMAX, CBEFORE, MOD60 | M04/M05 | AGREES. The 60% reference leg is undefined: UNRESOLVED (MOD60 Q). |
| 27 | Running flat (modern) continuation. Ascending/descending triangles "same as common contracting triangles, except … slope up or down". **Channeling:** "Channels are parallel lines … Although the trend lines of a Triangle are not parallel lines, they will also be considered as a channel … channels indicate which waves should be grouped together." | **Fig. 27-1:** impulse 0-5 with channel. **Fig. 27-2:** ABC with nested channels on A, B, C (grouping). | M05–M07, K0 | UP/DOWN; K0 | channeling | AGREES (M06/M07). **K0 not implemented** (DEF-11). |
| 28 | **K1:** "Connect the origin of wave 1 … zero, and the end of wave 2. Then draw a parallel line from the top of wave 1 … absolute minimum target for the 3rd wave … If the 3rd wave can't break through … probably dealing with a C wave … base line from 0 to wave 2 serves as a stop." **K2** text: "connecting the end of wave 1 and wave 3 … parallel line from the end of wave 2 … base line … minimum target for wave 4." | **Fig. 28-1:** 0, "1 or A", "2 or B", "3 or C"; "minimum target" on the upper parallel; "base line should not be broken" | K1, K2 | K1 (0,2)∥1; K2 (1,3)∥2 | `channeling.build_channels` | AGREES: same anchors as the figure |
| 29 | K2 figure; **K3 (Method 1):** "connecting the end of wave 2 and wave 4 … parallel line from the end of wave 3 … wave 5 will fail to reach the upper trend line, except … extension … throw over can occur." | **Fig. 29-1:** 0-1-2-3-4 with "Minimum target for wave 4" on the 2-parallel. **Fig. 29-2:** 2-4 base, parallel through 3, 5 reaching it. | K2, K3 | K3 (2,4)∥3 | build_channels | AGREES. Throw-over is evidence only (no numeric rule): correct. |
| 30 | **K4 (Method 2):** "trend line connecting wave 2 and 4 and draw a parallel line from wave 1(!) … will cut through wave 3." **K5/K6:** "trend line connecting the origin of wave A and the end of wave B to get a target for wave D … connecting wave A and the end of wave C to get a target for wave E. Wave E almost never stops at the trend line precisely." | **Fig. 30-1:** extended 3; 2-4 line, parallel through 1 cutting 3. **Fig. 30-2:** triangle 0, A, B, C, D, E; "Target for wave D" on line 0–B; "Target for wave E" on line A–C | K4, K5, K6 | K4 (2,4)∥1; K5 (0,2); K6 (1,3) | build_channels | AGREES: anchors match the drawings |
| 31 | **K7 (Double zigzag):** "Double Zigzags tend to fit a channel almost perfectly, while in an impulsive wave the third wave clearly breaks out." Fibonacci introduction. | **Fig. 31-1:** A-B-C-X-A-B-C in a parallel channel. Upper line through the origin, B, X, B; lower line through A, C, A, C. | K7, F00 | K7 (E convention: origin–B ∥ through A) | `channeling` K7 branch (not called at runtime) | E convention is consistent with the drawing; **not wired** (DEF-11) |
| 32 | Fibonacci general ratios (2.618, 1.618, 1, 0.618, 0.382, 0.236). **Wave 1:** "tends to stop at the base of the previous correction … 38.2% or 61.8% retracement of the previous correction." **Wave 2:** "retraces at least 38.2% but mostly 61.8% or more … A retracement of more than 76% is highly suspicious, **although it doesn't break any rules yet**." **Wave 3:** "at least equal to wave 1, except for a Triangle … 161% … or even 261%." | none | F00–F03 | F00–F03 | `fibonacci.REGISTER` | AGREES (evidence classes G/Q; >76% is a flag only) |
| 33 | **Wave 4:** "retraces at least 23% … more often 38.2% … very strong markets … only 14%". **Wave 5:** equal to 1, 61.8% of 1, same relationships to 3, 61.8% of net 1+3, 161.8% if extended. **Wave A** (triangle, zigzag), **B** (zigzag 38.2/61.8; flat ≈100%; expanded 138.2%), **C** (≥61.8% of A, else failure; =A or 161.8%; contracting 61.8%), **D** (61.8% of B). | none | F04–F05e, FA, FAz, FB*, FC*, FD | registers | REGISTER | AGREES, except FA/FAz never generated (DEF-06) |
| 34 | **Wave E:** "often travels 61.8% of wave C. **It cannot be longer than wave C!**" **Wave X:** "minimally retraces 38.2% of the previous A-B-C; … 61.8% … common." | none | FE, FX | ELEC (H); FE/FX evidence | ELEC; REGISTER | AGREES. FX missing for WXYXZ (DEF-07). |
| 35 | Trading: General; directives begin. "sometimes it is not totally clear if the internal structure of a wave is a 3 wave or a 5 wave … determine alternatives." | none | A08 | scenarios | trajectory | AGREES |
| 36 | Directives: "**Remember that only waves 1,3,5, A and C can be impulsive waves.** All other waves are corrective." "Wave 2 can never retrace more than 100% nor go beyond the origin of wave 1." "**In wave 3 there is never an overlap between wave 4 and 1, as occurs in fifth waves (and first or A waves).**" | none | A07, A08 | child grammar; CLEAR4 | leaf witness sets | **CONFLICT:** C05 witnesses a role-3 child (overlapping structure inside wave 3) and an "impulse" kind in corrective slots (DEF-01) |
| 37 | Directives: internal structure; "a B wave never can consist of five waves"; alternation; "A corrective pattern mostly minimally carries into the territory of the 4th wave"; equality; momentum; Fibonacci; channels. Scenario steps 2–5. | none | A07, A08 | soft evidence | `counting.rank_candidate` | AGREES (guidelines stay soft). "B never five" vs triangle in B: spec flags it (SC-14). |
| 38 | Trading system; control emotions; trading example theory | none | A09, A10 | research only | signals (analysis only) | AGREES |
| 39 | Trading example | **Fig. 39-1:** "1 or B", "2 or B", "3 or C" (text says 1/A, 2/B). **Fig. 39-2:** impulse with "Stop" at the top of 1. **Fig. 39-3:** A-B-C with "First warning of correction" at the A-level and "Confirmation" at B. | A10 | CLEAR4 watcher; scenario | `template.stage_invalidations` (CLEAR4 at pivot 1, inclusive) | AGREES. Label typo "1 or B" UNRESOLVED (spec records it). |
| 40 | Practice: Dow chart 1989–90 | (3), (4), (5), (a), (b), (c), circled 5; "First signal" at 2500; "Confirmed" | A11 | scenario/causality | engine | AGREES as policy. X illustration, no data. Axis text UNRESOLVED-LEGIBILITY. |
| 41 | Dow chart continuation | (a), (b), (c), (y), (z), 4, 5; ellipse "1,2 or A,B has been set"; "Confirmation" line | A12 | alternatives retained | engine | AGREES as policy; X illustration |
| 42 | Dow chart: non-overlapping five; "a minimal price increase of 25% … target of approximately 4000" | Rising five drawn over the bars | A13, FEX | FEX excluded | REGISTER `reusable=False` | AGREES |
| 43 | Long-term Dow chart with "1.62", "2.62", "2.62" bands. "Simple, but effective trading strategy" (third wave). | Fib labels without anchors | A13, A14, FEX | FEX | REGISTER | AGREES (excluded) |
| 44 | Strategy chart: "Entry level", "Stop", "The 3rd wave … comes next" | Two circled 1-2/A-B setups | A14 | D7 third-leg research setup | `signals.evaluate_third_leg` | Library AGREES; not wired (DEF-08) |
| 45 | 1987 crash chart: (W), E, Z, "Stop", "Entry", "Expected C-wave or wave 3", circled (Y) | Bear mirror of the strategy | A15 | mirrored setup | signals tests | AGREES (library); not wired |
| 46 | Index | none | A16 | n/a | n/a | N/A |
| 47 | Back cover: Prognosis contact/advert | none | A16 | n/a | n/a | N/A |

### 1.1 Figure register (rule-bearing figures only)

| ID | Page | Figure | Placement labels | Structural condition shown | Matrix / rulebook | Implementation agrees? |
|---|---|---|---|---|---|---|
| FIG-T05 | 5 | Basic impulse | 0-5 | 3 up legs, 2 down legs; channel | A03 / C01 | Yes |
| FIG-T06a/b | 6 | Nested impulse; ABC | — | 5-3-5-3-5 and 5-3-5 internals | A03 / C01, C08 | Yes |
| FIG-T10 | 10 | Impulse bull/bear | 1, 3, 5, A or C (after 2, 4, X or B) | 4 above the top of 1; 5 beyond 3 | C01 / ORIGIN2, NS3, CLEAR4, BEYOND5 | Yes |
| FIG-T11 | 11 | Extension in 3 | 1, 3, 5, A or C | Nested five inside 3 | C03 / EXPAND3 | Yes (k=1) |
| FIG-T12 | 12 | Diagonal type 1 | **5 or C** (after 4 or B) | Overlap 4/1; converging 1-3/2-4 | C05 / OVER14, CONVERGE | Gates yes. **Placement not enforced** (DEF-01). |
| FIG-T13 | 13 | Diagonal type 2 | **1 or A** (after 5 or C) | Overlap; 5-wave 1, 3, 5 | C06 / ROLE12 | Yes; disputed 5/C variant missing (DEF-22) |
| FIG-T14 | 14 | Failure | **1, 5, A? or C** | 5 below the 3-level | C07 / NOTBEYOND5, ROLE5C | Text "only 5 or C" followed; figure conflict UNRESOLVED (SC-07) |
| FIG-T15 | 15 | Zigzag | 2, 4, X or B / a, x or triangle | 5-3-5, C beyond A | C08 / BMAX, CBEYOND | Yes |
| FIG-T16 | 16 | Double zigzag | 2, 4? or B | W-X-Y channel | C09 / LINK; K7 | LINK yes; K7 not wired |
| FIG-T17 | 17 | Flat | 2, 4 or B | B≈A start; C≈A end | C11 / BMIN | Yes |
| FIG-T18 | 18 | Expanded flat | 2, 4 or B | B beyond the origin; C beyond A | C12 / BORIGIN | Yes |
| FIG-T19 | 19 | Contracting triangle | **B, X or E** | Converging; A longest | C13 / TRI, LONG1, SHORT5 | Follows text "B, X, 4"; figure "E" UNRESOLVED (SC-06) |
| FIG-T20 | 20 | Expanding triangle | B, X or E | Diverging; E longest | C14 / SHORT1, LONG5 | Yes; C14 drawing dispute handled (`validator._c14_drawing`) |
| FIG-T21 | 21 | Combination Zigzag-Flat-Triangle | 2, 4, A?, B, X or triangle | **Triangle as terminal Y** | C16 / LINK, TRI | **No.** A terminal triangle Y is FAILed (DEF-21) |
| FIG-T22 | 22 | Running flat | 2, 4, X or B | Elongated B; very short C | C20 / ELON, CMAX, C60A | Yes |
| FIG-T23 | 23 | Impulse 2 | 1, 3, 5, A or C | 4 deep, not into 1 | M01 / DEEP4, CLEAR4 | Gates yes; exception wrongly attached (DEF-03) |
| FIG-T24/25 | 24–25 | ZigzagFlat; running zigzag | 2, 4, X or B | B deep; C short of A | M02, M03 | Yes |
| FIG-T26 | 26 | Failed flat; running flat (modern) | 2, 4 or B; 2, 4, X or B | C short of A | M04, M05 | Yes |
| FIG-T27 | 27 | Channel grouping | — | Nested channels select grouping | K0 | Not implemented (DEF-11) |
| FIG-T28 | 28 | K1 | 0, 1 or A, 2 or B, 3 or C | line(0,2) ∥ through 1 | K1 | Yes |
| FIG-T29a/b | 29 | K2; K3 | 0-4; 2-4 | line(1,3) ∥ 2; line(2,4) ∥ 3 | K2, K3 | Yes |
| FIG-T30a/b | 30 | K4; K5/K6 | extended 3; 0, A-E | line(2,4) ∥ 1; line(0,B); line(A,C) | K4–K6 | Yes |
| FIG-T31 | 31 | Double-zigzag channel | A-B-C-X-A-B-C | Envelope containment | K7 | Anchors consistent (E); not wired |
| FIG-T39 | 39 | Trade example | 1 or B / 2 or B / 3 or C | Stop at the top of 1; confirmation at B | A10 | Yes (watcher); label typo UNRESOLVED |

No price values or ratios were inferred from any drawing. All numeric conditions above come from printed text.

---

## 2. Specification PDF: page-by-page

The specification has **no raster figures**. Its only chart is the **p1 synthetic cover chart** (0-1-2-3-4 with K3-style channel lines and a dotted "5?"), labelled "SYNTHETIC EXAMPLE / CHANNEL ANCHORS IN D5". It agrees with the D5 worked check: line(2,4) ∥ through 3. Every other page is text, tables and callout boxes, all inspected visually. "Agrees" means the written requirement matches the rulebook and the code; deviations are referenced.

| Page | Section | Requirements checked | Diagram vs text | Rulebook representation | Implementation status |
|---|---|---|---|---|---|
| 1 | Cover | Synthetic K3 chart | Consistent with D5 | K3 | AGREES |
| 2 | How to use | Sections A–H | — | — | n/a |
| 3 | A1 Source coverage | 47 physical pages; evidence classes H/G/Q/X/E/P; figure orientation | — | classes | AGREES |
| 4 | A2 Degree and notation | Store degree IDs with ordinal and display style; do not deduce calendar interval | — | none | **Not implemented** (DEF-13) |
| 5 | A3 Disputed readings | 1/A exception "has no test for when to use it"; Type 1 "focus on 5/C while text also permits some first waves"; Type 2 terminal cases inconsistent; truncation figure "1 and A" vs rule "only 5/C"; triangle drawings "B, X or E" vs p20 "B, X, 4"; p21 figure vs printed sequence | Records figure–text conflicts matching this audit (SC-06, SC-07) | ambiguities in matrix | Conflicts preserved, except triangle-Y policy (DEF-21) |
| 6 | A4 Measurements and scenarios | K constructions; F classes; "B cannot be a five clashes with a triangle in B" | — | F/K register | AGREES |
| 7 | A5 Trade sequence | Illustrations only; "1 or B" discrepancy preserved | — | A10–A15 | AGREES |
| 8 | B1 Profiles | Classic C01–C21, "Preserve the p10 exceptions as separate unresolved branches". Modern: "Explicitly include diagonal 1 and 2 as wave-1 child options per p23. Retain M01 there too." "Reference-only bases cannot be promoted…" | — | profiles | Isolation AGREES. **p10 branch unreachable** (DEF-04). Diagonal placement (DEF-01). |
| 9 | B2 Evaluate catalog | Child kinds; disputed handling: "If a known conflict is the sole obstacle, preserve the strict failure and an unranked disputed interpretation." | — | evaluation | Validator AGREES at top level; child-level disputed branch dropped (DEF-04) |
| 10 | B3 Boundary and conflict | k=1,2,3 → 9/13/17 leaves; prominence 1.20 E; **"A terminal Y/Z triangle may be shown as the p21 interpretation while strict direct placement remains disputed"**; C20/M05 C-path records | — | not in TRI | **DEF-21** (TRI hard-fails Y/Z); k≥2 unsupported (DEF-12) |
| 11 | B4 Impulse/path predicates | ORIGIN2 … SHORT1 incl. **CLEAR4: "For an ordinary impulse or failure in role 1/A with penetration, record possible exception as disputed. No exception within a third, in extensions or M01."** | — | gates | CLEAR4 scope **DEF-03** |
| 12 | B5 Shape predicates | LONG5 … CMAX incl. **ROLE12 "Observed terminal variant disputed."** **ELON "Record alternative if B does not exceed origin."** TRI "Never 2 or A. Compound terminal placement conflicts with literal list." | — | gates | **DEF-22** (ROLE12), **DEF-23** (ELON) |
| 13 | B6 Correction predicates | C60A … DOWN incl. MOD60 "No automatic selection", UP/DOWN raw slope | — | gates | AGREES (DEF-05 rejected: see p22 test vector) |
| 14 | B7 C01–C03 | Tests: C01 "4=109 fails CLEAR4 in parent 3"; C02 "At 4=128 fail CLEAR4" | — | templates | AGREES |
| 15 | B8 C04–C06 | C05 **"Terminal 5 or C, occasionally 1 … Compare type 2 by child grammar and triangle by role."** C06 **"Keep terminal observation disputed."** | — | **C05 has no role gate** | **SC-01** (rulebook omits the C05 placement mask), DEF-01, DEF-22 |
| 16 | B9 C07–C09 | C07 "Only 5 or C … Track a near miss separately". C08 "Do not ban Y/Z". | — | templates | Near miss **DEF-24** |
| 17 | B10 C10–C12 | Tests listed | — | templates | AGREES |
| 18 | B11 C13–C15 | C13 "Interior role at the end of a combination needs separate review" | — | templates | DEF-21 |
| 19 | B12 C16–C18 | C16 "Diagram needs the triangle-role policy" | — | templates | DEF-21 |
| 20 | B13 C19–C21 | C20 "Remain disputed on unresolved conditions" | — | templates | AGREES |
| 21 | B14 M01–M03 | M01 "Never 3. Page 23 figure also shows 5." | — | templates | AGREES |
| 22 | B15 M04–M05 | M05 test: **"17/20 passes A, 17/35 fails B. Disputed. At C=108 both ratios pass."** | — | MOD60 | AGREES (supports rejecting DEF-05) |
| 23 | B16 M06–M07 | Midline slope E classifier | — | UP/DOWN | AGREES |
| 24 | B17 Child proof | Depth-1 minimum; "An observed five witnesses I only if an eligible motive geometry survives"; **Role binding: "Wave 3 overlap restrictions apply inside the evaluated third-wave structure. Ordinary fifth and A illustrations cannot waive an explicit prohibition."**; "A standalone high-level count with an unknown compulsory role stays conditional" | — | leaf contract | **DEF-01** (diagonal inside wave 3). Top-level conditional AGREES. |
| 25 | C1 Service boundary | Modules; no execution method | — | — | AGREES |
| 26 | C2 Records | UTC, provenance, knowledge_time | — | — | AGREES (prior audit) |
| 27 | C3 Swing detection | FRACTAL/REVERSAL/HYBRID; append-only | — | — | AGREES (tms tests) |
| 28 | C4 Bounded search | 300 pivots; SEARCH_LIMITED; keep both 1/A and 2/B readings | — | — | AGREES |
| 29 | C5 Lifecycle | **"Run a watcher for every condition enforceable before the next pivot."** | — | — | C07 watcher gap **DEF-09** |
| 30 | C6 Timeframes | as-of joins; links ALIGNED…NOT_AVAILABLE | — | — | AGREES |
| 31 | C7 Storage | Additive, isolated | — | — | AGREES |
| 32 | C8 API and UI | Versioned API; no order button | — | — | AGREES |
| 33 | C9 Budgets | 500 ms per close update; 2 s per 36-stream batch (targets) | — | — | DEF-17 (engineering) |
| 34 | C10 Snapshot contract | Status semantics | — | — | AGREES |
| 35 | D1 Coordinates | s, q, L, closed ranges, ticks; ATR n=14 E | — | — | AGREES (oracles) |
| 36 | D2 Thresholds | Worked example: threshold 3.00 | — | — | AGREES (`tms::test_d2_worked_example_threshold`) |
| 37 | D3 Projections | Kernel; 142.36, fit 0.75 | — | measurements | AGREES |
| 38 | D4 Channels and breaks | Two closes, epsilon | — | — | Library AGREES; not wired (DEF-08) |
| 39 | D5 Channel selection | **K7: "line through the first zigzag's origin and B … parallel through A"**; **K8 eps_slope "Trial eps_slope=h/(t5-t1)"**; K1–K6 arithmetic | — | K7/K8 | eps AGREES (DEF-10 rejected); K7 not wired |
| 40 | D6 Ranking | Weights; example 72; dominance | — | — | AGREES |
| 41 | D7 Research setup | Third-leg; ANALYSIS_ONLY | — | — | Library AGREES; not wired |
| 42 | D8 Sizing | Worked arithmetic 46/26 | — | — | AGREES (`tsb::test_d8_worked_arithmetic`) |
| 43 | D9 F00–F04 | Anchors, classes | — | measurements | AGREES |
| 44 | D10 F05–F05e | Anchors, classes | — | measurements | AGREES |
| 45 | D11 FA–FC | FA/FAz anchors on the prior impulse | — | measurements | FA/FAz not generated (DEF-06) |
| 46 | D12 FCt–FEX | FX "No universal ratio for arbitrary non-ABC predecessors"; FDZ "Apply local zigzag projections, FX where eligible and K7" | — | measurements | FX WXYXZ (DEF-07); FDZ partial |
| 47 | D13 K0–K4 | K1 "Base is a scenario warning or research stop, not a universal count veto" | — | channels | K0 not implemented |
| 48 | D14 K5–K8 | K5 "uses 0-B, not fitted B-D" | — | channels | AGREES |
| 49 | D15 Decision timeline | Synthetic fixture | — | — | AGREES |
| 50 | E1 Python connection | initialize/shutdown ownership | — | — | Port never initialises (prior audit) |
| 51 | E2 Symbol identity | UNMAPPED / AMBIGUOUS_SYMBOL | — | — | DEF-16 |
| 52 | E3 Time semantics | **"If not supplied, record unknown. Never fabricate server time by subtracting the host clock."** | — | — | Labelling AGREES; freshness DEF-15 |
| 53 | E4 Batches and reconnect | Coverage; stale freeze; capped retry | — | — | Partly verified (prior audit) |
| 54 | E5 Execution firewall | Never call order_check/order_send/positions_get/orders_get | — | — | AGREES (`ti::test_port_blocks_forbidden_and_unknown_calls`) |
| 55 | E6 Reference directory | R01–R25 | — | — | n/a |
| 56 | F1 Fixtures | F-T01/02/03 incl. "C05 and C06 must swap outcomes when child types swap" | — | — | AGREES (`tc::test_c05_positive_and_child_swap_with_c06`) |
| 57 | F2 Causality tests | F-T04/05/06 | — | — | AGREES |
| 58 | F3 Adapter tests | F-T07–T10 | — | — | Partly (real lane not run) |
| 59 | F4 Replay fills | Stop-first ambiguity | — | — | AGREES |
| 60 | F5 Walk-forward | Calibration needs held-out tests | — | — | Not performed (DEF-18) |
| 61 | G1 M0–M2 | Review gates | — | — | n/a |
| 62 | G2 M3–M5 | "Do not stub C14, C15 or C20" | — | — | AGREES |
| 63 | G3 M6–M8 | "Accidentally treating reference-only bases as independent Modern permissions" (risk) | — | — | Related to DEF-01 (MB_DIAGONAL_1 placement) |
| 64 | G4 M9–M11 | — | — | — | n/a |
| 65 | G5 M12–M13 | — | — | — | n/a |
| 66 | G6 Completion audit | "Confirm the strict profile scope, especially which Modern base patterns may be promoted … triangle placement conflict … short-C ambiguity, the 60% reference" | — | — | Listed as unresolved decisions (SC-05, SC-06, U-items) |

### 2.1 Spec requirements absent from or weaker in the rulebook

| ID | Spec location | Requirement | Rulebook | Effect |
|---|---|---|---|---|
| SR-1 | B8 (p15), matrix C05 ambiguity | C05 "Terminal 5 or C, occasionally 1 … compare … triangle by role" | **C05 has no role gate** | Root cause of DEF-01 and DEF-21 |
| SR-2 | B3 (p10), B11 (p18), B12 (p19) | Terminal Y/Z triangle → disputed | TRI literal [B, X, 4] only | DEF-21 |
| SR-3 | B5 (p12), B8 (p15) | ROLE12 terminal observation disputed | Text note only | DEF-22 |
| SR-4 | B5 (p12) | ELON record alternative | Text note only | DEF-23 |
| SR-5 | B9 (p16) | C07 near-miss tracked separately | none | DEF-24 |
| SR-6 | B17 (p24) | Wave-3 overlap restrictions inside the evaluated third-wave structure | Not encoded as a role mask on diagonal witnesses | DEF-01 |

No engineering assumption was found to have become an Elliott Wave **rejection rule** without a label. Every E/P item is tagged as such: thresholds, budget, weights, dominance, eps_slope, DEEP4 denominator, BDEEP split, ELON, prominence 1.20. The two P-class splits are labelled as conventions in the rulebook and spec:
- BDEEP's 61.8% subtype boundary
- DEEP4's 51.5–62% "of wave 3" denominator
