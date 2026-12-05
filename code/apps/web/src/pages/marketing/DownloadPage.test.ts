import { describe, expect, it } from "vitest";
import { PLATFORMS, pickAsset } from "./DownloadPage";

const assets = [
  "Linux-Saker.Code-0.1.0-1.x86_64.rpm",
  "Linux-Saker.Code_0.1.0_amd64.AppImage",
  "Linux-Saker.Code_0.1.0_amd64.deb",
  "macOS-Apple-silicon-Saker.Code_0.1.0_aarch64.dmg",
  "macOS-Intel-Saker.Code_0.1.0_x64.dmg",
  "Windows-Saker.Code_0.1.0_x64-setup.exe",
  "Windows-Saker.Code_0.1.0_x64_en-US.msi",
].map((name) => ({ name, browser_download_url: `https://example.test/${name}`, size: 5_000_000 }));

describe("download buttons", () => {
  it("point every choice at exactly the right installer", () => {
    const picked = Object.fromEntries(
      PLATFORMS.flatMap((p) => p.choices.map((c) => [`${p.os}: ${c.label}`, pickAsset(assets, c.pattern)?.name])),
    );
    expect(picked).toEqual({
      "Windows: Download for Windows": "Windows-Saker.Code_0.1.0_x64-setup.exe",
      "Windows: .msi installer": "Windows-Saker.Code_0.1.0_x64_en-US.msi",
      "macOS: Apple silicon (M1 and later)": "macOS-Apple-silicon-Saker.Code_0.1.0_aarch64.dmg",
      "macOS: Intel Mac": "macOS-Intel-Saker.Code_0.1.0_x64.dmg",
      "Linux: Download AppImage": "Linux-Saker.Code_0.1.0_amd64.AppImage",
      "Linux: .deb (Ubuntu, Debian)": "Linux-Saker.Code_0.1.0_amd64.deb",
      "Linux: .rpm (Fedora, RHEL)": "Linux-Saker.Code-0.1.0-1.x86_64.rpm",
    });
  });
});
