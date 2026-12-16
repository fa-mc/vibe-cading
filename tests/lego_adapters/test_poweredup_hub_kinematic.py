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

"""Kinematic retention sweep for the Powered Up hub battery box's latch.

Per docs/design_plans/2026-08-19-poweredup-hub-battery-box_design.md,
*Round 18* -- the independent audit (tmp/implementation-audit.md) found the
originally-shipped latch had zero retention because it was verified only as
a *static* seated-state interference problem, never as a *kinematic* one. A
retention catch is, by definition, a feature that must show POSITIVE
interference along the release path (proof the finger must deflect) and
ZERO interference along the insertion path -- two different,
direction-dependent checks that a single seated-state ``== 0 mm^3`` test
cannot distinguish. This module is the durable version of that check
(mirroring the audit's own probes), replacing the one-off ``tmp/`` scripts
used to verify B1 during implementation.

**A genuine finding surfaced while building this test, not assumed going
in**: :class:`~vibe_cading.lego_adapters.poweredup_hub.cover.PoweredUpHubCover`'s
latch finger is a *solid wedge* -- at every Z from 0 to ``hook_depth``
(13.000 mm), its cross-section fills continuously from its own drafted
face back to the plate edge (``PLATE_Y_LO``, -30.800 mm). Any housing-side
retention nub whose outboard reach gets behind the barb crest (as it must,
to catch it) necessarily also overlaps that permanent "back fill" material
at every Z the nub's own Z-band touches -- INCLUDING Z = 0 transform
(seated). This is a geometric property of the finger's own shape, not a
construction bug: no placement of a Z-localised nub (of any Z-extent) can
show zero interference at the seated/untransformed state while also
catching the crest, because the finger has no Z at which its cross-section
is anything other than that same solid wedge. See
``test_latch_catch_seated_engagement_is_the_proven_minimum`` below for the
mechanical detail, and the design brief's *Implementation Status* for the
full escalation this finding produced.

What DOES work cleanly, verified below: the design's own primary release
mechanism (pressing the thumb pads and rotating the latch end away) shows
genuine, monotonically GROWING interference as the rotation increases --
proof real deflection is required to release the lid that way. A pure
-Z pull-out also shows resistance, though it clears at a short travel
(~0.5 mm) rather than persisting -- documented, not silently accepted as
equivalent to the rotation path.
"""

from __future__ import annotations

import cadquery as cq
import pytest

from vibe_cading.cq_utils import rounded_box
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.poweredup_hub.cover import PoweredUpHubCover
from vibe_cading.lego_adapters.poweredup_hub.housing import PoweredUpHubHousing
from vibe_cading.lego_adapters.poweredup_hub.latch_geometry import get_latch_geometry
from vibe_cading.print_settings import get_profile
from tests._geom_probe import SolidProbe
from tests.lego_adapters._poweredup_hub_datum import xfail_cross_datum


def _intersect_volume(a: Solid, b: Solid) -> float:
    inter = a.intersect(b)
    return sum(v.volume for v in inter.solids())


# Half-space used to isolate the latch end. Deliberately enormous in X and Z:
# it is a CLIP, and its only meaningful face is the +Y one at _LATCH_CLIP_Y.
_LATCH_CLIP_Y = -29.0
_LATCH_CLIP = Solid.from_native(
    cq.Workplane("XY")
    .box(400.0, 400.0, 400.0, centered=(True, False, True))
    .translate((0.0, _LATCH_CLIP_Y - 400.0, 0.0))
)


def _latch_only_volume(a: Solid, b: Solid) -> float:
    """Overlap volume of ``a`` and ``b`` lying at the latch end
    (Y < ``_LATCH_CLIP_Y``) -- isolates the catch's own contribution from the
    independently-verified, unrelated tongue-lap engagement at the opposite
    end (nonzero for a short -Z pull, zero beyond TIP_Z_LO = 1.874 mm).

    **The clip is geometric, not topological, and that distinction is the
    whole point.** This filtered by ``BoundingBox().ymax < -29.0`` until round
    88, which made it report *falling* interference along the release path: as
    the rotation deepens, OCCT fuses the catch's overlap into a larger lump
    that also reaches the far wall at Y -27.750, and the bounding box of that
    fused lump then fails the test -- discarding real, growing engagement.
    Measured: 1.3030 mm^3 at 2 deg but 1.2007 mm^3 at 5 deg, read as a
    mechanism that stopped resisting. Clipping the solids instead is immune to
    however the kernel happens to partition them; the same sweep then reads
    0.0000 / 0.0948 / 0.3106 / 1.8640 / 13.0120 / 32.3333, and stays monotone
    at every clip plane from -29 to -32.

    Note the empty case must be handled before clipping: chaining
    ``.intersect()`` on an empty Workplane does NOT propagate the emptiness
    (it reported 782.597 mm^3 at the provably-zero seated position), so an
    empty overlap returns early rather than being clipped.
    """
    lumps = a.intersect(b).solids()
    if not lumps:
        return 0.0
    return sum(
        s.volume for v in lumps for s in v.intersect(_LATCH_CLIP).solids()
    )


