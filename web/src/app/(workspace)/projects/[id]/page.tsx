import type { Metadata } from "next";
import { ProjectRoute } from "./route-view";

export const metadata: Metadata = { title: "Project" };
export const instant = false;

export default function ProjectPage() {
  return <ProjectRoute />;
}
