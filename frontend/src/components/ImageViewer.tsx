import { useState } from "react";
import { assetUrl } from "../api/client";
import type { Artifact } from "../types";

interface Props {
  original: Artifact | undefined;
  heatmaps: Artifact[];
  segmentation: Artifact | undefined;
}

export function ImageViewer({ original, heatmaps, segmentation }: Props) {
  const [zoom, setZoom] = useState(1);
  const [showHeat, setShowHeat] = useState(true);
  const [showSeg, setShowSeg] = useState(false);
  const [opacity, setOpacity] = useState(0.6);
  const [activeLabel, setActiveLabel] = useState("");

  if (!original) {
    return (
      <div className="empty" style={{ padding: 40 }}>
        暂无原始图像。
      </div>
    );
  }

  const clamp = (z: number) => Math.min(3, Math.max(1, z));
  const hasHeat = heatmaps.length > 0;
  const activeHeat = heatmaps.find((h) => (h.label || "") === activeLabel) ?? heatmaps[0];
  const heatLabel = (h: Artifact) => h.label_zh || h.label || "热力图";

  return (
    <div>
      <div className="viewer-toolbar no-print">
        <div className="zoom-controls">
          <button className="btn btn-sm" onClick={() => setZoom((z) => clamp(z - 0.25))} aria-label="缩小">
            −
          </button>
          <button className="btn btn-sm" onClick={() => setZoom(1)}>
            重置 {Math.round(zoom * 100)}%
          </button>
          <button className="btn btn-sm" onClick={() => setZoom((z) => clamp(z + 0.25))} aria-label="放大">
            +
          </button>
        </div>

        <label className="toggle" style={{ opacity: hasHeat ? 1 : 0.5 }}>
          <input
            type="checkbox"
            checked={showHeat && hasHeat}
            disabled={!hasHeat}
            onChange={(e) => setShowHeat(e.target.checked)}
          />
          模型关注区域
        </label>

        {hasHeat && (
          <div className="heatmap-tabs">
            {heatmaps.map((h) => (
              <button
                key={h.id}
                className={"btn btn-sm" + (activeHeat?.id === h.id ? " btn-primary" : "")}
                onClick={() => setActiveLabel(h.label || "")}
                title={heatLabel(h)}
              >
                {heatLabel(h)}
              </button>
            ))}
          </div>
        )}

        {activeHeat && showHeat && (
          <div className="opacity-slider">
            <span>透明度</span>
            <input
              type="range"
              min={0.1}
              max={1}
              step={0.05}
              value={opacity}
              onChange={(e) => setOpacity(Number(e.target.value))}
            />
            <span>{Math.round(opacity * 100)}%</span>
          </div>
        )}

        <label className="toggle" style={{ opacity: segmentation ? 1 : 0.5 }}>
          <input
            type="checkbox"
            checked={showSeg && !!segmentation}
            disabled={!segmentation}
            onChange={(e) => setShowSeg(e.target.checked)}
          />
          分割图
        </label>
      </div>

      <div className="viewer-stage">
        <div
          className="viewer-canvas"
          style={{ width: "100%", position: "relative", transform: `scale(${zoom})` }}
        >
          <img src={assetUrl(original.access_path)} alt="原始眼底图像" draggable={false} style={{ width: "100%" }} />
          {activeHeat && showHeat && (
            <img
              className="viewer-overlay"
              src={assetUrl(activeHeat.access_path)}
              alt={`模型关注区域热力图：${heatLabel(activeHeat)}`}
              style={{
                position: "absolute",
                inset: 0,
                width: "100%",
                height: "100%",
                objectFit: "fill",
                opacity,
              }}
            />
          )}
          {segmentation && showSeg && (
            <img
              className="viewer-overlay"
              src={assetUrl(segmentation.access_path)}
              alt="分割图"
              style={{ position: "absolute", inset: 0, width: "100%", height: "100%", opacity: 0.9 }}
            />
          )}
        </div>
      </div>

      <div className="viewer-caption">
        <div className="legend">
          <span>
            <span className="sw" style={{ background: "#0e7c7b" }} />
            原始图像
          </span>
          {activeHeat && (
            <span>
              <span className="sw" style={{ background: "linear-gradient(90deg,#2a7fb8,#f2c94c,#c0392b)" }} />
              模型关注区域（{heatLabel(activeHeat)}）
            </span>
          )}
          {segmentation && (
            <span>
              <span className="sw" style={{ background: "#00c8b4" }} />
              分割轮廓
            </span>
          )}
        </div>
        {!hasHeat && (
          <div className="warn-text" style={{ marginTop: 6 }}>
            未生成解释：本次未产出 Grad-CAM 热力图，不显示占位图。
          </div>
        )}
        {activeHeat?.is_mock && (
          <div className="warn-text" style={{ marginTop: 6 }}>
            模拟热力图，仅用于界面演示，不代表模型真实关注区域，也不是已确认病灶。
          </div>
        )}
      </div>
    </div>
  );
}