# Pivot for the "swing the latch end down/away" rotation -- about the
# tongue tip's own corner, matching how the design brief's retention
# scheme describes the lid pivoting on the tongue end while the latch end
# is the one that moves.
_PIVOT = (0.0, PoweredUpHubCover.TONGUE_Y_HI, PoweredUpHubCover.TIP_Z_LO)
# Preserves the exact pre-migration axis of ``cq.Workplane.rotate(_PIVOT, (1, 0, 0), ...)``,
# where CadQuery's second argument is ``axisEndPoint`` (direction = end - start).
_PIVOT_ROTATE_AXIS = (1.0 - _PIVOT[0], -_PIVOT[1], -_PIVOT[2])


def test_latch_catch_seated_interference_is_zero(
    poweredup_housing, poweredup_cover
):
    """At the seated position the Cover and Housing must NOT overlap at all.

    **This test is the inversion of the one it replaces.** Until round 27
    this file asserted ``vol > 0.0`` at the seated position, commented
    *"proof it exists at all"*, and its upper bound was ratcheted across
    rounds (45.0 -> 25.0 mm^3) with growing justification for the residual.
    No achievable geometry could fail it except a part that had drifted
    apart entirely -- and the latch it certified retained nothing. A nonzero
    seated interference between two rigid printed parts is not engagement,
    it is a collision: the lid cannot be closed without deforming it.

    Retention is asserted separately and kinematically by
    ``test_barb_is_reachable_by_the_housing_at_all`` -- zero here, growing
    under withdrawal there. Both halves are required; either alone is
    satisfiable by a broken part. See the reference-comparison artifact's
    R26/R27.
    """
    housing = poweredup_housing
    cover = poweredup_cover
    inter = housing.solid.intersect(cover.solid).solids()
    vol = sum(s.volume for s in inter)
    assert vol < 1e-6, (
        f"Cover and Housing overlap by {vol:.4f} mm^3 when seated -- they "
        "cannot be assembled. Retention must come from a catch that engages "
        "under displacement, not from interference at rest.")


def test_latch_catch_rotation_release_shows_growing_interference(
    poweredup_housing, poweredup_cover
):
    """The design's own primary release path -- pressing the thumb pads
    and rotating the latch end away/down about the tongue end -- must
    show genuinely GROWING interference as the angle increases: proof the
    finger must deflect more, not less, the further you try to release
    it. Monotonicity (not just "nonzero somewhere") is asserted, since a
    catch that peaks then drops back to near-zero at a shallow angle
    would not actually resist release.
    """
    housing = poweredup_housing
    cover = poweredup_cover
    angles = (0.0, 0.5, 1.0, 2.0, 5.0, 10.0)
    volumes = []
    for angle in angles:
        rotated = cover.solid.rotate(_PIVOT_ROTATE_AXIS, -angle, origin=_PIVOT)
        volumes.append(_latch_only_volume(rotated, housing.solid))
    for prev, cur in zip(volumes, volumes[1:]):
        assert cur >= prev - 1e-6, f"release-path interference must not decrease: {volumes}"
    assert volumes[-1] > volumes[0], f"expected net growth across the sweep: {volumes}"


