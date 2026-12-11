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

"""Parametric 2-piece RC wheel generator package."""

from vibe_cading.rc.wheels.assembly import RcWheel, assemble
from vibe_cading.rc.wheels.faces import (
    WHEEL_FACES,
    MonsterBeetleFace,
    WheelFace,
    resolve_wheel_face,
)
from vibe_cading.rc.wheels.hub import WheelHub
from vibe_cading.rc.wheels.hub_interfaces import (
    HUB_INTERFACES,
    Basher6BoltInterface,
    HubInterface,
    SlwInterface,
    resolve_hub_interface,
)
from vibe_cading.rc.wheels.rim import WheelRim
from vibe_cading.rc.wheels.specs import (
    WHEEL_PRESETS,
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

__all__ = [
    "Basher6BoltInterface",
    "HUB_INTERFACES",
    "HubInterface",
    "MonsterBeetleFace",
    "RcWheel",
    "SlwInterface",
    "WHEEL_FACES",
    "WHEEL_PRESETS",
    "WheelFace",
    "WheelHub",
    "WheelRim",
    "WheelSpec",
    "assemble",
    "resolve_hub_interface",
    "resolve_wheel_face",
    "resolve_wheel_spec",
    "validate_spec_with_hub",
]
