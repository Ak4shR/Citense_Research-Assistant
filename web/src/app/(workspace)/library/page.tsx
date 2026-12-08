import type { Metadata } from "next";
import { LibraryView } from "./library-view";

export const metadata: Metadata = { title: "Projects" };
// the workspace renders in the browser with the signed-in session
export const instant = false;

export default function LibraryPage() {
  return <LibraryView />;
}
