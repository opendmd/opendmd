"""The hot drawing path, named once: what tools/check-iram.py requires in
IRAM (REQUIRED; REQUIRED_LITE with FW_SRAM1_IRAM=lite or 1, REQUIRED_S1
with 1) and what tools/hot-map.py reports.

Each entry is (regex on the demangled name, why). In the IRAM lists a name
that matches nothing fails check-iram.py, the SRAM1 list's in every build
too: a function renamed or inlined leaves its entry stale, and a stale entry
is how FW_SRAM1_IRAM=1 stopped building (`unpack_palettes`, gone since the
palettes moved into `own_palettes`). hot-map.py only notes HOT_FLASH's.
"""

# In IRAM in every build with Formulas.
REQUIRED = [
    (r"^opendmd_psi::vm::frame::<128>$", "the VM's frame loop: every pixel step's dispatch"),
    (r"^<opendmd_psi::vm::Rows>::begin::<128>$", "the VM's per-row entry"),
    (r"^<opendmd_psi::vm::Rows>::finish$", "the VM's per-row compare"),
    (r"^opendmd_psi::vm::fused::<128>$", "the fused runs"),
    (r"^opendmd_firmware::panel::beam::pair$", "the raced pair hook (Formulas only)"),
    (r"^opendmd_firmware::panel::write_pair$", "the pair writer (Formulas only)"),
    (r"^opendmd_firmware::panel::write_row$", "the row writer"),
    (r"^hub75_draw_span$", "the shim's span writer"),
    (r"^hub75_draw_row_pair$", "the shim's row-pair writer"),
    (r"^hub75_scan_pos$", "the scan read, twice a raced pair"),
    (r"^opendmd_firmware::wake::give$", "the display's wake, run in the esp_timer ISR"),
    (r"^opendmd_psi::draw::run::<128>$", "the draw stage's dispatch (display-isolation: Endless road)"),
    (r"^<opendmd_psi::draw::Pen>::line$", "the line walker"),
    (r"^opendmd_psi::draw::lane_prim::<128>$", "a lane loop's lines and dots"),
    (r"^opendmd_psi::vm::run1_hot::", "recip's lane loop"),
    (r"^opendmd_psi::vm::run2_hot::", "hash's lane loops"),
    (r"^opendmd_psi::jit::changed_groups$", "the JIT's per-row compare"),
    (r"^opendmd_psi::jit::device::shim_pick$", "the JIT's pick helper, a pixel"),
    (r"^opendmd_psi::vm::cmp_lane::<128>$", "the fused compares' lane loop (P0b-4)"),
]

