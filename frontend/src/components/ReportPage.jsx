import { useEffect, useState } from 'react';
import { getReport } from '../api.js';
import LinkForm from './LinkForm.jsx';
import Logo from './Logo.jsx';
import Progress from './Progress.jsx';
import Report from './Report.jsx';

const ERRORS = {
  not_found: {
    title: 'Не нашли отзывы по этой ссылке',
    text: 'Возможно, ссылка ведёт не на карточку компании или у карточки ещё нет отзывов. Проверьте ссылку или вставьте отзывы текстом.',
    form: 'text',
  },
  source_down: {
    title: '2ГИС сейчас не отвечает',
    text: 'Попробуйте ещё раз через пару минут. Если отзывы под рукой — вставьте их текстом, разбор будет таким же.',
    form: 'text',
  },
  too_few: {
    title: 'Отзывов пока слишком мало для разбора',
    text: 'Нужно хотя бы пять отзывов с текстом — иначе выводы будут случайными. Можно разобрать другую карточку.',
    form: 'url',
  },
  llm_failed: {
    title: 'Не получилось разобрать отзывы',
    text: 'Отзывы прочитали, но разбор не собрался. Попробуйте ещё раз — обычно со второй попытки получается.',
    form: 'url',
  },
  ai_limit: {
    title: 'Бесплатные разборы закончились',
    text: 'Сервис исчерпал свой лимит обращений к ИИ, поэтому этот разбор не собрался. Готовые разборы по-прежнему открываются по ссылкам.',
    form: 'url',
  },
  missing: {
    title: 'Такого разбора нет',
    text: 'Ссылка устарела или в ней опечатка. Соберите разбор заново — это полминуты.',
    form: 'url',
  },
};

export default function ReportPage({ slug, config, onHome, onSubmit }) {
  const [state, setState] = useState({ status: 'fetching', progress: {} });

  useEffect(() => {
    let alive = true;
    let timer = null;
    let failures = 0;
    async function poll() {
      try {
        const body = await getReport(slug);
        if (!alive) return;
        failures = 0;
        setState(body);
        if (body.status === 'done' || body.status === 'error') return;
      } catch (err) {
        if (!alive) return;
        if (err.status === 404) {
          setState({ status: 'error', error: 'missing', progress: {} });
          return;
        }
        failures += 1;
        if (failures > 20) {
          setState({ status: 'error', error: 'llm_failed', progress: {} });
          return;
        }
      }
      timer = setTimeout(poll, 1000);
    }
    poll();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [slug]);

  const error = state.status === 'error' ? ERRORS[state.error] || ERRORS.llm_failed : null;

  return (
    <div className="page report-page">
      <header className="topbar">
        <Logo onClick={onHome} />
        <button type="button" className="topbar-link" onClick={onHome}>
          Новый разбор
        </button>
      </header>
      <main>
        {state.status === 'done' && <Report report={state.report} slug={slug} config={config} onHome={onHome} />}
        {(state.status === 'fetching' || state.status === 'analyzing') && (
          <Progress status={state.status} progress={state.progress || {}} />
        )}
        {error && (
          <section className="problem" role="alert">
            <h1>{error.title}</h1>
            <p className="lead">{error.text}</p>
            <LinkForm key={state.error} onSubmit={onSubmit} startWithText={error.form === 'text'} />
          </section>
        )}
      </main>
    </div>
  );
}
