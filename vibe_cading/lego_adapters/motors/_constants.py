# SPDX-License-Identifier: Apache-2.0

"""Shared geometry & hardware constants for 540/550 LEGO Control+ XL motor adapters.

Pure-data module importing zero CAD kernels (no ``OCP``, ``build123d``,
``cadquery``, ``trimesh``, ``manifold3d``, or ``vibe_cading.geometry``).

Primary-source hardware dimensions (measured via calipers on an Injora 540
5-slot 14T brushed RC motor; standard 540/550 mounting bolt circle):

* Motor centering crown boss: ``Ø13.0 × 3.7 mm``.
* Mounting fasteners: ``2× M3`` on ``25.0 mm`` PCD (45 deg diagonal
  ``(±8.839, ±8.839) mm``), using ISO 10642 ``M3 × 10`` flat-head screws.
* Motor output shaft: ``Ø3.175 mm`` (``1/8"``), ``13.0 mm`` total protrusion
  above the crown face (``3.2 mm`` round root + ``9.8 mm`` D-cut ``2.75 mm``
  across flat).
"""

from __future__ import annotations

from vibe_cading.lego.constants import (
    BLOCK_PLAY,
    PIN_HOLE_DIAMETER,
    STUD_PITCH,
)

# ── Control+ XL strict housing envelopes (mm) ────────────────────────────────
LAYER_THICK: float = STUD_PITCH                  # 8.0 mm (1 stud per layer)
L2_WIDTH: float = 5 * STUD_PITCH - BLOCK_PLAY    # 39.8 mm (strict 5 studs)
L2_HEIGHT: float = 3 * STUD_PITCH - BLOCK_PLAY   # 23.8 mm (strict 3 studs)
L1_SIZE: float = 3 * STUD_PITCH - BLOCK_PLAY     # 23.8 mm (strict 3 studs)
OUTER_CORNER_RADIUS: float = 1.5                 # Vertical corner fillet on L1 & L2
HOUSING_BED_CHAMFER: float = 0.4                 # B1 elephant's-foot relief on Z=0

# ── 540/550 motor interface (primary-source user measurements) ───────────────
MOTOR_BOSS_DIA: float = 13.0                     # Centering crown OD
MOTOR_BOSS_DEPTH: float = 3.7                    # Crown pilot depth above faceplate
MOTOR_SCREW_PCD: float = 25.0                    # 2x M3 flat-head screws on 45-deg diagonal
MOTOR_SCREW_HEAD_DIA: float = 6.4                # Ø6.40 mm opening for ISO 10642 M3 flat heads
MOTOR_SCREW_RECESS: float = 0.7                  # Recessed 0.70 mm below Z=8.0 seam

# ── Internal coupler clearance cavities & LEGO Technic pin hole specs ────────
L2_CAVITY_DIA: float = 14.0                      # Coupler rear-hub spin cavity in Layer 2
L1_BORE_DIA: float = 8.8                         # Coupler neck bore in Layer 1 (clears M3x2.5 grub + hex6)
SIDE_PIN_DEPTH: float = STUD_PITCH               # 8.0 mm full 2L Technic pin seat from face
FRONT_CB_DIA: float = 6.0                        # Cailliau 6.0 mm counterbore on front pins
FRONT_CB_DEPTH: float = 0.8

# ── Straight drop-in press-fit alignment pins (Layer 1 -> Layer 2) ───────────
# Located at (-8.0, +8.0) and (+8.0, -8.0): eliminates rotational assembly and
# keeps >= 1.46 mm wall to outer edges / side pins and >= 1.87 mm to Ø14 cavity.
JOIN_PIN_XY: float = STUD_PITCH                  # 8.0 mm
JOIN_PIN_DIA: float = PIN_HOLE_DIAMETER          # Ø4.80 mm press-fit pin
JOIN_PIN_LEN: float = 5.0                        # 5.0 mm pin engagement (Z_asm = 3.0..8.0)
JOIN_SOCKET_DEPTH: float = 5.3                   # 5.3 mm blind socket (0.3 mm tip clearance, 2.7 mm floor)
JOIN_PIN_CHAMFER: float = 0.5                    # 45-deg tip lead-in chamfer on pin
JOIN_PIN_ROOT_FLARE: float = 0.35                # 0.35 mm x 45-deg root reinforcement flare
JOIN_SOCKET_CHAMFER: float = 0.4                 # 45-deg entry chamfer on socket mouth

