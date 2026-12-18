# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Servo-saver shaft — combined re-export module.

This module provides the assembled parts for a two-piece compliant servo-saver.
It consists of two parts designed with the following rigid constraints:

1. **Total assembled height = 12.0 mm**:
   The offset base Z is set to 2.0 mm for nesting. The ShaftBody sits exactly 10.0 mm tall.
   Together they reach exactly 12.0 mm.

2. **Lego Axle cross-hole depth = 8.0 mm**:
   The Lego cross-bore is exactly 8.0 mm deep (1 Lego stud depth) into the top of the body shaft.

3. **Shaft neck extension = 5.0 mm**:
   The top of the cam to the top of the shaft maintains a strict 5.0 mm structural
   clearance so the outer spring can be compressed firmly against the servo shell.

4. **SG90 Spline insertion depth = 2.75 mm**:
   The bottom of the ShaftCrown press-fit bore is 2.75 mm deep to firmly grip the servo output gear.

Printed parts and files:

- ``ShaftCrown``: Fixed bottom gear driving the sinusoidal cam ramp.
- ``ShaftBody``: Outer body tracking the sine wave and transmitting it to a Lego axle.

Preview individual parts or both together via ``render_3d.py`` or ``render_png.py --sheet``::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown
    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_body.ShaftBody
    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown vibe_cading.lego_adapters.servos.shaft_body.ShaftBody
"""

from __future__ import annotations



from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown  # noqa: F401
from vibe_cading.lego_adapters.servos.cam_utils import (  # noqa: F401
    SPRING_OD, SPRING_ID, SPRING_FREE_HEIGHT, SPRING_PRELOAD, SPRING_GAP,
    CAM_LIFT, CAM_R_INNER, CAM_R_OUTER, CAM_STEPS,
)
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody  # noqa: F401

__all__ = ["ShaftCrown", "ShaftBody"]
