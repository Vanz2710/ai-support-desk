import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { login } from "@/app/dashboard/actions";
import { isSignedIn } from "@/lib/session";

export const metadata: Metadata = { title: "Sign in · Support Desk", robots: { index: false } };

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-4">
      <h1 className="text-xl font-semibold">Agent dashboard</h1>
      <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">For the support team only.</p>
      <form action={login} className="mt-6 space-y-3">
        <label htmlFor="password" className="block text-sm font-medium">Password</label>
        <input
          id="password"
          name="password"
          type="password"
          required
          autoFocus
          autoComplete="current-password"
          className="w-full rounded-lg border border-zinc-300 bg-transparent px-3 py-2 dark:border-zinc-700"
        />
        <Suspense>
          <LoginStatus searchParams={searchParams} />
        </Suspense>
        <button type="submit" className="w-full rounded-lg bg-blue-600 py-2 font-medium text-white hover:bg-blue-700">
          Sign in
        </button>
      </form>
    </main>
  );
}

// Reads the request (cookie, ?error), so it streams in behind <Suspense>.
async function LoginStatus({ searchParams }: Pick<PageProps<"/login">, "searchParams">) {
  if (await isSignedIn()) redirect("/dashboard");
  const { error } = await searchParams;
  if (!error) return null;
  return <p role="alert" className="text-sm text-red-700 dark:text-red-400">That password is not correct.</p>;
}
