import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Code2, Copy } from "lucide-react";
import { writeClipboardText } from "../lib/clipboard";

interface CodeBlockProps {
  lang: string;
  code: string;
}

const CodeBlock: React.FC<CodeBlockProps> = ({ lang, code }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await writeClipboardText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard blocked
    }
  };

  return (
    <div className="my-2.5 overflow-hidden rounded-xl border border-line bg-[var(--code-bg)]">
      <div className="flex items-center justify-between border-b border-line px-3 py-1.5 text-[11px] text-muted">
        <span className="font-mono uppercase tracking-wide">{lang || "code"}</span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() =>
              window.dispatchEvent(new CustomEvent("veil-open-ide", { detail: { lang: lang || "python", code } }))
            }
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-muted transition hover:bg-[var(--pill)] hover:text-ink"
          >
            <Code2 className="h-3 w-3" />
            <span>Open in IDE</span>
          </button>
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-muted transition hover:bg-[var(--pill)] hover:text-ink"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>
        </div>
      </div>
      <pre className="overflow-x-auto whitespace-pre p-3 font-mono text-[12.5px] leading-relaxed text-ink [tab-size:2]">
        <code className="whitespace-pre">{code}</code>
      </pre>
    </div>
  );
};

interface MarkdownBodyProps {
  text: string;
}

export const MarkdownBody: React.FC<MarkdownBodyProps> = ({ text }) => (
  <div className="veil-prose text-[14px]">
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        code({ className, children, ...props }) {
          const match = /language-(\w+)/.exec(className || "");
          const raw = String(children ?? "").replace(/\n$/, "");
          const isBlock = Boolean(match) || raw.includes("\n");
          if (isBlock) {
            return <CodeBlock lang={match ? match[1] : ""} code={raw} />;
          }
          return (
            <code
              className="rounded-md bg-[var(--inline-code)] px-1.5 py-0.5 font-mono text-[12.5px] text-ink"
              {...props}
            >
              {children}
            </code>
          );
        },
        pre({ children }) {
          return <>{children}</>;
        },
      }}
    >
      {text}
    </ReactMarkdown>
  </div>
);
