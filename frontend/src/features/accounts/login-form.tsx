"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Spinner } from "@/shared/ui/spinner";

const signInSchema = z.object({
  username: z.string().trim().min(1, "Enter your username."),
  password: z.string().min(1, "Enter your password."),
});

type SignIn = z.infer<typeof signInSchema>;

interface Problem {
  code?: string;
  detail?: string;
  request_id?: string;
}

// The API's own wording for these is written for people (WI-006).
const explainedCodes = new Set([
  "invalid_credentials",
  "account_not_active",
  "too_many_attempts",
]);

/** What to tell the person when signing in did not work. */
export async function failureMessage(response: Response): Promise<string> {
  const problem = (await response.json().catch(() => ({}))) as Problem;
  if (problem.code === "too_many_attempts") {
    const seconds = Number(response.headers.get("retry-after") ?? "0");
    const minutes = Math.max(1, Math.ceil(seconds / 60));
    return `Too many failed attempts. Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
  }
  if (problem.code && explainedCodes.has(problem.code) && problem.detail) {
    return problem.detail;
  }
  const reference = problem.request_id
    ? ` If it keeps failing, give an administrator the reference ${problem.request_id}.`
    : "";
  return `Signing in did not work. Try again.${reference}`;
}

/**
 * Username and password, sent to the API, which sets the session cookie. Which
 * of the two was wrong is never said (spec section 17.2).
 */
export function LoginForm({ next }: { next: string }) {
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignIn>({ resolver: zodResolver(signInSchema) });

  async function signIn(values: SignIn) {
    setFailure(null);
    let response: Response;
    try {
      response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(values),
      });
    } catch {
      setFailure(
        "N2Watch could not be reached. Check your connection and try again.",
      );
      return;
    }
    if (!response.ok) {
      setFailure(await failureMessage(response));
      return;
    }
    router.replace(next);
    router.refresh();
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(signIn)(event)}
      className="space-y-5"
    >
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
      <Field
        id="username"
        label="Username"
        error={errors.username?.message}
        input={
          <Input
            id="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            className="h-11"
            aria-invalid={errors.username ? true : undefined}
            aria-describedby={errors.username ? "username-error" : undefined}
            {...register("username")}
          />
        }
      />
      <Field
        id="password"
        label="Password"
        error={errors.password?.message}
        input={
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            className="h-11"
            aria-invalid={errors.password ? true : undefined}
            aria-describedby={errors.password ? "password-error" : undefined}
            {...register("password")}
          />
        }
      />
      <Button
        type="submit"
        size="lg"
        className="w-full"
        disabled={isSubmitting}
      >
        {isSubmitting && <Spinner aria-hidden="true" />}
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}

function Field({
  id,
  label,
  error,
  input,
}: {
  id: string;
  label: string;
  error: string | undefined;
  input: React.ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {input}
      {error && (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
