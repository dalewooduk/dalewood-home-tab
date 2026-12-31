"""NAS image publishing: GHCR workflow, auto-updating Compose, multi-arch Dockerfile."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class NasPublishTests(unittest.TestCase):
    def test_workflow_publishes_multiarch_ghcr_image(self):
        path = ROOT / ".github" / "workflows" / "docker-publish.yml"
        text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
        # PyYAML 1.1 treats the GitHub Actions key `on` as boolean True.
        triggers = data.get("on", data.get(True))
        self.assertIn("push", triggers)
        self.assertEqual(triggers["push"]["branches"], ["main"])
        self.assertIn("workflow_dispatch", triggers)
        self.assertEqual(data["permissions"]["packages"], "write")
        self.assertEqual(data["permissions"]["contents"], "read")
        self.assertNotIn("ghp_", text)
        self.assertNotIn("github_pat_", text)
        self.assertIn("password: ${{ secrets.GITHUB_TOKEN }}", text)
        self.assertNotRegex(text, r"password:\s*['\"]?[A-Za-z0-9_\-]{8,}")
        self.assertIn("docker/setup-qemu-action", text)
        self.assertIn("docker/setup-buildx-action", text)
        self.assertIn("docker/login-action", text)
        self.assertIn("docker/build-push-action", text)
        self.assertIn("linux/arm64", text)
        self.assertIn("linux/amd64", text)
        self.assertIn("ghcr.io/dalewooduk/dalewood-home-tab:latest", text)
        self.assertIn("ghcr.io/dalewooduk/dalewood-home-tab:${{ steps.version.outputs.value }}", text)
        self.assertIn("cache-from: type=gha", text)
        self.assertIn("cache-to: type=gha,mode=max", text)
        self.assertIn(
            "org.opencontainers.image.source=https://github.com/dalewooduk/dalewood-home-tab",
            text,
        )
        self.assertIn("VERSION", text)

    def test_nas_compose_pulls_image_and_scopes_watchtower(self):
        path = ROOT / "docker-compose.nas.yml"
        text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
        dalewood = data["services"]["dalewood"]
        watchtower = data["services"]["watchtower"]
        self.assertEqual(dalewood["image"], "ghcr.io/dalewooduk/dalewood-home-tab:latest")
        self.assertNotIn("build", dalewood)
        self.assertEqual(dalewood["ports"], ["8090:8090"])
        self.assertEqual(dalewood["restart"], "unless-stopped")
        env = dalewood["environment"]
        self.assertEqual(env["TZ"], "Europe/London")
        self.assertEqual(env["DALEWOOD_HOST"], "0.0.0.0")
        self.assertEqual(env["DALEWOOD_PORT"], "8090")
        self.assertEqual(env["DALEWOOD_CONFIG"], "/config/config.json")
        self.assertEqual(env["DALEWOOD_DOCKER"], "1")
        self.assertEqual(
            dalewood["volumes"],
            ["/volume1/docker/dalewood-home-tab/config:/config"],
        )
        labels = dalewood["labels"]
        if isinstance(labels, list):
            self.assertIn("com.centurylinklabs.watchtower.enable=true", labels)
        else:
            self.assertEqual(labels["com.centurylinklabs.watchtower.enable"], "true")
        self.assertEqual(watchtower["image"], "nickfedor/watchtower:latest")
        command = watchtower["command"]
        command_text = command if isinstance(command, str) else " ".join(command)
        self.assertIn("--label-enable", command_text)
        self.assertIn("--cleanup", command_text)
        self.assertIn("--interval 900", command_text)
        self.assertEqual(watchtower["environment"]["DOCKER_API_VERSION"], "1.44")
        self.assertNotIn("8787:8787", text)
        self.assertNotIn("1984:1984", text)
        self.assertNotIn("8554:8554", text)

    def test_local_compose_still_builds(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("build: .", compose)
        self.assertIn("dalewood-home-tab:local", compose)
        self.assertIn("./config:/config", compose)

    def test_dockerfile_cross_builds_both_architectures(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("TARGETARCH", dockerfile)
        self.assertIn("BUILDPLATFORM", dockerfile)
        self.assertIn("GOARCH=\"$arch\"", dockerfile)
        self.assertIn("go2rtc_linux_arm64", dockerfile)
        self.assertIn("go2rtc_linux_amd64", dockerfile)
        self.assertIn(
            'org.opencontainers.image.source="https://github.com/dalewooduk/dalewood-home-tab"',
            dockerfile,
        )

    def test_readme_describes_hands_off_nas_updates(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docker-compose.nas.yml", readme)
        self.assertIn("UGREEN Docker", readme)
        self.assertIn("ghcr.io/dalewooduk/dalewood-home-tab", readme)
        self.assertIn("Public", readme)
        self.assertIn("docker compose up -d --build", readme)
        self.assertIn(
            "curl -fsSL https://raw.githubusercontent.com/dalewooduk/dalewood-home-tab/main/install.sh | bash",
            readme,
        )
        self.assertIn("Dalewood", readme)
        self.assertNotIn("Dalewood".replace("w", "W"), readme)


if __name__ == "__main__":
    unittest.main()
