import { motion } from 'framer-motion';
import { MONTHS_SHORT, rating, reviewsCount } from '../format.js';

const H = 132;

function tone(avg) {
  if (avg >= 4.5) return 'good';
  if (avg >= 3.8) return 'mid';
  return 'bad';
}

/** Средняя оценка по месяцам за год. Высота столбика — от 1 до 5. */
export default function MonthChart({ months }) {
  const withData = months.filter((m) => m.count > 0);
  if (withData.length < 2) return null;
  const summary = withData
    .map((m) => `${MONTHS_SHORT[Number(m.month.slice(5)) - 1]} ${rating(m.avg)}`)
    .join(', ');
  return (
    <figure className="chart">
      <figcaption>Средняя оценка новых отзывов по месяцам</figcaption>
      <div className="chart-plot" role="img" aria-label={`Средняя оценка по месяцам: ${summary}`}>
        {months.map((m, i) => {
          const label = MONTHS_SHORT[Number(m.month.slice(5)) - 1];
          const height = m.count ? Math.max(6, ((m.avg - 1) / 4) * H) : 0;
          return (
            <div className="chart-col" key={m.month} title={m.count ? `${label}: ${rating(m.avg)}, ${reviewsCount(m.count)}` : `${label}: отзывов не было`}>
              <span className="chart-value tnum">{m.count ? rating(m.avg) : ''}</span>
              <div className="chart-track" style={{ height: H }}>
                {m.count ? (
                  <motion.span
                    className={`chart-bar ${tone(m.avg)}`}
                    style={{ height }}
                    initial={{ scaleY: 0 }}
                    whileInView={{ scaleY: 1 }}
                    viewport={{ once: true, margin: '-40px' }}
                    transition={{ duration: 0.5, delay: i * 0.04, ease: 'easeOut' }}
                  />
                ) : (
                  <span className="chart-empty" />
                )}
              </div>
              <span className="chart-month">{label}</span>
              <span className="chart-count tnum">{m.count || '·'}</span>
            </div>
          );
        })}
      </div>
      <p className="chart-note">Под месяцем — сколько отзывов пришло.</p>
    </figure>
  );
}
