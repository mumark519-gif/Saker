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

describe("the 1.3.0 release files", () => {
  const names = [
    "Linux-arm64-Saker_1.3.0_aarch64.AppImage", "Linux-arm64-Saker_1.3.0_arm64.deb", "Linux-arm64-Saker-1.3.0-1.aarch64.rpm",
    "Linux-x64-Saker_1.3.0_amd64.AppImage", "Linux-x64-Saker_1.3.0_amd64.deb", "Linux-x64-Saker-1.3.0-1.x86_64.rpm",
    "Windows-arm64-Saker_1.3.0_arm64-setup.exe", "Windows-x64-Saker_1.3.0_x64-setup.exe", "Windows-x64-Saker_1.3.0_x64_en-US.msi",
    "macOS-Apple-silicon-Saker_1.3.0_aarch64.dmg", "macOS-Intel-Saker_1.3.0_x64.dmg",
  ];
  const assets = names.map((name) => ({ name, browser_download_url: name, size: 1 }));
  it("gives each button the right computer's installer", () => {
    const pick = (os: string, label: string) => pickAsset(assets, PLATFORMS.find((p) => p.os === os)!.choices.find((c) => c.label === label)!.pattern)?.name;
    expect(pick("Linux", "Download AppImage")).toBe("Linux-x64-Saker_1.3.0_amd64.AppImage");
    expect(pick("Linux", ".deb (Ubuntu, Debian)")).toBe("Linux-x64-Saker_1.3.0_amd64.deb");
    expect(pick("Linux", "ARM64 AppImage")).toBe("Linux-arm64-Saker_1.3.0_aarch64.AppImage");
    expect(pick("Windows", "Windows on ARM")).toBe("Windows-arm64-Saker_1.3.0_arm64-setup.exe");
    expect(pick("macOS", "Intel Mac")).toBe("macOS-Intel-Saker_1.3.0_x64.dmg");
  });
  it("prefers the plain-named installers when a release has them", () => {
    const plain = ["Saker-Setup.exe", "Saker-Setup-arm64.exe", "Saker.dmg", "Saker-Intel.dmg"].map((name) => ({ name, browser_download_url: name, size: 1 }));
    const picked = PLATFORMS.flatMap((p) => p.choices).filter((c) => c.file).map((c) => pickAsset([...assets, ...plain], c.pattern, c.file)?.name);
    expect(picked).toEqual(plain.map((asset) => asset.name));
  });
});
