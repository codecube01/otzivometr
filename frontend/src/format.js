export function plural(n, [one, few, many]) {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

export const REVIEWS = ['отзыв', 'отзыва', 'отзывов'];
export const reviewsCount = (n) => `${n} ${plural(n, REVIEWS)}`;

export function rating(value) {
  if (value === null || value === undefined) return '—';
  return Number(value).toFixed(1).replace('.', ',');
}

export function percent(share) {
  return `${Math.round((share || 0) * 100)} %`;
}

const DAY = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' });
const MONTH = new Intl.DateTimeFormat('ru-RU', { month: 'long', year: 'numeric' });

export function date(value) {
  if (!value) return '';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '' : DAY.format(parsed).replace(' г.', '');
}

export function monthYear(value) {
  if (!value) return '';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '' : MONTH.format(parsed).replace(' г.', '');
}

export const MONTHS_SHORT = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
