"""Camera calibration (normalized DLT + RQ) and RANSAC architectural plane extraction."""

from dataclasses import dataclass
import math
import numpy as np
from scipy import linalg as sla
from scipy import optimize as sopt

from reconstruction.scene import ArchitecturalPlane


@dataclass(frozen=True)
class CameraCalibrationResult:
    """Recovered pinhole intrinsics, extrinsics, and projection matrix."""

    K: np.ndarray
    R: np.ndarray
    t: np.ndarray
    P: np.ndarray
    reprojection_rmse_px: float


@dataclass(frozen=True)
class ExtractedPlane:
    """RANSAC-extracted architectural plane in n . x + d = 0 form."""

    id: str
    kind: str
    normal: np.ndarray
    d: float
    inlier_count: int
    rmse_m: float
    bounds_min: np.ndarray
    bounds_max: np.ndarray


def _normalize_points(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Hartley isotropic normalization for 2D or 3D points."""
    dim = pts.shape[1]
    mean = np.mean(pts, axis=0)
    shifted = pts - mean
    rms = float(np.sqrt(np.mean(np.sum(shifted ** 2, axis=1))))
    if rms < 1e-9:
        raise ValueError("Degenerate coincident point configuration")
    scale = math.sqrt(dim) / rms
    T = np.eye(dim + 1, dtype=np.float64)
    T[:dim, :dim] = scale * np.eye(dim, dtype=np.float64)
    T[:dim, dim] = -scale * mean
    homog = np.column_stack([pts, np.ones(pts.shape[0], dtype=np.float64)])
    normed = (T @ homog.T).T
    return normed, T


def _decompose_projection_matrix(P: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decompose 3x4 projection matrix P = K [R | t] using RQ decomposition."""
    M = P[:, :3]
    K, R = sla.rq(M)
    # Force positive diagonal on K.
    diag_signs = np.sign(np.diag(K))
    diag_signs[diag_signs == 0.0] = 1.0
    T = np.diag(diag_signs)
    K = K @ T
    R = T @ R
    if np.linalg.det(R) < 0.0:
        R = -R
        P = -P
    if K[2, 2] != 0.0:
        K = K / K[2, 2]
    t = np.linalg.solve(K, P[:, 3])
    return K, R, t


def _rodrigues(rvec: np.ndarray) -> np.ndarray:
    theta = float(np.linalg.norm(rvec))
    if theta < 1e-12:
        return np.eye(3, dtype=np.float64)
    k = rvec / theta
    K_mat = np.array(
        [[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]],
        dtype=np.float64,
    )
    return np.eye(3) + math.sin(theta) * K_mat + (1.0 - math.cos(theta)) * (K_mat @ K_mat)


def _rotation_to_rodrigues(R: np.ndarray) -> np.ndarray:
    trace_val = np.clip((np.trace(R) - 1.0) * 0.5, -1.0, 1.0)
    theta = math.acos(float(trace_val))
    if theta < 1e-12:
        return np.zeros(3, dtype=np.float64)
    axis = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]], dtype=np.float64)
    norm = float(np.linalg.norm(axis))
    if norm < 1e-12:
        return np.zeros(3, dtype=np.float64)
    return (theta / norm) * axis


