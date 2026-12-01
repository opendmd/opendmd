"""The hot drawing path, named once: what tools/check-iram.py requires in
IRAM and what tools/hot-map.py reports and checks in flash.

Each entry is (regex on the demangled name, why). A name that matches
nothing is a failure in both tools: a function renamed or inlined leaves
its entry stale, and a stale entry is how FW_SRAM1_IRAM=1 stopped building
(`unpack_palettes`, gone since the palettes moved into `own_palettes`).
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

# With SRAM1 as IRAM (FW_SRAM1_IRAM=1, the `sram1-iram` feature), also in
# IRAM (in the SRAM1 window).
REQUIRED_S1 = [
    (r"^opendmd_psi::draw::run_lanes::<128>$", "the lane loops' driver (Starfield)"),
    (r"^opendmd_psi::vm::lane_draw::<128>$", "a lane loop's step"),
    (r"^opendmd_psi::program::eval$", "the scalar steps (Endless road)"),
    (r"^opendmd_psi::program::code::writes_scalar$", "run_lanes' step test"),
    (r"^opendmd_psi::program::code::arity$", "run_lanes' operand count"),
    (r"^<opendmd_psi::program::ProgramOf<\[i32\]>>::vector_loop$", "a lane loop's shape"),
    (r"^opendmd_psi::vm::row_steps::<128>$", "the row steps"),
    (r"^opendmd_psi::vm::next_row::<128>$", "the next row"),
    (r"^opendmd_psi::jit::fill::<", "the JIT's words"),
    (r"^opendmd_psi::jit::device::shim_div$", "the JIT's div helper"),
    (r"^opendmd_psi::jit::device::shim_noise_o$", "the JIT's noise helper"),
    (r"^opendmd_core::fx_psi::mark_pair$", "a raced pair's dirty marks"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_run$", "the dirty runs"),
]

# In flash, in the hot block (`.flash_hot.<tier>`, firmware/components/
# hub75_shim/opendmd_hot.lf): (regex, tier, why). Tier a: a lane's or a
# pixel's dispatch; b: a row's or a pair's bookkeeping; c: the op loops
# and a frame's rows. In a FW_SRAM1_IRAM=1 build the REQUIRED_S1 ones are
# in IRAM instead.
HOT_FLASH = [
    (r"^opendmd_psi::vm::lane_draw::<128>$", "a", "a lane loop's step"),
    (r"^opendmd_psi::program::eval$", "a", "the scalar steps"),
    (r"^opendmd_psi::program::code::writes_scalar$", "a", "run_lanes' step test"),
    (r"^opendmd_psi::program::code::arity$", "a", "run_lanes' operand count"),
    (r"^<opendmd_psi::program::ProgramOf<\[i32\]>>::vector_loop$", "a", "a lane loop's shape"),
    (r"^opendmd_psi::vm::row_steps::<128>$", "a", "the row steps"),
    (r"^opendmd_psi::vm::next_row::<128>$", "a", "the next row"),
    (r"^opendmd_psi::draw::run_lanes::<128>$", "a", "the lane loops' driver"),
    (r"^<opendmd_psi::vm::Rows>::tell::<128>$", "a", "a raced row pair's tell"),
    (r"^opendmd_core::fx_psi::mark_pair$", "b", "a raced pair's dirty marks"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_span$", "b", "a row's span marked"),
    (r"^<opendmd_core::canvas::DirtyMap>::mark_run$", "b", "the dirty runs"),
    (r"^<opendmd_core::canvas::DirtyMap>::or_row$", "b", "a split pair's bottom row given back (the pair hook)"),
    (r"^<opendmd_core::canvas::DirtyMap>::row_bits$", "b", "a split pair's bottom row kept (the pair hook)"),
    (r"^<opendmd_core::canvas::DirtyMap>::clear_row$", "b", "a written row forgotten (the pair hook)"),
    (r"^opendmd_core::racer::whole_if_cheaper$", "b", "a split pair's cost (the pair hook)"),
    (r"^opendmd_psi::jit::fill::<", "b", "the JIT's words"),
    (r"^opendmd_psi::jit::tell_pair$", "b", "the JIT's raced pair tell"),
    (r"^opendmd_psi::jit::device::shim_div$", "b", "the JIT's div helper"),
    (r"^opendmd_psi::jit::device::shim_noise_o$", "b", "the JIT's noise helper"),
    (r"^opendmd_psi::vm::run1::<", "c", "one-operand op loops"),
    (r"^opendmd_psi::vm::run2::<", "c", "two-operand op loops"),
    (r"^opendmd_psi::vm::run3::<", "c", "three-operand op loops"),
    (r"^opendmd_psi::vm::render_rows_still::<128>$", "c", "a frame's rows, the still cache's"),
    (r"^<opendmd_core::fx_psi::PsiFx>::draw$", "c", "a frame's draw, every way"),
]
