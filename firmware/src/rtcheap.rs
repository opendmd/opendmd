//! The RTC FAST memory as a private heap (`rtc-heap`, FW_RTC_HEAP=1; the
//! classic ESP32 only): 8 KB at 0x3FF80000 that nothing else uses in this
//! build, given to Remote control's TLS on CPU0.
//!
//! **Why it is free.** No `.rtc.text`, `.rtc.data` or `.rtc.force_fast`
//! code or data (the RTC data this build has, `.rtc_noinit`, is in RTC
//! SLOW memory, CONFIG_ESP32_RTCDATA_IN_FAST_MEM off); the ULP is off; deep
//! sleep and its wake stub are never used; and IDF does not make it heap on
//! the dual-core ESP32 (CONFIG_ESP_SYSTEM_ALLOW_RTC_FAST_MEM_AS_HEAP needs
//! single-core mode there). Its contents need not survive a reset: the
//! region is registered afresh at each boot, after the ROM and bootloader
//! are done with whatever they did to it.
//!
//! **Why CPU0 only.** The ESP32's RTC FAST memory is the PRO CPU's (CPU0)
//! alone (the TRM: the APP CPU has no path to it; what an APP CPU access
//! does, a fault or a wrong read, is not documented, and either is a bug
//! here). So the region is registered with one capability no other
//! allocation asks for (`MALLOC_CAP_RTCRAM` alone: IDF's general requests,
//! `MALLOC_CAP_DEFAULT`, `8BIT`, `INTERNAL`, `DMA`, `EXEC`, never match it,
//! so no general allocation, task stack or DMA buffer lands there and no
//! query for those walks it); it is allocated from only by [`calloc`] on
//! the task that owns it ([`set_owner`]: the network worker, pinned to
//! CPU0, Remote control's session), and freed by [`free`], which the same
//! task's mbedTLS calls. Its figures for `/api/status` are kept in atomics
//! updated there, never read from the region on another core.

// (Without Remote control, `connect`, nothing allocates from it.)
#![cfg_attr(not(feature = "connect"), allow(dead_code))]

use esp_idf_sys as sys;
use std::sync::atomic::{AtomicPtr, AtomicU32, Ordering::Relaxed};

#[cfg(esp32s3)]
compile_error!("rtc-heap is the classic ESP32's (the S3's RTC FAST memory is already IDF's heap)");

// The region's ends: from the RTC FAST data the image has (none today) to
// the reserved top (`_rtc_fast_reserved_start`, 0x3FF82000); and IDF's
// call for a region of its own capabilities (esp_heap_caps_init.h, not in
// esp-idf-sys's bindings).
extern "C" {
    static _rtc_force_fast_end: u8;
    static _rtc_fast_reserved_start: u8;
    fn heap_caps_add_region_with_caps(caps: *const u32, start: isize, end: isize) -> sys::esp_err_t;
}

/// Allocations under this many bytes stay in the normal heap: the region
/// is for the TLS records' buffers and the session's larger state, not
/// for a run of small blocks that would fragment it.
pub const MIN_BYTES: usize = 256;

static SIZE: AtomicU32 = AtomicU32::new(0);
static FREE: AtomicU32 = AtomicU32::new(0);
static LOW: AtomicU32 = AtomicU32::new(u32::MAX);
/// Bytes allocated there since boot (all-time), and allocations that wanted
/// it and fell back to the normal heap (full, or not the owner).
static MOVED: AtomicU32 = AtomicU32::new(0);
static FELL_BACK: AtomicU32 = AtomicU32::new(0);
/// Blocks of the region given back on CPU1 (never expected): leaked, not
/// freed there, and counted.
static WRONG_CORE: AtomicU32 = AtomicU32::new(0);
static OWNER: AtomicPtr<core::ffi::c_void> = AtomicPtr::new(core::ptr::null_mut());

fn core() -> u32 {
    esp_idf_hal::cpu::core() as u32
}

