"use client";

import { useSyncExternalStore } from "react";
import { Moon, Sun, Monitor } from "lucide-react";

function subscribe(update: () => void) {
  window.addEventListener("citense-theme", update);
  return () => window.removeEventListener("citense-theme", update);
}

export function Appearance() {
  const mode = useSyncExternalStore(subscribe, () => document.documentElement.dataset.theme ?? "system", () => "system");
  const Icon = mode === "dark" ? Moon : mode === "light" ? Sun : Monitor;
  return (
    <label className="relative inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-rule bg-sheet text-ink-2 hover:text-pen" title={`Appearance · ${mode}`}>
      <Icon className="size-4" aria-hidden />
      <select className="absolute inset-0 size-full cursor-pointer opacity-0" aria-label="Appearance" value={mode}
        onChange={(e) => {
          const value = e.target.value;
          // Switch foreground and background atomically, including inherited link colors.
          const root = document.documentElement;
          root.classList.add("changing-theme");
          root.dataset.theme = value;
          requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove("changing-theme")));
          try { localStorage.setItem("citense-theme", value); } catch { /* Private browsing */ }
          window.dispatchEvent(new Event("citense-theme"));
        }}>
        <option value="system">System</option>
        <option value="light">Light</option>
        <option value="dark">Dark</option>
      </select>
    </label>
  );
}
