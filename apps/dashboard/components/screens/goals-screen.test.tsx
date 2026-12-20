import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { navigation } from "@/components/app-shell";
import {
  filterGoalSchools,
  GoalCard,
  goalUsesSchoolIndex,
} from "@/components/screens/goals-screen";
import type { GoalListItem, GoalSchool } from "@/lib/types";

const evaluatedGoal: GoalListItem = {
  id: "CIR:micip:1",
  ordinal: 1,
  title: "MTSS",
  description: "Decrease chronic absence.",
  status: "met",
  status_label: "Met",
  status_reason: "The latest result satisfies the target.",
  evidence_available: true,
  evaluation: {
    grain: "district",
    combination: "all",
    status_label: "Current result vs final target · 2024–25",
    components: [
      {
        id: "chronic_absenteeism",
        operator: "lte",
        operator_label: "≤",
        target: 31,
        unit: "percent",
      },
    ],
  },
};

const schools: GoalSchool[] = [
  {
    id: "alpha",
    portfolio_school_id: "alpha",
    goal_school_key: "CIR",
    name: "Synthetic Cirrus Elementary",
    contract_heading: "Charter Contract Goals",
    goals: [evaluatedGoal],
    supporting_targets: [],
    status_counts: { met: 1, not_met: 0, not_evaluated: 0 },
  },
  {
    id: "umber",
    portfolio_school_id: "umber",
    goal_school_key: "UMB",
    name: "Synthetic Umber Learning",
    contract_heading: "Charter Contract Goals",
    goals: [],
    supporting_targets: [],
    status_counts: { met: 0, not_met: 0, not_evaluated: 0 },
  },
];

describe("goal navigation and filtering", () => {
  it("places goal views and administration between Compare and Data Status", () => {
    expect(navigation.map((item) => item.label)).toEqual([
      "Overview",
      "Setup & Import",
      "Performance",
      "NWEA Growth",
      "NWEA Results",
      "Assessment Trends",
      "School Index",
      "School",
      "Compare",
      "Authorizer Goals",
      "Manage Goals",
      "Data Status",
    ]);
  });

  it("filters by school name and evaluation status without hiding zero-goal schools in All", () => {
    expect(filterGoalSchools(schools, "Umber", "all").map((school) => school.name)).toEqual([
      "Synthetic Umber Learning",
    ]);
    expect(filterGoalSchools(schools, "", "met").map((school) => school.name)).toEqual([
      "Synthetic Cirrus Elementary",
    ]);
  });

  it("renders a non-color status label and collapsed evidence control", () => {
    const markup = renderToStaticMarkup(<GoalCard goal={evaluatedGoal} />);

    expect(markup).toContain("Met");
    expect(markup).toContain("View evidence");
    expect(markup).toContain('aria-expanded="false"');
  });

  it("numbers actual goals continuously and keeps numbers stable under status filters", () => {
    const source: GoalSchool = { ...schools[0], goals: [1, 3, 4, 5, 7, 8].map((ordinal, index) => ({
      ...evaluatedGoal, id: `synthetic:${ordinal}`, ordinal,
      status: index === 5 ? "not_met" : "met",
    })) };
    const all = filterGoalSchools([source], "", "all")[0].goals;
    expect(all.map(goal => goal.display_ordinal)).toEqual([1, 2, 3, 4, 5, 6]);
    const filtered = filterGoalSchools([source], "", "not_met")[0].goals;
    expect(filtered[0].display_ordinal).toBe(6);
    expect(filtered[0].id).toBe("synthetic:8");
    expect(source.goals.map(goal => goal.ordinal)).toEqual([1, 3, 4, 5, 7, 8]);
    expect(renderToStaticMarkup(<GoalCard goal={filtered[0]} />)).toContain("Goal 6");
  });

  it("shows a measured NWEA component separately from an incomplete whole goal", () => {
    const markup = renderToStaticMarkup(<GoalCard goal={{ ...evaluatedGoal,
      status: "not_evaluated", status_label: "Not Evaluated",
      linked_evidence: { coverage: "partial", status: "not_evaluated",
        component_status: "not_met", complete_goal: false,
        reason: "State assessment measures remain pending.", measures: [
          { label: "Students Meeting Projected Growth", value: 60, status: "reported",
            period: "Spring 2025-2026", source: "Local calculator", subject: "Language Arts",
            population: "All tested students | grades K-8", unit: "percent", target: 50,
            passed: true, n: 20, numerator: 12, denominator: 20,
            explanation: "Yes flags divided by nonempty flags." },
          { label: "Students Meeting Projected Growth", value: null, status: "suppressed_small_group",
            period: "Spring 2025-2026", source: "Local calculator", subject: "Mathematics",
            population: "All tested students | grades K-8", unit: "percent", target: 50,
            passed: null, n: null, numerator: null, denominator: null,
            explanation: "Suppressed — small group." },
        ] },
    }} />);
    expect(markup).toContain("NWEA component:");
    expect(markup).toContain("Additional contractual measures remain pending.");
    expect(markup).toContain("State assessment measures remain pending.");
    expect(markup).toContain("Suppressed");
    expect(markup).toContain("12 of 20");
    expect(markup).toContain("Yes flags divided by nonempty flags.");
  });

  it("shows School Index context only for goals that explicitly name School Index", () => {
    expect(goalUsesSchoolIndex(evaluatedGoal)).toBe(false);
    expect(
      goalUsesSchoolIndex({
        title: "State accountability",
        description: "Improve the overall School Index by the end of the year.",
      }),
    ).toBe(true);

    const unrelatedMarkup = renderToStaticMarkup(
      <GoalCard goal={evaluatedGoal} portfolioId="alpha" />,
    );
    const schoolIndexMarkup = renderToStaticMarkup(
      <GoalCard
        goal={{
          ...evaluatedGoal,
          id: "CIR:micip:2",
          description: "Improve the overall School Index by the end of the year.",
        }}
        portfolioId="alpha"
      />,
    );

    expect(unrelatedMarkup).not.toContain("School Index context");
    expect(schoolIndexMarkup).toContain("School Index context");
  });
});
