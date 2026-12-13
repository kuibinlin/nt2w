"use client";

import { zodResolver } from "@hookform/resolvers/zod";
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
import {
  MAX_PASSWORD_LENGTH,
  MIN_PASSWORD_LENGTH,
  PASSWORD_HINT,
  USERNAME_PATTERN,
  USERNAME_RULE,
} from "@/shared/lib/account-rules";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { fieldDescription, FormField } from "@/shared/ui/form-field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";

const USERNAME_HINT =
  "3 to 32 letters, digits, dots, dashes or underscores. You sign in with it.";

const registrationSchema = z.object({
  username: z.string().trim().regex(USERNAME_PATTERN, USERNAME_RULE),
  email: z
    .string()
    .trim()
    .email("Enter an email address, like name@example.org."),
  password: z
    .string()
    .min(MIN_PASSWORD_LENGTH, `Use at least ${MIN_PASSWORD_LENGTH} characters.`)
    .max(MAX_PASSWORD_LENGTH, `Use at most ${MAX_PASSWORD_LENGTH} characters.`),
});

type Registration = z.infer<typeof registrationSchema>;
type Field = keyof Registration;

/** Ask for an account. It waits until an administrator approves it. */
export function RegistrationForm() {
  const [failure, setFailure] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Registration>({ resolver: zodResolver(registrationSchema) });

  async function requestAccount(values: Registration) {
    setFailure(null);
    let response: Response;
    try {
      response = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(values),
      });
    } catch {
      setFailure(UNREACHABLE);
      return;
    }
    if (response.ok) {
      setSent(true);
      return;
    }
    const problem = await readProblem(response);
    const fieldsAtFault = (["username", "email", "password"] as Field[]).filter(
      (field) => fieldError(problem, field),
    );
    fieldsAtFault.forEach((field, index) => {
      setError(
        field,
        { message: fieldError(problem, field) },
        { shouldFocus: index === 0 },
      );
    });
    if (fieldsAtFault.length > 0) return;
    if (problem.code === "too_many_attempts") {
      setFailure(
        `Too many requests for accounts just now. ${tryAgainIn(response)}`,
      );
    } else if (problem.code === "not_found") {
      setFailure(
        "Requests for accounts have just been closed. Ask an administrator for an account.",
      );
    } else {
      // For too many requests from one network, the API's own wording says
      // when to try again.
      setFailure(
        failureMessage(
          problem,
          "Sending the request",
          new Set(["too_many_requests"]),
        ),
      );
    }
  }

  if (sent) {
    // The same words whether or not an account was made: a username or email
    // another account has is not refused, so that nobody learns who has an
    // account here (spec section 17.2). They say so, so that nobody waits
    // for an approval that will not come (UX-111).
    return (
      <p role="status" className="text-base">
        Your request is sent. If no account here already uses this username or
        email address, an administrator will look at it. No email will tell you
        when they have approved it: try signing in later, with the username and
        password you chose. If you already have an account, sign in with that
        one.
      </p>
    );
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void handleSubmit(requestAccount)(event)}
      className="space-y-5"
    >
      <FormField
        id="username"
        label="Username"
        hint={USERNAME_HINT}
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
          aria-describedby={fieldDescription("username", {
            hint: USERNAME_HINT,
            error: errors.username?.message,
          })}
          {...register("username")}
        />
      </FormField>
      <FormField id="email" label="Email" error={errors.email?.message}>
        <Input
          id="email"
          type="email"
          inputMode="email"
          autoComplete="email"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="next"
          className="h-11"
          aria-invalid={errors.email ? true : undefined}
          aria-describedby={fieldDescription("email", {
            error: errors.email?.message,
          })}
          {...register("email")}
        />
      </FormField>
      <FormField
        id="password"
        label="Password"
        hint={PASSWORD_HINT}
        error={errors.password?.message}
      >
        <PasswordInput
          id="password"
          autoComplete="new-password"
          enterKeyHint="go"
          aria-invalid={errors.password ? true : undefined}
          aria-describedby={fieldDescription("password", {
            hint: PASSWORD_HINT,
            error: errors.password?.message,
          })}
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
        {isSubmitting ? "Sending…" : "Request an account"}
      </Button>
      {failure && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{failure}</AlertDescription>
        </Alert>
      )}
    </form>
  );
}
