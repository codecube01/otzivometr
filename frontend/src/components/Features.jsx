import { useEffect, useRef, useState } from 'react';
import { motion, useInView, useReducedMotion } from 'framer-motion';
import CountUp from './CountUp.jsx';
import Reveal from './Reveal.jsx';
import Stars from './Stars.jsx';

const BARS = [4.7, 4.8, 4.6, 4.4, 4.5, 4.1, 3.8, 4.0, 4.3, 4.6, 4.7, 4.8];

function MiniChart() {
  return (
    <div className="mini-chart" aria-hidden="true">
      {BARS.map((value, i) => (
        <motion.span
          key={i}
          className={value < 4.2 ? 'mini-bar low' : 'mini-bar'}
          style={{ height: `${((value - 3) / 2) * 100}%` }}
          initial={{ scaleY: 0 }}
          whileInView={{ scaleY: 1 }}
          viewport={{ once: true, margin: '-40px' }}
          transition={{ duration: 0.5, delay: 0.15 + i * 0.05, ease: 'easeOut' }}
        />
      ))}
    </div>
  );
}

const THEMES = [
  { kind: 'good', title: 'Мастера помнят пожелания', count: 34 },
  { kind: 'good', title: 'Результат держится долго', count: 27 },
  { kind: 'bad', title: 'Не дозвониться до администратора', count: 12 },
  { kind: 'bad', title: 'Приём начинается с опозданием', count: 9 },
];

const REPLY =
  'Сорок минут ожидания без единого слова от нас — это наша ошибка, и оправдывать её нечем. Мы уже разбираемся, почему запись в тот день съехала. Напишите нам в сообщения — хотим услышать подробности и исправить впечатление.';

function TypedReply() {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: '-80px' });
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(reduced ? REPLY.length : 0);

  useEffect(() => {
    if (!inView || reduced) return undefined;
    const timer = setInterval(() => {
      setShown((n) => {
        if (n >= REPLY.length) {
          clearInterval(timer);
          return n;
        }
        return n + 2;
      });
    }, 22);
    return () => clearInterval(timer);
  }, [inView, reduced]);

  const done = shown >= REPLY.length;
  return (
    <p ref={ref} className="typed" aria-label={REPLY}>
      <span aria-hidden="true">{REPLY.slice(0, shown)}</span>
      {!done && <span className="caret" aria-hidden="true" />}
      <span className="typed-ghost" aria-hidden="true">{REPLY.slice(shown)}</span>
    </p>
  );
}

export default function Features() {
  return (
    <section className="features" aria-labelledby="features-title">
      <Reveal as="h2" id="features-title" className="section-title">
        Что будет в разборе
      </Reveal>
      <div className="bento">
        <Reveal className="tile tile-numbers">
          <h3>Цифры без догадок</h3>
          <p>Оценка по месяцам, доля негатива и сколько плохих отзывов остались без вашего ответа. Считает код, а не нейросеть.</p>
          <div className="numbers-demo">
            <div className="big-rating">
              <CountUp to={4.6} decimals={1} />
              <Stars value={5} size={14} />
            </div>
            <MiniChart />
          </div>
        </Reveal>

        <Reveal className="tile tile-themes" delay={0.08}>
          <h3>За что любят и что раздражает</h3>
          <p>Темы собраны из всех отзывов, у каждой — настоящие цитаты клиентов.</p>
          <ul className="theme-chips">
            {THEMES.map((theme, i) => (
              <motion.li
                key={theme.title}
                className={`chip ${theme.kind}`}
                initial={{ opacity: 0, x: -14 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true, margin: '-40px' }}
                transition={{ duration: 0.35, delay: 0.25 + i * 0.12 }}
              >
                <span>{theme.title}</span>
                <span className="chip-count tnum">{theme.count}</span>
              </motion.li>
            ))}
          </ul>
        </Reveal>

        <Reveal className="tile tile-reply">
          <h3>Готовые ответы на негатив</h3>
          <p>К каждому плохому отзыву без ответа — черновик, который не стыдно опубликовать.</p>
          <div className="reply-demo">
            <p className="voice reply-review">«Ждал сорок минут после назначенного времени, и никто даже не извинился»</p>
            <TypedReply />
          </div>
        </Reveal>

        <Reveal className="tile tile-bot" delay={0.08}>
          <h3>Новые отзывы — сразу в Telegram</h3>
          <p>Подписка в один тап. Плохой отзыв приходит вместе с вариантом ответа, пока клиент ещё ждёт реакции.</p>
          <div className="chat-demo" aria-hidden="true">
            <motion.div
              className="bubble"
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              whileInView={{ opacity: 1, y: 0, scale: 1 }}
              viewport={{ once: true, margin: '-60px' }}
              transition={{ duration: 0.4, delay: 0.35 }}
            >
              <strong>Новый отзыв</strong> <span className="bubble-stars">★★☆☆☆</span>
              <span className="voice bubble-text">«Администратор не предупредила о переносе, приехала зря»</span>
            </motion.div>
            <motion.div
              className="bubble draft"
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              whileInView={{ opacity: 1, y: 0, scale: 1 }}
              viewport={{ once: true, margin: '-60px' }}
              transition={{ duration: 0.4, delay: 1.0 }}
            >
              <strong>Как можно ответить</strong>
              <span>Вы приехали впустую, потому что мы не предупредили о переносе, — это наша вина…</span>
            </motion.div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}