def calibrate_camera_from_correspondences(
    world_points: np.ndarray,
    image_points: np.ndarray,
    refine: bool = True,
) -> CameraCalibrationResult:
    """Calibrate pinhole K, R, t from >= 6 non-coplanar 3D-2D correspondences."""
    pts_w = np.asarray(world_points, dtype=np.float64)
    pts_uv = np.asarray(image_points, dtype=np.float64)

    if pts_w.ndim != 2 or pts_w.shape[1] != 3:
        raise ValueError("world_points must have shape (N, 3)")
    if pts_uv.ndim != 2 or pts_uv.shape[1] != 2:
        raise ValueError("image_points must have shape (N, 2)")
    if pts_w.shape[0] != pts_uv.shape[0]:
        raise ValueError("world_points and image_points must have matching length")
    if pts_w.shape[0] < 6:
        raise ValueError("At least 6 3D-2D correspondences are required for calibration")
    if not (np.all(np.isfinite(pts_w)) and np.all(np.isfinite(pts_uv))):
        raise ValueError("Calibration points must be finite")

    # Reject coplanar / rank-deficient 3D point configurations.
    centered = pts_w - np.mean(pts_w, axis=0)
    _, svals, _ = np.linalg.svd(centered, full_matrices=False)
    if svals[0] < 1e-9 or svals[2] < 1e-5 * svals[0]:
        raise ValueError("3D calibration points are coplanar or rank-deficient")

    w_norm, T_w = _normalize_points(pts_w)
    uv_norm, T_uv = _normalize_points(pts_uv)

    n = pts_w.shape[0]
    A = np.zeros((2 * n, 12), dtype=np.float64)
    for i in range(n):
        X = w_norm[i]
        u, v, _ = uv_norm[i]
        A[2 * i, 0:4] = -X
        A[2 * i, 8:12] = u * X
        A[2 * i + 1, 4:8] = -X
        A[2 * i + 1, 8:12] = v * X

    _, _, vh = np.linalg.svd(A, full_matrices=False)
    P_norm = vh[-1].reshape(3, 4)
    P = np.linalg.inv(T_uv) @ P_norm @ T_w
    if abs(P[2, 3]) > 1e-12:
        P = P / np.linalg.norm(P[2, :3])

    # Ensure positive depth for the majority of points.
    homog_w = np.column_stack([pts_w, np.ones(n, dtype=np.float64)])
    depths = (P[2, :] @ homog_w.T)
    if np.median(depths) < 0:
        P = -P

    K, R, t = _decompose_projection_matrix(P)

    if refine:
        rvec0 = _rotation_to_rodrigues(R)
        params0 = np.array([K[0, 0], K[1, 1], K[0, 2], K[1, 2], rvec0[0], rvec0[1], rvec0[2], t[0], t[1], t[2]])

        def residuals(p: np.ndarray) -> np.ndarray:
            fx, fy, cx, cy = p[0], p[1], p[2], p[3]
            R_cur = _rodrigues(p[4:7])
            t_cur = p[7:10]
            cam_pts = (R_cur @ pts_w.T + t_cur[:, None]).T
            zc = np.where(np.abs(cam_pts[:, 2]) > 1e-6, cam_pts[:, 2], 1e-6)
            u_pred = fx * (cam_pts[:, 0] / zc) + cx
            v_pred = fy * (cam_pts[:, 1] / zc) + cy
            return np.column_stack([u_pred - pts_uv[:, 0], v_pred - pts_uv[:, 1]]).ravel()

        opt = sopt.least_squares(residuals, params0, method="lm")
        p_opt = opt.x
        K = np.array([[p_opt[0], 0.0, p_opt[2]], [0.0, p_opt[1], p_opt[3]], [0.0, 0.0, 1.0]], dtype=np.float64)
        R = _rodrigues(p_opt[4:7])
        t = p_opt[7:10].copy()
        P = K @ np.column_stack([R, t])

    cam_pts = (R @ pts_w.T + t[:, None]).T
    proj = (K @ cam_pts.T).T
    uv_hat = proj[:, :2] / proj[:, 2:3]
    rmse = float(np.sqrt(np.mean(np.sum((uv_hat - pts_uv) ** 2, axis=1))))
    return CameraCalibrationResult(K=K, R=R, t=t, P=P, reprojection_rmse_px=rmse)


def evaluate_calibration_against_gt(
    est: CameraCalibrationResult,
    K_gt: np.ndarray,
    R_gt: np.ndarray,
    t_gt: np.ndarray,
    world_points: np.ndarray,
    image_points: np.ndarray,
) -> dict:
    """Measure calibration intrinsics, rotation, camera center, and reprojection errors."""
    c_est = -est.R.T @ est.t
    c_gt = -R_gt.T @ t_gt
    center_err = float(np.linalg.norm(c_est - c_gt))

    rel_rot = est.R @ R_gt.T
    cos_ang = np.clip((np.trace(rel_rot) - 1.0) * 0.5, -1.0, 1.0)
    rot_err_deg = float(math.degrees(math.acos(float(cos_ang))))

    fx_err_pct = 100.0 * abs(float(est.K[0, 0] - K_gt[0, 0])) / float(K_gt[0, 0])
    fy_err_pct = 100.0 * abs(float(est.K[1, 1] - K_gt[1, 1])) / float(K_gt[1, 1])

    cam_pts = (est.R @ world_points.T + est.t[:, None]).T
    proj = (est.K @ cam_pts.T).T
    uv_hat = proj[:, :2] / proj[:, 2:3]
    reproj_rmse = float(np.sqrt(np.mean(np.sum((uv_hat - image_points) ** 2, axis=1))))

    return {
        "reprojection_rmse_px": reproj_rmse,
        "rotation_error_deg": rot_err_deg,
        "center_error_m": center_err,
        "focal_rel_error_pct": 0.5 * (fx_err_pct + fy_err_pct),
    }


def _classify_plane(normal: np.ndarray, d: float) -> tuple[str, np.ndarray, float]:
    """Classify plane architectural role and canonicalize normal orientation."""
    n = normal / np.linalg.norm(normal)
    if abs(n[2]) > 0.85:
        # Horizontal plane: height z = -d / n_z
        if n[2] < 0:
            n = -n
            d = -d
        z_height = -d
        if abs(z_height) < 0.15:
            return "floor", n, d
        if z_height > 2.7:
            return "ceiling", -n, -d
        return "landing", n, d
    return "wall", n, d


