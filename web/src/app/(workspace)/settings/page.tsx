import type { Metadata } from "next";
import { SettingsView } from "./settings-view";

export const metadata: Metadata = { title: "Account and usage" };
export const instant = false;

export default function SettingsPage() {
  return <SettingsView />;
}
