"""Faithful replica of the Fantastic MiniMax H3 Media Loader / Reference Splitter.

Port of ComfyUI-Fantastic-MiniMaxH3-PromptBuilder (MIT License,
Copyright (c) 2026 Adudeguyman), converted to the V3 io API so it can be
registered through the plugin's ComfyExtension (mixing legacy
``NODE_CLASS_MAPPINGS`` with a V3 extension would make ComfyUI skip the
extension and hide every other node in this plugin).

The loader is registered under ``MiniMaxH3MediaLoaderFantastic`` so it can
coexist with our native loader; the splitter keeps its original id because our
plugin does not already use it. The frontend ``web/fant_medialoader.js`` is the
original panel (drag-drop, previews, presets, clip budgets).
"""

import json
import logging

import torch
import torch.nn.functional as F

import comfy.utils
from comfy_api.latest import ComfyExtension, io

from . import h3_media_io as media_io
from .h3_resolution import RATIOS, _dual_ratio_options, parse_size


PICTURES = 90
VIDEOS = 30
VIDEO_AUDIOS = 30
AUDIOS = 90
STRINGS = 30
# Reference Splitter output port caps (smaller than the loading limits)
SPLIT_PICTURES = 11
SPLIT_VIDEOS = 3
SPLIT_VIDEO_AUDIOS = 3
SPLIT_AUDIOS = 3
SPLIT_STRINGS = 3
# Picture socket names: the first two keep the semantic slot names, the rest
# follow the loader's image1, image2, ... numbering.
SPLIT_PICTURE_LABELS = ["FirstFrame", "LastFrame"] + [
    f"image{i}" for i in range(1, SPLIT_PICTURES - 1)
]

H3_REFS = io.Custom("H3_REFS")

# Splitter outputs adapt to whatever is connected (picture slots are IMAGE,
# audio slots AUDIO), so validation can't map a dynamic socket count back to
# static per-slot types.
SLOT_TEMPLATE = io.MatchType.Template(
    "minimax_h3_splitter_slot", allowed_types=[io.Image, io.Audio])

H3_FPS = media_io.FPS
H3_FRAME_STEP = 17
H3_FRAME_OFFSET = 5
H3_AUDIO_SAMPLE_RATE = media_io.AUDIO_SR
LOGGER = logging.getLogger("MiniMaxH3.ReferenceSplitter")


