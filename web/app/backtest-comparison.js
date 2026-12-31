import { formatStrategy } from "../lib/backtest-format";

const strategies = { crossings: "Crossings", dca: "Equal intervals", random: "Random" };

export default function BacktestComparison({ rows, lineName }) {
  const [crossings] = rows;
  return (
    <table className="backtest-comparison" aria-label="Investment strategy comparison">
      <thead>
        <tr>
          <th scope="col">Strategy</th>
          <th scope="col">Ending value<br />Return</th>
          <th scope="col">vs crossings</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const { ending, ownReturn, tone, gap, relative } = formatStrategy(row, crossings);
          return (
            <tr className="backtest-row" key={row.key}>
              <th scope="row">
                {strategies[row.key]}
                {row.key === "crossings" && <small>{lineName}</small>}
                {row.key === "random" && <small>500 samples</small>}
              </th>
              <td className="backtest-value">
                <strong>{ending}</strong>
                <small className={tone}>{ownReturn}</small>
              </td>
              <td className="backtest-gap">
                {row.key === "crossings" ? (
                  <small>Baseline</small>
                ) : (
                  <>
                    <strong>{gap}</strong>
                    <small>{relative}</small>
                  </>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