# A build without Formulas (FW_DISABLE=formulas): the GIF path's hottest
# code, in the IRAM the Formulas' code leaves (opendmd-core `player`).
REQUIRED_NO_FORMULAS = [
    (r"^<opendmd_core::gifslim::Lzw>::run::<", "the LZW decoder's loop (13 % of a GIF's instructions)"),
    (r"^<opendmd_core::gifslim::Painter>::segment$", "the painter (6.5 %)"),
    (r"^opendmd_core::compositor::compose_step$", "a transition's step"),
    (r"^<opendmd_core::compositor::At>::value$", "a transition's pixel"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_run$", "the dirty runs"),
]

# The light path's flash functions, in IRAM with FW_SRAM1_IRAM=lite or =1
# (the `iram-lite` feature; ~4 KB): a light Formula's row and pair code,
# the VM's and the JIT's (f1.6 drew 6 % faster with them in RAM than the
# best flash build, and the same in two builds whose flash layouts differ).
REQUIRED_LITE = [
    (r"^opendmd_psi::vm::row_steps::<128>$", "the row steps"),
    (r"^opendmd_psi::vm::next_row::<128>$", "the next row"),
    (r"^<opendmd_psi::vm::Rows>::tell::<128>$", "a raced row pair's tell (the VM)"),
    (r"^opendmd_psi::jit::fill::<", "the JIT's words"),
    (r"^opendmd_psi::jit::tell_pair$", "a raced row pair's tell (the JIT)"),
    (r"^opendmd_core::fx_psi::mark_pair$", "a raced pair's dirty marks"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_run$", "the dirty runs"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_span$", "a row's span marked"),
    (r"^<opendmd_core::canvas::DirtyMap>::clear_row$", "a written row forgotten (the pair hook)"),
    (r"^<opendmd_core::canvas::DirtyMap>::row_bits$", "a split pair's bottom row kept (the pair hook)"),
    (r"^<opendmd_core::canvas::DirtyMap>::or_row$", "a split pair's bottom row given back (the pair hook)"),
    (r"^opendmd_core::racer::whole_if_cheaper$", "a split pair's cost (the pair hook)"),
    (r"^opendmd_core::racer::wait_window::<", "a pair early for its window (the pair hook)"),
]

# With SRAM1 as IRAM (FW_SRAM1_IRAM=1, the `sram1-iram` feature), also in
# IRAM (most in the SRAM1 window): the lane loops and the JIT's helpers.
REQUIRED_S1 = [
    (r"^opendmd_psi::draw::run_lanes::<128>$", "the lane loops' driver (Starfield)"),
    (r"^opendmd_psi::vm::lane_draw::<128>$", "a lane loop's step"),
    (r"^opendmd_psi::program::eval$", "the scalar steps (Endless road)"),
    (r"^opendmd_psi::program::code::writes_scalar$", "run_lanes' step test"),
    (r"^opendmd_psi::program::code::arity$", "run_lanes' operand count"),
    (r"^<opendmd_psi::program::ProgramOf<\[i32\]>>::vector_loop$", "a lane loop's shape"),
    (r"^opendmd_psi::jit::device::shim_div$", "the JIT's div helper"),
    (r"^opendmd_psi::jit::device::shim_noise_o$", "the JIT's noise helper"),
]

# In flash, on the drawing path (a pixel, a row or a pair), where the
# linker puts them: (regex, role, why). tools/hot-map.py lists where they
# went and which flash-cache sets they share; nothing places them (a hot
# block at the start of flash text, hot-placement 2026-12-01, drew 2-3 %
# slower on the rig than the linker's own order: dropped).
#   1j  JIT only        2a  both engines, every raced pair
#   3v  the VM's steps (every VM play)
#   3w  the VM's lane loops and features (only the plays that use them)
#   4v  the VM's op loops
# With FW_SRAM1_IRAM=lite or 1 the REQUIRED_LITE ones (and with 1 REQUIRED_S1) are in IRAM instead.
ROLES = ["1j", "2a", "3v", "3w", "4v"]
HOT_FLASH = [
    (r"^opendmd_psi::jit::fill::<", "1j", "the JIT's words"),
    (r"^opendmd_psi::jit::tell_pair$", "1j", "the JIT's raced pair tell"),
    (r"^opendmd_psi::jit::device::shim_div$", "1j", "the JIT's div helper"),
    (r"^opendmd_psi::jit::device::shim_noise_o$", "1j", "the JIT's noise helper"),
    (r"^opendmd_psi::jit::colour_of$", "1j", "the JIT's colours"),
    (r"^opendmd_core::fx_psi::mark_pair$", "2a", "a raced pair's dirty marks"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_span$", "2a", "a row's span marked"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_run$", "2a", "the dirty runs"),
    (r"^<opendmd_core::canvas::DirtyMap>::or_row$", "2a", "a split pair's bottom row given back (the pair hook)"),
    (r"^<opendmd_core::canvas::DirtyMap>::row_bits$", "2a", "a split pair's bottom row kept (the pair hook)"),
    (r"^<opendmd_core::canvas::DirtyMap>::clear_row$", "2a", "a written row forgotten (the pair hook)"),
    (r"^opendmd_core::racer::whole_if_cheaper$", "2a", "a split pair's cost (the pair hook)"),
    (r"^opendmd_core::racer::wait_window::<", "2a", "a pair early for its window (the pair hook)"),
    (r"^opendmd_psi::vm::lane_draw::<128>$", "3v", "a lane loop's step"),
    (r"^opendmd_psi::program::eval$", "3v", "the scalar steps"),
    (r"^opendmd_psi::program::code::writes_scalar$", "3v", "run_lanes' step test"),
    (r"^opendmd_psi::program::code::arity$", "3v", "run_lanes' operand count"),
    (r"^<opendmd_psi::program::ProgramOf<\[i32\]>>::vector_loop$", "3v", "a lane loop's shape"),
    (r"^opendmd_psi::vm::row_steps::<128>$", "3v", "the row steps"),
    (r"^opendmd_psi::vm::next_row::<128>$", "3v", "the next row"),
    (r"^opendmd_psi::draw::run_lanes::<128>$", "3v", "the lane loops' driver"),
    (r"^<opendmd_psi::vm::Rows>::tell::<128>$", "3v", "a raced row pair's tell"),
    (r"^opendmd_psi::vm::colour::<128>$", "3v", "the VM's colours"),
    (r"^opendmd_psi::vm::wide_step$", "3v", "a wide step"),
    (r"^opendmd_psi::vm::fast3_flash::<", "3w", "three-operand fast loops out of IRAM"),
    (r"^opendmd_psi::vm::noise_o_lane::<128>$", "3w", "noise lanes"),
    (r"^opendmd_psi::vm::noise_flat_lane::<128>$", "3w", "flat noise lanes"),
    (r"^opendmd_psi::vm::mulr_lane::<128>$", "3w", "mulr lanes"),
    (r"^opendmd_psi::vm::blend_cover$", "3w", "a layer's cover blend"),
    (r"^opendmd_psi::vm::colours$", "3w", "a palette pair's colours"),
    (r"^opendmd_psi::vm::under_at::<128>$", "3w", "the picture under, a lane"),
    (r"^opendmd_psi::fixed::cmp_fused$", "3w", "the fused compares"),
    (r"^opendmd_psi::vm::out3::<", "3w", "three-operand colour outputs (rgb, hsv)"),
    (r"^opendmd_psi::vm::blend_all::<", "3w", "a layer's blend over the row"),
    (r"^opendmd_psi::vm::glyph_lane::<128>$", "3w", "text lanes"),
    (r"^opendmd_psi::vm::guard_off::<128>$", "3w", "a guard's lanes"),
    (r"^opendmd_psi::vm::keep::<128>$", "3w", "kept values"),
    (r"^opendmd_psi::vm::load_under::<128>$", "3w", "the picture under, loaded"),
    (r"^opendmd_psi::vm::value_of$", "3v", "a scalar operand"),
    (r"^opendmd_psi::vm::spr$", "3w", "a sprite's texel"),
    (r"^opendmd_psi::draw::as_lanes::<128>$", "3w", "the draw stage's lanes"),
    (r"^opendmd_psi::draw::paint_row$", "3w", "a painted row"),
    (r"^opendmd_psi::program::code::operands$", "3v", "an op's operands"),
    (r"^opendmd_firmware::panel::tint_into$", "2a", "a tinted span (the pair hook)"),
    (r"^opendmd_psi::draw::overlay$", "3w", "the paint plane over a row"),
    (r"^opendmd_firmware::panel::write_row_tinted$", "2a", "a tinted row's write (the pair hook)"),
    (r"^opendmd_firmware::panel::write_pair_tinted$", "2a", "a tinted pair's write (the pair hook)"),
    (r"^opendmd_psi::vm::run1::<", "4v", "one-operand op loops"),
    (r"^opendmd_psi::vm::run2::<", "4v", "two-operand op loops"),
    (r"^opendmd_psi::vm::run3::<", "4v", "three-operand op loops"),
]
