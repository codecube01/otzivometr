import { plural } from '../format.js';

const CHECKS = ['разбор', 'разбора', 'разборов'];
const LEFT = ['остался', 'осталось', 'осталось'];

// Полоска над страницей: сервис бесплатный, но общее число разборов ограничено.
export default function FreeNote({ left }) {
  if (left === null || left === undefined) return null;
  return (
    <p className={`free-note${left === 0 ? ' free-note-empty' : ''}`} role="status">
      {left > 0
        ? `Бесплатная версия: ${plural(left, LEFT)} ${left} ${plural(left, CHECKS)}`
        : 'Бесплатная версия: разборы закончились, готовые открываются по ссылкам'}
    </p>
  );
}
