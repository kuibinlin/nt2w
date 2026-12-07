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

/** Shown when a view has nothing to show: what will appear, and how to fill it. */
export function EmptyState({
  icon,
  title,
  description,
  action,
}: EmptyStateProps) {
  return (
    <Empty className="border">
      <EmptyHeader>
        <EmptyMedia variant="icon" aria-hidden="true">
          {icon}
        </EmptyMedia>
        <EmptyTitle>{title}</EmptyTitle>
        <EmptyDescription>{description}</EmptyDescription>
      </EmptyHeader>
      <EmptyContent>{action}</EmptyContent>
    </Empty>
  );
}
