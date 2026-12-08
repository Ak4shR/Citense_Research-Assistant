import type { Metadata } from "next";
import { PaperRoute } from "./route-view";

export const metadata: Metadata = { title: "Paper" };
export const instant = false;

export default function PaperPage() {
  return <PaperRoute />;
}
