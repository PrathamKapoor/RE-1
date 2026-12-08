"""Multi-view feature detection, correspondence matching, and DLT triangulation."""

import math
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from reconstruction.renderer import RenderedView


def _to_gray(rgb: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim == 2:
        return arr
    return 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]


def detect_corners(
    rgb: np.ndarray,
    max_corners: int = 250,
    min_distance: int = 7,
    threshold_rel: float = 0.015,
    border: int = 8,
) -> np.ndarray:
    """Detect Shi-Tomasi corners returning (N, 2) pixel coordinates (u, v)."""
    gray = _to_gray(rgb)
    h, w = gray.shape
    ix = ndimage.sobel(gray, axis=1) / 8.0
    iy = ndimage.sobel(gray, axis=0) / 8.0

    sxx = ndimage.gaussian_filter(ix * ix, sigma=1.2)
    syy = ndimage.gaussian_filter(iy * iy, sigma=1.2)
    sxy = ndimage.gaussian_filter(ix * iy, sigma=1.2)

    trace = sxx + syy
    disc = np.sqrt(np.maximum(0.0, (sxx - syy) ** 2 + 4.0 * sxy * sxy))
    min_eig = 0.5 * (trace - disc)

    max_val = float(np.max(min_eig))
    if max_val <= 1e-9:
        return np.zeros((0, 2), dtype=np.float64)

    size = 2 * min_distance + 1
    local_max = ndimage.maximum_filter(min_eig, size=size)
    mask = (min_eig == local_max) & (min_eig >= threshold_rel * max_val)
    mask[:border, :] = False
    mask[h - border :, :] = False
    mask[:, :border] = False
    mask[:, w - border :] = False

    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return np.zeros((0, 2), dtype=np.float64)

    scores = min_eig[ys, xs]
    order = np.argsort(scores)[::-1][:max_corners]
    xs_sel = xs[order].astype(np.float64)
    ys_sel = ys[order].astype(np.float64)

    # 3x3 parabolic subpixel refinement on corner response.
    refined = np.column_stack([xs_sel, ys_sel])
    for idx, (x_i, y_i) in enumerate(zip(xs[order], ys[order])):
        if 1 <= x_i < w - 1 and 1 <= y_i < h - 1:
            dx = 0.5 * (min_eig[y_i, x_i + 1] - min_eig[y_i, x_i - 1])
            dxx = min_eig[y_i, x_i + 1] - 2.0 * min_eig[y_i, x_i] + min_eig[y_i, x_i - 1]
            dy = 0.5 * (min_eig[y_i + 1, x_i] - min_eig[y_i - 1, x_i])
            dyy = min_eig[y_i + 1, x_i] - 2.0 * min_eig[y_i, x_i] + min_eig[y_i - 1, x_i]
            if dxx < -1e-9:
                refined[idx, 0] += float(np.clip(-dx / dxx, -0.5, 0.5))
            if dyy < -1e-9:
                refined[idx, 1] += float(np.clip(-dy / dyy, -0.5, 0.5))
    return refined