def _snap_h3_frame_count(frame_count: int) -> int:
    """Largest 17n+5 value not exceeding the selected clip (minimum 5)."""
    frame_count = max(1, int(frame_count))
    return max(
        H3_FRAME_OFFSET,
        ((frame_count - H3_FRAME_OFFSET) // H3_FRAME_STEP) * H3_FRAME_STEP
        + H3_FRAME_OFFSET,
    )


def _resize_pixels(height: int, width: int, short_edge_max: int,
                   align_to: int) -> tuple[int, int] | None:
    """Return an aligned downscale target, or None when no resize is needed."""
    if short_edge_max <= 0:
        return None
    short_edge = min(height, width)
    if short_edge <= short_edge_max:
        return None
    scale = short_edge_max / short_edge
    new_height = max(align_to, round(height * scale / align_to) * align_to)
    new_width = max(align_to, round(width * scale / align_to) * align_to)
    if (new_height, new_width) == (height, width):
        return None
    return new_height, new_width


def _resize_short_edge(frames: torch.Tensor, short_edge_max: int,
                       align_to: int) -> torch.Tensor:
    """Downscale an IMAGE batch to the Splitter's short-edge bounds."""
    if not torch.is_tensor(frames) or frames.ndim != 4:
        raise ValueError(
            f"IMAGE values must be [T,H,W,C], got "
            f"{type(frames).__name__ if not torch.is_tensor(frames) else tuple(frames.shape)}"
        )
    height, width = int(frames.shape[1]), int(frames.shape[2])
    target = _resize_pixels(height, width, int(short_edge_max), int(align_to))
    if target is None:
        return frames

    new_height, new_width = target
    dtype = frames.dtype
    chunk_size = max(1, min(8, 16_000_000 // max(1, height * width)))
    resized = []
    for start in range(0, int(frames.shape[0]), chunk_size):
        chunk = frames[start:start + chunk_size, ..., :3]
        chunk = chunk.float().permute(0, 3, 1, 2)
        chunk = F.interpolate(
            chunk,
            size=(new_height, new_width),
            mode="bilinear",
            align_corners=False,
        )
        resized.append(chunk.permute(0, 2, 3, 1).contiguous().to(dtype))
    return resized[0] if len(resized) == 1 else torch.cat(resized, dim=0)


def _prepare_video_frames(frames, short_edge_max: int, align_to: int):
    """Trim a 24fps video to H3's frame grid, then resize every frame."""
    if not torch.is_tensor(frames) or frames.ndim != 4:
        raise ValueError(
            f"VIDEO frames must be [T,H,W,C], got "
            f"{type(frames).__name__ if not torch.is_tensor(frames) else tuple(frames.shape)}"
        )
    source_count = int(frames.shape[0])
    if source_count < 1:
        raise ValueError("VIDEO contains no decodable frames")

    output_count = _snap_h3_frame_count(source_count)
    if output_count <= source_count:
        frames = frames[:output_count]
    else:
        # A clip shorter than five 24fps frames still needs a valid 5-frame
        # minimum. Hold its final frame instead of inventing motion.
        missing = output_count - source_count
        frames = torch.cat(
            (frames, frames[-1:].expand(missing, *frames.shape[1:])), dim=0
        )
    return _resize_short_edge(frames, short_edge_max, align_to)


def _stereo_float_waveform(waveform) -> torch.Tensor | None:
    if not torch.is_tensor(waveform) or waveform.numel() == 0:
        return None
    if waveform.ndim == 1:
        waveform = waveform[None, None, :]
    elif waveform.ndim == 2:
        waveform = waveform[None, :, :]
    elif waveform.ndim != 3:
        raise ValueError(f"AUDIO waveform must be 1D/2D/3D, got {waveform.ndim}D")
    waveform = waveform[:1]
    if not waveform.is_floating_point():
        info = torch.iinfo(waveform.dtype)
        waveform = waveform.float() / max(1, abs(info.min))
    else:
        waveform = waveform.float()
    channels = int(waveform.shape[1])
    if channels == 1:
        waveform = waveform.repeat(1, 2, 1)
    elif channels > 2:
        waveform = waveform.mean(dim=1, keepdim=True).repeat(1, 2, 1)
    return waveform


def _resample_audio(waveform: torch.Tensor, source_rate: int,
                    target_rate: int) -> torch.Tensor:
    if source_rate == target_rate:
        return waveform
    try:
        import torchaudio

        return torchaudio.functional.resample(
            waveform, int(source_rate), int(target_rate)
        )
    except Exception:  # noqa: BLE001 - keep working without torchaudio
        length = max(1, round(waveform.shape[-1] * target_rate / source_rate))
        return F.interpolate(
            waveform, size=length, mode="linear", align_corners=False
        )


def _prepare_video_audio(audio, frame_count: int):
    """Match a connected video soundtrack to the final 17n+5 frame window."""
    if not isinstance(audio, dict):
        return None
    waveform = _stereo_float_waveform(audio.get("waveform"))
    try:
        source_rate = int(audio.get("sample_rate") or 0)
    except (TypeError, ValueError):
        source_rate = 0
    if waveform is None or source_rate <= 0:
        return None

    if source_rate != H3_AUDIO_SAMPLE_RATE:
        waveform = _resample_audio(waveform, source_rate, H3_AUDIO_SAMPLE_RATE)
    seconds = int(frame_count) / H3_FPS
    want = max(1, round(seconds * H3_AUDIO_SAMPLE_RATE))
    if waveform.shape[-1] < want:
        waveform = F.pad(waveform, (0, want - waveform.shape[-1]))
    else:
        waveform = waveform[..., :want]
    return {
        "waveform": waveform.contiguous(),
        "sample_rate": H3_AUDIO_SAMPLE_RATE,
    }


def _media_names():
    return (
        ["FirstFrame", "LastFrame"] + [f"image{i}" for i in range(1, PICTURES - 1)]
        + [f"video_{i}" for i in range(1, VIDEOS + 1)]
        + [f"video_audio_{i}" for i in range(1, VIDEO_AUDIOS + 1)]
        + [f"audio_{i}" for i in range(1, AUDIOS + 1)]
    )


def _partition(items):
    """Split items into the native groups, preserving list order.

    A video's split audio goes to the paired group (its <Audio N> is
    emitted just after its <Video N>) or to the standalone group,
    depending on the item's audio_mode.

    Pictures use cell semantics: FirstFrame and LastFrame are fixed cells,
    so an image loaded there keeps its own cell (a switched-off or missing
    keyframe cell outputs None). image1 is pinned while enabled, but a
    switched-off image1 does not hold an output slot: the first enabled
    picture after the keyframes becomes image1, and the remaining enabled
    pictures close up behind it. States saved before cells existed carry no
    ``slot`` field and number their first three pictures into the cells.
    """
    pictures, videos, video_audios, audios, standalone_tracks, strings = \
        [], [], [], [], [], []
    pic_items = [
        item for item in items
        if isinstance(item, dict) and item.get("kind") == "picture"
    ]
    slotted = any("slot" in item for item in pic_items)
    fixed, tail = {}, []
    for index, item in enumerate(pic_items):
        slot = item.get("slot") if slotted else (index + 1 if index < 3 else None)
        if isinstance(slot, int) and 1 <= slot <= 3 and slot not in fixed:
            fixed[slot] = item
        else:
            tail.append(item)
    for slot in (1, 2):
        item = fixed.get(slot)
        pictures.append(
            item if (item is not None and item.get("enabled") is not False) else None
        )
    item = fixed.get(3)
    if item is not None and item.get("enabled") is not False:
        pictures.append(item)
    pictures += [item for item in tail if item.get("enabled") is not False]

    for item in items:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind == "picture":
            continue
        # Items switched off in the loader are kept in the list but never
        # reach the model, so the tag numbering closes up around them.
        if item.get("enabled") is False:
            continue
        if kind == "video":
            mode = item.get("audio_mode", "paired")
            has_audio = bool(item.get("has_audio"))
            if has_audio and mode == "standalone":
                # standalone mode sends only the soundtrack — no video slot
                standalone_tracks.append(item)
            else:
                videos.append(item)
                if has_audio and mode == "paired":
                    video_audios.append(item)
                else:
                    video_audios.append(None)
        elif kind == "audio":
            audios.append(item)
        elif kind == "string":
            strings.append(item)
    # standalone video tracks come after the standalone audio items so the
    # <Audio M> ordinals match the splitter's audio_M sockets
    return pictures, videos, video_audios, audios + standalone_tracks, strings


class MiniMaxH3MediaLoaderFantastic(io.ComfyNode):
    """Drag-and-drop / file-picker loader for H3 reference media (Fant replica)."""

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MiniMaxH3MediaLoaderFantastic",
            display_name="Media Loader",
            description=(
                "Load MiniMax H3 reference media by drag-and-drop or file picker. "
                "Wire 'references' to the MiniMax H3 Reference Splitter (or use the "
                "node's '+ Native-output splitter' button) when you want individual "
                "slots. A video's soundtrack can be split off and paired with it "
                "automatically."
            ),
            category="conditioning/video_models",
            inputs=[
                io.String.Input(
                    "media_state",
                    multiline=False,
                    default="[]",
                    tooltip="JSON list of media items, written by the node's panel.",
                ),
            ],
            outputs=[H3_REFS.Output("references")],
        )

    @classmethod
    def validate_inputs(cls, media_state="[]", **kwargs):
        try:
            items = json.loads(media_state or "[]")
        except Exception:
            return "Media Loader state is corrupt; clear the node and re-add media."
        if not isinstance(items, list):
            return "Media Loader state is corrupt; clear the node and re-add media."
        pics = sum(1 for i in items if i.get("kind") == "picture")
        vids = sum(1 for i in items if i.get("kind") == "video")
        if pics > PICTURES:
            return f"{pics} pictures loaded; H3 accepts {PICTURES}."
        if vids > VIDEOS:
            return f"{vids} videos loaded; H3 accepts {VIDEOS}."
        return True

    @classmethod
    def fingerprint_inputs(cls, media_state="[]"):
        return media_state

    @classmethod
    def execute(cls, media_state="[]") -> io.NodeOutput:
        try:
            items = json.loads(media_state or "[]")
        except Exception as exc:  # noqa: BLE001
            raise ValueError("Media Loader state is corrupt; clear the node and re-add media.") from exc
        if not isinstance(items, list):
            raise ValueError("Media Loader state is corrupt; clear the node and re-add media.")

        pictures, videos, video_audios, audios, strings = _partition(items)

        def _trim(item):
            trim = item.get("trim") if isinstance(item, dict) else None
            if not isinstance(trim, dict):
                return None, None

            def num(value):
                try:
                    value = float(value)
                    return value if value > 0 else None
                except (TypeError, ValueError):
                    return None

            return num(trim.get("start")), num(trim.get("end"))

        pic_t = [
            media_io.load_image(i["file"], crop=i.get("crop")) if i else None
            for i in pictures[:PICTURES]
        ]
        vid_t = [
            media_io.load_video_frames(
                i["file"],
                start=_trim(i)[0],
                end=_trim(i)[1],
                crop=i.get("crop"),
            )
            for i in videos[:VIDEOS]
        ]
        vaud_t = [
            media_io.extract_audio(i["file"], start=_trim(i)[0], end=_trim(i)[1]) if i else None
            for i in video_audios[:VIDEO_AUDIOS]
        ]
        aud_t = []
        for i in audios[:AUDIOS]:
            if i.get("kind") == "video":
                aud_t.append(media_io.extract_audio(i["file"], start=_trim(i)[0], end=_trim(i)[1]))
            else:
                aud_t.append(media_io.load_audio(i["file"], start=_trim(i)[0], end=_trim(i)[1]))

        bundle = {
            "pictures": pic_t,
            "videos": vid_t,
            "video_audios": vaud_t,
            "audios": aud_t,
            "strings": [s.get("text", "") for s in strings],
            "items": items,
        }
        return io.NodeOutput(bundle)


class MiniMaxH3ReferenceSplitter(io.ComfyNode):
    """Fan a `references` bundle out into fixed 11/3/3/3/3 media slots.

    Empty slots are padded with None; execute also returns the two
    resolution pairs and the duration from its own widgets.
    """

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MiniMaxH3ReferenceSplitter",
            display_name="Reference Splitter",
            description=(
                "Split a MiniMax H3 references bundle into individual picture / video / "
                "video_audio / audio / string slots for the H3 reference nodes."
            ),
            category="conditioning/video_models",
            inputs=[
                H3_REFS.Input("references"),
                io.DynamicCombo.Input(
                    "aspect_ratio",
                    options=_dual_ratio_options(),
                    tooltip="Aspect ratio for both size windows; each follows the selected ratio.",
                ),
                io.Float.Input(
                    "duration",
                    default=5.0,
                    min=1.0,
                    max=3600.0,
                    tooltip="Duration of the video to generate (seconds).",
                ),
                io.Int.Input(
                    "short_edge_max",
                    default=0,
                    min=0,
                    max=8192,
                    step=8,
                    tooltip="Short edge max pixels; 0 = no scaling. "
                            "Pictures and video frames are downscaled so their "
                            "short edge fits, then aligned.",
                ),
                io.Int.Input(
                    "align_to",
                    default=16,
                    min=1,
                    max=128,
                    step=1,
                    tooltip="Pixel alignment for scaled picture and video dimensions.",
                ),
            ],
            outputs=(
                [io.MatchType.Output(SLOT_TEMPLATE, display_name=name)
                 for name in SPLIT_PICTURE_LABELS]
                + [io.MatchType.Output(SLOT_TEMPLATE, display_name=f"video_{i}")
                   for i in range(1, SPLIT_VIDEOS + 1)]
                + [io.MatchType.Output(SLOT_TEMPLATE, display_name=f"video_audio_{i}")
                   for i in range(1, SPLIT_VIDEO_AUDIOS + 1)]
                + [io.MatchType.Output(SLOT_TEMPLATE, display_name=f"audio_{i}")
                   for i in range(1, SPLIT_AUDIOS + 1)]
                + [io.String.Output(display_name=f"string_{i}")
                   for i in range(1, SPLIT_STRINGS + 1)]
                + [io.Int.Output("width_1", tooltip="First size: width (multiple of 32)."),
                   io.Int.Output("height_1", tooltip="First size: height (multiple of 32)."),
                   io.Int.Output("width_2", tooltip="Second size: width (multiple of 32)."),
                   io.Int.Output("height_2", tooltip="Second size: height (multiple of 32)."),
                   io.Float.Output("duration", tooltip="Requested video duration (seconds).")]
            ),
        )

    @classmethod
    def execute(cls, references=None, aspect_ratio=None, duration: float = 5.0,
                short_edge_max: int = 0, align_to: int = 16) -> io.NodeOutput:
        bundle = references or {}
        # positional padding like the original Fant splitter: empty slots stay
        # None so downstream nodes can tell unused slots apart
        def _pad(seq, n):
            seq = list(seq or [])[:n]
            return seq + [None] * (n - len(seq))

        pic_t = _pad(bundle.get("pictures"), SPLIT_PICTURES)
        vid_t = _pad(bundle.get("videos"), SPLIT_VIDEOS)
        vaud_t = _pad(bundle.get("video_audios"), SPLIT_VIDEO_AUDIOS)
        aud_t = _pad(bundle.get("audios"), SPLIT_AUDIOS)
        str_t = _pad([s if isinstance(s, str) else "" for s in bundle.get("strings") or []],
                     SPLIT_STRINGS)

        # Pictures and reference videos share the same short-edge bounds.
        pic_t = [
            None if img is None else _resize_short_edge(img, short_edge_max, align_to)
            for img in pic_t
        ]

        prepared_videos = []
        prepared_video_audios = []
        for video, audio in zip(vid_t, vaud_t, strict=True):
            if video is None:
                prepared_videos.append(None)
                prepared_video_audios.append(None)
                continue
            prepared = _prepare_video_frames(video, short_edge_max, align_to)
            frame_count = int(prepared.shape[0])
            prepared_videos.append(prepared)
            prepared_video_audios.append(
                _prepare_video_audio(audio, frame_count)
            )
            LOGGER.info(
                "Reference Splitter video: %d -> %d frames @%dfps; "
                "audio %s",
                int(video.shape[0]),
                frame_count,
                H3_FPS,
                "synced" if prepared_video_audios[-1] is not None else "absent",
            )
        vid_t = prepared_videos
        vaud_t = prepared_video_audios

        ratio_label = (aspect_ratio or {}).get("aspect_ratio") or ""
        ratio = ratio_label.split(" ")[0]
        if ratio not in RATIOS:
            raise ValueError(f"Unknown MiniMax H3 aspect ratio: {ratio_label!r}")
        width_1, height_1, _ = parse_size((aspect_ratio or {}).get("size1"), ratio)
        width_2, height_2, _ = parse_size((aspect_ratio or {}).get("size2"), ratio)
        return io.NodeOutput(
            *(pic_t + vid_t + vaud_t + aud_t + str_t
              + [width_1, height_1, width_2, height_2, float(duration)]))


class MiniMaxH3FantNodesExtension(ComfyExtension):
    async def get_node_list(self):
        return [MiniMaxH3MediaLoaderFantastic, MiniMaxH3ReferenceSplitter]


async def comfy_entrypoint():
    return MiniMaxH3FantNodesExtension()


__all__ = [
    "MiniMaxH3MediaLoaderFantastic",
    "MiniMaxH3ReferenceSplitter",
    "MiniMaxH3FantNodesExtension",
    "comfy_entrypoint",
]