# ── 540/550 D-shaft & captive drivetrain couplers ────────────────────────────
SHAFT_DIA: float = 3.175                         # 1/8" steel motor shaft OD
SHAFT_D_FLAT: float = 2.75                       # Measured thickness across D-flat
SHAFT_ROUND_ROOT: float = 3.2                    # Uncut round root above motor crown
SHAFT_LENGTH_ABOVE_CROWN: float = 13.0           # Total shaft protrusion above crown face

COUPLER_HUB_Z0: float = 3.85                     # 0.15 mm axial clearance above 3.7 mm crown
COUPLER_HUB_H: float = 4.0                       # Z_asm = 3.85..7.85 (0.15 mm below Layer 1)
COUPLER_HUB_DIA: float = 13.0                    # 0.5 mm radial air gap inside Ø14.0 cavity
COUPLER_NECK_DIA: float = 7.4                    # 0.7 mm radial air gap inside Ø8.8 Layer 1 bore
COUPLER_NECK_ROOT_FILLET: float = 0.6            # Hub-to-neck stress-relief fillet
COUPLER_BARREL_DIA: float = 7.6                  # Female cross-axle barrel OD (clears 7.8 mm beams)
COUPLER_FRONT_PROTRUSION: float = 7.9            # Protrusion above Layer 1 (fits inside 1-stud 8 mm)
COUPLER_GRUB_SCREW_SIZE: str = "M3"              # Radial M3x2.5 self-tapping grub screw onto D-flat (flush in Ø7.4 neck)
COUPLER_GRUB_Z_ASM: float = 11.5                 # Assembly Z of radial grub screw (centered on D-flat)
COUPLER_BED_CHAMFER: float = 0.35                # B1 bed chamfer on coupler hub base
COUPLER_TOP_CHAMFER: float = 0.30                # Top mouth chamfer on female axle coupler
HEX_TOP_CHAMFER: float = 0.35                    # Top lead-in chamfer on 6.0 mm hex output shaft

# ── 6.0 mm hex output shaft & swappable Mod 1 spur gears ─────────────────────
HEX_SHAFT_AF: float = 6.0                        # 6.0 mm across flats (6.93 mm across corners < Ø8.8 bore)
HEX_SHAFT_PROTRUSION: float = 7.9                # Total protrusion above Layer 1 (0.25 mm shoulder + 7.65 mm hex, Z=16.0..23.9)
HEX_END_TAP_DEPTH: float = 4.4                   # Blind M3 end-retainer tap depth in shaft tip
HEX_END_SCREW_SIZE: str = "M3"                   # Default axial gear-retainer screw size
HEX_MIN_SEPTUM: float = 0.80                     # Minimum solid septum above conical bore apex
GEAR_MODULE: float = 1.0                         # Module 1.0 (LEGO Technic pitch compatible)
GEAR_PRESSURE_ANGLE: float = 20.0                # 20 deg standard pressure angle
GEAR_FACE_WIDTH: float = 7.4                     # Fits 7.65 mm exposed hex above 0.25 mm thrust shoulder with axial play
GEAR_AXIAL_STANDOFF: float = 0.25                # Integral Ø7.4 neck shoulder standoff off Layer 1 front face (Z=16.25..23.65)
DEFAULT_GEAR_TEETH: tuple[int, ...] = (12, 16)   # Validated 12T & 16T pinions
MIN_GEAR_ROOT_WALL: float = 1.0                  # Minimum root_r - bore_circum_r radial wall (mm)
