import Link from "next/link";

import { Panel } from "@/components/ui";
import reference from "@/lib/import-reference.json";

export function ImportReference() {
  return (
    <div id="import-reference" className="import-reference">
      <Panel title="Data import reference" description="Where each dataset is loaded, which screens it supplies, and the exact format to prepare.">
        <p className="import-reference-intro">Choose a dataset below. Workbook headers must match the listed spelling. NWEA uses positional data without a header row. Import controls are available to data managers.</p>
        {reference.map(item => (
          <details key={item.id} id={`import-${item.id}`} className="import-reference-item">
            <summary><span>{item.name}<small>{item.format}</small></span></summary>
            <div className="import-reference-body">
              <p><strong>Import here:</strong> {item.location}</p>
              <p><strong>Used by:</strong> {item.usedBy}</p>
              {item.href && <Link className="import-reference-link" href={item.href}>Open {item.id === "goals" ? "Manage Goals" : item.id.startsWith("assessment") ? "Assessment Trends" : item.id === "school-index" ? "School Index" : item.id === "nwea-results" ? "NWEA Results" : "NWEA Growth"} →</Link>}
              <h3>{item.headersLabel}</h3>
              {item.headers.length ? <ol className="import-reference-headers">{item.headers.map(header => <li key={header}><code>{header}</code></li>)}</ol> : <p>No spreadsheet headers are expected.</p>}
              {item.additionalHeaders && <><h3>{item.id === "portfolio" ? "Optional headers" : item.id === "nwea-results" ? "Required result fields" : "Measure headers / patterns"}</h3><ul className="import-reference-patterns">{item.additionalHeaders.map(header => <li key={header}><code>{header}</code></li>)}</ul></>}
              <h3>Preparation and validation</h3>
              <ul className="import-reference-notes">{item.notes.map(note => <li key={note}>{note}</li>)}</ul>
            </div>
          </details>
        ))}
      </Panel>
    </div>
  );
}
