#!/system/bin/sh
# Recovery-only installation. Prepare and verify every image before writing any.
set -eu
package=${ONYX_PACKAGE:?}
work=${ONYX_WORK:?}
BB=${ONYX_BUSYBOX:?}
GUARD="$package/tools/recovery-guard"
ENGINE="$package/tools/onyx-recovery"
cd "$package"
say() { printf 'ui_print %s\nui_print\n' "$*" >> "/proc/self/fd/${OUTFD:-1}"; }
die() { say "$*"; exit 1; }
is_block() { [ -b "$1" ]; }
hash() { "$BB" sha256sum "$1" | "$BB" awk '{print $1}'; }
parts='system_dlkm vendor_dlkm dtbo vendor_boot recovery boot'
static_parts='dtbo vendor_boot recovery boot'
# Boot images the kernel package does not change. A new slot needs the ROM's
# own copies; everything else with two slots is firmware and must already match.
extras=vbmeta
mode=
slot_started=0
switch_started=0
write_started=0
completed=0
original_dir="$work/original"

find_partition() {
    suffix=${2:-$slot}
    case "$1" in *dlkm) bases='/dev/block/mapper';; *) bases='/dev/block/by-name /dev/block/bootdevice/by-name';; esac
    found=
    for base in $bases; do
        candidate="$base/$1$suffix"
        if is_block "$candidate"; then
            resolved=$("$BB" readlink -f "$candidate") || return 1
            [ -z "$found" ] || [ "$found" = "$resolved" ] || return 1
            found=$resolved
        fi
    done
    [ -n "$found" ] || return 1
    printf '%s\n' "$found"
}
mapping() {
    case "$1" in
        system_dlkm|vendor_dlkm) "$GUARD" dm "$1$slot" "$2" "$super";;
        *) "$GUARD" block "$2";;
    esac
}
stable_mapping() {
    mapping "$1" "$2" > "$work/$1-current-map.txt" 2>&1 || return 1
    "$BB" cmp -s "$work/$1-map.txt" "$work/$1-current-map.txt"
}
snapshot_clean() { "$GUARD" snapshot > "$work/snapshot-status.txt" 2>&1; }
stable_layout() {
    "$ENGINE" check-layout "$super" "$slot" "$work" > "$work/layout-current.txt" 2>&1 || return 1
    "$BB" cmp -s "$work/layout.txt" "$work/layout-current.txt"
}
lookup() { "$BB" awk -v part="$1" -v field="$2" '$1 == part {print $field}' "$plan"; }
restore_ro() {
    original_ro=$(lookup "$1" 5)
    if [ "$original_ro" = 1 ]; then "$BB" blockdev --setro "$2"; else "$BB" blockdev --setrw "$2"; fi
}
rollback() {
    say 'Installation failed. Restoring all six original images from recovery working space.'
    if ! stable_layout || ! snapshot_clean; then
        say "Partition or OTA state changed. Keep recovery open; temporary originals remain at $original_dir until recovery reboots."
        return 1
    fi
    rollback_failed=0
    for part in $parts; do
        target=$(lookup "$part" 2)
        expected=$(lookup "$part" 4)
        if [ "$(hash "$original_dir/$part.img")" != "$expected" ] || ! stable_mapping "$part" "$target"; then
            rollback_failed=1; continue
        fi
        if ! "$BB" blockdev --setrw "$target"; then rollback_failed=1; continue; fi
        "$BB" dd if="$original_dir/$part.img" of="$target" bs=1048576 conv=fsync 2>/dev/null || rollback_failed=1
        restore_ro "$part" "$target" || rollback_failed=1
        stable_mapping "$part" "$target" || rollback_failed=1
        [ "$(hash "$target")" = "$expected" ] || rollback_failed=1
    done
    "$BB" sync
    if [ "$rollback_failed" = 0 ]; then
        say 'Original images restored and verified.'
        rm -f "$work/retain-originals"
    else
        say "Rollback could not be fully verified. Keep recovery open; temporary originals remain at $original_dir until recovery reboots."
    fi
    return "$rollback_failed"
}
# Slot installation: the running slot is only ever read. The other slot gets a
# complete set, newly allocated driver storage and, last, becomes active.
bctl() { "$BB" timeout 20 "$bootctl" "$@" 2> "$work/bootctl.log"; }
slot_target() { "$BB" awk -v part="$1" -v field="$2" '$1 == part {print $field}' "$work/slot-targets.tsv"; }
engine_reason() { "$BB" tail -n 1 "$1"; }
slot_available() {
    reason=
    : > "$work/slot-targets.tsv"
    bootctl=$(command -v bootctl 2>/dev/null) || { reason='this recovery cannot switch slots (no bootctl)'; return 1; }
    # Not get-number-slots: OrangeFox's extra "boot" link makes it answer 3.
    [ "$(bctl get-suffix "$slot_number")" = "$slot" ] && [ "$(bctl get-suffix "$other_number")" = "$other" ] &&
        [ "$(bctl get-current-slot)" = "$slot_number" ] || {
        reason='the boot control service did not confirm the running slot'; return 1; }
    [ "$(bctl get-active-boot-slot)" = "$slot_number" ] || die 'Another slot is already selected for the next boot. Reboot first, then install.'
    "$ENGINE" slot-check "$super" "$slot" "$work" > "$work/slot-check.txt" 2>&1 || {
        reason=$(engine_reason "$work/slot-check.txt"); return 1; }
    for part in $static_parts $extras; do
        target=$(find_partition "$part" "$other") || { reason="$part$other is missing"; return 1; }
        "$GUARD" block "$target" > "$work/$part-other-map.txt" 2>&1 || { reason="$part$other is in use"; return 1; }
        bytes=$("$BB" blockdev --getsize64 "$target") || { reason="cannot read the size of $part$other"; return 1; }
        [ "$bytes" = "$(lookup "$part" 3)" ] || { reason="$part has different sizes in each slot"; return 1; }
        original_ro=$("$BB" blockdev --getro "$target") || { reason="cannot read the write state of $part$other"; return 1; }
        printf '%s\t%s\t%s\t%s\n' "$part" "$target" "$bytes" "$original_ro" >> "$work/slot-targets.tsv"
    done
    say 'Comparing the firmware in both slots.'
    compared=' '
    for base in /dev/block/by-name /dev/block/bootdevice/by-name; do
        for source in "$base"/*"$slot"; do
            is_block "$source" || continue
            part=$("$BB" basename "$source" "$slot")
            case " $static_parts $extras $compared " in *" $part "*) continue;; esac
            compared="$compared$part "
            is_block "$base/$part$other" || { reason="firmware $part exists in one slot only"; return 1; }
            "$BB" cmp -s "$source" "$base/$part$other" || { reason="firmware $part differs between slots"; return 1; }
        done
    done
}
show_log() { "$BB" tail -n 8 "$1" | while IFS= read -r line; do say "$line"; done; }
write_slot_image() {
    target=$(slot_target "$1" 2)
    [ "$(find_partition "$1" "$other")" = "$target" ] || die "Partition target changed: $1$other"
    "$GUARD" block "$target" > "$work/$1-other-current-map.txt" 2>&1 || die "Partition is in use: $1$other"
    "$BB" cmp -s "$work/$1-other-map.txt" "$work/$1-other-current-map.txt" || die "Partition mapping changed: $1$other"
    say "Writing and verifying $1$other."
    "$BB" blockdev --setrw "$target" || die "Cannot make $1$other writable."
    written=0
    "$BB" dd if="$2" of="$target" bs=1048576 conv=fsync 2>/dev/null && "$BB" blockdev --flushbufs "$target" && written=1
    if [ "$(slot_target "$1" 4)" = 1 ]; then "$BB" blockdev --setro "$target" || die 'Cannot restore block write state.'; fi
    [ "$written" = 1 ] || die "Write failed: $1$other"
    [ "$(hash "$target")" = "$3" ] || die "Readback verification failed: $1$other"
}
verify_running_slot() {
    for part in $parts $extras; do
        target=$(lookup "$part" 2)
        stable_mapping "$part" "$target" || die "Partition mapping changed: $part$slot"
        [ "$(hash "$target")" = "$(lookup "$part" 4)" ] || die "Partition contents changed: $part$slot"
    done
}
install_slot() {
    [ "$(getprop ro.boot.slot_suffix)" = "$slot" ] || die 'Active slot changed before installation.'
    [ "$(bctl get-active-boot-slot)" = "$slot_number" ] || die 'Another slot is already selected for the next boot.'
    snapshot_clean || die 'OTA state changed before installation; no partition was written.'
    verify_running_slot
    bctl set-slot-as-unbootable "$other_number" >/dev/null || die 'Cannot prepare the other slot; no partition was written.'
    slot_started=1
    for part in $extras; do write_slot_image "$part" "$original_dir/$part.img" "$(lookup "$part" 4)"; done
    for part in $static_parts; do
        write_slot_image "$part" "$work/prepared/$part.img" "$("$BB" awk -v part="$part" '$1 == part {print $3}' "$work/prepared/prepared.tsv")"
    done
    say "Writing and verifying the driver partitions of slot $other."
    super_ro=$("$BB" blockdev --getro "$super") || die 'Cannot read block write state.'
    "$BB" blockdev --setrw "$super" || die 'Cannot make super writable.'
    applied=0
    "$ENGINE" slot-apply "$super" "$slot" "$work/prepared" "$work/slot-plan.txt" > "$work/slot-apply.txt" 2>&1 && applied=1
    if [ "$super_ro" = 1 ]; then "$BB" blockdev --setro "$super" || die 'Cannot restore block write state.'; fi
    [ "$applied" = 1 ] || { show_log "$work/slot-apply.txt"; die 'Writing the driver partitions failed.'; }
    "$BB" sync
    snapshot_clean || die 'OTA state changed during installation.'
    verify_running_slot
    switch_started=1
    bctl set-active-boot-slot "$other_number" >/dev/null || die 'Cannot make the new slot active.'
    [ "$(bctl get-active-boot-slot)" = "$other_number" ] || die 'The new slot did not become active.'
    completed=1
    say "Kernel, WLAN, all modules and recovery modules installed on slot $other."
    say "Slot $slot still has your previous kernel. To go back, select slot $slot in recovery, or run: fastboot set_active ${slot#_}"
    say 'Installation verified. Reboot when ready.'
}
abandon_slot() {
    if [ "$switch_started" = 1 ]; then bctl set-active-boot-slot "$slot_number" >/dev/null || true; fi
    if [ "$(bctl get-active-boot-slot)" = "$slot_number" ]; then
        bctl set-slot-as-unbootable "$other_number" >/dev/null || true
        say "Installation failed. Slot $slot was not changed and remains active; slot $other is incomplete and will not be used."
    else
        say "Installation failed and the active slot could not be confirmed. Before rebooting, select slot $slot in recovery."
    fi
}
finish() {
    result=$?
    trap - EXIT HUP INT TERM
    if [ "$slot_started" = 1 ] && [ "$completed" != 1 ]; then
        abandon_slot
        result=1
    fi
    if [ "$write_started" = 1 ] && [ "$completed" != 1 ]; then
        rollback || true
        result=1
    fi
    exit "$result"
}
trap finish EXIT
trap 'exit 130' HUP INT TERM

say 'Checking Onyx recovery, active slot and OTA state.'
[ "${ONYX_GUARD_ACTIVE:-}" = 1 ] || die 'Start this installer through the recovery ZIP entry.'
"$BB" sha256sum -c SHA256SUMS >/dev/null 2>&1 || die 'Package checksum verification failed.'
[ "$(getprop ro.product.device)" = onyx ] || [ "$(getprop ro.vendor.product.device)" = onyx ] || die 'This package supports Onyx only.'
# Xiaomi recovery can omit flash.locked and vbmeta.device_state. AVB orange
# is the bootloader's explicit unlocked report; secureboot describes firmware.
flash_locked=$(getprop ro.boot.flash.locked)
vbmeta_state=$(getprop ro.boot.vbmeta.device_state)
verified_state=$(getprop ro.boot.verifiedbootstate)
case "$flash_locked:$vbmeta_state:$verified_state" in
    1:*|*:locked:*|*:*:green|*:*:yellow|*:*:red)
        die 'An unlocked bootloader is required.';;
esac
case "$flash_locked" in ''|0) ;; *) die 'Unknown bootloader lock state.';; esac
case "$vbmeta_state" in ''|unlocked) ;; *) die 'Unknown vbmeta device state.';; esac
case "$verified_state" in ''|orange) ;; *) die 'Unknown verified boot state.';; esac
[ "$flash_locked" = 0 ] || [ "$vbmeta_state" = unlocked ] ||
    [ "$verified_state" = orange ] || die 'Cannot establish that the bootloader is unlocked.'

if ps -A 2>/dev/null | "$BB" grep -q '[z]ygote'; then die 'Install this ZIP from recovery.'; fi
slot=$(getprop ro.boot.slot_suffix)
case "$slot" in
    _a) other=_b; slot_number=0; other_number=1;;
    _b) other=_a; slot_number=1; other_number=0;;
    *) die 'Cannot determine the active A/B slot.';;
esac
super=
for base in /dev/block/by-name /dev/block/bootdevice/by-name; do
    if is_block "$base/super"; then super=$("$BB" readlink -f "$base/super"); break; fi
done
[ -n "$super" ] || die 'Physical super partition is unavailable.'
snapshot_clean || die 'Finish the pending OTA and boot Android before installing; snapshot state is not clean.'
plan="$work/install-plan.tsv"
: > "$plan"
required_bytes=0
for part in init_boot vbmeta_system vbmeta_vendor; do
    if find_partition "$part" >/dev/null; then extras="$extras $part"; fi
done
for part in $parts $extras; do
    target=$(find_partition "$part") || die "Missing or ambiguous active-slot partition: $part"
    # DLKM files are not needed after recovery has loaded its own ramdisk modules.
    # Unmount their aliases before requiring an unmounted, linear mapping.
    case "$part" in *dlkm)
        while read -r source mountpoint remainder; do
            case "$source" in /dev/*)
                resolved=$("$BB" readlink -f "$source" 2>/dev/null || true)
                if [ "$resolved" = "$target" ]; then "$BB" umount "$mountpoint" || die "Cannot unmount $mountpoint"; fi
            ;; esac
        done < /proc/mounts
    ;; esac
    mapping "$part" "$target" > "$work/$part-map.txt" 2>&1 || die "Unsupported or mounted partition mapping: $part"
    bytes=$("$BB" blockdev --getsize64 "$target") || die "Cannot read size of $part"
    case "$bytes" in ''|*[!0-9]*) die 'Invalid partition size.';; esac
    [ "$bytes" -gt 0 ] && [ "$bytes" -le 1073741824 ] || die "Unsupported partition size: $part"
    original_ro=$("$BB" blockdev --getro "$target") || die 'Cannot read block write state.'
    case "$original_ro" in 0|1) ;; *) die 'Unknown block write state.';; esac
    if "$BB" awk -v target="$target" '$2 == target {found=1} END {exit !found}' "$plan"; then die 'Partition targets overlap.'; fi
    expected=$(hash "$target") || die "Cannot hash $part"
    printf '%s\t%s\t%s\t%s\t%s\n' "$part" "$target" "$bytes" "$expected" "$original_ro" >> "$plan"
    required_bytes=$((required_bytes + bytes))
done
if slot_available; then
    mode=slot
    say "Installing to slot $other. Slot $slot keeps your current kernel; anything in slot $other is replaced."
else
    mode=inplace
    say "Cannot use the other slot: $reason."
fi
check_inplace_layout() {
    say 'Updating the running slot instead.'
    "$ENGINE" check-layout "$super" "$slot" "$work" > "$work/layout.txt" 2>&1 || {
        "$BB" cat "$work/layout.txt" | while IFS= read -r line; do say "$line"; done
        die 'The logical partition layout cannot be updated safely by this package.'
    }
    while IFS= read -r line; do
        case "$line" in 'Exact opposite-slot DLKM aliases:'*)
            say 'DLKM storage is shared across slots. This install also updates inactive-slot drivers.';;
        esac
    done < "$work/layout.txt"
}
[ "$mode" = slot ] || check_inplace_layout

# The image engine requires the installed images as its reconstruction input.
# Stage them in temporary recovery working space; no persistent backup is made.
available=$("$BB" df -Pk "$work" | "$BB" awk 'NR == 2 {print $4}')
case "$available" in ''|*[!0-9]*) die 'Cannot measure recovery working space.';; esac
[ "$available" -ge $((required_bytes * 4 / 1024 + 131072)) ] || die 'Recovery has insufficient working space to rebuild and verify the images.'
mkdir -m 0700 "$original_dir"
printf '%s\n' "$slot" > "$original_dir/slot"
cp "$plan" "$original_dir/install-plan.tsv"
cp "$package/kernel.json" "$original_dir/kernel.json"
say 'Reading and verifying installed images in temporary recovery working space.'
for part in $parts $extras; do
    target=$(lookup "$part" 2)
    expected=$(lookup "$part" 4)
    "$BB" dd if="$target" of="$original_dir/$part.img" bs=1048576 conv=fsync 2>/dev/null || die "Image staging failed: $part"
    [ "$(hash "$original_dir/$part.img")" = "$expected" ] || die "Staged image verification failed: $part"
done
"$BB" sync
snapshot_clean || die 'OTA state changed while staging images; no partition was written.'
say 'Rebuilding the kernel, drivers and recovery using the installed ROM configuration.'
prepare_images() {
    rm -rf "$work/prepared" "$work/repack"
    "$ENGINE" "$1" "$package" "$original_dir" "$work/prepared" "$work/repack" > "$original_dir/repack.log" 2>&1 || {
        show_log "$original_dir/repack.log"
        die 'Image preparation failed; no partition was written.'
    }
    "$BB" grep 'left out' "$original_dir/repack.log" | while IFS= read -r line; do say "$line"; done
}
if [ "$mode" = slot ]; then
    prepare_images prepare-slot
    if ! "$ENGINE" slot-plan "$super" "$slot" "$work/prepared" > "$work/slot-plan.txt" 2> "$work/slot-plan.log"; then
        mode=inplace
        say "Cannot use the other slot: $(engine_reason "$work/slot-plan.log")."
        check_inplace_layout
    fi
fi
[ "$mode" = slot ] || prepare_images prepare
cp "$work/prepared/prepared.json" "$original_dir/prepared.json"
seen=' '
count=0
while read -r part bytes expected original extra; do
    [ -z "$extra" ] || die 'Invalid prepared image manifest.'
    case " $parts " in *" $part "*) ;; *) die 'Unknown prepared image.';; esac
    case "$seen" in *" $part "*) die 'Duplicate prepared image.';; esac
    seen="$seen$part "
    case "$mode:$part" in
        slot:*dlkm) ;; # Sized from its contents; the slot plan checks it.
        *) [ "$bytes" = "$(lookup "$part" 3)" ] || die "Prepared partition size changed: $part";;
    esac
    [ "$original" = "$(lookup "$part" 4)" ] || die "Prepared image used a different baseline: $part"
    [ "$(hash "$work/prepared/$part.img")" = "$expected" ] || die "Prepared image hash mismatch: $part"
    count=$((count+1))
done < "$work/prepared/prepared.tsv"
[ "$count" = 6 ] || die 'Six matched prepared images are required.'
if [ "$mode" = slot ]; then
    install_slot
    exit 0
fi
[ "$(getprop ro.boot.slot_suffix)" = "$slot" ] || die 'Active slot changed before installation.'
snapshot_clean || die 'OTA state changed before installation; no partition was written.'
stable_layout || die 'Logical partition metadata changed before installation.'
for part in $parts $extras; do
    target=$(lookup "$part" 2)
    stable_mapping "$part" "$target" || die "Partition mapping changed before installation: $part"
    [ "$(hash "$target")" = "$(lookup "$part" 4)" ] || die "Partition contents changed before installation: $part"
done

: > "$work/retain-originals"
write_started=1
for part in $parts; do
    [ "$(getprop ro.boot.slot_suffix)" = "$slot" ] || die 'Active slot changed during installation.'
    snapshot_clean || die 'OTA state changed during installation.'
    stable_layout || die 'Logical partition metadata changed during installation.'
    target=$(find_partition "$part") || die "Partition disappeared: $part"
    [ "$target" = "$(lookup "$part" 2)" ] || die 'Partition target changed.'
    stable_mapping "$part" "$target" || die "Partition mapping changed: $part"
    expected=$("$BB" awk -v part="$part" '$1 == part {print $3}' "$work/prepared/prepared.tsv")
    [ "$(hash "$work/prepared/$part.img")" = "$expected" ] || die 'Prepared image changed before writing.'
    say "Writing and verifying $part$slot."
    "$BB" blockdev --setrw "$target" || die "Cannot make $part writable."
    "$BB" dd if="$work/prepared/$part.img" of="$target" bs=1048576 conv=fsync 2>/dev/null || die "Write failed: $part"
    restore_ro "$part" "$target" || die 'Cannot restore block write state.'
    stable_mapping "$part" "$target" || die "Partition mapping changed after writing: $part"
    [ "$(hash "$target")" = "$expected" ] || die "Readback verification failed: $part"
done
"$BB" sync
completed=1
rm -f "$work/retain-originals"
say "Kernel, WLAN, all modules and recovery modules installed on $slot."
say 'Installation verified. No persistent backup was created. Reboot when ready.'