def _extract_zncc_descriptors(rgb: np.ndarray, corners: np.ndarray, radius: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Extract normalized zero-mean RGB patches around corners."""
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim == 2:
        arr = arr[:, :, None]
    h, w, c = arr.shape
    descs: list[np.ndarray] = []
    valid_pts: list[np.ndarray] = []

    for u, v in corners:
        ui = int(round(u))
        vi = int(round(v))
        if ui - radius < 0 or ui + radius >= w or vi - radius < 0 or vi + radius >= h:
            continue
        patch = arr[vi - radius : vi + radius + 1, ui - radius : ui + radius + 1, :].ravel()
        patch = patch - np.mean(patch)
        norm = float(np.linalg.norm(patch))
        if norm < 1e-6:
            continue
        descs.append(patch / norm)
        valid_pts.append(np.array([u, v], dtype=np.float64))

    if not descs:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, c * (2 * radius + 1) ** 2), dtype=np.float64)
    return np.vstack(valid_pts), np.vstack(descs)


def _fundamental_matrix(
    K1: np.ndarray,
    R1: np.ndarray,
    t1: np.ndarray,
    K2: np.ndarray,
    R2: np.ndarray,
    t2: np.ndarray,
) -> np.ndarray:
    R_rel = R2 @ R1.T
    t_rel = t2 - R_rel @ t1
    tx = np.array(
        [
            [0.0, -t_rel[2], t_rel[1]],
            [t_rel[2], 0.0, -t_rel[0]],
            [-t_rel[1], t_rel[0], 0.0],
        ],
        dtype=np.float64,
    )
    E = tx @ R_rel
    F = np.linalg.inv(K2).T @ E @ np.linalg.inv(K1)
    return F


def _sampson_distance(F: np.ndarray, pts1: np.ndarray, pts2: np.ndarray) -> np.ndarray:
    n = pts1.shape[0]
    x1 = np.column_stack([pts1, np.ones(n)])
    x2 = np.column_stack([pts2, np.ones(n)])
    Fx1 = (F @ x1.T).T
    Ftx2 = (F.T @ x2.T).T
    num = np.sum(x2 * Fx1, axis=1) ** 2
    denom = Fx1[:, 0] ** 2 + Fx1[:, 1] ** 2 + Ftx2[:, 0] ** 2 + Ftx2[:, 1] ** 2
    return np.sqrt(num / np.maximum(denom, 1e-12))


def triangulate_two_view_points(
    K1: np.ndarray,
    R1: np.ndarray,
    t1: np.ndarray,
    K2: np.ndarray,
    R2: np.ndarray,
    t2: np.ndarray,
    pts1: np.ndarray,
    pts2: np.ndarray,
    max_reproj_px: float = 1.25,
    min_parallax_deg: float = 5.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Triangulate 3D points via linear DLT and return (points_3d, reproj_errors)."""
    p1 = np.asarray(pts1, dtype=np.float64)
    p2 = np.asarray(pts2, dtype=np.float64)
    if p1.ndim != 2 or p1.shape[1] != 2 or p2.ndim != 2 or p2.shape[1] != 2:
        raise ValueError("pts1 and pts2 must have shape (N, 2)")
    if p1.shape[0] != p2.shape[0] or p1.shape[0] == 0:
        raise ValueError("pts1 and pts2 must be non-empty and have matching lengths")

    P1 = K1 @ np.column_stack([R1, t1])
    P2 = K2 @ np.column_stack([R2, t2])
    c1 = -R1.T @ t1
    c2 = -R2.T @ t2
    cos_thresh = math.cos(math.radians(min_parallax_deg))

    pts3d: list[np.ndarray] = []
    errors: list[float] = []

    for (u1, v1), (u2, v2) in zip(p1, p2):
        A = np.vstack(
            [
                u1 * P1[2] - P1[0],
                v1 * P1[2] - P1[1],
                u2 * P2[2] - P2[0],
                v2 * P2[2] - P2[1],
            ]
        )
        _, _, vh = np.linalg.svd(A, full_matrices=False)
        X_h = vh[-1]
        if abs(X_h[3]) < 1e-9:
            continue
        X = X_h[:3] / X_h[3]

        xc1 = R1 @ X + t1
        xc2 = R2 @ X + t2
        if xc1[2] <= 0.15 or xc2[2] <= 0.15 or xc1[2] > 9.0 or xc2[2] > 9.0:
            continue

        r1 = X - c1
        r2 = X - c2
        n1 = float(np.linalg.norm(r1))
        n2 = float(np.linalg.norm(r2))
        if n1 < 1e-6 or n2 < 1e-6:
            continue
        cos_ang = float(np.dot(r1, r2) / (n1 * n2))
        if cos_ang > cos_thresh:
            continue

        uv1_h = K1 @ xc1
        uv2_h = K2 @ xc2
        err1 = float(np.linalg.norm(uv1_h[:2] / uv1_h[2] - np.array([u1, v1])))
        err2 = float(np.linalg.norm(uv2_h[:2] / uv2_h[2] - np.array([u2, v2])))
        mean_err = 0.5 * (err1 + err2)
        if mean_err <= max_reproj_px:
            pts3d.append(X)
            errors.append(mean_err)

    if not pts3d:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.float64)
    return np.vstack(pts3d), np.asarray(errors, dtype=np.float64)