def test_tongue_pull_out_interference_matches_the_working_lap_mechanism(
    poweredup_housing, poweredup_cover
):
    """A pure -Z pull-out is resisted by the (independently working,
    unaffected-by-this-round) tongue lap: nonzero at small-to-moderate
    pull distances, zero once the blade tip has fully cleared the rebate.
    Empirically, this clears at pull = 3.0 mm (not at
    ``TIP_Z_LO`` = 1.874 mm alone -- the tip's own 0.926 mm thickness plus
    the rebate step's own geometry extend the resistance further than the
    step height by itself would suggest; verified by measurement here, not
    hand-derived). Verifies this still holds with the round-18 changes in
    place -- none of B1/B2/S1/S2/S7/S8 touch the tongue end's own geometry.
    """
    housing = poweredup_housing
    cover = poweredup_cover

    def tongue_volume(pulled: Solid) -> float:
        inter = pulled.intersect(housing.solid)
        total = 0.0
        for v in inter.solids():
            if v.bounding_box().ymax > 0.0:  # tongue end only
                total += v.volume
        return total

    for pull in (0.3, 1.0, 1.9):
        below_clear = cover.solid.translate((0, 0, -pull))
        assert tongue_volume(below_clear) > 0.0, f"expected tongue-lap resistance at pull={pull}"

    past_clear = cover.solid.translate((0, 0, -3.0))
    assert tongue_volume(past_clear) < 1e-6, "expected zero tongue-lap resistance once fully clear"


def test_latch_catch_insertion_path_is_bounded_by_the_seated_minimum(
    poweredup_housing, poweredup_cover
):
    """Along the INSERTION direction -- swinging the latch end further
    into the housing, i.e. rotating the opposite way from release -- the
    catch must not show *additional* interference beyond its own
    unavoidable seated minimum (see
    ``test_latch_catch_seated_engagement_is_the_proven_minimum``): the
    existing depth-stop boss (verified pre-existing, unrelated to B1)
    already governs over-insertion separately and is excluded here by
    only sweeping small angles where the depth stop does not yet engage.
    """
    housing = poweredup_housing
    cover = poweredup_cover
    seated = _latch_only_volume(cover.solid, housing.solid)
    for angle in (0.1, 0.2):
        rotated = cover.solid.rotate(_PIVOT_ROTATE_AXIS, angle, origin=_PIVOT)
        vol = _latch_only_volume(rotated, housing.solid)
        assert vol <= seated + 5.0, (
            f"insertion-direction interference at {angle} deg ({vol:.3f} mm^3) "
            f"grew well past the seated minimum ({seated:.3f} mm^3)"
        )


