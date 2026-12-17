"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

const TOKEN_STORAGE_KEY = "campus_access_token";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [signedInUsername, setSignedInUsername] = useState("");

  async function handleLogin() {
    if (loading) return;

    setLoading(true);
    setError("");
    setSignedInUsername("");

    try {
      sessionStorage.removeItem(TOKEN_STORAGE_KEY);

      const response = await fetch(`${API_BASE_URL}/auth/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          username: username.trim(),
          password,
        }),
      });

      if (response.status === 401) {
        throw new Error("Incorrect username or password.");
      }

      if (response.status === 422) {
        throw new Error("Check your username and password format.");
      }

      if (!response.ok) {
        throw new Error("Sign-in is temporarily unavailable. Try again later.");
      }

      const loginData = await response.json();

      if (
        typeof loginData?.access_token !== "string" ||
        !loginData.access_token.trim() ||
        loginData.token_type !== "bearer"
      ) {
        throw new Error("The sign-in service returned an unexpected response.");
      }

      const token = loginData.access_token;

      const profileResponse = await fetch(`${API_BASE_URL}/auth/me`, {
        headers: {
          Authorization: `Bearer ${token}`,
        },
        cache: "no-store",
      });

      if (profileResponse.status === 401) {
        throw new Error("Your login could not be verified. Please sign in again.");
      }

      if (!profileResponse.ok) {
        throw new Error("Your account could not be loaded. Try again later.");
      }

      const profile = await profileResponse.json();

      if (typeof profile?.username !== "string") {
        throw new Error("The account service returned an unexpected response.");
      }

      sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
      setSignedInUsername(profile.username);
      setPassword("");
      router.replace("/chat");
    } catch (error) {
      if (error instanceof TypeError) {
        setError("Could not connect to the sign-in service. Please try again.");
      } else if (error instanceof Error) {
        setError(error.message);
      } else {
        setError("Sign-in failed. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-zinc-950 px-6 py-12 text-zinc-100">
      <section className="w-full max-w-md rounded-2xl border border-zinc-800 bg-zinc-900 p-8 shadow-xl">
        <h1 className="text-2xl font-semibold">
          Campus Knowledge Assistant
        </h1>

        <p className="mt-2 text-sm text-zinc-400">
          Sign in to ask questions about university documents.
        </p>

        <form
          className="mt-8 space-y-5"
          aria-busy={loading}
          onSubmit={(event) => {
            event.preventDefault();
            void handleLogin();
          }}
        >
          <div>
            <label
              htmlFor="username"
              className="mb-2 block text-sm font-medium"
            >
              Username
            </label>

            <input
              id="username"
              name="username"
              type="text"
              autoComplete="username"
              required
              maxLength={50}
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={loading}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 outline-none focus:border-blue-400 disabled:opacity-60"
            />
          </div>

          <div>
            <label
              htmlFor="password"
              className="mb-2 block text-sm font-medium"
            >
              Password
            </label>

            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={loading}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 outline-none focus:border-blue-400 disabled:opacity-60"
            />
          </div>

          {error && (
            <p role="alert" className="text-sm text-red-300">
              {error}
            </p>
          )}

          {signedInUsername && (
            <p role="status" className="text-sm text-green-300">
              Signed in as {signedInUsername}.
            </p>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-blue-500 px-4 py-2 font-medium text-white hover:bg-blue-600 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </section>
    </main>
  );
}