import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

/** One measure over time. Loaded only on pages that have at least two points. */
export default function TrendChart({
  data,
  name,
  format,
  domain,
}: {
  data: { label: string; value: number }[];
  name: string;
  format: (value: number) => string;
  domain?: [number, number];
}) {
  return (
    <div className="chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--line)" vertical={false} />
          <XAxis dataKey="label" stroke="var(--line)" tickLine={false} minTickGap={28} />
          <YAxis
            domain={domain ?? ["auto", "auto"]}
            stroke="var(--line)"
            tickLine={false}
            axisLine={false}
            width={72}
            tickFormatter={format}
          />
          <Tooltip
            formatter={(value) => [format(Number(value)), name]}
            contentStyle={{
              border: "1px solid var(--line-strong)",
              borderRadius: "var(--radius)",
              background: "var(--raised)",
              color: "var(--text)",
            }}
            itemStyle={{ color: "var(--text)" }}
          />
          <Line
            type="linear"
            dataKey="value"
            name={name}
            stroke="var(--a)"
            strokeWidth={2}
            dot={{ r: 4, fill: "var(--a)", stroke: "var(--bg)", strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
