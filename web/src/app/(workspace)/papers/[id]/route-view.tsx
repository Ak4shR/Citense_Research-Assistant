"use client";

import { useParams } from "next/navigation";
import { PaperView } from "./paper-view";

export function PaperRoute() {
  const { id } = useParams<{ id: string }>();
  return <PaperView key={id} id={id} />;
}
