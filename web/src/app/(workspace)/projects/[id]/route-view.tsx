"use client";

import { useParams } from "next/navigation";
import { ProjectView } from "./project-view";

export function ProjectRoute() {
  const { id } = useParams<{ id: string }>();
  return <ProjectView key={id} id={id} />;
}
