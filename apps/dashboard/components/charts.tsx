"use client";

import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from "chart.js";
import { Bar, Line, Scatter } from "react-chartjs-2";

import { formatPercent } from "@/lib/format";
import type { NWEAOverview, NWEATrends, OverviewResponse, ValueMetric } from "@/lib/types";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Tooltip, Legend);

export function NWEAResultsLine({ labels, values, label, percent, bounded = true }: { labels: string[]; values: Array<number | null>; label: string; percent: boolean; bounded?: boolean }) {
  return <div className="chart-wrap nwea-results-line"><Line data={{ labels, datasets: [{ label, data: values, borderColor: "#6E2438", backgroundColor: "#6E2438", tension: 0, spanGaps: false, pointRadius: 5 }] }} options={{ responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100, title: { display: true, text: percent ? `${label} (%)` : `${label} (0–100)` } } } }} role="img" aria-label={`${label} across imported testing periods; exact values and sample sizes in the following table`} /></div>;
}

export function AssessmentTrendsChart({ years, rows }: { years: string[]; rows: Array<{ school_name: string; values: Record<string, { numeric: number | null }> }> }) {
  return <div className="chart-wrap assessment-chart-scroll"><div style={{ minWidth: Math.max(760, rows.length * 54) }}><Bar data={{ labels: rows.map(row => row.school_name), datasets: years.map((year, index) => ({ label: year, data: rows.map(row => row.values[year]?.numeric ?? null), backgroundColor: nweaColors[index % nweaColors.length] })) }} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { min: 0, max: 100, title: { display: true, text: "Percent meeting benchmark" } }, x: { ticks: { autoSkip: false, maxRotation: 60, minRotation: 45 } } } }} aria-label="Assessment results by academy and year" role="img" /></div></div>;
}

export function AssessmentSchoolLine({ labels, datasets }: { labels: string[]; datasets: Array<{ label: string; data: Array<number | null> }> }) {
  const values = datasets.flatMap(item => item.data).filter((value): value is number => value !== null);
  let min = values.length ? Math.max(0, Math.floor((Math.min(...values) - 5) / 10) * 10) : 0;
  let max = values.length ? Math.min(100, Math.ceil((Math.max(...values) + 5) / 10) * 10) : 100;
  if (max - min < 20) { min = Math.max(0, max - 20); max = Math.min(100, min + 20); }
  return <div className="chart-wrap assessment-history-line"><Line data={{ labels, datasets: datasets.map((item, index) => ({ ...item, borderColor: nweaColors[index % nweaColors.length], backgroundColor: nweaColors[index % nweaColors.length], spanGaps: false, tension: 0, pointRadius: 5 })) }} options={{ animation: false, responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { min, max, title: { display: true, text: "Percent meeting the assessment standard" } } } }} aria-label="Assessment results over time" role="img" /></div>;
}

export function AssessmentRankChart({ label, items, change = false }: { label: string; items: Array<{ school: string; value: number | null }>; change?: boolean }) {
  return <div className="chart-wrap assessment-chart-scroll"><div style={{ minWidth: Math.max(760, items.length * 52) }}><Bar data={{ labels: items.map(item => item.school), datasets: [{ label, data: items.map(item => item.value), backgroundColor: items.map(item => change && (item.value ?? 0) < 0 ? "#C65D57" : "#2F7D78") }] }} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: change ? { title: { display: true, text: "Percentage-point change" } } : { min: 0, max: 100, title: { display: true, text: "Percent meeting benchmark" } }, x: { ticks: { autoSkip: false, maxRotation: 60, minRotation: 45 } } } }} aria-label={label} role="img" /></div></div>;
}

const colors = ["#6E2438", "#2F7D78", "#C7952D", "#C65D57"];
const nweaColors = ["#6E2438", "#2F7D78", "#C7952D", "#C65D57", "#625E66"];

