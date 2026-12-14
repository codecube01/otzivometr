import { useEffect, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import Stars from './Stars.jsx';

// Образец: отзывы придуманы для иллюстрации, это видно по подписи под карточкой.
const SAMPLES = [
  {
    author: 'Марина',
    when: '3 декабря',
    stars: 5,
    parts: [
      ['Хожу сюда третий год. ', null],
      ['Мастер помнит, как я люблю', 'good'],
      [', даже объяснять не нужно. Но ', null],
      ['записаться по телефону невозможно', 'bad'],
      [' — трубку берут через раз.', null],
    ],
    notes: [
      { kind: 'good', title: 'Мастера помнят пожелания', meta: '34 отзыва' },
      { kind: 'bad', title: 'Не дозвониться до администратора', meta: '12 отзывов, тема растёт' },
    ],
  },
  {
    author: 'Игорь',
    when: '28 ноября',
    stars: 2,
    parts: [
      ['Сделали быстро и аккуратно', 'good'],
      [', тут вопросов нет. А вот ', null],
      ['ждал сорок минут после назначенного времени', 'bad'],
      [', и никто даже не извинился.', null],
    ],
    notes: [
      { kind: 'good', title: 'Работают быстро и аккуратно', meta: '51 отзыв' },
      { kind: 'bad', title: 'Приём начинается с опозданием', meta: '9 отзывов' },
    ],
  },
  {
    author: 'Алия',
    when: '19 ноября',
    stars: 5,
    parts: [
      ['Чисто, уютно, ', null],
      ['угостили кофе, пока ждала', 'good'],
      ['. Цены выше, чем у соседей, зато ', null],
      ['результат держится месяц', 'good'],
      ['.', null],
    ],
    notes: [
      { kind: 'good', title: 'Заботятся, пока клиент ждёт', meta: '18 отзывов' },
      { kind: 'good', title: 'Результат держится долго', meta: '27 отзывов' },
    ],
  },
];

const HOLD_MS = 6800;

export default function Sample() {
  const reduced = useReducedMotion();
  const [index, setIndex] = useState(0);

  useEffect(() => {
    if (reduced) return undefined;
    const timer = setInterval(() => setIndex((i) => (i + 1) % SAMPLES.length), HOLD_MS);
    return () => clearInterval(timer);
  }, [reduced]);

  const sample = SAMPLES[index];
  let markOrder = 0;

  return (
    <figure className="sample" aria-label="Образец разбора отзыва">
      <div className="sample-stack" aria-hidden="true">
        <span className="sample-ghost g1" />
        <span className="sample-ghost g2" />
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={index}
          className="sample-body"
          initial={reduced ? false : { opacity: 0, y: 18, rotate: -1.2 }}
          animate={{ opacity: 1, y: 0, rotate: 0 }}
          exit={reduced ? undefined : { opacity: 0, y: -14, rotate: 1 }}
          transition={{ duration: 0.45, ease: [0.2, 0.7, 0.2, 1] }}
        >
          <div className="sample-card">
            <div className="sample-head">
              <span className="sample-author">{sample.author}</span>
              <Stars value={sample.stars} size={15} />
              <span className="sample-when">{sample.when}</span>
            </div>
            <p className="voice sample-text">
              {sample.parts.map(([text, kind], i) => {
                if (!kind) return <span key={i}>{text}</span>;
                const order = markOrder++;
                return (
                  <motion.mark
                    key={i}
                    className={`mark ${kind}`}
                    initial={reduced ? false : { backgroundSize: '0% 100%' }}
                    animate={{ backgroundSize: '100% 100%' }}
                    transition={{ duration: 0.7, delay: 0.55 + order * 0.95, ease: 'easeOut' }}
                  >
                    {text}
                  </motion.mark>
                );
              })}
            </p>
          </div>
          <ul className="sample-notes">
            {sample.notes.map((note, i) => (
              <motion.li
                key={note.title}
                className={`note ${note.kind}`}
                initial={reduced ? false : { opacity: 0, x: 24 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.4, delay: 1.0 + i * 0.95 }}
              >
                <span className="note-kind">{note.kind === 'good' ? 'Хвалят' : 'Жалуются'}</span>
                <span className="note-title">{note.title}</span>
                <span className="note-meta">{note.meta}</span>
              </motion.li>
            ))}
          </ul>
        </motion.div>
      </AnimatePresence>
      <figcaption className="sample-caption">Образец. В вашем разборе будут настоящие отзывы из карточки.</figcaption>
    </figure>
  );
}
