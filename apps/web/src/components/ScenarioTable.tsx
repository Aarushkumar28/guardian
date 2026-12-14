import type { StressRow } from "../api/paper";
import { money } from "../format";

export function ScenarioTable({ rows }: { rows: StressRow[] }) {
  return (
    <details>
      <summary>Shared stress scenarios</summary>
      <p>
        Both books face the same two-day BTC and ETH spot and volatility shocks.
        Figures are simulated profit and loss.
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Shock</th>
              <th>Current book</th>
              <th>With proposed position</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <th scope="row">{row.label}</th>
                <td>{money(row.pnl_before)}</td>
                <td>{money(row.pnl_after)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
