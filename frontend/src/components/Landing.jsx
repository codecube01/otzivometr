import { motion } from 'framer-motion';
import Features from './Features.jsx';
import LinkForm from './LinkForm.jsx';
import Logo from './Logo.jsx';
import Reveal from './Reveal.jsx';
import Sample from './Sample.jsx';

const STEPS = [
  { title: 'Вставьте ссылку', text: 'Откройте свою карточку в 2ГИС, скопируйте адрес из браузера или нажмите «Поделиться».' },
  { title: 'Подождите полминуты', text: 'Отзывометр прочитает до 300 последних отзывов и соберёт из них разбор.' },
  { title: 'Действуйте', text: 'Скопируйте ответы на негатив, возьмите три шага на неделю и включите уведомления.' },
];

const rise = (delay) => ({
  initial: { opacity: 0, y: 20 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.6, delay, ease: [0.2, 0.7, 0.2, 1] },
});

export default function Landing({ config, onSubmit, onOpen }) {
  return (
    <div className="page landing">
      <header className="topbar">
        <Logo />
        {config.bot_username && (
          <a className="topbar-link" href={`https://t.me/${config.bot_username}`} target="_blank" rel="noreferrer">
            Бот в Telegram
          </a>
        )}
      </header>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <motion.h1 {...rise(0)}>Узнайте, за что вас любят клиенты и из‑за чего уходят</motion.h1>
            <motion.p className="lead" {...rise(0.12)}>
              Вставьте ссылку на свою карточку в 2ГИС. Через полминуты получите разбор отзывов: темы с цитатами,
              три шага на неделю и готовые ответы на негатив.
            </motion.p>
            <motion.div {...rise(0.24)}>
              <LinkForm onSubmit={onSubmit} />
              <p className="hero-aside">
                Бесплатно и без регистрации.
                {config.example_slug && (
                  <>
                    {' '}
                    <a
                      href={`/r/${config.example_slug}`}
                      onClick={(event) => {
                        event.preventDefault();
                        onOpen(config.example_slug);
                      }}
                    >
                      Посмотреть на примере
                    </a>
                  </>
                )}
              </p>
            </motion.div>
          </div>
          <motion.div className="hero-visual" {...rise(0.3)}>
            <Sample />
          </motion.div>
        </section>

        <Features />

        <section className="steps" aria-labelledby="steps-title">
          <Reveal as="h2" id="steps-title" className="section-title">
            Как это работает
          </Reveal>
          <ol className="steps-list">
            {STEPS.map((step, i) => (
              <Reveal as="li" key={step.title} delay={i * 0.1}>
                <span className="step-num tnum" aria-hidden="true">{i + 1}</span>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </Reveal>
            ))}
          </ol>
        </section>

        <Reveal as="section" className="closing" aria-labelledby="closing-title">
          <h2 id="closing-title">Отзывы уже написаны. Осталось их прочитать</h2>
          <LinkForm onSubmit={onSubmit} compact />
        </Reveal>
      </main>

      <footer className="footer">
        <p>Отзывометр читает открытые отзывы из карточек 2ГИС. Темы и тексты пишет ИИ, цифры считает код, цитаты всегда дословные.</p>
      </footer>
    </div>
  );
}
