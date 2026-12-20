import { AuthProvider } from "@/lib/auth";
import { Suspense } from "react";
import { FullPageSpinner, Workspace } from "@/components/shell";

// The workspace is rendered in the browser (it needs the signed-in session), so navigations into it can wait.
export const instant = false;

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <AuthProvider>
        <Workspace>{children}</Workspace>
      </AuthProvider>
    </Suspense>
  );
}
