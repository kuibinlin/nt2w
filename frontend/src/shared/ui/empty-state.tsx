import type { ReactNode } from "react";

import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/shared/ui/empty";

interface EmptyStateProps {
  /** A Lucide icon for what belongs here. */
  icon: ReactNode;
  /** What is missing, in a few words: "Nothing to read yet". */
  title: string;
  /** What will appear here, and how. */
  description: string;
  /** The action that fills it, usually a large button or link. */
  action: ReactNode;
}

/**
 * Shown when a view has nothing to show: what will appear, and how to fill it.
 * No frame: hierarchy comes from type (design brief, principle 6). The title is
 * a second-level heading, so that it can be found by heading under the page's h1.
 */
export function EmptyState({
  icon,
  title,
  description,
  action,
}: EmptyStateProps) {
  return (
    <Empty className="px-0 md:px-0">
      <EmptyHeader>
        <EmptyMedia variant="icon" aria-hidden="true">
          {icon}
        </EmptyMedia>
        <EmptyTitle className="font-semibold">
          <h2>{title}</h2>
        </EmptyTitle>
        <EmptyDescription>{description}</EmptyDescription>
      </EmptyHeader>
      <EmptyContent>{action}</EmptyContent>
    </Empty>
  );
}
