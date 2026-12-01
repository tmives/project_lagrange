import { Html } from "@react-three/drei";
import type { ReactNode } from "react";

/** Screen-space text at a world position. DOM text, so it needs no font download. */
export function Label({ position, children, className = "" }: {
  position: [number, number, number];
  children: ReactNode;
  className?: string;
}) {
  return (
    <Html position={position} center zIndexRange={[20, 0]} className={`label3d ${className}`}>
      {children}
    </Html>
  );
}