/// Register the region (once, on CPU0: from [`set_owner`], the worker;
/// `main` is the display's task, on CPU1).
fn init() {
    debug_assert_eq!(core(), 0, "rtc-heap: registered on CPU1");
    if core() != 0 || SIZE.load(Relaxed) != 0 {
        return;
    }
    // (Linker symbols: only their addresses are taken.)
    let (lo, hi) = (
        (core::ptr::addr_of!(_rtc_force_fast_end) as usize + 15) & !15,
        core::ptr::addr_of!(_rtc_fast_reserved_start) as usize,
    );
    if !(0x3FF8_0000..0x3FF8_2000).contains(&lo) || hi <= lo + 1024 || hi > 0x3FF8_2000 {
        log::warn!("rtc-heap: no region ({lo:#x}..{hi:#x})");
        return;
    }
    let caps: [u32; 3] = [sys::MALLOC_CAP_RTCRAM, 0, 0];
    // SAFETY: the region is unused by anything else (module docs), inside
    // RTC FAST memory, and registered once.
    let err = unsafe { heap_caps_add_region_with_caps(caps.as_ptr(), lo as isize, hi as isize) };
    if err != sys::ESP_OK {
        log::warn!("rtc-heap: not registered ({err})");
        return;
    }
    SIZE.store((hi - lo) as u32, Relaxed);
    note();
    log::info!("rtc-heap: {} B of RTC FAST memory at {lo:#x} for Remote control's TLS (CPU0)", hi - lo);
}

/// Its figures, read on CPU0 (the region's own heap structures are there).
fn note() {
    // SAFETY: plain heap queries for the region's capability, on CPU0.
    let free = unsafe { sys::heap_caps_get_free_size(sys::MALLOC_CAP_RTCRAM) } as u32;
    FREE.store(free, Relaxed);
    LOW.fetch_min(free, Relaxed);
}

/// The calling task owns the region from now on (Remote control's worker,
/// pinned to CPU0).
pub fn set_owner() {
    debug_assert_eq!(core(), 0, "rtc-heap: an owner on CPU1");
    if core() == 0 {
        init();
        // SAFETY: the calling task's handle.
        OWNER.store(unsafe { sys::xTaskGetCurrentTaskHandle() }.cast(), Relaxed);
    }
}

fn is_owner() -> bool {
    let owner = OWNER.load(Relaxed);
    // SAFETY: the calling task's handle.
    !owner.is_null() && core() == 0 && unsafe { sys::xTaskGetCurrentTaskHandle() }.cast() == owner
}

/// Whether `p` is in the region.
pub fn contains(p: *const core::ffi::c_void) -> bool {
    (0x3FF8_0000..0x3FF8_2000).contains(&(p as usize))
}

/// `n * size` zeroed bytes from the region when the owner asks for at least
/// [`MIN_BYTES`], else (or when it is full) null: the caller takes the
/// normal heap.
pub fn calloc(n: usize, size: usize) -> *mut core::ffi::c_void {
    let bytes = n.saturating_mul(size);
    // (`is_owner` checks the core too: in a release build as well.)
    if SIZE.load(Relaxed) == 0 || bytes < MIN_BYTES || !is_owner() {
        return core::ptr::null_mut();
    }
    // Only an allocation that fits: a failed one would fire the heap's
    // failed-allocation callback (`restarts::alloc_failed`), overwriting
    // the last real failure's record with a full private region's. (The
    // margin: the block's own header and alignment.)
    // SAFETY: a query of the region's capability, on CPU0.
    let largest = unsafe { sys::heap_caps_get_largest_free_block(sys::MALLOC_CAP_RTCRAM) };
    let p = if largest >= bytes.saturating_add(16) {
        // SAFETY: an allocation of the region's capability, on CPU0.
        unsafe { sys::heap_caps_calloc(n, size, sys::MALLOC_CAP_RTCRAM) }
    } else {
        core::ptr::null_mut()
    };
    if p.is_null() {
        FELL_BACK.fetch_add(1, Relaxed);
    } else {
        MOVED.fetch_add(bytes as u32, Relaxed);
        note();
    }
    p
}

/// Give back a block of the region, on CPU0. On CPU1 (never expected: its
/// owner is pinned to CPU0) the block is leaked rather than freed there,
/// and counted (`wrong_core`), in a release build too.
pub fn free(p: *mut core::ffi::c_void) {
    debug_assert_eq!(core(), 0, "rtc-heap: a block freed on CPU1");
    if core() != 0 {
        WRONG_CORE.fetch_add(1, Relaxed);
        return;
    }
    // SAFETY: a block `calloc` gave, on CPU0.
    unsafe { sys::heap_caps_free(p) };
    note();
}

/// `/api/status` `heap.rtc`: `{"size","free","low","moved","fell_back","wrong_core"}`,
/// or `null` when the region is not in use.
pub fn status_json() -> String {
    match SIZE.load(Relaxed) {
        0 => "null".into(),
        size => format!(
            r#"{{"size":{size},"free":{},"low":{},"moved":{},"fell_back":{},"wrong_core":{}}}"#,
            FREE.load(Relaxed),
            LOW.load(Relaxed),
            MOVED.load(Relaxed),
            FELL_BACK.load(Relaxed),
            WRONG_CORE.load(Relaxed)
        ),
    }
}
