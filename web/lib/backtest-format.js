const dollars = { style: "currency", currency: "USD" };
const amount = new Intl.NumberFormat("en-US", dollars);
const gap = new Intl.NumberFormat("en-US", { ...dollars, signDisplay: "exceptZero" });
const percent = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  signDisplay: "exceptZero",
  useGrouping: false,
});

function signed(formatter, value) {
  return formatter.format(value).replace("-", "−");
}

function rate(value) {
  return value == null ? "—" : signed(percent, value) + "%";
}

export function formatStrategy(row, crossings) {
  const ownReturn = rate(row.return_percent);
  // Subtract full-precision values before rounding each displayed amount.
  const comparable = row.invested > 0 && crossings.invested > 0;
  return {
    ending: amount.format(row.ending_value),
    ownReturn,
    tone: ownReturn.startsWith("+") ? "positive" : ownReturn.startsWith("−") ? "negative" : "",
    gap: comparable ? signed(gap, row.ending_value - crossings.ending_value) : "—",
    relative: comparable ? rate(row.difference) : "—",
  };
}