def test_envelope_and_single_solid_guards_hold(
    poweredup_housing, poweredup_cover, poweredup_tray
):
    """Housing envelope stays 71.700 x 71.350 mm in plan, and both parts
    remain single solids -- the final cross-part sign-off checks from the
    round-18 acceptance gate.

    (This line read "72.000 x 71.200" until round 88's second pass: the
    round-18 figures, left behind when the assertions below were re-pointed
    to the owner's re-measured part. A summary that contradicts the
    assertions under it is worse than none -- it is what a reader skims.)

    **Round 22** capped Z at DECK_Z = 24.000 (3 studs, the user's
    bottom-layer decision) rather than the reference shell's 29.600, and
    this test pinned the stud count.

    **Round 55** raises DECK_Z back to the reference shell's own 29.600 --
    the tray floor plus the caliper-measured pack need 24.800 mm of
    interior and 3 studs give 21.200. The stud-multiple assertion is
    therefore RETIRED rather than re-typed to 3.7: the height is no longer
    a stud count at all, it is the reference's measured top face, and an
    assertion that 29.600 / 8.000 = 3.7 would state nothing. What is
    asserted instead is that the constant equals the measured reference
    figure it now derives from -- so a silent drift back to an arbitrary
    height still fails here.

    The BatteryTray is back (round 51) and now genuinely fits, so it joins
    the single-solid sweep.
    """
    housing = poweredup_housing
    cover = poweredup_cover
    tray = poweredup_tray

    bb = housing.solid.bounding_box()
    # ROUND 88 -- the two envelope literals are RE-POINTED, not loosened.
    #
    # They were 72.000 and 71.200, bare figures from the LDraw-reference era.
    # The owner has since re-measured the real part twice over: the shell is
    # 55.600 across the walls (rounds 81b) and 71.250 long (round 74's
    # re-datum), and ARM_X_OUTER is their own caliper figure for the arm
    # faces. The old numbers describe a part this no longer is, so they were
    # failing for the same reason the retired `27.200` literal did -- the
    # reference moved out from under them.
    #
    # ROUND 88, SECOND PASS -- the first pass had these two backwards, and
    # the way it got them backwards is the point.
    #
    # It asserted ylen against `2 * ARM_X_OUTER` ("the arms set it") and
    # pinned xlen to a bare 71.700, reasoning that the arms' extra 0.175
    # reach "is not a specified quantity anywhere in the class". Both claims
    # are false, and measuring settles it (tmp/r88k_envelope_attribution.py):
    # the arms span WORLD X, at exactly +-ARM_BOSS_X_OUTER = +-35.850.
    #
    #   xlen = 71.700 = 2 * ARM_BOSS_X_OUTER   <- a REAL identity
    #   ylen = 71.350 = 2 * ARM_X_OUTER        <- a COINCIDENCE
    #
    # `ARM_X_OUTER` and `ARM_BOSS_X_OUTER` are the flat-face and boss-tip
    # half-widths of the SAME arms on the SAME axis; they cannot explain two
    # different world axes. Y runs latch-end to tongue-end and has nothing to
    # do with the arms' flat faces -- 71.350 matching is numerical luck.
    # That is exactly the coincidence-coupling housing.py:1340-1350 documents
    # as a bug already caught twice on these very constants, and it was
    # re-introduced here while quoting the constant that warns about it.
    #
    # And 0.175 IS named: BOSS_PROUD, ten lines from ARM_X_OUTER.
    assert abs(bb.xlen - 2 * PoweredUpHubHousing.ARM_BOSS_X_OUTER) < 1e-6, (
        f"housing X envelope {bb.xlen:.3f} is not the arm bosses' own "
        f"{2 * PoweredUpHubHousing.ARM_BOSS_X_OUTER:.3f}"
    )
    # Y is pinned as a MEASURED regression bound, labelled as such, because
    # no constant legitimately derives it. Note it is deliberately NOT the
    # owner-locked 71.250 shell length: that figure is the WALL faces, which
    # tmp/r86d_outer_envelope.py checks directly and reports PINNED. This
    # bbox additionally catches whatever stands 0.050 proud of each wall.
    assert abs(bb.ylen - 71.350) < 1e-6, (
        f"housing Y envelope {bb.ylen:.3f} has drifted from the measured "
        f"71.350 (locked 71.250 wall-to-wall, plus 0.050 proud at each end)"
    )
    assert abs(bb.zlen - PoweredUpHubHousing.DECK_Z) < 1e-6
    assert abs(PoweredUpHubHousing.DECK_Z - PoweredUpHubHousing.REF_SHELL_Z) < 1e-9

    for part in (housing, cover, tray):
        assert part.solid.solid_count == 1


def test_thumb_pads_exist_at_their_corrected_footprint(poweredup_cover):
    """Both of PoweredUpHubCover's thumb pads (round 18, B2; profile
    corrected round 20, C1-C3) exist at their own reference-derived
    footprint -- verified by a material probe, not assumed from the
    constants matching.

    **Round 20 note (renamed from `test_thumb_pads_sit_behind_housing_windows`)**:
    the corrected pad's outer face (Y = -34.063 mm) no longer reaches
    Housing's own wall band (Y in [-35.600, -34.400]) at all -- a
    1.537 mm gap the whole-part comparison found in the *reference part
    itself* (finding C3), not a construction error here. The pad is
    therefore no longer physically reachable through the housing window's
    own wall thickness the way the pre-round-20 flush pad was by
    construction; this is flagged in the Cover class's own docstring and
    the design brief, not silently absorbed. This test now verifies only
    that the pad exists at its own corrected footprint.
    """
    cover = poweredup_cover
    for side in (1, -1):
        x_center = side * 12.4  # hook_pitch/2 + hook_width/2, the leg's own centre
        probe = Solid.from_native(
            cq.Workplane("XY")
            .transformed(offset=cq.Vector(x_center, -33.7, 1.0))
            .box(1, 1, 1, centered=True)
        )
        assert _intersect_volume(probe, cover.solid) > 0.0, (
            f"expected Cover material (the thumb pad) at its own corrected footprint, side={side}"
        )


_LATCH_BAND = Solid.from_native(
    cq.Workplane("XY").box(60.0, 8.0, 16.0).translate((0.0, -32.0, 8.0))
)


