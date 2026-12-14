import { monthYear, percent, plural, rating, reviewsCount, REVIEWS } from '../format.js';
import CopyButton from './CopyButton.jsx';
import CountUp from './CountUp.jsx';
import MonthChart from './MonthChart.jsx';
import Quote from './Quote.jsx';
import Reveal from './Reveal.jsx';
import Stars from './Stars.jsx';

const TREND = { up: 'жалоб становится больше', down: 'жалоб становится меньше' };
const TREND_GOOD = { up: 'хвалят всё чаще', down: 'хвалят реже, чем раньше' };

function Theme({ theme, kind }) {
  const trend = (kind === 'bad' ? TREND : TREND_GOOD)[theme.trend];
  return (
    <article className={`theme ${kind}`}>
      <h3>{theme.title}</h3>
      <p className="theme-meta">
        <span className="tnum">{reviewsCount(theme.mentions)}</span>
        {trend && <span className={`trend ${theme.trend}`}>{trend}</span>}
      </p>
      <p>{theme.summary}</p>
      {theme.quotes.map((quote) => (
        <Quote key={quote.review_id} quote={quote} kind={kind} />
      ))}
      {theme.fix && (
        <p className="fix">
          <strong>Что сделать.</strong> {theme.fix}
        </p>
      )}
    </article>
  );
}

function StarsBreakdown({ stars }) {
  const max = Math.max(1, ...Object.values(stars));
  return (
    <ul className="breakdown" aria-label="Распределение оценок">
      {[5, 4, 3, 2, 1].map((n) => (
        <li key={n}>
          <span className="breakdown-label tnum">{n} ★</span>
          <span className="breakdown-track">
            <span className={n <= 3 ? 'breakdown-fill bad' : 'breakdown-fill'} style={{ width: `${(stars[n] / max) * 100}%` }} />
          </span>
          <span className="breakdown-count tnum">{stars[n]}</span>
        </li>
      ))}
    </ul>
  );
}

function Facts({ stats }) {
  const facts = [
    {
      value: percent(stats.negative_share),
      text: 'отзывов с оценкой 3 и ниже',
      tone: stats.negative_share >= 0.15 ? 'bad' : '',
    },
    {
      value: String(stats.negative_unanswered),
      text: `${plural(stats.negative_unanswered, ['негативный отзыв остался', 'негативных отзыва остались', 'негативных отзывов остались'])} без вашего ответа`,
      tone: stats.negative_unanswered > 0 ? 'bad' : 'good',
    },
    {
      value: percent(stats.answered_share),
      text: 'отзывов получили ответ владельца',
      tone: stats.answered_share >= 0.7 ? 'good' : '',
    },
  ];
  return (
    <ul className="facts">
      {facts.map((fact) => (
        <li key={fact.text} className={fact.tone}>
          <span className="fact-value tnum">{fact.value}</span>
          <span className="fact-text">{fact.text}</span>
        </li>
      ))}
    </ul>
  );
}

