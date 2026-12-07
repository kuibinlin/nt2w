"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { PasswordInput } from "@/features/accounts/password-input";
import {
  failureMessage,
  fieldError,
  readProblem,
  tryAgainIn,
  UNREACHABLE,
} from "@/shared/api/problem";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { fieldDescription, FormField } from "@/shared/ui/form-field";
import { Spinner } from "@/shared/ui/spinner";

// The API's limits (backend: accounts/service.py).
const MIN_PASSWORD_LENGTH = 12;
const MAX_PASSWORD_LENGTH = 1024;
const NEW_PASSWORD_HINT = `At least ${MIN_PASSWORD_LENGTH} characters. A few unrelated words are easy to remember and hard to guess.`;

const passwordChangeSchema = z
  .object({
    current_password: z.string().min(1, "Enter your current password."),
    new_password: z
      .string()
      .min(
        MIN_PASSWORD_LENGTH,
        `Use at least ${MIN_PASSWORD_LENGTH} characters.`,
      )
      .max(
        MAX_PASSWORD_LENGTH,
        `Use at most ${MAX_PASSWORD_LENGTH} characters.`,
      ),
    repeated_password: z.string(),
  })
  .refine((values) => values.new_password !== values.current_password, {
    path: ["new_password"],
    message: "Choose a password different from the current one.",
  })
  .refine((values) => values.repeated_password === values.new_password, {
    path: ["repeated_password"],
    message: "The two new passwords differ.",
  });

type PasswordChange = z.infer<typeof passwordChangeSchema>;

/**
 * The current password, then the new one twice. Changing it signs the person
 * out everywhere else. When an administrator chose the password (`forced`),
 * the person goes on to `next` afterwards; otherwise they are told it worked.
 */
export function ChangePasswordForm({
  forced,
  next,
}: {
  forced: boolean;
  next: string;
}) {
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const [changed, setChanged] = useState(false);
  const {
    register,
    handleSubmit,
    setError,
    setFocus,
    formState: { errors, isSubmitting },
  } = useForm<PasswordChange>({ resolver: zodResolver(passwordChangeSchema) });

  async function changePassword({
    current_password,
    new_password,
  }: PasswordChange) {
    setFailure(null);
    let response: Response;
    try {
      response = await fetch("/api/auth/password", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ current_password, new_password }),
      });
    } catch {
      setFailure(UNREACHABLE);
      return;
    }
    if (response.ok) {
      if (forced) {
        router.replace(next);
        router.refresh();
      } else {
        setChanged(true);
      }
      return;
    }
    const problem = await readProblem(response);
    if (problem.code === "wrong_password") {
      setError("current_password", {
        message: "This is not your current password.",
      });
      setFocus("current_password");
    } else if (problem.code === "too_many_attempts") {
      setFailure(`Too many wrong passwords. ${tryAgainIn(response)}`);
    } else if (fieldError(problem, "new_password")) {
      setError("new_password", {
        message: fieldError(problem, "new_password"),
      });
      setFocus("new_password");
    } else {
      setFailure(failureMessage(problem, "Changing the password", new Set()));
    }
  }

  if (changed) {
    return (
      <div className="space-y-4">
        <p role="status" className="text-base">
          Your password is changed. You were signed out on your other devices.
        </p>
        <Button asChild size="lg" className="h-11">
          <Link href={next}>Continue</Link>
        </Button>
      </div>
    );
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(changePassword)(event)}
      className="space-y-5"
    >
      <FormField
        id="current_password"
        label={forced ? "Temporary password" : "Current password"}
        error={errors.current_password?.message}
      >
        <PasswordInput
          id="current_password"
          autoComplete="current-password"
          enterKeyHint="next"
          showLabel={
            forced ? "Show temporary password" : "Show current password"
          }
          aria-invalid={errors.current_password ? true : undefined}
          aria-describedby={fieldDescription("current_password", {
            error: errors.current_password?.message,
          })}
          {...register("current_password")}
        />
      </FormField>
      <FormField
        id="new_password"
        label="New password"
        hint={NEW_PASSWORD_HINT}
        error={errors.new_password?.message}
      >
        <PasswordInput
          id="new_password"
          autoComplete="new-password"
          enterKeyHint="next"
          showLabel="Show new password"
          aria-invalid={errors.new_password ? true : undefined}
          aria-describedby={fieldDescription("new_password", {
            hint: NEW_PASSWORD_HINT,
            error: errors.new_password?.message,
          })}
          {...register("new_password")}
        />
      </FormField>
      <FormField
        id="repeated_password"
        label="New password again"
        error={errors.repeated_password?.message}
      >
        <PasswordInput
          id="repeated_password"
          autoComplete="new-password"
          enterKeyHint="go"
          showLabel="Show new password again"
          aria-invalid={errors.repeated_password ? true : undefined}
          aria-describedby={fieldDescription("repeated_password", {
            error: errors.repeated_password?.message,
          })}
          {...register("repeated_password")}
        />
      </FormField>
      <div className="flex flex-col gap-3 sm:flex-row">
        <Button
          type="submit"
          size="lg"
          className="h-11 sm:flex-1"
          disabled={isSubmitting}
        >
          {isSubmitting && <Spinner aria-hidden="true" />}
          {isSubmitting ? "Changing…" : "Change password"}
        </Button>
        {!forced && (
          <Button asChild variant="outline" size="lg" className="h-11">
            <Link href={next}>Cancel</Link>
          </Button>
        )}
      </div>
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
    </form>
  );
}
