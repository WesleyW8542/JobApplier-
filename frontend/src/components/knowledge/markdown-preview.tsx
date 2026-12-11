"use client";

import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/**
 * Renders the user's own markdown. react-markdown never renders raw HTML, so pasted
 * <script> or <img onerror> stays inert text. Links open in a new tab without referrer.
 */
export function MarkdownPreview({ source }: { source: string }) {
  // Show [[wikilinks]] as plain text, matching how the backend indexes them.
  const text = source.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, target, alias) => alias ?? target);
  return (
    <div className="markdown text-sm leading-6 text-slate-800">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-indigo-600 underline">
              {children}
            </a>
          ),
          img: ({ alt }) => <span className="text-slate-400">[image: {alt || "untitled"}]</span>,
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
