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

"""Session-scoped pytest fixtures for immutable PoweredUp hub test solids."""

import pytest

from tests._geom_probe import SolidProbe
from vibe_cading.lego_adapters.poweredup_hub.battery_tray import (
    PoweredUpHubBatteryTray,
)
from vibe_cading.lego_adapters.poweredup_hub.battery_tray_cap import (
    PoweredUpHubBatteryTrayCap,
)
from vibe_cading.lego_adapters.poweredup_hub.cover import PoweredUpHubCover
from vibe_cading.lego_adapters.poweredup_hub.housing import PoweredUpHubHousing
from vibe_cading.print_settings import get_profile


@pytest.fixture(scope="session")
def poweredup_housing() -> PoweredUpHubHousing:
    """Default-profile PoweredUpHubHousing instance (immutable solid)."""
    return PoweredUpHubHousing()


@pytest.fixture(scope="session")
def poweredup_cover() -> PoweredUpHubCover:
    """Default-profile PoweredUpHubCover instance (immutable solid)."""
    return PoweredUpHubCover()


@pytest.fixture(scope="session")
def poweredup_tray() -> PoweredUpHubBatteryTray:
    """Default-profile PoweredUpHubBatteryTray instance (immutable solid)."""
    return PoweredUpHubBatteryTray()


@pytest.fixture(scope="session")
def poweredup_tray_cap() -> PoweredUpHubBatteryTrayCap:
    """Default-profile PoweredUpHubBatteryTrayCap instance (immutable solid)."""
    return PoweredUpHubBatteryTrayCap()


@pytest.fixture(scope="session")
def poweredup_housing_fdm(
    poweredup_housing: PoweredUpHubHousing,
) -> PoweredUpHubHousing:
    """Explicit ``fdm_standard`` PoweredUpHubHousing instance.

    Reuses ``poweredup_housing`` when the environment's default profile is
    already ``fdm_standard``; builds a dedicated instance when local config
    (e.g. ``.env`` / ``print_profiles_user.json``) selects another default.
    """
    if get_profile() == get_profile("fdm_standard"):
        return poweredup_housing
    return PoweredUpHubHousing(profile="fdm_standard")


@pytest.fixture(scope="session")
def poweredup_cover_fdm(
    poweredup_cover: PoweredUpHubCover,
) -> PoweredUpHubCover:
    """Explicit ``fdm_standard`` PoweredUpHubCover instance."""
    if get_profile() == get_profile("fdm_standard"):
        return poweredup_cover
    return PoweredUpHubCover(profile="fdm_standard")


@pytest.fixture(scope="session")
def poweredup_tray_fdm(
    poweredup_tray: PoweredUpHubBatteryTray,
) -> PoweredUpHubBatteryTray:
    """Explicit ``fdm_standard`` PoweredUpHubBatteryTray instance."""
    if get_profile() == get_profile("fdm_standard"):
        return poweredup_tray
    return PoweredUpHubBatteryTray(profile="fdm_standard")


@pytest.fixture(scope="session")
def poweredup_tray_cap_fdm(
    poweredup_tray_cap: PoweredUpHubBatteryTrayCap,
) -> PoweredUpHubBatteryTrayCap:
    """Explicit ``fdm_standard`` PoweredUpHubBatteryTrayCap instance."""
    if get_profile() == get_profile("fdm_standard"):
        return poweredup_tray_cap
    return PoweredUpHubBatteryTrayCap(profile="fdm_standard")


@pytest.fixture(scope="session")
def poweredup_housing_probe(
    poweredup_housing: PoweredUpHubHousing,
) -> SolidProbe:
    """Reusable SolidProbe bound to the default PoweredUpHubHousing solid."""
    return SolidProbe(poweredup_housing.solid)


@pytest.fixture(scope="session")
def poweredup_housing_fdm_probe(
    poweredup_housing_fdm: PoweredUpHubHousing,
    poweredup_housing_probe: SolidProbe,
) -> SolidProbe:
    """Reusable SolidProbe bound to the ``fdm_standard`` PoweredUpHubHousing."""
    if get_profile() == get_profile("fdm_standard"):
        return poweredup_housing_probe
    return SolidProbe(poweredup_housing_fdm.solid)


@pytest.fixture(scope="session")
def poweredup_cover_probe(
    poweredup_cover: PoweredUpHubCover,
) -> SolidProbe:
    """Reusable SolidProbe bound to the default PoweredUpHubCover solid."""
    return SolidProbe(poweredup_cover.solid)


@pytest.fixture(scope="session")
def poweredup_cover_fdm_probe(
    poweredup_cover_fdm: PoweredUpHubCover,
    poweredup_cover_probe: SolidProbe,
) -> SolidProbe:
    """Reusable SolidProbe bound to the ``fdm_standard`` PoweredUpHubCover."""
    if get_profile() == get_profile("fdm_standard"):
        return poweredup_cover_probe
    return SolidProbe(poweredup_cover_fdm.solid)


@pytest.fixture(scope="session")
def poweredup_tray_probe(
    poweredup_tray: PoweredUpHubBatteryTray,
) -> SolidProbe:
    """Reusable SolidProbe bound to the default PoweredUpHubBatteryTray solid."""
    return SolidProbe(poweredup_tray.solid)
