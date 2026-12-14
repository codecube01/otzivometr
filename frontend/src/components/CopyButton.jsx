import { useEffect, useState } from 'react';

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const done = document.execCommand('copy');
    area.remove();
    return done;
  }
}

export default function CopyButton({ text, label, doneLabel = 'Скопировано', className = 'btn btn-quiet' }) {
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (!done) return undefined;
    const timer = setTimeout(() => setDone(false), 2000);
    return () => clearTimeout(timer);
  }, [done]);
  return (
    <button type="button" className={className} onClick={async () => setDone(await copy(text))} aria-live="polite">
      {done ? doneLabel : label}
    </button>
  );
}
