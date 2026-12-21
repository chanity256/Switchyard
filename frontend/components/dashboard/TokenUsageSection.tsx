import DataTable, { type Column } from "@/components/dashboard/DataTable";
import { Section } from "@/components/dashboard/Section";
import { formatValue } from "@/lib/traces";
import type { TokenCategory, TokenSummaryRow } from "@/lib/types";
import type { TokenSummary } from "@/lib/types";

/**
 * Token usage summary block (TUS6, 38 号 D3/D7): one table per category with a subtotal row.
 * The three categories use different metering scales (embedding has no completion; sidecar
 * only reports totals), so they are never summed across — each renders its own table.
 */

interface CategorySpec {
  key: TokenCategory;
  label: string;
}

const CATEGORY_ORDER: readonly CategorySpec[] = [
  { key: "llm", label: "LLM" },
  { key: "embedding", label: "Embedding" },
  { key: "sidecar_llm", label: "Sidecar LLM" },
];

interface DisplayRow {
  key: string;
  stage: string;
  method: string | null;
  calls: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  subtotal?: boolean;
}

const COLUMNS: Column<DisplayRow>[] = [
  { key: "stage", header: "Stage", render: (r) => <span className="font-mono text-xs">{r.stage}</span> },
  { key: "method", header: "Method", render: (r) => formatValue(r.method) },
  { key: "calls", header: "Calls", render: (r) => formatValue(r.calls), align: "right" },
  { key: "prompt", header: "Prompt", render: (r) => formatValue(r.prompt_tokens), align: "right" },
  { key: "completion", header: "Completion", render: (r) => formatValue(r.completion_tokens), align: "right" },
  { key: "total", header: "Total", render: (r) => formatValue(r.total_tokens), align: "right" },
];

function toDisplayRow(row: TokenSummaryRow, index: number): DisplayRow {
  return {
    key: `${row.stage}:${row.method ?? ""}:${index}`,
    stage: row.stage,
    method: row.method,
    calls: row.calls,
    prompt_tokens: row.prompt_tokens,
    completion_tokens: row.completion_tokens,
    total_tokens: row.total_tokens,
  };
}

function CategoryTable({ spec, summary }: { spec: CategorySpec; summary: TokenSummary }) {
  const rows = summary.rows.filter((r) => r.category === spec.key);
  if (rows.length === 0) return null;
  const totals = summary.totals[spec.key];
  const displayRows = rows.map(toDisplayRow);
  if (totals) {
    // Subtotal comes from the server-side totals bucket; keys the category never
    // accumulated render as "-" (e.g. embedding completion, sidecar prompt/completion).
    displayRows.push({
      key: "subtotal",
      stage: "Subtotal",
      method: null,
      calls: totals.calls,
      prompt_tokens: totals.prompt_tokens ?? null,
      completion_tokens: totals.completion_tokens ?? null,
      total_tokens: totals.total_tokens ?? null,
      subtotal: true,
    });
  }
  return (
    <div className="space-y-1">
      <h3 className="text-xs font-medium text-slate-500 dark:text-slate-400">{spec.label}</h3>
      <DataTable
        columns={COLUMNS}
        rows={displayRows}
        rowKey={(r) => r.key}
        emptyMessage={`No ${spec.label} token usage.`}
      />
    </div>
  );
}

export default function TokenUsageSection({ summary }: { summary: TokenSummary | null }) {
  if (!summary) return null;
  return (
    <Section title="Token usage">
      <div className="space-y-4" data-testid="token-usage">
        {CATEGORY_ORDER.map((spec) => (
          <CategoryTable key={spec.key} spec={spec} summary={summary} />
        ))}
      </div>
    </Section>
  );
}
