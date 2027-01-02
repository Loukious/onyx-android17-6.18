"""Matched variant bundle identities and unique public download filenames."""
import re
from release_naming import LEGACY_VARIANTS, RELEASE_VARIANTS, VARIANT_ASSET_FORMAT, archive_name, kernel_suffix, variant_filename, timestamp_options


SHARED = ('source_revision', 'common_revision', 'kernelsu_revision', 'run_id', 'run_attempt',
          'automation_revision')


def susfs_builtin(row):
    return 'susfs-next-builtin' in row.get('features', [])


def verify_builtin_susfs_payload(artifact, report, row):
    """A built-in implementation must not ship a stale loadable addon."""
    if not susfs_builtin(row):
        return False
    if (report.get('platform_addon_verification') != []
            or any(path.is_file() or path.is_symlink()
                   for path in (artifact / 'platform-addon').rglob('*'))
            or any(name.startswith('platform-addon/') for name in report.get('sha256', {}))):
        raise ValueError('Built-in SUSFS cannot include a loadable addon payload')
    return True


def evidence_names(variant, timestamp=None, *, timestamp_suffix=True):
    names = {'report': 'report.json', 'build_log': 'build.log', 'module_abi': 'Module.symvers',
             'kernel_release': 'kernel.release', 'kernel_config': 'kernel_aarch64_dot_config'}
    return {key: variant_filename(variant, name, timestamp, timestamp_suffix=timestamp_suffix)
            for key, name in names.items()}


def installer_metadata_name(variant, timestamp=None, *, timestamp_suffix=True):
    return variant_filename(variant, 'installers.json', timestamp, timestamp_suffix=timestamp_suffix)


def rows(identity):
    if not isinstance(identity.get('automation_revision'), str) or not re.fullmatch('[0-9a-f]{40}', identity['automation_revision']):
        raise ValueError('Variant releases require the exact CI automation revision')
    values = identity.get('variants')
    if (not isinstance(values, list)
            or any(not isinstance(value, dict) for value in values)
            or [value.get('id') for value in values] not in (list(RELEASE_VARIANTS), list(LEGACY_VARIANTS))):
        raise ValueError('Release requires the current kernel, or both variants of an older release')
    releases, roots = set(), set()
    for value in values:
        if value.get('asset_format') != VARIANT_ASSET_FORMAT:
            raise ValueError('Variant uses a different asset format')
        if any(value.get(key) != identity.get(key) for key in SHARED):
            raise ValueError('Variants must share exact build and source revisions')
        release, root = value.get('kernel_release'), value.get('artifact_root')
        timestamp_options(value)
        if (not isinstance(release, str) or not release.endswith(kernel_suffix(value['id']))
                or release in releases or not isinstance(root, str) or root in roots):
            raise ValueError('Variant kernel releases and artifact roots must be distinct')
        if (not isinstance(value.get('features'), list)
                or any(not isinstance(feature, str) or not feature for feature in value['features'])
                or len(set(value['features'])) != len(value['features'])
                or not isinstance(value.get('profile'), dict)
                or not isinstance(value.get('label'), str) or not value['label']):
            raise ValueError('Variant feature/profile metadata is incomplete')
        releases.add(release)
        roots.add(root)
    # Retain the top-level identity aliases for old consumers, binding them to
    # the first complete variant rather than allowing independently supplied values.
    for key in ('kernel_release', 'artifact_root', 'modules'):
        if identity.get(key) != values[0].get(key):
            raise ValueError('Release aliases differ from the first variant')
    return values


def core_files(row):
    options = timestamp_options(row)
    return set(evidence_names(row['id'], **options).values()) | {archive_name(VARIANT_ASSET_FORMAT, row['id'], **options)}


def download_map(row):
    import installer_assets
    import recovery_assets
    options = timestamp_options(row)
    value = {**evidence_names(row['id'], **options),
             'rom_integration': archive_name(VARIANT_ASSET_FORMAT, row['id'], **options)}
    if row.get('installers'):
        ak, internal, external, susfs = installer_assets.names(row['kernel_release'], VARIANT_ASSET_FORMAT, row['id'], **options)
        value.update(anykernel=ak, internal_wifi=internal, external_wifi=external,
                     installer_metadata=installer_metadata_name(row['id'], **options))
        if not susfs_builtin(row):
            value['susfs_module'] = susfs
    if row.get('full_recovery'):
        full, metadata = recovery_assets.names(row['kernel_release'], VARIANT_ASSET_FORMAT, row['id'], **options)
        value.update(full_recovery=full, recovery_metadata=metadata)
    return value


def merge_products(identity, products_by_id, field):
    """Prepare both inventories before the caller writes any bundle asset."""
    import hashlib
    result = {}
    for row in rows(identity):
        products = products_by_id[row['id']]
        if set(result) & set(products):
            raise ValueError('Variant installer assets collide')
        result.update(products)
        row[field] = sorted(products)
        row['sha256'].update({name: hashlib.sha256(data).hexdigest()
                              for name, data in products.items()})
        row['downloads'] = download_map(row)
    identity['sha256'] = {name: checksum for row in identity['variants']
                         for name, checksum in row['sha256'].items()}
    return result