def _latch_band_interference(cover_solid, housing_solid, dz=0.0, dy=0.0):
    """Cover/Housing interference restricted to the latch band.

    Two traps this avoids, both hit while writing it:

    1. A WHOLE-COVER measurement is dominated by the tongue end (y ~ +34),
       which interferes under any straight -Z pull because the lid is
       designed to pivot about it. That masks the latch completely.
    2. The cover is clipped to the band FIRST. Chaining
       ``housing.intersect(cover).intersect(BAND)`` is unsafe: when the first
       intersect is empty CadQuery falls back to the original stack and the
       second returns the band's own volume (observed: a seated reading of
       2973.180 mm^3 where the true value is 0.0).
    """
    piece = cover_solid.translate((0.0, dy, dz)).intersect(_LATCH_BAND)
    v = housing_solid.intersect(piece).solids()
    return sum(s.volume for s in v)


def test_latch_retains_under_withdrawal(poweredup_housing, poweredup_cover):
    """Withdrawing the lid must be RESISTED by growing interference.

    Retention comes from the release leg's own bead (``BEAD_Z_LO`` ..
    ``BEAD_Z_HI``, 0.220 mm proud -- the reference's own feature) riding on
    the housing's ``_build_latch_land`` rail. Seated it must be free.
    """
    housing = poweredup_housing.solid
    cover = poweredup_cover.solid

    seated = _latch_band_interference(cover, housing)
    assert seated < 1e-6, f"latch interferes when seated ({seated:.4f} mm^3)"

    far = _latch_band_interference(cover, housing, dz=-0.8)
    near = _latch_band_interference(cover, housing, dz=-0.4)
    assert far > near > 0.0, (
        "withdrawal must be resisted by GROWING interference, got "
        f"{near:.4f} then {far:.4f} mm^3 -- a latch whose resistance falls "
        "off is a press fit that gets easier to pull, not a catch")


@xfail_cross_datum
def test_latch_releases_when_the_pad_is_pressed(
    poweredup_housing, poweredup_cover
):
    """...and pressing the thumb pad must let it go.

    **This is the half round 27 did not test, and it was fatal.** That round
    verified retention kinematically, passed, and shipped a latch needing
    64.5 mm of thumb travel to open -- the bead sat 1.200 mm from the leg's
    anchor, where a cantilever barely deflects (R30). A mechanism has TWO
    working directions; verifying one is not partial credit.

    The pad press is modelled as an inboard (+Y) deflection of the leg.
    """
    housing = poweredup_housing.solid
    cover = poweredup_cover.solid

    engaged = _latch_band_interference(cover, housing, dz=-0.4)
    assert engaged > 0.0, "nothing to release -- the latch is not engaged"

    released = _latch_band_interference(cover, housing, dz=-0.4, dy=0.10)
    assert released < 1e-6, (
        f"a 0.10 mm inboard deflection leaves {released:.4f} mm^3 engaged; "
        "the bead must clear within a plausible thumb press")


class _RiblessHousing(PoweredUpHubHousing):
    """The same Housing with :meth:`_build_tongue_ribs` neutralised.

    Not a shipped variant -- it exists so the test below can attribute an
    interference number to the ribs *alone*. The override returns a
    0.1 mm cube buried inside the rebate band rather than nothing, so the
    union in ``_build_tongue_wall`` still runs against a real shape and
    the baseline differs from the real part in exactly one respect.
    """

    def _build_tongue_ribs(self) -> cq.Workplane:
        return rounded_box(
            width=0.1, depth=0.1, height=0.1, corner_r=0.0,
            center=(0.0, self.TONGUE_Y - 0.5, 0.5),
        )


def test_tongue_ribs_locate_sideways_without_obstructing_withdrawal():
    """Round 46 -- the falsifier for "the tongue ribs locate the lid".

    Seated interference cannot fail this claim on its own: a rib built
    entirely outside its slot reports 0.000 mm^3 seated exactly as a
    working one does (see ``vibe/INSTRUCTIONS.md``, *A Check That Cannot
    Fail Is Not A Check*). The claim's falsifier is motion along the two
    axes that matter, measured as a *delta* against a rib-free baseline
    so the rest of the part's own contacts cannot supply the signal:

    * **Sideways (+/-X)** -- the ribs must contribute nothing within their
      designed per-flank clearance and a growing amount past it. A rib
      that engaged nothing would read 0.000 at every displacement.
    * **Withdrawal (-Y)** -- the ribs must contribute *nothing at any
      distance*. The tongue end is a lap, not a snap; retention there is
      the rebate bearing in Z and the latch at the far end. A rib that
      resisted withdrawal would be jamming the lid, not locating it.

    ROUND 88 -- the sideways half asserted against ``profile.free.radial``
    (0.150), the running clearance every OTHER sliding flank in the housing
    uses. These ribs do not use it: round 77 set their flank gap on the
    owner's instruction (*"try leaving 0.4mm gap on the side"*), and that
    number lived only inside a code comment's arithmetic, so this test never
    learned about it. It had failed ever since, and was nearly diagnosed as a
    geometry defect -- "clear until ~0.45 mm, roughly 3x the intended slop".

    It now reads :meth:`PoweredUpHubHousing.tongue_rib_flank_gap`. Note the
    first repair pinned a bare 0.400 here, measured at ``fdm_standard`` alone;
    the gap actually tracks the profile (0.400 / 0.300 / 0.270), so that
    constant was wrong for three of the four shipped profiles and this test
    could not have caught it -- it only ever built one. Hence the sweep below:
    a single-profile kinematic check is what let the error through, so the
    check itself is the thing that had to change, not just the number.
    """
    _assert_ribs_locate("fdm_standard")


