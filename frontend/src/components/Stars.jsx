export default function Stars({ value, size = 16 }) {
  if (!value) return null;
  const rounded = Math.round(value);
  return (
    <span className="stars" style={{ fontSize: size }} role="img" aria-label={`Оценка ${rounded} из 5`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <span key={n} className={n <= rounded ? 'star on' : 'star'} aria-hidden="true">★</span>
      ))}
    </span>
  );
}