export function NWEAScatter({
  points,
  selection,
}: {
  points: NWEAOverview["scatterplot"];
  selection: NWEAOverview["selection"];
}) {
  const reported = points.filter(
    (point): point is typeof point & { x: number; y: number } =>
      point.x !== null && point.y !== null,
  );
  return (
    <div className="chart-wrap nwea-chart">
      <Scatter
        data={{
          datasets: [
            {
              label: "Schools",
              data: reported.map((point) => ({
                x: point.x,
                y: point.y,
                school: point.school_name,
                meeting: point.percent_meeting_growth,
              })),
              backgroundColor: "#6E2438",
              borderColor: "#ffffff",
              borderWidth: 2,
              pointRadius: 7,
              pointHoverRadius: 9,
              order: 1,
            },
            {
              label: "50th achievement percentile",
              data: [
                { x: 50, y: 0, school: "", meeting: null },
                { x: 50, y: 100, school: "", meeting: null },
              ],
              borderColor: "#8A858C",
              borderDash: [5, 5],
              borderWidth: 1,
              pointRadius: 0,
              showLine: true,
              order: 2,
            },
            {
              label: "50th growth percentile",
              data: [
                { x: 0, y: 50, school: "", meeting: null },
                { x: 100, y: 50, school: "", meeting: null },
              ],
              borderColor: "#8A858C",
              borderDash: [5, 5],
              borderWidth: 1,
              pointRadius: 0,
              showLine: true,
              order: 2,
            },
          ],
        }}
        options={{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: { filter: (item) => item.dataset.label === "Schools", callbacks: { label: (item) => {
              const point = item.raw as { x: number; y: number; school: string; meeting: number | null };
              return [
                point.school,
                `${selection.subject === "ela" ? "ELA" : "Math"} · ${selection.period_label} ${selection.year}`,
                `Achievement: ${compact(point.x)} percentile`,
                `Median growth: ${compact(point.y)} percentile`,
                `Meeting growth: ${point.meeting === null ? "—" : `${compact(point.meeting)}%`}`,
              ];
            } } },
          },
          scales: {
            x: { min: 0, max: 100, title: { display: true, text: "Average achievement percentile" }, grid: { color: "#E7E3DF" } },
            y: { min: 0, max: 100, title: { display: true, text: "Median growth percentile" }, grid: { color: "#E7E3DF" } },
          },
        }}
        aria-label="NWEA school achievement and growth scatterplot"
        role="img"
      />
      <div className="nwea-quadrants" aria-label="50th-percentile reference guide">
        <span>Low achievement / high growth</span><span>High achievement / high growth</span>
        <span>Low achievement / low growth</span><span>High achievement / low growth</span>
      </div>
    </div>
  );
}

export function NWEATrendChart({ data }: { data: NWEATrends }) {
  const years = Array.from(
    new Set(data.series.flatMap((series) => series.points.map((point) => point.year))),
  ).sort();
  return (
    <div className="chart-wrap nwea-chart">
      <Line
        data={{
          labels: years,
          datasets: data.series.map((series, index) => ({
            label: series.school_name,
            data: years.map(
              (year) => series.points.find((point) => point.year === year)?.value ?? null,
            ),
            borderColor: nweaColors[index % nweaColors.length],
            backgroundColor: nweaColors[index % nweaColors.length],
            pointRadius: 4,
            pointHoverRadius: 6,
            tension: 0.18,
            spanGaps: false,
          })),
        }}
        options={{
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { usePointStyle: true } } },
          scales: {
            x: { grid: { display: false }, title: { display: true, text: "Academic year ending" } },
            y: { min: 0, max: 100, grid: { color: "#E7E3DF" }, ticks: { callback: (value) => `${value}` } },
          },
        }}
        aria-label="NWEA multi-year school trend chart"
        role="img"
      />
    </div>
  );
}

function compact(value: number) {
  return Number.isInteger(value) ? value.toFixed(0) : value.toFixed(1);
}

