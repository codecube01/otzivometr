import { useEffect, useRef, useState } from 'react';
import { animate, useInView, useReducedMotion } from 'framer-motion';

/** Число, которое «набегает», когда попадает в экран. */
export default function CountUp({ to, decimals = 0, duration = 1.1, suffix = '' }) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: '-40px' });
  const reduced = useReducedMotion();
  const [value, setValue] = useState(reduced ? to : 0);

  useEffect(() => {
    if (!inView || reduced) {
      if (reduced) setValue(to);
      return undefined;
    }
    const controls = animate(0, to, { duration, ease: 'easeOut', onUpdate: setValue });
    return () => controls.stop();
  }, [inView, reduced, to, duration]);

  return (
    <span ref={ref} className="tnum">
      {value.toFixed(decimals).replace('.', ',')}
      {suffix}
    </span>
  );
}
