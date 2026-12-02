# 热力图（Grad-CAM）质量门禁

本文件定义 `/v1/explain` 产出热力图时必须满足的质量门禁，实现见
`model_service/gradcam.py` 与 `model_service/main.py`。所有门禁的实际测量值都会写入
每张热力图响应的 `meta` 字段并打印，便于追溯。

## 判定与排序口径（与线上一致，不在此改动）

- **是否出图**：`raw_logit > threshold_logit`（与线上 `decision_rule` 完全一致），不用校准概率判阳性。
- **排序**：`calibrated_probability` 降序，只决定展示顺序与 top-3 取舍，不参与阳性判定。
- **csc**：永远 `exploratory=true`，出图必须带此标记。

## 为什么看归一化后 std，而不是原始 std

CAM 原始幅值 = Σ(梯度权重 × 激活)，量级由当层梯度尺度决定，没有物理意义。不同标签、
不同图片的原始 std 天然可以相差几个数量级，用它当门禁会误判。

- 判定“热力图有没有内容”只看**归一化后** `norm_std`（实际上色用的口径）。
- `raw_std` 仅作参考打印，**不作门禁**。
- 经验上 `raw_range(max-min) / raw_std ≈ 5~6`，说明有真实结构，而非全黑。

## 四条门禁

| 门禁 | 含义 | 判据 | 失败后果 |
|---|---|---|---|
| **G1 非全黑** | 排除梯度断流 / 层挂错 / 全零 CAM | `cam_max > 0` 且 `mean(|grad|) > 0` | **硬失败**：该标签不出图 |
| **G2 不是平坦图** | 排除归一化后仍平坦的空图 | `norm_std >= 0.05` | 该标签不出图，`reason=cam_low_structure` |
| **G3 有空间结构、不是噪声** | 排除“噪声被拉满”的假热力图 | `neighbor_corr >= 0.30` | 该标签不出图，`reason=cam_low_structure` |
| **G4 标签有区分度** | 如实记录标签间是否几乎不区分 | 任意两两 CAM 相关系数 `> 0.98` 记 `warning` | **不阻断**：仅记 `warning="cams_nearly_identical"` |

### neighbor_corr 定义（G3）

把 14×14 CAM 拉平后：

- 水平相邻对 `cam[:, :-1]` 与 `cam[:, 1:]` 的皮尔逊相关；
- 垂直相邻对 `cam[:-1, :]` 与 `cam[1:, :]` 的皮尔逊相关；
- 取两者平均。

参考值：真实 CAM 约 0.6~0.95，白噪声约 0，随机打散约 0。常量 CAM 因方差为 0 记 0。

### 说明

- `norm_std` 只是必要条件：14×14 均匀噪声归一化后 `std ≈ 0.289`，正好落在真实 CAM 区间，
  单靠它会放过“噪声被拉满”的情况，因此必须配合 G3 的 `neighbor_corr`。
- 常量 CAM（如全 0.5）归一化后 `norm_std=0`、`neighbor_corr=0`，会被 G2 与 G3 判为失效。
- 随机噪声 CAM 能过 G1/G2，但 `neighbor_corr≈0`，会被 G3 判为失效。

## 打印格式

每个标签一行：

```
label | prob | raw_mean | raw_std | raw_range(max-min) | norm_std | neighbor_corr | 耗时ms
```

聚合后在响应中输出 `pairwise_corr`（两两相关系数）与 `warning`。

## 标签间负相关是预期现象（retinal_det|normal = -0.83）

实测中 `retinal_det` 与 `normal` 两张 CAM 的相关系数约为 **-0.83**，这**不是缺陷，也不是异常**。

- `normal` 的定义是“未见 9 类异常”，它描述的是**整体正常、无病灶**的图像特征，因此其关注区域
  与病灶区域天然**互补**：病灶越集中，normal 的注意力越分散到非病灶区，二者呈负相关符合预期。
- CAM 相关系数是**标签间注意力重叠度**的度量，不是预测正确性的度量。负相关说明两个标签看到的
  区域不同，恰恰是“标签有区分度”的证据，属 G4 期望的健康状态（G4 只在两两相关 `> 0.98`，即
  几乎完全重叠时告警）。
- 该数值仅如实记录、打印，**不参与任何门禁或门控**；不得据此判定热力图或模型失效。

## probability 与 calibrated_probability 的区别

`/v1/predict` 与 `/v1/explain` 都返回逐标签概率，但两个字段口径不同，不可混用：

- `labels[].probability`：**原始 sigmoid 输出**（raw sigmoid），未做温度校准。
- `labels[].calibrated_probability`：**温度校准后的概率**（temperature scaling），
  温度参数 T 在验证集上确定。
- 当某标签的 `T=1` 时两者数值相同；`T≠1` 时可相差约 1.7–7 个百分点。
- **阳性判定始终使用 `raw_logit > threshold_logit`**，与校准无关；校准只影响展示概率。

### 实测对照（同一次推理）

| 标签 | `probability`（raw sigmoid） | `calibrated_probability`（温度校准） |
|---|---|---|
| normal | 0.0311 | 0.0485 |
| glaucoma | 0.1052 | 0.1761 |
| retinal_det | 0.8758 | 0.8758 |

> 前端标签表与热力图卡片统一展示 `calibrated_probability`，并标注“已做温度校准；
> 阈值判定使用 raw_logit”，避免把两个口径的数字混在同一屏而不加区分。

## 降级与 reason 枚举

结构异常、无阳性标签、图过小、CAM 全零/质量不合格、OOM 等情况一律返回空 `heatmaps`
并给出 `reason`，**禁止用任何合成（mock）图顶替**。允许的 reason：
`no_positive_labels` / `gradcam_oom` / `gradcam_layer_missing` /
`gradcam_structure_mismatch` / `image_too_small` / `cam_all_zero` /
`cam_low_structure` / `decode_error`。