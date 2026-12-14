export default function Logo({ onClick }) {
  return (
    <a
      className="logo"
      href="/"
      onClick={(event) => {
        if (!onClick) return;
        event.preventDefault();
        onClick();
      }}
    >
      <span className="logo-word">Отзывометр</span>
    </a>
  );
}