def extract_planes(
    points: np.ndarray,
    distance_threshold: float = 0.03,
    min_inliers: int = 80,
    max_planes: int = 12,
    iterations: int = 350,
    seed: int = 42,
) -> list[ExtractedPlane]:
    """Iteratively extract dominant architectural planes using deterministic RANSAC + SVD."""
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 3:
        raise ValueError("points must have shape (N, 3) with N >= 3")

    rng = np.random.default_rng(seed)
    remaining = np.arange(pts.shape[0])
    planes: list[ExtractedPlane] = []

    for plane_idx in range(max_planes):
        if remaining.size < min_inliers:
            break
        cur_pts = pts[remaining]
        best_inliers = None
        best_count = 0

        for _ in range(iterations):
            sample_idx = rng.choice(cur_pts.shape[0], size=3, replace=False)
            p0, p1, p2 = cur_pts[sample_idx]
            n = np.cross(p1 - p0, p2 - p0)
            n_norm = float(np.linalg.norm(n))
            if n_norm < 1e-8:
                continue
            n = n / n_norm
            d = -float(np.dot(n, p0))
            dists = np.abs(cur_pts @ n + d)
            inliers = np.flatnonzero(dists <= distance_threshold)
            if inliers.size > best_count:
                best_count = int(inliers.size)
                best_inliers = inliers

        if best_inliers is None or best_count < min_inliers:
            break

        # Refine plane using SVD on all inliers.
        inlier_pts = cur_pts[best_inliers]
        centroid = np.mean(inlier_pts, axis=0)
        _, _, vh = np.linalg.svd(inlier_pts - centroid, full_matrices=False)
        n_ref = vh[-1]
        n_ref = n_ref / np.linalg.norm(n_ref)
        d_ref = -float(np.dot(n_ref, centroid))

        dists_ref = np.abs(cur_pts @ n_ref + d_ref)
        final_mask = dists_ref <= distance_threshold
        final_pts = cur_pts[final_mask]
        if final_pts.shape[0] < min_inliers:
            break

        rmse = float(np.sqrt(np.mean((final_pts @ n_ref + d_ref) ** 2)))
        kind, n_canon, d_canon = _classify_plane(n_ref, d_ref)

        planes.append(
            ExtractedPlane(
                id=f"extracted_plane_{plane_idx}",
                kind=kind,
                normal=n_canon,
                d=d_canon,
                inlier_count=int(final_pts.shape[0]),
                rmse_m=rmse,
                bounds_min=np.min(final_pts, axis=0),
                bounds_max=np.max(final_pts, axis=0),
            )
        )
        remaining = remaining[~final_mask]

    return planes


def evaluate_planes_against_gt(
    extracted: list[ExtractedPlane],
    gt_planes: list[ArchitecturalPlane],
    max_angle_deg: float = 10.0,
    max_offset_m: float = 0.15,
) -> dict:
    """Match extracted planes to ground-truth architectural planes and report errors."""
    normal_errors: list[float] = []
    offset_errors: list[float] = []
    matched_gt_ids: set[str] = set()
    matches: list[dict] = []

    for gt in gt_planes:
        gt_n = np.asarray(gt.normal, dtype=np.float64)
        gt_n = gt_n / np.linalg.norm(gt_n)
        gt_d = float(gt.d)

        best = None
        best_score = float("inf")
        for est in extracted:
            dot = float(np.dot(est.normal, gt_n))
            if dot >= 0.0:
                ang = math.degrees(math.acos(min(1.0, max(-1.0, dot))))
                off = abs(est.d - gt_d)
            else:
                ang = math.degrees(math.acos(min(1.0, max(-1.0, -dot))))
                off = abs(-est.d - gt_d)
            if ang <= max_angle_deg and off <= max_offset_m:
                score = ang + 20.0 * off
                if score < best_score:
                    best_score = score
                    best = (est, ang, off)

        if best is not None:
            est, ang, off = best
            matched_gt_ids.add(gt.id)
            normal_errors.append(ang)
            offset_errors.append(off)
            matches.append(
                {
                    "gt_id": gt.id,
                    "extracted_id": est.id,
                    "kind": gt.kind,
                    "normal_error_deg": ang,
                    "offset_error_m": off,
                    "inliers": est.inlier_count,
                }
            )

    return {
        "gt_plane_count": len(gt_planes),
        "extracted_plane_count": len(extracted),
        "matched_gt_planes": len(matched_gt_ids),
        "plane_recall": len(matched_gt_ids) / max(1, len(gt_planes)),
        "mean_normal_error_deg": float(np.mean(normal_errors)) if normal_errors else float("nan"),
        "mean_offset_error_m": float(np.mean(offset_errors)) if offset_errors else float("nan"),
        "matches": matches,
    }
