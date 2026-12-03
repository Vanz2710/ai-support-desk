import ReactMarkdown from "react-markdown";

// react-markdown escapes raw HTML and strips unsafe URLs (javascript: etc.) by default.
export function Markdown({ children }: { children: string }) {
  return (
    <div className="prose prose-zinc dark:prose-invert max-w-none prose-pre:bg-zinc-900 prose-pre:text-zinc-100 prose-code:before:content-none prose-code:after:content-none">
      <ReactMarkdown
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
          img: () => null, // answers never need images; don't load remote content
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
