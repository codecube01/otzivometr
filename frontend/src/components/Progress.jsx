import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { rating, reviewsCount } from '../format.js';

const MAX = 300;

export default function Progress({ status, progress }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  const [analyzingSince, setAnalyzingSince] = useState(null);
  useEffect(() => {
    if (status === 'analyzing' && analyzingSince === null) setAnalyzingSince(seconds);
  }, [status, seconds, analyzingSince]);

  const textMode = !progress.total && status === 'analyzing';
  const target = Math.min(progress.total || MAX, MAX);
  const loaded = progress.loaded || 0;
  const analyzing = status === 'analyzing';
  const inAnalysis = analyzingSince === null ? 0 : seconds - analyzingSince;

  const steps = [];
  if (!textMode) {
    steps.push({
      state: progress.found ? 'done' : 'active',
      text: progress.found
        ? `Нашли карточку: рейтинг ${rating(progress.rating)}, ${reviewsCount(progress.total)}`
        : 'Ищем карточку в 2ГИС',
    });
    steps.push({
      state: analyzing ? 'done' : progress.found ? 'active' : 'todo',
      text: analyzing ? `Прочитали ${reviewsCount(loaded)}` : `Читаем отзывы: ${loaded} из ${target}`,
    });
  } else {
    steps.push({ state: 'done', text: `Приняли текст: ${reviewsCount(loaded)}` });
  }
  steps.push({
    state: analyzing ? (inAnalysis >= 14 ? 'done' : 'active') : 'todo',
    text: 'Ищем, за что вас любят и что раздражает',
  });
  steps.push({ state: analyzing && inAnalysis >= 14 ? 'active' : 'todo', text: 'Пишем ответы на негатив и шаги на неделю' });

  const share = analyzing ? Math.min(0.96, 0.3 + 0.66 * (1 - Math.exp(-inAnalysis / 16))) : 0.04 + 0.26 * (loaded / target || 0);

  return (
    <section className="progress" aria-live="polite">
      <h1>Разбираем отзывы</h1>
      <p className="lead">Обычно это занимает 30–40 секунд. Страницу можно не закрывать — ссылка уже постоянная.</p>
      <div className="progress-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}>
        <motion.span animate={{ width: `${share * 100}%` }} transition={{ duration: 0.8, ease: 'easeOut' }} />
      </div>
      <ol className="progress-steps">
        {steps.map((step) => (
          <motion.li
            key={step.text.slice(0, 12)}
            className={step.state}
            initial={{ opacity: 0, x: -10 }}
            animate={{ opacity: step.state === 'todo' ? 0.45 : 1, x: 0 }}
            transition={{ duration: 0.35 }}
          >
            <span className="step-dot" aria-hidden="true" />
            {step.text}
          </motion.li>
        ))}
      </ol>
    </section>
  );
}
