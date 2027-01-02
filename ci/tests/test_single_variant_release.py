"""CI publishes one kernel; older releases with two variants stay recoverable."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import export_artifacts
import installer_assets
import matrix_artifacts
import publish_release
import recovery_assets
import release_naming
from target import KERNEL
import test_matrix_artifacts
import test_release
import test_variant_releases
import variant_assets


def validate(bundle, source):
    return publish_release.validate_bundle(bundle, source, test_release.SOURCE,
                                          test_release.KERNEL, test_release.KSU, '123', '1')


class SingleVariantReleaseTests(unittest.TestCase):
    def test_one_kernel_roundtrips_to_a_release_without_variant_or_utc_names(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, inputs = test_matrix_artifacts.fixture(root, release_naming.RELEASE_VARIANTS)
            matrix_artifacts.collect(inputs, root / 'combined', source, test_matrix_artifacts.CONTEXT)
            identity = export_artifacts.export(root / 'combined', root / 'bundle', source,
                                               test_release.SOURCE, '123', '1')
            self.assertEqual([row['id'] for row in identity['variants']], ['default'])
            self.assertTrue(identity['kernel_release'].endswith('-onyx'))
            self.assertEqual(validate(root / 'bundle', source), identity)
            files = publish_release.bundle_files(identity)
            self.assertIn(f'Onyx-GKI-{KERNEL}-ROM-Integration-20261119-120000.tar.gz', files)
            self.assertTrue(all(name.startswith('Onyx-') for name in files))
            title = release_naming.release_title(identity)
            self.assertEqual(title, f'Onyx GKI {KERNEL} / KernelSU Next — 2026-11-19')
            text = ' '.join(files) + title + publish_release.release_notes('owner/repo', identity)
            for stale in ('Balanced', 'Performance', 'Default-', 'UTC', 'both', 'Both', '| Variant |'):
                self.assertNotIn(stale, text)

    def test_new_installer_names_and_kernel_guard(self):
        stamp = '20270101T135011Z'
        release = test_release.RELEASE + '-4k-onyx'
        names = installer_assets.names(release, 3, 'default', stamp)
        self.assertEqual(names[0], f'Onyx-GKI-{KERNEL}-AnyKernel3-20270101-135011.zip')
        self.assertEqual(names[2], 'Onyx-NetHunter-External-WiFi-KSU-Module-20270101-135011.zip')
        self.assertEqual(recovery_assets.names(release, 3, 'default', stamp)[0],
                         f'Onyx-GKI-{KERNEL}-Full-Recovery-Installer-20270101-135011.zip')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script, table, modules = test_variant_releases.VariantInstallerTests().guard_fixture(root, b'module', 'default')
            (root / 'feature.ko').write_bytes(b'module')
            modules.write_text(str(root / 'feature.ko') + '\n')
            run = test_variant_releases.VariantInstallerTests().run_guard
            self.assertEqual(run(script, table, modules, release).returncode, 0)
            for other in ('-balanced', '-performance'):
                self.assertIn('Full Recovery installer', run(script, table, modules, release + other).stderr)

    def test_old_variant_output_cannot_enter_a_new_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, inputs = test_matrix_artifacts.fixture(root)
            with self.assertRaisesRegex(ValueError, 'every released variant'):
                matrix_artifacts.collect(inputs, root / 'combined', source, test_matrix_artifacts.CONTEXT)
            with self.assertRaisesRegex(ValueError, 'one verified build'):
                export_artifacts.export(root / 'workspace', root / 'bundle', source, test_release.SOURCE, '123', '1')
            self.assertFalse((root / 'bundle').exists())

    def test_existing_two_variant_release_still_validates_with_its_own_title(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with test_variant_releases.both_variants():
                source, _, _, bundle, identity = test_variant_releases.VariantReleaseTests().export(root)
            self.assertEqual(validate(bundle, source), identity)
            self.assertIn('/ Balanced + Performance —', release_naming.release_title(identity))
            self.assertIn('**Balanced** and **Performance** kernels',
                          publish_release.release_notes('owner/repo', identity))
            identity['variants'].pop(0)
            with self.assertRaisesRegex(ValueError, 'requires the current kernel'):
                variant_assets.rows(identity)


if __name__ == '__main__':
    unittest.main()
