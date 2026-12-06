import { useParams } from "react-router-dom";
import IdeWorkspace from "./IdeWorkspace";

// The IDE runs in the browser too: project files live in Saker, and the terminal
// and previews run on the project's cloud computer. Only opening a folder on your
// own computer needs the desktop app, and the IDE says so when you try.
export default function IdeDesktopGate() {
  const { projectId = "" } = useParams();
  return <IdeWorkspace key={projectId} />;
}
