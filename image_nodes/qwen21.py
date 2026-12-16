"""Shared Qwen-Image 2.1 sizing helpers used by the image editor."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import torch
from PIL import ImageColor

import comfy.utils


BLOCK_SIZE = 32
MIN_RESOLUTION = 512
MAX_RESOLUTION = 2048
UPSCALE_METHODS = ["nearest-exact", "bilinear", "area", "bicubic", "lanczos"]

_STANDARD_RATIOS = (
    1.0,
    4.0 / 3.0,
    3.0 / 4.0,
    16.0 / 9.0,
    9.0 / 16.0,
    3.0 / 2.0,
    2.0 / 3.0,
)


@dataclass(frozen=True)
class FixedPoint:
    width: int
    height: int
    resolution: int


def _qwen_resized_size(width: int, height: int, resolution: int) -> tuple[int, int]:
    """Reproduce the resize performed by TextEncodeQwenImage21."""
    if resolution <= 0:
        return (
            max(BLOCK_SIZE, round(width / BLOCK_SIZE) * BLOCK_SIZE),
            max(BLOCK_SIZE, round(height / BLOCK_SIZE) * BLOCK_SIZE),
        )

    ratio = width / height
    resized_width = round(math.sqrt(resolution * resolution * ratio) / BLOCK_SIZE) * BLOCK_SIZE
    resized_height = round(math.sqrt(resolution * resolution / ratio) / BLOCK_SIZE) * BLOCK_SIZE
    return max(BLOCK_SIZE, resized_width), max(BLOCK_SIZE, resized_height)


def _auto_resolution(width: int, height: int) -> int:
    target = round(math.sqrt(width * height) / BLOCK_SIZE) * BLOCK_SIZE
    return max(MIN_RESOLUTION, min(MAX_RESOLUTION, target))


def _log_ratio_distance(a: float, b: float) -> float:
    return abs(math.log(a / b))


@lru_cache(maxsize=128)
def _candidate_sizes(
    resolution: int,
    tolerance: int,
    block_size: int = BLOCK_SIZE,
) -> tuple[tuple[int, int, float], ...]:
    """List Cut-style candidate sizes near the chosen area budget."""
    cells = resolution // BLOCK_SIZE
    target_area = resolution * resolution
    tolerance_area = tolerance * BLOCK_SIZE * BLOCK_SIZE
    candidates: set[tuple[int, int, float]] = set()

    # For every candidate width, only the nearest one or two aligned heights can
    # fall inside the Cut tolerance interval. This is equivalent to Cut's full
    # k x m scan for block_size=32, but also works for custom alignment factors.
    max_width_blocks = max(1, (resolution * 3) // block_size)
    for width_blocks in range(1, max_width_blocks + 1):
        width = width_blocks * block_size
        min_height = max(
            block_size,
            math.ceil(
                (target_area - tolerance_area)
                / width
                / block_size
            )
            * block_size,
        )
        max_height = min(
            resolution * 3,
            math.floor(
                (target_area + tolerance_area)
                / width
                / block_size
            )
            * block_size,
        )
        for height in range(min_height, max_height + 1, block_size):
            area_delta = width * height - target_area
            candidates.add(
                (
                    width,
                    height,
                    abs(area_delta) / target_area,
                )
            )

    return tuple(sorted(candidates))


def pick_qwen21_fixed_point(
    width: int,
    height: int,
    resolution: str | int | None = "default",
    tol_ratio: float = 0.8,
    block_size: int = BLOCK_SIZE,
) -> FixedPoint:
    """Choose a target size that the Qwen text encoder will not resize again."""
    if width < 1 or height < 1:
        raise ValueError("Width and height must be greater than 0")
    if not math.isfinite(tol_ratio) or tol_ratio <= 0:
        raise ValueError("tol_ratio must be greater than 0")
    block_size = max(1, int(block_size))
    resolved_resolution = (
        _auto_resolution(width, height)
        if resolution in (None, "", "default")
        else int(resolution)
    )
    if resolved_resolution < BLOCK_SIZE or resolved_resolution % BLOCK_SIZE:
        raise ValueError("resolution must be a positive multiple of 32")

    cells = resolved_resolution // BLOCK_SIZE
    tolerance = max(1, int(cells * tol_ratio))
    candidates = _candidate_sizes(resolved_resolution, tolerance, block_size)
    if not candidates:
        raise ValueError(
            f"resolution={resolved_resolution}, tol_ratio={tol_ratio:g}, "
            f"alignment_factor={block_size}: no candidate sizes found"
        )
    input_ratio = width / height

    def score(candidate: tuple[int, int, float]) -> tuple[float, int, int]:
        candidate_width, candidate_height, area_error = candidate
        candidate_ratio = candidate_width / candidate_height
        ratio_error = _log_ratio_distance(candidate_ratio, input_ratio)
        standard_error = min(
            _log_ratio_distance(candidate_ratio, standard_ratio)
            for standard_ratio in _STANDARD_RATIOS
        )
        total = ratio_error + standard_error * 0.6 + area_error * 0.4
        return total, candidate_width, candidate_height

    target_width, target_height, _ = min(candidates, key=score)
    if _qwen_resized_size(target_width, target_height, resolved_resolution) != (
        target_width,
        target_height,
    ):
        # V2 first picks by visual/area score, then falls back to the fixed-point
        # candidate whose aspect ratio is closest to the input.
        fixed_candidates = [
            candidate
            for candidate in candidates
            if _qwen_resized_size(
                candidate[0],
                candidate[1],
                resolved_resolution,
            )
            == candidate[:2]
        ]
        if not fixed_candidates:
            raise ValueError(f"resolution={resolved_resolution}: no fixed-point size found")
        target_width, target_height, _ = min(
            fixed_candidates,
            key=lambda candidate: _log_ratio_distance(
                candidate[0] / candidate[1],
                input_ratio,
            ),
        )

    return FixedPoint(target_width, target_height, resolved_resolution)


def _parse_background_color(value: str) -> tuple[int, int, int] | None:
    value = value.strip()
    if not value:
        return None

    try:
        components = [int(component.strip()) for component in value.split(",")]
        if len(components) in (3, 4) and all(0 <= component <= 255 for component in components):
            return tuple(components[:3])
    except ValueError:
        pass

    try:
        return ImageColor.getrgb(value)[:3]
    except ValueError as error:
        raise ValueError(f"Unrecognized background color {value!r}; use #RRGGBB, a color name, or R,G,B") from error


def _resample_image(
    image: torch.Tensor,
    width: int,
    height: int,
    upscale_method: str,
) -> torch.Tensor:
    resized = comfy.utils.common_upscale(
        image.movedim(-1, 1),
        width,
        height,
        upscale_method,
        "disabled",
    )
    return resized.movedim(1, -1)


def _resample_mask(
    mask: torch.Tensor,
    width: int,
    height: int,
    upscale_method: str,
) -> torch.Tensor:
    return comfy.utils.common_upscale(
        mask.unsqueeze(1),
        width,
        height,
        upscale_method,
        "disabled",
    ).squeeze(1)


__all__ = [
    "BLOCK_SIZE",
    "MIN_RESOLUTION",
    "MAX_RESOLUTION",
    "UPSCALE_METHODS",
    "FixedPoint",
    "pick_qwen21_fixed_point",
]
