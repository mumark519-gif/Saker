import { getArtifacts, getEditableArtifact, listEditableArtifacts, listEditableArtifactVersions } from "./api";

export async function loadArtifactWorkspace(initialArtifactId?: string) {
  const [items, generated, selected, versions] = await Promise.all([
    listEditableArtifacts(), getArtifacts(),
    initialArtifactId ? getEditableArtifact(initialArtifactId) : Promise.resolve(null),
    initialArtifactId ? listEditableArtifactVersions(initialArtifactId) : Promise.resolve([]),
  ]);
  return { items, generated, selected, versions };
}
