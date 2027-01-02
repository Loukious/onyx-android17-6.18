# Complete Onyx recovery installer

`Onyx-Complete-<kernel-release>.zip` installs a matching kernel and module set
from recovery. It rebuilds the installed ROM's images on the phone, so compatible
Onyx ROMs can use the same release ZIP. No PC image builder or Docker is needed
to install it. The optional WLAN manager module is unnecessary after installing
this ZIP: the complete package already includes that injection-enabled driver.

## Installation

1. Download the complete ZIP and `SHA256SUMS` from the same release. Verify the
   ZIP's SHA256 before copying it to the phone or using ADB sideload.
2. Boot custom recovery on an unlocked Onyx. Finish any pending ROM OTA and boot
   Android once before returning to recovery. The installed ROM must already
   use AVB flags 3, disabling verification and verity.
3. Make `/metadata` available for checking OTA snapshot state. Recovery must have
   enough temporary RAM working space for image reconstruction and verification.
   Decrypted `/data`, `/cache`, and a USB OTG drive are not required.
4. Select **Install update / ADB sideload** or install the ZIP from storage.
   For sideload, run `adb.exe sideload Onyx-Complete-<kernel-release>.zip` on the PC.
   Keep recovery open until the installer reports success. Reboot afterward.

The installer checks actual free space and partition sizes. It requires temporary
working space equal to four times the total image sizes plus 128 MiB. The exact
requirement is calculated from the installed partitions. Original images are
staged under `/tmp/onyx-install.*/original` as input to reconstruction and for
immediate rollback. No persistent backup is created.

## How it installs

By default the installer works like a ROM update. It leaves the running slot
alone, installs a complete set to the other slot, and switches slots last:

1. Every image is rebuilt and verified first. `vendor_dlkm` and `system_dlkm`
   are sized from their contents, so the ROM's existing partition sizes do not
   matter.
2. The other slot's logical partition table is derived from the running slot's
   table. ROM partitions keep pointing to the same blocks. Only the two driver
   partitions get new blocks, chosen from free space in `super`. Storage left by
   a finished update is reused when no update is pending, as Android's updater
   does. Nothing the running slot uses is written.
3. `dtbo`, `vendor_boot`, `recovery` and `boot` are written to the other slot,
   with copies of the ROM's `init_boot`, `vbmeta`, `vbmeta_system` and
   `vbmeta_vendor` where they exist. That slot is marked unbootable meanwhile.
4. Everything is read back, the running slot is checked again, and only then
   does `bootctl` make the other slot active.

If a step fails, the running slot stays active and unchanged. To return to the
previous kernel later, select the previous slot in recovery or run
`fastboot set_active a` (or `b`). Whatever was in the other slot is replaced.

Flashing or resizing a logical partition in `fastbootd` afterwards copies one
slot's partition table over the other. The other slot then no longer boots, so
install this package again if you want that fallback back.

The installer updates the running slot instead, and says why, when recovery has
no working `bootctl`, firmware such as the modem differs between slots, the
other slot is in use, or `super` lacks free space. Installed partition sizes
then apply. If `vendor_dlkm` is too small, `kheaders` is left out first, then
generic modules the ROM did not ship there. Device drivers and the ROM's own
modules are never left out. If that is still not enough, nothing is written and
the needed and available sizes are shown.

The rest of this document describes updating the running slot unless it
mentions the other slot.

## Images and compatibility

| Active-slot partition | Update |
| --- | --- |
| `boot` | Matching kernel; retain any ROM ramdisk |
| `vendor_boot` | Matching DTB, early/recovery modules and dependencies |
| `recovery` | Retain recovery application and files; replace its kernel/modules where present |
| `dtbo` | Matching Onyx device-tree overlays |
| `system_dlkm` | Replace the ROM's existing compatible module selection |
| `vendor_dlkm` | Complete compiled module catalog, WLAN and external wireless firmware |

