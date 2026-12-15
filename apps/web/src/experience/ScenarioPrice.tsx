import { cash, pct } from "./api";

export function ScenarioPrice({ mark, move }: { mark: number; move: number }) {
  const shocked = mark * (1 + move);
  const range = Math.max(0.05, Math.ceil(Math.abs(move) * 10) / 10);
  const y = (fraction: number) => 92 - (64 * fraction) / range;
  return (
    <figure className="scenario-price">
      <figcaption>Price shock · USD</figcaption>
      <svg
        viewBox="0 0 540 194"
        role="img"
        aria-label={`Current price ${cash(mark)}, hypothetical price ${cash(shocked)}, change ${pct(move)}`}
      >
        {[range, 0, -range].map((f) => (
          <g key={f}>
            <text x="4" y={y(f) + 4}>
              {cash(mark * (1 + f))}
            </text>
            <path
              d={`M108 ${y(f)}H505`}
              stroke="#d5dfe2"
              strokeDasharray="3 5"
            />
          </g>
        ))}
        <path
          d={`M140 92 L454 ${y(move)}`}
          stroke={move < 0 ? "#9d4861" : "#48699d"}
          strokeWidth="4"
          strokeDasharray="8 5"
        />
        <circle cx="140" cy="92" r="6" fill="#263948" />
        <circle cx="454" cy={y(move)} r="6" fill="#735694" />
        <text x="140" y="180" textAnchor="middle">
          Current mark
        </text>
        <text x="454" y="180" textAnchor="middle">
          Hypothetical
        </text>
      </svg>
      <div>
        <strong>{cash(mark)}</strong>
        <span>→</span>
        <strong>{cash(shocked)}</strong>
        <span>{pct(move)}</span>
      </div>
    </figure>
  );
}
