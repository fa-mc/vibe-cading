# SPDX-License-Identifier: Apache-2.0

"""vibe_cading.lego — mid-level package.

Per the design Round 5.5 "two-level __init__.py discipline", this
mid-level package intentionally re-exports nothing.  Import the cutters,
constants, gears, or axle helpers directly from their leaf modules /
subpackages, e.g.::

    from vibe_cading.lego.cutters import TechnicAxleHole, TechnicPinHole
    from vibe_cading.lego.technic_axle import TechnicAxle
"""
