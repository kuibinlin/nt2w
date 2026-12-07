import { TriangleAlertIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert";

interface ErrorStateProps {
  /** What went wrong, in plain words that do not blame the user. */
  title: string;
  /** What the user can do about it. */
  description: string;
  /** The way out: try again, go back, or go elsewhere. */
  action: ReactNode;
}

/** Shown when a view could not be shown. Announced at once (role="alert"). */
export function ErrorState({ title, description, action }: ErrorStateProps) {
  return (
    <Alert variant="destructive">
      <TriangleAlertIcon aria-hidden="true" />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{description}</p>
        <div className="mt-3">{action}</div>
      </AlertDescription>
    </Alert>
  );
}
