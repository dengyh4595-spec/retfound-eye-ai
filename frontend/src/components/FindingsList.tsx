import type { LlmFinding, LlmRecommendation } from "../types";

export interface LabelInfo {
  zh: string;
  exploratory: boolean;
}

interface Props {
  findings: LlmFinding[];
  recommendations: LlmRecommendation[];
  labelMap: Map<string, LabelInfo>;
  heatmapLabels: string[];
  onJumpLabel: (code: string) => void;
  onJumpHeatmap: (label: string) => void;
}

const URGENCY: Record<string, { cls: string; label: string }> = {
  routine: { cls: "badge badge-muted", label: "常规" },
  soon: { cls: "badge badge-warn", label: "近期" },
  urgent: { cls: "badge badge-danger", label: "尽快" },
};

function zhOf(labelMap: Map<string, LabelInfo>, code: string): string {
  return labelMap.get(code)?.zh || code;
}

export function FindingsList({
  findings,
  recommendations,
  labelMap,
  heatmapLabels,
  onJumpLabel,
  onJumpHeatmap,
}: Props) {
  return (
    <div>
      {findings.length === 0 && <div className="muted">本次未检出本模型覆盖的病变</div>}
      {findings.map((f, idx) => {
        const exploratory = labelMap.get(f.label)?.exploratory || f.label === "csc";
        return (
          <div className="finding" key={`${f.label}-${idx}`}>
            <div className="finding-title">
              {zhOf(labelMap, f.label)}
              <span className="mono hint">{f.label}</span>
              {exploratory && <span className="badge badge-warn">探索性</span>}
            </div>
            <div className="muted" style={{ fontSize: 13 }}>
              {f.statement}
            </div>
            {f.evidence_ids.length > 0 && (
              <div className="evidence-chips" style={{ marginTop: 8 }}>
                {f.evidence_ids.map((eid) => {
                  const sep = eid.indexOf(":");
                  const kind = sep >= 0 ? eid.slice(0, sep) : "";
                  const name = sep >= 0 ? eid.slice(sep + 1) : eid;
                  if (kind === "label") {
                    return (
                      <button
                        key={eid}
                        className="evidence-chip"
                        title={`定位到标签：${zhOf(labelMap, name)}`}
                        onClick={() => onJumpLabel(name)}
                      >
                        标签：{zhOf(labelMap, name)}
                      </button>
                    );
                  }
                  if (kind === "heatmap") {
                    const exists = heatmapLabels.includes(name);
                    return (
                      <button
                        key={eid}
                        className="evidence-chip"
                        disabled={!exists}
                        aria-disabled={!exists}
                        title={exists ? `切换到热力图：${zhOf(labelMap, name)}` : "本次未生成该标签热力图"}
                        style={exists ? undefined : { opacity: 0.5, cursor: "not-allowed" }}
                        onClick={() => {
                          if (exists) onJumpHeatmap(name);
                        }}
                      >
                        热力图：{zhOf(labelMap, name)}
                      </button>
                    );
                  }
                  return (
                    <span key={eid} className="evidence-chip" title={eid}>
                      {eid}
                    </span>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
      {recommendations.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <div className="hint" style={{ marginBottom: 6 }}>
            建议
          </div>
          {recommendations.map((r, i) => {
            const u = URGENCY[r.urgency] || URGENCY.routine;
            return (
              <div key={`${r.action}-${i}`} className="row" style={{ marginBottom: 6, alignItems: "flex-start" }}>
                <span className={u.cls}>{u.label}</span>
                <span>{r.action}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}