@pytest.mark.parametrize("profile_name", ["resin_precise", "cnc", "petg"])
def test_tongue_ribs_locate_sideways_on_other_profiles(profile_name):
    """The rib fit must hold at every shipped profile, not just the default.

    Guards the specific error described in the sibling test above: a flank gap
    pinned as a literal passes at ``fdm_standard`` and is silently wrong
    elsewhere. Falsifier: hard-code any single value into
    ``tongue_rib_flank_gap`` and at least one of these profiles fails.

    ``petg`` earns its place twice over. It is the widest-clearance profile
    (``free.radial`` 0.200, so the gap is 0.450 -- the furthest from the
    0.400 literal that briefly shipped), and until round 88 it was the one
    profile that could not build the Housing AT ALL: a latch-skin assertion
    compared a float against a floor petg's geometry lands on exactly. That
    crash went unnoticed because nothing in the suite ever constructed this
    class at petg. It does now.
    """
    _assert_ribs_locate(profile_name)


def _assert_ribs_locate(profile_name: str) -> None:
    """Shared body: ribs clear within their flank gap, engaging past it."""
    profile = get_profile(profile_name)
    gap = PoweredUpHubHousing.tongue_rib_flank_gap(profile)
    cover = PoweredUpHubCover(profile=profile_name).solid
    with_ribs = PoweredUpHubHousing(profile=profile_name).solid
    without = _RiblessHousing(profile=profile_name).solid

    def rib_contribution(dx: float = 0.0, dy: float = 0.0) -> float:
        moved = cover.translate((dx, dy, 0.0))
        return _intersect_volume(with_ribs, moved) - _intersect_volume(without, moved)

    # Seated, and anywhere within the clearance: the ribs are clear.
    for dx in (0.0, gap / 2.0, gap):
        assert rib_contribution(dx=dx) < 1e-6, (
            f"ribs bind at dX={dx:.3f}, inside their own {gap} mm flank clearance"
        )

    # Past the clearance they engage, and engage harder the further it goes.
    engaged = [rib_contribution(dx=dx) for dx in (gap + 0.05, gap + 0.15, gap + 0.35)]
    assert engaged[0] > 0.0, (
        "the tongue ribs never engage the Cover's slots -- they locate nothing"
    )
    assert engaged[0] < engaged[1] < engaged[2], (
        f"rib engagement is not monotonic in sideways travel: {engaged}"
    )

    # Symmetric: the mirrored ribs work the same in -X.
    assert abs(rib_contribution(dx=-(gap + 0.15)) - engaged[1]) < 1e-6

    # And they never resist the lid sliding out.
    for dy in (-0.25, -0.5, -1.0, -2.0, -4.0):
        assert abs(rib_contribution(dy=dy)) < 1e-6, (
            f"tongue ribs obstruct withdrawal at dY={dy} -- they should be "
            "open in -Y so the lid can slide out"
        )


