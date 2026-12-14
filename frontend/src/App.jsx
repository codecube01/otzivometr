import { useCallback, useEffect, useState } from 'react';
import { createReport, getConfig } from './api.js';
import Landing from './components/Landing.jsx';
import ReportPage from './components/ReportPage.jsx';
import FreeNote from './components/FreeNote.jsx';

function slugFromPath() {
  const match = window.location.pathname.match(/^\/r\/([a-z0-9]+)\/?$/);
  return match ? match[1] : null;
}

export const SUBMIT_ERRORS = {
  bad_link: 'Не узнали ссылку. Нужна ссылка на карточку вида 2gis.ru/город/firm/…',
  bad_text: 'Текста слишком мало. Вставьте хотя бы пять отзывов, разделяя их пустой строкой.',
  rate_limited: 'Слишком много разборов за час. Попробуйте позже.',
  ai_limit: 'Бесплатные разборы на сервисе закончились. Готовые разборы по-прежнему открываются по ссылкам.',
  network: 'Не получилось связаться с сервером. Проверьте интернет и попробуйте ещё раз.',
};

export default function App() {
  const [slug, setSlug] = useState(slugFromPath);
  const [config, setConfig] = useState({ bot_username: '', example_slug: '', checks_left: null });

  // после каждого перехода остаток бесплатных разборов мог измениться
  useEffect(() => {
    getConfig().then(setConfig).catch(() => {});
  }, [slug]);

  useEffect(() => {
    const onPop = () => setSlug(slugFromPath());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const open = useCallback((next) => {
    window.history.pushState({}, '', next ? `/r/${next}` : '/');
    setSlug(next);
    window.scrollTo(0, 0);
  }, []);

  const submit = useCallback(
    async (payload) => {
      const { slug: created } = await createReport(payload);
      open(created);
    },
    [open],
  );

  return (
    <>
      <FreeNote left={config.checks_left} />
      {slug ? (
        <ReportPage key={slug} slug={slug} config={config} onHome={() => open(null)} onSubmit={submit} />
      ) : (
        <Landing config={config} onSubmit={submit} onOpen={open} />
      )}
    </>
  );
}
