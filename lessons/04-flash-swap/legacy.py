"""Recover the two original timer tests from their published Git revision."""

import hashlib
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile


REVISION = "2b92c82cbe95d6335e3952a4bf10f634dd65a3e1"
REPOSITORY = Path(__file__).resolve().parents[2]
TESTS = {
    "funded": "test_AfterLargeTrade_RoundTripEarnsExactlyThePredictedProfit",
    "flash": "test_WithNothing_FlashRoundTripEarnsTheLesson3Profit",
}
CONFIG_BLOB = "fd5fd248bf5d2d32fc6b5e362aa69ed687ae25d7"
# Original Git blob IDs cover both compiler settings and source bytes.
PROJECTS = {
    "funded": ("03-atomic-arb", {
        "foundry.toml": CONFIG_BLOB,
        "src/TwoPoolArb.sol": "ece6f77671bb35df07c6f9a325e79d83c04e8fb3",
        "test/TwoPoolArb.t.sol": "1c1b8229702d436ea409dc4cbe28cb819f496e56",
    }),
    "flash": ("04-flash-swap", {
        "foundry.toml": CONFIG_BLOB,
        "src/FlashSwapArb.sol": "f28c3bb85d4207d425d1fbf24758df9a2a51b4b6",
        "test/FlashSwapArb.t.sol": "75d7d094cb950f6fb5c68766135dc7a665738b80",
    }),
}


def prepare(data: Path, *, offline: bool = False) -> dict[str, Path]:
    """Read missing sources from local Git history and verify each saved file."""
    roots = {}
    for route, (lesson, files) in PROJECTS.items():
        root = data / "legacy" / lesson
        roots[route] = root
        for relative, expected in files.items():
            target = root / relative
            saved = target.is_file()
            if saved or offline:
                contents = target.read_bytes()
            else:
                source = f"{REVISION}:lessons/{lesson}/{relative}"
                contents = subprocess.check_output(
                    ["git", "--no-optional-locks", "-c", "protocol.allow=never", "show", source],
                    cwd=REPOSITORY,
                )
            header = f"blob {len(contents)}\0".encode("ascii")
            if hashlib.sha1(header + contents).hexdigest() != expected:
                raise ValueError(f"Original source does not match {REVISION}: {lesson}/{relative}")
            if not saved:
                target.parent.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=target.parent, delete=False) as pending:
                    pending.write(contents)
                Path(pending.name).replace(target)
    return roots
