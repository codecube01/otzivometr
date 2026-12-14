import { date as formatDate } from '../format.js';
import Stars from './Stars.jsx';

/** Слова клиента: курсив, выбранный ИИ дословный фрагмент — под маркером. */
export default function Quote({ quote, kind, full = false }) {
  const { text, fragment } = quote;
  const at = fragment ? text.indexOf(fragment) : -1;
  return (
    <blockquote className={`quote ${kind || ''}`}>
      <p className="voice">
        {at === -1 ? (
          text
        ) : (
          <>
            {text.slice(0, at)}
            <mark className={`mark ${kind}`}>{fragment}</mark>
            {text.slice(at + fragment.length)}
          </>
        )}
      </p>
      {(quote.author || quote.date || quote.rating > 0) && (
        <footer className="quote-meta">
          {quote.rating > 0 && <Stars value={quote.rating} size={13} />}
          <span>{[quote.author, formatDate(quote.date)].filter(Boolean).join(', ')}</span>
        </footer>
      )}
    </blockquote>
  );
}
