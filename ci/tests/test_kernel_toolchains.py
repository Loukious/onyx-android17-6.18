import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kernel_toolchains


def make_common_repo(root: Path, clang: str, rust: str, kmi: int) -> str:
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    bazel = root / 'bazel'
    bazel.mkdir()
    (bazel / 'constants.scl').write_text(
        'BRANCH="android17-6.18"\n'
        f'KMI_GENERATION={kmi}\n'
        f'CLANG_VERSION="{clang}"\n'
        f'RUSTC_VERSION="{rust}"\n'
        'AARCH64_NDK_TRIPLE="aarch64-linux-android31"\n'
    )
    os.symlink('bazel/constants.scl', root / 'build.config.constants')
    subprocess.run(['git', '-C', str(root), 'add', '.'], check=True)
    subprocess.run(
        ['git', '-C', str(root), '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
         '-c', 'commit.gpgsign=false', 'commit', '-qm', 'constants'],
        check=True,
    )
    return subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()


def make_lock(rust_rev: str, clang_rev: str = kernel_toolchains.CLANG) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest>\n'
        f'  <extend-project name="platform/prebuilts/clang/host/linux-x86" '
        f'path="prebuilts/clang/host/linux-x86" revision="{clang_rev}" upstream="main-kernel-2026" />\n'
        f'  <extend-project name="platform/prebuilts/rust-toolchain/linux-x86" '
        f'path="prebuilts/rust-toolchain/linux-x86" revision="{rust_rev}" upstream="main-kernel-2026" />\n'
        '</manifest>\n'
    )


class KernelToolchainsTests(unittest.TestCase):
    def test_upgrades_rust_p4_to_p5(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'common'
            rev = make_common_repo(repo, 'r596125', '1.91.1.p5', 6)
            common = {'clang': 'r596125', 'rust': '1.91.1.p4', 'kmi_generation': 6}
            updated, lock = kernel_toolchains.refresh(
                repo, rev, common, make_lock(kernel_toolchains.RUST_P4)
            )
            self.assertEqual(updated['rust'], '1.91.1.p5')
            self.assertIn(kernel_toolchains.RUST_P5, lock)
            self.assertNotIn(kernel_toolchains.RUST_P4, lock)

    def test_does_not_downgrade_rust_p5_for_older_constants(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'common'
            rev = make_common_repo(repo, 'r596125', '1.91.1.p4', 6)
            common = {'clang': 'r596125', 'rust': '1.91.1.p5', 'kmi_generation': 6}
            initial_lock = make_lock(kernel_toolchains.RUST_P5)
            updated, lock = kernel_toolchains.refresh(repo, rev, common, initial_lock)
            self.assertEqual(updated['rust'], '1.91.1.p4')
            self.assertEqual(lock, initial_lock)

    def test_rejects_unreviewed_rust_version_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'common'
            rev = make_common_repo(repo, 'r596125', '1.91.1.p99', 6)
            common = {'clang': 'r596125', 'rust': '1.91.1.p4', 'kmi_generation': 6}
            with self.assertRaises(ValueError):
                kernel_toolchains.refresh(repo, rev, common, make_lock(kernel_toolchains.RUST_P4))

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'common'
            rev = make_common_repo(repo, 'r596125', '1.91.1.p5', 6)
            common = {'clang': 'r596125', 'rust': '1.91.1.p4', 'kmi_generation': 6}
            with self.assertRaises(ValueError):
                kernel_toolchains.refresh(repo, rev, common, make_lock('0' * 40))


if __name__ == '__main__':
    unittest.main()
