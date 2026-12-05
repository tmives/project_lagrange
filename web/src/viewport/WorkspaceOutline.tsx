import { useMemo } from "react";
import * as THREE from "three";

import type { Workspace } from "../api/types";
import { sizeLabel, workspaceCenter, workspaceSize } from "../state/scene";
import type { LengthUnit } from "../units/units";
import { Label } from "./Label";
import { SphereOutline } from "./SphereOutline";

/**
 * The workspace in lines: the edges of a box, or the outline of a sphere.
 * Its size is labelled while it is selected, to keep busy scenes readable.
 */
export function WorkspaceOutline({ workspace, unit, selected }: {
  workspace: Workspace;
  unit: LengthUnit;
  selected: boolean;
}) {
  const center = workspaceCenter(workspace);
  const [sx, sy, sz] = workspaceSize(workspace);
  const sphere = workspace.shape === "sphere";
  const edges = useMemo(
    () => (sphere ? null : new THREE.EdgesGeometry(new THREE.BoxGeometry(sx, sy, sz))),
    [sphere, sx, sy, sz],
  );
  const color = selected ? "#6cb6ff" : "#8b98a9";

  return (
    <group>
      {workspace.shape === "sphere" ? (
        <SphereOutline center={center} radius={workspace.radius_m} color={color} />
      ) : (
        edges && (
          <lineSegments geometry={edges} position={center}>
            <lineBasicMaterial color={color} />
          </lineSegments>
        )
      )}
      {selected && (
        // At the upper corner of a box, above the top of a sphere.
        <Label
          position={sphere ? [center[0], center[1], center[2] + sz / 2] : [center[0] + sx / 2, center[1] + sy / 2, center[2] + sz / 2]}
          className="workspace-label"
        >
          Workspace {sizeLabel(workspace, unit)}
        </Label>
      )}
    </group>
  );
}
