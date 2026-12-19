"use client";

import Link from "next/link";
import {
  createContext,
  forwardRef,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import { X } from "lucide-react";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

/* ------------------------------------------------------------------ brand */
export function Logo({ href = "/", size = "md" }: { href?: string; size?: "md" | "lg" }) {
  return (
    <Link href={href} className={cx("inline-flex items-center gap-2 font-semibold tracking-tight text-ink", size === "lg" ? "text-2xl" : "text-lg")}>
      <svg aria-hidden viewBox="0 0 64 64" className={size === "lg" ? "size-7" : "size-6"}>
        <rect width="64" height="64" rx="14" fill="#2f45c8" />
        <path d="M40.5 22.6a12 12 0 1 0 0 18.8" fill="none" stroke="#fff" strokeWidth="6.5" strokeLinecap="round" />
        <rect x="42" y="12" width="12" height="12" rx="3" fill="#ffe35a" />
      </svg>
      Citense
    </Link>
  );
}

/* ------------------------------------------------------------------ buttons */
type Variant = "primary" | "secondary" | "ghost" | "danger";
type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; busy?: boolean };

const variants: Record<Variant, string> = {
  primary: "bg-pen text-white hover:bg-pen-2 disabled:bg-pen/50",
  secondary: "bg-sheet text-ink border border-rule-2 hover:border-ink-3 disabled:text-ink-3",
  ghost: "text-ink-2 hover:bg-pen-wash hover:text-ink disabled:text-ink-3",
  danger: "bg-sheet text-bad border border-rule-2 hover:border-bad hover:bg-bad-wash",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", busy, className, children, disabled, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || busy}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-[var(--radius-control)] font-medium transition-colors disabled:cursor-not-allowed",
        size === "sm" ? "h-8 px-3 text-sm" : "h-10 px-4 text-[15px]",
        variants[variant],
        className,
      )}
      {...rest}
    >
      {busy && <Spinner className="size-4" />}
      {children}
    </button>
  );
});

export function Spinner({ className = "size-5" }: { className?: string }) {
  return (
    <svg className={cx("animate-spin", className)} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.2" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

/* ------------------------------------------------------------------ inputs */
export const inputClass =
  "w-full rounded-[var(--radius-control)] border border-rule-2 bg-sheet px-3 py-2 text-[15px] text-ink placeholder:text-ink-3 focus:border-pen focus:outline-none focus:ring-2 focus:ring-pen/20";

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-medium text-ink">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-sm text-ink-3">{hint}</span>}
    </label>
  );
}

/* ------------------------------------------------------------------ tabs */
export function Tabs<T extends string>({
  value,
  onChange,
  items,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  items: { value: T; label: ReactNode }[];
  className?: string;
}) {
  return (
    <div role="tablist" className={cx("flex gap-1 overflow-x-auto border-b border-rule [scrollbar-width:none]", className)}>
      {items.map((it) => (
        <button
          key={it.value}
          role="tab"
          aria-selected={value === it.value}
          onClick={() => onChange(it.value)}
          className={cx(
            "-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-[15px] font-medium transition-colors",
            value === it.value ? "border-pen text-ink" : "border-transparent text-ink-3 hover:text-ink",
          )}
        >
          {it.label}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ states */
export function EmptyState({ title, children, action, footer }: { title: string; children?: ReactNode; action?: ReactNode; footer?: ReactNode }) {
  return (
    <div className="mx-auto max-w-md py-16 text-center">
      <h3 className="text-lg font-semibold text-ink">{title}</h3>
      {children && <div className="mt-2 text-ink-2">{children}</div>}
      {action && <div className="mt-6 flex justify-center gap-2">{action}</div>}
      {footer && <div className="mt-6 text-sm text-ink-3">{footer}</div>}
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: Error | string | null; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div role="alert" className="flex items-start justify-between gap-4 rounded-[var(--radius-control)] border border-bad/30 bg-bad-wash px-4 py-3 text-sm text-bad">
      <span>{typeof error === "string" ? error : error.message}</span>
      {onRetry && (
        <button onClick={onRetry} className="shrink-0 font-medium underline underline-offset-2">
          Try again
        </button>
      )}
    </div>
  );
}

export function StatusPill({ status, children }: { status: "ok" | "warn" | "bad" | "info" | "muted"; children: ReactNode }) {
  const s = {
    ok: "bg-ok-wash text-ok",
    warn: "bg-warn-wash text-warn",
    bad: "bg-bad-wash text-bad",
    info: "bg-pen-wash text-pen",
    muted: "bg-rule/60 text-ink-2",
  }[status];
  return <span className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", s)}>{children}</span>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse rounded bg-rule/70", className)} />;
}

/* ------------------------------------------------------------------ dialog */
export function Dialog({
  open,
  onClose,
  title,
  children,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      d.showModal();
      d.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
    }
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className={cx(
        "m-auto w-[calc(100%-2rem)] rounded-[var(--radius-panel)] border border-rule bg-sheet p-0 text-ink shadow-[0_24px_60px_-20px_rgb(24_32_58/0.35)] backdrop:bg-ink/30",
        wide ? "max-w-3xl" : "max-w-lg",
      )}
    >
      {open && (
        <div className="flex max-h-[85vh] flex-col">
          <div className="flex items-center justify-between border-b border-rule px-5 py-3.5">
            <h2 className="text-base font-semibold">{title}</h2>
            <button onClick={onClose} aria-label="Close" className="rounded p-1 text-ink-3 hover:bg-pen-wash hover:text-ink">
              <X className="size-4" />
            </button>
          </div>
          <div className="overflow-y-auto px-5 py-4">{children}</div>
        </div>
      )}
    </dialog>
  );
}

/* ------------------------------------------------------------------ toasts */
type Toast = { id: number; text: string; tone: "ok" | "bad" | "info" };
const ToastContext = createContext<(text: string, tone?: Toast["tone"]) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-2), { id, text, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "bad" ? 7000 : 3500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed bottom-4 left-1/2 z-50 flex -translate-x-1/2 flex-col items-center gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={cx(
              "pointer-events-auto rounded-[var(--radius-control)] px-4 py-2.5 text-sm font-medium shadow-lg",
              t.tone === "bad" ? "bg-bad text-white" : "bg-ink text-white",
            )}
          >
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}

/* ------------------------------------------------------------------ misc */
export function authorsLine(authors: string[], max = 3): string {
  if (!authors?.length) return "Unknown authors";
  if (authors.length <= max) return authors.join(", ");
  return `${authors.slice(0, max).join(", ")} and ${authors.length - max} more`;
}

export function percent(x: number): string {
  return `${Math.round((x ?? 0) * 100)}%`;
}

export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  const ago = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"} ago`;
  if (s < 60) return "just now";
  if (s < 3600) return ago(Math.floor(s / 60), "minute");
  if (s < 86400) return ago(Math.floor(s / 3600), "hour");
  if (s < 86400 * 30) return ago(Math.floor(s / 86400), "day");
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