export default function Report({ report, slug, config, onHome }) {
  const { analysis, stats, replies } = report;
  const name = analysis.business_name || (report.branch_id ? `Карточка 2ГИС № ${report.branch_id}` : 'Разбор отзывов');
  const shareUrl = `${window.location.origin}/r/${slug}`;
  const botUrl = config.bot_username && report.branch_id ? `https://t.me/${config.bot_username}?start=${report.branch_id}` : null;
  const period =
    stats && stats.period_from ? `${monthYear(stats.period_from)} — ${monthYear(stats.period_to)}` : null;

  return (
    <article className="report">
      <header className="report-head">
        <p className="report-kicker">{analysis.niche ? `Разбор отзывов: ${analysis.niche}` : 'Разбор отзывов'}</p>
        <h1>{name}</h1>
        <p className="headline">{analysis.headline}</p>
        {stats && (
          <div className="report-rating">
            <span className="rating-number">
              <CountUp to={Number(stats.rating) || 0} decimals={1} duration={0.9} />
            </span>
            <span className="rating-side">
              <Stars value={stats.rating} size={20} />
              <span>
                {reviewsCount(stats.total)} в 2ГИС, разобрано {stats.analyzed}
                {period && <>: {period}</>}
              </span>
            </span>
          </div>
        )}
        <div className="report-actions">
          {botUrl && (
            <a className="btn btn-primary" href={botUrl} target="_blank" rel="noreferrer">
              Следить за новыми отзывами в Telegram
            </a>
          )}
          <CopyButton text={shareUrl} label="Скопировать ссылку на разбор" doneLabel="Ссылка скопирована" />
        </div>
      </header>

      {stats && (
        <Reveal as="section" className="block numbers" aria-labelledby="numbers-title">
          <h2 id="numbers-title">Цифры</h2>
          <Facts stats={stats} />
          <div className="numbers-grid">
            <MonthChart months={stats.months} />
            <StarsBreakdown stars={stats.stars} />
          </div>
        </Reveal>
      )}

      <div className="themes-grid">
        <Reveal as="section" className="block themes good" aria-labelledby="loved-title">
          <h2 id="loved-title">За что вас любят</h2>
          {analysis.loved.length ? (
            analysis.loved.map((theme) => <Theme key={theme.title} theme={theme} kind="good" />)
          ) : (
            <p className="empty">Повторяющихся тем в похвале не нашли — отзывы слишком разные или короткие.</p>
          )}
        </Reveal>
        <Reveal as="section" className="block themes bad" aria-labelledby="pains-title" delay={0.08}>
          <h2 id="pains-title">Что раздражает</h2>
          {analysis.pains.length ? (
            analysis.pains.map((theme) => <Theme key={theme.title} theme={theme} kind="bad" />)
          ) : (
            <p className="empty">Повторяющихся претензий не нашли. Отдельные жалобы есть в отзывах, но в тему они не складываются.</p>
          )}
        </Reveal>
      </div>

      {analysis.ad_phrases.length > 0 && (
        <Reveal as="section" className="block phrases" aria-labelledby="phrases-title">
          <h2 id="phrases-title">Слова клиентов для рекламы</h2>
          <p className="block-lead">Дословные фразы из отзывов. Так о вас говорят сами клиенты — это убедительнее любого слогана.</p>
          <ul>
            {analysis.ad_phrases.map((phrase) => (
              <li key={phrase.review_id + phrase.fragment}>
                <p className="voice">«{phrase.fragment}»</p>
                <CopyButton text={phrase.fragment} label="Скопировать" className="btn btn-ghost" />
              </li>
            ))}
          </ul>
        </Reveal>
      )}

      {analysis.actions.length > 0 && (
        <Reveal as="section" className="block actions" aria-labelledby="actions-title">
          <h2 id="actions-title">Три действия на эту неделю</h2>
          <ol>
            {analysis.actions.map((action, i) => (
              <li key={action.title}>
                <span className="action-num tnum" aria-hidden="true">{i + 1}</span>
                <div>
                  <h3>{action.title}</h3>
                  <p>{action.how}</p>
                  <p className="effect">{action.effect}</p>
                </div>
              </li>
            ))}
          </ol>
        </Reveal>
      )}

      <Reveal as="section" className="block replies" aria-labelledby="replies-title">
        <h2 id="replies-title">Ответы на негатив</h2>
        {replies.length ? (
          <>
            <p className="block-lead">
              {report.mode === '2gis'
                ? 'Последние плохие отзывы, на которые вы ещё не ответили. Черновик можно поправить под себя и опубликовать в 2ГИС.'
                : 'Отзывы с жалобами и вариант ответа на каждый. Поправьте под себя перед публикацией.'}
            </p>
            {replies.map(({ review, reply }) => (
              <div className="reply" key={review.review_id}>
                <Quote quote={review} kind="bad" />
                <div className="reply-draft">
                  <p>{reply}</p>
                  <CopyButton text={reply} label="Скопировать ответ" />
                </div>
              </div>
            ))}
          </>
        ) : (
          <p className="empty">
            {report.mode !== '2gis'
              ? 'Жалоб, на которые стоило бы ответить, в тексте не нашли.'
              : stats?.negative_unanswered > 0
                ? 'Неотвеченные негативные отзывы есть, но они без текста или слишком короткие — черновик к ним не написать. Ответьте на них сами: пары слов достаточно.'
                : 'На весь негатив уже ответили — отвечать не на что.'}
          </p>
        )}
      </Reveal>

      <Reveal as="section" className="monitor" aria-labelledby="monitor-title">
        <div>
          <h2 id="monitor-title">{botUrl ? 'Не пропускайте новые отзывы' : 'Разберите карточку целиком'}</h2>
          <p>
            {botUrl
              ? 'Бот в Telegram напишет, когда появится новый отзыв. К плохому сразу приложит вариант ответа — пока клиент ещё ждёт реакции.'
              : 'По ссылке на карточку 2ГИС в разборе появятся цифры по месяцам и уведомления о новых отзывах.'}
          </p>
        </div>
        <div className="monitor-actions">
          {botUrl ? (
            <a className="btn btn-light" href={botUrl} target="_blank" rel="noreferrer">
              Следить за новыми отзывами в Telegram
            </a>
          ) : (
            <button type="button" className="btn btn-light" onClick={onHome}>
              Разобрать карточку 2ГИС
            </button>
          )}
        </div>
      </Reveal>

      <footer className="report-foot">
        <p>
          Разобрано {stats ? `${stats.with_text} ${plural(stats.with_text, REVIEWS)} с текстом` : 'по вставленному тексту'}. Цифры посчитаны
          по данным 2ГИС, темы и тексты написал ИИ, цитаты дословные. Понравился разбор — перешлите ссылку знакомому предпринимателю.
        </p>
        <div className="report-actions">
          <CopyButton text={shareUrl} label="Скопировать ссылку на разбор" doneLabel="Ссылка скопирована" />
          <button type="button" className="btn btn-quiet" onClick={onHome}>
            Разобрать другую карточку
          </button>
        </div>
      </footer>
    </article>
  );
}
