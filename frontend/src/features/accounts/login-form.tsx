"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import type { components } from "@/shared/api/schema";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Spinner } from "@/shared/ui/spinner";

type Problem = Partial<components["schemas"]["Problem"]>;
type ProblemCode = components["schemas"]["ProblemCode"];

const signInSchema = z.object({
  username: z.string().trim().min(1, "Enter your username."),
  password: z.string().min(1, "Enter your password."),
});

type SignIn = z.infer<typeof signInSchema>;

// The API's own wording for these is written for people (WI-006).
const explainedCodes = new Set<ProblemCode>([
  "invalid_credentials",
  "account_not_active",
]);

async function failureMessage(response: Response): Promise<string> {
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
  const [passwordShown, setPasswordShown] = useState(false);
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
      setFailure(
        "N2Watch could not be reached. Check your connection and try again.",
      );
      return;
    }
    if (!response.ok) {
      setFailure(await failureMessage(response));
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
      <Field id="username" label="Username" error={errors.username?.message}>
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
      </Field>
      <Field id="password" label="Password" error={errors.password?.message}>
        <div className="relative">
          <Input
            id="password"
            type={passwordShown ? "text" : "password"}
            autoComplete="current-password"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="go"
            className="h-11 pr-12"
            aria-invalid={errors.password ? true : undefined}
            aria-describedby={errors.password ? "password-error" : undefined}
            {...register("password")}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="absolute inset-y-0 right-0 h-11 w-11"
            aria-label="Show password"
            aria-pressed={passwordShown}
            onClick={() => setPasswordShown((shown) => !shown)}
          >
            {passwordShown ? (
              <EyeOff aria-hidden="true" />
            ) : (
              <Eye aria-hidden="true" />
            )}
          </Button>
        </div>
      </Field>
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

function Field({
  id,
  label,
  error,
  children,
}: {
  id: string;
  label: string;
  error: string | undefined;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {error && (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