Some ROMs put recovery's drivers in `vendor_boot` and have no modules in
`recovery`. This layout is supported only when the vendor ramdisk has a verified
`modules.load.recovery`. The matching recovery load list and drivers are updated
there. ROMs with a separate recovery module directory have that directory
updated as well.

Supported layouts use Android boot/vendor-boot headers 3 or 4, EROFS DLKM images,
flat `lib/modules` directories and verified logical partition storage. Separate
active/inactive storage is supported, as are exact opposite-slot DLKM aliases
on clean Virtual A/B layouts where the active target is read-only and updated
in liblp metadata. Its opposite-slot source may be read-only without the
updated flag.
The shorter partition must map every logical sector to the same physical sector
as the longer partition's prefix. Split/coalesced extents and a resized final
extent are supported. Either slot may have an additional disjoint tail. An active
tail is updated; an inactive tail is left untouched. Updating shared
DLKM blocks also updates the inactive slot's drivers; switching slots does not
restore the old drivers. The installer reports shared storage before rebuilding
images. The release kernel must provide every required ROM driver or a builtin
equivalent. The recorded Onyx 6.6 migration additionally recognizes old ARM64 ELF
modules by their `.modinfo` name and 6.6 vermagic. It uses reviewed 6.18 load
profiles when retiring those drivers; unrelated or unknown modules cause an
abort. Small `system_dlkm` partitions retain their compatible module selection;
the full catalog remains available in `vendor_dlkm`.

Built-in SUSFS packages can retire the exact reviewed SUSFS LKM shipped in the
earlier Balanced 6.18 ROM. Retirement requires the recorded binary hash, ARM64
ELF identity and 6.18 vermagic, and is limited to `vendor_dlkm`. An ordinary load
list, alias or dependency referring to that module causes an abort. This rule
does not change the ROM's driver load profile or permit removal of other unknown
modules. The original image remains available for the same immediate rollback.

After a completed OTA, inactive metadata may still contain a discarded
copy-on-write allocation whose blocks the active layout has reused. Such an
entry is accepted only in the inactive metadata's unflagged `cow` group, with
the exact opposite-slot COW name and a verified updated parent, and only when
the entry is absent from active metadata. The engine rechecks clean snapshot
state and scans live device-mapper names before accepting it.

Inactive `system`, `system_ext`, `vendor`, `product` or `odm` records can also
retain obsolete allocations after a completed Virtual A/B OTA. They are accepted
only when absent from the selected metadata, with a read-only opposite-slot
record, a matching slotted group and an updated current-slot peer. Clean snapshot
state, both active DLKM mappings and the current-slot peer's live mapping are
required. The inactive record and its snapshot mappings must have no live names.
A live inactive allocation, overlap within active metadata, unknown snapshot
state, unmatched DLKM maps or missing runtime evidence still aborts installation.

This is not an installer for every stock or custom Onyx layout. Missing drivers,
unsupported image formats, active snapshots, unproven or partial shared extents,
insufficient capacity in both modes, and locked or AVB-enforced configurations are
rejected before writing partitions. It does not change the size of any partition
in the running slot, patch SELinux policy, or change parallel module loading.
It preserves non-module ROM files, labels, ownership, modes, timestamps,
hardlinks, module options/blocklists and vendor bootconfig. Required kernel
command-line sizes and the external firmware search path are updated.

All six images are rebuilt and verified before the first partition write. The
installer stages and verifies original images in recovery RAM, checks
snapshot/layout state throughout installation, and hashes every written image.
A detected write or readback failure attempts to restore all six originals.
If restoration cannot be verified, keep recovery open and recover using the
temporary original images at the path printed on screen. They are retained only
for the current recovery session. They disappear on reboot or power loss; no
persistent backup is created. Power loss cannot be made transactional by this
installer.
When updating the running slot, `init_boot`, `vbmeta`, inactive-slot boot images
and the ROM's recovery application stay in place. Inactive DLKM drivers change when their blocks are shared with the
active slot as described above. Logical metadata and partition sizes stay in
place. AVB footer hashes/trees are regenerated for the existing disabled-AVB
configuration; they do not carry the ROM maintainer's signature or FEC data.

