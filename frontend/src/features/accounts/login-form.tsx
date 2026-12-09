"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { PasswordInput } from "@/features/accounts/password-input";
import {
  failureMessage,
  readProblem,
  tryAgainIn,
  UNREACHABLE,
} from "@/shared/api/problem";
import type { components } from "@/shared/api/schema";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { FormField } from "@/shared/ui/form-field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";

type ProblemCode = components["schemas"]["ProblemCode"];

const signInSchema = z.object({
  username: z.string().trim().min(1, "Enter your username."),
  password: z.string().min(1, "Enter your password."),
});

type SignIn = z.infer<typeof signInSchema>;

// The API's own wording for these is written for people (WI-006, WI-029).
const explainedCodes = new Set<ProblemCode>([
  "invalid_credentials",
  "account_not_active",
  "too_many_requests",
]);

async function signInFailure(response: Response): Promise<string> {
  const problem = await readProblem(response);
  if (problem.code === "too_many_attempts") {
    return `Too many failed attempts. ${tryAgainIn(response)}`;
  }
  return failureMessage(problem, "Signing in", explainedCodes);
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
    resetField,
    setFocus,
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
      setFailure(UNREACHABLE);
      return;
    }
    if (!response.ok) {
      setFailure(await signInFailure(response));
      // After a refusal the password is the thing to type again.
      if (response.status === 401) {
        resetField("password");
        setFocus("password");
      }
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
      <FormField
        id="username"
        label="Username"
        error={errors.username?.message}
      >
        <Input
          id="username"
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="next"
          className="h-11"
          aria-invalid={errors.username ? true : undefined}
          aria-describedby={errors.username ? "username-error" : undefined}
          {...register("username")}
        />
      </FormField>
      <FormField
        id="password"
        label="Password"
        error={errors.password?.message}
      >
        <PasswordInput
          id="password"
          autoComplete="current-password"
          enterKeyHint="go"
          aria-invalid={errors.password ? true : undefined}
          aria-describedby={errors.password ? "password-error" : undefined}
          {...register("password")}
        />
      </FormField>
      <Button
        type="submit"
        size="lg"
        className="h-11 w-full"
        disabled={isSubmitting}
      >
        {isSubmitting && <Spinner aria-hidden="true" />}
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
      {/* Below the button, so that the fields do not move when it appears. */}
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
    </form>
  );
}
