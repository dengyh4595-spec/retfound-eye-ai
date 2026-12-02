import { useState } from "react";
import { assetUrl } from "../api/client";
import type { Artifact } from "../types";

interface Props {
  original: Artifact | undefined;
  heatmap: Artifact | undefined;
  segmentation: Artifact | undefined;
}

export function ImageViewer({ original, heatmap, segmentation }: Props) {
  const [zoom, setZoom] = useState(1);
  const [showHeat, setShowHeat] = useState(true);
  const [showSeg, setShowSeg] = useState(false);
  const [opacity, setOpacity] = useState(0.6);

  if (!original) {
    return (
      <div className="empty" style={{ padding: 40 }}>
        暂无原始图像。
      </div>
    );
  }

  const clamp = (z: number) => Math.min(3, Math.max(1, z));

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

        <label className="toggle" style={{ opacity: heatmap ? 1 : 0.5 }}>
          <input
            type="checkbox"
            checked={showHeat && !!heatmap}
            disabled={!heatmap}
            onChange={(e) => setShowHeat(e.target.checked)}
          />
          模型关注区域
        </label>

        {heatmap && showHeat && (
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
        <div className="viewer-canvas" style={{ width: "100%", transform: `scale(${zoom})` }}>
          <img src={assetUrl(original.access_path)} alt="原始眼底图像" draggable={false} style={{ width: "100%" }} />
          {heatmap && showHeat && (
            <img
              className="viewer-overlay"
              src={assetUrl(heatmap.access_path)}
              alt="模型关注区域热力图"
              style={{ opacity }}
            />
          )}
          {segmentation && showSeg && (
            <img className="viewer-overlay" src={assetUrl(segmentation.access_path)} alt="分割图" style={{ opacity: 0.9 }} />
          )}
        </div>
      </div>

      <div className="viewer-caption">
        <div className="legend">
          <span>
            <span className="sw" style={{ background: "#0e7c7b" }} />
            原始图像
          </span>
          {heatmap && (
            <span>
              <span className="sw" style={{ background: "linear-gradient(90deg,#2a7fb8,#f2c94c,#c0392b)" }} />
              模型关注区域（热力图）
            </span>
          )}
          {segmentation && (
            <span>
              <span className="sw" style={{ background: "#00c8b4" }} />
              分割轮廓
            </span>
          )}
        </div>
        {!heatmap && <div className="warn-text" style={{ marginTop: 6 }}>热力图模块尚未接入 / 暂无结果。</div>}
        {!segmentation && <div className="warn-text">分割图模块尚未接入 / 暂无结果。</div>}
        {heatmap?.is_mock && (
          <div className="warn-text" style={{ marginTop: 6 }}>
            模拟热力图，仅用于界面演示，不代表模型真实关注区域，也不是已确认病灶。
          </div>
        )}
      </div>
    </div>
  );
}
