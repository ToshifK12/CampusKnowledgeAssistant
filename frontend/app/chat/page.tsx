"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const API_BASE_URL = (
    process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

const TOKEN_STORAGE_KEY = "campus_access_token";

type Citation = {
    source_id: string;
    chunk_id: number;
    document_id: number;
    title: string;
    page: number;
    url: string;
};

type AskResponse = {
    answer: string;
    citations: Citation[];
    found: boolean;
};

export default function ChatPage() {
    const router = useRouter();

    const [question, setQuestion] = useState("");
    const [answer, setAnswer] = useState("");
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [found, setFound] = useState<boolean | null>(null);
    const [citations, setCitations] = useState<Citation[]>([]);

    const uniqueCitations = Array.from(
        new Map(
            citations.map((citation) => [
                `${citation.document_id}-${citation.page}`,
                citation,
            ])
        ).values()
    );

    useEffect(() => {
        const token = sessionStorage.getItem(TOKEN_STORAGE_KEY);

        if (!token) {
            router.replace("/login");
        }
    }, [router]);

    async function handleAsk() {
        if (loading) {
            return;
        }

        const cleanedQuestion = question.trim();

        if (!cleanedQuestion) {
            setError("Please enter a question.");
            return;
        }

        const token = sessionStorage.getItem(TOKEN_STORAGE_KEY);

        if (!token) {
            router.replace("/login");
            return;
        }

        setLoading(true);
        setError("");
        setAnswer("");
        setFound(null);
        setCitations([]);

        try {
            const response = await fetch(`${API_BASE_URL}/ask`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    Authorization: `Bearer ${token}`,
                },
                body: JSON.stringify({
                    question: cleanedQuestion,
                }),
            });

            if (response.status === 401) {
                sessionStorage.removeItem(TOKEN_STORAGE_KEY);

                throw new Error(
                    "Your session is invalid or expired. Please sign in again."
                );
            }

            if (response.status === 403) {
                throw new Error(
                    "You do not have permission to access this resource."
                );
            }

            if (response.status === 422) {
                throw new Error("Please enter a valid question.");
            }

            if (response.status === 504) {
                throw new Error(
                    "The assistant took too long to respond. Please try again."
                );
            }

            if (response.status === 503) {
                throw new Error(
                    "The service is temporarily unavailable. Please try again later."
                );
            }

            if (!response.ok) {
                throw new Error(
                    "Could not generate an answer. Please try again."
                );
            }

            const data: AskResponse = await response.json();

            if (
                typeof data?.answer !== "string" ||
                typeof data?.found !== "boolean" ||
                !Array.isArray(data?.citations)
            ) {
                throw new Error("The server returned an unexpected response.");
            }

            setAnswer(data.answer);
            setFound(data.found);
            setCitations(data.citations);
        } catch (error) {
            if (error instanceof TypeError) {
                setError(
                    "Could not connect to the assistant. Please try again."
                );
            } else if (error instanceof Error) {
                setError(error.message);
            } else {
                setError("Something went wrong. Please try again.");
            }
        } finally {
            setLoading(false);
        }
    }

    function handleLogout() {
        sessionStorage.removeItem(TOKEN_STORAGE_KEY);
        router.replace("/login");
    }

    return (
        <main className="min-h-screen bg-zinc-950 px-6 py-12 text-zinc-100">
            <div className="mx-auto max-w-3xl">
                <header className="mb-10 flex items-center justify-between gap-4">
                    <h1 className="text-2xl font-bold">
                        Campus Knowledge Assistant
                    </h1>

                    <button
                        type="button"
                        onClick={handleLogout}
                        className="rounded-lg border border-zinc-700 px-4 py-2
                       text-sm transition hover:bg-zinc-800"
                    >
                        Sign out
                    </button>
                </header>

                <section className="rounded-2xl border border-zinc-800
                            bg-zinc-900 p-6 shadow-lg">
                    <h2 className="mb-2 text-xl font-semibold">
                        Ask a question
                    </h2>

                    <p className="mb-6 text-sm text-zinc-400">
                        Ask about university courses, policies, financial aid,
                        and student resources.
                    </p>

                    <form
                        onSubmit={(event) => {
                            event.preventDefault();
                            void handleAsk();
                        }}
                        className="space-y-4"
                    >
                        <label
                            htmlFor="question"
                            className="block text-sm font-medium"
                        >
                            Your question
                        </label>

                        <textarea
                            id="question"
                            name="question"
                            value={question}
                            onChange={(event) => setQuestion(event.target.value)}
                            placeholder="What is the prerequisite for CSCI 161?"
                            rows={4}
                            maxLength={2000}
                            required
                            disabled={loading}
                            className="w-full resize-y rounded-lg border
                         border-zinc-700 bg-zinc-950 p-4
                         text-zinc-100 outline-none
                         placeholder:text-zinc-500
                         focus:border-blue-500
                         disabled:opacity-60"
                        />

                        <div className="flex items-center justify-between">
                            <span className="text-xs text-zinc-400">
                                {question.length} / 2000
                            </span>

                            <button
                                type="submit"
                                disabled={loading || !question.trim()}
                                className="rounded-lg bg-blue-600 px-6 py-3
                           font-medium text-white transition
                           hover:bg-blue-500
                           disabled:cursor-not-allowed
                           disabled:opacity-50"
                            >
                                {loading ? "Searching..." : "Ask"}
                            </button>
                        </div>
                    </form>
                </section>

                {loading && (
                    <div
                        role="status"
                        className="mt-6 flex items-center gap-3
                       rounded-xl border border-zinc-800
                       bg-zinc-900 p-5"
                    >
                        <div
                            aria-hidden="true"
                            className="h-5 w-5 animate-spin rounded-full
                         border-2 border-zinc-600
                         border-t-blue-500"
                        />

                        <p className="text-zinc-300">
                            Searching university documents...
                        </p>
                    </div>
                )}

                {error && (
                    <div
                        role="alert"
                        className="mt-6 rounded-xl border border-red-900
                       bg-red-950/40 p-5 text-red-300"
                    >
                        <p>{error}</p>

                        <Link
                            href="/login"
                            className="mt-3 inline-block text-sm underline"
                        >
                            Return to sign in
                        </Link>
                    </div>
                )}

                {found === true && (
                    <section
                        aria-live="polite"
                        className="mt-6 rounded-2xl border border-zinc-800
                       bg-zinc-900 p-6"
                    >
                        <h2 className="mb-4 text-lg font-semibold text-blue-400">
                            Answer
                        </h2>

                        <p className="whitespace-pre-wrap leading-7 text-zinc-200">
                            {answer}
                        </p>

                        {uniqueCitations.length > 0 && (
                            <div className="mt-6 border-t border-zinc-700 pt-5">
                                <h3 className="mb-3 font-semibold">
                                    Sources
                                </h3>

                                <ul className="space-y-2">
                                    {uniqueCitations.map((citation) => (
                                        <li key={citation.source_id}>
                                            <a
                                                href={`${citation.url}#page=${citation.page}`}
                                                target="_blank"
                                                rel="noopener noreferrer"
                                                className="block rounded-xl border border-zinc-700 bg-zinc-950 p-4 transition hover:border-blue-500"
                                            >
                                                <p className="font-medium text-zinc-100">{citation.title}</p>
                                                <p className="mt-1 text-sm text-zinc-400">Page {citation.page}</p>
                                                <p className="mt-2 text-sm text-blue-400">Open source ↗</p>
                                            </a>
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                    </section>
                )}

                {found === false && (
                    <section
                        aria-live="polite"
                        className="mt-6 rounded-2xl border border-amber-900
                       bg-amber-950/30 p-6"
                    >
                        <h2 className="mb-3 font-semibold text-amber-300">
                            No supporting information found
                        </h2>

                        <p className="text-zinc-300">{answer}</p>

                        <p className="mt-3 text-sm text-zinc-400">
                            Try rephrasing your question or asking about
                            information covered by university documents.
                        </p>
                    </section>
                )}
            </div>
        </main>
    );
} 