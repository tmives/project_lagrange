import { useMemo } from "react";
import * as THREE from "three";

import type { Workspace } from "../api/types";
import { workspaceCenter, workspaceSize } from "../state/scene";
import { formatLength, type LengthUnit } from "../units/units";
import { Label } from "./Label";

export function WorkspaceBox({ workspace, unit, selected, onSelect }: {
  workspace: Workspace;
  unit: LengthUnit;
  selected: boolean;
  onSelect: () => void;
}) {
  const size = workspaceSize(workspace);
  const center = workspaceCenter(workspace);
  const [sx, sy, sz] = size;
  const edges = useMemo(() => new THREE.EdgesGeometry(new THREE.BoxGeometry(sx, sy, sz)), [sx, sy, sz]);
  const upper = workspace.bounds_m[1];

  return (
    <group>
      <lineSegments geometry={edges} position={center}>
        <lineBasicMaterial color={selected ? "#6cb6ff" : "#8b98a9"} />
      </lineSegments>
      <Label position={[upper[0], upper[1], upper[2]]} className="workspace-label">
        <button type="button" onClick={onSelect}>
          Workspace {size.map((v) => formatLength(v, unit)).join(" × ")} {unit}
        </button>
      </Label>
    </group>
  );
}
