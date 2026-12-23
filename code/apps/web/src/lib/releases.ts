// Where Saker for desktop's installers live. They have a public repository of their own, so Saker's code can be
// private. Until that repository has a release, the older ones on the main repository are used.
export const RELEASE_REPOS = ["mumark519-gif/saker-releases", "mumark519-gif/Saker"];

export type Release = { tag_name?: string; html_url?: string; assets?: { name: string; browser_download_url: string; size: number }[] };

/** The newest public release, from the first repository that has one. */
export async function latestRelease(repos: string[] = RELEASE_REPOS): Promise<Release | null> {
  for (const repo of repos) {
    try {
      const r = await fetch(`https://api.github.com/repos/${repo}/releases/latest`, { headers: { Accept: "application/vnd.github+json" } });
      if (r.ok) return (await r.json()) as Release;
    } catch { /* try the next one */ }
  }
  return null;
}
