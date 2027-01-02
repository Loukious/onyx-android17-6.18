"""Public download names, separate from the exact kernel identity in metadata."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from target import ANDROID, KERNEL

ASSET_FORMAT = 2
VARIANT_ASSET_FORMAT = 3
# What CI compiles and publishes. Public names do not mention it.
DEFAULT = 'default'
RELEASE_VARIANTS = (DEFAULT,)
# Releases up to 2027-01-01 carried these two and can still be recovered.
LEGACY_VARIANTS = ('balanced', 'performance')
VARIANTS = RELEASE_VARIANTS + LEGACY_VARIANTS


def asset_format(identity):
    version = identity.get('asset_format', 1)
    if type(version) is not int or version not in (1, ASSET_FORMAT, VARIANT_ASSET_FORMAT):
        raise ValueError('Unsupported release asset format')
    return version


def artifact_name(run_id, attempt, version=ASSET_FORMAT):
    if any(not re.fullmatch(r'[1-9][0-9]*', str(value)) for value in (run_id, attempt)):
        raise ValueError('Artifact requires a positive build run ID and attempt')
    asset_format({'asset_format': version})
    prefix = (f'Konoha-Android{ANDROID}-{KERNEL}' if version == 1 else
              'Onyx-GKI-Variants' if version == VARIANT_ASSET_FORMAT else 'Onyx-GKI')
    return f'{prefix}-{run_id}-{attempt}'


def build_timestamp(artifact_root):
    """Artifact directories record build-start time in UTC."""
    try:
        value = artifact_root[:15]
        if not re.fullmatch(r'[0-9]{8}T[0-9]{6}', value):
            raise ValueError
        datetime.strptime(value, '%Y%m%dT%H%M%S')
        return value + 'Z'
    except (TypeError, ValueError):
        raise ValueError('Build artifact requires a valid UTC timestamp') from None


def asset_timestamp(identity):
    value = identity.get('asset_timestamp')
    if value is not None and value != build_timestamp(identity.get('artifact_root')):
        raise ValueError('Asset timestamp differs from its build artifact')
    return value


def timestamp_options(identity):
    timestamp = asset_timestamp(identity)
    suffix = identity.get('timestamp_suffix', False)
    if type(suffix) is not bool or (suffix and timestamp is None):
        raise ValueError('Invalid release timestamp placement')
    return {'timestamp': timestamp, 'timestamp_suffix': suffix}


def kernel_suffix(variant):
    if variant not in VARIANTS:
        raise ValueError('Unsupported release variant')
    return '-onyx' if variant == DEFAULT else '-onyx-' + variant


def variant_filename(variant, filename, timestamp=None, *, timestamp_suffix=True):
    if variant not in VARIANTS:
        raise ValueError('Unsupported release variant')
    prefix = 'Onyx-' if variant == DEFAULT else 'Onyx-' + variant.title() + '-'
    if timestamp is None:
        return prefix + filename
    if not isinstance(timestamp, str) or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z', timestamp):
        raise ValueError('Invalid release filename timestamp')
    datetime.strptime(timestamp, '%Y%m%dT%H%M%SZ')
    stamp = timestamp[:8] + '-' + timestamp[9:15] + ('' if variant == DEFAULT else 'UTC')
    if not timestamp_suffix:
        return prefix + stamp + '-' + filename
    extension = '.tar.gz' if filename.endswith('.tar.gz') else Path(filename).suffix
    stem = filename.removesuffix(extension) if extension else filename
    return prefix + stem + '-' + stamp + extension


def archive_name(version=ASSET_FORMAT, variant=None, timestamp=None, *, timestamp_suffix=True):
    asset_format({'asset_format': version})
    if version == VARIANT_ASSET_FORMAT:
        return variant_filename(variant, f'GKI-{KERNEL}-ROM-Integration.tar.gz', timestamp,
                                timestamp_suffix=timestamp_suffix)
    return ('konoha-gki-and-modules.tar.gz' if version == 1 else
            f'Onyx-GKI-{KERNEL}-ROM-Integration.tar.gz')


def checksum_paths(names, version):
    """Map public checksum labels back to bundle paths without ambiguities."""
    asset_format({'asset_format': version})
    result = {}
    for name in names:
        label = Path(name).name if version >= ASSET_FORMAT else name
        if label in result:
            raise ValueError('Release assets have colliding download filenames: ' + label)
        result[label] = name
    return result


def write_checksums(bundle):
    identity = json.loads((bundle / 'release.json').read_text())
    paths = {path.relative_to(bundle).as_posix(): path for path in bundle.rglob('*')
             if path.is_file() and path.name != 'SHA256SUMS'}
    labels = checksum_paths(paths, asset_format(identity))
    checksums = []
    for label, name in sorted(labels.items()):
        with paths[name].open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        checksums.append(f'{digest}  {label}\n')
    (bundle / 'SHA256SUMS').write_text(''.join(checksums))


def release_title(identity):
    try:
        date = datetime.strptime(identity['artifact_root'][:15], '%Y%m%dT%H%M%S').strftime('%Y-%m-%d')
    except (KeyError, ValueError, TypeError):
        date = f'build {identity["run_id"]}.{identity["run_attempt"]}'
    suffix = ''
    if asset_format(identity) == VARIANT_ASSET_FORMAT and len(identity['variants']) > 1:
        suffix = ' / ' + ' + '.join(row['label'] for row in identity['variants'])
    return f'Onyx GKI {KERNEL} / KernelSU Next' + suffix + ' — ' + date