export function ContextScatter({ data }: { data: OverviewResponse["scatterplot"] }) {
  const points = data.points.filter(
    (point): point is typeof point & { x: number; y: number } => point.x !== null && point.y !== null,
  );
  const chartData = {
    datasets: [
      {
        label: "Portfolio schools",
        data: points.map((point) => ({ x: point.x, y: point.y, school: point.school_name })),
        backgroundColor: "#6E2438",
        borderColor: "#ffffff",
        borderWidth: 2,
        pointRadius: 7,
        pointHoverRadius: 8,
      },
      ...(data.state_proficiency.value !== null
        ? [
            {
              label: "Michigan proficiency",
              data: [
                { x: 0, y: data.state_proficiency.value },
                { x: 100, y: data.state_proficiency.value },
              ],
              borderColor: "#252329",
              borderWidth: 1.5,
              pointRadius: 0,
              showLine: true,
            },
          ]
        : []),
      ...(data.portfolio_need_median !== null
        ? [
            {
              label: "Portfolio need median",
              data: [
                { x: data.portfolio_need_median, y: 0 },
                { x: data.portfolio_need_median, y: 100 },
              ],
              borderColor: "#C7952D",
              borderDash: [5, 5],
              borderWidth: 1.5,
              pointRadius: 0,
              showLine: true,
            },
          ]
        : []),
    ],
  };
  return (
    <div className="chart-wrap">
      <Scatter
        data={chartData}
        options={{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: {
              callbacks: {
                label: (item) => {
                  const raw = item.raw as { x: number; y: number; school?: string };
                  if (raw.school) {
                    return `${raw.school}: ${formatPercent(raw.x)} need, ${formatPercent(raw.y)} proficient`;
                  }
                  return `${item.dataset.label}`;
                },
              },
            },
          },
          scales: {
            x: {
              min: 0,
              max: 100,
              title: { display: true, text: "Economically disadvantaged" },
              grid: { color: "#E7E3DF" },
            },
            y: {
              min: 0,
              max: 100,
              title: { display: true, text: "M-STEP proficiency" },
              grid: { color: "#E7E3DF" },
            },
          },
        }}
        aria-label="Scatterplot of economic disadvantage and M-STEP proficiency by school"
        role="img"
      />
      <div className="reference-legend" aria-label="Reference values">
        <span><i className="reference-line reference-state" /> Michigan proficiency {formatPercent(data.state_proficiency.value)}</span>
        <span><i className="reference-line reference-need" /> Portfolio need median {formatPercent(data.portfolio_need_median)}</span>
      </div>
    </div>
  );
}

export function ComparisonBars({
  schools,
  portfolio,
  michigan,
  label = "Proficient (%)",
}: {
  schools: Array<{ school_name: string; value: number | null }>;
  portfolio?: ValueMetric;
  michigan?: ValueMetric;
  label?: string;
}) {
  const items = [
    ...schools.map((school, index) => ({ label: school.school_name, value: school.value, color: colors[index % colors.length] })),
    ...(portfolio ? [{ label: "Portfolio average", value: portfolio.value, color: "#8A858C" }] : []),
    ...(michigan ? [{ label: "Michigan", value: michigan.value, color: "#252329" }] : []),
  ];
  return (
    <div className="bar-chart-wrap">
      <Bar
        data={{
          labels: items.map((item) => item.label),
          datasets: [{
            label,
            data: items.map((item) => item.value),
            backgroundColor: items.map((item) => item.color),
            borderRadius: 5,
            maxBarThickness: 42,
          }],
        }}
        options={{
          responsive: true,
          maintainAspectRatio: false,
          indexAxis: "y",
          plugins: { legend: { display: false } },
          scales: {
            x: { beginAtZero: true, max: 100, ticks: { callback: (value) => `${value}%` }, grid: { color: "#E7E3DF" } },
            y: { grid: { display: false } },
          },
        }}
        aria-label={`${label} comparison across selected schools${portfolio ? ", portfolio" : ""}${michigan ? ", and Michigan" : ""}`}
        role="img"
      />
    </div>
  );
}
