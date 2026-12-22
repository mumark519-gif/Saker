import "./monacoSetup";
import * as monaco from "monaco-editor";
import { MiniDiff } from "./DiffPane";
import { defineSakerThemes } from "./monacoThemes";

// The comparison on its own, for pages outside the editor.
defineSakerThemes(monaco);
export default MiniDiff;
