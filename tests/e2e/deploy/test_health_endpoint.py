"""Verify the image runs the CLI without a listener."""

import subprocess


def test_container_starts_cli_without_network(deploy_image_tag: str) -> None:
    result = subprocess.run(
        ["docker", "run", "--rm", "--network=none", deploy_image_tag, "--help"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "investigate" in result.stdout