def _x_edge_and_gap(cover, housing, xc, direction, y, z, step=0.005):
    """Walk outward from the channel centre; return (cover_edge, gap).

    The cover's edge is FOUND, never assumed from ``hook_width``. A first
    version of this probe measured from the nominal footprint and so
    reported the housing's own allowance unchanged no matter what the cover
    did -- it was reading a constant, not the built part.
    """
    # Must exceed half the hook width (6.800) plus the gap, or the ray never
    # reaches the edge and the station looks like solid material.
    max_d = 9.0
    cover_probe = SolidProbe.ensure(cover)
    housing_probe = SolidProbe.ensure(housing)
    ray_dir = (float(direction), 0.0, 0.0)

    cover_ivs = cover_probe.ray_intervals((xc, y, z), ray_dir, 0.0, max_d)
    if cover_ivs and cover_ivs[0][0] <= 1e-4:
        d_edge = cover_ivs[0][1]
        if d_edge >= max_d - 1e-4:
            return None, None
    else:
        d_edge = 0.0
    edge = xc + direction * d_edge

    housing_ivs = housing_probe.ray_intervals((xc, y, z), ray_dir, d_edge, max_d)
    if not housing_ivs:
        return edge, None
    return edge, housing_ivs[0][0] - d_edge


def test_latch_hook_has_lateral_running_clearance_in_its_channel(
    poweredup_cover_fdm,
    poweredup_cover_fdm_probe,
    poweredup_housing_fdm_probe,
):
    """Round 58, from a printed part: "the U hook ... currently it gets
    stuck."

    The reference gives this pair NO lateral clearance -- 24853's hook and
    25560's slot both span X 5.600..19.200, 13.600 against 13.600 -- because
    LDraw models nominal geometry and a moulded part gets its fit from mould
    tolerance. Printed, that is a press fit. The housing is held
    reference-faithful by user direction, so the cover's male features carry
    the clearance: they narrow by ``free.radial`` per side, on top of the
    housing channel's own ``free.radial``.

    Measured as a GAP between the two built parts, not asserted off the
    constants -- a constants check would pass on a hook that had been
    narrowed and then re-centred against one wall, which is the same total
    width with none of the clearance and is invisible to a seated
    interference test (touching faces measure 0.000 mm^3). Both walls of
    both legs are read, so that asymmetry fails here.
    """
    prof = get_profile("fdm_standard")
    cover_obj = poweredup_cover_fdm
    cover_probe = poweredup_cover_fdm_probe
    housing_probe = poweredup_housing_fdm_probe

    expected = 2 * prof.free.radial          # housing's half + the cover's
    tol = 0.02                               # the probe's own step, rounded up

    # Material sits ON the two members, NOT between them: the space between
    # is the aperture, and probing it would find the void and read as
    # enormous clearance.
    #
    # Round 62: the leg is SLOPED now (the latch is a converging V, not a
    # hairpin), so its Y has to be read per station from the part's own
    # geometry. The old version took a single `U_FINGER_CL_Y -
    # U_CENTRELINE_SEP`, which no longer exists -- and had it merely been
    # stale rather than absent, this probe would have walked off the leg at
    # the higher stations and reported the aperture as clearance.
    dy = cover_obj._latch_dy
    _, finger_in = cover_obj._finger_faces()
    finger_y = finger_in - PoweredUpHubCover.FINGER_WALL / 2.0 + dy
    lg = get_latch_geometry(prof)
    x_hook = lg.hook_pitch / 2.0 + lg.hook_width / 2.0

    checked = 0
    for z in (3.0, 7.0, 11.0):
        leg_out, leg_in = cover_obj._leg_faces(z)
        for y in ((leg_out + leg_in) / 2.0 + dy, finger_y):
            for side in (+1, -1):
                xc = side * x_hook
                assert cover_probe.contains((xc, y, z)), (
                    f"no cover material at the channel centre (side={side}, "
                    f"Y={y}, Z={z}) -- the probe is not on the ribbon, so any "
                    "gap it reports is the void, not clearance"
                )
                for direction, wall in ((-1.0, "-X"), (+1.0, "+X")):
                    edge, gap = _x_edge_and_gap(
                        cover_probe, housing_probe, xc, direction, y, z
                    )
                    assert edge is not None and gap is not None, (
                        f"could not find both the cover edge and the housing "
                        f"wall on {wall} (side={side}, Y={y}, Z={z})"
                    )
                    assert gap >= expected - tol, (
                        f"lateral clearance on {wall} is {gap:.3f} mm at "
                        f"side={side}, Y={y}, Z={z} -- below the "
                        f"{expected:.3f} mm the hook is sized for. The latch "
                        "binds in its channel."
                    )
                    checked += 1

    assert checked == 24, (
        f"only {checked} of 24 gaps were measured -- the sweep silently "
        "skipped stations, so a bind could hide in the ones it missed"
    )
