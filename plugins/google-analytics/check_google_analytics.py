"""Setup for the Google Analytics plugin: checks that pipx is on PATH and Python is new enough.

It runs `pipx --version` and nothing else. It downloads nothing and writes nothing.
Exit 0 when both hold; 1 with the fix as the last line on stderr when one does not.
"""

import shutil
import subprocess
import sys

MINIMUM = (3, 10)
INSTALL = (
    "Install pipx (https://pipx.pypa.io/stable/#install-pipx) with Python 3.10 or later, make sure "
    "it is on the PATH of the program that runs LibraOS Next, restart LibraOS Next and choose "
    "Set up again."
)


def fail(reason):
    print(f"{reason} {INSTALL}", file=sys.stderr)
    return 1


def main(version=sys.version_info):
    if tuple(version[:2]) < MINIMUM:
        return fail(f"This Python is {version[0]}.{version[1]}; the server needs 3.10 or later.")
    program = shutil.which("pipx")
    if program is None:
        return fail("pipx is not on PATH.")
    try:
        result = subprocess.run(
            [program, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except subprocess.TimeoutExpired:
        return fail(f"{program} --version did not answer within 20 seconds.")
    except OSError as error:
        return fail(f"{program} could not be started ({error.strerror}).")
    if result.returncode != 0:
        return fail(f"{program} --version failed (exit {result.returncode}).")
    said = result.stdout.strip().splitlines()
    print(f"Found {program}: pipx {said[0] if said else 'of a version it did not print'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
