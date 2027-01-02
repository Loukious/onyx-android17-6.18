# Onyx — Android 17 / Linux 6.18

Telegram: [Android ROM and kernel announcements](https://t.me/LoukiousAndroid)

This repository contains the complete POCO F7 (Onyx/SM8735) module port and a
reproducible GKI build recipe. It tracks Google's `android17-6.18-lts` branch
and tracks the official **KernelSU Next `dev` branch through a verified source lock**.
The current integration uses the synchronized
[`pershoot/KernelSU-Next` `dev-susfs` fork](https://github.com/pershoot/KernelSU-Next/tree/dev-susfs)
with built-in **SUSFS v2.4.0** from WildKernels' Android 17 / 6.18 integration.

Releases contain [one kernel](port/features/README.md) with matched
modules, installers and independently locked KernelSU Next and SUSFS inputs. A
Performance profile with different tuning defaults can still be built locally. The recipe compiles SUSFS into the kernel and needs no SUSFS
loader addon ZIP. A compatible optional
[configuration module](https://github.com/sidex15/susfs4ksu-module/releases)
can supply hiding rules.

As of **2026-11-19**, this built-in SUSFS candidate has passed source and host
verification. Its new kernel has not yet been compiled or validated on the phone.
The hardware results linked below describe earlier image sets.

The [6.18.63 runtime regression](port/kernel-runtime-regression.md) documents
the IPA/modem crashes, the IOMMU and FunctionFS corrections, and the Fixed4
boot, USB and network validation.

Experimental [Onyx Wonder/AWDL bring-up](port/wonder-awdl.md) connects Google's
6.18 Wonder core to the existing Qualcomm injection and monitor paths. The
expanded transport, scheduler and PPDU host regressions pass, and Wonder plus
the complete QCACLD driver compile against matching 6.18.63 inputs. A default-off
20 MHz STA dwell probe adds firmware-event channel ownership and bounded raw TX;
normal off-channel STA coexistence remains unsupported. Onyx and a controlled
receiver must establish radio behavior before Apple interoperability testing.

The current Onyx recipe uses Linux **6.18.63** with **390 vendor modules** and
**11 native wireless modules**,
**37 additional native GKI modules** for CAN, USB adapters and network facilities,
and **16 wireless firmware files** with their redistribution notices and matching
ATH source. The module snapshot reproduces **4,978 files** from pinned imports
and reviewed patches. See [NetHunter and CAN support](https://github.com/Loukious/onyx-android17-6.18/blob/android17-6.18-lts/port/nethunter-can.md).

The historical **2026-11-04** checkpoint, source `c683c79`, used **391 platform
modules** and **471 matched modules**. That image set passed Android, KernelSU Next
root, audio, enforcing SELinux and partition-identity checks on the global POCO
F7 used for development. It includes native WALT and Qualcomm low-power idle,
Gunyah transport and HVC lifetime fixes, battery/IOMMU diagnostics, and
block-backed MTD kernel/pmsg archival. New catalog additions and freshly built
images require their own build, packaging and device validation.

The device target is **Onyx / SM8735**. Android and Geekbench report the platform
name `sun`; the device-tree recipe includes Tuna and Tuna7 with the Onyx overlay.
Both trees pass offline checks. Hardware testing covers the development phone,
not every phone or board revision using those names. China-only notification LED
support and other unconfirmed hardware remain outside the target scope.

Battery aggregation and firmware console availability remain unresolved optional
diagnostics. Automatic block2mtd attachment requires the saved ROM policy change;
Wi-Fi concurrent-channel ROM work is also pending. Broad peripheral, suspend,
power and endurance validation remains. See [current device validation summary](https://github.com/Loukious/onyx-android17-6.18/blob/android17-6.18-lts/validation/onyx-runtime-summary-20261104.md) and [remaining module inventory](https://github.com/Loukious/onyx-android17-6.18/blob/android17-6.18-lts/validation/remaining_391_modules/priorities.md). A new upstream or KernelSU Next build
requires device validation even when its automated build checks pass.

## Branch layout

- [`ci`](https://github.com/Loukious/onyx-android17-6.18/tree/ci) is the default
  branch and contains only workflows, automation, and documentation.
- [`android17-6.18-lts`](https://github.com/Loukious/onyx-android17-6.18/tree/android17-6.18-lts)
  contains the complete GKI source in `common/`, modified modules in `modules/`,
  and the pinned recipe/patches in `port/`. It contains no workflows.
- `upstream/` branches are proposed updates to the source branch. Builds run
  from `ci` and attach their status to the selected source commit and its PR.

## Source layout

On the source branch:

- `common/` contains the complete pinned upstream GKI with the required common
  fixes applied. CI independently recreates and verifies every source file,
  executable bit and symlink before building.
- `modules/` contains all 4,978 materialized, modified source/build files used
  by the module port, including WLAN, IPA, Bluetooth, graphics, audio, camera,
  charging, PMIC/SPMI, clocks, USB and the remaining device driver groups.
- `port/imports.json` records the exact original repositories, commits and Git
  blobs; `port/patches/` stores the complete adaptation series. `port/stage.py`
  reproduces the module tree from these inputs. CI compares it against the
  committed snapshot, so omitted or changed sources fail the build.
- `port/common-patches/` contains required GKI-source corrections. They are
  applied for every build, separately from the optional QDSS diagnostic logs.
- `port/devicetrees/`, configuration fragments and `modules.json` preserve the
  complete device-tree corrections, module options and expected output set.

On the CI branch, `ci/` and `.github/workflows/` provide upstream detection,
patch replay, hosted builds, artifact checks, automatic source promotion and releases.

The stable 6.6 repository and development logs are maintained separately.
Vendor sources keep their original copyright and license notices; see COPYING.

## Automated updates and builds

The tracker runs daily at 05:00 UTC or through **Run workflow**. It checks
Google's LTS branch, official KernelSU Next dev and the synchronized `dev-susfs`
fork. A new kernel revision produces an
`upstream/` branch with updated common pins, private-header blob imports,
patch hashes and the complete module snapshot. Exact patch replay is required;
an upstream conflict fails the update without changing the accepted source branch.
Already integrated CoreSight fixes are excluded from the effective patch.

The tracker opens a pull request and explicitly dispatches its complete build
(GitHub's default token does not trigger a workflow from its own push).
Successful updates automatically fast-forward `android17-6.18-lts` to the exact
tested source commit, merging the update PR. A concurrent change to the source
branch stops promotion until a new candidate has been rebuilt. The source
branch remains pinned and reproducible. A compatible KernelSU fork update rebuilds
the accepted kernel without changing its GKI source. Successful accepted-source
builds publish their verified artifacts before recording their exact revisions,
so unchanged released inputs do not cause daily rebuilds. The daily tracker also
rebuilds manual source-branch changes, checking out the exact detected commit.
Active and successful builds for the same detected inputs are deduplicated.
Failed or cancelled builds can retry up to three times; further automatic attempts
require changed inputs. Manual workflow runs remain available for source repairs.
The tracker selects an exact `dev-susfs` commit only after proving that it contains
the latest detected official dev commit. If the fork has not incorporated an
official update, the current built-in pin is retained while GKI/source updates can
continue. The lock records both commits; Manager-facing version and tag metadata
come from the official base. WildKernels' SUSFS source and local 6.18 adaptations
are pinned separately in `port/features/lock.json`. Branch tips advancing during
compilation cannot change these inputs. The build must pass before publication.

Builds use standard `ubuntu-24.04` GitHub-hosted runners with build dependencies,
swap, persistent compilation caches, artifact and ABI uploads. The 6.18 build uses pinned Android Kleaf/Clang/Rust instead of the
6.6 build script. Build parallelism follows the runner's available CPUs (up to
four), with 3,000 MB reserved for the OS.
Runner cleanup must leave at least 55 GiB free before source sync; bounded
swap allocation fails visibly if space is unavailable. No persistent secrets
are needed. Repository Actions must be allowed to create pull requests.

Every build includes GKI, all 390 vendor and 11 native wireless modules, the native GKI archive,
the exact KernelSU fork source archive and built-in SUSFS inputs, both device-tree
variants, wireless firmware
with licenses/source, import CRC verification, input hashes and logs. Download
the complete GKI/module archive and `SHA256SUMS` from the build artifacts or release.
Actions stores separate ABI files under `kernel-abi/`; releases expose those files
individually. Releases also include AnyKernel3 and internal WLAN installer ZIPs;
see the installation scope below.
CI does not flash devices.

Successful ordinary builds of accepted source automatically create a GitHub
release. A successful upstream candidate is first fast-forwarded to the exact
tested commit, then released; promotion does not wait for a manual PR merge.
The release job independently rechecks the downloaded archive, complete named
module inventory, hashes, matching ABI/vermagic, KernelSU Next configuration/source,
  both device trees and exact source/GKI/KernelSU Next revisions. Failed builds, changed
source heads and diagnostic or other manual candidate refs are excluded.

Tags have the form `gki-6.18.N-s<SOURCE12>-k<KSU12>` and point to the built
source commit. All assets upload to a draft first; CI verifies the uploaded
inventory, sizes and available server SHA256 digests before publishing. Upload
failure leaves an unpublished draft that a subsequent successful build can
recover. Existing complete releases are preserved. `release.json` binds the
assets to the exact build run and attempt. Artifact names include the build
attempt, so a complete rerun can upload fresh outputs and a release-only rerun
reuses the original successful build's artifact and verification. Promotion and
release share one serial job group; the accepted head is checked again immediately
before publication, preventing an older upload from becoming Latest afterward.
These automatic releases establish
build verification; hardware validation remains a separate step.

The publisher retains the release ID returned by draft creation and uses that
ID for uploads, verification and publication. A new draft need not be visible
through its tag or the release listing. Upload retries reuse assets whose size
and server digest already match, and replace incomplete uploads within that draft.
When a build succeeds but publication fails, run **Recover a verified GKI
release** on `ci` with the original `build_run_id` and `build_attempt`. It uses
the original immutable artifact and current publication code without rebuilding.

Each release summarizes the Google common commits since the preceding published
GKI release, with area counts, linked commit subjects and the complete Google log
range. A release using the same Google revision says that explicitly.

The tracker also detects older build state without a published-release tag and
dispatches one migration build. Accepted input state is written only after the
release is published or an existing complete release is confirmed.

## Build the ROM kernel from source

The [ROM source-build manifest branch](https://github.com/Loukious/local_manifests_onyx/tree/evolution-cnb-konoha618) of
[`local_manifests_onyx`](https://github.com/Loukious/local_manifests_onyx/tree/evolution-cnb-konoha618)
syncs this source branch to `kernel/platform/kernel-6.18`. Apply the matching
[`crdroid_onyx_patches`](https://github.com/Loukious/crdroid_onyx_patches/tree/evolution-cnb-konoha618)
branch, then run the normal ROM build. `port/rom/BoardConfig.mk` connects Lineage's
Kleaf path to `port/rom/build.py`; it compiles GKI, every platform/native module
and the device trees from the verified source recipe. Android packages the boot
images and DLKM partitions from that single build. Userspace headers are generated
from the same synced GKI/module source. No release Image or module binaries are
downloaded for this route. KernelSU Next and built-in SUSFS use their exact
committed source locks for each build. A ROM built from this recipe includes the
SUSFS kernel implementation without a separate loader module. Users can install
a compatible optional configuration module to manage hiding rules.

The device product also inherits `port/rom/firmware.mk`, which installs all 16
USB Wi-Fi firmware files under `/vendor/firmware` with their original request
names. Onyx's existing sysfs firmware fallback and ueventd search paths load them.
Their licenses, manifest and matching ATH firmware source are included under
`/vendor/etc/firmware-notices/onyx-usb-wifi`. The ROM's ODM firmware remains intact.

Local kernel objects persist under
`out/target/product/onyx/obj/KERNEL_BAZEL_OUT/kleaf-cache`. Kleaf's supported
`--config=local --cache_dir=...` mode reuses unchanged compilation outputs; source,
configuration and ABI checks still run. The GitHub build also preserves Bazel
action records and their outputs, so a fresh runner can reuse content-checked
results despite new checkout timestamps. It restores and saves these caches
with keys separated by toolchain/configuration and diagnostic
mode. This is incremental compilation, not reuse of a previously released kernel.
A cold build still performs full compilation. Cache timings depend on what changed.

For standalone builds, pass `--cache-dir /path/to/persistent/kleaf-cache` to
`port/build.py`. ROM builds enable it automatically. Resource defaults are 12 jobs
and 20000 MB for Kleaf; override `TARGET_KERNEL_PORT_JOBS` and
`TARGET_KERNEL_PORT_MEMORY_MB` in the device configuration when needed.
`KERNEL_OBJ/onyx-source-build.json` records source revisions, KernelSU Next, module
inventory, validation results and output hashes for the ROM being packaged.

## Install a release

[GitHub releases](https://github.com/Loukious/onyx-android17-6.18/releases) include:

- **`Onyx-GKI-6.18-Full-Recovery-Installer-<date>-<time>.zip`**: the normal way to
  install. It adds the kernel, matching modules and device trees to your current ROM.
- `Onyx-GKI-6.18-AnyKernel3-…zip`: kernel only. It needs the same build's modules
  to be installed already.
- `Onyx-NetHunter-Internal-WiFi-KSU-Module-…zip` and
  `Onyx-NetHunter-External-WiFi-KSU-Module-…zip`: optional KernelSU Next/Magisk modules
  for monitor mode, frame injection and USB Wi-Fi adapters.
- `Onyx-GKI-6.18-ROM-Integration-…tar.gz`: complete outputs for ROM builders; not flashable.
- `SHA256SUMS` and `release.json`: checksums and exact build inputs.

### Install with the recovery ZIP

Flash it in a custom recovery such as OrangeFox, or with `adb sideload`. When it can, it
installs to the slot you are not using, sizes the driver partitions to fit, and switches
slots last, so your current system stays as a fallback. Otherwise it says why and updates
the slot in use after backing it up. Anything it does not recognise stops it before
writing. See the [installer guide](https://github.com/Loukious/onyx-android17-6.18/blob/ci/ci/recovery/README.md).

Afterwards, avoid flashing or resizing logical partitions in `fastbootd`: that can
overwrite the other slot's partition table and remove the fallback.

### Update an existing matched 6.18 installation

1. Download the two ZIPs and `SHA256SUMS` from the same release. Verify each ZIP,
   for example `sha256sum *AnyKernel3*.zip`, against its checksum entry.
2. On an unlocked Onyx already running Android 17 / 6.18 with the same KMI
   generation, open custom recovery and mount the target ROM's system/vendor
   DLKM partitions read-only. Flash the AnyKernel3 ZIP. It checks the active boot
   kernel generation and every accessible target DLKM and early vendor-ramdisk
   module's imported symbol CRCs before updating the active `boot` partition.
   An incompatible or unavailable module set aborts installation before flashing.
3. Boot Android. To install the optional WLAN package, select its ZIP inside
   KernelSU Next or Magisk, then reboot. It requires the exact running kernel release,
   checks the driver payload, waits for dependencies and preserves Wi-Fi's on/off
   state. Failed replacement attempts reload the original driver where possible;
   removing the module and rebooting restores the ROM's normal driver loading.

The WLAN ZIP contains the same injection-enabled driver as the complete build
archive. A ROM already shipping that driver does not need a second copy.
The source-build Onyx profile supplies the three coexistence options through
`vendor_dlkm/lib/modules/modules.options`, so native WLAN loading needs no
KernelSU Next WLAN manager. A matched driver-only `vendor_dlkm` fastbootd update
passed reboot and Wi-Fi checks; see the [native installation results](validation/wlan-native-fastboot-20261112.md).
Installer checks and automated build verification do not establish that a new
kernel release has passed device testing.

See [WCN7750 monitor injection testing](port/wlan-test/README.md) for supported
data/control frames, radiotap options, firmware limits and temporary module
replacement with an original-driver restore path.

### Keep Android Wi-Fi connected during monitor use

The internal WCN7750 driver includes experimental STA/monitor coexistence. It
is disabled by default; load the matching module with `sta_monitor_coexist=1`
to opt in. The parameter is read-only after loading. Replacing the module still
requires Android's Wi-Fi framework to shut down and release the old driver.
Once connected, Android keeps its normal STA/HAL active while a separate `mon0`
shares the same radio. This requires exactly one connected STA with one active
link and the same full channel definition, including bandwidth and center
frequencies. An identical definition or a compatible narrower same-primary
request leaves the full live channel unchanged. Incompatible width, center or
puncturing requests are rejected without disconnecting Android. Reopening a
shared monitor clears the old receive pause when arming the new generation;
failed monitor opens return a Linux error instead of false success.

A request for a different supported primary channel hands the radio to the
monitor: Android disconnects, while `mon0`, its ifindex and open capture remain
in place. Exclusive targets are enabled 2.4/5 GHz channels with 20/40/80 MHz
bandwidth, without DFS, passive-only operation, puncturing or a second center.
Unsupported targets, including 6 GHz, are rejected before disconnecting Android.
While exclusive, Android scans and new connections cannot run. Closing the
monitor releases the radio and resumes any still-valid deferred Android
scheduled scan (PNO), allowing Android to reconnect. The internal radio does
not provide two independent channels at once.

Device testing passed a channel 52/80 MHz to channel 1/20 MHz handoff while
retaining the same monitor interface and capture process. Android rejoined
about two seconds after monitor teardown. Known-PIN WPS passed both after
handoff and against a different BSSID on the shared channel; the shared-channel
run received all 1,410 Android connectivity-check pings. This exact driver
also passed a 35-minute post-teardown stability observation without rebooting
or reporting a critical kernel fault.

The Kali chroot must have `/dev` mounted. Use a Bully build with native ACK
reception, channel preservation, per-packet FCS handling and early-reply
retention; that build needs no wrapper or compatibility preload. Capture
availability and metadata differ between RAW, firmware management and bounded
EAPOL copies. See the [setup, limits and runtime results](port/wlan-test/README.md#keep-android-wi-fi-connected).

### Run a Kali hostapd AP with a monitor

Patch 0252 adds a separate experimental AP/monitor option. Bounded device
checks passed with a WPA2 client on channel 5 at 20 MHz. Load the matched module
with
`ap_monitor_coexist=1`; it is disabled by default and read-only after loading.
The existing `sta_monitor_coexist=1` can also be supplied to enable the
alternative STA workflow. Those two flags alone do not enable connected STA+AP+MON
operation.

This path uses Kali hostapd with an ordinary nl80211 AP interface. Fully stop
Android Wi-Fi management and background/scheduled scanning first. Start
hostapd, wait for the AP to become ready, then create and raise `mon0`. One real,
non-MLO AP owns the complete channel definition: enabled non-DFS 2.4/5 GHz,
20/40/80 MHz, matching primary and center frequencies, no second segment and
no puncturing. An unequal monitor retune or user-requested AP channel switch
returns busy; close the monitor before reconfiguring the AP.

Closing and deleting `mon0` releases its resources while hostapd retains the
AP. Both share airtime and radio resources, so capture and injection can affect
client throughput and latency. Android hotspot integration and seamless
recovery across a Wi-Fi subsystem restart are outside this mode. See the
[AP setup, device results and capture limits](port/wlan-test/README.md#run-a-kali-hostapd-ap-with-mon0).

### Keep Android Wi-Fi connected with a Kali AP and monitor

Patch 0253 adds experimental STA/AP/monitor coexistence behind the separate
`sta_ap_monitor_coexist=1` module parameter. It is disabled by default and
read-only after loading. The two existing coexistence parameters can remain
enabled for their alternative workflows; a plain STA/monitor session retains
its existing airmon station-preservation behavior. The triple path uses an
ordinary Kali hostapd nl80211 AP alongside Android's connected station and a
separate monitor. Module replacement still requires releasing the old driver
before reconnecting Android.

Admission requires exactly one stable, connected non-MLO station and one ready
non-MLO AP on the same physical radio and complete channel definition. Driver
admission limits are enabled non-DFS 2.4/5 GHz at 20/40/80 MHz, with matching
primary and center frequencies, no second segment and no puncturing. These
limits are broader than the device checks below. The AP remains the monitor's
channel and transmit-power owner; the connected station is tracked separately.
The monitor cannot hand off to an exclusive channel in this mode.

The three visible interfaces also need capacity for a private native injection
helper. Preflight checks firmware-granted vdev limits and free IDs, peer space,
beacon capacity and the required firmware services before monitor creation,
monitor open and helper creation. Allocated but down or deleting interfaces
still consume capacity. These checks do not reserve resources; normal native
allocation and generation checks remain authoritative.

Both real owners retain on-channel management admission. Scanning, off-channel
work, competing connections and user-requested retunes are blocked while the
AP lease is held. Owner disconnect, power changes and mandatory channel changes
revoke optional monitor injection; upstream station channel-switch processing
can continue. Owner deletion retains resources until native helper and DMA
teardown is proven. Host controller checks cover these admission and teardown
rules.

Bounded Onyx/WCN7750 device checks passed on non-MLO channel 5, 2432 MHz at
20 MHz. The patched Wifipumpkin3 v6 application retained Android's connection
while a separate AP client used SSH, authenticated HTTPS and forwarded DNS
during monitor/injection. All 21 injected frames completed without errors, and
normal application shutdown restored the firewall, ordered policy rules,
routes and forwarding setting. A separate station disconnect/reconnect check
verified monitor quiescence and reopening while the AP remained enabled; four
new Android policy rules were preserved during that test. Other channels and
widths, long-duration stability and SSR recovery remain unqualified. See the
[triple-interface setup and device results](port/wlan-test/README.md#keep-android-wi-fi-connected-with-a-kali-ap-and-monitor)
and [Wifipumpkin3 application bundle](port/wlan-test/wifipumpkin3/README.md).

### Migrate from 6.6 or a different KMI generation

An AnyKernel kernel update cannot perform this migration. It needs a complete
matched image set built around the ROM's ramdisks, module lists, labels, device
trees and partition sizes. In particular, a KMI 5 installation cannot take a
KMI 6 kernel while retaining its incompatible modules.

The [Onyx recovery package generator](https://github.com/Loukious/onyx-android17-6.18/blob/android17-6.18-lts/port/recovery/README.md)
can create a matched recovery ZIP for an explicitly supported, exact ROM
baseline. **That per-ROM migration ZIP is generated separately and is not the
AnyKernel ZIP in regular releases.** Read its profile and verification report
before using it; an experimental profile may cover an older source checkpoint.

For a prepared matched ZIP:

1. Verify the ZIP's companion SHA256 file and read its profile/report. Keep full
   original partition images on the PC. The profile binds the active slot's
   `boot`, `vendor_boot`, `dtbo`, `system_dlkm`, `vendor_dlkm`, `init_boot` and
   `vbmeta` bytes and sizes; a matching ROM version name alone is insufficient.
2. Use the custom recovery and tools listed in the [installer guide](https://github.com/Loukious/onyx-android17-6.18/blob/android17-6.18-lts/port/recovery/README.md).
   This route requires an already unlocked Onyx, AVB flags 3, mounted `/metadata`,
   no active OTA snapshots, and unmounted linear DLKM devices. It does not prepare
   a locked, verified stock phone for installation.
3. Select the generated matched ZIP in recovery. After its preflight checks, the
   installer backs up and verifies all five target partitions under `/metadata/ota`.
   It writes `system_dlkm`, `vendor_dlkm`, `dtbo`, `vendor_boot`, then `boot`, and
   reads back every image. The other slot, `init_boot` and `vbmeta` are retained.
4. Reboot after a successful installation. A write/readback failure attempts a
   complete verified rollback. If rollback fails, keep the recovery session open
   and restore the matching originals through fastbootd using the reported backup
   path before rebooting.

To package another ROM baseline on a Linux PC, supply its full-size partition
dumps, verified module-layout checkout, ROM file contexts and Android image tools
to `port/recovery/profile.py` and `port/recovery/generate.py`. The generator writes
images and a ZIP locally; it does not flash the phone. Follow the complete
[per-ROM commands and supported layouts](https://github.com/Loukious/onyx-android17-6.18/blob/android17-6.18-lts/port/recovery/README.md). Unsupported profiles are rejected, and the generator never writes phone
partitions.

## Manual workflow

Select **Build Android 17 6.18 GKI and Onyx modules** on the `ci` branch.
`source_ref` defaults to `android17-6.18-lts`; select an update branch, tag or
complete commit to build a candidate. The `diagnostic` option adds QDSS logging.
Leave `source_revision` and `kernelsu_revision` blank for manual builds; the
tracker supplies them to identify exact detected inputs and suppress duplicates.

## Local build

Requirements: Linux x86-64, Git, Python 3.12+, Android `repo`, GNU patch, C
build tools, kmod and enough free disk for the source and Kleaf outputs.

```sh
git clone --depth 1 --single-branch --branch android17-6.18-lts https://github.com/Loukious/onyx-android17-6.18 source
python3 source/port/rom/build.py --source source \
    --workspace /path/to/persistent-workspace \
    --output /path/to/kernel-outputs --jobs 12 --memory-mb 20000
```

This verifies the committed GKI/module snapshots, prepares the pinned build
dependencies, compiles the kernel and modules with an incremental cache, and
exports matching Android packaging inputs. Keep the workspace and output outside
the source checkout and separate from each other. ROM builds invoke this adapter
automatically through the device configuration.

For low-level recipe development, use the prepare/stage/build helpers in `port/`
and the independent snapshot checkers in `ci/`. Strict patch application,
source-preservation guards and ABI checks remain enabled.
