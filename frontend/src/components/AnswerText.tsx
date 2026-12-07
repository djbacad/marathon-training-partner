import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { Source } from '../types';

export default function AnswerText({
  text,
  sources,
  onSource,
}: {
  text: string;
  sources: Source[];
  onSource: (source: Source) => void;
}) {
  const markdown = text.replace(/\[(\d+)\](?!\()/g, (_, n) =>
    sources.some((s) => s.ref === Number(n)) ? '[' + n + '](#ref-' + n + ')' : '',
  );
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        a: ({ href, children }) => {
          const ref = href?.match(/^#ref-(\d+)$/);
          const src = ref && sources.find((s) => s.ref === Number(ref[1]));
          return src ? (
            <button className="cite" title={src.title} onClick={() => onSource(src)}>
              {src.ref}
            </button>
          ) : (
            <a href={href} target="_blank" rel="noreferrer">
              {children}
            </a>
          );
        },
      }}
    >
      {markdown}
    </ReactMarkdown>
  );
}
