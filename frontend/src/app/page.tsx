import { Chat } from "@/components/Chat";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col px-4 pt-8">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold">FastAPI Support Desk</h1>
        <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
          An AI assistant grounded in the{" "}
          <a href="https://fastapi.tiangolo.com/" target="_blank" rel="noopener noreferrer" className="underline">
            FastAPI documentation
          </a>
          . Not affiliated with the FastAPI project.
        </p>
        <p className="mt-3 rounded-lg bg-zinc-100 px-3 py-2 text-xs text-zinc-700 dark:bg-zinc-900 dark:text-zinc-300">
          <strong>Privacy:</strong> questions are processed by Google Gemini on its free tier, where Google may use
          them to improve its products and human reviewers may read them. Don&apos;t include personal or
          confidential information. Your optional email is stored only for follow-up and is never sent to the AI model.
        </p>
      </header>
      <Chat />
    </main>
  );
}