def match_and_triangulate_pair(
    view1: RenderedView,
    view2: RenderedView,
    max_corners: int = 400,
    patch_radius: int = 5,
    min_ncc: float = 0.82,
    max_ratio_dist: float = 0.80,
    max_sampson_px: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Match Shi-Tomasi RGB-ZNCC patches using epipolar-guided matching and triangulate 3D points."""
    c1 = detect_corners(view1.rgb, max_corners=max_corners, min_distance=5)
    c2 = detect_corners(view2.rgb, max_corners=max_corners, min_distance=5)

    pts1, desc1 = _extract_zncc_descriptors(view1.rgb, c1, radius=patch_radius)
    pts2, desc2 = _extract_zncc_descriptors(view2.rgb, c2, radius=patch_radius)
    if pts1.shape[0] < 4 or pts2.shape[0] < 4:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.float64), 0

    F = _fundamental_matrix(view1.K, view1.R, view1.t, view2.K, view2.R, view2.t)
    x1 = np.column_stack([pts1, np.ones(pts1.shape[0])])
    x2 = np.column_stack([pts2, np.ones(pts2.shape[0])])
    Fx1 = (F @ x1.T).T  # (N1, 3)
    Ftx2 = (F.T @ x2.T).T  # (N2, 3)
    alg = x2 @ Fx1.T  # (N2, N1)
    denom = (
        Fx1[None, :, 0] ** 2
        + Fx1[None, :, 1] ** 2
        + Ftx2[:, None, 0] ** 2
        + Ftx2[:, None, 1] ** 2
    )
    sampson_mat = np.sqrt((alg ** 2) / np.maximum(denom, 1e-12)).T  # (N1, N2)

    sim = desc1 @ desc2.T
    dist = np.where(sampson_mat <= max_sampson_px, np.sqrt(np.maximum(0.0, 2.0 - 2.0 * sim)), np.inf)

    best_j = np.argmin(dist, axis=1)
    best_i_for_j = np.argmin(dist, axis=0)

    matched_i: list[int] = []
    matched_j: list[int] = []
    for i in range(pts1.shape[0]):
        j = int(best_j[i])
        if not np.isfinite(dist[i, j]) or best_i_for_j[j] != i:
            continue
        if sim[i, j] < min_ncc:
            continue
        row = dist[i]
        finite_dists = np.sort(row[np.isfinite(row)])
        if finite_dists.size >= 2 and finite_dists[1] > 1e-6:
            if (finite_dists[0] / finite_dists[1]) > max_ratio_dist:
                continue
        matched_i.append(i)
        matched_j.append(j)

    if not matched_i:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.float64), 0

    vp1 = pts1[matched_i]
    vp2 = pts2[matched_j]
    pts3d, errs = triangulate_two_view_points(
        view1.K, view1.R, view1.t, view2.K, view2.R, view2.t, vp1, vp2
    )
    return pts3d, errs, int(vp1.shape[0])


def reconstruct_multiview_sparse(
    views: list[RenderedView],
    gt_surface_points: np.ndarray | None = None,
) -> tuple[np.ndarray, dict]:
    """Reconstruct sparse 3D points across all view pairs and evaluate against ground truth."""
    all_pts: list[np.ndarray] = []
    all_errs: list[np.ndarray] = []
    total_verified = 0
    pair_count = 0

    for i in range(len(views)):
        for j in range(i + 1, len(views)):
            pts3d, errs, verified = match_and_triangulate_pair(views[i], views[j])
            pair_count += 1
            total_verified += verified
            if pts3d.shape[0] > 0:
                all_pts.append(pts3d)
                all_errs.append(errs)

    if all_pts:
        cloud = np.vstack(all_pts)
        reproj_errs = np.concatenate(all_errs)
    else:
        cloud = np.zeros((0, 3), dtype=np.float64)
        reproj_errs = np.zeros((0,), dtype=np.float64)

    metrics: dict = {
        "view_pairs_evaluated": pair_count,
        "verified_matches": total_verified,
        "triangulated_points": int(cloud.shape[0]),
        "mean_reprojection_error_px": float(np.mean(reproj_errs)) if reproj_errs.size else float("nan"),
    }

    if gt_surface_points is not None and cloud.shape[0] > 0:
        tree = cKDTree(gt_surface_points)
        dists, _ = tree.query(cloud)
        metrics["mean_3d_error_m"] = float(np.mean(dists))
        metrics["median_3d_error_m"] = float(np.median(dists))
        metrics["rmse_3d_m"] = float(np.sqrt(np.mean(dists ** 2)))
        metrics["inlier_ratio_5cm"] = float(np.mean(dists <= 0.05))
    elif gt_surface_points is not None:
        metrics["mean_3d_error_m"] = float("nan")
        metrics["median_3d_error_m"] = float("nan")
        metrics["rmse_3d_m"] = float("nan")
        metrics["inlier_ratio_5cm"] = 0.0

    return cloud, metrics
