"""CI publishes Balanced only; older releases with both variants stay recoverable."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import export_artifacts
import matrix_artifacts
import publish_release
import release_naming
import test_matrix_artifacts
import test_release
import test_variant_releases
import variant_assets


def validate(bundle, source):
    return publish_release.validate_bundle(bundle, source, test_release.SOURCE,
                                          test_release.KERNEL, test_release.KSU, '123', '1')


class SingleVariantReleaseTests(unittest.TestCase):
    def test_balanced_alone_roundtrips_from_compiler_output_to_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, inputs = test_matrix_artifacts.fixture(root)
            shutil.rmtree(inputs / matrix_artifacts.name('performance', test_matrix_artifacts.CONTEXT))
            matrix_artifacts.collect(inputs, root / 'combined', source, test_matrix_artifacts.CONTEXT)
            identity = export_artifacts.export(root / 'combined', root / 'bundle', source,
                                               test_release.SOURCE, '123', '1')
            self.assertEqual([row['id'] for row in identity['variants']], ['balanced'])
            self.assertEqual(validate(root / 'bundle', source), identity)
            self.assertTrue(all(name.startswith('Onyx-Balanced-') for name in publish_release.bundle_files(identity)))
            text = release_naming.release_title(identity) + publish_release.release_notes('owner/repo', identity)
            self.assertIn('KernelSU Next / Balanced — 2026-11-19', text)
            self.assertIn('| Balanced |', text)
            for stale in ('Performance', 'both', 'Both'):
                self.assertNotIn(stale, text)

    def test_performance_output_cannot_enter_a_new_release(self):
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
            with self.assertRaisesRegex(ValueError, 'requires the balanced variant'):
                variant_assets.rows(identity)


if __name__ == '__main__':
    unittest.main()
