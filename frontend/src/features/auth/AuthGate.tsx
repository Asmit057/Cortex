"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Lock } from "lucide-react";
import { LOGIN_REQUIRED_EVENT } from "@/core/api/client";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { AuthAPI, sessionKey, useSession } from "./session";

/** Shows the login form instead of its children while a login is needed. */
export function AuthGate({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { data: session, isPending } = useSession();

  useEffect(() => {
    const showLogin = () =>
      queryClient.setQueryData(sessionKey, {
        authenticated: false,
        password_required: true,
      });
    window.addEventListener(LOGIN_REQUIRED_EVENT, showLogin);
    return () => window.removeEventListener(LOGIN_REQUIRED_EVENT, showLogin);
  }, [queryClient]);

  if (isPending) {
    return (
      <p
        role='status'
        className='flex items-center justify-center gap-3 px-6 py-32 text-muted-foreground'
      >
        <Loader2 className='h-5 w-5 animate-spin' />
        Connecting. The first visit after a while can take a minute.
      </p>
    );
  }

  if (session && !session.authenticated) return <LoginForm />;

  // Also when the backend can't be reached: the dashboard explains that itself
  return children;
}

function LoginForm() {
  const queryClient = useQueryClient();
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: AuthAPI.login,
    onSuccess: (session) => queryClient.setQueryData(sessionKey, session),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate(password);
  };

  return (
    <form
      onSubmit={handleSubmit}
      className='mx-auto flex w-full max-w-sm flex-col gap-4 px-6 py-24'
    >
      <Lock className='h-8 w-8 text-muted-foreground' />
      <h1 className='text-2xl font-bold tracking-tight text-foreground'>
        Log in to CortexDocs
      </h1>
      <label htmlFor='password' className='text-sm font-medium text-foreground'>
        Password
      </label>
      <Input
        id='password'
        type='password'
        autoComplete='current-password'
        autoFocus
        required
        maxLength={256}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        aria-invalid={login.isError}
        aria-describedby={login.isError ? "login-error" : undefined}
      />
      {login.isError && (
        <p id='login-error' role='alert' className='text-sm text-red-600'>
          {login.error.message}
        </p>
      )}
      <Button type='submit' disabled={login.isPending}>
        {login.isPending ? "Logging in..." : "Log in"}
      </Button>
    </form>
  );
}

export function LogoutButton() {
  const queryClient = useQueryClient();
  const { data: session } = useSession();
  const logout = useMutation({
    mutationFn: AuthAPI.logout,
    onSuccess: (next) => {
      // Don't keep documents in memory for the next person at this screen
      queryClient.removeQueries({ queryKey: ["dashboard"] });
      queryClient.setQueryData(sessionKey, next);
    },
  });

  if (!session?.password_required) return null;
  return (
    <Button
      variant='ghost'
      size='sm'
      onClick={() => logout.mutate()}
      disabled={logout.isPending}
    >
      Log out
    </Button>
  );
}
