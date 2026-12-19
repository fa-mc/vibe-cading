# SPDX-License-Identifier: Apache-2.0

"""vibe_cading.mechanical — mid-level package.

Per the design Round 5.5 "two-level __init__.py discipline", this
mid-level package intentionally re-exports nothing.  Contributors import
the symbols they need directly from the leaf modules / subpackages that
own them, e.g.::

    from vibe_cading.mechanical.holes import ClearanceHole
    from vibe_cading.mechanical.screws import MetricMachineScrew
"""
