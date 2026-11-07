import type { WorkMissionDeliverableKind } from "../lib/api";
import { missionDeliverableChoices } from "../lib/missionRequirements";

export default function MissionDeliverableControls({selected, busy, onChange}: {
  selected: WorkMissionDeliverableKind[]; busy: boolean;
  onChange: (next: WorkMissionDeliverableKind[]) => void;
}) {
  return <fieldset disabled={busy}>
    <legend>Required Deliverables</legend>
    {missionDeliverableChoices.map(choice => <label className="work-mission-rule" key={choice.kind}>
      <input type="checkbox" checked={selected.includes(choice.kind)} onChange={event => onChange(
        event.target.checked ? [...selected.filter(kind => kind !== choice.kind), choice.kind] : selected.filter(kind => kind !== choice.kind),
      )} /> {choice.label}
    </label>)}
    <small>Each selected format becomes a separate Run step. Completion requires matching output evidence and Proof; budgets still apply. HTML generation does not publish a website. PDF and code-bundle generation are not available here yet.</small>
  </fieldset>;
}
