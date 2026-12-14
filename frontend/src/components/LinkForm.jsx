import { useId, useState } from 'react';
import { SUBMIT_ERRORS } from '../App.jsx';

export default function LinkForm({ onSubmit, startWithText = false, compact = false }) {
  const [mode, setMode] = useState(startWithText ? 'text' : 'url');
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const fieldId = useId();
  const errorId = useId();

  async function handle(event) {
    event.preventDefault();
    if (busy || !value.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await onSubmit(mode === 'url' ? { url: value.trim() } : { text: value });
    } catch (err) {
      setError(err.code in SUBMIT_ERRORS ? err.code : 'network');
      setBusy(false);
    }
  }

  function switchMode(next) {
    setMode(next);
    setValue('');
    setError(null);
  }

  return (
    <form className={compact ? 'link-form compact' : 'link-form'} onSubmit={handle} noValidate>
      <label className="field-label" htmlFor={fieldId}>
        {mode === 'url' ? 'Ссылка на карточку в 2ГИС' : 'Отзывы текстом, между отзывами — пустая строка'}
      </label>
      {mode === 'url' ? (
        <div className="field-row">
          <input
            id={fieldId}
            className="field"
            type="url"
            inputMode="url"
            autoComplete="off"
            placeholder="https://2gis.ru/moscow/firm/…"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? errorId : undefined}
          />
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? 'Открываем…' : 'Разобрать отзывы'}
          </button>
        </div>
      ) : (
        <>
          <textarea
            id={fieldId}
            className="field area"
            rows={7}
            placeholder={'Хожу сюда третий год, мастер помнит, как я люблю…\n\nЖдали сорок минут, никто не извинился…'}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? errorId : undefined}
          />
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? 'Открываем…' : 'Разобрать текст'}
          </button>
        </>
      )}
      {error && (
        <p className="field-error" id={errorId} role="alert">
          {SUBMIT_ERRORS[error]}
        </p>
      )}
      <p className="form-switch">
        {mode === 'url' ? (
          <>
            Нет карточки в 2ГИС?{' '}
            <button type="button" className="link" onClick={() => switchMode('text')}>
              Вставьте отзывы текстом
            </button>
          </>
        ) : (
          <button type="button" className="link" onClick={() => switchMode('url')}>
            Вернуться к ссылке на 2ГИС
          </button>
        )}
      </p>
    </form>
  );
}