## Validation and source

The engine has tests for boot formats, CPIO preservation, module migration,
malformed inputs and liblp metadata. Independent AOSP-generated fixtures check
boot headers and logical metadata. Google `avbtool` checks rebuilt hashes and
hashtrees. EROFS tests retain binary xattrs, nanosecond timestamps and hardlinks.
The shell transaction tests cover all six writes, complete rollback and
preflight failures with zero partition writes.

Slot installation is tested against a real Onyx `super` table and 3,000 random
layouts, where an independent ownership map checks that no running-slot block is
touched. Set `ONYX_TEST_LPTOOLS` to AOSP's host tools to have `lpdump` and
`lpunpack` read the written tables and images too. It has not yet been run on a
device.

The corrected layout helper was tested on the global development Onyx on
2026-11-24, installing the unchanged released Linux 6.18.64 Performance payload
over the installed 6.18.63 Balanced kernel. All six writes passed verification;
Android booted with KernelSU root and enforcing SELinux. Independent readbacks
and Google's AVB tool verified the images, and the logical metadata and retained
physical partitions were unchanged. The dormant ordinary-ROM-record cases are
covered by metadata/runtime tests; PixelOS and LineageOS device testing remains
pending.

`kernel.json` binds the payload to exact source, Google GKI and KernelSU Next commits.
`full-recovery.json` binds the release ZIP to its payload and tool provenance.
`SHA256SUMS` inside the ZIP covers its complete inventory. CI recreates the ZIP
from the verified build during release validation, rejecting modified installers
even if someone regenerated the outer checksums.

The ZIP includes its engine/guard source, build scripts, pinned EROFS/compression
source archives, tool checksums, compiler identities and license notices under
`installer-source/`. EROFS utilities are built with musl for static ARM64 use.
AnyKernel's pinned ARM64 `magiskboot` supplies ramdisk compression; BusyBox
supplies recovery shell utilities. Go's standard-library license is included;
the engine has no external Go modules. Original source archive licenses apply
to EROFS, musl, zlib, LZ4 and Zstandard. The guard and engine are GPL-2.0-only.

## Rebuild the installer tools

Normal kernel CI packages the checked-in utilities, so it does not rebuild a
Docker image for each kernel release. To rebuild the EROFS tools on Linux:

```sh
docker build -t onyx-recovery-toolchain tools/recovery-build
mkdir -p /tmp/onyx-recovery-build
docker run --rm --network=none --cpus=2 --user "$(id -u):$(id -g)" \
  -v "$PWD:/source:ro" -v /tmp/onyx-recovery-build:/work \
  onyx-recovery-toolchain bash /source/tools/recovery-build/build.sh
```

`toolchain-packages.tsv` records the Debian compiler/build package versions used
for the shipped C binaries. The base container digest and all dependency source
hashes are pinned; different installed compiler packages may change binary
hashes. `tools/recovery-guard-build.json` records the exact Android Clang identity
and command for the freestanding guard; `build_guard.sh` rebuilds it with `CLANG`.

Use Go **1.25.4** to reproduce the engine:

```sh
cd ci/recovery/engine
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 GOTOOLCHAIN=local \
  go build -trimpath -buildvcs=false -ldflags='-s -w -buildid=' \
  -o ../tools/onyx-recovery .
cd ../../..
python3 ci/recovery/check_tools.py --rebuild-engine
go -C ci/recovery/engine test ./...
python3 -m unittest discover -s ci/tests -v
```

For the external EROFS and Google AVB tests, set `ONYX_TEST_TOOLS` to a directory
containing executable image utilities and `ONYX_TEST_AVBTOOL` to Google's
`avbtool.py`. On x86-64, wrappers may invoke the supplied ARM64 utilities through
`qemu-aarch64`. Run those tests when changing any image-building code or tool.
Update `provenance.json` only after rebuilding changed tooling and completing
these checks. CI verifies the Go binary reproduces exactly with the pinned Go
version, and checks every shipped tool/source checksum.
